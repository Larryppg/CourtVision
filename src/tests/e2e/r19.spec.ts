import { test, expect, type Page } from '@playwright/test';
import { execFileSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import { readFileSync, writeFileSync } from 'node:fs';
import { resolve } from 'node:path';

const clip = resolve('src/tests/vision/local-data/drone-study/BD12-r19-alt.mp4');
const names = ['近端白衣', '近端蓝衣', '远端绿衣', '远端白衣'];
const button = (page:Page, name:string) => page.getByRole('button', {name, exact:true});
const markers = (page:Page) => page.getByTestId('tracking-marker');

async function enter(page:Page, name:string) {
  await page.goto('/');
  await page.getByLabel('比赛名称').fill(name);
  for (const [i, player] of names.entries()) await page.getByLabel('球员 ' + (i+1)).fill(player);
  await button(page, '创建比赛').last().click();
  await button(page, '导入录像').click();
  await page.getByLabel('录像文件').setInputFiles(clip);
  await page.getByLabel('素材来源').fill('Ding 等 · Drone_BD_ControlArea · BD12 Rally 19 后场');
  await page.getByLabel('授权范围').fill('作者公开研究素材，本地非商业评估');
  await page.getByLabel('我已获准在 CourtVision 导入和使用此录像').check();
  await button(page, '确认导入').click();
  await expect(button(page, '下一帧')).toBeEnabled();
}

async function seek(page:Page, ms:number) {
  await page.getByLabel('视频时间轴').fill(String(ms));
  await expect.poll(() => page.locator('video').evaluate(v => (v as HTMLVideoElement).currentTime))
    .toBeCloseTo(ms / 1000, 2);
}

async function point(page:Page, x:number, y:number) {
  const picture = page.locator('.video-picture');
  const size = (await picture.boundingBox())!;
  await picture.click({position:{x:x * size.width / 3840, y:y * size.height / 2160}});
}

async function save(page:Page) {
  const reply = page.waitForResponse(r => r.url().endsWith('/observations') && r.request().method() === 'POST');
  await button(page,'保存脚点').click();
  expect((await reply).ok()).toBeTruthy();
  await expect(button(page,'保存脚点')).toBeDisabled();
}

test.use({ video: {mode:'on', size:{width:1440,height:1000}} });
test('Rally 19 full rear clip, offline four-player tracking, replay and persisted correction', async ({page}, info) => {
  test.setTimeout(300_000);
  expect(createHash('sha256').update(readFileSync(clip)).digest('hex')).toBe('5e43846bb1b7af567bf16b2adae2283926810cb9f7ce92821b3f05b6553121c6');
  await enter(page, 'Rally 19 后场 · 自动跟踪复核');
  await expect(page.getByText(/模型就绪/).first()).toBeVisible();
  const queued = page.waitForResponse(r => r.url().endsWith('/jobs') && r.status() === 202);
  const started = Date.now();
  await button(page,'开始自动跟踪').click();
  const job = await (await queued).json();
  await expect(page.getByTestId('tracking-status')).toContainText('跟踪完成', {timeout:180_000});
  const wall = Date.now() - started;
  const credentials = await page.evaluate(() => JSON.parse(sessionStorage.getItem('courtvision.active')!));
  const headers = {Authorization:'Bearer ' + credentials.token};
  const jobPath = '/api/v1/jobs/' + job.id;
  const read = async (rev?:number) => (await page.request.get(jobPath + (rev == null ? '' : '?review_rev=' + rev),{headers})).json();
  const original = await read(0);
  expect(original.tracking.frames).toHaveLength(380);
  expect(original.candidates.every((p:{source:string,player_id:null}) => p.source === 'model' && p.player_id === null)).toBeTruthy();
  await seek(page,1002);
  const signature = () => markers(page).evaluateAll(nodes => nodes.map(n => [n.getAttribute('data-player-id'), n.getAttribute('data-x'), n.getAttribute('data-y')]));
  await expect(markers(page)).toHaveCount(4);
  const before = await signature();
  const showPicture = () => page.locator('.video-panel').evaluate(node => node.scrollIntoView({block:'start'}));
  await showPicture();
  await page.screenshot({path:info.outputPath('four-players.png')});
  await button(page,'播放').click();
  await expect.poll(() => page.locator('video').evaluate(v => (v as HTMLVideoElement).currentTime)).toBeGreaterThan(1.6);
  await button(page,'暂停').click();
  await seek(page,1002);
  await expect.poll(signature).toEqual(before);
  const overlay = page.getByTestId('tracking-overlay');
  expect(await overlay.locator('path').evaluateAll(nodes => nodes.filter(n => n.getAttribute('d')?.includes('L')).length)).toBe(4);
  await expect(page.getByText(/米制未验证/).first()).toBeVisible();
  const court = page.getByTestId('court-player');
  await expect(court).toHaveCount(0);
  // Use the same manually measured, independently checked landmarks as the
  // review room; the timestamped real-video audit is a separate acceptance gate.
  const landmarks = JSON.parse(execFileSync(process.env.COURTVISION_PYTHON ?? 'python', ['-c',
    'import json; from src.tests.vision.r19_calibration import FIT, CHECK, pairs; print(json.dumps(dict(fit_points=pairs(FIT),check_points=pairs(CHECK))))',
  ], {encoding:'utf8'}));
  const response = await page.request.post('/api/v1/rooms/' + credentials.room_id + '/calibration',
    {headers, data:{...landmarks,start_ms:0,end_ms:12699}});
  expect(response.ok()).toBeTruthy();
  const calibration = await response.json();
  expect(calibration.state).toBe('ACCEPTED');
  async function checkProjection() {
    const signature = await markers(page).evaluateAll(nodes => nodes.map(n => ({
      id:n.getAttribute('data-player-id')!, x:Number(n.getAttribute('data-x')), y:Number(n.getAttribute('data-y')),
    })));
    await expect(court).toHaveCount(signature.length);
    for (const {id,x,y} of signature) {
      const marker = court.and(page.locator('[data-player-id="'+id+'"]'));
      const [a,b,w] = calibration.H.map(([u,v,k]:number[]) => u*x + v*y + k);
      const style = await marker.evaluate((node:HTMLElement) => [parseFloat(node.style.left), parseFloat(node.style.top)]);
      expect(style[0]*6.1/100).toBeCloseTo(a/w,3);
      expect((100-style[1])*13.4/100).toBeCloseTo(b/w,3);
    }
  }
  await expect(court).toHaveCount(4);
  // Source frame 182: both white/green shirts are left of their partners.
  await seek(page,6073);
  await expect(court.first()).toHaveAttribute('data-frame-id',/:182$/);
  await expect(court).toHaveCount(4);
  const positions = await court.evaluateAll(nodes => nodes.map(node => {
    const {left,top} = (node as HTMLElement).style;
    return [parseFloat(left),parseFloat(top)];
  }));
  expect(positions[0][0]).toBeLessThan(positions[1][0]);
  expect(positions[2][0]).toBeLessThan(positions[3][0]);
  expect(Math.min(positions[0][1],positions[1][1])).toBeGreaterThan(50);
  expect(Math.max(positions[2][1],positions[3][1])).toBeLessThan(50);
  await checkProjection();
  await seek(page,1002);
  await checkProjection();
  await showPicture();
  await page.screenshot({path:info.outputPath('synchronized-court.png')});
  const trail = page.locator('canvas.court-trail');
  await expect.poll(() => trail.evaluate((c:HTMLCanvasElement) =>
    c.getContext('2d')!.getImageData(0,0,c.width,c.height).data.some((v,i) => i%4 === 3 && v>0))).toBe(true);
  // On the first sighting after a missing interval, no stroke of
  // player 1's color may be added between the last and the recovered footpoint.
  const slotId = original.tracking.frames[0].players[0].player_id;
  const slot = court.and(page.locator('[data-player-id="'+slotId+'"]'));
  // Observe actual drawing commands. Counting colored raster pixels would
  // also count other players crossing and covering this player's old strokes.
  await trail.evaluate((canvas:HTMLCanvasElement) => {
    const ctx = canvas.getContext('2d')!;
    const clear = ctx.clearRect.bind(ctx), move = ctx.moveTo.bind(ctx), line = ctx.lineTo.bind(ctx);
    let last:number[] = [];
    const segments:string[] = [];
    Object.assign(canvas, {drawnCourtSegments:segments});
    ctx.clearRect = (...args) => {segments.length=0; clear(...args);};
    ctx.moveTo = (x,y) => {last=[x,y]; move(x,y);};
    ctx.lineTo = (x,y) => {segments.push([ctx.strokeStyle,...last,x,y].join(',')); line(x,y);};
  });
  const strokes = async () => {
    const color = await slot.evaluate((el:HTMLElement) => {
      const ctx = document.createElement('canvas').getContext('2d')!;
      ctx.strokeStyle=getComputedStyle(el).backgroundColor;
      return ctx.strokeStyle;
    });
    return trail.evaluate(async (canvas:HTMLCanvasElement & {drawnCourtSegments:string[]}, color:string) => {
      await new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
      return canvas.drawnCourtSegments.filter(segment => segment.startsWith(color+','));
    },color);
  };
  await seek(page,100);
  await expect(slot).toHaveAttribute('data-frame-id',/:3$/);
  const linesBeforeLoss = await strokes();
  expect(linesBeforeLoss.length).toBeGreaterThan(0);
  const timeline = original.tracking.frames;
  const missing = timeline.findIndex((f:{players:{state:string}[]}, i:number) => i > 3 && f.players[0].state !== 'observed');
  expect(missing).toBeGreaterThan(3);
  const nextSeen = timeline.findIndex((f:{players:{state:string}[]}, i:number) => i > missing && f.players[0].state === 'observed');
  expect(nextSeen).toBeGreaterThan(missing);
  await seek(page,timeline[missing].t_ms);
  await expect(slot).toHaveCount(0);
  await seek(page,timeline[nextSeen].t_ms);
  await expect(slot).toHaveAttribute('data-frame-id', new RegExp(':' + nextSeen + '$'));
  expect(await strokes()).toEqual([]);
  await seek(page,1835);
  await checkProjection();
  expect(await signature()).not.toEqual(before);
  await seek(page,0);
  await button(page,'播放').click();
  await showPicture();
  await expect.poll(() => page.locator('video').evaluate(v => (v as HTMLVideoElement).ended),{timeout:25_000}).toBe(true);

  // The local re-detection also finds the near white shirt at frame 5.
  await seek(page,5407);
  await expect(markers(page)).toHaveCount(4);
  await checkProjection();
  await seek(page,167);
  await expect(overlay).toHaveAttribute('data-frame-id', /:5$/);
  const first = page.getByTestId('tracking-player').first();
  await expect(first).toHaveAttribute('data-state','observed');
  const target = await first.getAttribute('data-player-id');
  const corrected = markers(page).and(page.locator('[data-player-id="' + target + '"]'));
  await expect(corrected).toHaveCount(1);
  await checkProjection();
  const correctionStart = Date.now();
  await page.getByLabel('标注球员').selectOption({label:names[0]});
  await button(page,'点选脚点').click();
  await point(page,1844,1160);
  await save(page);
  await expect(corrected).toHaveAttribute('data-source','manual');
  const correctionMs = Date.now() - correctionStart;
  await checkProjection();
  const after = await signature();
  await button(page,'下一帧').click();
  await expect(overlay).toHaveAttribute('data-frame-id',/:6$/);
  await expect(corrected).toHaveAttribute('data-source','model');
  await checkProjection();
  await seek(page,167);
  await expect.poll(signature).toEqual(after);
  await page.reload();
  await expect(page.getByTestId('tracking-status')).toContainText('跟踪完成');
  await seek(page,167);
  await expect.poll(signature).toEqual(after);
  await checkProjection();
  const reviewed = await read();
  expect(reviewed.tracking.review_rev).toBe(1);
  expect((await read(0)).tracking.frames).toEqual(original.tracking.frames);
  expect(reviewed.candidates).toEqual(original.candidates);
  // At 5.005 s a reviewer can confirm the gray shirt and propagate its candidate binding.
  await seek(page,5005);
  await expect(overlay).toHaveAttribute('data-frame-id',/:150$/);
  const gray = page.getByTestId('tracking-player').nth(3);
  await expect(gray).toHaveAttribute('data-state','observed');
  const frame150 = original.tracking.frames[150];
  const options = original.candidates.filter((c:{frame_id:string}) => c.frame_id === frame150.frame_id);
  const index = options.findIndex((c:{foot_px:number[]}) => Math.hypot(c.foot_px[0]-1801,c.foot_px[1]-807)<12);
  expect(index).toBeGreaterThanOrEqual(0);
  await page.getByText(/^审阅当前帧候选/).click();
  await page.getByRole('button',{name:new RegExp('^当前帧候选 #' + (index+1) + ' ·')}).click();
  await page.getByLabel('标注球员').selectOption({label:names[3]});
  await button(page,'把所选模型脚点绑定到当前球员').click();
  await save(page);
  await expect(gray).toContainText('人工绑定');
  await checkProjection();
  await button(page,'下一帧').click();
  await expect(overlay).toHaveAttribute('data-frame-id',/:151$/);
  await expect(gray).toContainText('人工绑定');
  await checkProjection();
  await page.reload();
  await expect(page.getByTestId('tracking-status')).toContainText('跟踪完成');
  await seek(page,5038);
  await expect(gray).toContainText('人工绑定');
  await checkProjection();
  await seek(page,11412);
  await expect(overlay).toHaveAttribute('data-frame-id',/:342$/);
  await page.getByLabel('标注球员').selectOption({label:names[2]});
  await button(page,'标记不可见').click();
  await save(page);
  const green = page.getByTestId('tracking-player').nth(2);
  await expect(green).toContainText('人工标记');
  await expect(markers(page).and(page.locator('[data-player-id="' + await green.getAttribute('data-player-id') + '"]'))).toHaveCount(0);
  await checkProjection();
  expect((await read()).tracking.review_rev).toBe(3);
  writeFileSync(info.outputPath('run.json'), JSON.stringify({wall_ms:wall, correction_ui_ms:correctionMs,
    diagnostics:original.diagnostics, original:original.tracking, candidates:original.candidates},null,2));
});

test('same Rally 19 frame, four manual pixel points through the page', async ({page}, info) => {
  await enter(page,'Rally 19 后场 · 纯手工对照');
  await seek(page,167);
  const started = Date.now();
  await page.getByLabel('标注球员').selectOption({label:names[0]});
  await button(page,'点选脚点').click();
  for (const [x,y] of [[1844,1160],[1970,1550],[1920,675],[2210,745]]) await point(page,x,y);
  await save(page);
  writeFileSync(info.outputPath('baseline.json'),JSON.stringify({frames:[5],players:4,manual_ui_ms:Date.now()-started}));
});
