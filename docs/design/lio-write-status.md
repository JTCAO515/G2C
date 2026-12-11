# 写入状态下发到 App：格式定稿（#2994，服务端部分）

本文定下 Lio 新链路把写操作的状态发给 App 的格式。这一版（构建 100）**只定格式，不写代码，也不改契约文件**（总控 1194）。升级契约（`LIO-answer-rich.3`）和服务端、App 两端的代码放到下一版，和数据源一起做。

- 文案：`docs/design/lio-status-copy.md` 第 3 节（`LioStatusCopy`，3 类 × 5 状态）
- 状态的来源：`backend/cj_api/lio_harness/data.py` 的 `WriteStatus`、`WRITE_KINDS`、`WRITE_STATES`、`WriteAction`；`ports.py` 的 `WritePort`
- 两端共用的样例：`docs/design/lio-write-status-examples.json`（下面第 6 节）

## 1. 现状

- 新链路的写操作现在都没有接上。`Ports.writes`（WritePort）和 `HarnessState.write_reader` 都没有人接入：`WritePort` 在测试以外没有实现，`lio_harness_host.py` 构造 `HarnessState` 时也不传 `write_reader`，所以 `state.writes` 一直是空的。这一版即使把通道做出来，也发不出任何一条状态。
- 数据源要等两件事接上：
  - 行程保存：P4 链合并后，`edit_trip` 接进新链路；
  - 记忆写、删：R 线把 #2660 的程序接成 `Ports.programs['memory_command']`，经 WritePort 写入。
- rich.2 的 `rich` 对象不允许出现未定义的字段（`additionalProperties: false`），所以要新增字段，就得升契约版本。这属于红线。

## 2. 通道：运行效果 `lio_write:` 加时间线 `rich.writes`

照 rich.2 的 `lio_show:` 来做，不走回答流事件：

- 一轮里，宿主每从 WritePort 拿到一条状态（`submit` 或 `query` 的返回值），就写一个运行效果 `lio_write:<json>`（`effect_committed`），写在来源之后、正文之前。每个效果放一条状态，最多 1024 字节；一个 RUN 最多 8 个 `lio_write:` 效果，超出的不写，并记审计行。读出时这些效果再按 `ref` 合并，每条消息最多出 4 项（第 4 节），两个上限各管一层。
- 在后面某一轮回查出之前 `submitted_unknown` 的结果时，写在**当前这一轮**的运行里，`ref` 用原来那条的。旧消息上的效果不改。
- `/v2/lio/timeline` 在 App 声明 `accepts=LIO-answer-rich.3` 时，**每条消息只读它自己那几个 RUN 上的 `lio_write:` 效果**，读成 `rich.writes`，不跨消息合并。读法见第 4 节，跨消息的“原地更新”由 App 做，见第 5 节。
- **哪种行带 `writes`**：只看这条消息的 RUN 上有没有 `lio_write:` 效果，和回答状态无关；但 `sending`、`answering` 的行和 rich.1 一样永远不带 `rich`，所以也不带 `writes`，回答结束后重读才出现。回答 `completed`、`failed`、`stopped`、截断的行都照样带。最要紧的是“回答失败但写已提交”这一种：写操作的结果和回答是两件事，旅客必须能看到。没有效果的行不带 `writes`。
- 重进对话时同样从时间线读回，不需要另开接口。
- 旧镜像只按已知前缀匹配效果，会忽略 `lio_write:`。时间线、显示快照、摘要、导出、擦除这几处都是如此，和 `lio_show:` 一样。
- **擦除**：消息被擦除时，它 RUN 上的 `lio_write:` 效果跟着擦除，和 `lio_show:` 同一条路径。`memory_write`、`memory_delete` 的 `label` 含有记忆的原文，两类分开处理：
  - `memory_write`：对应的记忆条目后来被删除，或者旅客撤回了记忆同意，读出时丢掉这一项。
  - `memory_delete`：条目被删除正是它要报告的结果，所以条目不在了不丢；`label` 和这条消息一起保留，消息被擦除时跟着擦除。旅客撤回记忆同意时，两类都丢掉。
  具体读哪张表，下一版和代码一起定，并要有测试。
- 开关：下一版的代码挂在一个新开关后面，默认关，开关名和代码一起定，并按规则登记。

## 3. 一条状态的字段

```json
{"ref": "9f2c41d07a5be318", "kind": "memory_write", "state": "done", "label": "对花生过敏"}
```

| 字段 | 必填 | 规则 |
|---|---|---|
| `ref` | 是 | 16 位小写十六进制：`WriteAction.key` 的 UTF-8 字节做 SHA-256，取十六进制的前 16 位。只用来把同一个写操作的各次状态对到一起，不显示给旅客，也不进模型的任何一段（模型看到的 `WriteStatus` 行里没有它）。 |
| `kind` | 是 | `trip_save`、`memory_write`、`memory_delete` 三者之一，和 `WRITE_KINDS` 一致。 |
| `state` | 是 | `submitted_unknown`、`done`、`failed`、`stopping`、`proposed` 五者之一，和 `WRITE_STATES` 一致。 |
| `label` | 是 | 用旅客自己的话说的对象，可以是空字符串，最多 40 个字符（按 Unicode 码位计），不含控制字符和换行。不能出现内部编号：不匹配 `^[a-z_]+:`（如 `trip:`、`memory:`；这也会拒掉 `note: x` 这类以小写英文词加冒号开头的说法，是有意的取舍，宿主生成 `label` 时避开即可），不含 UUID，不含 `run-` 加十六进制；经 `lio_harness/failure.py` 的 `masked()` 处理后必须不变（和卡片的 `unmasked` 检查相同）。 |
| `reason` | 否 | 只在 `state == "failed"` 时可以有，是旅客看得懂的话，最多 80 个字符（同样按码位计，不含控制字符），也要经过上面同样的内部编号和 `masked()` 检查。其他状态带了 `reason`，这一条不合格。 |

