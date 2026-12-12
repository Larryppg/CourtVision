/**
 * Local R10 blinded frame-selection timing. Run from the CourtVision project root.
 * node src/tests/e2e/ball_timing.mjs --help
 */
import { chromium, expect } from '@playwright/test';
import { createInterface } from 'node:readline/promises';
import { stdin, stdout } from 'node:process';
import { mkdirSync, appendFileSync, writeFileSync, existsSync, readFileSync } from 'node:fs';
import { resolve, join } from 'node:path';
import { createHash, randomUUID } from 'node:crypto';
import { parseArgs } from 'node:util';

const {values:opt}=parseArgs({options:{
  bundle:{type:'string',default:'local-data/wfbar-ball/r10-ball.json'},url:{type:'string',default:'http://127.0.0.1:5173'},operator:{type:'string',default:'human'},
  tasks:{type:'string',default:'A:manual,B:assisted'},help:{type:'boolean'},headed:{type:'boolean'}
}});
if(opt.help){
  console.log('用法: node src/tests/e2e/ball_timing.mjs --bundle <R10.json> --operator human|agent --tasks A:manual,B:assisted [--url http://127.0.0.1:5173] [--headed]');
  console.log('第二名独立操作者用 A:assisted,B:manual。每个房间从窗口起点开始，选最接近指定挥拍触球的原帧。');
  console.log('真人在普通浏览器操作并点击「标记当前帧为击球」→「保存这一拍」。Agent 经终端输入 a/d、整数原帧索引（从0开始）、view、save。两种模式均在成功保存时停止。');
  process.exit(0);
}
const windows={
  A:{from:900,to:2300,prompt:'在 0.9–2.3 秒窗口，选择最接近近方蓝衣第一次挥拍触球的帧。'},
  B:{from:3100,to:4000,prompt:'在 3.1–4.0 秒窗口，选择最接近近方白衣向右侧挥拍触球的帧。'}
};
const tasks=opt.tasks.split(',').map(s=>{
  if(!/^[AB]:(manual|assisted)$/.test(s))throw Error('非法任务 '+s);
  const [key,mode]=s.split(':');return {key,mode,...windows[key]};
});
if(new Set(tasks.map(t=>t.key)).size!==tasks.length)throw Error('同一操作者不能重复窗口；交叉条件请另用独立操作者。');
if(!['human','agent'].includes(opt.operator))throw Error('operator 须为 human 或 agent');
if(!opt.bundle || !existsSync(opt.bundle))throw Error('请用 --bundle 指定已有 R10 模型包');
if(!['localhost','127.0.0.1','[::1]'].includes(new URL(opt.url).hostname))throw Error('仅支持本地测试地址');
const film=resolve('src/tests/vision/local-data/drone-study/BD12-r10-alt.mp4');
const bundle=resolve(opt.bundle);
const digest=f=>createHash('sha256').update(readFileSync(f)).digest('hex');
const dir=resolve('local-data/wfbar-ball/trials',Date.now()+'-'+randomUUID().slice(0,8));
mkdirSync(dir,{recursive:true});
const protocol={operator:opt.operator,tasks,film_sha256:digest(film),bundle_sha256:digest(bundle),index_base:0,
  start:'after preparation, explicit start command, before first operator picture',stop:'successful PUT /shots/{id} response',
  instructions:'在给定窗口独立选取最接近指定挥拍触球的原帧；不查看参考标注或其他操作者结果。保存一拍即结束。',clock:'Node performance.now; elapsed includes inspection, navigation and save'};
