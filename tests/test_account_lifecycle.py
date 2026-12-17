"""账号生命周期与反馈闭环权限测试（2026-12-13）。

覆盖：
1. 账号停用：停用后禁止登录并明确提示；启用后恢复；不能停用自己
2. 反馈审核 / 应用白名单：医生 403，管理员可用
3. QC 质控自动把 R19 告警沉淀进 pending 队列（反馈闭环不再空转）
4. 密码策略统一为 8 位（后端拒绝 7 位）
"""
import os
import sys
import tempfile

_TMP = tempfile.mkdtemp(prefix="qc_lifecycle_")
_APPDATA = os.path.join(_TMP, "appdata")
os.makedirs(_APPDATA, exist_ok=True)
os.environ["QC_DB_OVERRIDE"] = os.path.join(_TMP, "life.db")
os.environ["QC_APPDATA"] = _APPDATA
os.environ["QC_API_SECRET"] = "life-test-secret"

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from conftest import set_test_db  # noqa: E402
from server import main  # noqa: E402


@pytest.fixture(scope="module")
def client():
    db = os.path.join(_TMP, "life.db")
    if os.path.exists(db):
        os.remove(db)
    set_test_db(db, _APPDATA)
    c = TestClient(main.app)
    c.post("/api/v1/accounts", json={"emp_id": "admin", "password": "Passw0rd1", "name": "管"})
    c.post("/api/v1/accounts/register", json={"emp_id": "doc", "password": "Passw0rd2", "name": "医"})
    return c


def _auth(c, emp, pwd):
    tok = c.post("/api/v1/accounts/login", json={"emp_id": emp, "password": pwd}).json()["data"]["token"]
    return {"Authorization": "Bearer " + tok}


# ---------- 账号停用 ----------
def test_disable_blocks_login(client):
    ah = _auth(client, "admin", "Passw0rd1")
    r = client.post("/api/v1/accounts/doc/disabled", json={"disabled": True}, headers=ah).json()
    assert r["ok"], r
    login = client.post("/api/v1/accounts/login", json={"emp_id": "doc", "password": "Passw0rd2"}).json()
    assert login["ok"] is False
    assert "停用" in login["message"]
    # 恢复
    client.post("/api/v1/accounts/doc/disabled", json={"disabled": False}, headers=ah)
    assert client.post("/api/v1/accounts/login",
                       json={"emp_id": "doc", "password": "Passw0rd2"}).json()["ok"] is True


def test_cannot_disable_self(client):
    ah = _auth(client, "admin", "Passw0rd1")
    r = client.post("/api/v1/accounts/admin/disabled", json={"disabled": True}, headers=ah).json()
    assert r["ok"] is False and "当前登录" in r["message"]


def test_disabled_flag_in_account_list(client):
    ah = _auth(client, "admin", "Passw0rd1")
    users = client.get("/api/v1/accounts", headers=ah).json()["data"]
    assert all("disabled" in u for u in users)


# ---------- 反馈审核权限 ----------
def test_doctor_cannot_review_or_apply(client):
    dh = _auth(client, "doc", "Passw0rd2")
    assert client.post("/api/v1/feedback/review",
                       json={"item_id": "x", "verdict": "n"}, headers=dh).status_code == 403
    assert client.post("/api/v1/feedback/apply?dry_run=true", headers=dh).status_code == 403


def test_admin_can_review(client):
    ah = _auth(client, "admin", "Passw0rd1")
    # 无该记录时应返回 ok=False（不是权限错误），证明已通过权限层
    r = client.post("/api/v1/feedback/review",
                    json={"item_id": "nonexistent", "verdict": "n"}, headers=ah).json()
    assert r["ok"] is False and "不存在" in r["message"]


# ---------- QC 自动沉淀反馈 ----------
def test_qc_check_collects_pending_feedback(client, tmp_path, monkeypatch):
    """QC 质控必须真的把 R19 沉淀进 pending 队列。

    ⚠️ 2026-12-15 CI 抓到过一次假绿：本用例原先直接读仓库的
    `data/feedback/pending.json`，而那个目录**不被 git 跟踪**（.gitignore）。
    开发机上它早就有历史残留，于是即使 QC 根本不沉淀、断言也照样通过；
    CI 是干净 checkout，pending 为空 → 立刻红。

    现在把 feedback_collector 的数据目录指到 tmp_path，断言前先确认是空的，
    这样"沉淀"这件事才真的被测到。
    """
    import feedback_collector as fc
    monkeypatch.setattr(fc, "DATA_DIR", str(tmp_path), raising=True)
    monkeypatch.setattr(fc, "PENDING_FILE", str(tmp_path / "pending.json"), raising=True)
    assert fc.get_pending() == [], "前置条件：待审队列必须为空，否则测不出是否真的沉淀"
    dh = _auth(client, "doc", "Passw0rd2")
    client.post("/api/v1/qc/check",
                json={"report": "检查所见：右肺上叶见膜玻璃结节。\n诊断印象：右肺结节。",
                      "meta": {"modality": "胸部CT"}}, headers=dh)
    pending = fc.get_pending()
    assert len(pending) >= 1, "QC 质控后 R19 应沉淀进待审队列"
    assert any("R19" in p.get("rule_id", "") for p in pending), \
        f"沉淀的应是 R19 告警，实际：{[p.get('rule_id') for p in pending]}"


# ---------- Cookie 安全标志 ----------
def test_login_cookie_secure_follows_scheme(client):
    """Cookie 的 Secure 标志跟随实际协议：http 不带（否则浏览器不回传），
    HTTPS/反代带。2026-12-17 前写死 secure=False。"""
    def _set_cookie(headers=None):
        r = client.post("/api/v1/accounts/login",
                        json={"emp_id": "admin", "password": "Passw0rd1"},
                        headers=headers or {})
        return r.headers.get("set-cookie", "")

    assert "Secure" not in _set_cookie()
    assert "Secure" in _set_cookie({"X-Forwarded-Proto": "https"})


# ---------- 密码策略 ----------
def test_password_min_length_is_eight(client):
    ah = _auth(client, "admin", "Passw0rd1")
    r = client.post("/api/v1/accounts", json={"emp_id": "short", "password": "abc1234"},
                    headers=ah).json()
    assert r["ok"] is False and "8" in r["message"]