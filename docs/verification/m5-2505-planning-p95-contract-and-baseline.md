# M5 Lio 规划类首段正文延迟 L0 口径契约、零费用 v4 压测基线与 L2 现网评分规程（Issue #2505）

- **关联 Issue**：`#2505`（M5 公开发售准备 · 性能；统一承接合并 `#2467` 与 `#2632`）
- **基准提交**：`main @ 844f5c0aa`（Build 109 v4 双轨规划与 `/v2/turns` SSE 架构）
- **合约版本**：`M5-2505-planning-latency-L0.1`
- **费用与生产红线声明**：本报告全部本地实测均运行于本地真实 `DualTrackPlanner` + `V4ExecutionBridge` + `V4TurnEngine` + `TurnTelemetryTracker` 与受计量门控的 Tier 2 可控延迟 stub，**外部 LLM / 高德 / 云端 API 费用 `$0.00`、`network_calls = 0`**；未触碰香港生产机 `47.83.147.176`，未 bump Build 109，未修改 `S27.16` 46 个锁定 pin 文件。
- **核心交付入口**：
  - 零费用压测与现网 L2 评分器：`scripts/m5_planning_latency_benchmark.py`（支持 `--mode local-v4` 与 `--mode evaluate-jsonl`）
  - 回归单测套件：`backend/cj_api/tests/test_m5_2505_planning_latency.py`
  - 现网计时补漏回归：`backend/agent/tests/test_run_timing.py`
- **关票边界提醒**：本 PR 完成 **[L0] 权威口径契约固化、真实计时缺口最小修复、零费用确定性 v4 基准压测门禁与现网 L2 一命令评分器**，使用 `Refs #2505`（**不关闭 `#2505`**）。关闭 `#2505` 仍需在香港部署 Build 109 后采集 `n >= 10` 条连续真实规划样本并用 `--mode evaluate-jsonl` 出具 L2 `#32` 达标证据。

---

## 一、现状排查与最小化、向后兼容的真实计时修复

对照 `#2505` / `#2467` / `#2632` 逐行核查 `backend/cj_api/lio_v4_telemetry.py`、`backend/cj_api/lio_v4_planner.py`、`backend/cj_api/lio_v4/execution_bridge.py` 与 `backend/agent/cj_agent/run_timing.py` 后，确认 v4 既有的 `TurnTelemetryTracker` 已严格遵守 `status`/`progress`/`skeleton`/`clarify`/`help`/`tombstone`/`thinking` 绝不污染 `t_useful_ms` / `t_text_ms` 的铁律，但存在 4 处真实口径缺口，已在本次 PR 中做最小化向后兼容修复（零破坏既有 132 项单测与 CI AST 零旧链门禁）：

