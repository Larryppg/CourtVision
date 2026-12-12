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

### 单机位估算回放

`GET /api/v1/rooms/{room_id}/flight` 需要原片权限。关闭时返回 `{enabled:false}`。启用时 `courtvision.flight.v1` 返回 `media_id,rev,simulated,anchors,segments,anchor_revs,warnings`。每段含起止帧序、起止毫秒、起拍 frame_id、拍号、颜色及版本、估计方式和按原始展示帧排列的 samples。按帧序区分重复 PTS。共有击球帧属于后一拍。每个 point 为无量纲 [横向比例,从近到底线的纵向比例,相对场宽的高度]。图像拟合与端点估算分别为 `image_fit` 和 `anchor_estimate`，均不写入球员轨迹或原始球点。可选 `model_pixel` 是本机预备包内该帧的直接候选，缺失时不补。

Command/Event 增量支持 `flight.anchor` 和 `flight.color`。两者的 resource_id 和 payload.frame_id 必须相同并指向本房间原始帧，payload.rev 等于 base_rev。设点使用 `kind=hit` 和正高度，落地使用 `kind=landing` 和零高度，撤销使用 `kind=reset,point=null`。颜色指向起拍帧，使用 `color="#ff574a"` 等六位十六进制色。房主和有素材权限的编辑可改，观察者只读。两个命令分别按帧独立版本比较、幂等写入和广播，重开恢复。快照外层 `flight_revision` 用于失效通知。旧房间缺失字段按空记录与版本零读取，首次写入时补齐，无需重写历史 SQLite 数据。[操作与实测](FLIGHT.md)

### v1.2.0 · 帧、回合和报告

- 普通 Annotation 可带 `frame_id`。服务端核对原片展示帧和 `t_ms`。画面点和帧一起保存。仅编辑文字时保留原帧，重新选点才更新锚点。旧批注按毫秒唯一命中时补帧引用，重复或未命中仅保留时间。逐拍和行动已有专用字段，不能再传普通批注帧。
- Branch 可带 `rally_id` 和独立方案的 `frame_id`。逐拍方案继续采用 `shot_ref` 及 `shot_frame_id`，创建时服务端固定所属回合，编辑不能改锚。旧分支优先按关联拍查回合，纯时间分支仅以原锚时间核对区间。新旧字段的兼容转换仅在读取或下一次显式命令执行，无 SQLite DDL 变更。未授权原片的会话仅可见独立的纯假设。
- `GET /api/v1/matches/{id}/report` 继续鉴权。选区 `rally_id` 含两端，`branch_id` 需要同回合且原锚在区间内，否则返回 422。普通批注在 `annotations`，行动在 `shots[].actions`，假设和参考版本在 `branch`。差值 `tactics.difference` 不可用时为 null，有效时 gained、lost、overlap 分别为新增、让出和假设双人重叠占半场的比例。CSV 只导出球员统计。
- 传 `shot_id` 导出选拍卡。可显式传 `compare_id` 和 `criteria`，服务端重新核对相似条件；未指定时优先同一结果所属队的丢分与救回。选拍卡只附选拍、相应行动和匹配的假设方案，多个方案需指定 `branch_id` 才会展示补位结果。回合范围内不自动引入外部拍。HTML 完全离线，打印默认只呈现卡片。
- `GET /api/v1/examples/status` 返回两项示例的 ready、missing 和可选 error。仅返回固定文件名，不读取用户房间。邀请接口仍仅限 Host，在同源私网 IPv4 场景可附 `qr` PNG 数据 URL。二维码只编码原邀请片段，原片授权默认关闭。

### 球路只读诊断

`courtvision.flight.v1` 兼容新增可选字段。顶层 `model_enabled` 表示是否开启二维球路功能，`pixel_ranges` 每项为 [首帧序,末帧序,状态]，零基闭区间。model、manual、invisible、manual_hidden、missing 依次为直接模型候选、人工球点、模型未检出、人工标不可见、离线缺帧。未覆盖帧没有可用记录。段内 `fit_status` 可为 image_fit、no_calibration、camera_unavailable、no_pixels、insufficient_fit。最后一个阅片端点可带 `end_note` 说明断线原因。只有当前帧处于有效段时才绘制球点。端点样本与候选记录分别解释。

### GEN-1 普通原片与本地分析

