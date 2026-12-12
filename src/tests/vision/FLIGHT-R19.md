# Rally 19 单机位球路示例

2026-12-12，FLIGHT-1R，基线 `ac5be3e`。在本机授权研究片上逐帧读出 12 个击球时刻和 1 个落地时刻。第 7 拍从 5.840 秒的近白回球开始，到 6.773 秒远绿接球结束。原片有遮挡和运动模糊。空间位置含人工深度假设，适用于虚拟视角回放，不能用来测球高、判线、评估识别精度或验收真实三维重建。

## 来源与对齐

沿用[原片研究范围](DRONE-SOURCES.md)和[示例素材核验](R19-REPLAY.md)。Ding 等发布的 BD12 后场 `BD12-r19-alt.mp4` 限本地非商业评估。SHA-256 为 `5e43846bb1b7af567bf16b2adae2283926810cb9f7ce92821b3f05b6553121c6`。原始视频和查看用截图只存在本机忽略目录。仓库内的[示例锚点](../../apps/server/rally19-flight.json)绑定原片哈希。

先取本机作者 CSV 中事件帧减一作为查找起点，再独立查看后场原片前后各四帧内的球头、球裙、挥拍及运动方向变化。仅使用后场图像读取像素，未把俯视坐标移用到后场。第 9、10 拍均选用作者参考后一帧，能更清楚看到球接近拍面及后续转向。源索引 347 附近近白挥拍时白球被身体遮住，无法证实触球。352 首次看到球靠近地面及其影子，353–356 影子与球分离，推断在 352 附近落地。没有将遮挡期间的球心写成观测。

原片宽高 3840 × 2160，时间基 1/600。FFprobe 中全部 380 个展示帧的 PTS 与示例原有帧表逐项相同。毫秒按相对 PTS 四舍五入。表中索引从零开始，界面帧号加一。

|拍次|击球者或事件|源索引|PTS|时间 ms|手读球心 px|估计纵深比例|
|---:|---|---:|---:|---:|---|---:|
|1|近白发球|48|961|1602|1797, 756|0.39|
|2|远灰白|70|1402|2337|1965, 565|0.62|
|3|近蓝|89|1782|2970|1368, 732|0.15|
|4|远灰白|112|2243|3738|1453, 561|0.62|
|5|近白|132|2643|4405|1275, 732|0.42|
|6|远绿|160|3203|5338|1531, 346|0.94|
|7|近白|175|3504|5840|1184, 692|0.27|
|8|远绿|203|4064|6773|1377, 594|0.73|
|9|近蓝|235|4705|7842|2402, 674|0.11|
|10|远灰白|259|5185|8642|2252, 553|0.62|
|11|近白|285|5706|9510|1374, 903|0.41|
|12|远绿|324|6487|10812|1907, 211|0.92|
|终点|推定近场落地|352|7047|11745|1214, 1227|0.26|

第 5 拍存在拖影，第 8 拍隔着网孔，第 10 拍与球衣部分重叠，第 11 拍可能在下一次曝光前触球，第 12 拍与背景对比度低。像素为可见球体中心的近似读数。读片者为 Codex，尚无真人交叉复核。

## 空间估算与复核

每个击球点先根据鞋底、场线、拍面相对身体的前后位置给出上表纵深假设，近底线为 0，远底线为 1。采用居中主点 (1920,1080)、方形像素、无畸变的假设针孔相机。用[原有标定](../../apps/server/rally19-calibration.json)的 6 个地面拟合点求相机姿态。对焦距 1000 到 4000 像素逐整数调用 OpenCV `solvePnP`，按拟合点像素残差平方和最小选取 2461。这个相机只用于生成示意坐标，未独立标定镜头内参。地面单应矩阵只用来参考脚点，未用于空中球心投影。

设 `point=[x,y,z]`，x 向右为正，y 向远端为正，z 向上为正。x 和 z 以场宽为单位，y 以场长为单位。用成像射线与假设纵深平面相交求 x、z。落地锚点改用 z=0 的平面。存储值保留三位小数，仅为减小渲染取整偏差。以下复核脚本可从仓库根运行，依赖 NumPy、OpenCV 和本地原片。它将坐标回投到同一相机，检查原始索引、数据关联和取整误差。13 个锚点的最大取整偏移约 1.39 px，不代表独立球心定位误差或三维精度。

```python
import hashlib
import json
from pathlib import Path
import cv2
import numpy as np

root = Path("src/tests/vision/local-data/drone-study")
clip = root / "BD12-r19-alt.mp4"
seed = json.loads(Path("src/apps/server/rally19-flight.json").read_bytes())
assert hashlib.sha256(clip.read_bytes()).hexdigest() == seed["sha256"]
frames = json.loads((root / "BD12-r19-alt-nanodet-tracking-final.json").read_bytes())["tracking"]["frames"]
anchors = seed["anchors"]
assert [frames[a["frame_index"]]["pts"] for a in anchors] == [
    961, 1402, 1782, 2243, 2643, 3203, 3504, 4064, 4705, 5185, 5706, 6487, 7047
]
assert [a["kind"] for a in anchors] == ["hit"] * 12 + ["landing"]
k = np.array([[2461., 0, 1920], [0, 2461, 1080], [0, 0, 1]])
fit = json.loads(Path("src/apps/server/rally19-calibration.json").read_bytes())["fit_points"]
world = np.array([[*p["court_m"], 0.] for p in fit]) / 6.1
image = np.array([p["pixel"] for p in fit], dtype=float)
ok, r, t = cv2.solvePnP(world, image, k, None)
assert ok
xyz = np.array([a["point"] for a in anchors]) * [1, 13.4 / 6.1, 1]
pixels = cv2.projectPoints(xyz, r, t, k, None)[0][:, 0]
print(np.linalg.norm(pixels - [a["pixel"] for a in anchors], axis=1).max())
```

本机另在 `local-data/flight-r19/` 留有逐帧检查脚本、源 PTS 表及事件窗口裁图。原片读取用 OpenCV 4.13，解码数 380，FFprobe 核验时间基及帧表通过。没有修改既有标定、逐拍记录、人物轨迹或原片。
