# M5 公开发售前并发压测、单供应商降级/回滚演练与安全隐私穿透复核报告（Issue #3653）

- **关联 Issue**：`#3653`（M5 公开发售准备 / P1）
- **基准提交**：`main @ b0eebc537`（Build 109 Phase 3-B）
- **演练时间（UTC）**：`2026-12-28T05:55:35Z`
- **数据库引擎与隔离环境**：PostgreSQL `17.11 (Homebrew)` 私有 Unix-Socket 隔离集群（`listen_addresses=''`，零 TCP 监听），完整应用 `0001..0084` 迁移；运行时严格使用非超级用户、非 `BYPASSRLS` 角色 `cj_m1_runtime`，物理清理严格使用最小权限角色 `cj_local_cleanup`。
- **费用与生产红线声明**：全流程在本地隔离 PG 17.11 集群 + 可控 stub/fault-injection 上实跑，**外部云/LLM 费用 `$0.00`**，未对线上香港生产机 `47.83.147.176` 发起任何压测或变更；Build 109 未 bump；`S27.16` 46 个 pin 文件零改动（`46/46 OK`）。
- **复现入口**：
  - 一键演练 CLI：`scripts/m5_prelaunch_drill.py`
  - PG 17.11 CI 穿透套件：`backend/cj_api/tests/m5_prelaunch_security_penetration_pg.py`（注册于 `scripts/pg_suites.py` 套件组 `m5_prelaunch_security_penetration`）
- **总体结论**：**PASS**（全部 3 大演练项均通过，并在穿透复核中发现并修复 2 项真实后端高危/韧性缺陷）。

---

## 一、穿透复核发现并修复的真实后端缺陷

在 M5 并发饱和压测与供应商故障 PII 注入穿透复核中，发现并最小化修复了 2 项真实后端缺陷（仅改动 `backend/cj_api/` 非 pin 模块，零触碰 46 个 `S27.16` 锁定文件与迁移）：

| # | 缺陷位置 | 复现症状与风险 | 最小化修复 | 回归验证 |
|---|---|---|---|---|
| **Bug #1** | `backend/cj_api/lio_v4/pg_store.py` (`_checkout_connection` / `_shared_gate`) | 受限连接池饱和触发 `psycopg_pool.PoolTimeout` / `TooManyRequests` 时，因该异常继承自 `psycopg.OperationalError` 且 `sqlstate=None`，未被 `_scoped_tx` 捕获转换为 `PermitTimeoutError`，导致 `/v2/turns`、`/events`、`/snapshot` 直接返回未处理的 **HTTP 500 `INTERNAL_ERROR`** 而非优雅背压 **HTTP 503 `PERMIT_TIMEOUT`**。 | 在 `_checkout_connection()` 捕获 `PoolTimeout` 与 `TooManyRequests` 并转换为 `PermitTimeoutError('runtime connection pool busy; retry shortly')`；在 `_shared_gate()` 对 `DispatchPermitTimeoutError` 使用固定安全消息。 | `max_size=1, timeout=0.05s` 饱和实测：返回 **HTTP 503 `PERMIT_TIMEOUT`**（`HTTP 500 = 0`），锁释放后下一请求立刻恢复 **HTTP 200**。 |
| **Bug #2** | `backend/cj_api/lio_v4/execution_bridge.py` & `backend/cj_api/lio_v4_planner.py` | 上游供应商（Amap 502/超时、模型 402 欠费/超时/断流）抛出异常时，`V4ExecutionBridge._emit_fail_closed_stop` 与 `DualTrackPlanner` 将原始 `str(exc)` 与原始自定义 `query` 写入 PG `cj_v4_payload_registry`（且 `stop` 事件 `item_root_ids=[]` 无法被根撤回擦除）并透传至 `/events` 与 `/snapshot`。一旦上游错误体携带 Bearer JWT、API key、邮箱、护照号或过敏原话，即造成永久性 PII/密钥泄露。 | 为 `execution_bridge.py` 引入封闭安全错误摘要表 `_SAFE_ERROR_DETAILS` + `_safe_error_detail(error_code)`；在 `lio_v4_planner.py` 中对 `AmapLookupError`、`SupplierStreamBrokenError`、`BudgetGateDeniedError`（含 `selector_port` 欠费分支）、`SELECTOR_PORT_FAILED`、`COMPACT_VECTOR_INVALID`、`INVALID_LEG_CITY_KEY` 与 `_fallback_stop_turn` 全部改为固定安全摘要或仅含异常类名，严禁透传原始异常字符串或用户查询词。 | 全量 9 类 PII/密钥哨兵注入 6 个故障场景后，扫描 7 个输出面共 `2,011` 条日志/HTTP/PG `stop` 原始载荷，**泄露数 `0`**。 |

