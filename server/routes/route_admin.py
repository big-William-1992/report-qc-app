"""
route_admin.py — 管理端（审计/授权/订单/错误报告/备份）（2026-09-30 路由拆分 S6b）

从 `server/main.py` 迁出，端点实现**逐字搬迁**（共 15 个）：

审计日志   GET  /api/v1/admin/audit-logs · /audit-logs/export
授权管理   GET  /api/v1/admin/license/status
           POST /api/v1/admin/license/deactivate · /license/extend
订单管理   GET  /api/v1/admin/orders · /orders/export
           POST /api/v1/admin/orders/create · /confirm · /cancel
错误报告   GET  /api/v1/admin/errors · /errors/export
备份恢复   GET  /api/v1/admin/backup/status
           POST /api/v1/admin/backup/run · /backup/restore
保留期清理 GET  /api/v1/admin/retention/preview   预览待删行数（只读，2026-12 合入）
           POST /api/v1/admin/retention/cleanup   按保留天数删除（等保项）

全部走 `require_admin`（除个别读接口用 `require_emp_local`）。
依赖均为共享模块：`server.models.Order`（订单状态机）、`src/backup`、
`src/error_reporter`、`src/license_utils` —— **本文件无自有模块级状态**。

## 2026-09-30 修复：订单域 5 个端点此前 100% 不可用

`orders` 的 list/create/confirm/cancel/export 都调用了 db 模块上一个
**并不存在的** get_session，而 `server/db.py` 只有 `SessionLocal` 与 `get_db` 生成器 →
每个请求都以 `AttributeError` 失败。因为该域**没有任何测试覆盖**，
这个缺陷一直存在（连同 main.py 里的 `/api/v1/export/data`，同一写法）。
现统一改为 `SessionLocal()`（本仓其余代码的写法）。
"""
from typing import Any, Dict

from fastapi import APIRouter, Depends, HTTPException, Query

from server.core import SessionLocal, _envelope
from server.security import require_admin


router = APIRouter(tags=["admin"])

@router.get("/api/v1/admin/audit-logs")
def audit_log_list(page: int = Query(1, ge=1), page_size: int = Query(50, ge=1, le=100),
                   action: str = "", emp_id: str = "",
                   start: str = "", end: str = "",
                   admin: str = Depends(require_admin)):
    """管理员查看操作审计日志（按时间倒序，支持按操作类型/工号/时间范围筛选）。"""
    from datetime import datetime as _dt
    from sqlalchemy import desc
    from server.models import AuditLog

    def _parse_dt(value: str):
        if not value:
            return None
        try:
            return _dt.fromisoformat(value)
        except Exception:
            raise HTTPException(400, "时间格式无效")

    start_dt = _parse_dt(start)
    end_dt = _parse_dt(end)

    sess = SessionLocal()
    try:
        q = sess.query(AuditLog)
        if action:
            q = q.filter(AuditLog.action == action)
        if emp_id:
            q = q.filter(AuditLog.emp_id == emp_id)
        if start_dt:
            q = q.filter(AuditLog.ts >= start_dt)
        if end_dt:
            q = q.filter(AuditLog.ts <= end_dt)
        q = q.order_by(desc(AuditLog.ts), desc(AuditLog.id))
        total = q.count()
        rows = q.offset((page - 1) * page_size).limit(page_size).all()
        items = [{"id": r.id, "ts": r.ts.isoformat() if r.ts else "",
                  "emp_id": r.emp_id, "action": r.action,
                  "detail": r.detail or "", "ip": r.ip or ""}
                 for r in rows]
        return _envelope(True, "OK", {
            "total": total, "items": items,
            "page": page, "page_size": page_size,
            "pages": (total + page_size - 1) // page_size,
        })
    finally:
        sess.close()




