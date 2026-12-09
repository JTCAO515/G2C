# 前端重做 R1 · 设计规格 v1（印 · 眼 · 字）

状态：JT 2026-12-01 确认前端蓝图后拆出。对照 main 构建 59。本文是六条线共用的唯一规格；与 `docs/ui.md` 冲突时，已上线行为以 `docs/ui.md` 为准，本文只管新增的表达层，每一项都在构建开关之后，默认关。

## 0. 总原则

1. 骨架不动：四个 Tab、状态机、契约、保存与记忆的判断、现有无障碍标识、静态文案扫描为 0，都不改。
2. 新代码进新文件。对热点文件（`LioHome.swift`、`LioTripHomeView.swift`、`LioToolRegistry.swift`、`DemoBetaApp.swift`、`Info.plist`、`tooling/release/app_flags.json`）只做最小接线，一个 PR 里对同一热点文件的改动不超过约 40 行。
3. 每个功能一个开关（见第 10 节），关着时界面与现在逐像素一致。
4. 颜色、字体、间距、动效只从 `LioTheme` 取，不写死数值。
5. 开启「减弱动态效果」时，所有新动效直接显示终态；循环动画在离屏、后台、低电量模式下停止。
6. 用户版仍不展示思考步骤、工具名、供应商来源标签。
7. Lio 头像只按圆形遮罩使用，不重绘、不换色、不生成变体；任何新的 Lio 图须 JT 逐张确认后才入库（见素材清单）。

## 1. 三个符号

| 符号 | 含义 | 组件 | 出现的地方 |
|---|---|---|---|
| 印 | 确认过了 | `LioSeal` | 行程自动保存成功、记住偏好、勾完要办的事、到达地点、分享图签名、启动底 |
| 眼 | Lio 在场 | `LioEyes` | 等待、调用状态语、下拉刷新、启动印内、空状态 |
| 字 | 双语大字 | `LioTheme.hanzi*`、`LioGlyphBadge` | 地名、城市、封面、时间线站点类型、工具分组 |

## 2. 颜色

现有 10 个 token 不改值。新增 4 个，进 `LioAssets.xcassets` 并写入 `LioTheme.swatches`（对比度单测同步）。

| 语义名 | 浅色 | 深色 | 用途 | 对比度要求 |
|---|---|---|---|---|
| `porcelain` | `#1F3A68` | `#8FB0E8` | 地图路线、交通段、「行」字印、外链 | 文字级，三种底色上 ≥ 4.5:1 |
| `seal` | `#C8281C` | `#F06A55` | 印章图形专用，不承载正文 | 图形级，三种底色上 ≥ 3:1 |
| `wash` | `vermilion` 9% 不透明度 | `vermilion` 14% | 选中态胶囊底、现在卡强调底 | 不承载文字对比 |
| `onPhoto` | `#FFFFFF` | `#FFFFFF` | 压在图片上的文字 | 文字下方必须有 `photoScrim` |

`photoScrim`：自下而上的线性渐变，黑色 0% → 58%，高度为图片高度的 55%。压图文字只允许放在渐变区内。

纪律：朱红只给印和一屏里唯一的主操作；路线、交通、外链用 `porcelain`；`jade` 只表示固定安排和锁；`gold` 只用于记忆。登录页的「极光」柔光不进主界面。

## 3. 字号阶梯

全部跟随 Dynamic Type。下表「默认」是默认字号档位下的点数。新增 `LioTheme.Typeface` 枚举封装，视图不直接写 `.font(.system(size:))`。

