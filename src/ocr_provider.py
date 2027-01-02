"""
report_qc_app/src/ocr_provider.py
「屏幕区域监控」的 OCR 提供器 —— 全部本地离线，不联网，符合医疗数据不出域合规要求。

数据流：
    框选屏幕区域 (x, y, w, h) → 截图 → RapidOCR 识别中文 → 文本
    → engine.extract_meta(text) 解析 姓名/性别/年龄/检查部位/侧别
    → 回填元信息输入框 → 触发 engine.run → 自动驱动 R1/R3/R6

引擎选型：RapidOCR（onnxruntime 本地推理，中文效果好，~16MB 模型）。

【与 PaddleOCR 的关系】
本项目**已经在用 PaddleOCR 的模型**：assets/ocr_models 下三个 .onnx 全部由百度
PaddleOCR 官方模型（PP-OCRv3 检测/识别 + PP-OCRv2 方向分类）转换而来。
RapidOCR = PaddleOCR 模型 + ONNXRuntime 推理，剥离了 paddlepaddle 训练框架。
选它而非官方 paddleocr 包的原因：
    - 体积：本方案模型共 ~13MB；装 paddlepaddle 框架后环境膨胀到 1GB+，PyInstaller
      打包 exe 极难（动态库/hidden import/mkldnn 一堆坑），不适合医院桌面分发。
    - 离线：PaddleOCR 3.x 默认从 HuggingFace 拉模型，医院内网直接不可用；
      本方案模型随包内置，零联网，满足「医疗数据不出域」。
    - 依赖面：依赖越少，等保/器械软件审查越好过。
若要升级到 PP-OCRv4/v5，正确做法是**换 assets 下的 .onnx 模型文件**，而不是引入
paddlepaddle 框架。换模型前务必确认新 rec 模型内嵌字符字典（见 _check_rec_dict）。

模型放置优先级：
    1) assets/ocr_models（随 exe/源码分发内置，完全离线）
    2) RapidOCR 包内置默认模型（首次运行会从官网自动下载，需联网一次）
若两种都不可用（未安装 rapidocr-onnxruntime），availability() 返回 False 并给出 pip 安装提示。
"""

import os
import threading

try:
    import cv2
    import numpy as np
except Exception:
    # 缺 OpenCV/numpy 时不崩溃：仅 OCR 功能不可用，GUI 其余功能（剪贴板/手工录入质控）照常。
    cv2 = None
    np = None

_PIP_HINT = "请先安装 OCR 依赖：pip install rapidocr-onnxruntime Pillow"

# 低于此置信度的识别行直接丢弃，过滤明显噪声/乱码。
# 注意：真实 PACS 屏幕低对比、带压缩模糊时单字置信度常落 0.6~0.7，
# 阈值过高（原 0.70）会误杀真实字段。0.55 仍能有效滤除 <0.55 的乱码，
# 同时保住医疗场景常见的小字/低对比字段。
MIN_SCORE = 0.55

# 变化检测（截图缩为 64×64 灰度指纹）：
# - 单像素灰度差 > PIXEL_DIFF 才算「该像素变了」（容忍抗锯齿/噪点抖动）
# - 变化像素占比 > CHANGE_TOLERANCE 才算「区域变了」
# 实测（64×64 下，±8 屏幕噪点）：
#   换患者 ≈0.7%、仅换姓名 ≈0.9%、换性别/年龄/部位单字段 ≈0.17~0.4%、
#   同患者纯噪点 = 0%（225 组随机 seed 对，pd8 下无一组 >0px）
#   故取 PIXEL_DIFF=8 / CHANGE_TOLERANCE=0.001：所有真实字段变化都能触发，
#   而屏幕固有噪点被完全忽略（不误触发重跑 OCR）。
# 注意：原 32×32 / tol=0.004 会把「换患者」误判为未变化（占比恰卡 0.39% 下沿），
# 导致跳过 OCR、患者信息不更新——这正是「OCR 被削弱」的第二个根因。
# 也不能用平均差：换姓名只影响少量像素，会被大面积不变背景稀释而漏检。
# tol 从 0.002 降到 0.001（2026-12-15）：0.002 要求 ≥9px，而 CI Linux 上
# Noto CJK JP 字体渲染「胸部→腹部」单字段只有 7px（0.17%），恰好卡在
# 「所有真实字段变化都能触发」承诺之下——单字段信号本来就只有个位数像素，
# 容差必须低于跨字体最小值（7px=0.17%）才成立；噪声是 0px，不受影响。
PIXEL_DIFF = 8
CHANGE_TOLERANCE = 0.001   # 0.1%，64×64 下约 4 个像素

