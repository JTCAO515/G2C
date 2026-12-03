# R1 逐屏设计对照

以 main 的 [43ae7c38](https://github.com/JTCAO515/G2C/commit/43ae7c38e11d5d22f4a945a66058fc46950f6063) 为截图来源，对照 [设计规格 §7](../spec.md#7-各屏)。
iPhone 18 Pro · iOS 27.2 · 本地 Debug · 17 个 R1 开关全部开启。所有画面使用原生产品视图及本地合成数据。表里的合并状态按该提交记录，暂缺的功能沿用原票跟进。真机接续见 [#2139](https://github.com/JTCAO515/G2C/issues/2139)。

| 规格 | 屏幕 | 固定版状态 | 来源票 | 英浅 | 英深 | 中浅 | 中深 | 对照 |
| :--- | :--- | :--- | :--- | :---: | :---: | :---: | :---: | :--- |
| 7.1 | 启动印与冷启动 | 未合并 | #2161 | — | — | — | — | 启动印、首帧对齐、4 小时回前台点头和阶段变体待源票。 |
| 7.2 | 点睛 | 已合入 | #2162 | [图](07-02-wake--en-light.png) | [图](07-02-wake--en-dark.png) | [图](07-02-wake--zh-Hans-light.png) | [图](07-02-wake--zh-Hans-dark.png) | 纸底、闭眼印框和开场说明。模拟器点双眼后验收宿主回到聊天；实际登录及触感留真机。 |
| 7.3 | 对话首屏 | 未合并 | #2145 | [图](07-03-existing-chat--en-light.png) | [图](07-03-existing-chat--en-dark.png) | [图](07-03-existing-chat--zh-Hans-light.png) | [图](07-03-existing-chat--zh-Hans-dark.png) | 附现有聊天作底稿。此刻带、灵感卡和四种单字印快捷入口待源票。 |
| 7.4 | 等待与调用语 | 已合入 | #2144 | [图](07-04-thinking--en-light.png) | [图](07-04-thinking--en-dark.png) | [图](07-04-thinking--zh-Hans-light.png) | [图](07-04-thinking--zh-Hans-dark.png) | 固定时钟呈现早期等待、地点进度语、延长等待和按天规划。验收宿主用同一产品指示器。 |
| 7.5 | 探索题卡片 | 已合入 | #2146 | [图](07-05-questions--en-light.png) | [图](07-05-questions--en-dark.png) | [图](07-05-questions--zh-Hans-light.png) | [图](07-05-questions--zh-Hans-dark.png) | 第一题显示页号和随包选项小图。多选后点下一题进入节奏页，四种组合均走同一草稿。 |
| 7.6 | 对话行程卡 | 未合并 | #2147 | — | — | — | — | 城市图封面、逐日铺开、确认保存后落印待源票。 |
| 7.7 | 地点图卡与图解卡 | 未合并 | #2148 | — | — | — | — | 素材已随包，回答内的横滑卡、图解分页和占位淡入待源票。 |
| 7.8 | 行程首页头部与落地问候 | 未合并 | #2150 | [图](07-08-existing-trips--en-light.png) | [图](07-08-existing-trips--en-dark.png) | [图](07-08-existing-trips--zh-Hans-light.png) | [图](07-08-existing-trips--zh-Hans-dark.png) | 附现有 Trips 页。满宽头图和每趟首次落地问候待源票。 |
| 7.9 | 现在卡与此刻用得上 | 未合并（工具建议行已合入） | #2151、#2157 | [图](07-11-tools--en-light.png) | [图](07-11-tools--en-dark.png) | [图](07-11-tools--zh-Hans-light.png) | [图](07-11-tools--zh-Hans-dark.png) | 工具页的建议行由 RU-2 提供，见此截图。行程首页的新版现在卡和首页建议行未合并。 |
| 7.10 | 行程画布 | 已合入 | #2152 | [图](07-10-canvas--en-light.png) | [图](07-10-canvas--en-dark.png) | [图](07-10-canvas--zh-Hans-light.png) | [图](07-10-canvas--zh-Hans-dark.png) | 图中可见时间线与故宫缩略图。英文样例只传英文站名，且样例未传站点类型。类型字印、已知双语站名、修改前缀和地图占位见 [RT-3 原验收](https://github.com/JTCAO515/G2C/pull/2208)。 |
| 7.11 | 工具页分组 | 已合入 | #2156、#2157 | [图](07-11-tools--en-light.png) | [图](07-11-tools--en-dark.png) | [图](07-11-tools--zh-Hans-light.png) | [图](07-11-tools--zh-Hans-dark.png) | 工具页顶部呈现建议行和已启用工具的分组。按固定的出发前样例查验列表。 |
| 7.12 | 出示卡亮卡 | 已合入 | #2158 | [图](07-12-bright--en-light.png) | [图](07-12-bright--en-dark.png) | [图](07-12-bright--zh-Hans-light.png) | [图](07-12-bright--zh-Hans-dark.png) | 药房样例保留中文主句，亮面白底，浅深模式一致。点击亮面回正面，真机亮度恢复留 L3。药房主句重复问候 [#2256](https://github.com/JTCAO515/G2C/issues/2256)，深色状态栏在白底不可读 [#2257](https://github.com/JTCAO515/G2C/issues/2257)。 |
| 7.13 | 全局问 Lio 胶囊 | 未合并 | #2159 | — | — | — | — | 全局胶囊、页面上下文前缀及聚焦输入框待源票。 |
| 7.14 | 我的护照、记忆入口 | 已合入 | #2163 | [图](07-14-passport--en-light.png) | [图](07-14-passport--en-dark.png) | [图](07-14-passport--zh-Hans-light.png) | [图](07-14-passport--zh-Hans-dark.png) | 护照名、偏好空态、北京两枚合成到访和其余待集章位，现有记忆入口可打开。 |
| 7.15 | 行程海报 | 未合并 | #2164 | — | — | — | — | 三个本机海报模板和分享入口待源票。 |
| 7.16 | Lio 说、今天的一页、旅行回顾、入境卡 | 未合并 | #2149、#2165、#2166 | — | — | — | — | 长按菜单、晚上入口、竖向回顾与邀请图待对应源票。 |
| 7.17 | 名词收敛 | 已合入 | #2153 | [图](07-10-canvas--en-light.png) | [图](07-10-canvas--en-dark.png) | [图](07-10-canvas--zh-Hans-light.png) | [图](07-10-canvas--zh-Hans-dark.png) | 中英画布和 Trips 样例对照。行程页的每天安排、画布编辑行程沿用产品用词。 |
| 7.18 | 默认落点 | 已合入 | #2153 | [图](07-18-landing--en-light.png) | [图](07-18-landing--en-dark.png) | [图](07-18-landing--zh-Hans-light.png) | [图](07-18-landing--zh-Hans-dark.png) | 已在华的固定阶段冷启动选中行程。7.3 的旧版聊天截图来自出发前阶段，对应聊天落点。 |

### 交互补充图

- 出示卡正面 · [英浅](07-12-front--en-light.png) · [英深](07-12-front--en-dark.png) · [中浅](07-12-front--zh-Hans-light.png) · [中深](07-12-front--zh-Hans-dark.png)
- 护照进入记忆 · [英浅](07-14-memory--en-light.png) · [英深](07-14-memory--en-dark.png) · [中浅](07-14-memory--zh-Hans-light.png) · [中深](07-14-memory--zh-Hans-dark.png)
- [司机亮卡示例](07-12-driver--en-light.png)用于商店草稿，目的地为颐和园。
- [北京合成集章](07-14-passport--en-light.png)用于商店草稿。两枚到访仅供演示。

### 61 · 醒狮状态（#2330，`G2C_RD_LION_STATES_ENABLED` 默认关）

翻译页空状态、离线、出错三图并排（走路、睡觉、摊手）。iPhone 17 Pro · iOS 26.5 · 本地 Debug，用启动参数打开开关，离线和出错用翻译本地样例。

- [英浅](61-2330-lion-states--en-light.png) · [英深](61-2330-lion-states--en-dark.png) · [中浅](61-2330-lion-states--zh-Hans-light.png) · [中深](61-2330-lion-states--zh-Hans-dark.png)
- [开关关与开对照](61-2330-lion-states--off-vs-on.png)：关时保持构建 60 的眼睛。

### 61 · 到访盖章卡与回顾末页欢呼醒狮（#2339，`G2C_RD_SHARE_LION_ENABLED` 默认关）

iPhone 17 Pro · iOS 26.5 · 本地 Debug。到访卡用 `--lio-rd-gallery-arrival-card` 打开的样卡（北京第 3 枚章，故宫博物院），画布菜单「我到了」后弹出的是同一个预览页。

- [到访卡：英浅 · 英深 · 中浅 · 中深](61-2339-arrival-card.png)
- [回顾末页：中浅 · 英深](61-2339-recap-cheer.png)

### 61 · Lio 说卡片加全身醒狮（#2340，`G2C_RD_SHARE_LION_ENABLED` 默认关）

iPhone 16 Pro · iOS 27.2 · 本地 Debug。用 `--lio-rd-gallery-quote-card <wave|eat|walk|photo|night|long>` 打开的预览页；样例回答按本机关键词自动选中姿势，下面一排可以换。长按回答「做成卡片」开关开时弹出的是同一个预览页。

- [英浅：挥手 · 吃 · 走 · 拍照 · 夜游](61-2340-quote-lion--en-light.png)
- [中深：挥手 · 吃 · 走 · 拍照 · 夜游](61-2340-quote-lion--zh-Hans-dark.png)
- [英深「走」· 中浅「拍照」· 超过 280 字截断（英、中）](61-2340-quote-lion--mixed-and-long.png)

### 61 · 「此刻用得上」汇率换兑换图标（#2347）

iPhone 16 Pro · iOS 27.2 · 本地 Debug。用 `--lio-rd-gallery-suggestions` 在组件画廊打开出发前的建议行（所有工具可用；App 里汇率要登录后的汇率服务才出现）。支付指南保持信用卡，汇率画双向箭头。

- [建议行：英浅 · 英深 · 中浅 · 中深](61-2347-suggestion-currency-icon.png)

### 61 · 行程海报签名换走路醒狮、插画款换竖版封面（#2341，`G2C_RD_SHARE_LION_ENABLED` 默认关）

iPhone 16 Pro · iOS 27.2 · 本地 Debug。用 `--lio-rd-gallery-poster <illustrated|map|type>` 在组件画廊按导出尺寸（1080×1920）打开北京三天的样例海报，加 `--lio-rd-share-lion` 打开开关；App 里从行程书分享出去的是同一张海报。开关开时签名的圆头像换成背包走路的全身醒狮；插画款不再把横版封面裁成窄条，改用 405×720 的竖版封面，行程几行加柔和阴影保证看得清。地图款、文字款只换签名。

- [插画款：英浅 · 英深 · 中浅 · 中深](61-2341-poster-lion--illustrated.png)
- [地图款：英浅 · 英深 · 中浅 · 中深](61-2341-poster-lion--map.png)
- [文字款：英浅 · 英深 · 中浅 · 中深](61-2341-poster-lion--type.png)
- [开关关（同 main）与开对照：插画款 · 地图款](61-2341-poster-lion--off-vs-on.png)

### 61 · 「此刻用得上」同一行不再画两个相同图标（#2377）

iPhone 16 Pro · iOS 27.2 · 本地 Debug。用 `--lio-rd-gallery-suggestions china` 在组件画廊打开在华 8 点、12 点、15 点、21 点的建议行（所有工具可用；不带 `china` 时还有出发前和到达日）。打车画汽车、回酒店画房子、点菜画菜单、出示卡画名片，其余工具仍用分类图标；工具页不变。

- [在华四个时段：英浅 · 英深 · 中浅 · 中深](61-2377-suggestion-icons.png)

[商店合成稿和分镜](../store/README.md) · [行为记录](../notes/RA-5.md)