| 角色 | 实现 | 默认 | 字重 | 行距/字距 | 用在 |
|---|---|---|---|---|---|
| `hanziHero` | 思源宋体 Heavy，`relativeTo: .largeTitle`，封顶 64 | 44 | Heavy | 行高 1.05 | 行程首页城市、海报城市、现在卡地名 |
| `hanziTitle` | 思源宋体 Heavy，`relativeTo: .title` | 28 | Heavy | 行高 1.1 | 行程卡封面、灵感卡、落地问候 |
| `hanziStop` | 思源宋体 Heavy，`relativeTo: .headline` | 17 | Heavy | 行高 1.25 | 时间线站点名、地点图卡名 |
| `displayEN` | `.system(.title2, design: .serif)` | 22 | Semibold | — | 英文问候、英文展示标题 |
| `pageTitle` | `.system(.largeTitle, design: .serif)` | 34 | Bold | — | 一级页面标题（现有） |
| `section` | `.title3` | 20 | Semibold | — | 区块标题 |
| `cardTitle` | `.headline` | 17 | Semibold | — | 卡片标题 |
| `body` | `.body` | 17 | Regular | 行距 +4 | 正文、回答 |
| `secondary` | `.subheadline` | 15 | Regular | — | 说明，`inkSecondary` |
| `meta` | `.footnote` | 13 | Regular | — | 时间、来源，`inkSecondary` |
| `kicker` | `.caption` | 12 | Semibold | 字距 +0.6 | 卡片上方小标签，如 NEXT STOP |
| `timeMono` | `.footnote.monospacedDigit()` | 13 | Regular | — | 时间线左列时间 |
| `sealText` | 思源宋体 Heavy，固定 | 18（M 印）/ 11（S 印）/ 26（L 印） | Heavy | — | 印文 |
| `sealSub` | `.system(size: 9, weight: .semibold)`，固定 | 9 | Semibold | 字距 +1.2 | 印下英文，如 SAVED |
| `glyph` | 思源宋体 Heavy，固定为徽标直径 × 0.56 | 13（直径 24） | Heavy | — | 单字印 |
| `showCardZH` | `PingFangSC-Semibold`，`relativeTo: .largeTitle`，可缩到 24 | 34 | Semibold | 行高 1.18 | 出示卡中文主句、地名 |
| `showCardAddr` | `PingFangSC-Semibold` | 20 | Semibold | — | 出示卡地址 |
| `showCardPolite` | `PingFangSC-Regular` | 17 | Regular | — | 出示卡礼貌语 |

规则：

- 地名永远中文在上、英文在下。英文界面：中文 `hanzi*` + 英文 `secondary`。中文界面：中文 `hanzi*`，英文可省。
- 思源宋体缺字时回退 `PingFangSC-Semibold`，同一行内不混排两种字体：整段回退。
- 出示卡的中文不用宋体，可读性第一。
- 固定字号（印文、单字印、`sealSub`）不随 Dynamic Type 变，但必须有读屏标签。

## 4. 间距、圆角、描边

沿用 `LioTheme.Spacing`（4 / 8 / 12 / 16 / 24 / 32）和 `Radius`（12 小卡、20 卡片、胶囊）。新增：

| 名称 | 值 | 用途 |
|---|---|---|
| `Radius.hero` | 28 | 行程首页头图、海报预览 |
| `Radius.seal` | 6（M）/ 5（S）/ 12（L） | 印 |
| `Spacing.gutter` | 16 | 页边距（已是事实标准，收进 token） |
| 触区 | ≥ 44pt | 不变 |
| 描边 | 1pt `hairline`，卡片不加阴影 | 不变 |

## 5. 符号组件

### 5.1 `LioSeal`

```swift
LioSeal(_ text: String, sub: String? = nil, style: .solid | .outline | .pending, size: .small | .medium | .large)
```

| 尺寸 | 外框 | 圆角 | 边 | 印文 | 副文 |
|---|---|---|---|---|---|
| small | 28×28 | 5 | 1.5 | 11 | 无 |
| medium | 宽自适应（最小 52）× 44 | 6 | 2.5 | 18 | 9 |
| large | 76×76 | 12 | 无（实底） | 26 或双眼 | 7 |

- `solid`：`seal` 实底，`onVermilion` 字。`outline`：`seal` 描边和字。`pending`：`inkSecondary` 60% 不透明度的虚线框（dash 4/3），字同色，表示还没确认。
- 整体旋转 −5°。
- 印泥颗粒：用 `Canvas` 生成一张 64×64 噪点蒙版（alpha 0.82–1.0），缓存为 `Image`，作为 `mask` 平铺；`pending` 不加颗粒。
- 读屏：`accessibilityLabel` 传入完整含义（如「已保存 / Saved」），图形本身 `accessibilityHidden`。
- 标准印文：`已存 / SAVED`、`已记 / REMEMBERED`、`办妥 / DONE`、`到此 / BEEN HERE`、`准入 / ADMIT ONE`；城市印用单字（京、沪、穗）。

### 5.2 `LioEyes`

```swift
LioEyes(state: .idle | .look(.left/.right/.up/.down) | .closed | .wide, size: .inline | .large)
```

- 单眼直径：inline 11，large 22。两眼间距 = 直径 × 0.45。
- 瞳色 `ink`；高光为 `paper` 圆点，直径 = 眼径 × 0.27，位于左上（偏移眼径 × 0.18）。压在朱红底上时瞳色 `onVermilion`、高光 `vermilion`。
- `idle`：每 3.4 秒眨一次，闭 120ms、开 120ms（scaleY 1 → 0.1 → 1）。
- `look`：整只眼位移 = 眼径 × 0.27，0.25 秒 easeOut。
- `closed`：一条下弯弧线，线宽 = 眼径 × 0.16。`wide`：放大到 1.15，用于「找到了」。
- 减弱动态效果：不眨眼，方向切换无过渡。离屏、后台、低电量：停眨。
- 读屏：隐藏；含义由相邻状态文字承担。

