# 本机数据什么时候清（备查，#2906）

隐私政策 1.5 写的是「退出登录时医疗卡和求助草稿立即清除，删除账号时全部从这台设备清除」。代码实际做的比政策写的多一种情况（会话失效），不违背政策，记在这里备查。下表以 main 上的代码为准，改清理逻辑时请同步更新。

| 时机 | 代码位置 | 清掉什么 | 保留什么 |
| --- | --- | --- | --- |
| 退出登录 | `DevelopmentTripHost.signOutWithLocalSupportCleanup` | 本账号的医疗卡、本账号和访客的求助草稿 | 账号消息目录里的其他内容（回酒店卡、出示卡个人项、我的卡片 `my-cards/my-cards.json`、路书、已存计划、翻译记录、打车常用地点等），重新登录同一账号还能看到 |
| 删账号（`account_cleanup`） | 设备清理 `erase(.encryptedMessage, …)` 等全部目标 | 账号消息目录里的全部内容（`eraseFiles(for: .encryptedMessage)` 列出的各项，含我的卡片 `my-cards/my-cards.json`、在华长期生活 `living-os/living-os.json`）、医疗卡、求助草稿、各类待发文件和密钥；另外清国籍、入境清单进度（共享 UserDefaults）、定位同意撤回记录、唤醒回执、隐私政策版本确认记录（`PrivacyPolicyVersionStore`），以及本账号设的景点预约提醒（系统通知），这些只在删账号时清（`LioDeviceDefaultsCleanup.applies`）；Build 109 v4 内存态短期菜单句柄 `R`（`LioV4MenuHandleStore`，默认 10 分钟 TTL）与渲染列表快照 `L`（`LioV4DecisionListStore`，默认 1 小时 TTL）随账号切换/退出/注销经 `resetAll()` 立即清空 | 其他账号的数据；访客的求助草稿 |
| 会话失效（`session_invalid`） | 同上，同一段设备清理 | 与删账号相同的设备目标：账号消息目录全部内容、医疗卡、求助草稿、待发文件和密钥 | 国籍、入境清单进度、定位同意撤回记录、景点预约提醒（JT 2026-11-25：这些只在删账号时清） |
| 离线数据过期（`offline_expired`） | `DeviceCleanupTypes.swift` 中 `expected` 只含三个离线目标 | 离线行程、离线密钥、离线写入残留 | 账号消息目录、医疗卡、求助草稿都不动 |
| 删除 App | iOS 删除 App 沙盒 | 沙盒里的全部文件，包括加密的医疗卡和加密的求助草稿 | 钥匙串里的条目会留下，但只有密钥：医疗卡和求助草稿（#2906 起）的密文随沙盒删掉，留下的密钥读不出任何内容，下次保存时换新密钥。例外：升级到 #2906 后，某个访客或账号还没有读写过草稿，它的旧明文条目还没迁移，仍会留下，下次重装后在它自己的访客或账号下迁移 |

说明：
- 本表只列 App 里的本机个人数据。登录会话、本地离线行程等由账号退出流程（`accounts.signOut()`）和对应的设备清理目标另行处理，不在表内。
- 删账号时另外清本账号的唤醒回执（`LioWakeReceipt`）。退出登录清草稿时，访客和本账号的求助草稿一起清。
- 「会话失效」指服务端判定本设备的会话已失效后触发的设备清理，与删账号走同一段代码（`erase(_:reason:)`），只有共享 UserDefaults 那几项按 `reason` 区分。
- #2906 之前，求助草稿以明文存在钥匙串，删 App 后仍留在钥匙串里，重装后可读到。#2906 改为与医疗卡相同的做法。
- 旧的明文条目按访客或账号分开存。按总控 reminders 634 迁移，不直接删：
  - 某个访客或账号第一次读或写草稿时，把它自己那条加密写进它自己的目录，再删掉明文条目；
  - 清草稿（退出登录、删账号、会话失效）时直接删掉；
  - 其他账号的明文条目不动，等那个账号登录，或者删账号时再处理。
- 我的卡片 `my-cards/my-cards.json`（JT 2026-12-22 拍板方案 A）：退出登录时立即清空内存态与瞬态 UI、保留该账号隔离目录下的文件（换号不可见、重登可恢复，与 `return-hotel`/`show-card-details` 语义一致）；仅在删账号（`account_cleanup`）与会话失效（`session_invalid`）时由 `DevelopmentTripHost.eraseFiles(for: .encryptedMessage)` 调用 `LioMyCardsCleanup.erase(in:)` 物理清零。
- 在华长期生活工作台 `living-os/living-os.json`（Build 112-B / #B04，`LioLivingStore`）：仅保存脱敏的本地清单进度、居留到期日与 183 天停留日期区间（零护照号/姓名上传，权限 `0o600` 且排除 iCloud 备份）；会话不可用或退出登录时立即解绑账号目录、禁写并清空内存态（绝不回退写入全局 `UserDefaults`）；删账号（`account_cleanup`）与会话失效（`session_invalid`）时由 `DevelopmentTripHost.eraseFiles(for: .encryptedMessage)` 调用 `LioLivingCleanup.erase(in:)` 物理清零。
- Build 109 v4 瞬态句柄与纯净离线卡片（#3653 / #3649）：
  - `LioV4MenuHandleStore`（短期菜单参考句柄 `R`，默认 TTL `600s` / 10 分钟）与 `LioV4DecisionListStore`（渲染候选列表快照 `L`，默认 TTL `3600s` / 1 小时）均为纯内存态、只读、不可触发写操作，在到期、换号、切行程、隐私根撤回或退出/注销时立即失效或清空；
  - `LioV4PureShowCardView`（编译期白名单 `LioV4PureShowCardContent`，零对话历史、零 Focus Bar、零个人资料或过敏自由文本）与 `LioV4OfflineEmergencyCardView`（零登录/零联网/零 LLM 的静态官方热线 `110`/`120`/`119`/`122`/`12308`/`12367` 与求助大字卡）均不落盘保存任何用户个人数据；
  - 隐私政策版本同意记录（`PrivacyPolicyVersionStore`，按 SHA-256 账号域隔离存于 `UserDefaults`）在 `account_cleanup` 时于 `DevelopmentTripHost.swift` 中由 `PrivacyPolicyVersionStore().erase(...)` 清除并做 `requireAbsent` 核验；
  - 生成式 AI 举报存储（`LioAIContentReportStore` / `FileAIContentReportPersistence`）：**当前主 App 尚未挂载 `LioAIContentReportSheet` 与磁盘持久化后端**，`LioAIContentReportStore` 默认使用纯内存后端 `InMemoryAIContentReportPersistence`（无本地文件落盘）；`FileAIContentReportPersistence`（账号隔离目录 `ai-content-reports/reports-v1.json`，含 `erase(inMessageDirectory:)` 擦除方法与单测）待 Wave U2 正式挂载时同步接入 `DevelopmentTripHost.eraseFiles(for: .encryptedMessage)`。