# 区域高度低于此值视为「矮条状小字区域」（如 PACS 患者信息栏），
# 预处理时先 2x 放大再增强，见 preprocess_for_ocr。
SMALL_REGION_H = 96

# ── 检测阶段参数（rapidocr-onnxruntime 1.2.x 正确解析 det_ 前缀参数）──
# 默认分别是 736 / 1.6。曾为抬升 12px 小字召回调到 1280（整体 +1.3%），但检测输入变大、
# OCR 峰值内存显著上升（实测 ~935MB，det 中间激活张量面积随 (边长)² 膨胀，是峰值主因）。
# 按「压低内存峰值」需求改回 736（PP-OCRv3 官方默认）：
#   - 检测激活面积降为 (736/1280)²≈0.33 倍 → 峰值约降 35%（实测 935→610MB）；
#   - 配合 preprocess_for_ocr 对 <96px 矮条区域 2x 放大（把过小字抬进检测有效区间），
#     PACS 患者信息栏常见字号召回基本不受影响（合成小字条(15px)实测姓名仍正确识别）；
#   - 极端 12px 小字召回略降，若真实截图复核不合格可回调至 1280。
DET_LIMIT_SIDE_LEN = 736
DET_UNCLIP_RATIO = 2.0

# ── 置信度门槛 / 分块识别参数（2027-01-02 新增）──────────────────────────
# OCR 置信度门槛：低于该平均分（或低置信行占比过高）时，OCR 结果不回填自动入库，
# 转人工复核后再保存（前端 ocrOneClick / ocrPipeline 按 confident 字段判断）。
OCR_CONF_GATE = float(os.environ.get("QC_OCR_CONF_GATE", "0.78"))
LOW_LINE_SCORE = float(os.environ.get("QC_OCR_LOW_LINE", "0.70"))
# 长图分块识别：高度超过 TRIGGER 时按 MAX_H 切块（带 OVERLAP 重叠），保持原生分辨率
OCR_TILE_TRIGGER_H = int(os.environ.get("QC_OCR_TILE_TRIGGER_H", "1100"))
OCR_TILE_MAX_H = int(os.environ.get("QC_OCR_TILE_H", "720"))
OCR_TILE_OVERLAP = int(os.environ.get("QC_OCR_TILE_OVERLAP", "64"))


try:
    import app_paths
except ImportError:  # 兼容 from src import ocr_provider 的包式导入
    from . import app_paths  # type: ignore


def _assets_dir() -> str:
    return app_paths.frozen_resource_dir("assets")


def _model_dir() -> str:
    return os.path.join(_assets_dir(), "ocr_models")


_engine = None          # 已初始化的 RapidOCR 实例
_engine_err = None      # 初始化失败原因（缓存，避免重复尝试）
_ENGINE_LOCK = None     # 懒加载互斥锁（2026-08-18 新增：冷启动并发首请求会重复实例化数百 MB 引擎）


def _ensure_engine_lock() -> "threading.Lock":
    """模块级锁懒创建（避免冷启动并发重复实例化引擎）。"""
    global _ENGINE_LOCK
    if _ENGINE_LOCK is None:
        _ENGINE_LOCK = threading.Lock()
    return _ENGINE_LOCK


def availability() -> (bool, str):
    """返回 (是否可用, 说明)。可用时说明为空串。"""
    if cv2 is None or np is None:
        return False, "缺少 OpenCV/numpy，请先安装：pip install opencv-python-headless numpy"
    try:
        eng = _get_engine()
    except Exception as e:  # 不应发生，_get_engine 内部已吞异常
        return False, str(e)
    if eng is None:
        return False, _engine_err or _PIP_HINT
    return True, ""


