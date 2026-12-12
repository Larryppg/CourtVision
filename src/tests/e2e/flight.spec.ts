import { test, expect, type Page } from "@playwright/test";
import { existsSync } from "node:fs";

const source = "src/tests/vision/local-data/drone-study/BD12-r19-alt.mp4";
const button = (page: Page, name: string) => page.getByRole("button", {name, exact:true});

test("实拍第七拍切换机位不跳帧，改色仅作用于该拍，播放、重开和手工设点", async ({page}, info) => {
  test.skip(!existsSync(source), "需要本机 BD12 R19 研究录像");
  const errors: string[] = [];
  page.on("pageerror", e => errors.push(e.message));
  await page.goto("/");
  await button(page,"体验已分析示例").click();
  const player = page.locator(".video-picture video");
  const scene = page.locator(".cf-cameras");
  const jump = (n: number) => button(page,"查看第 "+n+" 拍").click();
  const at = () => player.evaluate((v: HTMLVideoElement)=>v.currentTime);
  await jump(7);
  await expect(scene).toHaveAttribute("data-shot","7");
  await expect(button(page,"查看第 7 拍")).toHaveCSS("background-color","rgb(227, 255, 72)");
  await expect(button(page,"查看第 6 拍")).toHaveCSS("box-shadow","none");
  await expect(scene.locator("canvas")).toHaveCount(4);
  await page.waitForFunction(()=>{
    const v = document.querySelector<HTMLVideoElement>(".video-picture video");
    return v && v.readyState>=2 && v.paused && !v.seeking && v.currentTime > 5.84 && v.currentTime < 6.773;
  });
  const seconds = await at();
  const frame = await scene.getAttribute("data-frame");
  await button(page,"放大网边").click();
  await expect(scene.locator("canvas")).toHaveCount(1);
  await button(page,"恢复四视角").click();
  expect(await at()).toBe(seconds);
  if (existsSync("local-data/wfbar-ball/r19-flight.json") && process.env.BALL_TRACK_ENABLED !== "false") {
    await expect(page.locator(".cf-candidate")).toHaveAttribute("data-frame",frame!);
    await page.getByLabel("原片标出模型候选").uncheck();
    await expect(page.locator(".cf-candidate")).toHaveCount(0);
    await page.getByLabel("原片标出模型候选").check();
  }
  for(const view of ["网边","反向斜视","正上方","斜上方","四视角"]){
    await button(page,view).click();
    await expect(scene.locator("canvas")).toHaveCount(view==="四视角" ? 4 : 1);
    expect(await at()).toBe(seconds);
    await expect(scene).toHaveAttribute("data-frame",frame!);
  }
  await button(page,"球路改为红色").click();
  await expect(scene).toHaveAttribute("data-color","#ff574a");
  await expect.poll(() => scene.locator("canvas").evaluateAll(nodes=>nodes.every(node=>{
    const c = node as HTMLCanvasElement;
    const data=c.getContext("2d")!.getImageData(0,0,c.width,c.height).data;
    for(let i=0;i<data.length;i+=4){
      if(data[i]===255 && data[i+1]===87 && data[i+2]===74) return true;
    }
    return false;
  }))).toBe(true);
  expect(await at()).toBe(seconds);
  await page.locator(".workspace-grid").evaluate(n=>n.scrollIntoView({block:"start"}));
  await page.screenshot({path:info.outputPath("seventh-red.png")});
  await button(page,"播放").click();
  await expect(scene).toHaveAttribute("data-shot","8");
  await button(page,"暂停").click();
  await expect(scene).toHaveAttribute("data-color","#e3ff48");
  await jump(6);
  await expect(scene).toHaveAttribute("data-color","#e3ff48");
  await expect(button(page,"查看第 7 拍")).toHaveCSS("box-shadow",/rgb\(255, 87, 74\)/);
  await page.reload();
  await jump(7);
  await expect(scene).toHaveAttribute("data-color","#ff574a");
  await expect.poll(at).toBeCloseTo(seconds,2);
  await button(page,"返回俯视图").click();
  const plan=page.locator(".court-template .cf-plan");
  await expect(plan).toHaveAttribute("data-frame",frame!);
  await expect(plan.locator("circle")).toHaveAttribute("fill","#ff574a");
  await expect(plan).toHaveCSS("pointer-events","none");
  await page.getByLabel("视频时间轴").fill("6073");
  await expect(plan).toHaveAttribute("data-frame","182");
  await expect(page.getByTestId("court-player")).toHaveCount(4);
  await expect(page.getByTestId("court-player").first()).toHaveAttribute("data-frame-id",/:182$/);
  await expect(page.locator("canvas.court-trail")).toBeVisible();
  await page.locator(".workspace-grid").screenshot({path:info.outputPath("r19-combined.png")});
  await jump(7);
  await expect(scene).toHaveAttribute("data-frame",frame!);
  await page.setViewportSize({width:390,height:844});
  await expect(scene).toBeVisible();
  await expect.poll(()=>page.locator(".cf-shots").evaluate(strip=>{
    const item=strip.querySelector('[aria-pressed="true"]')?.getBoundingClientRect();
    const bounds=strip.getBoundingClientRect();
    return item && item.left>=bounds.left && item.right<=bounds.right;
  })).toBe(true);
  await expect.poll(()=>page.locator(".cv-flight").evaluate(n=>n.scrollWidth<=n.clientWidth+1)).toBe(true);
  await page.locator(".cv-flight").screenshot({path:info.outputPath("phone.png")});
  await button(page,"在当前帧设点").click();
  await button(page,"估算球点位置").click({position:{x:35,y:57}});
  await button(page,"保存击球点").click();
  await expect(button(page,"查看第 13 拍")).toBeVisible();
  await button(page,"在当前帧设点").click();
  await button(page,"撤销设点").click();
  await expect(button(page,"查看第 13 拍")).toHaveCount(0);
  await button(page,"返回俯视图").click();
  await expect(page.locator(".cv-flight canvas")).toHaveCount(0);
  await button(page,"球场").click();
  await button(page,"打开四视角").click();
  await expect(player).toBeVisible();
  await expect(scene).toBeVisible();
  expect(errors).toEqual([]);
});

