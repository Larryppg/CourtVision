import { test, expect, type Page } from '@playwright/test';
import { existsSync } from 'node:fs';

const example = '体验已分析示例';
const button = (page: Page, name: string) => page.getByRole('button', { name, exact: true });
const videoMarkers = (page: Page) => page.getByTestId('tracking-marker');
const courtMarkers = (page: Page) => page.getByTestId('court-player');

async function waitForPicture(page: Page) {
  await page.waitForFunction(() => {
    const video = document.querySelector('video');
    if (!video || video.readyState < 2 || video.seeking) return false;
    const canvas = document.createElement('canvas');
    canvas.width = 32;
    canvas.height = 18;
    const ctx = canvas.getContext('2d')!;
    ctx.drawImage(video, 0, 0, 32, 18);
    return ctx.getImageData(0, 0, 32, 18).data.some((v,i) => i % 4 !== 3 && v > 90);
  });
}

async function enterExample(page: Page) {
  const created = page.waitForResponse(r =>
    r.url().endsWith('/examples/rally-19') && r.request().method() === 'POST');
  await button(page, example).click();
  const response = await created;
  expect(response.ok()).toBe(true);
  const session = await response.json();
  expect(session.role).toBe('host');
  await expect(button(page, '播放')).toBeEnabled();
  await expect(videoMarkers(page)).toHaveCount(4);
  await expect(courtMarkers(page)).toHaveCount(4);
  await waitForPicture(page);
  return session;
}

async function seek(page: Page, ms: number, frame: number) {
  await page.getByLabel('视频时间轴').fill(String(ms));
  await expect(page.getByTestId('tracking-overlay')).toHaveAttribute('data-frame-id', new RegExp(':' + frame + '$'));
}

function visiblePoints(page: Page) {
  return videoMarkers(page).evaluateAll(nodes => nodes.map(node => [
    node.querySelector('b')?.textContent, node.getAttribute('data-x'), node.getAttribute('data-y'),
  ]));
}

