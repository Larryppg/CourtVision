import { expect, test, type Page } from '@playwright/test';
import { readFileSync } from 'node:fs';
import { openFixture, addRally } from './reviewFixture';

const button = (page: Page, name: string) => page.getByRole('button', { name, exact: true });
const shots = (page: Page) => page.getByRole('navigation', { name: '逐拍时间线' });
const slider = (page: Page) => page.getByLabel('视频时间轴');

async function saveShot(page: Page, name = '保存这一拍') {
  const response = page.waitForResponse(r => r.url().includes('/shots/') && r.request().method() === 'PUT');
  await button(page, name).click();
  const saved = await response;
  expect(saved.ok()).toBe(true);
  await expect(page.locator('.shot-editor')).toHaveCount(0);
  return saved.json();
}

test('模拟重叠回合，共用帧分别归入选中的回合，未选择时不自动归属', async ({ page }, info) => {
  await openFixture(page, info);
  const first = await addRally(page, 0, 1200);
  const second = await addRally(page, 800, 2000);
  await button(page, '00:00.800 – 00:02.000').click();
  await expect(slider(page)).toHaveValue('800');
  await button(page, '标记当前帧为击球').click();
  const saved = await saveShot(page);
  expect(saved.rally_id).toBe(second);
  await page.reload();
  await slider(page).fill('800');
  const choice = page.getByLabel('当前帧所属回合', { exact: true });
  await expect(choice).toHaveValue('');
  await expect(button(page, '标记当前帧为击球')).toBeDisabled();
  await choice.selectOption(first);
  await button(page, '标记当前帧为击球').click();
  const other = await saveShot(page);
  expect(other.rally_id).toBe(first);
  expect(other.frame_id).toBe(saved.frame_id);
  expect(other.id).not.toBe(saved.id);
  await shots(page).getByRole('button', { name: /回合 2/ }).click();
  await expect(choice).toHaveValue(second);
  await page.getByLabel('本回合近端球队').selectOption('B');
  await expect(page.locator('.shot-court-block')).toContainText('近端 B 队');
  await shots(page).getByRole('button', { name: /回合 1/ }).click();
  await expect(page.getByLabel('本回合近端球队')).toHaveValue('A');
});

test('模拟快速标拍，原帧补录后保留检索条件和已有对照，导出所选左右拍', async ({ page }, info) => {
  await openFixture(page, info);
  const ids: string[] = [];
  for (const [start, end] of [[0, 800], [1000, 1800], [2000, 2800]]) {
    await addRally(page, start, end);
    await slider(page).fill(String(start + 200));
    await page.getByRole('heading', { name: '比赛录像' }).click();
    await page.keyboard.press('m');
    await expect(page.locator('.shot-editor')).toBeVisible();
    await page.getByLabel('击球球员').selectOption({ label: '模拟1' });
    if (start !== 2000) await page.getByLabel('已确认击球者').check();
    if (start === 1000) {
      await page.getByText('人工标注四人分区', { exact: true }).click();
      await page.getByLabel('模拟1站位').selectOption('mid-left');
    }
    ids.push((await saveShot(page)).id);
  }
  await shots(page).getByRole('button').first().click();
  await page.getByLabel('击球方', { exact: true }).uncheck();
  await button(page, '检索相似片段').click();
  const results = page.getByRole('region', { name: '相似片段结果' });
  await results.getByRole('button', { name: /补录当前拍/ }).click();
  await expect(slider(page)).toHaveValue('200');
  await page.getByLabel('模拟1站位').selectOption('mid-center');
  await saveShot(page, '保存并按原条件重查');
  await expect(results.locator('article')).toHaveCount(1);
  await results.getByText(/证据不足/).click();
  await results.getByRole('button', { name: /补录回合 3/ }).click();
  await expect(slider(page)).toHaveValue('2200');
  await page.getByLabel('已确认击球者').check();
  await page.getByLabel('模拟1站位').selectOption('mid-right');
  const recheck = page.waitForResponse(r => r.url().includes('/shots/' + ids[0] + '/similar?'));
  await saveShot(page, '保存并按原条件重查');
  expect(new URL((await recheck).url()).searchParams.get('criteria')).toBe('hitter_depth');
  await expect(results.locator('article')).toHaveCount(2);
  await expect(page.getByLabel('击球方', { exact: true })).not.toBeChecked();
  await expect(slider(page)).toHaveValue('200');
  await results.locator('article').last().getByRole('button', { name: '并排回看' }).click();
  await page.getByLabel('左侧对照片段').selectOption(ids[1]);
  const download = page.waitForEvent('download');
  const request = page.waitForRequest(r => r.url().includes('/report?') && r.url().includes('format=html'));
  await button(page, '导出搭档复盘卡').click();
  const args = new URL((await request).url()).searchParams;
  expect(args.get('shot_id')).toBe(ids[1]);
  expect(args.get('compare_id')).toBe(ids[2]);
  expect(args.get('criteria')).toBe('hitter_depth');
  const card = readFileSync(await (await download).path(), 'utf8');
  expect(card).toContain('搭档复盘卡');
  expect(card).not.toContain('Bearer ');
});