def _check_rec_dict(rec_path: str, model_dir: str) -> None:
    """
    校验识别模型自带字符字典（换 PP-OCRv4/v5 模型时的第一道防线）。

    PaddleOCR 官方导出的 rec.onnx 通常把字典写进 metadata['character']，
    RapidOCR 会自动读取。但部分第三方转换版本没有内嵌，此时 rapidocr-onnxruntime
    1.2.x 无法通过构造参数注入外部字典（详见 _get_engine 内注释），
    会在 CTCLabelDecode 处抛 "character_dict_path should not be None"。
    这里提前给出可执行的修复建议，而不是让用户面对一句底层断言。
    """
    try:
        from onnxruntime import InferenceSession
        meta = InferenceSession(rec_path).get_modelmeta().custom_metadata_map
    except Exception:
        return                       # 探测失败不阻断，交给 RapidOCR 自己报错
    if meta.get("character"):
        return                       # 已内嵌字典（PP-OCRv3 内置模型走这条路，6623 字）
    raise RuntimeError(
        f"识别模型 {os.path.basename(rec_path)} 未内嵌字符字典，"
        f"当前 rapidocr-onnxruntime 版本无法从外部 keys.txt 注入。"
        f"解决方式二选一：①换用内嵌字典的 onnx（PaddleOCR 官方导出版通常已内嵌）；"
        f"②升级 rapidocr-onnxruntime 到 >=1.3.0 并改用 rec_keys_path 参数。"
        f"模型目录：{model_dir}")


def _get_engine():
    """懒加载 RapidOCR 实例；失败只记录一次原因并返回 None（不抛异常）。
    2026-08-18 加互斥锁：冷启动并发首请求会重复实例化（每个数百 MB），锁后单例。"""
    global _engine, _engine_err
    if _engine is not None:
        return _engine
    if _engine_err is not None:
        return None
    with _ensure_engine_lock():
        if _engine is not None:
            return _engine
        if _engine_err is not None:
            return None
        return _init_engine_locked()


def _init_engine_locked():
    """在锁内执行实际初始化（_get_engine 持锁调用）。"""
    global _engine, _engine_err
    try:
        from rapidocr_onnxruntime import RapidOCR
    except Exception as e:
        _engine_err = f"未安装 RapidOCR：{e}。{_PIP_HINT}"
        return None
    try:
        mdir = _model_dir()
        det = os.path.join(mdir, "ch_PP-OCRv3_det_infer.onnx")
        rec = os.path.join(mdir, "ch_PP-OCRv3_rec_infer.onnx")
        cls = os.path.join(mdir, "ch_ppocr_mobile_v2.0_cls_infer.onnx")
        if os.path.isfile(det) and os.path.isfile(rec) and os.path.isfile(cls):
            # 离线内置模型：字符字典内嵌在 rec.onnx 的 metadata['character'] 里。
            # 注意：RapidOCR 的合法参数名是 det_model_path / rec_model_path / cls_model_path
            # （旧写法 model_path=det 不是合法名，会被丢进 Global 配置而失效，
            # 导致实际用的是 RapidOCR 包内模型而非 assets 内置模型——既浪费打进 exe 的
            # 模型，也让「完全离线」的合规叙事不严谨）。这里用正确参数名确保优先加载 assets。
            #
            # 【坑，换模型时必看】rapidocr-onnxruntime 1.2.x 的 TextRecognizer 只从
            # onnx metadata 或 config['keys_path'] 取字典；而 kwargs 里带 rec_ 前缀的键
            # 除 rec_model_path 外都不会被去前缀，所以 `rec_char_dict_path=xxx`
            # **是静默失效的伪参数**（历史代码曾这样写）。换成未内嵌字典的模型
            # （如部分 PP-OCRv5 导出版）会直接抛断言错误。故先做前置检查。
            # det_limit_side_len / det_unclip_ratio 为合法 det_ 前缀参数（见文件顶部常量注释），
            # 显式覆盖 RapidOCR 的 config.yaml 默认 736 / 1.6，实测提升小字/低对比样本召回。
            _check_rec_dict(rec, mdir)
            _engine = RapidOCR(det_model_path=det, rec_model_path=rec,
                               cls_model_path=cls,
                               det_limit_side_len=DET_LIMIT_SIDE_LEN,
                               det_unclip_ratio=DET_UNCLIP_RATIO,
                               use_angle_cls=False)
        else:
            # 回退到 RapidOCR 自带模型（首次会从官网下载，需联网一次；
            # 若已下载则走本地缓存 ~/.cache/rapidocr_onnxruntime）
            _engine = RapidOCR(use_angle_cls=False)
    except Exception as e:
        _engine_err = f"RapidOCR 初始化失败：{e}"
        return None
    return _engine