| # | 文件位置 | 排查发现的真实计时缺口 | 最小化向后兼容修复 |
|---|---|---|---|
| **1** | `backend/cj_api/lio_v4_telemetry.py` | `TurnTelemetryTracker` / `TurnTelemetryRecord` 未单独记录 `picked_up_mono_ns` / `queue_ms` 与 `t_first_progress_ms`；且在调用中期/延迟 `finalize()` 后会提前冻结 `_t_complete_ms`，导致后续真实 `record_event('end')` 被忽略、出现 `t_complete_ms < t_useful_ms` 倒挂。 | 在 `TurnTelemetryRecord` 尾部增加可选默认字段 `picked_up_mono_ns`、`queue_ms`、`t_first_progress_ms`（并同步输出至 `to_dict()`）；新增幂等 `mark_picked_up()`（首取件生效并自动同步 `queue` 段且不重复叠加）；`status`/`progress` 记录 `t_first_progress_ms`（严禁触碰 `t_useful_ms`/`t_text_ms`）；引入 `_terminal_recorded` 与 `finalize(..., close_terminal=True)`，彻底消除 `t_complete_ms < t_useful_ms` 倒挂。 |
| **2** | `backend/cj_api/lio_v4_planner.py` | `DualTrackPlanner.plan()` 与 `execute_and_emit_to_turn()` 未在取件入口标记 `mark_picked_up()`；且 `execute_and_emit_to_turn()` 内部调用 `plan(..., _defer_telemetry_emit=True)` 时过早调用 `finalize()` 冻结了 `t_complete_ms`，导致全部 `execute_and_emit_to_turn()` 样本 `complete_ms < t_useful_ms`。 | 在 `plan()` 与 `execute_and_emit_to_turn()`（发 `status` 之前）补记 `if tracker.picked_up_mono_ns is None: tracker.mark_picked_up()`；在 `_defer_telemetry_emit=True` 路径传 `close_terminal=False`，确保严格单调序 `accepted_at <= picked_up_at <= first_progress_at <= first_text_at <= completed_at`。 |
| **3** | `backend/cj_api/lio_v4/execution_bridge.py` | `V4ExecutionBridge.execute_plan_for_turn()` / `create_and_execute_plan_turn()` 无法接收 API 受理时刻的 `accept_mono_ns` 以计量 `accepted_at -> picked_up_at` 排队耗时，且回放快照未投影 `queue_ms`。 | 增加向后兼容可选参数 `accept_mono_ns: int | None = None` 透传至 `TurnLatencyTracker` 并调用 `mark_picked_up()`；在 `_outcome_from_authorized_snapshot()` 投影 `queue_ms=snap.timing.queue_wait_ms`。 |
| **4** | `backend/agent/cj_agent/run_timing.py` | **承接 `#2467` 审查遗留**：`RunTiming.observe()` 仅识别 `lio_tool:`，未将 v4 规划进度事件 `lio_progress.1:` 计入 `LIO_TIMING` 的 `first_progress_ms`。 | 将 `PROGRESS_EFFECT_PREFIXES` 扩展为 `(TOOL_EFFECT, 'lio_progress.1:')`，仅调用 `self._mark('first_progress')`、绝不触碰 `first_text`，并补全 `backend/agent/tests/test_run_timing.py` 回归单测。 |

> **附注（`#2632` 关联说明）**：Build 109 v4 主链路通过 `GET /v2/turns/{turn_id}/events` SSE 零缓冲推送替代旧版 `GET /v4/lio/timeline/status` 400ms 高频轮询，同时保留既有 `deploy/hk/access_log.py` 采样与 `quiet_summary` 机制，上线后可一并核验整日访问日志体积 `< 16 MiB`。

---

## 二、[L0] 权威规划类延迟样本口径契约（`M5-2505-planning-latency-L0.1`）

### 2.1 起止事件与单调时钟顺序（铁律）

所有规划类样本必须满足单调非递减事件链（服务端优先使用 `time.monotonic_ns()`，现网 `LIO_TIMING` 通过 `LIO_TIMING_ACCEPTED` + `LIO_TIMING` 关联回算）：

```text
accepted_at (t = 0)
  └──► picked_up_at         ⇒ queue_ms          = picked_up_at - accepted_at          (必须 >= 0)
        └──► first_progress_at ⇒ first_progress_ms = first_progress_at - accepted_at  (进度行，严禁计入首段正文!)
              └──► first_text_at   ⇒ t_useful_ms       = first_text_at - accepted_at  (权威主指标，含排队，门禁 p95 <= 15,000 ms)
                    └──► completed_at  ⇒ complete_ms       = completed_at - accepted_at
```

