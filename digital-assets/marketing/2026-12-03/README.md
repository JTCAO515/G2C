# 对外素材草稿：春节贺图、表情包（#2343）

**状态：草稿，未发布。** 发不发、什么时候发、发到哪里，都由 JT 本人决定。本线不登录任何平台，也不提交、不上传。App Store 截图草稿另开 PR。

## 来源和许可

| 素材 | 来源 | 许可、批准 |
| --- | --- | --- |
| 醒狮 | 随包贴纸（`ios/Modules/CJShell/Sources/CJLioUser/Resources/Redesign/RedesignAssets.xcassets/Lio/`），`assets.v1.json` 中 12 张姿势贴纸，加 `lio.eyes.smile` 作图标 | 2026-12-01 由 ChatGPT 内置图像生成；`approved_by: JT 2026-12-02`。没有新姿势，也没有改动画面 |
| 文字 | 随包字体 `LioTravelSerifSC-Heavy.otf`（Adobe Source Han Serif 的子集） | SIL Open Font License 1.1，见 [`OFL.txt`](../../../ios/Modules/CJShell/Sources/CJLioUser/Resources/Redesign/Fonts/OFL.txt)；OFL 允许把字体用在图片里 |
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
- 待 JT 定：文案用哪一句；印章用「福」还是别的字；要不要换成「提灯笼」醒狮（偏元宵节）。

## 醒狮表情包草稿

12 张已批准的姿势贴纸，没有重画，只是裁掉透明边并按平台尺寸缩放。总览见 [contact-sheet.png](stickers/contact-sheet.png)，含义和英文标签见 [labels.tsv](stickers/labels.tsv)。

| 平台 | 文件 | 规格 |
| --- | --- | --- |
| 微信表情开放平台 | [`stickers/wechat/main/`](stickers/wechat/main/)（12 张）、[`thumb/`](stickers/wechat/thumb/)（12 张）、[封面](stickers/wechat/cover-240.png)、[图标](stickers/wechat/icon-50.png)、[横幅](stickers/wechat/banner-750x400.png) | 主图 240 × 240，缩略图 120 × 120，封面 240 × 240，图标 50 × 50，横幅 750 × 400；PNG 透明底（横幅除外），每张小于 500 KB |
| iMessage 贴纸包 | [`stickers/imessage/`](stickers/imessage/)（12 张） | 408 × 408 PNG 透明底，每张小于 500 KB |

- 每个平台的规格是按目前已知的要求整理的。正式提交前，要在平台后台按当时的要求再核一遍；提交由 JT 本人做。
- 微信表情的「含义」每张不超过 4 个字：你好、想想、找到了、盖章、哎呀、睡了、开吃、出发、拍一张、耶、夜游、下雨了。

## 重新生成

改了文案或尺寸以后，在仓库根目录运行下面两条命令，再更新 `manifest.json`（记录文件大小和 SHA-256）。

```
uv run --no-project --with pillow python -I digital-assets/marketing/2026-12-03/tools/make_spring_festival.py "$PWD" digital-assets/marketing/2026-12-03/spring-festival
uv run --no-project --with pillow python -I digital-assets/marketing/2026-12-03/tools/make_stickers.py "$PWD" digital-assets/marketing/2026-12-03/stickers
```
