// @ts-check
const { defineConfig } = require('@playwright/test');

// Python 解释器：QC_PY 优先（CI 显式传当前解释器），否则用 PATH 里的 python3。
// 不要硬编码某台机器的 venv 路径——CI 上不存在会让 E2E 永远起不来。
const PY = process.env.QC_PY || 'python3';
// E2E 独立数据目录（避免污染本地样本库/账号）；每次启动前清理确保"首个账号"免鉴权。
// 用 os.tmpdir() 而非写死 /tmp：Windows runner 上没有 /tmp。
const path = require('path');
const os = require('os');
const fs = require('fs');
const E2E_APPDATA = path.join(os.tmpdir(), 'qc_e2e_appdata');

module.exports = defineConfig({
  testDir: './tests/e2e',
  timeout: 60000,
  fullyParallel: false,
  retries: 0,
  workers: 1,
  reporter: [['list'], ['html', { outputFolder: 'playwright-report', open: 'never' }]],
  use: {
    baseURL: 'http://127.0.0.1:8500',
    trace: 'retain-on-failure',
  },
  projects: [{ name: 'chromium', use: { browserName: 'chromium' } }],
  webServer: {
    // 启动器负责清理数据目录 + 拉起 uvicorn（见 tests/e2e/start-server.cjs，
    // 跨平台，不依赖 shell 的 rm）
    command: `node tests/e2e/start-server.cjs`,
    url: 'http://127.0.0.1:8500/api/v1/health',
    reuseExistingServer: false,
    timeout: 120000,
  },
});
