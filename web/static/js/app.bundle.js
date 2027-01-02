// ====== module: core.js ======

/**
 * 星衍AI放射质控 · Web 版前端逻辑
 * SPA 路由 / API 交互 / 结果渲染
 */

// ==================== SVG 图标助手 ====================
// 图标 sprite 内联在 index.html 顶部，通过 use 标签引用（#i- 加图标名）。
// 返回字符串，供 innerHTML 拼接；textContent 场景请改用纯文本。
function ico(name, cls = '') {
  return `<svg class="ico${cls ? ' ' + cls : ''}" aria-hidden="true"><use href="#i-${name}"/></svg>`;
}

// ==================== SPA 页面切换 ====================
const PAGE_TITLES = {
  qc:        { title: '报告质控',     sub: 'AI 驱动的放射报告质量检测引擎' },
  queue:     { title: '待质控队列',   sub: '排队中的报告，逐份质控并入库后自动出队' },
  dashboard: { title: '质控看板',     sub: '数据统计与质量趋势分析' },
  ris:       { title: '数据接入',     sub: 'PACS 推送接收 / 数据库直连' },
  samples:   { title: '样本库',       sub: '已质控报告的存储与管理' },
  rules:     { title: '规则维护',     sub: '查看和管理质控规则' },
  users:     { title: '用户管理',     sub: '账号、角色、科室与密码' },
  shortcuts: { title: '快捷键设置',   sub: '为每个功能设置快捷键，保存后立即生效' },
  feedback:  { title: '反馈审核',     sub: 'R19 误报/漏报人工审核，驱动词表闭环' },
  audit:     { title: '审计日志',     sub: '操作审计记录，供管理员事后审查' },
};

// 全局应用设置（从 /api/v1/settings 载入，影响 OCR/入库/自动化行为）
let APP_SETTINGS = {
  emp_id: 'demo01', default_modality: '', auto_qc_on_ocr: true, auto_enqueue: true,
  ocr_min_score: 0.55, screen_refresh_on_ocr: false, anonymize: false, theme: 'light',
  ocr_dynamic: true,   // 动态语义识别（整屏OCR按标题切分，PACS滚动不变形）
  ocr_silent: false,   // 静默模式：一键识别质控完成后不强制弹窗，保持后台运行
  // 默认 Windows 风 Ctrl+；设置页可逐条重绑（保存后持久化到 web_settings.json）
  shortcuts: {
    run_qc:       { mods: ['ctrl'], key: 'Enter' },
    save_sample:  { mods: ['ctrl'], key: 's' },
    paste_split:  { mods: ['ctrl', 'shift'], key: 'v' },
    ocr_capture:  { mods: ['ctrl', 'shift'], key: 'o' },
    toggle_theme: { mods: ['ctrl'], key: 't' },
  },
};

// ==================== 账号 / 授权上下文 ====================
// 2026-10 安全审查：会话令牌由服务端写入 httpOnly Cookie（JS 读不到，
// XSS 无法把 24h 会话带走），前端不再持久化 token。
// 这里只保留非敏感的展示信息；旧版本存在 localStorage 的 xy-token 主动清除。
let AUTH = {
  token: '',
  empId: localStorage.getItem('xy-emp') || '',
  name:  localStorage.getItem('xy-name') || '',
  role:  localStorage.getItem('xy-role') || '',
};
try { localStorage.removeItem('xy-token'); } catch (e) {}
window.LICENSE_STATUS = null;   // 最近一次授权状态聚合

// 默认密码（与后端 src/accounts.py::DEFAULT_PASSWORD 保持一致）：
// 新建账号 / 管理员重置 / 登录页改密时可直接使用 12345。
const DEFAULT_PASSWORD = '12345';

// 统一 API 封装：同源请求自动带 Cookie；Bearer 仅在内存 token 存在时附加
// （保留给脚本/兼容场景，浏览器 SPA 走 Cookie）。
async function apiFetch(url, opts = {}) {
  opts.headers = Object.assign({}, opts.headers || {});
  opts.headers['Content-Type'] = opts.headers['Content-Type'] || 'application/json';
  if (AUTH.token)    opts.headers['Authorization'] = 'Bearer ' + AUTH.token;
  if (AUTH.empId)    opts.headers['X-Emp-Id'] = AUTH.empId;
  return fetch(url, opts);
}

// ==================== Toast 通知 ====================
let _toastCount = 0;            // 当前存活 toast 数（防堆叠上限）
const _TOAST_MAX = 4;          // 同时最多显示 4 条，超出剔除最旧的
function toast(msg, type = 'info') {
  const c = document.getElementById('toastContainer');
  if (!c) return;
  const el = document.createElement('div');
  el.className = `toast ${type}`;
  el.textContent = msg;
  c.appendChild(el);
  _toastCount++;
  while (c.children.length > _TOAST_MAX) c.removeChild(c.firstChild);
  setTimeout(() => { el.remove(); _toastCount = Math.max(0, _toastCount - 1); }, 3500);
}

// ==================== 通用确认模态 ====================
let _confirmResolve = null;   // 当前确认模态的 Promise 回调

// 替代原生 confirm()：桌面壳/pywebview 下原生对话框体验不稳定，统一走页面内模态
// 返回 Promise<boolean>，可在 async 函数中 await
function confirmAction(title, msg, danger, okText) {
  return new Promise(resolve => {
    const overlay = document.getElementById('confirmModal');
    const titleEl = document.getElementById('confirmModalTitle');
    const msgEl = document.getElementById('confirmModalMsg');
    const okBtn = document.getElementById('confirmModalOk');
    if (!overlay || !msgEl) { resolve(false); return; }
    _confirmResolve = resolve;
    if (titleEl) titleEl.textContent = title || '请确认';
    msgEl.textContent = msg || '';
    okBtn.textContent = okText || '确定';
    okBtn.classList.toggle('btn-danger', !!danger);
    okBtn.classList.toggle('btn-primary', !danger);
    overlay.style.display = 'flex';
    okBtn.focus();
  });
}

function confirmModalResolve(val) {
  const overlay = document.getElementById('confirmModal');
  if (!overlay) return;
  overlay.style.display = 'none';
  if (_confirmResolve) {
    const r = _confirmResolve;
    _confirmResolve = null;
    r(val);
  }
}

// ==================== 模态键盘与焦点管理 ====================
// 检查单里两处欠账：Esc 只认 OCR/确认框，其它模态关不掉；模态打开时焦点
// 没进去，Tab 会一路跳到被遮住的底层页面。
let _modalOpener = null;

// 最上层可见模态。onlyDismissable=true 只认带 .modal-close 的——lockModal
// 是会话锁，既不能被 Esc 关掉，也不该把焦点交出去。
function topModalOverlay(onlyDismissable) {
  const list = [...document.querySelectorAll('.modal-overlay')].filter(el => {
    if (getComputedStyle(el).display === 'none') return false;
    return !onlyDismissable || !!el.querySelector('.modal-close');
  });
  return list[list.length - 1] || null;
}

function _focusables(root) {
  return [...root.querySelectorAll(
    'a[href],button:not([disabled]),input:not([disabled]),select:not([disabled]),' +
    'textarea:not([disabled]),[tabindex]:not([tabindex="-1"])'
  )].filter(el => {
    const r = el.getBoundingClientRect();
    return r.width > 0 || r.height > 0;
  });
}

function _onModalShown(ov) {
  if (ov.contains(document.activeElement)) return;   // 调用方已自行聚焦（如确认框）
  if (!_modalOpener || !_modalOpener.isConnected) _modalOpener = document.activeElement;
  const first = _focusables(ov)[0];
  if (first) first.focus({ preventScroll: true });
}

function _onModalHidden() {
  const still = topModalOverlay(false);   // 还有下层模态开着 → 焦点还给它
  if (still) {
    const f = _focusables(still)[0];
    if (f) f.focus({ preventScroll: true });
    return;
  }
  const o = _modalOpener;
  _modalOpener = null;
  if (o && o.isConnected) o.focus({ preventScroll: true });   // 归还给触发控件
}

const _modalObserver = new MutationObserver(muts => {
  for (const m of muts) {
    const el = m.target;
    if (!el.classList || !el.classList.contains('modal-overlay')) continue;
    if (getComputedStyle(el).display !== 'none') _onModalShown(el);
    else _onModalHidden();
  }
});
document.querySelectorAll('.modal-overlay').forEach(el => {
  _modalObserver.observe(el, { attributes: true, attributeFilter: ['style'] });
});

// Tab 在模态内循环：已在模态里就首尾互跳，跑到模态外（或压根没进去）就拉回来
document.addEventListener('keydown', e => {
  if (e.key !== 'Tab') return;
  if (document.querySelector('.sc-rebind.capturing')) return;   // 快捷键捕获中让路
  const ov = topModalOverlay(false);
  if (!ov) return;
  const items = _focusables(ov);
  if (!items.length) { e.preventDefault(); return; }
  const first = items[0], last = items[items.length - 1];
  const inside = ov.contains(document.activeElement);
  if (e.shiftKey) {
    if (!inside || document.activeElement === first) { e.preventDefault(); last.focus(); }
  } else if (!inside || document.activeElement === last) {
    e.preventDefault(); first.focus();
  }
});

function animateNumber(elId, target) {
  const el = document.getElementById(elId);
  const start = parseInt(el.textContent) || 0;
  const duration = 600;
  const startTime = performance.now();

  function step(now) {
    const p = Math.min((now - startTime) / duration, 1);
    el.textContent = Math.round(start + (target - start) * easeOutCubic(p));
    if (p < 1) requestAnimationFrame(step);
  }
  requestAnimationFrame(step);
}
function easeOutCubic(t) { return 1 - Math.pow(1 - t, 3); }

// ==================== 工具函数 ====================
function escapeHtml(str) {
  if (!str) return '';
  return str.replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;');
}

// ==================== 明暗主题切换 ====================
function toggleTheme() {
  const cur = document.documentElement.getAttribute('data-theme');
  const next = cur === 'dark' ? 'light' : 'dark';
  document.documentElement.setAttribute('data-theme', next);
  localStorage.setItem('xy-theme', next);
  _renderThemeIcon(next);
}
(function initTheme() {
  const saved = localStorage.getItem('xy-theme');
  if (saved) {
    document.documentElement.setAttribute('data-theme', saved);
    _renderThemeIcon(saved);
  }
})();
// 主题按钮图标：暗色显示太阳（点了回亮色），亮色显示月亮。全站唯一实现。
function _renderThemeIcon(theme) {
  const t = document.getElementById('themeToggle');
  if (t) t.innerHTML = theme === 'dark' ? ico('sun') : ico('moon');
}

function setVal(id, v) {
  const el = document.getElementById(id);
  if (!el || !v) return;
  el.value = v;
  el.dispatchEvent(new Event('input'));
}

// 把 {mods:[...], key:"..."} 渲染成展示串，如 "Ctrl+Shift+O"
function fmtShortcut(sc) {
  if (!sc || !sc.key) return '未设置';
  const names = { ctrl: 'Ctrl', shift: 'Shift', alt: 'Alt', meta: 'Win' };
  const mods = (sc.mods || []).map(m => names[m] || m).join('+');
  const k = sc.key.length === 1 ? sc.key.toUpperCase() : sc.key;
  return mods ? (mods + '+' + k) : k;
}

// 从 keydown 事件解析出组合键描述
function comboFromEvent(e) {
  const mods = [];
  if (e.ctrlKey)  mods.push('ctrl');
  if (e.shiftKey) mods.push('shift');
  if (e.altKey)   mods.push('alt');
  if (e.metaKey)  mods.push('meta');
  let key = e.key;
  if (key === ' ') key = 'Space';
  else if (key.length === 1) key = key.toLowerCase();   // 字母统一小写
  return { mods, key };
}

// 组合键精确匹配（修饰键集合 + 主键 都要一致）
function comboEquals(sc, evt) {
  if (!sc || !sc.key || !evt) return false;
  const a = (sc.mods || []).slice().sort().join(',');
  const b = evt.mods.slice().sort().join(',');
  if (a !== b) return false;
  const k = sc.key.length === 1 ? sc.key.toLowerCase() : sc.key;
  return k === evt.key;
}


Object.assign(window, { confirmModalResolve, topModalOverlay, toggleTheme, APP_SETTINGS, AUTH, DEFAULT_PASSWORD });

// ====== module: shell.js ======

// 严重度元数据：图标 + 文字（色盲可用）
const SEV_META = {
  high:   { icon: 'ban', label: '严重', cls: 'danger' },
  medium: { icon: 'warning', label: '警告', cls: 'warning' },
  low:    { icon: 'info', label: '提示', cls: 'info' },
};

// 窄屏（≤1024px）侧边栏抽屉：展开/收起 + 遮罩
function toggleSidebar() {
  const sb = document.querySelector('.sidebar');
  const bd = document.querySelector('.sidebar-backdrop');
  const open = sb.classList.toggle('open');
  if (bd) bd.classList.toggle('show', open);
}
function closeSidebar() {
  const sb = document.querySelector('.sidebar');
  const bd = document.querySelector('.sidebar-backdrop');
  if (sb) sb.classList.remove('open');
  if (bd) bd.classList.remove('show');
}

function switchPage(pageName, navEl) {
  // 窄屏折叠下切换页面后自动收起侧边栏
  closeSidebar();
  // 切换导航高亮
  document.querySelectorAll('.nav-cell').forEach(el => el.classList.remove('active'));
  if (navEl) navEl.classList.add('active');

  // 切换页面显示
  document.querySelectorAll('.page').forEach(p => p.classList.remove('active'));
  const target = document.getElementById('page-' + pageName);
  if (target) target.classList.add('active');

  // 质控页有 hero 大标题，顶栏标题让位（避免同屏两个「报告质控」）。
  // 不用 CSS body:has()——那会让每次 DOM 变更触发全文档样式重算。
  document.body.classList.toggle('on-qc-page', pageName === 'qc');

  // 更新标题
  const info = PAGE_TITLES[pageName] || {};
  document.getElementById('pageTitle').textContent = info.title || '';
  document.getElementById('pageSubtitle').textContent = info.sub || '';

  // 页面加载时自动拉取数据
  if (pageName === 'dashboard') loadDashboard();
  if (pageName === 'samples') loadSamples();
  if (pageName === 'rules') { loadRules(); loadRulesConfig(true); }
  if (pageName === 'queue') loadQueue();
  if (pageName === 'users') loadUsers();
  if (pageName === 'shortcuts') {   // 快捷键设置页：渲染当前配置 + 查询后台热键授权状态
    if (typeof renderShortcuts === 'function') renderShortcuts();
    if (typeof updateShortcutHints === 'function') updateShortcutHints();
    if (typeof refreshHotkeyHint === 'function') refreshHotkeyHint(false);
  }
  if (pageName === 'ris') loadRisPage();  // 数据接入页加载
  if (pageName === 'feedback') loadFeedback();  // 反馈审核页加载
  if (pageName === 'audit') loadAudit();  // 审计日志页加载
}

// ==================== 角色 UI 适配 + 用户管理 ====================
function applyRoleUI() {
  const isAdmin = AUTH.role === 'admin';
  document.querySelectorAll('[data-admin-only]').forEach(el => {
    el.style.display = isAdmin ? '' : 'none';
  });
  // 侧边宫格：按分组独立计算「可见项」为奇数 → 该组最后一项跨满整行。
  // 不能用 DOM :last-child:nth-child(odd)，隐藏的「用户管理」会干扰判断。
  document.querySelectorAll('#sidebar .nav-cell').forEach(el => el.classList.remove('span-full'));
  document.querySelectorAll('#sidebar .nav-grid').forEach(grid => {
    const cells = [...grid.querySelectorAll('.nav-cell')].filter(el => el.offsetParent !== null);
    if (cells.length % 2 === 1 && cells.length > 1) {
      cells[cells.length - 1].classList.add('span-full');
    }
  });
  const sub = document.getElementById('userMenuSub');
  if (sub) sub.textContent = (isAdmin ? '系统管理员' : '医生') + ' · ' + (AUTH.empId || '');
}

async function loadUsers() {
  try {
    const res = await apiFetch('/api/v1/accounts');
    const d = await res.json();
    const users = d.data || [];
    // 拉取科室列表填充下拉
    let depts = [];
    try {
      const dr = await apiFetch('/api/v1/departments');
      const dd = await dr.json();
      depts = dd.data || [];
    } catch (e) { console.warn('load departments failed', e); }
    const tbody = document.getElementById('usersBody');
    tbody.innerHTML = users.map(u => {
      const opts = ['<option value="">-- 未分配 --</option>']
        .concat(depts.map(dp =>
          `<option value="${dp.id}" ${u.dept_id === dp.id ? 'selected' : ''}>${escapeHtml(dp.name)}</option>`))
        .join('');
      // 这些计算必须在 return 模板字面量之前：写进模板里会把整段 JS 当成字符串，
      // 且未闭合的反引号会让 app.bundle.js 直接 SyntaxError（整个 SPA 白屏）。
      const isSelf = u.emp_id === AUTH.empId;
      const statusTag = u.disabled
        ? '<span class="tag warning">已停用</span>'
        : '<span class="tag success">正常</span>';
      const disabledBtn = isSelf ? '' :
        `<button class="btn ${u.disabled ? 'btn-primary' : 'btn-outline'} btn-sm" onclick="toggleUserDisabled('${escapeHtml(u.emp_id)}', ${u.disabled ? 'false' : 'true'})">${u.disabled ? '启用' : '停用'}</button>`;
      return `
      <tr>
        <td>${escapeHtml(u.emp_id)}</td>
        <td>${escapeHtml(u.name || '--')}</td>
        <td>${statusTag}</td>
        <td>
          <select onchange="changeUserRole('${escapeHtml(u.emp_id)}', this.value)" ${isSelf ? 'disabled' : ''}>
            <option value="admin" ${u.role === 'admin' ? 'selected' : ''}>管理员</option>
            <option value="doctor" ${u.role === 'doctor' ? 'selected' : ''}>医生</option>
          </select>
        </td>
        <td>
          <select onchange="changeUserDept('${escapeHtml(u.emp_id)}', this.value ? parseInt(this.value, 10) : null)">
            ${opts}
          </select>
        </td>
        <td style="white-space:nowrap;">
          <button class="btn btn-outline btn-sm" onclick="resetUserPwd('${escapeHtml(u.emp_id)}')">${ico('key','ico-sm')} 重置密码</button>
          ${disabledBtn}
        </td>
      </tr>`;
    }).join('');
  } catch (e) { console.error(e); }
}

async function changeUserRole(empId, role) {
  const roleName = role === 'admin' ? '管理员' : '医生';
  if (!(await confirmAction('修改角色', `确认将 ${empId} 的角色改为 ${roleName}？`))) return;
  const res = await apiFetch('/api/v1/accounts/' + encodeURIComponent(empId) + '/role', {
    method: 'POST', body: JSON.stringify({ role })
  });
  const d = await res.json();
  toast(d.ok ? '角色已更新' : ('失败：' + (d.message || '')), d.ok ? 'success' : 'error');
  if (d.ok) loadUsers();
}

async function toggleUserDisabled(empId, disabled) {
  const act = disabled ? '停用' : '启用';
  if (!(await confirmAction(act + '账号', `确认${act} ${empId} 的账号？${disabled ? '停用后该账号将无法登录。' : ''}`,
                            disabled, act))) return;
  const res = await apiFetch('/api/v1/accounts/' + encodeURIComponent(empId) + '/disabled', {
    method: 'POST', body: JSON.stringify({ disabled })
  });
  const d = await res.json();
  toast(d.ok ? (act + '成功') : ('失败：' + (d.message || '')), d.ok ? 'success' : 'error');
  if (d.ok) loadUsers();
}

async function changeUserDept(empId, deptId) {
  const res = await apiFetch('/api/v1/accounts/' + encodeURIComponent(empId) + '/dept', {
    method: 'POST', body: JSON.stringify({ dept_id: deptId })
  });
  const d = await res.json();
  toast(d.ok ? '科室已更新' : ('失败：' + (d.message || '')), d.ok ? 'success' : 'error');
  if (d.ok) loadUsers();
}

async function resetUserPwd(empId) {
  const pw = prompt('输入新密码（至少 8 位，或使用默认密码 12345）：');
  if (!pw || (pw !== DEFAULT_PASSWORD && pw.length < 8)) { toast('密码至少 8 位（或使用默认密码 12345）', 'error'); return; }
  const res = await apiFetch('/api/v1/accounts/' + encodeURIComponent(empId) + '/password', {
    method: 'POST', body: JSON.stringify({ password: pw })
  });
  const d = await res.json();
  toast(d.ok ? '密码已重置' : ('失败：' + (d.message || '')), d.ok ? 'success' : 'error');
}

async function addDepartment() {
  const name = prompt('输入新科室名称：');
  if (!name || !name.trim()) return;
  const res = await apiFetch('/api/v1/departments', {
    method: 'POST', body: JSON.stringify({ name: name.trim() })
  });
  const d = await res.json();
  toast(d.ok ? '科室已创建' : ('失败：' + (d.message || '')), d.ok ? 'success' : 'error');
  if (d.ok) loadUsers();
}

// ==================== 添加用户（2027-01-02 新增） ====================
// 工号（登录名）/ 姓名 / 角色 / 科室 / 初始密码（默认 12345）。管理员专属入口。
async function openAddUser() {
  const errEl = document.getElementById('addUserErr');
  if (errEl) errEl.textContent = '';
  const empEl = document.getElementById('addUserEmpId');
  const nameEl = document.getElementById('addUserName');
  const roleEl = document.getElementById('addUserRole');
  const pwdEl = document.getElementById('addUserPwd');
  if (empEl) empEl.value = '';
  if (nameEl) nameEl.value = '';
  if (roleEl) roleEl.value = 'doctor';
  if (pwdEl) pwdEl.value = DEFAULT_PASSWORD;
  // 科室下拉：每次打开都拉最新列表（可能刚新增过科室）
  const deptEl = document.getElementById('addUserDept');
  if (deptEl) {
    deptEl.innerHTML = '<option value="">-- 未分配 --</option>';
    try {
      const r = await apiFetch('/api/v1/departments');
      const d = await r.json();
      (d.data || []).forEach(dp => {
        const o = document.createElement('option');
        o.value = String(dp.id);
        o.textContent = dp.name;
        deptEl.appendChild(o);
      });
    } catch (e) { /* 科室列表拉不到也能建用户（科室留空） */ }
  }
  const modal = document.getElementById('addUserModal');
  if (modal) modal.style.display = 'flex';
  if (empEl) empEl.focus();
}

function closeAddUser() {
  const modal = document.getElementById('addUserModal');
  if (modal) modal.style.display = 'none';
}

async function submitAddUser() {
  const val = id => { const el = document.getElementById(id); return el ? el.value : ''; };
  const empId = (val('addUserEmpId') || '').trim();
  const name = (val('addUserName') || '').trim();
  const role = val('addUserRole') || 'doctor';
  const deptRaw = val('addUserDept');
  const deptId = deptRaw ? parseInt(deptRaw, 10) : null;
  const pwd = val('addUserPwd') || '';
  const errEl = document.getElementById('addUserErr');
  const showErr = m => { if (errEl) errEl.textContent = m || ''; };
  showErr('');
  if (!empId) { showErr('请填写工号（登录名）'); return; }
  if (!pwd) { showErr('请填写初始密码（默认 12345）'); return; }
  if (pwd !== DEFAULT_PASSWORD && pwd.length < 8) {
    showErr('密码至少 8 位（或使用默认密码 12345）'); return;
  }
  const btn = document.getElementById('btnAddUser');
  if (btn) btn.disabled = true;
  try {
    const res = await apiFetch('/api/v1/accounts', {
      method: 'POST',
      body: JSON.stringify({ emp_id: empId, password: pwd, name, role, dept_id: deptId })
    });
    const d = await res.json();
    if (!d.ok) throw new Error(d.message || '创建失败');
    closeAddUser();
    toast('用户已创建：' + empId, 'success');
    loadUsers();
  } catch (e) {
    showErr(e.message || '创建失败');
  } finally {
    if (btn) btn.disabled = false;
  }
}

// 添加用户模态内回车即提交（与登录闸门一致；IME 选词回车不提交）
document.addEventListener('keydown', function (e) {
  if (e.key !== 'Enter' || e.isComposing || e.keyCode === 229) return;
  const modal = document.getElementById('addUserModal');
  if (!modal || getComputedStyle(modal).display === 'none') return;
  const t = e.target;
  if (t && t.tagName === 'INPUT') { e.preventDefault(); submitAddUser(); }
});

// ==================== 审计日志 ====================
let AUTH_PAGE = 1;
const ACTION_LABELS = {
  login_success: '登录成功', login_failed: '登录失败', login_locked: '账号锁定',
  account_created: '创建账号', role_changed: '角色变更', password_reset: '密码重置',
  dept_changed: '科室变更', department_created: '创建科室',
};

