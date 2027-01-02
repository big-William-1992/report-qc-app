import { toast, apiFetch, escapeHtml, confirmAction, APP_SETTINGS, AUTH, DEFAULT_PASSWORD } from "./core.js";
import { switchPage, loadUsers } from "./shell.js";

// ==================== 账号 / 授权（启动闸门） ====================
function showGate(v) {
  const g = document.getElementById('gate');
  if (g) g.style.display = v ? 'flex' : 'none';
}
function gateShow(step) {
  document.querySelectorAll('.gate-step').forEach(el => el.style.display = 'none');
  const el = document.getElementById('gate-' + step);
  if (el) el.style.display = 'block';
}
function setGateErr(id, msg) { const e = document.getElementById(id); if (e) e.textContent = msg || ''; }

async function loadDisclaimer() {
  try {
    const r = await apiFetch('/api/v1/license/disclaimer');
    const d = await r.json();
    const t = document.getElementById('disclaimerText');
    if (t && d.data) t.textContent = d.data.text || '';
  } catch (e) {}
}

function fillMachineCode() {
  apiFetch('/api/v1/license/machine-code').then(r => r.json()).then(d => {
    const mid = d.data && d.data.machine_id;
    const g = document.getElementById('gateMid'); if (g && mid) g.textContent = mid;
    const s = document.getElementById('setMachineId'); if (s && mid) s.textContent = mid;
  }).catch(() => {});
}

async function gateAccept() {
  setGateErr('gaErr', '');
  try {
    await apiFetch('/api/v1/license/disclaimer', { method: 'POST' });
    bootstrapGate();
  } catch (e) { setGateErr('gaErr', '网络错误：' + e.message); }
}
function gateReject() {
  const t = document.getElementById('disclaimerText');
  if (t) t.innerHTML = '<p style="color:#c0392b">您未同意用户协议，无法使用本软件。请关闭窗口。</p>';
  const b1 = document.getElementById('btnAccept'); if (b1) b1.style.display = 'none';
  const b2 = document.getElementById('btnReject'); if (b2) { b2.textContent = '关闭'; b2.onclick = () => window.close(); }
}

async function gateCreate() {
  setGateErr('gaErr', '');
  const empId = document.getElementById('gaEmpId').value.trim();
  const name  = document.getElementById('gaName').value.trim();
  const pwd   = document.getElementById('gaPwd').value;
  const pwd2  = document.getElementById('gaPwd2').value;
  if (!empId) return setGateErr('gaErr', '请输入工号');
  if (pwd !== DEFAULT_PASSWORD && pwd.length < 8) return setGateErr('gaErr', '密码至少 8 位（或使用默认密码 12345）');
  if (pwd !== pwd2) return setGateErr('gaErr', '两次密码不一致');
  try {
    // 登录页自助注册走 /accounts/register（始终 doctor、注册后回登录页）；
    // 首个账号引导仍走 /accounts（自动 admin、创建即进入）。
    const url = _gateRegMode ? '/api/v1/accounts/register' : '/api/v1/accounts';
    const res = await apiFetch(url, {
      method: 'POST', body: JSON.stringify({ emp_id: empId, name, password: pwd })
    });
    const d = await res.json();
    if (!d.ok) throw new Error(d.message || '创建失败');
    if (_gateRegMode) {
      _gateRegMode = false;
      gateToLogin();
      document.getElementById('glEmpId').value = empId;
      document.getElementById('glPwd').value = '';
      setGateErr('glErr', d.message || '注册成功，请用新账号登录');
      return;
    }
    // 令牌已由服务端写入 httpOnly Cookie，前端不再保存
    AUTH.empId = d.data.emp_id; AUTH.name = d.data.name || '';
    AUTH.role  = d.data.role || 'doctor';
    localStorage.removeItem('xy-token');
    localStorage.setItem('xy-emp', AUTH.empId);
    localStorage.setItem('xy-name', AUTH.name);
    localStorage.setItem('xy-role', AUTH.role);
    applyRoleUI(); enterApp(window.LICENSE_STATUS);
  } catch (e) { setGateErr('gaErr', e.message); }
}

// 登录页步骤切换：注册（复用 gate-account）/ 修改密码 / 返回登录
let _gateRegMode = false;   // true = 登录页自助注册（doctor），false = 首个账号引导