- /health 的 features.clean_analysis 是服务端隔离开关，媒体 provenance.clean_analysis 是导入时写入的隔离标志。该模式禁止访问既有非隔离素材房间、创建示例与导入预计算包。房间快照对有媒体权限者返回 line_revision、contact_revision 和原有 ball_track_revision。
- 同一 /api/v1/rooms/{room_id}/analysis/{court|shuttle} 支持 GET 状态及 POST 创建。只限有媒体权限的主控创建和 POST /cancel，取消体为 {id}。区间 start_ms、end_ms 为原片展示时间的闭区间，场线单次最长 60 秒，球检测支持全片分段保存。任务带 id、status、done、total、elapsed_ms 和 error，进度只计实际处理的展示帧。单线程执行，最多三个活动或等待任务，每房间每种同时一个。结果在提交后生效，失败或取消保留旧结果。运行中队列不跨重启。
- court 创建带 rev，首版为 0。可选 correction 含 frame_id 与 4–12 组 pixel、court 对应点。像素为旋正后原图坐标，场地横向从左到右、纵向从近到远，均归一化到 [0,1]。ranges 含闭区间 frame_index / end_index、起点 pts / t_ms、reference_frame、状态、原因、coverage、visible_lines、inferred_lines 及像素到示意场地的 H。local_only 禁止用来分队。所有结果均未验证，不写 Calibration。自动场线新任务替换当前显示区间。四点校正保留此前已存区间及人工点选历史，从新参考帧起重算，不在区间外续用旧投影。
- shuttle 仅在 vision 与 ball_track 打开、权重和运行环境就绪时可创建。外部包仍要求零旋转。本机结果需原片摘要、全表 PTS、旋转与展示尺寸相符。相同来源、同一算法的本地已算窗口按帧合并，人工修订独立。GET 返回 track_id 与 candidates，含证据、可能击球者、帧号、原始像素和采用像素。具备媒体权限的主控与编辑可 POST /analysis/shuttle/review，提交 track_id、frame_id、target_frame_id、hitter_id、rev、state（accepted 或 rejected），按版本追加，不跨回合。确认只生成复核记录，标拍需另存。
- POST /api/v1/matches/{match_id}/jobs 可选 orientation，默认 rear 保留旧调用行为。court 采用该次任务开始时的场线版本，near / left / right 分别以画面下 / 左 / 右侧为 A 队，divider 是归一化分隔位置。net 需要 net 字段的两个归一化网柱脚，交换顺序可反转。返回的候选、临时分组、人工修订和发布站位相互区分。

### GEN-2 分段保存与回放

- 普通原片的 shuttle 创建使用原有起止字段，服务端按展示序跳过已有原始记录，区间内没有待算帧时返回 409。任务 total 和 done 只计本次，saved 为事务已保存的帧数。每批最多 30 帧，尾批及正常取消前已产出的完整结果也会尝试保存。取消或重启后须重新发起，跳过已保存帧。原片 SHA-256、旋转、尺寸、完整 PTS、时间基及模型元数据须一致。外部包不参加续算。
- GET 新增 coverage，含 total、processed、undetected、filtered、manual、can_extend、首个缺口 gap 与 ranges。每段用 start_index、end_index、start_ms、end_ms、start_pts、end_pts 表示。已计算按原始记录计数，原始未检出与人工修正可重叠。相邻展示时间不递增或超过 100 ms 就分段。按钮显示的帧号为展示序加一。
- ball-track 保持同一 track_id，原始层按段追加并核对摘要。raw_state 可取 observed、invisible、missing。原始坐标保存在 raw_pixel。可复核标记 state=filtered 带 filter_kind（cluster 或 jump）和 filter_reason，此时 pixel 为空，flight.pixel_ranges 同步增加 filtered。short_run 仅表示连续证据不足五帧，保留 pixel。人工更正与还原仍走原有帧级版本。新增上下文可改变边界提示，不能改写原始候选。
- 场线区间的 registered 和 anchor_frame 表示相对原始参考帧重新定位。H 为空时，raw_lines 仅在 reference_frame 对应的展示帧提供原图亮纹，不能据此分队、计算米制坐标或补画场外内容。

- GET 的 prior_reviews 单列仍有人工决定、当前未提名的原帧。条目含 historical、原帧资料和 review。只对同一 track_id 按原帧号保留修订，当前 candidates 不继承相邻提名的决定。重新修订仍要检查版本和回合范围。

## 本机实拍展示 · SHOW-1

普通模式下的只读路由，不创建房间，不接受上传。纯原片模式不注册这些路由。仅允许本机回环直接访问或同源读取。

- `GET /api/v1/showcase/status` 返回 `ready` 布尔值和 `clips` 数组。只有原片和叠加数据的摘要都匹配才列入。空数组表示无可用示例。
- `GET /api/v1/showcase/?clip=D` 返回实拍回放页。默认优先竖屏 D，也可选低位 B、场边 C3、高位 A。无素材返回 404。
- `GET /api/v1/showcase/media/{key}` 仅提供上述已核对的 MP4，支持 Range 206。未知键或文件不匹配返回 404。非本机访问返回 403。
- `GET /api/v1/health` 中的 `features.clean_analysis` 用来区分主动禁用与本机缺件。内置模拟回合独立于上述 API，不写入复盘或导出数据。