async function loadAudit(page) {
  if (page === undefined) page = 1;
  if (page < 1) page = 1;
  AUTH_PAGE = page;
  const action = document.getElementById('auditFilterAction').value;
  const empId = document.getElementById('auditFilterEmpId').value.trim();
  const start = document.getElementById('auditFilterStart')?.value.trim() || '';
  const end = document.getElementById('auditFilterEnd')?.value.trim() || '';
  const params = new URLSearchParams({ page: String(page), page_size: '50' });
  if (action) params.set('action', action);
  if (empId) params.set('emp_id', empId);
  if (start) params.set('start', start);
  if (end) params.set('end', end);
  try {
    const res = await apiFetch('/api/v1/admin/audit-logs?' + params.toString());
    const d = await res.json();
    const data = d.data || {};
    const items = data.items || [];
    const tbody = document.getElementById('auditBody');
    if (items.length === 0) {
      tbody.innerHTML = '<tr><td colspan="5" style="text-align:center;color:var(--text-muted);padding:32px;">暂无记录</td></tr>';
    } else {
      tbody.innerHTML = items.map(it => {
        const label = ACTION_LABELS[it.action] || it.action;
        const detail = it.detail || '';
        const ts = it.ts ? it.ts.replace('T', ' ').substring(0, 19) : '';
        return `<tr>
          <td style="white-space:nowrap;font-size:12px;">${escapeHtml(ts)}</td>
          <td style="white-space:nowrap;">${escapeHtml(it.emp_id)}</td>
          <td style="white-space:nowrap;"><span class="badge badge-info">${escapeHtml(label)}</span></td>
          <td style="font-size:12px;color:var(--text-secondary);max-width:400px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;" title="${escapeHtml(detail)}">${escapeHtml(detail) || '--'}</td>
          <td style="white-space:nowrap;font-size:12px;">${escapeHtml(it.ip || '--')}</td>
        </tr>`;
      }).join('');
    }
    // 分页信息
    const pages = data.pages || 1;
    const total = data.total || 0;
    document.getElementById('auditTotalInfo').textContent = '共 ' + total + ' 条';
    document.getElementById('auditPageInfo').textContent = '第 ' + page + ' / ' + pages + ' 页';
    document.getElementById('auditPrevBtn').disabled = page <= 1;
    document.getElementById('auditNextBtn').disabled = page >= pages;
  } catch (e) { console.error('loadAudit failed', e); }
}

function gotoPage(pageName) {
  switchPage(pageName, document.querySelector(`.nav-cell[data-page="${pageName}"]`));
}


Object.assign(window, { switchPage, closeSidebar, toggleSidebar, loadUsers, changeUserRole, changeUserDept, toggleUserDisabled, resetUserPwd, addDepartment, openAddUser, closeAddUser, submitAddUser, loadAudit, gotoPage });

// ====== module: qc.js ======

// ==================== 录入来源 / OCR 置信度（2027-01-02） ====================
// 给入库样本打「来源」标记（manual/paste/clipboard/ocr_screen/ocr_file/sample…），
// OCR 来源附带整体平均置信度。目的：区分「报告本身的错」与「OCR 识别引入的错」，
// 后续统计/复核可过滤，不再把 OCR 错字混成报告质量缺陷。
let _reportSource = 'manual';
let _reportOcrConfidence = null;
function setReportSource(src, conf = null) {
  _reportSource = String(src || 'manual');
  _reportOcrConfidence = (typeof conf === 'number' && isFinite(conf)) ? conf : null;
}
function getReportSource() {
  return { source: _reportSource, ocr_confidence: _reportOcrConfidence };
}

// ==================== 字数统计 ====================
// 用户一旦手动编辑（input 事件），内容就不再是「剪贴板自动分栏」的产物，
// 必须清掉 fromClip 标记，否则后续剪贴板报告会覆盖掉用户改过的内容。
// 同时更新来源：OCR 内容被人工改过 → ocr_*_edited；其它情况回归 manual。
document.getElementById('findingsText').addEventListener('input', function() {
  document.getElementById('findingsCount').textContent = this.value.length + ' 字';
  delete this.dataset.fromClip;
  if (_reportSource.indexOf('ocr') === 0) _reportSource += '_edited';
  else _reportSource = 'manual';
});
document.getElementById('impressionText').addEventListener('input', function() {
  document.getElementById('impressionCount').textContent = this.value.length + ' 字';
  delete this.dataset.fromClip;
  if (_reportSource.indexOf('ocr') === 0) _reportSource += '_edited';
  else _reportSource = 'manual';
});

// hero 元信息摘要：表单一改就同步（2026-12-26 Revanto 重构）
['mPatient', 'mGender', 'mSite', 'mLaterality'].forEach(function(id) {
  const el = document.getElementById(id);
  if (el) {
    el.addEventListener('input', _syncHeroMeta);
    el.addEventListener('change', _syncHeroMeta);
  }
});

// 诊断标题正则：识别报告 / 粘贴分栏 / 切分 三处共用这一份，判据永不漂。
// 「描述+诊断」结构的判据是**标题不在行首**（m.index > 0，说明前面有描述正文），
// 而不是文本长度——聊天里的「结论：…」标题总在开头，会被直接排除。
const CLIP_IMP_HEADING = /(?:^|\n)\s*(?:[（(]?\d+[)）]?[.、．]?\s*)?(影像诊断|诊断印象|影像结论|诊断意见|诊断结论|结论|印象|impression|conclusion)\s*[:：]?\s*/i;

// ==================== 粘贴即分栏 ====================
// 在描述/诊断输入框粘贴时，若剪贴板是"含诊断标题的整段报告"，自动分栏填入两框并质控。
// 只在满足以下条件时接管：内容包含诊断标题关键词且该标题不在行首（说明是整段全文）。
function _pasteAutoSplit(target, pasted) {
  const t = (pasted || '').trim();
  if (!t) return false;
  // 仅当明显是"描述+诊断"整段报告时才接管，避免打断普通粘贴。
  // 判据复用 CLIP_IMP_HEADING（与 isReportLike 同一份），两处不会漂。
  const m = t.match(CLIP_IMP_HEADING);
  if (!m || m.index <= 0) return false;
  const { findings, impression } = splitReportSections(t);
  // 无论粘到哪个框，净效果都是「描述→描述框、诊断→诊断框」，无需按 target 调换。
  // 走 _fillFromText 统一打 fromClip 标记 + 刷字数（两份实现会漂）。
  _fillFromText(findings, impression);
  toast('检测到整段报告，已自动分栏填位', 'success');
  // 与剪贴板同一条链路：先回填 meta（R1/R3/R6/R18/R21 全靠它），再跑质控。
  // 函数是 async 但调用方是同步的 paste 事件，故用 then 串起来（同 onClipboardCopy）。
  _fillMetaFromReport(t, findings, impression).then(function () {
    setTimeout(() => { if (typeof runQC === 'function') runQC(); }, 60);
  }).catch(function () {
    setTimeout(() => { if (typeof runQC === 'function') runQC(); }, 60);
  });
  return true;
}

['findingsText', 'impressionText'].forEach(function(id) {
  const el = document.getElementById(id);
  el.addEventListener('paste', function(e) {
    // 浏览器默认 paste 前拦截：取剪贴板文本判断是否整段报告
    const raw = (e.clipboardData || {}).getData ? e.clipboardData.getData('text') : '';
    if (raw && _pasteAutoSplit(el, raw)) {
      e.preventDefault();   // 已接管分栏，阻止默认粘贴
    }
  });
});

// ==================== 报告质控：运行引擎 ====================
// 侧别取值：优先取独立下拉框；为空时从「项目/检查部位」自由文本派生，
// 让后台 R11-SIDE（项目 vs 描述/诊断 左右比对）在常见录入方式下都能启动。
function effectiveLaterality() {
  const lat = (document.getElementById('mLaterality') || {}).value || '';
  if (lat.trim()) return lat.trim();
  const site = (document.getElementById('mSite') || {}).value || '';
  if (/双|两|左右/.test(site)) return '双侧';
  if (/左/.test(site) && !/右/.test(site)) return '左';
  if (/右/.test(site) && !/左/.test(site)) return '右';
  return '';
}

let _qcRunning = false;        // 运行中标志：防止连击/快捷键重复提交
function _setRunQcBusy(on) {
  const btn = document.getElementById('btnRunQc');
  if (!btn) return;
  btn.disabled = on;
  const sc = (APP_SETTINGS && APP_SETTINGS.shortcuts && APP_SETTINGS.shortcuts.run_qc) || { key: 'Enter', mods: ['ctrl'] };
  const label = document.getElementById('btnRunQcLabel');
  if (label) label.innerHTML = on ? (ico('hourglass','ico-sm') + ' 质控运行中…') : ('运行质控 ' + fmtShortcut(sc));
  btn.classList.toggle('btn-busy', on);
}
async function runQC() {
  if (_qcRunning) { toast('质控正在运行，请稍候', 'warn'); return false; }
  // 输入框仅质控页存在；剪贴板/热键后台触发时若未切页则为 null，须保护
  const fEl = document.getElementById('findingsText');
  const iEl = document.getElementById('impressionText');
  if (!fEl || !iEl) { toast('请先在质控页输入描述/结论', 'warn'); return false; }
  const findings = fEl.value.trim();
  const impression = iEl.value.trim();

  if (!findings && !impression) {
    toast('请输入影像描述或结论文本', 'error');
    return false;
  }
  _qcRunning = true;
  _setRunQcBusy(true);

  // 显示加载状态（元素可能不存在：剪贴板/热键触发时若未切到质控页，跳过而不崩）
  // 关键：不能覆盖 findingListContainer 的 innerHTML——那会销毁其子元素
  // findingEmpty/findingList，导致后续 _renderFindingList 里 getElementById
  // 找不到 ul、loading 永远不消失（一直转圈）。只切换子元素显示。
  const fe = document.getElementById('findingEmpty');
  const fl = document.getElementById('findingList');
  if (fe) fe.style.display = 'none';
  if (fl) {
    fl.style.display = 'block';
    fl.innerHTML = '<li class="loading-row"><div class="spinner"></div>正在运行质控引擎...</li>';
  }

  try {
    const report = [findings, impression].filter(Boolean).join('\n');
    const res = await apiFetch('/api/v1/qc/check', {
      method: 'POST',
      body: JSON.stringify({
        report,
        meta: {
          patient:    document.getElementById('mPatient').value,
          gender:     document.getElementById('mGender').value,
          age:        document.getElementById('mAge').value,
          modality:   document.getElementById('mModality').value,
          applied_site: document.getElementById('mSite').value,
          laterality: effectiveLaterality(),
          user_id:    (document.getElementById('mUser') || {}).value || APP_SETTINGS.emp_id,
        }
      })
    });

    const data = await res.json();

    if (!data.ok) {
      throw new Error(data.message || '引擎执行失败');
    }

    // FastAPI 返回 score 为中文维度键、findings 用 error_type；映射为前端期望结构
    const scoreMap = { '准确性': 'accuracy', '完整性': 'completeness', '规范性': 'normalization', '及时性': 'timeliness' };
    const scoreObj = data.data.score || {};
    const scores = {};
    for (const [k, v] of Object.entries(scoreObj)) scores[scoreMap[k] || k] = v;
    const qcFindings = (data.data.findings || []).map(f => ({ ...f, category: f.error_type }));
    renderQCResult({ findings: qcFindings, scores });
    return true;

  } catch (err) {
    console.error(err);
    _showQcError(err);
    return false;   // 返回失败标志，调用方（ocrOneClick）据此停止后续入库
  } finally {
    _qcRunning = false;
    _setRunQcBusy(false);
  }
}

// 可操作的错误提示：区分网络/后端/引擎错误，给出排查建议
function _showQcError(err) {
  const msg = (err && err.message) || String(err);
  let hint = '';
  let icon = 'warning';
  if (/fetch|Failed to fetch|NetworkError|网络|connect/i.test(msg)) {
    icon = 'globe';
    hint = '无法连接质控服务。请确认：<br>① 后端服务已启动（桌面版双击启动器）<br>② 网络正常，端口未被占用';
  } else if (/500|500 Internal|service error/i.test(msg)) {
    icon = 'wrench';
    hint = '后端处理出错（500）。请查看同目录 crash.log 获取详细堆栈，或重启服务后重试。';
  } else if (/401|403|未授权|无权限/i.test(msg)) {
    icon = 'lock';
    hint = '鉴权失败。请重新登录后重试；若持续出现请联系管理员检查账号权限。';
  } else if (/timeout|超时|timed out/i.test(msg)) {
    icon = 'clock';
    hint = '请求超时。可能是报告过长或引擎繁忙，请稍后重试或精简报告内容。';
  } else if (/empty|为空|无文本/i.test(msg)) {
    icon = 'file';
    hint = '未识别到有效文本，请在「影像描述 / 影像诊断」输入框填写内容。';
  } else {
    hint = '发生未知错误，请截图反馈给管理员，并附上操作步骤。';
  }
  // 错误也显示在 findingList(ul) 内，保持 findingEmpty/findingList 子元素结构
  // （不覆盖 findingListContainer.innerHTML，否则下次 runQC 找不到 ul 又转圈）
  const errBox = document.getElementById('findingList');
  const emptyEl = document.getElementById('findingEmpty');
  if (emptyEl) emptyEl.style.display = 'none';
  if (errBox) {
    errBox.style.display = 'block';
    errBox.innerHTML =
      `<li class="error-row"><div class="empty-icon">${ico(icon,'ico-xl')}</div>` +
      `<p><b>质控运行出错</b></p><p style="font-size:12px;color:var(--text-muted)">${hint}</p>` +
      `<p style="font-size:11px;color:var(--text-muted);opacity:.7">${escapeHtml(msg)}</p></li>`;
  }
  toast('质控运行出错: ' + msg, 'error');
}

let _qcAllFindings = [];        // 最近一次质控全部发现（供严重度筛选）
let _qcSevFilter = 'all';       // 当前严重度筛选
let _qcAnnoText = '';           // 原文标注：报告全文（描述+结论拼接，与 span 对齐）
let _qcAnnoFindings = [];       // 原文标注用 finding（含 span）

function renderQCResult(data) {
  const { findings, scores } = data;
  _qcAllFindings = findings || [];
  _qcSevFilter = 'all';

  // 保存原文标注数据：报告原文 = 描述 + 结论（与 /api/v1/qc/check 的 report 拼接一致）
  const fEl2 = document.getElementById('findingsText');
  const iEl2 = document.getElementById('impressionText');
  _qcAnnoText = [fEl2 && fEl2.value, iEl2 && iEl2.value].filter(Boolean).join('\n');
  _qcAnnoFindings = (_qcAllFindings || []).filter(f => Array.isArray(f.span) && f.span.length === 2 && f.span[1] > f.span[0]);

  // 渲染评分
  renderScore('scoreAcc', 'accuracy', scores.accuracy || 0);
  renderScore('scoreComp', 'completeness', scores.completeness || 0);
  renderScore('scoreNorm', 'normalization', scores.normalization || 0);
  renderScore('scoreTime', 'timeliness', scores.timeliness || 0);

  // 渲染发现列表（按严重度筛选后）
  _renderFindingList();
  // 同步刷新原文标注视图（若当前在标注页）
  renderAnnotatedText();
}

// 质控发现卡片：问题列表 / 原文标注 两个 tab 切换
function showQcTab(tab) {
  const listBox = document.getElementById('findingList');
  const anno = document.getElementById('annoView');
  const empty = document.getElementById('findingEmpty');
  const btnL = document.getElementById('qctabList');
  const btnA = document.getElementById('qctabAnno');
  if (btnL) {
    btnL.classList.toggle('active', tab === 'list');
    btnL.setAttribute('aria-selected', tab === 'list');
  }
  if (btnA) {
    btnA.classList.toggle('active', tab === 'anno');
    btnA.setAttribute('aria-selected', tab === 'anno');
  }
  if (listBox) listBox.setAttribute('aria-hidden', tab !== 'list');
  if (empty) empty.setAttribute('aria-hidden', tab !== 'list');
  if (anno) anno.setAttribute('aria-hidden', tab !== 'anno');
  if (tab === 'anno') {
    renderAnnotatedText();   // 每次进入都刷新
    if (listBox) listBox.style.display = 'none';
    if (empty) empty.style.display = 'none';
    if (anno) anno.style.display = 'block';
  } else {
    if (anno) anno.style.display = 'none';
    _renderFindingList();    // 恢复列表视图
  }
}

// 原文标注：把发现按 span 高亮在原文对应位置（红=严重/橙=警告/灰=提示）
function renderAnnotatedText() {
  const box = document.getElementById('annoView');
  if (!box) return;
  const text = _qcAnnoText;
  if (!text) { box.innerHTML = ''; return; }
  const fds = _qcAnnoFindings;
  if (!fds.length) {
    box.innerHTML = '<div class="empty-state" style="padding:16px"><div class="empty-icon">' + ico('check-circle','ico-xl') + '</div><p>未发现需要标注的问题</p></div>';
    return;
  }
  // 按 span 收集高亮片段（span 相对全文，可直接切）
  const marks = fds.map(f => ({
    s: f.span[0], e: f.span[1], sev: f.severity || 'low', msg: f.message || ''
  })).sort((a, b) => a.s - b.s);
  // 去重叠：后面的标记不覆盖已标记区间（取更严重者优先——已排序则保留先出现）
  let html = '', pos = 0;
  const sevCls = { high: 'anno-danger', medium: 'anno-warning', low: 'anno-info' };
  for (const m of marks) {
    const s = Math.max(pos, m.s), e = Math.max(s, m.e);
    if (s > text.length) break;
    html += escapeHtml(text.slice(pos, s));
    const seg = text.slice(s, e);
    if (seg) {
      html += `<mark class="anno-mark ${sevCls[m.sev] || 'anno-info'}" title="${escapeHtml(m.msg)}">${escapeHtml(seg)}</mark>`;
    }
    pos = e;
  }
  html += escapeHtml(text.slice(pos));
  box.innerHTML =
    `<div class="anno-legend"><span class="anno-legend-item"><i class="anno-swatch anno-danger"></i>严重</span>` +
    `<span class="anno-legend-item"><i class="anno-swatch anno-warning"></i>警告</span>` +
    `<span class="anno-legend-item"><i class="anno-swatch anno-info"></i>提示</span></div>` +
    `<div class="anno-text">${html}</div>`;
}

function _renderFindingList() {
  // 这些元素仅在质控页存在；剪贴板/热键在非质控页触发时可能为 null，须保护
  const listEl = document.getElementById('findingList');
  const countEl = document.getElementById('findingCount');
  const filterBar = document.getElementById('findingFilterBar');
  const listContainer = document.getElementById('findingListContainer');

  const findings = _qcAllFindings;
  const emptyEl = document.getElementById('findingEmpty');
  // 空结果：显示空态（findingEmpty），隐藏 ul——不再覆盖容器 innerHTML
  if (!findings || findings.length === 0) {
    if (emptyEl) emptyEl.style.display = 'block';
    if (listEl) listEl.style.display = 'none';
    if (countEl) countEl.textContent = '0 条';
    if (filterBar) filterBar.style.display = 'none';
    return;
  }

  const filtered = _qcSevFilter === 'all'
    ? findings
    : findings.filter(f => (f.severity || 'low') === _qcSevFilter);

  if (filterBar) filterBar.style.display = 'flex';
  if (countEl) countEl.textContent = filtered.length + ' / ' + findings.length + ' 条';
  if (!listEl) return;   // 非质控页：渲染结果留给下次进入质控页时展示
  if (emptyEl) emptyEl.style.display = 'none';
  // 遍历全量 findings 保证 i 为 _qcAllFindings 全局索引（供 applyFindingFix 定位）；
  // 未通过严重度筛选的项用 display:none 隐藏（不影响按钮回调）。
  listEl.innerHTML = findings.map((f, i) => {
    if (_qcSevFilter !== 'all' && (f.severity || 'low') !== _qcSevFilter) return '';
    const m = SEV_META[f.severity] || SEV_META.low;
    // 确定性错别字（R8 词典 / R19 读音推导）：提供「应用修正」——直接把 suggestion 替换进
    // 报告文本（span 定位）并重新质控；同时保留「记入词库」——写入规则库供下次自动识别。
    // 非错别字规则：若引擎给 suggestion 则展示「建议修正」供人工参考；否则不提供按钮。
    const isTypo = f.rule_id === 'R8-TYPO' || f.rule_id === 'R19-HOMOPHONE';
    const hasSug = !!f.suggestion && f.suggestion !== f.snippet;
    let fixBtns = '';
    if (isTypo && hasSug) {
      fixBtns = `
        <button class="btn btn-xs apply-fix-btn" onclick="applyFindingFix(${i})"
          title="把报告中的「${escapeHtml(f.snippet || '')}」改为「${escapeHtml(f.suggestion || '')}」并重新质控">${ico('edit','ico-sm')} 应用修正</button>
        <button class="btn btn-xs learn-btn" onclick="learnTypoFromFinding(this)"
          data-wrong="${escapeHtml(f.snippet || '')}" data-correct="${escapeHtml(f.suggestion || '')}"
          title="把「${escapeHtml(f.snippet || '')}」→「${escapeHtml(f.suggestion || '')}」写入规则库，以后自动识别">${ico('book','ico-sm')} 记入词库</button>`;
    } else if (hasSug) {
      fixBtns = `<span class="sug-text" title="建议修正文本">建议：${escapeHtml(f.suggestion)}</span>`;
    }
    const explainItems = Array.isArray(f.explain) ? f.explain.map(x => String(x || '')).filter(Boolean) : [];
    const explainText = explainItems.join('\n');
    const explainLine = explainItems.length ? `<div class="finding-explain" title="${escapeHtml(explainText)}">
      <div class="finding-explain-preview">${ico('search','ico-sm')} ${escapeHtml(explainItems[0])}</div>
      ${explainItems.length > 1 ? `<details class="finding-explain-more">
        <summary>+${explainItems.length - 1} 条依据</summary>
        <div class="finding-explain-detail">${escapeHtml(explainItems.slice(1).join('\n'))}</div>
      </details>` : ''}
    </div>` : '';
    const basisLine = f.basis ? `<div class="finding-basis"><span class="finding-basis-tag">依据</span><span>${escapeHtml(f.basis)}</span></div>` : '';
    return `
    <li class="finding-item">
      <span class="severity-dot ${f.severity}"></span>
      <span class="sev-badge ${m.cls}">${ico(m.icon,'ico-sm')} ${m.label}</span>
      <div>
        <div class="finding-text ${m.cls}">${escapeHtml(f.message)}</div>
        <div class="finding-meta">${f.rule_id} · ${escapeHtml(f.category || '')}${fixBtns}</div>
        ${basisLine}
        ${explainLine}
      </div>
    </li>`;
  }).join('');

  listEl.style.display = 'block';
}

// 严重度筛选：high / medium / low / all
function setSevFilter(sev) {
  _qcSevFilter = sev;
  document.querySelectorAll('.sev-filter').forEach(b => {
    const on = b.dataset.sev === sev;
    b.classList.toggle('active', on);
    b.setAttribute('aria-selected', on);
  });
  _renderFindingList();
}

// ==================== hero 元信息摘要（2026-12-26 Revanto 重构） ====================
// hero-head 右侧把当前患者/性别/部位/侧别做成只读摘要，随元信息表单变化更新。
// 编辑器仍是下方的 meta-grid；这里是「一眼看到当前是谁」的展示层。
function _syncHeroMeta() {
  const map = [
    ['mPatient', 'heroPatient', '—'],
    ['mGender', 'heroGender', '未知'],
    ['mSite', 'heroSite', '—'],
    ['mLaterality', 'heroLaterality', '无'],
  ];
  map.forEach(function(pair) {
    const src = document.getElementById(pair[0]);
    const dst = document.getElementById(pair[1]);
    if (!dst) return;
    const val = (src && src.value || '').trim();
    dst.textContent = val || pair[2];
  });
}

function renderScore(elId, key, value) {
  const el = document.getElementById(elId);
  // 非质控页（剪贴板/热键后台触发）时 score 元素不存在，直接跳过渲染
  if (!el) return;
  const pct = Math.min(100, Math.max(0, value));
  let cls, label;
  if (pct >= 90) { cls = 'excellent'; label = '优秀'; }
  else if (pct >= 70) { cls = 'good'; label = '良好'; }
  else if (pct >= 50) { cls = 'fair'; label = '一般'; }
  else { cls = 'poor'; label = '待改进'; }

  el.textContent = value.toFixed(1);
  el.className = 'score-val ' + cls;

  // 更新进度条
  const bar = el.closest('.score-item').querySelector('.score-bar-fill');
  if (bar) {
    bar.style.width = pct + '%';
    bar.className = 'score-bar-fill ' + cls;
  }
}

// ==================== 清空输入 ====================
function clearInput() {
  document.getElementById('findingsText').value = '';
  document.getElementById('impressionText').value = '';
  document.getElementById('findingsCount').textContent = '0 字';
  document.getElementById('impressionCount').textContent = '0 字';
  // 2026-12-22：连 meta 一起清。「清空」是医生换到下一位病人时的动作，
  // 只清报告不清 meta = 下一位病人带着上一位的性别/部位去质控（R1/R6/R21 误报）。
  // 这不是可选项：此前点「清空」后 meta 原地不动，是本轮修的那个 bug 的手动版本。
  ['mPatient', 'mGender', 'mAge', 'mModality', 'mSite', 'mLaterality'].forEach(function(id) {
    const el = document.getElementById(id);
    if (el) el.value = '';
  });

  // 同步 hero-meta 只读摘要（2026-12-26 Revanto 重构：hero 显示当前患者摘要）
  _syncHeroMeta();

  // 重置评分
  ['scoreAcc','scoreComp','scoreNorm','scoreTime'].forEach(id => {
    const el = document.getElementById(id);
    el.textContent = '--';
    el.className = 'score-val excellent';
    const bar = el.closest('.score-item').querySelector('.score-bar-fill');
    if (bar) { bar.style.width = '0%'; }
  });

  // 重置发现（只切换子元素显示，不覆盖容器——避免销毁 findingEmpty/findingList）
  const flc = document.getElementById('findingListContainer');
  const fe2 = document.getElementById('findingEmpty');
  const fl2 = document.getElementById('findingList');
  if (fe2) { fe2.style.display = 'block'; fe2.innerHTML =
    '<div class="empty-icon">' + ico('inbox','ico-xl') + '</div><p>运行质控后在此显示发现</p>'; }
  if (fl2) fl2.style.display = 'none';
  const fcnt = document.getElementById('findingCount');
  if (fcnt) fcnt.textContent = '0 条';
}

