import { expect, test, type Page } from '@playwright/test';
import { resolve } from 'node:path';

const clip = process.env.COURTVISION_REAL_CLIP;
const videoTime = (page: Page) => page.locator('video').evaluate(video => (video as HTMLVideoElement).currentTime);

test('authorized real video, frame replay, two browser contexts and reconnect', async ({ page, browser, request }, info) => {
  test.skip(!clip, 'Set COURTVISION_REAL_CLIP, COURTVISION_REAL_SOURCE and COURTVISION_REAL_RIGHTS for the real-video gate.');
  const guest = await browser.newContext();
  const peer = await guest.newPage();
  for (const clientPage of [page, peer]) {
    clientPage.on('pageerror', error => console.error(error.stack));
    clientPage.on('console', message => {
      if (message.type() === 'error') console.error(message.text());
    });
  }
  const health = await request.get('/api/v1/health');
  expect(await health.json()).toMatchObject({ status: 'ok', features: { vision: false, fusion: false } });
  await page.goto('/');
  await page.getByLabel('比赛名称').fill('授权实拍双打测试');
  for (const i of [1, 2, 3, 4]) {
    await page.getByLabel('球员 ' + i).fill('球员 ' + i);
  }
  await page.getByRole('button', { name: '创建比赛', exact: true }).last().click();
  await expect(page.getByRole('heading', { name: '授权实拍双打测试' })).toBeVisible();
  await page.getByRole('button', { name: '导入录像', exact: true }).click();
  await page.getByLabel('录像文件').setInputFiles(resolve(clip!));
  await page.getByLabel('素材来源').fill(process.env.COURTVISION_REAL_SOURCE!);
  await page.getByLabel('授权范围').fill(process.env.COURTVISION_REAL_RIGHTS!);
  await page.getByLabel('我已获准在 CourtVision 导入和使用此录像').check();
  await page.getByRole('button', { name: '确认导入' }).click();
  await expect(page.getByRole('button', { name: '下一帧' })).toBeEnabled({ timeout: 90_000 });
  await expect.poll(() => page.locator('video').evaluate(v => (v as HTMLVideoElement).videoWidth)).toBeGreaterThan(0);
  const start = await videoTime(page);
  await page.getByRole('button', { name: '下一帧' }).click();
  await expect.poll(() => videoTime(page)).toBeGreaterThan(start);
  const frameDifferenceMs = Math.round(((await videoTime(page)) - start) * 1000);
  await page.getByLabel('开始 (ms)', { exact: true }).fill('0');
  await page.getByLabel('结束 (ms)', { exact: true }).fill('10000');
  await page.getByRole('button', { name: '保存回合' }).click();
  await expect(page.getByRole('button', { name: /00:00.*00:10/ }).last()).toBeVisible();
  await page.getByRole('button', { name: '邀请队友', exact: true }).click();
  await page.getByLabel('允许受邀者观看原片').check();
  await page.getByRole('button', { name: '生成邀请' }).click();
  await peer.goto(await page.getByLabel('邀请链接').inputValue());
  await peer.getByRole('button', { name: '加入房间', exact: true }).last().click();
  await expect(peer.getByRole('heading', { name: '授权实拍双打测试' })).toBeVisible();
  await expect(peer.getByRole('button', { name: '跟随主控' })).toBeVisible();
  await expect.poll(() => peer.locator('video').evaluate(v => (v as HTMLVideoElement).videoWidth)).toBeGreaterThan(0);
  await page.getByRole('slider', { name: '视频时间轴' }).focus();
  await page.keyboard.press('End');
  await expect.poll(() => videoTime(page)).toBeGreaterThan(10);
  await expect.poll(async () => Math.abs(await videoTime(page) - await videoTime(peer))).toBeLessThanOrEqual(.25);
  const followDifferenceMs = Math.round(Math.abs(await videoTime(page) - await videoTime(peer)) * 1000);
  await peer.getByRole('button', { name: '跟随主控' }).click();
  await expect(peer.getByRole('button', { name: '自由回放' })).toBeVisible();
  await page.getByRole('slider', { name: '视频时间轴' }).focus();
  await page.keyboard.press('Home');
  await expect.poll(() => videoTime(page)).toBeLessThan(.2);
  await expect.poll(() => videoTime(peer)).toBeGreaterThan(10);
  await peer.getByRole('button', { name: '自由回放' }).click();
  await expect.poll(() => videoTime(peer)).toBeLessThan(.25);
  await page.getByRole('button', { name: '从当前帧创建' }).click();
  const court = page.locator('.court-panel .court-template');
  const bounds = (await court.boundingBox())!;
  await court.click({ position: { x: bounds.width * .30, y: bounds.height * .28 } });
  await expect(page.getByText('纯战术假设', { exact: false })).toBeVisible();
  await page.getByRole('button', { name: /球员 1站位/ }).press('ArrowRight');
  await page.getByRole('button', { name: '保存分支' }).click();
  await expect(peer.getByLabel('保存的分支')).toBeVisible();
  await peer.getByLabel('保存的分支').selectOption({ index: 1 });
  await expect(peer.getByRole('button', { name: /球员 1站位/ })).toBeVisible();
  const exportPromise = page.waitForEvent('download');
  await page.getByRole('button', { name: '导出 JSON' }).click();
  const downloaded = await exportPromise;
  expect(downloaded.suggestedFilename()).toMatch(/\.json$/);
  const clickSamples: number[] = [];
  const commandSamples: number[] = [];
  for (let index = 0; index < 10; index++) {
    const value = index ? '传播复测 ' + index : '实拍复盘测试批注';
    await page.getByRole('textbox', { name: /当前帧/ }).fill(value);
    const seen = peer.waitForFunction(text =>
      [...document.querySelectorAll('.item-list button')].some(button => button.textContent?.includes(text))
        ? Date.now() : null, value);
    const sent = page.waitForRequest(req => req.method() === 'POST' && req.url().endsWith('/commands'))
      .then(() => Date.now());
    const start = Date.now();
    await page.getByRole('button', { name: '保存批注' }).click();
    const [sentAt, finished] = await Promise.all([sent, seen.then(handle => handle.jsonValue() as Promise<number>)]);
    clickSamples.push(finished - start);
    commandSamples.push(finished - sentAt);
    await expect(page.getByRole('textbox', { name: /当前帧/ })).toHaveValue('');
  }
  const quantile95 = (samples: number[]) => [...samples].sort((a, b) => a - b)[Math.ceil(samples.length * .95) - 1];
  const measurements = { frameDifferenceMs, followDifferenceMs, clickSamples, commandSamples,
    clickP95Ms: quantile95(clickSamples), commandP95Ms: quantile95(commandSamples) };
  await peer.getByRole('textbox', { name: /当前帧/ }).fill('离线保留的草稿');
  await guest.setOffline(true);
  await expect(peer.getByText('协作连接中断', { exact: false }).last()).toBeVisible();
  await page.getByRole('textbox', { name: /当前帧/ }).fill('离线期间追加批注');
  await page.getByRole('button', { name: '保存批注' }).click();
  await expect(page.getByRole('button', { name: /离线期间追加批注/ }).last()).toBeVisible();
  const offlineStarted = Date.now();
  await new Promise(resolveTimeout => setTimeout(resolveTimeout, 10_000));
  await guest.setOffline(false);
  await expect(peer.getByRole('button', { name: /离线期间追加批注/ }).last()).toBeVisible({ timeout: 20_000 });
  await expect(peer.getByRole('textbox', { name: /当前帧/ })).toHaveValue('离线保留的草稿');
  const reconnectMs = Date.now() - offlineStarted - 10_000;
  await page.reload();
  await expect(page.getByRole('heading', { name: '授权实拍双打测试' })).toBeVisible();
  await expect(page.getByRole('button', { name: /离线期间追加批注/ }).last()).toBeVisible();
  await info.attach('real-playback-diagnostic', {
    body: JSON.stringify({ ...measurements, reconnectMs,
      deviceScope: 'two isolated browser contexts, one physical machine' }, null, 2),
    contentType: 'application/json',
  });
  console.log(JSON.stringify({ ...measurements, reconnectMs }));
  await guest.close();
});