@router.get("/api/v1/admin/audit-logs/export")
def audit_log_export(format: str = "json", action: str = "",
                     emp_id: str = "", start: str = "", end: str = "",
                     admin: str = Depends(require_admin)):
    """批量导出审计日志（JSON/CSV），用于多台部署集中归档（P2 改造，2026-09-12）。

    参数：
      format: "json"（默认）或 "csv"
      action / emp_id / start / end: 同 audit-logs 端点
    返回：
      JSON: {"ok": true, "items": [...], "count": N}
      CSV:  text/csv 文件（Content-Disposition 触发下载）
    """
    import csv
    import io
    from datetime import datetime as _dt
    from sqlalchemy import desc
    from server.models import AuditLog
    from fastapi.responses import Response

    def _parse_dt(value: str):
        if not value:
            return None
        try:
            return _dt.fromisoformat(value)
        except Exception:
            raise HTTPException(400, "时间格式无效")

    start_dt = _parse_dt(start)
    end_dt = _parse_dt(end)

    sess = SessionLocal()
    try:
        q = sess.query(AuditLog)
        if action:
            q = q.filter(AuditLog.action == action)
        if emp_id:
            q = q.filter(AuditLog.emp_id == emp_id)
        if start_dt:
            q = q.filter(AuditLog.ts >= start_dt)
        if end_dt:
            q = q.filter(AuditLog.ts <= end_dt)
        q = q.order_by(desc(AuditLog.ts), desc(AuditLog.id))
        rows = q.all()

        items = [{"id": r.id, "ts": r.ts.isoformat() if r.ts else "",
                  "emp_id": r.emp_id, "action": r.action,
                  "detail": r.detail or "", "ip": r.ip or ""}
                 for r in rows]

        if format.lower() == "csv":
            buf = io.StringIO()
            w = csv.writer(buf)
            w.writerow(["id", "ts", "emp_id", "action", "detail", "ip"])
            for it in items:
                w.writerow([it["id"], it["ts"], it["emp_id"], it["action"],
                            it["detail"], it["ip"]])
            csv_content = buf.getvalue()
            return Response(
                content=csv_content,
                media_type="text/csv",
                headers={"Content-Disposition": f"attachment; filename=audit_log_{_dt.now().strftime('%Y%m%d')}.csv"})

        return _envelope(True, "OK", {"items": items, "count": len(items)})
    finally:
        sess.close()


# ── 授权管理 API（2026-09-12 商业化）──────────────────────────────────


@router.get("/api/v1/admin/license/status")
def license_status(admin: str = Depends(require_admin)):
    """查看授权状态：单机/浮动、座位数、试用期、剩余天数等。"""
    import license_utils as _lu
    return _envelope(True, "OK", _lu.get_license_info())


@router.post("/api/v1/admin/license/deactivate")
def license_deactivate(req: Dict[str, Any], admin: str = Depends(require_admin)):
    """吊销授权。单机模式清除本机激活；浮动模式移除指定机器心跳。"""
    import license_utils as _lu
    machine_id_str = (req.get("machine_id") or "").strip()
    result = _lu.deactivate(machine_id_str)
    if not result.get("ok"):
        raise HTTPException(500, result.get("message", "吊销失败"))
    return _envelope(True, "OK", result, "吊销成功")


@router.post("/api/v1/admin/license/extend")
def license_extend(req: Dict[str, Any], admin: str = Depends(require_admin)):
    """延长试用/授权天数。"""
    import license_utils as _lu
    days = int(req.get("days") or 0)
    reason = (req.get("reason") or "").strip()
    if days <= 0:
        raise HTTPException(400, "天数必须大于 0")
    result = _lu.extend_license(days, reason)
    if not result.get("ok"):
        raise HTTPException(400, result.get("message", "延长失败"))
    return _envelope(True, "OK", result, "延长成功")


# ── 订单管理 API（2026-09-12 商业化）──────────────────────────────────


@router.get("/api/v1/admin/orders")
def orders_list(status: str = "", limit: int = Query(100, ge=1, le=500),
                admin: str = Depends(require_admin)):
    """查询订单列表。"""
    from sqlalchemy import desc
    from server.models import Order
    db_s = SessionLocal()   # 2026-09-30 修复：db.get_session() 并不存在（见文件头说明）
    try:
        q = db_s.query(Order).order_by(desc(Order.created_at)).limit(limit)
        if status:
            q = q.filter(Order.status == status)
        rows = q.all()
        return _envelope(True, "OK", [
            {"id": r.id, "order_no": r.order_no, "product": r.product,
             "amount": r.amount, "customer_name": r.customer_name,
             "customer_contact": r.customer_contact, "department_id": r.department_id,
             "status": r.status, "paid_at": r.paid_at.isoformat() if r.paid_at else None,
             "created_at": r.created_at.isoformat() if r.created_at else None,
             "notes": r.notes or ""} for r in rows
        ])
    finally:
        db_s.close()


