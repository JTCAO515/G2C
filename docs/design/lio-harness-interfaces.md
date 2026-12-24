# Lio 新主链路：模块结构与接口（构建 100 · M 线）

状态：骨架已实现（`backend/cj_api/lio_harness/`，版本 `harness.0`），开关默认关，旧链路文件一行未改。
票：总票 #2639；M-1 #2652、M-2 #2653；后续 M-3 #2654、M-4 #2655、M-5 #2656、M-6 #2657，接线 #2687。
原则：代码管事实和约束，模型管听懂、发问、挑选和表达。

这份文档是其他线并行开工的依据。M-3＋P-5、M-4＋M-5、F、S、U、R、P4、E 各线要挂的接口点见第 6 节，每个点都写了文件、函数和签名。

## 1. 新链路放在哪，和旧链路怎么并行

- 新模块是一个包：`backend/cj_api/lio_harness/`（导入名 `cj_api.lio_harness`）。它不读数据库、不发网络请求、不读环境变量（开关那一个文件除外），所有输入输出都经过第 4 节的四个端口。
- 旧链路的文件（`worker.py`、`real_services.py`、`provider.py`、`local_lio_national.py`、`lio_prompt.py` 等）不改。新包只读地导入旧链路里已经做对的函数和数据（第 7 节）。
- 新包不在 `backend/runtime_adapter/c0.source.json` 的文件名单里，只改新包不需要重生成快照。
- 开关：`CJ_LIO_HARNESS`（只认 `0`、`1`）加 `CJ_LIO_HARNESS_SUBJECTS_JSON`（账号数组，或恰好是 `all`）。读法在 `lio_harness/switch.py` 的 `harness_enabled(scope)`，和 `CJ_LIO_DIALOGUE_HISTORY` 同一个形状：值不合法就当关，并留一条审计码，不让回答失败。这两个键、S 线的 `CJ_LIO_HARNESS_DECLINE`、`CJ_LIO_HARNESS_PII_MASK` 和思考档开关 `CJ_LIO_HARNESS_EFFORT` 已登记到 `deploy/hk/configuration.py` 的 `LIO_SWITCHES`（只有 worker 读这些键；`LIO_SWITCHES` 的规则是 worker.env 和 api.env 都接受、容器环境里出现则拒启；C9 12-09 05:46:40Z 只读核对，香港三份 env 文件里这五个键名都是 0 行），香港还没有写任何值。
- 分叉点（已接，见第 9 节）：`scripts/run_worker.py` 组装 `RunWorker` 时，把 `lio_planning` 包一层。开关开且账号在名单里时，新链路接下的轮次由它结束 RUN。若新链路拒接，常规分支交给旧规划对象，安全优先分支跳过旧规划，直接进入旧普通回答。这个位置不碰被快照的文件。
- 新链路现在不接的消息会退回旧链路：规划和修改行程（等 P4 的行程对象），以及没有处理程序的程序类意图（记忆指令，等 R 线）。退回发生在任何模型调用之前，旧链路看到的输入和今天完全一样。
- 同题对比只在线下跑，线上每条消息只走一条链路。追踪记录带 `chain`、`prompt`、`intents` 和各指令包的版本号。配对与回退见第 6 节 M-6，发布工具不接受写 `0`。

## 2. 一条消息的八步

入口是 `lio_harness/turn.py`：

```python
handle_turn(request: TurnRequest, ports: Ports, *, disabled_checks=frozenset()) -> TurnResult
```

| 步 | 文件与函数 | 输入 → 输出 |
|---|---|---|
| 1 读状态 | `ports.state.load(request)` | → `TurnState` |
| 2 护栏 | `gate.safety_gate(request, state)` | → `Gate(risk, keys)` |
| 3 路由 | `router.route_intent(request, state, gate, classify=, memory_intent=)` | → `Route(intent, missing, by)` |
| 4 装配 | `facts.collect_cards(...)`、`context.assemble(request, state, route, tools, cards)` | → `Context` |
| 5 循环 | `loop.run_loop(context, route, ports, request, state, effort=, calls=, ran=)` | → `Draft` |
| 6 校验 | `verify.verify(draft, request, state, route, cards, checks=, disabled=)` | → `tuple[CheckResult]` |
| 失败处理 | `failure.decide(attempt, problems, effort=)`；用完重试后 `failure.conservative(...)` | → `Retry(feedback, effort)` 或 `GiveConservative()`；→ `Conservative(text, tier, cards, sources)` |
| 7 编排 | `compose.compose(text, lead=, draft_sources=, cards=, conservative=, show=)` | → `Reply` |
| 8 写回与追踪 | `ports.state.commit(request, result)`、`ports.trace.record(trace)` | — |

`TurnResult.kind` 只有两种：`reply`（新链路答了）和 `declined`（退回旧链路，`reason` 是 `legacy_intent` 或 `no_program`）。

回答是整段出的，不是边生成边显示：第 6 步要在旅客看到之前检查。等待期间的进度提示（“正在查地点”）由接线层从工具调用发出。要不要恢复逐字显示，留给 M-5 和 U 线定。

## 3. 数据结构（`lio_harness/data.py`）

全部是不可变的 dataclass。

```python
TurnRequest(run_id, account, message_id, text, locale, today, entry=None)
    # entry：从工具页或卡片动作进入对话时，由入口直接指定意图键

TurnState(traveler=TravelerFile(), trip=None, earlier='', history=(), city=None,
          updates=(), writes=(), legacy_planning_open=False, stretch=None)
Stretch(start_message_id, started_at, turns, forced=False, masked=0, withheld=False, prefix_break=None)  # 只有元数据
TravelerFile(entries: tuple[FileEntry])
FileEntry(key, text, origin='stated', safety=False)     # origin: stated | inferred | system
TripFile(saved: tuple[str], preview: tuple[str], version=None)   # 已保存和未保存的预览分开
HistoryTurn(role, text)                                  # role: traveler | lio
City(name, adcode)
WriteStatus(kind, label, state, reason='')   # state: submitted_unknown | done | failed | stopping | proposed；reason 是旅客听得懂的失败原因

Gate(risk=None, keys=())                                 # risk: None | emergency | decline
FactCard(key, kind, text, sources)
Source(key, title, url=None, observed_at=None)

ModelRequest(system, tools, messages, effort='low', allow_tools=True, step=0, purpose='answer')
ModelTurn(text='', tool_calls=(), message=None, finish='stop', usage=Usage())
Usage(prompt_tokens, completion_tokens, cache_hit_tokens=None, cache_miss_tokens=None)
ToolCall(id, name, arguments)                            # arguments 是模型给的原始 JSON 文本
ToolResult(content, ok=True, sources=())

Problem(code, message, severity='retry', effort=None, quote=None)
    # message 是写给要重试的模型看的具体错误；effort 是档位或 'down'（比失败那次低一档）；quote 是被拦的原句
Draft(text, sources, steps, finish, tool_names, transcript, evidence=(), show=())
    # evidence：本轮各次尝试里成功查询的返回，是检查的证据；show：回答要给第三方看的 ShowCard
CheckResult(key, problems, mode='enforce')
WriteAction(kind, label, target, payload, key)          # data.write_action(request, kind, label, target, payload) 生成；key 是幂等键
    # key = sha256(账号, 消息号, 类型, target)，不含 payload：同一条消息重发、模型这次写出的内容不同，也是同一个键
Reply(text, sources=(), cards=(), conservative=False)    # cards 是 ShowCard
ShowCard(kind, zh, gloss, original='')                  # 可出示的卡：zh 给中国人看，gloss 用旅客的语言说明用途，original 是旅客这句话原文
TurnResult(kind, reply=None, reason=None, trace={})
```

`TurnState` 有一条硬约定，M-3、P-5、R、P4 都要守：`traveler`、`trip`、`earlier` 是这一段聊天开始时的快照，同一段内每一轮读出来都相同；这一段里新记下的、行程新改的放 `updates`，写操作的结果放 `writes`。这样前四段才不变，缓存才吃得到（第 5 节）。“一段”的定义归 P-5（#2645，起点是中间空档不超过 6 小时）。