// ==================== 入库 ====================
async function saveToLibrary() {
  const findings = document.getElementById('findingsText').value.trim();
  const impression = document.getElementById('impressionText').value.trim();
  if (!findings && !impression) { toast('没有可入库的内容', 'error'); return; }

  // 未运行过质控则先跑一次，确保有评分与发现
  if (!document.querySelector('#findingList li')) {
    await runQC();
  }

  try {
    const report = [findings, impression].filter(Boolean).join('\n');
    const res = await apiFetch('/api/v1/samples', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({
        report,
        meta: {
          patient:      document.getElementById('mPatient').value,
          gender:       document.getElementById('mGender').value,
          age:          document.getElementById('mAge').value,
          modality:     document.getElementById('mModality').value,
          applied_site: document.getElementById('mSite').value,
          laterality:   effectiveLaterality(),
          user_id:      (document.getElementById('mUser') || {}).value || APP_SETTINGS.emp_id,
        },
        anonymize: !!APP_SETTINGS.anonymize,
        user_id:   (document.getElementById('mUser') || {}).value || APP_SETTINGS.emp_id,
        source:    getReportSource().source,
        ocr_confidence: getReportSource().ocr_confidence,
      })
    });
    const data = await res.json();
    if (data.ok) {
      toast('已存入样本库（ID=' + (data.data.id || '?') + '）', 'success');
      // 从队列载入的报告，入库成功后自动出队（与桌面版 _dequeue_active 一致）
      if (window.ACTIVE_QUEUE_ID) {
        const qid = window.ACTIVE_QUEUE_ID; window.ACTIVE_QUEUE_ID = null;
        try { await apiFetch('/api/v1/queue/' + encodeURIComponent(qid), { method: 'DELETE' }); } catch (e) {}
        loadQueue(true);
      }
    }
    else toast('入库失败: ' + (data.message || ''), 'error');
  } catch (e) {
    toast('入库请求失败: ' + e.message, 'error');
  }
}

/** 把整段报告粗分为「影像描述 / 影像诊断」两段。
 *  支持常见的报告排版：
 *   - 描述标题：影像描述 / 检查所见 / 影像所见 / 所见 / findings
 *   - 诊断标题：影像诊断 / 诊断印象 / 影像结论 / 诊断意见 / 结论 / 印象 / impression
 *   - 可带冒号、换行、序号（1. 影像诊断：…）
 *  原则：靠前的标题归描述段，靠后的标题归诊断段；诊断标题靠后，未找到时整段视为描述。
 */
function splitReportSections(text) {
  const t = (text || '').trim();
  if (!t) return { findings: '', impression: '' };

  // 诊断标题（可能带序号/冒号/换行）——复用文件顶部 CLIP_IMP_HEADING，
  // 三处（识别/粘贴分栏/切分）共用一份，改一处不会漏另两处。
  const imp = t.match(CLIP_IMP_HEADING);
  if (imp && imp.index > 0) {
    const impText = t.slice(imp.index);
    let findings = t.slice(0, imp.index).trim();
    // 去掉描述段自身的标题（保留正文）
    findings = findings.replace(/^(?:影像描述|检查所见|影像所见|所见|findings|description)\s*[:：]?\s*/i, '').trim();
    // 去掉诊断标题本身（保留诊断正文）
    const impBody = impText.replace(CLIP_IMP_HEADING, '').trim();
    return { findings, impression: impBody };
  }
  // 无诊断标题 → 整段视为描述（去掉可能的描述标题）
  return { findings: t.replace(/^(?:影像描述|检查所见|影像所见|所见|findings|description)\s*[:：]?\s*/i, '').trim(), impression: '' };
}

/** 粘贴剪贴板全文 → 自动分栏（靠前描述、靠后诊断）→ 填入对应输入框 → 自动质控。
 *  返回 Promise<boolean>：是否成功读取剪贴板。
 */
async function pasteAndSplit() {
  try {
    let full = '';
    if (navigator.clipboard && navigator.clipboard.readText) {
      full = await navigator.clipboard.readText();
    }
    if (!full) {
      // 降级：老式浏览器/非安全上下文无 Clipboard API 时提示手动粘贴
      toast('未读取到剪贴板内容，请先点击输入框用 Ctrl+V/Cmd+V 粘贴', 'warn');
      return false;
    }
    full = (full || '').trim();
    if (!full) {
      toast('剪贴板为空', 'warn');
      return false;
    }
    const { findings, impression } = splitReportSections(full);
    // 直接 set value 不触发 input 事件；_fillFromText 统一打 fromClip 标记 + 刷字数
    _fillFromText(findings, impression);
    // 用户主动点按钮 → 不做手打保护，但 meta 同样要回填（否则 R1/R3/R6/R18/R21 全是漏的）
    await _fillMetaFromReport(full, findings, impression);
    setReportSource('paste');
    toast('已自动分栏：影像描述 ' + findings.length + ' 字 / 影像诊断 ' + impression.length + ' 字', 'success');
    // 自动执行质控
    setTimeout(() => { if (typeof runQC === 'function') runQC(); }, 60);
    return true;
  } catch (err) {
    toast('读取剪贴板失败：' + (err && err.message || err), 'warn');
    return false;
  }
}

// ==================== 剪贴板监听（复制即质控，桌面壳轮询推送） ====================
// desktop_app.py 后台线程检测到剪贴板出现新文本后，经 evaluate_js 调用本函数：
// 自动分栏填入描述/诊断 → 刷新字数 → 质控。浏览器环境（无桌面壳）不会触发。
//
// 三道闸门（2026-12-21 重做，原版零过滤，复制个姓名/链接都会冲掉报告框）：
//  1. isReportLike —— 只有看起来像放射报告才接管，复制普通文本一律忽略；
//  2. 报告框里若有用户尚未质控的手打内容 → 不覆盖，弹提示让用户决定；
//  3. 切换开关即时写回后端（_persistClipWatch），重启仍生效；结果按设置可自动置前。

// 判断是否像放射报告：结构判据见文件顶部的 CLIP_IMP_HEADING（与粘贴分栏同一份），
// 再加一个绝对下限挡住纯符号/碎片。
const CLIP_REPORT_MIN_CHARS = 20;
function isReportLike(text) {
  const t = (text || '').trim();
  if (t.length < CLIP_REPORT_MIN_CHARS) return false;
  const m = t.match(CLIP_IMP_HEADING);
  return !!m && m.index > 0;
}

// 报告框是否有用户尚未质控的手打内容（用于防覆盖）。
// 剪贴板自动分栏填入的内容会打 fromClip 标记；带标记的框不算「手打」，
// 未带标记且有内容 → 视为用户手打，剪贴板报告不得覆盖（闸门 2）。
function _qcInputsDirty() {
  const els = [document.getElementById('findingsText'),
               document.getElementById('impressionText')];
  for (const el of els) {
    const v = (el && el.value || '').trim();
    if (!v) continue;
    // 来自剪贴板自动分栏 → 允许被下一份报告覆盖
    if (el.dataset && el.dataset.fromClip === '1') continue;
    // 非空且无剪贴板标记 → 用户手打，脏
    return true;
  }
  return false;
}

// 程序化填入描述/结论两框 + 刷字数 + 打 fromClip 标记。
// 全仓唯一实现：剪贴板监听、粘贴分栏、一键采纳修正（rules.js）都走这里。
// 标记语义 =「这份内容是程序填的，可被下一份报告覆盖」；用户手动编辑即清除。
function _fillFromText(findings, impression, fromClip = true) {
  const fEl = document.getElementById('findingsText');
  const iEl = document.getElementById('impressionText');
  for (const [el, val] of [[fEl, findings], [iEl, impression]]) {
    if (!el) continue;
    el.value = val;
    // 显式设置或清除，避免残留上一位调用者的状态
    if (fromClip) el.dataset.fromClip = '1';
    else delete el.dataset.fromClip;
  }
  const fc = document.getElementById('findingsCount');
  const ic = document.getElementById('impressionCount');
  if (fc) fc.textContent = (findings || '').length + ' 字';
  if (ic) ic.textContent = (impression || '').length + ' 字';
}

// ==================== 报告 → meta 输入框回填 ====================
// 为什么需要：引擎的 R1(性别) / R3(评分标准) / R6(登记部位) / R18(部位器官漏写) /
// R21(部位性别) 五条规则**完全依赖 meta 里的性别/部位/检查方式**，meta 空着时
// 它们静默退出（不报错也不提示）。剪贴板只换描述/结论两框、从不碰 meta →
// ①meta 一直是空的：乳腺报告没写 BI-RADS 不报、登记胸部却写腹部不报（漏报）；
// ②更糟：meta 还留着上一位病人的值 → 干净报告被判出「性别矛盾/部位不符」（误报）。
// 实测「男 52 岁胸部 CT 干净报告 + 上一位女病人的 meta」→ 3 条 high 误报。
//
// 字段可信度（实测 4 份真实报告）：
//   性别 / 年龄 / 部位 / 侧别 —— 抽取准确，直接回填；抽不到就**清空**（关键：
//     不清空 = 上一位病人的部位会留下来污染这份报告）。
//   姓名 —— 抽取器在「患者，男，52岁」这类无标签写法上会抽出泛称词（已修）或留空，
//     但即使修好也可能漏。故只回填**显式标签**抽出的姓名，且不覆盖用户已填的姓名。
//   检查方式 —— 后端 _extract_modality 返回的是「乳腺/前列腺」这类**部位**（用于
//     R3 查 BI-RADS/PI-RADS），与前端下拉框的 CT/DR/MR/XA/US 不是一回事，
//     语义不同不能直接 setVal（会污染 R3 反而漏报）。这里只回填能从正文抽出的
//     英文缩写（CT/MRI/DR…），抽不到保持原值不动。
const _META_MODALITY_RE = /\b(CT|MRI|MR|DR|CR|DSA|XA|US|PET)\b/i;
const _META_MODALITY_MAP = { 'MRI': 'MR', 'CR': 'DR' };

async function _fillMetaFromReport(text, findings, impression) {
  // 前端能自己可靠抽出的只有检查方式缩写（英文，不会与中文部位混淆）
  const mm = (text || '').match(_META_MODALITY_RE);
  if (mm) {
    const v = _META_MODALITY_MAP[mm[1].toUpperCase()] || mm[1].toUpperCase();
    const el = document.getElementById('mModality');
    if (el) el.value = v;
  }

  // 其余走后端唯一实现（与 OCR 回填共用 /api/v1/ocr/meta → engine.extract_meta_full）
  let meta = null;
  try {
    const r = await apiFetch('/api/v1/ocr/meta', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      // basic 传整段：报告头（姓名/性别/年龄）通常在开头，与 OCR 三区语义一致
      body: JSON.stringify({ basic: text || '', findings: findings || '', impression: impression || '' })
    });
    const d = await r.json();
    if (d && d.ok && d.data && d.data.meta) meta = d.data.meta;
  } catch (e) { meta = null; }   // 抽取失败不阻断质控：meta 保持原样，runQC 照常跑

  const setOrClear = (id, v) => {
    const el = document.getElementById(id);
    if (el) el.value = v || '';      // 抽不到就清空——见文件头「字段可信度」
  };
  if (meta) {
    // 姓名：只在后端抽到非空、且当前框是空的时候填。用户手填的姓名优先级更高
    // （抽取器对『患者，张三，男』这类无标签写法仍可能漏抽，但那是漏不是错）。
    const pEl = document.getElementById('mPatient');
    if (pEl && !pEl.value.trim() && meta.patient) pEl.value = meta.patient;
    setOrClear('mGender', meta.gender);
    setOrClear('mAge', meta.age);
    setOrClear('mSite', meta.applied_site);
    setOrClear('mLaterality', meta.laterality);
  } else {
    // 后端抽取失败时，至少要清掉上一位病人的性别/部位/侧别——留着比空着更危险
    setOrClear('mGender', '');
    setOrClear('mAge', '');
    setOrClear('mSite', '');
    setOrClear('mLaterality', '');
  }
  _syncHeroMeta();
}

async function onClipboardCopy(text) {
  if (!text || !text.trim()) return;
  if (!isReportLike(text)) return;                 // 闸门 1：非报告文本，静默忽略
  if (_qcInputsDirty()) {                            // 闸门 2：框里有手打内容，不覆盖
    toast('检测到剪贴板报告，但描述/诊断框有你尚未质控的内容，未自动填入', 'warn');
    return;
  }
  const { findings, impression } = splitReportSections(text);
  // 填框与 meta 回填都做完才跑质控——**只跑一次**。
  // 早先想过「先跑一次再用新 meta 重跑」，但 runQC 有 _qcRunning 防重入标志，
  // 第二次会被直接拦下，用户看到的反而是 meta 还空着时的漏报结果。
  // 本地 127.0.0.1 往返 + 0.5ms 抽取，延迟在 50ms 内，感知不到。
  _fillFromText(findings, impression);
  await _fillMetaFromReport(text, findings, impression);   // 失败内部吞掉，不阻断
  setReportSource('clipboard');
  toast('检测到剪贴板新报告，已分栏填入并质控', 'success');
  // 闸门 3：按设置决定是否「打断」当前操作（默认开，批量复制时可关）。
  // 关掉时既不改页面也不抢焦点——医生还在 PACS 或设置页，结果在后台出，
  // 稍后自己切回来看（质控页 DOM 常驻，runQC 不依赖 active 类）。
  const focusOn = !!(APP_SETTINGS && APP_SETTINGS.clip_watch_focus !== false);
  if (focusOn) {
    // 切到质控页（runQC 依赖质控页里的 findingList/findingEmpty，结果也要看得见）
    if (document.getElementById('page-qc')) {
      switchPage('qc', document.querySelector('.nav-cell[data-page="qc"]'));
    }
    // 桥方法名是 show_app（下划线）——与 hide_app/minimize_app 一致；
    // 写成驼峰 showApp 会静默失效（本仓此类事故高发，见 AGENTS.md §7）。
    if (window.pywebview && window.pywebview.api && window.pywebview.api.show_app) {
      window.pywebview.api.show_app().catch(function () {});
    }
  }
  // 不在这里清 fromClip 标记：清掉后下一份报告会把这些自动填入的内容当成
  // 「用户手打」而拒绝覆盖，复制即质控就只生效一次。标记只在用户手动
  // input 编辑时清除（见文件开头两个字数统计监听）。
  setTimeout(() => { if (typeof runQC === 'function') runQC(); }, 60);
}

// 设置页「监听剪贴板」开关 → 调桌面壳原生桥 + 即时写回后端持久化
function toggleClipWatch(on) {
  const enabled = !!on;
  const bridge = window.pywebview && window.pywebview.api;
  if (!bridge || !bridge.setClipWatch) {
    // 浏览器环境无原生桥：开关点了也不会生效，**不能落库**——否则存下
    // clip_watch=true，下次在桌面版启动时会自动开启监听，等于用户从没同意过。
    toast('仅桌面版支持剪贴板监听（浏览器无法后台读取剪贴板）', 'warn');
    const el = document.getElementById('setClipWatch');
    if (el) el.checked = false;      // 视觉上回弹，不让用户以为开了
    return;
  }
  try {
    bridge.setClipWatch(enabled).catch(function () {});
    toast(enabled ? '剪贴板监听已开启（复制报告即自动分栏并质控）' : '剪贴板监听已关闭', 'success');
  } catch (e) {
    toast('切换监听失败：' + (e && e.message || e), 'error');
    return;                          // 桥调用失败也不落库，保持磁盘与运行态一致
  }
  _persistSetting('clip_watch', enabled);
}

// 单项设置即时写回后端（勾选即生效即保存，不必再点「保存」）。
// 注意用模块内导入的 apiFetch，不是 window.apiFetch——后者不存在（core.js 未挂 window）。
function _persistSetting(key, value) {
  if (APP_SETTINGS) APP_SETTINGS[key] = value;
  apiFetch('/api/v1/settings', {
    method: 'PUT', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ [key]: value })
  }).catch(function () { /* 失败不阻断本次生效，下次启动回落到上次保存值 */ });
}

// 「复制后自动置前」开关：与上面的监听开关同样勾选即保存
function toggleClipWatchFocus(on) {
  const enabled = !!on;
  _persistSetting('clip_watch_focus', enabled);
  toast(enabled ? '复制后将自动切到质控页并置前窗口'
                : '复制后不再打断当前操作（结果在后台生成）', 'success');
}

// 打开设置时同步桌面壳监听状态到开关
function syncClipWatchUI() {
  try {
    if (window.pywebview && window.pywebview.api && window.pywebview.api.getClipWatch) {
      window.pywebview.api.getClipWatch().then(function (on) {
        const el = document.getElementById('setClipWatch');
        if (el) el.checked = !!on;
      }).catch(function () {});
    }
  } catch (e) { /* 忽略 */ }
}


Object.assign(window, { runQC, clearInput, pasteAndSplit, saveToLibrary, showQcTab, setSevFilter, toggleClipWatch, toggleClipWatchFocus, syncClipWatchUI, onClipboardCopy });

// ====== module: rules.js ======

// ==================== 规则词表维护（R8 错别字 / R9 矛盾对 / 忽略词 / R10 模板） ====================

/** P0 一键采纳修正闭环：把某条确定性错别字的 suggestion 应用进报告文本并重新质控。
 *  实现：报告全文 = 描述+结论 拼接（与 /api/v1/qc/check 的 report 一致），span 直接定位替换，
 *  替换后按段重新分栏填入输入框，再自动跑一遍质控刷新结果。
 *  注意：其他发现（矛盾/缺失类）无安全替换值，不做自动改动。 */
async function applyFindingFix(findIdx) {
  const f = (_qcAllFindings || [])[findIdx];
  if (!f) { toast('未找到该发现', 'error'); return; }
  const span = Array.isArray(f.span) ? f.span : [-1, -1];
  const sug = (f.suggestion || '').trim();
  const wrong = (f.snippet || '').trim();
  if (span[0] < 0 || span[1] <= span[0] || !sug || !wrong) {
    toast('该问题无安全修正值，请人工修改', 'warn');
    return;
  }
  // 报告全文必须以最新输入框内容为准（用户可能改过）
  const fEl = document.getElementById('findingsText');
  const iEl = document.getElementById('impressionText');
  if (!fEl || !iEl) return;
  const full = [fEl.value, iEl.value].filter(Boolean).join('\n');
  if (span[1] > full.length) { toast('原文已变化，请重新运行质控', 'warn'); return; }
  const fixedText = full.slice(0, span[0]) + sug + full.slice(span[1]);
  // 分栏回填：splitReportSections 兼容描述在前/诊断在后两种顺序。
  // 覆盖保护沿用原状态：只要有一个框是手打内容，改完备注后仍受保护——
  // 不能因为程序改了一个错别字就把医生的手打成果变成「可被剪贴板覆盖」。
  // 判据复用 _qcInputsDirty（全仓一份），保守优先。
  const keepProtection = _qcInputsDirty();
  const parts = splitReportSections(fixedText);
  _fillFromText(parts.findings, parts.impression, !keepProtection);
  toast(`已应用修正：「${wrong}」→「${sug}」，正在重新质控...`, 'success');
  await runQC();
}

/** 一键采纳全部修正：调用引擎 auto_fix 批量应用所有确定性错别字修正并重新质控。 */
async function applyAllFixes() {
  const fEl = document.getElementById('findingsText');
  const iEl = document.getElementById('impressionText');
  if (!fEl || !iEl) return;
  const report = [fEl.value, iEl.value].filter(Boolean).join('\n');
  if (!report.trim()) { toast('请输入报告内容', 'warn'); return; }
  try {
    const res = await apiFetch('/api/v1/qc/check', {
      method: 'POST',
      body: JSON.stringify({ report, meta: currentQcMeta(), auto_fix: true })
    });
    const data = await res.json();
    if (!data.ok) throw new Error(data.message || '执行失败');
    const fixed = data.data.fixed;
    if (!fixed || !fixed.fixed_text || fixed.fixed_text === report) {
      toast('没有可自动修正的错别字', 'info');
      return;
    }
    // 覆盖保护沿用原状态，理由同 applyFindingFix：改错别字不该改变覆盖保护
    const keepProtection = _qcInputsDirty();
    const parts = splitReportSections(fixed.fixed_text);
    _fillFromText(parts.findings, parts.impression, !keepProtection);
    toast(`已自动修正 ${fixed.n_fixed} 处错别字${fixed.n_manual ? '，另有 ' + fixed.n_manual + ' 处需人工确认' : ''}，正在重新质控...`, 'success');
    await runQC();
  } catch (e) {
    toast('应用修正失败: ' + e.message, 'error');
  }
}

/** 收集当前元信息（供 auto_fix 请求复用，与 runQC 的 meta 保持一致） */
function currentQcMeta() {
  const el = id => { const e = document.getElementById(id); return e ? e.value : ''; };
  return {
    patient: el('mPatient'), gender: el('mGender'), age: el('mAge'),
    modality: el('mModality'), applied_site: el('mSite'),
    laterality: effectiveLaterality(), user_id: el('mUser') || APP_SETTINGS.emp_id,
  };
}

/** P0 修正反馈闭环：QC 结果里点「采纳修正」→ 错词→正确词写入规则库 */
async function learnTypoFromFinding(btn) {
  const wrong = (btn && btn.dataset.wrong || '').trim();
  const correct = (btn && btn.dataset.correct || '').trim();
  if (!wrong || !correct) { toast('缺少错词/正确词，无法学习', 'error'); return; }
  btn.disabled = true;
  try {
    const res = await apiFetch('/api/v1/qc/rules/learn-typo', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ wrong, correct })
    });
    const data = await res.json();
    if (!data.ok) throw new Error(data.message || '学习失败');
    btn.innerHTML = ico('check','ico-sm') + ' 已学习';
    btn.classList.add('done');
    toast(`已学习：${wrong} → ${correct}，下次自动识别`, 'success');
  } catch (err) {
    btn.disabled = false;
    toast('学习失败：' + (err.message || err), 'error');
  }
}

/** P0 历史报告词频学习：扫描样本库发现候选错字并展示，一键采纳 */
let _scanCandidates = [];
async function scanReportsForTypos() {
  const box = document.getElementById('scanResult');
  const btn = document.getElementById('scanBtn');
  if (!box) return;
  btn && (btn.disabled = true);
  btn && (btn.textContent = '扫描中…（读取最近 200 份报告）');
  box.innerHTML = '<div class="muted">正在扫描样本库并统计词频…</div>';
  try {
    const res = await apiFetch('/api/v1/qc/rules/scan-reports', { method: 'POST' });
    const data = await res.json();
    if (!data.ok) throw new Error(data.message || '扫描失败');
    _scanCandidates = (data.data && data.data.candidates) || [];
    if (_scanCandidates.length === 0) {
      box.innerHTML = '<div class="muted">未发现候选错字（样本库为空或均为标准写法）。入库的报告越多，学习越准。</div>';
    } else {
      box.innerHTML = `<div class="scan-head">发现 ${_scanCandidates.length} 个候选错字（来自历史报告词频+读音比对）</div>` +
        `<div class="scan-list">` + _scanCandidates.map((c, i) => `
          <div class="scan-item">
            <span class="scan-word">${escapeHtml(c.wrong)}</span>
            <span class="scan-arrow">→</span>
            <span class="scan-word ok">${escapeHtml(c.correct)}</span>
            <span class="scan-count">${c.count}次</span>
            <span class="scan-reason" title="${escapeHtml(c.reason)}">${escapeHtml(c.reason)}</span>
            <button class="btn btn-xs learn-btn" onclick="adoptScanCandidate(this, ${i})">采纳</button>
          </div>`).join('') + `</div>`;
    }
  } catch (err) {
    box.innerHTML = '<div class="muted">扫描失败：' + escapeHtml(err.message || err) + '</div>';
  } finally {
    btn && (btn.disabled = false);
    btn && (btn.innerHTML = ico('refresh','ico-sm') + ' 扫描历史报告学习');
  }
}

/** 采纳一个扫描候选错字 → 写入规则库 */
async function adoptScanCandidate(btn, idx) {
  const c = _scanCandidates[idx];
  if (!c) return;
  btn.disabled = true;
  try {
    const res = await apiFetch('/api/v1/qc/rules/learn-typo', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ wrong: c.wrong, correct: c.correct })
    });
    const data = await res.json();
    if (!data.ok) throw new Error(data.message || '学习失败');
    btn.innerHTML = ico('check','ico-sm');
    btn.classList.add('done');
    toast(`已学习：${c.wrong} → ${c.correct}`, 'success');
  } catch (err) {
    btn.disabled = false;
    toast('采纳失败：' + (err.message || err), 'error');
  }
}

// 规则词表维护界面的数据快照（用于恢复默认/取消编辑）
let _cfgSnapshot = null;