test('首页一次进入已分析示例，纠错只保存在本次副本', async ({ page }, info) => {
  test.skip(!existsSync('src/tests/vision/local-data/drone-study/BD12-r19-alt.mp4'),
    'Requires the local authorized Rally 19 source video');
  const setupRequests: string[] = [];
  page.on('request', request => {
    const path = new URL(request.url()).pathname;
    if (request.method() === 'POST' && /\/matches(\/[^/]+\/(media|jobs))?$|\/calibration$/.test(path)) {
      setupRequests.push(path);
    }
  });
  await page.goto('/');
  const started = Date.now();
  const first = await enterExample(page);
  const readyMs = Date.now() - started;
  await seek(page, 1002, 30);
  const reference = await visiblePoints(page);
  const rosterIds = await videoMarkers(page).evaluateAll(nodes => nodes.map(n => n.getAttribute('data-player-id')));
  expect(await courtMarkers(page).evaluateAll(nodes => nodes.map(n => n.getAttribute('data-player-id')))).toEqual(rosterIds);
  await expect.poll(() => page.getByTestId('tracking-overlay').locator('path').evaluateAll(nodes =>
    nodes.filter(n => n.getAttribute('d')?.includes('L')).length)).toBe(4);
  await expect.poll(() => page.locator('canvas.court-trail').evaluate((c: HTMLCanvasElement) =>
    c.getContext('2d')!.getImageData(0,0,c.width,c.height).data.some((v,i) => i % 4 === 3 && v > 0))).toBe(true);
  await button(page, '播放').click();
  await expect.poll(() => page.locator('video').evaluate(v => (v as HTMLVideoElement).currentTime)).toBeGreaterThan(1.5);
  await button(page, '暂停').click();
  expect(await visiblePoints(page)).not.toEqual(reference);
  expect(await courtMarkers(page).first().getAttribute('data-frame-id'))
    .toEqual(await page.getByTestId('tracking-overlay').getAttribute('data-frame-id'));

  await seek(page, 1002, 30);
  const playerId = rosterIds[0]!;
  await page.getByLabel('标注球员').selectOption(playerId);
  await button(page, '标记不可见').click();
  const saved = page.waitForResponse(r => r.url().endsWith('/observations') && r.request().method() === 'POST');
  await button(page, '保存脚点').click();
  expect((await saved).ok()).toBe(true);
  const checkEdit = async () => {
    await expect(page.getByTestId('tracking-player').first()).toContainText('人工标记');
    const player = page.locator('[data-player-id="' + playerId + '"]');
    await expect(videoMarkers(page).and(player)).toHaveCount(0);
    await expect(courtMarkers(page).and(player)).toHaveCount(0);
    await expect(videoMarkers(page)).toHaveCount(3);
  };
  await checkEdit();
  await seek(page, 6073, 182);
  await expect(videoMarkers(page)).toHaveCount(4);
  const traces = page.getByTestId('tracking-overlay').locator('path');
  const strokeCounts = await traces.evaluateAll(paths => paths.map(p => (p.getAttribute('d')?.match(/M/g) ?? []).length));
  expect(strokeCounts).toEqual([1,1,1,1]);
  await seek(page,5407,162);
  const greenPath = traces.and(page.locator('[data-player-id="' + rosterIds[2] + '"]'));
  await expect(videoMarkers(page)).toHaveCount(4);
  await expect(courtMarkers(page)).toHaveCount(4);
  // Independent readings on the 4K source: paired shoes of green and gray.
  for (const [slot, x, y] of [[2,1685,635],[3,1900,790]]) {
    const marker = videoMarkers(page).and(page.locator('[data-player-id="' + rosterIds[slot] + '"]'));
    const measured = await marker.evaluate(n => [Number(n.getAttribute('data-x')), Number(n.getAttribute('data-y'))]);
    expect(Math.hypot(measured[0] - x, measured[1] - y)).toBeLessThan(50);
  }
  await waitForPicture(page);
  await page.locator('.workspace-grid').screenshot({path:info.outputPath('recovered-frame-162.png')});
  // The crossing used to attach green's foot to gray. Each shirt now owns its own feet.
  await seek(page,4638,139);
  for (const [slot, x, y] of [[2,1850,695],[3,1730,800]]) {
    const marker = videoMarkers(page).and(page.locator('[data-player-id="' + rosterIds[slot] + '"]'));
    const foot = await marker.evaluate(n => [Number(n.getAttribute('data-x')), Number(n.getAttribute('data-y'))]);
    expect(Math.hypot(foot[0]-x, foot[1]-y)).toBeLessThan(30);
    await expect(courtMarkers(page).and(page.locator('[data-player-id="' + rosterIds[slot] + '"]'))).toHaveCount(1);
  }
  // Inspect the actual hidden-shoes frame independently of the crossing recovery.
  await seek(page,5072,152);
  const green = page.locator('[data-player-id="' + rosterIds[2] + '"]');
  await expect(videoMarkers(page).and(green)).toHaveCount(0);
  await expect(courtMarkers(page).and(green)).toHaveCount(0);
  await expect(greenPath).toHaveAttribute('d','');
  await seek(page,5105,153);
  await expect(videoMarkers(page).and(green)).toHaveCount(0);
  await seek(page, 1002, 30);
  await checkEdit();
  await page.reload();
  await seek(page, 1002, 30);
  await checkEdit();

  await button(page, '房间列表').click();
  const fresh = await enterExample(page);
  expect(fresh.room_id).not.toEqual(first.room_id);
  expect(fresh.match_id).not.toEqual(first.match_id);
  await seek(page, 1002, 30);
  await expect.poll(() => visiblePoints(page)).toEqual(reference);
  await expect(courtMarkers(page)).toHaveCount(4);
  // Losing and reacquiring the near-left player clears the previous trail.
  // Count that player's rendered color on the court, alongside its actual video stroke.
  const firstId = await videoMarkers(page).first().getAttribute('data-player-id');
  const firstPath = traces.and(page.locator('[data-player-id="' + firstId + '"]'));
  const palette = ['rgb(114, 170, 242)', 'rgb(177, 211, 255)', 'rgb(245, 144, 102)', 'rgb(255, 197, 160)'];
  expect(await traces.evaluateAll(paths => paths.map(p => getComputedStyle(p).stroke))).toEqual(palette);
  expect(await courtMarkers(page).evaluateAll(dots => dots
    .sort((a, b) => Number(a.textContent) - Number(b.textContent))
    .map(dot => getComputedStyle(dot).backgroundColor))).toEqual(palette);
  const blue = await firstPath.evaluate(p => getComputedStyle(p).stroke.match(/\d+/g)!.map(Number));
  const hasBlueStroke = () => page.locator('.court-trail').evaluate((c:HTMLCanvasElement, [r,g,b]) => {
    const {data} = c.getContext('2d')!.getImageData(0,0,c.width,c.height);
    for (let i = 0; i < data.length; i += 4) {
      if (data[i] === r && data[i+1] === g && data[i+2] === b && data[i+3] >= 200) return true;
    }
    return false;
  }, blue);
  const report = await page.request.get('/api/v1/matches/' + fresh.match_id + '/report', {headers:{Authorization:'Bearer ' + fresh.token}});
  const firstStats = (await report.json()).players.find((row:{player_id:string}) => row.player_id === firstId);
  const gap = firstStats.gaps.find((g:{start_ms:number,end_ms:number}) => g.start_ms > 0 && g.end_ms < 12699);
  expect(gap).toBeTruthy();
  const job = await page.request.get('/api/v1/matches/' + fresh.match_id + '/jobs/latest', {headers:{Authorization:'Bearer ' + fresh.token}});
  const timeline = (await job.json()).tracking.frames;
  const start = timeline.findIndex((f:{t_ms:number}) => f.t_ms === gap.start_ms);
  const resume = timeline.findIndex((f:{t_ms:number}) => f.t_ms === gap.end_ms);
  await seek(page,100,3);
  await expect(firstPath).toHaveAttribute('d', /L/);
  await expect.poll(hasBlueStroke).toBe(true);
  await seek(page,gap.start_ms,start);
  await expect(firstPath).toHaveAttribute('d', '');
  await expect.poll(hasBlueStroke).toBe(false);
  await seek(page,gap.end_ms,resume);
  await expect(firstPath).toHaveAttribute('d', /^M[^L]+$/);
  await expect.poll(hasBlueStroke).toBe(false);
  await expect(courtMarkers(page).and(page.locator('[data-player-id="' + firstId + '"]'))).toHaveCount(1);
  await seek(page,1002,30);
  const firstRoom = '/api/v1/rooms/' + first.room_id + '/snapshot';
  const savedCopy = await page.request.get(firstRoom, {headers:{Authorization:'Bearer ' + first.token}});
  expect(savedCopy.ok()).toBe(true);
  expect((await savedCopy.json()).observations.some((o:{player_id:string, state:string}) =>
    o.player_id === playerId && o.state === 'missing')).toBe(true);
  const crossRoom = await page.request.get(firstRoom, {headers:{Authorization:'Bearer ' + fresh.token}});
  expect(crossRoom.status()).toBe(401);
  expect(setupRequests).toEqual([]);
  console.log('Example click to playable markers (ms):', readyMs);
  await page.locator('.video-panel').evaluate(n => n.scrollIntoView({ block:'start' }));
  await waitForPicture(page);
  await page.screenshot({path: info.outputPath('example-replay.png')});
});