def _grab_region(bbox) -> object:
    """截取屏幕区域 → PIL.Image。bbox = (x, y, w, h) 逻辑像素坐标。

    平台说明：
    - macOS：PIL ImageGrab 自动按 Retina 缩放，传入逻辑坐标即可（需『屏幕录制』权限）。
    - Windows：逻辑坐标即像素，直接可用。
    权限不足时 ImageGrab 会抛异常或返回空白图，由调用方捕获提示。
    """
    from PIL import ImageGrab
    x, y, w, h = [int(v) for v in bbox]
    if w <= 0 or h <= 0:
        raise ValueError("区域宽高必须为正数")
    return ImageGrab.grab(bbox=(x, y, x + w, y + h))


def preprocess_for_ocr(img):
    """OCR 前预处理：灰度 + 温和 CLAHE 对比度增强。

    设计依据（本地 bench，模拟低质量 PACS 截图：小字/低对比/网格背景/压缩模糊）：
    - 清晰图：灰度+CLAHE 命中率 100%，与原图(97~100%)持平或略优；
    - 重度退化图：原图仅 44%，灰度+CLAHE 救回至 91%。
    - 作用：去色消除彩色标签/网格线的颜色干扰，CLAHE 拉开低对比文字与背景。
    - 常规图不做放大/锐化：实测放大会稀释噪声、锐化等于对模糊图做逆滤波放大
      噪声，二者都会显著拉低精度（重度退化图 84%→34%）。
    - 例外：**矮条状小字区域**（高 < SMALL_REGION_H，典型为 PACS 患者信息栏，
      字高常仅 12~16px，低于检测模型的稳定字高下限）先做 2x 三次插值放大再
      灰度+CLAHE。屏幕截图是无损像素文本（非压缩模糊图），放大不会放大噪声，
      只把过小字体抬进 OCR 有效字高区间——针对「基础信息识别不精确」。
    返回 (H,W,3) uint8 numpy，供 RapidOCR 直接推理。
    """
    if hasattr(img, "mode"):           # PIL.Image
        arr = np.asarray(img.convert("RGB"))
    elif isinstance(img, np.ndarray):
        arr = img
        if arr.ndim == 2:              # 已是灰度
            arr = cv2.cvtColor(arr, cv2.COLOR_GRAY2RGB)
    else:
        arr = np.asarray(img)
    if arr.ndim == 2:                  # numpy 灰度兜底
        arr = cv2.cvtColor(arr, cv2.COLOR_GRAY2RGB)
    arr = arr.astype(np.uint8)
    # 矮条状小字区域（如患者信息栏）→ 2x 放大，抬高字高提升检出/识别率
    if 0 < arr.shape[0] < SMALL_REGION_H:
        arr = cv2.resize(arr, None, fx=2.0, fy=2.0, interpolation=cv2.INTER_CUBIC)
    # 转灰度 → CLAHE 增强 → 转回 3 通道（RapidOCR 对 3 通道最稳）
    gray = cv2.cvtColor(arr, cv2.COLOR_RGB2GRAY)
    clahe = cv2.createCLAHE(clipLimit=1.5, tileGridSize=(8, 8))
    gray = clahe.apply(gray)
    return cv2.cvtColor(gray, cv2.COLOR_GRAY2RGB)


def _to_rgb_array(img):
    """PIL / numpy / 其它 → (H,W,3) uint8 RGB numpy 数组。"""
    if hasattr(img, "mode"):           # PIL.Image
        arr = np.asarray(img.convert("RGB"))
    elif isinstance(img, np.ndarray):
        arr = img
        if arr.ndim == 2:
            arr = cv2.cvtColor(arr, cv2.COLOR_GRAY2RGB)
    else:
        arr = np.asarray(img)
    if arr.ndim == 2:
        arr = cv2.cvtColor(arr, cv2.COLOR_GRAY2RGB)
    return arr.astype(np.uint8)


