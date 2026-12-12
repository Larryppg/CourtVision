# 进度（权威任务状态在TODO.md）
权威任务状态见 [TODO](TODO.md)。验收条件见 [交付门槛](docs/MVP.md) 和 [测试计划](docs/TESTING.md)。

[集成测试记录](src/tests/INTEGRATION.md) 包含复跑命令、退出状态和实测数据。

## 2026-12-12 · UI-2

A 领取球馆绿配色，基线 `ac5be3e` 及现有 UI-1、FLIGHT-1、SPRINT-1 增量。启动检查 `validate_bundle.py`、`next_task.py` 均退出 0，就绪 C01/C08，按用户指定仅跟进界面。已用浏览器核对浅深色首页及示例预览，复现示例图标蓝紫混用、同队标记异色和所有拍次带亮色底线。只读审查 `/root/palette_review` 核对颜色和测试约束。

- 已落地[球馆绿](product/ui/README.md)。封面滤镜只作用于装饰图片，工作台使用深中性色。CSS、SVG、Canvas 共用双打球员色，当前拍显示球路颜色，手动改色保留底线，模型候选和人工点用线型、文字与颜色共同区分。
- Windows Edge，独立数据目录，端口 5287/8187。改色前 `npm.cmd run test:e2e -- palette.spec.ts` 退出 1，实测原底色为 RGB(245,245,247)。改后 `npm.cmd run build`、`node --test src/tests/flight/projection.test.mjs`（3 项）退出 0。球员轨迹测试新增四个颜色的精确检查，仍按透明度 ≥200 核查丢失和恢复时的断轨。
- `npm.cmd run test:e2e -- --output=local-data/ui-2-regression --reporter=list` 退出 0，21 项通过，未设实拍变量跳过 1 项。按[集成记录](src/tests/INTEGRATION.md)设置 MY EYES / Pexels 35427619 来源和授权后，`npm.cmd run test:e2e -- --output=local-data/ui-2-real-video --reporter=list replay.spec.ts` 退出 0，补跑 1 项通过。核对桌面浅色、手机深色、实拍示例和四视角截图。结果只覆盖本机界面与回归，M4、M5 独立验收状态不变。

## 2026-12-12 · UI-1

A 领取首页和基础工作台界面改进，基线 `ac5be3e`。启动核查 `validate_bundle.py` 和 `next_task.py` 均退出 0，当前就绪 C01/C08。本次为用户指定的 A01/A05 界面跟进，独立于 C01 和并行 FLIGHT-1。只读审查 `/root/ui_review` 已返回现有浏览器交互、控件选择器与图层尺寸约束。

- 完成[首页与复盘工作台调整](product/ui/README.md)。首页分段切换保留草稿，系统深浅外观、键盘帮助、播放器控制与工具跳转已验证。320–1440 px 的 Edge 视口检查未见页面横向溢出，200% 字号下为标题补充遮光。手机端先显示播放器，视角扩展栏移至其后。
- Windows Edge，`VISION_ENABLED=false`。首次浏览器启动受沙箱管道限制，改用本机回环地址和隔离数据目录。并行新增示例状态接口后重启预览。初次核心回归遇到开发中的报告测试失败 2 项，带[实拍环境参数](src/tests/INTEGRATION.md)复测转绿。未修改对应测试或验收标准。
- `npm.cmd run build`、`python src/scripts/validate_bundle.py`、`npm.cmd run test:core`（47 项）、`npm.cmd run test:vision`（20 项）、`npm.cmd run test:e2e -- --output local-data/ui-1-final`（当时全量 17 项）和 `git diff --check` 均退出 0。最后的手机顺序调整后专项复跑时 5283 端口已被占用，改用 5281/8181。执行 `npm.cmd run test:e2e -- interface.spec.ts quick-shot.spec.ts review-scope.spec.ts --output local-data/ui-1-mobile`，9 项通过，退出 0，含部分重叠回归和新增的素材缺失、批注与换边用例。
- 本机截图和日志位于忽略目录 `local-data/ui-1-preview/`，包括 `home.png`、`home-mobile.png`、`r19-desk.png`、`r19-mob.png`、`core-final.log`、`browser.log` 和 `mobile2.log`。仅代表 UI-1 当时的工作树。后续 UI-2 配色单独复核。移动端为视口模拟，协作使用同机独立会话，M4/M5、G6 状态不变。

## 2026-12-12 · GitHub 私有仓库整理

