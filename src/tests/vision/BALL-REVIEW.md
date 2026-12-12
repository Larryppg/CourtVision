# BD12 后场 Rally 10 · 逐拍球路复核

## 从首页复跑

从项目根运行 `npm.cmd run dev`，本机也可双击 `START.bat`。打开首页的「体验多回合复盘」，在「逐拍复盘 → 羽毛球轨迹辅助」点「载入 Rally 10 离线球路」，点「跳到可见段」或选第 2 回合。青色圈和最近至多 10 个连续帧的线随录像移动。逐拍手标优先用金色显示。打开「球路来源与版本」可核对模型和当前帧的原片 PTS。在正常首页已验证合片第 133 帧对应原片第 1 帧、PTS 0 × 1/600，含该断言的两例复跑用时 12.9 秒。示例每次从独立房间开始。

要复现一次误检纠错，在首页新建比赛，上传 `src/tests/vision/local-data/drone-study/BD12-r10-alt.mp4`，登记作者与本地研究授权。在逐拍面板导入 `local-data/wfbar-ball/r10-ball.json`。暂停在 **4.872 秒**（源索引 146，页面第 147 帧，PTS 2923/600），点「更正当前帧球点」，在近场中部可见的白球上点一下。金色圈取代偏左的模型候选，面板保留原坐标和分数。刷新、回拖、标不可见、还原模型均已从首页实测。合片内这九帧已有人工观测，修改拍内的点可用「编辑这一拍」。

本机录屏 `local-data/wfbar-ball/R10-home-correction.webm`（1280×888，8.44 秒），对应截图 `R10-model-frame-146.png` 和 `R10-corrected-frame-146.png` 在同一目录。原片、权重、候选、截图、录屏及逐帧阅片日志仅保存在本机。

## 素材、模型与坐标