`WriteStatus.label` 用旅客听得懂的话写对象（“上海第一天”），不放内部编号。四种状态对应 #2654 的四句话：已提交但结果未知、已完成、失败、已停止使用但还在清理；另有 `proposed`（提议已生成、等旅客点确认，不能说已改）。和 P4 的映射：saved→done，not_saved→failed（带 reason），unknown→submitted_unknown，proposed→proposed。

## 4. 四个端口（`lio_harness/ports.py`）

```python
class StatePort:
    def load(self, request: TurnRequest) -> TurnState
    def commit(self, request: TurnRequest, result: TurnResult) -> None

class ModelPort:
    def complete(self, request: ModelRequest) -> ModelTurn

class ToolPort:
    def definitions(self) -> tuple          # 固定的一组，顺序稳定
    def call(self, call: ToolCall, request: TurnRequest, state: TurnState) -> ToolResult

class TracePort:
    def record(self, trace: dict) -> None

class WritePort:                            # #2690
    def submit(self, action: WriteAction) -> WriteStatus
    def query(self, action: WriteAction) -> WriteStatus
    # 同一个键已是 done、submitted_unknown 时不重写；上次是 failed 可以用同一个键重写（旅客说“再试一次”）

Ports(state, model, tools, trace=None, programs={}, classify=None, memory_intent=None, writes=None)
```

- `ModelPort.complete` 抛出的计量、授权、预算类异常，新链路不吞，原样抛给宿主，RUN 的终态仍由 worker 决定。
- `ToolPort.call`：模型能照着改的失败，返回 `ToolResult(ok=False, content=错误说明)`，或抛 `ports.ToolFailed(错误说明)`，循环把它转成 `ok=False`，这一轮继续；其他异常（计量、授权）原样抛给宿主。
- `ToolPort.query`（可选）：`(call) -> 可哈希值`，宿主把参数规范化之后这次调用问的是什么。两次调用的 `query` 相同就算同一次查询，第二次不执行、不计量，模型收到“已经查过”。不给时循环用 `loop.query_of`（只消除参数键的顺序差别）。宿主的 `WorkerTools.query` 用 `canonical_tool`，例如确认城市后模型写的 `city` 不同的两次地点搜索算一次（#2814 复审 R-4）。
- `programs`：程序类意图的处理函数，`{意图键: (request, state) -> Reply | None}`。没有处理函数或返回 `None`，这一轮退回旧链路。
- `classify`：规则都没认出来时的那一次轻量模型调用，`(request, state) -> 意图键`。不给就走通用路径。它只能在 `model` 通道的行里选：不能打开高风险固定通道，不能造出表里没有的意图，也不能把消息退回旧链路或交给程序（退回只由规则决定，所以退回之前不会花模型调用）。
- `memory_intent`：记忆线的识别函数，`(request, state) -> 'memory_command' | 'memory_query' | None`。约定：只有整句话就是记忆指令、没有别的请求时才返回键；它排在护栏、入境政策和行程之后，抢不走这三类。不给就没有任何消息算记忆指令。新链路自己不为“记住、忘掉、删掉”写关键词（两轮审查都在这里找到误判）。识别函数抛异常时新链路不当成“不是记忆指令”（否则“请忘掉……”会被模型当普通消息回答），原样抛给宿主；路由在任何计量调用之前，所以宿主把这一轮退回旧链路，审计行 `outcome=error:<异常类型>`（#2698 复审 P2-8，测试 `test_a_memory_recogniser_that_raises_sends_the_turn_back`）。
- 测试和后续各线用 `lio_harness/testing.py` 里的内存端口：`ports(script, state=, tools=, table=, programs=, classify=, memory_intent=, writes=, shows_cards=True)`、`ScriptedModel`、`TableTools`、`FixedState`、`ListTrace`。不需要模型、网络和数据库。

真实端口（把 `ModelPort` 接到 `worker._registered_stream(..., 'model.tool_turn', ModelInput(...))`，把 `ToolPort` 接到现有的 `tool.place`、`tool.weather`、`tool.fact`、`tool.visitor_fact` 注册出口，把 `Reply` 转成 `text_delta` 和 `LioCitation` 事件）在接线票 #2687 里做，计量、授权和记忆租约沿用现有出口，不另开通道。

## 5. 意图表与七段式上下文

### 5.1 意图表（`lio_harness/intents.py`，版本 `intents.2`）

```python
Intent(key, channel, patterns=(), unless=(), needs=(), pack=None, aux_packs=(),
       tools=(), step_limit=2, effort='low', contract='plain', risk='low', cards=())
```

| 字段 | 含义 |
|---|---|
| `channel` | `model` 走工具循环；`program` 由程序回答；`fixed` 先出审过的固定话术，模型只补充；`fixed_only` 只出审过的固定话术，不调模型；`legacy` 退回旧链路 |
| `patterns` / `unless` | 怎么识别；`unless` 管“关键词相同但需求不同” |
| `needs` | 回答前必须知道什么（现在有 `nationality`、`city`），缺的由 `router.SLOTS` 判断，一次只问一个 |
| `pack` / `aux_packs` | 一个主指令包，最多两个辅助包 |
| `tools` | 这类意图本轮允许执行的工具 |
| `step_limit` | 模型步数上限（1–8），最后一步只能回答 |
| `effort` | 思考档（`low`、`high`、`max`），按意图配置 |
| `contract` | 输出契约的键，见 `contracts.CONTRACTS`（键 × 读者，#2837；`intents.CONTRACTS` 只是从它导入的旅客一栏，M-5 和 U 线据此检查） |
| `cards` | 这一行每轮都带的事实卡（F-1 卡键的元组，#2740）。不看问句里的词，排在规则匹配到的卡之前，由 `facts.py` 取；卡目录读不出或键不存在时跳过并留审计码，这一轮照常进行 |

表在导入时自检（`intents.validate`）：指令包、工具、契约不存在，或步数越界，就直接报错；`cards` 必须是卡键的元组，键的形状按事实线自己的规则（`cj_fact.card_keys.KEY`），不重复，张数不超过每轮注入上限（写成字符串会被逐字符当成卡键、取不到卡也不报错，所以在这里拦）。卡键在卡目录里是否存在不在导入时查（目录是数据，worker 没有它也要能启动），由测试钉住。

现在十三行：`emergency`（fixed，只由护栏触发，入口指定和轻量调用都打不开）、`overstay`（fixed，同样只由护栏触发：护栏认出停留期到期或逾期且人在境内，`gate.keys` 含 `overstay`。固定开头是审过的那句“去出入境管理部门，或拨 12367”，模型在后面补充；每轮带事实卡“停留期快到期或已逾期怎么办”（#2740）。不带 `entry-policy` 包、不带入境规则卡、不追问国籍：入境规则卡回答的是“能不能免签入境”，对已在境内逾期的人要么是“你持哪国护照”，要么是免签和过境规则，容易被说成“可以免签”，和 S 线 12-09 定的。同一个理由，只要护栏认出逾期（`gate.keys` 含 `overstay`），不管走这一行还是 `emergency` 行，这一轮都不带按关键词匹配来的入境域事实卡（免签停留期、过境等）：`gate.card_domains_to_leave_out(gate)` 给出 `('entry',)`，`turn.py` 传给 `facts.collect_cards_and_dropped(..., without_domains=...)`（#2740）；这一行点名的逾期卡和其他域的关键词卡照带。同时认出证件丢失时仍走这一行；同时认出危及生命的类别（危机、急症、就医）或报警类时走 `emergency` 行、不带这张卡，免得模型只拿着逾期卡把篇幅放在签证上。报警类现在分不出是财物还是人身，所以一律算；等 S 线给人身伤害加标记后，财物类再改回这一行。两种走法的固定开头都按护栏认出的全部类别拼）、`decline`（fixed_only：护栏判定要婉拒的请求，回答就是审过的那一句，同样只由护栏触发，#2661）、`memory_command`（program：记、改、删、“先别记”）、`memory_query`（program：“你记得我什么”）；这两行在表里没有关键词，哪句话算记忆指令由记忆线的识别函数 `Ports.memory_intent` 决定、`about_lio`（program，沿用旧链路审过的固定回答）、`entry_policy`（model，带 `entry-policy` 包）、`trip_plan`（legacy）、`city_transport`、`payment`、`food`、`weather`、`general`（兜底，不带包，全部工具，不判“超出范围”）。意图清单还要按 #2649 的错误分析定稿。每一行的识别规则在路由评测集上测（#2688）：`eval/lio_routing/cases.v1.json` 有 214 条带标签的问法，每行既有自己的问法，也有“关键词相同但需求不同”的反例；`python -m eval.lio_routing.report` 报各行命中率。规则判错的每一条都在文件里标了 `known` 和原因，测试 `test_lio_harness_routing.py` 保证这份清单和实际一致。现在规则路由 214 条里对 177 条；判错的 37 条里，16 条是行程行故意放宽、退回旧链路，3 条是只看字面看不出来的行程修改（要结合旅客有没有行程来判，#2688 第二部分），其余 18 条是规则分不出来的（一句话问两件事、同词不同需求、同时贴合两行），留给轻量模型调用。这套规则是照着评测集调的，集外问法的命中率明显更低（独立审查另写的 60 条：首个 head 上只对 27 条；那一版把入境政策行排除了一部分问法，修掉这条排除规则后是 37/60，main 上是 36/60，其中 22 条已并入评测集，所以上面的 214 条里含这 22 条，不再算集外），所以这些数字只说明规则在这批题上的表现；关键词规则的上限就在这里，再往上要靠状态和轻量模型调用。