def _entries_from_result(result, min_score: float, dy: float = 0.0,
                         inv_scale: float = 1.0):
    """解析 RapidOCR 输出为 [{text, score, box}]（box 坐标为原图像素）。

    兼容两种返回格式：[[box, (text, score)]] / [[box, text, score]]。
    """
    entries = []
    for item in (result or []):
        if not isinstance(item, (list, tuple)) or len(item) < 2:
            continue
        box = None
        if (isinstance(item[0], (list, tuple)) and item[0]
                and isinstance(item[0][0], (list, tuple))):
            try:
                box = [[float(p[0]) * inv_scale, float(p[1]) * inv_scale + dy]
                       for p in item[0]]
            except (TypeError, ValueError, IndexError):
                box = None
        payload = item[1]
        txt, score = "", None
        if isinstance(payload, (list, tuple)):
            txt = payload[0] if payload else ""
            if len(payload) > 1:
                score = payload[1]
            elif len(item) > 2:
                score = item[2]
        else:
            txt = payload or ""
            if len(item) > 2:
                score = item[2]
        try:
            score = float(score) if score is not None else None
        except (TypeError, ValueError):
            score = None
        if score is not None and score < min_score:
            continue
        txt = str(txt or "").strip()
        if not txt:
            continue
        entries.append({"text": txt, "score": score, "box": box})
    return entries


def _entry_center(e):
    b = e.get("box")
    if not b:
        return (0.0, 0.0)
    xs = [p[0] for p in b]
    ys = [p[1] for p in b]
    return (sum(xs) / len(xs), sum(ys) / len(ys))


def _entry_top_left(e):
    b = e.get("box")
    if not b:
        return (0.0, 0.0)
    return (min(p[1] for p in b), min(p[0] for p in b))


def _sort_dedupe_entries(entries):
    """按 y/x 排序；重叠切块会重复识别同一行 → 按文本+中心距去重。"""
    import re as _re
    entries = [e for e in entries if e.get("text")]
    entries.sort(key=_entry_top_left)
    out = []
    seen = {}
    for e in entries:
        norm = _re.sub(r"\s+", "", e["text"])
        cx, cy = _entry_center(e)
        dup = False
        for (ox, oy) in seen.get(norm, ()):
            if abs(cx - ox) < 80 and abs(cy - oy) < 36:
                dup = True
                break
        if dup:
            continue
        seen.setdefault(norm, []).append((cx, cy))
        out.append(e)
    return out


def _confidence_of(entries, gate: float = None):
    """把逐行置信度汇总成前端/接口可用的门槛判定。"""
    gate = OCR_CONF_GATE if gate is None else gate
    scores = [float(e["score"]) for e in entries
              if isinstance(e.get("score"), (int, float))]
    total = len(entries)
    if not scores:
        return {"avg": 0.0, "min": 0.0, "low_lines": total, "total_lines": total,
                "gate": gate, "confident": False}
    avg = round(sum(scores) / len(scores), 4)
    low = sum(1 for s in scores if s < LOW_LINE_SCORE)
    # 置信度门槛：平均分 >= gate，且低置信行占比 <= 35%
    confident = bool(total > 0 and avg >= gate and (low / len(scores)) <= 0.35)
    return {"avg": avg, "min": round(min(scores), 4), "low_lines": low,
            "total_lines": total, "gate": gate, "confident": bool(confident)}


