# Lio 状态文案表（U-5，#2840）

旅客要分得清三件事：**行程已保存**、**票待确认**、**尚未预订**。写操作的结果，在对话、行程页和首页上都用同一套话来说。

- **代码**：`ios/Modules/CJShell/Sources/CJLioUser/Redesign/LioStatusCopy.swift`
- **测试**：`Tests/CJLioUserTests/LioStatusCopyTests.swift`，测试锁定每一句话。要改文案，就要同时改测试。

本 PR 只定文案，不改任何页面。各页面改用这套文案的工作放在后续 PR 里，见第 4 节。

## 1. 原则

1. **保存不等于订票。** 表里没有一句话说「已订好、已预订、预订成功、已出票」，英文也不说 booked、reserved、ticketed。测试会扫描全部句子。
2. **只有完成状态才能说「已保存、已记下、已删除」。** 结果未知、失败、停用、待确认这几种状态，句子都不能用这几个词开头，测试会检查。
3. **对象用旅客的话说。** 写操作的对象来自 `WriteStatus.label`（例如「上海第一天」），不放内部编号；label 为空时，退回这类操作的通称（「行程」「这条」）。
4. **失败原因只在失败时显示。** 原因来自 `WriteStatus.reason`，是旅客看得懂的话，接在句子后面（「没能保存「第二天」：这一天已经过去了」）。

## 2. 行程的三种状态（`LioTripStatus`）

| 状态 | 中文标题 | 英文标题 | 说明（中文） | 样式 |
|---|---|---|---|---|
| `saved` | 行程已保存 | Trip saved | 这份计划已经存好。保存行程不等于订了票。 | 竹青，对勾 |
| `ticketPending` | 票待确认 | Ticket to confirm | 你记下了这张票，但还没有确认订好。出发前请到官方渠道核对。 | 中性色，票的图标 |
| `notBooked` | 尚未预订 | Not booked yet | 这里需要提前预订，Lio 不会替你订。（Book this ahead. Lio does not book it for you.） | 中性色，感叹号圆圈 |

### 状态从哪里来

- **`saved`**：行程已经存进行程列表，或者 P4 出行的写入结果是 `.saved`。
- **`notBooked`**：地点数据里写着需要预约（`LioPlace.ticket.booking == .required`），而行程里没有任何已订的记录。现在行程里本来就没有「已订」字段，所以凡是需要预约的地点都显示这一条。
- **`ticketPending`**：现在**没有对应的字段**。我查过 Lio 的行程项，没有订票状态。Needs 里有 `booking_status`（booked / intended / cancelled），但那是旅客在需求表里填的，不属于行程对象。所以这一条只定文案，暂不显示。等 P4 或 F 给行程项加上订票状态字段，再接上。这个字段归 P4 的契约。

## 3. 写操作的状态（`LioWriteKind` × `LioWriteState`）

枚举的各项和服务端 `lio_harness/data.py` 里的 `WRITE_KINDS`、`WRITE_STATES` 一一对应，顺序也相同，测试会核对。枚举本身不带服务端的状态名：App 文案所在的源文件里不允许出现 `unknown` 这类后台用语（`LioCopyTests.userCopyHasZeroBackendTerms`），所以服务端名字到枚举的对照，放在解析状态行的客户端模块里，接线（M-5b，#2690）时再做。

下表以对象「上海第一天」为例，英文以「Day 1 in Shanghai」为例。

| 状态 | 保存行程 `trip_save` | 记下 `memory_write` | 删除记忆 `memory_delete` | 下一步提示 | 样式 |
|---|---|---|---|---|---|
| `submitted_unknown` 已提交、结果未知 | 正在确认「上海第一天」是否已保存 | 正在确认是否已记下「…」 | 正在确认「…」是否已删除 | 不用重发，结果出来会自动更新。 | 中性色，时钟 |
| `done` 已完成 | 已保存「上海第一天」 | 已记下「…」 | 已删除「…」 | 无 | 竹青，对勾 |
| `failed` 失败 | 没能保存「上海第一天」：原因 | 没能记下「…」：原因 | 没能删除「…」：原因 | 可以让 Lio 再试一次。 | 朱红，三角感叹号 |
| `stopping` 已停用、还在清理 | 「上海第一天」已停止使用，还在清理 | 同左 | 同左 | 无 | 中性色，沙漏 |
| `proposed` 等旅客确认 | 「上海第一天」的修改已准备好，你确认后才会改 | 要记下「…」吗？你确认后才会记 | 要删除「…」吗？你确认后才会删 | 请在下面确认或不要。 | 中性色，问号 |

英文版：
- 保存行程：Checking whether “Day 1 in Shanghai” was saved / Saved “…” / Could not save “…”: reason / … is no longer used; Lio is still clearing it up / Change to … ready. Nothing is changed until you confirm
- 记下：Lio will remember “…”
- 删除记忆：Deleted “…”

其余句子见代码和测试。

### 和 P4 出行写入状态的对应（`LioTripCanvasModel.journeyWrite`，#2865）

- `.saved` → `done`
- `.unknown` → `submitted_unknown`
- `.failed` → `failed`，不带原因
- `.refused(reason)` → `failed`，带原因
- `.saving`：正在写入，还没有结果，不显示状态行，只显示进度
- `.updated`：行程刚被别处改过，请旅客再改一次。这一条由 U-4 的行程修改卡单独说明，不归本表

这套对应和接口文档 §3 一致：saved→done，not_saved→failed，unknown→submitted_unknown，proposed→proposed。

## 4. 在哪里用（后续 PR）

| 位置 | 现在的说法 | 改成 |
|---|---|---|
| 行程时间线 `LioItineraryTimelineView` | 已保存到行程 / Saved to Trips | `title(.saved)`，加 `detail(.saved)` |
| 行程列表 `LioTripsView` | 已保存到行程 · 查看 | `title(.saved)` · 查看 |
| 对话里的行程卡 `LioChatTripCard` | 已保存 | `title(.saved)` |
| 自动保存回执 `LioAutosaveNotice`、地点气泡 `LioPlaceBubble` | 已加入行程 | 保持不变：这是行程项的增减，不是保存状态 |
| 地点页、首页「今天」里需要预约的项目 | 只写需要预约 | 加 `title(.notBooked)` 和 `detail(.notBooked)` |
| 行程修改卡（U-4，#2839）、画布的写入状态 | P4 的写入状态 | 用第 3 节的 `line`、`next`、`tone` |
| 对话里的状态行（M-5b） | 还没有 | 用第 3 节；旅客能看到的「已保存、已记下、已删除」只能来自这里 |

## 5. 验收进度（#2840）

- [x] 文案表定稿，中英两版，有单元测试锁定（本 PR）
- [ ] 三类状态在行程页、首页和对话里一致，有截图（后续 PR；`ticketPending` 要等字段）
- [ ] 四种写入状态都有对应的显示，各有测试（U-4 和接线时做）
