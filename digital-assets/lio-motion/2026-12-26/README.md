# Lio B2 粉紫流光半身特写 5 态闭环包

JT 于 2026-12-26 验收通过的即梦 Seedance 2.5 生成 5 态半身特写闭环动画包（Muse 风格粉紫流光背景，用于 iOS Build 109 Ask Lio 72pt 悬浮头像）。

| 状态 | 英文键 | 画面动作 | 720p 母带视频 | 720p 首帧 |
| --- | --- | --- | --- | --- |
| 待机 | `idle` | 轻缓呼吸、自然眨眼与轻微歪头 | [MP4](lio-idle.mp4) | [PNG](lio-idle-still.png) |
| 倾听 | `listening` | 微微侧头凑近、专注倾听（聚焦输入框打字态） | [MP4](lio-listening.mp4) | [PNG](lio-listening-still.png) |
| 思考 | `thinking` | 抬爪托腮、眼珠轻转思索后回正 | [MP4](lio-thinking.mp4) | [PNG](lio-thinking-still.png) |
| 查攻略 | `searching` | 双手捧书低头翻阅后抬头回正 | [MP4](lio-searching.mp4) | [PNG](lio-searching-still.png) |
| 说话 | `speaking` | 神态生动、开口回应并轻点示意后回正 | [MP4](lio-speaking.mp4) | [PNG](lio-speaking-still.png) |

## 成片与打包规格

- **720×720 母带归档（本目录）**：H.264（`avc1`）、`yuv420p`、30 fps、~4 秒（121–122 帧）、全员脱音轨（`0 audio tracks`，`-an`）、首尾帧像素级闭环，配齐像素对齐 720×720 首帧 PNG。
- **iOS 客户端轻量化包（`ios/Modules/CJShell/Sources/CJLioUser/Resources/LioMotion/`）**：由母带转制的 480×480、H.264、`yuv420p`、30 fps、0 音轨 MP4 及对应 480×480 首帧 PNG，共 10 个文件，合计 `2,349,655` 字节（~2.24 MiB），确保播放不触发系统音频会话且不打断后台音乐/播客。
- **参考基准图与分镜图**：
  - [B2 粉紫流光半身基准图](lio-bust-b2-muse-pastel.png)（2048 × 2048）
  - [5 态关键帧分镜图](lio-bust-v2-storyboard.png)（1200 × 1200）

全部文件（含 720p 母带、基准图、分镜图及 480p iOS 打包产物）的字节大小、SHA-256、分辨率、帧率、时长与 `audio_tracks: 0` 校验信息见 [manifest.json](manifest.json)。