---

## 二、阶梯并发问答与 Postgres 17.11 连接池 P95 压测（6 / 8 / 10 / 12 并发阶梯）

### 2.1 压测拓扑与 2C8G 生产约束模拟

- **连接池约束**：`psycopg_pool.ConnectionPool(min_size=2, max_size=8, timeout=5.0, reset=_reset_pooled_connection)`（对齐香港 2C8G 单进程默认连接池上限 `POOL_MAX = 8`），角色严格为 `cj_m1_runtime`。
- **端到端链路**：FastAPI `create_app`（外层包裹真实 `deploy.hk.access_log.AccessLog` ASGI）→ 真实 RS256 `AdmissionChecker`（12 个已邀请压测账号 + `retired_for` 吊销校验）→ `/v2/turns` → `PgV4TurnStore` → `V4ExecutionBridge` → `DualTrackPlanner`（Tier 1 6 城规划：广州/北京/上海/成都/杭州/西安）→ PG 17.11 `0082..0084` 物理持久化 → `GET /v2/turns/{turn_id}/events` 回放校验。
- **计时口径**：全程使用单调时钟 `time.monotonic_ns()` + 完整分母分位数 `complete_denominator_quantile_ms`（任何失败样本保留在分母 `+inf` 尾部，绝不丢弃美化 P95）。
- **每阶梯工作负载**：每并发 worker 执行 4 轮完整 `POST /v2/turns` + `GET /events`（共 `2 × 4 × C` 请求），外加 1 轮 `C` 路同 `request_id` 并发幂等冲击（验证仅产生 1 条 PG `cj_turn_binding` 记录、1 次 leader + `C-1` 次 replay）与 `C` 路同 `request_id` 篡改载荷并发冲击（验证 `409 REQUEST_ID_CONFLICT` 正确率）。

### 2.2 PG 17.11 实测阶梯数据表（`pool_max_size = 8`）

| 并发阶梯 | 总请求数 (`200` / `409`) | 总耗时 (s) | 吞吐 (RPS) | 连接池等待/签出 P50 / P95 / P99 / Max (ms) | 端到端 HTTP P50 / P95 / P99 / Max (ms) | `T_useful` P50 / P95 / P99 (ms) | 错误率 | `409` 幂等冲突正确率 | 归还脏 GUC / `idle in tx` |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **6** | 60 (`54` / `6`) | 0.749 | **80.07** | `0.004` / **`0.010`** / `2.313` / `5.984` | `24.199` / **`306.325`** / `325.311` / `325.311` | `39.939` / `254.670` / `264.923` | **0.000%** | **100.0%** (`6/6`) | **0 / 0** |
| **8** | 80 (`72` / `8`) | 0.779 | **102.73** | `0.111` / **`0.630`** / `1.973` / `3.938` | `50.903` / **`141.417`** / `145.411` / `145.411` | `62.141` / `69.685` / `69.904` | **0.000%** | **100.0%** (`8/8`) | **0 / 0** |
| **10** | 100 (`90` / `10`) | 1.086 | **92.11** | `1.641` / **`5.215`** / `7.815` / `10.265` | `65.010` / **`225.162`** / `228.907` / `231.801` | `84.183` / `125.927` / `128.736` | **0.000%** | **100.0%** (`10/10`) | **0 / 0** |
| **12** | 120 (`108` / `12`) | 1.257 | **95.45** | `3.376` / **`8.364`** / `10.564` / `11.791` | `68.263` / **`233.992`** / `250.130` / `252.472` | `98.504` / `112.376` / `117.178` | **0.000%** | **100.0%** (`12/12`) | **0 / 0** |