- **进度行排除铁律**：`status`、`progress`、`skeleton`、`clarify`、`help`、`tombstone`、`thinking`、`lio_tool:`、`lio_progress.1:`，以及空白预览、多语占位文案（如 `正在查询…` / `正在思考…` / `Checking the details...`）或含隐藏思维链标记（`<think>`、`reasoning_content` 等）的帧，**一律不得计入 `first_text_at` / `t_useful_ms`**。若输入日志的 `first_text_event_kind` / `first_text_source` / `first_text_preview` 触犯上述规则，评分器强制拒收并归入 `missing_metric`。
- **反操纵与 HK 日志拼接护栏（L0 强校验）**：
  - **孤儿受理不丢弃**：HK `/lio-log` 中未被任何 `LIO_TIMING` 匹配的 `LIO_TIMING_ACCEPTED`（如 worker 崩溃/丢单/卡 `waiting`）强制计入 `missing_metric`（`UNMATCHED_ACCEPTED_NO_WORKER_RUN`）并保留于完整分母 `+inf` 尾部；
  - **幂等去重与冲突 fail-closed**：支持按 `sample_id` / `request_id` / `(message_key, run_id)` 幂等去重完全一致的重复行（记 `duplicate_lines_deduped`，防止用 1 条快速样本重复 10 次虚增 `n >= 10`）；若同 ID 重复行存在指标/状态冲突，强制 fail-closed 归入 `missing_metric`（`CONFLICTING_DUPLICATE_SAMPLE`）；
  - **乱序最早期 `min` 与时间稳定排序**：重复 `LIO_TIMING_ACCEPTED` 一律取 `min(accepted_ms)` 保留最早受理时刻，拼接后的 HK 样本按 `(accepted_ms or picked_up_ms, picked_up_ms, run_id)` 稳定排序后再计算 `max_consecutive_valid`；
  - **损坏 `LIO_TIMING*` 行不静默忽略**：`G2C-HK-lio-log.1` 包装内首 token 为 `LIO_TIMING` 或 `LIO_TIMING_ACCEPTED` 但截断/含负偏移/不满足正则的行一律归 `missing_metric`（`MALFORMED_LIO_TIMING_LINE`），仅非计时 `LIO_*` 行归 `ignored_non_timing`；
  - **`clock_origin` 白名单与全链单调序**：仅接受 `accepted_at` 族或带 `queue_ms >= 0` 的 `picked_up*` 族（并对 `picked_up*` 同步叠加 `queue_ms` 至 `first_progress_ms` / `first_text_ms` / `complete_ms`），拒绝 `started_at`/`client_mono` 等非权威时钟源；强制校验 `0 <= queue_ms <= first_progress_ms`、`queue_ms <= t_useful_ms <= complete_ms`，以及 HK `LIO_TIMING` 内部 `started_ms <= first_progress_ms <= first_text_ms <= terminal_ms`；`status=exception` 归 `failed`，非空且非 `-` 的异常 `terminal`（如 `unknown`）拒判 `valid`。
- **样本意图范围**：仅统计规划类样本（`planning` / `tier1_plan` / `tier2_long_tail` 等）；若日志显式标注非规划类（如 `consult` / `idle` / `help` / `clarify`），单独计数于 `excluded_non_planning`，不得混入规划类分母。

### 2.2 四类样本桶与完整分母分位算法（零静默丢弃、零 0 填充）

每条规划类样本必须且仅能落入以下 4 类桶之一：

| 样本桶 | 判定定义 | 在完整分母分位计算中的处理 |
|---|---|---|
| `valid` | 已核验完成的规划样本，具备合法非负 `accepted_at -> first_text_at`（含 `queue_ms`）且严格满足单调序；内部进一步拆分 `valid_within_15s` 与 `valid_over_15s` | 以实测 `t_useful_ms`（ms）进入分布 |
| `failed` | 报错失败（含 `exception`）、供应商断流/502、预算拒绝、隐私围栏阻断或 `VERIFY_BEFORE_EMIT` fail-closed（`verified=False` / `stop` / `error_code` 非空） | **强制保留于完整分母 `+inf` 尾部**（严禁丢弃，严禁填 `0`） |
| `timeout` | 超时终态（`status=timeout` / `timed_out=True` / `error_code` 含 `TIMEOUT` 或 `DEADLINE_EXCEEDED`） | **强制保留于完整分母 `+inf` 尾部**（严禁丢弃，严禁填 `0`） |
| `missing_metric` | 缺 `accepted_at`（含孤儿 `LIO_TIMING_ACCEPTED` 或未匹配 `LIO_TIMING`）、不支持的 `clock_origin`、冲突重复样本、时钟倒挂（负排队/负进度/HK 内部偏移倒挂或 `complete_ms < first_text_ms`）、进度行/空白误标为正文、损坏 `LIO_TIMING*` 或 JSON 行、非成功 `terminal` | **强制保留于完整分母 `+inf` 尾部**（严禁丢弃，严禁填 `0`） |