async function loadRulesConfig(silent = false) {
  try {
    const res = await apiFetch('/api/v1/qc/rules/config');
    const data = await res.json();
    const cfg = (data.data || {});
    const typos = cfg.typos || {};
    // 错字表按错词排序，长表更易查
    document.getElementById('cfgTypos').value =
      Object.keys(typos).sort((a, b) => a.localeCompare(b, 'zh'))
        .map(k => `${k}=${typos[k]}`).join('\n');
    const conflicts = cfg.conflicts || [];
    document.getElementById('cfgConflicts').value =
      conflicts
        .map(c => {
          const a = Array.isArray(c) ? c[0] : (c.a || '').trim();
          const b = Array.isArray(c) ? c[1] : (c.b || '').trim();
          const scope = (!Array.isArray(c) && c.scope) || '正文';
          if (!a || !b || a === b) return '';
          // 范围默认正文时省略前缀，保持简洁；非正文显示 [范围]
          return scope === '正文' ? `${a}|${b}` : `[${scope}] ${a}|${b}`;
        })
        .filter(Boolean)
        .sort((x, y) => x.localeCompare(y, 'zh'))
        .join('\n');
    const ignores = cfg.ignores || [];
    document.getElementById('cfgIgnores').value = ignores.map(String).sort((a, b) => a.localeCompare(b, 'zh')).join('\n');
    const tpl = cfg.template || {};
    document.getElementById('cfgTplFollowup').checked = !!tpl.require_followup;
    // R19 错字检测（读音相似 + 形近字，高频词组锚定）；默认开启
    const r19El = document.getElementById('cfgR19');
    if (r19El) r19El.checked = cfg.enable_r19 !== false;
    // R19 灵敏度（低/中/高）
    const sensEl = document.getElementById('cfgR19Sens');
    if (sensEl) sensEl.value = ['low', 'medium', 'high'].includes(cfg.r19_sensitivity) ? cfg.r19_sensitivity : 'medium';
    // 快照：供「恢复默认/撤销编辑」使用
    _cfgSnapshot = {
      typos: document.getElementById('cfgTypos').value,
      conflicts: document.getElementById('cfgConflicts').value,
      ignores: document.getElementById('cfgIgnores').value,
    };
    _typoCache = Object.assign({}, typos);
    _typoDisabled = new Set(cfg.disabled_typos || []);
    updateCfgStats();   // 统计规则条数
    renderTypoTable();  // 可视化词库表
    if (!silent) toast('规则配置已载入', 'success');
  } catch (e) {
    if (!silent) toast('载入规则配置失败: ' + e.message, 'error');
  }
}

// 实时统计各词表条数（供界面展示）
function updateCfgStats() {
  const count = (txt) => txt.split('\n').map(s => s.trim()).filter(Boolean).length;
  const el = (id) => document.getElementById(id);
  const nTypos = count(el('cfgTypos').value || '');
  const nConf = count(el('cfgConflicts').value || '');
  const nIg = count(el('cfgIgnores').value || '');
  const stat = el('cfgStats');
  if (stat) stat.textContent = `共 ${nTypos} 条错字 · ${nConf} 条矛盾对 · ${nIg} 条忽略词`;
}

// 撤销本次编辑，回到上次载入的配置
function revertRulesConfig() {
  if (!_cfgSnapshot) { toast('尚无快照，请先载入配置', 'warn'); return; }
  document.getElementById('cfgTypos').value = _cfgSnapshot.typos;
  document.getElementById('cfgConflicts').value = _cfgSnapshot.conflicts;
  document.getElementById('cfgIgnores').value = _cfgSnapshot.ignores;
  updateCfgStats();
  toast('已撤销本次编辑', 'info');
}

async function saveRulesConfig() {
  // 错字表解析：每行「错词=正词」；格式错误（缺=号、空值）行计数并提示
  const typoLines = document.getElementById('cfgTypos').value.split('\n').map(s => s.trim()).filter(Boolean);
  const typos = {};
  let nTypoBad = 0;
  for (const line of typoLines) {
    const i = line.indexOf('=');
    const k = line.slice(0, i).trim(), v = line.slice(i + 1).trim();
    if (i <= 0 || !k || !v || k === v) { nTypoBad++; continue; }
    typos[k] = v;
  }
  if (nTypoBad > 0) toast(`有 ${nTypoBad} 行错字格式无效已跳过（应为 错词=正词 且错≠正）`, 'warn');
  // R9 矛盾对解析。支持两种格式：
  //   词A|词B                                  → 范围=正文（默认，整篇互斥）
  //   [范围] 词A|词B                          → 指定范围，范围 ∈ {正文, 描述段, 结论段, 同一句, 描述vs结论}
  // A≠B 且都非空；空行/只有一列/自反(A==B)跳过，避免生成『A 与 A 互斥』的误报规则。
  const _SCOPES = ['正文', '描述段', '结论段', '同一句', '描述vs结论'];
  const rawLines = document.getElementById('cfgConflicts').value
    .split('\n').map(s => s.trim()).filter(Boolean);
  const conflicts = [];
  let nBad = 0;
  for (const ln of rawLines) {
    let scope = '正文', body = ln;
    const m = ln.match(/^\[(.+?)\]\s*(.*)$/);
    if (m) {
      scope = m[1].trim();
      body = m[2].trim();
      if (!_SCOPES.includes(scope)) { console.warn('未知范围，已跳过：' + ln); nBad++; continue; }
    }
    const p = body.split('|').map(s => s.trim()).filter(Boolean);
    if (p.length < 2) { console.warn('矛盾对格式应为 词A|词B，已跳过：' + ln); nBad++; continue; }
    const a = p[0], b = p[1];
    if (a === b) { console.warn('矛盾对 A 与 B 相同，已跳过：' + ln); nBad++; continue; }
    conflicts.push({ a, b, scope });
  }
  if (nBad > 0) {
    toast(`有 ${nBad} 行矛盾对格式无效已跳过（每行应为 [范围] 词A|词B，范围∈{${_SCOPES.join('/')}}）`, 'warn');
  }
  const ignores = document.getElementById('cfgIgnores').value
    .split('\n').map(s => s.trim()).filter(Boolean);
  const tpl = { require_followup: document.getElementById('cfgTplFollowup').checked };
  const r19El = document.getElementById('cfgR19');
  const enable_r19 = r19El ? r19El.checked : true;
  const sensEl = document.getElementById('cfgR19Sens');
  const r19_sensitivity = (sensEl && ['low', 'medium', 'high'].includes(sensEl.value)) ? sensEl.value : 'medium';
  try {
    const res = await apiFetch('/api/v1/qc/rules/config', {
      method: 'PUT', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ typos, conflicts, ignores, template: tpl, enable_r19, r19_sensitivity,
                             disabled_typos: Array.from(_typoDisabled) })
    });
    const data = await res.json();
    if (!data.ok) throw new Error(data.message || '保存失败');
    // 保存成功后刷新快照与统计（保持「撤销」基准与已保存一致）
    _cfgSnapshot = {
      typos: document.getElementById('cfgTypos').value,
      conflicts: document.getElementById('cfgConflicts').value,
      ignores: document.getElementById('cfgIgnores').value,
    };
    updateCfgStats();
    toast(`规则配置已保存并生效（错字 ${Object.keys(typos).length} 条 / 矛盾对 ${conflicts.length} 条 / 忽略词 ${ignores.length} 条）`, 'success');
  } catch (e) {
    toast('保存失败: ' + e.message, 'error');
  }
}

// ==================== 错别字词库可视化维护（R8：搜索/新增/启停/删除/批量导入） ====================
let _typoDisabled = new Set();
let _typoCache = {};   // {wrong: correct}

function renderTypoTable() {
  const tbody = document.getElementById('typoTableBody');
  const cntEl = document.getElementById('typoCount');
  if (!tbody) return;
  const kw = (document.getElementById('typoSearch').value || '').trim();
  const keys = Object.keys(_typoCache).sort((a, b) => a.localeCompare(b, 'zh'));
  const rows = keys.filter(k => !kw || k.includes(kw) || _typoCache[k].includes(kw));
  if (cntEl) cntEl.textContent = `${rows.length} / ${keys.length} 条`;
  if (!rows.length) {
    tbody.innerHTML = '<tr><td colspan="4" style="text-align:center;color:var(--text-muted);padding:16px;">'
      + (keys.length ? '没有匹配的词条' : '词库为空，点「新增」或「批量导入」添加') + '</td></tr>';
    return;
  }
  tbody.innerHTML = rows.map(k => {
    const on = !_typoDisabled.has(k);
    return `<tr>
      <td><span class="typo-status ${on ? 'on' : 'off'}" title="${on ? '已启用' : '已停用'}"></span></td>
      <td>${escapeHtml(k)}</td>
      <td>${escapeHtml(_typoCache[k] || '')}</td>
      <td style="white-space:nowrap;">
        <button class="btn btn-xs ${on ? 'typoff-btn' : 'apply-fix-btn'}" onclick="toggleTypoItem('${escapeHtml(k)}', ${on})">${on ? '停用' : '启用'}</button>
        <button class="btn btn-xs danger-outline" onclick="deleteTypoItem('${escapeHtml(k)}')">删除</button>
      </td>
    </tr>`;
  }).join('');
}

function openTypoAddModal() {
  document.getElementById('typoAddWrong').value = '';
  document.getElementById('typoAddCorrect').value = '';
  document.getElementById('typoAddModal').style.display = 'flex';
}
function closeTypoAddModal() { document.getElementById('typoAddModal').style.display = 'none'; }

async function addTypoItem() {
  const wrong = document.getElementById('typoAddWrong').value.trim();
  const correct = document.getElementById('typoAddCorrect').value.trim();
  if (!wrong || !correct || wrong === correct) { toast('错词与正词均必填且不能相同', 'warn'); return; }
  try {
    const res = await apiFetch('/api/v1/qc/rules/typos', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ wrong, correct })
    });
    const data = await res.json();
    if (!data.ok) throw new Error(data.message || '新增失败');
    _typoCache[wrong] = correct;
    _typoDisabled.delete(wrong);
    renderTypoTable();
    closeTypoAddModal();
    _refreshCfgTextarea();
    toast(data.message || '已新增', 'success');
  } catch (e) { toast('新增失败: ' + e.message, 'error'); }
}

async function toggleTypoItem(wrong, currentOn) {
  try {
    const res = await apiFetch('/api/v1/qc/rules/typos/toggle', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ wrong, correct: currentOn ? '0' : '1' })
    });
    const data = await res.json();
    if (!data.ok) throw new Error(data.message || '操作失败');
    if (currentOn) _typoDisabled.add(wrong); else _typoDisabled.delete(wrong);
    renderTypoTable();
    toast(data.message || '已更新', 'success');
  } catch (e) { toast('操作失败: ' + e.message, 'error'); }
}

async function deleteTypoItem(wrong) {
  if (!(await confirmAction('删除错字词条', `确定删除错字词条「${wrong}」吗？`, true, '删除'))) return;
  try {
    const res = await apiFetch('/api/v1/qc/rules/typos/delete', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ wrong })
    });
    const data = await res.json();
    if (!data.ok) throw new Error(data.message || '删除失败');
    delete _typoCache[wrong];
    _typoDisabled.delete(wrong);
    renderTypoTable();
    _refreshCfgTextarea();
    toast(data.message || '已删除', 'success');
  } catch (e) { toast('删除失败: ' + e.message, 'error'); }
}

function openTypoImportModal() {
  document.getElementById('typoImportText').value = '';
  document.getElementById('typoImportModal').style.display = 'flex';
}
function closeTypoImportModal() { document.getElementById('typoImportModal').style.display = 'none'; }

async function importTypoItems() {
  const raw = document.getElementById('typoImportText').value;
  const items = raw.split('\n').map(s => s.trim()).filter(Boolean).map(line => {
    const i = line.indexOf('=');
    if (i <= 0) return null;
    return [line.slice(0, i).trim(), line.slice(i + 1).trim()];
  }).filter(Boolean);
  if (!items.length) { toast('请输入至少一条 错词=正词', 'warn'); return; }
  try {
    const res = await apiFetch('/api/v1/qc/rules/typos/batch-import', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ items })
    });
    const data = await res.json();
    if (!data.ok) throw new Error(data.message || '导入失败');
    for (const [w, c] of items) { if (c) { _typoCache[w] = c; _typoDisabled.delete(w); } }
    renderTypoTable();
    closeTypoImportModal();
    _refreshCfgTextarea();
    toast(data.message || `成功 ${data.data.ok} 条`, 'success');
  } catch (e) { toast('导入失败: ' + e.message, 'error'); }
}

/** 词库变更后，同步更新左侧 textarea（保持两种维护方式一致） */
function _refreshCfgTextarea() {
  const ta = document.getElementById('cfgTypos');
  if (!ta) return;
  ta.value = Object.keys(_typoCache).sort((a, b) => a.localeCompare(b, 'zh'))
    .map(k => `${k}=${_typoCache[k]}`).join('\n');
  updateCfgStats();
}

// 恢复默认规则库（内置出厂配置），操作前需确认
async function resetRulesConfig() {
  if (!(await confirmAction('恢复默认规则库', '确定恢复默认规则库吗？当前所有自定义规则将被出厂配置覆盖。', true, '恢复默认'))) return;
  try {
    const res = await apiFetch('/api/v1/qc/rules/config/reset', { method: 'POST' });
    const data = await res.json();
    if (!data.ok) throw new Error(data.message || '恢复失败');
    _cfgSnapshot = null;
    await loadRulesConfig();
    toast('已恢复默认规则库', 'success');
  } catch (e) {
    toast('恢复失败: ' + e.message, 'error');
  }
}

// ==================== 规则维护 ====================
async function loadRules() {
  try {
    const res = await apiFetch('/api/v1/qc/rules');
    const data = await res.json();
    const rules = (data.data||[]);

    const tbody = document.getElementById('rulesBody');
    if (!rules.length) {
      tbody.innerHTML = '<tr><td colspan="6" style="text-align:center;color:var(--text-muted);padding:32px;">无规则数据</td></tr>';
      return;
    }

    tbody.innerHTML = rules.map(r => {
      // 仅三档真开关（R16/R19/R22-SIZE-MISSING 等 configurable）可显示启用/禁用；
      // 其余规则引擎恒定启用，显示"内置"避免暗示用户可关闭（旧实现恒显示"启用"，是假开关）。
      let status;
      if (r.configurable) {
        status = `<span class="tag ${r.enabled !== false ? 'success' : 'warning'}">${r.enabled !== false ? '启用' : '禁用'}</span>`;
      } else {
        status = '<span class="tag info" title="该规则由引擎恒定执行，不可单独关闭">内置</span>';
      }
      // 子开关（2027-01-02）：合并后的规则（R27-DENSITY / R22-SIZE-MISSING）有独立
      // 子开关，整条规则显示「启用/内置」但子项可能默认关闭，需在状态列标出
      if (Array.isArray(r.sub_switches) && r.sub_switches.length) {
        const subHtml = r.sub_switches.map(s =>
          `${escapeHtml(s.label || s.key || '')}：${s.enabled ? '开' : '关'}`).join('<br>');
        status += `<div style="font-size:11px;color:var(--text-muted);margin-top:4px;line-height:1.5;">${subHtml}</div>`;
      }
      // 依据（2027-01-02）：标准/文献条款，便于医院评审逐条引用
      const basis = r.basis
        ? `<span title="${escapeHtml(r.basis)}">${escapeHtml(r.basis.length > 42 ? r.basis.slice(0, 42) + '…' : r.basis)}</span>`
        : '<span style="color:var(--text-muted);">--</span>';
      // 分类：合并规则可能同时覆盖两个维度（如 R22-SIZE 并入原 R22-QUAL 的准确性）
      const cats = [r.category].concat(Array.isArray(r.extra_categories) ? r.extra_categories : [])
        .filter(Boolean);
      const catHtml = cats.length
        ? cats.map(c => `<span class="tag info">${escapeHtml(c)}</span>`).join(' ')
        : '--';
      return `
      <tr>
        <td style="font-family:monospace;font-size:12px;">${r.rule_id||'--'}</td>
        <td>${r.name||'--'}</td>
        <td>${catHtml}</td>
        <td><span class="tag ${r.severity==='critical'?'danger':r.severity==='warning'?'warning':'info'}">${r.severity||'info'}</span></td>
        <td style="font-size:11.5px;color:var(--text-muted);max-width:260px;">${basis}</td>
        <td>${status}</td>
      </tr>
    `;
    }).join('');
  } catch(e) { console.error(e); }
}


Object.assign(window, { applyAllFixes, applyFindingFix, learnTypoFromFinding, loadRules, loadRulesConfig, updateCfgStats, revertRulesConfig, saveRulesConfig, resetRulesConfig, renderTypoTable, openTypoAddModal, closeTypoAddModal, addTypoItem, toggleTypoItem, deleteTypoItem, openTypoImportModal, closeTypoImportModal, importTypoItems, scanReportsForTypos, adoptScanCandidate });

// ====== module: data.js ======

// ==================== 待质控队列 ====================
let QUEUE_ITEMS = [];
window.ACTIVE_QUEUE_ID = null;   // 从队列载入工作区的条目，入库后自动出队

async function loadQueue(silent = false) {
  try {
    const res = await apiFetch('/api/v1/queue');
    const data = await res.json();
    QUEUE_ITEMS = ((data.data || {}).items) || [];
  } catch (e) {
    QUEUE_ITEMS = [];
    if (!silent) toast('队列读取失败: ' + e.message, 'error');
  }
  refreshQueueBadge();
  renderQueue();
  return QUEUE_ITEMS;
}

function refreshQueueBadge() {
  const badge = document.getElementById('navQueueBadge');
  const label = document.getElementById('navQueueLabel');
  const n = QUEUE_ITEMS.length;
  if (badge) { badge.textContent = n > 99 ? '99+' : n; badge.style.display = n ? 'block' : 'none'; }
  if (label) label.textContent = n ? `待质控 · ${n}` : '待质控队列';
}

function renderQueue() {
  const box = document.getElementById('queueList');
  if (!box) return;
  if (!QUEUE_ITEMS.length) {
    box.innerHTML = '<div class="empty-state"><div class="empty-icon">' + ico('inbox','ico-xl') + '</div>' +
      '<p>队列为空。通过「数据接入 → 全部加入队列」「框选 OCR 采集」或质控页「加入队列」拉入报告。</p></div>';
    return;
  }
  box.innerHTML = QUEUE_ITEMS.map(it => `
    <div class="queue-row">
      <div class="queue-main">
        <div class="queue-title">${escapeHtml(it.patient || '未知患者')} · ${escapeHtml(it.site || '—')}</div>
        <div class="queue-sub">来源：${escapeHtml(it.source || '—')} · ${escapeHtml(it.ts || '')}</div>
        ${it.findings_desc || it.diagnosis
          ? `<div class="queue-preview"><span class="preview-tag">描述</span>${escapeHtml((it.findings_desc || '').slice(0, 90))}${it.diagnosis ? `<span class="preview-tag">诊断</span>${escapeHtml(it.diagnosis.slice(0, 90))}` : ''}</div>`
          : `<div class="queue-preview">${escapeHtml((it.text || '').replace(/\s+/g, ' ').slice(0, 120))}</div>`}
      </div>
      <div class="queue-acts">
        <button class="btn btn-primary btn-sm" onclick="queueLoad('${it.id}')">${ico('play','ico-sm')} 加载质控</button>
        <button class="btn btn-outline btn-sm" onclick="queueRemove('${it.id}')">${ico('close','ico-sm')} 移除</button>
      </div>
    </div>`).join('');
}

/** 把当前工作区报告加入队列 */
async function enqueueCurrent(source = '手动', silent = false) {
  const findings = document.getElementById('findingsText').value.trim();
  const impression = document.getElementById('impressionText').value.trim();
  if (!findings && !impression) { if (!silent) toast('没有可入队的内容', 'error'); return null; }
  const text = [findings, impression].filter(Boolean).join('\n');
  return enqueueText(text, {
    patient:      document.getElementById('mPatient').value,
    gender:       document.getElementById('mGender').value,
    age:          document.getElementById('mAge').value,
    modality:     document.getElementById('mModality').value,
    applied_site: document.getElementById('mSite').value,
    laterality:   effectiveLaterality(),
  }, source, silent);
}

async function enqueueText(text, meta, source, silent = false) {
  try {
    const res = await apiFetch('/api/v1/queue', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        text, meta: meta || {},
        patient: (meta || {}).patient || '', site: (meta || {}).applied_site || '',
        source,
      })
    });
    const data = await res.json();
    if (!data.ok) throw new Error(data.message || '入队失败');
    window.ACTIVE_QUEUE_ID = data.data.id;
    await loadQueue(true);
    if (!silent) toast(data.data.duplicated ? '该报告已在队列中' : '已加入待质控队列', data.data.duplicated ? 'info' : 'success');
    return data.data.id;
  } catch (e) {
    if (!silent) toast('入队失败: ' + e.message, 'error');
    return null;
  }
}

/** 队列条目载入质控工作区并立即跑一次质控 */
async function queueLoad(qid) {
  const it = QUEUE_ITEMS.find(x => x.id === qid);
  if (!it) return;
  const m = it.meta || {};
  setVal('mPatient', it.patient || m.patient);
  setVal('mGender', m.gender);
  setVal('mAge', m.age);
  setVal('mModality', m.modality);
  setVal('mSite', it.site || m.applied_site);
  setVal('mLaterality', m.laterality);
  // 优先使用推送时携带的结构化「影像描述 / 影像诊断」；
  // 旧条目（无结构化字段）按「描述 / 结论」两段自动还原
  const parts = (it.findings_desc || it.diagnosis)
    ? { findings: it.findings_desc || '', impression: it.diagnosis || '' }
    : splitReportSections(it.text || '');
  document.getElementById('findingsText').value = parts.findings;
  document.getElementById('impressionText').value = parts.impression;
  document.getElementById('findingsCount').textContent = parts.findings.length + ' 字';
  document.getElementById('impressionCount').textContent = parts.impression.length + ' 字';
  window.ACTIVE_QUEUE_ID = qid;
  gotoPage('qc');
  await runQC();
  toast('已载入工作区，入库后自动出队', 'success');
}

async function queueRemove(qid) {
  try {
    const res = await apiFetch('/api/v1/queue/' + encodeURIComponent(qid), { method: 'DELETE' });
    const data = await res.json();
    if (!data.ok) throw new Error(data.message || '移除失败');
    if (window.ACTIVE_QUEUE_ID === qid) window.ACTIVE_QUEUE_ID = null;
    await loadQueue(true);
  } catch (e) { toast('移除失败: ' + e.message, 'error'); }
}

async function queueClear() {
  if (!QUEUE_ITEMS.length) { toast('队列已是空的', 'info'); return; }
  if (!(await confirmAction('清空队列', `确认清空队列中的 ${QUEUE_ITEMS.length} 份报告？此操作不可撤销。`, true, '清空'))) return;
  try {
    const res = await apiFetch('/api/v1/queue', { method: 'DELETE' });
    const data = await res.json();
    if (!data.ok) throw new Error(data.message || '清空失败');
    window.ACTIVE_QUEUE_ID = null;
    await loadQueue(true);
    toast('队列已清空', 'success');
  } catch (e) { toast('清空失败: ' + e.message, 'error'); }
}

/** 队列批量质控入库：逐条送引擎并入库，成功后出队 */
async function queueRunAll() {
  if (!QUEUE_ITEMS.length) { toast('队列为空', 'info'); return; }
  if (!(await confirmAction('批量质控入库', `将对队列中 ${QUEUE_ITEMS.length} 份报告批量质控并入库，继续？`, false, '开始'))) return;
  const prog = document.getElementById('queueProgress');
  const fill = document.getElementById('queueProgressFill');
  if (prog) prog.classList.add('show');
  const items = QUEUE_ITEMS.slice();
  let okCount = 0, failCount = 0;
  for (let i = 0; i < items.length; i++) {
    const it = items[i];
    try {
      const res = await apiFetch('/api/v1/samples', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          report: it.text,
          meta: Object.assign({ patient: it.patient, applied_site: it.site }, it.meta || {}),
          anonymize: !!APP_SETTINGS.anonymize,
          user_id: APP_SETTINGS.emp_id,
        })
      });
      const d = await res.json();
      if (d.ok) { okCount++; await apiFetch('/api/v1/queue/' + encodeURIComponent(it.id), { method: 'DELETE' }); }
      else failCount++;
    } catch (e) { failCount++; }
    if (fill) fill.style.width = Math.round(((i + 1) / items.length) * 100) + '%';
  }
  if (prog) prog.classList.remove('show');
  if (fill) fill.style.width = '0%';
  await loadQueue(true);
  toast(`批量完成：入库 ${okCount} 份${failCount ? '，失败 ' + failCount + ' 份' : ''}`, failCount ? 'warning' : 'success');
}

// ==================== 看板页：加载数据 ====================
async function loadDashboard() {
  try {
    // 统一走 apiFetch：/api/v1/samples 用 require_emp（需鉴权），裸 fetch 会 401
    const [statsRes, samplesRes] = await Promise.all([
      apiFetch('/api/v1/samples/stats/dashboard'),
      apiFetch('/api/v1/samples?page_size=10')
    ]);

    const stats = (await statsRes.json()).data || {};
    const samples = (await samplesRes.json()).data || {};

    // 统计卡片
    animateNumber('statTotal', stats.total || 0);
    animateNumber('statToday', stats.today || 0);
    animateNumber('statWeek', stats.this_week || 0);
    // 通过率 = 未出现高(红)/中(橙)级错误的报告占比。by_severity 按"最严重级别"分桶，
    // critical+warning+info=total；info 桶含"仅低危提示/完全无问题"，计为通过。
    // 旧实现仅 1-critical/total，把 warning 级错误（如描述-结论矛盾）漏算为通过，虚高。
    const bySev = stats.by_severity || {};
    const failed = (Number(bySev.critical) || 0) + (Number(bySev.warning) || 0);
    const passRate = stats.total ? ((stats.total - failed) / stats.total * 100).toFixed(1) : '--';
    document.getElementById('statPassRate').textContent = passRate + '%';

    // 模态分布柱状图
    renderModalityChart(stats.by_modality || {});

    // 最近记录表
    renderRecentTable(samples.items || []);

  } catch (err) {
    console.error('Dashboard load error:', err);
  }
  // 错误类型分布 + 趋势 + 分类统计报表（独立失败不影响主卡片）
  loadErrorTypes();
  loadTrend();
  loadStatsReport();
}

