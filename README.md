# CourtVision — 羽毛球双打复盘

CourtVision 帮助双打搭档从一拍球回看站位和补位。导入比赛录像后，可以逐帧定位击球、并排对照相似回合，在球场图上尝试另一种站位，再和队友分别记下下场调整。

**0.1.0 本地开发版** · [演示步骤](product/demo.md) · [产品需求](product/README.md) · [技术结构](src/README.md) · [验收记录](PROGRESS.md)

## 立即体验

[下载完整项目和测试素材 ZIP](https://github.com/Larryppg/CourtVision/archive/refs/heads/main.zip) · [样片说明及署名](product/test-kit/README.md) · [测试截图与流程](product/README.md)

解压后双击 `product/test-kit/CourtVision-demo.html` 即可离线查看模拟四视角、四人走位和个人热区。实拍测试请按下方步骤部署，导入同目录的 `fuzhou.mp4` 或 `replay.mp4`。无需模型权重。

![四视角模拟演示](product/ui/screens/demo.png)

关闭视觉增强后仍可手工切回合、标拍、批注、标定、推演和导出。M4 实拍空间复盘与双设备协作、M5 自动识别独立留出测试均待正式验收。

## 快速启动

### 1. 安装依赖

推荐 Python 3.12 或 3.13、Node.js 22.12+（也支持 20.19+ 的 20.x 系列）、npm 和浏览器。已用 Python 3.13.2、Node 24.14.0 和 Edge 验证。在项目根目录打开 PowerShell 安装应用依赖。

```powershell
npm.cmd ci
python -m pip install -r src/apps/server/requirements.txt
```

录像导入需要 FFmpeg 和 ffprobe。可将两个命令加入 PATH，或设置 `FFMPEG_PATH` 和 `FFPROBE_PATH` 指向对应的可执行文件。Windows x64 也可以把它们安装到本项目的 `local-data/tools`。

```powershell
npm.cmd install --prefix ./local-data/tools --no-audit --no-fund @ffmpeg-installer/win32-x64@4.1.0 @ffprobe-installer/win32-x64@5.1.0
```

如果用项目的 `.venv`，请用 `.\.venv\Scripts\python.exe -m pip install -r src/apps/server/requirements.txt` 安装后端依赖。一键启动优先使用 `COURTVISION_PYTHON`，其次使用项目的 `.venv`，最后查找 PATH。

### 2. 启动工作台

**Windows** 双击 [START.bat](START.bat) 或运行 `.\START.bat`。依赖检查通过后会打开「比赛复盘」工作台。首选 [127.0.0.1:5173](http://127.0.0.1:5173/)，端口占用时会提示并打开空闲地址。页面右上角显示「服务已连接」即可使用。双击 [STOP.bat](STOP.bat) 或运行 `.\STOP.bat` 停止该目录的一键启动服务。

**终端方式** 在 macOS 或 Linux 上安装相同依赖，将上面的 `npm.cmd ci` 换成 `npm ci`，并在 PATH 中提供 `python`、`ffmpeg` 和 `ffprobe`。运行 `npm run dev`，打开 Vite 打印的本机地址，用 Ctrl+C 停止服务。

### 3. 在工作台完成一次复盘

1. 打开首页的「新建」，填写比赛名称和蓝、橙两队共四名球员，点击「创建比赛」。进入后可看到比赛录像、球场俯视图和复盘工具。
2. 点「导入录像」，选择已经获准使用的本地 MP4 或 WebM，填写「素材来源」和「授权范围」，勾选授权确认，再点「确认导入」。
3. 点「播放」或「下一帧」定位，亦可拖动视频时间轴。在「回合」填起止时间（毫秒）并保存，或分别用当前帧作为起止位置。
4. 在「时间点批注」填写内容并点「保存批注」。可先点「添加画面标记」，再在录像上点选位置。点选后即使跳帧也会保存到标记帧，可随时回到原帧或重新选点。
5. 可以继续保存战术分支或点「导出 JSON」。退出后用同一个浏览器和地址，从首页「最近房间」重开。队友可在已有访问条件下用「加入」输入房间 ID 和邀请令牌。

按 I 和 O 记录回合起止，核对保存后按 M 标拍。触屏可用时间轴下方按钮。重叠帧先选所属回合。相似拍缺少证据时可回原帧补录，再按原条件重查。并排回看后，两位搭档可各自保存行动，导出离线搭档卡。完整报告选 JSON 或 HTML，CSV 只含统计摘要。

如需米制观测，使用固定机位全场录像，先用独立检查点通过人工标定，再录入实际脚点并发布轨迹。相同原帧和球员可查看补位新增、让出与重叠的网格区域。参考[本地排练与实拍限制](src/tests/SPRINT-REHEARSAL.md)、[素材记录](src/tests/vision/B01-report.md)和[技术入口](src/README.md)。

## 数据与隐私

- 比赛、录像、数据库和启动日志默认保存在 `local-data/`。研究素材与权重放在 `src/tests/vision/local-data/`。两个目录都由 Git 忽略，克隆仓库不会同步本地比赛或房间。
- [环境变量模板](.env.example)仅供参考。请在启动终端设置变量。提交前检查暂存区，避免将私钥、邀请令牌、真实名单、截图或报告放进仓库。
- 服务默认仅监听本机。跨设备使用前请阅读[部署说明](docs/DEPLOYMENT.md)。原片、模型和第三方依赖各自适用独立的许可条件。

## 展示入口

首页「互动演示」自带 11 拍模拟回合，展示四视角球路、四人轨迹和按球员切换的热区。运行 `npm run build:demo` 可生成离线单文件。已准备研究素材的本机双击 `DEMO.bat`，用「体验已分析示例」查看 Rally 19，用「实拍场线对照」查看竖屏缺角、低位后场、福州场边和高位后场。详见[打包和演示步骤](docs/SHOWCASE.md)。

## 可选示例与视觉增强

**多回合球路** · 「体验多回合复盘」中，拖到 00:07.008 或 00:14.717，在「球场俯视图 → 观测」直接查看估算球点、实线和虚线。四段合计 27 拍，来自阅片端点估算。暂停后可手动补点，缺少端点的时段保持空白。

**多视角球路** · 打开「体验已分析示例」，在「多视角球路」点 **7**，切到网边或四视角，点红色仅改变这一拍。自带录像也可以暂停后手动设点。单机位球高和纵深均为估算。[操作、素材与实测](docs/FLIGHT.md)

**逐拍对照** · 准备好[获准使用的 BD12 四段研究录像](src/tests/vision/DRONE-SOURCES.md)后，运行 `python -m src.tests.vision.prepare_doubles_review`。首页「体验多回合复盘」会打开独立房间。从第 2 回合检索其他回合，并排比较近队丢分和成功救回的画面。[演示步骤](product/demo.md) · [实测记录](src/tests/vision/SHOT-REVIEW.md)

**单机位跟踪** · 启动时检测到本地 NanoDet 权重会启用视觉增强。跟踪结果需人工复核，设置 `VISION_ENABLED=false` 可关闭。[模型与复核步骤](src/tests/vision/R19-REPLAY.md)

**二维球路** · 备好对应原片的离线球路包后，在「逐拍复盘」点「载入 Rally 10 离线球路」，再点「跳到可见段」。也可在自己的比赛导入同一原片生成的球路包。暂停后可以改点、标不可见或还原模型。[离线准备、操作与实测](src/tests/vision/BALL-REVIEW.md)

## 端口冲突与终端启动

默认前端端口为 `5173`，后端为 `8000`。一键启动会检查默认端口及后面九个端口，并在改用其他端口时显示提示。也可以用下面的命令在 PowerShell 指定空闲端口。浏览器会打开实际就绪的地址。

```powershell
$env:WEB_PORT = '5174'
$env:PORT = '8002'
.\START.bat
```

要查占用者，可运行 `Get-NetTCPConnection -State Listen -LocalPort 5173,8000 | Select-Object LocalPort,OwningProcess`。切换正在运行的 CourtVision 实例的端口时，先运行 `.\STOP.bat`。

依赖已安装时，也可以在项目根目录运行 `npm.cmd run dev`。终端模式遇到端口冲突时，先用上例的 `WEB_PORT` 和 `PORT` 指定空闲端口，再运行命令。等待 Vite 和 Uvicorn 输出就绪消息后，手动打开 Vite 输出的 `Local` 地址。终端模式用 `Ctrl+C` 停止。 [部署说明](docs/DEPLOYMENT.md)

## 开发与验证

[完整 PRD](product/README.md) · [技术入口](src/README.md)

```sh
python src/scripts/validate_bundle.py
npm run build
npm run test:core
npm run test:vision
npm run test:e2e
```

核心测试用明确标记的合成 VFR 视频。真视频测试需提供 `COURTVISION_REAL_CLIP`、`COURTVISION_REAL_SOURCE`、`COURTVISION_REAL_RIGHTS`。Playwright 需本地 Chromium，可用 `npx playwright install chromium` 安装，或设 `COURTVISION_CHROMIUM_PATH` 指向已安装的 Edge/Chromium。受限 Windows 环境需要允许 Python 事件循环及浏览器连接本机端口。

## 交付线
M0–M4：A 单独交付真实单视频+人工标定/关键帧、米制复盘、协作推演、恢复与导出；M5：真实自动追踪（A 基础 provider、B 专业增强，独立验收）；M6：双机位、3D、球路、Live、训练档案等。若 M5 失败，发布 M4 明确标“人工辅助”，不可称自动数字孪生；若 M4 标定失败，只能发布 M2 部分版本。详见 docs/MVP.md。

## 陌生录像的本地分析

在项目根目录使用独立数据目录启动。依赖本机已有的 FFmpeg、OpenCV、NanoDet 及可选的 [WFBARNet 权重](src/tests/vision/SHUTTLE.md)。请仅导入已获授权的原片。

```powershell
$env:HOST='127.0.0.1'
$env:PORT='8359'
$env:WEB_PORT='5359'
$env:DATA_DIR=Join-Path $PWD 'local-data/gen-2/preview'
$env:VISION_ENABLED='true'
$env:CLEAN_ANALYSIS='1'
$env:BALL_TRACK_ENABLED='true'
$env:FLIGHT_ENABLED='true'
npm.cmd run dev
```

打开 http://127.0.0.1:5359/ ，新建比赛、导入录像。先分析一小段场线。缺角时可暂停选取四个分散的真实交点，用原片开关对照。蓝线表示参考帧依据，黄虚线是推算，俯视图斜纹标出画面外。人物跟踪可改用网柱方向。球检测默认选择全片，可指定时间区间。已算帧自动跳过，取消或重开后点「继续计算全片剩余」补算。展开已计算区间可查看原始 PTS。先核对原帧，再决定是否补录。当前为离线计算后随录像同步显示。未独立验证的场线不能解锁米制分析。关闭视觉仍可手工复盘。

纯原片模式禁用实拍示例与预分析包。DEMO.bat 在独立进程和数据目录运行普通模式。旧的[首次实拍](src/tests/vision/GENERALIZATION.md)和[五段复测](src/tests/vision/GEN-2.md)保留失败证据，历史侧拍已退出当前演示。实拍包仅供本机复核，不能外发。

## Codex
直接在仓库打开 Codex，参阅 [接力方式](docs/CODEX_ORCHESTRATION.md)。本地开发素材、模型权重、密钥均留在忽略目录。