- A 整理 0.1.0 开发版源码、Windows 启停脚本、首次运行与素材说明。检查当前文件和原有 14 次提交，原有提交的作者邮箱属于个人联系方式。GitHub 从独立的初始提交开始，使用 GitHub 隐私邮箱。此前报告中的短提交号仅供原本地仓库追溯。
- `python src/scripts/validate_bundle.py`、`npm.cmd run build`、`npm.cmd run test:core`、`npm.cmd run test:vision` 和 `npm.cmd run test:e2e` 均退出 0。核心 20 项、视觉 20 项、浏览器 9 项通过。环境为 Windows、Python 3.13.2、Node 24.14.0 和 Edge。真实录像与模型沿用[本地集成记录](src/tests/INTEGRATION.md)和[多回合样例](src/tests/vision/SHOT-REVIEW.md)，不随仓库分发。
- 本次浏览器回归使用同机独立会话。M4 双设备和实拍空间验收、M5 独立留出及 G6 正式公开发布仍待完成。

## 2026-12-07 · Windows 正式入口复测

- A 完成 A01 的 Windows 启动体验跟进。现有 `npm run dev` 初次执行触发 Vite 进程锁。本机网络检查确认已有进程监听 5173、8000 和 8001。一键启动实际改用前端 5174、后端 8002，健康接口返回 200，默认 Edge 打开「比赛复盘」首页。
- 在一键脚本启动的同一服务上，用独立本地数据目录实测建赛（HTTP 201）、导入 MY EYES / Pexels 授权评估素材（1080 × 1920，26.894 秒）、逐帧前进 34 ms、保存回合和批注、JSON 导出、刷新后恢复批注。素材与许可记录见 [B01](src/tests/vision/B01-report.md)。
- 实测 `STOP.bat` 释放 5174 和 8002，原先监听 5173、8000 和 8001 的进程 ID 保持一致。再次停止、显式指定占用端口、Python 不可用的分支均返回预期结果。文档检查、前端构建、核心 6 项及视觉 11 项回归通过。
- `npm.cmd run dev` 在 5184、8012 也通过健康接口验证，并用 Ctrl+C 停止。最后用默认数据目录重新运行 `START.bat`，保留 5174、8002 上的工作台供本机体验。
- 本次验证覆盖本机启动和授权实拍回放。M4 的实拍空间门槛与 M5 的自动识别门槛均待验收。

## 2026-12-07 · 工程启动

- A 在 CourtVision 内解包，初始化 main，工程包基准 `42a3402`。`git worktree list` 已运行。本轮按独立目录并行，当前 Git 权限默认只读 .git，基准提交通过本地授权完成。保留原压缩包于工作区。
- `python src/scripts/validate_bundle.py` 退出 0（42 项任务、25 个定义、13 正例、5 反例、6 个几何/统计样例、Markdown 链接）；`python src/scripts/next_task.py --owner A --max-stage M4` 初始返回 A01。
- 实际执行 Agent `/root/vision` 负责 B01 与 B02/B06 技术预检，仅写视觉独立目录。`/root/experience` 负责 A01 前端及核心体验实现，仅写 `src/apps/web`。A 保留根依赖、契约、后端、集成及验收。
- Windows，Python 3.13.2，Node 24.14.0，npm 11.9.0，Git 2.55.0。AMD Ryzen 7 8845H / Radeon 780M，16 逻辑处理器，操作系统约 27 GiB 可见内存；OpenCV 4.13.0 运行探针支持 FFmpeg 解码和 OpenCL。未发现系统 FFmpeg/ffprobe、PyTorch、ONNX Runtime 或 CUDA 命令。免费媒体工具安装于忽略目录，CPU 作为独立推理基线。
- Pexels 现有实拍素材可做浏览器播放和低机位模型诊断。前景遮挡、近侧球线被裁剪，缺少独立物理标定真值。G3/G4、物理双设备、M5 独立留出和 M6 专项仍待运行。

## 2026-12-07 · 0.1.0 本地集成

两位 Agent 以非重叠目录实际并行工作。C 交付工作台和候选审阅界面，B 交付真实检测基线和双机拟合。两位 Agent 的后续任务均遇到运行用量上限。A 接手前后端集成、候选绑定、短轨迹诊断和端到端测试。当前分支 `main`，工程包基准 `42a3402`；实现提交和后续差异可用 `git log` / `git status` 查验。

### 人工辅助主线

- React + FastAPI 已接通建赛、原始 PTS 播放、逐帧、回合、时间与画面批注、房间权限、快照恢复、纯战术、人工标定、四人关键帧、不可变轨迹、点密度/驻留、搭档间距、覆盖与 JSON/CSV/HTML 导出。视觉默认关闭。SQLite WAL 保存房间、权威操作、标定、观测与版本。
- A01–A11 的本地开发用例已经运行。A12/G2 缺现场双物理设备，A13–A21 的正式空间和 M4 验收还缺可度量的真实固定机位和已复核回合。M4 未验收。

### 自动视觉增强

