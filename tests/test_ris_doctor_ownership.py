#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""RIS / PACS 报告医师归属（2026-12）。

背景：宣传的是「责任到人」，但 RIS 直连场景下样本一律记 "ris-poll"、
推送接口一律记 "push-api"，医生排行里这些报告全是黑户。

覆盖：
1. accounts.resolve_emp_id：按工号精确匹配 → 按姓名唯一匹配 → 否则空串（重名不猜）
2. RIS 字段解析：SQL 返回 report_doctor/reviewer 列时能带出来，缺列不报错
3. POST /samples 的 report_doctor：服务端解析后归属，**不能由客户端直接指定他人**
4. PACS 推送带 report_doctor → 样本归属到该医生；解析不出仍记 push-api
5. 前端：预览表显示报告医师列与「已归属 / 未匹配工号」标记
"""
import os
import sys
import tempfile

_TMP = tempfile.mkdtemp(prefix="qc_ris_owner_")
_APPDATA = os.path.join(_TMP, "appdata")
os.makedirs(_APPDATA, exist_ok=True)
_DB = os.path.join(_TMP, "owner.db")
os.environ["QC_DB_OVERRIDE"] = _DB
os.environ["QC_APPDATA"] = _APPDATA
os.environ["QC_API_SECRET"] = "ris-owner-test-secret"
os.environ["PUSH_API_KEY"] = "push-test-key"

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(_ROOT, "src"))
sys.path.insert(0, _ROOT)

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from conftest import set_test_db  # noqa: E402
from server import main  # noqa: E402
import accounts  # noqa: E402
import ris  # noqa: E402
import samplelib  # noqa: E402

_BUNDLE = os.path.join(_ROOT, "web", "static", "js", "app.bundle.js")


@pytest.fixture(scope="module")
def client():
    if os.path.exists(_DB):
        os.remove(_DB)
    set_test_db(_DB, _APPDATA)
    c = TestClient(main.app)
    boot = c.post("/api/v1/accounts",
                  json={"emp_id": "admin", "password": "Passw0rd1", "name": "管"}).json()
    h = {"Authorization": "Bearer " + boot["data"]["token"]}
    # 两个医生：0559（王医生）和 0601（李医生）；再造一个同名「王医生」验证重名不猜
    c.post("/api/v1/accounts", json={"emp_id": "0559", "password": "Passw0rd1",
                                     "name": "王医生"}, headers=h)
    c.post("/api/v1/accounts", json={"emp_id": "0601", "password": "Passw0rd1",
                                     "name": "李医生"}, headers=h)
    return c


def _h(c):
    tok = c.post("/api/v1/accounts/login",
                 json={"emp_id": "admin", "password": "Passw0rd1"}).json()["data"]["token"]
    return {"Authorization": "Bearer " + tok}


# ---------------------------- 工号解析 ----------------------------

def test_resolve_by_emp_id(client):
    assert accounts.resolve_emp_id("0559") == "0559"


def test_resolve_by_unique_name(client):
    assert accounts.resolve_emp_id("李医生") == "0601"


def test_resolve_unknown_returns_empty(client):
    assert accounts.resolve_emp_id("不存在的张医生") == ""
    assert accounts.resolve_emp_id("") == ""


def test_resolve_duplicate_name_not_guessed(client):
    """同名两人时不能随便挑一个——宁可返回空串由调用方回落。"""
    h = _h(client)
    client.post("/api/v1/accounts", json={"emp_id": "0702", "password": "Passw0rd1",
                                          "name": "李医生"}, headers=h)
    assert accounts.resolve_emp_id("李医生") == "", "重名必须返回空串，不得臆测"


# ---------------------------- RIS 字段解析 ----------------------------

def test_std_fields_include_doctor():
    assert "report_doctor" in ris.STD_FIELDS
    assert "reviewer" in ris.STD_FIELDS


def test_fetch_reports_tolerates_missing_doctor_column(monkeypatch):
    """院内 SQL 不返回报告医师列时照常工作（缺列填空串）。"""
    class _Cur:
        description = [("REPORT_TEXT",), ("PATIENT",)]
        def execute(self, sql): pass
        def fetchmany(self, n):
            return [("右肺上叶结节", "张三")]
    class _Conn:
        def cursor(self): return _Cur()
        def close(self): pass
    monkeypatch.setattr(ris, "_connect", lambda cfg: _Conn())
    monkeypatch.setattr(ris, "_apply_query_timeout", lambda conn, t: None)
    out = ris.fetch_reports({"query": "SELECT 1", "db_type": "sqlite"}, limit=10)
    assert out and out[0]["report_doctor"] == ""
    assert out[0]["reviewer"] == ""


# ---------------------------- 样本入库归属 ----------------------------

def test_sample_owner_resolved_by_doctor(client):
    h = _h(client)
    r = client.post("/api/v1/samples", headers=h, json={
        "report": "检查所见：右肺上叶见结节。\n诊断印象：右肺上叶结节。",
        "meta": {"patient": "张三", "applied_site": "胸部"},
        "report_doctor": "0559",
    })
    sid = r.json()["data"]["id"]
    assert samplelib.get_sample(sid)["user_id"] == "0559"


def test_sample_owner_client_cannot_forge(client):
    """客户端传别人的工号不会直接被采信。

    TestClient 的 host 是 "testclient"（非本机），走远程分支：user_id 强制等于
    鉴权工号 admin。此时 body 里的 user_id=0601 和解析不出的 report_doctor
    都必须无效——样本仍记在 admin 名下，不能把归属刷成别人。
    """
    h = _h(client)
    r = client.post("/api/v1/samples", headers=h, json={
        "report": "检查所见：右肺上叶见结节。\n诊断印象：右肺上叶结节。",
        "meta": {"patient": "李四", "applied_site": "胸部"},
        "user_id": "0601",            # 想记到李医生名下（必须无效）
        "report_doctor": "查无此人",   # 解析不出（必须不采信）
    })
    sid = r.json()["data"]["id"]
    assert samplelib.get_sample(sid)["user_id"] == "admin", \
        "远程请求的归属必须锁定为鉴权工号，不得由 body 篡改"


# ---------------------------- PACS 推送归属 ----------------------------

def test_push_owner_resolved(client):
    r = client.post("/api/v1/push/report",
                    headers={"X-API-Key": "push-test-key"},
                    json={"report_text": "检查所见：右肺上叶结节。\n诊断印象：右肺上叶结节。",
                          "patient": "王五", "modality": "CT",
                          "report_doctor": "0601"})
    assert r.json()["ok"] is True
    row = samplelib.list_samples_full(user_id="0601")
    assert any("右肺上叶" in (x.get("report_text") or "") for x in row)


def test_push_owner_falls_back_when_unresolved(client):
    r = client.post("/api/v1/push/report",
                    headers={"X-API-Key": "push-test-key"},
                    json={"report_text": "检查所见：右肺下叶结节。\n诊断印象：右肺下叶结节。",
                          "patient": "赵六", "modality": "CT",
                          "report_doctor": "不存在的医生"})
    assert r.json()["ok"] is True
    row = samplelib.list_samples_full(user_id="push-api")
    assert any("右肺下叶" in (x.get("report_text") or "") for x in row)


# ---------------------------- 前端 ----------------------------

def test_frontend_ris_doctor_column():
    text = open(_BUNDLE, encoding="utf-8").read()
    assert "_renderRisDoctor" in text
    assert "未匹配工号" in text and "已归属" in text
    assert "report_doctor" in text
    assert "colspan=\"7\"" in text, "预览表新增报告医师列后空态列数需同步"