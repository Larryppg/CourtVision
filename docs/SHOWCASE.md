# CourtVision 双打复盘演示

## 选择入口

- **随项目的互动演示**可在首页直接打开。也能双击单文件 `CourtVision-demo.html`，断网可用，无需登录或安装环境。11 拍球路和四人的移动来自编排的模拟回合。四个画面采用项目的球路投影，热区由各球员在回合中的驻留时间计算。选 A1、A2、B1、B2 切换，拖动进度条看同一时刻的球和人。
- **本机实拍包仅限本机非商业复核，不外传。** 保持目录结构，解压后双击 `DEMO.bat`，浏览器打开本机 5360 端口。关闭时在该窗口按 Ctrl+C。需要 Python 3.11 或以上和项目后端依赖，可用 `python -m pip install -r src/apps/server/requirements.txt` 安装。实拍包已构建前端，无需 Node 或模型权重。新导入视频另需 FFmpeg 和 ffprobe。
- **纯原片模式**允许导入自己的录像，禁用实拍示例、预计算包及场线展示接口。主页「互动演示」独立运行，不写入任何比赛。「打开本机演示站」前需已启动 DEMO.bat，两个服务使用独立的数据目录。

## 实拍演示顺序

1. 首页「体验已分析示例」打开 Rally 19 的独立副本。选「第 7 拍 · 四视角」查看斜上方、网边、正上方和反向斜视。暂停后选「四人跟踪」，比较同一帧的原片和俯视轨迹，再点「个人热区」，在球员菜单中切换四个人。人物包括离线检测、复核与遮挡处理。球路由单机位估算，四个投影共用一条轨迹。
2. 回首页选「实拍场线对照」。竖屏缺角默认显示四点辅助首帧，桌面同步放大局部。首段 67 帧有效，二次校正为 4.167 至 4.317 秒的 10 帧。横摇后映射失效就停止绘制，点击「回到首帧划线」恢复。蓝色实线表示可见部分，黄色虚线表示推断部分。低位后场与福州场边用四点辅助，高位后场用自动场线。球点仅为模型候选，允许漏检和错点。
3. 「体验多回合复盘」用于比较四段实拍中的救球与丢分，点选有球路的拍号再切换俯视与四视角。新开示例不会改动原始样本。连续四人跟踪与个人热区请看第一个示例。

## 在源码工程构建

完成标准环境安装后，`npm run build:demo` 生成 `local-data/delivery/CourtVision-demo.html`。从源码运行 DEMO.bat 会重新构建前端。受限研究包不随 Git 分发。可直接导入[公开测试样片](../product/test-kit/README.md)。已准备原片的本机可用 `npm run package:showcase` 生成带时间戳的 `CourtVision-LOCAL-ONLY-*.zip` 和 SHA-256 清单。只收录已核对的两个复盘示例、四段场线片和运行文件，不收录房间数据库、用户上传、模型权重或旧的五片回放页。

打包需要 `src/tests/vision/local-data/drone-study/` 中的 BD12 Rally 19 原片、跟踪及遮挡恢复结果、四回合合片和索引。划线读取 `local-data/showcase/` 的四片及 clips.json，也兼容已准备好的 GEN-2 本机索引与 GEN-1 原片。可选的两份二维球点文件从 `local-data/wfbar-ball/` 读取，缺失时仍可展示单机位估算。

## 研究素材来源

- [Ding 等人的双打数据集](https://github.com/Ning-D/Drone_BD_ControlArea) 提供 BD12 后场片段及 BD40 第 17 回合，按项目授权记录仅用于本机研究。
- [mewturn 低位后场](https://archive.org/details/669052316.960956) 与 [aisyah 万隆竖屏](https://archive.org/details/img-0920_202503) 标注为 [CC BY-NC-ND 4.0](https://creativecommons.org/licenses/by-nc-nd/4.0/)。只在本机复核，叠加层与原片分开。
- [中国新闻网福州公开赛混双](https://commons.wikimedia.org/?curid=91205024) 标注为 [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/)。取第 560 至 679 帧，去声并转为 H.264。