function gateToRegister() {
  _gateRegMode = true;
  setGateErr('gaErr', ''); setGateErr('glErr', '');
  const t = document.getElementById('gaTitle'); if (t) t.textContent = '注册账号';
  const btn = document.getElementById('btnCreate'); if (btn) btn.textContent = '注册';
  const hint = document.querySelector('#gate-account .gate-hint');
  if (hint) hint.textContent = '使用工号注册（默认医生角色），注册后请用新账号登录。';
  gateShow('account');
  const el = document.getElementById('gaEmpId'); if (el) el.focus();
}

function gateToPwd() {
  setGateErr('gpErr', ''); setGateErr('glErr', '');
  ['gpEmpId', 'gpOld', 'gpNew', 'gpNew2'].forEach(id => {
    const el = document.getElementById(id); if (el) el.value = '';
  });
  gateShow('pwd');
  const el = document.getElementById('gpEmpId'); if (el) el.focus();
}

function gateToLogin() {
  _gateRegMode = false;
  setGateErr('gaErr', ''); setGateErr('gpErr', ''); setGateErr('glErr', '');
  gateShow('login');
  const el = document.getElementById('glEmpId'); if (el) el.focus();
}

async function gateChangePwd() {
  setGateErr('gpErr', '');
  const empId = document.getElementById('gpEmpId').value.trim();
  const oldPwd = document.getElementById('gpOld').value;
  const newPwd = document.getElementById('gpNew').value;
  const newPwd2 = document.getElementById('gpNew2').value;
  if (!empId || !oldPwd) return setGateErr('gpErr', '请输入工号和旧密码');
  if (newPwd !== DEFAULT_PASSWORD && newPwd.length < 8) return setGateErr('gpErr', '新密码至少 8 位（或使用默认密码 12345）');
  if (newPwd !== newPwd2) return setGateErr('gpErr', '两次新密码不一致');
  try {
    const res = await apiFetch('/api/v1/accounts/change-password', {
      method: 'POST', body: JSON.stringify({ emp_id: empId, old_password: oldPwd, new_password: newPwd })
    });
    const d = await res.json();
    if (!d.ok) throw new Error(d.message || '修改失败');
    gateToLogin();
    document.getElementById('glEmpId').value = empId;
    document.getElementById('glPwd').value = '';
    setGateErr('glErr', d.message || '密码已修改，请用新密码登录');
  } catch (e) { setGateErr('gpErr', e.message); }
}

async function gateLogin() {
  setGateErr('glErr', '');
  const empId = document.getElementById('glEmpId').value.trim();
  const pwd   = document.getElementById('glPwd').value;
  if (!empId || !pwd) return setGateErr('glErr', '请输入工号和密码');
  try {
    const res = await apiFetch('/api/v1/accounts/login', {
      method: 'POST', body: JSON.stringify({ emp_id: empId, password: pwd })
    });
    const d = await res.json();
    if (!d.ok) throw new Error(d.message || '登录失败');
    // 令牌已由服务端写入 httpOnly Cookie，前端不再保存
    AUTH.empId = d.data.emp_id; AUTH.name = d.data.name || '';
    AUTH.role  = d.data.role || 'doctor';
    localStorage.removeItem('xy-token');
    localStorage.setItem('xy-emp', AUTH.empId);
    localStorage.setItem('xy-name', AUTH.name);
    localStorage.setItem('xy-role', AUTH.role);
    applyRoleUI(); enterApp(window.LICENSE_STATUS);
  } catch (e) { setGateErr('glErr', e.message); }
}

async function gateActivate() {
  setGateErr('gActErr', '');
  const code = document.getElementById('gActCode').value.trim();
  if (!code) return setGateErr('gActErr', '请输入激活码');
  try {
    const res = await apiFetch('/api/v1/license/activate', {
      method: 'POST', body: JSON.stringify({ code })
    });
    const d = await res.json();
    if (!d.ok) throw new Error(d.message || '激活失败');
    window.LICENSE_STATUS = d.data;
    enterApp(d.data);
  } catch (e) { setGateErr('gActErr', e.message); }
}

// ==================== 无操作自动锁定（医院审计要求） ====================
// 会话 Cookie 有效期 24h，医生离开工位后任何人都能在其窗口里继续质控，
// 记录还会记在原账号名下。这里按「无键鼠/触摸操作」计时，超时后盖一层
// 独立解锁模态（不用启动闸门，避免暴露注册/改密/激活入口）。
let _idleTimer = null;
let _idleLocked = false;

function _idleLockMinutes() {
  const v = Number(APP_SETTINGS && APP_SETTINGS.idle_lock_min);
  return Number.isFinite(v) && v > 0 ? v : 0;
}

