// @ts-check
const { test, expect } = require('@playwright/test');
const { bootstrapAuth, dismissOnboarding } = require('./auth-helper.cjs');

test.describe('报告质控 E2E', () => {
  test('登录后输入含错别字报告，点运行质控应产出发现', async ({ page }) => {
    // 登录走 page.request：httpOnly Cookie 真实落进浏览器 context（生产路径）
    await bootstrapAuth(page);

    await page.goto('/');
    await page.waitForTimeout(800);
    await dismissOnboarding(page);

    // 启动闸门不应还在（Cookie 已生效，bootstrapGate 会走「已有登录态」分支）
    await expect(page.locator('#gate')).toBeHidden({ timeout: 10000 });

    // 进入质控页
    await page.locator('.nav-cell[data-page="qc"]').first().click();
    await page.waitForTimeout(400);

    await page.locator('#findingsText').fill('右肺上叶见一姐姐状高密度影，大小约 3cm。');
    await page.locator('#impressionText').fill('右肺结节，建议复查。');

    await page.locator('#btnRunQc').waitFor({ state: 'visible', timeout: 5000 });
    await page.locator('#btnRunQc').click();

    // 结果列表应出现（R8 错别字「姐姐」→ 结节 等）
    await expect(page.locator('#findingList li').first()).toBeVisible({ timeout: 15000 });
  });
});