- **精确分位公式**：对全部 `N = valid + failed + timeout + missing_metric` 条规划样本升序排列（非有效样本记作 `+∞`），采用 nearest-rank：`idx = max(0, min(N - 1, ceil(q * N) - 1))`（`q ∈ {0.50, 0.95, 0.99}`），直接复用 `cj_api.lio_v4_telemetry.complete_denominator_quantile_ms`。一旦 `p95` 落入 `+∞` 尾部，即报告 `p95_unbounded = true` 并直接判定 **`FAIL`**（同时输出 `first_text_valid_only_diagnostic` 仅作排障参考，严禁用于放行）。

### 2.3 L2 `#32` 权威判定规则与退出码

| 判定结果 | CLI 退出码 | 触发条件 |
|---|---:|---|
| **`PASS`** | `0` | 规划类总样本 `N >= 10`，有效样本 `valid >= 10` 且最长连续有效样本 `max_consecutive_valid >= 10`，且完整分母 `p95_useful_ms` 有限且 `<= 15,000.0 ms`。 |
| **`FAIL`** | `1` | 规划类总样本 `N >= 10`，但完整分母 `p95_unbounded == True`（非有效样本打穿 p95 尾部）或 `p95_useful_ms > 15,000.0 ms` 或连续有效样本 `< 10`。 |
| **`INSUFFICIENT_SAMPLES`** | `2` | 规划类总样本 `N < 10`（样本不足，不可关闭 `#2505`；若小样本中已观测到超 15s 或失败，亦会在 `reasons` 中显式告警）。 |

> 同时附带报告 Spec §5 / `#2467` 5 秒进阶目标参考值 `v4_stretch_5s_pass`（`p50 <= 3,000 ms` 且 `p95 <= 5,000 ms`），不覆盖 `#2505` 主门禁 `p95 <= 15,000 ms`。

---

## 三、永久保留：2026-12-08 `plan3` 历史失败基线对照表

以下历史基线永久固化于代码常量 `HISTORICAL_BASELINE_2026_12_08` 与本报告中，**严禁覆盖或删改**：

| 基线批次 | 日期 / 版本 | 意图类别 | 样本数 | 计时起点 | `first_progress` | `first_text` (主指标) | `complete` | 与 15,000 ms 差值 | 判定与结构根因 |
|---|---|---|---:|---|---:|---:|---:|---:|---|
| **`plan3`（历史失败基线）** | `2026-12-08` / S16 (Build 61) | 规划类 | 1 | **取件起**（未含排队，当时未开 NOTIFY） | `18,046.00 ms` | **`18,046.00 ms`** | `18,099.00 ms` | **`+3,046.00 ms`**（未含排队已超标） | **`FAIL`**；无 `INTAKE_SKIPPED`，非流式 intake 模型调用阻塞规划启动，且无前置进度帧导致 `first_progress == first_text` |
| `idle5b`（同期咨询对照组） | `2026-12-07` | 咨询类 | 5 | 受理起（含排队） | — | `p50 = 8,100 ms` / `p95 = 10,300 ms` | — | `-4,700.00 ms` | 达标（仅作非规划对照） |

---

## 四、Build 109 v4 双轨架构 `local-v4` 实测分位基线（`$0.00` 确定性复现）

