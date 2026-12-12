# 数据契约 v1
机器权威：`src/packages/contracts/schema.json` (JSON Schema 2020-12)。除 schema 明确 nullable 外不得为 null；所有对象拒绝未知字段。UUID/字符串ID非空，整数ms从0，坐标米、像素为原始方向校正后的值；score∈[0,1] 不是概率。所有数值必须有限。schema仅结构校验，跨记录约束由业务验证（例如media范围、时间和版本引用、角色权限、幂等）。

|类型|关键行为|
|---|---|
|SportConfig|尺寸、队伍人数、网位置，badminton doubles默认；非默认明确未支持专项|
|Media|id、match、camera、duration、dimensions、pts_file、license_state；服务器私有path不对外|
|Calibration|像素→米H、相机片段、check_error P95、状态；失效不可继续投影|
|Observation|实际帧ID、脚点或null、身份、source、状态及score；原始不可覆盖|
|TrackSample|t_ms、player、xy或null、state、source、observation_ids、calibration_id；missing/ambiguous不得有可信位置|
|TrackRevision|版本号、前版本、samples、mode、状态；发布后不可变|
|Branch|绑定reference_revision（纯战术可null）、time、positions、速度/时窗、rev；永不覆盖实测|
|Command/Event/Ack/Error|请求幂等、资源rev、全局seq、actor；客户端只从ack/event/snapshot更新权威缓存|
|Job|输入media/模型版本、status、进度、error；完成推理非精度通过|
|RoomSnapshot|seq、room、播放、轨迹、分支、批注；按角色过滤素材和数据|

## API（实现目标）
|方法|路径|输入/输出|
|---|---|---|
|POST|/api/v1/matches|SportConfig+players → match_id|
|POST|/api/v1/matches/{id}/media|multipart+rights声明 → Media或错误|
|GET|/api/v1/media/{id}/pts|真实帧PTS数组，支持范围|
|GET|/api/v1/media/{id}/stream|授权HTTP Range，禁止公开目录|
|POST|/api/v1/calibrations|已知点/独立点→Calibration候选|
|POST|/api/v1/observations|Observation候选，批量有限制|
|POST|/api/v1/revisions|确认候选及base_rev→TrackRevision|
|GET|/api/v1/matches/{id}/tracks|revision和时间范围→samples|
|POST|/api/v1/branches|Branch草稿→版本（同样走Command验证）|
|POST|/api/v1/jobs|模型/媒体配置→Job；GET状态、POST cancel|
|POST|/api/v1/rooms|邀请与权限→room_id、短期token|
|GET|/api/v1/rooms/{id}/snapshot|RoomSnapshot，过滤权限|
|WS|/api/v1/rooms/{id}/ws|join(last_seq)、Command→Ack/Error；广播Event|
|GET|/api/v1/matches/{id}/report|授权版本/分支→JSON/CSV/HTML|

HTTP统一错误结构Error，401未登录、403越权、404无资源、409过期版本/幂等冲突、422非法几何/时间/数据、413大小限制、503 provider unavailable。WS先认证短期token，不将长效token放URL或日志。异步结果必须匹配media/标定版本，不匹配写STALE候选，不改变已发布轨迹。事件seq单调且资源rev独立。快照与增量使用同一事务视图；过期seq重取snapshot。

## 本地开发版路由

当前路由定义在 [FastAPI 应用](../src/apps/server/app.py)。建赛请求为 `{name, players:[四个名称]}`，默认双打。建赛同时建立房间；该房间的 `/invites` 创建令牌与原片许可，`/join` 验证令牌，`/members/{actor_id}` 用于撤权。房间空间操作走 `/rooms/{id}/calibration`、`/observations` 与 `/revisions`。WebSocket 或 `/rooms/{id}/commands` 均能提交 v1 Command。回合由 `/rooms/{id}/rallies` 管理。视频票据从 `POST /media/{id}/ticket` 取，Range 播放也支持 Bearer。

快照外层包含 `match`、`rallies`、`role`、`actor_id`、`media`、`calibration`、`calibrations`、`observations`、`server_epoch_ms` 与 `frames_count`，`room` 继续遵循 v1 RoomSnapshot。建立或恢复连接先接收 `type=snapshot`，单个命令使用 `type=event`，多个变更或跨序列间隙提示 `type=refresh`。命令写入在 SQLite 事务提交后通知 WebSocket。

