import { expect, test, type Page } from '@playwright/test';
import { existsSync, readFileSync } from 'node:fs';

const bundlePath='local-data/wfbar-ball/r10-ball.json';
const film='src/tests/vision/local-data/drone-study/BD12-r10-alt.mp4';
const b=(p:Page,name:string)=>p.getByRole('button',{name,exact:true});
const current=(p:Page)=>p.getByTestId('ball-track-current');
const overlay=(p:Page)=>p.getByTestId('ball-track-overlay');
interface Bundle {
  source:{sha256:string;pts:number[];time_base_num:number;time_base_den:number};
  results:{frame_id:number;track:{visible:number;score:number;ball_xy:number[]}}[];
}
function getBundle():Bundle {
  return JSON.parse(readFileSync(bundlePath,'utf8'));
}
async function seek(page:Page,index:number,bundle:Bundle) {
  const s=bundle.source;
  const seconds=(s.pts[index]-s.pts[0])*s.time_base_num/s.time_base_den;
  await page.getByLabel('视频时间轴').fill(String(Math.round(seconds*1000)));
  await expect(current(page)).toHaveAttribute('data-frame-index',String(index));
  await page.locator('.video-picture video').scrollIntoViewIfNeeded();
  await page.waitForFunction(t=>{
    const v=document.querySelector<HTMLVideoElement>('.video-picture video');
    return v && !v.seeking && v.readyState>=2 && Math.abs(v.currentTime-t)<.002;
  },seconds);
}

async function decodedPicture(page:Page) {
  return page.locator('video').first().evaluate((v:HTMLVideoElement)=>{
    const canvas=document.createElement('canvas');
    canvas.width=64;canvas.height=36;
    const ctx=canvas.getContext('2d')!;
    ctx.drawImage(v,0,0,64,36);
    const p=ctx.getImageData(0,0,64,36).data;
    if(!p.some((value,i)=>i%4!==3 && value>100))throw Error('未解码出原片球场画面');
    return canvas.toDataURL();
  });
}

test('R10 真片正常上传、导入二维候选、缺帧断线和暂停修订', async({page},info)=>{
  test.skip(!existsSync(film) || !existsSync(bundlePath),'Requires the real R10 ball-only inference bundle and study video');
  const bundle=getBundle();
  await page.goto('/');
  await page.getByLabel('比赛名称').fill('Rally 10 羽球原片验收');
  for(const [i,name] of ['近白','近蓝','远绿','远灰'].entries()) await page.getByLabel('球员 '+(i+1)).fill(name);
  await b(page,'创建比赛').click();
  await b(page,'导入录像').click();
  await page.getByLabel('录像文件').setInputFiles(film);
  await page.getByLabel('素材来源').fill('Ding 等，BD12 原始后场 Rally 10');
  await page.getByLabel('授权范围').fill('作者公开研究素材，本地非商业评估');
  await page.getByLabel('我已获准在 CourtVision 导入和使用此录像').check();
  await b(page,'确认导入').click();
  await expect(b(page,'下一帧')).toBeEnabled({timeout:90000});
  await page.getByLabel('本地球轨迹 JSON').setInputFiles(bundlePath);
  await b(page,'导入球轨迹').click();
  await expect(current(page)).toBeVisible();
  await seek(page,52,bundle);
  await expect(current(page)).toHaveText(/模型未检出/);
  await expect(page.locator('.cf-status')).toContainText('本帧模型未检出');
  await expect(page.locator('.cf-plan')).toHaveCount(0);
  await expect(overlay(page)).toHaveCount(0);
  await seek(page,53,bundle);
  await expect(page.locator('.cf-plan')).toHaveAttribute('data-shot','1');
  await expect(page.locator('.cf-status')).toContainText('端点估算 · 人工读片');
  await expect(overlay(page).locator('circle')).toHaveCount(1);
  await expect(overlay(page).locator('circle')).toHaveCSS('stroke','rgb(241, 191, 88)');
  await expect(overlay(page).locator('circle')).not.toHaveCSS('stroke-dasharray','none');
  await expect(overlay(page).locator('polyline')).toHaveCount(0);
  await seek(page,54,bundle);
  await expect(overlay(page).locator('polyline')).toHaveCount(1);
  await b(page,'播放').click();
  await expect(b(page,'更正当前帧球点')).toBeDisabled();
  await b(page,'暂停').click();
  await seek(page,146,bundle);
  const candidate=bundle.results.find(r=>r.frame_id===146)!.track.ball_xy;
  await expect(page.locator('.cf-status')).toContainText('估计落地后');
  await expect(page.locator('.cf-status')).toContainText('本帧有二维模型候选');
  await expect(page.locator('.cf-plan')).toHaveCount(0);
  const originalPicture=await decodedPicture(page);
  await expect(overlay(page).locator('circle')).toHaveAttribute('cx', String(candidate[0]));
  await page.locator('.video-picture').screenshot({path:info.outputPath('R10-model-frame-146.png')});
  await b(page,'更正当前帧球点').click();
  const pick=page.getByLabel('在录像上更正球点');
  const box=(await pick.boundingBox())!;
  await pick.click({position:{x:1906/3840*box.width,y:1274/2160*box.height}});
  await expect(current(page)).toHaveAttribute('data-source','manual');
  await expect(page.locator('.cf-status')).toContainText('本帧有人工二维球点');
  await expect(overlay(page).locator('circle')).toHaveCSS('stroke','rgb(245, 245, 238)');
  await expect(overlay(page).locator('circle')).toHaveCSS('stroke-dasharray','none');
  const x=Number(await overlay(page).locator('circle').getAttribute('cx'));
  const y=Number(await overlay(page).locator('circle').getAttribute('cy'));
  expect(Math.abs(x-1906)).toBeLessThan(8);
  expect(Math.abs(y-1274)).toBeLessThan(8);
  await expect(current(page)).toContainText('原始候选');
  await b(page,'仅看人工球点').click();
  await expect(overlay(page)).toHaveCount(0);
  await expect(page.getByLabel('人工更正球点',{exact:true})).toBeVisible();
  await b(page,'显示辅助球轨迹').click();
  await page.reload();
  await seek(page,146,bundle);
  await expect(overlay(page).locator('circle')).toHaveAttribute('cx',String(x));
  await expect(overlay(page).locator('circle')).toHaveAttribute('cy',String(y));
  expect(await decodedPicture(page)).toBe(originalPicture);
  await page.locator('.video-picture').screenshot({path:info.outputPath('R10-corrected-frame-146.png')});
  await b(page,'标记当前帧不可见').click();
  await expect(page.locator('.cf-status')).toContainText('本帧人工标记不可见');
  await expect(overlay(page)).toHaveCount(0);
  await seek(page,147,bundle);
  await expect(overlay(page).locator('polyline')).toHaveCount(0);
  await seek(page,146,bundle);
  await b(page,'还原当前帧模型结果').click();
  await expect(overlay(page).locator('circle')).toHaveAttribute('cx',String(candidate[0]));
});