@router.post("/api/v1/admin/orders/create")
def orders_create(req: Dict[str, Any], admin: str = Depends(require_admin)):
    """创建订单（手动收款时记录）。"""
    from datetime import datetime
    from server.models import Order
    import uuid
    customer_name = (req.get("customer_name") or "").strip()
    if not customer_name:
        raise HTTPException(400, "缺少客户名称")
    amount = int(req.get("amount") or 59)
    order_no = f"ORD-{datetime.now().strftime('%Y%m%d')}-{uuid.uuid4().hex[:8]}"
    db_s = SessionLocal()   # 2026-09-30 修复：db.get_session() 并不存在（见文件头说明）
    try:
        o = Order(
            order_no=order_no,
            product=req.get("product", "年费授权"),
            amount=amount,
            customer_name=customer_name,
            customer_contact=req.get("customer_contact", ""),
            department_id=req.get("department_id", ""),
            notes=req.get("notes", ""),
        )
        db_s.add(o)
        db_s.commit()
        db_s.refresh(o)
        return _envelope(True, "OK", {
            "id": o.id, "order_no": o.order_no, "amount": o.amount,
            "customer_name": o.customer_name, "status": o.status,
            "created_at": o.created_at.isoformat() if o.created_at else None,
        }, "订单已创建")
    finally:
        db_s.close()


@router.post("/api/v1/admin/orders/confirm")
def orders_confirm(req: Dict[str, Any], admin: str = Depends(require_admin)):
    """确认收款（手动核销）。"""
    from datetime import datetime
    from server.models import Order
    order_no = (req.get("order_no") or "").strip()
    if not order_no:
        raise HTTPException(400, "缺少订单号")
    db_s = SessionLocal()   # 2026-09-30 修复：db.get_session() 并不存在（见文件头说明）
    try:
        o = db_s.query(Order).filter(Order.order_no == order_no).first()
        if not o:
            raise HTTPException(404, f"订单 {order_no} 不存在")
        if o.status != "pending":
            raise HTTPException(400, f"订单状态已是 {o.status}，不能重复确认")
        o.status = "paid"
        o.paid_at = datetime.now()
        if req.get("notes"):
            o.notes = (o.notes or "") + " | " + req["notes"]
        db_s.commit()
        return _envelope(True, "OK", {"order_no": o.order_no, "status": o.status},
                         "收款已确认")
    finally:
        db_s.close()


@router.post("/api/v1/admin/orders/cancel")
def orders_cancel(req: Dict[str, Any], admin: str = Depends(require_admin)):
    """取消订单或退款。"""
    from server.models import Order
    order_no = (req.get("order_no") or "").strip()
    if not order_no:
        raise HTTPException(400, "缺少订单号")
    new_status = (req.get("new_status") or "cancelled").strip()
    if new_status not in ("cancelled", "refunded"):
        raise HTTPException(400, "状态必须是 cancelled 或 refunded")
    db_s = SessionLocal()   # 2026-09-30 修复：db.get_session() 并不存在（见文件头说明）
    try:
        o = db_s.query(Order).filter(Order.order_no == order_no).first()
        if not o:
            raise HTTPException(404, f"订单 {order_no} 不存在")
        o.status = new_status
        db_s.commit()
        return _envelope(True, "OK", {"order_no": o.order_no, "status": o.status},
                         f"订单已{new_status}")
    finally:
        db_s.close()




@router.get("/api/v1/admin/orders/export")
def orders_export(format: str = "csv", admin: str = Depends(require_admin)):
    """导出订单记录为 CSV。"""
    import csv, io
    from datetime import datetime
    from sqlalchemy import desc
    from server.models import Order
    from fastapi.responses import Response
    db_s = SessionLocal()   # 2026-09-30 修复：db.get_session() 并不存在（见文件头说明）
    try:
        rows = db_s.query(Order).order_by(desc(Order.created_at)).all()
    finally:
        db_s.close()
    if format == "json":
        return _envelope(True, "OK", [
            {"order_no": r.order_no, "product": r.product, "amount": r.amount,
             "customer_name": r.customer_name, "customer_contact": r.customer_contact,
             "department_id": r.department_id, "status": r.status,
             "paid_at": r.paid_at.isoformat() if r.paid_at else None,
             "created_at": r.created_at.isoformat() if r.created_at else None,
             "notes": r.notes or ""} for r in rows
        ])
    # CSV
    output = io.StringIO()
    w = csv.writer(output)
    w.writerow(["订单号", "产品", "金额(元)", "客户名称", "联系方式", "科室", "状态", "收款时间", "创建时间", "备注"])
    for r in rows:
        w.writerow([r.order_no, r.product, r.amount, r.customer_name,
                    r.customer_contact, r.department_id, r.status,
                    r.paid_at.isoformat() if r.paid_at else "",
                    r.created_at.isoformat() if r.created_at else "", r.notes or ""])
    return Response(
        content=output.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f"attachment; filename=orders_{datetime.now().strftime('%Y%m%d')}.csv"})


# ── 用户反馈提交 API（2026-09-12 商业化）──────────────────────────────