writeFileSync(join(dir,'protocol.json'),JSON.stringify(protocol,null,2));
console.log('本地记录目录 '+dir);
const rl=createInterface({input:stdin,output:stdout});
const browser=await chromium.launch({headless:opt.operator==='agent' && !opt.headed,executablePath:process.env.COURTVISION_CHROMIUM_PATH||undefined});
const btn=(p,name)=>p.getByRole('button',{name,exact:true});
const used=new Set();
async function run(task) {
  const ctx=await browser.newContext({viewport:{width:1440,height:1000}});
  const p=await ctx.newPage();
  p.setDefaultTimeout(20000);
  await p.goto(opt.url);
  const conceal=await p.addStyleTag({content:'body::after{content:"正在准备独立试验房间";position:fixed;inset:0;background:#10181d;color:white;display:grid;place-items:center;z-index:2147483647;pointer-events:none}'});
  await p.getByLabel('比赛名称').fill('R10 盲读 '+randomUUID().slice(0,8));
  for(const [i,name] of ['近方白衣','近方蓝衣','远方绿衣','远方白衣'].entries())await p.getByLabel('球员 '+(i+1)).fill(name);
  await btn(p,'创建比赛').click();
  await btn(p,'导入录像').click();
  await p.getByLabel('录像文件').setInputFiles(film);
  await p.getByLabel('素材来源').fill('Ding 等 · Drone_BD_ControlArea · BD12 Rally 10 后场');
  await p.getByLabel('授权范围').fill('作者公开研究素材，本地非商业技术验证');
  await p.getByLabel('我已获准在 CourtVision 导入和使用此录像').check();
  const ptsResponse=p.waitForResponse(r=>/\/media\/[^/]+\/pts$/.test(new URL(r.url()).pathname) && r.ok(),{timeout:120000});
  await btn(p,'确认导入').click();
  const {frames}=await (await ptsResponse).json();
  await expect(btn(p,'下一帧')).toBeEnabled({timeout:90000});
  const slider=p.getByLabel('视频时间轴');
  await p.getByLabel('开始 (ms)',{exact:true}).fill('0');
  await p.getByLabel('结束 (ms)',{exact:true}).fill(await slider.getAttribute('max'));
  await btn(p,'保存回合').click();
  await expect(p.getByLabel('开始 (ms)',{exact:true})).toHaveValue('');
  await p.getByLabel('本地球轨迹 JSON').setInputFiles(bundle);
  await btn(p,'导入球轨迹').click();
  await expect(btn(p,'仅看人工球点')).toBeVisible({timeout:90000});
  if(task.mode==='manual')await btn(p,'仅看人工球点').click();
  const range=frames.filter(f=>f.t_ms>=task.from && f.t_ms<=task.to);
  if(!range.length)throw Error('PTS 表与任务窗口不符');
  const caption=p.getByText(/^帧 \d+ \/ \d+ · PTS /);
  const pic=p.locator('.video-picture');
  async function go(f) {
    await slider.fill(String(f.t_ms));
    await expect(caption).toContainText('帧 '+(f.frame_index+1)+' /');
    await p.waitForFunction(()=>{const v=document.querySelector('.video-picture video');return v && !v.seeking && v.readyState>=2;});
    await pic.scrollIntoViewIfNeeded();
  }
  await go(range[0]);
  await expect(p.getByRole('navigation',{name:'逐拍时间线'})).toHaveCount(0);
  const log=(type,fields={})=>appendFileSync(join(dir,task.key+'.jsonl'),JSON.stringify({type,...fields})+'\n');
  console.log(task.prompt+' '+task.mode+'。有效原帧索引 '+range[0].frame_index+'–'+range.at(-1).frame_index+'。禁止查看参考结果。');
  await rl.question('独立操作者准备好后按 Enter 开始计时。');
  await p.evaluate(()=>{
    window.ballTrial={candidateSeen:false,modelTurnedOn:false,modelTurnedOff:false,views:[]};
    const begin=performance.now();
    const check=()=>{
      const svg=document.querySelector('[data-testid="ball-track-overlay"][data-source="model"]');
      if(svg){const r=svg.getBoundingClientRect();if(r.bottom>0 && r.top<innerHeight && svg.checkVisibility())window.ballTrial.candidateSeen=true;}
      const visible=!!document.querySelector('[data-testid="ball-track-current"]');
      if(visible)window.ballTrial.modelTurnedOn=true;else window.ballTrial.modelTurnedOff=true;
      const caption=document.querySelector('.video-controls')?.parentElement ?? document.querySelector('.video-panel');
      const match=caption?.textContent.match(/帧 (\d+) \/ \d+ · PTS (\d+)/);
      if(match && window.ballTrial.views.at(-1)?.frame_index!==Number(match[1])-1){
        window.ballTrial.views.push({frame_index:Number(match[1])-1,pts:Number(match[2]),elapsed_ms:performance.now()-begin});
      }
    };
    window.ballTrial.observer=new MutationObserver(check);
    window.ballTrial.observer.observe(document.body,{childList:true,attributes:true,subtree:true});
    window.addEventListener('scroll',check,{passive:true});requestAnimationFrame(check);
  });
  const start=performance.now();
  const success=p.waitForResponse(r=>r.request().method()==='PUT' && /\/shots\/[^/]+$/.test(new URL(r.url()).pathname) && r.ok(),{timeout:0})
    .then(async r=>({elapsed_ms:performance.now()-start,shot:await r.json()}));
  await conceal.evaluate(s=>s.remove());
  await p.bringToFront();
  log('started',{window:task.key,mode:task.mode,start_frame:range[0].frame_index,start_pts:range[0].pts});
  if(opt.operator==='agent'){
    let current=range[0],serial=0;
    async function view() {
      const name=task.key+'-'+String(++serial).padStart(3,'0')+'-frame-'+current.frame_index+'.png';
      await pic.screenshot({path:join(dir,name)});
      const candidate=await p.getByTestId('ball-track-overlay').count()>0;
      log('view',{elapsed_ms:performance.now()-start,frame_index:current.frame_index,pts:current.pts,candidate,png:name});
      console.log(join(dir,name));
    }
    await view();
    for(;;){
      const cmd=(await rl.question('a/d、原帧索引、view 或 save > ')).trim();
      if(cmd==='save'){await btn(p,'标记当前帧为击球').click();await btn(p,'保存这一拍').click();break;}
      if(cmd==='view'){await view();continue;}
      const index=cmd==='d'?current.frame_index+1:cmd==='a'?current.frame_index-1:/^\d+$/.test(cmd)?Number(cmd):NaN;
      const next=range.find(f=>f.frame_index===index);
      if(!next){console.log('请输入窗口内的零基索引。');continue;}
      await go(next);current=next;await view();
    }
  }
  const {elapsed_ms,shot}=await success;
  const observed=await p.evaluate(()=>{const {candidateSeen,modelTurnedOn,modelTurnedOff,views}=window.ballTrial;return {candidateSeen,modelTurnedOn,modelTurnedOff,views};});
  log('displayed_frames',{frames:observed.views});
  if(used.has(shot.media_id))throw Error('试验房间没有独立创建');
  used.add(shot.media_id);
  const result={window:task.key,mode:task.mode,operator:opt.operator,start_frame:range[0].frame_index,start_pts:range[0].pts,
    frame_index:shot.frame_index,frame_id:shot.frame_id,media_id:shot.media_id,pts:shot.pts,t_ms:shot.t_ms,time_base:[shot.time_base_num,shot.time_base_den],
    elapsed_ms,within_window:range.some(f=>f.frame_id===shot.frame_id),mode_maintained:task.mode==='manual'?!observed.modelTurnedOn:!observed.modelTurnedOff,
    candidate_seen:observed.candidateSeen,score:'未核对正确性'};
  log('saved',result);writeFileSync(join(dir,task.key+'-result.json'),JSON.stringify(result,null,2));
  console.log('成功保存，结果已记到本地。');
  await ctx.close();
}
try{for(const task of tasks)await run(task);}finally{rl.close();await browser.close();}
