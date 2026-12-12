# TODO — 权威任务状态

仅 A 更改全局状态；每项为 TODO/IN_PROGRESS/BLOCKED/DONE。无具体工期。子Agent独立交付报告。实际命令和验收状态见 PROGRESS.md。公共规则见 AGENTS.md。

0.1.0 本地验收：A01–A11 完成应用与同机双浏览器回归；A12 的双物理设备待测。A13–A20 已实现主要路径，模拟空间流程通过，真实独立标定、实测回合及实机数据仍缺，正式状态保持 BLOCKED。A21–A23 待 M4、自动门验证及 G6。B01/B02/B06 分别保留真实检测、临时轨迹和模拟时钟诊断，未达到各自正式门槛。详细证据见 [集成报告](src/tests/INTEGRATION.md)。

- [x] **Status: DONE** | Owner: A | A01 后续：Windows 启停脚本与正式工作台实操复测。

- [x] **Status: DONE** | Owner: A | 私有仓库源码整理与本地回归，核查提交身份和本地数据隔离。独立于 A23 正式发布。

- [x] **Status: DONE** | Owner: A | UI-1 · A01/A05 后续。按用户指定的 Apple Design Skill 改进首页、复盘工作台、移动布局与无障碍交互。[界面说明](product/ui/README.md)与[浏览器回归](src/tests/e2e/interface.spec.ts)。

- [x] **Status: DONE** | Owner: A | UI-2 · 球馆绿配色。已统一首页与复盘外观、双打队色、球路及候选标记，保留已有布局、交互和已保存的球路颜色。[界面说明](product/ui/README.md)与[配色回归](src/tests/e2e/palette.spec.ts)。

## A01 | 初始化可运行仓库

- [x] **Status: DONE** | Owner: A | Priority: P0 | Stage: M0

- Dependencies: none

- Objective: 初始化可运行仓库；可独立测试并符合当前阶段。

- 必读: AGENTS.md; docs/ARCHITECTURE.md; docs/DEPLOYMENT.md; docs/CONTRACTS.md; docs/FAILURE_POLICY.md