// ---------- 错误类型分布（接 /api/v1/stats/error-types） ----------
const ERR_COLORS = ['#2d6cdf', '#1fa971', '#e8941a', '#e5484d', '#7c6cf0', '#0ea5e9', '#db2777', '#65a30d'];

async function loadErrorTypes() {
  const box = document.getElementById('errorTypeChart');
  if (!box) return;
  try {
    const res = await apiFetch('/api/v1/stats/error-types');
    const data = await res.json();
    const stats = data.data || {};
    const entries = Object.entries(stats).filter(([, v]) => v > 0).sort((a, b) => b[1] - a[1]);
    document.getElementById('errTypeTotal').textContent = entries.length + ' 项';
    if (!entries.length) {
      box.innerHTML = '<div class="empty-state"><div class="empty-icon">' + ico('check-circle','ico-xl') + '</div><p>暂无错误记录</p></div>';
      return;
    }
    const max = Math.max(...entries.map(e => e[1]), 1);
    const sum = entries.reduce((a, e) => a + e[1], 0);
    box.innerHTML = entries.map(([name, cnt], i) => `
      <div class="errbar-row">
        <span class="errbar-name" title="${escapeHtml(name)}">${escapeHtml(name)}</span>
        <span class="errbar-track">
          <span class="errbar-fill" style="width:${Math.max(3, (cnt / max) * 100)}%;background:${ERR_COLORS[i % ERR_COLORS.length]}"></span>
        </span>
        <span class="errbar-val">${cnt}</span>
      </div>`).join('') +
      `<div style="margin-top:10px;font-size:12px;color:var(--text-muted);text-align:right;">共 ${sum} 条发现</div>`;
  } catch (e) {
    box.innerHTML = '<div class="empty-state"><div class="empty-icon">' + ico('warning','ico-xl') + '</div><p>加载失败</p></div>';
  }
}

// ---------- 质控量趋势（接 /api/v1/stats/trend），内联 SVG 折线 ----------
async function loadTrend() {
  const box = document.getElementById('trendChart');
  if (!box) return;
  try {
    const res = await apiFetch('/api/v1/stats/trend');
    const data = await res.json();
    const stats = data.data || {};
    let entries = Object.entries(stats).sort((a, b) => a[0].localeCompare(b[0])).slice(-30);
    document.getElementById('trendTotal').textContent = entries.length + ' 天有数据';
    if (!entries.length) {
      box.innerHTML = '<div class="empty-state"><div class="empty-icon">' + ico('inbox','ico-xl') + '</div><p>暂无数据</p></div>';
      return;
    }
    if (entries.length === 1) entries = [[entries[0][0], entries[0][1]], entries[0]]; // 单点也画得出线
    const W = 460, H = 220, PL = 34, PR = 10, PT = 14, PB = 26;
    const max = Math.max(...entries.map(e => e[1]), 1);
    const stepX = (W - PL - PR) / Math.max(1, entries.length - 1);
    const yOf = v => PT + (H - PT - PB) * (1 - v / max);
    const pts = entries.map((e, i) => [PL + i * stepX, yOf(e[1])]);
    const line = pts.map((p, i) => `${i ? 'L' : 'M'}${p[0].toFixed(1)},${p[1].toFixed(1)}`).join(' ');
    const area = `${line} L${pts[pts.length - 1][0].toFixed(1)},${H - PB} L${pts[0][0].toFixed(1)},${H - PB} Z`;
    // Y 轴 3 条参考线
    const grid = [0, 0.5, 1].map(f => {
      const v = Math.round(max * f), y = yOf(v);
      return `<line x1="${PL}" y1="${y}" x2="${W - PR}" y2="${y}" stroke="var(--border-color)" stroke-dasharray="3 4"/>
              <text x="${PL - 6}" y="${y + 4}" text-anchor="end" font-size="10" fill="var(--text-muted)">${v}</text>`;
    }).join('');
    // X 轴首/中/末日期
    const idxs = [...new Set([0, Math.floor(entries.length / 2), entries.length - 1])];
    const xLabels = idxs.map(i => `<text x="${(PL + i * stepX).toFixed(1)}" y="${H - 8}" text-anchor="middle"
      font-size="10" fill="var(--text-muted)">${entries[i][0].slice(5)}</text>`).join('');
    const dots = pts.map((p, i) => `<circle cx="${p[0].toFixed(1)}" cy="${p[1].toFixed(1)}" r="2.6"
      fill="var(--primary)"><title>${entries[i][0]}：${entries[i][1]} 份</title></circle>`).join('');
    box.innerHTML = `<svg viewBox="0 0 ${W} ${H}" style="width:100%;height:240px;">
      <defs><linearGradient id="trendGrad" x1="0" y1="0" x2="0" y2="1">
        <stop offset="0%" stop-color="var(--primary)" stop-opacity="0.28"/>
        <stop offset="100%" stop-color="var(--primary)" stop-opacity="0.02"/>
      </linearGradient></defs>
      ${grid}
      <path d="${area}" fill="url(#trendGrad)"/>
      <path d="${line}" fill="none" stroke="var(--primary)" stroke-width="2.2" stroke-linejoin="round"/>
      ${dots}${xLabels}
    </svg>`;
  } catch (e) {
    box.innerHTML = '<div class="empty-state"><div class="empty-icon">' + ico('warning','ico-xl') + '</div><p>加载失败</p></div>';
  }
}

// ---------- 质控问题分类统计报表（时间段 + TOP 榜 + 医生排行榜） ----------
function _rangeStart(range) {
  const now = new Date();
  if (range === '7d') { const d = new Date(now); d.setDate(d.getDate() - 7); return d; }
  if (range === '30d') { const d = new Date(now); d.setDate(d.getDate() - 30); return d; }
  if (range === 'quarter') {
    const q = Math.floor(now.getMonth() / 3);
    return new Date(now.getFullYear(), q * 3, 1);
  }
  return null;   // all
}

async function loadStatsReport() {
  const rangeEl = document.getElementById('reportRange');
  const range = rangeEl ? rangeEl.value : '30d';
  const start = _rangeStart(range);
  const q = [];
  if (start) q.push('start=' + start.toISOString().slice(0, 10));
  try {
    const res = await apiFetch('/api/v1/stats/report' + (q.length ? '?' + q.join('&') : ''));
    const data = await res.json();
    if (!data.ok) throw new Error(data.message || '加载失败');
    renderStatsReport(data.data || {});
  } catch (e) {
    ['reportErrTop', 'reportRuleTop', 'reportDoctorRank'].forEach(id => {
      const el = document.getElementById(id);
      if (el) el.innerHTML = '<div class="muted" style="font-size:13px;">加载失败: ' + escapeHtml(e.message) + '</div>';
    });
  }
}

function renderStatsReport(st) {
  const p = st.period || {};
  const setTxt = (id, t) => { const el = document.getElementById(id); if (el) el.textContent = t; };
  setTxt('reportPeriod', (p.start || '最早') + ' ~ ' + (p.end || '至今'));
  setTxt('reportTotal', p.total || 0);
  setTxt('reportCrit', p.critical || 0);
  setTxt('reportWarn', p.warning || 0);
  setTxt('reportInfo', p.info || 0);

  // 问题类型 TOP 榜（横向条形）
  const et = (st.error_type_top || []).slice(0, 8);
  const errBox = document.getElementById('reportErrTop');
  if (!errBox) return;
  if (!et.length) { errBox.innerHTML = '<div class="empty-state"><div class="empty-icon">' + ico('check-circle','ico-xl') + '</div><p>该区间无质控问题</p></div>'; }
  else {
    const max = Math.max(...et.map(e => e.count), 1);
    const colors = ['#e5484d', '#e8941a', '#f5b50a', '#2d6cdf', '#1fa971', '#7c6cf0', '#0ea5e9', '#db2777'];
    errBox.innerHTML = et.map((e, i) => `
      <div class="errbar-row">
        <span class="errbar-name" title="${escapeHtml(e.name)}">${escapeHtml(e.name)}</span>
        <span class="errbar-track"><span class="errbar-fill" style="width:${Math.max(4, (e.count / max) * 100)}%;background:${colors[i % colors.length]}"></span></span>
        <span class="errbar-val">${e.count}</span>
      </div>`).join('');
  }

  // 规则命中 TOP 榜
  const rt = (st.rule_top || []).slice(0, 8);
  const ruleBox = document.getElementById('reportRuleTop');
  if (!ruleBox) return;
  if (!rt.length) { ruleBox.innerHTML = '<div class="empty-state"><div class="empty-icon">' + ico('check-circle','ico-xl') + '</div><p>该区间无规则命中</p></div>'; }
  else {
    const max = Math.max(...rt.map(e => e.count), 1);
    ruleBox.innerHTML = rt.map(e => `
      <div class="errbar-row">
        <span class="errbar-name" style="font-family:monospace;font-size:11px;" title="${escapeHtml(e.rule_id)}">${escapeHtml(e.rule_id)}</span>
        <span class="errbar-track"><span class="errbar-fill" style="width:${Math.max(4, (e.count / max) * 100)}%;background:var(--primary)"></span></span>
        <span class="errbar-val">${e.count}</span>
      </div>`).join('');
  }

  // 医生排行榜
  const dr = (st.doctor_rank || []).slice(0, 8);
  const drBox = document.getElementById('reportDoctorRank');
  if (!drBox) return;
  if (!dr.length) { drBox.innerHTML = '<div class="empty-state"><div class="empty-icon">' + ico('doctor','ico-xl') + '</div><p>该区间无医生质控记录</p></div>'; }
  else {
    const max = Math.max(...dr.map(d => d.findings), 1);
    drBox.innerHTML = dr.map((d, i) => `
      <div class="errbar-row">
        <span class="errbar-name" title="${escapeHtml(d.user_id)}">${i + 1}. ${escapeHtml(d.name || d.user_id)} <span class="muted" style="font-size:11px;">(${d.samples} 份报告)</span></span>
        <span class="errbar-track"><span class="errbar-fill" style="width:${Math.max(4, (d.findings / max) * 100)}%;background:#7c6cf0"></span></span>
        <span class="errbar-val">${d.findings} 问题</span>
      </div>`).join('');
  }
}



function renderModalityChart(byModality) {
  const container = document.getElementById('modalityChart');
  const entries = Object.entries(byModality).sort((a,b) => b[1]-a[1]);
  const maxVal = Math.max(...entries.map(e=>e[1]), 1);

  container.innerHTML = entries.map(([mod, count]) => {
    const h = Math.max(20, (count / maxVal) * 200);
    const colors = { CT:'#2d6cdf', DR:'#1fa971', MR:'#e8941a', XA:'#e5484d', US:'#7c6cf0' };
    return `
      <div style="flex:1;display:flex;flex-direction:column;align-items:center;gap:6px;">
        <span style="font-size:13px;font-weight:700;color:var(--text-primary);">${count}</span>
        <div style="width:36px;height:${h}px;border-radius:8px;background:${colors[mod]||'var(--primary)'};transition:height 0.5s;"></div>
        <span style="font-size:11px;color:var(--text-muted);font-weight:600;">${mod}</span>
      </div>`;
  }).join('');

  if (entries.length === 0) {
    container.innerHTML = '<div style="flex:1;text-align:center;color:var(--text-muted);padding:40px 0;">暂无数据</div>';
  }
}

function renderRecentTable(items) {
  const tbody = document.getElementById('recentBody');
  if (!items.length) {
    tbody.innerHTML = '<tr><td colspan="5" style="text-align:center;color:var(--text-muted);padding:24px;">暂无数据</td></tr>';
    return;
  }
  tbody.innerHTML = items.slice(0,8).map(r => `
    <tr>
      <td style="font-size:12px;color:var(--text-muted);">${escapeHtml((r.ts||'--').slice(5,16))}</td>
      <td>${escapeHtml(r.patient||'--')}</td>
      <td><span class="tag info">${escapeHtml(r.modality||'--')}</span></td>
      <td>${escapeHtml(r.applied_site||'--')}</td>
      <td>
        <span class="tag ${(r.scores?.accuracy||0)>=90?'success':'warning'}">
          ${(r.scores?.accuracy||0).toFixed(0)}
        </span>
      </td>
    </tr>
  `).join('');
}

// ==================== 样本库 ====================
async function loadSamples() {
  try {
    const res = await apiFetch('/api/v1/samples?page_size=50');
    const data = await res.json();
    const items = (data.data || {}).items || [];
    const tbody = document.getElementById('samplesBody');

    if (!items.length) {
      tbody.innerHTML = '<tr><td colspan="11" style="text-align:center;color:var(--text-muted);padding:32px;">暂无样本数据</td></tr>';
      return;
    }

    tbody.innerHTML = items.map(r => `
      <tr>
        <td style="color:var(--text-muted);font-size:12px;">${r.id}</td>
        <td style="font-size:12px;">${r.ts||'--'}</td>
        <td>${escapeHtml(r.patient)||'--'}</td>
        <td>${r.gender||'--'}</td>
        <td>${r.age||'--'}</td>
        <td><span class="tag info">${r.modality||'--'}</span></td>
        <td>${escapeHtml(r.applied_site)||'--'}</td>
        <td>${r.findings_count||0}</td>
        <td><span class="tag ${(r.scores?.accuracy||0)>=90?'success':'warning'}">${(r.scores?.accuracy||0).toFixed(0)}</span></td>
        <td><span class="tag ${(r.scores?.completeness||0)>=90?'success':'warning'}">${(r.scores?.completeness||0).toFixed(0)}</span></td>
        <td style="white-space:nowrap;">
          <button class="btn btn-outline btn-sm" onclick="viewSample(${r.id})">${ico('eye','ico-sm')} 查看</button>
          <button class="btn btn-outline btn-sm" onclick="deleteSample(${r.id})">${ico('trash','ico-sm')}</button>
        </td>
      </tr>
    `).join('');
  } catch (e) { console.error(e); }
}

// ---------- 样本详情 / 删除 ----------
async function viewSample(sid) {
  try {
    const res = await apiFetch('/api/v1/samples/' + sid);
    const data = await res.json();
    if (!data.ok) throw new Error(data.message || '读取失败');
    const s = data.data || {};
    let findings = [];
    try { findings = JSON.parse(s.findings_json || '[]'); } catch (e) {}
    let scores = {};
    try { scores = JSON.parse(s.scores_json || '{}'); } catch (e) {}

    document.getElementById('sampleModalTitle').innerHTML = ico('file') + ` 样本 #${s.id} · ${escapeHtml(s.patient || '未知患者')}`;
    document.getElementById('sampleModalBody').innerHTML = `
      <div class="sample-kv">
        <div><span>时间</span><b>${escapeHtml(s.ts || '--')}</b></div>
        <div><span>性别 / 年龄</span><b>${escapeHtml(s.gender || '--')} / ${escapeHtml(String(s.age || '--'))}</b></div>
        <div><span>成像方式</span><b>${escapeHtml(s.modality || '--')}</b></div>
        <div><span>检查部位</span><b>${escapeHtml(s.applied_site || '--')}${s.laterality ? '（' + escapeHtml(s.laterality) + '）' : ''}</b></div>
        <div><span>操作工号</span><b>${escapeHtml(s.user_id || '--')}</b></div>
        <div><span>录入来源</span><b>${escapeHtml(({
          manual: '手工录入', paste: '粘贴分栏', clipboard: '剪贴板监听',
          ocr_screen: '屏幕 OCR', ocr_screen_edited: '屏幕 OCR（人工修改）',
          ocr_file: '图片 OCR', ocr_file_edited: '图片 OCR（人工修改）',
          sample: '样本库'
        })[s.source] || s.source || '--')}${s.ocr_confidence != null ? ' · 置信度 ' + escapeHtml(String(s.ocr_confidence)) : ''}</b></div>
        <div><span>发现数</span><b>${findings.length}</b></div>
        ${Object.entries(scores).map(([k, v]) =>
          `<div><span>${escapeHtml(k)}</span><b>${typeof v === 'number' ? v.toFixed(1) : escapeHtml(String(v))}</b></div>`).join('')}
      </div>
      <div style="font-size:12px;font-weight:700;margin:6px 0;">报告正文</div>
      <div class="sample-report">${escapeHtml(s.report_text || '')}</div>
      <div style="font-size:12px;font-weight:700;margin:14px 0 6px;">质控发现（${findings.length} 条）</div>
      ${findings.length ? `<ul class="finding-list" style="display:block">${findings.map(f => {
        const m = SEV_META[f.severity] || SEV_META.low;
        const explainItems = Array.isArray(f.explain) ? f.explain.map(x => String(x || '')).filter(Boolean) : [];
        const explainText = explainItems.join('\n');
        const explainLine = explainItems.length ? `<div class="finding-explain" title="${escapeHtml(explainText)}">
          <div class="finding-explain-preview">${ico('search','ico-sm')} ${escapeHtml(explainItems[0])}</div>
          ${explainItems.length > 1 ? `<details class="finding-explain-more">
            <summary>+${explainItems.length - 1} 条依据</summary>
            <div class="finding-explain-detail">${escapeHtml(explainItems.slice(1).join('\n'))}</div>
          </details>` : ''}
        </div>` : '';
        const basisLine = f.basis ? `<div class="finding-basis"><span class="finding-basis-tag">依据</span><span>${escapeHtml(f.basis)}</span></div>` : '';
        return `<li class="finding-item">
          <span class="severity-dot ${f.severity}"></span>
          <span class="sev-badge ${m.cls}">${ico(m.icon,'ico-sm')} ${m.label}</span>
          <div><div class="finding-text ${m.cls}">${escapeHtml(f.message)}</div>
          <div class="finding-meta">${escapeHtml(f.rule_id || '')} · ${escapeHtml(f.error_type || '')}</div>${basisLine}${explainLine}</div>
        </li>`; }).join('')}</ul>`
        : '<div style="font-size:13px;color:var(--text-muted);">无发现，报告质量良好</div>'}
    `;
    document.getElementById('sampleLoadBtn').onclick = () => { loadSampleToWorkspace(s); };
    document.getElementById('sampleDelBtn').onclick = () => { closeSampleModal(); deleteSample(s.id); };
    document.getElementById('sampleExportWordBtn').onclick = () => { exportSampleReport(s.id, 'docx'); };
    document.getElementById('sampleExportPdfBtn').onclick = () => { exportSampleReport(s.id, 'pdf'); };
    document.getElementById('sampleModal').style.display = 'flex';
  } catch (e) { toast('读取样本失败: ' + e.message, 'error'); }
}

function closeSampleModal() { document.getElementById('sampleModal').style.display = 'none'; }

function loadSampleToWorkspace(s) {
  const parts = splitReportSections(s.report_text || '');
  setVal('mPatient', s.patient); setVal('mGender', s.gender); setVal('mAge', s.age);
  setVal('mModality', s.modality); setVal('mSite', s.applied_site); setVal('mLaterality', s.laterality);
  document.getElementById('findingsText').value = parts.findings;
  document.getElementById('impressionText').value = parts.impression;
  document.getElementById('findingsCount').textContent = parts.findings.length + ' 字';
  document.getElementById('impressionCount').textContent = parts.impression.length + ' 字';
  setReportSource('sample');
  window.ACTIVE_QUEUE_ID = null;   // 来自样本库，非队列条目
  closeSampleModal();
  gotoPage('qc');
  runQC();
}

async function deleteSample(sid) {
  if (!(await confirmAction('删除样本', `确认删除样本 #${sid}？删除后不可恢复。`, true, '删除'))) return;
  try {
    // 必须用 apiFetch 携带 X-Emp-Id：后端按归属校验，裸 fetch 不带身份会被拒
    const res = await apiFetch('/api/v1/samples/' + sid, { method: 'DELETE' });
    const data = await res.json();
    if (!data.ok) throw new Error(data.message || '删除失败');
    toast('样本 #' + sid + ' 已删除', 'success');
    loadSamples();
  } catch (e) { toast('删除失败: ' + e.message, 'error'); }
}

async function exportSamples() {
  // 让用户选择导出格式：CSV(Excel友好) / JSON(原样) / DOCX(Word报告) / PDF
  const fmt = await _pickExportFormat();
  if (!fmt) return;
  try {
    toast(`正在导出 ${fmt.toUpperCase()} 样本库...`, 'info');
    const res = await apiFetch('/api/v1/samples/export', {
      method: 'POST',
      headers: {'Content-Type':'application/json'},
      body: JSON.stringify({ fmt })
    });
    const data = await res.json();
    if (!data.ok) {
      toast('导出失败: ' + (data.message || data.detail || ''), 'error');
      return;
    }
    const p = data.data.path || '';
    // 同时尝试触发浏览器下载（桌面 WebView / 浏览器均可）
    downloadExportedFile(p);
    toast('导出成功: ' + p, 'success');
  } catch(e) { toast('导出请求失败: ' + e.message, 'error'); }
}

/** 弹出导出格式选择（模态框，兼容 pywebview）。返回 'csv'|'json'|'docx'|'pdf' 或 null */
let _exportFmtResolve = null;
function _pickExportFormat() {
  return new Promise(resolve => {
    _exportFmtResolve = resolve;
    const t = document.getElementById('exportFmtTitle');
    if (t) t.textContent = '选择导出格式';
    const d = document.getElementById('exportFmtDesc');
    if (d) d.textContent = '导出整个样本库为以下格式：';
    const csv = document.getElementById('exportFmtCsv');
    const json = document.getElementById('exportFmtJson');
    if (csv) csv.style.display = 'grid';
    if (json) json.style.display = 'grid';
    const m = document.getElementById('exportFmtModal');
    if (m) m.style.display = 'flex';
    else resolve('docx');   // 元素缺失兜底：默认 Word
  });
}

/** 质控报告单格式选择（模态框）。返回 'docx'|'pdf' 或 null */
function _pickReportFormat() {
  return new Promise(resolve => {
    _exportFmtResolve = resolve;
    const t = document.getElementById('exportFmtTitle');
    if (t) t.textContent = '导出质控报告单';
    const d = document.getElementById('exportFmtDesc');
    if (d) d.textContent = '把当前质控结果（原报告 + 发现 + 评分）导出为报告单：';
    const csv = document.getElementById('exportFmtCsv');
    const json = document.getElementById('exportFmtJson');
    if (csv) csv.style.display = 'none';
    if (json) json.style.display = 'none';
    const m = document.getElementById('exportFmtModal');
    if (m) m.style.display = 'flex';
    else resolve('docx');
  });
}

function closeExportFmtModal() {
  const m = document.getElementById('exportFmtModal');
  if (m) m.style.display = 'none';
  if (_exportFmtResolve) { _exportFmtResolve(null); _exportFmtResolve = null; }
}

function pickExportFmt(fmt) {
  const m = document.getElementById('exportFmtModal');
  if (m) m.style.display = 'none';
  if (_exportFmtResolve) { _exportFmtResolve(fmt); _exportFmtResolve = null; }
}

/** 让浏览器/WebView 下载服务端生成的导出文件（GET /files/download） */
function downloadExportedFile(path) {
  const name = (path || '').split(/[\\/]/).pop();
  if (!name) return;
  const a = document.createElement('a');
  a.href = '/api/v1/files/download?file=' + encodeURIComponent(name);
  a.download = name;
  document.body.appendChild(a);
  a.click();
  setTimeout(() => a.remove(), 500);
}

/** 当前工作区质控结果直接导出质控报告单（无需入库） */
async function exportQcReport() {
  const fEl = document.getElementById('findingsText');
  const iEl = document.getElementById('impressionText');
  if (!fEl || !iEl) return;
  const report = [fEl.value, iEl.value].filter(Boolean).join('\n');
  if (!report.trim()) { toast('请先输入报告内容再导出', 'warn'); return; }
  const fmt = await _pickReportFormat();
  if (!fmt) return;
  // 复用最近一次质控发现与评分（若尚未质控则自动跑一遍）
  let findings = _qcAllFindings || [];
  let scores = null;
  try { scores = JSON.parse(document.getElementById('scoreAcc').textContent === '--' ? 'null' : '{}'); } catch (e) {}
  if (!findings.length) {
    toast('正在运行质控以获取发现...', 'info');
    const ok = await runQC();
    if (!ok) return;
    findings = _qcAllFindings || [];
  }
  // 从界面读取当前评分（仅展示用途，后端导出兼容 dict/score 两种结构）
  const scoreObj = {};
  const sids = { scoreAcc: '准确性', scoreComp: '完整性', scoreNorm: '规范性', scoreTime: '及时性' };
  for (const [elId, cn] of Object.entries(sids)) {
    const el = document.getElementById(elId);
    if (el && el.textContent !== '--') scoreObj[cn] = { score: parseFloat(el.textContent) || 0, deductions: [] };
  }
  try {
    const res = await apiFetch('/api/v1/qc/export-report', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ report, meta: currentQcMeta(), findings, scores: scoreObj, fmt })
    });
    const data = await res.json();
    if (!data.ok) { toast('导出失败: ' + (data.message || data.detail || ''), 'error'); return; }
    const p = data.data.path || '';
    downloadExportedFile(p);
    toast('质控报告单已导出: ' + p, 'success');
  } catch (e) { toast('导出失败: ' + e.message, 'error'); }
}



