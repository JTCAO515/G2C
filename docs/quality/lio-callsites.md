# Lio 模型调用点与选型（#2650，构建 100 E-5）

本文是调用点 × 模型的定稿表。第 0 节是定稿结论；第 1、2、3 节是现状；第 4 节是对比结果；第 5 节是 `deepseek-flash` 换底后的重跑办法。方案和费用估算在 `coord/notes/b100-e5-plan.md`。

现状部分最初按 main 33339e13a 核对。2026-12-10 在 a9451bcd0 上补核了新链路、思考档和回答提示词开关；出口与直连清单由下面的测试核对，其余各行细节未逐行重核。

`backend/tests/test_lio_callsites_inventory.py` 会扫描 backend、deploy、eval 下的非测试代码，与文末的 `callsites` 清单双向比对。扫描内容：
- 所有出口 id 和步骤名的字符串常量，形如 `model.*`、`memory.*`、`lio.*`；
- 同时出现模型主机地址或 openai 客户端、以及 HTTP 客户端的模块。

这样，新加一个出口、新加一个有固定步骤名的调用、或新加一个直连模块，都会让测试失败。测试防不住两种情况：在已有出口下用 f-string 拼出步骤名，以及完全不出现主机地址的调用。新增这两种调用时要手动在本表加一行，审查时也要查。`lab/`（TS）、`spikes/`、`perf/`、`scripts/` 不在扫描范围：它们是实验、压测和夹具，不是产品链路。其中 `lab/lib/decision/classifiers.ts` 可以作为大类判断的对照。

## 0. 定稿（2026-12-10）

“定稿”指模型和思考档怎么选，不等于已经上线。只有记忆摘候选做过跨模型对比；回答只比了 DeepSeek Flash 的三个思考档（模型沿用此前的选择，见 #2299、#2439）。其余按现状保留，本票没有评测数据支持换。

| 调用点（第 2 节编号） | 现用 | 定稿 | 依据 | 状态与前提 |
|---|---|---|---|---|
| Lio 回答（1，新链路 `answer`） | 名单内账号 DeepSeek Flash，low；其余千问，关 | **维持**：DeepSeek Flash，low | 4.1：low、high、max 三档没有可信差异，high、max 更慢更贵 | 现状即定稿，不改配置。意图表 `intents.2` 每一行都是 low，不改 |
| 记忆摘候选（11） | 千问，关 | **建议改** DeepSeek Flash，high | 4.2：主组正确、格式失败、3 次全对三项都是最好；与 low、max 差距小。off 能写成候选的次数相同且更快更便宜，但主组正确少 8 次、格式失败多 18 次。这一步在回答之后异步执行，延迟不影响旅客 | **未实现，生产仍是千问。** 见下面的前提 |
| 轻量分类（新链路 `route`） | 不调模型 | 不定 | 没有评测 | 路由接口留了 `classify` 端口，worker 里没有接，现在全靠规则 |
| 意图收集、讨论、探索、行程管线、行程草案、局部修改（2、4、6–10、12） | 千问，关 | 维持，P4 重做时用同一套办法再定 | 没有评测 | DeepSeek 路径不支持 strict schema 和 `response_format`，换模型要改代码 |
| 旧北京版意图收集、任务理解（3、5） | 千问，关 | 清退，不评 | 被规则和 `route` 取代 | 随旧链路清退 |
| 评测内部（13、14、19–21）、M3 后台记忆（15） | 各自现状 | 不评 | 不在旅客链路上 | — |
| 路书、点餐、翻译（16–18） | 各自现状 | 不重选 | 插件，不属于 Lio 主链路 | — |

记忆摘候选要落地，先要：

1. 让 `memory.lio_extract.1` 能走 DeepSeek 的代码：现在只有回答的流式档发给 DeepSeek，且 DeepSeek 路径拒绝 `response_format`。
2. JT 确认：记忆摘取内容发给 DeepSeek 超出现有授权范围（`docs/authorizations/M4.md` 第 20 条只覆盖回答轮，记忆等结构化调用仍用千问），`docs/privacy/outbound-dataflow.md` 和隐私政策要同步。
3. R-1b 改过提示词后，用同一套题重跑一次再切。

两个和回答有关的事项：

- 定向 max（`CJ_LIO_TARGETED_MAX`）：本次是整轮评测固定一档，没有单独评这个开关，维持现状。新链路打开 `CJ_LIO_HARNESS_EFFORT` 后，意图表写明的 low 会盖过定向 max，开之前要知道这一点。
- 收尾追问（`CJ_LIO_NO_TRAILING_QUESTION`，#2975）：换思考档解决不了“答完再追问”，改提示词可以（4.1）。开关默认关；香港打开另有执行单（工具见 #2977），以读回为准。打开时冒烟看“保存偏好”和“支付 pending”两类问法：评测里前者有 1 例只回 “Got it”，像是已经记住。