test('首页真片示例按球员显示热图和运动分析，遮挡纠错后重算并保存在副本', async ({ page }, info) => {
  test.skip(!existsSync('src/tests/vision/local-data/drone-study/BD12-r19-alt.mp4'),
    'Requires the local authorized Rally 19 source video');
  await page.goto('/');
  await enterExample(page);
  const picker = page.getByLabel('跑位热图球员');
  const cells = page.locator('.heat-cell');
  const gaps = page.getByTestId('motion-gaps').locator('li[data-start-ms]');
  const value = async (name: string) => {
    const raw = await page.getByTestId('motion-' + name).getAttribute('data-value');
    expect(raw).toBeTruthy();
    const number = Number(raw);
    expect(Number.isFinite(number)).toBe(true);
    return number;
  };
  async function readStats() {
    return {
      distance: await value('distance'), coverage: await value('coverage'),
      area: await value('area'), cells: await cells.count(),
      gaps: await gaps.evaluateAll(items => items.map(n => [
        Number(n.getAttribute('data-start-ms')), Number(n.getAttribute('data-end-ms')),
      ])),
    };
  }
  async function selectWhite() {
    const option = picker.getByRole('option').filter({ hasText: '近端白衣' });
    await picker.selectOption(await option.getAttribute('value') as string);
    await button(page, '热图').click();
    await expect(cells.first()).toBeVisible();
  }
  await expect(picker.locator('option')).toHaveCount(4);
  await selectWhite();
  const whiteId = await picker.inputValue();
  const baseline = await readStats();
  // Independent counts on the pinned PTS timeline: 373 observations of 380 frames.
  expect(baseline.coverage).toBeCloseTo(12466 / 12699, 4);
  expect(baseline.distance).toBeCloseTo(22.87, 2);
  expect(baseline.cells).toBe(72);
  expect(baseline.area).toBeCloseTo(4.5, 4);
  expect(baseline.gaps).toHaveLength(2);
  expect(baseline.gaps.every(([a,b]) => a >= 0 && b >= a && b <= 12699)).toBe(true);
  await page.getByText('跟踪缺口 · 2 段', {exact:true}).click();
  const naturalGap = gaps.filter({hasText:'丢号 / 遮挡'}).first();
  await naturalGap.getByRole('button').click();
  await expect(page.getByTestId('tracking-overlay')).toHaveAttribute('data-frame-id', /:138$/);
  await expect(videoMarkers(page).and(page.locator('[data-player-id="' + whiteId + '"]'))).toHaveCount(0);
  const far = picker.getByRole('option').filter({ hasText: '远端绿衣' });
  await picker.selectOption(await far.getAttribute('value') as string);
  await expect.poll(() => cells.count()).not.toEqual(baseline.cells);
  const other = await readStats();
  expect(other.distance).not.toBe(baseline.distance);
  expect(other.gaps).not.toEqual(baseline.gaps);
  await picker.selectOption(whiteId);
  await expect.poll(readStats).toEqual(baseline);

  // In the pinned source the near-left foot occupies this 0.25 m cell once.
  // Both neighbouring frames contain an observation, so removing it breaks two distance segments.
  await seek(page, 6907, 207);
  await page.getByLabel('标注球员').selectOption(whiteId);
  await button(page, '标记不可见').click();
  const saved = page.waitForResponse(r => r.url().endsWith('/observations') && r.request().method() === 'POST');
  await button(page, '保存脚点').click();
  expect((await saved).ok()).toBe(true);
  await expect.poll(() => cells.count()).toBe(baseline.cells - 1);
  const edited = await readStats();
  expect(baseline.distance - edited.distance).toBeCloseTo(0.23346, 3);
  expect(edited.coverage).toBeCloseTo(12433 / 12699, 4);
  expect(baseline.area - edited.area).toBeCloseTo(.25 ** 2, 4);
  expect(edited.gaps).toHaveLength(3);
  expect(edited.gaps).toContainEqual([6907, 6940]);
  await seek(page, 1002, 30);
  await seek(page, 6907, 207);
  await expect(videoMarkers(page).and(page.locator('[data-player-id="' + whiteId + '"]'))).toHaveCount(0);
  await page.reload();
  await selectWhite();
  await expect.poll(readStats).toEqual(edited);
  await page.getByText('跟踪缺口 · 3 段', {exact:true}).click();
  await gaps.filter({hasText:'00:06.907'}).getByRole('button').click();
  await expect(page.getByTestId('tracking-overlay')).toHaveAttribute('data-frame-id', /:207$/);
  await waitForPicture(page);
  await page.locator('.workspace-grid').screenshot({path: info.outputPath('example-motion-correction.png')});
  await button(page, '房间列表').click();
  await enterExample(page);
  await selectWhite();
  await expect.poll(readStats).toEqual(baseline);
  console.log('Rally 19 near-left at 6907 ms', JSON.stringify({baseline, edited}));
});