/** 样本详情：导出质控报告单（Word） */
async function exportSampleReport(sid, fmt) {
  if (!sid) { toast('样本 ID 无效', 'error'); return; }
  try {
    toast(`正在生成质控报告单（${fmt === 'pdf' ? 'PDF' : 'Word'}）...`, 'info');
    const res = await apiFetch(`/api/v1/samples/${sid}/export-report`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ fmt })
    });
    const data = await res.json();
    if (!data.ok) {
      toast('导出失败: ' + (data.message || data.detail || ''), 'error');
      return;
    }
    const p = data.data.path || '';
    downloadExportedFile(p);
    toast('质控报告单已导出: ' + p, 'success');
  } catch (e) { toast('导出失败: ' + e.message, 'error'); }
}

async function importSamples() {
  const inp = document.createElement('input');
  inp.type = 'file';
  inp.accept = '.csv,.json';
  inp.onchange = async () => {
    const f = inp.files && inp.files[0];
    if (!f) return;
    const fd = new FormData();
    fd.append('file', f);
    try {
      toast('正在导入样本...', 'info');
      const res = await apiFetch('/api/v1/samples/import/upload', { method: 'POST', body: fd });
      const data = await res.json();
      if (!data.ok) throw new Error(data.message || '导入失败');
      toast(`导入完成：新增 ${data.data.inserted} 条，跳过 ${data.data.skipped} 条`, 'success');
      loadSamples();
    } catch (e) {
      toast('导入失败: ' + e.message, 'error');
    }
  };
  inp.click();
}


Object.assign(window, { loadQueue, queueRunAll, queueClear, queueLoad, queueRemove, enqueueCurrent, loadSamples, loadStatsReport, viewSample, closeSampleModal, deleteSample, exportSamples, importSamples, closeExportFmtModal, pickExportFmt, exportQcReport, loadDashboard, exportSampleReport, downloadExportedFile, loadErrorTypes, loadTrend, loadSampleToWorkspace, renderStatsReport, renderModalityChart, renderRecentTable });

// ====== module: ocr.js ======

// ==================== 框选 OCR（三段识别） ====================
// 三区对应 PACS：basic=病人基础信息 / findings=影像描述 / impression=影像诊断
// 后端 /api/v1/screen/ocr 按 basic/findings/impression 键返回，故框 key 与之对齐。
const OCR_MODAL = 'ocrModal';
const ocrState = {
  mode: 'file',        // 'file'=本地上传/粘贴图；'screen'=截取 PACS 全屏
  img: null, naturalW: 0, naturalH: 0,
  screen: null,        // { b64, width, height, thumb_width, thumb_height }
  // 框以图片显示尺寸的比例表示 (0~1)
  boxes: [
    { key: 'basic',      name: '病人基础信息', color: '#3b82f6', x: 0.03, y: 0.02, w: 0.94, h: 0.26 },
    { key: 'findings',   name: '影像描述',     color: '#22c55e', x: 0.03, y: 0.30, w: 0.94, h: 0.32 },
    { key: 'impression', name: '影像诊断',     color: '#f59e0b', x: 0.03, y: 0.64, w: 0.94, h: 0.33 },
  ],
  drag: null,
};

function openOcrModal() {
  if (!document.getElementById('page-qc').classList.contains('active')) switchPage('qc', document.querySelector('.nav-cell[data-page="qc"]'));
  document.getElementById(OCR_MODAL).style.display = 'flex';
  // 载入上次「记住框位」保存的比例框
  apiFetch('/api/v1/screen/regions').then(r => r.json()).then(d => {
    const wr = (d.data || {}).web_regions;
    if (wr && typeof wr === 'object') {
      ocrState.boxes.forEach(b => {
        if (wr[b.key]) Object.assign(b, {
          x: +wr[b.key].x, y: +wr[b.key].y, w: +wr[b.key].w, h: +wr[b.key].h
        });
      });
      if (ocrState.img) ocrRender();
    }
  }).catch(() => {});
  ocrLoadCaptureSources();
}
function closeOcrModal() { document.getElementById(OCR_MODAL).style.display = 'none'; }

function ocrResetBoxes() {
  ocrState.boxes = [
    { key: 'basic',      name: '病人基础信息', color: '#3b82f6', x: 0.03, y: 0.02, w: 0.94, h: 0.26 },
    { key: 'findings',   name: '影像描述',     color: '#22c55e', x: 0.03, y: 0.30, w: 0.94, h: 0.32 },
    { key: 'impression', name: '影像诊断',     color: '#f59e0b', x: 0.03, y: 0.64, w: 0.94, h: 0.33 },
  ];
  ocrRender();
}

function ocrLoadFile(e) {
  const f = e.target.files && e.target.files[0];
  if (f) ocrSetImageFromUrl(URL.createObjectURL(f));
}
function ocrSetImageFromUrl(url) {
  ocrState.mode = 'file';
  ocrState.screen = null;
  const img = new Image();
  img.onload = () => {
    ocrState.img = img;
    ocrState.naturalW = img.naturalWidth;
    ocrState.naturalH = img.naturalHeight;
    document.getElementById('ocrPlaceholder').style.display = 'none';
    document.getElementById('ocrCanvas').style.display = 'block';
    ocrRender();
  };
  img.onerror = () => toast('图片加载失败', 'error');
  img.src = url;
}

/** 截屏来源（多显示器 / 指定窗口，2027-01-02） */
async function ocrLoadCaptureSources() {
  const sel = document.getElementById('ocrCaptureSel');
  if (!sel) return;
  try {
    const res = await apiFetch('/api/v1/screen/sources');
    const d = await res.json();
    if (!d.ok) return;
    const data = d.data || {};
    sel.innerHTML = '';
    const displays = data.displays || [];
    displays.forEach(dp => {
      const o = document.createElement('option');
      o.value = 'screen:' + dp.id;
      o.textContent = '屏幕：' + (dp.name || ('显示器' + dp.index)) + ' (' + dp.width + '×' + dp.height + ')';
      sel.appendChild(o);
    });
    const windows = data.windows || [];
    if (windows.length) {
      const og = document.createElement('optgroup');
      og.label = '窗口（只截该窗口）';
      windows.forEach(w => {
        const o = document.createElement('option');
        o.value = 'window:' + w.id;
        o.textContent = '窗口：' + (w.label || w.title || w.id);
        o.dataset.label = String(w.label || w.title || '');
        og.appendChild(o);
      });
      sel.appendChild(og);
    }
    const cap = data.capture || {};
    let cur = '';
    if (cap.mode === 'window' && cap.window_id) cur = 'window:' + cap.window_id;
    else if (displays.length) cur = 'screen:' + (cap.display_id != null ? cap.display_id : displays[0].id);
    if (cur && [...sel.options].some(o => o.value === cur)) sel.value = cur;
  } catch (e) { /* 枚举失败不影响手动截屏（默认主屏） */ }
}

async function ocrChangeCaptureSource() {
  const sel = document.getElementById('ocrCaptureSel');
  if (!sel || !sel.value) return;
  const idx = sel.selectedIndex;
  const val = sel.value || '';
  const i = val.indexOf(':');
  const mode = i >= 0 ? val.slice(0, i) : 'screen';
  const id = i >= 0 ? val.slice(i + 1) : '';
  const body = { mode: mode, display_id: null, window_id: null,
                 label: (sel.options[idx] && sel.options[idx].textContent || '').trim() };
  if (mode === 'window') body.window_id = id;
  else if (id !== '') body.display_id = Number(id);
  try {
    const res = await apiFetch('/api/v1/screen/capture-source', {
      method: 'PUT', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body)
    });
    const d = await res.json();
    if (!d.ok) throw new Error(d.message || '保存失败');
    ocrState.screen = null;
    const hint = document.getElementById('ocrSourceHint');
    if (hint && sel.options[idx]) hint.textContent = '当前来源：' + sel.options[idx].textContent + '（点「截取」抓取该画面）';
    toast('截屏来源已切换', 'success');
  } catch (e) { toast('切换截屏来源失败: ' + e.message, 'error'); }
}

/** 截取当前来源画面（主屏/指定显示器/指定窗口）：/api/v1/screen/capture，原图缓存在服务端 */
async function ocrGrabScreen() {
  const hint = document.getElementById('ocrSourceHint');
  const status = document.getElementById('ocrStatus');
  if (status) status.textContent = '正在截取画面...';
  try {
    const res = await apiFetch('/api/v1/screen/capture', { method: 'POST' });
    const data = await res.json();
    if (!data.ok) throw new Error(data.message || '截屏失败');
    const d = data.data;
    ocrState.mode = 'screen';
    ocrState.screen = {
      b64: d.image_base64, width: d.width, height: d.height,
      thumb_width: d.thumb_width, thumb_height: d.thumb_height,
    };
    ocrState.naturalW = d.thumb_width;     // 画布按缩略图尺寸渲染，比例框 0~1 通用
    ocrState.naturalH = d.thumb_height;
    const img = new Image();
    img.onload = () => {
      ocrState.img = img;
      document.getElementById('ocrPlaceholder').style.display = 'none';
      document.getElementById('ocrCanvas').style.display = 'block';
      ocrRender();
    };
    img.src = 'data:image/png;base64,' + d.image_base64;
    if (hint) hint.textContent = `已截取 ${d.width}×${d.height}（缩略显示），拖动三框分别框选后点识别`;
    if (status) status.textContent = '';
    toast('已截取画面，拖动三框框选区域', 'success');
  } catch (e) {
    if (status) status.textContent = '';
    toast('截屏失败: ' + e.message, 'error');
  }
}

/** 持久化当前框位（PUT /api/v1/screen/regions），下次进入自动复原 */
async function ocrSaveRegions() {
  try {
    const regions = {};
    ocrState.boxes.forEach(b => {
      regions[b.key] = {
        x: +b.x.toFixed(4), y: +b.y.toFixed(4),
        w: +b.w.toFixed(4), h: +b.h.toFixed(4),
      };
    });
    const res = await apiFetch('/api/v1/screen/regions', {
      method: 'PUT', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(regions)
    });
    const data = await res.json();
    if (!data.ok) throw new Error(data.message || '保存失败');
    toast('已记住框位，下次自动复原', 'success');
  } catch (e) {
    toast('保存框位失败: ' + e.message, 'error');
  }
}

// 粘贴截图（仅在模态打开时处理；监听挂在 window，避免焦点不在画布时 Ctrl+V 无效）
window.addEventListener('paste', (e) => {
  if (document.getElementById(OCR_MODAL).style.display !== 'flex') return;
  // 粘贴发生在输入框时保留默认行为（例如往报告文本域粘贴文字）
  const t = e.target;
  if (t && (t.tagName === 'INPUT' || t.tagName === 'TEXTAREA' || t.isContentEditable)) return;
  const items = e.clipboardData && e.clipboardData.items;
  if (!items) return;
  for (const it of items) {
    if (it.type.startsWith('image/')) {
      ocrSetImageFromUrl(URL.createObjectURL(it.getAsFile()));
      e.preventDefault();
      break;
    }
  }
});

function ocrScale() {
  const cv = document.getElementById('ocrCanvas');
  const wrap = document.getElementById('ocrCanvasWrap');
  const maxW = wrap.clientWidth - 12;
  const maxH = 460;
  let w = ocrState.naturalW, h = ocrState.naturalH;
  const r = Math.min(maxW / w, maxH / h, 1);
  w = Math.round(w * r); h = Math.round(h * r);
  if (cv.width !== w) cv.width = w;
  if (cv.height !== h) cv.height = h;
  return { w, h };
}

function ocrRender() {
  const cv = document.getElementById('ocrCanvas');
  const ctx = cv.getContext('2d');
  if (!ocrState.img) return;
  const { w, h } = ocrScale();
  ctx.clearRect(0, 0, w, h);
  ctx.drawImage(ocrState.img, 0, 0, w, h);
  ocrState.boxes.forEach((b, idx) => {
    const x = b.x * w, y = b.y * h, bw = b.w * w, bh = b.h * h;
    ctx.strokeStyle = b.color; ctx.lineWidth = 2;
    ctx.strokeRect(x, y, bw, bh);
    ctx.fillStyle = b.color; ctx.font = '12px sans-serif';
    const tw = ctx.measureText(b.name).width + 10;
    ctx.fillRect(x, y - 18, tw, 18);
    ctx.fillStyle = '#fff'; ctx.fillText(b.name, x + 5, y - 5);
    ctx.fillStyle = b.color;
    ctx.fillRect(x + bw - 10, y + bh - 10, 10, 10);
    ctx.beginPath(); ctx.arc(x + 12, y + 12, 9, 0, 7); ctx.fill();
    ctx.fillStyle = b.color; ctx.font = 'bold 11px sans-serif';
    ctx.fillText(String(idx + 1), x + 8, y + 16);
  });
}

// 鼠标交互：移动 / 缩放
(function bindOcrCanvas() {
  const cv = document.getElementById('ocrCanvas');
  function pos(e) {
    const rect = cv.getBoundingClientRect();
    return { px: e.clientX - rect.left, py: e.clientY - rect.top };
  }
  cv.addEventListener('mousedown', (e) => {
    const p = pos(e);
    const { w, h } = ocrScale();
    for (let i = ocrState.boxes.length - 1; i >= 0; i--) {
      const b = ocrState.boxes[i];
      const bx = b.x * w, by = b.y * h, bw = b.w * w, bh = b.h * h;
      if (p.px >= bx + bw - 12 && p.px <= bx + bw + 2 && p.py >= by + bh - 12 && p.py <= by + bh + 2) {
        ocrState.drag = { idx: i, mode: 'resize' }; return;
      }
      if (p.px >= bx && p.px <= bx + bw && p.py >= by && p.py <= by + bh) {
        ocrState.drag = { idx: i, mode: 'move', ox: p.px - bx, oy: p.py - by }; return;
      }
    }
  });
  window.addEventListener('mousemove', (e) => {
    if (!ocrState.drag) return;
    const p = pos(e);
    const { w, h } = ocrScale();
    const b = ocrState.boxes[ocrState.drag.idx];
    if (ocrState.drag.mode === 'move') {
      b.x = Math.max(0, Math.min(1 - b.w, (p.px - ocrState.drag.ox) / w));
      b.y = Math.max(0, Math.min(1 - b.h, (p.py - ocrState.drag.oy) / h));
    } else {
      b.w = Math.max(0.05, Math.min(1 - b.x, (p.px - b.x * w) / w));
      b.h = Math.max(0.05, Math.min(1 - b.y, (p.py - b.y * h) / h));
    }
    ocrRender();
  });
  window.addEventListener('mouseup', () => { ocrState.drag = null; });
})();

async function ocrCropAndRecognize(box) {
  const off = document.createElement('canvas');
  off.width = Math.max(1, Math.round(box.w * ocrState.naturalW));
  off.height = Math.max(1, Math.round(box.h * ocrState.naturalH));
  const octx = off.getContext('2d');
  octx.drawImage(ocrState.img, box.x * ocrState.naturalW, box.y * ocrState.naturalH, off.width, off.height, 0, 0, off.width, off.height);
  const b64 = off.toDataURL('image/png').split(',')[1];
  const res = await apiFetch('/api/v1/ocr/base64', {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ image_base64: b64 })
  });
  const data = await res.json();
  if (!data.ok) throw new Error(data.message || 'OCR 失败');
  const d = data.data || {};
  return { text: d.text || '', confidence: d.confidence || null };
}

// OCR 置信度合并/文案（2027-01-02）：文件模式三区分别识别，按行数加权合并。
function _combineConfidences(confs) {
  const vals = (confs || []).filter(c => c && c.total_lines > 0);
  if (!vals.length) return null;
  const total = vals.reduce((s, c) => s + (c.total_lines || 0), 0);
  if (!total) return null;
  const avg = Math.round(vals.reduce((s, c) => s + (c.avg || 0) * (c.total_lines || 0), 0) / total * 10000) / 10000;
  const mn = Math.min(...vals.map(c => Number(c.min) || 0));
  const low = vals.reduce((s, c) => s + (c.low_lines || 0), 0);
  const gate = vals[0].gate || 0.78;
  return { avg, min: Math.round(mn * 10000) / 10000, low_lines: low, total_lines: total,
           gate, confident: (avg >= gate && (low / total) <= 0.35) };
}
function _confNote(conf) {
  if (!conf) return '';
  return `平均置信度 ${conf.avg}（门槛 ${conf.gate}）` +
    (conf.low_lines ? `，低置信 ${conf.low_lines} 行` : '') +
    (conf.confident ? '' : '（置信度偏低）');
}

async function ocrRecognize() {
  const status = document.getElementById('ocrStatus');
  const btn = document.getElementById('ocrRecognizeBtn');
  const setBusy = (on) => {
    if (status && on) status.textContent = 'OCR 推理中（画面未变的区域会直接复用，不重复计算）…';
    if (btn) { btn.disabled = on; btn.textContent = on ? '识别中…' : '识别并填充'; }
  };
  if (status) status.textContent = '';
  if (ocrState.mode === 'screen') {
    if (!ocrState.screen) { toast('请先点「截取 PACS 画面」', 'error'); return; }
    setBusy(true);
    try {
      const regions = {};
      ocrState.boxes.forEach(b => regions[b.key] = {
        x: +b.x.toFixed(4), y: +b.y.toFixed(4), w: +b.w.toFixed(4), h: +b.h.toFixed(4)
      });
      const refresh = document.getElementById('ocrRefresh')?.checked;
      const res = await apiFetch('/api/v1/screen/ocr', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ regions, refresh })
      });
      const data = await res.json();
      if (!data.ok) throw new Error(data.message || 'OCR 失败');
      const t = (data.data && data.data.texts) || {};
      const overall = (data.data && data.data.confidence && data.data.confidence.overall) || null;
      ocrFill({ basic: t.basic, findings: t.findings, impression: t.impression },
               (data.data && data.data.meta) || null,
               { source: 'ocr_screen', confidence: overall });
      if (status) status.textContent = '三段识别完成 · ' + _confNote(overall);
      if (overall && overall.confident === false) {
        toast('OCR 置信度偏低（平均 ' + overall.avg + ' < 门槛 ' + overall.gate + '），请核对识别文本', 'warn');
      } else {
        toast('三段识别完成，已填充到对应区域', 'success');
      }
    } catch (e) { toast('OCR 出错: ' + e.message, 'error'); }
    finally { setBusy(false); }
    return;
  }
  // 文件 / 粘贴图模式：本地裁剪三段后逐张调 /api/v1/ocr/base64
  if (!ocrState.img) { toast('请先粘贴或选择报告截图', 'error'); return; }
  setBusy(true);
  try {
    const results = await Promise.all(ocrState.boxes.map(async (b) => {
      const r = await ocrCropAndRecognize(b);
      return { key: b.key, text: r.text, confidence: r.confidence };
    }));
    const map = {}; const confs = [];
    results.forEach(r => { map[r.key] = r.text; if (r.confidence) confs.push(r.confidence); });
    const overall = _combineConfidences(confs);
    // 图片模式也走后端 extract_meta_full（与屏幕模式一致），姓名回填更稳健；失败则回退前端解析
    let meta = null;
    try {
      const mr = await apiFetch('/api/v1/ocr/meta', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ basic: map.basic || '', findings: map.findings || '', impression: map.impression || '' })
      });
      const md = await mr.json();
      if (md.ok && md.data && md.data.meta) meta = md.data.meta;
    } catch (e) { /* 忽略，走前端兜底 */ }
    ocrFill(map, meta, { source: 'ocr_file', confidence: overall });
    if (status) status.textContent = '三段识别完成 · ' + _confNote(overall);
    if (overall && overall.confident === false) {
      toast('OCR 置信度偏低（平均 ' + overall.avg + ' < 门槛 ' + overall.gate + '），请核对识别文本', 'warn');
    } else {
      toast('三段识别完成，已填充到对应区域', 'success');
    }
  } catch (e) { toast('OCR 出错: ' + e.message, 'error'); }
  finally { setBusy(false); }
}

// 姓名/性别边界词：识别到这些词即视为「下一个字段」，截断姓名提取，避免吞入性别/年龄
const NAME_BOUND = /(性别|年龄|岁|年|月|日|检查|部位|科室|门诊|住院|床号|住院号|临床|设备|医院|影像|诊断|申请|病案|[男女]|male|female|\d)/i;
function parseName(raw) {
  if (!raw) return '';
  if (/[\u4e00-\u9fa5]/.test(raw)) {
    let s = raw.replace(/\s+/g, '');           // 去掉 OCR 误插的空格（中文名）
    const cut = s.search(NAME_BOUND);
    if (cut > 0) s = s.slice(0, cut);          // 截断到字段边界（性别/年龄等）
    return s;
  }
  const cut = raw.search(new RegExp(NAME_BOUND.source, 'i'));
  return cut > 0 ? raw.slice(0, cut).trim() : raw.trim();
}
function parsePatientInfo(text) {
  const out = {}; let m;
  // 噪声词（字段词/科室词）：无标签兜底时排除，避免把科室/字段误填成姓名
  const NOISE = /(性别|年龄|检查|部位|科室|门诊|住院|床号|影像|诊断|申请|病案|临床|设备|医院|报告|记录|呼吸|心血管|神经|骨科|普外|泌尿|妇科|产科|儿科|急诊|超声|放射|肿瘤|消化|内分泌|免疫|血液|皮肤|眼科|耳鼻喉|口腔|中医|康复|病理|心电|核医学|受理|登记|来源|类型|方法|所见|印象|建议|征象|结论|提示|说明|病床|住院号|门诊号|检查号|影像号)/;
  const COMPOUND = /^(欧阳|司马|诸葛|东方|上官|令狐|皇甫|宇文|慕容|司徒|夏侯|长孙|赫连|万俟|闻人|澹台|尉迟|公孙)/;
  // 部位词（兜底2/3 共用）：排除『胸部』『腰椎』等部位词，避免把部位误填成姓名
  const BODYPART = /^(头部|颈部|胸部|腹部|盆腔|腰部|骶部|尾部|颅脑|头颅|鼻窦|眼眶|涎腺|鼻咽|口咽|喉部|甲状腺|上腹部|中腹部|下腹部|肾上腺|肝脏|胆囊|胰腺|脾脏|肾脏|胃肠|膀胱|前列腺|子宫|卵巢|四肢|关节|肩关节|肘关节|腕关节|髋关节|膝关节|踝关节|腰椎|颈椎|胸椎|骶骨|尾骨|股骨|胫骨|腓骨|肱骨|尺骨|桡骨|骨盆|肋骨|锁骨|脑|颈|胸|腹|盆|腰|骶|颅|颌|面|眼|耳|鼻|咽|喉|肺|肝|胆|胰|脾|肾|胃|肠|膀|乳|肩|肘|腕|髋|膝|踝|指|趾|脊|椎|骨|肋|锁|股|胫|腓|肱|桡)/;
  // 人称/性别/年龄标识（兜底2 共用）
  const PERSON = /(患者?|就\s*诊|受\s*检|病\s*员|病\s*人|name|patient|性\s*别|年\s*龄|男|女|\d)/i;
  // 姓名：优先按标签（姓名/患者姓名/病人姓名/name）提取；OCR 常把姓名与性别连写或插入空格，需清洗
  // 姓名标签对 OCR 误读容错：姓各/性名/姓 名(插空格)/忠者(患者误读)/就诊人/受检者/Patient 等
  const nameRe = /(?:姓\s*[名各]|性\s*[名各]|名\s*[:：]|患\s*[者吉][:：\s\u3000]+|忠\s*[者吉][:：\s\u3000]+|病\s*[人欠员][:：\s\u3000]+|受\s*检\s*者[:：\s\u3000]+|就\s*诊\s*人[:：\s\u3000]+|患者?姓名|病人姓名|name|patient)[:：]?\s*([\u4e00-\u9fa5A-Za-z]+(?:\s+[\u4e00-\u9fa5A-Za-z]+){0,3})/i;
  if ((m = text.match(nameRe))) {
    let cand = parseName(m[1]);
    // 姓名后若紧跟性别/年龄/字段词（『赵六性别』『王五男』），从中截断只留姓名，
    // 与后端 _name_char 行为对齐（遇性别/年龄/字段词即停）。
    cand = cand.replace(/^(.*?)(性别|年龄|男|女|检查|部位|科室|影像|诊断|申请|病案|门诊|住院|床号|sex|male|female).*$/i, '$1');
    out.patient = cand.trim();
  }
  // 兜底1：无标签的 PACS 列表格式「张三 男 45Y」，按「中文串 + 性别字」启发式提取。
  // 优先 2-3 字，候选含科室首字则从左剥离（呼吸内科→张三），避免把科室吞入姓名。
  if (!out.patient) {
    const compact = text.replace(/\s+/g, '');
    const DEPT = '呼吸内科外科科室门诊住院急诊放射超声影像神经骨科泌尿妇科产科儿科肿瘤消化内分泌免疫血液皮肤眼科耳鼻喉口腔中医康复病理心电核医学';
    const stripDept = (s) => { while (s.length > 2 && DEPT.includes(s[0])) s = s.slice(1); return s; };
    let m3 = compact.match(/([\u4e00-\u9fa5]{2,3})[男女]/);
    if (m3) { const c = stripDept(m3[1]); if (c.length >= 2 && !NOISE.test(c)) out.patient = c; }
    if (!out.patient) {
      m3 = compact.match(/([\u4e00-\u9fa5]{4})[男女]/);
      if (m3) { const c = stripDept(m3[1]); if (c.length >= 2 && COMPOUND.test(c) && !NOISE.test(c)) out.patient = c; }
    }
  }
  // 兜底2：完全无标签/无性别字时，仅在「整行无字段词」且行内含『人称/性别/年龄』标识的行中，
  // 取行首像人名的 2-3 字中文串，排除字段词/科室词/部位词，避免把部位/正文误填成姓名。
  if (!out.patient) {
    for (const line of text.split(/\n+/)) {
      if (NOISE.test(line)) continue;
      if (!PERSON.test(line)) continue;
      const mm = line.match(/^\s*(?:[A-Za-z0-9\-]+)?\s*([\u4e00-\u9fa5]{2,3}(?:\s*[\u4e00-\u9fa5])?)/);
      if (!mm) continue;
      const c = mm[1].replace(/\s+/g, '');
      if (c.length < 2) continue;
      if (NOISE.test(c) || BODYPART.test(c)) continue;
      if (c.length <= 3 || COMPOUND.test(c)) { out.patient = c; break; }
    }
  }
  // 兜底3：整行恰好就是 2-3 字中文串（如姓名独占一行的 PACS 大字段：张三 / 王小明），
  // 无标签也无性别字，兜底1/2 都会漏。用 fullmatch 限定「整行即姓名」，排除「未见实质性病灶」
  // 这类长句；部位词(BODYPART)仍排除，故『胸部』『腰椎』不会误填。仅作最后兜底。
  if (!out.patient) {
    for (const line of text.split(/\n+/)) {
      const s = line.trim();
      if (!/^[\u4e00-\u9fa5]{2,3}$/.test(s)) continue;
      if (NOISE.test(s) || BODYPART.test(s)) continue;
      out.patient = s; break;
    }
  }
  if (!out.patient) out.patient = '';
  // 性别：归一化（男/M/male → 男；女/F/female → 女）
  if ((m = text.match(/(?:性别|gender|sex)[:：]?\s*(男|女|M|F|male|female)/i))) {
    const g = m[1].toLowerCase();
    out.gender = (g === 'm' || g === 'male' || g === '男') ? '男' : '女';
  } else if (/男/.test(text) && !/女/.test(text)) {
    out.gender = '男';
  } else if (/女/.test(text) && !/男/.test(text)) {
    out.gender = '女';
  }
  if ((m = text.match(/(?:年龄|age)[:：]?\s*(\d{1,3})/i))) out.age = m[1];
  const mod = text.match(/(CT|MRI|MR|DR|CR|DSA|XA|US|超声|核磁共振|计算机断层)/i);
  if (mod) {
    const v = mod[1].toUpperCase();
    const map = { CT:'CT', MRI:'MR', MR:'MR', DR:'DR', CR:'DR', DSA:'XA', XA:'XA', US:'US', '超声':'US', '核磁共振':'MR', '计算机断层':'CT' };
    out.modality = map[v] || v;
  }
  return out;
}