@router.get("/api/v1/admin/errors")
def errors_list(limit: int = Query(50, ge=1, le=200),
                admin: str = Depends(require_admin)):
    """查看最近的错误报告。"""
    import error_reporter as _er
    return _envelope(True, "OK", {"reports": _er.get_recent_reports(limit), "stats": _er.get_stats()})


@router.get("/api/v1/admin/errors/export")
def errors_export(admin: str = Depends(require_admin)):
    """导出错误报告为 JSON。"""
    import error_reporter as _er
    return _envelope(True, "OK", _er.get_recent_reports(limit=500))


# ── 数据导出 API（2026-09-12 商业化：数据可移植性）──────────────────────────


@router.get("/api/v1/admin/backup/status")
def backup_status(admin: str = Depends(require_admin)):
    """查看备份状态：最近备份时间、保留策略、备份文件列表。"""
    import backup as _bk
    return _envelope(True, "OK", _bk.get_backup_status())


@router.post("/api/v1/admin/backup/run")
def backup_run_now(admin: str = Depends(require_admin)):
    """手动触发一次备份。"""
    import backup as _bk
    from server.deps import log_audit
    result = _bk.run_backup()
    ok = not result.get("errors")
    log_audit(admin, "backup_run",
              {"ok": ok, "files": len(result.get("files") or []),
               "errors": (result.get("errors") or [])[:5]}, "local")
    return _envelope(True, "OK", result, "备份完成")


@router.post("/api/v1/admin/backup/restore")
def backup_restore(req: Dict[str, Any], admin: str = Depends(require_admin)):
    """从指定备份文件恢复数据。

    ⚠️ 审计留痕在**恢复动作之后**写（2026-12-17 补）：`qc.db` 恢复是整库写回，
    `audit_log` 就在同一个库里 —— 恢复前的审计行会被备份里的旧数据覆盖，
    只有写回之后再记的那条才能证明「谁在何时恢复了哪份备份」。此前该端点
    完全不写审计，等于给了一条无痕回滚（连审计链本身都能一起回滚掉）的通道。
    """
    import backup as _bk
    from server import db as _db
    from server.deps import log_audit
    name = (req.get("name") or "").strip()
    if not name:
        raise HTTPException(400, "缺少备份文件名")
    result = _bk.restore_backup(name)
    ok = bool(result.get("ok"))
    # 整库被换掉后必须释放连接池：池里的空闲连接还握着**旧库文件的页缓存**，
    # 不 dispose 的话下面这条 audit 与后续请求都可能读到恢复前的数据
    # （Windows 上还会因为旧连接占着文件句柄导致后续写入失败）。
    if ok:
        try:
            _db.engine.dispose()
        except Exception:  # silent-except-ok: 释放失败的后果是读到旧数据，不应阻断恢复结果返回
            pass
    log_audit(admin, "backup_restored",
              {"name": name, "ok": ok,
               "errors": (result.get("errors") or [])[:5]}, "local")
    if not ok:
        raise HTTPException(500, f"恢复失败: {'; '.join(result.get('errors', []))}")
    return _envelope(True, "OK", result, "恢复完成")


# ─── 数据保留期清理（等保项，2026-12 合入）───────────────────────────────
# 等保要求「数据到期可清理」且操作留痕。三条约束：
#   1. preview 只读，先让操作人看到真实行数，避免误删；
#   2. cleanup 必须显式给天数，两项都为 0 时拒绝（防「空参数即清空」）；
#   3. **审计日志单独设下限**（2026-12-17 补）：清理会真的 DELETE audit_log 行，
#      而《网络安全法》第二十一条要求网络日志留存**不少于六个月**。此前上下限
#      两类数据共用 1~3650，管理员填 1 天就能把登录失败、改密、导出等审计记录
#      删到只剩今天，UI 与文档都没有任何提示 —— 属参数越界，不是误操作能兜住的。
_RETENTION_MIN_DAYS = 1
_RETENTION_MAX_DAYS = 3650
# 六个月按 30 天/月取 180 天（等保测评按自然月核对，180 已满足「不少于六个月」；
# 留 365 天默认值不动，下限只兜「填太小」）。样本库不适用——它不是日志。
_AUDIT_RETENTION_MIN_DAYS = 180


