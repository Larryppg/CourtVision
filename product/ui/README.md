设计系统见 ../../docs/UX_SPEC.md，界面原型见 ../prototype/wireframes.md；后续放实际截图（不得用概念图冒充）。

## UI-2 · 球馆绿

首页跟随系统外观，浅色用暖白底和深绿主按钮，深色用石墨底和浅绿主按钮。封面的绿色由 [入口样式](../../src/apps/web/entry.css) 单独渲染，增强对比度时改用纯色。比赛录像始终保持原色。

复盘工作台使用[深色面板和球场配色](../../src/apps/web/workspace.css)。青蓝表示操作焦点和时间轴位置。球员按固定名单编号着色，1、2 号为蓝色，3、4 号为橙色，搭档以明度和编号区分。换边不换色。录像、俯视图、轨迹与战术分支共享[球员色表](../../src/apps/web/playerColors.ts)。

二维模型候选用琥珀色虚线圈，人工球点用近白实线圈，保留文字来源说明。多视角估算中，拍次按钮仅在当前拍填充球路颜色，默认荧光黄。手动设过颜色的拍次在未选中时保留一条细色标。

### 常用纯色组合对比度

| 位置 | 前景色 | 背景色 | 对比度 |
| --- | --- | --- | --- |
| 浅色正文 | #19221f | #ffffff | 16.28∶1 |
| 浅色输入提示 | #5e6862 | #f4f3ee | 5.20∶1 |
| 浅色未选分段 | #5e6862 | #efefeb | 5.01∶1 |
| 浅色主按钮 | #ffffff | #13553f | 8.75∶1 |
| 深色主按钮 | #11281e | #a6dfc0 | 10.35∶1 |
| 深色正文 | #f1f2ee | #1b1e1f | 14.92∶1 |
| 深色辅助说明 | #b0b7b3 | #1b1e1f | 8.20∶1 |
| 深色工具链接 | #62c5d5 | #1b1e1f | 8.36∶1 |
| 俯视图场内线 | #a3b9ad | #20453b | 5.11∶1 |

按 sRGB 相对亮度计算。表内数据只覆盖上述纯色组合。图片与视频上的覆盖层需结合画面复查。

## UI-1 · 比赛入口与复盘工具

参考 [Apple Design Skill 的界面改进流程](https://github.com/dickwu/apple-design-skill/blob/main/SKILL.md#design-improvement-mode)。本次直接调整现有 React 页面。图标、字体和配图均从本机加载。

- 首页优先建赛。桌面左侧放封面与可用示例，右侧填比赛和两队名单。窄屏依次显示封面、表单、示例、最近房间。在 390 × 844 的 Edge 视口，创建按钮下缘从约 834 px 上移至 660 px。
- 新建和加入采用[分段控件](https://github.com/dickwu/apple-design-skill/blob/main/references/hig/segmented-controls.md#best-practices)，切换时保留当前页的草稿。未选中的字段组禁用，避免触发表单校验。页面只有一个[主要提交动作](https://github.com/dickwu/apple-design-skill/blob/main/references/hig/buttons.md#style)。
- 首页跟随系统外观。依照[项目工作台规范](../../docs/UX_SPEC.md)保留深色视频区。回放、逐拍、回合、批注、标定、战术和报告可直接跳转。桌面顶部和手机底部的导航指向同一组工具。
- 使用系统字体、等宽时间码和 16 px 默认输入字号。手机主操作按钮和播放控件的点击区域至少为 44 × 44 CSS 像素。时间轴精确标记与球场脚点保留原位。可用键盘逐帧操作，帮助窗口支持 Esc 退出。启用减少动态效果后关闭按钮过渡。

### UI-1 验收时的对比度抽查

按[参考项目的计算方法](https://github.com/dickwu/apple-design-skill/blob/main/references/web-build.md#verify)核算下表中的常用纯色文字组合。照片、录像内容和禁用态单独目视检查。

| 位置 | 文字色 | 背景色 | 对比度 |
| --- | --- | --- | --- |
| 浅色正文 | #1d1d1f | #ffffff | 16.83∶1 |
| 浅色输入提示 | #62646c | #f5f5f7 | 5.42∶1 |
| 浅色未选分段 | #62646c | #f0f1f4 | 5.22∶1 |
| 深色正文 | #f5f5f7 | #1c1d21 | 15.47∶1 |
| 深色辅助说明 | #b5b6bf | #1c1d21 | 8.35∶1 |
| 深色工具链接 | #75caff | #1c1d21 | 9.34∶1 |
| 主按钮 | #ffffff | #0069df | 5.14∶1 |

### 首页素材

[封面](../../src/apps/web/shuttle.webp)使用内置 imagegen 生成，经 FFmpeg 编码为 WebP。仅作装饰，不作为比赛样片或算法证据。[应用图标](../../src/apps/web/shuttle.svg)为本地 SVG。

<details>
<summary>封面生成提示词</summary>

Use case: product-mockup. A premium cinematic sports photograph used as cover art in a badminton app. Landscape composition 3:2, full bleed, no typography. One large photoreal white feather badminton shuttlecock, black and thin cobalt blue ribbon around its cork, resting on its side on a textured rich ultramarine blue indoor badminton court. Extreme low angle and close up, fine detail of immaculate white feathers and the two white cord bindings, a soft contact shadow. Cork points down toward viewer on left, flared white feathers extend diagonally up to the right. Put the WHOLE shuttlecock in the right half, cork center at 59% x 55% y, feather tips at 91% x 20% y. Leave the left 48 percent and the bottom left quiet and beautifully dark navy for text that will be added later, no text in the photo. A white painted court line recedes diagonally in perspective on the far right. Shallow depth of field. Moody dark navy background with a hint of a very distant out-of-focus court net across the upper part and a few soft defocused arena lights up high. Beautiful strong directional light from the upper right making feathers luminous and picking out the blue and cyan texture of the mat. Rich blue shadows. Modern luxury sports product photography, restrained and crisp, realistic. No people, no logos, no lettering, no graphics, no rackets, no watermark.

</details>