function ocrFill(map, meta, srcInfo) {
  // 记录来源与置信度：入库样本会带 source / ocr_confidence（2027-01-02）
  if (srcInfo && srcInfo.source) {
    const c = srcInfo.confidence;
    setReportSource(srcInfo.source, c && typeof c.avg === 'number' ? c.avg : null);
  }
  // 前端兜底：拼接三区文本解析（姓名可能落在非 basic 区，如侧边栏/标题栏被划进 findings）
  const combined = [map.basic, map.findings, map.impression].filter(Boolean).join('\n');
  const p = parsePatientInfo(combined);
  // 后端结构化 meta 更鲁棒（extract_meta_full 已跨区补抽），优先覆盖非空字段
  if (meta) {
    if (meta.patient)   p.patient   = meta.patient;
    if (meta.gender)    p.gender    = meta.gender;
    if (meta.age)       p.age       = meta.age;
    if (meta.modality)  p.modality  = meta.modality;
  }
  setVal('mPatient', p.patient);
  setVal('mGender', p.gender);
  setVal('mAge', p.age);
  setVal('mModality', p.modality);
  if (map.findings) setVal('findingsText', map.findings.trim());
  if (map.impression) setVal('impressionText', map.impression.trim());
}

async function ocrPipeline() {
  try {
    let overall = null;
    let source = 'ocr_screen';
    if (ocrState.mode === 'screen') {
      if (!ocrState.screen) { toast('请先点「截取 PACS 画面」', 'error'); return; }
      const regions = {};
      ocrState.boxes.forEach(b => regions[b.key] = {
        x: +b.x.toFixed(4), y: +b.y.toFixed(4), w: +b.w.toFixed(4), h: +b.h.toFixed(4)
      });
      const refresh = document.getElementById('ocrRefresh')?.checked;
      const res = await apiFetch('/api/v1/screen/ocr', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ regions, refresh })
      });
      const data = await res.json();
      if (!data.ok) throw new Error(data.message || 'OCR 失败');
      const t = (data.data && data.data.texts) || {};
      overall = (data.data && data.data.confidence && data.data.confidence.overall) || null;
      ocrFill({ basic: t.basic, findings: t.findings, impression: t.impression },
               (data.data && data.data.meta) || null,
               { source: source, confidence: overall });
    } else {
      source = 'ocr_file';
      if (!ocrState.img) { toast('请先粘贴或选择报告截图', 'error'); return; }
      const results = await Promise.all(ocrState.boxes.map(async (b) => {
        const r = await ocrCropAndRecognize(b);
        return { key: b.key, text: r.text, confidence: r.confidence };
      }));
      const map = {}; const confs = [];
      results.forEach(r => { map[r.key] = r.text; if (r.confidence) confs.push(r.confidence); });
      overall = _combineConfidences(confs);
      // 图片模式同样走后端结构化抽取，保证与屏幕模式一致的稳健回填
      let meta = null;
      try {
        const mr = await apiFetch('/api/v1/ocr/meta', {
          method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ basic: map.basic || '', findings: map.findings || '', impression: map.impression || '' })
        });
        const md = await mr.json();
        if (md.ok && md.data && md.data.meta) meta = md.data.meta;
      } catch (e) { /* 忽略，走前端兜底 */ }
      ocrFill(map, meta, { source: source, confidence: overall });
    }
    // 置信度门槛（2027-01-02）：不达标时不再无条件自动入库——填充 + 跑质控供人工核对，
    // 由用户确认/修改后手动保存；避免 OCR 错字被当成报告错误混进样本库。
    if (!overall || overall.confident === false) {
      const tip = overall
        ? `OCR 置信度偏低（平均 ${overall.avg} < 门槛 ${overall.gate}）`
        : 'OCR 未返回置信度';
      toast(tip + '：已填充并质控，但未自动入库，请核对后手动保存', 'warn');
      closeOcrModal();
      await runQC();
      return;
    }
    toast('已识别并填充，正在导入并质控...', 'info');
    closeOcrModal();
    await saveToLibrary();  // 导入（其内部先跑质控）
    toast('识别 → 导入 → 质控 完成', 'success');
  } catch (e) { toast('流程出错: ' + e.message, 'error'); }
}

// 计算三区（basic/findings/impression）的外接矩形（比例坐标）。
// 用于动态识别限定 OCR 范围：只识别 PACS 报告区，屏蔽屏幕其他无关文字。
function unionRegions(regions) {
  if (!regions) return null;
  let xs = [], ys = [], xe = [], ye = [];
  for (const key of ['basic', 'findings', 'impression']) {
    const r = regions[key];
    if (!r || !(r.w > 0 && r.h > 0)) continue;
    xs.push(r.x); ys.push(r.y); xe.push(r.x + r.w); ye.push(r.y + r.h);
  }
  if (!xs.length) return null;
  return { x: Math.min(...xs), y: Math.min(...ys),
           w: Math.max(...xe) - Math.min(...xs),
           h: Math.max(...ye) - Math.min(...ys) };
}

// 一键识别（不弹框选界面）：复用已保存框位，后端一次请求即完成 抓屏→OCR→填充→质控→入库
let _ocrOneClickBusy = false;
async function ocrOneClick() {
  if (_ocrOneClickBusy) return;     // 防重入：全局热键与 SPA 快捷键可能同时命中
  _ocrOneClickBusy = true;
  try {
    // 1) 读已保存框位；无则提示先去设置
    let regions = null;
    try {
      const r = await apiFetch('/api/v1/screen/regions').then(x => x.json());
      regions = (r && r.data && r.data.web_regions) || null;
    } catch (e) { regions = null; }
    if (!regions || !(regions.basic || regions.findings || regions.impression)) {
      toast('未记住框位：请先点「框选设置」框选三区并「记住框位」', 'error');
      return;
    }

    toast('正在识别 PACS 报告…');
    // 2) 截屏前让出焦点，避免截到应用自身（仅 WebView 桌面端有效）
    _ocrHideApp();
    await new Promise(res => setTimeout(res, 350));

    // 3) 一次请求完成：refresh=true 后端自动重新抓屏 + 识别。
    //    默认 dynamic=true（标题切分）：滚动不变形，但只在三区外接矩形内 OCR，
    //    避免把 PACS 报告区外的无关文字（工具栏/图像区/其他窗口）也识别进来；
    //    设置页关闭动态时才退回三区逐一精确裁剪。
    const silent = !!APP_SETTINGS.ocr_silent;   // 静默模式：后台质控完不强制弹窗
    const useDynamic = !!APP_SETTINGS.ocr_dynamic;
    const dynamicRegion = useDynamic ? unionRegions(regions) : null;
    let ocr;
    try {
      ocr = await apiFetch('/api/v1/screen/ocr', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ regions, refresh: true, dynamic: useDynamic,
                               dynamic_region: dynamicRegion })
      }).then(x => x.json());
    } catch (err) {
      if (!silent) _ocrShowApp();
      toast('OCR 失败：' + ((err && err.message) || err), 'error');
      return;
    }

    if (!ocr || !ocr.ok) {
      if (!silent) _ocrShowApp();
      toast('OCR 失败：' + ((ocr && ocr.message) || '未知错误'), 'error');
      return;
    }
    const t = (ocr.data && ocr.data.texts) || {};
    const overall = (ocr.data && ocr.data.confidence && ocr.data.confidence.overall) || null;
    ocrFill({ basic: t.basic, findings: t.findings, impression: t.impression },
             (ocr.data && ocr.data.meta) || null,
             { source: 'ocr_screen', confidence: overall });

    // 4) 质控：runQC 返回 false 表示失败（空文本/引擎错），此时不再入库、直接收尾。
    //    saveToLibrary 内部仅当无质控结果时才补跑，这里已先显式跑过。
    toast('已识别并填充，正在质控…', 'info');
    const qcOk = await runQC();
    const confident = !!(overall && overall.confident);
    if (qcOk && confident) {
      try {
        await saveToLibrary();
        toast('识别 → 质控 → 导入 完成', 'success');
      } catch (err) {
        toast('入库失败：' + ((err && err.message) || err), 'error');
      }
    } else if (qcOk) {
      // 5) 置信度门槛（2027-01-02）：不达标 → 不回填自动入库，弹回窗口让人工核对后手动保存
      _ocrShowApp();
      const tip = overall
        ? `OCR 置信度偏低（平均 ${overall.avg} < 门槛 ${overall.gate}，低置信 ${overall.low_lines} 行）`
        : 'OCR 未返回置信度';
      toast(tip + '：已填充并质控，但未自动入库，请核对后手动保存', 'warn');
      return;
    }
    // 收尾：非静默模式才把窗口弹回来展示结果；静默模式保持后台，仅 toast 提示
    if (!silent) _ocrShowApp();
  } finally {
    _ocrOneClickBusy = false;
  }
}

// 通过 pywebview 原生桥隐藏/显示窗口（截屏前让出焦点）。浏览器环境无桥则无操作。
function _ocrHideApp() {
  try { window.pywebview && window.pywebview.api && window.pywebview.api.hide_app && window.pywebview.api.hide_app(); } catch (e) {}
}
function _ocrShowApp() {
  try { window.pywebview && window.pywebview.api && window.pywebview.api.show_app && window.pywebview.api.show_app(); } catch (e) {}
}

// 供全局热键调用：若 OCR 模态已开（用户在设置框位）则执行模态内流程，否则一键识别
function ocrHotkey() {
  if (document.getElementById('ocrModal').style.display === 'flex') ocrPipeline();
  else ocrOneClick();
}


Object.assign(window, { openOcrModal, closeOcrModal, ocrLoadFile, ocrGrabScreen, ocrLoadCaptureSources, ocrChangeCaptureSource, ocrSaveRegions, ocrRecognize, ocrResetBoxes, ocrPipeline, ocrOneClick, ocrHotkey });

// ====== module: settings.js ======

// ==================== 系统设置（真实持久化） ====================
// 默认快捷键（与 core.js APP_SETTINGS.shortcuts 初始值一致）：用于「已保存的
// 旧配置缺某个新动作」时兜底——2027-01-01 新增设置页 paste_split 行后，
// 老用户的 shortcuts 里没有这个 key，浅合并会被显示成「未设置」。
const _DEFAULT_SHORTCUTS = {
  run_qc:       { mods: ['ctrl'], key: 'Enter' },
  save_sample:  { mods: ['ctrl'], key: 's' },
  paste_split:  { mods: ['ctrl', 'shift'], key: 'v' },
  ocr_capture:  { mods: ['ctrl', 'shift'], key: 'o' },
  toggle_theme: { mods: ['ctrl'], key: 't' },
};

function _mergeShortcutDefaults(saved) {
  const out = {};
  for (const k in _DEFAULT_SHORTCUTS) out[k] = { ..._DEFAULT_SHORTCUTS[k] };
  for (const k in (saved || {})) out[k] = saved[k];
  return out;
}

async function loadSettings(applyUI = true) {
  try {
    const res = await apiFetch('/api/v1/settings');
    const data = await res.json();
    if (data.ok) {
      const payload = data.data || {};
      // shortcuts 单独做「默认值 + 已保存」合并，不能浅覆盖（会丢新动作的默认键）
      payload.shortcuts = _mergeShortcutDefaults(payload.shortcuts);
      Object.assign(APP_SETTINGS, payload);
    }
  } catch (e) { /* 离线兜底：沿用默认值 */ }
  if (applyUI) {
    // 工号与默认模态回填到质控页
    const u = document.getElementById('mUser');
    if (u && APP_SETTINGS.emp_id) u.value = APP_SETTINGS.emp_id;
    const m = document.getElementById('mModality');
    if (m && !m.value && APP_SETTINGS.default_modality) m.value = APP_SETTINGS.default_modality;
    // 主题
    if (APP_SETTINGS.theme && !localStorage.getItem('xy-theme')) {
      document.documentElement.setAttribute('data-theme', APP_SETTINGS.theme);
    }
    const rf = document.getElementById('ocrRefresh');
    if (rf) rf.checked = !!APP_SETTINGS.screen_refresh_on_ocr;
    updateShortcutHints();
    // 启动时同步已保存的自定义快捷键到全局后台热键（持久化后跨重启生效）
    if (window.pywebview && window.pywebview.api && window.pywebview.api.applyGlobalHotkeys
        && APP_SETTINGS.shortcuts) {
      window.pywebview.api.applyGlobalHotkeys(APP_SETTINGS.shortcuts).catch(function () {});
    }
    refreshHotkeyHint(true);   // 后台热键未授权时启动提示一次（不打断窗口内快捷键）
    // 剪贴板监听：桌面壳的 _CLIP_WATCH 是进程内变量，默认 False，重启即丢。
    // 必须在这里把持久化到 web_settings.json 的 clip_watch 推回桌面壳，
    // 否则「勾选一次永久记住」不成立——每次启动都得重新勾（原实现即如此）。
    // immediate=false：不要把开机前就躺在剪贴板里的旧报告当成新复制内容跑质控。
    if (APP_SETTINGS.clip_watch && window.pywebview && window.pywebview.api
        && window.pywebview.api.setClipWatch) {
      window.pywebview.api.setClipWatch(true, false).catch(function () {});
    }
  }
  // 无操作锁定依赖 idle_lock_min：loadSettings 是异步的，refreshUserUI 可能先跑，
  // 那一刻拿不到配置就当 0（不锁定）静默失效。设置到位后必须重新计时。
  if (typeof _armIdleTimer === 'function' && AUTH.empId) _armIdleTimer();
  return APP_SETTINGS;
}

function openSettings() {
  const s = APP_SETTINGS;
  document.getElementById('setEmpId').value       = s.emp_id || '';
  document.getElementById('setModality').value    = s.default_modality || '';
  document.getElementById('setOcrScore').value    = s.ocr_min_score ?? 0.55;
  document.getElementById('setTheme').value       = document.documentElement.getAttribute('data-theme') || s.theme || 'light';
  document.getElementById('setAutoQC').checked        = !!s.auto_qc_on_ocr;
  document.getElementById('setAutoEnqueue').checked   = !!s.auto_enqueue;
  document.getElementById('setScreenRefresh').checked = !!s.screen_refresh_on_ocr;
  document.getElementById('setAnonymize').checked     = !!s.anonymize;
  document.getElementById('setOcrDynamic').checked    = !!s.ocr_dynamic;
  document.getElementById('setOcrSilent').checked     = !!s.ocr_silent;
  const idle = document.getElementById('setIdleLockMin');
  if (idle) idle.value = (s.idle_lock_min ?? 10);
  const clipFocusEl = document.getElementById('setClipWatchFocus');
  if (clipFocusEl) clipFocusEl.checked = !!s.clip_watch_focus;
  syncClipWatchUI();           // 同步桌面壳「监听剪贴板」开关状态
  renderShortcuts();
  refreshHotkeyHint(false);    // 快捷键区：后台热键未授权时给出原因
  populateLicenseSettings();   // 填授权状态 + 机器码
  if (typeof refreshLicenseInfo === 'function') refreshLicenseInfo();
  if (typeof loadChangelog === 'function') loadChangelog();
  if (AUTH.role === 'admin') loadBackupStatus();   // 备份区仅管理员可见
  document.getElementById('settingsModal').style.display = 'flex';
}

// ==================== 数据备份与恢复（管理员） ====================
function _fmtBytes(n) {
  n = Number(n) || 0;
  if (n >= 1 << 30) return (n / (1 << 30)).toFixed(1) + ' GB';
  if (n >= 1 << 20) return (n / (1 << 20)).toFixed(1) + ' MB';
  if (n >= 1 << 10) return (n / (1 << 10)).toFixed(1) + ' KB';
  return n + ' B';
}

async function loadBackupStatus() {
  const stEl = document.getElementById('setBackupStatus');
  const listEl = document.getElementById('setBackupList');
  if (!stEl || !listEl) return;
  try {
    const res = await apiFetch('/api/v1/admin/backup/status');
    const d = await res.json();
    if (!d.ok) throw new Error(d.message || '读取失败');
    const s = d.data || {};
    const last = s.last_backup && s.last_backup.ts ? `上次备份：${s.last_backup.ts}` : '尚未备份';
    stEl.textContent = `${last} · 保留 ${(s.keep_days || []).join('/')} 天 · 共 ${_fmtBytes(s.total_size)} · 目录 ${s.dir || ''}`;
    const files = s.backup_files || [];
    listEl.innerHTML = files.length
      ? '<table class="data-table" style="font-size:12px;"><thead><tr><th>文件</th><th>大小</th><th>时间</th><th>操作</th></tr></thead><tbody>'
        + files.slice().reverse().map(f => `<tr>
            <td style="font-family:monospace;font-size:11px;">${escapeHtml(f.name)}</td>
            <td>${_fmtBytes(f.size)}</td>
            <td>${escapeHtml((f.mtime || '').replace('T', ' '))}</td>
            <td><button class="btn btn-xs btn-outline" onclick="restoreBackup('${escapeHtml(f.name)}')">恢复</button></td>
          </tr>`).join('')
        + '</tbody></table>'
      : '<span style="color:var(--text-muted);">暂无备份文件</span>';
  } catch (e) {
    stEl.textContent = '读取备份状态失败：' + e.message;
  }
}

async function runBackupNow() {
  try {
    const res = await apiFetch('/api/v1/admin/backup/run', { method: 'POST' });
    const d = await res.json();
    if (!d.ok) throw new Error(d.message || '备份失败');
    toast('备份完成', 'success');
    loadBackupStatus();
  } catch (e) { toast('备份失败：' + e.message, 'error'); }
}

async function restoreBackup(name) {
  if (!(await confirmAction('恢复备份', `确定用「${name}」覆盖当前数据？此操作会替换现有数据库/配置，建议先「立即备份」。`, true, '恢复'))) return;
  try {
    const res = await apiFetch('/api/v1/admin/backup/restore', {
      method: 'POST', body: JSON.stringify({ name })
    });
    const d = await res.json();
    if (!d.ok) throw new Error(d.message || '恢复失败');
    toast('恢复完成，建议重启软件使数据完全生效', 'success');
    loadBackupStatus();
  } catch (e) { toast('恢复失败：' + e.message, 'error'); }
}

// ==================== 数据保留期清理（管理员） ====================
// 审计日志下限与后端 _AUDIT_RETENTION_MIN_DAYS 保持一致（《网络安全法》
// 要求日志留存不少于六个月）。前端先挡一次，避免用户填 1 天点执行才发现 400。
const AUDIT_RETENTION_MIN_DAYS = 180;

function _retentionParams() {
  const sEl = document.getElementById('setRetainSamples');
  const aEl = document.getElementById('setRetainAudit');
  const sd = sEl ? parseInt(sEl.value, 10) : 0;
  const ad = aEl ? parseInt(aEl.value, 10) : 365;
  return {
    samples_days: Number.isFinite(sd) && sd > 0 ? sd : 0,
    audit_days: Number.isFinite(ad) && ad > 0 ? ad : 0,
  };
}

/** 返回错误文案；合法返回空字符串。0 表示「本次不清理审计日志」，不算越界。 */
function _retentionAuditGuard(p) {
  if (p.audit_days > 0 && p.audit_days < AUDIT_RETENTION_MIN_DAYS) {
    return `审计日志保留不得少于 ${AUDIT_RETENTION_MIN_DAYS} 天`
      + `（《网络安全法》要求日志留存不少于六个月，当前填的是 ${p.audit_days} 天）`;
  }
  return '';
}

async function previewRetention() {
  const p = _retentionParams();
  const el = document.getElementById('setRetentionPreview');
  const bad = _retentionAuditGuard(p);
  if (bad) { if (el) el.textContent = bad; toast(bad, 'warn'); return; }
  try {
    const res = await apiFetch(`/api/v1/admin/retention/preview?samples_days=${p.samples_days}&audit_days=${p.audit_days}`);
    const d = await res.json();
    if (!d.ok) throw new Error(d.message || '预览失败');
    const s = d.data || {};
    if (el) el.textContent = `将删除：样本 ${s.samples_to_delete || 0} 条，审计日志 ${s.audit_to_delete || 0} 条（尚未执行）`;
  } catch (e) { if (el) el.textContent = '预览失败：' + e.message; }
}

async function runRetentionCleanup() {
  const p = _retentionParams();
  if (!p.samples_days && !p.audit_days) { toast('至少填写一项保留天数', 'warn'); return; }
  const bad = _retentionAuditGuard(p);
  if (bad) { toast(bad, 'error'); return; }
  // 先取一次规模，确认框里给出真实数字再让管理员决定
  let preview = '';
  try {
    const r = await apiFetch(`/api/v1/admin/retention/preview?samples_days=${p.samples_days}&audit_days=${p.audit_days}`);
    const d = await r.json();
    if (d.ok && d.data) preview = `将删除样本 ${d.data.samples_to_delete || 0} 条、审计日志 ${d.data.audit_to_delete || 0} 条。`;
  } catch (e) { /* 预览失败不阻断，确认框里提示未知 */ }
  const msg = `${preview || '删除数量未知（预览失败）。'}\n\n此操作不可撤销，建议先「立即备份」。确定执行？`;
  if (!(await confirmAction('清理过期数据', msg, true, '执行清理'))) return;
  try {
    const res = await apiFetch('/api/v1/admin/retention/cleanup', {
      method: 'POST', body: JSON.stringify(p)
    });
    const d = await res.json();
    if (!d.ok) throw new Error(d.message || '清理失败');
    toast(d.message || '清理完成', 'success');
    const el = document.getElementById('setRetentionPreview');
    if (el) el.textContent = d.message || '';
  } catch (e) { toast('清理失败：' + e.message, 'error'); }
}

// 把当前 APP_SETTINGS.shortcuts 渲染到设置页各行
function renderShortcuts() {
  for (const action in SHORTCUT_ACTIONS) _renderShortcutRow(action);
}

// 后台热键是否真的生效：桌面壳里问主进程（pynput 是否安装 + macOS 是否已获
// 辅助功能/输入监控授权）。未授权时 pynput 会「注册成功却收不到任何按键」，
// 不提示的话用户只会觉得「自定义快捷键没用」。浏览器里没有该桥，不显示提示。
let _hotkeyWarned = false;
async function refreshHotkeyHint(notify) {
  const el = document.getElementById('setHotkeyHint');
  const bridge = window.pywebview && window.pywebview.api;
  if (!bridge || !bridge.globalHotkeyStatus) {
    if (el) el.style.display = 'none';
    return;
  }
  try {
    const st = await bridge.globalHotkeyStatus();
    const ok = !!(st && st.available && st.trusted);
    if (el) {
      if (ok || !st.reason) { el.style.display = 'none'; el.textContent = ''; }
      else { el.textContent = st.reason; el.style.display = 'block'; }
    }
    if (!ok && notify && !_hotkeyWarned) {
      _hotkeyWarned = true;
      toast(st.short || st.reason || '后台快捷键当前不可用', 'warn');
    }
  } catch (e) {
    if (el) el.style.display = 'none';
  }
}
window.addEventListener('pywebviewready', function () { refreshHotkeyHint(true); });

function resetShortcuts() {
  APP_SETTINGS.shortcuts = _mergeShortcutDefaults({});
  renderShortcuts();
  toast('快捷键已恢复默认（保存后生效）', 'info');
}

