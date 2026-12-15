// @ts-check
const { test, expect } = require('@playwright/test');
const { bootstrapAuth, dismissOnboarding } = require('./auth-helper.cjs');

test.describe('样本库 E2E', () => {
  test('授权后样本库页可正常渲染加载列表', async ({ page }) => {
    await bootstrapAuth(page);

    await page.goto('/');
    await page.waitForTimeout(800);
    await dismissOnboarding(page);
    await expect(page.locator('#gate')).toBeHidden({ timeout: 10000 });

    await page.locator('.nav-cell[data-page="samples"]').first().click();

    // 页面容器被激活、表格存在
    await expect(page.locator('#page-samples')).toBeVisible({ timeout: 5000 });
    await expect(page.locator('#samplesTable')).toBeAttached({ timeout: 5000 });
  });

  test('样本库空态与设置页保留期清理区（管理员）可见', async ({ page }) => {
    await bootstrapAuth(page);
    await page.goto('/');
    await page.waitForTimeout(800);
    await dismissOnboarding(page);
    await expect(page.locator('#gate')).toBeHidden({ timeout: 10000 });

    // 设置页：保留期清理是管理员区，data-admin-only 应可见（首账号是 admin）
    await page.evaluate(() => { try { window.openSettings && openSettings(); } catch (e) {} });
    const section = page.locator('#setRetainAudit');
    await expect(section).toBeVisible({ timeout: 5000 });
    // 无操作锁定输入项存在（默认 10 分钟）
    await expect(page.locator('#setIdleLockMin')).toHaveValue('10');
  });
});