> **关键观察与池容量建议**：
> - 并发 ≤ 8（池未超配）时连接池签出 P95 仅 `0.010–0.630 ms`，吞吐在 8 并发达到峰值 `102.73 RPS`（6 并发 E2E P95 `306.3 ms` 为首轮冷启动/首次求解器预热，稳态 8 并发降至 `141.4 ms`）。
> - 并发 10–12（`1.25×–1.5×` 池超配）时出现预期可控排队，连接池签出 P95 平滑上升至 `5.215–8.364 ms`（`pool_timeouts = 0`），端到端 P95 稳定在 `225–234 ms`，`T_useful` P95 稳定在 `112–126 ms`，远低于 Spec §5 的 `P50 ≤ 3000 ms / P95 ≤ 5000 ms` 门禁。
> - 全部 4 个阶梯结束后，逐一签出池中全部 8 条物理连接（`8 unique backend PIDs`）校验 5 个 GUC（`cj.message_scope`、`cj.trip_scope`、`cj.needs_scope`、`cj.usage_scope`、`cj.cleanup_scope`）均为 `NULL`，未绑定 RLS 读取表行数均为 `0`，`pg_stat_activity` 中 `idle in transaction` 会话数为 `0`。
> - **饱和背压实测（Bug #1 回归）**：在 `max_size=1, timeout=0.05s` 极端池耗尽场景下，请求返回优雅背压 **HTTP 503 `PERMIT_TIMEOUT`**（`HTTP 500 = 0`），释放连接后立即恢复 **HTTP 200**。
> - **旧规划链入口计数**：`legacy_planning_entry_count = 0`。

---

## 三、单供应商欠费/超时/HTTP 502 自动降级演练 + 一键回滚与恢复演练

### 3.1 故障注入结果矩阵（`legacy_planning_open=True` 对抗开启）

全部 6 个故障场景均在异常字符串及自定义查询词中显式注入邮箱、密码、护照号、过敏原话、私密酒店/离婚原话、API key 与 Bearer JWT 哨兵，并在故障后对完全相同的 `request_id` 执行幂等重放以验证零双倍扣费：

| 故障场景 | 故障类别 | 返回错误码 | `verified_block` | `T_useful` | 旧规划链入口数 | 是否静默切换供应商 | 重放防双倍扣费 (`reservations` 前→后) | Amap 外呼次数 | 结论 |
|---|---|---|---:|---:|---:|---|---|---:|---|
| `tier2_amap_quota_arrears` | Tier 2 Amap 欠费/周期关闭 | `BUDGET_GATE_DENIED` | 0 | `None` | **0** | `False` | `True` (`0 → 0`) | **0** | **PASS** |
| `model_provider_quota_arrears_402` | 模型供应商 402 欠费/配额耗尽 | `BUDGET_GATE_DENIED` | 0 | `None` | **0** | `False` | `True` (`0 → 0`) | 0 | **PASS** |
| `model_provider_timeout` | 模型供应商 30s 超时 | `SELECTOR_PORT_FAILED` | 0 | `None` | **0** | `False` | `True` (`0 → 0`) | 0 | **PASS** |
| `tier2_amap_timeout_and_breaker` | Tier 2 Amap 超时 + `external_guard` 熔断 | `TIER2_AMAP_LOOKUP_FAILED` | 0 | `None` | **0** | `False` | `True` (`2 → 2`) | 2（随后熔断阻断） | **PASS** |
| `tier2_amap_http_502` | Tier 2 Amap HTTP 502 Bad Gateway | `TIER2_AMAP_LOOKUP_FAILED` | 0 | `None` | **0** | `False` | `True` (`2 → 2`) | 2 | **PASS** |
| `model_stream_http_502_day3_eof` | 模型 Day 3 流式断连/502（Case #24） | `SUPPLIER_STREAM_BROKEN` | 0 | `None` | **0** | `False` | `True` (`0 → 0`) | 0 | **PASS** |

