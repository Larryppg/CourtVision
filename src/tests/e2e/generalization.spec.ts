import { test, expect, type Page } from "@playwright/test";
import { readFileSync, writeFileSync } from "node:fs";
import { addRally } from "./reviewFixture";

const button = (p: Page,name:string)=>p.getByRole("button",{name,exact:true});
const root="local-data/gen-1/";
async function upload(page:Page, file:string, source:string) {
  await page.goto("/");
  await expect(button(page,"体验多回合复盘")).toHaveCount(0);
  await page.getByLabel("比赛名称").fill("纯原片 "+source);
  for(let i=1;i<=4;i++)await page.getByLabel("球员 "+i).fill("成员"+i);
  await button(page,"创建比赛").click();
  await button(page,"导入录像").click();
  await page.getByLabel("录像文件").setInputFiles(file);
  await page.getByLabel("素材来源").fill(source);
  await page.getByLabel("授权范围").fill("仅本机非商业研究核验，已核对 GEN-1 来源登记");
  await page.getByLabel("我已获准在 CourtVision 导入和使用此录像").check();
  await button(page,"确认导入").click();
  await expect(button(page,"下一帧")).toBeEnabled({timeout:100000});
  await expect(page.locator("video").first()).toHaveJSProperty("paused",true);
  await expect(page.getByLabel("本地球轨迹 JSON")).toHaveCount(0);
}
test.beforeEach(async ({request})=>{
  expect((await (await request.get("/api/v1/health")).json()).features).toMatchObject({clean_analysis:true,vision:true,ball_track:true});
});

test("竖屏缺角局部补线，小幅移位重定位、横摇失效即停，不投射画外人员",async({page},info)=>{
  await upload(page,root+"sources/bandung-preview.mp4","aisyah Bandung CC BY-NC-ND 4.0 仅本机");
  await page.getByLabel("场线终点").fill("2000");
  await button(page,"分析场线").click();
  await expect(page.locator(".court-lines")).toContainText("分析完成");
  const overlay=page.locator(".court-lines-video");
  await expect(overlay).toHaveCount(0);
  await button(page,"四点校正").click();
  const pick=page.locator(".court-lines-pick");
  const size=(await pick.boundingBox())!;
  const controls=JSON.parse(readFileSync(root+"manual/D.json","utf8")).points;
  for(const [i,option] of [17,29,22,3].entries()){
    await page.getByLabel("下一个交点").selectOption(String(option));
    const [x,y]=controls[i].pixel;
    await pick.click({position:{x:x*size.width/270,y:y*size.height/480}});
  }
  await button(page,"应用校正").click();
  await expect(overlay).toHaveAttribute("data-source","manual",{timeout:35000});
  await expect(page.locator(".court-lines-plan")).toBeVisible();
  await expect(page.getByTestId("court-player")).toHaveCount(0);
  await page.locator(".workspace-grid").screenshot({path:info.outputPath("D-local-only.png")});
  await page.getByLabel("视频时间轴").fill("500");
  await expect(overlay).toHaveAttribute("data-frame","30");
  await page.getByLabel("视频时间轴").fill("1500");
  await expect(overlay).toHaveCount(0);
  await expect(page.locator(".court-lines-plan")).toHaveCount(0);
  await expect(page.locator(".court-lines")).toContainText(/已停止|重新定位|不足|不可用/);
  // A new orientation in the same pan is a separate manual operation.
  await page.getByLabel("视频时间轴").fill("4167");
  await button(page,"四点校正").click();
  await expect(page.locator(".court-lines-edit")).toContainText("第 251 帧");
  const later=JSON.parse(readFileSync("local-data/gen-2/lines/D-recapture/controls-250.json","utf8")).points;
  const box=(await pick.boundingBox())!;
  for(const [i,option] of [6,23,2,15].entries()){
    await page.getByLabel("下一个交点").selectOption(String(option));
    const [x,y]=later[i].pixel;
    await pick.click({position:{x:x*box.width/270,y:y*box.height/480}});
  }
  await button(page,"应用校正").click();
  await expect(overlay).toHaveAttribute("data-frame","250",{timeout:35000});
  await page.locator(".workspace-grid").screenshot({path:info.outputPath("D-reanchor.png")});
  await page.getByLabel("视频时间轴").fill("4333");
  await expect(overlay).toHaveCount(0);
  await page.getByLabel("视频时间轴").fill("500");
  await expect(overlay).toHaveAttribute("data-frame","30");
});

