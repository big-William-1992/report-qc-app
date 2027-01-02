"""
report_qc_app/src/accounts.py
多用户账号管理（科室自托管形态）：基于 SQLAlchemy 的 users 表。
- 密码以 PBKDF2 + 随机盐哈希存储，不以明文。
- 新增 role（admin / doctor）与 dept_id（所属科室）字段，支撑多用户与科室数据归属。
- 会话（当前登录工号）仍写 session.json，便于重启后预填登录框（仍需重新输密码落实责任归属）。
- 抽象层由 server/db.py 提供：默认 SQLite，生产可切 PostgreSQL 不改业务代码。
"""
import os
import json
import hashlib
import hmac
import secrets
import datetime

from server import db, models
def SessionLocal():
    """会话工厂代理：始终读取 server.db 当前绑定，避免测试切库后残留旧引用。"""
    return db.SessionLocal()
User = models.User
Department = models.Department

# 测试隔离：设为临时库路径后，init_db/create_account 等全部落在此库，避免污染真实数据。
# 兼容旧测试引用 accounts._DB_OVERRIDE；由 _ensure_db_override 在每次建表前消费。
_DB_OVERRIDE: str = ""


def _ensure_db_override() -> None:
    """若设置了 _DB_OVERRIDE，则把 engine 切换到该库（仅切换一次）。

    ⚠️ 不要在这里给模块级 `SessionLocal` 赋值。本模块的 `SessionLocal` 是一个
    **动态代理**（`return db.SessionLocal()`），永远读 server.db 的当前绑定；
    一旦被替换成某个具体工厂，后续所有切库都不会再反映到本模块 ——
    表现为「测试 A 切库后，测试 B 建账号/登录莫名其妙失败」。
    """
    global _DB_OVERRIDE
    if _DB_OVERRIDE:
        from server import db as _srv
        _srv.set_database_override("sqlite:///" + _DB_OVERRIDE)
        _DB_OVERRIDE = ""


# ---------------- 会话（当前登录工号，文件持久化，前端预填用） ----------------
def _assets_dir() -> str:
    """用户私有数据目录（2026-08-18 D9 修复）：冻结后 __file__ 回溯到 PYZ 合成路径
    导致 session.json 写不进去；统一落用户可写目录（与 samplelib._appdata_db 同口径）。"""
    import platform as _plt
    if _plt.system() == "Windows":
        base = os.path.expandvars("%APPDATA%")
    elif _plt.system() == "Darwin":
        base = os.path.join(os.path.expanduser("~"), "Library", "Application Support")
    else:
        base = os.path.expanduser("~")
    d = os.path.join(base, "MedicalReportQC")
    os.makedirs(d, exist_ok=True)
    return d


def _session_path() -> str:
    return os.path.join(_assets_dir(), "session.json")


def init_db_safe() -> None:
    """兼容旧调用点：确保表存在（幂等）。"""
    try:
        init_db()
    except Exception:
        try:
            from .log_utils import log_quiet
        except ImportError:
            from log_utils import log_quiet
        log_quiet(__name__)


# 旧代码直接调用 accounts.init_db()，这里转发到 SQLAlchemy 建表
def init_db() -> None:  # noqa: F811
    _ensure_db_override()
    from server import db as _srv
    _init = _srv.init_db
    _init()


# 密码哈希（2026-08-18 D5）：PBKDF2 迭代从 100k 提到 600k（OWASP 2023 建议 ≥600k）。
# 哈希串带迭代次数前缀（"600000$<hex>"）；旧格式（纯 hex，100k 迭代）验证时兼容，
# 登录成功后由 verify_account 自动重哈希升级。
_PBKDF2_ITERS = 600_000
_LEGACY_PBKDF2_ITERS = 100_000


def _hash_password(pw: str, salt: str, iterations: int = _PBKDF2_ITERS) -> str:
    return "%d$%s" % (iterations, hashlib.pbkdf2_hmac(
        "sha256", pw.encode("utf-8"), salt.encode("utf-8"), iterations
    ).hex())


