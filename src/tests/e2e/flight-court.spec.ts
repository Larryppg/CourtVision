import { test, expect, type Page } from "@playwright/test";
import { existsSync } from "node:fs";

const button = (page: Page, name: string) => page.getByRole("button", {name, exact:true});
const movie = "src/tests/vision/local-data/drone-study/BD12-four-rallies.mp4";

test("BD12 主俯视与四视角逐帧共享球路，边界清空，改色和播放同步", async ({page}, info) => {
  test.skip(!existsSync(movie), "需要本机 BD12 合片");
  const errors:string[] = [];
  page.on("pageerror", e=>errors.push(e.message));
  await page.goto("/");
  const response = page.waitForResponse(r=>r.url().endsWith("/flight") && r.ok());
  await button(page,"体验多回合复盘").click();
  const data = await (await response).json();
  const slider = page.getByLabel("视频时间轴");
  const video = page.locator(".video-picture video");
  const plan = page.locator(".court-template svg.cf-plan");
  const views = page.locator(".cf-cameras");
  const time = () => video.evaluate((v:HTMLVideoElement)=>v.currentTime);
  async function at(ms:number,index:number) {
    await expect(slider).toBeEnabled();
    await slider.fill(String(ms));
    await expect(page.locator(".timeline")).toContainText("帧 "+(index+1)+" /");
    await expect.poll(()=>video.evaluate((v:HTMLVideoElement)=>v.readyState>=2 && v.paused && !v.seeking)).toBe(true);
  }
  const capture = (name:string) => page.locator(".workspace-grid").screenshot({path:info.outputPath(name+".png")});
  for (const [ms,index] of [[7008,210],[7842,235],[14717,441]]) {
    await at(ms,index);
    const paused = await time();
    expect(paused).toBeCloseTo(ms/1000,2);
    await expect(page.locator(".timeline")).toContainText("PTS "+({210:4205,235:4705,441:8830} as Record<number,number>)[index]+" × 1/600");
    await capture("court-"+(index+1));
    await button(page,"打开四视角").click();
    await expect(views).toHaveAttribute("data-frame",String(index));
    await expect(views.locator("canvas")).toHaveCount(4);
    await capture("quad-"+(index+1));
    await button(page,"正上方").click();
    await expect(views.locator("canvas")).toHaveCount(1);
    const color=await views.getAttribute("data-color");
    await button(page,"返回俯视图").click();
    expect(await time()).toBe(paused);
    await expect(button(page,"观测")).toHaveAttribute("aria-pressed","true");
    const seg = data.segments.findLast((s:{start_index:number;end_index:number})=>s.start_index<=index && s.end_index>=index);
    expect(seg).toBeTruthy();
    await expect(plan).toBeVisible();
    await expect(plan).toHaveAttribute("data-frame",String(index));
    await expect(plan).toHaveAttribute("aria-label",/端点估算/);
    const i=index-seg.start_index;
    const [x,y]=seg.samples[i].point;
    const ball=plan.locator("circle");
    expect(Number(await ball.getAttribute("cx"))).toBeCloseTo(x*244);
    expect(Number(await ball.getAttribute("cy"))).toBeCloseTo((1-y)*536);
    await expect(ball).toHaveAttribute("fill",color!);
    const past=plan.locator(".cf-past");
    await expect(past).toHaveAttribute("stroke",seg.color);
    expect(await past.evaluate((p:SVGPolylineElement)=>p.points.length)).toBe(i+1);
    expect(await plan.locator(".cf-future").evaluate((p:SVGPolylineElement)=>p.points.length)).toBe(seg.samples.length-i);
    expect(await past.evaluate((p:SVGPolylineElement)=>p.getTotalLength())).toBeGreaterThan(1);
    // Check that the top camera actually painted the selected color.
    await button(page,"打开四视角").click();
    expect(await views.locator('[data-view="top"]').evaluate((n:HTMLCanvasElement)=>{
      const rgba=n.getContext("2d")!.getImageData(0,0,n.width,n.height).data;
      for(let j=0;j<rgba.length;j+=4) if(rgba[j]===227 && rgba[j+1]===255 && rgba[j+2]===72) return true;
      return false;
    })).toBe(true);
    await button(page,"返回俯视图").click();
    expect(await time()).toBe(paused);
  }
  // Drag the actual timeline thumb from the third rally into the second.
  const bounds=(await slider.boundingBox())!;
  const y=bounds.y + bounds.height/2;
  await page.mouse.move(bounds.x+bounds.width*14717/33572,y);
  await page.mouse.down();
  await page.mouse.move(bounds.x+bounds.width*.215,y,{steps:10});
  await page.mouse.up();
  await expect(plan).toHaveAttribute("data-shot","2");
  await at(7008,210);
  await button(page,"下一帧").click();
  await expect(plan).toHaveAttribute("data-frame","211");
  await button(page,"上一帧").click();
  await expect(plan).toHaveAttribute("data-frame","210");
  await button(page,"打开四视角").click();
  await button(page,"球路改为红色").click();
  await expect(views).toHaveAttribute("data-color","#ff574a");
  await button(page,"返回俯视图").click();
  await expect(plan.locator("circle")).toHaveCSS("fill","rgb(255, 87, 74)");
  await expect(plan.locator(".cf-past")).toHaveCSS("stroke","rgb(255, 87, 74)");
  await capture("court-red");
  await button(page,"战术").click();
  await expect(plan).toHaveCount(0);
  await button(page,"观测").click();
  await expect(plan).toBeVisible();
  await button(page,"播放").click();
  await expect(plan).toHaveAttribute("data-shot","3");
  await button(page,"暂停").click();
  await expect(plan.locator("circle")).toHaveAttribute("fill","#e3ff48");
  await at(10212,306);
  await expect(plan).toHaveCount(0);
  await expect(page.locator(".cf-status")).toContainText("回合 3");
  await expect(page.locator(".cf-status")).toContainText("首拍前");
  await button(page,"定位有效拍").click();
  await expect(plan).toHaveAttribute("data-shot","1");
  for (const [ms,index,message] of [[3970,119,"飞出画面"],[20022,600,"触网后受遮挡"]] as const) {
    await at(ms,index);
    await expect(plan).toHaveCount(0);
    await expect(page.locator(".cf-status")).toContainText(message);
    await button(page,"打开四视角").click();
    await expect(views).not.toHaveAttribute("data-shot",/\d+/);
    await expect(page.locator(".cf-status")).toContainText(message);
    await button(page,"返回俯视图").click();
  }
  await button(page,"查看回合 4 · 第 7 拍").click();
  await button(page,"返回俯视图").click();
  await expect(plan).toHaveAttribute("data-shot","7");
  await expect(plan.locator("circle")).toHaveAttribute("fill","#e3ff48");
  await page.setViewportSize({width:390,height:844});
  await expect(plan).toBeVisible();
  await button(page,"打开四视角").click();
  await expect(views).toBeVisible();
  await button(page,"返回俯视图").click();
  await expect(plan).toBeVisible();
  await expect.poll(()=>page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);
  await capture("phone-court");
  expect(errors).toEqual([]);
});
