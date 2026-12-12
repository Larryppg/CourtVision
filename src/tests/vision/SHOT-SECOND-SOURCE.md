# 伯尔尼 EuroGames 双打逐拍复核素材

2026-12-08。前景球网两侧的四名参赛者连续完成两个可区分的回合。摄影机从高处斜拍，录像中另有邻场人员。此记录来自原始画面读片，供第二来源的页面复核使用。

## 原档与署名

- 原作《Badmington Competition EuroGames 2 2023 in Wankdork, Bern》。Wikimedia Commons 文件说明列作者 Hyruspex，拍摄于 2023-07-27，来源为作者自摄。文件历史另列上传账户 Nattes à chat。许可为 CC BY-SA 4.0。[文件与署名](https://commons.wikimedia.org/wiki/File:Badmington_Competition_EuroGames_2_2023_in_Wankdork,_Bern.webm) · [许可](https://creativecommons.org/licenses/by-sa/4.0/)
- 本地保留未经剪辑的原文件 `local-data/shot-review/holdout/bern.webm`，28,173,363 字节，SHA-256 为 `4e5dab1eb80d83cdea16b2150034d4b3268ad3bc8273f32a0de44477b8cc0029`。视频及审阅用裁图只存本机。重新分发或改编时按许可署名、链接许可并标明修改，分发改编作品须满足相同方式共享条件。[原文件](https://upload.wikimedia.org/wikipedia/commons/4/40/Badmington_Competition_EuroGames_2_2023_in_Wankdork%2C_Bern.webm)
- ffprobe 读到 VP8、848 × 464 编码像素、619:848 样本宽高比、619:464 显示宽高比。容器时长 96.903 秒，视频首 PTS 为 3，时间基为 1/1000。工程媒体扫描共 2,904 个展示帧，回放轴时长 96,900 ms。下表使用原始展示序 0 起算，回放毫秒相对视频首 PTS。

## 同场身份和回合

采用临时代号。A 队在画面右侧，A1 穿深紫短袖和深色短裤，A2 穿蓝袖上衣、浅色短裤。B 队在画面左侧，B1 穿蓝上衣和深色短裤，B2 穿浅绿上衣和绿色短裤。两段均为同一球网、同一四人和同样的场地两端。背景另一组人没有计入。

| 人工复核范围 | 首末展示帧 | 首末回放毫秒 | 选拍帧 | 选拍回放毫秒 | 选拍原 PTS | 已确认动作 |
| --- | --- | --- | --- | --- | --- | --- |
| 第一回合 | 529–675 | 17,667–22,533 | 535 | 17,867 | 17,870 | A1 持拍向前发球，随后出现多次来回，末段 A1 向前跨步接球后四人停手。 |
| 第二回合 | 1035–1100 | 34,533–36,700 | 1041 | 34,733 | 34,736 | 四人已重新就位，A1 再次发球，B2 起拍，此后双方放下球拍、转身走动。 |

首末帧是覆盖发球准备、挥拍和停止的复核片段边界；选拍帧是可定位的发球动作代表帧。视频不足以判定拍面触球的毫秒或裁判判分，两拍的得失分及落区留空。

## 首页复跑输入

1. 从正常首页建赛，按以上顺序录入四人，导入 `bern.webm`，填写上述作者、来源链接和许可。按表创建两个回合，在两处选拍帧分别记录 A 队、击球者 A1、已确认、发球。
2. 对第一拍选「击球方」检索。另一回合有一条已保存的 A 队击球记录，正确返回第二拍。并排录像还可核对两人均为同一 A1 发球、A1 靠网、A2 在其后准备接应。两次对手接发位置有所变化。
3. 斜侧机位有多色标线交叠，尚未核准九宫格横列及三等分纵深。保留球员分区为空。勾选依赖缺失站位的条件应显示信息不足；本片这两个标记可核验同队检索、击球者、来源与回跳。

原始展示索引保存在 `local-data/shot-review/holdout/bern-pts.json`。同目录 `frame-535.jpg`、`frame-1041.jpg` 是选拍编码像素截图，`first-detail.jpg`、`ps-1037.jpg` 是发球动作的逐帧审阅裁图。

## 另一个候选

H3lla3x 的《Badminton in school, 2009》标注为作者自摄并使用 CC0 1.0。`local-data/shot-review/holdout/school.webm` 为 4,018,959 字节，SHA-256 为 `d53340dcd3cac327a1b396114b0c2bd9357d7b12c48df888a6866ee311b1de40`。实际画面为教室课桌之间的打球活动，无法辨认完整双打球场和两对固定参赛者，未纳入验收。[原作](https://commons.wikimedia.org/wiki/File:Badminton_in_school,_2009.webm) · [CC0 1.0](https://creativecommons.org/publicdomain/zero/1.0/)