离线视觉使用 `POST /matches/{id}/jobs` 及 `GET /jobs/{id}`、`POST /jobs/{id}/cancel`，默认关闭。检测框为方向校正后像素坐标 `[left, top, right, bottom]`。人工关联候选时由客户端提交 `candidate_job_id` 和 `candidate_id`。服务端检查来源、任务状态、同一素材和原始帧、标定兼容性与重复绑定，重新读取候选位置和模型版本。发布前仍需房主确认。

状态机：Media NEW→PROBING→READY/FAILED；Calibration DRAFT→ACCEPTED/FAILED→INVALID；TrackRevision DRAFT→REVIEWED→PUBLISHED→SUPERSEDED；Job QUEUED→RUNNING→SUCCEEDED/FAILED/CANCELED/STALE；Room ACTIVE→CLOSED；网络 CONNECTING→ONLINE→OFFLINE→RESYNCING→ONLINE；Branch DRAFT→SAVED→ARCHIVED；Provider DISABLED→READY→DEGRADED/FAILED。仅允许列出转换，重试创建新job或草稿，不复活旧版本。

示例见 `src/tests/fixtures/scenario.json`，该文件明确模拟，用于验证结构，不是识别成果。契约变更须A审查、更新schema/fixtures/版本、迁移脚本与回归；新增必填字段为破坏变更，不能由B/C私自修改。禁止共享状态写入旁路。

### 逐拍复盘与来源

含 shot 的 Annotation 通过 room 的 shots API 写入，复用 annotation.upsert、op_id、base_rev 和作者权限。每次写入验证 rally_id、真实 frame_id、球队和像素边界；原始展示 PTS 由服务端查表。GET shots 返回拍表、当前证据及朝向。GET shots/{id}/similar 按 criteria 返回 matches、具体理由，以及信息不足项。PUT rallies/{id}/side 保存相对底线朝向。PUT shots/{id}/action 独立保存该成员的意见。保存战术分支时可附 shot_ref、shot_frame_id，回看时区分现有拍点和方案原锚。GET shots/{id}/export 包含原帧索引/时间基、球点、来源、站位、战术方案与行动项。房间路径前缀为 /api/v1/rooms/{room_id}。旧批注及旧战术分支仍可读取。[实际接口回归](../src/tests/test_shots.py)

### 离线二维球候选 v1

房间的 `GET /ball-track` 需要原片观看权限。房主用 `POST /ball-track` 写入 `{bundle,base_rev}`，或用 `POST /ball-track/example` 载入与 BD12 后场 Rally 10 哈希相同的本机离线包。编辑者和房主可用 `PUT /ball-track/frames/{frame_index}` 提交 `{track_id,base_rev,mode,pixel}`。帧序从零起，模式为 `point`、`invisible` 或 `restore`。后两者坐标留空。帧修订和整包导入分别检查版本，冲突返回 409，重复导入相同包保留已有修订。

`courtvision.wfbar-ball.v1` 携带原片 SHA-256、编码宽高、旋转角、时间基分子分母、完整原始展示 PTS、模型源码版本、权重名及 SHA-256、处理方式和逐帧结果。首版支持旋转为 0 的视频。结果的 `frame_id` 是原片零基展示序；`track.ball_xy` 是编码图像左上角为原点的像素，`visible` 取 0/1，`score` 在 [0,1]。仅导入直接观测。缺少行和明确未检出分别保存。回放按唯一帧序和完整时间表核对，允许两个不同展示帧共用 PTS。多回合示例根据已验证的分段清单引用原片索引和源 PTS。房间素材固定后，其逐帧人工版本可以沿用到同一原片的新模型包。

返回值分别列出房间帧、源片帧、房间 PTS、源 PTS 和源时间基，以及原始像素、模型分数、当前来源、人工修订版本与状态。`ball_track_revision` 随房间快照通知其他会话。导出一拍附带该帧的 `ball_track_evidence`，拍内的显式人工观测保留在 `ball_evidence`，在录像上优先显示。空中球使用视频像素层。设置 `BALL_TRACK_ENABLED=false` 可独立关闭本功能。[导入验证与权限测试](../src/tests/test_ball_track.py)

上传包格式以 [v1 JSON Schema](../src/packages/contracts/wfbar-ball.v1.schema.json) 为准。`bundle_sha256` 用于识别服务端规范化后的包内容。本地试验另记录原始导入文件的字节 SHA-256。
