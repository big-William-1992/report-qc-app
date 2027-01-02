"""
route_accounts.py — 账号 / 登录 / 科室（2026-09-30 路由拆分 S6a）

从 `server/main.py` 迁出，端点实现**逐字搬迁**（7 个）：

  POST /api/v1/accounts                    创建账号（首个账号免鉴权引导）
  POST /api/v1/accounts/login              登录（含失败锁定/限流）
  GET  /api/v1/accounts/me                 当前账号信息
  GET  /api/v1/accounts                    账号列表（管理员）
  POST /api/v1/accounts/{emp_id}/role      改角色（管理员）
  POST /api/v1/accounts/{emp_id}/password  改密码
  POST /api/v1/accounts/{emp_id}/dept      改科室（管理员）

2026-12 合入（等保 / 账号闭环）：
  POST /api/v1/accounts/register           自助注册（只给 doctor）
  POST /api/v1/accounts/change-password    自助改密（校验旧密码）
  POST /api/v1/accounts/logout             退出并清除会话 Cookie
  POST /api/v1/accounts/{emp_id}/disabled  停用/启用账号（管理员）

依赖全部来自共享层：`server.security`（令牌/鉴权）、`server.deps`（登录限流/审计）、
`src/accounts.py`（数据层）。**不要在本文件另建令牌或限流实现**。
"""
import os
from typing import Any, Dict, Optional

from fastapi import (APIRouter, Depends, Header, HTTPException, Request,
                     Response)

from server.core import _envelope
from server.deps import (_clear_login_failures, _login_locked,
                         _record_login_failure, log_audit)
from server.security import (COOKIE_NAME, TOKEN_TTL,
                             _emp_from_request, local_trust_allowed,
                             make_token, require_admin,
                             require_emp, require_license_active)  # noqa: F401
from server.schemas import (AccountCreate, ChangePwdReq, DeptReq, LoginReq,
                            PwdReq, RegisterReq, RoleReq)

import accounts

router = APIRouter(tags=["accounts"])


def _cookie_secure(request: Optional[Request]) -> bool:
    """HTTPS 部署（直连或反代）下 Cookie 必须带 Secure；本机 http 不能带，否则不回传。

    显式覆盖：QC_COOKIE_SECURE=1/0。X-Forwarded-Proto 只可能让标志更严格
    （伪造它只会导致自己的 Cookie 不被发送），不构成提权。
    """
    override = os.environ.get("QC_COOKIE_SECURE", "").strip().lower()
    if override in ("1", "true", "yes"):
        return True
    if override in ("0", "false", "no"):
        return False
    if request is None:
        return False
    proto = (request.headers.get("x-forwarded-proto") or request.url.scheme or "").lower()
    return proto == "https"


def _set_auth_cookie(response: Response, token: str,
                     request: Optional[Request] = None) -> None:
    """把会话令牌写进 httpOnly Cookie（JS 读不到，XSS 无法窃取）。"""
    response.set_cookie(
        COOKIE_NAME, token,
        max_age=TOKEN_TTL,
        httponly=True,
        samesite="strict",
        path="/",
        secure=_cookie_secure(request),
    )

