# -*- coding: utf-8 -*-
"""OCR 优化三件套本地验证：
1. 变化检测：静止帧跳过 / 内容变化能触发
2. 置信度过滤：正常清晰文本不应被 0.7 阈值误杀（回归）
3. headless opencv 下 RapidOCR 完整推理可用
运行：python test/test_ocr_optimize.py
"""
import os
import sys


from PIL import Image, ImageDraw, ImageFont
import pytest
import ocr_provider
import engine

# 跨平台中文字体回退链（与 test_ocr_fix.py 对齐）。
# GitHub ubuntu runner 镜像只有 fonts-noto-color-emoji，无任何 CJK 字体
# （2026-12-15 实测）——不装 fonts-noto-cjk 时这里找不到字体，
# PIL 默认字体把中文画成豆腐块，OCR 读出 "8888888548" 之类的乱码。
FONT_CANDIDATES = (
    "/System/Library/Fonts/STHeiti Light.ttc",          # macOS
    "/System/Library/Fonts/Hiragino Sans GB.ttc",       # macOS
    "C:/Windows/Fonts/msyh.ttc",                        # Windows 微软雅黑
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",  # Linux（fonts-noto-cjk）
    "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",     # Linux（备选）
    "/usr/share/fonts/truetype/wqy/wqy-microhei.ttc",   # Linux（备选）
)
FONT = next((p for p in FONT_CANDIDATES if os.path.isfile(p)), None)


def _render(lines, size=(420, 160)):
    img = Image.new("RGB", size, "white")
    d = ImageDraw.Draw(img)
    font = ImageFont.truetype(FONT, 26) if FONT else None
    y = 12
    for ln in lines:
        d.text((14, y), ln, fill="black", font=font)
        y += 34
    return img


def test_change_detection():
    a = _render(["姓名：张伟", "性别：男 年龄：54岁", "检查部位：胸部CT"])
    a2 = a.copy()
    b = _render(["姓名：李芳", "性别：女 年龄：33岁", "检查部位：头颅MR"])
    sa, sa2, sb = (ocr_provider.image_signature(x) for x in (a, a2, b))
    assert not ocr_provider.signature_changed(sa, sa2), "完全相同帧不应判定为变化"
    assert ocr_provider.signature_changed(sa, sb), "换病人帧必须判定为变化"
    assert ocr_provider.signature_changed(None, sa), "首帧(None)必须判定为变化"
    print("[PASS] 变化检测：静止跳过 / 换人触发 / 首帧触发")


def test_ocr_with_confidence():
    if FONT is None:
        pytest.skip("无 CJK 字体，无法渲染中文测试图（CI 需安装 fonts-noto-cjk）")
    ok, reason = ocr_provider.availability()
    assert ok, f"OCR 不可用：{reason}"
    img = _render(["姓名：张伟", "性别：男 年龄：54岁", "检查部位：胸部CT"])
    text = ocr_provider.ocr_image(img)          # 默认 0.7 阈值
    print("  识别文本：", text.replace("\n", " / "))
    meta = engine.extract_meta(text)
    assert meta.get("patient") == "张伟", f"姓名解析失败: {meta}"
    assert meta.get("gender") == "男", f"性别解析失败: {meta}"
    assert "54" in (meta.get("age") or ""), f"年龄解析失败: {meta}"
    print("[PASS] 置信度过滤下清晰文本完整识别（张伟/男/54/胸部）")


def test_headless_cv2():
    import cv2
    # headless 版没有 GUI 模块，但 OCR 用到的核心 API 必须在
    for fn in ("resize", "cvtColor", "copyMakeBorder"):
        assert hasattr(cv2, fn), f"cv2.{fn} 缺失"
    print(f"[PASS] cv2 {cv2.__version__} 核心 API 可用（headless 兼容）")


if __name__ == "__main__":
    test_change_detection()
    test_headless_cv2()
    test_ocr_with_confidence()
    print("\n全部通过 ✅")
