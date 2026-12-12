import { expect, test } from '@playwright/test';
import { execFileSync } from 'node:child_process';
import { existsSync, mkdirSync } from 'node:fs';
import { dirname, resolve } from 'node:path';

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
});
