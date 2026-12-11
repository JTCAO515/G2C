# 写入状态下发到 App：格式定稿（#2994，服务端部分）

本文定下 Lio 新链路把写操作的状态发给 App 的格式。这一版（构建 100）**只定格式，不写代码，也不改契约文件**（总控 1194）。升级契约（`LIO-answer-rich.3`）和服务端、App 两端的代码放到下一版，和数据源一起做。

- 文案：`docs/design/lio-status-copy.md` 第 3 节（`LioStatusCopy`，3 类 × 5 状态）
- 状态的来源：`backend/cj_api/lio_harness/data.py` 的 `WriteStatus`、`WRITE_KINDS`、`WRITE_STATES`、`WriteAction`；`ports.py` 的 `WritePort`
- 两端共用的样例：`docs/design/lio-write-status-examples.json`（下面第 6 节）

## 1. 现状

- 新链路的写操作现在都没有接上。`Ports.writes`（WritePort）和 `HarnessState.write_reader` 都没有调用方，`state.writes` 一直是空的。所以这一版即使把通道做出来，也发不出任何一条状态。
- 数据源要等两件事接上：
  - 行程保存：P4 链合并后，`edit_trip` 接进新链路；
  - 记忆写、删：R 线把 #2660 的程序接成 `Ports.programs['memory_command']`，经 WritePort 写入。
- rich.2 的 `rich` 对象不允许出现未定义的字段（`additionalProperties: false`），所以要新增字段，就得升契约版本。这属于红线。

## 2. 通道：运行效果 `lio_write:` 加时间线 `rich.writes`

照 rich.2 的 `lio_show:` 来做，不走回答流事件：

- 一轮里，宿主每从 WritePort 拿到一条状态（`submit` 或 `query` 的返回值），就写一个运行效果 `lio_write:<json>`（`effect_committed`），写在来源之后、正文之前。
- 在后面某一轮回查出之前 `submitted_unknown` 的结果时，写在**当前这一轮**的运行里，`ref` 用原来那条的。
- `/v2/lio/timeline` 在 App 声明 `accepts=LIO-answer-rich.3` 时，读出 `rich.writes`。读法见第 4 节。
- 重进对话时同样从时间线读回，不需要另开接口。
- 旧镜像只按已知前缀匹配效果，会忽略 `lio_write:`。时间线、显示快照、摘要、导出、擦除这几处都是如此，和 `lio_show:` 一样。

## 3. 一条状态的字段

```json
{"ref": "9f2c41d07a5be318", "kind": "memory_write", "state": "done", "label": "对花生过敏"}
```

| 字段 | 规则 |
|---|---|
| `ref` | 16 位小写十六进制，由 `WriteAction.key` 做 SHA-256 后取前 16 位。只用来把后续更新对到同一条上，不显示给旅客，也不进模型的任何一段（模型看到的 `WriteStatus` 行里没有它）。 |
| `kind` | `trip_save`、`memory_write`、`memory_delete` 三者之一，和 `WRITE_KINDS` 一致。 |
| `state` | `submitted_unknown`、`done`、`failed`、`stopping`、`proposed` 五者之一，和 `WRITE_STATES` 一致。 |
| `label` | 用旅客自己的话说的对象，最多 40 个字符，可以为空字符串。不能出现内部编号，例如 `trip:`、`memory:`、UUID、`run-`；经 `lio_harness/failure.py` 的 `masked()` 处理后必须不变（和卡片的 `unmasked` 检查相同），否则这一条不合格。 |
| `reason` | 只在 `state == "failed"` 时可以有，是旅客看得懂的话，最多 80 个字符，不放内部原因码。其他状态带了 `reason`，这一条视为不合格。 |

旅客能看到的「已保存、已记下、已删除」，只来自 `state == "done"`（`lio-status-copy.md` 原则 2）。

## 4. 时间线怎么读出

- 声明 `LIO-answer-rich.3` 时，`rich` 包含 rich.2 的全部内容，另加 `writes`（数组，可以为空，也可以没有）。只在 v2 上接受这个声明，v3 上回 `400`，规则和 rich.2 相同。
- **原地更新**：在同一个对话里，同一个 `ref` 只显示一次，位置是它**第一次出现**的那条消息，状态取这个对话里**最新**的那一条（按运行事件的顺序）。之后回查出的结果，不在新消息上再出一条。
- **逐条检查**：读出时，每一条都按第 3 节的规则再检查一遍，不合格的只丢掉这一条，其余照常。
- **上限**：每条消息最多 4 条；超过的，按第一次出现的先后保留前 4 条。
- **大小**：整个 `rich` 超过 16384 字节时，按 `entities → cards → show → writes` 的顺序丢，`trip_receipt` 不丢。写入状态关系到旅客是否以为东西已经保存，所以排在 `show` 之后才丢。

## 5. App 怎么处理（UI-2）

- 先声明 rich.3。收到 `400` 时，依次退到 rich.2、rich.1，和 rich.2 现在的回退办法一样：只记在内存里，15 分钟或重启后再试。
- `writes` 里每一条单独解码：`kind` 或 `state` 不认识、缺必填字段、类型不对的，这一条不显示，不猜。
- 服务端的状态名到 `LioWriteKind`、`LioWriteState` 的对照，放在解析状态行的客户端模块里，不放进文案文件。
- 同一个 `ref` 有新状态时原地替换。界面上不显示 `ref`。

## 6. 两端共用的样例

`docs/design/lio-write-status-examples.json` 是下一版两端测试共用的样例。每个用例给出一条消息上写下的 `lio_write:` 效果（按顺序），以及时间线应读出的 `writes`：

- 每个 `kind` 至少一条 `done`；
- `submitted_unknown` 后来回查出 `done`，原地更新，不新增；
- `failed` 带原因；
- 不认识的 `kind`、带内部编号的 `label`、`failed` 以外的状态带了 `reason`，这三种只丢掉这一条；
- 超过 4 条时的截断。

服务端的读出测试和 App 的解码测试，都要把这份样例逐条跑一遍。改这份样例要两端同时改。

## 7. 不在这一版做

- 契约文件 `contracts/message/LIO-ANSWER-RICH-V3.md`、schema 和示例，宿主写效果的代码，时间线读出的代码，App 的声明和显示。下一版和数据源一起做，按红线审。
- 把 `lio-harness-interfaces.md` 链接到本文，和代码 PR 一起做。现在接口文档有别的 PR 正在改，避免两个开着的 PR 改同一个文件。
