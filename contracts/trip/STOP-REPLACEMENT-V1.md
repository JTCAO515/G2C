# 已保存行程单站替换 v1

#1723 / #2136 · JT 于 2026-12-15 09:19 在总控选择 2B。旅客看过差异并确认后，地图、路书和打车列表共用服务端读回的行程。本文只新增契约和离线样例。路由、存储、客户端、开关和上线均未交付。

适用于已获准读取的非 Journey、由原会话选中的 [structured.4](STRUCTURED-V4.md) 正式行程。入口可以在行程页或聊天建议中。只有具备完整来源、提交、原动作查询和撤销能力的宿主才可提供确认按钮。单凭旧库列表 ID、离线副本或聊天文本无法授权。模板、旧格式、Journey 副本和改换整版沿用各自规则。不开自动保存，不改 ADR-0012 的适用范围，不发送叫车请求，不改订单或预订。

## 接口

[JSON Schema](stop-replacement-schema.1.json) 使用 Draft 2020-12。引用按仓库目录离线解析，OpenAPI 引用取 [现有定义](../api/openapi.json)。新增 POST 只接收无 query 的 application/octet-stream，内容为 Trip `packed` 的规范 UTF-8 JSON。准备最多 1,000,000 字节，决定最多 32,768 字节。拒绝重复键、多余字段、非有限数、非整数版本和非规范字节。GET 只接受表内参数各一次。成功返回 200，私人响应禁止缓存。正式 OpenAPI 注册和双端实现留给后续工作。

| 方法和路径 | 输入 | 输出 |
|---|---|---|
| 新增 POST `/v1/trip-stop-replacements` | Prepare | PreparationResponse，review 必填且非空 |
| 新增 GET `/v1/trip-stop-replacements?request_id=…` | 原准备 ID | PreparationQueryResponse，review 必填，未观察到时为 null |
| 新增 POST `/v1/trip-stop-decisions` | Decision，内层沿用 TripConfirmationRequest | 原 TripActionResponse |
| 复用 GET `/v1/trip-action-receipts?action_id=…` | 原动作 ID | 原 TripActionQueryResponse |
| 复用 GET `/v4/lio/trip?conversation_id=…`、`/v7/trip-structured?trip_id=…` | 原会话和行程 | [当前版本与历史](../message/LIO-TRIP-HISTORY-V4.md)、TRIP-structured-read.3 详情 |

### 传输追踪与业务身份

- 新增路由的每次 HTTP 响应沿用 [BASE](../api/README.md)。服务端为这一次尝试生成新的 UUID，唯一的 `X-Request-ID` 与 JSON 顶层 `request_id` 必须逐字相同。不回显客户端追踪头，不把追踪 ID 用于授权、查重或恢复。
- 两条准备接口的 200 响应按 Schema 中同名 `$defs` 校验，外层恰为 `{"request_id": UUID, "review": Review 或 null}`，整包为 packed 规范字节，至多 2,000,000 字节，并遵守客户端更小的接收上限。只有 GET 可返回 [review 为 null 的对象](stop-replacement-examples.1.json)，含义是尚未观察到。裸 null、裸 Review 和缺字段均无效。Schema 根 oneOf 仍只描述三种业务对象。
- Prepare.request_id、GET 查询参数及 `review.request.request_id` 是同一个稳定的准备业务 ID（例如 `prep-9`）。核对完整原请求。仅保存并摘要内层 pending Review 规范原字节，不能包含外层追踪字段。决定与回执接口保留原响应信封，`receipt: null` 仅允许在回执查询中出现。
- 非 200 沿用 BASE ErrorResponse 和相同的追踪核对，显示安全的双语错误。未知 code/category 作通用失败，未知 outcome/recovery、重定向、重复或不匹配的追踪头、非法响应均显式失败。写入可能已发生时仍为未知，只读核原动作。不得把错误当成空查询结果，不放宽旧接口的路径、方法、响应及授权校验。

