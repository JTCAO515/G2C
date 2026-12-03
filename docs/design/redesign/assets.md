# 前端重做 R1 · 素材清单与生成提示词 v1

配套《设计规格 v1》。本文列出要生成的每一张图：规格、文件名、提示词和验收办法。素材线（`lane:r-asset`）按本文出图并入库；其他线在图到之前用规格里写明的占位。

## 0. 约定

- **不冒充照片。** 城市和灵感图一律是套色版画风格的插画。等地点收录库通过审核、有了授权实景，再在同一个位置替换。
- **生成工具。** 用开发会话自带的图像生成能力。不新开账号，不调用仓库里的付费接口，不上传任何用户数据。需要付费接口或新账号时停下来问 JT。
- **Lio 的图单独处理。** 第 5 节的每一张都要 JT 逐张在票上回复确认才能入库；确认前界面用双眼符号版，不阻塞任何功能票。
- **代码能画的不出图。** 印、单字印、双眼、二维码、海报全部由代码绘制，不在本清单内。唯一的例外是启动印（系统启动屏只能放静态图）。
- **格式。** 插画用 HEIC（质量 0.8，sRGB），贴纸用带透明通道的 PNG。只放 @3x 一档，由 asset catalog 缩放。
- **包体预算。** 本清单的位图合计不超过 6MB；字体子集不超过 4MB。超出就先降分辨率，再减张数，并在 PR 里写明。
- **登记。** 每张图在 `ios/Modules/CJShell/Sources/CJLioUser/Resources/Redesign/assets.v1.json` 里有一条记录，并在同目录 `NOTICE.md` 写明生成工具、日期和提示词出处。

`assets.v1.json` 每条记录的字段：

```json
{ "id": "city.beijing.cover.wide", "kind": "cover|idea|option|howto|sticker|launch",
  "city": "beijing", "asset": "RDCoverBeijingWide", "width": 1536, "height": 1024,
  "dominant": "#C9A27A", "alt_zh": "…", "alt_en": "…", "hook_zh": "…", "hook_en": "…",
  "prompt": "§2 beijing-cover", "tool": "…", "generated_at": "2026-12-..", "approved_by": null }
```

`dominant` 是主色占位用的十六进制颜色，由脚本从成图取平均色得出。`approved_by` 只有 Lio 的图需要填。

## 1. 两段固定的风格提示词

**风格 A · 套色版画**（封面、灵感卡、选项小图用）：

```text
Limited-palette block print / risograph illustration. Off-white paper ground (#FAF6EF). Only five inks: ink black (#1F1A15), vermilion red (#C0352B), jade green (#1D7556), antique gold (#B8892B), porcelain blue (#1F3A68). Bold flat shapes, thick confident outlines, visible paper grain and slight misregistration between colour layers. Flat composition, no gradients, no glow, no photographic realism, no 3D render. No text, letters, numbers, signage, watermark or logo anywhere in the image. People appear only as small back-view figures or silhouettes, with no recognisable faces. No brand marks.
```

**风格 B · 线描图解**（图解卡用）：

```text
Simple instructional line illustration. Even 2.5px ink-black (#1F1A15) line on off-white (#FAF6EF), no shading, no fills except one vermilion (#C0352B) dot or shape that marks the thing to look at in this step. Hands and objects only, no faces. Phone screens are blank rounded rectangles with a few abstract grey blocks; no real app logos, no QR code that could be scanned, no text, letters or numbers. Square 1:1, generous margins, one clear action per frame.
```

每张图的提示词 = 固定风格段 + 下表的主体描述 + 画幅说明。

## 2. 城市封面（6 张）

每城一张横图和一张竖图。横图用于行程首页头图、行程卡封面；竖图用于海报。构图要求：主体偏右上，左下三分之一保持简洁（要压大字）。