function _armIdleTimer() {
  if (_idleTimer) { clearTimeout(_idleTimer); _idleTimer = null; }
  const min = _idleLockMinutes();
  if (!min || !AUTH.empId || _idleLocked) return;
  _idleTimer = setTimeout(lockSession, min * 60 * 1000);
}

function _resetIdleOnActivity() {
  // 锁定态下不重新计时：必须解锁成功后才恢复
  if (_idleLocked) return;
  _armIdleTimer();
}

function lockSession() {
  if (_idleLocked || !AUTH.empId) return;
  _idleLocked = true;
  if (_idleTimer) { clearTimeout(_idleTimer); _idleTimer = null; }
  const emp = document.getElementById('lockEmpId');
  if (emp) emp.value = AUTH.empId;
  const pwd = document.getElementById('lockPwd');
  if (pwd) pwd.value = '';
  setGateErr('lockErr', '');
  const hint = document.getElementById('lockHint');
  if (hint) hint.textContent = `长时间无操作，已自动锁定（${_idleLockMinutes()} 分钟）。请输入密码继续。`;
  const m = document.getElementById('lockModal');
  if (m) m.style.display = 'flex';
  if (pwd) setTimeout(() => pwd.focus(), 50);
  // 桌面壳：锁定同时最小化，避免患者信息停留在屏幕上被路过者看到
  try {
    if (window.pywebview && window.pywebview.api && window.pywebview.api.minimize_app)
      window.pywebview.api.minimize_app().catch(function () {});
  } catch (e) { /* 浏览器环境无桥 */ }
}

async function unlockSession() {
  setGateErr('lockErr', '');
  const empId = document.getElementById('lockEmpId').value.trim();
  const pwd = document.getElementById('lockPwd').value;
  if (!pwd) return setGateErr('lockErr', '请输入密码');
  try {
    const res = await apiFetch('/api/v1/accounts/login', {
      method: 'POST',
      body: JSON.stringify({ emp_id: empId, password: pwd, unlock: true })
    });
    const d = await res.json();
    if (!d.ok) throw new Error(d.message || '解锁失败');
    document.getElementById('lockPwd').value = '';
    document.getElementById('lockModal').style.display = 'none';
    _idleLocked = false;
    _armIdleTimer();
    toast('已解锁', 'success');
  } catch (e) { setGateErr('lockErr', e.message); }
}

// 活动信号：键鼠/触摸/滚轮都把计时器重置（滚动事件用 passive，不阻塞滚动）
['mousemove', 'mousedown', 'keydown', 'wheel', 'touchstart'].forEach(function (ev) {
  document.addEventListener(ev, _resetIdleOnActivity, { passive: true });
});
// 切回窗口时立即检查一次：休眠/锁屏期间 setTimeout 可能被浏览器节流，
// 回来时不该还停在「已登录」状态
document.addEventListener('visibilitychange', function () {
  if (document.visibilityState === 'visible' && _idleLocked) lockSession();
});

function enterApp(status) {
  showGate(false);
  window.LICENSE_STATUS = status || window.LICENSE_STATUS;
  loadSettings();
  refreshUserUI();
  updateTrialBanner(window.LICENSE_STATUS);
  refreshFeedbackBadge();  // 登录后立即刷新反馈待审徽章
  _idleLocked = false;
  document.getElementById('lockModal').style.display = 'none';
  _armIdleTimer();          // 进入工作台即开始无操作计时
  // 动态填充版本号到侧边栏
  if (typeof loadChangelog === 'function') loadChangelog();
}

function updateTrialBanner(status) {
  const b = document.getElementById('trialBanner');
  if (!b) return;
  if (!status || status.activated) { b.style.display = 'none'; return; }
  if (status.trial_state === 'expired') {
    b.className = 'trial-banner expired';
    b.textContent = '免费试用期已结束，请到「设置 → 授权与激活」输入激活码以继续使用。';
    b.style.display = 'block';
  } else if (status.trial_state === 'trial') {
    b.className = 'trial-banner';
    b.textContent = '免费试用期剩余 ' + status.trial_days_left + ' 天（共 ' + status.trial_days_total + ' 天）';
    b.style.display = status.trial_days_left <= 14 ? 'block' : 'none';
  } else {
    b.style.display = 'none';
  }
}

