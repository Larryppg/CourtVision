import { test, expect } from '@playwright/test';
import { addRally } from './reviewFixture';

test('随仓库样片可逐帧回看，模拟演示可切换热区', async ({page}, info) => {
  const button = (name: string) => page.getByRole('button', {name, exact: true});
  const capture = (name: string) => page.screenshot({path: info.outputPath(name+'.png'), animations: 'disabled'});
  await page.emulateMedia({reducedMotion: 'reduce', colorScheme: 'light'});
  await page.goto('/');
  await expect(page.getByText('服务已连接', {exact: true}).first()).toBeVisible();
  await capture('home');
  await page.getByRole('button', {name:/互动演示/}).click();
  await expect(page.locator('canvas[data-view]')).toHaveCount(4);
  await button('B2').click();
  await page.getByLabel('回放进度').fill('5.25');
  await expect(button('B2')).toHaveAttribute('aria-pressed', 'true');
  await capture('demo');
  await button('返回首页').click();
  await page.getByLabel('比赛名称').fill('福州公开赛 · 混双复盘');
  for (const [i, name] of ['蓝一','蓝二','橙一','橙二'].entries()) {
    await page.getByLabel('球员 ' + (i+1)).fill(name);
  }
  await button('创建比赛').click();
  await button('导入录像').click();
  await page.getByLabel('录像文件').setInputFiles('product/test-kit/fuzhou.mp4');
  await page.getByLabel('素材来源').fill('中国新闻网 · https://commons.wikimedia.org/?curid=91205024');
  await page.getByLabel('授权范围').fill('CC BY 3.0 · 节选、去声、转码');
  await page.getByLabel('我已获准在 CourtVision 导入和使用此录像').check();
  await button('确认导入').click();
  await expect(button('下一帧')).toBeEnabled();
  await expect.poll(() => page.locator('video').evaluate(v => v.videoWidth)).toBe(1920);
  await addRally(page, 0, 4000);
  await page.getByLabel('视频时间轴').fill('1800');
  await expect.poll(() => page.locator('video').evaluate(v => v.currentTime)).toBeCloseTo(1.8, 1);
  await button('下一帧').click();
  await expect.poll(() => page.locator('video').evaluate(v => v.currentTime)).toBeCloseTo(1.84, 2);
  await page.waitForFunction(() => {
    const v = document.querySelector('video');
    return v && !v.seeking && v.readyState >= 2;
  });
  await capture('review');
});
