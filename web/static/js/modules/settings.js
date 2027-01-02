import { toast, apiFetch, escapeHtml, confirmAction, topModalOverlay, APP_SETTINGS, AUTH, fmtShortcut, comboFromEvent, comboEquals } from "./core.js";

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
