import { expect, test, type Page } from '@playwright/test';
import { existsSync, readFileSync } from 'node:fs';

const film = 'src/tests/vision/local-data/drone-study/BD12-four-rallies.mp4';
const button = (page: Page, name: string) => page.getByRole('button', {name, exact: true});
const timeline = (page: Page) => page.getByRole('navigation', {name:'逐拍时间线'}).getByRole('button');
const results = (page: Page) => page.getByRole('region', {name:'相似片段结果'});
const action = '对手从中场出手时，前场队友喊“我封网”，后场搭档先守中路。';

async function importMatch(page:Page, video:string, players:string[], source:string, rights:string) {
  await page.goto('/');
  await page.getByLabel('比赛名称').fill('本地授权的多回合复盘');
  for(const [index,name] of players.entries()) await page.getByLabel('球员 '+(index+1)).fill(name);
  await button(page,'创建比赛').click();
  await button(page,'导入录像').click();
  await page.getByLabel('录像文件').setInputFiles(video);
  await page.getByLabel('素材来源').fill(source);
  await page.getByLabel('授权范围').fill(rights);
  await page.getByLabel('我已获准在 CourtVision 导入和使用此录像').check();
  await button(page,'确认导入').click();
  await expect(button(page,'下一帧')).toBeEnabled({timeout:90000});
}

async function saveRally(page:Page, start:number, end:number) {
  await page.getByLabel('开始 (ms)',{exact:true}).fill(String(start));
  await page.getByLabel('结束 (ms)',{exact:true}).fill(String(end));
  await button(page,'保存回合').click();
  await expect(page.getByLabel('开始 (ms)',{exact:true})).toHaveValue('');
}