def _retention_cutoff(days: int, *, kind: str = "samples"):
    """把保留天数换算成截止时间；越界直接 400。

    kind="audit" 时套用更严的下限（日志留存 ≥6 个月），kind="samples" 用通用下限。
    """
    import datetime as _dt
    floor = _AUDIT_RETENTION_MIN_DAYS if kind == "audit" else _RETENTION_MIN_DAYS
    if days < floor or days > _RETENTION_MAX_DAYS:
        if kind == "audit" and 0 < days < floor:
            raise HTTPException(
                400,
                f"审计日志保留天数不得少于 {_AUDIT_RETENTION_MIN_DAYS} 天"
                f"（《网络安全法》要求日志留存不少于六个月，当前填的是 {days} 天）")
        raise HTTPException(400, f"保留天数需在 {floor}~{_RETENTION_MAX_DAYS} 之间")
    return _dt.datetime.now() - _dt.timedelta(days=days)


@router.get("/api/v1/admin/retention/preview")
def retention_preview(samples_days: int = 0, audit_days: int = 365,
                      admin: str = Depends(require_admin)):
    """预览清理规模（不删任何数据）。samples_days=0 表示不清理样本库。"""
    import sqlite3
    import samplelib
    from server.models import AuditLog
    out: Dict[str, Any] = {"samples_days": samples_days, "audit_days": audit_days,
                           "samples_to_delete": 0, "audit_to_delete": 0,
                           "audit_min_days": _AUDIT_RETENTION_MIN_DAYS}
    if samples_days > 0:
        cutoff = _retention_cutoff(samples_days)
        with sqlite3.connect(samplelib.db_path()) as conn:
            out["samples_to_delete"] = conn.execute(
                "SELECT COUNT(*) FROM samples WHERE ts < ?",
                (cutoff.strftime("%Y-%m-%dT%H:%M:%S"),)).fetchone()[0]
    if audit_days > 0:
        cutoff = _retention_cutoff(audit_days, kind="audit")
        sess = SessionLocal()
        try:
            out["audit_to_delete"] = sess.query(AuditLog).filter(
                AuditLog.ts < cutoff).count()
        finally:
            sess.close()
    return _envelope(True, "OK", out)


@router.post("/api/v1/admin/retention/cleanup")
def retention_cleanup(req: Dict[str, Any], admin: str = Depends(require_admin)):
    """删除超出保留期的样本与审计日志。必须显式传天数；两者都为 0 时拒绝。

    body: {"samples_days": 730, "audit_days": 365}
    返回实际删除行数（清理动作本身也会写一条 audit_log 留痕）。

    ⚠️ `audit_days` 有硬下限 180 天（见 `_AUDIT_RETENTION_MIN_DAYS`）：小于它会
    被 400 拒绝，而不是"尽力而为"。`0` 仍表示「本次不清理审计日志」。
    """
    import sqlite3
    import samplelib
    from server.deps import log_audit
    from server.models import AuditLog
    try:
        samples_days = int(req.get("samples_days") or 0)
        audit_days = int(req.get("audit_days") or 0)
    except (TypeError, ValueError):
        raise HTTPException(400, "samples_days / audit_days 必须是整数")
    if samples_days <= 0 and audit_days <= 0:
        raise HTTPException(400, "至少指定一项保留天数（0 表示不清理该项）")
    # ⚠️ 两个天数必须**先全部校验，再动删除**（2026-12-17 修）。
    # 此前校验写在各自分支里：`{"samples_days": 30, "audit_days": 1}` 会先把样本删掉，
    # 再在审计分支抛 400 —— 调用方收到"参数错误"，数据却已经没了。
    samples_cutoff = _retention_cutoff(samples_days) if samples_days > 0 else None
    audit_cutoff = (_retention_cutoff(audit_days, kind="audit")
                    if audit_days > 0 else None)
    deleted_samples = deleted_audit = 0
    if samples_cutoff is not None:
        cutoff_s = samples_cutoff.strftime("%Y-%m-%dT%H:%M:%S")
        with sqlite3.connect(samplelib.db_path()) as conn:
            deleted_samples = conn.execute(
                "SELECT COUNT(*) FROM samples WHERE ts < ?", (cutoff_s,)).fetchone()[0]
            conn.execute("DELETE FROM samples WHERE ts < ?", (cutoff_s,))
            conn.commit()
    if audit_cutoff is not None:
        cutoff = audit_cutoff
        sess = SessionLocal()
        try:
            deleted_audit = sess.query(AuditLog).filter(
                AuditLog.ts < cutoff).delete(synchronize_session=False)
            sess.commit()
        finally:
            sess.close()
    log_audit(admin, "retention_cleanup",
              {"samples_days": samples_days, "audit_days": audit_days,
               "deleted_samples": deleted_samples, "deleted_audit": deleted_audit},
              "local")
    return _envelope(True, "OK",
                     {"deleted_samples": deleted_samples, "deleted_audit": deleted_audit},
                     f"已清理样本 {deleted_samples} 条、审计日志 {deleted_audit} 条")