function refreshUserUI() {
  const av = document.getElementById('userAvatar');
  const nm = document.getElementById('userName');
  const mi = document.getElementById('userMenuName');
  const ms = document.getElementById('userMenuSub');
  const mr = document.getElementById('userMenuStatus');
  const label = AUTH.name || AUTH.empId || '未登录';
  if (av) av.textContent = (label[0] || '?').toUpperCase();
  if (nm) nm.textContent = AUTH.empId || '未登录';
  if (mi) mi.textContent = label;
  if (ms) ms.textContent = AUTH.empId ? '工号 ' + AUTH.empId : '';
  if (mr) {
    const st = window.LICENSE_STATUS;
    if (!st) mr.textContent = '';
    else if (st.activated) mr.textContent = '已激活';
    else if (st.trial_state === 'trial') mr.textContent = '试用期 ' + st.trial_days_left + ' 天';
    else mr.textContent = '需激活';
  }
  if (AUTH.empId) {
    const u = document.getElementById('mUser'); if (u) u.value = AUTH.empId;
    if (APP_SETTINGS) APP_SETTINGS.emp_id = AUTH.empId;
    _startAutoUpdateCheck();   // 已进入工作台：启动时查一次，之后每 24h 复查
    _armIdleTimer();           // 跟随最新 idle_lock_min 重新计时（设置页保存后即时生效）
  }
}

function populateLicenseSettings() {
  fillMachineCode();
  apiFetch('/api/v1/license/status').then(r => r.json()).then(d => {
    window.LICENSE_STATUS = d.data;
    const st = d.data, el = document.getElementById('setLicenseStatus');
    if (el && st) {
      if (st.activated) el.textContent = '已激活（永久）';
      else if (st.trial_state === 'trial') el.textContent = '试用期 · 剩余 ' + st.trial_days_left + ' 天';
      else el.textContent = '试用期已结束，需激活';
    }
    refreshUserUI();
    updateTrialBanner(st);
  }).catch(() => {});
}

async function bootstrapGate() {
  loadSettings();   // 修复：进入前先加载设置（此前从未在启动期调用）
  _gateRegMode = false;
  const gTitle = document.getElementById('gaTitle');
  if (gTitle) gTitle.textContent = '创建首个账号';
  const gBtn = document.getElementById('btnCreate');
  if (gBtn) gBtn.textContent = '创建并进入';
  const gHint = document.querySelector('#gate-account .gate-hint');
  if (gHint) gHint.textContent = '质控责任到人，请使用您的工号作为登录名。';
  let status = null;
  try {
    const r = await apiFetch('/api/v1/license/status');
    const d = await r.json();
    status = d.data; window.LICENSE_STATUS = status;
  } catch (e) {
    // 后端不可达（开发态）：直接放行，避免锁死界面
    showGate(false); refreshUserUI(); applyRoleUI();
    maybeShowOnboarding();
    return;
  }
  // 已有登录态：Cookie 是 httpOnly 的，JS 读不到，必须问服务端「我是谁」
  if (status.account_count > 0) {
    try {
      const r = await apiFetch('/api/v1/accounts/me');
      const me = await r.json();
      if (me && me.ok && me.data) {
        AUTH.empId = me.data.emp_id || AUTH.empId;
        AUTH.name = me.data.name || AUTH.name;
        AUTH.role = me.data.role || AUTH.role;
        showGate(false); refreshUserUI(); applyRoleUI(); updateTrialBanner(status);
        maybeShowOnboarding();
        return;
      }
    } catch (e) { /* 未登录或 Cookie 失效 → 继续走登录闸门 */ }
  }
  showGate(true);
  if (!status.disclaimer_accepted) { gateShow('disclaimer'); loadDisclaimer(); return; }
  if (status.trial_state === 'expired' && !status.activated) { gateShow('activation'); fillMachineCode(); return; }
  gateShow(status.account_count === 0 ? 'account' : 'login');
}

// ==================== 首次使用引导 Onboarding ====================
const ONBOARDING_KEY = 'xy-onboarding-done';

function maybeShowOnboarding() {
  if (localStorage.getItem(ONBOARDING_KEY) === '1') return;
  // 延迟到主界面渲染完成
  setTimeout(() => {
    const ov = document.getElementById('onboardingOverlay');
    if (ov) { showOnboarding(); }
  }, 350);
}

function showOnboarding() {
  const ov = document.getElementById('onboardingOverlay');
  if (!ov) return;
  _onbStep = 1;
  ov.style.display = 'flex';
  _renderOnboarding();
}

function closeOnboarding() {
  localStorage.setItem(ONBOARDING_KEY, '1');
  const ov = document.getElementById('onboardingOverlay');
  if (ov) ov.style.display = 'none';
}

// 从设置页重新打开引导
function openOnboardingFromSettings() {
  showOnboarding();
}

let _onbStep = 1;