### 5.3 `LioGlyphBadge`（单字印）

```swift
LioGlyphBadge(_ glyph: Character, size: .compact(20) | .regular(24) | .header(32), tint: .vermilion | .porcelain, filled: Bool = false)
```

- 圆形，描边 1.5。`filled` 时实底、图形用 `onVermilion`。
- **徽标里画图形，不画汉字**（JT 2026-12-03，构建 60 反馈）。调用处仍然传原来的类别键，键只用来查图形，不显示：行 `tram.fill`、住 `bed.double.fill`、食 `fork.knife`、游 `binoculars.fill`、购 `bag.fill`、娱 `sparkles`、话 `bubble.left.and.bubble.right.fill`、钱 `creditcard.fill`、急 `cross.case.fill`；表里没有的键画 `mappin`。图形字号 = 直径 × 0.5，半粗，不随 Dynamic Type 变。
- 两套键：站点类型 `食 住 行 游 购 娱`；工具分组 `行 食 话 急`（四组，见 7.11）。「行」一律用 `porcelain`，其余 `vermilion`。
- 必须与文字标签成对出现；读屏只读英文或中文类别名，徽标隐藏。

## 6. 动效

现有常量 `micro`、`change`、`enter`、`emphasis`、`breathing`、`launch` 不变。新增四个母题，放进 `LioTheme.Motion` 并各有一个 `ViewModifier`。不属于这四类的新动效只许用 `micro` 和 `change`。

| 母题 | 修饰器 | 参数 | 触感 | 减弱动态效果 |
|---|---|---|---|---|
| 落 Press | `.lioPress(trigger:)` | 印：scale 1.8 → 0.93 → 1.04 → 1.0，rotate −16° → −5°，opacity 0 → 1；关键帧 0 / 55% / 78% / 100%，共 460ms。宿主卡：scale 1 → 0.982 → 1，300ms，延迟 220ms | 55% 处 `.impact(.rigid, intensity: 0.9)`；结束后 80ms `.success` | 印直接出现，只发 `.success` |
| 醒 Wake | `.lioWake(trigger:)` | 眨眼两次共 1.1 秒（scaleY 1 → 0.08 → 1）；头像 scale 0.8 → 1，`spring(duration: 0.4, bounce: 0.2)` | `.impact(.soft)` | 直接显示 |
| 展 Unroll | `.lioUnroll(index:total:)` | 竖线 scaleY 0 → 1（锚点顶部），线性，时长 = 站点数 × 300ms，单日封顶 1.5 秒；站点 translateY −9 → 0 加淡入，`spring(response: 0.34, dampingFraction: 0.7)`，每站延迟 300ms；两天之间停 120ms | 无 | 整段直接显示 |
| 翻 Flip | `.lioFlip(isFlipped:)` | `rotation3DEffect` 绕 Y 轴 0 → 180°，`spring(response: 0.5, dampingFraction: 0.72)`，perspective 0.5，转到 90° 时换面 | `.impact(.medium)` | 交叉淡入 0.2 秒 |

动效预算：每分钟多次的动作 ≤ 200ms；每次使用几次的 ≤ 450ms（翻转 560ms 是唯一例外）；每趟旅行几次的 1–3 秒；一生一次的点睛 6–8 秒且可跳过。任何动效都不能挡输入。

只在首次出现时播放：历史消息、滚回视野的卡片、恢复的页面不重播（沿用 `LioEntranceKey` 的做法）。

## 7. 各屏

### 7.1 启动印与冷启动（开关 `RDLaunch`）

- 静态启动屏：`LaunchPaper` 底色不变，中央一张图，图集名仍叫 `LaunchSeal`，内容改为闭着眼的醒狮头像（160×160，取自 `lio.eyes.closed`；JT 2026-12-03，构建 60 反馈：原来的红色印章换掉）。系统居中显示。浅色、深色用同一张。
- 首帧与启动屏像素对齐。时间轴：0–300ms 印静止；300–560ms 印抬起（scale 1 → 1.16，上移 10pt，淡出）；300–900ms Lio 头像从印的位置飞到顶栏原位（scale 2 → 1，`spring(response: 0.5, dampingFraction: 0.78)`）；560–900ms 页面内容自上而下每块错开 60ms 上浮 12pt 并淡入。
- 每个进程只播一次（沿用 `LioLaunchMotion.played`）。从后台回来不播；离开超过 4 小时回到前台，头像做一次 0.3 秒的轻点头（scale 1 → 0.96 → 1）。
- 变体：只换印文和一句话。出发当天「出发」；阶段首次变成「今天到达」时「欢迎来到 <城市>」。节日变体留到后续票。