- **熔断与全局日预算门禁**：
  - `cj_api.external_guard` 在 2 次连续 Amap 故障后熔断器状态切至 `open`，后续外呼在计量/发包前直接抛出 `GuardRefused(reason='breaker_open')`（零无效出网与计费）。
  - `cj_api.public_launch_guard.GlobalDailyCostBreaker` 在 `CJ_LLM_COST_BREAKER_FORCE_OPEN=on` 时立即返回 **503 `service_budget_paused`**，切换回 `off` 后立即恢复 `200 allowed`；`FreeTierQuotaGuard` 封禁主体对 `/v2/turns` 返回 **403 `account_suspended`**，同时严格豁免 `/v1/account/delete`、`/v1/memory-erasures`、`/v1/orders`（均返回 `200 exempt_path`）。
- **零旧链污染校验**：`sys.modules` 中 `cj_api.local_lio_planning` 与 `cj_api.local_lio_national` 加载数均为 **0**；`legacy_planning_entry_count == 0`。
- **故障后 4 项基础能力持续可用校验**：
  1. `read`：故障前已核验行程 `/v2/turns/{id}/events` 正常返回 `200` 且 `verified_block_count >= 1`；
  2. `help`：离线/紧急求助 `mode='help'` 正常返回 `200`；
  3. `receipt`：已提交 `SAVED` 回执经 `/snapshot?action_id=act-m5-fo-saved` 校验返回 `outcome='SAVED'`；
  4. `erasure`：`revoke_roots` 正常推进 `memory_epoch`（`1 → 2`）并落库 `cj_v4_revoked_root`。

### 3.2 热开关一键回滚 + `cj_v4_restore_fence_pin` + `S27.16` 46/46 Pin 完整性演练

| 演练项 | 实测行为 | 结论 |
|---|---|---|
| `deploy.hk.hot_switches` 正常→紧急降级回滚 | `0600` 权限 `switches.env` 写入 `CJ_LLM_COST_BREAKER_FORCE_OPEN=on` + `CJ_API_MAX_INFLIGHT=8`，`hot_switches.apply('api', ...)` 原子生效；`hot_switches.summary` 仅输出安全摘要无敏感长串。 | **PASS** |
| 非法热开关值拒绝（不污染运行态） | 写入 `CJ_LLM_COST_BREAKER_FORCE_OPEN=INVALID_VALUE` 被 `hot_switches.apply` 抛出 `ValueError` 拒绝，运行态环境变量保持原值不变。 | **PASS** |
| 一键恢复基线配置 | 移除紧急开关行重新 `apply`，旧键 `CJ_API_MAX_INFLIGHT` 从进程环境自动清理，`CJ_LLM_COST_BREAKER_FORCE_OPEN` 恢复 `off`。 | **PASS** |
| `S27.16` 46/46 恢复工具 Pin 校验 | `deploy/release-tools/check-erasure-recover-pins.py` 只读校验返回 `MEMORY_ERASURE_RECOVER_PINS_OK`（`46/46` 匹配，`mismatched=[]`）。 | **PASS** |
| `cj_v4_restore_fence_pin` 实例漂移演练 | 篡改 `deployment_instance` 模拟备份恢复后实例漂移 → `cj_v4_restore_fence_ready()` 立即返回 `False`，`/v2/turns` 自动 fail-closed **HTTP 503 `SERVICE_FAIL_CLOSED`** → 重新核对并写入实时 `cj.deployment_identity.instance` → 立即恢复 **HTTP 200**。 | **PASS** |
| `cj_v4_schema_contract_check` 恶意 RLS 策略篡改演练 | 在 `cj_focus_frame` 注入 `FOR SELECT TO cj_m1_runtime USING (true)` 恶意策略 → `cj_v4_restore_fence_ready()` 立即降为 `False` 且 `/snapshot` 返回 **HTTP 503 `SERVICE_FAIL_CLOSED`** → 删除恶意策略后立即恢复 **HTTP 200**。 | **PASS** |