使用真实本地 `DualTrackPlanner`（Tier 1 14 城 639 已核地点索引 `g2c-tier1-catalog.1+fe42449d3922` + Tier 2 受 `InMemoryMeteringBudgetGate` 管控的可控延迟 stub `120 ms/次`）、`V4ExecutionBridge`、`V4TurnEngine` 与 `TurnTelemetryTracker`，运行 **14 条真实规划样题**（12 条 Tier 1 + 2 条 Tier 2；覆盖中/英双语、2–5 天多日、单城/跨城 2 段/跨城 3 段/对比模式、轮椅无障碍、不吃辣+花生过敏、官方直连中性化）并混跑 **3 条故障注入样本**（`failed` / `timeout` / `missing_metric`）：

### 4.1 汇总分位数对照表

| 评估维度 | 样本数 (`valid/total`) | P50 | P95 | P99 | 与 15,000 ms 差值 | 判定 |
|---|---:|---:|---:|---:|---:|---|
| **v4 全部 14 题（含排队 + Tier 2 Stub）** | **14 / 14** | `22.07 ms` | **`566.70 ms`** | `566.70 ms` | **`-14,433.30 ms`** | **`PASS`** |
| Tier 1 精选快轨（12 题：含首轮冷加载 + 11 题稳态） | 12 / 12 | `20.27 ms` | `177.48 ms` | `177.48 ms` | `-14,822.52 ms` | `PASS` |
| Tier 2 Amap 动态白名单（2 题：含受控 Stub RTT） | 2 / 2 | `260.61 ms` | `566.70 ms` | `566.70 ms` | `-14,433.30 ms` | `PASS` |
| 纯本地真实 CPU 耗时（Tier 1 12 题；稳态 `0.64–2.99 ms`） | 12 | `1.75 ms` | `165.55 ms` | `165.55 ms` | — | 信息参考 |
| **3 题故障注入混跑自检**（14 valid + 1 failed + 1 timeout + 1 missing） | 14 / 17 | `27.94 ms` | **`+inf (UNBOUNDED)`** | **`+inf (UNBOUNDED)`** | **`+inf (FAIL)`** | **`FAIL`（自检 PASS）** |
| **2026-12-08 `plan3` 历史失败基线（取件起、未含排队）** | 1 / 1 | — | **`18,046.00 ms`** | — | **`+3,046.00 ms`** | **`FAIL`** |

- **零旧链 & 零费用审计**：`cost_usd = $0.00`、`network_calls = 0`、`legacy_planning_entry_count = 0`、`v4_harness_entry_count = 16`。
- **紧凑选择向量压缩率**：全部 12 条生成行程样题的 `compact_vector_tokens` 介于 `26..73` tokens（严格 `<= 120` token 上限）。
- **关于冷启动项说明**：首条样题 `t1_gz_3d_zh` 真实 CPU `165.55 ms` 主要来自首轮懒加载 `pypinyin` 词典；自第 2 题起稳态 Tier 1 端到端真实 CPU 仅 `0.64–2.99 ms`，Tier 1 瞬时骨架本身具备 >14 秒的延迟裕度以承载香港现网模型/网络开销。

### 4.2 14 条真实规划样题逐条实测明细