test.describe('模拟触屏 · 390 px', () => {
  test.use({ hasTouch: true, viewport: { width: 390, height: 844 } });

  test('快捷键与触屏按钮共用原帧，草稿不被重复标拍覆盖，观察者只读', async ({ page, browser }, info) => {
    await openFixture(page, info);
    const from = page.getByLabel('开始 (ms)', { exact: true });
    const to = page.getByLabel('结束 (ms)', { exact: true });
    await slider(page).fill('80');
    await slider(page).press('i');
    await expect(from).toHaveValue('80');
    await slider(page).fill('1800');
    await slider(page).press('o');
    await expect(to).toHaveValue('1800');
    await slider(page).fill('120');
    await button(page, '起点 I').tap();
    await slider(page).fill('2000');
    await button(page, '终点 O').tap();
    await expect(from).toHaveValue('120');
    await expect(to).toHaveValue('2000');
    await button(page, '保存回合').tap();
    await expect(from).toHaveValue('');
    await button(page, '标拍 M').tap();
    const note = page.getByRole('textbox', { name: '复盘备注', exact: true });
    await note.pressSequentially('iom');
    await expect(from).toHaveValue('');
    await expect(to).toHaveValue('');
    await slider(page).fill('360');
    await button(page, '标拍 M').tap();
    await expect(note).toHaveValue('iom');
    await expect(page.locator('.shot-editor')).toContainText('00:02.000');
    const saved = await saveShot(page, '快速保存拍点');
    expect(saved.t_ms).toBe(2000);
    expect(saved.note).toBe('iom');
    expect(saved.hitter_confirmed).toBe(false);
    await expect.poll(() => page.locator('#shot-review').evaluate(el => el.scrollWidth <= el.clientWidth)).toBe(true);
    await button(page, '邀请队友').tap();
    await page.locator('select[name=role]').selectOption('viewer');
    await page.getByLabel('允许受邀者观看原片').check();
    await button(page, '生成邀请').tap();
    const peer = await browser.newPage();
    try {
      await peer.goto(await page.getByLabel('邀请链接').inputValue());
      await button(peer, '加入房间').last().click();
      await expect(shots(peer).getByRole('button')).toHaveCount(1);
      await expect(button(peer, '标拍 M')).toHaveCount(0);
      await expect(button(peer, '标记当前帧为击球')).toHaveCount(0);
      await button(peer, '检索相似片段').click();
      const results = peer.getByRole('region', { name: '相似片段结果' });
      await expect(results).toContainText('当前拍缺少证据');
      await expect(results.getByRole('button', { name: /补录/ })).toHaveCount(0);
      await button(peer, '查看当前拍原帧').click();
      await expect(button(peer, '自由回放')).toBeVisible();
      await expect(slider(peer)).toHaveValue('2000');
      await slider(peer).press('m');
      await expect(peer.locator('.shot-editor')).toHaveCount(0);
    } finally {
      await peer.close();
    }
  });
});
