# Lio 状态文案表（U-5，#2840）

旅客要分得清三件事：**行程已保存**、**票待确认**、**需要提前预订**。Lio 看不到任何订单，所以表里没有一句说某处「已订」或「没订」，只说旅客告诉过 Lio 什么、地点要求什么。写操作的结果，在对话、行程页和首页上都用同一套话来说。

- **代码**：`ios/Modules/CJShell/Sources/CJLioUser/Redesign/LioStatusCopy.swift`
- **测试**：`Tests/CJLioUserTests/LioStatusCopyTests.swift`。中英两版的每一句（三种行程状态的标题和说明、3×5 写操作句子、下一步提示）都逐字核对。要改文案，就要同时改测试。

本 PR 只定文案，不改任何页面。各页面改用这套文案的工作放在后续 PR 里，见第 4 节。

## 1. 原则

1. **保存不等于订票。** 表里没有一句话说「已订好、已预订、已预约、预约成功、已购票、已出票」等，英文也不说 booked、reserved、ticketed、purchased。测试会扫描全部句子。
2. **只有完成状态才能说「已保存、已记下、已删除」。** 结果未知、失败、停用、待确认这几种状态，中英文句子都不能用这几个说法开头，测试会检查。
3. **对象用旅客的话说。** 写操作的对象来自 `WriteStatus.label`（例如「上海第一天」），不放内部编号；label 为空时，退回这类操作的通称（「行程」「这条」）。
4. **失败原因只在失败时显示。** 原因来自 `WriteStatus.reason`，是旅客看得懂的话，接在句子后面（「没能保存「第二天」：这一天已经过去了」）。

## 2. 行程的三种状态（`LioTripStatus`）

| 状态 | 中文标题 | 英文标题 | 说明（中文） | 样式 |
|---|---|---|---|---|
| `saved` | 行程已保存 | Trip saved | 这份计划已经存好。保存行程不等于订了票。 | 竹青，对勾 |
| `ticketPending` | 票待确认 | Ticket to confirm | 你告诉过 Lio 有这张票。Lio 看不到订单，出发前请到官方渠道核对。 | 中性色，票的图标 |
| `bookAhead` | 需要提前预订 | Book ahead | 这里需要提前预订，Lio 不会替你订。（This place takes bookings ahead. Lio does not book it for you.） | 中性色，感叹号圆圈 |

### 状态从哪里来

- **`saved`**：行程已经存进行程列表，或者 P4 出行的写入结果是 `.saved`。
- **`ticketPending`**：这趟出行的 NEEDS 里，这一项的 `fixed_items[].booking_status` 是 `booked`。按 ADR-0014，旅客自己订的东西放在出行的 NEEDS 里，行程内容本身不写预订状态；P4 的出行快照已经带着这块数据。旅客说订了，Lio 也看不到订单，所以只能是「待确认」，不会是「已订」。
- **`bookAhead`**：地点数据里写着需要预约（`LioPlace.ticket.booking == .required`），而 NEEDS 里没有这一项，或者 `booking_status` 是 `intended`。`cancelled` 也归这一条。

接到页面上时，从 P4 的出行快照读 `fixed_items`，不需要给行程项加字段。

## 3. 写操作的状态（`LioWriteKind` × `LioWriteState`）

枚举的各项和服务端 `lio_harness/data.py` 里的 `WRITE_KINDS`、`WRITE_STATES` 一一对应，顺序也相同。测试直接读 `data.py` 里这两行比对，服务端改名或换顺序，测试就会失败。枚举本身不带服务端的状态名：App 文案所在的源文件里不允许出现 `unknown` 这类后台用语（`LioCopyTests.userCopyHasZeroBackendTerms`），所以服务端名字到枚举的对照，放在解析状态行的客户端模块里，接线（M-5b，#2690）时再做。

下表以对象「上海第一天」为例，英文以「Day 1 in Shanghai」为例。