def _verify_password(pw: str, salt: str, stored: str) -> bool:
    try:
        iters, expected = stored.split("$", 1)
        iters = int(iters)
    except Exception:
        iters, expected = _LEGACY_PBKDF2_ITERS, stored  # 旧格式：无前缀（100k）
    actual = hashlib.pbkdf2_hmac(
        "sha256", (pw or "").encode("utf-8"), salt.encode("utf-8"), iters
    ).hex()
    return hmac.compare_digest(actual, expected)


# ── 密码强度策略 ────────────────────────────────────────────────────

_MIN_PW_LEN = 8
# 默认密码（2026-12-31 按用户要求）：新建账号 / 管理员重置 / 登录页改密时
# 可直接使用 12345 作为初始密码。它是「方便起步」的默认值，不是强密码——
# 科室正式使用前应到「用户管理」里逐人改掉。其余密码仍要求 ≥8 位 + 字母数字。
DEFAULT_PASSWORD = "12345"
_WEAK_PASSWORDS = {
    "12345678", "11111111", "00000000", "password", "passw0rd",
    "admin123", "admin1234", "qwerty123", "abc12345", "abc123456",
    "letmein", "welcome", "iloveyou", "monkey", "1234567890",
}

def validate_password_strength(pw: str) -> tuple:
    """校验密码强度。返回 (ok, msg)。
    规则：默认密码 12345 直接放行；其余密码长度 ≥8、含字母和数字、不在常见弱密码清单。"""
    pw = pw or ""
    if pw == DEFAULT_PASSWORD:
        return True, ""
    if len(pw) < _MIN_PW_LEN:
        return False, f"密码至少 {_MIN_PW_LEN} 位，当前 {len(pw)} 位"
    if pw.strip().lower() in _WEAK_PASSWORDS:
        return False, "密码强度不足：请勿使用常见弱密码"
    has_alpha = any(c.isalpha() for c in pw)
    has_digit = any(c.isdigit() for c in pw)
    if not has_alpha:
        return False, "密码需包含字母"
    if not has_digit:
        return False, "密码需包含数字"
    return True, ""


def create_account(emp_id: str, password: str, name: str = "",
                   role: str = "doctor", dept_id=None) -> tuple:
    """创建账号。返回 (ok, msg)。工号为登录名，唯一。role 默认 doctor。"""
    emp_id = (emp_id or "").strip()
    password = password or ""
    name = (name or "").strip()
    role = (role or "doctor").strip()
    if not emp_id:
        return False, "工号不能为空"
    # 角色只认 admin / doctor（2026-12 补）。此前不校验，传入 "user" 之类的值会
    # 原样写库，而 get_role() 的调用方（_scope_user_id 等）按 admin/doctor 分支
    # 判定 —— 非法角色会一路穿透成「既非管理员也非医生」，权限判定失去依据。
    if role not in ("admin", "doctor"):
        return False, f"角色只能是 admin 或 doctor（收到 {role!r}）"
    ok, msg = validate_password_strength(password)
    if not ok:
        return False, msg
    salt = secrets.token_hex(16)
    pwd_hash = _hash_password(password, salt)
    init_db()
    # 首个账号自动成为管理员（引导）。判定在 INSERT 的同一事务内完成，
    # SQLite 已启用 BEGIN IMMEDIATE（写锁），并发创建第二个账号时会等待并
    # 在第一个提交后重新计数，避免「两个账号都成 admin」的竞态。
    with SessionLocal() as s:
        if s.query(User).filter(User.emp_id == emp_id).first():
            return False, f"工号「{emp_id}」已存在"
        if s.query(User).count() == 0:
            role = "admin"
        u = User(
            emp_id=emp_id, name=name, pwd_hash=pwd_hash, salt=salt,
            role=role, dept_id=dept_id, created_at=datetime.datetime.now(),
        )
        s.add(u)
        s.commit()
    return True, "创建成功"


