#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""订单管理 + 全量数据导出（2026-12）。

回归背景：这 6 个端点原本都在调 `db.get_session()`——而 `server/db.py` 里
只有 `get_db()`（FastAPI 依赖生成器）和 `SessionLocal`，**没有 get_session**。
也就是说订单列表/创建/确认/取消/导出 与 /export/data 全部一调就 AttributeError，
且此前没有任何测试覆盖到。

覆盖：
1. 订单：创建 → 列表 → 确认 → 取消（完整状态流转）
2. 订单 CSV 导出
3. /export/data 返回结构完整（samples/queue/settings）
4. 权限：非管理员访问订单/导出接口 403
5. 源码守卫：server/ 下不得再出现 db.get_session（防回退）
"""
import os
import re
import sys
import tempfile

_TMP = tempfile.mkdtemp(prefix="qc_orders_")
_APPDATA = os.path.join(_TMP, "appdata")
os.makedirs(_APPDATA, exist_ok=True)
_DB = os.path.join(_TMP, "orders.db")
os.environ["QC_DB_OVERRIDE"] = _DB
os.environ["QC_APPDATA"] = _APPDATA
os.environ["QC_API_SECRET"] = "orders-test-secret"

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(_ROOT, "src"))
sys.path.insert(0, _ROOT)

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from conftest import set_test_db  # noqa: E402
from server import main  # noqa: E402


@pytest.fixture(scope="module")
def client():
    if os.path.exists(_DB):
        os.remove(_DB)
    set_test_db(_DB, _APPDATA)
    c = TestClient(main.app)
    boot = c.post("/api/v1/accounts",
                  json={"emp_id": "admin", "password": "Passw0rd1", "name": "管"}).json()
    h = {"Authorization": "Bearer " + boot["data"]["token"]}
    c.post("/api/v1/accounts", json={"emp_id": "doc01", "password": "Passw0rd1",
                                     "name": "医"}, headers=h)
    return c


def _tok(c, emp="admin"):
    return {"Authorization": "Bearer " + c.post(
        "/api/v1/accounts/login",
        json={"emp_id": emp, "password": "Passw0rd1"}).json()["data"]["token"]}


def test_order_create_and_list(client):
    h = _tok(client)
    r = client.post("/api/v1/admin/orders/create", headers=h,
                    json={"customer_name": "测试医院", "amount": 99})
    d = r.json()
    assert d["ok"] is True, d
    order_no = d["data"]["order_no"]
    assert order_no.startswith("ORD-")

    lst = client.get("/api/v1/admin/orders", headers=h).json()
    assert lst["ok"] is True
    assert any(o["order_no"] == order_no for o in lst["data"])


def test_order_confirm_then_cancel(client):
    h = _tok(client)
    order_no = client.post("/api/v1/admin/orders/create", headers=h,
                           json={"customer_name": "确认测试", "amount": 59}
                           ).json()["data"]["order_no"]

    ok = client.post("/api/v1/admin/orders/confirm", headers=h,
                     json={"order_no": order_no}).json()
    assert ok["ok"] is True, ok

    res = client.post("/api/v1/admin/orders/cancel", headers=h,
                      json={"order_no": order_no, "new_status": "cancelled"}).json()
    assert res["ok"] is True, res


def test_order_status_rejects_bad_value(client):
    h = _tok(client)
    order_no = client.post("/api/v1/admin/orders/create", headers=h,
                           json={"customer_name": "非法状态", "amount": 59}
                           ).json()["data"]["order_no"]
    r = client.post("/api/v1/admin/orders/cancel", headers=h,
                    json={"order_no": order_no, "new_status": "shipped"})
    assert r.status_code == 400


def test_order_export_csv(client):
    h = _tok(client)
    client.post("/api/v1/admin/orders/create", headers=h,
                json={"customer_name": "导出测试", "amount": 59})
    r = client.get("/api/v1/admin/orders/export?format=csv", headers=h)
    assert r.status_code == 200
    assert "csv" in r.headers.get("content-type", "")


def test_export_data_structure(client):
    """全量导出：结构完整且不因 get_session 缺失而 500。

    注意：该端点是**文件下载**，直接返回裸 JSON 对象（不是 _envelope 包裹），
    字段为 exported_at / version / samples / queue / settings。
    """
    h = _tok(client)
    r = client.get("/api/v1/export/data", headers=h)
    assert r.status_code == 200, r.text[:200]
    d = r.json()
    assert set(("exported_at", "version", "samples", "queue", "settings")) <= set(d.keys())


def test_orders_require_admin(client):
    h = _tok(client, "doc01")
    assert client.get("/api/v1/admin/orders", headers=h).status_code == 403


def test_export_data_is_scoped_to_caller(client):
    """数据导出按 _scope_user_id 隔离（2026-09-30 修跨用户 PHI 越权）。

    普通医生可导出**本人**数据（迁移/备份用途），但绝不能拿到别人的。
    这里只断言「不 5xx」——真正的内容隔离由
    test_data_isolation_and_path_safety.py 覆盖。
    """
    h = _tok(client, "doc01")
    r = client.get("/api/v1/export/data", headers=h)
    assert r.status_code == 200, r.text[:200]


def test_no_db_get_session_in_source():
    """源码守卫：db.get_session 不存在于 server/db.py，出现即崩（防回退）。"""
    offenders = []
    for root, _dirs, files in os.walk(os.path.join(_ROOT, "server")):
        for f in files:
            if not f.endswith(".py"):
                continue
            p = os.path.join(root, f)
            for i, line in enumerate(open(p, encoding="utf-8"), 1):
                # 只看**代码**部分：注释/字符串里提到函数名是说明修复原因，不是调用。
                # 因此先砍掉行尾注释，再按调用形式（`xxx.get_session(`）匹配。
                code = line.split("#", 1)[0]
                if re.search(r"\b(?:\w+\.)?get_session\s*\(", code):
                    offenders.append(f"{os.path.relpath(p, _ROOT)}:{i}")
    assert not offenders, "db.get_session 不存在，会 AttributeError：\n" + "\n".join(offenders)