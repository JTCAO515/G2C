# Lio 模型调用点与选型（#2650，构建 100 E-5）

本文是调用点 × 模型的定稿表。第 1、2、3 节是现状（代码核对，main 33339e13a）。第 4 节的对比结果由评测运行器跑出后填入。第 5 节是 `deepseek-flash` 换底后的重跑办法。方案和费用估算在 `coord/notes/b100-e5-plan.md`。

`backend/tests/test_lio_callsites_inventory.py` 会扫描代码里的注册出口和直连模型的文件，与文末的 `callsites` 清单比对。代码里新增或删掉一个调用点而本文没跟着改，测试就会失败。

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

| # | 调用点 | 注册出口 | 现用模型 / 思考 | 输出格式要求 | 开关 | 构建 100 去向 |
|---|---|---|---|---|---|---|
| 1 | Lio 回答（工具轮，最多 8 轮） | `model.tool_turn` | STREAM@2 名单内：DeepSeek Flash，low/max；其余：千问，关 | STREAM@1/@2 是自由文本加原生工具调用；默认档是 strict 函数 `m4_tool_turn_v2` | 默认开 | 新链路 `purpose=answer` |
| 2 | 全国意图收集 | `model.lio_intake.9` | 千问，关 | json_schema strict `lio_optional_planning_v8` | 全国规划名单；`CJ_LIO_SKIP_INTAKE*` 可用代码替代 | 由规则加 `route` 取代；行程类保留到 P4 |
| 3 | 旧北京版意图收集 | `model.answer`（步骤 `model.lio_intake.0`） | 千问，关 | json_object | 非全国规划时 | 清退，不评 |
| 4 | 讨论与讨论预览 | `model.answer`（步骤 `model.lio_discussion.0`） | 千问，关 | 有天数时 json_schema strict `LIO_discussion_preview_1`；否则 json_object | 意图收集判为讨论时 | P4 |
| 5 | 任务理解（大类判断） | `model.lio_tasks.1` | 千问，关 | json_schema strict `LIO-tasks.1` | `CJ_LIO_TASKS=1`，默认关 | 被 `route` 取代，不评 |
| 6 | 探索理解 | `model.lio_exploration.1` | 千问，关 | json_schema strict | `CJ_LIO_EXPLORATION_ENABLED` 且协议 V4 | P4 |
| 7 | 探索回复（含点餐建议） | `model.lio_exploration.1` | 千问，关 | json_schema strict | 同上 | P4 |
| 8 | 行程管线：计划理解 | `model.lio_exploration.1` | 千问，关 | json_schema strict（2 倍 max_tokens） | 行程管线 | P4 |
| 9 | 行程管线：骨架、推荐理由 | `model.lio_exploration.1` | 千问，关 | json_schema strict；每份计划最多 6 次 | 行程管线 | P4 |
| 10 | 行程草案 | `model.draft` | 千问，关 | json_schema strict（分组草案）；旧路径 json_object | `creation_intent=consider_trip` | P4 |
| 11 | 记忆摘候选 | `memory.lio_extract.1` | 千问，关 | json_object `MEMORY-EXTRACT@2` | Demo 名单、同意、`CJ_LIO_MEMORY_EXTRACT_GATE` | R-1b 重写提示词，调用点保留 |
| 12 | 局部修改提案 | `model.draft` | 千问，关 | json_object | 需配置 edit_publisher | P4，不评 |
| 13 | 运行时反思 | `model.runtime_reflection.1` | 千问，关 | json_object | 只在评测宿主 | 评测用，不评 |
| 14 | 模拟用户 | `model.simulator_actor.1` | 千问，关 | json_object | 只在评测宿主 | 评测用，不评 |
| 15 | 路书（直连） | — `lio_roadbook.py` | `qwen3.8-flash`，关 | json_object | `CJ_ROADBOOK_INTERNAL_SUBJECTS_JSON` | 插件，不重选 |
| 16 | 点餐解释（直连） | — `lio_menu.py` | `qwen3.8-flash` 加 `qwen-vl-ocr` | json_object | `CJ_MENU_INTERNAL_SUBJECTS_JSON` | 插件，不重选 |
| 17 | 翻译（直连） | — `translation.py` | `qwen-mt-flash`、`qwen3-asr-flash`、`qwen-vl-ocr`、`qwen3-tts-flash` | 文本或音频 | `CJ_TRANSLATION_INTERNAL_SUBJECTS_JSON` | 插件，不重选 |
| 18 | 入境事实裁判（直连，评测） | — `eval/lio_entry_judge.py` | `qwen3.8-flash` | json | 只在评测 | 评测用 |
| 19 | 调用点对比运行器（直连，评测） | — `eval/callsites/core.py` | 按候选配置 | 同被评的调用点 | 只在显式 `--real --max-cost-cny` 时发出 | 评测用（本票） |