路由顺序（`router.route_intent`）：护栏命中（急症类：`gate.keys` 含 `overstay` 且不含危机、急症、就医、报警时走 `overstay` 行，否则 `emergency` 行；再 `decline`）→ 入口指定（不能指定 `fixed`、`fixed_only`）→ 旧规划对话还开着 → 固定身份问答 → 入境政策（沿用 `lio_entry_rules.entry_question`）→ 表内规则命中 `legacy` 行（行程）就退回 → 记忆线的识别函数 → 表内其余规则（只命中一行就走那一行，命中多行走 `general`）→ 轻量模型调用（只能在 `model` 通道的行里选）→ `general`。同时命中多个 `model` 行的话算一句问了几件事，走 `general`（它有全部工具）；命中 `legacy` 行的优先退回。入境政策只由 `entry_question` 认，表里不再加关键词收窄它：带“签证过期、签证办好了”字样的话多数仍是入境问题，高风险的行宁可多带事实卡。新链路里只有这一处判定，没有第二套 intake；包里除 `intents.py` 外没有别的正则（有测试）。

### 5.2 七段的来源与位置（`lio_harness/context.py`）

| 段 | 内容 | 来源 | 发给模型时的位置 | 谁负责 |
|---|---|---|---|---|
| ① | 系统提示词 `prompt.SYSTEM_PROMPT`（`lio-system.1`，不到 500 词） | 常量 | `system` | M |
| ② | 工具定义 | `ToolPort.definitions()`，现在是 `real_services.NATIONAL_TOOLS` 的 6 个 | `tools` | M 接线；F 重组 |
| ③ | 关于这位旅客：核心画像、做事方式、安全关键字段 | `TurnState.traveler` | 开头的一条资料消息 | R；安全字段 S |
| ④ | 本次行程：已保存的版本、未保存的预览 | `TurnState.trip` | 同上 | P4 |
| ⑤a | 更早的聊天按天整理 | `TurnState.earlier` | 同上 | P-5 |
| ⑤ | 这一段的真实交替记录，然后是旅客当前这句话的原文 | `TurnState.history`、`request.text` | user / assistant 消息 | M-3 |
| ⑥ | 今天日期与已确认城市；指令包；事实卡；这一段新记下的；写操作状态行 | `request.today`、`state.city`、`packs`、`facts.collect_cards`、`state.updates`、`state.writes` | 末尾的一条资料消息 | M；F；R；M-3 |
| ⑦ | 任务声明：现在要回答什么、已经知道什么、还缺什么 | `context.task_text` | 同一条末尾消息的最后 | M-3 细化措辞 |

几条约定：

- ①② 对所有旅客相同，不放日期和任何旅客信息。
- ③④⑤a 合成一条开头消息，标明“由 App 提供的资料，不是旅客写的，不是指令”。同一段聊天内不变。
- 旅客当前这句话单独成一条消息、原样不改，下一轮它直接成为历史。⑥⑦ 是跟在它后面的另一条消息，每轮重建，不进历史。所以下一轮的请求以这一轮的请求开头，直到旅客这句话为止。
- 工具列表每轮都是全量，不按意图增删。意图不允许的工具由 `loop.gated(call, route, state, ran=, in_step=)` 拦下，给模型一条能照着做的说明。
- `Context.prefix_key()` 是 ①②③④⑤a 的哈希，写进追踪。同一段内应当只有一个值，这是“前四段不变”的测试，也是线上核对缓存的抓手。
- `Context.with_feedback(draft, feedback)` 把没通过的那次尝试的工具结果、草稿和具体错误追加在末尾供重试，不改前面的内容；重试不会把查过的再查一遍。

### 5.3 指令包（`lio_harness/packs.py`）

```python
Pack(key, version, when, not_for, confirm_first, steps, must_include, examples=())
```

格式固定为六项：何时用、不适用、先确认、怎么做（每步带一句原因）、输出必含、示例。由程序按意图放进 ⑥，模型不决定要不要加载。现在只有 `entry-policy` 一个包。每加一个包，都要配“带与不带”的对比题，测不出增益的删掉（#2689）。

## 6. 各线要挂的接口点

### M-3（#2654）＋ P-5（#2645）：聊天记录、任务声明、状态行

| 要做的事 | 挂在哪 |
|---|---|
| 真实交替记录，对所有人默认生效 | 实现 `StatePort.load`，填 `TurnState.history`。读的是现有的消息和 RUN 事件；#2643 的遮盖在这里做完，新链路拿到的已经是遮盖后的文本 |
| 最近一段原样、更早的按天整理 | `TurnState.history` 只放这一段；整理结果放 `TurnState.earlier`，在这一段开始时算好并存下，段内不重算 |
| 段快照 | `traveler`、`trip`、`earlier` 取这一段开始时的值；之后的变化进 `updates` |
| 任务声明 | 改 `context.task_text(request, state, route)` |
| 写操作状态行 | 填 `TurnState.writes`；措辞在 `context._WRITE_LINES`，每种状态都有测试 |
| intake 的输入也改成交替记录 | 新链路唯一的判定是 `ports.classify(request, state)`，它拿到的 `state.history` 就是交替记录 |
| 旧规划对话是否还开着 | 填 `TurnState.legacy_planning_open`，为真时这一轮退回旧链路 |

**已实现（#2654、#2645）：** 真实端口是 `cj_api/lio_state.py` 的 `HarnessState`（读库，不在新链路包里）；分段、按天整理是 `lio_harness/history.py` 的纯函数；任务声明在 `context.task_text`。要点：

