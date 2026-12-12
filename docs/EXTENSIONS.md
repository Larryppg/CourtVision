# 可选支线与扩展接口
|支线|依赖|独立交付 / 开关 / 失败退路|
|---|---|---|
|自动人体+ByteTrack/姿态|Provider、真实授权片|输出候选/测试报告，vision.enabled；人工|
|双机时间同步与融合|两同步真实片、两个有效标定|独立sync/fusion provider；单机|
|球路TrackNet|连续帧、权重许可、球标注|二维像素球路图层，单独指标；隐藏|
|真实3D|同步、K/R/t、同点匹配、真值|独立3D坐标层；地面2D|
|Live|真实相机、吞吐验证|同样的Observation stream，不阻塞离线；Replay|
|回合切分|PTS、人工回合|候选片段可纠正；人工|
|专业3D可视化|TrackRevision|Three.js场景只渲染(x,0,y)；2D|
|训练档案|同条件/版本指标|对比报告，覆盖可比；单场|
|第二运动|SportConfig|篮球/排球基础坐标/轨迹，专项另测；羽毛球|
|冰岩羽球|实际API权限|活动元数据适配器；手动建赛|
|片段分享/导出|媒体许可|授权引用/导出，撤权；本地报告|

统一静态Provider接口：输入不可变Media/Calibration/config，输出候选Observation/JobResult；只读轨迹供渲染/分析；扩展UI从公开API读、命令提交。不开启任何支线也可通过G4。禁止扩展直接改DB或共享schema；兼容新字段版本化，先fixture测试。优先一到两条有证据的支线，不把所有支线当必需。
