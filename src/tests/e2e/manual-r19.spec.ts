import { expect, test, type Page } from '@playwright/test';
import { createHash } from 'node:crypto';
import { existsSync, readFileSync } from 'node:fs';
import { addRally } from './reviewFixture';

const film = 'src/tests/vision/local-data/drone-study/BD12-r19-alt.mp4';
const hash = '5e43846bb1b7af567bf16b2adae2283926810cb9f7ce92821b3f05b6553121c6';
const button = (p:Page,name:string) => p.getByRole('button',{name,exact:true});

// Source display indices and PTS from the R19 study. Estimated by visual inspection
// at 1280x720, in roster order. Occluded or uncertain contacts are never projected.
const readings = [
  [48,1602, [[619,376],[659,511],null,[736,246]]],
  [112,3738, [[621,393],[460,526],null,null]],
  [175,5840, [null,[666,444],[549,207],[666,254]]],
  [259,8642, [null,[660,583],[567,242],null]],
  [324,10812,[null,[683,470],null,[658,256]]],
] as const;

test('授权 BD12 原片，五个手读时刻、双会话补位和离线卡片重开', async ({page,browser,request},info)=>{
  test.skip(!existsSync(film) || process.env.COURTVISION_R19_E2E==='1','需要 BD12 R19 授权后场原片与关闭视觉的工作台');
  test.setTimeout(180_000);
  expect(createHash('sha256').update(readFileSync(film)).digest('hex')).toBe(hash);
  const features=(await (await request.get('/api/v1/health')).json()).features;
  expect(features).toMatchObject({vision:false,fusion:false,studio:false});
  if(process.env.FLIGHT_ENABLED==='false')expect(features.flight).toBe(false);
  if(process.env.BALL_TRACK_ENABLED==='false')expect(features.ball_track).toBe(false);
  await page.goto('/');
  await page.getByLabel('比赛名称').fill('BD12 · 实拍手读排练');
  const roster=['近白','近蓝','远绿','远灰'];
  for(const [i,name] of roster.entries())await page.getByLabel('球员 '+(i+1)).fill(name);
  await button(page,'创建比赛').click();
  await button(page,'导入录像').click();
  await page.getByLabel('录像文件').setInputFiles(film);
  await page.getByLabel('素材来源').fill('Ding 等 · BD12 R19 后场研究录像');
  await page.getByLabel('授权范围').fill('研究素材，仅限本地非商业技术复核');
  await page.getByLabel('我已获准在 CourtVision 导入和使用此录像').check();
  await button(page,'确认导入').click();
  await expect(button(page,'下一帧')).toBeEnabled({timeout:90000});
  await addRally(page,1602,11745);
  await button(page,'00:01.602 – 00:11.745').click();
  const picture=page.locator('.video-picture');
  const size=(await picture.boundingBox())!;
  const click=(x:number,y:number)=>picture.click({position:{x:x*size.width/1280,y:y*size.height/720}});
  // Re-read the six line intersections at 1920x1080 on display index 48.
  // The seven separate check intersections remain fixed from the prior audit.
  const geometry=JSON.parse(readFileSync('src/apps/server/rally19-calibration.json','utf8'));
  await button(page,'开始采点').click();
  const fit=[[214,991],[1686,978],[559,540],[1357,538],[748,297],[1175,296]];
  for(const [i,[x,y]] of fit.entries()){
    await page.getByLabel('球场线交点').selectOption(String([0,1,4,5,2,3][i]));
    await click(x*2/3,y*2/3);
  }
  await page.getByLabel('采点用途').selectOption('check');
  for(const [slot,i] of [[12,0],[13,1],[10,2],[14,9],[15,10],[6,13],[7,14]]){
    const [x,y]=geometry.check_points[i].pixel;
    await page.getByLabel('球场线交点').selectOption(String(slot));
    await click(x/3,y/3);
  }
  const checked=page.waitForResponse(r=>r.url().endsWith('/calibration')&&r.request().method()==='POST');
  await button(page,'验证标定').click();
  const calibration=await (await checked).json();
  expect(calibration.state).toBe('ACCEPTED');
  expect(calibration.p95_m).toBeLessThanOrEqual(.4);
  for(const [index,ms,points] of readings){
    await page.getByLabel('视频时间轴').fill(String(ms));
    await expect(page.locator('.timeline')).toContainText('帧 '+(index+1)+' / 380');
    await expect.poll(()=>picture.locator('video').evaluate((v:HTMLVideoElement)=>v.readyState>=2&&!v.seeking)).toBe(true);
    await button(page,'点选脚点').click();
    for(const [i,foot] of points.entries()){
      await page.getByLabel('标注球员').selectOption({index:i});
      if(foot)await click(foot[0],foot[1]);
      else await button(page,'标记不确定').click();
    }
    const sent=page.waitForResponse(r=>r.url().endsWith('/observations')&&r.request().method()==='POST');
    await button(page,'保存脚点').click();
    const rows=await (await sent).json();
    expect(rows).toHaveLength(4);
    expect(rows.every((p:{frame_id:string;source:string})=>p.frame_id.endsWith(':'+index)&&p.source==='manual')).toBe(true);
    await expect(button(page,'保存脚点')).toBeDisabled();
  }
  await button(page,'确认发布轨迹').click();
  await expect(page.locator('#frame-corrections')).toContainText('已发布 v1');
  await button(page,'00:01.602 – 00:11.745').click();
  await button(page,'标拍 M').click();
  await page.getByLabel('击球球员').selectOption({label:'近白'});
  await page.getByLabel('已确认击球者').check();
  await page.getByLabel('复盘备注').fill('发球时搭档守中还是偏向一侧？');
  await button(page,'保存这一拍').click();
  await page.getByText('替代站位推演',{exact:true}).click();
  await page.getByLabel('推演球员').selectOption({label:'近蓝'});
  await page.getByLabel('替代区域').selectOption('mid-right');
  await button(page,'保存替代站位').click();
  const map=page.locator('.shot-court-block figure');
  await expect(map).toContainText('方案 v1');
  await expect(map).toHaveAttribute('data-comparable','true');
  await map.screenshot({path:info.outputPath('r19-coverage.png')});
  await page.getByLabel('我的下场调整').fill('试验方案：发球后先看中路。');
  await button(page,'保存我的调整').click();
  await button(page,'邀请队友').click();
  await page.getByLabel('允许受邀者观看原片').check();
  await button(page,'生成邀请').click();
  const guest=await browser.newPage();
  try {
    await guest.goto(await page.getByLabel('邀请链接').inputValue());
    await button(guest,'加入房间').click();
    await guest.getByText('替代站位推演',{exact:true}).click();
    await guest.getByLabel('已存站位方案').selectOption({index:1});
    await expect(guest.locator('.shot-court-block figure')).toContainText('已发布观测 2 人');
    await guest.getByLabel('我的下场调整').fill('试验方案：我补右侧。');
    await button(guest,'保存我的调整').click();
    await expect(page.locator('.shot-actions')).toContainText('我补右侧');
  } finally {await guest.close();}
  await button(page,'邀请队友').click();
  await page.getByLabel('保存的分支').selectOption({index:1});
  await button(page,'查看分析').click();
  await expect(page.locator('#report')).toContainText('A 队当前帧搭档间距');
  const file=page.waitForEvent('download');
  await button(page,'导出 JSON').click();
  const data=JSON.parse(readFileSync(await (await file).path(),'utf8'));
  expect(data.mode).toBe('manual');
  expect(data.tactics.difference.gained).toBeGreaterThan(0);
  expect(data.tactics.difference.lost).toBeGreaterThan(0);
  expect(data.shots[0].actions).toHaveLength(2);
  expect(data.players.every((p:{distance_m:number|null})=>p.distance_m===null)).toBe(true);
  expect(data.coverage.measured).toBe(readings.flatMap(row=>row[2]).filter(Boolean).length);
  const exported=page.waitForEvent('download');
  await button(page,'导出搭档复盘卡').click();
  const card=await exported;
  await card.saveAs(info.outputPath('partner-card.html'));
  const html=readFileSync(await card.path(),'utf8');
  expect(html).toContain('先看中路');
  expect(html).toContain('我补右侧');
  expect(html).toContain('观测站位 2 人');
  console.log('R19-REHEARSAL',JSON.stringify({features,p95_m:calibration.p95_m,coverage:data.coverage,
    spacing:data.partner_spacing.find((p:{team:string;t_ms:number})=>p.team==='A'&&p.t_ms===1602),tactics:data.tactics}));
  await page.reload();
  await page.getByRole('button',{name:/回跳原片/}).first().click();
  await expect(page.locator('.timeline')).toContainText('帧 49 / 380');
  await expect(page.locator('.shot-actions')).toContainText('我补右侧');
});
