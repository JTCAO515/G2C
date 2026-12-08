# Lio 头像状态视频

JT 于 2026-12-08 提供的 8 条即梦生成视频。状态名称根据醒狮的表情和动作暂定，供 App 接入时核对。

| 建议状态 | 画面动作 | 源文件 | 视频 | 首帧 |
| --- | --- | --- | --- | --- | --- |
| 说话 | 张口再收回 | `视频+1.mp4` | [MP4](lio-speaking.mp4) | [PNG](lio-speaking-still.png) |
| 打招呼 | 抬手挥动并放下 | `视频 2.mp4` | [MP4](lio-greeting.mp4) | [PNG](lio-greeting-still.png) |
| 聆听 | 歪头注视后回正 | `视频 3.mp4` | [MP4](lio-listening.mp4) | [PNG](lio-listening-still.png) |
| 查攻略 | 捧书阅读 | `视频 4.mp4` | [MP4](lio-searching.mp4) | [PNG](lio-searching-still.png) |
| 待机 | 站立、眨眼和轻微歪头 | `视频+5.mp4` | [MP4](lio-idle.mp4) | [PNG](lio-idle-still.png) |
| 致意 | 低头鞠躬后起身 | `视频 6.mp4` | [MP4](lio-acknowledging.mp4) | [PNG](lio-acknowledging-still.png) |
| 思考 | 抬手托腮并放下 | `视频 7.mp4` | [MP4](lio-thinking.mp4) | [PNG](lio-thinking-still.png) |
| 查攻略（翻页版） | 抬手翻阅书页 | `视频 8.mp4` | [MP4](lio-searching-page-turn.mp4) | [PNG](lio-searching-page-turn-still.png) |

沿用[上一批状态视频](../2026-11-25/README.md)的成片规格。每条 720 × 720、30 fps、60 帧、2 秒，为小于 1 MB 的静音 H.264 MP4。首帧 PNG 取自成片，视频首末帧解码后逐像素一致。

统一居中裁成方形，保留醒狮全身、手势、道具和源片灰底。裁去部分停顿，将各段动作压至两秒，片尾用四帧回到起始姿势。两条持书动作分别保留为阅读版和翻页版。

参考 Muse 通过角色动作表达工作状态的做法。 [Muse 产品演示](https://www.youtube.com/watch?v=wHn0hTjvFoo)

[八段动作预览](lio-video-preview.png)取自实际成片。裁框、裁剪帧范围、大小与 SHA-256 见 [manifest.json](manifest.json)。
