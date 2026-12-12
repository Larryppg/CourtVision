import { expect, type Page, type TestInfo } from '@playwright/test';
import { execFileSync } from 'node:child_process';
import { existsSync, mkdirSync } from 'node:fs';
import { resolve } from 'node:path';

const button = (page: Page, name: string) => page.getByRole('button', { name, exact: true });

export async function openFixture(page: Page, info: TestInfo) {
  const windowsTool = resolve('local-data/tools/node_modules/@ffmpeg-installer/win32-x64/ffmpeg.exe');
  const ffmpeg = process.env.FFMPEG_PATH ?? (existsSync(windowsTool) ? windowsTool : 'ffmpeg');
  const file = info.outputPath('simulated-shots.mp4');
  mkdirSync(info.outputDir, { recursive: true });
  execFileSync(ffmpeg, ['-v', 'error', '-nostdin', '-y', '-f', 'lavfi', '-i',
    'testsrc2=s=720x540:r=25', '-t', '3', '-pix_fmt', 'yuv420p', '-c:v', 'libx264', file]);
  await page.goto('/');
  await page.getByLabel('比赛名称').fill('模拟逐拍复盘');
  for (let i = 1; i <= 4; i++) await page.getByLabel('球员 ' + i).fill('模拟' + i);
  await button(page, '创建比赛').click();
  await button(page, '导入录像').click();
  await page.getByLabel('录像文件').setInputFiles(file);
  await page.getByLabel('素材来源').fill('FFmpeg testsrc2');
  await page.getByLabel('授权范围').fill('程序生成的模拟录像，仅用于本地测试');
  await page.getByLabel('我已获准在 CourtVision 导入和使用此录像').check();
  await page.locator('input[name="synthetic"]').check();
  await button(page, '确认导入').click();
  await expect(button(page, '下一帧')).toBeEnabled();
  await expect(page.getByText('模拟视频', { exact: true })).toBeVisible();
}

export async function addRally(page: Page, start: number, end: number) {
  const from = page.getByLabel('开始 (ms)', { exact: true });
  await from.fill(String(start));
  await page.getByLabel('结束 (ms)', { exact: true }).fill(String(end));
  const saved = page.waitForResponse(r => r.url().endsWith('/rallies') && r.request().method() === 'POST');
  await button(page, '保存回合').click();
  await expect(from).toHaveValue('');
  return (await (await saved).json()).id as string;
}
