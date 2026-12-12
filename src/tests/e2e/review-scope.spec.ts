import { expect, test, type Page } from '@playwright/test';
import { readFileSync } from 'node:fs';
import { openFixture, addRally } from './reviewFixture';

const button = (page:Page, name:string) => page.getByRole('button',{name,exact:true});
const slider = (page:Page) => page.getByRole('slider',{name:'视频时间轴'});
async function download(page:Page, kind:string) {
  const file = page.waitForEvent('download');
  await button(page,'导出 '+kind).click();
  return readFileSync(await (await file).path(),'utf8');
}
async function pin(page:Page) {
  await expect.poll(()=>page.locator('.video-picture video').evaluate((v:HTMLVideoElement)=>v.readyState>=2 && !v.seeking)).toBe(true);
  await button(page,'添加画面标记').click();
  await page.locator('.video-picture').click();
  await expect(button(page,'回到标记帧')).toBeVisible();
}
async function saveNote(page:Page,text:string) {
  await page.locator('#notes textarea').fill(text);
  const sent=page.waitForResponse(r=>r.url().endsWith('/commands') && r.request().postDataJSON()?.type==='annotation.upsert');
  await button(page,'保存批注').click();
  const response=await sent;
  expect(response.status()).toBe(200);
  await expect(page.locator('#notes textarea')).toHaveValue('');
  return response.request().postDataJSON().payload;
}

test('模拟画面批注，末帧保存、重开、编辑、跟随及自由逐帧都保留原帧',async({page,browser},info)=>{
  await openFixture(page,info);
  await pin(page);
  await slider(page).press('End');
  await expect(slider(page)).toHaveValue('2960');
  await expect(page.locator('.video-picture .draw')).toHaveCount(0);
  const saved=await saveNote(page,'原点批注');
  expect(saved.t_ms).toBe(0);
  expect(saved.frame_id).toMatch(/:0$/);
  expect(saved.pixel_norm[0]).toBeCloseTo(.5,2);
  await page.reload();
  await expect(button(page,'下一帧')).toBeEnabled();
  await button(page,'00:00.000 · 原点批注').click();
  await expect(slider(page)).toHaveValue('0');
  await page.locator('#notes').getByRole('button',{name:'编辑'}).click();
  await button(page,'下一帧').click();
  const edited=await saveNote(page,'标记修订');
  expect(edited.frame_id).toBe(saved.frame_id);
  expect(edited.pixel_norm).toEqual(saved.pixel_norm);
  await button(page,'邀请队友').click();
  await expect(page.getByText('仅本机可用',{exact:true})).toBeVisible();
  await page.getByLabel('允许受邀者观看原片').check();
  await button(page,'生成邀请').click();
  const peer=await browser.newPage();
  try {
    await peer.goto(await page.getByLabel('邀请链接').inputValue());
    await button(peer,'加入房间').click();
    await expect(slider(peer)).toBeDisabled();
    await slider(page).press('Home');
    await expect(slider(peer)).toHaveValue('0');
    await pin(peer);
    await slider(page).press('End');
    await expect(slider(peer)).toHaveValue('2960');
    expect((await saveNote(peer,'跟随标记')).t_ms).toBe(0);
    await button(peer,'跟随主控').click();
    await pin(peer);
    await button(peer,'上一帧').click();
    await button(peer,'回到标记帧').click();
    await expect(slider(peer)).toHaveValue('2960');
    await slider(peer).press('Home');
    expect((await saveNote(peer,'自由标记')).t_ms).toBe(2960);
    await expect(page.locator('#notes')).toContainText('自由标记');
    const data=JSON.parse(await download(page,'JSON'));
    expect(data.annotations).toHaveLength(3);
    expect(data.annotations.find((a:{id:string})=>a.id===saved.id)).toMatchObject({rev:2,t_ms:0,frame_index:0});
    expect(await download(page,'HTML')).toContain('标记修订');
  } finally {await peer.close();}
});

test('模拟换边，切到重叠回合后不再导出原方案',async({page},info)=>{
  await openFixture(page,info);
  const first=await addRally(page,0,1200);
  const second=await addRally(page,800,2400);
  await button(page,'00:00.000 – 00:01.200').click();
  await slider(page).fill('800');
  await page.getByLabel('本回合近端球队').selectOption('B');
  await expect(page.getByLabel('本回合近端球队')).toHaveValue('B');
  await button(page,'从当前帧创建').click();
  await expect(page.getByLabel('布置球员')).toContainText('模拟3');
  const court=page.locator('.court-panel .court-template');
  const size=(await court.boundingBox())!;
  await court.click({position:{x:size.width*.5,y:size.height*.75}});
  await expect(page.locator('#branches figure')).toContainText('B 队');
  await button(page,'保存分支').click();
  await expect(page.getByLabel('保存的分支')).toContainText('v1');
  const report=JSON.parse(await download(page,'JSON'));
  expect(report.branch).toMatchObject({rally_id:first,t_ms:800});
  expect(report.tactics.team).toBe('B');
  expect(report.tactics.assumption.union).toBeCloseTo(.6927,2);
  await page.getByLabel('速度 (m/s)',{exact:true}).fill('2');
  await expect(page.locator('#branches')).toContainText('草稿尚未保存');
  expect(JSON.parse(await download(page,'JSON')).branch).toBeNull();
  await button(page,'保存分支').click();
  await expect(page.getByLabel('保存的分支')).toContainText('v2');
  await button(page,'00:00.800 – 00:02.400').click();
  await expect(page.getByLabel('保存的分支')).toHaveCount(0);
  const other=JSON.parse(await download(page,'JSON'));
  expect(other.rally.id).toBe(second);
  expect(other.branch).toBeNull();
  expect(other.tactics).toBeNull();
});

test('示例检查离线后可重试，缺素材仍可新建',async({page})=>{
  let failed=true;
  await page.route('**/api/v1/examples/status',route=>failed ? route.abort() : route.fulfill({json:{
    'rally-19':{ready:false,missing:['missing-study.mp4']},'doubles-review':{ready:false,missing:['missing-4.json']},
  }}));
  await page.goto('/');
  await expect(page.getByRole('alert')).toContainText('无法检查示例');
  failed=false;
  await button(page,'重新检查本机示例').click();
  await page.getByText(/示例素材未就绪/).click();
  await expect(page.locator('.example-entry')).toContainText('missing-4.json');
  await expect(button(page,'体验多回合复盘')).toHaveCount(0);
  await expect(button(page,'体验已分析示例')).toHaveCount(0);
  await page.getByLabel('比赛名称').fill('无示例测试');
  for(let i=1;i<=4;i++)await page.getByLabel('球员 '+i).fill('模拟'+i);
  await button(page,'创建比赛').click();
  await expect(button(page,'导入录像')).toBeEnabled();
});