test("独立原片不使用种子或标定，按真实展示帧手动设点并回放两拍", async ({page}, info) => {
  const clip = "src/tests/vision/local-data/drone-study/BD12-r12-alt.mp4";
  test.skip(!existsSync(clip),"需要本机 BD12 R12 后场原片");
  await page.goto("/");
  await page.getByLabel("比赛名称").fill("手工球路 · R12");
  for(let i=1;i<=4;i++) await page.getByLabel("球员 "+i).fill("球员 "+i);
  await button(page,"创建比赛").click();
  await button(page,"导入录像").click();
  await page.getByLabel("录像文件").setInputFiles(clip);
  await page.getByLabel("素材来源").fill("Ding 等 · Drone_BD_ControlArea · BD12 Rally 12 后场");
  await page.getByLabel("授权范围").fill("作者公开研究素材，本地非商业评估");
  await page.getByLabel("我已获准在 CourtVision 导入和使用此录像").check();
  await button(page,"确认导入").click();
  await expect(page.locator(".cf-status")).toContainText("还没有击球点");
  await expect(page.locator(".cf-status")).toContainText("未标定");
  await expect(page.locator(".cf-plan")).toHaveCount(0);
  await button(page,"补球点").click();
  await expect(button(page,"估算球点位置")).toBeVisible();
  await button(page,"收起设点").click();
  await button(page,"返回俯视图").click();
  await button(page,"打开四视角").click();
  await expect(page.locator(".cf-shots")).toHaveCount(0);
  const scene=page.locator(".cf-cameras");
  // Visual estimates at three neighboring contacts, not measured shuttle heights.
  for (const [index,ms,x,y,z] of [[40,1335,.58,.67,.18],[63,2102,.515,.38,.1],[87,2903,.62,.63,.1]]) {
    await expect(page.getByLabel("视频时间轴")).toBeEnabled();
    await page.getByLabel("视频时间轴").fill(String(ms));
    await expect(scene).toHaveAttribute("data-frame",String(index));
    await button(page,"在当前帧设点").click();
    const map=button(page,"估算球点位置");
    const box=(await map.boundingBox())!;
    await map.click({position:{x:x*box.width,y:(1-y)*box.height}});
    await page.getByLabel("触球高度").selectOption(String(z));
    await button(page,"保存击球点").click();
    await expect(map).toHaveCount(0);
  }
  await button(page,"查看第 2 拍").click();
  await expect(scene).toHaveAttribute("data-shot","2");
  await expect(page.locator(".cv-flight")).toContainText("端点估算 · 手动设点");
  await expect(scene.locator("canvas")).toHaveCount(4);
  await page.locator(".workspace-grid").screenshot({path:info.outputPath("manual-r12.png")});
  await button(page,"返回俯视图").click();
  await expect(page.locator(".cf-plan")).toHaveAttribute("data-shot","2");
  await page.getByLabel("视频时间轴").fill("3300");
  await expect(page.locator(".cf-plan")).toHaveCount(0);
  await expect(page.locator(".cf-status")).toContainText("缺下一次击球或落地点");
  await button(page,"定位有效拍").click();
  await expect(page.locator(".cf-plan")).toHaveAttribute("data-shot","2");
  await page.reload();
  await button(page,"查看第 1 拍").click();
  await expect(scene).toHaveAttribute("data-shot","1");
});