除这五个字段外不能有别的字段，有多余字段的条目不合格。

旅客能看到的「已保存、已记下、已删除」，只来自 `state == "done"`（`lio-status-copy.md` 原则 2）。

## 4. 时间线怎么读出（服务端，每条消息各自读）

- 声明 `LIO-answer-rich.3` 时，`rich` 包含 rich.2 的全部内容，另加 `writes`（数组；这条消息没有效果时不带）。只在 v2 上接受这个声明，v3 上回 `400`，规则和 rich.2 相同。
- 按顺序处理这条消息 RUN 上的 `lio_write:` 效果（按运行事件的顺序）：
  1. **先逐条检查**：不合格的效果当它不存在，只丢掉这一条，其余照常。
  2. **再按 `ref` 合并**：同一个 `ref` 在这条消息里只出一项，状态取**最新一条合格的**。最新一条不合格时，退回前一条合格的；一条合格的都没有，这个 `ref` 不出。这样做偏保守：宁可显示旧的“正在确认”，也不凭一条坏数据说“已完成”。WritePort 对已经 `done` 的键不会再写，所以不会出现先 `done`、后来变别的情况。
  3. **`kind` 不能变**：同一个 `ref` 的 `kind` 以第一条合格的为准，之后 `kind` 不同的效果不合格。
- **上限**：每条消息最多 4 项；超过的，按每个 `ref` 第一次出现的先后保留前 4 项。
- **大小**：整个 `rich` 超过 16384 字节时，按 `entities → cards → show → writes` 的顺序丢，`trip_receipt` 不丢。写入状态关系到旅客是否以为东西已经保存，所以排在 `show` 之后才丢。

## 5. App 怎么处理（UI-2）

- 先声明 rich.3。收到 `400` 时，依次退到 rich.2、rich.1、`LIO-answer-followups.1`，和 rich.2 现在的回退办法一样：只记在内存里，15 分钟或重启后再试。
- `writes` 里每一条单独解码：`kind` 或 `state` 不认识、缺必填字段、类型不对的，这一条不显示，不猜。
- 服务端的状态名到 `LioWriteKind`、`LioWriteState` 的对照，放在解析状态行的客户端模块里，不放进文案文件。
- **跨消息的原地更新**：服务端每条消息只给自己那一轮的状态，同一个 `ref` 可能出现在好几条消息上（例如第 1 条是 `submitted_unknown`，第 3 条回查出 `done`）。App 在已加载的时间线里，按 `ref` 只画**一行**：
  - 位置：已加载的消息里，这个 `ref` **最早**出现的那条；
  - 状态：已加载的消息里，这个 `ref` **最新**出现的那一项。
  时间线从最新的一页往前加载，所以最新的状态总是先拿到。往前翻页、加载到更早的同 `ref` 消息时，这一行移到更早的那条消息上，状态不变。
- 界面上不显示 `ref`。

## 6. 两端共用的样例

`docs/design/lio-write-status-examples.json` 是下一版两端测试共用的样例：

- `cases`：服务端读一条消息。给出这条消息 RUN 上的 `lio_write:` 效果（按顺序），以及时间线应读出的 `writes`。覆盖：
  - 每个 `kind` 至少一条 `done`；
  - 同一条消息里 `submitted_unknown` 后回查出 `done`，合成一项；
  - `failed` 带原因，以及其余状态；
  - 不认识的 `kind`、带内部编号的 `label`、`failed` 以外带 `reason`、多余字段，各自只丢这一条；
  - 最新一条不合格时退回前一条合格的；
  - `kind` 变了的效果不合格；
  - 超过 4 项时截断。
- `app_cases`：App 跨消息合并。给出已加载的几条消息各自的 `writes`（从旧到新），以及应画出的行：在哪条消息上、什么状态。`rows` 按所在消息从旧到新排，同一条消息里按 `ref` 在这条消息 `writes` 中的先后排。

服务端的读出测试跑 `cases`，App 的解码测试跑 `cases` 的 `writes` 和全部 `app_cases`。改这份样例要两端同时改。

## 7. 不在这一版做

- 契约文件 `contracts/message/LIO-ANSWER-RICH-V3.md`、schema 和示例，宿主写效果的代码，时间线读出的代码，App 的声明和显示。下一版和数据源一起做，按红线审。
- 把 `lio-harness-interfaces.md` 链接到本文，和代码 PR 一起做。现在接口文档有别的 PR 正在改，避免两个开着的 PR 改同一个文件。
