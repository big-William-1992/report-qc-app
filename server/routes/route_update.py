"""
route_update.py — 自动更新 下载 / 安装 闭环（2026-12 合入）

`/api/v1/update/check` 只回答「有没有新版」；本文件补齐后续三步，
让已签名的更新包真正能走完：

  GET  /api/v1/update/progress   查询下载进度（前端轮询）
  POST /api/v1/update/download   后台下载 + fail-closed 校验（.sha256 + Ed25519 .sig）
  POST /api/v1/update/install    启动独立安装进程并退出本程序（需管理员）

进度状态放进程内即可：桌面端是单进程模型（uvicorn + pywebview 同进程），
重启后状态本来就该清零。

安全口径：
- `/progress` 与 `/download` 走 `require_emp_local`（普通医生可触发下载）；
- `/install` 走 `require_admin` —— 这是机器级操作，会覆盖整个应用目录。
- 下载完成后由 `auto_updater` 做**双重 fail-closed 校验**：缺 .sig / 校验不过
  一律删包并置 error，不会出现「坏包静默变 ready」。
"""
import os
import sys
import threading
from typing import Any, Dict

from fastapi import APIRouter, Depends

from server.core import _envelope
from server.security import require_admin, require_emp_local

router = APIRouter(tags=["update"])

_update_dl: Dict[str, Any] = {
    "state": "idle",        # idle | downloading | ready | error
    "done": 0,
    "total": 0,
    "error": "",
    "archive": "",
    "published_at": "",
}
_update_lock = threading.Lock()
# 安装器是 detached 进程且内部先等 3 秒再替换文件，主进程必须在此之前退出，
# 否则 Windows 下 exe 被自身占用、覆盖失败。测试可用 QC_UPDATE_EXIT_DELAY 关掉退出。
_UPDATE_EXIT_DELAY = float(os.environ.get("QC_UPDATE_EXIT_DELAY", "2") or "2")


def _exit_delay() -> float:
    """当前生效的「安装前等待秒数」。

    刻意每次**现读模块属性**而不是直接用 `_UPDATE_EXIT_DELAY`：
    测试通过 monkeypatch 把它改成 0 来避免真的退出进程，而 `from ... import`
    拿到的是导入那一刻的旧值 —— 用常量的话 patch 会静默失效，测试套件跑到
    安装用例时整个 pytest 进程被 `os._exit(0)` 杀掉（表现为「测试跑一半没了、
    exit=0、无失败输出」，极难排查）。
    """
    return float(globals().get("_UPDATE_EXIT_DELAY", 2) or 0)


def _exit_for_update():
    """安装期间不做优雅关闭：安装器会拉起新版本，直接退出进程即可。"""
    try:
        sys.stdout.flush()
        sys.stderr.flush()
    except Exception:       # silent-except-ok: 进程马上就要 os._exit，flush 失败无从补救
        pass
    os._exit(0)


@router.get("/api/v1/update/progress")
def update_progress(emp: str = Depends(require_emp_local)):
    """查询更新下载进度/状态（前端轮询）。"""
    with _update_lock:
        return _envelope(True, "OK", dict(_update_dl))


@router.post("/api/v1/update/download")
def update_download(emp: str = Depends(require_emp_local)):
    """后台下载更新包；auto_updater 内部做 fail-closed 校验（.sha256 + .sig）。

    幂等：正在下载或已就绪时直接返回当前状态，不重复拉起线程。
    """
    import auto_updater as _au
    with _update_lock:
        if _update_dl["state"] == "downloading":
            return _envelope(True, "OK", dict(_update_dl))
        if (_update_dl["state"] == "ready" and _update_dl["archive"]
                and os.path.isfile(_update_dl["archive"])):
            return _envelope(True, "OK", dict(_update_dl))
        _update_dl.update(state="downloading", done=0, total=0, error="",
                          archive="", published_at="")

    try:
        info = _au.check_for_update()
    except Exception as e:  # noqa: BLE001
        info = {"available": False, "error": str(e)}
    if not info.get("available"):
        msg = info.get("error") or "没有可用更新"
        with _update_lock:
            _update_dl.update(state="error", error=msg)
        return _envelope(False, "NO_UPDATE", dict(_update_dl), msg)

    published = info.get("published_at") or ""
    dest = os.path.join(_au.update_cache_dir(), _au.default_archive_name())

    def _on_progress(done, total):
        with _update_lock:
            _update_dl["done"] = done
            _update_dl["total"] = total

    def _on_done(err, path):
        with _update_lock:
            if err:
                # 校验失败时 auto_updater 已把坏包删掉，这里只留错误信息
                _update_dl.update(state="error", error=str(err), archive="")
            else:
                _update_dl.update(state="ready", archive=path or dest,
                                  published_at=published, error="")
                if _update_dl["total"]:
                    _update_dl["done"] = _update_dl["total"]

    _au.download_async(dest, progress_cb=_on_progress, done_cb=_on_done,
                       timeout=600)
    return _envelope(True, "OK", dict(_update_dl))


@router.post("/api/v1/update/install")
def update_install(admin: str = Depends(require_admin)):
    """启动独立安装进程并退出本程序（安装器等主程序退出后替换文件并重启）。

    需管理员：这是机器级操作，会覆盖整个应用目录。
    """
    import auto_updater as _au
    with _update_lock:
        state = _update_dl["state"]
        archive = _update_dl["archive"]
        published = _update_dl["published_at"]
    if state != "ready" or not archive or not os.path.isfile(archive):
        return _envelope(False, "NOT_READY", dict(_update_dl),
                         "更新包尚未就绪，请先下载并等待校验通过")
    try:
        _au.install_and_relaunch(archive, published_at=published or None)
    except Exception as e:  # noqa: BLE001
        with _update_lock:
            _update_dl.update(state="error", error=str(e))
        return _envelope(False, "INSTALL_FAILED", dict(_update_dl), str(e))
    if _exit_delay() > 0:
        threading.Timer(_exit_delay(), _exit_for_update).start()
    return _envelope(True, "OK", {"restarting": True},
                     "更新已开始：程序即将退出并自动重启，请稍候")
