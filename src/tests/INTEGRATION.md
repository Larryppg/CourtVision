# CourtVision 0.1.0 集成验收

2026-12-07，Windows，Ryzen 7 8845H，Python 3.13.2、Node 24.14.0、Vite 8.4.1、Edge Chromium。工程基准 `42a3402`。代码版本见项目 Git 历史。

## 复跑

```powershell
python src/scripts/validate_bundle.py
npm run build
npm run test:vision
$env:COURTVISION_REQUIRE_MEDIA = '1'
$env:COURTVISION_REAL_CLIP = 'src/tests/vision/local-data/my-eyes-35427619.mp4'
$env:COURTVISION_REAL_SOURCE = 'MY EYES / Pexels 35427619'
$env:COURTVISION_REAL_RIGHTS = 'Pexels Content License, local evaluation only'
$env:COURTVISION_MODEL_PATH = 'src/tests/vision/local-data/object_detection_nanodet_2022nov.onnx'
npm run test:core
$env:COURTVISION_CHROMIUM_PATH = 'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe'
npm run test:e2e
```

真实输入为 26.894 秒竖屏双打视频，原始 806 帧，1/30000 时间基，SHA-256 `7fa95719218f0c9b61aa610c5053485a3bd2dc4ed63a59e6740a4be3044443d7`。从项目根启动，FFmpeg/ffprobe 可来自 PATH 或项目忽略目录。真实源、权重和授权见 [B01 报告](vision/B01-report.md)。

## 实测

- 文档包退出 0，42 项任务图、25 项契约定义、13 个正例、5 个反例、6 个数值示例和 Markdown 链接通过。前端类型检查和生产打包退出 0。
- `npm run test:core` 退出 0，6 项通过。合成 VFR 验证 40/80 ms 非均匀帧间隔、Range 206、坏文件拒绝、素材权限、幂等和两编辑者版本冲突、标定、明确标记的五时刻四人录入、候选绑定回归、版本持久化、导出、撤权和重启恢复。独立真实输入实际执行了 HTTP 导入、PTS、Range、NanoDet 模型候选和任务取消。
- `npm run test:vision` 退出 0，11 项通过，包括候选契约、双机时钟和临时身份关联。
- 实拍 Playwright 用例已通过。两端是同一台机器、两个隔离的浏览器会话。原视频逐帧步进 34 ms，主控定位后两端采到 0 ms 时间差，断网 10 秒后恢复约 87 ms，草稿保留。实拍流程另验证战术分支跨端共享、局部回放自由模式、JSON 导出和页面重开。
- 实拍测试 10 次批注，从主控命令请求发出到另一会话 UI 显示的样本为 87、95、127、51、131、68、99、58、62、89 ms，最近秩样本 P95 为 131 ms。从自动测试启动点击到另一会话显示的 P95 为 221 ms。早期使用轮询和浏览器等待做整操作测量时 P95 为 425 ms。提交后通知和连续事件直接应用上线后重测，数据仍为同机回环；局域网物理设备 T07 待测。
- 单独的 `npm run test:e2e -- manual.spec.ts` 退出 0。浏览器在明确标记的合成视频上选取 6 个拟合点和 6 个独立检查点，录入 5 帧 × 4 个模拟脚点，发布轨迹，创建绑定实际版本的战术分支，并显示搭档间距与热图入口。
- 最终 `npm run test:e2e` 退出 0，模拟与授权实拍 2 项同时通过。实拍复跑步进 34 ms、跟随定位差 0 ms，10 次命令到对端 UI 显示 P95 为 165 ms，点击到显示 P95 为 250 ms，10 秒断网后约 222 ms 恢复。局域网实机指标仍待取得。

## 排错和限制

- Windows 沙箱阻止 Python 异步事件循环使用本机 socket，默认执行会卡在 `_fallback_socketpair`；仅为测试放行本机执行后复跑通过。默认 npm DNS 失败，限定公共注册表下载和项目内安装后可执行。
- 初次启动 SQLite 在事务内切换 WAL 被拒绝，已改为事务外设置。Vite 前缀曾把 `/api.ts` 当作 API 转发，已收窄至 `/api/v1/`。两个故障均在回归中复测。
- Pexels 画面可以验证真实回放和视觉诊断。素材缺独立场地坐标和完整固定全场回合，T01、真实 T08、正式 M4 未验收。真实 T03/T04 仍缺独立留出和连续身份真值。双机 T02/T05 未执行。

## Rally 19 后场工作台

功能与录屏测试覆盖完整真片的四人自动跟踪、跨帧纠错与刷新。模型推理、Agent 目视抽查、真人复核状态分别记录。[Rally 19 验收记录](vision/R19-REPLAY.md)