---

## 四、跨账号 RLS 隔离、日志 PII 脱敏与记忆撤回即时擦除穿透复核

### 4.1 跨账号 RLS 隔离穿透（`max_size=2` 极小连接池高并发交错复用）

在仅含 **2 条物理连接**（`min_size=1, max_size=2`）的 `cj_m1_runtime` 连接池上启动 **12 并发线程**，同时对账号 `U`、`V`、`W`（已通过 `cj_account_fence` 退出的账号）开展交错读写、跨号探测与异常回滚：

| 穿透项 | 实测样本/指标 | 结论 |
|---|---:|---|
| 总跨账号与权限探测次数 | **`900` 次**（12 线程 × 5 轮 × 15 项探测） | **PASS** |
| 跨账号读取泄露数（`/v2/turns`、`/events`、`/snapshot`、`cj_decision_slot`、`cj_focus_frame`、`cj_turn_binding` + 旧表 `cj_message_chat`、`cj_message_receipt`、`cj_message_delivery`、`cj_trip_record`） | **`0` 次泄露**（含伪造 `X-CJ-Account-Scope: USER_U` 绕过尝试） | **PASS** |
| 存在性侧信道校验（探测 `U` 真实 `turn_id` vs 随机不存在 UUID vs 非法 UUID） | **`0` 差异**（全部返回字节级完全一致的 HTTP 404 `TURN_NOT_FOUND`） | **PASS** |
| 双 GUC 不一致探测（`cj.message_scope=U` + `cj.trip_scope=TRIP_V`） | **`0` 行可见**（`cj_focus_frame=0`, `cj_decision_slot=0`） | **PASS** |
| 已退出账号 `W` 拒绝次数（HTTP 403 + `RESTRICTIVE account_retired`） | **`60/60` 拒绝（100%）** | **PASS** |
| 无关角色权限隔离（5 个 LOGIN 角色实连 8 张 v4 表 + 全部 7 个无关角色及 `PUBLIC` 列/表权限检查） | **`40/40` `42501` 拒绝 + `0` 表/列权限** | **PASS** |
| 事务异常回滚后连接池 GUC 残留校验（每轮故意触发 `23514` CHECK 异常回滚后立刻复查同物理连接，并在结束后签出全部 2 条连接） | **`0` 脏 GUC / `0` `idle in transaction`** | **PASS** |

### 4.2 结构化日志与异常载荷 PII 脱敏扫描

- **哨兵清单（9 类精确子串 + 5 类正则）**：邮箱 `alice.secret3653@example.com`、真实 RS256 Bearer JWT / 裸 JWT、API Key `sk-m5drill3653secretkeyabcdef123456` / `AMAP_SECRET_KEY_3653_XYZ987`、密码 `Passw0rd_M5_3653!Secret`、护照号 `E98765432`、过敏原话 `PEANUT_SECRET_ALLERGY_3653`、私密酒店/离婚原话 `瑰丽酒店_SECRET_3653` / `离婚私密行程_3653` / `Rosewood_Divorce_3653`。
- **扫描器阴性自检**：CI 套件启动前对全部 10 类哨兵执行正向命中自检（10/10 必须检出），防止扫描器静默失效。
- **全过程实测扫描结果（`0` 泄露）**：

| 扫描输出面 | 扫描条目数 | 命中泄露数 | 状态 |
|---|---:|---:|---|
| Python 运行时全部 Logger（root `DEBUG` 级捕获） | 714 | **0** | **PASS** |
| `deploy.hk.access_log` 结构化访问日志（`access-*.jsonl`） | 1,258 | **0** | **PASS** |
| `deploy.hk.lio_log` 脱敏诊断日志（`lio-*.jsonl`） | 3 | **0** | **PASS** |
| HTTP 401/403/404/415/422/503 错误响应体 | 10 | **0** | **PASS** |
| 故障演练 `stop` 事件 HTTP `/events` + `/snapshot` + `error_detail` | 18 | **0** | **PASS** |
| PG 17.11 `cj_v4_payload_registry` 中全部 `stop` 原始字节 | 7 | **0** | **PASS** |
| `cj_trace.redact.redact_value` + `lio_harness.failure.masked` 脱敏验证 | 1 | **0** | **PASS** |
| **合计** | **2,011** | **0** | **PASS** |

