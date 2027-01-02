"""添加用户 API 回归（2027-01-02 新增「添加用户」界面配套）。

覆盖：
1. 管理员用 SPA 的 httpOnly Cookie 会话（无 Authorization 头）即可创建用户，
   并把 role / dept_id 落库；
2. 管理员创建其他用户不得覆盖自己的会话 Cookie（此前无条件 set_cookie，
   添加完一个医生，管理员自己的浏览器会话就被顶成那个新账号）；
3. 角色非法 → 拒绝；医生创建 → 403；
4. 首个账号（引导）仍然下发会话 Cookie（boot 流程不被改坏）。
"""
import os
import sys
import tempfile

_TMP = tempfile.mkdtemp(prefix="qc_adduser_")
_APPDATA = os.path.join(_TMP, "appdata")
os.makedirs(_APPDATA, exist_ok=True)
os.environ["QC_DB_OVERRIDE"] = os.path.join(_TMP, "adduser.db")
os.environ["QC_APPDATA"] = _APPDATA
os.environ["QC_API_SECRET"] = "adduser-test-secret"

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from conftest import set_test_db  # noqa: E402
from server import main  # noqa: E402

PWD = "Passw0rd1"


@pytest.fixture(scope="module")
def app_client():
    set_test_db(os.path.join(_TMP, "adduser.db"), _APPDATA)
    c = TestClient(main.app)
    boot = c.post("/api/v1/accounts",
                  json={"emp_id": "admin", "password": PWD, "name": "管理员"})
    assert boot.json()["ok"], boot.text
    assert boot.headers.get("set-cookie"), "首个账号引导应下发会话 Cookie"
    return c


def _user(c, emp_id):
    users = c.get("/api/v1/accounts").json()["data"]
    return next((x for x in users if x["emp_id"] == emp_id), None)


def test_admin_creates_user_with_role_and_dept_via_cookie(app_client):
    c = app_client
    # 建一个科室拿 id
    assert c.post("/api/v1/departments", json={"name": "放射科-添加用户"}).json()["ok"]
    depts = c.get("/api/v1/departments").json()["data"]
    dept_id = next(d["id"] for d in depts if d["name"] == "放射科-添加用户")

    r = c.post("/api/v1/accounts", json={
        "emp_id": "doc_t1", "password": "12345", "name": "测试医生",
        "role": "doctor", "dept_id": dept_id})
    d = r.json()
    assert d["ok"], d
    assert d["data"]["role"] == "doctor"
    assert r.headers.get("set-cookie") is None, "管理员添加用户不得下发新会话 Cookie"

    # 管理员会话仍是管理员本人（Cookie 没被顶成 doc_t1）
    me = c.get("/api/v1/accounts/me").json()["data"]
    assert me["emp_id"] == "admin" and me["role"] == "admin"

    u = _user(c, "doc_t1")
    assert u and u["role"] == "doctor" and u["dept_id"] == dept_id and u["name"] == "测试医生"

    # 新用户能用默认密码 12345 登录（独立客户端，避免影响管理员 cookie）
    c2 = TestClient(main.app)
    login = c2.post("/api/v1/accounts/login", json={"emp_id": "doc_t1", "password": "12345"})
    assert login.json()["ok"], login.text


def test_admin_can_create_admin(app_client):
    r = app_client.post("/api/v1/accounts", json={
        "emp_id": "admin2", "password": PWD, "name": "管理员二", "role": "admin"})
    assert r.json()["ok"], r.text
    assert _user(app_client, "admin2")["role"] == "admin"


def test_invalid_role_is_rejected(app_client):
    r = app_client.post("/api/v1/accounts", json={
        "emp_id": "badrole", "password": PWD, "role": "user"})
    d = r.json()
    assert d["ok"] is False and "角色" in d["message"], d
    assert _user(app_client, "badrole") is None


def test_doctor_cannot_create_user(app_client):
    c2 = TestClient(main.app)
    tok = c2.post("/api/v1/accounts/login",
                  json={"emp_id": "doc_t1", "password": "12345"}).json()["data"]["token"]
    r = c2.post("/api/v1/accounts", json={"emp_id": "x1", "password": PWD},
                headers={"Authorization": "Bearer " + tok})
    assert r.status_code == 403