| id | 资源名 | 画幅 | 主体描述 |
|---|---|---|---|
| `city.beijing.cover.wide` | `RDCoverBeijingWide` | 3:2，1536×1024 | A corner tower of the Forbidden City above the moat at dusk, vermilion walls, gold roof tiles, willow branches at the edge, calm water; lower-left third kept as quiet sky and water. |
| `city.beijing.cover.tall` | `RDCoverBeijingTall` | 9:16，1080×1920 | Same subject recomposed vertically: tall dusk sky above, the corner tower in the middle third, moat reflection below; top and bottom fifths kept quiet. |
| `city.shanghai.cover.wide` | `RDCoverShanghaiWide` | 3:2 | The Bund waterfront seen across the Huangpu River at early evening, a row of old stone buildings on the near bank, a simplified modern skyline beyond, one ferry on the water; lower-left third quiet water. |
| `city.shanghai.cover.tall` | `RDCoverShanghaiTall` | 9:16 | Same subject recomposed vertically with a large sky and river. |
| `city.guangzhou.cover.wide` | `RDCoverGuangzhouWide` | 3:2 | The Pearl River at night with the slender twisted Canton Tower, a banyan tree in the foreground, a small river boat; lower-left third quiet water. |
| `city.guangzhou.cover.tall` | `RDCoverGuangzhouTall` | 9:16 | Same subject recomposed vertically. |

## 3. 灵感卡（18 张）

画幅 4:3，1024×768，裁切显示为 148×112。主体居中偏上，左下角留给地名大字。钩子文案进 `assets.v1.json`，由 App 显示，不画在图上。

| id | 资源名 | 地名 | 主体描述 | 钩子（中 / 英） |
|---|---|---|---|---|
| `idea.beijing.hutong` | `RDIdeaBeijingHutong` | 胡同 | A narrow Beijing hutong lane, grey brick walls, a red door, a parked bicycle, a tree overhead. | 走着逛胡同，半天 / Hutongs on foot, half a day |
| `idea.beijing.wall` | `RDIdeaBeijingWall` | 长城 | The Great Wall winding over green ridges with one watchtower, morning mist in the valleys. | 人少的那一段长城 / The Wall without the crowds |
| `idea.beijing.duck` | `RDIdeaBeijingDuck` | 烤鸭 | A roast duck being carved at a table, thin pancakes in a bamboo steamer, small dishes of sauce and scallion. | 本地人去哪吃烤鸭 / Where locals eat duck |
| `idea.beijing.palace` | `RDIdeaBeijingPalace` | 故宫 | A wide palace courtyard seen through a red gate, gold roofs, tiny visitors as silhouettes. | 故宫怎么走不绕路 / The Forbidden City, no backtracking |
| `idea.beijing.heaven` | `RDIdeaBeijingHeaven` | 天坛 | The round triple-roofed Temple of Heaven hall, blue tiles, old cypress trees, people doing morning exercise as silhouettes. | 早上的天坛 / Temple of Heaven at dawn |
| `idea.beijing.art` | `RDIdeaBeijingArt` | 798 | An old factory hall with saw-tooth roof turned gallery, big pipes, a sculpture in the yard. | 旧工厂里的美术馆 / Galleries in an old factory |
| `idea.shanghai.bund` | `RDIdeaShanghaiBund` | 外滩 | A row of grand old buildings along a riverside promenade at blue hour, street lamps lit. | 外滩最好的一小时 / The Bund's best hour |
| `idea.shanghai.lane` | `RDIdeaShanghaiLane` | 弄堂 | A Shanghai lane house alley, stone gate frame, laundry on poles overhead, potted plants. | 钻进弄堂里 / Into the lane houses |
| `idea.shanghai.bao` | `RDIdeaShanghaiBao` | 小笼包 | A bamboo steamer of soup dumplings with rising steam, a spoon and a small dish of vinegar. | 小笼包怎么吃不烫嘴 / Soup dumplings, the right way |
| `idea.shanghai.garden` | `RDIdeaShanghaiGarden` | 豫园 | A classical garden pavilion over a pond with a zigzag bridge and koi. | 老城厢和园子 / The old town and its garden |
| `idea.shanghai.plane` | `RDIdeaShanghaiPlane` | 武康路 | A quiet street lined with tall plane trees and an old wedge-shaped apartment building. | 梧桐树下慢慢走 / A slow walk under plane trees |
| `idea.shanghai.night` | `RDIdeaShanghaiNight` | 陆家嘴 | A cluster of modern towers at night seen from across a river, one with a sphere, simplified shapes. | 夜里去看天际线 / The skyline after dark |
| `idea.guangzhou.tea` | `RDIdeaGuangzhouTea` | 早茶 | A round table with small bamboo steamers of dim sum, a teapot and cups, seen from above. | 一桌早茶怎么点 / How to order morning tea |
| `idea.guangzhou.arcade` | `RDIdeaGuangzhouArcade` | 骑楼 | A street of arcade shophouses with covered walkways and shuttered windows. | 骑楼下逛老街 / Old streets under the arcades |
| `idea.guangzhou.river` | `RDIdeaGuangzhouRiver` | 珠江 | A river cruise boat at night with city lights reflected, a bridge in the distance. | 晚上坐船看珠江 / The Pearl River by boat |
| `idea.guangzhou.chen` | `RDIdeaGuangzhouChen` | 陈家祠 | An ornate ancestral hall roof ridge crowded with ceramic figures, grey brick, carved wood. | 屋脊上的一出戏 / A whole opera on one roof |
| `idea.guangzhou.shamian` | `RDIdeaGuangzhouShamian` | 沙面 | A leafy island avenue with pale colonial-era buildings and huge banyan trees. | 榕树下的老洋房 / Old villas under banyans |
| `idea.guangzhou.tower` | `RDIdeaGuangzhouTower` | 广州塔 | A slender twisted lattice tower rising over a riverside park at dusk. | 上塔还是在下面看 / Go up, or look from below |