### 4.3 记忆撤回即时擦除与全账号物理清理穿透

| 穿透项 | 实测结果 | 结论 |
|---|---|---|
| `0044 cj_memory_erasure_fence` 非 UUID 原始根（`mem-nonuuid-peanut-3653`） | 即时阻断 `shared_dispatch_permit`（`item_root_denied`）、阻断 `enqueue_memory_extraction`（`source_handle_denied`）、强制 `emit_verified_plan_result` 输出 `['stop']`、并将 `dispatch_committed_receipt` 脱敏同时保留 `SAVED`。 | **PASS** |
| `0083 cj_v4_revoked_root` + 混合隐私指令拆分 + `cj_local_cleanup` 执行 `cj_v4_cleanup_erase_roots` | 混合指令 `忘掉离婚私密行程_3653和瑰丽酒店_SECRET_3653，顺便改到第二家` 同事务落库 `cj_v4_revoked_root` 并推进 `epoch 2 → 3`；随后 `cj_local_cleanup` 持冻结 `plan_bytes` + `in_progress` step 真实执行 `cj_v4_cleanup_erase_roots`，物理擦除 `5` 条载荷（`slots_invalidated = 2`），PG 17.11 复查剩余未擦除匹配载荷 **`0` 条**。 | **PASS** |
| 擦除后重放零原文复活 + Slot 不可变序号 + Case #28 `SAVED` 回执完好 | JSON `/events`、SSE `text/event-stream` 与 `/snapshot?action_id=act-3653-case28` 均 **0 原文复活**；决策槽 Slot 1（直接命中）与 Slot 3（`rank_root_ids` 命中）均变为 tombstones，独立 Slot 2 维持原序号 `ordinal=2` 完好；Case #28 回执保留权威字段（`outcome='SAVED'`、`action_id='act-3653-case28'`、`journey_id`、`journey_version=12`、`basis_id='basis-3653-28'`、`redacted=True`）。 | **PASS** |
| 全账号物理清理 `public.cj_v4_cleanup_purge_account`（账号 `P`） | 未安装 `cj_account_fence` 时拒绝 `42501`；越权清理账号 `U` 时拒绝 `42501`；为 `P` 安装 `cj_account_fence` 后成功物理删除全部 7 张 v4 表（清理前 `1/1/1/1/2/5/1` 行 → 清理后全部 `0/0/0/0/0/0/0` 行），账号 `U` 数据毫发无损，`P` 的 JWT 请求被立刻拒绝 `403`。 | **PASS** |

---

## 五、升配香港机发售前实测执行命令

> **安全边界**：以下命令严格区分“本地/隔离环境一键压测与安全复核”与“香港生产机只读基线核查/可控运维演练”，**严禁**对线上生产数据库直接执行破坏性压测、清空操作或跳过只读检查。

### 5.1 本地 / 升配前隔离集群完整压测与安全复核（`$0` 费用）

```bash
# 1. 运行完整 6/8/10/12 阶梯并发压测 + 供应商故障降级/回滚 + RLS/PII/擦除演练（输出 JSON 与 Markdown）
PATH="/opt/homebrew/opt/postgresql@17/bin:$PATH" \
CJ_PG_BINDIR=/opt/homebrew/opt/postgresql@17/bin \
CJ_PG17_BINDIR=/opt/homebrew/opt/postgresql@17/bin \
CJ_ENV=local \
uv run --locked python -B scripts/m5_prelaunch_drill.py \
  --steps 6,8,10,12 \
  --rounds-per-worker 4 \
  --pool-max 8 \
  --json-out /tmp/m5-3653-drill-report.json \
  --md-out /tmp/m5-3653-drill-summary.md

# 2. 运行 PG 17.11 CI 安全穿透套件与 Build 109 v4 E2E 集成套件
PATH="/opt/homebrew/opt/postgresql@17/bin:$PATH" \
CJ_PG_BINDIR=/opt/homebrew/opt/postgresql@17/bin \
CJ_PG17_BINDIR=/opt/homebrew/opt/postgresql@17/bin \
CJ_ENV=local \
uv run --locked python -B scripts/pg_suites.py \
  m5_prelaunch_security_penetration \
  lio_v4_pg_integration \
  v4_focus_schema_rls

# 3. 校验分片计划与 OpenAPI/迁移/存储注册表基线契约 + S27.16 46/46 Pin
uv run --locked python -B scripts/pg_suites.py --plan 8
uv run --locked python -B scripts/check_contract.py
uv run --locked python -B deploy/release-tools/check-erasure-recover-pins.py --root .
```