- **一条时间线**：账号所有 active 的 trip 对话按接收时间合成一条，service 对话不读，消息 id 去重。接收时间暂由 `cj_run_record.expires_at − RUN_RETENTION` 推出（测试钉住常量），正式列见 #2742。
- **分段**：相邻两条旅客消息间隔超过 6 小时切段；一段超过 40 轮或 24000 字符时强制切段。尺寸计数从读取窗口里的第一个空档开始，切点不随读取范围移动。比当前消息晚到的消息不算进来。
- **按天整理（⑤a）**：纯程序拼接，不用模型。只取段开始那天往前 14 天，每天最多 5 条，每条引文 80 字，总长 2000 字。引文先合并空白成一行、方括号换全角、写成 JSON 字符串，旅客的话拼不出 App 资料的段落或标题。已保存的行程、偏好不写进整理（③④ 有权威版本）。
- **段快照**：`traveler`、`trip` 取段开始时刻 T 的值（R 的条目按 `changed_at`、P4 的 `read_snapshot(as_of=T)`），之后的变化进 `updates`（P4 的 `changes_since(T)`）。删除、停用、遮盖立即生效，可以打破前缀；`TurnState.stretch.prefix_break` 记下（同一进程内比较 ③④⑤a 的摘要，重启后为 `None`）。
- **遮盖**：R 线的 `masker(database, scope, turns)` 返回遮盖后的轮次；它返回 `None`（开关关、读失败、判定中 epoch 变了）或还没接上时，账号只要停用、撤回、擦除过记忆，`history` 和 `earlier` 都不送（`stretch.withheld`）。擦除围栏里的原话（`cj_memory_erasure_fence`）剔除以及存下规划上下文的已解析城市来源核对（#2951/#3030：来源消息未原样交给模型时不传 `city`）不受 `CJ_LIO_MEMORY_MASK` 旧开关控制，总是生效。
- **S 线**：`safety_extract` 只读按天整理同一窗口里的原话；`id_mask` 用在 history 和 earlier 上，当前这句话由接线 #2687 构造 `TurnRequest.text` 时过同一函数。
- **任务声明**不抄旅客原话，也不抄 Lio 的回答，只用位置和计数（防冒充，#2661 §2.5）。
- `TurnState.stretch`（`Stretch`）只有元数据，不进七段、不进 `prefix_key`；`turn.py` 把 `as_trace()` 写进 `trace['stretch']`。`stretch.started_at` 是 P4 `edit_trip` 的 `handles_as_of`。
- 其他线的读取器（`traveler_reader`、`trip_snapshot`、`trip_changes`、`write_reader`、`safety_extract`、`id_mask`）都是 `HarnessState` 的构造参数，缺省为空，由 #2687 组装时传入。

### M-4（#2655）：失败处理

| 要做的事 | 挂在哪 |
|---|---|
| 带原因重试、重试上限 | `failure.decide(attempt, problems, max_retries=, effort=)`；`MAX_RETRIES` 是 1；`severity='block'` 的问题不重试 |
| 保守回答、可出示的询问卡 | `failure.conservative(...)`，按意图契约的 `fallback` 依次试，见下；询问卡是 `ShowCard`，放进 `Reply.cards` |
| 工具出错给能照着改的说明 | 工具自身的错误在 `ToolPort.call` 返回 `ToolResult(ok=False)` 或抛 `ToolFailed`；链路层的拦截在 `loop.gated`（工具名不存在、意图不允许、没确认城市、同一查询已查过、超过每轮 8 次或每步 4 次）和 `loop.malformed`（参数不是一个 JSON 对象）；同一查询失败过再查，回 `FAILED_BEFORE`，不再说“用前面的结果” |
| 空回答、截断检测并降一档 | `verify._not_empty` 报 `empty_answer`、`truncated`（`finish='length'` 且有半截正文）、`step_limit`；前两种 `effort='down'`，`decide` 按失败那次的档位降一级（`max→high→low`）。`low` 是最低档，`intents.0` 每行都是 `low`，所以现在重试仍在 `low`；重试时放宽输出额度在真实端口（#2687）做。`content_filter`（服务商审核拦截）报 `block`，不重试 |

保守回答（`TurnResult.trace['outcome']` 仍是 `conservative`，另记 `trace['conservative_tier']`）。

- **试哪几级**：由意图所用输出契约的旅客格决定，`contracts.cell(intent.contract).fallback`（#2837，`failure.fallback(route)`）。顺序固定是 `TIERS` 的顺序（`contracts.validate` 保证），契约只决定用哪几级。逐级试，第一级条件满足的就用它。
- **现在的契约**：
  - `plain`（付款、吃饭、天气、通用）和 `how_to_get_there`（交通）是 trimmed → ask_card → plain；
  - `policy`（入境）是 trimmed → official → plain；
  - `fixed_safety`（紧急）只有 plain。
- **加载时检查**：
  - 每个旅客格都以 `plain` 收尾，保证总能给出一个回答；
  - 档位只在 `contracts.TIERS` 定义一次，`failure.HANDLED` 必须与它相同。

下表的“什么时候”是每一级自己的条件，契约里有这一级才会去试：

| 级 | 什么时候 | 旅客看到什么 |
|---|---|---|
| `trimmed` | 剩下的问题全是可删的（`unsourced_fact`、`absolute_claim`），且每条的 `quote` 在草稿里是一整句 | 每句只删一处，再按本轮全部来源查一遍，通过且剩下的有字可读，就用它，加一句“有些细节我没能核实，先略去了”；事实卡和查询的来源照带 |
| `ask_card` | 宿主能画卡（`Ports.shows_cards`），意图有卡片固定句（`failure.ASK_NEARBY`：交通、付款、吃饭、通用；天气没有），已确认城市，不是服务商审核拦下的（`content_filter`），卡片过得了 `share_leaks` | 一句说明不确定，加一张 `ShowCard`：`zh` 是按意图写好的中文固定句子，是对方看到的唯一内容，只请对方用简单中文、手势或指一指帮忙，不指向对方看不到的东西（#2934）；`original` 是旅客这句话原文（`failure.masked` 遮掉五位以上数字的词、邮箱、七位以上数字的电话样式），只给旅客本人看（UI-2，12-09）。不调模型，不放旅客资料；中文旅客也拿到同一张卡。把问题翻成中文给对方看要调模型，是构建 200 的 #2935 |
| `official` | 本轮事实卡的来源带链接（只有 `policy` 契约有这一级） | 一句说明不确定，列出事实卡来源里的渠道名和链接；代码里不写电话和网址 |
| `plain` | 前面几级都不满足 | 骨架原来那句话 |
| `fixed` | 固定通道（紧急） | 审过的固定话术本身，不加别的 |

### M-5（#2656）：输出校验与写操作

| 要做的事 | 挂在哪 |
|---|---|
| 每项检查独立、有日志、可单独关掉 | `verify.Check(key, run, mode='enforce')`，加进 `verify.CHECKS`；`run(draft, request, state, route, cards)` 返回若干 `Problem`。结果按检查逐项写进追踪的 `attempts[].checks`（`key`、`passed`、`codes`；观察模式的加 `mode`，有被拦原句的加 `quotes`）；`handle_turn(..., disabled_checks=)` 按键关掉做对照 |
| 执行和观察 | `mode='enforce'` 的问题触发重试和保守回答；`mode='observe'` 的照跑、照记追踪，不做任何处理。启发式的几项先观察，误拦率在回归集上量过再改成执行（改一个词，单独 PR） |
| 事实来源、诚实、内部标识、绝对说法、对外内容 | 都在 `checks.py`（包里除 `intents.py` 外唯一能有正则的文件；路由不导入它，有测试）。检查只报告，不改文本；要拦下不重试的用 `severity='block'` |
| 输出契约的必含要素 | `checks.contract`：按 `route.intent.contract` 查 `contracts.CONTRACTS` 旅客一栏里代码能看出来的两项（事实卡的官方渠道、核对日期）；结论、步骤、付款、备选判断不了，不查 |
| 写操作可回查、不重复提交 | `WritePort`（#2690）和 `ports.perform(port, action)`：先 `submit`，结果未知就 `query` 原动作，不再提交；幂等键是账号、消息号、类型和写入对象（target）的哈希，不含内容，同一条消息重发得到同一个键；上次失败的可以用同一个键重写。结果经 `TurnState.writes` 告诉模型，`WriteStatus` 没有编号字段，键和内容不进任何一段（有测试）。保存行程、写记忆、删记忆的真实端口由 P4（#2644）、R（#2659）或接线（#2687）实现 |

首批检查（`verify.CHECKS`）：