function _renderOnboarding() {
  document.querySelectorAll('.onboarding-step').forEach(el =>
    el.classList.toggle('active', parseInt(el.dataset.step, 10) === _onbStep));
  document.querySelectorAll('.onb-dot').forEach(el =>
    el.classList.toggle('active', parseInt(el.dataset.dot, 10) === _onbStep));
  const next = document.getElementById('onbNext');
  if (next) {
    if (_onbStep === 3) { next.textContent = '完成'; }
    else { next.textContent = '下一步'; }
  }
}

// 示例报告：加载一份含典型问题的演示报告并直接质控
function _loadOnbDemo() {
  const findings =
    '检查所见：胸廓对称，双肺纹理清晰。右肺上叶见一磨玻离影，大小约8mm，边界清。\n' +
    '左肺下叶见一小结结，直径约4mm。纵隔居中，未见肿大淋巴結。心脏大小正常。\n' +
    '双侧胸腔未见积液。';
  const impression = '右肺上叶磨玻璃影，建议随访。左肺下叶小结节，建议定期复查。';
  const fEl = document.getElementById('findingsText');
  const iEl = document.getElementById('impressionText');
  if (fEl) fEl.value = findings;
  if (iEl) iEl.value = impression;
  const fc = document.getElementById('findingsCount');
  const ic = document.getElementById('impressionCount');
  if (fc) fc.textContent = findings.length + ' 字';
  if (ic) ic.textContent = impression.length + ' 字';
  closeOnboarding();
  setTimeout(() => { if (typeof runQC === 'function') runQC(); }, 120);
}

// app.js 在 body 末尾加载，DOM 已就绪，直接绑定（勿用 DOMContentLoaded——此时早已触发）
(function _bindOnboarding() {
  const next = document.getElementById('onbNext');
  const skip = document.getElementById('onbSkip');
  const demo = document.getElementById('onbTryDemo');
  if (next) next.addEventListener('click', function() {
    if (_onbStep >= 3) { closeOnboarding(); }
    else { _onbStep++; _renderOnboarding(); }
  });
  if (skip) skip.addEventListener('click', closeOnboarding);
  if (demo) demo.addEventListener('click', _loadOnbDemo);
})();

function toggleUserMenu(e) {
  e.stopPropagation();
  const m = document.getElementById('userMenu');
  if (m) m.style.display = m.style.display === 'block' ? 'none' : 'block';
}
document.addEventListener('click', () => {
  const m = document.getElementById('userMenu');
  if (m) m.style.display = 'none';
});

async function logout() {
  if (_idleTimer) { clearTimeout(_idleTimer); _idleTimer = null; }
  _idleLocked = false;
  // 会话令牌在 httpOnly Cookie 里，必须让服务端清除
  try { await apiFetch('/api/v1/accounts/logout', { method: 'POST' }); } catch (e) { /* 忽略 */ }
  localStorage.removeItem('xy-token');
  localStorage.removeItem('xy-emp');
  localStorage.removeItem('xy-name');
  localStorage.removeItem('xy-role');
  AUTH.token = ''; AUTH.empId = ''; AUTH.name = ''; AUTH.role = '';
  location.reload();
}
function openActivateFromSettings() {
  closeSettings();
  showGate(true); gateShow('activation'); fillMachineCode();
}
function copyMachineId() {
  const el = document.getElementById('setMachineId');
  const txt = el ? el.textContent : '';
  if (navigator.clipboard && txt) {
    navigator.clipboard.writeText(txt).then(
      () => toast('机器码已复制', 'success'),
      () => toast('复制失败，请手动复制', 'error'));
  }
}

// ==================== 意见反馈（2026-09-12 商业化） ====================
function openFeedback() {
  document.getElementById('fbMessage').value = '';
  document.getElementById('fbContact').value = '';
  document.getElementById('fbErr').textContent = '';
  document.getElementById('feedbackModal').style.display = 'flex';
}

function closeFeedback() {
  document.getElementById('feedbackModal').style.display = 'none';
}

async function submitFeedback() {
  const msg = document.getElementById('fbMessage').value.trim();
  if (!msg) { document.getElementById('fbErr').textContent = '请填写反馈内容'; return; }
  const payload = {
    message: msg,
    category: document.getElementById('fbCategory').value,
    contact: document.getElementById('fbContact').value.trim(),
  };
  try {
    const res = await apiFetch('/api/v1/user-feedback', {
      method: 'POST', body: JSON.stringify(payload)
    });
    const d = await res.json();
    if (!d.ok) throw new Error(d.message || '提交失败');
    closeFeedback();
    toast('反馈已提交，感谢您的建议！', 'success');
  } catch (e) { document.getElementById('fbErr').textContent = e.message; }
}

