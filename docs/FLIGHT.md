# 单机位球路回放

从一段后场羽毛球录像估算两次击球之间的路线。斜上方、网边、正上方和反向斜视共享同一条曲线与同一个播放器。原片只有一个真实机位，无法唯一确定空中球的纵深和高度。四个虚拟机位仅供观察和讨论，不可用于测高、判线或判定过网。

## 在本机查看第 7 拍

1. 运行 [START.bat](../START.bat)，点首页「体验已分析示例」。需已准备好 [Rally 19 原片和已分析结果](../src/tests/vision/R19-REPLAY.md)。
2. 在「多视角球路」点 **7**。录像会暂停在这一拍中间的展示帧 **00:06.307**。第 7 拍从 5.840 秒到 6.773 秒。点「网边」「正上方」或「反向斜视」看同一帧，再点「四视角」并排查看。
3. 在「第 7 拍改色」点红色，播放或拖动时间轴。球与已飞过的路线使用本拍颜色，后续估计用虚线。上一拍和下一拍维持各自颜色。同一房间重新打开后保留设置，新开示例会创建独立房间。
4. 「击球与落地」可回到设点帧。「返回俯视图」可继续查看球员站位、战术和热图。

## 使用自己的录像

新建比赛并导入获准使用的固定机位录像。先切出回合可避免连到其他回合。打开四视角，暂停在一次击球，点击「在当前帧设点」，在小球场上点选球正下方的位置并选择估计高度，保存。再在下一拍重复一次。最后一次可选「落地」。近端在下，左右与后场拍摄画面一致。两次设点之间需在 4 秒以内。没有模型或标定也可以操作，结果标为端点估算。

已保存的逐拍记录可以提供估计端点。击球者需已确认，且有同刻已发布的有效脚点或手工站位分区。站位只是触球位置的近似，默认假定接近网带高度。用「在当前帧设点」可覆盖该估计。「撤销设点」恢复原有依据。不同回合、重叠回合、原片切换、缺少依据和落地后都不跨段补线。

若已标定，且有逐拍手工球点或与原片匹配的[离线二维球路](../src/tests/vision/BALL-REVIEW.md)，服务端还会尝试按像素拟合。手工球点优先于模型。没有足够证据时保持端点估算，未设置触球时刻时不会凭空生成回合。

## 在另一本机准备可选模型候选

Rally 19 示例绑定[人工阅片记录](../src/tests/vision/FLIGHT-R19.md)。这些记录与后场原片按 SHA-256 配对。已具备上文的本地权重和运行环境时，可从仓库根目录运行以下命令。示例打开时核对原片哈希、分辨率、展示 PTS 和时间基。已手动导入的球路优先。

```powershell
python -m src.tests.vision.run_wfbar_ball --video src/tests/vision/local-data/drone-study/BD12-r19-alt.mp4 --output local-data/wfbar-ball/r19-flight.json --threads 4
```

本机实测 380 帧中 368 帧返回二维候选，耗时 541.036 秒，包 SHA-256 为 `d4a36f1920414a7e5c060091fd6e3b917fa5bfc02c7794f696ce3aa9368236f8`。12 段中 11 段用图像拟合，第 5 段退回端点估算。第 7 段拍内 25 个候选通过拟合筛选，同源像素残差中位数 5.83 px。该残差只描述对输入点的拟合程度。可关闭原片上的模型候选圈。模型文件、候选包、原视频和截图均仅保存在本机忽略目录。研究素材限本地非商业评估，公开演示需另行确认授权。

首页多回合示例的第 2 回合也可回看 [Rally 10 的 4 拍](../src/apps/server/rally10-flight.json)。本机逐帧复核选用原片零基 53、75、109、133 帧及估计首次落地 142 帧。第 4 次触球接近 133–134 帧。落地后反弹的球点继续独立保留在二维复核层。第 4 回合对应 Rally 19，两个回合独立编号。合片仅按合片内实际生效的标定决定能否拟合。

## 接线与降级

[FlightReplay](../src/packages/flight/FlightReplay.tsx) 在工作台的录像面板与球场面板之间挂载。画布由[投影模块](../src/packages/flight/projection.ts)绘制，不依赖 WebGL。切换视角与改色均不调用 seek。

```tsx
import { FlightReplay } from "../../packages/flight/FlightReplay";

{media && <FlightReplay key={media.id} snapshot={snapshot} frame={activeFrame}
  roomId={credentials.room_id} token={token} locked={locked} playing={replay.playing}
  courtActive={mobile==="court"} showVideo={() => setMobile("video")} overlay={pictureReady && !player?.seeking ? shotOverlay : null}
  jump={(f, id) => { setMobile("video"); setRallyId(id ?? ""); video.current?.pause(); seek(f.t_ms, f.frame_index); }} />}
```

服务端设置 `FLIGHT_ENABLED=false` 后重启即可关闭虚拟机位和对应写命令。`BALL_TRACK_ENABLED=false` 关闭离线模型球点，人工设点仍可用。原片权限、房间令牌与命令版本沿用[现有约定](CONTRACTS.md)。

## 回归

```powershell
python -m unittest src.tests.test_flight src.tests.test_flight_geometry -v
node --experimental-strip-types --test src/tests/flight/projection.test.mjs
$env:COURTVISION_CHROMIUM_PATH='C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe'
npm.cmd run test:e2e -- flight.spec.ts
```

浏览器测试使用本地研究素材，缺片将明确跳过。Rally 12 后场直接上传验证通用路径，没有预置球路、模型或标定。测试以阅片估计，在零基帧 40、63、87 使用界面选择三个点，形成两拍，并在刷新后跳回第一拍。几何单测中的针孔相机与已知曲线是模拟输入。
