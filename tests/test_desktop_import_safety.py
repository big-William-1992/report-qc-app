"""desktop_app 模块导入安全性回归（2027-01-01）。

背景：`PORT = _resolve_port(PREFERRED_PORT)` 原先写在模块顶层，而 _resolve_port
在首选端口被占时会调用 _free_preferred_port() —— 用 lsof 找到占端口的进程，
若命令行含 desktop_app 就 SIGTERM。于是只要有任何东西 import desktop_app
（pytest 收集 tests/、工具脚本、检查脚本），正在使用的桌面版就被自己杀掉：
无报错栈、无崩溃日志、锁文件残留，表现为「软件莫名其妙自己退出」。

修复：模块顶层只放默认 PORT=PREFERRED_PORT，端口解析推迟到 main() 且在
_acquire_singleton() 拿到单实例锁之后（锁被存活实例持有时 main 已提示退出）。
"""
import os
import re
import socket
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DESKTOP = os.path.join(ROOT, "desktop_app.py")


def _free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def _port_open(port):
    s = socket.socket()
    s.settimeout(0.2)
    try:
        return s.connect_ex(("127.0.0.1", port)) == 0
    finally:
        s.close()


def test_port_not_resolved_at_import_time():
    src = open(DESKTOP, encoding="utf-8").read()
    assert not re.search(r"^PORT = _resolve_port\(", src, re.M), (
        "模块顶层又调用 _resolve_port → import desktop_app 会杀掉 8500 上的桌面版")
    assert re.search(r"^PORT = PREFERRED_PORT$", src, re.M), "模块顶层应把 PORT 设为默认端口"
    body = src.split("\ndef main():", 1)[1]
    i_lock = body.index("_acquire_singleton()")
    i_port = body.index("_resolve_port(PREFERRED_PORT)")
    assert i_lock < i_port, (
        "main() 里必须先 _acquire_singleton() 再 _resolve_port()，否则会先杀后判")


def test_import_desktop_app_does_not_kill_listener_on_preferred_port():
    """端口被「命令行含 desktop_app」的进程占着时，import desktop_app 不得杀它。"""
    port = _free_port()
    listener = subprocess.Popen(
        [sys.executable, "-c",
         "import socket,time; s=socket.socket(); "
         "s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1); "
         f"s.bind(('127.0.0.1', {port})); s.listen(16); time.sleep(30)",
         "desktop_app"],          # 命令行参数含 desktop_app → 旧逻辑视作残留实例
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        ok = False
        for _ in range(100):
            if _port_open(port):
                ok = True
                break
            time.sleep(0.05)
        assert ok, "测试用 listener 未绑定成功"

        env = dict(os.environ, XY_QC_PORT=str(port), PYTHONPATH=ROOT)
        r = subprocess.run([sys.executable, "-c", "import desktop_app"],
                           cwd=ROOT, env=env, capture_output=True, text=True, timeout=60)
        assert r.returncode == 0, r.stderr
        time.sleep(0.3)
        assert listener.poll() is None, "import desktop_app 把占端口的运行中实例杀掉了"
    finally:
        listener.kill()
        listener.wait(timeout=10)