// ==================== 检查更新 / 下载 / 安装（2026-12 闭环） ====================
// 后端三段式：/update/check 报有无新版 → /update/download 后台拉包并做
// fail-closed 校验（.sha256 + .sig）→ /update/install 起独立安装进程并重启。
let _updPoll = null;

async function checkForUpdate() {
  const btn = document.getElementById('updateCheckBtn');
  if (btn) btn.disabled = true;
  try {
    const res = await apiFetch('/api/v1/update/check');
    const d = await res.json();
    if (!d.ok) throw new Error(d.message || '检查失败');
    const info = d.data || {};
    localStorage.setItem(_UPD_CHECK_KEY, String(Date.now()));   // 手动查过，24h 内不再自动查
    if (info.status === 'update') {
      openUpdateModal(info);
    } else if (info.status === 'latest') {
      toast('已是最新版本', 'success');
    } else {
      toast(info.message || '无法判断版本（当前为开发/源码版本）', 'info');
    }
  } catch (e) {
    toast('检查更新失败：' + e.message, 'error');
  } finally {
    if (btn) btn.disabled = false;
  }
}

// ── 自动检查（VERSION_LIFECYCLE §5 更新流程第 1 步：启动时 + 每 24 小时）──
// 此前只有设置页的手动按钮，文档承诺的定时检查一直没实现。
// 规则：成功 → 24h 内不重复请求；失败 → 也写时间戳但只退避 1h（否则服务端
// 不可达时每次启动都会重打一次请求，医院多机同出口会白烧配额）；失败一律
// 静默——自动检查不该打扰用户，只有手动点「检查更新」才报错。
// 存储格式 {t, ok}；旧格式纯数字时间戳仅在成功时写过，按成功处理（24h）。
const _UPD_CHECK_KEY = 'xy-update-last-check';
const _UPD_CHECK_MS = 24 * 60 * 60 * 1000;
const _UPD_RETRY_MS = 60 * 60 * 1000;
let _updTimer = null;

function _updCheckDue() {
  const raw = localStorage.getItem(_UPD_CHECK_KEY) || '';
  let last = 0;
  let ok = true;
  if (raw.charAt(0) === '{') {
    try {
      const o = JSON.parse(raw);
      last = o.t || 0;
      ok = o.ok !== false;
    } catch (e) {
      last = parseInt(raw, 10) || 0;
    }
  } else {
    last = parseInt(raw, 10) || 0;
  }
  return Date.now() - last >= (ok ? _UPD_CHECK_MS : _UPD_RETRY_MS);
}

function _markUpdCheck(ok) {
  // localStorage 在隐私模式/配额满时会抛；本函数在失败分支里被调用，
  // 绝不能让异常变成未处理的 Promise rejection。无持久化时退化为每次启动检查。
  try {
    localStorage.setItem(_UPD_CHECK_KEY, JSON.stringify({ t: Date.now(), ok: !!ok }));
  } catch (e) { /* 无持久化不影响功能 */ }
}

async function autoCheckUpdate() {
  if (!AUTH.empId || !_updCheckDue()) return false;
  const ov = document.getElementById('onboardingOverlay');
  if (ov && getComputedStyle(ov).display !== 'none') return false;  // 让路给首次引导，不写时间戳
  try {
    const res = await apiFetch('/api/v1/update/check');
    const d = await res.json();
    if (!d || !d.ok) {
      _markUpdCheck(false);
      return false;
    }
    _markUpdCheck(true);
    if ((d.data || {}).status === 'update') openUpdateModal(d.data);
    return true;
  } catch (e) {
    _markUpdCheck(false);
    return false;
  }
}

function _startAutoUpdateCheck() {
  if (_updTimer) return;
  _updTimer = setInterval(autoCheckUpdate, _UPD_CHECK_MS);
  autoCheckUpdate();
}

function openUpdateModal(info) {
  _setUpdErr('');
  document.getElementById('updTitle').textContent = '发现新版本';
  document.getElementById('updMsg').textContent = info.message || '有可用更新。';
  document.getElementById('updProgressWrap').style.display = 'none';
  document.getElementById('updBar').style.width = '0%';
  const act = document.getElementById('updActionBtn');
  act.style.display = '';
  act.disabled = false;
  act.innerHTML = ico('download') + ' 下载更新';
  act.onclick = startUpdateDownload;
  const closeBtn = document.getElementById('updCloseBtn');
  closeBtn.disabled = false;
  closeBtn.textContent = '关闭';
  document.getElementById('updateModal').style.display = 'flex';
}