| 样题 ID | 轨道 | 模式 | 语言 | `queue_ms` | `first_progress_ms` | `t_useful_ms` (首段正文) | `complete_ms` | 真实 CPU | 向量 Tokens |
|---|---|---|---|---:|---:|---:|---:|---:|---:|
| `t1_gz_3d_zh` | `tier1_curated` | `single_city` | `zh` | `12.65 ms` | `175.44 ms` | **`177.48 ms`** | `177.49 ms` | `165.55 ms` | 43 |
| `t1_bj_4d_en` | `tier1_curated` | `single_city` | `en` | `18.16 ms` | `18.47 ms` | **`20.27 ms`** | `20.27 ms` | `2.33 ms` | 54 |
| `t1_sh_3d_zh_wheelchair` | `tier1_curated` | `single_city` | `zh` | `15.14 ms` | `15.38 ms` | **`16.51 ms`** | `16.52 ms` | `1.57 ms` | 34 |
| `t1_cd_3d_zh_dietary` | `tier1_curated` | `single_city` | `zh` | `20.13 ms` | `20.42 ms` | **`22.07 ms`** | `22.08 ms` | `2.12 ms` | 43 |
| `t1_xa_2d_en` | `tier1_curated` | `single_city` | `en` | `10.12 ms` | `10.34 ms` | **`11.35 ms`** | `11.36 ms` | `1.39 ms` | 34 |
| `t1_hz_2d_zh` | `tier1_curated` | `single_city` | `zh` | `14.12 ms` | `14.29 ms` | **`15.06 ms`** | `15.06 ms` | `1.09 ms` | 28 |
| `t1_suzhou_2d_en` | `tier1_curated` | `single_city` | `en` | `16.08 ms` | `16.26 ms` | **`17.01 ms`** | `17.01 ms` | `1.06 ms` | 26 |
| `t1_cq_3d_zh` | `tier1_curated` | `single_city` | `zh` | `22.08 ms` | `22.27 ms` | **`23.71 ms`** | `23.72 ms` | `1.75 ms` | 46 |
| `t1_gz_sz_4d_multileg_zh` | `tier1_curated` | `multi_leg` | `zh` | `25.17 ms` | `25.49 ms` | **`27.94 ms`** | `27.95 ms` | `2.99 ms` | 62 |
| `t1_bj_xa_5d_multileg_en` | `tier1_curated` | `multi_leg` | `en` | `30.11 ms` | `30.32 ms` | **`32.09 ms`** | `32.10 ms` | `2.13 ms` | 73 |
| `t1_sh_hz_sz_5d_multileg_zh` | `tier1_curated` | `multi_leg` | `zh` | `28.10 ms` | `28.32 ms` | **`29.75 ms`** | `29.75 ms` | `1.79 ms` | 67 |
| `t1_nj_qd_compare_en` | `tier1_curated` | `compare` | `en` | `11.09 ms` | `11.25 ms` | **`11.61 ms`** | `11.62 ms` | `0.64 ms` | 0 |
| `t2_zhangjiajie_2d_zh` | `tier2_amap` | `single_city` | `zh` | `18.07 ms` | `18.24 ms` | **`260.61 ms`** | `260.62 ms` | `2.68 ms` | 32 |
| `t2_dali_lijiang_4d_en` | `tier2_amap` | `multi_leg` | `en` | `24.11 ms` | `24.33 ms` | **`566.70 ms`** | `566.70 ms` | `2.74 ms` | 55 |

### 4.3 3 条故障注入样本完整分母防作弊自检

| 样题 ID | 归类桶 | 触发机制 | `first_progress_ms` | `t_useful_ms` | 合并入 17 样本后的完整分母效果 |
|---|---|---|---:|---|---|
| `fault_failed_supplier_stream_broken` | `failed` | Case #24 `supplier_stream_broken=True`（全量 fail-closed） | `15.26 ms` | `None (+inf)` | 保留分母，不静默丢弃 |
| `fault_timeout_upstream_selector` | `timeout` | 上游 selector `TimeoutError`（模拟 `15,500 ms` 超时） | `20.25 ms` | `None (+inf)` | 保留分母，不填 0 |
| `fault_missing_metric_progress_only` | `missing_metric` | 仅发 `status` 进度行无正文（严禁误算为 `first_text`） | `50.01 ms` | `None (+inf)` | 保留分母，`14/17` 有效 → `p95 = +inf` → **`FAIL`** |

---

## 五、复现命令与香港 Build 109 上线后 L2 验收单命令

### 5.1 本地零费用确定性回归与单测（CI / 开发机随时可跑，`$0`）