- HOG 和 OpenCV Zoo NanoDet 离线跑过两段实拍。NanoDet 在两组各 10 帧上召回为 94.4% 与 86.1%，精确率为 69.4% 与 62.0%。GPU 路径出现 OpenCL 编译错误，使用 CPU。候选绑定核验任务、原片和原始帧，并保留来源。真实候选生成和取消、模拟候选确认与重复防护均有集成测试。
- B02 用两段真实预测量化临时轨迹碎片和歧义，持续永久身份、IDF1 和留出未验收。M5 正式自动门未通过。 [检测实拍报告](src/tests/vision/B01-report.md) [短轨迹诊断](src/tests/vision/B02-report.md)

### 真实视频分析

- MY EYES 竖屏素材的 806 个原始帧覆盖 26.894 秒，SHA-256 和许可存于 B01。真实视频已进入浏览器逐帧、回合管理、批注、共享战术分支和导出流程。授权原片与模型文件均位于 Git 忽略目录。
- 该素材含邻场、裁切、死球间隔及遮挡，缺少独立场地实测点。已通过的空间标定、发布轨迹、热图等集成证据使用单独标记的模拟素材。

### 多人实际设备协作

- 获得同一台 Windows 主机上两个独立 Edge 上下文的跟随、自由回放、分支共享、断网 10 秒重连、草稿保留及重开证据。还需在受控局域网用两台物理设备复测 T07。

### 高级技术支线

- B06 双机仿射时钟拟合的独立检查用例通过。两场实拍来源不同，真实双机同步与位置融合待同一场次成对录像、两套有效标定和独立同步事件。 [B06 报告](src/tests/vision/B06-report.md)

### 现场演示准备

- 已有本机排练步骤和默认关闭自动增强的复盘路径。现场网络、设备、素材展示许可和 G6 发布流程待核验。 [排练流程](product/demo.md)

## 2026-12-07 · 高机位双打素材补充

- 从论文作者公开的研究数据取得 BD12 的 4 组后场、俯视成对视频。优先使用 Rally 19（约 12.7 秒），另备 Rally 12（10.7 秒）。Rally 19 后场 4K 原片已通过项目 HTTP 导入、PTS 和 Range 测试，已完成两个机位的本地 NanoDet 诊断。
- 同场成对素材已经具备。空间和融合验收还需独立几何检查、共通同步事件复核与物理双设备测试。记录已包含逐片来源、用途、哈希、权限分界和复跑命令。[选片及实测](src/tests/vision/DRONE-SOURCES.md)

## 2026-12-07 · Rally 19 后场工作台

- 功能提交 `dd77204`。380 帧原始 PTS 均参与分析，三类纠错已在正常页面操作并回放。四人同帧关联 206 帧；本机留存全程操作录屏。工程包、构建、核心 7 项、视觉 14 项及开关两组浏览器用例通过。样片整体等待真人复核与工时。双机、独立留出 M5 和现场多设备状态沿用先前记录。[验收和复核步骤](src/tests/vision/R19-REPLAY.md)

## Rally 19 全片俯视回放

2026-12-08，正常页面真片双视图与纠错 E2E 通过，已将全段标定保存至复核房间。独立场地线检查最差帧 P95 0.352 米。用户观察到重叠丢号，未见换号。真人计时与正式 M5 独立验收待完成。[记录](src/tests/vision/R19-REPLAY.md)

## Rally 19 首页示例

正常首页已验证一键打开可编辑副本。CV 关闭时真片浏览器用例 1/1，最终实测 1.627 秒显示解码画面及两侧四人。回看、刷新保留本次纠错，新副本从原始跟踪开始。[验收说明](src/tests/vision/R19-REPLAY.md)

## 2026-12-08 · Rally 19 示例运动分析

正常首页 Edge 验收 2/2，近端白衣 6.907 秒标记遮挡后，热图从 71 格变为 70 格，刷新和独立副本验证通过。详见 [真片验收记录](src/tests/vision/R19-REPLAY.md)。

## 2026-12-08 · 遮挡和多片复测

Rally 19 截图定位到源索引 162，21 个混合框脚点已在示例复核层标为歧义；浏览器验证两侧断轨及恢复。Rally 10 独立运行全片 174 帧，结果见 [测试记录](src/tests/vision/DRONE-SOURCES.md)。

## 2026-12-08 · 遮挡恢复与留出限制

已在正式跟踪任务和新旧示例房间启用双向身份关联和局部重检。Rally 19 远端两人在源索引 137–143、162 恢复正确脚点；示例在独立读图的 70 个双鞋可辨球员帧中从 14 个增加到 49 个。Rally 10 交叉段仍缺可靠定位，未通过正式 M5。参见 [试验、计时与验收](src/tests/vision/R19-REPLAY.md)。

## 2026-12-08 · 逐拍与同场检索

