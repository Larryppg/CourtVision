# 技术实现入口

[随仓库样片测试](tests/e2e/kit.spec.ts)通过浏览器导入福州混双片段，检查逐帧定位与热区切换。安装 Playwright Chromium 后运行 `npm run test:e2e -- kit.spec.ts`。离线演示由 `apps/web/standalone.tsx` 和模拟回合构建，运行 `npm run build:demo` 生成单文件。

- `apps/web` 是 React/TypeScript 客户端，视频帧索引直接使用参考视频 PTS。Vite 同源转发 API 和 WebSocket。
- `apps/server` 是 FastAPI 权威服务，授权 Range 播放和短期播放票据、回合/批注/战术、标定、轨迹版本和报告。其中 `media.py` 使用 FFmpeg/ffprobe，`jobs.py` 管理独立离线推理。
- `packages` 提供 v1 运行时契约、SQLite 命令事务、投影、轨迹版本与纯函数分析。
- `plugins/vision` 提供检测候选和独立时钟拟合验证。服务启动时检查 `MODEL_PATH` 或 `src/tests/vision/local-data/object_detection_nanodet_2022nov.onnx`，找到权重时默认启用。用 `VISION_ENABLED=false` 关闭。OpenCV HOG 仅用于检测诊断。发布轨迹需要人工确认。权重来源、哈希与检测结果见 [B01](tests/vision/B01-report.md)。

从项目根运行 `npm run dev`、`npm run build`、`npm run test:core`、`npm run test:vision` 和 `npm run test:e2e`。接口和状态规则见 [契约](../docs/CONTRACTS.md) 与 [业务逻辑](../docs/BUSINESS_LOGIC.md)，实测见 [进度](../PROGRESS.md)。
