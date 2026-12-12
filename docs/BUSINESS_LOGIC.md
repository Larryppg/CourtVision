# 业务规则：实现与验收
所有模块统一遵守：输入校验→前置检查→候选/纯计算→权威命令提交→事件；失败不破坏上一个有效版本。每节给定目标、I/O、前置、流程、决策、状态、边界、异常、伪代码、测试、完成与扩展。默认阈值为拟定工程目标，不是实测结果；改变须记录实验及A批准，不得为通过测试偷偷放宽。

## 1 媒体导入与时钟
目标：真实原片可定位。输入授权本地MP4/WebM、match、相机；输出 Media、PTS表、代理映射。前置：文件大小默认≤1GB、类型/魔数/权限通过。ffprobe读视频轨、旋转、time_base、逐帧PTS；归一化 `t_ms=round((pts-first_pts)*time_base*1000)`，保留原值；重复毫秒按frame_index区别。代理转码保持展示时间或生成明确映射；时间轴以参考原片毫秒为准。状态 NEW→PROBING→READY/FAILED；代理生成失败可用可播原片，否则阻止该素材进入Ready。拖动seek到最接近的实际帧；逐帧必须用PTS索引，不能固定+33ms。媒体越界拒绝，负PTS先归一；相机剪辑切换分段。`probe→validate→build_pts→store→ready`。测试VFR、旋转、损坏、无视频轨、越界、重开。完成：真实视频seek和帧证据，不能用静态截图。扩展 MediaProvider / 多机位。

## 2 回合、批注与播放
目标：无CV也可复盘。输入 t_start<t_end、media、文字/画面归一化点(0..1)、actor；输出回合/批注。回合可重叠但UI警告；禁止超出media时长；批注保留原参考帧与作者、可编辑版本。播放主控保存 playing、position_ms、rate、server monotonic epoch；`target=clamp(position+elapsed*rate)`，暂停则固定。客户端跟随误差>250ms seek，100–250ms可轻微调速，≤100ms正常；自由浏览不执行主控seek。重启恢复为暂停，禁止跨进程复用monotonic。测试回合边界、重复批注、主控seek/自由、刷新。完成：两端可定位同一真实事件。扩展视频剪辑/音频。

## 3 场地配置与人工标定
目标：真实地面坐标。输入相机固定片段、≥6个分散非共线已知线交点、≥6独立检查点、场地模板，输出 H(pixel→m)、残差及 revision。首发标准双打13.4×6.1m，实地核对尺寸；独立检查点不参与拟合。以 `cv2.findHomography(court_m,pixel,RANSAC,5px)` 求 m→px，检查内点≥4且覆盖四象限，逆矩阵得到H；畸变明显先标定内参/去畸变并统一坐标。`p=H@[u,v,1]; xy=p[:2]/p[2]`；分母abs<1e-9拒绝，点超场边0.5m标外场而非夹到场内。检查点欧氏误差，P95采用线性分位数；≤0.4m可 ACCEPTED，否则 FAILED/重新选择；没有独立真值则 UNVERIFIED，禁止米制验收。相机移动、切镜头、裁剪/旋转变更使旧映射 INVALID，仅保留旧片段。状态 DRAFT→ACCEPTED/FAILED→INVALID。测试退化点、矩阵逆、独立点、镜头移动。完成：真实标定误差报告。扩展自动球场线、K/R/t。

## 4 人工关键帧、身份与轨迹版本
目标：不依赖CV获得可信可审查数据。输入真实帧、球员ID、脚点像素/遮挡、标定版本；输出 Observation（source=manual/model/import）、TrackRevision。用户先确认四人ID/队伍，逐帧点接地脚中点；不可见/跳起或不确定就标 missing/ambiguous，不填假坐标。人工点击属于人工估计，不是真值。候选轨迹经Host确认；每人每t最多一个样本，原始观测不可覆盖，修正新建版本并记录supersedes。按100ms网格（允许原始非网格关键帧）仅在两已确认端点同人、间隔≤500ms且速度≤8m/s时线性插值，标 INTERPOLATED；更长gap不补；稀疏关键帧仍可单帧回放，不画连续实线。`group(player); sort(t); dedup; interpolate_if_safe; commit_revision`。状态 DRAFT→REVIEWED→PUBLISHED，失效标SUPERSEDED，不删除历史。测试缺失、ID交换、跨镜头、版本冲突、速度异常。完成：一个真实回合至少5时刻4人（缺失允许显式标记）；报告有效比例。扩展密集标注、外部CSV导入（需来源证明，未经验证仅candidate）。

