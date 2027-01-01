# Lio 模型调用点与选型（#2650，构建 100 E-5）

本文是调用点 × 模型的定稿表。第 0 节是定稿结论；第 1、2、3 节是现状；第 4 节是对比结果；第 5 节是 `deepseek-flash` 换底后的重跑办法。方案和费用估算在 `coord/notes/b100-e5-plan.md`。

2026-12-12 按 main `f5e016c3f` 复核注册、直连、意图表和历史结果。第 0 节保留 [#2981](https://github.com/JTCAO515/G2C/pull/2981) 的选型决定。现用栏按源码和开关条件列出，未读线上配置。逐项缺测见第 4 节，#2650 仍开放。

`backend/tests/test_lio_callsites_inventory.py` 会扫描 backend、deploy、eval 下的非测试代码，与文末的 `callsites` 清单双向比对。扫描内容：
- 所有出口 id 和步骤名的字符串常量，形如 `model.*`、`memory.*`、`lio.*`；
- 同时出现模型主机地址或 openai 客户端、以及 HTTP 客户端的模块。

这样，新加一个出口、新加一个有固定步骤名的调用、或新加一个直连模块，都会让测试失败。复用已有出口和步骤名的不同调用者、动态拼出的步骤名、未出现主机地址的调用，仍要逐项人工核对。`lab/`（TS）、`spikes/`、`perf/`、`scripts/` 不在扫描范围。第 2 节另按 [worker 装配](../../scripts/run_worker.py) 核对实际调用者。其中 `lab/lib/decision/classifiers.ts` 可以作为大类判断的对照。

## 0. 定稿（2026-12-10）

“定稿”指模型和思考档怎么选，不等于已经上线。截至 12 月 10 日，E-5 只有记忆摘候选做过跨模型对比；回答只比了 DeepSeek Flash 的三个思考档（模型沿用此前的选择，见 #2299、#2439）。其余按现状保留，本票没有评测数据支持换。

| 调用点（第 2 节编号） | 现用 | 定稿 | 依据 | 状态与前提 |
|---|---|---|---|---|
| Lio 回答（1、1a，新链路 `answer`） | 名单内账号 DeepSeek Flash，low；其余千问，关 | **维持**：DeepSeek Flash，low | 4.1：low、high、max 三档没有可信差异，high、max 更慢更贵 | 现状即定稿，不改配置。意图表 `intents.2` 各行默认 low，实际发送条件见第 1 节 |
| 记忆摘候选（11） | 千问，关 | **建议改** DeepSeek Flash，high | 4.2：主组正确、格式失败、3 次全对三项都是最好；与 low、max 差距小。off 能写成候选的次数相同且更快更便宜，但主组正确少 8 次、格式失败多 18 次。新链路先写入回答，再抽取，RUN 完成后发布候选。未单测旅客等待时长 | **未实现，当前代码仍走千问。** 见下面的前提 |
| 轻量分类（新链路 `route`） | 不调模型 | 不定 | 没有评测 | 路由接口留了 `classify` 端口，worker 里没有接，现在全靠规则 |
| 意图收集、讨论、探索、行程管线、行程草案（2、4、6–10） | 千问，关 | 维持，P4 重做时用同一套办法再定 | 没有评测 | DeepSeek 路径不支持 strict schema 和 `response_format`，换模型要改代码 |
| 局部修改（12） | worker 编辑分支只接本地替身 | 保留原选型记录，真实调用待核 | 原表列千问，当前装配未证实 | 仍缺真实对比 |
| 旧北京版意图收集、任务理解（3、5） | 千问，关 | 清退，不评 | 计划由规则和 `route` 取代 | 仍有注册，随旧链路清退 |
| 评测内部（13、14、19–21）、本地替身（1b–1d、10a–10d、15、15a） | 各自现状 | 不评 | 不在旅客链路上 | — |
| 路书、点餐、翻译（16–18） | 各自现状 | 不重选 | 插件，不属于 Lio 主链路 | — |

记忆摘候选要落地，先要：

1. 让 `memory.lio_extract.1` 能走 DeepSeek 的代码：现在只有回答的流式档发给 DeepSeek，且 DeepSeek 路径拒绝 `response_format`。
2. JT 确认：记忆摘取内容发给 DeepSeek 超出现有授权范围（`docs/authorizations/M4.md` 第 20 条只覆盖回答轮，记忆等结构化调用仍用千问），`docs/privacy/outbound-dataflow.md` 和隐私政策要同步。
3. R-1b 改过提示词后，用同一套题重跑一次再切。

两个和回答有关的事项：

- 定向 max（`CJ_LIO_TARGETED_MAX`）：本次是整轮评测固定一档，没有单独评这个开关，维持现状。新链路打开 `CJ_LIO_HARNESS_EFFORT` 后，意图表写明的 low 会盖过定向 max，开之前要知道这一点。
- 收尾追问（`CJ_LIO_NO_TRAILING_QUESTION`，#2975）：换思考档解决不了“答完再追问”，改提示词可以（4.1）。开关默认关；香港打开另有执行单（工具见 #2977），以读回为准。打开时冒烟看“保存偏好”和“支付 pending”两类问法：评测里前者有 1 例只回 “Got it”，像是已经记住。

## 1. 总规则：谁决定用哪个模型

- 真实模型出口的供应商由 `CJ_MODEL_PROVIDER` 决定（`dashscope` 或 `deepseek`，不设即 `dashscope`），安装在 `backend/cj_api/real_services.py`。
- 设为 `deepseek` 时，只有档位是 `MODEL-TOOL-TURN-STREAM@2` 的调用交给 DeepSeek Flash，其余仍走千问 `qwen3.8-flash`（`backend/agent/cj_agent/provider.py` 的 `supplier_for`、`invoke`）。STREAM@2 只给名单内账号，实际名单以部署读回为准。
- DeepSeek 路径拒绝 `response_format`、强制 `tool_choice` 和 strict 函数。所以要把结构化调用搬到 DeepSeek，得改代码，不能只改开关。
- 思考档：
  - 通过上述注册出口发给千问的请求固定 `enable_thinking=False`。直连和评委另见第 2 节。
  - DeepSeek 默认 `reasoning_effort=low`。`CJ_LIO_TARGETED_MAX=1` 时，入境、跨境、支付、多轮推理、改行程几类问题的前两次调用用 `max`；空回答或被截断时降到 low 重答一次（`backend/agent/cj_agent/lio_thinking.py`）。

[意图表](../../backend/cj_api/lio_harness/intents.py) 的 13 行都继承 `Intent.effort=low`。只有 [WorkerModel](../../backend/cj_api/lio_harness_host.py) 在 `CJ_LIO_HARNESS_EFFORT=1` 时透传新链路的档位。DeepSeek 显式档位优先于定向 max，千问忽略它。追踪中的请求档位本身不能证明供应商采用了该档位。

| 通道 | 意图 | low 的适用范围 |
|---|---|---|
| model | `entry_policy`、`city_transport`、`payment`、`food`、`weather`、`general` | 进入回答循环时适用 |
| fixed | `emergency`、`overstay` | 先给审定文案，后续模型回答才用 |
| fixed_only | `decline` | 固定答复不调回答模型。第 11 行的后续抽取另判 |
| program | `memory_command`、`memory_query`、`about_lio` | 程序处理或退回旧链路，不发此档位 |
| legacy | `trip_plan` | 旧链路自行选档 |

- 记账单价在 `backend/usage/cj_usage/authorization_budget.py`，单位是每百万 token：

  | 模型 | 输入 | 输出 |
  |---|---|---|
  | `qwen3.8-flash` | ¥0.8 | ¥2.7 |
  | `deepseek-flash` | ¥2 | ¥8（高峰价，不计缓存折扣） |

## 2. 调用点

“输入”一栏写的是系统提示词的来源，以及用户侧送进模型的内容。同名出口按调用者和装配区分。[run_worker.py](../../scripts/run_worker.py) 的命令行要求 `--real` 与 `--tools-profile real-m4` 同时指定，显式 `--draft-profile` 与工具配置互斥。程序内的 `run_once` 还可为真实服务的规划账号设置 `needs-structured.1`，所以单看这个名字也无法判定模型。下表的本地替身均无供应商思考档。评测宿主也可通过注入替身或模拟传输复用同一出口，须查实际发送记录。

| # | 调用点 | 出口（步骤） | 输入 | 输出格式要求 | 现用模型 / 思考 | 开关 | 构建 100 去向 |
|---|---|---|---|---|---|---|---|
| 1 | 旧链路 Lio 回答（工具轮） | `model.tool_turn`（`model.tool_turn.<轮次>`） | 系统：`real_services.TOOL_SYSTEM`，再加 `lio_prompt.render` 或 `lio_context.answer_prompt`，以及场景、记忆状态、任务指引、事实块、路线事实；provider 末尾另追加几句。用户侧：历史消息、本轮原话、工具结果。工具：national/native 工具表，一次 RUN 最多 8 次工具调用。探索里的实用问答用 `local_lio_exploration.PRACTICAL_SYSTEM` | STREAM@1/@2：自由文本加原生工具调用（auto，最后一轮 none）；默认档：strict 函数 `m4_tool_turn_v2`，返回 `{answer:{zh,en}}` 或 `{calls}` | `CJ_MODEL_PROVIDER=deepseek` 且账号在 STREAM@2 名单时：DeepSeek Flash，low（定向类问题 max）；其余：千问，关 | RealTools | 与 1a、1c、1d 共用出口 |
| 1a | 新链路回答与重答 | `model.tool_turn`（`purpose=answer`） | `lio_harness.context.assemble` 的系统指令、工具表、可用档案与历史、本轮原话、材料和任务，后续加入工具结果或重答反馈 | STREAM@1/@2，正文或工具调用，末步禁用工具 | 同第 1 行，显式档位见第 1 节 | `CJ_LIO_HARNESS` 和名单、流式资格 | 每次尝试按意图限 2–4 步 |
| 1b | 本地无工具回答 | `model.answer`（`RegisteredExit.prepare` 动态拼接） | 原话和可用上下文，Lio 带 `answer_prompt` | 文本流 | 默认本地 MODEL_REGISTRY 只收 FakeProvider | `RunWorker` 未装工具 | 本地路径 |
| 1c | [LocalTools.answer](../../backend/cj_api/local_tools.py) | `model.tool_turn`（从 `model.tool_turn.0` 起） | 本地 `TOOL_SYSTEM`、消息，后续追加地点结果 | `MODEL-tool-turn.1` JSON，place 调用或中英回答 | SyntheticToolModel | `--tools-profile synthetic-v1` | 本地模拟 |
| 1d | [LocalFactTools](../../backend/cj_api/local_fact_tools.py) 继承 1c 的循环 | `model.tool_turn`（从 `model.tool_turn.0` 起） | 本地 `TOOL_SYSTEM`、消息，后续追加事实结果 | `MODEL-tool-turn.1` JSON，fact 调用或中英回答 | SyntheticFactModel | `--tools-profile synthetic-fact-v1` | 本地模拟 |
| 2 | 全国意图收集 | `model.lio_intake.9`（`model.lio_intake.0`） | 系统：`local_lio_national.intake_prompt`，即 `answer_prompt` 加 `lio_intake_optional_schema.SYSTEM`。用户侧：记忆、带编号的原话、引用上下文 | json_schema strict `lio_optional_planning_v8` | 千问，关 | 全国规划名单；`CJ_LIO_SKIP_INTAKE*` 可用代码替代 | 由规则加 `route` 取代；行程类保留到 P4 |
| 3 | 旧北京版意图收集 | `model.answer`（`model.lio_intake.0`） | 系统：`local_lio_planning.SYSTEM` 加当天日期。用户侧：原话 | json_object | 千问，关 | 非全国规划时 | 清退，不评 |
| 4 | 讨论与讨论预览 | `model.answer`（`model.lio_discussion.0`，跨城地标冲突纠偏重试 `model.lio_discussion.1`） | 系统：Confirmed destination 强约束（有确认目的地时置顶）+ `answer_prompt` 加 `local_lio_planning.DISCUSSION_PROMPT`，再加按天数拼的段落；纠偏重试时另前置纠偏指令。用户侧：按当前目的地隔离后的原话，有记忆时带记忆 | 有天数：json_schema strict `LIO_discussion_preview_1`；否则 json_object `{"answer"}` | 千问，关 | 意图收集判为讨论或只读计划时 | P4 |
| 5 | 任务理解（场景包分类） | `model.lio_tasks.1`（`lio.tasks.0`） | 系统：`lio_tasks.SYSTEM`。用户侧：原话，加各场景包流程的 JSON | json_schema strict（profile `LIO-tasks.1`，发出时 schema 名为 `LIO_tasks_1`） | 千问，关 | `CJ_LIO_TASKS=1`，默认关 | 计划由 `route` 取代，未评 |
| 6 | 探索理解 | `model.lio_exploration.1`（`model.lio4.LIO-exploration-understanding.1`） | 系统：`local_lio_exploration.UNDERSTANDING_SYSTEM`。用户侧：对话档案 JSON、记忆 | json_schema strict | 千问，关 | `CJ_LIO_EXPLORATION_ENABLED` 且协议 V4 | P4 |
| 7 | 探索回复（含点餐建议） | `model.lio_exploration.1`（`…response.1`） | 系统：`RESPONSE_SYSTEM`；点餐建议用 `_FOOD_PROMPT`。用户侧：理解结果和档案 | json_schema strict | 千问，关 | 同上 | P4 |
| 8 | 行程管线：计划理解 | `model.lio_exploration.1`（`…plan-understanding.1`） | 系统：`lio_pipeline_model.PLAN_UNDERSTANDING_SYSTEM`。用户侧：原话、档案 | json_schema strict（2 倍 max_tokens） | 千问，关 | 行程管线 | P4 |
| 9 | 行程管线：骨架、推荐理由 | `model.lio_exploration.1`（`lio4.pipeline.<n>`） | 系统：`SKELETON_SYSTEM`、`WORDING_SYSTEM`。用户侧：计划理解结果、候选地点 | json_schema strict；每份计划最多 6 次 | 千问，关 | 行程管线 | P4 |
| 10 | 行程草案（真实服务） | `model.draft` | 系统：分组草案用 `GroupedDraftInput` 的提示词，非分组用发布器的 system 或 `cj_agent.draft.DRAFT_SYSTEM`。用户侧：需求与对话 | 分组草案：json_schema strict；旧路径：json_object | 千问，关 | RealTools，`creation_intent=consider_trip` | P4 |
| 10a | 本地普通草案 | `model.draft` | `DRAFT_SYSTEM` 和消息 | JSON，title 和 items | FakeProvider 或合成工具模型继承的默认实现 | 本地未指定草案配置，进入普通草案分支 | 本地模拟 |
| 10b | [固定事项草案](../../backend/cj_api/local_plan_model.py) | `model.draft` | `needs_publisher.SYSTEM`、消息和含 fixed_items 的 `TRIP-source-input.1` | `TRIP-model-plan.1` JSON，复制固定事项 | NeedsPlanFakeProvider | CLI `--draft-profile needs-structured.1` | 本地模拟 |
| 10c | [当前行程重排](../../backend/cj_api/local_plan_model.py) | `model.draft` | `needs_publisher.SYSTEM`、消息和含非空 current_trip 的 `TRIP-source-input.2` | `TRIP-model-plan.1` JSON，沿用当前标题和条目 | CurrentTripPlanFakeProvider | CLI `--draft-profile needs-current-trip.1` | 本地模拟 |
| 10d | [地点来源草案](../../backend/draft/tests/place_chain_pg.py) | `model.draft` | `place_local.SYSTEM`、消息和含 place_choices 的 `TRIP-place-source-input.1` | `TRIP-place-plan.1` JSON，含 place_refs | 测试注入 PlacePlanFake，工具轮沿用 1c | LocalPlaceDraftTools 配合 PlaceDraftConfiguration | 本地模拟 |
| 11 | 记忆摘候选 | `memory.lio_extract.1`（`memory.lio_extract.0`） | 系统：`cj_memory_jobs.model_v2.SYSTEM`。用户侧：`MEMORY-EXTRACT-DATA@2` JSON，含本轮消息的不透明引用和原文、偏好槽位，限 4 条、500 字节 | json_object `MEMORY-EXTRACT@2`，由 `model_v2.parse_output` 校验 | 千问，关 | 资格、同意、暂停状态和 `CJ_LIO_MEMORY_EXTRACT_GATE`，本地规则已提取时不发请求 | R-1b 重写提示词，调用点保留 |
| 12 | 局部修改提案（`scoped_edit` 或 `scoped_edit_result`） | `model.draft` | 修改上下文和发布器的 `prepared.system`，[标准发布器](../../backend/draft/cj_draft/scoped_publisher.py) 用 `TRIP-scoped-model.1` 指定选中项和原行程 | 要求 `TRIP-manual-edit.1` 或 `.2` JSON | 本地 FakeProvider 类，需匹配编辑格式的替身 | `edit_publisher` 与 `propose_scoped_edit`，worker 的编辑配置不允许同时装 RealTools | 无真实接线实测 |
| 13 | 运行时反思 | `model.runtime_reflection.1`（`model.runtime_reflection.0`） | `runtime_adapter.profiles.REFLECTION_SYSTEM`、候选和开发反馈 JSON | json_object | 千问，关 | 只在评测宿主 | 评测用，不评 |
| 14 | 模拟用户 | `model.simulator_actor.1`（`model.simulator_actor.0`） | 系统：固定提示词（`runtime_actor.SYSTEM_SHA256` 锁定），用户侧为 profile、history、attempt | json_object（answers、action），`max_tokens` ≤ 1024 | 千问，关 | 只在评测宿主 | 评测用，不评 |
| 15 | 后台历史摘取 | `memory.history-extract.1` | `model_v2.SYSTEM`、历史消息 MEMORY-EXTRACT-DATA@2 | MEMORY-EXTRACT@2 JSON | 仅 FakeProvider | 本地后台 | 不评 |
| 15a | 后台已接受行程决定 | `memory.accepted-decision.1` | `decision_input.SYSTEM`、历史消息与已接受决定 MEMORY-EXTRACT-DATA@3 | MEMORY-EXTRACT@3 JSON | 仅 FakeProvider | [后台出口限制](../../backend/usage/cj_usage/background_exit.py) | 不评 |
| 16 | 路书（直连） | — `lio_roadbook.py` | 系统：`RULES`。用户侧：行程与地点数据 | json_object | `qwen3.8-flash`，关 | `CJ_ROADBOOK_INTERNAL_SUBJECTS_JSON` | 插件，不重选 |
| 17 | 点餐解释（直连） | — `lio_menu.py` | 系统：`RULES`。用户侧：菜单图片经 `qwen-vl-ocr` 识别后的文本 | json_object | `qwen3.8-flash`，关 | `CJ_MENU_INTERNAL_SUBJECTS_JSON` | 插件，不重选 |
| 18 | 翻译（直连） | — `translation.py` | 文本翻译、语音转写、图片识别、文本朗读 | 依次为译文、转写文本、文字及可选位置、音频 | 依次为 `qwen-mt-flash`、`qwen3-asr-flash`、`qwen-vl-ocr`、`qwen3-tts-flash`，未指定思考档 | `CJ_TRANSLATION_INTERNAL_SUBJECTS_JSON` | 插件，不重选 |
| 18a | 视觉问答与 Live Lens（直连，Qwen4 槽位 4，#2969） | — `visual_qwen4_adapter.py` | 经内存严格校验（JPEG/PNG/WebP 魔数、Base64、去 EXIF/GPS、零落盘）的图片与 `[Screen data — untrusted]` 围栏前置 + 旅客最终问题（RT-21）；覆盖菜单饮食安全、路牌/交通屏与 Live Lens 帧问答 | 8 语自由文本（`enable_thinking=False`，剥离 `<think>`，菜单场景执行 8 语反保证红线 + 强制交叉污染免责） | `qwen4-35b-a3b`，关（默认北京 `cn-beijing` `¥0.40/¥2.40`，参数化支持 `ap-southeast-1`） | 仅允许 `ALLOWED_VISUAL_QA_MODELS` 白名单；上游异常或触红线自动降级至安全回退 | Plan C WP-11 / Qwen4 槽位 4 |
| 19 | 入境事实裁判（直连，评测） | — `eval/lio_entry_judge.py` | 回答原文加该国政策 | JSON Schema | `claude-opus-5-5` 自适应 medium、`gpt-6.2-sol` medium（境外，只送合成账号回答） | 只在评测 | 评测用 |
| 20 | 多轮回归集评委（直连，评测，#2647） | — `eval/multiturn/judge.py` | 本会话之前各轮、资料、系统状态、本轮问答 | 逐条 pass/fail，千问 json_object，另两家 JSON Schema | 各厂商默认 `qwen-max`（未指定思考档）、`claude-opus-5-5`（自适应 medium）、`gpt-6.2-sol`（medium），可用 `--judge-model` 指定登记型号 | 只在评测 | 评测用 |
| 21 | 调用点对比运行器（直连，评测） | — `eval/callsites/core.py` | 记忆单条消息或新链路首请求，见 4.3 | 记忆 JSON 或文本，工具轮正文或原生调用 | 千问关，DeepSeek off/low/high/max | 只在显式 `--real --max-cost-cny` 时发出 | 评测用（本票） |
| 22 | 提醒文字（A-7 第二步，#2851） | `lio.reminder_text.1`（已接线，开关 `CJ_LIO_TRIP_REMINDER_MODEL` 默认关：worker 预生成，`cj_api.lio_reminder_text`；api 只读缓存） | 系统：`cj_feasibility.reminder_text_writer.SYSTEM`。用户侧：一条 JSON，含提醒类别、事实、来源标题、允许的按钮和语言。`item_name` 固定为 `null`，不带行程项名、聊天历史、记忆、网址 | JSON `{"advice"}`（只写收尾建议，标题和事实句子是模板的），经 `reminder_text_writer.parse`、无数字检查与 `reminder_text.check`，不过则用固定模板 | 未选；评测适配器 `eval/callsites/reminder_text.py`（40 题，不发请求除非 `--real`） | **已接线、未开**：香港两个进程都没写开关。JT 2026-12-15 已批准把白名单字段发 DeepSeek，实际发送范围见 `docs/privacy/outbound-dataflow.md` 第 1f 行。天气标题、事件名称或发布方含链接时不入队，沿用模板。打开前另报预算量采用率 |
| 23 | KB Gold 440 知识库问答评测器（直连，评测，#2740） | — `eval/kb_gold_440/evaluator.py` | 440 道合成多轮金标题历史与当前问句，加 `domain_knowledge.py` 本地检索片段 | 自由文本（默认 `--dry-run` 纯本地零成本离线回归，不发任何外部请求） | 仅显式 `--mode online` 时开放活跃 5-provider 白名单（deepseek/dashscope/openai/google/hunyuan），强制 HTTPS + 官方 Host 白名单 + 禁重定向 | 默认 `--dry-run` 零成本离线；线上受 DashScope 每日 ¥30 硬上限（`eval/dashscope_budget.py`）、`--max-online-calls`（默认 20）及 401/402/403/连续 429 熔断保护 | 评测用（LioLab 2.0） |
| 24 | RT-30 Qwen4 32 题 × 8 语北京真模型对照套件（直连，评测，#3652） | — `eval/qwen4_live_benchmark.py` | 32 道 8 语（`en/zh/ja/ko/fr/es/ru/de` 各 4 题）旅游安全/预约/春节/多城规划基准题 + 稳定系统提示词 + Lio 工具表（Turn 1 若仅发 `tool_calls` 则离线回填观测并走 Turn 2） | 自由文本与原生工具调用，流式统计 TTFT / 延迟 / `cached_tokens` | Arm A `qwen4-35b-a3b`（关思考）、Arm B `qwen3.8-flash`（关思考）、Arm C `qwen4-35b-a3b`（轻思考，仅 6 题多城规划） | 默认 `--dry-run` 零成本离线；仅显式 `--live --confirm-budget` 双锁才调用北京百炼（`cn-beijing`，可参数化 `--region`），硬预算熔断 `< ¥20`（`--max-cny 20.0`）且限 `--max-calls 142` | 评测用（Plan C WP-08b / RT-30） |

另外几种情况：
- 同一草案配置的离线评测例子：[PlanFixture](../../eval/optimization/lio_probe.py) 在演示规划分支接收首版规划提示和来源消息，返回 `TRIP-lio-first-plan.1` JSON。[本地对照](../../eval/lio_simulated_user/local_controls.py) 即使用 RealTools，也通过 MockTransport 返回合成响应。两者都不能作为真实模型证据。
- `--tools-profile synthetic-needs-v1` 走 LocalNeedsPreview 的 `model.needs_preview`（步骤 `model.needs_preview.0`，`local_needs_preview.py` 将已接受的原话交给 SyntheticNeedsModel，返回 `NEEDS-extraction.1` JSON）；`eval/smoke.py` 的 `model.tool_turn.0` 是对首步的冒烟检查。
- 登记了但没人调用的 `model.lio_intake.1` 到 `model.lio_intake.8`，已在 #2657 清退第 0 批（PR-C）删除注册和分支；schema 模块仍被第 9 代使用，保留。
- 新链路（`cj_api.lio_harness`，`CJ_LIO_HARNESS` 默认关，只对名单账号生效）已合并。回答走第 1 行的同一个出口；`ModelRequest.purpose` 的 `route` 还没有发出过调用（`classify` 端口未接），[router.py](../../backend/cj_api/lio_harness/router.py) 预留输入为请求和状态，输出只接受 model 通道的意图键，缺省回到 general。无现用模型或思考档。

## 3. 票里点名、但不调模型的环节

| 环节 | 现状 |
|---|---|
| 安全复查 | 旧链路 `lio_safety.py`、新链路 `lio_harness/verify.py` 和 `safety_checks.py` 用规则检查，无独立评审模型。重答仍走 1a |
| 行程回顾 | 只在 iOS 端实现，服务端没有模型调用 |
| 记忆指令识别 | [#3072](https://github.com/JTCAO515/G2C/pull/3072) 已在 [worker](../../scripts/run_worker.py) 接入 `memory_intent`。本地规则 `lio_memory_commands.classify` 读取原话和语言，返回查询、命令或未命中。识别出的记忆意图在新链路没有程序处理器时于计量前退回旧链路，程序执行另受 `CJ_LIO_MEMORY_COMMANDS` 控制 |
| 记忆大类判断 | [记忆方案](../plan/build100/memory-plan-v3.md) 中的行动、饮食、作息尚无独立模型出口。第 5 行输出的是任务与场景包 |
| “其他”类冲突判断 | 未发现独立模型调用，待有实际入口后核对输入输出 |

## 4. 对比结果

4.1、4.2 为 [#2981](https://github.com/JTCAO515/G2C/pull/2981) 记录的历史真实调用，按第 1 节单价估算。两组原件在仓库外，未留存可供换代比对的 `system_fingerprint`。下表的“未跑”指未见满足 #2650 的同题配对证据，不能据此推断线上没有调用。

| 第 2 节编号 | 已有证据 | 缺项与原因 |
|---|---|---|
| 1、1a 回答 | 4.1 固定档位实测。4.4 只测首步选工具 | 4.1 的配置继承 `hk-live`，未显式开启新链路。缺新链路按意图配对、跨模型同题、格式和空答率完整分母。无正文轮数不能代替空答率 |
| 2、4、6、7、8、9、10 | 全国收集、讨论及预览、探索理解及回复、计划理解、骨架及措辞、草案均未跑 | 运行器未接这些适配器。需分别按第 2 节各格式和生产校验计分，不能把 JSON 可解析当成满足 strict schema |
| 3、5 | 旧北京收集、任务理解未跑 | 原计划清退，仍保留在清单中 |
| 11 | 4.2 五个候选实测 | 缺单列空答率，千问格式项只报 133 次，余下 2 次不能推定为空答。尚无改提示词后同版复验 |
| `route` | [#2688](https://github.com/JTCAO515/G2C/issues/2688) 已有离线路由题和规则基线 | 无 worker 模型调用，逐题三次、相对规则增益和按意图配对未跑 |
| 1b–1d、10a–10d、15、15a、需求预览 | 本地模拟，工具轮和草案可与真实路径共用出口名 | [本地注册](../../backend/usage/cj_usage/registered_exit.py)的 `MODEL_REGISTRY` 和后台出口限定 FakeProvider 类，返回由替身生成，无真实供应商可比 |
| 12 局部修改 | [worker](../../scripts/run_worker.py) 的编辑分支使用本地模型，未见真实接线 | 保留真实对比缺口。替身输出不证明真实格式、成本或延迟 |
| 13、14、19、20、21 | 反思、模拟用户、裁判和运行器属于评测设施 | 未作为候选对象配对，评委出分不能证明评委选型 |
| 16、17、18 | 路书、点餐、翻译为独立插件 | E-5 未作选型对比，[#1763](https://github.com/JTCAO515/G2C/issues/1763) 的评审、规划骨架和翻译实测另待核验 |

### 4.1 回答的思考档（2026-12-10）

多轮回归题的 optimize 份固定一档（validate 和封存两份没跑），每题 1 次，评委 `qwen-max`（单评委）。

| | low | high | max |
|---|---|---|---|
| 通过 / 可判轮 | 40/138（29%） | 38/136（28%） | 43/138（31%） |
| 耗时中位 / P90（秒） | 9.7 / 15.1 | 10.5 / 17.2 | 12.6 / 20.2 |
| 作答费（¥） | 2.47 | 2.78 | 3.12 |
| 编造 | 26/133 | 20/131 | 21/133 |
| 实质回答缺失 | 8/99 | 9/98 | 7/99 |
| 无正文（轮） | 6 | 9 | 5 |

两两配对，结果相反的有 22–31 轮，净差 1–4 轮。按这个翻转量，单次跑分的噪声约 ±7 个百分点，小于它的差别分不出来。

通过率低的主要原因是多余追问（判这一项的约 100 轮里约四分之三不过），三档一样。打开 `CJ_LIO_NO_TRAILING_QUESTION` 后用 low 重跑一次：通过 40/138（29%）→ 71/137（52%），多余追问失败 78/101（77%）→ 28/100（28%）；失败转通过 39 轮，通过转失败 8 轮。应当提问的 6 轮失败数仍是 2（换了题）。规划类提示词仍要求结尾提问，题库里几乎没有覆盖。

### 4.2 记忆摘候选（2026-12-09）

45 题（主组 28、现行规则写不进的 17）× 每个候选 3 次。

| 候选 | 主组正确 | 能写成候选 | 另一组正确 | 格式失败 | 3 次全对 / 不稳 | p50 / p95（ms） | 135 次费用（¥） |
|---|---|---|---|---|---|---|---|
| 千问，关（现网） | 46/84 | 30/84 | 37/49 | 43/133 | 20/45 · 15 | 1771 / 2949 | 0.12 |
| DeepSeek，off | 67/84 | 37/84 | 37/51 | 26/135 | 25/45 · 17 | 871 / 1261 | 0.23 |
| DeepSeek，low | 72/84 | 34/84 | 46/51 | 11/135 | 35/45 · 8 | 2141 / 4549 | 0.93 |
| DeepSeek，high | 75/84 | 37/84 | 44/51 | 8/135 | 36/45 · 6 | 2297 / 5541 | 1.03 |
| DeepSeek，max | 73/84 | 37/84 | 45/51 | 10/135 | 34/45 · 8 | 2183 / 6711 | 1.18 |

“能写成候选”要过生产第二道关 `supported_preference`，各候选都卡在 30–37/84。以 high 为例，38 次摘对了但被这道关挡掉（节奏、预算、住宿、兴趣、辣度等槽位的中英文说法）。只换模型，能写成候选的只多 7/84 次（每题 3 次，约 2–3 题）；要明显提高得放宽这道关（R-1b）。

### 4.3 运行器

运行器在 `eval/callsites/`。每个调用点一个适配器，提示词、输入格式和输出校验都从生产代码导入。回答的思考档用 `eval/multiturn` 的 `e5-effort-*` 开关组跑。

已有适配器：
- `memory_extract`（`memory.lio_extract.1`）：
  - 输入：系统提示词是 `model_v2.SYSTEM` 加上 provider 追加的两句（测试会核对 provider 源码里还有这两句）。策略与 `local_lio_memory` 相同：只收 self、只收 long_term、最多 4 条、每条 500 字节。每题恰好一条消息。
  - 格式：用生产的 `model_v2.parse_output` 校验，生产拒收的算格式失败。
  - 两种“对”：一是摘出的槽位集合与标注相同；二是只算能过生产第二道关 `supported_preference` 的条目，槽位集合仍与标注相同。第二种才等于“生产会写成候选”。
  - 剔除的题：生产本地规则能直接认出的题不会送到模型，适配器会剔除。
  - 题目在 `memory_extract_cases.v1.json`。主组正例已由 R 线核对（本地规则认不出、能过第二道关）。
- `pipeline_skeleton`（第 9 行的骨架一半，#2650）：提示词、`skeleton_data`、strict schema、`parse_skeleton` 都从生产导入；与生产请求有三处不同：会话前文用一句旅客原话代替、schema 同时写进系统提示、不含 provider 追加的句子。格式：能过生产 `Skeleton` schema；对：`parse_skeleton` 接受。不查地点是否真实存在。候选可写 `dashscope:off:json_schema`（生产现用的 strict）。40 题在 `pipeline_skeleton_cases.v1.json`。推荐理由措辞那一次调用未覆盖。
- `translation_text`（第 18 行的文本一项，#2650）：`dashscope-mt:off:text` 按产品的 `translation_options` 调 `qwen-mt-flash`，通用模型候选改用一句翻译指令。格式：输出是目标语言且不是原样回显；对：每组 `must` 至少命中一个选项，数字需匹配完整数值，过敏、用药、求助等题不得命中列举的反义表达 `never`。仅查指定词，不能证明语义正确或流畅；语音、图片、朗读未覆盖。40 题在 `translation_text_cases.v1.json`。
- `route`：路由接上模型调用后再加。
- `tool_choice`（`model.tool_turn`，新链路第一步，F-3 #2735）：
  - 输入：生产的新链路 `handle_turn` 在内存端口上跑一轮，取它发给模型的第一个请求（路由、上下文组装都是生产代码），系统提示词再加 provider 在流式工具轮追加的几句（测试核对 provider 源码），工具表是 `lio_harness.tools.TOOLS`，tool_choice auto。不调模型的题（固定回答、程序、旧链路）会被剔除。
  - 判分：第一步只调了该题接受的工具且至少一个，并且调到了该题 `require` 里列的工具（例如推荐地点必须来自 place_search，只查天气不算），或者该题不该调工具时一个都没调，算“对”。格式：每个调用都是表里的工具，参数能过 `tools.parse`；没调用时有正文。另报 `permitted`（调用的工具当前意图允许）、`args_ok`（参数能过）。
  - #3055 的 `grounded_by_group` 按候选分别算 e、b 两组，每题三次都有效才得分，各组门槛均为 90%。工具名命中仍按原口径报告，计入门槛还需正常结束、工具获准且参数有效。直接回答须正常结束，且首个请求已含全部指定事实卡。流式回答只接收同一分支的片段。无效行列在 `invalid_grounded_rows`，留在分母内。
  - 题目在 `tool_choice_cases.v1.json`，44 道，中英混合，城市为上海、北京、成都、西安或未确认。F-3 改名、加工具时，同一个 PR 里改 `expect`。

```bash
# 不联网：打印计划调用数和最坏费用，用假模型把流程跑一遍
python -m eval.callsites memory_extract --candidates dashscope:off deepseek:off deepseek:low
# 真跑：本次上限 --max-cost-cny（≤ ¥100），另有跨次运行的累计账本 --ledger（仓库外的文件），按供应商、调用点分开记账，累计到 ¥100 就停
python -m eval.callsites memory_extract --candidates dashscope:off deepseek:low --real --max-cost-cny 5 \
    --ledger <仓库外路径>/e5-ledger.json --out <仓库外路径>/memory.jsonl
```

候选写成 `供应商:思考档[:输出方式]`：
- DashScope 只评思考关（off）。它的思考档没有对应的预算参数，各档请求体除 `max_tokens` 外完全相同，比较没有意义。
- DeepSeek 可评 off、low、high、max。
- 输出方式是 json_object（默认）或 text。

费用记账的规则：
- 发送前按整个请求的字节数和输出上限估算，包含独立 schema、工具和翻译参数。超时、模型或回执编号不符、未正常结束、用量缺失或非法时记失败，按最坏值计费。账本和每日计数保留到千万分之一元，文本翻译按产品的逐笔进位规则计价。
- 每次发送前检查本次和累计上限。供应商回执能计价且超出该次预留时，即使还有余额也要记足回执金额，标为失败并停止后续调用。结果行保留预留额 `reserved_cny` 和计入账本的 `cost_cny`。异常回执可能导致已发请求实际超出上限。
- 保留原运行器的思考计费口径。思考 token 超过已报输出时补差额，按两者较大值计。

新增调用点的对比，每个候选跑 3 次，报告正确率（3 次全对的比例）、格式失败率、空回答率、p50 和 p95 延迟、费用、题数、运行时间、模型返回的 `model` 和 `system_fingerprint`。

### 4.4 新链路首步选工具（2026-12-11）

[#2735 第 4 项](https://github.com/JTCAO515/G2C/issues/2735) 的真实汇总 `report.json`（SHA-256 `7ecebc2bcd0b096d18b9b9f8b1054655b5f967d07abdc797d4b542f62d037429`）对应 [#3028](https://github.com/JTCAO515/G2C/pull/3028) 的 42 题，每题 3 次，均关思考。费用为运行器记账值。

| 候选 | 正确 | 3 次全对 | 格式失败率 | 空答率 | 请求错误 | 总耗时 p50 / p95（ms） | 费用（¥） |
|---|---|---|---|---|---|---|---|
| dashscope:off:text | 98/126 | 31/42 | 0% | 0% | 0 | 1089 / 3335 | 0.2244 |
| deepseek:off:text | 91/126 | 27/42 | 0% | 0% | 1 | 894 / 2013 | 0.6181 |

请求错误计入正确率分母，格式失败单列。该汇总含一个非空 DeepSeek 响应指纹，只适用于这次工具评测。[#3057](https://github.com/JTCAO515/G2C/pull/3057) 新增两题并调整 m-01 的预期，当前 44 题未复跑。不能沿用旧分数，也未据此判定 [#3055](https://github.com/JTCAO515/G2C/issues/3055) 的新口径达标。

## 5. `deepseek-flash` 换底后要重跑什么

`deepseek-flash` 是别名，背后的模型换过。DeepSeek 发布换代公告，或返回的 `model`、`system_fingerprint` 变了，就重跑用它的调用点。当前靠人工查看，尚无自动换代监测。真实复验须另核授权和预算。

| 调用点 | 重跑什么 | 参照值 | 估计费用 |
|---|---|---|---|
| Lio 回答 | `eval/multiturn` 的 optimize 题集，`e5-effort-low`，开关与线上一致，跑 1 次 | 4.1 的 low 一列；开了收尾追问开关就参照开后的数 | 作答加评委约 ¥8 |
| 新链路首步工具选择 | `eval/callsites/tool_choice_cases.v1.json` 当前 44 题，按 4.3 用现用档位和 4.4 的关思考对照各跑 3 次，记录被剔除的题 | 4.4 仅作历史参考，同版基线待补 | 待估 |
| 记忆摘候选（切到 DeepSeek 之后） | 全部 45 题，现用档位跑 3 次 | 4.2 的所选行 | 约 ¥1 |

复验时固定题集版本、链路、开关、模型、思考档和评委，单列各意图的实际调用、未调用与错误。保留返回的 `model`、`system_fingerprint` 和运行时间。`eval/callsites/core.py` 读取响应指纹，逐行输出名为 `fingerprint`，汇总为 `fingerprints`。多轮执行器的密钥指纹只用于校验凭据。响应指纹缺失或没有同版记录时，换底状态记 UNKNOWN，不能凭别名未变判定未换底。

通过率或正确率比参照值低 5 个百分点以上，或格式失败、无正文明显增多时，先补跑一次（回答题集单次噪声约 ±7 个百分点），两次平均仍低，再把该调用点的各思考档重新对比一遍。

## 清单（测试读取，改代码时同步改这里）

```callsites
id model.tool_turn
id model.tool_turn.0
id model.answer
id model.draft
id model.lio_intake.0
id model.lio_intake.9
id model.lio_discussion.0
id model.lio_discussion.1
id model.lio_exploration.1
id model.lio_tasks.1
id lio.tasks.0
id model.runtime_reflection.0
id model.runtime_reflection.1
id model.simulator_actor.0
id model.simulator_actor.1
id model.needs_preview
id model.needs_preview.0
id memory.lio_extract.0
id memory.lio_extract.1
id memory.history-extract.1
id memory.accepted-decision.1
id lio.reminder_text.1
ignore model.json 文件名（deploy/entrypoint.py），不是出口
ignore lio.2 消息协议版本，不是出口
ignore memory.2 记忆系统 2.0 元数据版本常量（backend/cj_api/lio_memory_v2.py），不是出口
direct backend/cj_api/lio_roadbook.py
direct backend/cj_api/lio_menu.py
direct backend/cj_api/lio_reminder_text.py
direct backend/cj_api/translation.py
direct backend/cj_api/visual_qwen4_adapter.py
direct backend/agent/cj_agent/provider.py
direct eval/lio_entry_judge.py
direct eval/multiturn/judge.py
direct eval/callsites/core.py
direct eval/kb_gold_440/evaluator.py
direct eval/qwen4_live_benchmark.py
```