| 状态 | 保存行程 `trip_save` | 记下 `memory_write` | 删除记忆 `memory_delete` | 下一步提示 | 样式 |
|---|---|---|---|---|---|
| `submitted_unknown` 已提交、结果未知 | 正在确认「上海第一天」是否已保存 | 正在确认是否已记下「…」 | 正在确认「…」是否已删除 | 不用重发，结果出来会自动更新。 | 中性色，时钟 |
| `done` 已完成 | 已保存「上海第一天」 | 已记下「…」 | 已删除「…」 | 无 | 竹青，对勾 |
| `failed` 失败 | 没能保存「上海第一天」：原因 | 没能记下「…」：原因 | 没能删除「…」：原因 | 可以再试一次。 | 朱红，三角感叹号 |
| `stopping` 已停用、还在清理 | 保存「上海第一天」已停下，存储的副本还在清理 | 「…」已停止使用，存储的副本还在清理 | 同左 | 无 | 中性色，沙漏 |
| `proposed` 等旅客确认 | 「上海第一天」的修改已准备好，你确认后才会改 | 要记下「…」吗？你确认后才会记 | 要删除「…」吗？你确认后才会删 | 请在下方确认或放弃。 | 中性色，问号 |

英文版：
- 保存行程：Checking whether “Day 1 in Shanghai” was saved / Saved “…” / Could not save “…”: reason / Saving “…” was stopped; the stored copy is still being cleared / A change to “…” is ready. Nothing changes until you confirm
- 记下：Lio will remember “…”
- 删除记忆：Deleted “…”

其余句子见代码和测试。

### 和 P4 出行写入状态的对应（`LioTripCanvasModel.journeyWrite`，#2865，尚未合并）

- `.saved` → `done`
- `.unknown` → `submitted_unknown`
- `.failed` → `failed`，不带原因
- `.refused(reason)` → `failed`。`reason` 是原因码，要先翻成旅客看得懂的话再传给 `line`；`.refused(nil)` 或翻不出来的原因码，走不带原因的失败
- `.saving`：正在写入，还没有结果，不显示状态行，只显示进度
- `.updated`：行程刚被别处改过，请旅客再改一次。这一条由 U-4 的行程修改卡单独说明，不归本表

这套对应和接口文档 §3 一致：saved→done，not_saved→failed，unknown→submitted_unknown，proposed→proposed。

## 4. 在哪里用（后续 PR）

| 位置 | 现在的说法 | 改成 |
|---|---|---|
| 行程时间线 `LioItineraryTimelineView` | 已保存到行程 / Saved to Trips | `title(.saved)`，加 `detail(.saved)` |
| 行程列表 `LioTripsView` | 已保存到行程 · 查看 | `title(.saved)` · 查看 |
| 对话里的行程卡 `LioChatTripCard` | 印章上写「已存 / SAVED」；「已保存」只是无障碍标签 | 印章保留，无障碍标签用 `title(.saved)` |
| 地点气泡 `LioPlaceBubble`、住宿页 `LioStayView` | 已加入行程 | 保持不变：这是行程项的增减，不是保存状态 |
| 地点页、首页「今天」里需要预约的项目 | 只写需要预约 | 按 NEEDS 的 `booking_status` 选 `ticketPending` 或 `bookAhead` |
| 行程修改卡（U-4，#2839）、画布的写入状态 | P4 的写入状态 | 用第 3 节的 `line`、`next`、`tone` |
| 对话里的状态行（M-5b） | 还没有 | 用第 3 节；旅客能看到的「已保存、已记下、已删除」只能来自这里 |

### 接线进度

- **已接**（U-5 第二个 PR）：
  - 行程时间线：`title(.saved)` 加 `detail(.saved)`
  - 行程列表：`title(.saved)` · 查看
  - 地点页：`LioPlaceCopy.bookingRequired` 改用 `title(.bookAhead)`
  - 行程修改卡：保存结果和第 3 节的对应关系加了测试锁定
- **地点页的范围**：「需要预约」这个键同时用在地点状态行、门票列表和对话里的地点气泡提示，所以这几处都一起变成「需要提前预订」。P4 #2644 之前没有 NEEDS，凡是需要预约的地方都显示 `bookAhead`，不出现「票待确认」。
  - 首页的预约任务：任务行下面显示 `detail(.bookAhead)` 和对应图标；勾选完成后不再显示（U-5 第三个 PR）
- **待接**：
  - 对话行程卡印章的无障碍标签仍是「已保存」。验收测试 `LioHomeUITests` 按这几个字找印章，改成 `title(.saved)` 要同时改那条断言，另行请示后再做。
  - `ticketPending` 等 P4 #2644 补上订票状态字段后再接。

## 5. 验收进度（#2840）

- [x] 文案表定稿，中英两版，每一句都有单元测试逐字核对（本 PR）
- [ ] 三类状态在行程页、首页和对话里一致，有截图（后续 PR；`ticketPending` 读 P4 出行快照里的 `fixed_items`）
- [ ] 四种写入状态都有对应的显示，各有测试（U-4 和接线时做）