@router.post("/api/v1/accounts")
def account_create(req: AccountCreate, request: Request, response: Response,
                   authorization: Optional[str] = Header(None),
                   x_emp_id: Optional[str] = Header(None)):
    # 首个账号免鉴权引导（boot）；已存在账号则必须登录后才能创建（防滥用）。
    # X-Emp-Id 头仅限本机（127.0.0.1）兜底：内网 --host 0.0.0.0 部署时，
    # 任意客户端伪造 X-Emp-Id 即可批量创建账号（2026-08-18 修复）。
    # 2027-01-02：先用 _emp_from_request（Cookie + Bearer）识别管理员——
    # 此前只认 Authorization 头，SPA 走 httpOnly Cookie 时在非本机部署会 401；
    # 本机仍保留 X-Emp-Id 兜底。
    existing = accounts.count_accounts()
    emp = None
    if existing > 0:
        emp = _emp_from_request(request, authorization)
        if not emp and local_trust_allowed(request):
            # 2027-01-02 安全修复：本机 X-Emp-Id 兜底必须走 local_trust_allowed
            #（回环 + 无代理转发头 + 未被 QC_LOCAL_TRUST=0 关闭）。此前只查
            # request.client.host == 127.0.0.1，反代同机部署时所有内网请求都是
            # 127.0.0.1 → 带 X-Emp-Id: <管理员工号> 即可免令牌建管理员账号。
            # 同时要求工号真实存在，避免把随便写的字符串当已登录身份。
            _cand = (x_emp_id or "").strip()
            if _cand and accounts.account_exists(_cand):
                emp = _cand
        if not emp:
            raise HTTPException(401, "创建账号需登录：Authorization: Bearer <token>")
        if accounts.get_role(emp) != "admin":
            raise HTTPException(403, "仅管理员可创建账号")
    _client_ip = request.client.host if request.client else ""
    _operator = emp or "boot"
    # 角色/科室（2027-01-02）：添加用户界面可选角色（admin/doctor）与科室；
    # 不传时保持原行为（doctor，首账号由 create_account 强制 admin）。
    ok, msg = accounts.create_account(req.emp_id, req.password, req.name,
                                      role=req.role or "doctor",
                                      dept_id=req.dept_id)
    if not ok:
        return _envelope(False, "ERR", {}, msg)
    log_audit(_operator, "account_created",
              {"target": req.emp_id, "role": req.role or "doctor",
               "dept_id": req.dept_id}, _client_ip)
    # 首账号自动 admin 已在 create_account 的 INSERT 事务内原子判定（BEGIN IMMEDIATE），
    # 无需在此二次 count+set_role（旧实现有并发竞态，两个并发首账号可都成 admin）
    token = make_token(req.emp_id)
    # 仅在「首个账号引导」时下发会话 Cookie：管理员在用户管理里添加其他用户时，
    # 绝不能把管理员的浏览器会话顶成新建账号（此前无条件 set_cookie → 添加完用户
    # 管理员自己被踢成医生）。token 仍随响应体返回，供脚本/测试使用。
    if existing == 0:
        _set_auth_cookie(response, token, request)
    return _envelope(True, "OK",
                     {"token": token, "emp_id": req.emp_id, "name": req.name,
                      "role": accounts.get_role(req.emp_id)}, msg)


@router.post("/api/v1/accounts/register")
def account_register(req: RegisterReq, request: Request):
    """登录页自助注册（2026-12-13 恢复）：始终创建 doctor 角色，绝不授予 admin。
    仅在系统中已有账号时开放（首账号仍走 /accounts 引导建 admin）。"""
    _client_ip = request.client.host if request.client else ""
    if accounts.count_accounts() == 0:
        return _envelope(False, "ERR", {},
                         "系统尚未初始化，请先创建首个管理员账号")
    emp_id = (req.emp_id or "").strip()
    if accounts.account_exists(emp_id):
        return _envelope(False, "ERR", {}, f"工号「{emp_id}」已存在")
    ok, msg = accounts.create_account(emp_id, req.password, req.name, role="doctor")
    if not ok:
        return _envelope(False, "ERR", {}, msg)
    log_audit(emp_id, "account_registered", {"target": emp_id}, _client_ip)
    return _envelope(True, "OK", {"emp_id": emp_id, "role": "doctor"}, "注册成功，请用新账号登录")


@router.post("/api/v1/accounts/change-password")
def account_change_password(req: ChangePwdReq, request: Request):
    """登录页自助修改密码（需校验旧密码，2026-12-13 恢复）。"""
    _client_ip = request.client.host if request.client else ""
    emp_id = (req.emp_id or "").strip()
    if _login_locked(emp_id):
        log_audit(emp_id, "login_locked", {}, _client_ip)
        return _envelope(False, "ERR", {}, "失败次数过多，请稍后再试")
    if not accounts.verify_account(emp_id, req.old_password):
        _record_login_failure(emp_id)
        log_audit(emp_id, "password_change_failed", {}, _client_ip)
        return _envelope(False, "ERR", {}, "工号或旧密码错误")
    # 强度校验统一交给 accounts.reset_password（含默认密码 12345 的放行）
    ok, msg = accounts.reset_password(emp_id, req.new_password)
    if not ok:
        return _envelope(False, "ERR", {}, msg)
    _clear_login_failures(emp_id)
    log_audit(emp_id, "password_changed", {}, _client_ip)
    return _envelope(True, "OK", {}, "密码已修改，请用新密码登录")


# 登录失败限速：统一走 server.deps 的 emp_id 内存限流（测试可直接重置 main._LOGIN_FAIL）
from server import deps as _deps_auth  # noqa: E402

_LOGIN_FAIL = _deps_auth._LOGIN_FAIL
LOGIN_LOCK_SECONDS = _deps_auth._LOGIN_LOCK_DURATION