### 7.2 点睛（开关 `RDWake`）

- 时机：某账号第一次登录成功之后、进入主界面之前，一生一次（按账号记在本机）。登录页不改。
- 布局：`paper` 底。中央 200×200 的醒狮头像（JT 2026-12-03，构建 60 反馈），四帧 `lio.eyes.closed / half / open / smile`：没点是闭眼，点一只半睁，点两只睁开，眨两下后微笑。两只眼睛上各有一个 64pt 的透明点按区，点中后出印色涟漪。包里缺这四帧时退回原来的画法：136×136 的印框（`seal` 描边 4pt，圆角 16），框内两只闭着的眼（眼径 46，间距 14）。下方 `hanziTitle`「点睛，唤醒 Lio」和 `secondary`「Dot the eyes to wake the lion」；再下一行 `meta`「醒狮要点了眼睛才算醒。/ In lion dance, a new lion wakes when its eyes are dotted.」
- 交互：点一只眼，朱点从中心晕开（scale 0.3 → 2.3，opacity 0.95 → 0，650ms），眼睁开（scaleY 0.1 → 1，450ms 弹簧），`.impact(.soft)`。两眼都开后 500ms 眨两下，再过 1.3 秒印框缩小上移淡出，Lio 头像（104pt）、`displayEN`「Hi, I'm Lio.」和「你好，我是 Lio」淡入上浮；停 1.2 秒后进主界面。
- 3 秒无操作出现「跳过 / Skip」文字按钮。VoiceOver 下整屏是一个按钮「唤醒 Lio / Wake Lio」。减弱动态效果：直接显示问候 1.2 秒。
- 睁眼的眼睛画法：同心圆，由内到外为瞳（`#17120E`，半径 44%）、金环（`#D9A441`，到 60%）、白环（到 80%）、墨边；左上白色高光。

### 7.3 对话首屏（开关 `RDChatHome`）

只在已知为空的新对话显示，替换现有开场气泡和小图标行；有消息后恢复现有布局。

- 此刻带（有当前行程才出现）：顶栏下方 8pt，高 40 的 `surface` 胶囊，左 `cardTitle`「<城市> · 还有 N 天」，右 `secondary`「下一步：<下一件要办的事> ›」。在华时左为「第 N 天 · <时间>」，右为「下一站：<站名> ›」。点按进入行程首页。数据只读 `LioTripHomeModel`，不新增存储。
- **构建 60 反馈后改（JT 2026-12-03，#2328）：不用方块图片卡，以醒狮为主体。**
- 醒狮：中央 200×200 的醒狮贴纸（`lio.sticker.*`），上方一句气泡话（`secondary`，胶囊卡片），无障碍标识 `lio.opening`。默认姿势 `hello`：「Hi, I'm Lio. Where are you headed? / 你好，我是 Lio。这次想去哪儿？」。待机时以底边为轴缓慢呼吸（缩放 1→1.02，2.4 秒往返）；换姿势时跳一下（上移 12pt 再落回）。减弱动态效果：不呼吸、不跳。缺贴纸时显示圆形头像。
- 快捷入口：Eat / Go / See / Stay 四格等宽，每格一只小醒狮（52pt：吃饭 `eat`、走路 `walk`、拍照 `photo`、提灯 `night`）加标签；点选时填开头（行为与原来相同，无障碍标识 `lio.example.<n>` 沿用），大醒狮换成对应姿势、气泡换成对应的一句话，选中格描印色边。缺贴纸时显示该类别的图形徽标。
- 灵感：改成文字条（胶囊卡片，地名 + 钩子），每城取前 3 条，点了填进草稿；无障碍标识 `lio.chat-home.<idea id>` 沿用。原来的 148×176 图片卡不再使用。
### 7.4 等待与调用语（开关 `RDEyes`）

分级不变：0.3 秒内不显示；之后显示；6 秒起加状态语；15 秒起「这次要多想一会儿…」。把呼吸头像后的三点换成 `LioEyes.inline`。

| 服务端进度语类别 | 中文 | English | 眼神 | 符号 |
|---|---|---|---|---|
| 无 | 在想… | Thinking… | idle | 无 |
| 地点 | 在看地图… | Looking at the map… | left | `map` |
| 天气 | 看看那几天的天气… | Checking the weather for those days… | up | `cloud` |
| 路程 | 在算路上要多久… | Working out travel times… | right | `point.topleft.down.to.point.bottomright.curvepath` |
| 记忆 | 翻翻你的护照… | Flipping through your passport… | down | `bookmark` |
| 保存 | 盖章中… | Stamping it… | closed 一次 | 无 |
| 按天规划 | 在排第 N 天… | Putting Day N together… | idle | 无 |