test('四回合示例按原片哈希和源 PTS 载入 Rally 10，样例副本隔离',async({page})=>{
  test.skip(!existsSync(bundlePath) || !existsSync('src/tests/vision/local-data/drone-study/BD12-four-rallies.mp4'),
    'Requires locally prepared multi-rally example and the real WFBARNet bundle');
  const bundle=getBundle();
  await page.goto('/');
  await b(page,'体验多回合复盘').click();
  const response=page.waitForResponse(r=>r.url().endsWith('/ball-track/example') && r.ok());
  await b(page,'载入 Rally 10 离线球路').click();
  const {track}=await (await response).json();
  expect(track.source_sha256).toBe(bundle.source.sha256);
  expect(track.rows).toHaveLength(174);
  expect(track.rows[0].frame_index).toBe(132);
  expect(track.rows[146].source_pts).toBe(bundle.source.pts[146]);
  await expect(overlay(page)).toHaveCount(0);
  await b(page,'跳到可见段').click();
  await expect(current(page)).toHaveAttribute('data-frame-index','132');
  await expect(overlay(page).locator('polyline')).toHaveCount(0);
  await page.getByText('球路来源与版本',{exact:true}).click();
  await expect(page.getByText('原片第 1 帧 · PTS 0 × 1/600',{exact:true})).toBeVisible();
  await page.getByRole('navigation',{name:'逐拍时间线'}).getByRole('button').nth(1).click();
  await page.getByRole('button',{name:/查看人工球点/}).nth(1).click();
  await expect(page.getByLabel('原片人工球点')).toBeVisible();
  await expect(current(page)).toHaveAttribute('data-source','shot');
  await expect(overlay(page)).toHaveCount(0);
  const downloaded=page.waitForEvent('download');
  await b(page,'导出本拍记录').click();
  const exportPath=await (await downloaded).path();
  const record=JSON.parse(readFileSync(exportPath!,'utf8')).shot;
  expect(record.ball_track_evidence.source_sha256).toBe(bundle.source.sha256);
  expect(record.ball_track_evidence.source_time_base_den).toBe(bundle.source.time_base_den);
  expect(record.ball_track_evidence.frame.source_index).toBe(133);
  expect(record.ball_track_evidence.frame.source_pts).toBe(bundle.source.pts[133]);
  expect(record.ball_evidence).toHaveLength(9);
  await b(page,'房间列表').click();
  await b(page,'体验多回合复盘').click();
  await expect(b(page,'载入 Rally 10 离线球路')).toBeVisible();
  await expect(current(page)).toHaveCount(0);
});
