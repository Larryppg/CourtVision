# Codex 主 Agent 与并行子 Agent 执行手册
适用于 Codex 本地项目/CLI 或支持子 Agent 的环境，不依赖 Cursor。资料核查：2026-12-07；官方 [Subagents](https://developers.openai.com/codex/multi-agent/)、[Worktrees](https://developers.openai.com/codex/app/worktrees/)、[AGENTS.md](https://developers.openai.com/codex/guides/agents-md/)。官方支持明确要求委派、等待、追问和关闭子 Agent；worktree 为独立 checkout。版本/权限/客户端有差异，先检查实际可用工具；不保证所有 Codex 界面都能给子 Agent 指定工作目录或自动创建 worktree。不虚构工具调用、Agent ID或进度。本包没有实际启动Codex。

## 模式与权限
默认用户通过 CODEX_START.md 明确授权委派本地开发任务。主 Agent = A/集成者，持有任务图、契约、共享文件和合并权。实际用户指定单人/两人/三人路线决定开发范围，子 Agent 数量不等于人类队员数。主 Agent 可把 A 自身任务中互不依赖的切片委派，但仍负责集成及验收；可同时指派 B/C 增强（仅用户允许该路线时）。默认至多两个执行子 Agent，外加一个只读 reviewer 在有容量时运行；避免多层递归委派和无关任务抢资源。独立审查可使用只读子 Agent；不为简单文件改动强行开 Agent。用户授权仅限本地开发/测试，不含付费、外传、公开发布、推送、危险命令。

## 根 Agent 工作循环
1. 读取 AGENTS、PRD、MVP、契约、任务、进度；核查 git status、工作路径、已有改动、网络/GPU/工具；不覆盖用户修改。运行 validate_bundle 和 next_task。
2. 找出全部依赖 DONE 的任务，先关键主线。为每项分派明确任务ID、基准commit、允许路径、接口、输入输出、验收命令、退路、报告路径；同一文件只给一名写者。共享契约及根依赖由A串行修改。任务不就绪只允许只读分析，不提前改共享代码。
3. 若实际具备子 Agent 工具，明确请求创建独立 Agent 执行各包，要求子 Agent 不再委派、不要自行扩大任务；记录真实 agent/thread id、任务和状态。主 Agent 一边做不重叠的主线，一边接收结果；不对全部任务启动无意义屏障。仅依赖任务等待其测试并集成，独立任务继续。超出上下文前落盘进度。
4. 写入隔离：首选独立 git worktree/branch，或支持工作目录隔离的子 Agent。若不能验证隔离与分支，多个子 Agent 只能做只读审查或严格不重叠目录的编辑（不可同时动共享配置/依赖/生成文件）；有风险则串行。不要假定原生 subagent 自动隔离文件。根 Agent 唯一写 TODO/PROGRESS/任务租约；子 Agent 在自己工作区输出报告，不修改全局状态。
5. 检查真实子 Agent 返回的 commit/diff、文件边界、测试输出；拒绝越界与未测试变更；按依赖拓扑顺序合并，冲突由A定位原因，禁止盲目ours/theirs或覆盖用户修改。根 Agent 在集成树跑局部+全量回归，验证禁用增强后主线正常，再标DONE。失败记录BLOCKED或重新委派有新证据的修复，不无限重试。
6. 每一批完成后更新 PROGRESS/DECISIONS/TODO，列实际运行命令与退出码、证据、遗留问题；继续下一批。遇关键授权/不可逆决策才问人；普通阻塞按 FAILURE_POLICY 走退路。用户要求只做某任务时不扩展。

## worktree 操作（在已确认干净且有基准 commit 的本地 Git 仓库）
若 Codex 客户端提供 Worktree 模式，可开独立线程并选择基准分支。若子 Agent 能可靠访问独立路径，可由A执行 `git worktree add -b codex/B-vision ../project-B HEAD` 与 `git worktree add -b codex/C-studio ../project-C HEAD`（路径先检查不存在，基准应是已提交的契约）。记录绝对路径和branch/commit；每个worker核对 `git rev-parse --show-toplevel`、`git status --short`，不在错误目录编辑。子 Agent 完成后仅提交自己的允许文件或返回patch；A查看 `git diff BASE..BRANCH`、`git log`，在干净集成分支 cherry-pick经审查的提交或应用patch，回归；不要并发checkout/reset。不得自行删除worktree或未提交文件。没有原生委派时，不用脚本伪造子 Agent；A顺序按同一任务单执行，或由用户开独立Codex worktree线程，A接收实际提交后合并。

## 委派任务单（每次完整填充）
```
role: B / C / A-worker / reviewer
Task IDs: ...
base commit: ...
worktree absolute path: ...
read first: AGENTS.md + specified docs + schema + task
allowed paths: ...
forbidden: shared schema, TODO/PROGRESS, lockfiles, other owner files unless A grants
objective + exact I/O: ...
required tests / evidence: ...
fallback: ...
return: status, commit or patch, modified paths, commands+exit codes, test evidence, assumptions, blockers, proposed contract change (do not apply)
```
只读reviewer返回问题严重度、文件/行、复现与建议，不改源码。主Agent审查子Agent输出不是验收替代。每项任务独立交付，不把模拟数据冒充真实。若没有子Agent能力，记录 `execution_mode=serial`，继续，不阻塞产品开发。

## 可选配置
项目根 `.codex/config.toml` 可选使用 `[agents] enabled=true` 和 `max_concurrent_threads_per_session=2`（官方文档当前字段，旧版本可能使用max_threads）；项目配置的生效依赖信任/版本。默认不绑定具体模型名、不设置危险审批或网络权限。如果客户端拒绝字段，移走示例配置并用明确提示控制并发；不改全局权限。`.codex/agents/*.toml` 自定义角色在支持的客户端可用；本包用提示模板而非强制配置，减少版本绑定。Agent运行成本因模型和用量而变，多 Agent 可能消耗更多 token，用户限制优先。