## 4. 探索题选项小图（12 张）

画幅 1:1，512×512，风格 A，主体居中、极简，单一主体。

| id | 资源名 | 主体描述 |
|---|---|---|
| `option.pace.slow` | `RDOptionPaceSlow` | A teacup and an open book on a small table by a window. |
| `option.pace.medium` | `RDOptionPaceMedium` | A pair of walking shoes and a folded map. |
| `option.pace.full` | `RDOptionPaceFull` | A running figure silhouette passing three landmarks in a row. |
| `option.like.architecture` | `RDOptionArchitecture` | A traditional roof corner with upturned eaves. |
| `option.like.food` | `RDOptionFood` | A bowl of noodles with chopsticks lifted. |
| `option.like.market` | `RDOptionMarket` | A market stall with hanging lanterns and baskets. |
| `option.like.nature` | `RDOptionNature` | Layered mountains with a pine tree. |
| `option.like.art` | `RDOptionArt` | A framed abstract painting and a ceramic vase. |
| `option.like.night` | `RDOptionNight` | A crescent moon over a row of lit windows. |
| `option.with.solo` | `RDOptionSolo` | One small back-view figure with a backpack. |
| `option.with.pair` | `RDOptionPair` | Two small back-view figures walking side by side. |
| `option.with.family` | `RDOptionFamily` | Two adults and a child as back-view figures holding hands. |

## 5. Lio 的图（16 张，逐张需 JT 确认）

以仓库 `digital-assets/lio/2026-11-09/lio-avatar-head-1024.png` 和 `lio-turnaround-original.webp` 作参考图做图生图。固定提示词：

```text
The same character as the reference images: a plush southern lion-dance head mascot with red and cream fur, gold trim, green jade ornaments, big round black-and-gold eyes and a cream pom-pom on top. Keep the proportions, colours and materials identical to the reference. 3D plush toy render, soft studio light, centred, transparent background, 1024×1024, no text.
```