### 5.2 升配香港机（如 4C16G / 8C16G）发售前只读健康核查与演练步骤

```bash
# Step 1 [只读] 校验部署镜像 46/46 pin、热开关状态与 API 健康探针（无写操作）
ssh -i "$HOME/.ssh/g2c-beta.pem" -o BatchMode=yes root@47.83.147.176 \
  'docker exec g2c-beta-api-1 python -B -c "
from deploy.hk import hot_switches
print(\"hot_switches_enabled=\", hot_switches.enabled())
print(\"api_switches=\", hot_switches.summary(hot_switches.read(\"api\")))
"'

# Step 2 [只读] 校验线上 PG 17 实例 restore fence pin、schema contract 与当前连接池占用
ssh -i "$HOME/.ssh/g2c-beta.pem" -o BatchMode=yes root@47.83.147.176 \
  'docker exec g2c-beta-postgres-1 psql -U postgres -d postgres -c "
SELECT public.cj_v4_schema_contract_check() AS schema_contract_ok,
       (SELECT count(*) FROM public.cj_v4_restore_fence_pin) AS pin_rows,
       (SELECT count(*) FROM pg_stat_activity WHERE usename = '\''cj_m1_runtime'\'' AND state LIKE '\''idle in transaction%'\'') AS idle_in_tx;
"'

# Step 3 [只读] 扫描当日 /access-log 与 /lio-log 确认零 5xx 异常峰值与零 PII 关键词泄露
ssh -i "$HOME/.ssh/g2c-beta.pem" -o BatchMode=yes root@47.83.147.176 \
  'docker exec g2c-beta-api-1 python -B -m deploy.hk.access_log query \
     --since "$(date -u -d "1 hour ago" +%Y-%m-%dT%H:%M:%SZ)" \
     --until "$(date -u +%Y-%m-%dT%H:%M:%SZ)" --min-status 500'

# Step 4 [可控运维演练 — 仅在维护窗口且总控批准后执行]
# 在升配机隔离 staging 容器或维护窗口内执行热开关紧急熔断与回滚演练：
#   1) 写入 /srv/g2c-beta/switches/switches.env: CJ_LLM_COST_BREAKER_FORCE_OPEN=on
#   2) docker kill -s HUP g2c-beta-api-1 && 验证 /v1/probe 返回 200 且 LLM 路由返回 503 service_budget_paused
#   3) 恢复 switches.env: CJ_LLM_COST_BREAKER_FORCE_OPEN=off && docker kill -s HUP g2c-beta-api-1
#   4) 使用测试账号执行 1 次真实端到端问答并校验 access-log / lio-log 零 PII、P95 达标。
```

### 5.3 升配后连接池推荐配置对照

| 机型规格 | 推荐 `CJ_BETA_DB_POOL_LARGE` | 推荐 `CJ_BETA_DB_POOL_SIZE`（API） | 推荐 `CJ_BETA_DB_POOL_SIZE_WORKER` | PG `max_connections` 下限 |
|---|---|---|---|---:|
| 2C8G（当前基线） | `0`（默认） | `8` | `8` | `64` |
| 4C16G（公开发售推荐） | `1` | `16` | `28`（`CJ_WORKER_SCOPE_CONCURRENCY=4`） | `120` |
| 8C16G+（峰值扩容） | `1` | `24` | `32` | `160` |