- Ding 等发布的 BD12 后场 Rally 10 用于本地非商业研究。原片 SHA-256 `cf32c8add78186078481653b0e50451589f7522fc2b658e058ed8abb942f42b1`，3840×2160，174 帧，5.797 秒。原片零基索引 0–173，原始 PTS 0–3464，时间基 1/600。首页合片中的原片从合片索引 132 开始。源片、合片和播放器毫秒数分别核对。[作者与素材说明](DRONE-SOURCES.md)
- WFBARNet v0.0.2 的球权重 `tracknetv3_int8.onnx`，权重 SHA-256 `7071d3e9caab10f0efc01cd93cb62e1c2a29986842848126dcabfa5cf237bf9b`，发布页对该项标记 Apache-2.0。发布标签提交 `3a8d106617e5434c6fab7b7a56cb963b3e582c19`，预处理、热图解码参考源码 `eafcb45fd60c4c8515352879edc62076de9476e1`。以前、当、后三帧 RGB 输入，读中间热图，按 0.35 门提取连通分量的加权中心。跳过人物分支、轨迹平滑和填补。[权重发布说明](https://github.com/M-WhiteXFox/WFBARNet/releases/tag/v0.0.2) [源码与完整流水线的区别](../../../docs/WFBARNET-COMPARISON.md)
- 本机 AMD Ryzen 7 8845H，ONNX Runtime CPU 1.32.0，4 线程，OpenCV 4.13.0，NumPy 2.2.6。首次 174 帧解码与推理 197.345 秒，端到端 199.914 秒。用最终脚本加 `--save-raw` 再跑全片，解码与推理 353.504 秒，端到端 356.275 秒，期间也在本机运行了浏览器回归。两次整包及用第二次留存的原始数组和清单重新封装的文件均为 21,084 字节，逐字节相同，SHA-256 `c1dd77d58070f21154f23f32f629eaf6c5ac95e279aa521ed30fecc053ecb2ed`。同机已经准备好的包可随时导入，无需重新推理。
- 原始直接候选覆盖 169/174 帧（97.1%）。源索引 8、18、20、52、69 未检出；其中第 52 帧就在发球前。第 53 帧恢复后从新线段开始。原始输出在第 146 帧的分数为 0.503，位置约 (202,1383)，距原片中球心 (1906,1274) 约 1708 像素。缺帧、未检出、人工标为不可见各自保留状态。不同回合、不同来源和缺口处断线。
- 独立于模型重读源索引 145–153 的原始画面，按连续运动辨认白色球体并复核其像素中心。发现旧示例从 148 帧起手标落后一帧，已修正新房间的示例种子。九帧候选像素误差依次为 3.86、1707.79、9.23、7.89、8.03、8.32、10.46、10.17、10.57，中位 9.23。在事先登记的图像对角线 0.5% 容差（22.03 像素）内为 8/9。这段取自已知清晰球路，正式 T06 仍缺跨场馆独立标注及不可见时误报评估。[复核点逐帧数值](../../apps/server/doubles_example.py)

## 生成与导入文件

在项目根运行以下命令。应用平时只读 JSON。重新推理需要上述本地球权重、视频、FFprobe 和带 ONNX Runtime CPU、OpenCV、NumPy 的 Python 环境。可将该权重放在 `local-data/wfbar-ball/`，私有 Python 包可放在其 `runtime/` 目录。

```powershell
python -m src.tests.vision.run_wfbar_ball --save-raw
python -m src.scripts.pack_wfbar_ball local-data/wfbar-ball/r10-ball.raw.json local-data/wfbar-ball/r10-ball.manifest.json local-data/wfbar-ball/r10-packed.json
```

第一条生成可直接导入的包，同时保留原始输出数组和本次推理清单。已有 WFBARNet 帧数组可走第二条，但须配有同次运行记录的原片哈希、尺寸、旋转、时间基、完整 PTS、模型、直接观测声明及数组文件 SHA-256。上游普通 `unified_results.json` 自身没有这些证明，经过补点的最终球路也不满足直接观测条件。本轮以留存的 174 行原始结果和同次运行元数据重新封装，与已验收的包逐字节相同。[数据契约](../../../docs/CONTRACTS.md) [JSON Schema](../../packages/contracts/wfbar-ball.v1.schema.json)

## 找击球帧的交叉计时

两位独立 Agent 操作者在两个新建房间通过正常页面找拍。操作者仅获得目标动作与粗时间窗，提交前不提供参考帧。A 段为近蓝发球（0.9–2.3 秒），B 段为近白向右伸拍（3.1–4.0 秒）。第一人以纯手标找 A、以球路辅助找 B；第二人对调条件。每项从开始查帧至服务器保存击球帧计时，另记准备与推理耗时。每项使用独立房间，原片相同，无预置击球点。

在读取操作者提交前，以作者 CSV 事件帧换算为零基 53、109 作参照，按先前登记的原始 PTS ±50 ms 计命中。在无叠层的原片上逐帧查看挥拍、球与拍的靠近及分离，A 在 52–54 帧附近，B 在 108–110 帧附近。单机位的曝光与运动模糊限制了对接触瞬间的判断。这里报告所选源帧、相对参照的毫秒误差及实际耗时。操作者使用浏览器和读图工具，计时包含工具与决策延迟。正式真人试用和独立标注留出另行记录。

|动作|操作者、条件|查看画面次数|保存的源索引、PTS|相对参照误差|开始至保存|
|---|---|---:|---|---:|---:|
|近蓝发球 A|1，纯手标|9|53，1061|0 ms|65.935 s|
|近蓝发球 A|2，辅助|7|53，1061|0 ms|549.156 s|
|近白正手 B|2，纯手标|6|110，2203|+33.33 ms|78.846 s|
|近白正手 B|1，辅助|7|109，2183|0 ms|490.691 s|

四项均在指定窗口保存且保持分配条件，两次辅助操作均实际看到青色候选，两次纯手标均未显示候选。辅助 A 有相邻两次查看间隔 457.68 秒，辅助 B 最后一次查看至保存相隔 429.10 秒。表中保留全部等待。每种模式均为 2/2 落在 ±50 ms，发球的选择相同，正手回球相差一帧。本次没有观察到找帧提速，两名 Agent、两个预切窗口及长工具等待不足以推算真人工时或整场收益。

逐项结果、阅片截图与浏览器记录在 `local-data/wfbar-ball/trials/1796729336941-6a74ca96/` 和 `1796729430247-52c6901d/`。另有一次准备尝试仅生成协议，未开始计时。真人交叉复测可由两位不同操作者在启动产品后执行以下命令。另用陌生录像时应预先登记动作、参考帧和窗口。[计时程序](../e2e/ball_timing.mjs)

```powershell
$env:COURTVISION_CHROMIUM_PATH='C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe'
node src/tests/e2e/ball_timing.mjs --operator human --tasks A:manual,B:assisted
node src/tests/e2e/ball_timing.mjs --operator human --tasks A:assisted,B:manual
```

**下一项先验证触球定位。** 两名操作者仍需围绕挥拍比较相邻画面，第 52 帧未检出，候选可突然跳到场外。下一步在陌生片上评估列出少量候选触球帧、用户逐帧确认的方式，按原始 PTS ±50 ms 报漏拍、误报及从开始寻找至保存的真人时间。本段已经由发布者切为回合，整场切分的节省时间尚待连续授权比赛验证。

## 已运行的回归

- `npm.cmd run build` 和 `python src/scripts/validate_bundle.py`。前端构建、工程包和文档链接校验。
- `npm.cmd run test:core` 20/20，含本地真实 R19、源 PTS、重复时间戳、多回合映射、访问控制、并发修订、重复导入、原始数组配对、重启及关闭球路。原始 PTS 非零、稀疏行与重复 PTS 在明确的模拟用例中覆盖。
- `npm.cmd run test:vision` 20/20，现有运动员跟踪和遮挡回归通过。
- `npm.cmd run test:e2e` 首轮 9/9，1.6 分钟。最终串行执行同一配置 `npx.cmd --no-install playwright test --config src/tests/e2e/playwright.config.ts --output local-data/wfbar-ball/serial-e2e`，9/9，1.8 分钟（隔离服务，关闭人物推理）。使用真实片路径、授权和本机 Edge，环境变量同[原片测试记录](SHOT-REVIEW.md)。
- 本机正常开发入口重新启动后，`npx.cmd --no-install playwright test --config local-data/wfbar-ball/home.config.ts` 2/2，10.2 秒。增加真实解码帧比对后，录屏重跑 2/2，14.2 秒。覆盖原片上传和多回合示例、缺口、暂停纠错、刷新、还原、拍内手标优先、逐拍证据导出和新房间隔离。仓库配置可执行 `npm.cmd run test:e2e -- ball.spec.ts`，需先准备本地素材和球路包。[浏览器用例](../e2e/ball.spec.ts)
- 另设 `BALL_TRACK_ENABLED=false`、关闭人物推理，在隔离端口执行 `npx.cmd --no-install playwright test --config src/tests/e2e/playwright.config.ts shots.spec.ts --grep 从自己的授权录像手工切回合`，1/1，36.5 秒。已从页面验证无球路辅助的建赛、真片上传、手工切回合、标拍与相似局面回看。

较早一次实拍截图里，刷新时叠层已显示，录像尚在解码。已把逐拍图层和球路纠错绑定到浏览器的画面就绪状态，并在浏览器用例中比较刷新前后第 146 帧的解码像素。一次全量回归另有两处冷启动回跳停在第 1 帧，原因是点击时 PTS 表或视频元数据尚未返回。播放器现为本素材保留待跳帧，加载完成后执行。在伯尔尼原片回归中主动延迟 PTS 响应，验证先点回跳后仍到第 1042 帧。旧失败跟踪在 `local-data/playwright/`，旧截图在 `local-data/wfbar-ball/early-refresh-before-decode.png`。

一次与首页录屏并行的回归有 8/9 通过。双会话用例的保存请求在浏览器网络跟踪中为 `net::ERR_CONNECTION_TIMED_OUT`，无服务端响应。未放宽断言，随后全套单独执行 9/9。保留该次跟踪于 `local-data/wfbar-ball/final-e2e/`。
