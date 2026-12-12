# 高机位羽毛球双打实拍素材

2026-12-07。从 Ding 等人公开的 `Study_Videos` 和 `datacsv` 目录选取高校男双 BD12。论文记录了拍摄同意、双无人机采集和开放研究下载；本项目将取得的片段用于本地非商业技术验证。源视频、作者标注和 CourtVision 候选结果分别保存在 Git 忽略目录 `src/tests/vision/local-data/drone-study/`。[论文](https://doi.org/10.1007/s11042-023-16362-1) [作者仓库与下载入口](https://github.com/Ning-D/Drone_BD_ControlArea)

## 选片

- **BD12 · Rally 19，首选。** 后场高机位能看到四名球员及完整双打边线，另有同回合垂直俯视。两路 H.264、3840×2160、各 380 个原始展示帧，时间基均为 1/600；后场 12.699 秒，俯视 12.698 秒。后场 `BD12-r19-alt.mp4` 的 SHA-256 为 `5e43846bb1b7af567bf16b2adae2283926810cb9f7ce92821b3f05b6553121c6`。俯视 `BD12-r19-1.mp4` 为 `0edcab35688ca774ba79967180dda98047749deef025c8b3d6cfc86b378a2393`。
- **BD12 · Rally 12，备选。** 双机位各 10.700 秒、321 个原始展示帧，H.264、3840×2160。后场 `BD12-r12-alt.mp4` 的 SHA-256 为 `dbf710bb8c2595da614329ab48888045bf4f0ff2fef772d3c18256c46a50dab8`。俯视 `BD12-r12-1.mp4` 为 `7557de0ff5037742c8b4eb8caa00ec2e4e5b080c6069279875e3bb08743b106f`。
- Rally 1、Rally 10 也已取得成对片源，可用于短片对照。已核实 Rally 1 的两路各 4.404 秒、132 帧，Rally 10 后场 5.797 秒、俯视 5.798 秒、各 174 帧。Rally 12/19 的时长为作者剪辑文件时长，后续正式用例需标定实际发接球边界。

## 已运行的检查

- 用项目原有 `RealClipTest` 导入 Rally 19 后场原片，HTTP 上传、原始 PTS 读取与授权 Range 206 测试退出 0。媒体元数据由项目 `scan()` 调用 ffprobe 读取。4 个等间距画面抽查可见同一回合的四人和主场全线。
- Rally 19 后场，NanoDet CPU 每 5 帧抽 1 帧，76 帧得到 280 个候选，0 帧零候选，端到端 10.25 抽样帧/秒，检测 P95 83.1 ms。短轨迹诊断留下 14 个歧义候选，产生 12 个临时轨迹。
- Rally 19 俯视，采用相同模型和阈值，76 帧得到 134 个候选，14 帧零候选，端到端 10.21 抽样帧/秒，检测 P95 81.7 ms。Rally 12 俯视另观察到 65 帧中 10 帧零候选。后场继续作为人体检测首选视角。候选数量与空帧只能作为诊断，正式召回和 IDF1 需要对齐且复核过的标注。
- 作者参考数据由跟踪和人工修正结合产生，论文说明四人框主要对应俯视。保留其独立来源，后续逐帧核对时间编号和人工复核后再用于 T03/T04。后场与俯视文件来自同回合，T02 还需要对视角共通的独立事件验时，T01 需独立几何检查及机位漂移检查。[原论文方法](https://doi.org/10.1007/s11042-023-16362-1)
- Rally 12 和 19 按展示帧索引比较两份文件的相对 PTS，两组均为中位差 1 ms、最大差 2 ms。作者 CSV 分别有 319 和 378 行，序号分别为 2–320 和 2–379。此处测量记录的是文件时间表，可用作独立同步事件复核前的初值。

## 复跑

```powershell
$raw = 'src/tests/vision/local-data'
$env:COURTVISION_REAL_CLIP = "$raw/drone-study/BD12-r19-alt.mp4"
$env:COURTVISION_REAL_SOURCE = 'https://github.com/Ning-D/Drone_BD_ControlArea'
$env:COURTVISION_REAL_RIGHTS = 'Author-published Study Video Dataset; local noncommercial evaluation'
python -m unittest src.tests.test_replay_api.RealClipTest -v
python -m src.tests.vision.benchmark $env:COURTVISION_REAL_CLIP --source $env:COURTVISION_REAL_SOURCE --license $env:COURTVISION_REAL_RIGHTS --weights "$raw/object_detection_nanodet_2022nov.onnx" --output "$raw/drone-study/BD12-r19-alt-nanodet.json" --threads 4
python -m src.tests.vision.diagnose_tracklets "$raw/drone-study/BD12-r19-alt-nanodet.json"
```

## Rally 10 后场全帧对照 · 2026-12-08

本机用同一 NanoDet CPU 与 rear-doubles-iou-shirt-v1 在 BD12-r10-alt.mp4 原始 PTS 逐帧运行，未复用 Rally 19 的修正。原片 SHA-256 为 cf32c8add78186078481653b0e50451589f7522fc2b658e058ed8abb942f42b1。174 帧、5.797 秒，处理耗时 27.56 秒，共 642 个候选。696 个球员帧内 613 个已关联、58 个丢失、25 个身份歧义；101 帧同时给出四个编号。没有连续人工身份真值，以上为输出计数。复跑脚本与结果在本机 local-data/r19-review/r10-diagnostic.py 和 r10-full-diag.json，项目根设置 PYTHONPATH 后运行脚本。