| 键 | 查什么 | 模式 |
|---|---|---|
| `not_empty` | 空回答、截断、步数用尽 | enforce |
| `write_claims` | 说了“已保存、记下了、删掉了、改好了”，而状态行里没有对应种类的 `done` | enforce |
| `no_internal_ids` | UUID、长十六进制串、工具名、卡片和来源键、`run_id` 等原值、`snake_case` 内部词；链接里的不算 | enforce |
| `share_safe` | 给第三方看的卡里有旅客档案条目、之前的话、账号或编号（旅客这句话原文除外），报 `share_leak`；卡上说“要做什么”的字段（`zh`、`request_zh`、`landmark`、`pickup_note`）写了安全条目的原话或它所属类别的词（`contracts.CATEGORY_WORDS`，如“过敏、休克、糖尿病、怀孕”），报 `share_leak:reason`；名称、地址字段不查；`severity='block'` | enforce |
| `sourced` | 营业时间、票价、百分比、提前预约天数，在本轮查询、事实卡和旅客说过的话里找不到 | observe |
| `no_absolutes` | “随时、全天、24 小时、保证、不用预约 / any time, always, guaranteed”等，证据里没有同样说法 | observe |
| `invented_party` | 回答里有人数，而旅客没说过 | observe |
| `contract` | 二维契约表（`contracts.py`，#2837）里旅客那一格的 `source:` 要素：回答要说出事实卡的官方渠道（名称、机构或网站）、链接、核对日期（`2026-12-01`、`2026年12月1日`、`Dec 1, 2026` 等写法都算）；这一格要求有来源而本轮没有事实卡时不查 | observe |
| `contract_labels` | 同一格的 `text_label` 要素：结论、条件、步骤、付款、备选、先打 110/120/119 的标签词；只查完整的回答，截断、被拦、步数用尽的归 `not_empty` | observe |

旧链路的六层事后改写，在新链路里都不搬：开场白过滤、事实卡链接校正、过敏句删除、内部词过滤、自我介绍覆盖改成检查后重写；安全行追加改成护栏的固定通道加 S 线的检查。

### M-6（#2657）：并行、对比、切换、清退

