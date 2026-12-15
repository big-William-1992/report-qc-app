// E2E 服务器启动器：清空独立数据目录后拉起 uvicorn。
// 用具 Node 脚本而不是 shell 的 `rm -rf && ...`：Windows runner 的 cmd.exe 没有 rm，
// 原先那条命令在 CI 上直接失败（E2E 因此从未跑起来）。
const { spawn } = require('child_process');
const fs = require('fs');
const os = require('os');
const path = require('path');

const appdata = path.join(os.tmpdir(), 'qc_e2e_appdata');
fs.rmSync(appdata, { recursive: true, force: true });
fs.mkdirSync(appdata, { recursive: true });

const py = process.env.QC_PY || 'python3';
const child = spawn(py, ['-m', 'uvicorn', 'server.main:app',
  '--host', '127.0.0.1', '--port', '8500'], {
  stdio: 'inherit',
  env: {
    ...process.env,
    QC_APPDATA: appdata,
    QC_DB_OVERRIDE: path.join(appdata, 'e2e.db'),
  },
});

// Playwright 关闭 webServer 时发 SIGTERM；Windows 上无信号语义，显式转发 kill
const stop = () => { try { child.kill(); } catch (e) { /* 已退出 */ } process.exit(0); };
process.on('SIGTERM', stop);
process.on('SIGINT', stop);
process.on('exit', stop);
child.on('exit', (code) => process.exit(code == null ? 1 : code));