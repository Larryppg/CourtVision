# 团队与 Agent 所有权
A 主导：架构、契约、核心业务、基础全栈、几何/分析、同步、测试、发布。A独立M4，不依赖B/C；A22提供基础自动provider实验，不要求重复B的专业追踪。B独立负责视觉（预训练、跟踪、融合、数据与量化），仅写src/plugins/vision、src/tests/vision及其报告；C负责专业工作台、可视化、支线，仅写src/plugins/studio、src/tests/studio、product/ui增强设计及报告。A负责核心路由、静态注册、锁文件、schema。两个协作者可由人或Codex承担。

三人：A+B+C；两人：A+B（B可选视觉或专业交互路线，另一角色未分配）；单人：A完成M4再考虑A22及所需支线。禁止把B/C任务变成A的硬依赖。B/C从A02冻结契约后用fixtures开发，运行独立测试，不等待真实主干。新增依赖由A合并，不让多个分支同时改lock。最终A审核diff、测试、契约、降级后集成；未通过的模块关闭且保留阻塞记录。详见CODEX_ORCHESTRATION.md。
