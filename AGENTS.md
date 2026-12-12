# AGENTS.md — CourtVision 工程执行规范
读序：本文件→README→product/README→docs/MVP→ARCHITECTURE→BUSINESS_LOGIC→CONTRACTS与schema→FAILURE_POLICY→TESTING→TEAM→UX_SPEC→EXTENSIONS(可选)→DEPLOYMENT→DECISIONS→CODEX_ORCHESTRATION→TODO→PROGRESS及任务fixtures。用户最新要求与比赛规则优先；安全、许可、真实证据不可绕过；PRD范围、MVP门、schema与业务规则、已批准决策、任务说明依次为准。契约与逻辑冲突记录并由A统一，不私自猜测。

默认自主推进，A主导；M4真实人工辅助MVP必须在关闭CV/B/C条件下运行；M5独立自动验收，未通过不能宣传自动识别；M2部分提交非M4。真实数据与模型候选、人工、插值、假设和模拟分开。权威状态仅服务端命令提交；原始观测与战术分支隔离；无合法几何禁止米制数值。模块化单体、接口/静态注册/flags；禁止预建复杂动态插件设施。

可自主决定内部实现、兼容免费依赖、非核心视觉细节；阈值、共享契约、范围变更由A审查并记录，不为通过测试放宽。费用、数据外传、许可不清、公开/推送、破坏性或不可逆操作请人批准。不得提交密钥或私有视频。禁止删除失败测试、假结果、静默删功能、用合成假装实际视频。

执行：检查git status/log和用户修改，运行validate_bundle；用 next_task 取就绪ID；A领取并修改TODO状态IN_PROGRESS和PROGRESS，子Agent只提交报告；按允许路径实现，先测试或复现，真实执行命令，检查失败与回归。全部验收通过才DONE；阻塞写证据和退路，继续不受影响任务。指定任务模式只执行指定ID及必需依赖；默认自主连续执行，不因每任务完成而停。多Agent按docs/CODEX_ORCHESTRATION.md，用户明确委派后实际调用可用工具，隔离写入，A审核合并；无工具串行。无新证据同类修复最多2轮再换方案。禁止覆盖他人改动。上下文丢失从TODO、PROGRESS、DECISIONS、git和测试报告恢复。最终提交须G6，M4及M5分别标真实结果。当前启动包不是运行软件。