| id | 资源名 | 姿态 |
|---|---|---|
| `lio.eyes.closed` | `RDLioEyesClosed` | Head only, front view, both eyes fully closed, calm, as if asleep. |
| `lio.eyes.half` | `RDLioEyesHalf` | Head only, front view, eyes half open. |
| `lio.eyes.open` | `RDLioEyesOpen` | Head only, front view, eyes wide open, neutral mouth. |
| `lio.eyes.smile` | `RDLioEyesSmile` | Head only, front view, eyes open, big open-mouth smile. |
| `lio.sticker.hello` | `RDLioHello` | Full body, one paw raised waving. |
| `lio.sticker.think` | `RDLioThink` | Full body, head tilted, one paw on chin. |
| `lio.sticker.found` | `RDLioFound` | Full body, eyes wide, pointing forward. |
| `lio.sticker.stamp` | `RDLioStamp` | Full body, pressing a square red seal stamp down on a sheet of paper. |
| `lio.sticker.oops` | `RDLioOops` | Full body, sheepish, paws spread, for error states. |
| `lio.sticker.sleep` | `RDLioSleep` | Full body curled up asleep, for offline. |
| `lio.sticker.eat` | `RDLioEat` | Full body holding chopsticks and a bowl. |
| `lio.sticker.walk` | `RDLioWalk` | Full body mid-stride with a small backpack. |
| `lio.sticker.photo` | `RDLioPhoto` | Full body holding a small camera up to one eye. |
| `lio.sticker.cheer` | `RDLioCheer` | Full body jumping with both paws up. |
| `lio.sticker.night` | `RDLioNight` | Full body holding a paper lantern. |
| `lio.sticker.rain` | `RDLioRain` | Full body under an oil-paper umbrella. |

确认办法：素材线把 16 张拼成一张对照图贴在票上，JT 逐张回复「用 / 不用」。只把回复「用」的入库，并在 `assets.v1.json` 的 `approved_by` 写 `JT <日期>`。

JT 于 2026-12-02 批准 #2170 的 16 张原始 PNG 原样随包。预算例外限定素材 ID、批准记录和原图 SHA-256，详见 [RA-4 行为记录](notes/RA-4.md)。

## 6. 图解卡（12 套，约 42 格）

画幅 1:1，768×768，风格 B。每套 3–4 格，文字说明在 `LioHowTo.v1.json` 里，不画在图上。资源名 `RDHowTo<Set><n>`。

| 套 | 标题（中 / 英） | 每格画什么 | 每格的说明（中 / 英） |
|---|---|---|---|
| `metro` | 怎么坐地铁 / Taking the metro | ① 行李过安检机 ② 手机乘车码对着闸机 ③ 站台上看头顶的线路牌 ④ 出站再刷一次 | 进站先过安检 / Bags go through security first；刷乘车码或银行卡进闸 / Scan your ride code or tap a card；看方向的终点站名 / Check the terminus for your direction；出站再刷一次 / Scan again to exit |
| `scan-to-pay` | 扫码付款 / Paying by QR code | ① 柜台上立着的收款码牌 ② 手机对准码牌 ③ 手机屏上输入金额的抽象界面 ④ 给店员看付款成功的屏幕 | 找到店家的收款码 / Find the shop's code；用支付应用扫它 / Scan it with your payment app；输入金额并确认 / Enter the amount and confirm；给店员看一下成功页 / Show the success screen |
| `show-to-pay` | 出示付款码 / Showing your code | ① 手机屏上一块抽象的条码区域 ② 店员用扫码枪对着手机 ③ 小票打印出来 | 打开自己的付款码 / Open your own pay code；让店员扫 / Let the cashier scan it；拿小票 / Take the receipt |
| `taxi` | 怎么打车 / Getting a taxi | ① 路边的上车点标志和等车的人影 ② 把手机上的中文地址举给司机看 ③ 车内后座系安全带 ④ 下车前手机付款 | 在上车点等 / Wait at the pick-up point；把中文地址给司机看 / Show the address in Chinese；后座也系安全带 / Buckle up in the back；下车前付款 / Pay before you get out |
| `rail` | 坐高铁 / High-speed rail | ① 护照放在闸机的证件读取区 ② 候车大厅的大屏和座椅 ③ 站台地面的车厢号标记 | 用护照过闸，不用纸质票 / Your passport is your ticket；看大屏找检票口 / Find your gate on the board；按地面的车厢号排队 / Queue at your coach number |
| `hotel` | 酒店入住 / Checking in | ① 把护照递给前台 ② 前台的小摄像头和刷卡机 ③ 房卡和房号卡套 | 入住要登记护照 / Passports are registered at check-in；可能要拍照和交押金 / A photo and a deposit are normal；收好房卡 / Keep your key card |
| `order` | 扫码点菜 / Ordering at a restaurant | ① 桌角贴着的点餐码 ② 手机屏上带图片的抽象菜单 ③ 服务员把菜端上桌 | 扫桌上的码 / Scan the code on the table；在手机上选菜下单 / Choose and order on your phone；吃完在手机上或前台付 / Pay on the phone or at the counter |
| `esim` | 上网 / Getting online | ① 手机设置里的一张 eSIM 卡片示意 ② 机场柜台上的 SIM 卡小包装 ③ 信号格满的手机 | 出发前装好 eSIM 最省事 / An eSIM set up before you fly is easiest；也可以在机场买卡 / Or buy a SIM at the airport；落地打开数据漫游 / Turn data on when you land |
| `arrival` | 入境 / Arriving | ① 填写入境卡的手和笔 ② 边检柜台和采集指纹的小设备 ③ 行李转盘 ④ 海关的绿色通道门 | 落地前或落地后填入境卡 / Fill in the arrival card；边检会采集指纹 / Fingerprints are taken at immigration；按航班号找行李转盘 / Find your belt by flight number；没有要申报的走绿色通道 / Nothing to declare, go green |
| `clinic` | 看病 / Seeing a doctor | ① 医院大厅的挂号窗口 ② 诊室门口的叫号屏 ③ 缴费窗口 ④ 药房窗口递出药袋 | 先挂号 / Register first；等叫号 / Wait for your number；先缴费再检查或取药 / Pay before tests or medicine；到药房取药 / Collect at the pharmacy |
| `cash` | 取现和换钱 / Cash and exchange | ① ATM 机和插卡的手 ② 银行柜台和护照 ③ 一叠纸币和零钱 | 认准有外卡标志的 ATM / Use ATMs that take foreign cards；银行换钱要护照 / Banks need your passport；留一点零钱备用 / Keep some small notes |
| `luggage` | 寄存行李 / Leaving your bags | ① 车站里的寄存柜 ② 酒店礼宾台的行李牌 ③ 手里拿着的取件小票 | 车站有寄存柜 / Stations have lockers；退房后酒店可以寄存 / Hotels hold bags after check-out；收好取件凭证 / Keep the claim tag |