状态语一条换一条：新的一条从下方 8pt 淡入（0.32 秒），旧的直接消失，不堆叠。文字带高光扫过（沿用现有实现）。收到服务端自带的进度语时仍优先显示原文，上表只管没有原文、只有类别时的默认说法。读屏规则不变。

### 7.5 探索题卡片（开关 `RDQuestionCards`）

- 一组问题渲染成横向分页：每页一题，页宽 = 内容宽，页间 12。顶部 `kicker`「1 / 3」，题目 `cardTitle`，选项为竖排的 `surface` 圆角 12 行，每行左侧 44×44 的小图位（没有图时用对应的 `LioGlyphBadge`），选中行换 `wash` 底和 `vermilion` 描边。
- 单选题选中后 250ms 自动滑到下一题（`.selection` 触感）；多选题需点「下一题」。最后一页是服务端给的出口按钮（「好了，继续」「直接出方案」）。
- 发送逻辑、合成的消息文本、历史只读、输入框随时可用，全部不变。辅助功能字号下退回现有纵向布局。

### 7.6 对话行程卡：铺开与落印（开关 `RDUnroll`、`RDSeal`）

- 封面：卡顶 104 高的图位（城市封面图；没有图时 `surfaceSunken` 底），左下 `hanziTitle` 城市名和 `meta`「Beijing · 3 days · 20–22 Nov」。
- 印位：封面右下角，印的中心压在封面下边缘上。保存结果未核实时显示 `LioSeal(.pending)`；核实到自动保存成功后 `lioPress` 落下 `LioSeal("已存", sub: "SAVED", .solid)`。「撤销」文字按钮在印左侧。没核实到结果时保持 `pending`。
- 铺开：收到按天进度时，对应那天的站点用 `lioUnroll` 依次出现；站点行 = `timeMono` 时间、`LioGlyphBadge` 类型、`hanziStop` 中文名、`meta` 英文说明。没有进度信号时只显示骨架，行程到达后整卡直接出现，不演假进度。
- 点「查看」用 iOS 18 的放大转场进入行程详情（来源为整张卡）；iOS 17 和减弱动态效果用系统推入。
- 现有的日期芯片、最多四项、保存与撤销的禁用条件全部不变。

### 7.7 地点图卡与图解卡（开关 `RDPlaceImages`）

- 地点图卡：160×200，圆角 20，图 160×120，下方 `hanziStop` 中文名、`meta` 英文名和一行距离或时长。回答里最多三张横滑。没有图的地点显示 `LioGlyphBadge.header` 居中的占位，不显示破图。
- 图解卡：全宽卡片，标题 `cardTitle`，下面 3–4 格横向分页，每格一张 1:1 插图加一句 `body` 说明，底部页码点。内容来自随包的 `LioHowTo.v1.json`（中英双语、每套 3–4 步、每步有插图资源名）。首批 12 套见素材清单。
- 图片一律带主色占位，0.3 秒淡入；加载失败保持占位。

### 7.8 行程首页头部与落地问候（开关 `RDTripHome`）

- 头图：页面顶部全宽，高 200，圆角 `hero`（底部两角），城市封面图加 `photoScrim`。`hanziHero` 城市名压在左下，下面 `secondary`（`onPhoto`）日期；阶段胶囊移到头图右下。没有图时保持现有纯文字头部。
- 落地问候：阶段第一次变成「今天到达」时，头图上方盖一层：`hanziHero`「欢迎来到<城市>」、`displayEN`「Welcome to <City>」，停 1.6 秒后淡出，露出正常头部；同时现在卡用 `enter` 上浮。每趟旅行一次。

### 7.9 现在卡与「此刻用得上」（开关 `RDTripHome`）

- 现在卡：有下一站时，卡内左上 `kicker`「NEXT STOP · 12 分钟后出发」，`hanziHero` 站名（封顶 44），`secondary` 英文名，一行 `LioGlyphBadge("行", tint: .porcelain)` 加交通方式和时长。主按钮「给司机看」（朱红），次按钮「查看今天」。其余阶段沿用现有内容，只换字号角色。
- 此刻用得上：现在卡下方一排最多 4 个 72×72 的工具块（`LioGlyphBadge.header` 加 `meta` 名称），由 `LioToolSuggestions.pick` 决定：