@router.post("/api/v1/accounts/login")
def account_login(req: LoginReq, request: Request, response: Response):
    emp_id = (req.emp_id or "").strip()
    _client_ip = request.client.host if request.client else ""
    if _login_locked(emp_id):
        log_audit(emp_id, "login_locked", {}, _client_ip)
        return _envelope(False, "ERR", {}, "登录失败次数过多，请稍后再试")
    # 停用账号：先明确提示，不按"密码错误"处理（避免计入失败次数/释放误导信号）
    if accounts.is_disabled(emp_id):
        log_audit(emp_id, "login_disabled", {}, _client_ip)
        return _envelope(False, "ERR", {}, "账号已被停用，请联系管理员")
    if not accounts.verify_account(emp_id, req.password):
        # 解锁模式（无操作自动锁定后重回工位）：密码错误只提示，不计失败次数。
        # 否则医生离开 5 分钟后回来手滑一次，会和真正的暴力破解共用一套 15 分钟锁号。
        if req.unlock:
            log_audit(emp_id, "unlock_failed", {}, _client_ip)
            return _envelope(False, "ERR", {}, "工号或密码错误")
        _record_login_failure(emp_id)
        rec = _deps_auth._LOGIN_FAIL.get(emp_id, [0, 0, None])
        log_audit(emp_id, "login_failed", {"attempts": rec[0]}, _client_ip)
        return _envelope(False, "ERR", {}, "工号或密码错误")
    _clear_login_failures(emp_id)
    token = make_token(emp_id)
    _set_auth_cookie(response, token, request)
    log_audit(emp_id, "session_unlocked" if req.unlock else "login_success", {}, _client_ip)
    return _envelope(True, "OK",
                      {"token": token, "emp_id": emp_id,
                       "name": accounts.get_name(emp_id),
                       "role": accounts.get_role(emp_id)})


@router.post("/api/v1/accounts/logout")
def account_logout(response: Response):
    """退出登录：清除 httpOnly 会话 Cookie。"""
    response.delete_cookie(COOKIE_NAME, path="/")
    return _envelope(True, "OK", {})


@router.get("/api/v1/accounts/me")
def account_me(emp: str = Depends(require_emp)):
    return _envelope(True, "OK",
                     {"emp_id": emp, "name": accounts.get_name(emp), "role": accounts.get_role(emp)})


@router.get("/api/v1/accounts")
def account_list(emp: str = Depends(require_emp)):
    # 管理员看全部（含角色/科室），普通用户只看自己
    if accounts.get_role(emp) == "admin":
        return _envelope(True, "OK", accounts.list_accounts_full())
    return _envelope(True, "OK",
                     [{"emp_id": emp, "name": accounts.get_name(emp), "role": accounts.get_role(emp)}])




@router.post("/api/v1/accounts/{emp_id}/role")
def account_set_role(request: Request, emp_id: str, req: RoleReq,
                    admin: str = Depends(require_admin)):
    _ip = request.client.host if request.client else ""
    if req.role not in ("admin", "doctor"):
        return _envelope(False, "ERR", {}, "角色只能是 admin 或 doctor")
    if not accounts.set_role(emp_id, req.role):
        return _envelope(False, "ERR", {}, "账号不存在")
    log_audit(admin, "role_changed",
              {"target": emp_id, "new_role": req.role}, _ip)
    return _envelope(True, "OK", {}, "角色已更新")




@router.post("/api/v1/accounts/{emp_id}/disabled")
def account_set_disabled(request: Request, emp_id: str, req: Dict[str, Any],
                         admin: str = Depends(require_admin)):
    """停用/启用账号（2026-12-13）。req {"disabled": true|false}。管理员不能停用自己。"""
    _ip = request.client.host if request.client else ""
    if emp_id == admin:
        return _envelope(False, "ERR", {}, "不能停用当前登录的管理员账号")
    disabled = bool((req or {}).get("disabled"))
    if not accounts.set_disabled(emp_id, disabled):
        return _envelope(False, "ERR", {}, "账号不存在")
    log_audit(admin, "account_disabled" if disabled else "account_enabled",
              {"target": emp_id}, _ip)
    return _envelope(True, "OK", {"disabled": disabled},
                     "账号已停用" if disabled else "账号已启用")


@router.post("/api/v1/accounts/{emp_id}/password")
def account_reset_password(request: Request, emp_id: str, req: PwdReq,
                           admin: str = Depends(require_admin)):
    _ip = request.client.host if request.client else ""
    ok, msg = accounts.reset_password(emp_id, req.password)
    if not ok:
        return _envelope(False, "ERR", {}, msg)
    log_audit(admin, "password_reset", {"target": emp_id}, _ip)
    return _envelope(True, "OK", {}, "密码已重置")




@router.post("/api/v1/accounts/{emp_id}/dept")
def account_set_dept(request: Request, emp_id: str, req: DeptReq, admin: str = Depends(require_admin)):
    _ip = request.client.host if request.client else ""
    if not accounts.set_dept(emp_id, req.dept_id):
        return _envelope(False, "ERR", {}, "账号不存在")
    log_audit(admin, "dept_changed", {"target": emp_id, "dept_id": req.dept_id}, _ip)
    return _envelope(True, "OK", {}, "科室已更新")

