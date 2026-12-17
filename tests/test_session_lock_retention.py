#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""无操作自动锁定 + 数据保留期清理（2026-12 等保项）。

覆盖：
1. 解锁登录（unlock=true）：密码错误**不计入**登录失败次数，正常登录仍计入；
2. 保留期预览只读不删；
3. 保留期清理只删早于截止日期的行，且审计本身留痕；
4. 清理参数拒绝「两项都为 0」与越界天数；
5. 非管理员访问 403；
6. 前端 bundle 接线（锁定模态 / 计时器 / 设置项）。

隔离：QC_DB_OVERRIDE + QC_APPDATA 指向临时目录，样本库就是同一个 qc.db。
"""
import os
import sqlite3
import sys
import tempfile

_TMP = tempfile.mkdtemp(prefix="qc_lock_ret_")
_APPDATA = os.path.join(_TMP, "appdata")
os.makedirs(_APPDATA, exist_ok=True)
_DB = os.path.join(_TMP, "lockret.db")
os.environ["QC_DB_OVERRIDE"] = _DB
os.environ["QC_APPDATA"] = _APPDATA
os.environ["QC_API_SECRET"] = "lock-ret-test-secret"

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(_ROOT, "src"))
sys.path.insert(0, _ROOT)

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from conftest import set_test_db  # noqa: E402
from server import main, deps  # noqa: E402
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
    # TestClient 的 host 是 "testclient"，不走 127.0.0.1 的 X-Emp-Id 兜底，必须用 Bearer
    c.post("/api/v1/accounts",
           json={"emp_id": "doc01", "password": "Passw0rd1", "name": "医"},
           headers={"Authorization": "Bearer " + boot["data"]["token"]})
    return c


def _tok(c, emp="admin"):
    return {"Authorization": "Bearer " + c.post(
        "/api/v1/accounts/login",
        json={"emp_id": emp, "password": "Passw0rd1"}).json()["data"]["token"]}


# ---------------------------- 自动锁定 / 解锁 ----------------------------

def test_unlock_wrong_password_not_counted(client):
    """解锁时密码错误只提示，不占用登录失败配额。"""
    deps._LOGIN_FAIL.clear()
    r = client.post("/api/v1/accounts/login",
                    json={"emp_id": "doc01", "password": "wrong-pass", "unlock": True})
    d = r.json()
    assert d["ok"] is False and "密码" in d["message"]
    assert not deps._LOGIN_FAIL.get("doc01"), "解锁失败不应计入登录失败次数"


def test_unlock_success_reissues_cookie(client):
    r = client.post("/api/v1/accounts/login",
                    json={"emp_id": "doc01", "password": "Passw0rd1", "unlock": True})
    d = r.json()
    assert d["ok"] is True
    assert d["data"]["emp_id"] == "doc01"
    from server.security import COOKIE_NAME
    assert COOKIE_NAME in r.headers.get("set-cookie", "")


def test_normal_login_failure_still_counted(client):
    """对照：普通登录失败仍然累计（不能因为解锁模式放宽了攻防口径）。"""
    deps._LOGIN_FAIL.clear()
    client.post("/api/v1/accounts/login",
                json={"emp_id": "doc01", "password": "wrong-pass"})
    assert deps._LOGIN_FAIL.get("doc01", [0])[0] == 1
    deps._LOGIN_FAIL.clear()


# ---------------------------- 保留期清理 ----------------------------

def _seed_sample(ts: str):
    """直接写一行样本（绕过业务接口，只为构造历史数据）。"""
    samplelib.init_db(_DB)
    with sqlite3.connect(_DB) as conn:
        conn.execute(
            "INSERT INTO samples (ts, patient, report_text, findings_json, scores_json, user_id)"
            " VALUES (?,?,?,?,?,?)",
            (ts, "张三", "右肺上叶结节", "[]", "{}", "doc01"))
        conn.commit()


def _sample_count():
    with sqlite3.connect(_DB) as conn:
        return conn.execute("SELECT COUNT(*) FROM samples").fetchone()[0]


def _seed_audit(days_ago: int, n: int = 1):
    import datetime
    from server.models import AuditLog
    sess = deps.SessionLocal() if hasattr(deps, "SessionLocal") else main.SessionLocal()
    ts = datetime.datetime.now() - datetime.timedelta(days=days_ago)
    try:
        for _ in range(n):
            sess.add(AuditLog(ts=ts, emp_id="doc01", action="seed", detail="", ip=""))
        sess.commit()
    finally:
        sess.close()


def _audit_count(_filter=None):
    from server.models import AuditLog
    sess = main.SessionLocal()
    try:
        q = sess.query(AuditLog)
        if _filter:
            q = q.filter(_filter)
        return q.count()
    finally:
        sess.close()


def test_preview_is_read_only(client):
    """预览不能删任何东西——管理员点「预览」是安全的。"""
    _seed_sample("2020-01-01T08:00:00")
    # 先取 token：登录本身会写 login_success 审计行，必须在计数前完成
    headers = _tok(client)
    before = _sample_count()
    audit_before = _audit_count()
    r = client.get("/api/v1/admin/retention/preview?samples_days=30&audit_days=365",
                   headers=headers)
    d = r.json()
    assert d["ok"] is True
    assert d["data"]["samples_to_delete"] >= 1
    assert d["data"]["audit_min_days"] == 180, "预览必须回传审计下限，供前端提示"
    assert _sample_count() == before, "预览不得删除样本"
    assert _audit_count() == audit_before, "预览不得删除审计日志"


def test_cleanup_deletes_only_old_rows(client):
    """清理只删早于截止日期的行；新数据必须留下。"""
    samplelib.init_db(_DB)
    with sqlite3.connect(_DB) as conn:
        conn.execute("DELETE FROM samples")
        conn.commit()
    _seed_sample("2020-01-01T08:00:00")   # 老数据 → 应删
    _seed_sample("2099-01-01T08:00:00")   # 未来时间戳 → 应留（等价于"昨天刚质控"）
    old_audit_before = _audit_count()
    _seed_audit(days_ago=800, n=3)        # 老审计 → 应删（保留 365 天）

    r = client.post("/api/v1/admin/retention/cleanup",
                    json={"samples_days": 30, "audit_days": 365},
                    headers=_tok(client))
    d = r.json()
    assert d["ok"] is True
    assert d["data"]["deleted_samples"] == 1
    assert d["data"]["deleted_audit"] >= 3
    assert _sample_count() == 1, "新样本不应被清理"
    # 清理动作本身要留痕（审计日志里必须能查到 retention_cleanup）
    from server.models import AuditLog
    assert _audit_count(AuditLog.action == "retention_cleanup") >= 1


def test_cleanup_rejects_all_zero(client):
    r = client.post("/api/v1/admin/retention/cleanup",
                    json={"samples_days": 0, "audit_days": 0},
                    headers=_tok(client))
    assert r.status_code == 400


def test_cleanup_rejects_out_of_range(client):
    r = client.post("/api/v1/admin/retention/cleanup",
                    json={"samples_days": 99999, "audit_days": 365},
                    headers=_tok(client))
    assert r.status_code == 400


def test_cleanup_rejects_audit_retention_below_six_months(client):
    """审计日志保留不足 180 天必须 400——《网络安全法》要求留存不少于六个月。

    真实缺口（2026-12-17 发现）：`_RETENTION_MIN_DAYS = 1` 对样本与审计共用，
    管理员填 1 天就能把 `login_failed` / `password_reset` / `user_deleted`
    全删掉，UI 与文档都没有任何提示。
    """
    r = client.post("/api/v1/admin/retention/cleanup",
                    json={"samples_days": 0, "audit_days": 1},
                    headers=_tok(client))
    assert r.status_code == 400, r.text
    assert "180" in r.text or "六个月" in r.text, f"拒绝理由要讲清楚：{r.text}"

    # 0 表示「本次不清理审计日志」，不能被下限误伤
    r0 = client.post("/api/v1/admin/retention/cleanup",
                     json={"samples_days": 0, "audit_days": 0},
                     headers=_tok(client))
    assert r0.status_code == 400, "两项都为 0 仍应拒绝（另一条约束）"


def test_cleanup_validates_before_deleting_anything(client):
    """参数非法时不得留下「删了一半」的状态。

    真实缺口（2026-12-17 发现）：校验写在各自分支里，`{"samples_days": 30,
    "audit_days": 1}` 会**先删样本**再在审计分支抛 400 —— 调用方收到「参数错误」，
    数据却已经没了。
    """
    samplelib.init_db(_DB)
    with sqlite3.connect(_DB) as conn:
        conn.execute("DELETE FROM samples")
        conn.commit()
    _seed_sample("2020-01-01T08:00:00")
    before = _sample_count()
    r = client.post("/api/v1/admin/retention/cleanup",
                    json={"samples_days": 30, "audit_days": 1},   # 审计越界
                    headers=_tok(client))
    assert r.status_code == 400
    assert _sample_count() == before, "参数校验必须先于任何删除动作"


def test_cleanup_requires_admin(client):
    r = client.post("/api/v1/admin/retention/cleanup",
                    json={"samples_days": 30, "audit_days": 365},
                    headers=_tok(client, "doc01"))
    assert r.status_code == 403


# ---------------------------- 前端接线 ----------------------------

def test_bundle_idle_lock_wiring():
    text = open(_BUNDLE, encoding="utf-8").read()
    assert 'id="lockModal"' in open(
        os.path.join(_ROOT, "web", "static", "index.html"), encoding="utf-8").read()
    assert "function lockSession()" in text
    assert "function unlockSession()" in text
    assert "setTimeout(lockSession," in text, "缺少无操作超时计时器"
    assert "idle_lock_min" in text, "缺少可配置锁定分钟数"
    assert "unlock: true" in text, "解锁登录必须走 unlock 模式（不计失败次数）"
    assert "visibilitychange" in text, "休眠/切回窗口时必须重新检查锁定态"


def test_bundle_retention_wiring():
    text = open(_BUNDLE, encoding="utf-8").read()
    assert "previewRetention" in text
    assert "runRetentionCleanup" in text
    assert "/api/v1/admin/retention/preview" in text
    assert "/api/v1/admin/retention/cleanup" in text
    # 前端必须先挡一次 —— 否则用户填 1 天点执行，样本已删、审计才 400
    assert "AUDIT_RETENTION_MIN_DAYS" in text, "前端缺审计日志下限常量"
    assert "_retentionAuditGuard" in text, "前端缺审计下限校验"
    html = open(os.path.join(_ROOT, "web", "static", "index.html"), encoding="utf-8").read()
    assert 'id="setRetainAudit"' in html
    assert 'min="180"' in html, "审计日志输入框的下限必须是 180（与后端一致）"


# ---------------------------- 健康检查 DB 探测 ----------------------------

def test_health_reports_db_connected(client):
    """/health 的 db 字段必须是真实探测结果。

    回归：get_db() 是 FastAPI 依赖生成器（yield 型），此前被当成上下文管理器
    `with get_db() as sess` 使用，必然抛 TypeError——健康检查的数据库探测
    从来没真正跑过，永远返回 "error: TypeError"。
    """
    d = client.get("/api/v1/health").json()
    assert d["ok"] is True
    assert d["data"]["db"] == "connected", f"DB 探测失效：{d['data']['db']}"
    assert d["data"]["status"] == "up"