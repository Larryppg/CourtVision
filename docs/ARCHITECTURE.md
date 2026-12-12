# 架构与默认选型
React+TypeScript+Vite，Canvas/SVG 2D 球场，Three.js 可选3D；Python FastAPI + SQLite（WAL、单写事务）+ WebSocket；媒体文件本地私有存储，ffprobe 获取 PTS、FFmpeg 生成浏览器可播放代理；OpenCV NumPy 几何；预训练检测默认优先试 OpenCV HOG person 作无权重下载基础诊断、或许可核验通过的 ONNX 人体模型（HOG 不保证球场表现）；ONNX Runtime CPU；关联采用 SciPy Hungarian；增强可选 ByteTrack/姿态/TrackNetV3。不开付费 API，不需要 GPU；模型训练非主线。替换：FFmpeg不可安装则只支持浏览器可播且能验证时间的素材；OpenCV无法装可用 NumPy DLT 但独立验证相同；WebGL失败退2D；GPU不足离线。模型权重许可单独审查，不能以仓库许可证替代。

```mermaid
flowchart TD
 V[授权视频 / PTS] --> T[媒体与统一时钟]
 H[人工关键帧] --> G[几何标定]
 CV[可选检测与追踪 Provider] --> G
 G --> R[不可变轨迹版本]
 T --> S[Session Core / 权威状态]
 R --> S
 S --> P[视频 / 2D / 3D视图]
 S --> W[分支和协作]
 S --> E[报告与导出]
```

服务器持有 Match、Room、版本、权限、序列；客户端持有播放局部状态、草稿、缓存，不直接写DB。观测/模型只提出候选，Host审查提交新轨迹版本。假设分支不能写轨迹；指标为纯函数，以 revision/config 为输入；媒体处理单后台 worker，任务取消和失败写日志，不持有房间锁。默认单进程 FastAPI，SQLite事务内版本比较+写事件+幂等记录，提交后广播；重连按snapshot/seq恢复。生产多进程前需重新设计广播，首版不启用。

## 模块边界
`src/apps/server/` HTTP/WS、存储、任务；`src/apps/web/` 基础工作台；`src/packages/contracts/` A 唯一维护 schema；`src/packages/session_core/` A 状态；`src/packages/geometry/` A 标定；`src/packages/analytics/` A 统计；`src/packages/providers/` A 基础接口；`src/plugins/vision/` B；`src/plugins/studio/` C；`src/tests/` 按模块分目录。B/C 返回数据或 UI 组件，不可更改核心状态、共享契约、根依赖或锁文件。静态注册与 feature flags，不建插件商店、动态加载或服务集群。

## 时间与坐标
统一 int 毫秒，从参考视频首个展示帧起算；保留原始 PTS 和 time_base，VFR不能按帧号/FPS换算。球场 x∈[0,6.1] 横向、y∈[0,13.4] 纵向，原点固定在参考底线左角，单位米，网 y=6.7。换边在回合配置中显式指定，不能交换永久球员ID。相机像素使用原始方向校正后的宽高坐标，显示缩放/letterbox反算。3D 渲染约定 (x,0,y)，非测得高度。