## 5 视觉 Provider（M5独立门）
输入 Media+PTS+可选标定、模型配置；输出候选 bbox/脚点/track_id/score/状态、模型版本和耗时。先实测HOG或授权预训练ONNX人检，选代表性60秒；ROI限定场地扩展区，初始det score≥0.5（分数语义依模型，不能当概率），bbox底部中心代理标低可信；姿态脚点增强需接地且可见。单机关联：Hungarian成本=归一化地面距离（可用时）+0.5*(1-IoU)，距离门限 max(0.4,8*dt_s)m；无标定用 IoU≥0.2 或经测试批准的像素门，超过0.5s未观测标失踪，不自动恢复永久ID；开局人工映射track→player，交叉/竞争候选差≤0.1 标ambiguous，人工复核。不得强制每帧恰有4人。模型候选写独立job结果，确认后才进入版本。状态 QUEUED→RUNNING→SUCCEEDED/FAILED/CANCELED，SUCCEEDED只表示完成推理非准确度达标。GPU/模型失败改CPU/离线/抽帧或禁用，保留人工。测试授权片、遮挡、交叉、旁观者、变帧率、取消、错误模型。完成见G5；B增强不得阻塞A。扩展 ByteTrack/pose/appearance。

## 6 双机同步与融合（M6）
输入两段同时拍摄的真实视频、各自标定、首尾同步事件；输出 t_ref=a*t_cam+b，独立检查残差及融合候选。至少两对跨时段事件拟合，另至少一独立事件核验；残差≤2个较低帧率帧间隔才启用同步融合。以参考100ms网格、最近帧容差≤50ms或半帧间隔较大者，超过拒绝。先永久ID人工确认；同时间同人位置差≤0.8m且质量足够时权重 w=quality/(max(0.05,calibration_mae_m)^2)，否则冲突候选不合并，显示两源。`align→gate→weighted_mean or ambiguous`。质量分非概率，缺有效评分用人工选择。失去一机回单机，不使用不同比赛当同步机位。测试offset、drift、冲突、相机移动；完成独立C-T02及单/双机消融，双机无收益不默认启用。扩展真实三角测量需要独立内外参与同步，不使用地面H恢复球高。

## 7 分析与覆盖
输入已发布 revision+回合范围+场地；输出每人有效观测比例、可统计距离、热图、搭档间距。按实际相邻观测/确认样本，dt≤500ms、速度≤8m/s且非missing/ambiguous时累加欧氏距离；插值距离单列 estimated，不填全程。按100ms网格分别计 measured（自动/人工确认观测）、estimated、missing 时段，coverage分母为所选回合网格数×球员数；人工点不恰在网格时以±50ms最近关联且不重复计数。可见覆盖另用独立标注的可见时间作分母，仅用于模型评估。热图按0.25m格累计有效时间，稀疏样本显示点数而非驻留时间；搭档间距仅同时间可用数据；无样本 null，不是0。`valid_pairs→sum distance; coverage→counts/expected; heatmap→valid bins`。若可统计覆盖<80%禁止称整场距离，展示局部和比例。测试已知直线、缺失、出界、零时长、稀疏。完成：手算对照一致，来源标示。扩展运动专项指标。

## 8 What-if 分支
输入固定match/track_revision/t_ms、球员实际或人工设定站位、指定速度0..8m/s、时间窗0..5s、队伍本方半场；输出覆盖并集、重叠、空缺及目标到达时间。原始数据只读；分支状态 DRAFT→SAVED→ARCHIVED，更新需base_rev。格中心0.25m，最后不足一格按实际面积；`reachable=dist(cell,p)<=v*dt`，两人 union/intersection面积除以本方半场面积，missing玩家不得默认为原点；若无真实点允许显式手工假设并标“纯战术”。到达估计 dist/v，v=0且距离>0为null。拖动仅修改分支，保持原视频/轨迹，左右半场随换边选择。边界：范围外拒绝或拖动预览限位，不能静默改实际点；不声称战术最优或预测比分。测试同点/完全分离/零速度/面积和/原始版本不变。完成：双端调整比较实时一致。扩展方向/障碍/非圆可达域。

## 9 协作与持久化
输入命令 op_id、actor、match/room、base_rev、payload，输出 Ack 或 Error、Event seq。服务端验证令牌与role，事务内先查幂等键(room,actor,op_id)；相同请求返回原ack，不同内容同键拒绝；检查base_rev等于当前资源版本，过期409；事务写资源/版本/事件后广播。播放命令仅Host；Editor可修改自身批注及获授权分支；Viewer无写权。`validate→dedup→authorize→compare_rev→commit→broadcast`。重连先snapshot及latest_seq，再增量；seq缺口拉新snapshot；客户端离线只保留草稿，恢复后显式重提，禁止自动覆盖。原片权限独立于房间，撤权立即拒绝读/WS。测试重复、越权、两编辑者冲突、乱序、重启。完成两浏览器真实同步和恢复。扩展持久版本、分享。

## 10 复盘导出、恢复与报告
输入 match、revision、branch、回合、权限；输出 JSON/CSV/HTML报告（视频只导出授权引用，默认不打包原片）。每项数字注明 source、coverage、revision、生成时间、模式；所有假设单独区块。原始观测/版本保留，删除个人数据需授权并级联移除/撤权。失败的job可重试创建新job_id，旧结果保留；重开房间恢复暂停。测试导出与DB一致、无未授权数据、CV禁用、网络断开恢复。完成G4端到端真实证据；扩展训练比较、多轨播放器。
