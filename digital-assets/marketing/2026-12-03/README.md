# 对外素材：春节贺图、表情包、App Store 截图（#2343）

**状态：定稿，未发布。** JT 2026-12-07 回复五项「全部按推荐」：贺图保持现稿、印章用「福」、春节用「举手欢呼」醒狮（元宵小图不做）、表情包先上 iMessage（#2406，M5）、App Store 截图 4 屏全用。发布、上传、提交都由 JT 本人做，本线不登录任何平台。

## 来源和许可

| 素材 | 来源 | 许可、批准 |
| --- | --- | --- |
| 醒狮 | 随包贴纸（`ios/Modules/CJShell/Sources/CJLioUser/Resources/Redesign/RedesignAssets.xcassets/Lio/`），`assets.v1.json` 中 12 张姿势贴纸，加 `lio.eyes.smile` 作图标 | 2026-12-01 由 ChatGPT 内置图像生成；`approved_by: JT 2026-12-02`。没有新姿势，也没有改动画面 |
| 文字 | 随包字体 `LioTravelSerifSC-Heavy.otf`（Adobe Source Han Serif 的子集） | SIL Open Font License 1.1，见 [`OFL.txt`](../../../ios/Modules/CJShell/Sources/CJLioUser/Resources/Redesign/Fonts/OFL.txt)；OFL 允许把字体用在图片里 |
| App 画面 | 本仓库 App 在模拟器上的真实截图，全部是探针的本地样例数据（`--lio-preview`），不登录、不联网 | 本仓库原创 |
| 回纹边框、底色渐变、纸色圆盘、福字印 | [`tools/`](tools/) 下的脚本用代码画的直线、圆和色块 | 本仓库原创，不含其他来源的图样 |

没有使用其他品牌的元素，也没有来源不明的图片。城市封面插画没有 `approved_by`，所以不用。

## 2027 春节醒狮贺图

2027 年春节是 2 月 6 日，丁未羊年。**1 月中前定稿。** 用的是「举手欢呼」醒狮。

| 文件 | 尺寸 | 用途 |
| --- | --- | --- |
| [中文竖版](spring-festival/2027-spring-festival--zh--1080x1920.png) | 1080 × 1920 | 朋友圈、小红书、Instagram Story |
| [英文竖版](spring-festival/2027-spring-festival--en--1080x1920.png) | 1080 × 1920 | 同上 |
| [中文方图](spring-festival/2027-spring-festival--zh--1080x1080.png) | 1080 × 1080 | 微博、Instagram、X |
| [英文方图](spring-festival/2027-spring-festival--en--1080x1080.png) | 1080 × 1080 | 同上 |

- 中文文案：新春快乐 / 丁未羊年 · 2027 年 2 月 6 日 / 和 Lio 一起，在中国过个年 / go2china.space
- 英文文案：Happy Lunar New Year / Year of the Goat · 6 February 2027 / Celebrate it in China with Lio / go2china.space
- 已定（JT 12-07）：文案用上面两句；印章「福」；用「举手欢呼」醒狮。元宵节「提灯笼」小图本次不做。

## 醒狮表情包草稿

12 张已批准的姿势贴纸，没有重画，只是裁掉透明边并按平台尺寸缩放。总览见 [contact-sheet.png](stickers/contact-sheet.png)，含义和英文标签见 [labels.tsv](stickers/labels.tsv)。

| 平台 | 文件 | 规格 |
| --- | --- | --- |
| 微信表情开放平台 | [`stickers/wechat/main/`](stickers/wechat/main/)（12 张）、[`thumb/`](stickers/wechat/thumb/)（12 张）、[封面](stickers/wechat/cover-240.png)、[图标](stickers/wechat/icon-50.png)、[横幅](stickers/wechat/banner-750x400.png) | 主图 240 × 240，缩略图 120 × 120，封面 240 × 240，图标 50 × 50，横幅 750 × 400；PNG 透明底（横幅除外），每张小于 500 KB |
| iMessage 贴纸包 | [`stickers/imessage/`](stickers/imessage/)（12 张） | 408 × 408 PNG 透明底，每张小于 500 KB |

- 已定（JT 12-07）：先上 iMessage，做成 App 的贴纸包扩展，见 #2406（M5）；微信放后面。
- 每个平台的规格是按目前已知的要求整理的。正式提交前，要在平台后台按当时的要求再核一遍；提交由 JT 本人做。
- 微信表情的「含义」每张不超过 4 个字：你好、想想、找到了、盖章、哎呀、睡了、开吃、出发、拍一张、耶、夜游、下雨了。

## App Store 截图草稿