test("低机位固定高亮回归，保留原始误检、短跳与人工更正",async({page},info)=>{
  test.setTimeout(300000);
  await upload(page,root+"sources/mewturn-679930610.406636.mp4","mewturn CC BY-NC-ND 4.0");
  await page.getByLabel("球检测终点").fill("2000");
  await button(page,"开始球检测").click();
  const job=page.locator(".shuttle-job"),current=page.getByTestId("ball-track-current");
  await expect(job).toHaveAttribute("data-status","SUCCEEDED",{timeout:245000});
  await expect(page.getByTestId("shuttle-coverage")).toContainText("已计算 61 / 2327 帧");
  await page.getByLabel("视频时间轴").fill("1500");
  await expect(current).toHaveAttribute("data-frame-index","45");
  await expect(current).toContainText("可能是固定背景");
  await expect(page.getByTestId("ball-track-overlay")).toHaveCount(0);
  await button(page,"对照原始球点").click();
  await expect(page.getByTestId("ball-original")).toHaveAttribute("data-frame-index","45");
  await page.locator(".workspace-grid").screenshot({path:info.outputPath("B-reflection.png")});
  await button(page,"关闭原始球点对照").click();
  await page.getByLabel("视频时间轴").fill("33");
  await expect(page.getByTestId("ball-review-hint")).toBeVisible();
  await expect(page.getByTestId("ball-track-overlay")).toHaveCount(0);
  await page.getByLabel("视频时间轴").fill("1500");
  await expect(current).toHaveAttribute("data-frame-index","45");
  await button(page,"更正当前帧球点").click();
  const pick=page.getByLabel("在录像上更正球点"),size=(await pick.boundingBox())!;
  await pick.click({position:{x:629*size.width/960,y:265*size.height/540}});
  await expect(current).toContainText("人工更正");
  await expect(current).toContainText("原始候选");
  await expect(page.getByTestId("ball-track-overlay")).toHaveAttribute("data-source","manual");
  await button(page,"还原当前帧模型结果").click();
  await expect(current).toContainText("可能是固定背景");
  await page.getByLabel("视频时间轴").fill("6000");
  await expect(current).toContainText("未计算");
});

test("续算跨越两处缺口，重开保持校正和覆盖，侧拍尾帧有明确状态",async({page},info)=>{
  test.setTimeout(320000);
  await upload(page,root+"sources/C-helmond-P1249-1324.mp4","Polygoon-Profilti / Beeld en Geluid CC BY-SA 3.0 NL");
  const coverage=page.getByTestId("shuttle-coverage"), current=page.getByTestId("ball-track-current");
  await expect(page.getByLabel("球检测终点")).toHaveValue("3040");
  await page.getByLabel("球检测起点").fill("1000");
  await page.getByLabel("球检测终点").fill("1120");
  await button(page,"开始球检测").click();
  await expect(coverage).toContainText("已计算 4 / 76 帧",{timeout:40000});
  await expect(current).toContainText("未计算");
  await page.getByLabel("视频时间轴").fill("1040");
  await expect(current).toHaveAttribute("data-frame-index","26");
  await button(page,"标记当前帧不可见").click();
  await expect(current).toContainText("人工标记不可见");
  await button(page,"继续计算全片剩余 72 帧").click();
  await expect(button(page,"取消球检测")).toBeVisible();
  await page.reload();
  await expect(coverage).toContainText("已计算 76 / 76 帧",{timeout:250000});
  await expect(coverage).toContainText("人工修正 1");
  await expect(page.locator(".shuttle-job")).toContainText("已保存 72 帧");
  await page.getByLabel("视频时间轴").fill("1040");
  await expect(current).toContainText("人工标记不可见");
  await page.getByLabel("视频时间轴").fill("3000");
  await expect(current).toHaveAttribute("data-frame-index","75");
  await expect(current).toContainText(/模型未检出|模型候选|已筛除/);
  await expect(current).not.toContainText("未计算");
  await expect(current).toContainText("连续证据不足");
  await expect(page.getByTestId("ball-track-overlay").locator("polyline")).toHaveCount(0);
  await coverage.screenshot({path:info.outputPath("continued.png")});
});

for(const [label,file,indices,w,h,time,last] of [
  ["B","mewturn-679930610.406636.mp4",[19,5,7,23],960,540,6000,180],
  ["C3","C-fuzhou-F560-679.mp4",[8,26,5,23],1920,1080,4760,119],
] as const){
  test(label+" 机位移位后四点补线保持到实测末帧",async({page},info)=>{
    await upload(page,root+"sources/"+file,label==="B"?"mewturn CC BY-NC-ND 4.0":"中国新闻网 CC BY 3.0");
    await page.getByLabel("场线终点").fill(String(Math.min(time+40,6000)));
    await button(page,"四点校正").click();
    const pick=page.locator(".court-lines-pick"),size=(await pick.boundingBox())!;
    const pts=JSON.parse(readFileSync(root+"manual/"+label+".json","utf8")).points;
    for(const [i,option] of indices.entries()){
      await page.getByLabel("下一个交点").selectOption(String(option));
      const [x,y]=pts[i].pixel;
      await pick.click({position:{x:x*size.width/w,y:y*size.height/h}});
    }
    await button(page,"应用校正").click();
    await expect(page.locator(".court-lines")).toContainText("分析完成",{timeout:35000});
    await page.getByLabel("视频时间轴").fill(String(time));
    await expect(page.locator(".court-lines-video")).toHaveAttribute("data-frame",String(last));
    await expect(page.locator(".court-lines-video")).toHaveAttribute("data-source","manual");
    await page.locator(".workspace-grid").screenshot({path:info.outputPath(label+"-end.png")});
  });
}