新增接口每次经过原 AUTH、[受保护操作](OPERATION.md)和 RLS。服务端从当前身份解析环境和账号 scope，核对原会话归属、选中关系、来源及可见性，事务内、提交前和私人返回前复核。拒绝跨账号、已撤销授权、已撤回行程和历史来源不完整的写入。无法核实则拒绝，不暴露另一账号是否存在该记录。错误沿用 BASE。格式错误 400，缺凭据 401，明确无权 403，权限未知 503。任何可能已经提交的失败都按结果未知处理，即使返回阶段失去权限。

## 1. 准备单站差异

1. App 保存原请求字节并绑定当前环境、账号、会话和页面选择。服务端按 scope + request_id 查重。同字节只读原候选，不延长有效期。异字节 409。还在处理或结果不明时只查原准备 ID，不重复采集。同名、同地址、列表位置均不能代替 item_id。
2. 服务端读取原会话当前 Trip，要求 trip_id、expected_version、原内容规范字节的 SHA-256（original_hash）全部一致。站点版本由该三元组和 item_id 确定。只换一个已知未锁定、可编辑的站点。固定、锁定状态未知、NEEDS 保护、不可改的原始证据、时间冲突或来源不合格均拒绝，不改日、时刻、顺序、类别或其他站点。
3. `matched` 只允许选择服务端可重验的高德观察。amap_id 和 source 仅用于定位。核对同账号、原查询与选择上下文、唯一结果、原始记录、摘要、有效期及调用资格，按 [原来源规则](STRUCTURED-V4.md#actual-originals-defaults-and-provenance) 生成地点。名称、地址、原始 GCJ-02 坐标及角色逐字段匹配，不接受客户端提供的坐标，不按同名补全，不把中心点当入口。找不到、过期、歧义或伪造时拒绝，不能降成手输后继续提交。
4. `unconfirmed` 是旅客明确选择的手输名称。只取 text，按原未核实格式构造，amap_id、地址、坐标、角色、来源及英文名来源均为空。即使同名也不沿用旧值。地图不落点、路书标未核实、打车不列为可用候选。此结果不计入已核实换站验收。
5. 复用 `cj_trip.trip_ops.apply_ops` 的一条 `replace_item` 语义。新站获得新 ID，保留原槽位、类别和完整 schedule。若引擎需清空时间，拒绝本次换站。清除旧备注、提示、推荐理由及失效证据，按原规则保留仍被引用的来源。新站身份和日期检查均以服务端候选为准，不让客户端重新生成。重建相邻两侧存在的路段为 unconfirmed，清空估时、距离、方式和来源。其他路段不变。重置受影响的日期检查，复核完整内容和来源。若缺少可验证的历史绑定则拒绝，禁止伪造 MESSAGE 或把客户端请求重标成 LIO-message.4。
6. 在原 scope 发布不可变 [Proposal](PROPOSAL-READ.md)，basis_version 固定为 `trip-stop-replace.1`。唯一 proposal_id 绑定原请求、原内容、候选、来源、保护条件及差异标记。candidate_hash 沿用 Proposal.digest(scope)，content_sha256 只对候选内容的规范字节计算。准备和查询均不提交 Trip，不变更会话选中版本，不产生接受回执。

## 2. 展示、确认和取消

App 必须拿到与 request 完全一致的 pending Review，原版详情须与原版本和哈希相符。用原版和候选在同一槽位计算差异。显示日期或第几天、时段、原站与新站名称、地址、核实状态和坐标角色，同名异址也须可辨认。显示旧备注或提示移除、相邻路线失效、日期检查变化、有效期及 marks。动过旅客自己的点标 user，加回删除过的地点标 tombstone。按此顺序列出适用项，允许两者同时存在。无法完整显示、选择变化或已过期就禁止确认。

只有旅客看完这份差异并明确选择接受或拒绝，App 才生成独立稳定的 action_id，发送前将原 Prepare、原版内容、展示过的完整 pending Review、原 Decision 的规范字节及环境、账号、会话和选择绑定一起加密持久保存。保存失败或无法确认唯一原件时不发送。review_sha256 是展示时完整 pending Review 的规范字节摘要。从原响应保留内层 Review 的规范字节，避免客户端重编码浮点数。读取、文字指令、模型回答、客户端布尔值和摘要本身均不构成确认。聊天入口不得先走原聊天自动提交再补确认。

- 关闭预览不发决定，候选按原规则到期。明确拒绝走 kind=reject，原候选终态 rejected，回执 committed_version 为 null，不产生新 Trip 版本。已发送后取消等待不等于拒绝或撤销。
- 服务端先在当前授权下核对原动作。新决定必须核对存储的完整 pending Review、原请求、proposal_id、candidate_hash、review_sha256、当前版本和原哈希。重新核验权限、有效期、固定项、来源、NEEDS、Memory、profile、选中关系及差异。发生漂移时拒绝，不能静默重算后代签。
- 按[手动确认](STRUCTURED-V1.md)的原 ConfirmationSigner 为该选择签发绑定 scope、动作、种类、候选、版本和有效期的 tc1，提交前以数据库时钟再核。客户端不自签。只用 Repository._act_in_tx，保留版本 CAS、撤回检查、origin、墓碑和提交时间。接受只追加 N+1，换入项记 user。原决定字节、签发动作、候选终态、回执和接受时的行程、来源依据及会话当前版本指针必须原子一致。遵守 [原锁顺序](STRUCTURED-V4.md#undo-and-publication-obligations)，锁内不调用网络。无持久依据或无法同时更新指针时不得开放写入。

## 3. 冲突、恢复与统一读回

### 原决定归属

六字段回执不含 review_sha256。恢复时必须联合核验，不能只按 action_id 或回执相等判成功。

1. **服务端持有的证据。** 每一 scope 内，准备 ID 与 proposal_id 唯一绑定一份不可变的原请求、原版、pending Review 及其受保护来源。终态读回只允许 Review 顶层 status 改变，禁止按当前资料重建第二份展示。仅本版决定入口可以决定此类提议。确认时先按原 Decision 字节查重，不得只比签发的 tc1。对于已决定的候选，准备查询和原动作查询都要在原账号和会话授权内复核唯一关联、受保护来源、原决定与存档展示摘要、原签发 Action 与回执原件、终态及提交版本的原子一致性。原决定、签发动作及来源记录不下发。无法证明或权限失效时不得返回可用于认领的成功证据，不重新签发。
2. **客户端保留的证据。** 恢复前后复核原绑定、当前授权及本机唯一原件。先检查已持久化的冲突，再核原版哈希、原 Prepare、pending Review 内的完整请求和候选内容哈希。原 Decision 的 review_sha256 必须等于该 pending 原件的摘要，动作 ID、选择、proposal_id、candidate_hash 必须与原件一致。不得从终态、当前内容或过期时间反推丢失的原件。
3. **客户端能查询的证据。** 仅按原准备 ID 和原动作 ID 分别查询。同一绑定下核对六字段回执，接受必须是 accepted 与 N+1，拒绝必须是 rejected 与 null 版本。把本机 pending Review 的顶层 status 单独替换为该预期终态后，其规范字节必须与查询返回的内层 Review 逐字一致。保留本机原件，禁止用终态摘要替代原展示摘要。客户端不比较服务端私有字段，服务端的独占写入和受保护查询保证未实现前不得开放。
4. **只认历史结果。** 上述条件成立才可归属于原决定，仍须下文当前版本核验才可发布或进入撤销。409 已明确时持久保留该请求的冲突，重启后不得用匹配回执覆盖。若 409 在途中丢失，同号异摘要的本地输入无法与唯一展示原件同时吻合，应拒绝归属，不推断收到过 409。缺原件、查询为空、仍 pending、终态不符、权限或绑定变化时均不得记成功、重发或撤销。只能在原授权恢复后继续只读核对，禁止靠重放取得证明。

### 结果处理

| 情况 | 处理 |
|---|---|
| 同账号 action_id 已有结果 | 原输入逐字相同且签发动作与回执一致，只返回历史回执，不重签、不再写。异参、跨入口复用或原动作不一致返回 409。 |
| 409 冲突、版本变动、提议失效 | 停止写入，只查原动作。不得覆盖或自动套用到新版。确认原请求终结后，另一次修改必须重新读、重新准备、展示和确认。 |
| 超时、断网、提交或返回结果未知 | 保留原动作和待核状态，只按原 ID 及原账号恢复查询。null 仅表示未观察到，不能据此判失败、重发、换 ID、接受其他候选或反向撤销。重新授权只恢复查询。 |
| 401、403、退出、换号、选择失效 | 隐藏私人内容，撤下旧地址、路线、司机牌和过期回调。其他会话无权读取或接管待核动作。 |

收到回执要核对 action_id、kind、proposal_id、candidate_hash、trip_id 和 committed_version。消息受理回执、聊天文案、候选、历史回执都不能单独发布新地点。发生 ID 异参冲突时，原回执只归属于原请求，不得归给冲突的请求。**只有原决定归属已证明、原接受回执为 N+1，当前账号和选择仍有效，原会话当前指针与受保护详情同时指向该 trip_id、N+1、structured.4 和候选内容哈希时，才一次性发布该快照。** 地图、路书、打车列表按同一快照和新 item_id 取值。旧标记、路段、司机牌、报价和旧 PDF 绑定同时失效。禁止混用旧地址、按名字迁移选择、自动叫车或改订单。

若已推进到更高版本，历史动作仍可对账，但不得覆盖当前快照。按既有换版规则获取当前授权版本。同版本不同哈希、拒绝、缺失或无法确定当前版本时，不把候选当作已保存内容。明确标出待核或不可用，禁用已失效的目的地操作。

## 4. 撤销与回退

沿用 [LIO-trip-undo.4、原撤销回执及查询](../message/LIO-TRIP-HISTORY-V4.md)。只有原接受决定可归属、当前指针与受保护详情仍一致、旅客明确撤销且该替换仍是当前版本，才可用原会话的完整 undo_target 和新的撤销 action_id。重验当前及紧邻上一版的 ID、版本、内容类型、哈希、历史来源、固定项和当前资格。成功把 N 的原字节作为 N+2 追加，按撤销回执与当前读回重新同步三处。冲突不覆盖更新版，未知按原撤销动作和完整原目标只读对账。历史中有 undo_target 不足以证明路由已启用。

旧版本和 JOURNEY@1 不变。未启用时不暴露新入口，不转调旧手动编辑、旧聊天写入或 Journey 收编。上线后的回退先停新准备与新决定，保留原动作对账、可读的历史和撤销能力。不得清库、降格内容或还原旧指针。宿主需另验来源持久化、跨进程恢复、权限和发布门禁。

## 离线复核

从仓库根运行 `uv run --locked python -B -m contracts.trip.check_stop_replacement_v1`。另运行 `uv run --locked python -B contracts/trip/check_structured_v4.py` 和 `uv run --locked python -B contracts/trip/check_structured_v3.py`。

[合成样例](stop-replacement-examples.1.json) 的 synthetic_observation 仅供测试宿主使用，不上行。基准取 [matched](structured-examples.4.json) 第 3 版，替换 item-2，按 request_id 作引擎 seed。检查器生成完整 Review 并与固定决定、回执、撤销向量对照。正反例只证明离线契约行为，不证明真实授权、数据库写入、UI 确认、三页同步或上线。