test('首页四回合真片，分区检索、攻守对照、分支与可追溯结论', async ({page, browser}, info) => {
  test.skip(!existsSync(film), 'Prepare the authorized BD12 four-rally recording first');
  await page.goto('/');
  await button(page,'体验多回合复盘').click();
  await expect(timeline(page)).toHaveCount(4);
  await timeline(page).nth(1).click();
  const panel = page.locator('#shot-review');
  await expect(panel).toContainText('近队未救回');
  await button(page,'检索相似片段').click();
  await expect(results(page).locator('article')).toHaveCount(3);
  const saved = results(page).locator('article').filter({hasText:'成功救回'});
  await expect(saved).toContainText('击球者均位于中场');
  await saved.getByRole('button', {name:'并排回看'}).click();
  const pair = page.locator('.shot-compare');
  await expect(pair).toContainText('丢分');
  await expect(pair).toContainText('成功救回');
  await expect.poll(() => pair.locator('video').evaluateAll(nodes =>
    nodes.every(n => (n as HTMLVideoElement).readyState >= 2 && !(n as HTMLVideoElement).seeking))).toBe(true);
  const times = await pair.locator('video').evaluateAll(nodes => nodes.map(n => (n as HTMLVideoElement).currentTime));
  expect(times[0]).toBeCloseTo(4.404 + 133/30, 1);
  expect(times[1]).toBeCloseTo(4.404 + 5.797 + 87/30, 1);
  await pair.screenshot({path:info.outputPath('r10-r12.png')});
  await button(page,'播放对照').click();
  await expect.poll(() => pair.locator('video').evaluateAll(nodes =>
    nodes.every(n => !(n as HTMLVideoElement).paused))).toBe(true);
  await page.getByRole('button',{name:/定位当前拍原片/}).click();
  const ball = page.getByRole('button',{name:/查看人工球点/});
  await expect(ball).toHaveCount(9);
  await ball.first().click();
  await expect(page.getByLabel('原片人工球点')).toBeVisible();
  await button(page,'回到这一拍').click();
  await expect(page.getByLabel('原片人工球点')).toHaveCount(0);
  await page.getByText('替代站位推演',{exact:true}).click();
  await page.getByLabel('推演球员').selectOption({label:'近端白衣'});
  await page.getByLabel('替代区域').selectOption('back-center');
  await button(page,'保存替代站位').click();
  await expect(page.getByLabel('已存站位方案')).toContainText('方案 1');
  await button(page,'编辑这一拍').click();
  await page.getByLabel('下次调整').fill(action);
  await button(page,'保存这一拍').click();
  await expect(panel).toContainText(action);
  await page.reload();
  await page.getByRole('button',{name:/回跳原片/}).first().click();
  await expect(panel).toContainText('近队未救回');
  await expect(page.locator('.workspace-grid')).toContainText('帧 266 / 1007');
  await button(page,'邀请队友').click();
  await page.getByLabel('允许受邀者观看原片').check();
  await button(page,'生成邀请').click();
  const peer=await browser.newPage();
  try {
    await peer.goto(await page.getByLabel('邀请链接').inputValue());
    await peer.getByRole('button',{name:'加入房间',exact:true}).last().click();
    await timeline(peer).nth(1).click();
    await peer.getByLabel('我的下场调整').fill('我封网时喊一声，搭档留在中后场。');
    await button(peer,'保存我的调整').click();
    await expect(page.locator('.shot-actions')).toContainText('我封网时喊一声');
    await peer.reload();
    await peer.getByRole('button',{name:/回跳原片/}).last().click();
    await expect(peer.locator('.workspace-grid')).toContainText('帧 266 / 1007');
  } finally { await peer.close(); }
  await page.getByLabel('我的下场调整').fill('试验方案：听到搭档喊封网后，我先守中后场。');
  await button(page,'保存我的调整').click();
  await expect(page.locator('.shot-actions')).toContainText('听到搭档喊封网');
  await button(page,'检索相似片段').click();
  await expect(results(page).locator('article')).toHaveCount(3);
  await saved.getByRole('button',{name:'并排回看'}).click();
  const exported=page.waitForEvent('download');
  await button(page,'导出搭档复盘卡').click();
  const card=await exported;
  await card.saveAs(info.outputPath('doubles-card.html'));
  const body=readFileSync(await card.path(),'utf8');
  for(const text of ['我封网时喊一声','听到搭档喊封网','丢分','成功救回','纯战术示意'])expect(body).toContain(text);
  expect(body).not.toContain('近白守前，近蓝偏左靠后');
  await page.getByLabel('双人站位分区').check();
  await button(page,'检索相似片段').click();
  await expect(results(page)).toContainText('当前拍缺少证据');
  await button(page,'查看分析').click();
  const reportShot = page.getByTestId('report-shot').filter({hasText:action});
  await expect(reportShot).toContainText('我封网时喊一声');
  await reportShot.getByRole('button',{name:'打开逐拍卡'}).click();
  await expect(page.locator('.workspace-grid')).toContainText('帧 266 / 1007');
});

test('从自己的授权录像手工切回合、标待确认的击球、补证据并重查', async ({page}) => {
  test.skip(!existsSync(film), 'Prepare the authorized BD12 four-rally recording first');
  await importMatch(page,film,[1,2,3,4].map(i=>'试用球员'+i),'Ding 等 BD12 四个后场研究片段','作者公开研究数据，本地非商业测试');
  await saveRally(page,0,4300);
  await saveRally(page,4500,10000);
  for(const ms of [2035,8842]){
    await page.getByLabel('视频时间轴').fill(String(ms));
    await button(page,'标记当前帧为击球').click();
    await page.getByLabel('击球球员').selectOption({label:'试用球员4'});
    if(ms===2035) await page.getByLabel('已确认击球者').check();
    await page.getByText('人工标注四人分区',{exact:true}).click();
    await page.getByLabel('试用球员4站位').selectOption('mid-left');
    await button(page,'保存这一拍').click();
    await expect(page.locator('.shot-editor')).toHaveCount(0);
  }
  await timeline(page).first().click();
  await button(page,'检索相似片段').click();
  await expect(results(page)).toContainText('证据不足');
  await timeline(page).nth(1).click();
  await button(page,'编辑这一拍').click();
  await page.getByLabel('已确认击球者').check();
  await button(page,'保存这一拍').click();
  await expect(page.locator('.shot-editor')).toHaveCount(0);
  await timeline(page).first().click();
  await button(page,'检索相似片段').click();
  await expect(results(page).locator('article')).toHaveCount(1);
  await page.reload();
  await expect(timeline(page)).toHaveCount(2);
});