## 1. 总规则：谁决定用哪个模型

- 供应商由 `CJ_MODEL_PROVIDER` 决定（`dashscope` 或 `deepseek`，不设即 `dashscope`），安装在 `backend/cj_api/real_services.py`。
- 设为 `deepseek` 时，只有档位是 `MODEL-TOOL-TURN-STREAM@2` 的调用交给 DeepSeek Flash，其余仍走千问 `qwen3.8-flash`（`backend/agent/cj_agent/provider.py` 的 `supplier_for`、`invoke`）。STREAM@2 只给名单内账号，香港的名单是 assembly 加 demo 账号。
- DeepSeek 路径拒绝 `response_format`、强制 `tool_choice` 和 strict 函数。所以要把结构化调用搬到 DeepSeek，得改代码，不能只改开关。
- 思考档：
  - 千问固定 `enable_thinking=False`。
  - DeepSeek 默认 `reasoning_effort=low`。`CJ_LIO_TARGETED_MAX=1` 时，入境、跨境、支付、多轮推理、改行程几类问题的前两次调用用 `max`；空回答或被截断时降到 low 重答一次（`backend/agent/cj_agent/lio_thinking.py`）。
- 记账单价在 `backend/usage/cj_usage/authorization_budget.py`，单位是每百万 token：

  | 模型 | 输入 | 输出 |
  |---|---|---|
  | `qwen3.8-flash` | ¥0.8 | ¥2.7 |
  | `deepseek-flash` | ¥2 | ¥8（高峰价，不计缓存折扣） |

## 2. 调用点

“输入”一栏写的是系统提示词的来源，以及用户侧送进模型的内容。提示词常量都在所列文件里。