def ocr_image_detailed(img, min_score: float = MIN_SCORE, tile: bool = None,
                       include_lines: bool = False) -> dict:
    """对 PIL.Image / numpy 做 OCR，返回文本 + 置信度汇总（+ 可选逐行明细）。

    2027-01-02 新增：
    - 置信度：逐行 score 汇总 avg/min/低置信行数，并按门槛给出 confident；
    - 分块识别（tiled）：长图（> OCR_TILE_TRIGGER_H）按 ~720px 高的条带切块、
      带 overlap 重叠逐块以原始分辨率识别，再按坐标合并去重——保持小字像素不被
      整图降采样/超长图内存峰值拖累；短图走原单次路径。

    返回 {"text": str, "confidence": {...}, "lines": [...] (可选)}。
    """
    eng = _get_engine()
    if eng is None:
        raise RuntimeError(_engine_err or _PIP_HINT)
    arr = _to_rgb_array(img)
    h = arr.shape[0]
    if tile is None:
        tile = os.environ.get("QC_OCR_TILE", "1") != "0"
    lines = []
    if tile and h > OCR_TILE_TRIGGER_H and OCR_TILE_MAX_H > OCR_TILE_OVERLAP:
        step = OCR_TILE_MAX_H - OCR_TILE_OVERLAP
        top = 0
        while top < h:
            bottom = min(h, top + OCR_TILE_MAX_H)
            tile_arr = arr[top:bottom]
            try:
                result, _ = eng(preprocess_for_ocr(tile_arr))
            except Exception as e:
                raise RuntimeError(f"OCR 推理失败：{e}")
            lines.extend(_entries_from_result(result, min_score, dy=top))
            if bottom >= h:
                break
            top += step
    else:
        pre = preprocess_for_ocr(arr)
        scale = (pre.shape[0] / float(h)) if h else 1.0
        try:
            result, _ = eng(pre)
        except Exception as e:
            raise RuntimeError(f"OCR 推理失败：{e}")
        lines.extend(_entries_from_result(result, min_score, dy=0.0,
                                          inv_scale=(1.0 / scale if scale else 1.0)))
    lines = _sort_dedupe_entries(lines)
    text = "\n".join(e["text"] for e in lines).strip()
    out = {"text": text, "confidence": _confidence_of(lines)}
    if include_lines:
        out["lines"] = [{"text": e["text"], "score": e["score"], "box": e["box"]}
                        for e in lines]
    return out


def ocr_image(img, min_score: float = MIN_SCORE) -> str:
    """对 PIL.Image / numpy 做 OCR，返回识别文本（按行拼接）。

    内部先做一次灰度+CLAHE 预处理（见 preprocess_for_ocr，显著改善低质量截图
    且不伤清晰图），再送 RapidOCR；长图自动分块识别（见 ocr_image_detailed）。
    min_score：置信度阈值，低于该值的行被丢弃（防止模糊/噪声文本误触发
    回填与身份告警）。传 0 可关闭过滤。
    """
    return ocr_image_detailed(img, min_score=min_score)["text"]


# ---------------- 变化检测（省 CPU：区域没变就不跑 OCR 推理） ----------------

def image_signature(img):
    """截图 → 64×64 灰度指纹（tuple[int]），用于帧间快速比较。

    成本约 0.2ms，相比一次 OCR 推理（数百 ms）可忽略不计。
    64×64（而非 32×32）能在下采样后保留足够文字变化像素，
    避免把「换患者」误判为未变化。
    """
    g = img.convert("L").resize((64, 64))
    try:
        data = g.get_flattened_data()  # Pillow >= 新版本推荐 API
    except AttributeError:
        data = g.getdata()             # 兼容旧 Pillow
    return tuple(data)


def signature_changed(sig_a, sig_b, tolerance: float = CHANGE_TOLERANCE,
                      pixel_diff: int = PIXEL_DIFF) -> bool:
    """两帧指纹是否发生了实质变化（显著变化像素占比 > tolerance）。

    任一指纹为 None（首帧）视为「有变化」，保证第一次一定跑 OCR。
    """
    if sig_a is None or sig_b is None:
        return True
    if len(sig_a) != len(sig_b):
        return True
    changed = sum(1 for a, b in zip(sig_a, sig_b) if abs(a - b) > pixel_diff)
    return (changed / float(len(sig_a))) > tolerance


def region_to_text(bbox) -> str:
    """截图指定屏幕区域并识别文本（区域监控主入口）。"""
    img = _grab_region(bbox)
    return ocr_image(img)


def capture_region(bbox):
    """仅截图，返回 PIL.Image（供调试/预览）。"""
    return _grab_region(bbox)