for(const [name,file,source,aspect] of [
  ["低机位遮挡","mewturn-679930610.406636.mp4","mewturn CC BY-NC-ND 4.0 仅本机",16/9],
  ["非方形像素场边","C-helmond-P1249-1324.mp4","Polygoon-Profilti / Beeld en Geluid CC BY-SA 3.0 NL 片段",4/3],
] as const){
  test(name+" 保留画幅与无解空态",async({page},info)=>{
    await upload(page,root+"sources/"+file,source);
    await page.getByLabel("场线终点").fill("1000");
    await button(page,"分析场线").click();
    await expect(page.locator(".court-lines")).toContainText("分析完成",{timeout:30000});
    await expect(page.locator(".court-lines-video")).toHaveCount(0);
    await expect(page.getByTestId("court-player")).toHaveCount(0);
    const box=(await page.locator(".video-picture").boundingBox())!;
    expect(box.width/box.height).toBeCloseTo(aspect,2);
    await page.locator(".workspace-grid").screenshot({path:info.outputPath("empty.png")});
    await button(page,"查看局部亮纹").click();
    await expect(page.locator(".court-clues")).toBeVisible();
    await expect(page.locator(".court-lines-plan")).toHaveCount(0);
    await button(page,"下一帧").click();
    await expect(page.locator(".court-clues")).toHaveCount(0);
    await button(page,"四点校正").click();
    await expect(page.locator(".court-lines-pick")).toBeVisible();
    await button(page,"下一帧").click();
    await expect(page.locator(".court-lines-pick")).toHaveCount(0);
  });
}
test("高位原片，场线帧同步、原片对照、移动端、刷新与校正",async({page},info)=>{
  await upload(page,root+"sources/A-BD40-17.mp4","Ding et al. BD40 R17");
  const overlay=page.locator(".court-lines-video");
  await button(page,"分析场线").click();
  await expect(overlay).toHaveAttribute("data-frame","0",{timeout:45000});
  await expect(page.locator(".court-lines-plan")).toBeVisible();
  await expect(page.locator(".court-note")).toContainText("米制未验证");
  await page.locator(".workspace-grid").screenshot({path:info.outputPath("A-overlay.png")});
  await button(page,"查看原片").click();
  await expect(overlay).toHaveCount(0);
  await page.locator(".workspace-grid").screenshot({path:info.outputPath("A-original.png")});
  await button(page,"显示补线").click();
  await button(page,"下一帧").click();
  await expect(overlay).toHaveAttribute("data-frame","1");
  await page.getByLabel("视频时间轴").fill("3003");
  await expect(overlay).toHaveAttribute("data-pts","1802");
  await page.getByLabel("播放速度").selectOption("1.5");
  await button(page,"播放").click();
  const metrics=await page.locator(".video-picture video").evaluate(async(v:HTMLVideoElement)=>{
    const t=performance.now(), samples:number[]=[];
    let frames=0;
    await new Promise<void>(resolve=>{
      function read(_:number,f:VideoFrameCallbackMetadata){
        frames++;
        const start=performance.now(),i=Math.round(f.mediaTime*29.97);
        function check(){
          if(document.querySelector(".court-lines-video")?.getAttribute("data-frame")===String(i))samples.push(performance.now()-start);
          else if(performance.now()-start<75)requestAnimationFrame(check);
        }
        check();
        if(performance.now()-t<850)v.requestVideoFrameCallback(read);else resolve();
      }
      v.requestVideoFrameCallback(read);
    });
    return {frames,elapsed:performance.now()-t,samples};
  });
  writeFileSync(info.outputPath("playback.json"),JSON.stringify(metrics));
  expect(metrics.samples.length).toBeGreaterThan(0);
  await button(page,"暂停").click();
  await page.setViewportSize({width:390,height:844});
  await expect(overlay).toBeVisible();
  expect(await overlay.evaluate(e=>Math.abs(e.getBoundingClientRect().width-e.closest(".video-picture")!.getBoundingClientRect().width))).toBeLessThan(2);
  await button(page,"球场").click();
  await expect(page.locator(".court-lines-plan")).toBeVisible();
  await page.setViewportSize({width:1440,height:1000});
  await page.reload();
  await expect(overlay).toBeVisible();
  await button(page,"跳到首个候选").click();
  await expect(overlay).toHaveAttribute("data-frame","0");
  await button(page,"四点校正").click();
  const pick=page.locator(".court-lines-pick");
  const size=(await pick.boundingBox())!;
  const points=JSON.parse(readFileSync(root+"manual/A.json","utf8")).points;
  for(const i of [0,1,3,2]){
    const [x,y]=points[i].pixel;
    await pick.click({position:{x:x*size.width/3840,y:y*size.height/2160}});
  }
  await button(page,"应用校正").click();
  await expect(overlay).toHaveAttribute("data-source","manual",{timeout:45000});
  await expect(page.locator(".court-note")).toContainText("米制未验证");
});

