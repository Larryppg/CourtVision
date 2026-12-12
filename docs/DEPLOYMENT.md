# 环境、部署与安全
本地 Windows/macOS/Linux，Python 3.11/3.12、Node 22、Git、ffmpeg/ffprobe、浏览器。A01 初始化根package脚本及锁文件、Python requirements；默认 `npm run dev` 同时启动后端127.0.0.1:8000与前端5173（Vite proxy /api 和WS）；`npm ci`、`python -m pip install -r src/apps/server/requirements.txt` 为实现后的安装命令。首次开发先验证依赖实际可用，不硬编码绝对路径。LAN用显式 `HOST=0.0.0.0`、安全token、受控网段和系统防火墙，手机访问开发机IP；生产build静态前端+单worker后端+HTTPS反代/WS升级；不默认公网公开。离线素材可本地运行，无云API费用。GPU可选，先测60秒CPU吞吐；视频磁盘成本按实际文件/代理，1GB默认上传限制可配置；付费GPU、外部API或数据上传须人批准。无固定价格承诺。

`.env.example` 只占位，不提交密钥；私有data、模型、视频、录制、数据库、真实日志、缓存均ignore。服务端校验文件大小/魔数/路径，UUID存储，禁止路径穿越、任意命令执行（subprocess参数数组），HTTP Range权限、短期token、角色校验、CORS白名单、生产HTTPS，限速和上传限制。默认素材不上公网，不自动调用第三方。参与者/场地许可、公开赛事版权和模型代码/权重/数据许可证分开检查，记录来源和允许使用范围；无授权不得训练或再分发。合成素材可公开但标模拟。

发布清单：三个README含真实命令/产品PRD/实现与测试；src/product目录；新机器无开发者协助复现；安全扫描git diff和历史；锁定依赖/版本、第三方声明、授权素材或替换指南；真实测试/演示、局限及退路。公开仓库/推送需用户明确同意。

## 本地开发版

依赖安装与启动见 [项目 README](../README.md)。环境变量由启动终端提供，`.env.example` 为变量参考。媒体工具优先从 `FFMPEG_PATH` / `FFPROBE_PATH` 或 PATH 解析。在 Windows x64 上，可以仅为本项目安装测试工具作为后备。

```powershell
npm install --prefix ./local-data/tools --no-audit --no-fund @ffmpeg-installer/win32-x64@4.1.0 @ffprobe-installer/win32-x64@5.1.0
npm run dev
```

默认前端和后端均仅监听回环地址。物理双设备验收时在受控局域网终端设置 `$env:HOST='0.0.0.0'` 后启动，再用开发机局域网地址打开 5173 端口，两端分别加入同一房间。后端继续监听 127.0.0.1。开发服务尚未执行生产部署。
