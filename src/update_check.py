"""
update_check.py — 检查更新（GitHub Releases）
星衍放射质控软件 · 内测支撑模块（纯标准库，零依赖）

比对策略（仓库用滚动 'latest' tag，tag 名恒为 latest 无法比语义版本）：
  用本地 BUILD_TIME 与 Release 的 published_at 比对：
    - 云端 published_at 明显晚于本地构建时间 → 有新版
    - 否则 → 已是最新
    - 本地无 BUILD_TIME（源码/开发版）→ unknown（无法判断，仅展示信息）
网络请求放后台线程，失败静默，绝不阻塞启动。
"""
import json
import re
import threading
import urllib.request
import datetime

import version

_REPO = "big-William-1992/report-qc-app"
# 两个平台的更新包都挂在 tag `latest` 上，优先按 tag 取，避免被其它 Release
# （如 latest-desktop）抢走 `releases/latest` 导致误报「发现新版本」。
RELEASE_API = f"https://api.github.com/repos/{_REPO}/releases/tags/latest"
_RELEASE_API_FALLBACK = f"https://api.github.com/repos/{_REPO}/releases/latest"
RELEASE_PAGE = f"https://github.com/{_REPO}/releases/latest"
# 源码分发（BUILD_TIME 为空）时，退回比对云端 src/version.py 里的 APP_VERSION
# ref 留空 = 仓库默认分支（main）。此前写死 ref=latest，而 latest 是**发布 tag**，
# 它指向的 commit 可能落后于 main（刚合并还没发版的那段时间）→ 读到的版本号
# 比真实发布版本旧，自动更新会误报「已是最新」。
_VERSION_FILE_API = (f"https://api.github.com/repos/{_REPO}"
                     "/contents/src/version.py")


def _parse_iso(s):
    if not s:
        return None
    s = s.strip().replace("Z", "")
    # 去掉可能存在的毫秒/微秒片段（GitHub published_at 常带 .123456）
    import re as _re
    s = _re.sub(r"\.\d+", "", s)
    for fmt in ("%Y-%m-%dT%H:%M:%S", "%Y-%m-%dT%H:%M",
                "%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
        try:
            return datetime.datetime.strptime(s, fmt)
        except Exception:
            continue
    return None


def _fetch_latest(timeout=8):
    last_err = None
    for api in (RELEASE_API, _RELEASE_API_FALLBACK):
        try:
            req = urllib.request.Request(
                api,
                headers={"User-Agent": "xingyan-qc-update",
                         "Accept": "application/vnd.github+json"})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return json.load(r)
        except Exception as e:  # noqa: BLE001
            last_err = e
    raise last_err if last_err else RuntimeError("无法获取最新 Release")


def _fetch_cloud_version(timeout=8):
    """从云端 src/version.py 解析 APP_VERSION（源码分发回退比对用）。

    走 Contents API + `Accept: application/vnd.github.raw`，只取这一个文件
    （约 1KB）。仍走 api.github.com 而非 raw.githubusercontent——后者在部分
    网络/代理下不可达（实测 502）。
    原实现下载整个源码 tarball 进内存只为读一个文件：仓库纳入训练产物后
    归档达数百 MB，每次检查更新都有 OOM/超时风险。
    """
    import re
    req = urllib.request.Request(
        _VERSION_FILE_API,
        headers={"User-Agent": "xingyan-qc-update",
                 "Accept": "application/vnd.github.raw"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        text = r.read(65536).decode("utf-8", "ignore")
    mm = re.search(r'APP_VERSION\s*=\s*["\']([0-9]+(?:\.[0-9]+)*)["\']', text)
    return mm.group(1) if mm else None


def _ver_tuple(v):
    try:
        return tuple(int(x) for x in str(v).split("."))
    except Exception:
        return (0,)


def _ver_gt(a, b):
    """a > b（按点分版本号）。"""
    ta, tb = _ver_tuple(a), _ver_tuple(b)
    n = max(len(ta), len(tb))
    ta = ta + (0,) * (n - len(ta))
    tb = tb + (0,) * (n - len(tb))
    return ta > tb


def check_update_sync(timeout=8):
    """
    同步检查更新，返回 dict：
      {"status": "update"|"latest"|"unknown"|"error",
       "message": str, "url": RELEASE_PAGE, "published_at": str}
    """
    result = {"status": "error", "message": "",
              "url": RELEASE_PAGE, "published_at": ""}
    try:
        d = _fetch_latest(timeout=timeout)
    except Exception as e:
        result["message"] = f"检查更新失败（网络异常）：{e}"
        return result

    published = d.get("published_at", "")
    result["published_at"] = published
    local_bt = (getattr(version, "BUILD_TIME", "") or "").strip()

    # 2026-12-22：发布改为版本化 tag（vX.Y.Z）。tag 本身就是最可靠的版本号，
    # 直接比语义版本，不再依赖 BUILD_TIME 与发布时间（时间比对在
    # 「同版本号重发」和「时钟偏差」两种情况下都会误判）。
    # tag 不是版本号形态（老镜像 latest / latest-desktop）时才走下面的兜底。
    tag = (d.get("tag_name") or "").strip()
    m_ver = re.fullmatch(r"v?(\d+\.\d+\.\d+)", tag)
    if m_ver:
        cloud_ver = m_ver.group(1)
        if _ver_gt(cloud_ver, version.APP_VERSION):
            result["status"] = "update"
            result["message"] = (f"发现新版本 v{cloud_ver}！\n"
                                 f"你当前：v{version.APP_VERSION}\n\n"
                                 f"建议下载并更新。")
        else:
            result["status"] = "latest"
            result["message"] = f"已是最新版本（v{version.APP_VERSION}）。"
        return result

    if not local_bt:
        # 源码分发：BUILD_TIME 为空，退回比对云端 APP_VERSION
        try:
            cloud_ver = _fetch_cloud_version(timeout=timeout)
        except Exception:
            cloud_ver = None
        if cloud_ver and _ver_gt(cloud_ver, version.APP_VERSION):
            result["status"] = "update"
            result["message"] = (f"发现新版本 v{cloud_ver}！\n"
                                 f"你当前：v{version.APP_VERSION}\n\n"
                                 f"建议下载并更新。")
        elif cloud_ver:
            result["status"] = "latest"
            result["message"] = (f"已是最新版本（v{version.APP_VERSION}）。")
        else:
            result["status"] = "unknown"
            result["message"] = (f"当前为开发/源码版本（v{version.APP_VERSION}）。\n"
                                 f"云端最新发布于：{published or '未知'}")
        return result

    pub_dt = _parse_iso(published)
    loc_dt = _parse_iso(local_bt)
    if pub_dt and loc_dt and pub_dt > loc_dt + datetime.timedelta(minutes=1):
        result["status"] = "update"
        result["message"] = (f"发现新版本！\n"
                             f"云端发布时间：{published}\n"
                             f"你的版本构建于：{local_bt}\n\n"
                             f"建议下载最新版本。")
    else:
        result["status"] = "latest"
        result["message"] = f"已是最新版本（v{version.APP_VERSION}）。"
    return result


def check_update_async(callback, timeout=8):
    """后台线程检查更新，完成后以 result dict 调用 callback。

    注意：callback 在子线程执行，更新 UI 必须用 widget.after(0, ...) 切回主线程。
    """
    def _run():
        res = check_update_sync(timeout=timeout)
        try:
            callback(res)
        except Exception:
            try:
                from .log_utils import log_quiet
            except ImportError:
                from log_utils import log_quiet
            log_quiet(__name__)

    t = threading.Thread(target=_run, daemon=True)
    t.start()
    return t