| # | 调用点 | 出口（步骤） | 输入 | 输出格式要求 | 现用模型 / 思考 | 开关 | 构建 100 去向 |
|---|---|---|---|---|---|---|---|
| 1 | Lio 回答（工具轮，最多 8 轮） | `model.tool_turn`（`model.tool_turn.<轮次>`，用 f-string 拼出） | 系统：`real_services.TOOL_SYSTEM`，再加 `lio_prompt.render` 或 `lio_context.answer_prompt`，以及场景、记忆状态、任务指引、事实块、路线事实；provider 末尾另追加几句。用户侧：历史消息、本轮原话、工具结果。工具：national/native 工具表，一次 RUN 最多 8 次工具调用。探索里的实用问答用 `local_lio_exploration.PRACTICAL_SYSTEM` | STREAM@1/@2：自由文本加原生工具调用（auto，最后一轮 none）；默认档：strict 函数 `m4_tool_turn_v2`，返回 `{answer:{zh,en}}` 或 `{calls}` | `CJ_MODEL_PROVIDER=deepseek` 且账号在 STREAM@2 名单时：DeepSeek Flash，low（定向类问题 max）；其余：千问，关 | 默认开 | 新链路 `purpose=answer` |
| 2 | 全国意图收集 | `model.lio_intake.9`（`model.lio_intake.0`） | 系统：`local_lio_national.intake_prompt`，即 `answer_prompt` 加 `lio_intake_optional_schema.SYSTEM`。用户侧：记忆、带编号的原话、引用上下文 | json_schema strict `lio_optional_planning_v8` | 千问，关 | 全国规划名单；`CJ_LIO_SKIP_INTAKE*` 可用代码替代 | 由规则加 `route` 取代；行程类保留到 P4 |
| 3 | 旧北京版意图收集 | `model.answer`（`model.lio_intake.0`） | 系统：`local_lio_planning.SYSTEM` 加当天日期。用户侧：原话 | json_object | 千问，关 | 非全国规划时 | 清退，不评 |
| 4 | 讨论与讨论预览 | `model.answer`（`model.lio_discussion.0`） | 系统：`answer_prompt` 加 `local_lio_planning.DISCUSSION_PROMPT`，再加按天数拼的段落。用户侧：原话，有记忆时带记忆 | 有天数：json_schema strict `LIO_discussion_preview_1`；否则 json_object `{"answer"}` | 千问，关 | 意图收集判为讨论或只读计划时 | P4 |
| 5 | 任务理解（大类判断） | `model.lio_tasks.1`（`lio.tasks.0`） | 系统：`lio_tasks.SYSTEM`。用户侧：原话，加各场景包流程的 JSON | json_schema strict（profile `LIO-tasks.1`，发出时 schema 名为 `LIO_tasks_1`） | 千问，关 | `CJ_LIO_TASKS=1`，默认关 | 被 `route` 取代，不评 |
| 6 | 探索理解 | `model.lio_exploration.1`（`model.lio4.LIO-exploration-understanding.1`） | 系统：`local_lio_exploration.UNDERSTANDING_SYSTEM`。用户侧：对话档案 JSON、记忆 | json_schema strict | 千问，关 | `CJ_LIO_EXPLORATION_ENABLED` 且协议 V4 | P4 |
| 7 | 探索回复（含点餐建议） | `model.lio_exploration.1`（`…response.1`） | 系统：`RESPONSE_SYSTEM`；点餐建议用 `_FOOD_PROMPT`。用户侧：理解结果和档案 | json_schema strict | 千问，关 | 同上 | P4 |
| 8 | 行程管线：计划理解 | `model.lio_exploration.1`（`…plan-understanding.1`） | 系统：`lio_pipeline_model.PLAN_UNDERSTANDING_SYSTEM`。用户侧：原话、档案 | json_schema strict（2 倍 max_tokens） | 千问，关 | 行程管线 | P4 |
| 9 | 行程管线：骨架、推荐理由 | `model.lio_exploration.1`（`lio4.pipeline.<n>`） | 系统：`SKELETON_SYSTEM`、`WORDING_SYSTEM`。用户侧：计划理解结果、候选地点 | json_schema strict；每份计划最多 6 次 | 千问，关 | 行程管线 | P4 |
| 10 | 行程草案 | `model.draft` | 系统：分组草案用 `GroupedDraftInput` 的提示词，旧路径用 `cj_agent.draft.DRAFT_SYSTEM`。用户侧：需求与对话 | 分组草案：json_schema strict；旧路径：json_object | 千问，关 | `creation_intent=consider_trip` | P4 |
| 11 | 记忆摘候选 | `memory.lio_extract.1`（`memory.lio_extract.0`） | 系统：`cj_memory_jobs.model_v2.SYSTEM`。用户侧：`MEMORY-EXTRACT-DATA@2` JSON，含本轮消息的不透明引用和原文、偏好槽位，限 4 条、500 字节 | json_object `MEMORY-EXTRACT@2`，由 `model_v2.parse_output` 校验 | 千问，关 | Demo 名单、同意、`CJ_LIO_MEMORY_EXTRACT_GATE` | R-1b 重写提示词，调用点保留 |
| 12 | 局部修改提案 | `model.draft` | 系统：`cj_agent.scoped_edit` 的提示词。用户侧：行程和修改要求 | json_object | 千问，关 | 需配置 edit_publisher | P4，不评 |
| 13 | 运行时反思 | `model.runtime_reflection.1`（`model.runtime_reflection.0`） | 系统：`runtime_adapter` 的 `REFLECTION_SYSTEM` | json_object | 千问，关 | 只在评测宿主 | 评测用，不评 |
| 14 | 模拟用户 | `model.simulator_actor.1`（`model.simulator_actor.0`） | 系统：固定提示词（`runtime_actor.SYSTEM_SHA256` 锁定） | json_object，`max_tokens` ≤ 1024 | 千问，关 | 只在评测宿主 | 评测用，不评 |
| 15 | M3 后台记忆任务：历史摘取、确认决定 | `memory.history-extract.1`、`memory.accepted-decision.1` | 系统：`model_v2.SYSTEM`。用户侧：历史消息 JSON | json_object | 千问，关 | 只在本地后台宿主（`cj_api.local_background`），生产 worker 没装 | 不评 |
| 16 | 路书（直连） | — `lio_roadbook.py` | 系统：`RULES`。用户侧：行程与地点数据 | json_object | `qwen3.8-flash`，关 | `CJ_ROADBOOK_INTERNAL_SUBJECTS_JSON` | 插件，不重选 |
| 17 | 点餐解释（直连） | — `lio_menu.py` | 系统：`RULES`。用户侧：菜单 OCR 文本（OCR 用 `qwen-vl-ocr`） | json_object | `qwen3.8-flash` | `CJ_MENU_INTERNAL_SUBJECTS_JSON` | 插件，不重选 |
| 18 | 翻译（直连） | — `translation.py` | 文本、语音或图片 | 文本或音频 | `qwen-mt-flash`、`qwen3-asr-flash`、`qwen-vl-ocr`、`qwen3-tts-flash` | `CJ_TRANSLATION_INTERNAL_SUBJECTS_JSON` | 插件，不重选 |
| 19 | 入境事实裁判（直连，评测） | — `eval/lio_entry_judge.py` | 回答原文加该国政策 | json | `claude-opus-5-5`、`gpt-6.2-sol`（境外，只送合成账号回答） | 只在评测 | 评测用 |
| 20 | 多轮回归集评委（直连，评测，#2647） | — `eval/multiturn/judge.py` | 本会话之前各轮、资料、系统状态、本轮问答 | json，逐条 pass/fail | `qwen-max`（DashScope） | 只在评测 | 评测用 |
| 21 | 调用点对比运行器（直连，评测） | — `eval/callsites/core.py` | 与被评调用点相同（从生产代码导入） | 与被评调用点相同 | 按候选配置 | 只在显式 `--real --max-cost-cny` 时发出 | 评测用（本票） |

