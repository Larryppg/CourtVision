# B01 真实羽毛球人检诊断

2026-12-07，B `/root/vision`，基准 `42a3402`。Windows 11、Python 3.13.2、OpenCV 4.13.0、Ryzen 7 8845H，四个 OpenCV CPU 线程。工作区通过非重叠目录隔离。实验可离线重复，原片和权重保存在 `src/tests/vision/local-data/`，通过 `git check-ignore` 核实。未训练、上传或再分发素材。

## 真实视频与许可

- `calvin-seng-32029245.mp4`，Calvin Seng，2025-05-11。20.300 s，3840×2160，609 展示帧，H.264，原始时间基 1/15360，SHA-256 `5a1e3409060c944848403e236c9935e1aa9f03ecc51ce8653d5efca87faa9524`。实际四人双打，固定后场低机位，近侧遮挡和出画，远端球员小，旁观者可见。用途为本地播放和 CV 诊断。[片源](https://www.pexels.com/video/energetic-indoor-badminton-match-in-gymnasium-32029245/) [Pexels 内容许可第 5 节](https://www.pexels.com/terms-of-service/)
- `my-eyes-35427619.mp4`，MY EYES📸，2025-12-29。26.894 s，1080×1920，806 展示帧，H.264，SHA-256 `7fa95719218f0c9b61aa610c5053485a3bd2dc4ed63a59e6740a4be3044443d7`。另一场实际双打，固定后场竖屏，多条场线可见，近端场角仍裁切，邻场干扰。用途为本地播放、候选评估和裁剪对比。[片源](https://www.pexels.com/video/intense-indoor-badminton-match-in-action-35427619/) [Pexels 内容许可第 5 节](https://www.pexels.com/terms-of-service/)
- 两段视频通过各自提供的单文件下载链接获取，默认沙箱 DNS 查询返回 curl 6，限定接收路径和下载域名的请求通过自动审批，两个 GET 退出码均为 0。下载原始大小分别为 49,180,480 和 8,898,200 字节。可纳入 Git 的证据包含匿名称谓、人工框坐标和统计。发布演示前需另行检查任何人物、标识及再分发用途。
- BFMD 说明注释和 BWF 广播原片权利分开，双机位 Drone_BD_ControlArea 有成对比赛和框但仓库未找到明确原片许可，均未获取。两段 Pexels 视频拍摄场次不同，合计 47.194 s，不满足 B01 的代表性 60 s 验收。[BFMD](https://github.com/Ning-D/BFMD) [Drone_BD_ControlArea](https://github.com/Ning-D/Drone_BD_ControlArea)

## 检测、位置代理和性能

两模型读取 `src.apps.server.media.scan` 返回的原始 ffprobe PTS，以每五个展示帧取一帧。计时包括预处理、推理和后处理，端到端 FPS 另计连续解码与预热。预先选定每场 10 帧，人工从未叠加预测的画面估计出 36 个可比球员框，每场另有 4 个重遮挡或画外实例未估计坐标。匹配以 IoU≥0.5 最大化一对一配对数。所有未匹配检测下列计作 FP。标注由本实验编写，未复核，不构成独立 holdout 或精确接地点真值。[低机位诊断标注](diagnostic_calvin_seng.json) [竖屏诊断标注](diagnostic_my_eyes.json)

1. Calvin 全图 HOG，尺寸上限 960 px，SVM margin 门为 0.5。122 帧、375 全部候选、2 个空候选帧。标注帧 11 TP／25 FN／22 FP，召回 30.6%，精确率 33.3%，远侧命中 4/17、近侧 7/19。脚点代理均值 196.7 px / P95 357.1 px（n=10，原图像素）。复现脚本端到端 4.52 样本 FPS，检测 P95 213.6 ms。仅计早期运行时曾观察到 7.78 样本 FPS、P95 111.5 ms，同机并行工作期间时间波动明显。[OpenCV 代码与权利声明](https://github.com/opencv/opencv/tree/4.13.0)
2. Calvin 全图 NanoDet，416 px 输入，person 排序分数门 0.5。122 帧、604 全部候选、0 个空候选帧。标注帧 34 TP／2 FN／15 FP，召回 94.4%，精确率 69.4%，近侧 19/19、远侧 15/17。远侧两次漏检是浅色上衣，帧 120 和 240。邻场人和旁观者的候选保留，边缘截断使脚点不可用。脚点代理均值 104.0 px / P95 293.1 px（n=31）。6.00 样本 FPS，检测 P95 143.2 ms。
3. MY EYES 全图 HOG，162 帧、249 全部候选、6 个空候选帧。标注帧 10 TP／26 FN／8 FP，召回 27.8%，精确率 55.6%，远侧 0/18、近侧 10/18。脚点代理均值 62.3 px / P95 95.7 px（n=10）。4.68 样本 FPS，检测 P95 251.3 ms。远端人高约 50–60 像素（450×800 显示参考），缩放后多数显著小于默认 HOG 窗口。
4. MY EYES 全图 NanoDet，162 帧、759 全部候选、0 个空候选帧。标注帧 31 TP／5 FN／19 FP，召回 86.1%，精确率 62.0%，近侧 16/18、远侧 15/18。脚点代理均值 20.1 px / P95 37.3 px（n=31）。8.84 样本 FPS，检测 P95 110.5 ms。邻场人体增加未匹配框。前后队员重叠、快速大跨度动作和远端较小球员均有漏判。
5. MY EYES NanoDet 实验裁剪 `(0,900,1080,1800)`。162 帧、942 全部候选。标注帧 33 TP／3 FN／26 FP，召回 91.7%，精确率 55.9%。脚点代理均值 19.9 px / P95 38.7 px（n=32）。9.24 样本 FPS、检测 P95 107.2 ms。简易纵向裁剪提高召回同时引入额外邻场候选，未启用为默认产品行为。

NanoDet 使用 OpenCV Zoo 中 NanoDet-m-plus-1.5x_416（原始 ONNX SHA-256 `4b82da9944b88577175ee23a459dce2e26e6e4be573def65b1055dc2d9720186`）。该目录明确包含 ONNX 文件的 Apache-2.0 授权。实际 ONNX 导出包含 stride 8/16/32 的三个头对。首轮强制遍历四组造成 `ValueError`，检查输出发现 stride 64 头不存在，收紧为匹配已校验权重的三个头后完整复跑。[模型及许可](https://github.com/opencv/opencv_zoo/tree/main/models/object_detection_nanodet)

OpenCV 枚举到 AMD `gfx1103`（OpenCL 2.0 AMD-APP 3617.0，CUDA 装置数 0）。对 Calvin 的 26 个真实帧复测，CPU 中位 130.85 ms / P95 141.03 ms，强制 OpenCL 中位 417.07 ms / P95 520.76 ms，首次预热约 53.59 s。OpenCL 尝试出现 `CL_INVALID_COMPILER_OPTIONS`，未确认算子确实在 GPU 执行。CPU 和强制 OpenCL 各产出 121 个候选。当前保留离线 CPU。环境未安装 Torch、ONNX Runtime 或 Ultralytics，ONNX 由 OpenCV DNN 读取。

## 追踪、球场和双机位

B02 尚缺连续身份真值。画面有近侧遮挡和出画，Calvin 有四个重遮挡或出画样本，MY EYES 有四个。NanoDet 误检比例和帧间间隔会传递到关联器。保留候选无永久 `player_id`，不强行填四人。轨迹接入应先锁定相机片段和人工初始化，再独立验证 T04 的 IDF1、切换、遮挡分组和可见覆盖。纯检测诊断没有提供这些指标。

MY EYES 画面可帮助定位球场线和选择实验 ROI。遮挡、缺近端角及场地尺寸无法实地复核，暂未计算已验收的投影误差或米制运动数据。两个视频属于不同场次，无共享事件和独立同步真值，不能用于 B06/T02 或 T05。球场标定继续人工处理，自动候选须由 Host 审查才可进入发布流程。

## 复跑与验收状态

从仓库根目录运行，要求主线提供 ffprobe（`FFPROBE_PATH` 或 `PATH`）。`--source` 与 `--license` 使用上文记录，输出存入已忽略的 `src/tests/vision/local-data/`。命令成功时写入原始 Media PTS、原图候选框及测得计时，源文件哈希与标注哈希不符会拒绝评估。

```powershell
$cv = 'src/tests/vision'
$raw = "$cv/local-data"
$rights = 'https://www.pexels.com/terms-of-service/'
$calvin = 'https://www.pexels.com/video/energetic-indoor-badminton-match-in-gymnasium-32029245/'
$eyes = 'https://www.pexels.com/video/intense-indoor-badminton-match-in-action-35427619/'
$model = "$raw/object_detection_nanodet_2022nov.onnx"
python -m src.tests.vision.benchmark "$raw/calvin-seng-32029245.mp4" --source $calvin --license $rights --labels "$cv/diagnostic_calvin_seng.json" --output "$raw/report-hog.json"
python -m src.tests.vision.benchmark "$raw/calvin-seng-32029245.mp4" --source $calvin --license $rights --labels "$cv/diagnostic_calvin_seng.json" --weights $model --output "$raw/report-nanodet.json"
python -m src.tests.vision.benchmark "$raw/my-eyes-35427619.mp4" --source $eyes --license $rights --labels "$cv/diagnostic_my_eyes.json" --output "$raw/eyes-hog.json"
python -m src.tests.vision.benchmark "$raw/my-eyes-35427619.mp4" --source $eyes --license $rights --labels "$cv/diagnostic_my_eyes.json" --weights $model --output "$raw/eyes-nanodet.json"
python -m src.tests.vision.benchmark "$raw/my-eyes-35427619.mp4" --source $eyes --license $rights --labels "$cv/diagnostic_my_eyes.json" --weights $model --roi 0 900 1080 1800 --output "$raw/eyes-nanodet-roi.json"
python -m unittest discover -s src/tests/vision -v
```

五次真实视频命令均退出 0，四项 provider 单测通过，`python -m compileall -q src/plugins/vision src/tests/vision/benchmark.py` 退出 0。另直接以 `OpenCVVisionProvider(NanoDetPersonDetector(weights))` 加载 Calvin 实拍原片和 `scan` 返回的原始帧表，前 10 个观测全部通过 v1 校验，引用 0、100、200 ms 的帧，永久 `player_id` 均为空。B01 已有真实预测和错误记录，**B01 完整验收仍待代表性 60 秒与独立留出**。T03/T04/G5 未验收。B06/T02 无同步真实输入。保留人工复盘和关闭视觉的产品路径。
