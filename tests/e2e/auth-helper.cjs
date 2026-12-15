// @ts-check
// E2E 共用：授权前置 + 登录。
//
// 2026-10 起会话令牌改成 httpOnly Cookie（JS 读不到），旧写法注入
// localStorage.xy-token 已经无效——只能靠 X-Emp-Id 的本机兜底「碰巧」通过，
// 而那会把鉴权路径测歪。这里改用 page.request 登录：Playwright 的 APIRequestContext
// 与浏览器 context 共享 Cookie 罐，Set-Cookie 会真实落进浏览器，测的就是生产路径。
const BASE = 'http://127.0.0.1:8500';
const TEST_EMP = 'e2e_fixed';
const TEST_PWD = 'e2e-pass-123';

/**
 * 接受免责 → 建号（已存在则忽略）→ 登录。Cookie 写进 page 的 context。
 * @param {import('@playwright/test').Page} page
 */
async function bootstrapAuth(page) {
  await page.request.post(`${BASE}/api/v1/license/disclaimer`, { data: {} });
  const create = await page.request.post(`${BASE}/api/v1/accounts`, {
    data: { emp_id: TEST_EMP, password: TEST_PWD, name: 'E2E 测试' },
  });
  // 首个账号免鉴权；已存在时返回 401/403，忽略即可
  if (!create.ok()) { /* 账号已存在 */ }

  const login = await page.request.post(`${BASE}/api/v1/accounts/login`, {
    data: { emp_id: TEST_EMP, password: TEST_PWD },
  });
  const body = await login.json();
  if (!body.ok) throw new Error('E2E 登录失败：' + (body.message || JSON.stringify(body)));
  return { empId: TEST_EMP };
}

/** 关掉首次引导浮层（它在 localStorage 标记后不再出现）。 */
async function dismissOnboarding(page) {
  await page.evaluate(() => localStorage.setItem('xy-onboarding-done', '1'));
  await page.locator('#onboardingOverlay')
    .evaluate(el => { el.style.display = 'none'; }).catch(() => {});
}

module.exports = { BASE, TEST_EMP, TEST_PWD, bootstrapAuth, dismissOnboarding };