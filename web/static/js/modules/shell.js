import { toast, confirmAction, escapeHtml, APP_SETTINGS, AUTH, PAGE_TITLES, DEFAULT_PASSWORD } from "./core.js";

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

export { SEV_META, switchPage, gotoPage, loadUsers, openAddUser, closeAddUser, submitAddUser, loadAudit };

Object.assign(window, { switchPage, closeSidebar, toggleSidebar, loadUsers, changeUserRole, changeUserDept, toggleUserDisabled, resetUserPwd, addDepartment, openAddUser, closeAddUser, submitAddUser, loadAudit, gotoPage });