A 集成 SHOT-1/2。首页从 BD12 的争议拍找到其他三个回合，并排回看近队救回和丢分，两个编辑会话各自保存行动项，报告可回到原帧。另一场伯尔尼连续双打原档从正常建赛上传后切出两个回合，按击球方真实匹配一处，刷新后回到第 1042 帧。详见[复跑、录屏、遮挡及失败案例](src/tests/vision/SHOT-REVIEW.md)。

人工逐拍产品流程已验证；几何与真实双设备的 M4 总门保持原状态。自动视觉仍按 T03/T04 独立留出，Rally 10 交叉窗仍缺可用脚点。高级球路候选、双机及 3D 待后续验证。现场可在本机重放，外部演示权、实际搭档/教练使用顺序互换与工时记录待补。WFBARNet 人物方案仅完成[固定版本静态核对](docs/WFBARNET-COMPARISON.md)。

## 2026-12-08 · WFBARNet 二维球路

BALL-1 已接入首页多回合示例和自带原片流程。Rally 10 后场 174 帧中 169 帧有直接二维候选，本机 CPU 离线运行 199.914 秒。已从正常首页验证源 PTS、五处未检出、暂停改点或标记不可见、刷新、还原和逐拍导出。第 146 帧误检偏离原球约 1708 像素；逐帧复核后更新了新示例中 145–153 帧的人工种子。

两名独立 Agent 在两个未预置拍点的动作窗口完成纯手标和辅助找帧，四次均在作者参考 PTS ±50 ms 内。辅助条件未见提速，两次均包含长工具等待。下一阶段优先验证触球候选定位，真人工时和自动切回合的整场收益待测。M4 双设备、M5 人物留出、T06 球路留出仍按原门槛。源码、权重与素材哈希、运行命令、误差、录屏和计时见[本轮证据](src/tests/vision/BALL-REVIEW.md)。

## 2026-12-12 · FLIGHT-1

A 领取单机位虚拟视角功能。基线 ac5be3e，初始工作树干净。validate_bundle 通过，next_task 返回 C01/C08，按用户指定作为 BALL-1 后续独立推进。只做估算可视化，不改变 M4/M5 或真实三维验收门槛。

并行切片 `/root/r19` 仅核查 R19 触球及估计锚点，`/root/projection` 仅实现虚拟视角投影和单测。A 负责拟合、命令、页面接入及验证。见[前端接入约定](docs/FLIGHT.md)。

已完成。A 整合上述切片与 `/root/review10` 的只读复核。已修复跨回合连线、重复展示时间误用另一帧站位和重开时 WebSocket 关闭竞态。R19 真片本机 WFBARNet 离线推理耗时 541.036 秒，380 帧中 368 帧有二维候选。人工阅片给出 12 次触球和落地估计，11 段结合候选拟合，第 5 段仅用端点估算。第 7 拍暂停在 6.307 秒，四视角同帧，红色回放仅影响该拍。独立上传的 R12 无标定、无预置球路，手工三点回放两拍并重开。

`npm.cmd run build`、`test:core` 50 项、`test:vision` 20 项、Node 投影 3 项及 Edge 浏览器集成回归 20 项通过。移动端可见性调整后重跑构建和 `flight.spec.ts` 两项均通过。配色更新后重跑构建、投影与实拍演示，录屏 `local-data/flight-preview/CourtVision-Flight-R19-green.mp4` 已在本地解码检查，素材、模型包与录屏未纳入 Git。限本地非商业评估，公开使用需另行确认授权。M4 双设备、M5 自动识别、T06 球路留出仍单独验收。

## 2026-12-12 · SPRINT-1 接手

A 领取用户指定的本地复盘冲刺。基线 ac5be3e，已有 UI-1、FLIGHT-1 工作树增量，按文件隔离。validate_bundle 退出 0，31 个定义；next_task 退出 0，C01/C08 就绪，指定任务优先。原始检查资料留在本地忽略目录，正式验收门不变。

已完成本轮本地交付。A 合并并复核了 /root/quick 的快捷标拍、/root/card 的离线卡片及局域网二维码，按 /root/review_scope 复核修复精确帧及报告归属。详见[排练与边界](src/tests/SPRINT-REHEARSAL.md)和 D20-REVIEW。旧探针批注 0 → 2960 ms 且遗漏，现重开和 JSON、HTML 保留 0 ms。核心 50/50、视觉 20/20、Edge 22/22 退出 0。R19 关闭增强独立上传通过，双会话同机。G2、M4、M5、T06、G6 未新增正式验收。

## 2026-12-12 · FLIGHT-2 接手

A 核对 UI-1 与 FLIGHT-1 窗口已完成。原探针复现多回合仅 0/4/0/12 段，211、236 有点，442 空。/root/card 与 /root/quick 分别隔离阅片 R1、R12，/root/review_scope 只读核验旧数据和 R10、R19。A 负责回归、主俯视图与四视角共用数据、服务端接入和验收。
