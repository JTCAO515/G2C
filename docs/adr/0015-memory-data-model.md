# ADR-0015：记忆数据模型（三个标签、七种状态、私密不存原话）与迁移 0071

- 状态：**accepted**（总控审定：12-09 reminders 528 定三件事，随 #2863 合并；reminders 551 确认状态。决定 3、4.3、6 由 ADR-0016 修订）。原为 proposed。构建 100 R 线起草（reminders 511）；已按三轮红线设计审查改过。迁移代码等 S22 链（0068–0070）合并后再写，这份只定设计和迁移方案。
- 日期：2026-12-09
- Issue：[#2665](https://github.com/JTCAO515/G2C/issues/2665)（R-1a；父票 #2659，总票 #2639）
- 关联：
  - [ADR-0014](0014-journey-and-trip-ops.md)：这趟出行 `cj_journey`。
  - 《Lio 记忆专项方案（第三版）》（`docs/plan/build100/memory-plan-v3.md`）第四、五、九、十二节和附二。
  - P-3 #2643：按条目遮盖历史。
  - 法务 #2664：存档保存期限。
  - 待写的 ADR-0016「记忆删除与同意」（见「不在这份 ADR 里」）。

## 背景

现状以 `origin/main` e62017de3 为准。

- **一条记忆是 `cj_memory_item` 里的一行**，键是 (scope, item_id)，scope 是 message scope。
  - `status` 只有四个值：`candidate`、`active`、`disabled`、`withdrawn`。
  - `extent` 只有 `long_term`、`current` 两个值。
  - `context_kind`（0021）：`long_term` 行固定是 `legacy`；`current` 行是 `legacy`（按对话）或 `travel`（`cj_travel_context`）。
  - 内容放在 `original_input`：MEMORY 命令的严格 JSON，含 `kind`（取值 `fact`、`experience`、`preference`、`inference`）和 `text`。
- **同一条记忆写在好几张表里，字节并不完全相同。**
  - Lio 路径：item、source、operation 存的是同一份命令。
  - 手填路径：item 和 source 存补了 source_id 的命令，operation 存原始请求（`manual.py:18-20`）。
  - 管理动作存的是动作字节。其中 edit 动作带 `text`（`edit.py:18,41`）。
- **`subject`**：
  - Lio 试点由 `local_lio_memory.py:58` 限定为 `self`。
  - 手填和 M3 的 `subject` 取自部署配置（`manual.py:53`、`local.py:59`）。
- **`withdrawn` 有三种来历，并不都是「正在清理」。**
  - 进了擦除链路的：有 `cj_memory_erasure_manifest`，清理完会删行，只在 `cj_memory_erasure_fence` 留哈希。
  - 候选被拒的：直接写成 `withdrawn`，不进擦除（`publication_store.py:150-156`）。
  - STOP-USE@1：不删，保留业务字节（`stop_use.py:1`）。
- **从对话抽候选的任务**：
  - 任务在调模型之前就入队了（`lio_candidates.py:99-100`）。
  - 整轮原话存在 `cj_memory_history_job.batch`（`codec.py:142`，`ensure_ascii` 编码）。
  - 模型的原始输出存在 `result_bytes`（`publication_store.py:21-29`）。
  - 私密检查只在发布时才做（`lio_candidates.py:46-50`）。所以命中私密词的整轮原话，今天就已经可能存在任务表里。
- **方案要的这些都还没有**：
  - 谁的：同行人、大家；
  - 管多久：当天、这趟；
  - 推测有没有确认；
  - 三种状态：取代、过期、存档；
  - 私密不存原话；
  - 按子类的同意；
  - 不含内容的删除记录；
  - 半句原话的位置。

## 决定

### 1. 一条记忆仍是 `cj_memory_item` 的一行，只加列，不换表

擦除清单、围栏、管理动作、P-3 的给出记录（`sha256(item_id)`）、App 记忆页，都按 (scope, item_id) 工作。换新表等于把它们全部重接一遍。

新加一列 `command_schema smallint`，共三种取值：

- **NULL**：schema 1/2 的字节，`context_kind` 只能是 `legacy` 或 `travel`。旧解析器能读。`long_term` 的一般偏好不论是新代码还是旧代码写的，都用这种。
- **2**：扩展后的 schema 2，用于一般偏好的 `journey` 和 `day` 条目，带 `text`。旧解析器读不了（`typed.py:47,78-80` 只认 `legacy`、`travel`）。
- **3**：只用于出行信息（决定 4.1），不带 `text`。旧解析器读不了。

回滚检查和旧接口的过滤都靠这一列。

### 2. 三个标签

| 标签 | 存在哪 | 取值 | 说明 |
|---|---|---|---|
| 谁的 | 沿用 `subject` | `self`（本人）、`party`（大家）、`companion:<关系>`（同行人） | 写法和 `cj_needs` 的正则相同，关系词表以本 ADR 为准：`spouse`、`partner`、`child`、`parent`、`grandparent`、`sibling`、`friend`、`colleague`、`other`。不存姓名，也不存具体年龄。拿不准时标 `party`。一个账户按一个人处理，`self` 就是账户主人。 |
| 管多久 | 新增生成列 `duration` | `day`、`journey`、`long_term`；旧数据另有 `legacy_current` | 由 `extent`、`context_kind` 用纯文本的 CASE 算出（先判断 extent），满足 IMMUTABLE。`journey`：`extent='current'`，`context_kind='journey'`，`context_id` 是 `journey_id`。`day`：`extent='current'`，`context_kind='day'`，`context_id` 写成 `<journey_id>/<旅客当地日期>`，必须有 `expires_at`。旧的 `legacy`、`travel` current 行，行为不变。 |
| 怎么来的 | 新增 `provenance`，可空 | `stated`（明说）、`confirmed_inference`（确认过的推测）、`unconfirmed_inference`（还没确认的推测） | 只有前两种能进提示词，由读取一侧强制。值为 NULL 只出现在开关关闭时旧代码写的行，读的时候按旧规则推导：`kind='inference'` 时，只有 `active` 算确认过，其余状态都算没确认；`kind` 不是 `inference` 的算明说。 |

`journey_id` **不加数据库外键**。原因有两个：`cj_journey.scope` 是 trip scope（`'t'+sha256(message scope)[:40]`），和记忆用的 message scope 不是同一个值；换算要用 `convert_to`，这个函数是 STABLE，不能写进生成列或约束。

**写入时校验**（`journey`、`day` 两种条目都要做）：

1. 在代码里用 `trip_scope_for(message scope)`（`agent/cj_agent/draft.py:41-43`）算出 trip scope。
2. 按锁序 MESSAGE → Trip → MEMORY，在同一个事务里先设置 0068 的 trip RLS 变量 `cj.trip_scope`（分支 `b100/p4-c-journey-0068` 的 0068 第 136-147 行；以合并时的代码为准）。然后 `SELECT ... FROM cj_journey WHERE scope=<trip scope> AND journey_id=%s AND state='active' FOR SHARE`。读不到就拒绝写入。这把锁一直持有到记忆写入提交，避免和「结束出行」抢先后。写法参照手填路径持有旅行租约（`typed.py:148-168`）。
3. `day` 的 `context_id` 格式是 `<journey_id>/<YYYY-MM-DD>`。
   - 日期是旅客当地的「今天」，按凌晨 04:00 切日（起点值），`expires_at` 就是下一个 04:00。这样，凌晨 01:00 说的「今晚」只管到当天 04:00，不会多管一整天。
   - 时区：方案说按旅客「所在地」算。服务端拿不到实时位置，所以先用这趟出行的目的地城市，取不到时用 `Asia/Shanghai`。等 App 能报所在地后再换。

**读取时兜底**：`journey` 和 `day` 条目只有在 `journey_id` 等于本账号当前那一趟 active 出行时，才进提示词。读取一侧每轮都会查到当前出行，不在这一趟的条目，状态是什么都跳过。这样出行结束的事件即使没处理或处理晚了，条目也不会继续被用。这条兜底对一般偏好的 `journey` 条目同样适用，在 ADR-0016 落地之前就生效。后台把状态改成 `expired` 或 `archived`，只是为了让状态显示正确。

另加两列：

- `tier`：`general` 表示一般偏好，`trip_info` 表示出行信息。
- `trip_class`：取值 `companion`、`diet`、`mobility`。`tier='trip_info'` 时必填，否则必须为空。

方案里的第三档「跨行程自动生效的安全信息」**不预留取值**，等法务意见后另开 ADR。

出行信息的约束：

- `duration` 只能是 `day` 或 `journey`；
- `provenance` 不能为空，而且只能是 `stated`（私密信息不做推测）；
- `command_schema=3`。

优先级：`day` 高于 `journey`，`journey` 高于 `long_term`。现有唯一索引 `cj_memory_active_typed_slot` 的键里已经有 `context_kind` 和 `context_id`，所以三种可以同时有一条有效。`Transaction.insert` 里在代码层做的冲突检查（`postgres.py:98-103`）也要同步改。

### 3. 七种状态

| 旅客看到 | 存储里 | 进提示词 |
|---|---|---|
| 待确认 | `candidate`（沿用） | 否 |
| 有效 | `active`（沿用） | 是，同时要满足 provenance |
| 已停用 | `disabled`（沿用，可恢复）；没有擦除清单的旧 `withdrawn`（不可恢复） | 否 |
| 已被取代 | `superseded`（新增，只限一般偏好） | 否 |
| 已过期 | `expired`（新增） | 否 |
| 已存档 | `archived`（新增，只限出行信息） | 否 |
| 已删除 | 行已经删除，另有 `cj_memory_deletion_record`；有擦除清单的 `withdrawn` 显示为「已停止使用，存储的副本还在清理」。如果清理卡住，一直显示这一句，不会说「已删除」；卡住后怎么重试、怎么告警，在 ADR-0016 里定 | 否 |

**旧的 `withdrawn` 怎么归类**：按有没有 `cj_memory_erasure_manifest` 分成两种，见上表。新代码不再给出行信息写「withdrawn 但不擦除」。旅客点「都不要」、删除出行信息，一律走真删。

**状态只能往前走**：

- `candidate` 可以变成 `active`，或者删除。
- `active` 可以变成 `disabled`、`superseded`、`expired`、`archived`，或者删除。
- `disabled` 可以变回 `active`，或者删除。
- `superseded`、`expired` 只能删除。
- `archived` 只能删除，或者「重新启用」。重新启用的做法：新建一行 `journey` 条目，用新的 source（`source_graph` 不允许两行共用 source），旧的存档行由系统删除（见 ADR-0016）。原来那行不会复活。
  - 新条目先复制旧行的 `cj_memory_item_span`（换成新的 item_id），然后才删旧行。这样旅客以后删掉新条目时，原话照样能被遮盖、能进围栏。
  - 这一次删除的 `reason` 是 `reactivated`，它**不把来源消息加进围栏，也不遮盖**。旅客只是重新确认了同一个需要，并没有要求删掉旧对话。否则 `erasure_fence.py:93-98` 会让旧对话的模型历史被拒。具体做法在 ADR-0016 里定。

**取代**：新加一列 `superseded_by_sha256`，存新条目的 `sha256(item_id)`。不建外键，也不存明文 id，和 0044 围栏「不留 ID」的原则一致。新条目被删除时，旧值继续保持「已被取代」，不会自动恢复成有效：旅客删掉的是「这个偏好」，自动复活旧值等于替旅客做了一次写入。旧值在记忆页的「以前」里可以单独删除。

**时间列**：

- `state_changed_at`：可空。旧行为 NULL；新代码每次转换状态时写入。每次转换照旧把 `cj_memory_scope.epoch` 加一，所以 P-3 的 epoch 检查和 `require_current` 都不用改。
- `expires_at`：只给 `day` 条目用。当天的条目按旅客当地时间算到次日凌晨失效。如果那时旅客还在连着聊，就等这一段聊天结束再失效。「一段聊天什么时候算结束」的判定归 R-1d。

### 4. 私密信息不存原话

#### 4.1 命令 schema 3

出行信息条目使用命令 schema 3。和 schema 1/2 的区别：

- 没有 `text`，改为 `need`：固定目录里的一个代码，例如 `diet.halal`、`diet.allergy`、`mobility.fewer_steps`、`companion.present`。
- 可选的 `qualifier`，同样从目录里选：
  - 过敏原：`peanut`、`shellfish` 等；
  - 孩子年龄段：`0-2`、`3-5`、`6-12`、`13-17`；
  - 同行人的语言。
- 目录里没有的过敏原，记为 `qualifier='other'`，另加 `label`。`label` 不超过 24 个字，只能由旅客在确认卡的输入框里填写，不能取自聊天原话。
- 原因一律不存。

目录本身带版本号，由解析器限定取值；具体内容归 R-1b、R-2a。

**slot 的写法**是 `<need>[:<qualifier>][#<序号>]`，例如 `diet.allergy:peanut`、`companion.present:6-12#2`。这样，同一个需要只会有一条有效；第二个同年龄段的孩子用序号区分。

出行信息的管理动作（edit）也只接受 schema 3，不收 `text`。

**id 不能透露内容**：出行信息的 `item_id`、`source_id`、`operation_id` 必须含不少于 128 位的随机部分，不能从 need、qualifier 或 slot 推出来。现有 id 是由低熵输入算出来的（`extraction.py:61-65`、`decision_publication.py:12-18`），出行信息不能沿用。原因是这些 id 会以明文形式进入清理账本（`cj_cleanup_step.request_bytes`，按登记保留），它们的 sha256 也会进入围栏和删除记录。如果 id 由需要推出，只要穷举几十个需要代码，就能反推出「清真」。

#### 4.2 每个落盘位置怎么处理

| 位置 | 现在有没有原话 | 出行信息怎么处理 |
|---|---|---|
| `cj_memory_item.original_input`、`cj_memory_source.approved_input`、`cj_memory_operation.original_input` | 一般偏好有 `text` | schema 3，不含原话 |
| `cj_memory_management_action` 的 edit 动作 | 带 `text` | 只收 schema 3 |
| `cj_memory_history_job` 的 `batch` 和 `result_bytes` | 存着整轮原话和模型输出 | 出行信息不走这条链路，确认卡直接写 schema 3 命令。另见下面的「抽取入队前的私密检查」 |
| `cj_memory_history_candidate_action.original_input` | 候选确认动作带 `text`（`publication_store.py:172`） | 这只发生在一般偏好上，出行信息没有候选确认这一步 |
| `cj_memory_history_action`、`cj_memory_history_origin`、`cj_memory_history_job.candidate` | 只有坐标和回执 | 不需要处理 |
| 清理账本 `cj_cleanup_step`、`cj_cleanup_operation` | 有明文 item_id | 出行信息的 id 是随机的（4.1），从 id 推不出需要 |
| `cj_memory_erasure_manifest.evidence` 的 `text_sha256` | 消息正文的哈希 | 是暂存数据，清理的最后一步会删掉（`item_cleanup.py:95`）。L1 扫描在清理完成后进行 |
| `cj_memory_item_span` | 只有位置 | 不存半句话，也不存它的哈希 |
| `cj_memory_consent_event`、`cj_memory_deletion_record` | — | 只存模板版本号、子类和时间（见 4.3） |
| `cj_message_receipt`、运行记录（含确认卡这个运行事件）、计量的 `input_bytes`、追踪 | 这是聊天记录本身，以及它的副本 | 不属于记忆表。按 P-3 遮盖、0045 的 memory 目的擦除和注销清理处理，范围写在 ADR-0016 |
| 日志 | `LIO_` 行不含内容 | 不变 |
| 香港日备 | 含上面所有表 | 删除后，备份要等保留期满才会消失；告诉旅客「多久清完」时把备份保留期算进去，写在 ADR-0016 |

一般偏好只存最短的那半句。写入前再过一次 `sensitive()`，命中就截掉或拒绝。这条约束写在这里，由 R-1b 的写入路径实现。

**抽取入队前的私密检查**

抽取任务有三个入队入口：

- Lio 单条消息（`memory_jobs/.../postgres.py:204`）
- M3 历史段落，最多 100 条消息（`service.py:123`）
- 决策任务，batch 里带行程文档（`decision_service.py:62`）

处理办法：

- **Lio 入口**：开关 `CJ_LIO_MEMORY_MODEL_V3` 打开后，整轮命中 `sensitive()` 的回合不入队。检查放在 `lio_memory_gate.py` 现有的入队前跳过逻辑旁边。
  - 这会少一行任务、少一次计量调用，属于行为改变，所以放在开关后面。
  - 一般偏好不会因此多丢：今天这样的回合在发布时整轮就会失败（`lio_memory_preferences.py:267`、`lio_candidates.py:46-50`）。
  - 这样做等于暂时放弃了方案里「只存 We don't rush，丢掉 my knee isn't great」那种半句抽取。原因是 batch 必须和原消息逐字节一致（`codec.py:138`），要做半句，R-1b 得换一种不落原文的 batch 格式。目前先接受这个取舍，和 #2000 的做法一致。
- **M3 历史段落和决策任务**：迁移前读回这两个入口在香港是否开着。它们必须保持关闭，直到 R-1b 拿出不落原文的格式。
- **保证有多强取决于词表**：词表没认出来的私密回合，照样会落进 batch。
- **已经存在的这类任务**：迁移前读回计数，由 ADR-0016 决定怎么清理。

#### 4.3 同意记录和删除记录

**同意记录**：新表 `cj_memory_consent_event`，写法参照 0060 的 `cj_lio_memory_consent`：

- 只追加。触发器只保证 `seq` 递增；0060 还要求和上一行状态相反，这张表的 decision 不只两种取值，所以不照搬这一条；
- 随 `cj_message_scope` 级联删除；
- 有 `account_retired` 限制策略。

列：

- `scope`、`seq`、`journey_id`、`trip_class`
- `decision`：`keep_journey`、`today_only`、`none`、`after_trip_keep`、`after_trip_delete`、`withdraw`
- `consent_text_version`：卡片模板的版本号，不对渲染后的卡片内容取摘要
- `request_id`、`recorded_at`

不存条目内容，不存 item_id。它和 0060 的「基础记忆」同意是两层：

- 0060 管的是能不能记，账号级；
- 这张表管的是每趟出行、每个子类留不留。

**删除记录**：新表 `cj_memory_deletion_record`。列：

- `scope`、`item_sha256`、`tier`、`trip_class`、`slot`
- `consented_at`、`deleted_at`
- `reason`：`traveler`、`consent_withdrawn`、`retention`、`reactivated`、`journey_ended`

约束：

- `tier='trip_info'` 时，`slot` 必须为空，`trip_class` 必须有值。出行信息的 slot 里带着具体的需要，比如 `diet.halal`，所以删除后只记它属于哪个子类。
- 一般偏好的 `slot` 是类别名，比如 `travel.pace`，可以留。

这张表只在注销账号时随账号删除。在 ADR-0016 落地之前，`reason` 只会是 `traveler`。一般偏好的 `consented_at` 可以为空。

### 5. 存档的五条规矩

规矩照方案第四节，落在数据上：

1. 只有出行信息能进 `archived`。出行结束时，如果同意时选了 `after_trip_keep`，就存档；如果选了 `after_trip_delete`，就由系统删除，`reason=journey_ended`。
2. 读取一侧一律不返回 `archived`，只有出行信息卡的预填接口例外。
3. 重新启用的做法见决定 3。
4. 旅客随时可以删除存档。
5. 保存期限：从这个 scope 最近一趟 `cj_journey` 的创建时间算起，满 `CJ_MEMORY_ARCHIVE_RETENTION_DAYS`（起点 730 天）就删除，`reason=retention`。这对应方案里「24 个月没有新的行程」。

**停点**：存档和保存期限放在开关 `CJ_LIO_MEMORY_ARCHIVE` 后面，默认关；打开之前要有法务意见（#2664）。开关关闭时，出行结束就删除，不存档。

### 6. 半句原话的位置（给 P-3 用）

新表 `cj_memory_item_span`：

- 键：(scope, item_id, ordinal)。
- 其他列：`conversation_id`、`generation`、`sequence`、`message_id`、`input_sha256`、`start`、`end`。
  - 消息坐标和擦除关联里的 `message_refs` 一致。
  - `start`、`end` 按 Unicode 码点计，以消息原文的 `text` 为准。
  - `input_sha256` 取 `cj_message_receipt` 里同一列的值。如果对不上，就退回到整条消息遮盖。
- 不存半句话，也不存它的哈希：私密类的短句很容易从哈希反推出来。

和擦除的先后顺序：

- `freeze` 时，把这张表的坐标并进擦除关联。这需要升级关联编码版本，在 ADR-0016 里定。
- 这张表的行在 `AuthorityItemHook` 这一步删，不在 `DerivedItemHook` 删。`AuthorityItemHook` 要等其他所有清理步骤都确认后才执行（`item_cleanup.py:81-83`），所以 P-3 的遮盖一定能先读到位置。
- 确认卡建出来的条目没有 history origin，它的来源消息只能靠这张表找到。

## 旧条目怎么处理

方案附二要求：旧条目当作「长期、本人、旅客确认过」，下次对话开头请旅客核对一次。落在数据上：

- **一个字节都不改**：`subject`、`extent`、`context_kind`、`context_id`、`original_input`、`status`、`version`、`recorded_at`。
- **回填 `provenance`**，按决定 2 的旧规则推导。
- **`tier` 一律为 `general`**；`command_schema`、`state_changed_at` 留 NULL。
- **待核对**：新列 `reviewed_at`，可空。核对集合是 `status IN ('active','disabled') AND extent='long_term' AND reviewed_at IS NULL`。
  - 旧行和迁移后到开关打开前写入的行，都会落进这个集合。
  - 新写入路径写入时就填上 `reviewed_at`，因为是旅客刚说的。
  - 请核对一次由 R-1c 实现，核对后填 `reviewed_at`。
- **`legacy_current` 行和 `subject` 不是 `self` 的行不改**，因为改成「长期、本人」会扩大使用范围。这一点偏离了验收原文，要总控确认；如果读回为 0，就没有影响。
- **记忆页手填的旧条目可能含私密词，迁移不改它们。**
  - 现在给模型之前，按 `sensitive()` 去掉这类条目的地方有三处：
  - `lio_plan_memory.py:57`，规划讨论，开关 `CJ_LIO_PLAN_MEMORY`；
  - 同一文件里 `CJ_LIO_MEMORY_GUARD` 下的 `guarded()`（第 207-215 行）；
  - `local_lio_exploration_profile.py:99-100`，开关 `CJ_LIO_MEMORY_GUARD`。两个开关的代码默认值都是关，香港的现值要读回确认。
  - 迁移前的读回会数出有多少条，交 R-1b 决定是否改成出行信息、请旅客确认。

## 旧接口在新数据面前

旧读路径对每一行都做严格解析（`postgres.py:52-68`）。OpenAPI 里 `MemoryItem` 和 `MemoryGroup` 的 status 枚举只有四个值。

**过滤只加在旧接口这一层**，不加在共用的 `Transaction.detail`、`list_items` 上。

- 要过滤的是：旧的 HTTP 记忆接口（list、groups、按 id 读详情的路由），以及旧的 `effective` 调用方（给模型的长期记忆）。
- 过滤条件是：`command_schema IS NULL AND status IN ('candidate','active','disabled','withdrawn') AND context_kind IN ('legacy','travel')`。
- 共用的读取器不加过滤。擦除链路（`source_graph.py:22`）、管理动作（`memory_management/.../postgres.py:83,122`）、停用（`stop_use.py:82`）、候选确认（`publication_store.py:140`）、标题（`titles.py:96`）都按 item_id 读它，并且要认识扩展 schema 2 和 schema 3。这样新写入的行也能被删除、被管理。

`cj_api/lio_assistant_context.py:49` 的 `_REPLY_ALLOWED` 按 `status IN ('disabled','withdrawn')` 决定要不要扣下历史回复。新增的三种状态**不算在内**，因为取代、过期、存档都不是旅客要求停用的。被删除的条目照旧会先经过 `withdrawn`，所以照旧会触发扣下。

这里还有两件事，本 ADR 不定：

- 旧回复可能复述存档里的需要（例如「我会找清真餐厅」），这样存档内容等于又进了提示词，和存档规矩第 2 条冲突。交给 P-3 和 R-1d：按给出记录，把复述了存档条目的回复扣下。
- `_REPLY_ALLOWED` 的第三个条件是：账号只要有任何围栏行，就永久不再带入旧回复（`lio_assistant_context.py:15-20,50`）。ADR-0016 的系统删除（出行结束、到期、重新启用）都会写围栏，所以几乎每个有出行信息的账号，出行一结束就会失去「最近回复」这项上下文。这个影响交给 ADR-0016 处理，在 P-3 按条目遮盖上线之前要解决。

**开关先开后关**：新写的行在旧记忆页里看不到，旧的 `effective` 也不会把它们给模型。这时旅客没法在旧界面删除这些行，只有注销账号会清掉。所以，香港一旦打开过 `CJ_LIO_MEMORY_MODEL_V3`，再关掉要先报总控。down 本来就会拒绝在有新数据时回滚。

**镜像回滚**：只要打开过 `CJ_LIO_MEMORY_MODEL_V3`，就不能直接把镜像退回 0071 之前的代码，要先报总控。旧代码没有接口层过滤，碰到 `command_schema` 不为空的行，`list_items` 会整页报错；`groups` 会返回契约枚举以外的状态。

新状态要出现在接口里，需要升级契约。契约属于红线，另开票。

## 迁移 0071 方案

**前置条件**

- 0068–0070 已经合并。
- 香港做一次只读读回，由 C9 执行，只输出计数，不输出内容：
  - `cj_memory_item` 按 `status × extent × context_kind × subject × kind` 计数；scope 数。
  - `withdrawn` 行里有擦除清单和没有擦除清单的各多少。
  - `original_input` 转 `::jsonb` 失败的行数。
  - PG 取出的 `kind` 和 Python `Command.parse` 解析结果不一致的行数。
  - `text` 命中 `sensitive()` 的条目数、`cj_memory_history_job` 里 batch 命中 `sensitive()` 的任务数（在程序里逐行判断，只打印总数）。
  - 香港配置里手填和 M3 的 subjects 集合。
  - `CJ_LIO_PLAN_MEMORY`、`CJ_LIO_MEMORY_GUARD` 的现值；M3 历史段落和决策任务这两个抽取入口是否开着。
- 出现以下任一情况，就停下，先报总控：
  - 转换失败或 kind 不一致的行数不为 0；
  - subject 有决定 2 以外的值；
  - 香港配置的 subjects 有决定 2 以外的值；
  - M3 历史段落或决策任务入口开着。

**up**（一个事务，由香港的迁移角色执行。这个角色必须能越过 FORCE RLS，测试要断言回填的行数）

1. `cj_memory_item` 加列：
   - `command_schema`、`provenance`、`tier`（默认 `general`）、`trip_class`
   - `superseded_by_sha256`、`state_changed_at`、`expires_at`、`reviewed_at`
   - 生成列 `duration`（STORED，会重写整张表；表很小）
2. 加约束：
   - `status` 加上三个新值；`context_kind` 加上 `journey`、`day`；
   - `tier` 和 `trip_class` 联动；出行信息的 `duration` 和 `provenance` 限制，以及 `command_schema=3`；
   - `superseded` 只限一般偏好，且必须有 `superseded_by_sha256`；`archived` 只限出行信息；`day` 必须有 `expires_at`；
   - `subject` 只能是决定 2 的写法。
   - `command_schema` 和其他列要对得上：为 NULL 时，`context_kind` 只能是 `legacy` 或 `travel`；为 2 时，必须是一般偏好，`context_kind` 是 `journey` 或 `day`；为 3 时，必须是出行信息。
3. 回填 `provenance`：`convert_from(original_input,'UTF8')::jsonb->>'kind'` 加上 `status`。回填只在迁移里跑一次，不用生成列。
4. 新建三张表：`cj_memory_item_span`、`cj_memory_consent_event`、`cj_memory_deletion_record`。
   - RLS：跟 `cj_memory_*` 的 `own` 写法和 0060 的写法一致。
   - 清理角色：对 span 能读、能删；对删除记录只能插入。
   - 运行角色：对新列的 UPDATE 权限只开到 `status`、`state_changed_at`、`superseded_by_sha256`、`expires_at`、`reviewed_at`。
5. 同一个 PR 还要做：
   - `storage-registry.json` 登记三张新表；
   - 注销清理覆盖三张新表；
   - `item_cleanup` 删 span 并写删除记录；
   - 旧接口层加过滤（不加在共用读取器上）；
   - `Transaction.insert` 同步冲突检查；
   - 抽取入队前做私密检查；
   - 重新生成 c0 快照。

**down**

- 先检查以下条件，任何一条不满足就 `RAISE`，拒绝回滚：
  - 没有 `command_schema IS NOT NULL` 的行；
  - 没有用到新状态或新 `context_kind` 的行；
  - 三张新表都是空的。
- 检查通过后，删除新表和新列，恢复原约束。
- up 没有改动任何旧列，所以回滚后的内容和迁移前逐字节一致。

**验收**

- **[L1] 前后一致**：
  - 在 PG 测试里，对 `cj_memory_item`、`cj_memory_source`、`cj_memory_operation`、`cj_memory_management_action` 的每一行取 `to_jsonb(row)`，去掉新列后做快照。
  - 分别在迁移前、up 之后、down 之后取快照，三份必须相等；行数也必须相等。
- **[L1] 私密类没有原话**：PG 扫描测试先造一条私密消息，走完确认、写入、编辑、删除，再扫描 4.2 表里列出的全部记忆表。要求：
  - 先把 bytea 解码，并对 JSON 反转义（batch 用的是 `ensure_ascii`）；
  - 原文里任何 4 个字以上的片段都不能出现，`text` 字段也不能出现；
  - sha256(原句) 和 sha256(消息正文) 不能出现在任何持久表里；擦除清单在清理完成后已经删除。
  - 清理账本（`cj_cleanup_step`、`cj_cleanup_operation`）和擦除围栏里，不能出现这条的 need 代码，也不能出现从 need 代码能推出来的 id。
- **[L0]**：这份 ADR 入库。

**开关**

- 迁移本身只加 schema、回填一列，并给旧接口层加过滤（不加在共用读取器上），行为不变。
- 新的读写放在 `CJ_LIO_MEMORY_MODEL_V3` 后面，默认关；存档另走 `CJ_LIO_MEMORY_ARCHIVE`。两个开关都只进 worker.env 的 `LIO_SWITCHES`。
- **出行信息（`tier='trip_info'`）的写入，要等 ADR-0016 的系统删除入口落地之后才能打开。**
  - 原因：存档关闭时，出行一结束就要删除；撤回同意要成批删除。这些都是系统发起的删除。
  - 这条要在代码里强制，不能只写在文档里。0071 的写入路径一律拒绝 `tier='trip_info'`；只有另一个开关 `CJ_LIO_MEMORY_TRIP_INFO` 打开时才放行，而这个开关由 0016 的 PR 登记。

## 不在这份 ADR 里

- **ADR-0016「记忆删除与同意」**（删除属于红线，R 线接着写）：
  - 系统发起删除的命令字节格式；
  - 确定性的 action_id，例如 `sha256(event_id|item_id)`；
  - 由谁签发清理；
  - 成批删除的锁序（message scope 在先，memory scope 在后），以及跳过已经在擦除中的条目；
  - `reason` 怎么带进清理步骤（擦除关联编码要升版）；
  - span 坐标并进擦除关联；
  - 撤回同意后成批删除；
  - 保存期限任务；
  - 已经存在的私密抽取任务的清理；
  - 聊天记录副本、计量输入、备份的清除边界，以及告诉旅客多久清完。
- 记忆接口状态枚举的契约变更：另开票。
- 摘候选、原话核对、两道私密检查、需要目录：R-1b、R-2a。
- 告知条、确认卡、请核对一次：R-1c。
- 送给模型的格式，以及「一段聊天」什么时候算结束：R-1d。
- 跨行程自动生效的安全信息：等法务意见。

## 要 JT、法务或总控定的

- 存档保存期限，以及存档能不能开（#2664）。在那之前 `CJ_LIO_MEMORY_ARCHIVE` 保持关闭。
- `legacy_current` 行和 `subject` 不是 `self` 的行，是否按本 ADR 保持原样，不改成「长期、本人」：请总控确认。
- 迁移属于红线（用户数据、迁移、删除）：按红线审查，由 C9 在香港执行。