四屏，中英两种语言，6.9 英寸和 6.5 英寸各一套，共 16 张 JPEG（App Store 接受 JPEG，体积约为 PNG 的三分之一）。

| 顺序 | 画面 | 英文标题 | 中文标题 |
| --- | --- | --- | --- |
| 1 | 聊天首页 | Tell Lio where you're headed | 告诉 Lio 你想去哪儿 |
| 2 | 行程首页 · 出发前清单 | Ready before you land | 落地之前，样样备好 |
| 3 | 行程首页 · 在华第 2 天 | Know what's next, every day | 今天下一站，一眼就知道 |
| 4 | 工具页（按场景分组） | Get around, talk and pay | 出行、沟通，付款都顺手 |

- 6.9 英寸：[`app-store/6.9in/`](app-store/6.9in/)，1320 × 2868，直接用 iPhone 17 Pro Max 截图。
- 6.5 英寸：[`app-store/6.5in/`](app-store/6.5in/)，1284 × 2778，由同一版式等比缩放，再上下各裁几像素。
- 只放 `tooling/release/app_flags.json` 里 `release.on` 已打开的功能：新版聊天首页、新版行程首页、工具分组。醒狮分享、醒狮状态的开关默认关，不放进截图。
- 「回酒店」一屏会露出真实酒店的品牌名，所以没用。对话回答、亮卡要点进页面才看得到，本版没有截。
- 已定（JT 12-07）：4 屏都用，顺序和标题按上表；6.9 英寸、6.5 英寸都交。
- 本目录的 JPEG 是定稿：#2388 修正样例天数（5 天，和「北京五日」一致）之后重截的。JPEG 比同规格 PNG 小，所以交 JPEG。

原始截图（8 张，约 2.7 MB）不进 git，用 [`tools/capture_app_store.sh`](tools/capture_app_store.sh) 重新截。定稿来源是 main `54a84105` 的本地 Debug 构建，构建参数是 `INFOPLIST_PREPROCESSOR_DEFINITIONS="G2C_DEBUG_LOCAL_NETWORK=1 G2C_TOOLS_PREVIEW_PLIST=1"`，模拟器是 iPhone 17 Pro Max，iOS 27.2。每屏的启动参数写在脚本里，状态栏固定为 9:41、满电。用同一个构建重截，截图逐像素相同；再交给 `make_app_store.py`，输出的 JPEG 逐字节相同。

## JT 上传清单（App Store Connect，JT 本人做）

1. 登录 App Store Connect → 「App」→ Go2China → 左侧「iOS App」下选准备提交的版本。
2. 页面顶部语言选 **English (U.S.)**。在「App 预览和截图」里：
   1. 选「iPhone 6.9 英寸显示屏」，把 `app-store/6.9in/en/` 的 4 张按 01 → 04 拖进去，顺序要和文件名一致。
   2. 选「iPhone 6.5 英寸显示屏」，同样拖入 `app-store/6.5in/en/` 的 4 张。
3. 语言切到 **简体中文**（没有这个语言的话，先在「App 信息」→「本地化」里添加简体中文），用 `6.9in/zh/`、`6.5in/zh/` 重复第 2 步。
4. 点「存储」。截图里的标题已经画在图上，不用另填文字。截图不单独审核，随版本一起提交。
5. 只上 iPhone：总控 12-07 定首发不支持 iPad（#2407），首次提审前把工程设备族从 `1,2` 改为 `1`，所以不需要 iPad 截图。上传前先确认 #2407 已完成；如果提审版本还支持 iPad，App Store Connect 会要求 iPad 13 英寸截图，本目录没有。

## 重新生成

改了文案或尺寸以后，在仓库根目录运行下面的命令，再更新 `manifest.json`（记录文件大小和 SHA-256）。App Store 截图要先用 `capture_app_store.sh` 截出原始画面。

```
uv run --no-project --with pillow python -I digital-assets/marketing/2026-12-03/tools/make_spring_festival.py "$PWD" digital-assets/marketing/2026-12-03/spring-festival
uv run --no-project --with pillow python -I digital-assets/marketing/2026-12-03/tools/make_stickers.py "$PWD" digital-assets/marketing/2026-12-03/stickers
digital-assets/marketing/2026-12-03/tools/capture_app_store.sh <iPhone 17 Pro Max 的 UDID> <CJProbeApp.app> "$TMPDIR/g2c-store-raw"
uv run --no-project --with pillow python -I digital-assets/marketing/2026-12-03/tools/make_app_store.py "$PWD" "$TMPDIR/g2c-store-raw" digital-assets/marketing/2026-12-03/app-store
```
