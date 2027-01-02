"""
server/models.py — SQLAlchemy ORM 模型（多用户 / 科室自托管）
===========================================================
实体关系：
- Department（科室）1──* User（用户/账号）
- Department 1──* Sample（样本归属科室）
- User 1──* Sample（样本归属质控责任人）
- User 1──* QueueItem（待质控队列项归属提交人）
- Setting 既可是全局（user_id=NULL）也可是用户级（user_id 指向用户）

说明：samples 表字段刻意对齐原 src/samplelib.py 的 SQLite 结构，
迁移时旧逻辑可平滑接入；新增 dept_id 实现科室级数据归属。
"""
import datetime

from sqlalchemy import (
    Column, Integer, String, Text, DateTime, ForeignKey, Index, UniqueConstraint, Boolean, Float,
)
from sqlalchemy.orm import relationship
from server.db import Base


class Department(Base):
    __tablename__ = "departments"
    id = Column(Integer, primary_key=True)
    name = Column(String(120), unique=True, nullable=False, comment="科室名，唯一")
    created_at = Column(DateTime, default=datetime.datetime.now)


class User(Base):
    __tablename__ = "users"
    id = Column(Integer, primary_key=True)
    emp_id = Column(String(64), unique=True, nullable=False, comment="工号，登录名")
    name = Column(String(120), default="")
    pwd_hash = Column(String(256), nullable=False)
    salt = Column(String(64), nullable=False)
    role = Column(String(20), default="doctor", comment="admin | doctor")
    dept_id = Column(Integer, ForeignKey("departments.id"), nullable=True, comment="所属科室")
    disabled = Column(Boolean, default=False, comment="停用账号（离职/冻结），停用后禁止登录")
    created_at = Column(DateTime, default=datetime.datetime.now)
    department = relationship("Department")

    __table_args__ = (Index("ix_users_emp_id", "emp_id"),)


class Sample(Base):
    __tablename__ = "samples"
    id = Column(Integer, primary_key=True)
    ts = Column(String(32), nullable=False, comment="采集时间 ISO")
    patient = Column(String(120))
    gender = Column(String(16))
    age = Column(String(16))
    modality = Column(String(64))
    applied_site = Column(String(120), comment="检查部位")
    laterality = Column(String(32), comment="侧别")
    user_id = Column(String(64), nullable=True, comment="质控责任人（工号，与 samplelib 一致；2026-08-18 由 Integer FK 修正）")
    dept_id = Column(String(64), nullable=True, comment="归属科室（samplelib 原生层为 TEXT，2026-08-18 统一声明）")
    report_text = Column(Text)
    findings_json = Column(Text, comment="质控发现（JSON 数组）")
    scores_json = Column(Text, comment="四维评分（JSON）")
    # 2027-01-02：录入来源与 OCR 置信度（OCR 来源可追溯，避免 OCR 错字被当成报告错误）
    source = Column(String(32), nullable=True, default="", comment="录入来源：manual|paste|clipboard|ocr_screen|ocr_file|pacs")
    ocr_confidence = Column(Float, nullable=True, comment="OCR 整体平均置信度（0-1；非 OCR 来源为空）")
    created_at = Column(DateTime, default=datetime.datetime.now)


class QueueItem(Base):
    __tablename__ = "queue"
    id = Column(Integer, primary_key=True)
    report_text = Column(Text)
    meta_json = Column(Text, comment="病人信息/检查类型等（JSON）")
    status = Column(String(20), default="pending", comment="pending | done")
    user_id = Column(Integer, ForeignKey("users.id"), nullable=True, comment="提交人")
    report_hash = Column(String(32), unique=True, nullable=True,
                         comment="正文去重指纹（MD5，数据库层防并发重复入队，2026-08-18）")
    created_at = Column(DateTime, default=datetime.datetime.now)


class Setting(Base):
    __tablename__ = "settings"
    id = Column(Integer, primary_key=True)
    # 2026-08-18 D13 修复：key 单列 unique 与「NULL=全局 / 非 NULL=用户级覆盖」设计冲突
    # （同一 key 无法同时存在全局与用户级两条记录）→ 改 (key, user_id) 复合唯一。
    key = Column(String(120), nullable=False, comment="设置键")
    value_json = Column(Text, comment="设置值（JSON）")
    user_id = Column(Integer, ForeignKey("users.id"), nullable=True,
                    comment="NULL=全局设置；非 NULL=用户级覆盖")
    __table_args__ = (UniqueConstraint("key", "user_id", name="ux_settings_key_user"),)


class Order(Base):
    """订单记录（2026-09-12 商业化）：手动/扫码收款，状态跟踪。"""
    __tablename__ = "orders"
    id = Column(Integer, primary_key=True, autoincrement=True)
    order_no = Column(String(32), unique=True, nullable=False, comment="订单号 ORD-YYYYMMDD-XXXX")
    product = Column(String(64), nullable=False, default="年费授权", comment="产品名称")
    amount = Column(Integer, nullable=False, default=59, comment="金额（元）")
    customer_name = Column(String(120), nullable=False, comment="客户名称")
    customer_contact = Column(String(120), nullable=True, comment="联系方式")
    department_id = Column(String(120), nullable=True, comment="科室/机构标识")
    status = Column(String(20), nullable=False, default="pending",
                    comment="pending | paid | cancelled | refunded")
    paid_at = Column(DateTime, nullable=True, comment="确认收款时间")
    created_at = Column(DateTime, default=datetime.datetime.now)
    notes = Column(Text, nullable=True, comment="备注")
    __table_args__ = (
        Index("ix_orders_status", "status"),
        Index("ix_orders_created_at", "created_at"),
    )


class AuditLog(Base):
    """审计日志（2026-09-09）：记录敏感操作，供管理员事后审查。"""
    __tablename__ = "audit_log"
    id = Column(Integer, primary_key=True, autoincrement=True)
    ts = Column(DateTime, default=datetime.datetime.now, nullable=False)
    emp_id = Column(String(64), nullable=False)
    action = Column(String(64), nullable=False, comment="操作类型：login_success / login_failed / account_created / password_reset / ...")
    detail = Column(Text, nullable=True)
    ip = Column(String(64), nullable=True)
    __table_args__ = (
        Index("ix_audit_action", "action"),
        Index("ix_audit_ts", "ts"),
    )
