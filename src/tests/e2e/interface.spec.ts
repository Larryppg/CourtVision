import { expect, test, type Page } from '@playwright/test';
import { existsSync } from 'node:fs';

const button = (page: Page, name: string) => page.getByRole('button', { name, exact: true });
async function expectNoOverflow(page: Page) {
  expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBeLessThanOrEqual(0);
}

test('首页适配窄屏，切换入口保留草稿，手机可切换视图并重开比赛', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.emulateMedia({ colorScheme: 'light', reducedMotion: 'reduce' });
  await page.goto('/');
  await expect(button(page, '创建比赛')).toBeInViewport({ ratio: 1 });
  await expect(page.locator('.home')).toHaveCSS('color-scheme', 'light');
  await page.getByLabel('比赛名称').fill('双打复盘界面测试');
  await button(page, '加入').click();
  await page.getByLabel('房间 ID').fill('未提交的房间');
  await expect(page.getByLabel('比赛名称')).toBeHidden();
  await button(page, '新建').click();
  await expect(page.getByLabel('比赛名称')).toHaveValue('双打复盘界面测试');
  for (let i = 1; i <= 4; i++) await page.getByLabel('球员 ' + i).fill('球员 ' + i);
  await button(page, '创建比赛').click();
  await expect(page.getByRole('heading', { name: '比赛录像' })).toBeVisible();
  await button(page, '球场').click();
  await expect(page.getByRole('heading', { name: '球场俯视图' })).toBeVisible();
  await expect(page.getByRole('heading', { name: '比赛录像' })).toBeHidden();
  await button(page, '录像').click();
  await button(page, '导入录像').click();
  await expect(page.getByLabel('录像文件')).toBeVisible();
  await expectNoOverflow(page);
  await page.keyboard.press('Escape');
  await expect(page.getByLabel('录像文件')).toBeHidden();
  await button(page, '房间列表').click();
  await page.setViewportSize({ width: 320, height: 640 });
  await expectNoOverflow(page);
  await page.getByRole('button', { name: /双打复盘界面测试/ }).click();
  await expect(page.getByRole('heading', { name: '双打复盘界面测试' })).toBeVisible();
  await expectNoOverflow(page);
});

test('首页跟随系统外观，帮助支持键盘退出和焦点恢复', async ({ page }) => {
  await page.emulateMedia({ colorScheme: 'dark' });
  await page.goto('/');
  await expect(page.locator('.home')).toHaveCSS('color-scheme', 'dark');
  await page.keyboard.press('Tab');
  const help = button(page, '使用帮助');
  await expect(help).toBeFocused();
  await page.keyboard.press('Enter');
  await expect(page.getByRole('dialog', { name: '开始复盘' })).toBeVisible();
  await page.keyboard.press('Escape');
  await expect(help).toBeFocused();
  await page.emulateMedia({ colorScheme: 'light' });
  await expect(page.locator('.home')).toHaveCSS('color-scheme', 'light');
  await page.setViewportSize({ width: 320, height: 640 });
  await page.addStyleTag({ content: ':root {font-size: 200%}' });
  await expectNoOverflow(page);
  await expect(button(page, '创建比赛')).toBeVisible();
});

test('已载入示例可在手机和桌面跳转工具并返回录像', async ({ page }) => {
  test.skip(!existsSync('src/tests/vision/local-data/drone-study/BD12-r19-alt.mp4'), '需要本机已授权的 Rally 19 样例');
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto('/');
  await button(page, '体验已分析示例').click();
  const nav = page.getByRole('navigation', { name: '复盘工具' });
  const jump = (name: string) => nav.getByRole('link', { name, exact: true }).click();
  await expect(button(page, '下一帧')).toBeEnabled();
  await expectNoOverflow(page);
  await button(page, '球场').click();
  await jump('批注');
  await expect(page.getByRole('heading', { name: '时间点批注' })).toBeInViewport();
  await expect(nav).toBeInViewport({ ratio: 1 });
  await jump('回放');
  await expect(button(page, '播放')).toBeInViewport();
  await page.setViewportSize({ width: 1280, height: 800 });
  for (const [link, id] of [['逐拍', 'shot-review'], ['回合', 'rally-tools'], ['标定', 'calibration'], ['战术', 'branches'], ['报告', 'report']]) {
    await jump(link);
    await expect(page.locator('#' + id + ' h2').first()).toBeInViewport();
  }
  await jump('回放');
  await expect(page.getByRole('slider', { name: '视频时间轴' })).toBeInViewport();
});