test('伯尔尼连续原片，按己方两次发球找回合、对照原片并保存补位建议', async ({page}) => {
  const original='local-data/shot-review/holdout/bern.webm';
  test.skip(!existsSync(original),'See SHOT-SECOND-SOURCE.md for the authorized continuous recording');
  await importMatch(page, original, ['深紫衣','蓝袖浅短裤','蓝衣深短裤','浅绿衣'],
    'Hyruspex · Badmington Competition EuroGames 2 2023 in Wankdork, Bern · Wikimedia Commons',
    'CC BY-SA 4.0 · https://creativecommons.org/licenses/by-sa/4.0/ · 完整原档本地复盘');
  // Non-square pixels. Overlay clicks and markings use encoded pixels on the displayed picture.
  await expect.poll(()=>page.locator('.video-picture').evaluate(el=>{
    const box=el.getBoundingClientRect(),video=el.querySelector('video')!;
    return Math.abs(box.width/box.height-video.videoWidth/video.videoHeight);
  })).toBeLessThan(.015);
  for(const [start,end,ms,frame] of [[17667,22533,17867,536],[34533,36700,34733,1042]]){
    await saveRally(page,start,end);
    await page.getByLabel('视频时间轴').fill(String(ms));
    await expect(page.locator('.workspace-grid')).toContainText('帧 '+frame+' / 2904');
    await button(page,'标记当前帧为击球').click();
    await page.getByLabel('击球球员').selectOption({label:'深紫衣'});
    await page.getByLabel('已确认击球者').check();
    await page.getByLabel('球路',{exact:true}).fill('发球');
    await button(page,'保存这一拍').click();
    await expect(page.locator('.shot-editor')).toHaveCount(0);
  }
  await timeline(page).first().click();
  await button(page,'检索相似片段').click();
  await expect(results(page)).toContainText('当前拍缺少证据');
  await page.getByLabel('击球者前中后场').uncheck();
  await button(page,'检索相似片段').click();
  await expect(results(page).locator('article')).toHaveCount(1);
  await results(page).getByRole('button',{name:'并排回看'}).click();
  await expect.poll(()=>page.getByLabel('相似拍原片').evaluate((v:HTMLVideoElement)=>v.currentTime)).toBeCloseTo(34.736,2);
  await button(page,'播放对照').click();
  await expect.poll(()=>page.getByLabel('当前拍原片').evaluate((v:HTMLVideoElement)=>!v.paused)).toBe(true);
  await page.getByRole('button',{name:/定位相似拍原片/}).click();
  await page.getByText('替代站位推演',{exact:true}).click();
  await page.getByLabel('推演球员').selectOption({label:'蓝袖浅短裤'});
  await page.getByLabel('替代区域').selectOption('back-center');
  await button(page,'保存替代站位').click();
  await expect(page.getByLabel('已存站位方案')).toContainText('方案 1');
  await page.getByLabel('我的下场调整').fill('发球后提示同伴准备后场第二拍。');
  await button(page,'保存我的调整').click();
  await expect(page.locator('.shot-actions')).toContainText('后场第二拍');
  // On a cold refresh, action cards can arrive before the presentation-frame table.
  let releasePts!:()=>void;
  const ptsGate=new Promise<void>(resolve=>{releasePts=resolve;});
  await page.route('**/pts',async route=>{await ptsGate;await route.continue();});
  await page.reload();
  try { await page.getByRole('button',{name:/回跳原片/}).click(); }
  finally { releasePts(); }
  await expect(page.locator('.workspace-grid')).toContainText('帧 1042 / 2904');
});