def verify_account(emp_id: str, password: str) -> bool:
    emp_id = (emp_id or "").strip()
    if not emp_id:
        return False
    init_db()
    with SessionLocal() as s:
        u = s.query(User).filter(User.emp_id == emp_id).first()
        if not u:
            return False
        if getattr(u, "disabled", False):
            return False   # 停用账号一律拒绝登录（2026-12-13）
        ok = _verify_password(password or "", u.salt, u.pwd_hash)
        # 旧哈希（100k，无前缀）登录成功 → 自动升级为 600k 版本
        if ok and "$" not in u.pwd_hash:
            u.salt = secrets.token_hex(16)
            u.pwd_hash = _hash_password(password or "", u.salt)
            s.commit()
        return ok


def account_exists(emp_id: str) -> bool:
    emp_id = (emp_id or "").strip()
    if not emp_id:
        return False
    init_db()
    with SessionLocal() as s:
        return s.query(User).filter(User.emp_id == emp_id).first() is not None


def count_accounts() -> int:
    init_db()
    with SessionLocal() as s:
        return s.query(User).count()


def resolve_emp_id(value: str) -> str:
    """把 RIS 里的「报告医师」标识解析成本系统工号（2026-12）。

    RIS 不同厂家给的值不一样：有的直接是工号，有的是姓名字段。先按工号精确匹配，
    再按姓名匹配（重名时取第一优先级为空的那个，找不到就返回空串）。
    解析不出时由调用方决定兜底（例如 RIS 轮询写 "ris-poll"），绝不伪造归属。
    """
    value = (value or "").strip()
    if not value:
        return ""
    init_db()
    with SessionLocal() as s:
        u = s.query(User).filter(User.emp_id == value).first()
        if u:
            return u.emp_id
        # 姓名匹配只接受唯一命中：同名多人时无法判断是谁，宁可返回空串
        matches = s.query(User).filter(User.name == value).limit(2).all()
        if len(matches) == 1:
            return matches[0].emp_id
    return ""


def get_name(emp_id: str) -> str:
    emp_id = (emp_id or "").strip()
    if not emp_id:
        return ""
    init_db()
    with SessionLocal() as s:
        u = s.query(User).filter(User.emp_id == emp_id).first()
        return u.name if u else ""


def get_role(emp_id: str) -> str:
    emp_id = (emp_id or "").strip()
    if not emp_id:
        return ""
    init_db()
    with SessionLocal() as s:
        u = s.query(User).filter(User.emp_id == emp_id).first()
        return u.role if u else ""


def set_role(emp_id: str, role: str) -> bool:
    emp_id = (emp_id or "").strip()
    init_db()
    with SessionLocal() as s:
        u = s.query(User).filter(User.emp_id == emp_id).first()
        if not u:
            return False
        u.role = (role or "doctor").strip()
        s.commit()
    return True


def is_disabled(emp_id: str) -> bool:
    """账号是否已停用（不存在视为未停用，交由 verify_account 单独判定存在性）。"""
    emp_id = (emp_id or "").strip()
    if not emp_id:
        return False
    init_db()
    with SessionLocal() as s:
        u = s.query(User).filter(User.emp_id == emp_id).first()
        return bool(getattr(u, "disabled", False)) if u else False


def set_disabled(emp_id: str, disabled: bool) -> bool:
    """停用/启用账号（2026-12-13）。返回 False 表示账号不存在。"""
    emp_id = (emp_id or "").strip()
    init_db()
    with SessionLocal() as s:
        u = s.query(User).filter(User.emp_id == emp_id).first()
        if not u:
            return False
        u.disabled = bool(disabled)
        s.commit()
    return True