另外三种情况：
- 只接假模型、不上线的出口：`model.needs_preview`（`local_needs_preview.py`）。
- 登记了但没人调用：`model.lio_intake.1`、`model.lio_intake.2`、`model.lio_intake.3`、`model.lio_intake.4`、`model.lio_intake.5`、`model.lio_intake.6`、`model.lio_intake.7`、`model.lio_intake.8`。
- 新链路（M 骨架 #2698）只有两个用途：`ModelRequest.purpose` 为 `answer` 和 `route`。`route` 接入后在本表加一行。

## 3. 票里点名、但不调模型的环节

| 环节 | 现状 |
|---|---|
| 安全复查 | 纯规则（`backend/message/cj_message/lio_safety.py`），不调模型 |
| 行程回顾 | 只在 iOS 端实现，服务端没有模型调用 |
| 记忆指令识别 | R 线方案里是规则（`lio_memory_commands.py`）；拿不准时才交给 `route` 兜底，不单设调用点 |
| “其他”类冲突判断 | 现在没有代码；R-1 新增时在本表加一行并补题 |

## 4. 对比结果

运行器在 `eval/callsites/`，每个调用点一个适配器，提示词、输入格式和输出校验都从生产代码导入。已有的适配器：
- `memory_extract`（`memory.lio_extract.1`）：提示词用 `model_v2.SYSTEM`，策略与生产相同（只收 self、4 条、500 字节），输出用生产的 `model_v2.parse_output` 校验，按摘出的槽位集合判对错。题目在 `memory_extract_cases.v1.json`，共 28 题，是初稿，真跑前请 R 线核对标注。
- `route`：等 M 骨架 #2698 合并后加。

```bash
# 不联网：打印计划调用数和最坏费用，用假模型把流程跑一遍
python -m eval.callsites memory_extract --candidates dashscope:off deepseek:off deepseek:low
# 真跑：必须给费用上限（≤ ¥100），到上限前停；密钥只从 CJ_MODEL_API_KEY / CJ_DEEPSEEK_API_KEY 读
python -m eval.callsites memory_extract --candidates dashscope:off deepseek:low --real --max-cost-cny 5 --out <仓库外路径>
```

候选写成 `供应商:思考档[:输出方式]`：供应商是 dashscope 或 deepseek；思考档是 off、low、high 或 max；输出方式是 json_object（默认）或 text。

（结果待填。）每个要定的调用点用同一套题，在每个候选配置上跑 3 次，报告以下指标：
- 正确率（3 次全对的比例）
- 格式失败率
- 空回答率
- 延迟 p50 和 p95
- 每次费用

另附题数、运行时间、模型返回的 `model` 和 `system_fingerprint`。定档后，按意图写的思考档落到意图表 #2652。

## 5. `deepseek-flash` 换底后要重跑什么

（随第 4 节一起定稿。）思路：每个选了 DeepSeek 的调用点固定 30 道哨兵题，`answer` 每个意图再加 10 题。模型返回的 `system_fingerprint` 一变就重跑，平时每周跑一次。正确率掉超过 5 个百分点，或格式失败率、空回答率上升，就对该调用点全量重跑，重新定档。

## 清单（测试读取，改代码时同步改这里）

```callsites
exit model.tool_turn
exit model.answer
exit model.draft
exit model.lio_intake.1
exit model.lio_intake.2
exit model.lio_intake.3
exit model.lio_intake.4
exit model.lio_intake.5
exit model.lio_intake.6
exit model.lio_intake.7
exit model.lio_intake.8
exit model.lio_intake.9
exit model.lio_exploration.1
exit model.lio_tasks.1
exit model.runtime_reflection.1
exit model.simulator_actor.1
exit model.needs_preview
exit memory.lio_extract.1
direct backend/cj_api/lio_roadbook.py
direct backend/cj_api/lio_menu.py
direct backend/cj_api/translation.py
direct backend/agent/cj_agent/provider.py
direct eval/lio_entry_judge.py
direct eval/callsites/core.py
```