// 侧边栏速查卡 + 运行按钮 跟随当前配置刷新
function updateShortcutHints() {
  const sc = APP_SETTINGS.shortcuts || {};
  document.querySelectorAll('.tips-key[data-action]').forEach(el => {
    el.textContent = fmtShortcut(sc[el.dataset.action]);
  });
  // 只更新文字 span；按钮本身还有图标，不能整块覆盖
  const runLabel = document.getElementById('btnRunQcLabel');
  if (runLabel) runLabel.textContent = '运行质控 ' + fmtShortcut(sc.run_qc);
}
function closeSettings() { document.getElementById('settingsModal').style.display = 'none'; }

async function saveSettings() {
  const payload = {
    emp_id:                document.getElementById('setEmpId').value.trim() || 'demo01',
    default_modality:      document.getElementById('setModality').value,
    ocr_min_score:         parseFloat(document.getElementById('setOcrScore').value) || 0.55,
    theme:                 document.getElementById('setTheme').value,
    auto_qc_on_ocr:        document.getElementById('setAutoQC').checked,
    auto_enqueue:          document.getElementById('setAutoEnqueue').checked,
    clip_watch_focus:      document.getElementById('setClipWatchFocus').checked,
    screen_refresh_on_ocr: document.getElementById('setScreenRefresh').checked,
    anonymize:             document.getElementById('setAnonymize').checked,
    ocr_dynamic:           document.getElementById('setOcrDynamic').checked,
    ocr_silent:            document.getElementById('setOcrSilent').checked,
    idle_lock_min:        (function () {
      // 0 = 不锁定；非数字/负数一律回落到默认 10 分钟，避免误存成默认关闭
      const v = parseInt(document.getElementById('setIdleLockMin').value, 10);
      return Number.isFinite(v) && v >= 0 ? Math.min(v, 120) : 10;
    })(),
    shortcuts:            APP_SETTINGS.shortcuts || {},
  };
  try {
    const res = await apiFetch('/api/v1/settings', {
      method: 'PUT', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload)
    });
    const data = await res.json();
    if (!data.ok) throw new Error(data.message || '保存失败');
    Object.assign(APP_SETTINGS, data.data || payload);
    // 立即生效：主题 / 工号 / 抓屏开关
    document.documentElement.setAttribute('data-theme', payload.theme);
    localStorage.setItem('xy-theme', payload.theme);
    // 复用 core.js 的唯一实现，避免两处各写一套
    if (typeof _renderThemeIcon === 'function') _renderThemeIcon(payload.theme);
    const u = document.getElementById('mUser'); if (u) u.value = payload.emp_id;
    const rf = document.getElementById('ocrRefresh'); if (rf) rf.checked = payload.screen_refresh_on_ocr;
    updateShortcutHints();
    // 无操作锁定时间即时生效：refreshUserUI 会按新的 idle_lock_min 重新计时
    if (typeof refreshUserUI === 'function') refreshUserUI();
    // 同步自定义快捷键到桌面壳全局后台热键（PACS 聚焦时也能用新组合）
    if (window.pywebview && window.pywebview.api && window.pywebview.api.applyGlobalHotkeys) {
      window.pywebview.api.applyGlobalHotkeys(payload.shortcuts || {}).catch(function () {});
    }
    refreshHotkeyHint(false);
    closeSettings();
    toast('设置已保存并生效', 'success');
  } catch (e) { toast('保存设置失败: ' + e.message, 'error'); }
}

// ==================== 全局快捷键（可配置，默认 Windows Ctrl+ 风） ====================
const SHORTCUT_ACTIONS = {
  run_qc:       { label: '运行质控',     run: () => runQC() },
  save_sample:  { label: '存入样本库',   run: () => saveToLibrary() },
  paste_split:  { label: '粘贴全文并分栏', run: () => pasteAndSplit() },
  ocr_capture:  { label: '识别并质控',   run: () => {
    if (document.getElementById('ocrModal').style.display === 'flex') ocrPipeline();
    else ocrOneClick();
  } },
  toggle_theme: { label: '明暗主题切换', run: () => toggleTheme() },
};


let _capturingShortcut = null;   // 设置页“按下新快捷键”捕获中

// 修饰键本身（Control/Shift/Alt/Meta）的 keydown 不是组合键的「主键」。
// 此前没有过滤：点「重绑」后按下 Ctrl+Shift+R，按下 Ctrl 的瞬间就被捕获成
// {mods:['ctrl'], key:'Control'}（显示 Ctrl+Control），新组合键永远等不到，
// 用户看到的就是「重绑完全没用 / 快捷键自定义没了」（2027-01-01 修复）。
const _MODIFIER_KEYS = { Control: 1, Shift: 1, Alt: 1, Meta: 1, AltGraph: 1, OS: 1 };

document.addEventListener('keydown', function(e) {
  // 设置页正在捕获：记录组合键并写回该动作，不触发业务动作
  if (_capturingShortcut) {
    if (_MODIFIER_KEYS[e.key]) { e.preventDefault(); return; }   // 等主键按下
    e.preventDefault();
    if (e.key === 'Escape') { _cancelCapture(); return; }
    const sc = comboFromEvent(e);
    APP_SETTINGS.shortcuts = APP_SETTINGS.shortcuts || {};
    APP_SETTINGS.shortcuts[_capturingShortcut] = sc;
    _renderShortcutRow(_capturingShortcut);
    _endCapture();
    return;
  }
  const evt = comboFromEvent(e);
  const sc = APP_SETTINGS.shortcuts || {};
  // 焦点过滤：在输入框/文本域内，仅当动作归属当前页面才触发，
  // 防止设置页、规则维护页输入时误触「运行质控/入库/粘贴分栏」。
  const t = e.target;
  const inField = !!(t && (t.tagName === 'INPUT' || t.tagName === 'TEXTAREA' || t.isContentEditable));
  const qcActive = !!(document.getElementById('page-qc') && document.getElementById('page-qc').classList.contains('active'));
  const QC_ONLY_ACTIONS = { run_qc: 1, save_sample: 1, paste_split: 1 };
  for (const action in SHORTCUT_ACTIONS) {
    if (!comboEquals(sc[action], evt)) continue;
    // 焦点在输入框、且动作是质控页专属、且当前不在质控页 → 不吞事件、不触发
    if (inField && QC_ONLY_ACTIONS[action] && !qcActive) continue;
    e.preventDefault();
    SHORTCUT_ACTIONS[action].run();
    return;
  }
  // Esc 为固定行为：关掉最上层可关闭的模态（确认框 / OCR / 设置 / 规则 /
  // 导出 / 样本 / 更新…），一个模态都没有时才在工作区清空录入。
  // 走各自的 .modal-close，清理逻辑不重复实现；lockModal 无关闭按钮，不受影响。
  if (e.key === 'Escape') {
    const ov = topModalOverlay(true);
    if (ov) {
      e.preventDefault();
      const btn = ov.querySelector('.modal-close');
      if (btn) btn.click();
      return;
    }
    if (document.getElementById('page-qc').classList.contains('active')) clearInput();
  }
});

function _startCapture(action, btn) {
  _capturingShortcut = action;
  document.querySelectorAll('.sc-rebind').forEach(b => b.classList.remove('capturing'));
  btn.classList.add('capturing');
  btn.textContent = '按下新快捷键…';
}
function _endCapture() {
  _capturingShortcut = null;
  document.querySelectorAll('.sc-rebind').forEach(b => {
    b.classList.remove('capturing');
    const a = b.dataset.action;
    b.textContent = '重绑';
  });
}
function _cancelCapture() {
  const btn = document.querySelector('.sc-rebind.capturing');
  _endCapture();
}
function _renderShortcutRow(action) {
  const cell = document.querySelector('.sc-key[data-action="' + action + '"]');
  if (cell) cell.textContent = fmtShortcut((APP_SETTINGS.shortcuts || {})[action]);
}

// 快捷键设置页（独立页面，2027-01-02）：只提交 shortcuts 一个键，
// 不碰系统设置里其它表单字段（那个模态没打开时字段是空的，整包提交会写坏配置）。
async function saveShortcutsPage() {
  try {
    const res = await apiFetch('/api/v1/settings', {
      method: 'PUT', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ shortcuts: APP_SETTINGS.shortcuts || {} })
    });
    const data = await res.json();
    if (!data.ok) throw new Error(data.message || '保存失败');
    const saved = (data.data || {}).shortcuts;
    APP_SETTINGS.shortcuts = _mergeShortcutDefaults(saved || APP_SETTINGS.shortcuts);
    renderShortcuts();
    updateShortcutHints();
    // 同步到桌面壳全局后台热键（窗口不在前台时也能用新组合）
    if (window.pywebview && window.pywebview.api && window.pywebview.api.applyGlobalHotkeys) {
      window.pywebview.api.applyGlobalHotkeys(APP_SETTINGS.shortcuts).catch(function () {});
    }
    refreshHotkeyHint(false);
    toast('快捷键已保存并生效', 'success');
  } catch (e) { toast('保存快捷键失败: ' + e.message, 'error'); }
}

Object.assign(window, { openSettings, closeSettings, saveSettings, saveShortcutsPage, resetShortcuts, _startCapture, loadSettings, renderShortcuts, updateShortcutHints, loadBackupStatus, runBackupNow, restoreBackup, previewRetention, runRetentionCleanup });

// ====== module: ris.js ======

// ==================== 数据接入 ====================
// 数据接入页加载：显示推送配置信息（轮询已移除，改用 PACS 推送模式）
async function loadRisPage() {
  // 推送端点在服务端直接可用，无需前端额外加载
  const pushStatus = document.getElementById('pushStatus');
  if (pushStatus) {
    pushStatus.className = 'conn-status connected';
    pushStatus.innerHTML = '<span class="led"></span> 就绪';
  }
}

async function testRisConnection() {
  const statusEl = document.getElementById('connStatus');
  statusEl.className = 'conn-status disconnected';
  statusEl.innerHTML = '<span class="led"></span> 测试中...';

  try {
    const res = await apiFetch('/api/v1/ris/test-connection', {
      method: 'POST',
      headers: {'Content-Type':'application/json'},
      body: JSON.stringify({
        db_type:   document.getElementById('risDbType').value,
        host:      document.getElementById('risHost').value,
        port:      parseInt(document.getElementById('risPort').value)||0,
        database:  document.getElementById('risDbName').value,
        user:      document.getElementById('risUser').value,
        password:  document.getElementById('risPassword').value,
        query_sql: document.getElementById('risSql').value,
      })
    });
    const data = await res.json();
    if (data.ok && data.data && data.data.ok) {
      statusEl.className = 'conn-status connected';
      statusEl.innerHTML = '<span class="led"></span> 已连接';
      toast('连接测试成功！', 'success');
    } else {
      statusEl.className = 'conn-status error';
      statusEl.innerHTML = '<span class="led"></span> 连接失败';
      toast('连接失败: ' + (data.data?.message||data.message), 'error');
    }
  } catch(e) {
    statusEl.className = 'conn-status error';
    statusEl.innerHTML = '<span class="led"></span> 请求异常';
    toast('连接测试异常: ' + e.message, 'error');
  }
}

let risController = null;
let risItems = [];
async function fetchRisReports() {
  const prog = document.getElementById('risProgress');
  const cancelBtn = document.getElementById('risCancelBtn');
  if (risController) risController.abort();   // 取消上次未完成的请求
  risController = new AbortController();
  if (prog) prog.classList.add('show');
  if (cancelBtn) cancelBtn.style.display = 'inline-flex';
  try {
    const res = await apiFetch('/api/v1/ris/fetch-reports', {
      method: 'POST',
      headers: {'Content-Type':'application/json'},
      body: JSON.stringify({
        db_type:   document.getElementById('risDbType').value,
        host:      document.getElementById('risHost').value,
        port:      parseInt(document.getElementById('risPort').value)||0,
        database:  document.getElementById('risDbName').value,
        user:      document.getElementById('risUser').value,
        password:  document.getElementById('risPassword').value,
        query_sql: document.getElementById('risSql').value,
        limit: 50,
      }),
      signal: risController.signal,
    });
    const data = await res.json();
    const items = (data.data||{}).items||[];
    risItems = items;
    document.getElementById('risResultCount').textContent = items.length + ' 条';

    const tbody = document.getElementById('risBody');
    if (!items.length) {
      tbody.innerHTML = '<tr><td colspan="7" style="text-align:center;color:var(--text-muted);padding:32px;">无数据，请检查 SQL 或连接配置</td></tr>';
      return;
    }

    tbody.innerHTML = items.map((r, i) => `
      <tr>
        <td style="text-align:center;"><input type="checkbox" class="ris-check" value="${i}"></td>
        <td>${escapeHtml(r.patient||'--')}</td>
        <td style="font-size:12px;">${escapeHtml(r.gender||'--')}/${escapeHtml(r.age||'--')}</td>
        <td><span class="tag info">${escapeHtml(r.modality||'--')}</span></td>
        <td>${escapeHtml(r.applied_site||'--')}</td>
        <td style="font-size:12px;">${_renderRisDoctor(r)}</td>
        <td style="max-width:200px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;font-size:12px;" title="${escapeHtml(r.report_text||'')}">${escapeHtml((r.report_text||'').slice(0,80))}</td>
      </tr>
    `).join('');

    toast(`成功拉取 ${items.length} 条报告`, 'success');
  } catch(e) {
    if (e.name === 'AbortError') toast('已取消拉取', 'info');
    else toast('拉取失败: '+e.message, 'error');
  } finally {
    if (prog) prog.classList.remove('show');
    if (cancelBtn) cancelBtn.style.display = 'none';
    risController = null;
  }
}

function cancelRis() {
  if (risController) risController.abort();
}

/** 收集 RIS 表格中勾选的行 */
function getCheckedRisItems() {
  const checked = [...document.querySelectorAll('#risBody .ris-check:checked')]
    .map(cb => risItems[parseInt(cb.value, 10)])
    .filter(Boolean);
  return checked;
}

/** 选中的报告送入左侧工作区并立即跑质控 + 入队 */
async function sendToQC() {
  const sel = getCheckedRisItems();
  if (!sel.length) { toast('请先在表格左侧勾选要质控的报告', 'error'); return; }
  const r = sel[0];
  const parts = splitReportSections(r.report_text || '');
  setVal('mPatient', r.patient);
  setVal('mGender', r.gender);
  setVal('mAge', r.age);
  setVal('mModality', r.modality);
  setVal('mSite', r.applied_site);
  document.getElementById('findingsText').value = parts.findings;
  document.getElementById('impressionText').value = parts.impression;
  document.getElementById('findingsCount').textContent = parts.findings.length + ' 字';
  document.getElementById('impressionCount').textContent = parts.impression.length + ' 字';
  window.ACTIVE_QUEUE_ID = null;
  gotoPage('qc');
  await runQC();
  if (APP_SETTINGS.auto_enqueue) await enqueueCurrent('RIS', true);
  toast(`已将选中报告载入工作区${sel.length > 1 ? `（另有 ${sel.length - 1} 份未处理，可点批量质控）` : ''}`, 'success');
}

/** 报告医师列：显示原始值 + 归属解析结果（未匹配要显式提示，不能静默归属） */
function _renderRisDoctor(r) {
  const raw = r.report_doctor || r.reviewer || '';
  if (!raw) return '<span style="color:var(--text-muted);">—</span>';
  if (r.resolved_emp) {
    return `<span title="已匹配工号 ${escapeHtml(r.resolved_emp)}">${escapeHtml(raw)} <span class="tag success">已归属</span></span>`;
  }
  return `<span title="RIS 里的报告医师在本系统账号中找不到（按工号/姓名均未唯一匹配），该报告入库将记为 RIS 自动抓取" style="color:var(--text-muted);">${escapeHtml(raw)} <span class="tag warning">未匹配工号</span></span>`;
}

/** 全部拉取结果 → 引擎 → 样本库（批量质控入库） */
async function batchQC() {
  if (!risItems.length) { toast('没有可质控的报告，请先拉取', 'error'); return; }
  if (!(await confirmAction('批量质控入库', `将把 ${risItems.length} 份报告逐份质控并入库，继续？`, false, '开始'))) return;
  let okCount = 0, failCount = 0;
  for (const r of risItems) {
    if (!r.report_text) { failCount++; continue; }
    try {
      const res = await apiFetch('/api/v1/samples', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          report: r.report_text,
          meta: { patient: r.patient, gender: r.gender, age: r.age, modality: r.modality, applied_site: r.applied_site },
          anonymize: !!APP_SETTINGS.anonymize,
          // 责任归属（2026-12）：把 RIS 的报告医师标识交给服务端解析（客户端不直接
          // 指定归属到他人名下）；解析不出时样本仍记当前操作者
          report_doctor: r.report_doctor || r.reviewer || '',
          user_id: APP_SETTINGS.emp_id,
        })
      });
      const d = await res.json();
      if (d.ok) okCount++; else failCount++;
    } catch (e) { failCount++; }
  }
  toast(`批量质控完成：入库 ${okCount} 份${failCount ? '，失败 ' + failCount + ' 份' : ''}`, failCount ? 'warning' : 'success');
}

/** 全部加入待质控队列 */
async function risEnqueueAll() {
  if (!risItems.length) { toast('没有可加入队列的报告，请先拉取', 'error'); return; }
  let n = 0;
  for (const r of risItems) {
    if (!r.report_text) continue;
    const id = await enqueueText(r.report_text, {
      patient: r.patient, gender: r.gender, age: r.age,
      modality: r.modality, applied_site: r.applied_site,
    }, 'RIS', true);
    if (id) n++;
  }
  toast(`已将 ${n} 份报告加入待质控队列`, n ? 'success' : 'info');
}


Object.assign(window, { testRisConnection, fetchRisReports, cancelRis, risEnqueueAll, sendToQC, batchQC, loadRisPage });

// ====== module: feedback.js ======

// ===================== 反馈审核（R19 闭环） =====================
function escHtml(s) {
  return String(s == null ? '' : s).replace(/[&<>"']/g,
    ch => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[ch]));
}

async function loadFeedback() {
  const body = document.getElementById('feedbackBody');
  const applyBtn = document.getElementById('fbApplyBtn');
  body.innerHTML = '<tr><td colspan="7" style="text-align:center;color:var(--text-muted);padding:32px;">加载中...</td></tr>';
  try {
    const st = await (await apiFetch('/api/v1/feedback/stats')).json();
    const stats = (st && st.data) || {};
    document.getElementById('fbStats').textContent =
      `待审 ${stats.pending || 0} · 已审 ${stats.reviewed || 0}（真错字 ${stats.true_typo || 0} / 误报 ${stats.false_positive || 0} / 跳过 ${stats.skipped || 0}）`;
    refreshFeedbackBadge();
    // 应用按钮：有 delta 才显示（先查 stats，apply dry 不做——直接查接口可用性简化）
    applyBtn.style.display = 'none';

    const res = await (await apiFetch('/api/v1/feedback/pending?limit=0')).json();
    const items = (res && res.data) || [];
    if (!items.length) {
      body.innerHTML = '<tr><td colspan="7" style="text-align:center;color:var(--text-muted);padding:32px;">暂无待审核反馈</td></tr>';
      return;
    }
    body.innerHTML = items.map(it => {
      const ctx = escHtml((it.report_snippet || '').slice(0, 60));
      const explainItems = Array.isArray(it.explain) ? it.explain.map(x => String(x || '')).filter(Boolean) : [];
      const explainText = explainItems.join('\n');
      const explainCell = explainItems.length
        ? `<div class="fb-explain" title="${escHtml(explainText)}">
            <div class="fb-explain-preview">${escHtml(explainItems[0])}</div>
            ${explainItems.length > 1 ? `<details class="fb-explain-more">
              <summary>+${explainItems.length - 1} 条依据</summary>
              <div class="fb-explain-detail">${escHtml(explainItems.slice(1).join('\n'))}</div>
            </details>` : ''}
          </div>`
        : '<span style="color:var(--text-muted)">—</span>';
      return `<tr>
        <td style="white-space:nowrap">${escHtml(it.rule_id)}</td>
        <td><b>「${escHtml(it.seg)}」</b></td>
        <td>${it.suggestion ? escHtml(it.suggestion) : '<span style="color:var(--text-muted)">—</span>'}</td>
        <td style="font-size:12px;color:var(--text-secondary);max-width:260px;">${explainCell}</td>
        <td style="font-size:12px;color:var(--text-muted);max-width:260px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap" title="${ctx}">${ctx}</td>
        <td style="white-space:nowrap;font-size:12px;color:var(--text-muted)">${escHtml((it.timestamp || '').slice(5, 16))}</td>
        <td style="white-space:nowrap">
          <button class="btn btn-sm btn-primary" onclick="reviewFeedback('${escHtml(it.id)}','y')">${ico('check','ico-sm')} 真错字</button>
          <button class="btn btn-sm btn-outline" onclick="reviewFeedback('${escHtml(it.id)}','n')">${ico('close','ico-sm')} 误报</button>
          <button class="btn btn-sm btn-outline" onclick="reviewFeedback('${escHtml(it.id)}','s')">? 跳过</button>
        </td>
      </tr>`;
    }).join('');
  } catch (e) {
    body.innerHTML = `<tr><td colspan="7" style="text-align:center;color:#c0392b;padding:24px;">加载失败：${escHtml(e.message)}</td></tr>`;
  }
}

async function reviewFeedback(itemId, verdict) {
  if (!itemId) return;
  try {
    const res = await (await apiFetch('/api/v1/feedback/review', {
      method: 'POST',
      body: JSON.stringify({ item_id: itemId, verdict, note: '网页审核' }),
    })).json();
    if (!res || !res.ok) {
      alert((res && res.message) || '审核失败');
      return;
    }
    loadFeedback();  // 刷新列表
  } catch (e) {
    alert('审核请求失败：' + e.message);
  }
}

async function applyFeedbackDelta() {
  if (!(await confirmAction('应用误报词', '把已确认的误报词写入 user_whitelist.json（即时生效）？', false, '应用'))) return;
  try {
    const res = await (await apiFetch('/api/v1/feedback/apply?dry_run=false', { method: 'POST' })).json();
    if (!res || !res.ok) { alert((res && res.message) || '应用失败'); return; }
    const d = (res && res.data) || {};
    alert(`已应用：补入 ${(d.added || []).length} 条、移除 ${(d.removed || []).length} 条`);
    loadFeedback();
  } catch (e) {
    alert('应用失败：' + e.message);
  }
}

async function refreshFeedbackBadge() {
  try {
    const res = await (await apiFetch('/api/v1/feedback/stats')).json();
    const n = (res && res.data && res.data.pending) || 0;
    const badge = document.getElementById('navFeedbackBadge');
    if (badge) { badge.textContent = n; badge.style.display = n > 0 ? '' : 'none'; }
  } catch (e) { /* 静默 */ }
}

Object.assign(window, { loadFeedback, applyFeedbackDelta, reviewFeedback });

// ====== module: auth.js ======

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

// ====== module: motion.js ======

/**
 * 星衍AI放射质控 · 交互微动效
 *
 * 点击抖动（jitter）：
 *   参考稿的签名动作——按下可交互控件时，控件轻微横向抖一下，给出「实体按键被按下」的触感。
 *   用 document 上的单一委托监听实现，覆盖所有按钮/导航格/胶囊按钮/标签/卡片操作，
 *   无需在每个 onclick 里各写一遍（「单一实现」原则）。
 *
 * 设计约束：
 *   - 只加 class，不写内联 transform，避免与组件自身的 transform（如胶囊 hover）打架。
 *   - 尊重 prefers-reduced-motion：用户开了「减少动态效果」时不抖。
 *   - 同一个元素快速连点不叠加动画：先移除再强制回流再加，保证每次都重新播放。
 *   - 不吞掉原事件：只观察，不 preventDefault / stopPropagation。
 */

// 命中即抖动的可交互选择器（按钮、导航格、胶囊按钮、标签页、严重度筛选、卡片操作）
const JITTER_SELECTOR = [
  'button',
  '.nav-cell',
  '.cap-btn',
  '.qctab',
  '.sev-filter',
  '.card-header-action',
  '.btn',
  '.topbar-btn',
].join(',');

const JITTER_CLASS = 'is-jittering';

function _prefersReducedMotion() {
  try {
    return window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  } catch (e) {
    return false; // silent-except-ok: matchMedia 缺失时按「允许动画」处理，无害
  }
}

/**
 * 给某个元素播放一次抖动。元素上带 data-no-jitter 时跳过
 * （例如禁用态、纯文本标签、会带动画的自绘控件）。
 */
function jitterEl(el) {
  if (!el || el.dataset && el.dataset.noJitter !== undefined) return;
  if (el.disabled || el.getAttribute('aria-disabled') === 'true') return;
  if (_prefersReducedMotion()) return;
  el.classList.remove(JITTER_CLASS);
  // 强制回流，确保动画重放（同一元素连点也每次都能抖）
  void el.offsetWidth;
  el.classList.add(JITTER_CLASS);
}

// 全局委托：捕获阶段监听，保证即使子元素 stopPropagation 也能抖到最近的控件
document.addEventListener(
  'pointerdown',
  (e) => {
    const target = e.target instanceof Element ? e.target.closest(JITTER_SELECTOR) : null;
    if (target) jitterEl(target);
  },
  true
);

// 动画结束移除 class，避免残留（防止某些渲染器把 animation 属性一直挂住）
document.addEventListener(
  'animationend',
  (e) => {
    if (e.animationName === 'uiJitter' && e.target instanceof Element) {
      e.target.classList.remove(JITTER_CLASS);
    }
  },
  true
);

Object.assign(window, { jitterEl });