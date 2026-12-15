#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""更新闭环 API 测试：/update/check → /update/download → /update/progress →
/install 的状态机与权限边界。

只在本机离线通道（QC_UPDATE_LOCAL_DIR）上跑，不碰网络。
签名策略本身由 tests/test_update_signature.py 覆盖；这里用
QC_UPDATE_ALLOW_UNSIGNED 语义（_REQUIRE_SIGNED_UPDATE=False）聚焦接口编排。
"""
import os
import sys
import tempfile
import time

_TMP = tempfile.mkdtemp(prefix="qc_updapi_")
_APPDATA = os.path.join(_TMP, "appdata")
os.makedirs(_APPDATA, exist_ok=True)
os.environ["QC_DB_OVERRIDE"] = os.path.join(_TMP, "updapi.db")
os.environ["QC_APPDATA"] = _APPDATA
os.environ["QC_API_SECRET"] = "upd-api-test-secret"
os.environ["QC_UPDATE_EXIT_DELAY"] = "0"   # 测试绝不真正退出进程

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from conftest import set_test_db  # noqa: E402
from server import main  # noqa: E402
import auto_updater as au  # noqa: E402


@pytest.fixture(scope="module")
def client():
    db = os.path.join(_TMP, "updapi.db")
    if os.path.exists(db):
        os.remove(db)
    set_test_db(db, _APPDATA)
    c = TestClient(main.app)
    c.post("/api/v1/accounts",
           json={"emp_id": "admin", "password": "Passw0rd1", "name": "管"})
    return c


def _admin_headers(c):
    tok = c.post("/api/v1/accounts/login",
                 json={"emp_id": "admin", "password": "Passw0rd1"}
                 ).json()["data"]["token"]
    return {"Authorization": "Bearer " + tok}


def _reset_state():
    with main._update_lock:
        main._update_dl.update(state="idle", done=0, total=0, error="",
                               archive="", published_at="")


@pytest.fixture
def offline_dir(monkeypatch, tmp_path):
    """把更新通道切到临时离线目录，并放开签名（本文件测编排不测签名）。"""
    _reset_state()
    d = tmp_path / "updates"
    d.mkdir(exist_ok=True)
    monkeypatch.setattr(au, "_UPDATE_LOCAL_DIR", str(d))
    monkeypatch.setattr(au, "_REQUIRE_SIGNED_UPDATE", False)
    # 退出延迟必须 patch 在 **route_update** 上：端点读的是那个模块的属性。
    # （此前 patch main 的属性，而 main 只是 from-import 拿到一份副本 ——
    #   patch 静默失效，安装用例真的会在 2 秒后 os._exit 掉整个 pytest 进程。）
    from server.routes import route_update as _ru
    monkeypatch.setattr(_ru, "_UPDATE_EXIT_DELAY", 0)
    return d


def _write_pkg(d, name=None):
    name = name or au.default_archive_name()
    p = d / name
    p.write_bytes(b"FAKE-UPDATE-ARCHIVE" * 256)
    return str(p)


def test_progress_envelope(client):
    _reset_state()
    r = client.get("/api/v1/update/progress")
    assert r.status_code == 200
    d = r.json()
    assert d["ok"] is True
    assert d["data"]["state"] in ("idle", "downloading", "ready", "error")


def test_check_offline_without_package(client, offline_dir):
    r = client.get("/api/v1/update/check")
    d = r.json()
    assert d["ok"] is True
    assert d["data"]["source"] == "offline"
    assert d["data"]["status"] == "latest"   # 目录里没有包


def test_download_without_package_fails_cleanly(client, offline_dir):
    r = client.post("/api/v1/update/download")
    d = r.json()
    assert d["ok"] is False
    assert d["code"] == "NO_UPDATE"
    assert main._update_dl["state"] == "error"


def test_download_then_progress_reaches_ready(client, offline_dir):
    _write_pkg(offline_dir)
    r = client.post("/api/v1/update/download")
    assert r.json()["ok"] is True
    # 离线复制是本地 IO，但仍在后台线程跑，轮询等就绪
    deadline = time.time() + 10
    state = ""
    while time.time() < deadline:
        state = client.get("/api/v1/update/progress").json()["data"]["state"]
        if state in ("ready", "error"):
            break
        time.sleep(0.05)
    assert state == "ready", f"下载未就绪，state={state} err={main._update_dl['error']}"
    assert os.path.isfile(main._update_dl["archive"])
    # 就绪后 progress 能读到归档路径与进度
    st = client.get("/api/v1/update/progress").json()["data"]
    assert st["archive"]


def test_download_is_idempotent_when_ready(client, offline_dir):
    _write_pkg(offline_dir)
    client.post("/api/v1/update/download")
    deadline = time.time() + 10
    while time.time() < deadline:
        if client.get("/api/v1/update/progress").json()["data"]["state"] == "ready":
            break
        time.sleep(0.05)
    first_archive = main._update_dl["archive"]
    r = client.post("/api/v1/update/download")
    assert r.json()["ok"] is True
    assert main._update_dl["archive"] == first_archive   # 不重复下载


def test_install_requires_admin(client, offline_dir):
    _reset_state()
    # 用全新 client：账号创建接口会种 xy_token cookie，复用 client 会自动带上，
    # 那样测不出「完全未登录」的分支。
    fresh = TestClient(main.app)
    r = fresh.post("/api/v1/update/install")
    assert r.status_code == 401, "未登录不得触发安装"
    assert main._update_dl["state"] == "idle"


def test_install_rejected_until_ready(client, offline_dir, monkeypatch):
    _reset_state()
    called = []
    monkeypatch.setattr(au, "install_and_relaunch",
                        lambda *a, **k: called.append((a, k)))
    r = client.post("/api/v1/update/install", headers=_admin_headers(client))
    d = r.json()
    assert d["ok"] is False
    assert d["code"] == "NOT_READY"
    assert not called, "未就绪时绝不能拉起安装进程"


def test_install_spawns_installer_when_ready(client, offline_dir, monkeypatch):
    _write_pkg(offline_dir)
    client.post("/api/v1/update/download")
    deadline = time.time() + 10
    while time.time() < deadline:
        if client.get("/api/v1/update/progress").json()["data"]["state"] == "ready":
            break
        time.sleep(0.05)
    assert main._update_dl["state"] == "ready"

    called = []
    monkeypatch.setattr(au, "install_and_relaunch",
                        lambda *a, **k: called.append((a, k)))
    r = client.post("/api/v1/update/install", headers=_admin_headers(client))
    d = r.json()
    assert d["ok"] is True, d
    assert d["data"]["restarting"] is True
    assert len(called) == 1
    # 传给安装器的是已校验过的缓存归档
    assert called[0][0][0] == main._update_dl["archive"]
    # _UPDATE_EXIT_DELAY=0 时不注册退出定时器（否则会把 pytest 进程干掉）。
    # 断言要看**端点实际读取的那个模块**——route_update，而不是 main 里
    # from-import 出来的那份副本（后者永远是导入时的旧值）。
    from server.routes import route_update as _ru
    assert _ru._UPDATE_EXIT_DELAY == 0
