# 同一拍的产品与视觉对照

2026-12-08 核对 WFBARNet 提交 `eafcb45fd60c4c8515352879edc62076de9476e1`。完整上游流程按源码核对；单独的 INT8 球分支已在 BD12 后场实测。[球路与计时证据](../src/tests/vision/BALL-REVIEW.md)

|能力|上游公开实现|CourtVision 当前证据|
|---|---|---|
|输入与比赛组织|文件、摄像头、批处理入口|授权文件导入、手动设回合与原始帧标拍已接通；摄像头、批量待做|
|球场、球员、球|标定、姿态、球候选后处理|Rally 19 单机标定、已审四人轨迹；Rally 10 已导入球模型的直接二维候选，并可逐帧复核、纠错。独立 T06 留出待测|
|击球与分析|启用相应流程可分析击球、类型、热图及报告|逐拍标注、两队得失记录、Rally 19 热图与运动分析；自动类型和整场落点分布待做|
|搭档复盘|本次阅读未验证其能否完成相同的搭档任务|同场按队与站位检索、并排原片、独立战术分支和引用原片的行动；真人对照待测|

依据为[项目说明](https://github.com/M-WhiteXFox/WFBARNet/blob/eafcb45fd60c4c8515352879edc62076de9476e1/README.md)、[实际入口](https://github.com/M-WhiteXFox/WFBARNet/blob/eafcb45fd60c4c8515352879edc62076de9476e1/main.py)及 [CourtVision 真片记录](../src/tests/vision/R19-REPLAY.md)。

## 运行前提与许可

上游推荐 Python 3.10 与支持 CUDA 的 NVIDIA GPU，CPU 可运行部分流程，长视频与实时性能需同机实测。默认设备为 auto、串行执行，整图 yolo26s-pose 每 3 帧推一次姿态，球使用 PyTorch 的 model_best.pt、分数门 0.35、后处理 auto。默认开 JSON、CSV、NPY，关可视化输出。BST 分类、INT8 ONNX 球模型和显式 CourtPose 是可选项；自动标定依次尝试 CourtKeyNet、ShuttleCourt、MonoTrack、OpenCV。真实集成测试需外部视频、已放置的权重与对应环境，CourtPose 准确率门单独启用。[默认配置](https://github.com/M-WhiteXFox/WFBARNet/blob/eafcb45fd60c4c8515352879edc62076de9476e1/configs/default_infer.json) [权重清单](https://github.com/M-WhiteXFox/WFBARNet/blob/eafcb45fd60c4c8515352879edc62076de9476e1/assets/weights/README.md) [集成测试](https://github.com/M-WhiteXFox/WFBARNet/blob/eafcb45fd60c4c8515352879edc62076de9476e1/integration_tests/README.md)

仓库代码为 Apache-2.0，第三方模型、软件与权重沿用各自授权。上游对 CourtKeyNet 注明 MIT 和来源提交。本轮单独核对并在本地使用发布页列为 Apache-2.0 的 tracknetv3_int8.onnx。人物补检等用户重启同片对照后再评估。[代码许可](https://github.com/M-WhiteXFox/WFBARNet/blob/eafcb45fd60c4c8515352879edc62076de9476e1/LICENSE) [v0.0.2](https://github.com/M-WhiteXFox/WFBARNet/releases/tag/v0.0.2)

## 球路导出与后续导入条件

- UnifiedRunner 同时使用 pose 和 track 分支，球后处理可利用人物框。普通 JSON 是 FrameResult 数组，每项仅有 frame_id、pose 与 track。track 含 ball_xy、visible、score、heatmap_shape。CSV 为 frame_id、person_count、ball_x、ball_y、ball_visible、ball_score；二维坐标属于输入画面。普通逐帧输出不携带可验证的素材哈希、源 PTS、确定的击球者或得分。[统一执行器](https://github.com/M-WhiteXFox/WFBARNet/blob/eafcb45fd60c4c8515352879edc62076de9476e1/src/runners/unified_runner.py) [结果类型](https://github.com/M-WhiteXFox/WFBARNet/blob/eafcb45fd60c4c8515352879edc62076de9476e1/src/utils/structures.py)
- 视频迭代用解码展示序，从 0 开始。NPY 的 frame_ids 由数组长度重新生成；仅凭该列无法重建丢帧或 VFR 的展示时间。可见性由 visible 决定，事件日志有缺坐标时的负值哨兵。单独的调试 CSV 可保留候选与路由，逐帧日志可含 timestamp_ms、hit_event 等，不能从基础 CSV 推出这些事件。导入前核对同片哈希、朝向、源尺寸、帧序与逐帧 PTS 清单，核查遗漏、重复、越界、visible 和低分。保留原始候选与修订，空中球只在视频像素层回放。[视频迭代器](https://github.com/M-WhiteXFox/WFBARNet/blob/eafcb45fd60c4c8515352879edc62076de9476e1/src/utils/video.py) [导出器](https://github.com/M-WhiteXFox/WFBARNet/blob/eafcb45fd60c4c8515352879edc62076de9476e1/src/utils/exporters.py)

## 在查看留出结果前登记的对照口径

1. 产品任务以一对搭档或教练为单位。交叉分配难度相近的陌生录像及工具顺序。从导入开始计时，到找到有原片引用的同类局面、说明关键拍并保存可执行调整为止。按尝试任务数报完成率，分别计推理等待、主动纠错和总时长；同时记录实际可找到的匹配数。由另一位教练盲查成功救回、丢分和原片引用，单列分歧。自动化操作耗时另记。
2. 冻结双方软件提交、权重哈希、硬件和视频名单。以场馆和比赛隔离留出，独立双人标记可见球中心、唯一触球帧与击球者，并复核分歧。二维球命中容差定为图像对角线的 0.5%；按每个可见标注帧最多一对一匹配，报告 P/R/F1、像素误差中位及 P95、漏检、不可用帧和不可见时误报。事件在同回合按原始 PTS ±50ms 一对一匹配，报事件 P/R、匹配事件绝对毫秒误差、击球者正确数占全部可认击球者事件数以及占已匹配事件数。按遮挡、交叉和新机位分层，原始和人工修订分表，记录同机推理和修订用时。
3. 人物检测与连续身份仍以 T03/T04 为准。若重启人物补检实验，复用 R10 121–131、R19 恢复和隐藏鞋点窗，另加独立短遮挡、长遮挡和重现片段。同片同帧比较原编号找回、错绑/换号、可见脚点像素误差与增量耗时。脚不可见时继续断轨。上述互换真人试用、独立跨场馆留出与工时对照均待执行。[正式验收门](TESTING.md)