test("斜侧无解时保留原片，两网柱定方向，保留不确定时段",async({page},info)=>{
  await upload(page,root+"sources/C-fuzhou-F560-679.mp4","中国新闻网福州公开赛混双 CC BY 3.0");
  await button(page,"分析场线").click();
  await expect(page.locator(".court-lines")).toContainText("分析完成");
  await expect(page.locator(".court-lines-video")).toHaveCount(0);
  await page.getByLabel("分队依据").selectOption("net");
  await button(page,"点选两根网柱").click();
  const pick=page.locator(".court-lines-pick");
  const size=(await pick.boundingBox())!;
  for(const [x,y] of [[992,800],[1687,954]])await pick.click({position:{x:x*size.width/1920,y:y*size.height/1080}});
  await button(page,"开始自动跟踪").click();
  await expect(page.getByTestId("tracking-status")).toContainText("跟踪完成",{timeout:65000});
  await expect(button(page,"下一处不确定")).toBeVisible();
  await page.locator(".workspace-grid").screenshot({path:info.outputPath("C3-side.png")});
});

test("已用 R10 从零上传，本地整窗推理、触球修订、拒绝、补录与取消",async({page},info)=>{
  await upload(page,"src/tests/vision/local-data/drone-study/BD12-r10-alt.mp4","Ding et al. 已用开发对照 R10");
  await expect(button(page,"载入 Rally 10 离线球路")).toHaveCount(0);
  await addRally(page,3000,4500);
  await page.getByLabel("球检测起点").fill("3538");
  await page.getByLabel("球检测终点").fill("3738");
  await button(page,"开始球检测").click();
  await expect(page.locator(".shuttle-job")).toHaveAttribute("data-status","SUCCEEDED",{timeout:65000});
  await expect(page.locator(".shuttle-review")).toHaveAttribute("data-frame-index","109");
  await button(page,"定位候选原帧").click();
  const current=page.getByTestId("ball-track-current");
  await expect(current).toHaveAttribute("data-frame-index","109");
  await expect(current).toContainText("模型候选");
  await page.locator(".workspace-grid").screenshot({path:info.outputPath("R10-pixel.png")});
  await button(page,"拒绝候选").click();
  await expect(page.locator(".shuttle-review")).toContainText("复核 v1 · 已拒绝");
  await button(page,"下一帧").click();
  await expect(current).toHaveAttribute("data-frame-index","110");
  await button(page,"取当前帧修正").click();
  await page.getByLabel("复核击球人").selectOption({index:1});
  await button(page,"确认触球").click();
  await expect(page.locator(".shuttle-review")).toContainText("复核 v2 · 已确认");
  await button(page,"定位候选原帧").click();
  await expect(current).toHaveAttribute("data-frame-index","109");
  await button(page,"补录这一拍").click();
  await expect(current).toHaveAttribute("data-frame-index","110");
  await expect(page.getByLabel("击球球员").locator("option:checked")).toHaveText("成员1");
  await expect(page.getByLabel("已确认击球者")).not.toBeChecked();
  await page.getByLabel("球检测起点").fill("0");
  await button(page,"开始球检测").click();
  await button(page,"取消球检测").click();
  await expect(page.locator(".shuttle-job")).toHaveAttribute("data-status","CANCELED");
  await expect(page.locator(".shuttle-review")).toContainText("复核 v2");
  await page.reload();
  await button(page,"定位候选原帧").click();
  await expect(current).toHaveAttribute("data-frame-index","109");
  await button(page,"标记当前帧不可见").click();
  await expect(page.locator(".shuttle-review")).toContainText("历史复核");
  await expect(page.locator(".shuttle-review")).toContainText("复核 v2 · 已确认");
  await button(page,"拒绝候选").click();
  await expect(page.locator(".shuttle-review")).toContainText("复核 v3 · 已拒绝");
  await button(page,"还原当前帧模型结果").click();
  await expect(page.locator(".shuttle-review")).not.toContainText("历史复核");
  await expect(page.locator(".shuttle-review")).toContainText("复核 v3 · 已拒绝");
});