另外三种情况：
- 只接假模型、不上线的出口：`model.needs_preview`（步骤 `model.needs_preview.0`，在 `local_needs_preview.py`）；`eval/smoke.py` 的 `model.tool_turn.0` 是冒烟夹具。
- 登记了但没人调用的 `model.lio_intake.1` 到 `model.lio_intake.8`，已在 #2657 清退第 0 批（PR-C）删除注册和分支；schema 模块仍被第 9 代使用，保留。
- 新链路（`cj_api.lio_harness`，`CJ_LIO_HARNESS` 默认关，只对名单账号生效）已合并。回答走第 1 行的同一个出口；`ModelRequest.purpose` 的 `route` 还没有发出过调用（`classify` 端口未接），接上时在本表加一行并补题。意图指定的思考档只在 `CJ_LIO_HARNESS_EFFORT=1` 时传给模型。

## 3. 票里点名、但不调模型的环节

| 环节 | 现状 |
|---|---|
| 安全复查 | 纯规则（`backend/message/cj_message/lio_safety.py`），不调模型 |
| 行程回顾 | 只在 iOS 端实现，服务端没有模型调用 |
| 记忆指令识别 | 方案是规则识别，拿不准时交给 `route` 兜底，不单设调用点。新链路的 `memory_intent` 端口在 worker 里还没有接 |
| “其他”类冲突判断 | 现在没有代码；R-1 新增时在本表加一行并补题 |

## 4. 对比结果

价格按第 1 节记账单价。两组结果的原始文件在仓库外，这里只留结论。评测没有留存 `system_fingerprint`。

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
- `route`：路由接上模型调用后再加。
- `tool_choice`（`model.tool_turn`，新链路第一步，F-3 #2735）：
  - 输入：生产的新链路 `handle_turn` 在内存端口上跑一轮，取它发给模型的第一个请求（路由、上下文组装都是生产代码），系统提示词再加 provider 在流式工具轮追加的几句（测试核对 provider 源码），工具表是 `lio_harness.tools.TOOLS`，tool_choice auto。不调模型的题（固定回答、程序、旧链路）会被剔除。
  - 判分：第一步只调了该题接受的工具且至少一个，并且调到了该题 `require` 里列的工具（例如推荐地点必须来自 place_search，只查天气不算），或者该题不该调工具时一个都没调，算“对”。格式：每个调用都是表里的工具，参数能过 `tools.parse`；没调用时有正文。另报 `permitted`（调用的工具当前意图允许）、`args_ok`（参数能过）。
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
- 调用失败、超时、或没有返回 usage 时，按发出前的最坏值记账。
- 思考 token 多于输出 token 时，按两者之和记。

新增调用点的对比，每个候选跑 3 次，报告正确率（3 次全对的比例）、格式失败率、空回答率、p50 和 p95 延迟、费用、题数、运行时间、模型返回的 `model` 和 `system_fingerprint`。

## 5. `deepseek-flash` 换底后要重跑什么

`deepseek-flash` 是别名，背后的模型换过。DeepSeek 发布换代公告，或返回的 `model`、`system_fingerprint` 变了，就重跑用它的调用点。目前没有自动监测，靠人工查看；真跑要花钱，按已批准的额度执行，超出先问 JT。

| 调用点 | 重跑什么 | 参照值 | 估计费用 |
|---|---|---|---|
| Lio 回答 | `eval/multiturn` 的 optimize 题集，`e5-effort-low`，开关与线上一致，跑 1 次 | 4.1 的 low 一列；开了收尾追问开关就参照开后的数 | 作答加评委约 ¥8 |
| 记忆摘候选（切到 DeepSeek 之后） | 全部 45 题，现用档位跑 3 次 | 4.2 的所选行 | 约 ¥1 |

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
ignore model.json 文件名（deploy/entrypoint.py），不是出口
ignore lio.2 消息协议版本，不是出口
direct backend/cj_api/lio_roadbook.py
direct backend/cj_api/lio_menu.py
direct backend/cj_api/translation.py
direct backend/agent/cj_agent/provider.py
direct eval/lio_entry_judge.py
direct eval/multiturn/judge.py
direct eval/callsites/core.py
```