function closeUpdateModal() {
  if (_updPoll) { clearInterval(_updPoll); _updPoll = null; }
  document.getElementById('updateModal').style.display = 'none';
}

function _setUpdErr(msg) {
  const el = document.getElementById('updErr');
  if (!el) return;
  el.textContent = msg || '';
  el.style.display = msg ? 'block' : 'none';
}

async function startUpdateDownload() {
  const act = document.getElementById('updActionBtn');
  act.disabled = true;
  act.textContent = '下载中…';
  _setUpdErr('');
  document.getElementById('updProgressWrap').style.display = 'block';
  try {
    const res = await apiFetch('/api/v1/update/download', { method: 'POST' });
    const d = await res.json();
    if (!d.ok) throw new Error(d.message || '开始下载失败');
    _renderUpdProgress(d.data);
    if (_updPoll) clearInterval(_updPoll);
    _updPoll = setInterval(_pollUpdateProgress, 800);
  } catch (e) {
    act.disabled = false;
    act.innerHTML = ico('download') + ' 下载更新';
    _setUpdErr(e.message);
  }
}

function _renderUpdProgress(st) {
  if (!st) return;
  const bar = document.getElementById('updBar');
  const status = document.getElementById('updStatus');
  const mb = b => (b / 1048576).toFixed(1);
  if (st.state === 'downloading') {
    const pct = st.total > 0 ? Math.min(100, Math.round(st.done * 100 / st.total)) : 0;
    bar.style.width = pct + '%';
    status.textContent = st.total > 0
      ? `下载中 ${pct}%（${mb(st.done)} / ${mb(st.total)} MB）`
      : `下载中… ${mb(st.done)} MB`;
  } else if (st.state === 'ready') {
    bar.style.width = '100%';
    status.textContent = '下载完成，签名校验通过';
  } else if (st.state === 'error') {
    status.textContent = '下载或校验失败';
  }
}

async function _pollUpdateProgress() {
  try {
    const res = await apiFetch('/api/v1/update/progress');
    const d = await res.json();
    if (!d.ok) return;
    const st = d.data || {};
    _renderUpdProgress(st);
    if (st.state === 'ready') {
      if (_updPoll) { clearInterval(_updPoll); _updPoll = null; }
      _onUpdateReady();
    } else if (st.state === 'error') {
      if (_updPoll) { clearInterval(_updPoll); _updPoll = null; }
      _setUpdErr(st.error || '更新失败');
      const act = document.getElementById('updActionBtn');
      act.disabled = false;
      act.textContent = '重试下载';
      act.onclick = startUpdateDownload;
    }
  } catch (e) { /* 单次轮询失败不打断流程 */ }
}

function _onUpdateReady() {
  document.getElementById('updTitle').textContent = '更新已就绪';
  document.getElementById('updMsg').textContent =
    '更新包已下载并通过签名校验。\n点击「安装并重启」后，程序会退出、替换文件并自动重新打开（约 10 秒）。';
  const act = document.getElementById('updActionBtn');
  act.style.display = '';
  act.disabled = false;
  act.innerHTML = ico('refresh') + ' 安装并重启';
  act.onclick = startUpdateInstall;
}

async function startUpdateInstall() {
  if (AUTH.role !== 'admin') {
    _setUpdErr('需要管理员账号才能执行安装（这是机器级操作）。');
    return;
  }
  const ok = await confirmAction('安装更新',
    '程序将退出并自动重启以完成更新，确定继续？', false, '安装并重启');
  if (!ok) return;
  const act = document.getElementById('updActionBtn');
  act.disabled = true;
  act.textContent = '启动安装…';
  try {
    const res = await apiFetch('/api/v1/update/install', { method: 'POST' });
    const d = await res.json();
    if (!d.ok) throw new Error(d.message || '启动安装失败');
    document.getElementById('updMsg').textContent =
      d.message || '更新已开始，程序即将退出并重启。';
    document.getElementById('updProgressWrap').style.display = 'none';
    act.style.display = 'none';
    const closeBtn = document.getElementById('updCloseBtn');
    closeBtn.disabled = true;
    closeBtn.textContent = '正在重启…';
  } catch (e) {
    act.disabled = false;
    act.innerHTML = ico('refresh') + ' 安装并重启';
    _setUpdErr(e.message);
  }
}