def reset_password(emp_id: str, new_pw: str) -> tuple:
    """管理员重置某账号密码（或本人修改）。"""
    emp_id = (emp_id or "").strip()
    if not emp_id:
        return False, "工号不能为空"
    ok, msg = validate_password_strength(new_pw)
    if not ok:
        return False, msg
    init_db()
    with SessionLocal() as s:
        u = s.query(User).filter(User.emp_id == emp_id).first()
        if not u:
            return False, "账号不存在"
        salt = secrets.token_hex(16)
        u.salt = salt
        u.pwd_hash = _hash_password(new_pw, salt)
        s.commit()
    return True, ""


def get_dept_id(emp_id: str):
    emp_id = (emp_id or "").strip()
    if not emp_id:
        return None
    init_db()
    with SessionLocal() as s:
        u = s.query(User).filter(User.emp_id == emp_id).first()
        return u.dept_id if u else None


def set_dept(emp_id: str, dept_id) -> bool:
    emp_id = (emp_id or "").strip()
    init_db()
    with SessionLocal() as s:
        u = s.query(User).filter(User.emp_id == emp_id).first()
        if not u:
            return False
        u.dept_id = dept_id
        s.commit()
    return True


def list_accounts() -> list:
    """返回 [(emp_id, name), ...]，兼容旧调用。"""
    init_db()
    with SessionLocal() as s:
        return [(u.emp_id, u.name or "") for u in
                s.query(User).order_by(User.emp_id).all()]


def list_accounts_full() -> list:
    """返回含角色/科室的账号列表，供管理页。"""
    init_db()
    with SessionLocal() as s:
        rows = []
        for u in s.query(User).order_by(User.emp_id).all():
            dept = s.query(Department).filter(Department.id == u.dept_id).first()
            rows.append({
                "emp_id": u.emp_id,
                "name": u.name or "",
                "role": u.role,
                "disabled": bool(getattr(u, "disabled", False)),
                "dept_id": u.dept_id,
                "dept_name": dept.name if dept else "",
                "created_at": u.created_at.isoformat() if u.created_at else "",
            })
        return rows


def create_department(name: str):
    """创建科室（唯一）。返回 (ok, dept_id|msg)。"""
    name = (name or "").strip()
    if not name:
        return False, "科室名不能为空"
    init_db()
    with SessionLocal() as s:
        d = s.query(Department).filter(Department.name == name).first()
        if d:
            return False, d.id
        d = Department(name=name, created_at=datetime.datetime.now())
        s.add(d)
        s.commit()
        return True, d.id


def list_departments() -> list:
    init_db()
    with SessionLocal() as s:
        return [{"id": d.id, "name": d.name} for d in
                s.query(Department).order_by(Department.name).all()]


# ---------------- 会话（当前登录工号） ----------------
def _warn(msg: str, *args) -> None:
    """结构化告警（拿不到 logger 时静默）。"""
    try:
        try:
            from .log_utils import get_logger
        except ImportError:
            from log_utils import get_logger
        get_logger().warning(msg, *args)
    except Exception:
        pass


def set_session(emp_id: str) -> None:
    """写会话文件（供重启后预填登录工号）。

    2026-09-30：失败时必须留痕。此前只调 log_quiet（当时它只有 where+环境字段，没有异常类型/位置），
    于是"目录不可写导致会话预填失效"这类问题在日志里很难定位
    （tests/test_accounts.py::test_session 在受限环境下失败就是这条路径）。
    """
    path = _session_path()
    try:
        with open(path, "w", encoding="utf-8") as fh:
            json.dump({"emp_id": emp_id or ""}, fh)
    except Exception as e:
        _warn("session 写入失败（登录工号预填将失效）path=%s: %s", path, e)


def get_session() -> str:
    path = _session_path()
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh).get("emp_id", "") or ""
    except FileNotFoundError:
        return ""          # 首次运行：正常
    except Exception as e:
        _warn("session 读取失败（文件存在但损坏？）path=%s: %s", path, e)
        return ""


def clear_session() -> None:
    path = _session_path()
    try:
        os.remove(path)
    except FileNotFoundError:
        pass
    except Exception as e:
        _warn("session 删除失败 path=%s: %s", path, e)
