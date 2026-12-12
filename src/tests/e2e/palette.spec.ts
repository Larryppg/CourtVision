import { expect, test } from '@playwright/test';

test('球馆绿随首页外观切换，浅色系统下复盘仍保留深色球场', async ({ page }, info) => {
  await page.emulateMedia({ colorScheme: 'light', reducedMotion: 'reduce' });
  await page.goto('/');
  const home = page.locator('.home');
  const create = page.getByRole('button', { name: '创建比赛' });
  await expect(home).toHaveCSS('background-color', 'rgb(244, 243, 238)');
  await expect(create).toHaveCSS('background-color', 'rgb(19, 85, 63)');
  await expect(create).toHaveCSS('color', 'rgb(255, 255, 255)');
  await expect(page.getByRole('status').first()).toHaveText('服务已连接');
  await page.screenshot({ path: info.outputPath('home.png') });

  await page.emulateMedia({ colorScheme: 'dark' });
  await expect(create).toHaveCSS('background-color', 'rgb(166, 223, 192)');
  await expect(create).toHaveCSS('color', 'rgb(17, 40, 30)');
  await page.setViewportSize({ width: 390, height: 844 });
  await page.screenshot({ path: info.outputPath('mobile.png'), fullPage: true });
  await page.emulateMedia({ contrast: 'more' });
  await expect(page.locator('.entry-overview')).toHaveCSS('background-image', 'none', { pseudo: 'before' });

  await page.emulateMedia({ colorScheme: 'light', contrast: 'no-preference' });
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.getByLabel('比赛名称').fill('配色测试');
  for (let i = 1; i <= 4; i++) await page.getByLabel('球员 ' + i).fill('球员 ' + i);
  await create.click();
  await expect(page.locator('.court-stage .court-template')).toHaveCSS('background-color', 'rgb(32, 69, 59)');
  await expect(page.locator('.video-panel')).toHaveCSS('background-color', 'rgb(27, 30, 31)');
});
