import { expect, test, type Page } from "@playwright/test";
import { existsSync } from "node:fs";

const button = (page: Page, name: string) => page.getByRole("button", {name, exact: true});

test("纯原片首页解释隔离，内置演示无录像、无写入，返回保留草稿", async ({page}) => {
  const writes: string[] = [];
  page.on("request", r => { if (r.method() !== "GET" || r.url().includes("/showcase/")) writes.push(r.url()); });
  await page.route("**/api/v1/health", r => r.fulfill({json:{status:"ok",features:{clean_analysis:true}}}));
  await page.route("**/api/v1/examples/status", r => r.fulfill({json:{}}));
  await page.emulateMedia({reducedMotion: "reduce"});
  await page.goto("/");
  await expect(page.getByText("纯原片模式", {exact:true})).toBeVisible();
  await expect(page.getByText(/示例素材未就绪/)).toHaveCount(0);
  await page.getByLabel("比赛名称").fill("测试草稿");
  await page.getByRole("button", {name:/互动演示/}).click();
  await expect(page.locator("canvas[data-view]")).toHaveCount(4);
  await expect(page.getByText(/内置模拟示例/)).toBeVisible();
  await button(page,"放大网边").click();
  await expect(page.locator("canvas[data-view]")).toHaveCount(1);
  await button(page,"恢复四视角").click();
  await button(page,"B2").click();
  await expect(button(page,"B2")).toHaveAttribute("aria-pressed","true");
  const point = page.locator(".demo-replay svg[aria-label='四人走位与个人热区'] g").first();
  const initial = await point.innerHTML();
  await page.getByLabel("回放进度").fill("5.25");
  await expect.poll(() => point.innerHTML()).not.toBe(initial);
  await button(page,"返回首页").click();
  await expect(page.getByLabel("比赛名称")).toHaveValue("测试草稿");
  expect(writes).toEqual([]);
});

test("Rally 19 实拍直接看第七拍、热区、跟踪且同帧", async ({page}) => {
  test.skip(!existsSync("src/tests/vision/local-data/drone-study/BD12-r19-alt.mp4") || !!process.env.CLEAN_ANALYSIS?.match(/^(1|true)$/i), "需本机普通模式的实拍包");
  await page.goto("/");
  await button(page,"体验已分析示例").click();
  await button(page,"第 7 拍 · 四视角").click();
  await expect(page.locator(".cf-cameras")).toHaveAttribute("data-shot", "7");
  await expect(page.locator(".cf-cameras canvas")).toHaveCount(4);
  await expect(page.getByTestId("tracking-marker")).toHaveCount(4);
  const slider = page.getByLabel("视频时间轴");
  const time = await slider.inputValue();
  await button(page,"个人热区").click();
  await expect(page.locator(".heat-cell").first()).toBeVisible();
  await expect(page.getByLabel("跑位热图球员").locator("option")).toHaveCount(4);
  const picker = page.getByRole("group", {name:"切换个人热区"});
  const initial = await page.getByLabel("跑位热图球员").inputValue();
  await picker.getByRole("button").last().click();
  await expect(page.getByLabel("跑位热图球员")).not.toHaveValue(initial);
  await expect(picker.getByRole("button").last()).toHaveAttribute("aria-pressed","true");
  await button(page,"四人跟踪").click();
  await expect(page.getByTestId("court-player")).toHaveCount(4);
  await expect(page.locator(".court-template svg.cf-plan")).toBeVisible();
  await expect(slider).toHaveValue(time);
});

test("实拍场线从竖屏有线帧进入，排除历史侧拍",async ({page})=>{
  test.skip(!(existsSync("local-data/gen-2/replay.html") || existsSync("local-data/showcase/clips.json")) || !!process.env.CLEAN_ANALYSIS?.match(/^(1|true)$/i), "需本机普通模式的划线包");
  await page.goto("/");
  await page.getByRole("link", {name:/实拍场线对照/}).click();
  await expect(page.locator("#tabs button")).toHaveCount(4);
  await expect(page.locator("#tabs")).not.toContainText("历史");
  await expect(page.locator("video")).toHaveAttribute("src","media/D");
  const lines = page.locator('#overlay path[stroke="#54eeff"][d^="M"]');
  await expect(lines.first()).toBeAttached();
  await page.locator("#reanchor").click();
  await expect(page.locator("#timeline")).toHaveValue("250");
  await page.locator("#first").click();
  await expect(page.locator("#timeline")).toHaveValue("0");
  await expect(lines.first()).toBeAttached();
  await page.getByRole("link",{name:"返回首页"}).click();
  await expect(button(page,"体验已分析示例")).toBeVisible();
});