| 阶段 / 时段 | 依次取（跳过没开的工具） |
|---|---|
| 出发前 | 支付指南、地铁、翻译、汇率 |
| 落地当天 | 落地清单、支付指南、打车、翻译 |
| 在华 06:00–10:59 | 地铁、翻译、附近、打车 |
| 在华 11:00–13:59、17:00–19:59 | 点菜、出示卡（餐厅）、翻译、附近 |
| 在华 14:00–16:59 | 翻译、地铁、附近、汇率 |
| 在华 20:00–05:59 | 回酒店、打车、出示卡、翻译 |
| 旅行已结束 | 不显示 |

### 7.10 行程画布（开关 `RDPlaceImages`、`RDTripHome`）

- 每个点的行：左 `timeMono`，`LioGlyphBadge` 类型，44×44 圆角 12 的缩略图位（有图用图，没有就不占位），`hanziStop` 名称，`meta` 英文与交通。
- 行菜单加一项「让 Lio 改这里 / Ask Lio to change this」：切到聊天 Tab，把「改一下第 N 天的<站名>：」填进草稿，不发送。
- 地图接入后（不在本轮范围），时间线滚到哪一站，地图跟到哪一站；本轮只在画布地图占位处写明。

### 7.11 工具页分组（开关 `RDToolsGroups`）

- 页面顶部一排「此刻用得上」（同 7.9 的数据源）。
- 下面按四组排列（JT 2026-12-03，构建 60 反馈：原来六组里有三组只有一张卡，太散），每组一个标题行：`LioGlyphBadge.header` 加 `section` 标题，组内仍是现有的双列卡片。

| 组 | 徽标键 | 标题 | 卡片（没开的不显示） |
|---|---|---|---|
| transit | 行 | 出行 / Getting around | 打车、地铁、大交通 |
| eatStay | 食 | 吃住 / Eat & stay | 住、吃喝玩 |
| talkPay | 话 | 沟通与支付 / Talk & pay | 出示卡、翻译、钱 |
| help | 急 | 求助 / Help | 附近便利、本地协助 |

「本地协助」只在分组布局里有卡（`LioToolCatalog.groupedOnlyCards`），平铺的九宫格不变；它仍然从 SOS 进入。不占卡的工具（回酒店、路书、落地模式、附近、点餐、景点预约、支付开通指南、汇率换算）各归一组。「此刻用得上」里每个工具的徽标按工具自己的用途画（`LioToolCatalog.badgeKeyByTool`，比如支付指南仍画卡片），不跟着所在的组。

分组信息作为数据放在 `LioToolCatalog.groupsByTool`（每个工具对应一组），注册表不动。空组不显示。

### 7.12 出示卡亮卡（开关 `RDShowCard`）

- 正面（给自己看）：现有内容不变，底部主按钮「亮给对方看 / Show」。
- 背面（给对方看）：纯白底（`#FFFFFF`，深色模式也是白），黑字。自上而下：`showCardPolite` 礼貌语（按场景：司机「师傅您好，请送我到：」，前台「您好，我想办理：」，其余「您好：」）；`showCardZH` 主句或地名；`showCardAddr` 地址（有才显示）；`showCardPolite`「谢谢！」。左下角 `LioSeal(.small)` 内为双眼，右侧 `meta`「Go2China」。不放任何图片和装饰。
- 翻转用 `lioFlip`。翻到背面时把 `UIScreen.main.brightness` 调到 1.0 并记住原值；翻回、离开页面、进入后台时恢复原值。背面状态下隐藏导航栏和 Tab 栏，点任意处翻回。
- 适用：出示卡六组、会面卡、回酒店、给司机看。没有中文地址时沿用现有的不可用说明。

### 7.13 全局「问 Lio」胶囊（开关 `RDAskLio`）

- 组件 `LioAskLioBar(context:)`：高 44 的 `surface` 胶囊，贴在页面底部安全区上方、Tab 栏之上，左侧 28pt 头像，文字 `secondary`「问 Lio… / Ask Lio…」。
- 点按：切到聊天 Tab，把上下文前缀填进草稿（不发送），并聚焦输入框。上下文前缀由调用页提供一句话，例如「关于<站名>：」「关于<城市>地铁<站名>站：」「这句翻译：<原文>」。页面没有具体对象可问时（工具列表页）不填前缀，只切到聊天并聚焦输入框（JT 2026-12-03，构建 60 反馈：「关于旅行工具：」这种泛泛的前缀只会让回答变差）。
- 接入：工具页、地铁站点卡、翻译结果页、行程首页、画布。聊天页自己不显示。

### 7.14 我的 · 护照首屏（开关 `RDPassport`）

