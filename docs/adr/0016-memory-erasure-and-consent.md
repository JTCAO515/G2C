# ADR-0016：记忆删除与同意（系统删除、撤回同意、保存期限、清除边界）

- 状态：**accepted**。总控 12-09 审定（reminders 545），审定结论写在文末「总控审定」一节，正文相关各节已经照改。原文为：**proposed**，等总控审定。由构建 100 R 线起草。12-09 总控同意把删除这部分从 ADR-0015 拆出来单独写，编号留给 R 线（reminders 528）。已按第一轮红线设计审查修改。
- 日期：2026-12-09
- Issue：[#2665](https://github.com/JTCAO515/G2C/issues/2665)（R-1a；父票 #2659）
- 关联：
  - [ADR-0015](0015-memory-data-model.md)：记忆数据模型。本 ADR 修订它的决定 3、4.3、6，迁移 0071 按两份合起来实现。
  - [ADR-0014](0014-journey-and-trip-ops.md)：这趟出行。
  - 《Lio 记忆专项方案（第三版）》第四、九、十二节。
  - P-3 #2643（PR #2726）。
  - 恢复执行单 `coord/notes/r-p0-memory-erasure-503.md`。
  - 法务 #2664。

## 背景

以 `origin/main` 60f7eda93 为准，现在的单条擦除是这样的：

- **只能在旅客带着令牌的请求里跑。**
  - `ErasureService.delete(token, original)`（`erasure_service.py:97,114`）先用令牌绑定账号（`collection._binding`）。
  - 再用会话的历史上下文抓历史头（`with_erasure_headers`）。这个上下文只能由 `Boundary.with_history_context(token,…)` 建出来（`auth_boundary.py:301`）。
  - 然后 `freeze`、建清理操作，按 `ORDER` 推进八个目标。
  - 清理登录凭据和擦除服务只装配在 API 进程里（`deploy/hk/configuration.py:72,193,633-653`）。worker 两样都没有（`deploy/hk/README.md:462`）。
- **卡住的步骤不会重跑。**
  - `store.intent` 遇到已经存在的步骤会返回 False（`cleanup/cj_cleanup/store.py:224-227`）。
  - `Coordinator.advance` 明确不重新派发（`coordinator.py:35-39`）。
  - 停在 `in_progress` 的步骤，再推进也只会对账（reconcile），得到 `unknown`。
  - 所以旅客重发同一个删除请求，只能推进还在 `pending` 的步骤，或者认回丢失的回执。钩子报过错的单会一直卡着，香港那 5 单就是这样（恢复执行单）。
  - 另外，只要 `storage-registry.json` 的字节变了，`store.audit` 就会把进行中的单标成 `blocked`（`store.py:193-197`）。
- **擦除清理完以后：**
  - 条目、来源、操作、擦除清单都删掉（`item_cleanup.py:92-95`），管理动作也删（`item_cleanup.py:70`）。
  - `cj_memory_erasure_fence` 只追加。每单留两行 action（客户端动作一行、覆盖一行），另有被删条目原话所在消息的 message 行。
  - 回答里写明了：`retained=['original_chat','accepted_formal_trip','minimum_hashed_barriers']`，`limits=['already_sent_model_requests','already_displayed_history','external_provider_retention']`。
- **来源没有 history origin 时，会把账号的整段历史都围起来。** `association.prepare` 在来源没有 history origin 的情况下，`message_refs` 就是完整历史头里的全部引用，最多 10000 条（`association.py:29-42`）。
- **`trip-authoritative` 这个清理目标会删掉账号下全部未接受的提议。** `TripDerivedItemHook.erase`（`item_cleanup.py:115-125`）删的是这个 trip scope 下的全部 `cj_trip_scoped_result`，以及所有不是 accepted 的提议，不只是和这条记忆有关的。
- **`_REPLY_ALLOWED` 会永久停掉「旧回复」上下文**（`cj_api/lio_assistant_context.py:48-52`）。账号只要有过停用、暂停、擦除，或者有任何一行围栏，旧回复就永久不再带入。

ADR-0015 留给本 ADR 的系统删除有五种：

- 出行结束；
- 当天结束（旅客选了「只今天」）；
- 撤回同意；
- 保存期限到期；
- 存档重新启用。

## 决定

### 1. 系统删除在账号自己的请求里跑，不新增权限

系统删除不另起进程，也不另发凭据。它借用账号**自己的、带令牌的 API 请求**，走和旅客删除完全相同的绑定、历史头、`freeze`、协调器和钩子。

**入口**：新增接口 `POST /v1/memory/maintenance`，需要令牌，没有请求体。

- App 每次启动、每次从后台回到前台，在后台调用一次。App 不等它返回，也不显示结果（App 端的改动归 R-1c）。
- 服务端校验令牌、算出到期要做的事（第 3 到第 5 节）之后，先返回 `202`，再在同一个进程里接着执行。
  - 每执行一项之前，都重新检查一次令牌和账号是否仍有效。
  - 单次调用的上限：最多 `CJ_MEMORY_MAINTENANCE_BATCH` 项（起点 1 项），并且总耗时不超过 `CJ_MEMORY_MAINTENANCE_SECONDS`（起点 3 秒）。到了上限就停，剩下的留给下一次调用。
- 这个账号有 queued 或 running 的 RUN 时，本次不执行。载荷屏障（`hold_payloads`）拿不到（`ready` 不是 True）时，结束本批。
  - 原因：屏障会锁住这个账号所有会话的 worker 键（`memory_barrier.py:58-66`），而 App 回到前台时，正是旅客要发消息的时候，不能让新 RUN 被挡住。
  - 每次删除光 business/message 这一步就要扫一遍全部 run，香港读回约 0.5 秒。所以起点是每次一项。
- **找出没做完的系统单**：读本账号围栏里 `operation_id` 以 `memory-system-erasure-v1:` 开头的 action 行（运行角色可读），再按每个 operation 用 `store.query` 查进度，没完成的接着推进。删除记录里 `completed_at` 为空的行只用于给旅客展示，不用来找单：metadata 那一步还没做完的单，`completed_at` 已经有值了。

**动作字节**：由服务端生成 `MEMORY-SYSTEM-ERASURE@1`，字段是 `version`、`action_id`、`item_id`、`expected_version`、`derived_range`、`reason`、`trigger_ref`。

- 客户端不能提交这种字节，删除接口只接受 `MEMORY-ERASURE@1`。
- `action_id` = `'sys:' + sha256(b'MEMORY-SYSTEM-ERASURE@1\0' + scope + b'\0' + trigger_ref + b'\0' + item_id)`。同一个触发对同一条目，算出的值总是一样，所以重复执行是幂等的。
- `operation_id` 的前缀是 `memory-system-erasure-v1:`。
- 现有检查对这种字节都成立：`freeze` 只要命令对象有 `action_id`、`item_id`、`expected_version`、`raw`、`operation_id(scope)`；`coordinator.create` 只核对确认摘要是 64 位十六进制、和初建时一致，不管是谁生成的。

**`trigger_ref`**（不含内容）：

| 触发 | `trigger_ref` |
|---|---|
| 出行结束 | `journey:<journey_id>` |
| 撤回同意 | `consent:<seq>`；撤回基础记忆同意时是 `consent:basic:<seq>` |
| 保存期限到期 | `retention:<最近一趟出行的 journey_id>` |
| 重新启用 | `reactivate:<新条目 item_id 的 sha256>` |
| 当天结束 | `day:<context_id>` |

`reason` 在 ADR-0015 决定 4.3 的取值之外，加一个 `day_ended`。

**锁序**：MESSAGE → Trip → MEMORY（`storage-registry.json:490`）。

- 读 `cj_journey` 判断出行有没有结束，用单独的事务，不持锁。
- 之后每个条目各用一个事务 `freeze`。
- 如果 `freeze` 因为这一条已经在擦除中而报 Conflict（`UNIQUE(scope,item_id)`），就当作跳过，不算失败。
- 反过来，旅客要删的那一条如果系统正在删，删除接口返回 409，错误码用新的 `ERASURE_IN_PROGRESS`，不再复用 `ERASURE_CONFLICT`：后者也用来表示「版本已经变了」（`erasure_api.py:44`）。App 把它显示成「正在删除」，不报错。新增错误码属于契约改动，跟实现的 PR 一起做。
- 两台设备同时调用维护入口：两边算出的 `action_id` 一样，memory scope 锁让 `freeze` 一个一个执行，后到的那次会走已有围栏的分支；`intent` 也有 `ON CONFLICT`。所以结果和只调一次相同。

**这样做的代价**：旅客如果一直不再打开 App，到期的删除就一直不执行。

- 这些条目不会被用到。读取一侧只认当前这一趟出行，见 ADR-0015 决定 2。
- 但条目还存着，晚于「这趟结束」的承诺。

所以：

- 旅客看到的说法要写成「这趟结束后不再使用；下次打开 App 时删除」。
- 要让不回来的账号也按时删除，就得给服务端加一个能跨账号运行的主体、一个跨账号枚举到期账号的只读函数，以及驱动进程。这属于权限和凭据变更。**总控审定（reminders 545）：构建 100 不做，到构建 200 再提。** 因此构建 100 只对名单账号开出行信息（第 11 节）。保存期限（第 5 节）恰好是为不回来的账号设的，也要等到那时才实现。

### 2. 只推进 pending、只认回丢失的回执；钩子失败就告警，不重新派发

维护入口推进系统删除时，用的是现有的 `_advance_targets`：

- 还在 `pending` 的目标，派发一次；
- 已经派发的目标，只对账。

清单还在时，动作字节从擦除清单的 `original_input` 读。清单已经在 `AuthorityItemHook` 那一步删掉时，剩下的只有 `business/cleanup-metadata` 一个目标。这时：

- 按 `operation_id` 从 `cj_cleanup_operation.plan_bytes` 取 selection（这个字段在 metadata 那一步才清空）；
- 用覆盖行 `coverage_reference(operation)` 核对 `item_version` 和 `scope_epoch`；
- 推进 metadata 这一步，不需要动作字节。

**卡住的步骤不重新派发。** 某个目标对账以后仍不是 `confirmed`（`unknown`、`failed`、`blocked`），或者一单超过 24 小时还没完成，就写一行 `LIO_MEMORY_ERASURE_STALLED`。这一行只带 operation_id、目标名、状态，交给 ops_alerts 计数告警。之后按恢复执行单的流程处理，要 JT 批准。

「证明钩子没有提交、换一个 invocation 重新派发」是另一个红线决定，不在本 ADR 里。

**部署门禁**：`storage-registry.json` 有改动的发布，发布前要读回「没有进行中的 memory 用途清理单」。有的话先处理掉再发布，否则这些单会被 `store.audit` 标成 `blocked`。这一条由 C9 加进发布检查。

### 3. 出行结束、当天结束：按条目当前的状态分别处理（和 ADR-0015 的状态机一致）

维护入口检查本账号的 `cj_journey`。出行已经结束，而且还有 `context_kind IN ('journey','day')` 的条目指向这一趟时，按下表处理：

| 条目当前状态 | 一般偏好 | 出行信息 |
|---|---|---|
| `active` | 改成 `expired` | 同意记录是 `after_trip_keep`，并且 `CJ_LIO_MEMORY_ARCHIVE` 开着：改成 `archived`。其他情况：系统删除，`reason=journey_ended` |
| `disabled` | 不动，旅客自己决定 | 系统删除，`reason=journey_ended` |
| `candidate` | 系统删除，`reason=journey_ended` | 系统删除，`reason=journey_ended` |
| `superseded`、`expired`、`archived`、`withdrawn` | 不动 | 不动 |

当天结束的条件：`expires_at` 已经过了，并且这一段聊天也已经结束（判定归 R-1d）。

- 一般偏好的 `day` 条目：`active` 改成 `expired`，`candidate` 删除，其余不动。
- 出行信息的 `day` 条目：不论什么状态都删除，`reason=day_ended`。其中 `withdrawn` 的条目已经在擦除中，`freeze` 会报 Conflict，按第 1 节的规则跳过。

### 4. 撤回同意

**撤回出行信息某个子类的同意**

- 按账号生效，跨所有出行。
- 请求在 message scope 锁下写一条 `cj_memory_consent_event`，`decision=withdraw`。
- 要删的条目：这个子类下 `recorded_at` 早于这条撤回事件的全部条目，不论什么状态，包括存档。撤回之后重新同意、再新写的条目不在其中。
- 这些条目由维护入口删除，`reason=consent_withdrawn`。
- 出行信息的写入路径在 message scope 锁下读这个子类最新的一条同意事件。最新一条是 `withdraw` 时拒绝写入。

**撤回 0060 的基础记忆同意**

- 现在撤回只是停止使用，不删除（`local_lio_memory.py:117-133`）。
- 打开 `CJ_LIO_MEMORY_MODEL_V3` 以后，改成删除：撤回时间以前的全部条目，一般偏好和出行信息都删，`trigger_ref=consent:basic:<seq>`。
- 这是行为改变，总控已同意（reminders 545）：放在开关后面，默认关；开之前告知文案要先上线（R-1c）。

### 5. 保存期限（构建 100 不实现）

要等 `CJ_LIO_MEMORY_ARCHIVE` 打开、并且有了跨账号运行的主体（构建 200）之后才实现。

- 条件：一个 scope 最近一趟 `cj_journey` 的 `created_at` 早于 `now() - CJ_MEMORY_ARCHIVE_RETENTION_DAYS`。天数起点 730。
- 动作：把这个 scope 的全部 `archived` 条目做系统删除，`reason=retention`。
- 天数和这个开关本身都要等法务意见（#2664）。

### 6. 系统删除与行程提议（有条件排除）

**默认（条件证明之前）**：系统删除的 plan 是完整的 8 个目标，**包括 `business/trip-authoritative`**。

这个目标会删掉整个 trip scope 下全部未接受的提议和派生结果。trip scope 是按账号算的，所以出行中途删一条当天的出行信息，或者重新启用一条存档，都会把旅客正在确认的提议一起删掉。**旅客看到的说法从默认情况起就要写明这一点**（R-1c），例如「到期删除出行信息时，正在确认的行程建议会一起清掉，需要重新生成」。

**条件证明成立以后**：系统删除的 plan 不含 trip-authoritative，只有 7 个目标。那时可能参考过这条出行信息的未接受提议会留着，它们会随这趟出行结束、或者被新提议取代而不再显示；说法里「提议一起清掉」那句随之去掉。

**总控的条件（reminders 545）**：提议和派生结果里**不能存私密原文**，只能存目录代码，或者已经规范化的字段（例如「清真餐厅」这类类别标签）。

**默认反过来做：条件得到证明之前，系统删除照旧清 trip-authoritative。** 也就是说，系统删除的 plan 仍然是完整的 8 个目标；下面这些「排除这个目标」的改动，要等条件证明成立后才生效。

- **要证明的范围。** 这个目标清的不只是提议，`TripDerivedItemHook` 一共清 11 张表（`item_cleanup.py:119-125`）：
  - 提议表、`cj_trip_scoped_result`；
  - `cj_trip_scoped_action`、`cj_trip_needs_edit`、`cj_trip_manual_intent`、`cj_trip_needs_action`；
  - `cj_trip_needs_plan_context`、`cj_trip_scoped_basis`、`cj_trip_manual_basis`、`cj_trip_needs_basis`、`cj_trip_receipt`。
- **现状已知不满足。** `cj_trip_scoped_result` 存着 `memory_input`、`needs_input`、完整的 `model_input`（里面就有聊天原话），以及模型写的 `explanation`（`0030:11-14`）。提议表的 `content` 是自由内容（`trip/sql/candidate.sql:6`）。
- **怎么证明。** 要排除这个目标，实现 PR 必须：
  - 给出这 11 张表的逐字段清单，写明每个字段的值从哪里来；
  - 证明没有一个字段会存出行信息的原话，也没有一个字段会存模型对它的复述，只有目录代码或者规范化字段。只做私密扫描不够：扫描只能查出原话，查不出「因为你吃清真」这类复述。
  - 是否算证明成立，由这个 PR 的红线审查判定。
- **做不到时的两条路。** 一是保持清整个目标，那么旅客正在确认的提议会一起被删，旅客看到的说法里要如实写出这一点。二是在同一个 PR 里，把对应的列精确涂掉，例如 `model_input`，再重新证明一遍。

实现要改的地方。第一条两种情况都要做；其余几条**只在条件证明成立、要排除这个目标时才做**，可以放在那个证明 PR 里：

- **新的命令类和服务方法**（两种情况都要）：
  - `ErasureCommand.parse` 只认 `MEMORY-ERASURE@1`（`erasure_command.py:21-23`）。系统字节要用新的 `SystemErasureCommand` 解析，走新方法 `ErasureService.system_delete(context, command)`，不经过 `delete()`。
  - 系统动作字节的 `derived_range`：默认是 `owned_trip_derived_scope`，和旅客删除相同，plan 是 8 个目标，关联里写的也名实相符；排除以后改为 `none`。
- **（排除以后）plan 只含 7 个目标**：
  - 建 plan 的推导式（`erasure_service.py:103`）改为按传入的目标表来建，系统删除传 `ORDER` 去掉 trip-authoritative 后的 7 个。
  - `store.create` 对 memory 用途按 plan 的键取目标，本身不用改。
- **（排除以后）两处循环**：
  - `_advance_targets` 里两处 `next(...)`（`erasure_service.py:125,134`）只在 plan 里有这个目标时才执行，没有就跳过，不能让它抛 `StopIteration`。
  - `ErasureServiceV2._clean` 第二阶段的 `ORDER[len(BACKEND_TARGETS):]`（`erasure_driver_v2.py:37`）改为只遍历 plan 里有的目标。
- **（排除以后）关联里的 `derived_range`**：
  - `freeze` 写进关联的 `derived_range`（`erasure_store.py:58`）**保留**为 `owned_trip_derived_scope`。关联编码不升级，`association_codec.py:87-88` 和 `hold_payloads` 的校验都不用改。
  - 对系统删除来说，这个字段只表示「原本旅客删除的范围」，不代表这一次真的清了行程派生数据。这一次清了哪些目标，以 plan 和动作字节里的 `derived_range=none` 为准。
  - 这是有意接受的名实不符。代码里要写注释，测试要钉住：系统删除的关联里虽然写着 `owned_trip_derived_scope`，trip-authoritative 却没有执行。
- **测试**：默认情况下，证明系统删除清了 trip-authoritative（和旅客删除一致）；排除以后，证明系统删除不会碰第 6 节列出的 11 张表。

旅客自己发起的删除不变，仍然清这个目标。

### 7. 精确的来源：确认卡写入的条目带 history origin（修订 ADR-0015 决定 6）

确认卡写出行信息时，在同一个事务里，按条目的 span 写一行 `cj_memory_history_origin`。`origin_refs` 只列 span 所在的那几条消息，每条都用 `source_graph.py:99-106` 要求的五字段消息坐标。

现有表结构要先改（在 0071 里做）：

- `cj_memory_history_origin` 的 `job_id`、`attempt_id` 现在是 NOT NULL（`0037:22-23`），改成可以为空。
- 新加一列 `origin_kind`，取值 `job` 或 `card`，并加 CHECK：`origin_kind='card'` 当且仅当这两列同时为空。
- `source_graph.capture` 收集 `origin_producers` 时跳过 `card` 行（`source_graph.py:93,114`）。`association.prepare` 也就不会去找一个并不存在的任务。
- 这张表的 RLS 写入要求账号有一行 `cj_memory_history_fence`，并且 `NOT erased`（`0037:39-43`）。所以写入前先 `INSERT … ON CONFLICT DO NOTHING` 补上这一行。
  - 如果这一行是 `erased=true`（这个账号的记忆历史被清过），出行信息不能写入，确认卡提示旅客先重新开启记忆。这一条留给 R-1c 实现。

这样，`prepare` 删除这一条时，围栏只覆盖这几条消息，不会把账号的整段历史都围进去。

如果条目没有 span（理论上不会出现），写入路径拒绝写入。

**半句遮盖先不做。** 被围栏的消息由 `References.require_current` 整轮拒绝，P-3 则把它从上下文里整条去掉。所以删除以后，「来源消息整条不再送给模型」，和现在的做法一样，并没有变松。

要做到只遮住半句，就得放宽围栏，这是另一个红线决定，留给 P-3 的后续。原本设想的 `cj_message_mask` 表不建。span 表照 ADR-0015 保留，作用是：

- 给出精确的 origin；
- 留给以后做半句遮盖。

**重新启用**（修订 ADR-0015 决定 3）：

- 删除旧的存档行，照样会把它 origin 里的那几条消息围起来。ADR-0015 写的「不围栏」改为**接受围栏**：那几条消息此后整条不再送给模型。
- 新条目先复制旧行的 span 和 `card` 类 origin，再删旧行。复制时按上面同样的规则。

### 8. 删除记录（修订 ADR-0015 决定 4.3）

擦除关联编码不升级。删除原因不走关联编码，写进删除记录：

- `deleted_at` 拆成两列：
  - `requested_at`：`freeze` 时在同一个事务里插入这一行，带 `reason`、`tier`、`trip_class`、`slot`、`consented_at`。
  - `completed_at`：`AuthorityItemHook` 删条目时，在同一个事务里写入。
- 键是 (scope, item_sha256, operation_id)。
- 清理角色只能对这一列做 UPDATE。由触发器把它设成 `clock_timestamp()`：调用方不能传值，其他列不能改，`completed_at` 只能从 NULL 变成有值。
- 钩子的要求：
  - 0071 以后冻结的单，正好更新 1 行。
  - 0071 以前就冻结的单（包括香港那 5 单）没有这一行，允许更新 0 行，不补写。这样做的结果是：这 5 单不会留下删除记录。
  - 怎么判断一单是 0071 以前的：0071 执行时把当时已有的 `cj_memory_erasure_manifest.operation_id` 抄进一张名单表 `cj_memory_erasure_pre0071`。这张表只存 id，只读，随账号注销一起删。只有名单里的单允许更新 0 行，其他单更新 0 行就报错。

### 9. 「旧回复」这项上下文：出行信息写入以前，P-3 必须已经上线

**依赖**：`CJ_LIO_MEMORY_TRIP_INFO` 只能在以下两条同时成立时打开：

- P-3（#2726）已经合并，并且香港镜像读回能确认；
- 香港 `CJ_LIO_MEMORY_MASK=on`；
- #2717 已合并。现在规划路径的 `execute` 会把同一批 refs 交给历史围栏（`local_lio_national.py:411`），被围栏的消息会让整轮被拒，而「当天结束」这类删除在出行中途天天发生。#2717 要先让规划 intake 去掉被围栏的消息。探索路径也要一起核对。

注意，P-3 的 `mask_enabled()` 只认 `on` 和 `off`。

有了 P-3 的给出记录以后，旧回复是否扣下，按「这条回复给模型带了哪些条目」逐条判断，不再因为账号有过一次删除就全部永久停掉。

**但 P-3 还有一条截断规则**：同一个会话里，只要有一条消息进了围栏，此后的回复一律扣下，不看给出记录（`read_mask`）。方案第七节要求全部聊天都在同一个会话里，而出行信息的来源消息就在这个会话里。所以第一次删出行信息以后，那条消息之后的旧回复会永久不再带入。

**总控不接受这个代价（reminders 545）。** 由 M3P5 评估怎样收窄截断规则，比如只扣下围栏那条消息之后、引用了它的回复，或者其他更窄的办法。收窄方案作为 P-3 后续的红线决定，定下来并上线以后，出行信息才能打开（第 11 节）。

**老规则也要补。** 没有给出记录的回复仍走老规则，例如规划路径的回复、记录写入失败、超过上限。老规则有两处：

- `_REPLY_ALLOWED`；
- P-3 里的 `ever_stopped`。

这两处要把「本账号有 `expired` 或 `archived` 的出行信息」也算作「停过」。否则只有存档、从没有过围栏的账号，存档里的需要会经旧回复回到提示词。这一条跟 0071 的 PR 一起做。

一般偏好的 `expired` 不算停过：过期的一般偏好（比如「今天想慢一点」）不是私密信息，旧回复里提到它没有隐私问题，旅客也没有要求它停止使用。

**依赖检查**：API 和 worker 都在启动时检查。依赖不满足时，不拒绝启动，而是把 `CJ_LIO_MEMORY_TRIP_INFO` 当作关闭，并写一行 `LIO_MEMORY_SWITCH_DEPENDENCY_UNMET`。拒绝启动会让香港的整个 Lio 停掉。

**开关登记**：第 11 节表里的开关和名单变量同时登记到 API 和 worker 的环境里，因为记忆写入、确认卡和维护入口都在 API 一侧。

### 10. 清除边界和对旅客的说法

**删除时会清掉的：**

| 地方 | 删除时 | 多久 |
|---|---|---|
| 记忆条目、来源、操作、擦除清单、span、管理动作 | 清理时删掉 | 在线清理完成就没了。卡住会有告警（第 2 节） |
| 运行记录、计量输入、消息派生载荷（0045 的记忆用途擦除） | 涂掉关联到的那部分载荷 | 同上 |
| 已经发出的模型请求、已经显示过的回答 | 无法撤回（`limits`） | — |
| 香港日备（OSS） | 不改备份，等生命周期到期 | **未核实**：README 写的是「桶 30 天生命周期需按已授权能力核实」。旅客说法要等 C9 读回生命周期规则（L2）后才能写天数 |
| 香港本机的 `package/database.dump`、恢复演练用的库目录（README 写着失败了也保留） | 不改 | 轮换规则待 C9 读回（L2） |

**删除后仍然保留、不含内容的：**

| 地方 | 内容 |
|---|---|
| 擦除围栏 | 哈希 |
| 删除记录 | 子类；一般偏好还有类别名 `slot`，例如 `travel.pace`；时间 |
| 同意事件 | `journey_id`、`trip_class`、`decision`、版本号、时间 |
| P-3 给出记录 | `sha256(item_id)` |
| 清理账本 | 只剩不透明的进度 |
| `cj_run_payload_erasure` | 哈希 |

**删除后仍然保留、含内容的：**

| 地方 | 怎么处理 |
|---|---|
| 聊天原话（`cj_message_receipt`） | 这是旅客自己的聊天记录，不删。来源消息靠围栏，不再送给模型 |
| 已经接受的正式行程 | 旅客接受过的，保留（`retained`） |
| 画像、归纳时留下的原话片段、追踪记录（方案第九节） | 画像和归纳还没有做（R-3）。追踪按 E-1 #2646 写入时打码。做的时候各自写清删除办法 |

**已经存在、命中私密词的抽取任务**（ADR-0015 决定 4.2），清理工具的约束：

- **范围**：
  - `batch` 命中 `sensitive()`、没有发布出条目、状态是终态的任务行。不碰 pending、inflight 和 UNKNOWN 的任务（README:107）。
  - 同一批任务对应的、记忆用途的计量模型输入。
- **写法：分两步、用两种角色。**
  1. **先写围栏。** 运行角色在账号的 memory scope 下，按 `erasure_fence` 的 `job`、`job_id`、`attempt_id` 三种写 job 围栏。运行角色本来就有围栏的 INSERT 权限（`0044:41`）；清理登录只能读围栏（`0044:64-66`），写不了。先写围栏是安全的：删除没做完时，`prepare` 仍然能用哈希对上（`association.py:112`），以后删除相关条目也不会报「original job absent without erasure proof」（`association.py:99-104`）。
  2. **再删。** 清理登录在一个正式的 memory 用途清理单里，删掉任务行，并经 `cj_payload_write` 涂掉对应的计量输入。只有在清理单步骤里，清理登录才能删任务行（`0044:100-125`），也才能动计量载荷（0045）。现有清理单都是围绕单条记忆建的，删任务行用的清理单要怎么写 selection、plan 里放哪些目标，由工具的 PR 来定。
- **流程**：
  1. 工具另开 PR，按红线审；
  2. 先干跑，只输出计数；
  3. 经协助线找 JT 批准（总控审定第 7 项）；
  4. C9 执行，留审计行；
  5. 执行后再读回计数核对。

**旅客看到的说法**（R-1c 照这个写，不承诺具体时长）：

> 已停止使用，存储的副本正在清理；备份里的副本会在保留期满后消失；已经发给模型的请求无法撤回。

保留期的天数等 C9 读回以后再填。出行信息到期时的说法是：

> 这趟结束后不再使用；下次打开 App 时删除。

### 11. 开关和依赖

| 开关 | 默认 | 管什么 | 依赖 |
|---|---|---|---|
| `CJ_LIO_MEMORY_TRIP_INFO` | off | 出行信息的写入，以及出行信息进提示词。**不管删除**：只要库里有出行信息条目，维护入口的到期、撤回和删除照常执行，不看这个开关，也不看名单 | `CJ_LIO_MEMORY_MODEL_V3` 已开；P-3 已上线且 `CJ_LIO_MEMORY_MASK=on`；**P-3 截断规则的收窄已上线**；#2717 已合并并且香港镜像读回确认；本 ADR 的实现已合并；香港旧单已经按执行单处理完 |
| `CJ_LIO_MEMORY_TRIP_INFO_SUBJECTS_JSON` | 空 | 名单：只有名单里的账号能写出行信息、出行信息能进提示词。同样不管删除 | 只在 `CJ_LIO_MEMORY_TRIP_INFO=on` 时起作用。写法照 `lio_memory_gate.gate_subjects`：JSON 数组；不认 `all`；为空或取值不合法时按关闭处理，并写审计行。API 和 worker 两边都要登记。新名单变量要先登记，切换前不能写进香港环境 |
| `CJ_LIO_MEMORY_ARCHIVE` | off | 存档 | `CJ_LIO_MEMORY_TRIP_INFO` 已开；法务 #2664 |
| `CJ_LIO_MEMORY_MODEL_V3` | off | 维护入口里一般偏好的过期；撤回基础记忆同意时删除。撤回事件记录时开关是开着的，这次撤回引起的删除就照常执行，之后开关回滚也不停 | 见 ADR-0015 |

开关的取值写法和 P-3 一致，都用 `on` / `off`；名单变量的写法见上表。登记在 API 和 worker 两边的环境里。依赖不满足时当作关闭，并写审计行。

**构建 100 只对名单账号（测试者）开出行信息**（reminders 545）：

- 跨账号驱动在构建 100 不做，到构建 200 再提。所以出行信息到期以后，要等旅客下次打开 App 才删除。
- 普通用户要等跨账号删除或保存期限做好以后再开。
- 名单之外的账号即使开关是 on，也一律拒绝写出行信息。
- 开关回滚、或者账号被移出名单以后，这个账号已经写进去的出行信息照样会到期删除、撤回删除，删除不受开关和名单影响。

## 迁移

不另开迁移号，在 0071 里一起做：

- 删除记录按第 8 节的列和触发器；
- `cj_memory_history_origin`：`job_id`、`attempt_id` 改为可空，新加 `origin_kind` 列和 CHECK（第 7 节）。运行角色的 INSERT 权限 0037 里已经有了。
- 名单表 `cj_memory_erasure_pre0071`，在迁移时抄写（第 8 节）。
- 维护入口不需要改表。

0071 的 down 检查不变。

## 验收

| 验收框 | 证据 |
|---|---|
| [L1] 系统删除走完 plan 里的全部目标（第 6 节的条件证明之前是 8 个，证明之后是 7 个）；留下删除记录（`requested_at`、`completed_at`）和只覆盖 span 所在消息的围栏；没有内容残留；条件证明以后，系统删除不碰第 6 节列出的 11 张表 | PG 测试：出行结束、当天结束、撤回同意、重新启用四种触发各跑一次，再加 ADR-0015 的 L1 私密扫描 |
| [L1] 同一个触发重复执行，结果一样；pending 的会被推进、丢失的回执会被认回；钩子失败后不重新派发，并写告警行 | PG 测试 |
| [L1] 撤回同意后，这个子类拒绝新写入；按撤回时间选出要删的条目；重新同意后又能写 | PG 测试 |
| [L1] 依赖不满足时，`CJ_LIO_MEMORY_TRIP_INFO` 按关闭处理，并写审计行 | 单测 |
| [L1] 名单外的账号写出行信息被拒绝；开关关掉、或者账号移出名单以后，已写的出行信息仍然会到期删除、撤回删除 | PG 测试 |
| [L1] 老规则把出行信息的 `expired`、`archived` 算作停过 | 单测 |
| [L2 → C9] OSS 日备的生命周期规则、本机 dump 和演练目录的轮换规则读回；旧单已经按执行单处理完 | C9 读回 |

## 不在这份 ADR 里

- 卡住的步骤怎样证明钩子没有提交、换一个 invocation 重新派发：另作红线决定。旅客发起、已经卡住的旧单由恢复执行单处理。
- 跨账号运行的主体和驱动进程：构建 200（总控审定第 1 项）。
- 半句遮盖：要放宽围栏，归 P-3 后续。
- App 怎么调用维护入口，以及告知文案：R-1c。
- 「一段聊天」什么时候算结束：R-1d。
- 跨行程自动生效的安全信息：等法务。

## 起草时列出的待定事项

起草时列出的 8 项，总控已在 12-09 全部审定，结论见下一节。正文各节已经按审定改好。

## 总控审定（2026-12-09，reminders 545）

| # | 事项 | 结论 | 落在哪里 |
|---|---|---|---|
| 1 | 跨账号驱动 | 构建 100 不做，不向 JT 申请凭据，到构建 200 再提。在这个前提下，出行信息**只对名单账号（测试者）打开**，删除方式是「下次打开 App 时删除」。普通用户要等有了跨账号删除或保存期限以后再开 | 第 11 节 |
| 2 | P-3 截断规则的代价 | **不接受**「永久不再带入」。由 M3P5 评估收窄截断规则，例如只扣下围栏那条消息之后、引用了它的回复，或者更窄的办法。收窄方案定下来之前，出行信息不开 | 第 9、11 节 |
| 3 | 系统删除不清行程提议 | **有条件接受**：提议里不能存私密原文，只能存目录代码或已经规范化的字段。做不到这一点，系统删除就要把 trip-authoritative 一并清掉 | 第 6 节 |
| 4 | 存档重新启用时接受围栏 | 同意 | 第 7 节 |
| 5 | 撤回基础记忆同意改成删除 | 同意，放在开关后面，默认关 | 第 4 节 |
| 6 | `ERASURE_IN_PROGRESS` | 同意，实现时占用 contracts 名额 | 第 1 节 |
| 7 | 旧私密任务清理工具 | 执行前经协助线找 JT 批准 | 第 10 节 |
| 8 | 存档 | 等法务意见 | 第 5 节 |