// ==================== 授权信息刷新（扩展版） ====================
function refreshLicenseInfo() {
  apiFetch('/api/v1/license/status').then(r => r.json()).then(d => {
    window.LICENSE_STATUS = d.data;
    const st = d.data;
    if (!st) return;
    // 更新授权状态文本
    const el = document.getElementById('setLicenseStatus');
    if (el) {
      if (st.activated) el.textContent = '已激活（永久）';
      else if (st.trial_state === 'trial') el.textContent = '试用期 · 剩余 ' + st.trial_days_left + ' 天';
      else el.textContent = '试用期已结束，需激活';
    }
    // 更新试用告警
    const warn = document.getElementById('setLicenseWarning');
    if (warn) {
      if (st.trial_warning) {
        warn.textContent = st.trial_warning;
        warn.style.color = '#e67e22';
        warn.style.display = 'block';
      } else {
        warn.style.display = 'none';
      }
    }
    refreshUserUI();
    updateTrialBanner(st);
  }).catch(() => {});
}

// ==================== 版本号 + 变更日志 ====================
async function loadChangelog() {
  try {
    const verRes = await apiFetch('/api/v1/version');
    const verData = await verRes.json();
    if (verData.ok) {
      const v = verData.data.version;
      const sl = document.getElementById('setVersionLabel');
      if (sl) sl.textContent = 'v' + v;
      const sv = document.getElementById('sidebarVer');
      if (sv) sv.textContent = 'v' + v;
    }
    const clRes = await apiFetch('/api/v1/changelog');
    const clData = await clRes.json();
    const el = document.getElementById('setChangelog');
    if (!el) return;
    if (clData.ok && clData.data.entries.length > 0) {
      el.innerHTML = clData.data.entries.map(line => {
        const t = line.replace(/^#+\s*/, '');
        if (t.startsWith('## ')) return '<strong>' + escapeHtml(t.replace(/## /g, '')) + '</strong>';
        return '• ' + escapeHtml(t.replace(/^[-*]\s*/, ''));
      }).join('<br>');
    } else {
      el.textContent = '暂无变更日志';
    }
  } catch (e) {
    const el = document.getElementById('setChangelog');
    if (el) el.textContent = '加载失败';
  }
}

export { bootstrapGate };

// ==================== 回车键提交（2026-12-31） ====================
// 此前登录 / 创建账号 / 激活 / 改密 / 会话解锁的输入框都没绑回车：
// 输完工号密码按回车毫无反应，只能拿鼠标点按钮。这里统一绑定一次（脚本在
// body 末尾加载，DOM 已就绪），输入框里按 Enter 等价于点对应的主按钮。
// 用 e.isComposing 排除中文输入法选词时的回车（否则选完候选词会误触发登录）。
(function _bindGateEnterKey() {
  const bindings = [
    ['glEmpId', gateLogin], ['glPwd', gateLogin],
    ['gaEmpId', gateCreate], ['gaName', gateCreate],
    ['gaPwd', gateCreate], ['gaPwd2', gateCreate],
    ['gActCode', gateActivate],
    ['gpEmpId', gateChangePwd], ['gpOld', gateChangePwd],
    ['gpNew', gateChangePwd], ['gpNew2', gateChangePwd],
    ['lockPwd', unlockSession],
  ];
  bindings.forEach(function (pair) {
    const el = document.getElementById(pair[0]);
    if (!el) return;
    el.addEventListener('keydown', function (e) {
      if (e.key !== 'Enter' || e.isComposing || e.keyCode === 229) return;
      e.preventDefault();
      pair[1]();
    });
  });
})();

Object.assign(window, { gateAccept, gateReject, gateCreate, gateToLogin, gateToRegister, gateToPwd, gateChangePwd, gateLogin, gateActivate, toggleUserMenu, logout, lockSession, unlockSession, copyMachineId, openActivateFromSettings, openOnboardingFromSettings, showGate, gateShow, refreshUserUI, updateTrialBanner, populateLicenseSettings, bootstrapGate, maybeShowOnboarding, showOnboarding, closeOnboarding, openFeedback, closeFeedback, submitFeedback, checkForUpdate, openUpdateModal, closeUpdateModal, startUpdateDownload, startUpdateInstall, refreshLicenseInfo, loadChangelog });

// 启动闸门（首次运行必须走到：免责 → 建号/登录）。
// app.bundle.js 只拼接 modules/*.js，带不进 app.js 里的 `bootstrapGate();`，
// 此前启动调用整体丢失 → 全新安装直接落进工作台且「未登录」，闸门永远不出现。
// auth.js 在 MODULE_ORDER 中最后，脚本又位于 body 末尾，DOM 已就绪。
bootstrapGate();