- 顶部：44pt 首字母头像，`hanziTitle`「<称呼>的护照」，`meta`「Traveler · N trips with Lio」。
- Lio 眼中的你：`kicker` 标题，下面是金色描边胶囊（`gold` 描边 1、字 `gold`、`caption` 字号 semibold），内容取「个人信息」里已有的偏好，最多 6 个；没有时显示一句引导。
- 集章：`kicker`「STAMPS · <城市> n / m」，4 列网格，已到的为 `LioSeal(.outline)`，未到的为 `.pending`。数据存本机 `passport/stamps.json`（按账号隔离、排除备份、文件保护，注销时删除）。到达方式：在画布或时间线的站点行菜单里点「我到了 / I'm here」；定位自动到达不在本轮。
- 下面依次是现有的「我的记忆」「个人信息」「Go2China 会员」「设置与账号」「帮助与反馈」入口，不变。

### 7.15 行程海报（开关 `RDShare`）

- 入口：行程首页「离线与导出」里与 PDF 并列的「生成海报 / Make a poster」，以及行程卡落印后的次级「分享」。
- 画布 1080×1920，用 `ImageRenderer` 本机渲染，三个模板：
  - 插画款：全幅城市封面图加 `photoScrim`（上下各一段）；左上城市 `hanziHero` 放大到 200px、英文「BEIJING · 3 DAYS」36px 字距 +8；右上城市印 120px；下部每天一行（「DAY 1」28px 字距 +2，站点用「·」连接 40px）；底部 Lio 头像 96px、「Planned with Lio」和「go2china.space」、右下二维码 150px（内容固定为 `https://go2china.space`）。
  - 地图款：`paper` 底，中部为编号路线简图（`porcelain` 线、朱印编号），其余同上，文字用 `ink`。
  - 纯字款：`paper` 底，城市字放大到 320px，下面按天排版。
- 输出走系统分享面板；不上传、不经服务器。海报上不出现用户姓名和日期以外的个人信息。

### 7.16 Lio 说、今天的一页、旅行回顾、入境卡

- Lio 说（`RDShare`）：长按 Lio 的回答，菜单加「做成卡片 / Make a card」。1080×1350，`paper` 底，回答原文（最多 280 字，超出截断并加省略号，`body` 放大到 44px，行高 1.5），下方 Lio 头像、「Lio · Go2China」，右下角小印。
- 今天的一页（`RDShare`）：在华阶段 20:00 之后，现在卡下出现一行入口「今天的一页 / Today's page」。1080×1350：日期、「第 N 天」、今天到过或计划的最多三站（`hanziTitle`）、当天落的章、底部签名同上。
- 旅行回顾（`RDRecap`）：阶段变成「旅行已结束」后，现在卡换成「看看这趟旅行 / Look back」。全屏竖向分页 5–7 页（封面、去了几天几座城、到过的地方、集了几枚章、办妥了几件事、Lio 的一句话、可保存的长图），翻页用 `lioUnroll`。数据只用本机已有的行程、勾选和集章。
- 入境卡（`RDShare`）：1200×630 的邀请图，左侧「ARRIVAL CARD · 入境卡」、`displayEN`「You're invited to China, with Lio.」、邀请码框（码由用户自己输入或粘贴后渲染，不由 App 生成、不上传），右侧 Lio 头像和 `LioSeal("准入", sub: "ADMIT ONE", .outline)`。只生成图片，发放邀请码的规则不变。

### 7.17 名词收敛（开关 `RDNaming`）

只改显示文案，不改标识、类型名和开关名。

| 现在 | 改为 | English |
|---|---|---|
| 行程画布 | 编辑行程 | Edit trip |
| 路书、路书库 | 热门路线；离线与导出里叫「已保存的路线」 | Popular routes / Saved routes |
| 日程 | 今天、明天、第 N 天（区块标题叫「每天安排」） | Day by day |
| 待办、去办 6 步 | 要办的事 | To-do |
| 落地模式 | 落地当天要办的事 | Arrival day |

### 7.18 默认落点（开关 `RDLandingTab`）

冷启动时，若当前旅行阶段是「今天到达」「在华第 N 天」「最后一天」「旅行已结束」，默认选中行程 Tab；其余情况保持聊天。只影响冷启动的初始选中；从后台回来保持离开时的 Tab。

`RDLandingTrip`（#2711，构建 100）开着时改为：本机有行程（出发前也算）就选中行程 Tab，没有行程才落聊天。依据 JT 12-09「首页以今天、行程、地图为主」。

## 8. 新增文案

所有新增用户文案都要中英成对，并通过静态文案扫描。集中放在各功能自己的 `*Copy.swift`，本文各节里已经给出的文案为准。

## 9. 验收通则

每张票除自己的验收框外，默认满足：