- 允许修改: package.json; package-lock.json; src/apps/**; src/tests/**; src/scripts/**; src/README.md；共享文件仅A。

- 实现要求: 创建Vite+FastAPI项目、锁定依赖、dev/test scripts、CI可选，health endpoint；核查ffmpeg与实际OS。

- 设计约束: 使用共享契约；不伪造数据；保留已通过版本；不提前实现后续支线。

- I/O: 按所引用模块的类型、真实输入或明确模拟fixture；输出可审查状态、错误及证据。

- 异常及备选: 依赖不兼容换同类维护版本；不伪造启动；记录失败并回归。

- 测试命令: `npm run test:core`；按 TESTING 追加对应真实/故障用例。A01 建立命令；增强任务在独立目录运行专属测试并由A最终回归。

- 验收: 本地真实启动两服务、health 200、最小测试通过；记录安装命令。

- 交付: 实现、测试、命令及退出码、报告、diff/commit。

- 后续关联: A02



## A02 | 冻结共享契约

- [x] **Status: DONE** | Owner: A | Priority: P0 | Stage: M0

- Dependencies: A01

- Objective: 冻结共享契约；可独立测试并符合当前阶段。

- 必读: AGENTS.md; docs/CONTRACTS.md; docs/CONTRACTS.md; docs/FAILURE_POLICY.md

- 允许修改: src/packages/contracts/**; src/tests/fixtures/**; src/tests/contracts/**；共享文件仅A。

- 实现要求: schema生成Python/TS类型或运行校验，定义MediaProvider、VisionProvider、Studio接口，发布fixture与版本。

- 设计约束: 使用共享契约；不伪造数据；保留已通过版本；不提前实现后续支线。

- I/O: 按所引用模块的类型、真实输入或明确模拟fixture；输出可审查状态、错误及证据。

- 异常及备选: 不破坏schema；不明确字段先A审查；记录失败并回归。

- 测试命令: `npm run test:core`；按 TESTING 追加对应真实/故障用例。A01 建立命令；增强任务在独立目录运行专属测试并由A最终回归。

- 验收: 正反例通过，接口可供B/C独立使用；记录基准commit。

- 交付: 实现、测试、命令及退出码、报告、diff/commit。

- 后续关联: A03, A07, B01, C01, C08



## A03 | 建赛、角色与素材元数据

- [x] **Status: DONE** | Owner: A | Priority: P0 | Stage: M0

- Dependencies: A02

- Objective: 建赛、角色与素材元数据；可独立测试并符合当前阶段。

- 必读: AGENTS.md; docs/CONTRACTS.md; docs/DEPLOYMENT.md; docs/CONTRACTS.md; docs/FAILURE_POLICY.md

- 允许修改: src/apps/server/**; src/apps/web/**; src/packages/session_core/**; src/tests/core/**；共享文件仅A。

- 实现要求: SQLite迁移、Match/SportConfig/Player、Host身份、权限、许可声明、输入校验。

- 设计约束: 使用共享契约；不伪造数据；保留已通过版本；不提前实现后续支线。

- I/O: 按所引用模块的类型、真实输入或明确模拟fixture；输出可审查状态、错误及证据。

- 异常及备选: 手动录入，无外部API；记录失败并回归。

- 测试命令: `npm run test:core`；按 TESTING 追加对应真实/故障用例。A01 建立命令；增强任务在独立目录运行专属测试并由A最终回归。

- 验收: 创建4名球员，重启恢复，未授权拒绝。

- 交付: 实现、测试、命令及退出码、报告、diff/commit。

- 后续关联: A04



## A04 | 真实视频导入与PTS

- [x] **Status: DONE** | Owner: A | Priority: P0 | Stage: M0

- Dependencies: A03

- Objective: 真实视频导入与PTS；可独立测试并符合当前阶段。

- 必读: AGENTS.md; docs/BUSINESS_LOGIC.md §1; docs/CONTRACTS.md; docs/FAILURE_POLICY.md

- 允许修改: src/apps/server/**; src/apps/web/**; src/packages/session_core/**; src/tests/core/**；共享文件仅A。

- 实现要求: 上传限制、安全路径、ffprobe、真实PTS及代理映射、授权Range播放。

- 设计约束: 使用共享契约；不伪造数据；保留已通过版本；不提前实现后续支线。

- I/O: 按所引用模块的类型、真实输入或明确模拟fixture；输出可审查状态、错误及证据。

- 异常及备选: 可播原片，不能解析的素材明确失败；记录失败并回归。

- 测试命令: `python -m pytest src/tests -q`；按 TESTING 追加对应真实/故障用例。A01 建立命令；增强任务在独立目录运行专属测试并由A最终回归。

- 验收: 授权真实MP4播放；VFR/坏文件/越权测试；seek证据。

- 交付: 实现、测试、命令及退出码、报告、diff/commit。

- 后续关联: A05



## A05 | 基础复盘与回合编辑

- [x] **Status: DONE** | Owner: A | Priority: P0 | Stage: M0

- Dependencies: A04

- Objective: 基础复盘与回合编辑；可独立测试并符合当前阶段。

- 必读: AGENTS.md; docs/BUSINESS_LOGIC.md §2; docs/CONTRACTS.md; docs/FAILURE_POLICY.md

- 允许修改: src/apps/server/**; src/apps/web/**; src/packages/session_core/**; src/tests/core/**；共享文件仅A。

- 实现要求: 本机播放、真实PTS逐帧、回合增删、保存与重开。

- 设计约束: 使用共享契约；不伪造数据；保留已通过版本；不提前实现后续支线。

- I/O: 按所引用模块的类型、真实输入或明确模拟fixture；输出可审查状态、错误及证据。

- 异常及备选: 无自动切分，保留手动；记录失败并回归。

- 测试命令: `npm run test:e2e`；按 TESTING 追加对应真实/故障用例。A01 建立命令；增强任务在独立目录运行专属测试并由A最终回归。

- 验收: 真实视频回合定位并恢复，M0可运行。

- 交付: 实现、测试、命令及退出码、报告、diff/commit。

- 后续关联: A06, A07



## A06 | 时间点批注

- [x] **Status: DONE** | Owner: A | Priority: P0 | Stage: M1

- Dependencies: A05

- Objective: 时间点批注；可独立测试并符合当前阶段。

- 必读: AGENTS.md; docs/BUSINESS_LOGIC.md §2; docs/CONTRACTS.md; docs/FAILURE_POLICY.md

- 允许修改: src/apps/server/**; src/apps/web/**; src/packages/session_core/**; src/tests/core/**；共享文件仅A。

- 实现要求: 原片归一化坐标、文字、版本、作者，点击跳对应帧。

- 设计约束: 使用共享契约；不伪造数据；保留已通过版本；不提前实现后续支线。

- I/O: 按所引用模块的类型、真实输入或明确模拟fixture；输出可审查状态、错误及证据。

- 异常及备选: 文字时间批注，无空间依赖；记录失败并回归。

- 测试命令: `npm run test:core`；按 TESTING 追加对应真实/故障用例。A01 建立命令；增强任务在独立目录运行专属测试并由A最终回归。

- 验收: 批注保存、重开、越界拒绝。

- 交付: 实现、测试、命令及退出码、报告、diff/commit。

- 后续关联: A09



## A07 | 独立战术分支编辑

- [x] **Status: DONE** | Owner: A | Priority: P0 | Stage: M1

- Dependencies: A02, A05

- Objective: 独立战术分支编辑；可独立测试并符合当前阶段。

- 必读: AGENTS.md; docs/BUSINESS_LOGIC.md §8; docs/CONTRACTS.md; docs/FAILURE_POLICY.md

- 允许修改: src/packages/analytics/**; src/tests/analytics/**; src/apps/web/**; src/apps/server/**；共享文件仅A。

- 实现要求: 场地模板、拖拽假设位置、参数、持久化，禁止改实际数据。

- 设计约束: 使用共享契约；不伪造数据；保留已通过版本；不提前实现后续支线。

- I/O: 按所引用模块的类型、真实输入或明确模拟fixture；输出可审查状态、错误及证据。

- 异常及备选: 纯战术模式，显式假设；记录失败并回归。

- 测试命令: `npm run test:core`；按 TESTING 追加对应真实/故障用例。A01 建立命令；增强任务在独立目录运行专属测试并由A最终回归。

- 验收: 分支创建/编辑/恢复，真实视频不被改变。

- 交付: 实现、测试、命令及退出码、报告、diff/commit。

- 后续关联: A08



## A08 | 可达域与比较算法

- [x] **Status: DONE** | Owner: A | Priority: P0 | Stage: M1

- Dependencies: A07

- Objective: 可达域与比较算法；可独立测试并符合当前阶段。

- 必读: AGENTS.md; docs/BUSINESS_LOGIC.md §8; docs/CONTRACTS.md; docs/FAILURE_POLICY.md

- 允许修改: src/packages/analytics/**; src/tests/analytics/**; src/apps/web/**; src/apps/server/**；共享文件仅A。

- 实现要求: 面积加权网格、并集交集空缺、零速度、半场、报告假设。

- 设计约束: 使用共享契约；不伪造数据；保留已通过版本；不提前实现后续支线。

- I/O: 按所引用模块的类型、真实输入或明确模拟fixture；输出可审查状态、错误及证据。

- 异常及备选: 无真实点只纯战术；记录失败并回归。

- 测试命令: `npm run test:core`；按 TESTING 追加对应真实/故障用例。A01 建立命令；增强任务在独立目录运行专属测试并由A最终回归。

- 验收: T09手算及边界，拖拽指标更新。

- 交付: 实现、测试、命令及退出码、报告、diff/commit。

- 后续关联: A09, A18



## A09 | 权威命令与事件

- [x] **Status: DONE** | Owner: A | Priority: P0 | Stage: M2

- Dependencies: A06, A08

- Objective: 权威命令与事件；可独立测试并符合当前阶段。

- 必读: AGENTS.md; docs/BUSINESS_LOGIC.md §9; docs/CONTRACTS.md; docs/CONTRACTS.md; docs/FAILURE_POLICY.md

- 允许修改: src/apps/server/**; src/apps/web/**; src/packages/session_core/**; src/tests/core/**；共享文件仅A。

- 实现要求: role/base_rev/op_id/seq事务、ACK、409、幂等、广播。

- 设计约束: 使用共享契约；不伪造数据；保留已通过版本；不提前实现后续支线。

- I/O: 按所引用模块的类型、真实输入或明确模拟fixture；输出可审查状态、错误及证据。

- 异常及备选: 本机保存，不宣称多人；记录失败并回归。

- 测试命令: `python -m pytest src/tests -q`；按 TESTING 追加对应真实/故障用例。A01 建立命令；增强任务在独立目录运行专属测试并由A最终回归。

- 验收: 重复、过期、越权、两编辑者冲突正确。

- 交付: 实现、测试、命令及退出码、报告、diff/commit。

- 后续关联: A10



## A10 | 多人房间和WebSocket

- [x] **Status: DONE** | Owner: A | Priority: P0 | Stage: M2

- Dependencies: A09

- Objective: 多人房间和WebSocket；可独立测试并符合当前阶段。

- 必读: AGENTS.md; docs/BUSINESS_LOGIC.md §9; docs/CONTRACTS.md; docs/FAILURE_POLICY.md

- 允许修改: src/apps/server/**; src/apps/web/**; src/packages/session_core/**; src/tests/core/**；共享文件仅A。

- 实现要求: 短期token、授权素材、快照/增量、连接状态。

- 设计约束: 使用共享契约；不伪造数据；保留已通过版本；不提前实现后续支线。

- I/O: 按所引用模块的类型、真实输入或明确模拟fixture；输出可审查状态、错误及证据。

- 异常及备选: 本地模式；M2未过；记录失败并回归。

- 测试命令: `python -m pytest src/tests -q`；按 TESTING 追加对应真实/故障用例。A01 建立命令；增强任务在独立目录运行专属测试并由A最终回归。

- 验收: 两浏览器真实加入；越权及撤权测试。

- 交付: 实现、测试、命令及退出码、报告、diff/commit。

- 后续关联: A11



## A11 | 跟随/自由播放与重连

- [x] **Status: DONE** | Owner: A | Priority: P0 | Stage: M2

- Dependencies: A10

- Objective: 跟随/自由播放与重连；可独立测试并符合当前阶段。

- 必读: AGENTS.md; docs/BUSINESS_LOGIC.md §2/9; docs/CONTRACTS.md; docs/FAILURE_POLICY.md

- 允许修改: src/apps/server/**; src/apps/web/**; src/packages/session_core/**; src/tests/core/**；共享文件仅A。

- 实现要求: 主控时钟、速率、seek、重启暂停、离线草稿。

- 设计约束: 使用共享契约；不伪造数据；保留已通过版本；不提前实现后续支线。

- I/O: 按所引用模块的类型、真实输入或明确模拟fixture；输出可审查状态、错误及证据。

- 异常及备选: 自由本地回放；记录失败并回归。

- 测试命令: `npm run test:e2e`；按 TESTING 追加对应真实/故障用例。A01 建立命令；增强任务在独立目录运行专属测试并由A最终回归。

- 验收: T07双端同步、断网10s恢复、不覆盖。

- 交付: 实现、测试、命令及退出码、报告、diff/commit。

- 后续关联: A12



## A12 | 视频协作独立交付门

- [ ] **Status: BLOCKED** | Owner: A | Priority: P0 | Stage: M2

- Dependencies: A11

- Objective: 视频协作独立交付门；可独立测试并符合当前阶段。

- 必读: AGENTS.md; docs/MVP.md; docs/TESTING.md; docs/CONTRACTS.md; docs/FAILURE_POLICY.md

- 允许修改: src/apps/server/**; src/apps/web/**; src/packages/session_core/**; src/tests/core/**；共享文件仅A。

- 实现要求: 执行真实素材双端批注/战术分支/保存，产出M2报告。

- 设计约束: 使用共享契约；不伪造数据；保留已通过版本；不提前实现后续支线。

- I/O: 按所引用模块的类型、真实输入或明确模拟fixture；输出可审查状态、错误及证据。

- 异常及备选: 未通过发布本地部分版；记录失败并回归。

- 测试命令: `npm run test:e2e`；按 TESTING 追加对应真实/故障用例。A01 建立命令；增强任务在独立目录运行专属测试并由A最终回归。

- 验收: 两个真实设备、冲突与断线证据；关闭视觉。

- 交付: 实现、测试、命令及退出码、报告、diff/commit。

- 后续关联: A13



## A13 | 人工标定与误差检查

- [ ] **Status: BLOCKED** | Owner: A | Priority: P0 | Stage: M3

- Dependencies: A12

- Objective: 人工标定与误差检查；可独立测试并符合当前阶段。

- 必读: AGENTS.md; docs/BUSINESS_LOGIC.md §3; docs/CONTRACTS.md; docs/FAILURE_POLICY.md

- 允许修改: src/packages/geometry/**; src/tests/geometry/**; src/apps/server/**; src/apps/web/**；共享文件仅A。

- 实现要求: 6+拟合、6+独立点、H/RANSAC、P95、失效版本。

- 设计约束: 使用共享契约；不伪造数据；保留已通过版本；不提前实现后续支线。

- I/O: 按所引用模块的类型、真实输入或明确模拟fixture；输出可审查状态、错误及证据。

- 异常及备选: 保留M2视频，禁止米制；记录失败并回归。

- 测试命令: `python -m pytest src/tests -q`；按 TESTING 追加对应真实/故障用例。A01 建立命令；增强任务在独立目录运行专属测试并由A最终回归。

- 验收: T01实测独立点 P95≤0.4m；拒绝退化。

- 交付: 实现、测试、命令及退出码、报告、diff/commit。

- 后续关联: A14



## A14 | 人工关键帧与球员ID

- [ ] **Status: BLOCKED** | Owner: A | Priority: P0 | Stage: M3

- Dependencies: A13

- Objective: 人工关键帧与球员ID；可独立测试并符合当前阶段。

- 必读: AGENTS.md; docs/BUSINESS_LOGIC.md §4; docs/CONTRACTS.md; docs/FAILURE_POLICY.md

- 允许修改: src/packages/geometry/**; src/tests/geometry/**; src/apps/server/**; src/apps/web/**；共享文件仅A。

- 实现要求: 真实帧脚点点击/遮挡/身份，像素变换、候选。

- 设计约束: 使用共享契约；不伪造数据；保留已通过版本；不提前实现后续支线。

- I/O: 按所引用模块的类型、真实输入或明确模拟fixture；输出可审查状态、错误及证据。

- 异常及备选: 遮挡标缺失，不补假点；记录失败并回归。

- 测试命令: `npm run test:core`；按 TESTING 追加对应真实/故障用例。A01 建立命令；增强任务在独立目录运行专属测试并由A最终回归。

- 验收: 真实回合5时刻×4人，缺失显式；可修改候选。

- 交付: 实现、测试、命令及退出码、报告、diff/commit。

- 后续关联: A15



## A15 | 轨迹版本和插值

- [ ] **Status: BLOCKED** | Owner: A | Priority: P0 | Stage: M3

- Dependencies: A14

- Objective: 轨迹版本和插值；可独立测试并符合当前阶段。

- 必读: AGENTS.md; docs/BUSINESS_LOGIC.md §4; docs/CONTRACTS.md; docs/FAILURE_POLICY.md

- 允许修改: src/packages/geometry/**; src/tests/geometry/**; src/apps/server/**; src/apps/web/**；共享文件仅A。

- 实现要求: Host发布不可变revision，短间隔插值，long gap不补。

- 设计约束: 使用共享契约；不伪造数据；保留已通过版本；不提前实现后续支线。

- I/O: 按所引用模块的类型、真实输入或明确模拟fixture；输出可审查状态、错误及证据。

- 异常及备选: 保留关键帧，关闭连续轨迹；记录失败并回归。

- 测试命令: `npm run test:core`；按 TESTING 追加对应真实/故障用例。A01 建立命令；增强任务在独立目录运行专属测试并由A最终回归。

- 验收: ID纠正产生新版本，原观测不变；不跨镜头。

- 交付: 实现、测试、命令及退出码、报告、diff/commit。

- 后续关联: A16



## A16 | 视频与米制球场联动

- [ ] **Status: BLOCKED** | Owner: A | Priority: P0 | Stage: M3

- Dependencies: A15

- Objective: 视频与米制球场联动；可独立测试并符合当前阶段。

- 必读: AGENTS.md; docs/BUSINESS_LOGIC.md §3/4; docs/UX_SPEC.md; docs/CONTRACTS.md; docs/FAILURE_POLICY.md

- 允许修改: src/packages/geometry/**; src/tests/geometry/**; src/apps/server/**; src/apps/web/**；共享文件仅A。

- 实现要求: 俯视Canvas/SVG、显示观测/估计/缺失，按时间跳帧。

- 设计约束: 使用共享契约；不伪造数据；保留已通过版本；不提前实现后续支线。

- I/O: 按所引用模块的类型、真实输入或明确模拟fixture；输出可审查状态、错误及证据。

- 异常及备选: 关闭3D，仅2D；标定无效退M2；记录失败并回归。

- 测试命令: `npm run test:e2e`；按 TESTING 追加对应真实/故障用例。A01 建立命令；增强任务在独立目录运行专属测试并由A最终回归。

- 验收: 真实四人点与原视频对应，来源可见，M3门。

- 交付: 实现、测试、命令及退出码、报告、diff/commit。

- 后续关联: A17



## A17 | 运动统计与质量

- [ ] **Status: BLOCKED** | Owner: A | Priority: P0 | Stage: M4

- Dependencies: A16

- Objective: 运动统计与质量；可独立测试并符合当前阶段。

- 必读: AGENTS.md; docs/BUSINESS_LOGIC.md §7; docs/CONTRACTS.md; docs/FAILURE_POLICY.md

- 允许修改: src/packages/analytics/**; src/tests/analytics/**; src/apps/web/**; src/apps/server/**；共享文件仅A。

- 实现要求: 覆盖、有效距离、热图/点密度、搭档间距、缺失和局部指标。

- 设计约束: 使用共享契约；不伪造数据；保留已通过版本；不提前实现后续支线。

- I/O: 按所引用模块的类型、真实输入或明确模拟fixture；输出可审查状态、错误及证据。

- 异常及备选: 只显示有效点和覆盖；记录失败并回归。

- 测试命令: `npm run test:core`；按 TESTING 追加对应真实/故障用例。A01 建立命令；增强任务在独立目录运行专属测试并由A最终回归。

- 验收: 合成手算一致；真实回合指标可追溯，低覆盖不冒充全程。

- 交付: 实现、测试、命令及退出码、报告、diff/commit。

- 后续关联: A18



## A18 | 真实回合与假设比较

- [ ] **Status: BLOCKED** | Owner: A | Priority: P0 | Stage: M4

- Dependencies: A17, A08

- Objective: 真实回合与假设比较；可独立测试并符合当前阶段。

- 必读: AGENTS.md; docs/BUSINESS_LOGIC.md §8; docs/CONTRACTS.md; docs/FAILURE_POLICY.md

- 允许修改: src/packages/analytics/**; src/tests/analytics/**; src/apps/web/**; src/apps/server/**；共享文件仅A。

- 实现要求: branch绑定revision/time，实际/假设隔离、共享比较。

- 设计约束: 使用共享契约；不伪造数据；保留已通过版本；不提前实现后续支线。

- I/O: 按所引用模块的类型、真实输入或明确模拟fixture；输出可审查状态、错误及证据。

- 异常及备选: 纯战术明确标记，实际缺失不补；记录失败并回归。

- 测试命令: `npm run test:e2e`；按 TESTING 追加对应真实/故障用例。A01 建立命令；增强任务在独立目录运行专属测试并由A最终回归。

- 验收: 两端改假设指标更新，真实revision不变。

- 交付: 实现、测试、命令及退出码、报告、diff/commit。

- 后续关联: A19



## A19 | 复盘报告与导出

- [ ] **Status: BLOCKED** | Owner: A | Priority: P0 | Stage: M4

- Dependencies: A18

- Objective: 复盘报告与导出；可独立测试并符合当前阶段。

- 必读: AGENTS.md; docs/BUSINESS_LOGIC.md §10; docs/CONTRACTS.md; docs/FAILURE_POLICY.md

- 允许修改: src/apps/server/**; src/apps/web/**; src/packages/session_core/**; src/tests/core/**；共享文件仅A。

- 实现要求: JSON/CSV/HTML导出、回合、数据来源、版本、假设、许可过滤。

- 设计约束: 使用共享契约；不伪造数据；保留已通过版本；不提前实现后续支线。

- I/O: 按所引用模块的类型、真实输入或明确模拟fixture；输出可审查状态、错误及证据。

- 异常及备选: 只导出结构化记录；记录失败并回归。

- 测试命令: `python -m pytest src/tests -q`；按 TESTING 追加对应真实/故障用例。A01 建立命令；增强任务在独立目录运行专属测试并由A最终回归。

- 验收: 授权真实回合导出重开，报告数字与源一致。

- 交付: 实现、测试、命令及退出码、报告、diff/commit。

- 后续关联: A20



## A20 | 故障注入与恢复

- [ ] **Status: BLOCKED** | Owner: A | Priority: P0 | Stage: M4

- Dependencies: A19

- Objective: 故障注入与恢复；可独立测试并符合当前阶段。

- 必读: AGENTS.md; docs/FAILURE_POLICY.md; docs/TESTING.md; docs/CONTRACTS.md; docs/FAILURE_POLICY.md

- 允许修改: src/apps/server/**; src/apps/web/**; src/packages/session_core/**; src/tests/core/**；共享文件仅A。

- 实现要求: CV禁用/标定失效/视频错误/断线/过期/权限，安全与隐私。

- 设计约束: 使用共享契约；不伪造数据；保留已通过版本；不提前实现后续支线。

- I/O: 按所引用模块的类型、真实输入或明确模拟fixture；输出可审查状态、错误及证据。

- 异常及备选: 明确最高已验收阶段；记录失败并回归。

- 测试命令: `npm run test:e2e`；按 TESTING 追加对应真实/故障用例。A01 建立命令；增强任务在独立目录运行专属测试并由A最终回归。

- 验收: T10通过；禁用全部增强后完整主线。

- 交付: 实现、测试、命令及退出码、报告、diff/commit。

- 后续关联: A21



## A21 | 独立MVP真实验收

- [ ] **Status: BLOCKED** | Owner: A | Priority: P0 | Stage: M4

- Dependencies: A20

- Objective: 独立MVP真实验收；可独立测试并符合当前阶段。

- 必读: AGENTS.md; docs/MVP.md; docs/TESTING.md; docs/CONTRACTS.md; docs/FAILURE_POLICY.md

- 允许修改: src/apps/server/**; src/apps/web/**; src/packages/session_core/**; src/tests/core/**; docs/; README.md; src/README.md；共享文件仅A。

- 实现要求: 执行G4，真实授权双打、真实标定/人工点、两设备、比较报告。

- 设计约束: 使用共享契约；不伪造数据；保留已通过版本；不提前实现后续支线。

- I/O: 按所引用模块的类型、真实输入或明确模拟fixture；输出可审查状态、错误及证据。

- 异常及备选: BLOCKED或诚实部分提交；不降低门；记录失败并回归。

- 测试命令: `npm run test:e2e`；按 TESTING 追加对应真实/故障用例。A01 建立命令；增强任务在独立目录运行专属测试并由A最终回归。

- 验收: T01/T07/T08/T09/T10证据；真实通过才DONE。

- 交付: 实现、测试、命令及退出码、报告、diff/commit。

- 后续关联: A22, A23



## A22 | 基础自动视觉Provider

- [ ] **Status: BLOCKED** | Owner: A | Priority: P1 | Stage: M5

- Dependencies: A21

- Objective: 基础自动视觉Provider；可独立测试并符合当前阶段。

- 必读: AGENTS.md; docs/BUSINESS_LOGIC.md §5; docs/TESTING.md; docs/CONTRACTS.md; docs/FAILURE_POLICY.md

- 允许修改: src/packages/providers/**; src/apps/server/**; src/apps/web/**; src/tests/providers/**；共享文件仅A。

- 实现要求: 实际HOG/授权ONNX基线，离线job、候选映射、人工复核；跑独立holdout。

- 设计约束: 使用共享契约；不伪造数据；保留已通过版本；不提前实现后续支线。

- I/O: 按所引用模块的类型、真实输入或明确模拟fixture；输出可审查状态、错误及证据。

- 异常及备选: 关闭CV，保持人工；记录失败并回归。

- 测试命令: `python -m pytest src/tests -q`；按 TESTING 追加对应真实/故障用例。A01 建立命令；增强任务在独立目录运行专属测试并由A最终回归。

- 验收: T03/T04真实自动门；A单独可测；失败记录不影响M4。

- 交付: 实现、测试、命令及退出码、报告、diff/commit。

- 后续关联: 最终集成/报告



## A23 | 最终发布与选择性增强集成

- [ ] **Status: BLOCKED** | Owner: A | Priority: P2 | Stage: M6

- Dependencies: A21

- Objective: 最终发布与选择性增强集成；可独立测试并符合当前阶段。

- 必读: AGENTS.md; docs/DEPLOYMENT.md; product/demo.md; docs/CONTRACTS.md; docs/FAILURE_POLICY.md

- 允许修改: README.md; src/README.md; product/README.md; docs/**; src/apps/**; package*.json；共享文件仅A。

- 实现要求: 整合实际通过的增强，不强依赖任一B/C；三README、许可、部署、安全、真实/备用演示。

- 设计约束: 使用共享契约；不伪造数据；保留已通过版本；不提前实现后续支线。

- I/O: 按所引用模块的类型、真实输入或明确模拟fixture；输出可审查状态、错误及证据。

- 异常及备选: 未通过增强禁用，部分提交诚实说明；记录失败并回归。

- 测试命令: `npm run test:e2e`；按 TESTING 追加对应真实/故障用例。A01 建立命令；增强任务在独立目录运行专属测试并由A最终回归。

- 验收: G6真实复现，明确M4/M5/支线实际等级。

- 交付: 实现、测试、命令及退出码、报告、diff/commit。

- 后续关联: 最终集成/报告



## B01 | 真实数据与检测基线

- [ ] **Status: BLOCKED** | Owner: B | Priority: P1 | Stage: M5

- Dependencies: A02

- Objective: 真实数据与检测基线；可独立测试并符合当前阶段。

- 必读: AGENTS.md; docs/TESTING.md; docs/BUSINESS_LOGIC.md §5/6; docs/CONTRACTS.md; docs/FAILURE_POLICY.md

- 允许修改: src/plugins/vision/**; src/tests/vision/**；共享文件仅A。

- 实现要求: 建立授权清单、session split、CPU/GPU实测，预训练检测候选。

- 设计约束: 使用共享契约；不伪造数据；保留已通过版本；不提前实现后续支线。

- I/O: 按所引用模块的类型、真实输入或明确模拟fixture；输出可审查状态、错误及证据。

- 异常及备选: 无权重/许可用HOG诊断或BLOCKED；记录失败并回归。

- 测试命令: `python -m pytest src/tests -q`；按 TESTING 追加对应真实/故障用例。A01 建立命令；增强任务在独立目录运行专属测试并由A最终回归。

- 验收: 独立推理60s，留出检测报告、许可。

- 交付: 实现、测试、命令及退出码、报告、diff/commit。

- 后续关联: B02, B03, B08



## B02 | 单机追踪与身份评估

- [ ] **Status: BLOCKED** | Owner: B | Priority: P1 | Stage: M5

- Dependencies: B01

- Objective: 单机追踪与身份评估；可独立测试并符合当前阶段。

- 必读: AGENTS.md; docs/TESTING.md; docs/BUSINESS_LOGIC.md §5/6; docs/CONTRACTS.md; docs/FAILURE_POLICY.md

- 允许修改: src/plugins/vision/**; src/tests/vision/**；共享文件仅A。

- 实现要求: ByteTrack或关联、ID映射、缺失和交叉。

- 设计约束: 使用共享契约；不伪造数据；保留已通过版本；不提前实现后续支线。

- I/O: 按所引用模块的类型、真实输入或明确模拟fixture；输出可审查状态、错误及证据。

- 异常及备选: 人工纠正，不强配；记录失败并回归。

- 测试命令: `python -m pytest src/tests -q`；按 TESTING 追加对应真实/故障用例。A01 建立命令；增强任务在独立目录运行专属测试并由A最终回归。

- 验收: 真实IDF1、coverage、switches，T04。

- 交付: 实现、测试、命令及退出码、报告、diff/commit。

- 后续关联: B04, B05



## B03 | 足点与姿态增强

- [ ] **Status: TODO** | Owner: B | Priority: P1 | Stage: M5

- Dependencies: B01

- Objective: 足点与姿态增强；可独立测试并符合当前阶段。

- 必读: AGENTS.md; docs/TESTING.md; docs/BUSINESS_LOGIC.md §5/6; docs/CONTRACTS.md; docs/FAILURE_POLICY.md

- 允许修改: src/plugins/vision/**; src/tests/vision/**；共享文件仅A。

- 实现要求: 接地/遮挡识别、脚点与bbox代理分离。

- 设计约束: 使用共享契约；不伪造数据；保留已通过版本；不提前实现后续支线。

- I/O: 按所引用模块的类型、真实输入或明确模拟fixture；输出可审查状态、错误及证据。

- 异常及备选: bbox低可信/人工；记录失败并回归。

- 测试命令: `python -m pytest src/tests -q`；按 TESTING 追加对应真实/故障用例。A01 建立命令；增强任务在独立目录运行专属测试并由A最终回归。

- 验收: 足点误差对比，失败样本。

- 交付: 实现、测试、命令及退出码、报告、diff/commit。

- 后续关联: B05



## B04 | 模型优化和消融

- [ ] **Status: TODO** | Owner: B | Priority: P1 | Stage: M5

- Dependencies: B02

- Objective: 模型优化和消融；可独立测试并符合当前阶段。

- 必读: AGENTS.md; docs/TESTING.md; docs/BUSINESS_LOGIC.md §5/6; docs/CONTRACTS.md; docs/FAILURE_POLICY.md

- 允许修改: src/plugins/vision/**; src/tests/vision/**；共享文件仅A。

- 实现要求: 先阈值ROI、若有证据再微调，隔离holdout。

- 设计约束: 使用共享契约；不伪造数据；保留已通过版本；不提前实现后续支线。

- I/O: 按所引用模块的类型、真实输入或明确模拟fixture；输出可审查状态、错误及证据。

- 异常及备选: 保留基线或关闭；记录失败并回归。

- 测试命令: `python -m pytest src/tests -q`；按 TESTING 追加对应真实/故障用例。A01 建立命令；增强任务在独立目录运行专属测试并由A最终回归。

- 验收: T03/T04基线对照与复现。

- 交付: 实现、测试、命令及退出码、报告、diff/commit。

- 后续关联: 最终集成/报告



## B05 | 候选审查适配器

- [ ] **Status: TODO** | Owner: B | Priority: P1 | Stage: M5

- Dependencies: B02, B03

- Objective: 候选审查适配器；可独立测试并符合当前阶段。

- 必读: AGENTS.md; docs/TESTING.md; docs/BUSINESS_LOGIC.md §5/6; docs/CONTRACTS.md; docs/FAILURE_POLICY.md

- 允许修改: src/plugins/vision/**; src/tests/vision/**；共享文件仅A。

- 实现要求: 输出schema候选和job状态、可禁用接口。

- 设计约束: 使用共享契约；不伪造数据；保留已通过版本；不提前实现后续支线。

- I/O: 按所引用模块的类型、真实输入或明确模拟fixture；输出可审查状态、错误及证据。

- 异常及备选: A基础provider/人工；记录失败并回归。

- 测试命令: `python -m pytest src/tests -q`；按 TESTING 追加对应真实/故障用例。A01 建立命令；增强任务在独立目录运行专属测试并由A最终回归。

- 验收: fixtures契约及真实片，主干不改。

- 交付: 实现、测试、命令及退出码、报告、diff/commit。

- 后续关联: B06, B10



## B06 | 双机同步

- [ ] **Status: BLOCKED** | Owner: B | Priority: P2 | Stage: M6

- Dependencies: B05

- Objective: 双机同步；可独立测试并符合当前阶段。

- 必读: AGENTS.md; docs/TESTING.md; docs/BUSINESS_LOGIC.md §5/6; docs/CONTRACTS.md; docs/FAILURE_POLICY.md

- 允许修改: src/plugins/vision/**; src/tests/vision/**；共享文件仅A。

- 实现要求: 真实同时录制PTS、首尾+独立事件拟合。

- 设计约束: 使用共享契约；不伪造数据；保留已通过版本；不提前实现后续支线。

- I/O: 按所引用模块的类型、真实输入或明确模拟fixture；输出可审查状态、错误及证据。

- 异常及备选: 单机；记录失败并回归。

- 测试命令: `python -m pytest src/tests -q`；按 TESTING 追加对应真实/故障用例。A01 建立命令；增强任务在独立目录运行专属测试并由A最终回归。

- 验收: T02通过。

- 交付: 实现、测试、命令及退出码、报告、diff/commit。

- 后续关联: B07



## B07 | 多机身份融合

- [ ] **Status: TODO** | Owner: B | Priority: P2 | Stage: M6

- Dependencies: B06

- Objective: 多机身份融合；可独立测试并符合当前阶段。

- 必读: AGENTS.md; docs/TESTING.md; docs/BUSINESS_LOGIC.md §5/6; docs/CONTRACTS.md; docs/FAILURE_POLICY.md

- 允许修改: src/plugins/vision/**; src/tests/vision/**；共享文件仅A。

- 实现要求: 门控/权重/冲突、对照实验。

- 设计约束: 使用共享契约；不伪造数据；保留已通过版本；不提前实现后续支线。

- I/O: 按所引用模块的类型、真实输入或明确模拟fixture；输出可审查状态、错误及证据。

- 异常及备选: 单机；记录失败并回归。

- 测试命令: `python -m pytest src/tests -q`；按 TESTING 追加对应真实/故障用例。A01 建立命令；增强任务在独立目录运行专属测试并由A最终回归。

- 验收: T05有效性报告。

- 交付: 实现、测试、命令及退出码、报告、diff/commit。

- 后续关联: B09



## B08 | 羽毛球轨迹

- [ ] **Status: TODO** | Owner: B | Priority: P2 | Stage: M6

- Dependencies: B01

- Objective: 羽毛球轨迹；可独立测试并符合当前阶段。

- 必读: AGENTS.md; docs/TESTING.md; docs/BUSINESS_LOGIC.md §5/6; docs/CONTRACTS.md; docs/FAILURE_POLICY.md

- 允许修改: src/plugins/vision/**; src/tests/vision/**；共享文件仅A。

- 实现要求: 授权TrackNet权重、可见/缺失、独立球数据。

- 设计约束: 使用共享契约；不伪造数据；保留已通过版本；不提前实现后续支线。

- I/O: 按所引用模块的类型、真实输入或明确模拟fixture；输出可审查状态、错误及证据。

- 异常及备选: 隐藏球路；记录失败并回归。

- 测试命令: `python -m pytest src/tests -q`；按 TESTING 追加对应真实/故障用例。A01 建立命令；增强任务在独立目录运行专属测试并由A最终回归。

- 验收: T06指标报告。

- 交付: 实现、测试、命令及退出码、报告、diff/commit。

- 后续关联: 最终集成/报告



## B09 | 真实3D专项

- [ ] **Status: TODO** | Owner: B | Priority: P2 | Stage: M6

- Dependencies: B07

- Objective: 真实3D专项；可独立测试并符合当前阶段。

- 必读: AGENTS.md; docs/TESTING.md; docs/BUSINESS_LOGIC.md §5/6; docs/CONTRACTS.md; docs/FAILURE_POLICY.md

- 允许修改: src/plugins/vision/**; src/tests/vision/**；共享文件仅A。

- 实现要求: 内外参、同步、三角测量，独立真值。

- 设计约束: 使用共享契约；不伪造数据；保留已通过版本；不提前实现后续支线。

- I/O: 按所引用模块的类型、真实输入或明确模拟fixture；输出可审查状态、错误及证据。

- 异常及备选: 仅2D/简化3D；记录失败并回归。

- 测试命令: `python -m pytest src/tests -q`；按 TESTING 追加对应真实/故障用例。A01 建立命令；增强任务在独立目录运行专属测试并由A最终回归。

- 验收: 真实3D误差报告。

- 交付: 实现、测试、命令及退出码、报告、diff/commit。

- 后续关联: 最终集成/报告



## B10 | Live视觉采集

- [ ] **Status: TODO** | Owner: B | Priority: P2 | Stage: M6

- Dependencies: B05

- Objective: Live视觉采集；可独立测试并符合当前阶段。

- 必读: AGENTS.md; docs/TESTING.md; docs/BUSINESS_LOGIC.md §5/6; docs/CONTRACTS.md; docs/FAILURE_POLICY.md

- 允许修改: src/plugins/vision/**; src/tests/vision/**；共享文件仅A。

- 实现要求: 真实相机帧、吞吐、丢帧和延迟。

- 设计约束: 使用共享契约；不伪造数据；保留已通过版本；不提前实现后续支线。

- I/O: 按所引用模块的类型、真实输入或明确模拟fixture；输出可审查状态、错误及证据。

- 异常及备选: 离线Replay；记录失败并回归。

- 测试命令: `python -m pytest src/tests -q`；按 TESTING 追加对应真实/故障用例。A01 建立命令；增强任务在独立目录运行专属测试并由A最终回归。

- 验收: T11实机报告。

- 交付: 实现、测试、命令及退出码、报告、diff/commit。

- 后续关联: 最终集成/报告



## C01 | 专业复盘工作台

- [ ] **Status: TODO** | Owner: C | Priority: P1 | Stage: M5

- Dependencies: A02

- Objective: 专业复盘工作台；可独立测试并符合当前阶段。

- 必读: AGENTS.md; docs/UX_SPEC.md; docs/EXTENSIONS.md; docs/CONTRACTS.md; docs/CONTRACTS.md; docs/FAILURE_POLICY.md

- 允许修改: src/plugins/studio/**; src/tests/studio/**; product/ui/**；共享文件仅A。

- 实现要求: fixture视频/时间轴、来源与质量状态、适配移动。

- 设计约束: 使用共享契约；不伪造数据；保留已通过版本；不提前实现后续支线。

- I/O: 按所引用模块的类型、真实输入或明确模拟fixture；输出可审查状态、错误及证据。

- 异常及备选: A基础UI；记录失败并回归。

- 测试命令: `npm run test:e2e`；按 TESTING 追加对应真实/故障用例。A01 建立命令；增强任务在独立目录运行专属测试并由A最终回归。

- 验收: 独立mock UI且明显模拟，组件测试。

- 交付: 实现、测试、命令及退出码、报告、diff/commit。

- 后续关联: C02, C03, C04



## C02 | 多轨时间轴和同步控制

- [ ] **Status: TODO** | Owner: C | Priority: P1 | Stage: M5

- Dependencies: C01

- Objective: 多轨时间轴和同步控制；可独立测试并符合当前阶段。

- 必读: AGENTS.md; docs/UX_SPEC.md; docs/EXTENSIONS.md; docs/CONTRACTS.md; docs/CONTRACTS.md; docs/FAILURE_POLICY.md

- 允许修改: src/plugins/studio/**; src/tests/studio/**; product/ui/**；共享文件仅A。

- 实现要求: 轨迹/回合/批注/播放，跟随自由。

- 设计约束: 使用共享契约；不伪造数据；保留已通过版本；不提前实现后续支线。

- I/O: 按所引用模块的类型、真实输入或明确模拟fixture；输出可审查状态、错误及证据。

- 异常及备选: 基础时间轴；记录失败并回归。

- 测试命令: `npm run test:e2e`；按 TESTING 追加对应真实/故障用例。A01 建立命令；增强任务在独立目录运行专属测试并由A最终回归。

- 验收: fixture与真实集成分别验证。

- 交付: 实现、测试、命令及退出码、报告、diff/commit。

- 后续关联: C05, C06, C07, C09



## C03 | 交互式战术比较界面

- [ ] **Status: TODO** | Owner: C | Priority: P1 | Stage: M5

- Dependencies: C01

- Objective: 交互式战术比较界面；可独立测试并符合当前阶段。

- 必读: AGENTS.md; docs/UX_SPEC.md; docs/EXTENSIONS.md; docs/CONTRACTS.md; docs/CONTRACTS.md; docs/FAILURE_POLICY.md

- 允许修改: src/plugins/studio/**; src/tests/studio/**; product/ui/**；共享文件仅A。

- 实现要求: 分支拖拽、覆盖图、原始/假设区别。

- 设计约束: 使用共享契约；不伪造数据；保留已通过版本；不提前实现后续支线。

- I/O: 按所引用模块的类型、真实输入或明确模拟fixture；输出可审查状态、错误及证据。

- 异常及备选: A基础战术板；记录失败并回归。

- 测试命令: `npm run test:e2e`；按 TESTING 追加对应真实/故障用例。A01 建立命令；增强任务在独立目录运行专属测试并由A最终回归。

- 验收: T09组件测试和数据隔离。

- 交付: 实现、测试、命令及退出码、报告、diff/commit。

- 后续关联: 最终集成/报告



## C04 | 简化3D复盘

- [ ] **Status: TODO** | Owner: C | Priority: P1 | Stage: M5

- Dependencies: C01

- Objective: 简化3D复盘；可独立测试并符合当前阶段。

- 必读: AGENTS.md; docs/UX_SPEC.md; docs/EXTENSIONS.md; docs/CONTRACTS.md; docs/CONTRACTS.md; docs/FAILURE_POLICY.md

- 允许修改: src/plugins/studio/**; src/tests/studio/**; product/ui/**；共享文件仅A。

- 实现要求: Three.js按地面xy渲染、旋转、选择、来源标签。

- 设计约束: 使用共享契约；不伪造数据；保留已通过版本；不提前实现后续支线。

- I/O: 按所引用模块的类型、真实输入或明确模拟fixture；输出可审查状态、错误及证据。

- 异常及备选: 2D；记录失败并回归。

- 测试命令: `npm run test:e2e`；按 TESTING 追加对应真实/故障用例。A01 建立命令；增强任务在独立目录运行专属测试并由A最终回归。

- 验收: 2D/3D同一点同时间；明确非真实3D。

- 交付: 实现、测试、命令及退出码、报告、diff/commit。

- 后续关联: 最终集成/报告



## C05 | 训练档案

- [ ] **Status: TODO** | Owner: C | Priority: P2 | Stage: M6

- Dependencies: C02

- Objective: 训练档案；可独立测试并符合当前阶段。

- 必读: AGENTS.md; docs/UX_SPEC.md; docs/EXTENSIONS.md; docs/CONTRACTS.md; docs/CONTRACTS.md; docs/FAILURE_POLICY.md

- 允许修改: src/plugins/studio/**; src/tests/studio/**; product/ui/**；共享文件仅A。

- 实现要求: 按条件与coverage比较多场。

- 设计约束: 使用共享契约；不伪造数据；保留已通过版本；不提前实现后续支线。

- I/O: 按所引用模块的类型、真实输入或明确模拟fixture；输出可审查状态、错误及证据。

- 异常及备选: 单场报告；记录失败并回归。

- 测试命令: `npm run test:e2e`；按 TESTING 追加对应真实/故障用例。A01 建立命令；增强任务在独立目录运行专属测试并由A最终回归。

- 验收: 不可比较情况提示。

- 交付: 实现、测试、命令及退出码、报告、diff/commit。

- 后续关联: 最终集成/报告



## C06 | 第二运动配置

- [ ] **Status: TODO** | Owner: C | Priority: P2 | Stage: M6

- Dependencies: C02

- Objective: 第二运动配置；可独立测试并符合当前阶段。

- 必读: AGENTS.md; docs/UX_SPEC.md; docs/EXTENSIONS.md; docs/CONTRACTS.md; docs/CONTRACTS.md; docs/FAILURE_POLICY.md

- 允许修改: src/plugins/studio/**; src/tests/studio/**; product/ui/**；共享文件仅A。

- 实现要求: 篮球/排球模板，基础轨迹与人数配置。

- 设计约束: 使用共享契约；不伪造数据；保留已通过版本；不提前实现后续支线。

- I/O: 按所引用模块的类型、真实输入或明确模拟fixture；输出可审查状态、错误及证据。

- 异常及备选: 羽毛球；记录失败并回归。

- 测试命令: `npm run test:e2e`；按 TESTING 追加对应真实/故障用例。A01 建立命令；增强任务在独立目录运行专属测试并由A最终回归。

- 验收: 第二模板测试，不称专项。

- 交付: 实现、测试、命令及退出码、报告、diff/commit。

- 后续关联: 最终集成/报告



## C07 | 回合切分与视频片段

- [ ] **Status: TODO** | Owner: C | Priority: P2 | Stage: M6

- Dependencies: C02

- Objective: 回合切分与视频片段；可独立测试并符合当前阶段。

- 必读: AGENTS.md; docs/UX_SPEC.md; docs/EXTENSIONS.md; docs/CONTRACTS.md; docs/CONTRACTS.md; docs/FAILURE_POLICY.md

- 允许修改: src/plugins/studio/**; src/tests/studio/**; product/ui/**；共享文件仅A。

- 实现要求: 候选分段、纠正、权限导出。

- 设计约束: 使用共享契约；不伪造数据；保留已通过版本；不提前实现后续支线。

- I/O: 按所引用模块的类型、真实输入或明确模拟fixture；输出可审查状态、错误及证据。

- 异常及备选: 手工回合；记录失败并回归。

- 测试命令: `npm run test:e2e`；按 TESTING 追加对应真实/故障用例。A01 建立命令；增强任务在独立目录运行专属测试并由A最终回归。

- 验收: 人工编辑与PTS对齐。

- 交付: 实现、测试、命令及退出码、报告、diff/commit。

- 后续关联: 最终集成/报告



## C08 | 冰岩活动接口

- [ ] **Status: TODO** | Owner: C | Priority: P2 | Stage: M6

- Dependencies: A02

- Objective: 冰岩活动接口；可独立测试并符合当前阶段。

- 必读: AGENTS.md; docs/UX_SPEC.md; docs/EXTENSIONS.md; docs/CONTRACTS.md; docs/CONTRACTS.md; docs/FAILURE_POLICY.md

- 允许修改: src/plugins/studio/**; src/tests/studio/**; product/ui/**；共享文件仅A。

- 实现要求: 仅授权API，活动元数据映射。

- 设计约束: 使用共享契约；不伪造数据；保留已通过版本；不提前实现后续支线。

- I/O: 按所引用模块的类型、真实输入或明确模拟fixture；输出可审查状态、错误及证据。

- 异常及备选: 手工建赛；记录失败并回归。

- 测试命令: `npm run test:e2e`；按 TESTING 追加对应真实/故障用例。A01 建立命令；增强任务在独立目录运行专属测试并由A最终回归。

- 验收: 实际接口测试；不假设权限。

- 交付: 实现、测试、命令及退出码、报告、diff/commit。

- 后续关联: 最终集成/报告



## C09 | 分享和Live工作台

- [ ] **Status: TODO** | Owner: C | Priority: P2 | Stage: M6

- Dependencies: C02

- Objective: 分享和Live工作台；可独立测试并符合当前阶段。

- 必读: AGENTS.md; docs/UX_SPEC.md; docs/EXTENSIONS.md; docs/CONTRACTS.md; docs/CONTRACTS.md; docs/FAILURE_POLICY.md

- 允许修改: src/plugins/studio/**; src/tests/studio/**; product/ui/**；共享文件仅A。

- 实现要求: 授权链接、只读/权限、实际直播状态UI。

- 设计约束: 使用共享契约；不伪造数据；保留已通过版本；不提前实现后续支线。

- I/O: 按所引用模块的类型、真实输入或明确模拟fixture；输出可审查状态、错误及证据。

- 异常及备选: 本地报告/离线；记录失败并回归。

- 测试命令: `npm run test:e2e`；按 TESTING 追加对应真实/故障用例。A01 建立命令；增强任务在独立目录运行专属测试并由A最终回归。

- 验收: 真实撤权/错误状态、独立fixture。

- 交付: 实现、测试、命令及退出码、报告、diff/commit。

- 后续关联: 最终集成/报告

## Rally 19 后场单机位

- [x] 正常入口逐帧追踪、像素纠错与录屏真片回归。
- [ ] 真人复核可见时长、连续 ID 切换与同帧标注工时后登记样片闭环。正式 M5 另按 T03/T04 验收。[记录](src/tests/vision/R19-REPLAY.md)

- [x] Rally 19 全片几何核查、既有复核房间俯视站位与轨迹、断轨及纠错同步真片回归。

- [x] 首页一键进入独立的 Rally 19 已分析示例，真片回看纠错及重新开启验收通过。

- [x] Rally 19 示例运动分析（A，2026-12-08）完成。首页真片验收覆盖分球员热图、距离、覆盖与纠错刷新。

- [x] R19-ID · 完成截图对应的脚点复核、断点后的尾迹显示修复及 Rally 10 后场全帧诊断。

- [x] OCC-1/2 · Rally 19 单机位遮挡后找回原编号、双裁图脚点和真片页面验证。Rally 10 交叉与正式 M5 留出仍未通过。

- [x] SHOT-1/2 · 首页逐拍、独立补位分支、同场分区检索、双人行动与报告回跳。BD12 四段及伯尔尼连续双打原片已从首页验收。真人计时、独立留出及 WFBARNet 球路导入进入后续验证。

- [x] BALL-1 · BD12 Rally 10 后场二维球候选离线导入、源 PTS 对齐、断线、暂停修订及首页真片验收。两位独立 Agent 完成交叉找帧计时，见[记录](src/tests/vision/BALL-REVIEW.md)。
- [ ] 下一阶段先验证触球候选定位，在陌生授权原片做真人找拍计时、独立标注与 T06 评估。连续全场录像另计切回合工时。

- [x] **Status: DONE** | Owner: A | FLIGHT-1 · 依赖 A02/A05/A09、SHOT-1、BALL-1。单机位逐拍估算、四视角同帧切换、独立改色、保存和手工设点。已用 Rally 19 和独立上传的 Rally 12 真片验证。[操作与证据](docs/FLIGHT.md)

- [x] **Status: DONE** | Owner: A | SPRINT-1 · 交接指定 A05/A06/A18/A19、SHOT 后续。回合归属与换边、批注和报告、素材与邀请提示、快速标拍补录、补位差异与搭档卡，本地回归及排练。

- [x] **Status: DONE** | Owner: A | FLIGHT-2 · 复核 BD12 四段实拍，补有证据的估算端点、单拍覆盖与定位提示，主俯视观测与四视角同帧回放，原片和自带录像回归。

- [ ] **Status: BLOCKED** | Owner: A | GEN-1 · 已完成四类原片基线、补线与方向辅助、本机球检测、触球复核及回归。低位和侧拍自动定位不足，五段首 2 秒触球提名均为 0，缺独立标注与设备真值，不能判定自动验收通过。保留手工复盘和原后场模式。见[实测与证据](src/tests/vision/GENERALIZATION.md)。

- [ ] **Status: BLOCKED** | Owner: A | GEN-2 · 五段展示窗 909 帧补齐并逐帧复核，续算、原始候选、短段和历史复核已接入。B、C3 四点辅助可覆盖展示窗。自动整场仍只有 A，D 横摇仅局部、C2 无可靠映射，球点误检与漏检阻止自动验收。见[实测和本机回放](src/tests/vision/GEN-2.md)。

- [x] **Status: DONE** | Owner: A | SHOW-1 · 首页区分纯原片与缺件，随项目提供四视角球路、四人跟踪和个人热区的互动演示，实拍包和四机位划线已在独立目录通过回放。竖屏从有效辅助帧进入。历史侧拍退出展示，保留失败记录。[入口与限制](docs/SHOWCASE.md)
