import { expect, test } from '@playwright/test';
import { execFileSync } from 'node:child_process';
import { existsSync, mkdirSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { addRally } from './reviewFixture';
import { readFileSync } from 'node:fs';

const windowsTool = resolve('local-data/tools/node_modules/@ffmpeg-installer/win32-x64/ffmpeg.exe');
const ffmpeg = process.env.FFMPEG_PATH ?? (existsSync(windowsTool) ? windowsTool : 'ffmpeg');
const fit = [[0, 0, 0], [1, 6.1, 0], [2, 0, 13.4], [3, 6.1, 13.4], [8, 3.05, 4.72], [9, 3.05, 8.68]];
const independent = [[4, 0, 4.72], [5, 6.1, 4.72], [6, 0, 8.68], [7, 6.1, 8.68], [10, 3.05, .76], [11, 3.05, 12.64]];

test('simulated fixed-camera calibration, manual keyframes, trajectory and metrics', async ({ page }, info) => {
  const file = info.outputPath('synthetic.mp4');
  mkdirSync(dirname(file), { recursive: true });
  execFileSync(ffmpeg, ['-v', 'error', '-nostdin', '-y', '-f', 'lavfi', '-i',
    'color=s=720x540:c=teal:r=25', '-t', '3', '-pix_fmt', 'yuv420p', '-c:v', 'libx264', file]);
  await page.goto('/');
  await page.getByLabel('比赛名称').fill('模拟标定验收');
  for (const i of [1, 2, 3, 4]) await page.getByLabel('球员 ' + i).fill('球员 ' + i);
  await page.getByRole('button', { name: '创建比赛', exact: true }).click();
  await page.getByRole('button', { name: '导入录像', exact: true }).click();
  await page.getByLabel('录像文件').setInputFiles(file);
  await page.getByLabel('素材来源').fill('自动生成的纯色模拟画面');
  await page.getByLabel('授权范围').fill('本地程序生成，仅用于测试');
  await page.getByLabel('我已获准在 CourtVision 导入和使用此录像').check();
  await page.locator('input[name="synthetic"]').check();
  await page.getByRole('button', { name: '确认导入' }).click();
  await expect(page.getByRole('button', { name: '下一帧' })).toBeEnabled();
  await expect(page.getByText('模拟视频', { exact: true })).toBeVisible();
  const picture = page.locator('.video-picture');
  const size = (await picture.boundingBox())!;
  const clickAt = (u: number, v: number) => picture.click({
    position: { x: u * size.width / 720, y: v * size.height / 540 },
  });
  await page.getByRole('button', { name: '开始采点' }).click();
  for (const [index, x, y] of fit) {
    await page.getByLabel('球场线交点').selectOption(String(index));
    await clickAt(55 + 85 * x, 47 + 31 * y);
  }
  await page.getByLabel('采点用途').selectOption('check');
  for (const [index, x, y] of independent) {
    await page.getByLabel('球场线交点').selectOption(String(index));
    await clickAt(55 + 85 * x, 47 + 31 * y);
  }
  await page.getByRole('button', { name: '验证标定' }).click();
  await expect(page.getByText('验证通过', { exact: false }).first()).toBeVisible();
  for (const t of [0, 1, 2, 3, 4]) {
    await page.getByLabel('标注球员').selectOption({ index: 0 });
    await page.getByRole('button', { name: '点选脚点', exact: true }).click();
    for (const i of [0, 1, 2, 3]) await clickAt(150 + 65 * i + 2 * t, 210 + 18 * i);
    const request = page.waitForResponse(response => response.url().endsWith('/observations') && response.status() === 200);
    await page.getByRole('button', { name: '保存脚点' }).click();
    expect(await (await request).json()).toHaveLength(4);
    await expect(page.getByRole('button', { name: '保存脚点' })).toBeDisabled();
    if (t < 4) await page.getByRole('button', { name: '下一帧' }).click();
  }
  await page.getByRole('button', { name: '确认发布轨迹' }).click();
  await expect(page.getByText('已发布 v1', { exact: false }).first()).toBeVisible();
  await page.getByRole('button', { name: '从当前帧创建' }).click();
  await expect(page.getByText('绑定已发布轨迹', { exact: false })).toBeVisible();
  await page.getByRole('button', { name: '保存分支' }).click();
  await page.getByRole('button', { name: '查看分析' }).click();
  await expect(page.getByText('队当前帧搭档间距', { exact: false }).first()).toBeVisible();
  await expect(page.getByRole('button', { name: '在球场显示热图' })).toBeEnabled();
  const button = (name: string) => page.getByRole('button', {name, exact:true});
  await expect(page.locator('#branches figure')).toHaveAttribute('data-comparable','true');
  await addRally(page,0,2400);
  await button('标拍 M').click();
  await button('快速保存拍点').click();
  await page.getByText('替代站位推演',{exact:true}).click();
  await page.getByLabel('替代区域').selectOption('back-right');
  const map = page.locator('.shot-court-block figure');
  await expect(map).toHaveAttribute('data-comparable','true');
  await expect(map).toContainText('已发布观测 2 人');
  await expect(map).toContainText('新增');
  await expect(map).toContainText('让出');
  await button('保存替代站位').click();
  await expect(map).toContainText('方案 v1');
  const download = page.waitForEvent('download');
  await button('导出搭档复盘卡').click();
  const card = readFileSync(await (await download).path(),'utf8');
  expect(card).toContain('观测站位 2 人');
  expect(card).toContain('新增');
  await button('标记标定失效').click();
  await expect(map).toContainText('纯战术示意');
  await expect(map).not.toContainText('新增');
  await page.getByLabel('替代区域').selectOption('front-left');
  await button('保存替代站位').click();
  await expect(page.getByLabel('已存站位方案')).toContainText('方案 2');
});