- 开关关着时，现有 UI 测试全绿，且该页截图与 main 一致。
- 开关打开时：浅色、深色、中文、英文四种组合各有一张截图进 PR 描述；最大辅助功能字号下不截断、不重叠。
- 减弱动态效果有单测或 UI 测试断言。
- 新增颜色通过对比度单测；新增控件触区 ≥ 44pt，有读屏标签，标签不暴露内部状态。
- CI 的「Beta 配置、全部开关打开」构建通过。
- 真机观感（字体渲染、触感、亮度）记为 L3，转记本里程碑的真机回归票。

## 10. 开关

全部默认关，不进 `release.on`，由 JT 逐个决定打开。由基座线在 R0-1 一次加齐（`tooling/release/app_flags.json`、`ios/App/Info.plist`、集中读取处 `LioRedesignFlags`），其他线不再改这三个文件。

| 简称 | 构建设置 | Info.plist 键 | 管什么 |
|---|---|---|---|
| RDLaunch | `G2C_RD_LAUNCH_ENABLED` | `G2CRDLaunchEnabled` | 启动印与冷启动动效 |
| RDWake | `G2C_RD_WAKE_ENABLED` | `G2CRDWakeEnabled` | 首登点睛 |
| RDEyes | `G2C_RD_EYES_ENABLED` | `G2CRDEyesEnabled` | 双眼等待与调用语 |
| RDSeal | `G2C_RD_SEAL_ENABLED` | `G2CRDSealEnabled` | 落印 |
| RDUnroll | `G2C_RD_UNROLL_ENABLED` | `G2CRDUnrollEnabled` | 行程铺开、行程卡封面 |
| RDChatHome | `G2C_RD_CHAT_HOME_ENABLED` | `G2CRDChatHomeEnabled` | 对话首屏 |
| RDQuestionCards | `G2C_RD_QUESTION_CARDS_ENABLED` | `G2CRDQuestionCardsEnabled` | 探索题卡片 |
| RDPlaceImages | `G2C_RD_PLACE_IMAGES_ENABLED` | `G2CRDPlaceImagesEnabled` | 地点图卡、图解卡、缩略图 |
| RDTripHome | `G2C_RD_TRIP_HOME_ENABLED` | `G2CRDTripHomeEnabled` | 行程首页头图、现在卡改版、此刻用得上、落地问候 |
| RDLandingTab | `G2C_RD_LANDING_TAB_ENABLED` | `G2CRDLandingTabEnabled` | 默认落点 |
| RDToolsGroups | `G2C_RD_TOOLS_GROUPS_ENABLED` | `G2CRDToolsGroupsEnabled` | 工具页分组 |
| RDAskLio | `G2C_RD_ASK_LIO_ENABLED` | `G2CRDAskLioEnabled` | 全局问 Lio |
| RDShowCard | `G2C_RD_SHOW_CARD_ENABLED` | `G2CRDShowCardEnabled` | 出示卡亮卡 |
| RDPassport | `G2C_RD_PASSPORT_ENABLED` | `G2CRDPassportEnabled` | 护照首屏与集章 |
| RDShare | `G2C_RD_SHARE_ENABLED` | `G2CRDShareEnabled` | 海报、Lio 说、今天的一页、入境卡 |
| RDRecap | `G2C_RD_RECAP_ENABLED` | `G2CRDRecapEnabled` | 旅行回顾 |
| RDNaming | `G2C_RD_NAMING_ENABLED` | `G2CRDNamingEnabled` | 名词收敛 |
| RDLionStates | `G2C_RD_LION_STATES_ENABLED` | `G2CRDLionStatesEnabled` | 工具页空状态、出错、离线用醒狮贴纸（#2330，61） |
| RDShareLion | `G2C_RD_SHARE_LION_ENABLED` | `G2CRDShareLionEnabled` | 分享物用全身醒狮：到访盖章卡、回顾末页欢呼（#2339），Lio 说卡片（#2340），海报签名（#2341）（61） |
| RDLandingTrip | `G2C_RD_LANDING_TRIP_ENABLED` | `G2CRDLandingTripEnabled` | 有行程（含出发前）冷启动落行程页（#2711，100） |
| RDTripMapSheet | `G2C_RD_TRIP_MAP_SHEET_ENABLED` | `G2CRDTripMapSheetEnabled` | 行程地图铺满全屏、底部抽屉列当天地点、点标记出地点卡（给司机看、导航）（#2695，100） |
| RDTodayMap | `G2C_RD_TODAY_MAP_ENABLED` | `G2CRDTodayMapEnabled` | 行程首页「今天的地图」卡：现在卡下方，今天（出发前为第 1 天）有坐标的站点与路线，点开全屏地图（#2691，100） |
