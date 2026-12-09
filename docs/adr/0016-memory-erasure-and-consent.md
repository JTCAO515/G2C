# ADR-0016：记忆删除与同意（系统发起的删除、撤回同意、保存期限、清除边界）

- 状态：**proposed**，等总控审定。构建 100 R 线起草；总控 12-09 同意把删除部分从 ADR-0015 拆出来单独写，编号留给 R 线（reminders 528）。
- 日期：2026-12-09
- Issue：[#2665](https://github.com/JTCAO515/G2C/issues/2665)（R-1a；父票 #2659）
- 关联：
  - [ADR-0015](0015-memory-data-model.md)：记忆数据模型。本 ADR 修订它的决定 4.3 和决定 6，迁移 0071 按两份 ADR 合在一起实现。
  - [ADR-0014](0014-journey-and-trip-ops.md)：这趟出行的结束。
  - 《Lio 记忆专项方案（第三版）》第四、九、十二节。
  - P-3 #2643：按条目遮盖。
  - 恢复执行单 `coord/notes/r-p0-memory-erasure-503.md`。
  - 法务 #2664。

## 背景

现在的单条擦除，以 `origin/main` e62017de3 为准：

- **只能由旅客带令牌的请求驱动。**
  - `ErasureService.delete(token, original)` 先解析客户端的 `MEMORY-ERASURE@1` 动作字节，字段是 `action_id`、`item_id`、`expected_version`、`derived_range`。
  - 接着在同一个请求里依次做五件事：
    1. 通过令牌绑定账号；
    2. 用会话的消息上下文抓历史头（`with_erasure_headers`）；
    3. `freeze`：停用条目和来源，写擦除清单和围栏；
    4. 建清理操作（`coordinator.create`，确认摘要取自动作字节）；
    5. 按 `ORDER` 的八个目标逐个推进。
- **没有后台续跑。**
  - 清理卡在某个目标上，只有旅客用同一份动作字节再发一次，才会继续往下走。
  - 香港现在就有 5 单卡在 business/message（恢复执行单）。
- **擦除结束后留下什么。**
  - 清理完成时，条目、来源、操作、管理动作和擦除清单都被删掉，只在 `cj_memory_erasure_fence` 留下哈希（只追加，永久保留）。
  - 回答里写明了留下哪些：`retained=['original_chat','accepted_formal_trip','minimum_hashed_barriers']`。
  - 也写明了做不到哪些：`limits=['already_sent_model_requests','already_displayed_history','external_provider_retention']`。
- **`_REPLY_ALLOWED` 会永久停掉旧回复。**
  - 位置在 `cj_api/lio_assistant_context.py:46-50`。
  - 只要账号有过任何一条停用或擦除，或者有任何一行围栏，旧回复就永久不再作为上下文带入。
- **香港日备的保留期。**
  - 日备存到 OSS，桶的生命周期是 30 天（`deploy/hk/README.md` 每日备份一节）。

ADR-0015 留下了这些系统发起的删除，现在都没有入口：

- 存档关闭时，出行一结束就删除；
- 撤回某个子类的同意后，成批删除；
- 保存期限到期删除；
- 存档重新启用时删除旧行；
- 「只今天」的条目到期删除。

## 决定

### 1. 系统发起的删除走同一条擦除链路，只多一个服务端入口

不另造一套删除。系统删除和旅客删除共用 `freeze`、擦除清单、围栏、清理协调器、八个目标、`item_cleanup`，以及注销清理的锁序。区别只有三处：

| | 旅客删除（现状） | 系统删除（新增） |
|---|---|---|
| 动作字节 | 客户端发来的 `MEMORY-ERASURE@1` | 服务端生成的 `MEMORY-SYSTEM-ERASURE@1`，字段：`version`、`action_id`、`item_id`、`expected_version`、`derived_range`、`reason`、`trigger_ref` |
| `action_id` | 客户端给 | 确定值：`'sys:' + sha256(b'MEMORY-SYSTEM-ERASURE@1\0' + scope + b'\0' + trigger_ref + b'\0' + item_id)`。`'sys:'` 前缀加上带 NUL 的命名空间，不会和客户端 id 撞上。同一个触发事件对同一条目，重试时 id 不变，所以是幂等的 |
| `operation_id` | `memory-erasure-v1:` + 哈希 | `memory-system-erasure-v1:` + 哈希，算法与现有的相同 |
| 账号和消息上下文 | 由令牌绑定 | worker 内部按 scope 绑定，下面单独说明 |

**账号和消息上下文怎么绑定**

- worker 用的绑定和它跑 RUN 时用的是同一个服务端绑定，不是客户端输入。
- 账号主体由准入表按 scope 反查。账号已经退役或者正在注销时，跳过这一单，交给注销清理去做。
- 历史头用 worker 的消息上下文抓取，上限和旅客路径相同。

**`trigger_ref` 的格式**（不含内容）

| 触发 | `trigger_ref` |
|---|---|
| 出行结束 | `journey:<journey_id>` |
| 撤回同意 | `consent:<seq>` |
| 保存期限到期 | `retention:<scope 最近出行的 journey_id>` |
| 存档重新启用 | `reactivate:<新 item_id 的 sha256>` |
| 「只今天」到期 | `day:<context_id>` |

**`reason` 的取值**

在 ADR-0015 决定 4.3 原有取值的基础上，加一个 `day_ended`。全部取值：`traveler`、`consent_withdrawn`、`retention`、`reactivated`、`journey_ended`、`day_ended`。

**锁序**

- 先 message scope，再 memory scope，和 `storage-registry.json` 的记忆条目一致。
- 成批删除时，每个条目各自一个事务、各自 `freeze`。已经有擦除清单的条目跳过，否则 `freeze` 会报 Conflict。
- 不在一个大事务里冻结多条，避免长时间锁住 memory scope。

### 2. 后台驱动：系统删除自己续跑，卡住会告警

worker 里加一个周期任务 `memory_erasure_driver`，起点值是每 5 分钟一次。每一轮做三件事：

1. **找出要删的。** 按下面第 3 到第 5 节的规则找出该删的条目，逐条生成系统删除。
2. **续跑没完成的系统删除。** 找出 `operation_id` 以 `memory-system-erasure-v1:` 开头、还没完成的操作，用原来的动作字节再推进一次。
   - 擦除清单还在时，从清单的 `original_input` 读出动作字节。
   - 清理最后一步已经把清单删掉时，按触发规则重新生成动作字节。系统动作字节是确定的：`expected_version` 就是围栏 action 行里的 `item_version` 减 1，因为 `freeze` 只加一次版本。
   - 重新生成的字节必须和围栏里的 `original_input_sha256` 一致，不一致就停下并告警。
3. **卡住就告警。** 同一个操作连续失败 6 次，或者超过 24 小时还没完成，写一行 `LIO_MEMORY_ERASURE_STALLED`。这一行只带哈希过的 operation_id、目标名和失败类名，交给 ops_alerts 计数告警。卡住期间，旅客看到的是「已停止使用，存储的副本还在清理」（ADR-0015 决定 3）。

旅客自己发起、卡住的删除，这个任务**不接管**。那是恢复执行单要处理的事，需要另行决定；本 ADR 不改变它们现在的行为。

### 3. 出行结束、当天结束

驱动每一轮都去读 `cj_journey`，找出已经结束、而且 scope 里还有 `context_kind IN ('journey','day')`、指向这趟出行的有效条目。不依赖出行那边发事件：事件可能会丢，轮询是幂等的。

| 条目 | 出行结束时 |
|---|---|
| 一般偏好的 `journey`、`day` 条目 | 改成 `expired`，不删除。旅客可以在记忆页上看到并删除 |
| 出行信息，同意记录是 `after_trip_keep`，并且 `CJ_LIO_MEMORY_ARCHIVE` 开着 | 改成 `archived` |
| 出行信息，其他情况（选了 `after_trip_delete`、存档开关关着，或者没有同意记录） | 系统删除，`reason=journey_ended` |

当天结束的判断：`expires_at` 已经过了，而且这一段聊天也已经结束（判定归 R-1d）。

- 一般偏好的 `day` 条目：改成 `expired`。
- 出行信息的 `day` 条目（旅客点了「只今天」）：系统删除，`reason=day_ended`。

### 4. 撤回同意

**撤回出行信息某个子类的同意**

旅客在记忆页或确认卡上撤回某个子类的同意时，请求里写一条 `cj_memory_consent_event`，`decision=withdraw`，并返回「已撤回，正在删除这类信息」。

这个子类在本账号下的全部条目，不论状态，存档也算在内，都由驱动在下一轮生成系统删除，`reason=consent_withdrawn`，`trigger_ref=consent:<seq>`。撤回之后，这个子类的新写入一律拒绝，直到旅客重新同意。

**撤回 0060 的「基础记忆」同意**

方案第十二节要求「撤回某类同意后，该类已存的按删除处理」。现在撤回基础记忆同意，只是停止使用，不删除。改成删除，是对一般偏好的行为改变，所以：

- 放在 `CJ_LIO_MEMORY_MODEL_V3` 后面；
- 开之前告知文案要先更新（R-1c）。

开了以后，撤回基础记忆同意，等于对全部一般偏好条目生成系统删除，`reason=consent_withdrawn`，`trigger_ref=consent:basic:<0060 的 seq>`。

### 5. 保存期限

只在 `CJ_LIO_MEMORY_ARCHIVE` 开着时运行。驱动每天跑一次：如果一个 scope 最近一趟 `cj_journey` 的 `created_at` 早于 `now() - CJ_MEMORY_ARCHIVE_RETENTION_DAYS`（起点值 730），这个 scope 的全部 `archived` 条目都做系统删除，`reason=retention`。

开关和期限都要等法务意见（#2664）。

### 6. 删除记录：不改擦除关联，删除原因放进删除记录（修订 ADR-0015 决定 4.3）

擦除关联编码（`association_codec.VERSION`）**不升级**。删除原因和时间不经过关联，直接写进删除记录。

- `cj_memory_deletion_record` 把 ADR-0015 里的 `deleted_at` 拆成两列：
  - `requested_at`：`freeze` 时，在同一个事务里写入这一行，带上 `reason`、`tier`、`trip_class`、`slot`、`consented_at`。
  - `completed_at`：`AuthorityItemHook` 删掉条目的同一个事务里写入。
- 运行角色只能 INSERT；清理角色只有 `UPDATE(completed_at)`，并且只能在 `completed_at IS NULL` 时改。
- 键用 (scope, item_sha256, operation_id)，同一条目重复删除时能区分开。

这样旅客删除、系统删除都会留下「什么时候要求删的、什么时候删完的」，而且不含内容。

### 7. 删除后半句原话照样遮住（修订 ADR-0015 决定 6）

ADR-0015 原本的设计是：把 span 坐标并进擦除关联，等清理最后一步再删 span。这样做要升级关联编码，而且清理完成以后，P-3 就再也读不到位置。

改成另建一张遮盖表：

- 新表 `cj_message_mask`。
  - 键：(scope, conversation_id, generation, sequence, message_id, ordinal)。
  - 其他列：`input_sha256`、`start`、`end`、`recorded_at`。
  - 只有位置，不存任何内容，也不关联 item_id。
- `freeze` 时，在同一个事务里把这条目的全部 span 复制成遮盖行。只有 `reason=reactivated` 时不写遮盖。
- span 照旧在清理时删掉。遮盖行保留到注销账号时才删。
- P-3 读上下文时，按遮盖行把那半句换成占位符。`input_sha256` 对不上时，退回到整条消息遮盖。
- 半句遮盖属于 P-3 的改动。在 P-3 实现之前，有遮盖行的消息整条不进上下文。这比现在只按围栏处理更严，不会更松。

### 8. `_REPLY_ALLOWED` 的永久停用：出行信息写入前，P-3 必须先开

`_REPLY_ALLOWED` 的规则是：账号只要有过任何停用或擦除，旧回复就永久不再带入上下文。系统删除每次都会写围栏，所以只要账号有出行信息，出行一结束就会永久失去「最近回复」这项上下文。

放松这条规则，前提是先知道哪条回复给模型带了哪条记忆。P-3（#2726，`CJ_LIO_MEMORY_MASK`）已经补上了「给出记录」，有了它，就可以只扣下真正带了被删条目的那几条回复。

因此：**`CJ_LIO_MEMORY_TRIP_INFO` 只能在香港 `CJ_LIO_MEMORY_MASK=1` 时打开**。worker 启动时检查这条依赖，不满足就拒绝启动。这是新加的检查，放在 `deploy/hk/configuration.py` 登记开关的地方。

存档条目和过期条目：P-3 按给出记录判断时，凡是复述过存档或过期出行信息的回复，也一律扣下。这样做也解决了 ADR-0015 提出的「存档经由旧回复又进了提示词」的问题。

### 9. 清除边界和对旅客的说法

| 地方 | 删除时怎么办 | 多久清完 |
|---|---|---|
| 记忆表、擦除清单、span | 清理完成时删掉 | 在线清理完成即清完，一般几分钟；卡住会有告警（第 2 节） |
| 运行记录、计量输入、消息派生载荷（`checkpoints/run`、`business/usage`、`business/message`） | 按 0045 记忆目的的擦除，涂掉关联到的载荷 | 和上一行相同 |
| 聊天原话（`cj_message_receipt`） | 不删，因为它是旅客自己的聊天记录。用遮盖行和围栏让它不再送进模型（第 7 节） | 立刻生效 |
| 已经发给模型接口的请求、已经显示过的回答 | 做不到撤回（现有的 `limits`） | — |
| 日志 | `LIO_` 开头的行本来就不含内容；新加的行（第 2 节）也只带哈希 | — |
| 香港日备 | 不单独修改备份；等 OSS 生命周期到期，自然删掉 | 最长 30 天 |
| 已经存在、命中私密词的抽取任务 batch（ADR-0015 决定 4.2） | 迁移前先读回计数。清理工具只删「没有发布出条目、batch 命中 `sensitive()`」的任务行。**执行属于香港的删除操作，要先报总控，并转 JT 批准**，之后再由 C9 执行 | 工具执行以后 |

旅客看到的说法（R-1c 照这个写）是：「已停止使用。存储的副本几分钟内清理完，备份中的副本最长 30 天后消失。已经发给模型的请求无法撤回。」

### 10. 开关和依赖

| 开关 | 默认 | 管什么 | 依赖 |
|---|---|---|---|
| `CJ_LIO_MEMORY_TRIP_INFO` | 关 | 出行信息的写入；驱动里出行信息的到期、撤回、删除 | `CJ_LIO_MEMORY_MODEL_V3=1`，`CJ_LIO_MEMORY_MASK=1`；本 ADR 的实现已经合并 |
| `CJ_LIO_MEMORY_ARCHIVE` | 关 | 存档、保存期限 | `CJ_LIO_MEMORY_TRIP_INFO=1`；法务 #2664 |
| `CJ_LIO_MEMORY_MODEL_V3` | 关 | 驱动里一般偏好的过期；撤回基础记忆同意时的删除 | 见 ADR-0015 |

这三个开关都只进 worker.env 的 `LIO_SWITCHES`，依赖关系在启动时检查。驱动任务本身是否启动，由前两个开关里任何一个打开来决定。

## 迁移

不另开迁移号。0071 同时实现 ADR-0015 和本 ADR 的修订：

- 删除记录按第 6 节的列；
- 新表 `cj_message_mask`：RLS 写法照 `cj_memory_*`；运行角色只能 INSERT 和 SELECT；只由注销清理删除；在 `storage-registry.json` 里登记；
- 擦除清单的 `original_input` 要能装下系统删除的动作字节（长度上限不变）。

0071 的 down 检查加一条：`cj_message_mask` 为空。

## 验收

| 验收框 | 证据 |
|---|---|
| [L1] 系统删除走完全部八个目标，留下删除记录（`requested_at`、`completed_at`）、围栏和遮盖行，没有留下内容 | PG 测试：对出行结束、撤回同意、保存期限、「只今天」到期、重新启用五种触发各跑一次，并做 ADR-0015 的 L1 私密扫描 |
| [L1] 同一个触发重复执行是幂等的；卡住以后驱动能续跑；超过阈值会写告警行 | PG 测试：注入目标失败，然后恢复 |
| [L1] 撤回同意以后，这个子类再写入会被拒绝；重新同意后可以写入 | 单测 |
| [L1] `CJ_LIO_MEMORY_TRIP_INFO` 打开而依赖不满足时，worker 拒绝启动 | 单测 |
| [L2 → C9] 香港开开关前，旧单的恢复已经按恢复执行单处理完毕 | C9 读回 |

## 不在这份 ADR 里

- 旅客自己发起、卡住的删除怎么恢复：恢复执行单另定，要 JT 批准。
- 确认卡、告知条、撤回入口的界面和文案：R-1c。
- 「一段聊天」什么时候算结束：R-1d。
- P-3 的半句遮盖和按给出记录扣下回复：P-3 后续。
- 跨行程自动生效的安全信息：等法务。

## 要 JT、法务或总控定的

- 存档和保存期限：#2664。
- 已经存在的私密抽取任务的清理工具：执行前要 JT 批准，因为这是删除香港的数据。
- 撤回基础记忆同意改成删除一般偏好：这是行为改变，放在 `CJ_LIO_MEMORY_MODEL_V3` 后面。开之前请总控确认告知文案已经上线。