```bash
# 1. 运行本地零费用 14+3 题 v4 规划延迟基准并输出 JSON + Markdown + JSONL
uv run --locked python -B scripts/m5_planning_latency_benchmark.py \
  --mode local-v4 \
  --candidate-version "Build 109 ($(git rev-parse --short HEAD))" \
  --json-out /tmp/m5-2505-local-v4.json \
  --md-out /tmp/m5-2505-local-v4.md \
  --jsonl-out /tmp/m5-2505-local-v4.jsonl \
  --print-md

# 2. 跑齐本票新单测 + 全部 v4 回归套件 + run_timing 回归
PYTHONPATH=. uv run --locked pytest -p no:cacheprovider -q \
  backend/cj_api/tests/test_m5_2505_planning_latency.py \
  backend/cj_api/tests/test_lio_v4*.py \
  backend/agent/tests/test_run_timing.py \
  eval/tests/test_lio_timing_baseline.py
```

### 5.2 香港部署 Build 109 后 L2 `#32` 现网 10+ 条真实规划样本验收单命令

> **执行前提**：Build 109 已在香港生产机部署并完成 **连续 `>= 10` 条真实规划类请求**（覆盖多城市/多日/跨城，避免混入咨询类；读回操作严格只读、零变更生产配置）。

#### 方式 A：直接读回香港 `/lio-log`（`LIO_TIMING_ACCEPTED` + `LIO_TIMING`）一命令评分

```bash
ssh -i "$HOME/.ssh/g2c-beta.pem" -o BatchMode=yes root@47.83.147.176 \
  'docker exec g2c-beta-api-1 python -B -m deploy.hk.lio_log query --since 2026-12-28 --prefix LIO_TIMING' \
  > /tmp/hk-build109-planning-samples.jsonl && \
uv run --locked python -B scripts/m5_planning_latency_benchmark.py \
  --mode evaluate-jsonl \
  --input /tmp/hk-build109-planning-samples.jsonl \
  --candidate-version "Build 109 HK ($(date -u +%Y-%m-%d))" \
  --min-samples 10 \
  --target-p95-ms 15000 \
  --json-out /tmp/hk-build109-l2-2505.json \
  --md-out /tmp/hk-build109-l2-2505.md \
  --print-md
```

#### 方式 B：直接对 `/v2/turns` 导出的 L0 JSONL 样本文件一命令评分

```bash
uv run --locked python -B scripts/m5_planning_latency_benchmark.py \
  --mode evaluate-jsonl \
  --input /path/to/hk-build109-v2-turns-planning.jsonl \
  --candidate-version "Build 109 HK" \
  --min-samples 10 \
  --target-p95-ms 15000 \
  --json-out /tmp/hk-build109-l2-2505.json \
  --md-out /tmp/hk-build109-l2-2505.md \
  --print-md
```

### 5.3 L2 关票前检查清单（写回 `#2505` 与 `#32`）

- [x] **[L0]** 固定样本口径（`accepted_at -> picked_up_at -> first_progress_at -> first_text_at/t_useful_ms -> completed_at`），明确进度行不计入正文，单列 `valid` / `failed` / `timeout` / `missing_metric` 四类样本桶且严禁丢弃或填 0。
- [x] **[L0 · #2467 补漏]** `lio_progress.1:` 计入 `LIO_TIMING` 的 `first_progress_ms`（不计入 `first_text_ms`），v4 `TurnTelemetryTracker` / `DualTrackPlanner` 补齐 `picked_up_mono_ns` / `queue_ms` / `t_first_progress_ms` 并修复 `t_complete_ms` 倒挂。
- [x] **[L0/L1 本地基线]** 完成 `$0` 成本确定性 `local-v4` 14 题压测 + 3 题故障注入自检，保留 2026-12-08 `plan3`（`18,046 ms` / `+3,046 ms`）历史失败基线。
- [ ] **[L2 → `#32` 现网收口，待 Build 109 部署后执行]** 运行 5.2 节单命令读取香港 Build 109 连续 `>= 10` 条真实规划样本，确认退出码 `0`（`verdict == PASS`、`p95 <= 15,000 ms`），并将生成的 Markdown 摘要（含候选版本、四类桶计数、p50/p95/p99 及与 15s 差值、历史基线对照）贴回 `#2505` 与 `#32` 后关票。