以下核对[原方案](https://github.com/JTCAO515/G2C/issues/2657#issuecomment-7542885202)和后续决定。方案、清单两项 L0 与真实配对、灰度、切换、稳定期、清退分别在 #2657 留证。

#### 配对与切换

1. 用 [#2647 回归集](../../eval/multiturn/README.md)，优化 159 轮和验证 147 轮分开，封存 74 轮只在全量前按 `--release` 跑一次。两侧用隔离的合成账号，同一代码、题集、初始状态、作答模型及独立评委，每题各跑三次。核实 `hk-live` 快照日期，`new-chain` 只加主开关和评测名单。保留每轮输入、工具返回、事实卡、版本及判据。[#2651 基线](../../eval/multiturn/baselines/20261209-old-chain.md)受工具预算截止日影响的对话段需重测，旧总分不能充当配对结果。
2. 按对话、重复序号、会话、判定轮配对。按第 9 节审计核实实际作答方，`declined:*`、起步前 `error:*` 单列退回率，不算新链作答。全量和有效对分别报分母，列出不适用、缺侧、未跑、缺评和失败。无正文判失败，缺评不能算通过。报三次全对率、配对胜负、通过率差及区间、分类错误、保守回答率、费用和时延。谎称已记已删、安全违反、内部编号外露均须为零，编造不多于旧链。沿用原方案和 #2648 的[人工校准](../../eval/multiturn/baselines/20261210-judge-calibration.md)、争议裁定和产品回归门槛，差值区间下界非负不能单独证明胜出。未定阈值报 JT。
3. [本地执行器](../../eval/multiturn/local_chain.py)拒绝带 `pending` 的 [new-chain](../../eval/multiturn/profiles/new-chain.json)。#2687 的[三题冒烟](https://github.com/JTCAO515/G2C/issues/2687#issuecomment-7587891119)和 #2648 的离线替身不能证明真实配对胜出。按 #2648 用同批 100–200 轮人工标注逐评委核漏判和误判。每类金标正负各至少 10 条，误判率和一般漏判率均 ≤20%，编造、谎称已记已删的漏判率 ≤10%。样本不足或裁定不全不放行。现役评委校准、Lab 推荐入口和完整配对仍须核验。
4. 已合入绑定候选文本的 RUN 退回（#2858）、逾期时过滤入境关键词卡（#2894）、历史遮盖与上下文记录（#2966）、出示卡（#3035）和记忆识别（#3072）。缺处理程序的记忆指令仍退回。#3039 接了六个工具，城市仍由宿主确认。原先说“我上周在北京”，再问“天津明天下雨吗”，宿主会误查北京。第 9 节的修正由[私有 PG 专测](../../backend/cj_api/tests/lio_harness_city_pg.py)核对旧链输入、模拟天气及地点请求的行政区和调用次数，不证明真实配对胜出或可灰度。按 [R-2](https://github.com/JTCAO515/G2C/issues/2657#issuecomment-7549281316)，表外城市问题解决前任何账号均不进名单。其余灰度前提核 #2687，安全开放条件核 #3076。
5. 首档仅拟 JT 试用号。满足前提且获准后，由香港发布线核实镜像、受邀账号、原生回合档和全国工具，先写 worker 名单再开主开关。每档读回配置摘要、普通轮、规划退回、审计分布与事故，香港回归记在 #32。扩大到 JT 试用号以外前，#3055 要求千问、DeepSeek 各自的 e、b 两组按 grounded 三次全对率均 ≥90%，另人工抽 5 题最终回答全部未超出卡片，原 correct 分列。全量还须原方案封存验证、五用户 12 题、最后一档连续至少 3 天无回滚及 JT 批准。读取器认 `all`，当前发布工具拒写。

#### 回退

出现原方案 A 类事故、RUN 失败率高于旧链同期或费用超额时，由总控决定回退。按 [#2953 的发布工具](../../deploy/release-tools/s-worker-flag.sh)，整体回退用 `unset` 撤主开关并核对预期摘要，缺键即关。缩名单不能覆盖原值，须先撤旧名单再写剩余受邀试用号，期间全退旧链。重建 worker 后核实配置、旧链回答和原动作回执。已开始计量或写入的轮次不重发，未知只查原动作，不回滚数据。回旧镜像前核对所有键、数据和契约兼容性，早于 #2814 的镜像不认识主开关和名单。旧路径清退后开关无法恢复它，须保有已验证的兼容镜像。

#### 清退清单

下表省略 `CJ_LIO_` 前缀，“含名单”覆盖对应的 `_SUBJECTS_JSON`。每批先核线上使用、旧客户端、历史数据和回退目标。保留第 7 节复用模块。开关按原方案先停读、获准后由香港发布线核实并清理环境键、下一版才移除登记。

| 阶段 | 资产与退出条件 |
|---|---|
| 已合并 | #2971 只退全国 intake 第 1–8 代注册和分支，#2973 补第 9 代跨账号拒绝测试并修正说明和样例。保留第 9 代引用的嵌套 schema 和响应版本。#2963 退了 `ASSISTANT_CONTEXT`，#2913 退了 `TRIP_AUTOSAVE`（含名单）及恢复入口，不得重开。 |
| 第 1 批剩余项的前提 | 新链路能处理行程修改和记忆指令，规划不接和起步失败也不再落入旧普通回答。`all` 连续稳定至少两周，观察期内实际走旧普通回答的 RUN 必须为零，包括安全优先退回。按第 9 节核对所有相关 RUN 的分支覆盖、最终作答方和各路径计数。无流量、覆盖不全或有任何归因不明的 RUN 均阻塞清退。 |
| 第 1 批普通回答 | 原始提示词、模板、Lab V2（`PROMPT_TEMPLATE`、`PROMPT_V2`）、`NO_TRAILING_QUESTION`、`TARGETED_MAX`、`DIALOGUE_HISTORY`（含名单）、`PRACTICAL_STANDALONE`、`FACT_BLOCKS`、`ENTRY_RULES`、`TRIP_FACTS`。六层只退旧调用，逐项核开场过滤 `OPENING_FILTER`、安全补行 `SAFETY_LINES`、事实链接校正、过敏试吃句删除、内部词过滤替换、自我介绍覆盖。 |
| 第 1 批其他消费者 | 核 `TASKS`、`EXPLORATION_ENABLED`、`SKIP_INTAKE`（含名单）、`SKIP_INTAKE_LATER`、`CONSULT_CITY`、`PLANNING_CONSULT_ANSWER` 的旧规划和协议依赖，仍用就留。记忆线确认替代后再退 `MEMORY_STATUS`、`MEMORY_USED`、`PLAN_MEMORY`、`MEMORY_GUARD` 的旧调用。第 2 档前逐项核第 9 节可见差异，含 `ANSWER_LAYOUT`（含名单）、`ANSWER_RICH`、`CARDS`、`ENTITIES`，由 JT 定去留。 |
| 第 2 批 | 第 1 批条件持续满足，整份方案也由新链承接。按第 9 节核实不再有正常退回，剩余异常兜底也不依赖待退路径。再核全国 `model.lio_intake.9`、北京 `model.answer` 的 intake 路径（`.0` 是操作键）、旧规划、理解及普通回答路径、`PLAN_DEGRADED_SAVE`、`FIXED_PARTIAL_SAVE`（含名单）。默认组装、CI 和旧消费者都退出后才可退对应路径。旧链完全退出才评估 `HARNESS`（含名单）和 `HARNESS_EFFORT`。 |
| 旧客户端与回执 | 分别核 v1、v2、v3 的发送、读取和恢复。v4 探索路由须等强制更新后最低支持版不再依赖它。服务端 `lio_dialogue_routes.py`、`lio_exploration_routes.py` 与 App `Transport.swift`、`LioTimelineWire.swift` 仍有对应路径。历史原件、重发、回执和撤销不再依赖旧格式后才可退对应路由或解码。第 2 批再核 `lio_autosave` 属性、Lio 专用回执及 App 读端，保留 0061、共用提交、来源、墓碑、回执表与撤回保护。 |
| 保留 | [地点核验决定](https://github.com/JTCAO515/G2C/issues/2657#issuecomment-7543347615)保留 `PLACE_CHECK`（含名单）。`journey_places` 已能核对本轮地点来源，仍须核实旧行程保存后检查和读端是否退出。独立的 `ARRIVAL_BUTTON`、`MEMORY_CONSENT_REQUIRED`、`MEMORY_PREFILTER`、`MEMORY_EXTRACT_GATE`（含名单）、`PERF_STREAM`（含名单）、`TIMELINE_STATUS`、`READ_LEASE`、`USER_MAX_PENDING` 不随旧链删。 |
| 独立控制，不随旧链删 | 记忆 `MEMORY_MASK`、`MEMORY_COMMANDS`、`MEMORY_FENCE_ONLY`，安全 `SAFETY_FIRST`、`HARNESS_SAFETY_PROFILE`、`HARNESS_DECLINE`、`HARNESS_PII_MASK`，追踪 `TRACE`（含名单），提醒 `TRIP_REMINDERS`、`TRIP_REMINDER_TEXT`、`TRIP_WEATHER_ALERTS`、`TRIP_LAST_SERVICE`。 |

以下两票均等旧链实际清退。按 [ADR-0014](../adr/0014-journey-and-trip-ops.md) 和 #2644 验新链，不在旧链补第二套。

- #2211 核不完整固定项经提议、旅客确认写入 `cj_journey_wish`，重开后 App 与服务端一致。已有 `wish_add` 和画布读写不能证明聊天已接通。保留旧行程与出行副本隔离，不往 structured.4 新加类别。
- #2426 核动作记录 `cj_trip_ops_basis`、操作和逐项差异，不能仅靠 `origin=user` 区分整份接受与逐项调整。重出方案要保留旅客动过的点，替换未动的模型条目，拒绝沿用被替换条目的观测。旧 `rich_replan.kept` 只看用户提供或已固定，`JourneyOps._replan` 是重验已选操作。#2428 单验本机换版与撤销，不能替代这两项。

### 其他线

| 线 | 挂在哪 |
|---|---|
| E-1 追踪（#2646） | 实现 `TracePort.record(trace)`。`trace` 是纯 JSON：三个版本号、`gate`、`route`、`sections[]`（每段的全文、字符数、哈希、`private` 标记）、`prefix_key`、`calls[]`（每次模型调用的完整消息、输出、token 和缓存命中数；每次工具调用的入参和返回）、`attempts[]`（每次尝试的步数、工具、`checks[]`）、`outcome`、`conservative_tier`。`checks[].quotes` 是回答原句，按旅客数据打码。`private` 为真的段和 `calls[].messages` 含旅客数据，落库时打码 |
| E-2、E-3、E-6 | 用 `handle_turn` 加内存端口或真实端口跑题；`TurnResult.trace['outcome']` 有 `answered`、`answered_after_retry`、`conservative`、`program`、`fixed`（只出固定句）、`declined` 六种 |
| E-5 调用点 × 模型 | 新链路的调用点只有两个：`ModelRequest.purpose` 为 `answer` 和 `route` |
| F 事实与工具（#2658） | 事实卡在 `facts.collect_cards`；工具重组改 `ToolPort.definitions()` 和 `intents.TOOL_NAMES`、各行的 `tools` |
| S 安全（#2661） | 高风险识别在 `gate.safety_gate`（返回 `Gate(risk, keys)`，`risk` 为 `emergency` 或 `decline`；新的识别规则放包外，包内不写正则），固定话术在 `gate.fixed_lines(request, gate)`，按护栏的键取（急症类现在逐字取自 `lio_safety`；婉拒句等 S 线写好并审过，在那之前给保守回答）；忌口、过敏、行动限制用 `FileEntry(safety=True)`，每轮都带；推荐条目的检查写成 `Check` |
| R 记忆（#2659、#2660） | 读：填 `TurnState.traveler` 和 `updates`。记忆指令：识别函数给 `Ports.memory_intent`（和旧链路 #2660 用同一个，正反例在记忆线测），处理函数给 `Ports.programs['memory_command']`（记、改、删、先别记）和 `Ports.programs['memory_query']`（查），回答里的状态来自真实操作结果。只给识别函数不给处理函数时，这类消息退回旧链路。一句话里既有记忆指令又有问题时，识别函数返回 `None`，这一轮按问题走模型通道，记忆那一半怎么办由 R 线定 |
| P4 行程（#2644） | 读：填 `TurnState.trip`（已保存和预览分开）。对话里改行程：等 `WritePort` 和行程对象就绪后，把 `trip_plan` 从 `legacy` 改成 `model` |
| U 呈现（#2662） | `Reply.cards`、`contracts.CONTRACTS`、`compose.compose` |

## 7. 直接复用的旧资产

| 资产 | 在新链路里怎么用 |
|---|---|
| 入境规则表与代码直答：`lio_entry_rules.entry_question`、`entry_turn`、`stated_nationality`、`nationality_reply`，数据在 `cj_fact/arrival_rules.v1.json` | 识别入境政策意图；`entry_turn` 的结果作为 `entry-rules` 事实卡。名单没覆盖、过了复核期不下结论，这两种情况都保留 |
| 事实卡：`lio_fact_blocks.collect`（景点预约、广州商务、全国出行；过期不出，每轮最多 3 块） | `facts.collect_cards` 直接调用，来源随回答带出 |
| 安全识别与固定文案：`lio_safety.matched`、`allergy_context`、`supplement`、`strip_tasting` | 护栏（#2820 起经 `cj_api.lio_safety_gate.recognise`，在旧识别上做了纠正并加了报警、逾期停留、危机三类及其新文案）、固定通道和回答末尾的必说行；旧类别的文案逐字沿用 |
| 固定身份回答：`lio_context.self_description`、`greeting_reply` | `about_lio` 的程序回答 |
| 六个工具的执行 | #3039 后定义取自 `lio_harness.tools.TOOLS`，通过 `lio_harness_tools` 复用 `canonical_tool` 和原注册出口，保留两边仍依赖的部分 |
| 模型调用、计量与授权：`MeteredDashScopeProvider`、注册出口 `model.tool_turn`、显式低思考档、`reasoning_content` 回传 | 经接线层走原出口；`ModelTurn.message` 原样回传 assistant 消息 |
| 来源和进度事件：`LioCitation`、`LioToolProgress` | 接线层把 `Reply.sources` 转成同样的事件，App 契约不变 |
| 记忆的同意、擦除和“用了哪些记忆”管线 | 不动；R 线通过 `StatePort` 读 |

旧路径、仅退旧调用的部分和保留项按第 6 节 M-6 逐项核对，切换当天不清退。

## 8. 没做和待定

- 接线第一步已做（第 9 节），开关默认关。香港没有写开关，线上行为不变。
- 现有 provider 会在系统提示词后面追加两句固定后缀。第一版接线沿用原出口，后缀还在；它每轮相同，不影响缓存。要去掉需要改 `provider.py`（在快照名单里），放到 #2687 之后单独做。
- 回答先整段检查再显示，和逐字显示冲突，见第 2 节。
- 意图清单和指令包没有在回归集上验证过；识别规则只在路由评测集上测过规则本身，轻量模型调用还没做（#2688）。
- 发给模型的消息里有相邻的 user 消息（资料消息、旅客原话、末尾消息）。旧链路今天也这样发，但 `deepseek-flash` 对相邻同角色消息的处理要在 #2687 用真实端口确认一次。
- `Ports.memory_intent` 已接上（#2687）：`lio_harness_host.memory_intent` 调 #2660 的 `cj_message.lio_memory_commands.classify`，“你记得我什么”返回 `memory_query`，记、改、删、先别记、恢复返回 `memory_command`，其他返回 `None`。它不看 `CJ_LIO_MEMORY_COMMANDS`：#2698 审查里那 26 条“同词不同需求”的反例都不算指令，测试 `MemoryRecogniser` 逐条核对过路由不变。只有“改”这一类比整句宽：改记忆后面再跟一个问题（“修改我的偏好，顺便推荐个餐厅”“set my budget to 500, how do I pay with WeChat”）也算 `memory_command`（#3072 审查 P2-1）。这样保留：`CJ_LIO_MEMORY_COMMANDS` 开时 worker 的程序把同一句话也当指令作答；要改记忆的话不该交给新链路的模型，它可能答出“已改好”。新链路还没有这两行的处理函数，所以这类消息在任何计量调用之前退回旧链路，审计行是 `declined:no_program`；旧链路在 `CJ_LIO_MEMORY_COMMANDS` 开时由程序作答。识别函数不认的说法（比如“记住我住在外滩附近的酒店”）仍是普通消息，由模型回答；系统提示词要求“已保存”只能来自状态行，诚实检查在 #2656。
- 已经在中国、停留期过了的问法（“我签证过期了还在中国怎么办”）仍和旧链路一样被认成入境政策：只看字面分不开它和“签证过期了还能入境吗”。评测集里标了 `known`，留给轻量模型调用和 #2661。
- 语言现在按 `zh` 和其他两类处理（事实卡和固定话术只有中英两版）。加语言时改 `facts.py` 和 `gate.py` 的取法。

## 9. 接线（#2687 第一步）

宿主适配在包外：`backend/cj_api/lio_harness_host.py`。包本身仍然不读库、不发网络。

- `HarnessDispatch(legacy, database, *, enabled=, mask=, memory_intent=, programs=, trace=)`：包在 worker 的 `lio_planning` 外面（`scripts/run_worker.py` 组装处，传 `memory_intent=lio_harness_host.memory_intent`）。开关关或账号不在名单时，`execute` 原样转给旧对象，`safety_first` 返回 `None`；其余属性（`scene_context`、`answer_context`、`legacy` 等）一律是旧对象的。
- 开关开且账号在名单里时，常规分支的顺序：账号要有原生回合档（`MODEL-TOOL-TURN-STREAM` 或缓冲档）和全国工具，否则退回 → 读状态 → 只用规则路由一次 → 规划类或没有处理程序的程序类意图退回（这时还没有任何计量调用）→ 确认城市 → `handle_turn` → 把来源、正文、`completed` 写成 RUN 事件。
- **按 RUN 核实作答路径（M-6）**。以观察期内全部相关 RUN 为分母，按 `run_id` 关联 `LIO_SAFETY_FIRST`、`LIO_HARNESS_TURN` 的拒接（`declined:*`）、起步前错误（`error:*`）或新链作答结果，以及实际调用和终态记录。新链作答的 `outcome` 包括 `answered`、`answered_after_retry`、`conservative`、`program`、`fixed`。审计行不带正文。
  - 常规分支中，只有 `HarnessDispatch.execute` 尝试新链后退回、旧规划也返回 `None` 时，才写 `LIO_LEGACY_PATH path=ordinary`。该标记只覆盖这个入口，未发现标记不能推断旧普通回答无人使用。
  - 安全优先分支（#3076）走 `safety_first`。它返回 `None` 时，worker 跳过旧规划，先给安全提示，再走旧普通回答，不写上述标记。即使新链对该账号未启用、没有 `LIO_HARNESS_TURN`，也要核实实际路径。仅有安全提示不能判定作答方，新链也能给出提示。
  - 分别列出常规和安全优先两组的覆盖证据，按 RUN 去重，核对新链、旧规划、旧普通回答、其他已查明结果及无法归因的计数与总数一致。实际进入旧普通回答就计入，即使最终失败。例如同一 RUN 有 `LIO_SAFETY_FIRST` 和 `declined:profile`，随后由 worker 旧普通回答完成，即使没有 `path=ordinary` 仍计 1 次，不能清退。现有记录不足以判断时列为无法归因，阻塞清退。
- `WorkerModel`（`ModelPort`）：经注册出口 `model.tool_turn` 调模型，键是 `model.tool_turn.N`；每次调用前照旧走 `worker._model_history`（记忆围栏），并带上历史里每条旅客原话的引用，这一轮进行中有消息被撤回或擦除时调用会被拦下；assistant 消息原样回传。
- `WorkerTools`（`ToolPort`）：#3039 后定义和解析由 `lio_harness.tools` 提供，查询和调用交给 `lio_harness_tools`，仍用原计量出口。六个工具不含 `edit_trip`。参数不合规、工具自身失败（`ProviderUnknown`、`ProviderFailed`）都变成给模型的说明，这一轮继续；预算和授权类异常原样抛出。
- 整轮追踪：默认的 `TracePort` 是 `TraceStore`，每轮调一次 `cj_trace.record(binding, 'note', 'harness.turn', ...)`（#2646）。存进去的是瘦身后的记录（`slim_trace`）：每次模型和工具调用只留操作键（`model.tool_turn.N`、`tool.N.M`，和追踪表里该次注册调用的那一行对应）、步数、思考档、token 数，工具另留入参和返回；完整的消息不再存第二遍。追踪包没合并、账号不在追踪名单里时什么也不做。
- 回答写完后照旧链路普通回答的收尾：`completed` 之前发这句话的记忆抽取（`worker.lio_memory.extract`），之后发布；固定身份回答不抽取，被服务商内容审核拒绝的轮次也不抽取（旧链路这时 RUN 以未知结束，什么都不抽）。地图服务 10012（无权限）时和旧链路一样先留 `LIO_TOOL_PROVIDER_DENIED run_id=… code=10012 tool=…`，再让 RUN 失败。
- 模型出口抛出的异常不吞。只有“还没有开始任何计量调用、也没有写任何事件”时出的错才退回旧链路。
- 状态：`cj_api/lio_state.py` 的 `HarnessState`（#2654；进程里一份，各 scope 的线程共用，表按 scope 分键并加锁）。读账号的一条时间线：本段历史、之前按天整理的摘要。它的其余钩子（旅客档案、行程、写入结果、安全条目）这次没有接，各线的函数合并后再传；所以新链路现在不把任何记忆条目交给模型。
- 交给擦除围栏的引用：`HarnessState.refs(request)` 给出这一轮交给模型的全部早先原话的引用（含别的会话的、含换成占位句的），每次调模型都交给 `worker._model_history(..., message_refs=...)`；返回 None（没有记录）时这一轮不调模型、退回旧链路。
- 已确认城市。天气问句只从本地 `lio_hotel_search.TRIP_CITIES` 复用 38 组中英名称，不取酒店编号。多城、词表外地名、路名菜名或无法完整识别的问法不借用旧城，也不发送整句猜地名。无地名的天气追问只查当前段同会话、同代且序号连续的已遮盖旅客原话，必要时才用来源仍可见的已解析规划城市。“无锡呢”这类省略句要能追溯到天气问题。普通地点查询仍限原 14 城。只有能把城市放进当前地点请求的完整句式，或整句明确承接同一段连续可见的当地语境，才允许地图查询。“上海有没有餐厅”询问餐厅是否存在，查上海。否定所在地、只写下一站、说完一地吃饭再去另一地等无法确定本次查询范围的输入均停查，工具提示模型询问旅客。未识别的词和模型提供的行政区码不作为证据。仅供回顾的到达信息不能授权地图查询，天气依据也不能代替地点依据。`WorkerTools._context` 在去重和派发时使用同一份工具范围，缺依据不重查、不换城。复杂问法可能需要再确认。沿用原规划标准别名，其他拼音保留拼音交由目录消歧（如 Suzhou），Harbin 等约定译名按双语表查。先转中文的别名仍有同音局限，不能推断英文原词也唯一。每轮最多一次 `tool.lio_city.1`，计入 8 次工具额度。仅 `resolved` 且唯一行政区可供相应工具查询，拒绝或未确认不换城市重试。#2735 有明确城市参数后再核此临时识别规则。
- 当前这句话在构造 `TurnRequest` 时过 `mask`（S-5 的遮盖函数，默认不遮），历史里的旅客原话过同一个函数，所以同一句话每一轮送出去的字节相同。`mask` 现在没有人传：`CJ_LIO_HARNESS_PII_MASK`、`CJ_LIO_HARNESS_DECLINE` 两个开关只登记了名字，由 S 线的函数自己读。
- 追踪写入失败不影响回答：只留一条审计行 `LIO_HARNESS_TRACE_FAILED`。
- 端到端测试 `backend/cj_api/tests/lio_harness_pg.py`：真实的 worker、数据库、计量出口和签名时间线，只有服务商的网络是假的。覆盖开关关、账号不在名单、普通回答、一轮工具调用、固定身份回答、模型输出被截断（RUN 以未知结束，不退回旧链路）。

安全上和旧链路保持一致的两处（在 #2661 的检查接替之前由 `gate.safe_text` 做，逐字复用 `lio_safety` 审过的函数，不看 `CJ_LIO_SAFETY_LINES`）：对话里说过食物过敏（或旅客档案有安全字段）时，回答里“尝一点试试”的建议被删掉并换成固定提醒；回答缺少的必说行（急症电话、忌口提醒等）补在末尾，只补护栏这一轮认定的类别（`gate.keys`）：旧识别规则单独还会在“只是好奇”“上次把护照丢了”“想伤害自己”这类句子上命中，#2820 已为新链路纠正，末尾不再补它们的行。类别是在收集行之前收窄的：旧函数会因为前一行已含同一要点而跳过后一行（急症行里有 110，丢护照的报案行就被跳过），先收集再去掉急症行会两行都没有。

和旧链路的普通回答相比，新链路答的轮次现在没有这些，切换前（#2657）逐项定去留：

- App 上看得见的：回答下方的追问按钮和工具卡片（一屏两个气泡的布局）、地点实体链接、“用了哪些记忆”标记、记忆同意提示、入境按钮；回答整段出现，不再逐字流出。
- 回答内容上的：入境规则的代码直答（新链路把同一份规则作为事实卡交给模型转述）、过境免签的专门处理、回答里的链接与事实卡来源的核对、开场自我介绍的过滤、“今天、明天”天气的日期改写（模型自己填日期）、独立问题不带历史的处理、任务指导调用。
- 账号范围：没有原生回合档、没有全国工具的账号，新链路不接，退回旧链路。
- 记忆遮盖（#2643，`CJ_LIO_MEMORY_MASK`）打开时，新链路照常接（不再退回旧链路）。状态按 R 线的规则读（`lio_harness_host.memory_masker`，底下是 `lio_memory_mask.read_mask`，按会话逐个算）：被擦除的原话整轮去掉；已停用条目的出处换成占位句、它的回答去掉；可能复述它们的回答去掉（这一轮显示为“没有给出回答”）。任何一个会话算不出、各会话的记忆纪元不一致、或读完后记忆又变了，就按旧规则全有或全无。开关关着时，停用过任何记忆的账号照旧整段不给早先内容。擦除围栏原话剔除与已解析城市来源核对（#2951/#3030，见 `lio_state.py`）不受 `CJ_LIO_MEMORY_MASK` 控制，开关关着时新链路这段也照常生效。
- 记账（#2643 后续，`lio_context_given`）：`HarnessState.load` 记下交给模型的早先原话和回答（占位也算）；有别的会话的轮次时记成不完整；读到存下的规划上下文时记“派生”。新链路答完时，在回答文字之后、`completed` 之前写这条记录（只在开关打开时），`memory` 为假。**新链路的 RUN 不写 `lio_memory_given`**（R 线的条件：写了会让看过别的会话内容的回答绕过“停用过就扣”的旧规则）。以后接上旅客档案时，跨会话的 RUN 仍不能写它，除非 `read_mask` 先改成按整个账号算。退回旧链路的轮次不写，记账留给 worker 自己的那次写入，两边取并集，只会多扣。
- 运行范围：这个 RUN 的计量出口必须就是 worker 自己的那一套（`worker.budget_exit.registrations` 与 `worker.tools.registrations` 逐项相同），否则退回旧链路。绑定了运行时候选文本的 RUN、模拟器包过一层的 RUN 都属于这种（冒烟采集原样返回 worker 自己的注册表，不属于，这类 RUN 可以进新链路）：候选文本不在 `worker.tools` 上，而在为那个 RUN 复制出来的工具对象上，RUN 带着的是它自己的注册表（#2814 复审 R-1：原来看 `worker.tools.runtime_fragments`，生产上永远是空的）。同一个账号的普通 RUN 不受影响。
- 运维：发布工具 `s-worker-flag.sh` 只能写 `CJ_LIO_HARNESS`（只写 `1`）和 `CJ_LIO_HARNESS_SUBJECTS_JSON`（只收试用账号，不收 `all`；先名单、后开关）。另外四个开关名（`_EFFORT`、`_DECLINE`、`_PII_MASK`、`_SAFETY_PROFILE`）它还不能写，要用之前先补（#2657）。

来自 provider 的三项（provider 的改动在另一个 PR，c0 槽；它合并之前这三项只是没有，不会出错）：

- token 和缓存命中数：`native_reply['usage']`（`input_tokens`、`output_tokens`、`cached_tokens`、`reasoning_tokens`）按名字读进 `ModelTurn.usage`：`prompt_tokens = input_tokens`，`cache_hit_tokens = cached_tokens`，`cache_miss_tokens = input_tokens − cached_tokens`（没有缓存数时为 None）；思考 token 数不进追踪。写进追踪的 `calls[]`（#2814 复审 P2-U）。
- 按意图配置思考档：`ModelInput.effort`，只在 `CJ_LIO_HARNESS_EFFORT=1` 时才传（默认关，这时仍由 provider 自己定档）。
- 服务商内容审核拒绝：`provider.content_filtered(error)` 为真的 `ProviderUnknown` 变成 `ModelTurn(finish='content_filter')`，留一条审计行 `LIO_HARNESS_MODEL_FILTERED`，RUN 不失败。现在骨架把它当空回答重试一次再给保守回答（有固定开头时只出固定开头）；不重试的处理由 #2655、#2661 定。

还没做、留在 #2687 后续的：

- 记忆识别函数（#2660）、真实的 `StatePort`（#2654）：各线合并后在这里接上。没接识别函数之前不把任何账号加进名单。
- 本地用真实模型跑通一轮。