图解里出现的手机界面一律是抽象色块，不画任何真实应用的图标和可扫描的码。

## 7. 启动印（2 张）

系统启动屏只能放静态图，所以这一项出位图。构建 60 反馈后（JT 2026-12-03）不再用代码渲染的红色印章，改用闭着眼的醒狮头像：把 `lio.eyes.closed` 的原图（`RDLioEyesClosed.png`，1024px）等比缩到 320px（@2x）和 480px（@3x），即 160×160pt，放进 asset catalog 的 `LaunchSeal`（图集名没改，发版脚本和 Info.plist 不用动；浅色、深色同一张）。重新生成：`sips -Z 320 RDLioEyesClosed.png --out launch-lion@2x.png`，`sips -Z 480 … --out launch-lion@3x.png`。原来的渲染脚本 `ios/Branding/render_launch_seal.swift` 已删除。

## 8. 字体

- 思源宋体 SC Heavy（Source Han Serif SC / Noto Serif SC，SIL OFL 1.1）。
- 用 `pyftsubset` 取子集：GB2312 一级汉字 3755 个 + 本清单和三城热门路线里出现的全部地名用字 + 常用标点和 ASCII。输出 OTF，目标不超过 4MB。
- 文件放 `Resources/Redesign/Fonts/`，在 App 的 `Info.plist` 用 `UIAppFonts` 登记或在启动时用 `CTFontManagerRegisterFontsForURL` 注册（二选一，优先后者，不改热点 plist）。
- `NOTICE.md` 写明字体名、版本、许可、原文件与子集文件的 SHA-256、完整的子集命令。

## 9. 每张图的验收

1. 没有任何文字、字母、数字、水印、logo、可扫描的码、可辨认的人脸。
2. 风格 A 的图只用五种墨色加纸色；风格 B 的图只有黑线和一处朱色。
3. 把图单独给一个不知情的人看，对方能说出画的是什么。
4. 左下角压上地名大字后仍然读得清（封面和灵感卡）。
5. 文件大小：封面 ≤ 220KB，灵感卡 ≤ 70KB，选项小图 ≤ 30KB，图解每格 ≤ 45KB，贴纸 ≤ 90KB。

不合格就重出，不靠修图补救。每一轮出图把合格的拼成一张对照图贴进 PR。