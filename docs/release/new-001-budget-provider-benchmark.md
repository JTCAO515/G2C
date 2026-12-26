# `NEW-001` 专项微基准压测与安全红线评估报告

- **关联事项**：`NEW-001`（v3.0 独立交叉评审新增缺陷；`Refs #3653`, `Refs #2505`）
- **评估日期**：2026-12-26
- **代码基线**：`feat/v3-host-wiring-and-0082`（基于 `main @ acc0b9acd`）
- **评估对象**：
  1. `backend/usage/cj_usage/authorization_budget.py`：`HK_PRODUCER` 全局 `fcntl.flock(LOCK_EX)` + SQLite `PRAGMA synchronous=FULL` + 全表扫描 `journal_state()` / `authorization_usage()` + 未索引 `json_extract(receipt, '$.receipt_sha256')` + 双 `save_anchor()` `fsync`
  2. `backend/agent/cj_agent/provider.py:604-766`：每次调用新建 `asyncio.new_event_loop()`、`tls_context()` 重载 `certifi` CA 束、`asyncio.open_connection(..., ssl=...)` + `Connection: close` + `writer.transport.abort()`

---

## 一、执行结论（Executive Summary）

| 组件 | 实测瓶颈判定 | 关键量化证据（Apple Silicon NVMe / Python 3.14.7） | 本 PR 工程裁决 |
|---|---|---|---|
| **`authorization_budget.py`（全局 `flock` + 全表扫描）** | **实锤为 $O(N)$ CPU 串行悬崖（真瓶颈）** | 账本行数 $N=100 \to 10,000$ 时，单对 `begin+finish` p50 从 **`2.58 ms` 飙升至 `95.66 ms`**；$N=5,000$ 时 12 并发吞吐封顶 **`20.41 pairs/s`**、单对 p95 达 **`589.51 ms`**；**`journal_state` ×4 + `authorization_usage` + `json_extract` 占 93%–96% 耗时**，而 `save_anchor` `fsync` 在本机仅占 `< 2%`（云盘 ESSD 预计再叠加 `3–18 ms`）。 | **本 PR 严禁冒险改动计量不变量**（`attempts_sha256`、`WRITE_INTENT`/`ADOPTED` 双存储锚点与 HK 恢复脚本强耦合）；**短期**保持活跃账本 `< 2,000` 行；**中期**单开专项审批 PR 落地单次读复用 + `receipt_sha256` 索引 + 增量锚点协议 v2。 |
| **`provider.py:766`（新建 event loop + `Connection: close`）** | **非主瓶颈，且 Keep-Alive 复用违反 ADR-0003 计量/隔离红线** | `new_event_loop()+close()` 仅 **`0.0097 ms`**（9.7 µs）；`tls_context()` 加载 `certifi` 仅 **`2.23 ms`**；Loopback TLS 1.3 `Connection: close`（`0.963 ms`）vs `Keep-Alive`（`0.144 ms`）差值 `< 0.82 ms`；即便叠加公网 HK→DeepSeek/DashScope RTT（10–35 ms），新建 TLS 仅占单次 LLM 生成耗时（1,500–8,000 ms）的 **`1%–3%`**。 | **明确拒绝 HTTP/1.1 Keep-Alive 连接池复用**（避免 stale half-close race 引发未知计费 `UNKNOWN` 冻结及异常取消后的 cross-tenant response smuggling）；保持单请求单连接 + `Connection: close` + `writer.transport.abort()`；`tls_context()` 收益仅 `2.2 ms`（`~0.1%`），同样不引入全局状态缓存以免干扰测试/动态安全校验。 |

---

## 二、微基准环境与复现方法

- **测试机器**：macOS（Apple Silicon, APFS NVMe）, CPython `3.14.7`, `uv run --locked`, `sqlite3` / `h11` / `ssl`（TLS 1.3）。
- **测试边界**：离线本地微基准（不触碰香港生产、不发公网 API 请求、不修改 `~/.local/share/g2c/`）。
  - `authorization_budget.py` 在临时目录通过 `HK_PRODUCER` 全套生产代码路径实测（含 `fcntl.flock(LOCK_EX)`、`PRAGMA synchronous=FULL`、`BEGIN IMMEDIATE`、`require_producer` 校验 `adoption.json`、`journal_state` 全表 SHA-256、`authorization_usage` 计价、`json_extract` 查重、`save_anchor(WRITE_INTENT)` + SQLite `COMMIT` + `save_anchor(ADOPTED)`）。
  - `provider.py:766` 使用本机自签名 EC P-256 证书启动真实 `asyncio.start_server(..., ssl=...)` + `h11` TLS 1.3 loopback 服务端，隔离公网抖动，精确测量事件循环、CA 束加载与连接建拆开销。
- **注意（本地 NVMe vs 香港 ECS ESSD 差异）**：本机 APFS `fsync` 延迟极低（`save_anchor` 2× `fsync` ≈ `0.22 ms`）；在香港 ECS 云盘（ESSD PL0/PL1）上单次 `fsync` 通常为 `0.5–3 ms`，因此云上每对 `begin+finish`（6 次 `fsync`）会在下表基础上额外叠加约 `3–18 ms` 固定 I/O 开销，进一步放大并发排队效应。

---

## 三、实测基准数据

### 3.1 `authorization_budget.py` 单对操作耗时拆解（`HK_PRODUCER`, 串行 $C=1$）

每完成 1 次外部模型调用需执行 1 次 `begin()` + 1 次 `finish()`（共 2 次 `mutation()`）：
- 每次 `mutation()` 在入口 `require_producer()` 调 1 次 `journal_state()`，在出口写 `WRITE_INTENT` 前再调 1 次 `journal_state()` → **每对 `begin+finish` 执行 4 次全表 `journal_state()` + 4 次 `save_anchor()`（8 次文件/目录 `fsync`）**；
- `begin()` 额外执行 1 次全表 `authorization_usage()`（逐行 `json.loads` 计价）；
- `finish()` 额外执行 1 次全表 `json_extract(receipt, '$.receipt_sha256')` 查重。

| 账本行数 $N$ | `journal_state` (1×) | `authorization_usage` (1×) | `json_extract` 扫描 (1×) | `save_anchor` (1×, 2×`fsync`) | `begin()` p50 | `finish()` p50 | **`begin+finish` 合计 p50** | 全表扫描 CPU 占比 |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 100 | 0.16 ms | 0.29 ms | 0.04 ms | 0.22 ms | 1.43 ms | 1.13 ms | **2.58 ms** | 37.6% |
| 1,000 | 1.34 ms | 2.72 ms | 0.29 ms | 0.24 ms | 6.29 ms | 3.90 ms | **10.19 ms** | 82.1% |
| 5,000 | 7.60 ms | 13.92 ms | 1.64 ms | 0.22 ms | 30.01 ms | 17.80 ms | **47.74 ms** | **96.3%** |
| 10,000 | 14.87 ms | 26.51 ms | 3.16 ms | 0.24 ms | 60.45 ms | 35.21 ms | **95.66 ms** | **93.2%** |

> **关键发现**：此前直觉以为 `synchronous=FULL` 与 `fsync` 是主要瓶颈，但实测证明当 $N \ge 1,000$ 后，**真正的瓶颈是 `flock` 临界区内的 $O(N)$ 全表读取、JSON 序列化/反序列化与全量 SHA-256**（每增加 5,000 行，单对耗时线性增加 ~`48 ms`）。

### 3.2 `authorization_budget.py` 并发阶梯压测（$C \in \{1, 6, 8, 10, 12\}$，每线程 3 对 `begin+finish`）

| 账本行数 $N$ | 并发度 $C$ | 总操作对数 | 总耗时 | 有效吞吐（pairs/s） | 单对 p50 延迟 | 单对 p95 延迟 | 单对 Max 延迟 |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 1,000 | 1 | 3 | 0.032 s | 94.05 | 10.51 ms | 10.67 ms | 10.67 ms |
| 1,000 | 6 | 18 | 0.191 s | 94.39 | 62.85 ms | 63.28 ms | 63.68 ms |
| 1,000 | 8 | 24 | 0.249 s | 96.47 | 82.33 ms | 83.86 ms | 83.93 ms |
| 1,000 | 10 | 30 | 0.302 s | 99.22 | 98.48 ms | 103.24 ms | 103.25 ms |
| 1,000 | 12 | 36 | 0.371 s | 96.96 | 121.33 ms | 124.36 ms | 124.45 ms |
| 5,000 | 1 | 3 | 0.148 s | 20.22 | 48.90 ms | 50.65 ms | 50.65 ms |
| 5,000 | 6 | 18 | 0.881 s | 20.44 | 289.56 ms | 293.54 ms | 298.14 ms |
| 5,000 | 8 | 24 | 1.182 s | 20.31 | 392.92 ms | 398.53 ms | 398.79 ms |
| 5,000 | 10 | 30 | 1.453 s | 20.65 | 482.61 ms | 485.32 ms | 485.36 ms |
| 5,000 | 12 | 36 | 1.763 s | 20.41 | **584.37 ms** | **589.51 ms** | **589.79 ms** |

> **排队放大效应**：由于 `flock(LOCK_EX)` 完全串行化所有调用，总吞吐被锁死在 $1 / T_{\text{pair}}(N)$（$N=1,000$ 时 ~96 pairs/s；$N=5,000$ 时 ~20.4 pairs/s；$N=10,000$ 外推 ~10.4 pairs/s），并发延迟严格按 $C \times T_{\text{pair}}(N)$ 线性放大。若单次用户对话触发 1 次城市解析 + 2 次工具 + 2 次模型（共 5 对账本操作），在 $N=10,000, C=12$ 时仅账本排队即可累积 ~5.7 秒，**确如 `NEW-001` 所判，会比 PG17 连接池更早触发吞吐悬崖**。

### 3.3 `provider.py:766` 传输层微基准（60 次调用，Loopback TLS 1.3 + `h11`）

| 测量项 | 实测均值 / p50 | p95 | 相对单次 LLM 推理（2,000 ms）占比 |
|---|---:|---:|---:|
| `asyncio.new_event_loop()` + `loop.close()`（200 次均值） | **0.0097 ms** | — | 0.0005% |
| `tls_context()` 加载 `certifi.where()` CA 束（60 次均值） | **2.230 ms** | — | 0.11% |
| Loopback TLS 1.3 `Connection: close`（复用 `SSLContext`） | **0.963 ms** | 1.104 ms | 0.05% |
| Loopback TLS 1.3 `Connection: keep-alive`（单连接复用） | **0.144 ms** | 0.158 ms | 0.007% |
| **公网估算补充（HK → DeepSeek/DashScope，RTT 10–35 ms）** | **~20–70 ms**（TCP 1 RTT + TLS 1.3 1 RTT） | — | **1%–3.5%** |

---

## 四、安全与计量红线评估

### 4.1 为什么 `provider.py` 必须保留单请求单连接 + `Connection: close`（不启用 Keep-Alive 连接池）

1. **ADR-0003 计量唯一性红线**：`MeteredDashScopeProvider` 严禁自动重试——一旦请求字节可能到达上游，就必须保持 `INTENT`（`UNKNOWN`）并占用预算冻结，绝不盲目重发。HTTP/1.1 Keep-Alive 连接池存在经典的 **stale half-close race**：服务端在空闲超时窗口恰好发送 `FIN/RST`，客户端在收到前把新 `POST /chat/completions` 写入内核 socket 缓冲，随后读到 `EOF`/`ECONNRESET`。由于无法区分是“旧连接已关、请求未达上游”还是“请求已达上游后被断连”，若遵循 ADR-0003 不重试就会人为抬高 `UNKNOWN` 故障率与预算冻结率；若自动重试则直接违反 ADR-0003 的零重复计费不变量。
2. **跨租户响应串扰（Response Smuggling）风险**：`_m4_wire` 在异常、超时或调用方提前关闭流时直接执行 `writer.transport.abort()` 强制丢弃 TCP 流，确保绝不会把上一个租户未消费完的 SSE 字节残留到下一个租户的响应中。连接池复用会把异常回收复杂度直接暴露在多租户安全边界上。
3. **收益成本比极差**：实测事件循环建拆仅 `0.01 ms`，TLS 上下文仅 `2.23 ms`，即便算上公网 2 RTT 也仅省 `20–70 ms`（不足总响应时间的 3%），远不足以抵消上述计量与多租户隔离风险。

### 4.2 为什么 `authorization_budget.py` 不在本薄 PR 中改写

1. **跨进程防重放双存储协议不可破坏**：`HK_PRODUCER` 模式依赖 `adoption.lock`（`flock`）+ `/control/budget/adoption.json`（`WRITE_INTENT` → SQLite `COMMIT` → `ADOPTED`）+ 全量 `attempts_sha256` 校验，任何弱化 `synchronous=FULL`、改为 `WAL`、或跳过 `attempts_sha256` 的改动都会改变掉电一致性与备份恢复后防重放契约，并影响 `deploy/hk/` 恢复与校验工具链。
2. **后续受控优化演进路径（建议单开独立审批 PR）**：
   - **立即可执行的运维护栏（零代码风险）**：在 HK 观测中监控 `attempt` 行数；当活跃账本接近 `2,000` 行（12 并发 `begin+finish` p95 ≈ `250 ms`）时，通过既有审批流程轮转账期归档旧账本，确保生产账本远离 $N \ge 5,000$ 的吞吐悬崖。
   - **Phase 1（零协议变更，预计降 ~35% CPU）**：在同一次 `mutation()` 内，把 `require_producer()` 已全量读出的 `rows` 传给 `authorization_usage(rows)` 复用，消除 `begin()` 中的第二次全表扫描；并在 `attempt` 表上新增表达式索引 `CREATE INDEX IF NOT EXISTS attempt_model_receipt_sha ON attempt(json_extract(receipt, '$.receipt_sha256')) WHERE kind='model' AND receipt IS NOT NULL`（只增索引、不改任何表数据与 `journal_state` 摘要，彻底消灭 `finish()` 的全表 `json_extract` 扫描）。
   - **Phase 2（需独立审批 + HK 恢复演练）**：升级 `adoption.json` 至 v2，以只增不可变汇总表 + 运行哈希链（running hash chain）替代每次 4× 全表 `journal_state()`，同时保持 `PRAGMA synchronous=FULL` 与 `WRITE_INTENT`/`ADOPTED` 双存储围栏不变，将单次 `mutation()` 从 $O(N)$ 降至 $O(1)$（`< 2 ms` 恒定延迟）。

---

## 五、结论落地清单

- [x] `NEW-001` 微基准压测与安全红线评估完成并落盘本文档；
- [x] `authorization_budget.py` 计量红线 100% 保持原样，未削弱 `flock` / `synchronous=FULL` / `attempts_sha256`；
- [x] `provider.py` 保持单请求单连接 + `Connection: close` + `writer.transport.abort()`，未引入有计量风险的 Keep-Alive 连接池（仅在异常路径附带只读 `http_status` 供 `external_guard` 区分 4xx/5xx，并同步更新 `c0.source.json`）；
- [x] **Phase 1 专项落地（2026-12-26，`perf/new-001-budget-phase1-index-reuse`）**：零协议变更读复用 + `attempt_model_receipt_sha` 局部表达式索引 + 无感 `sublimits` 热路径去冗余 + 经审批旧账本安全归档轮转工具与 Runbook（见第六节）。

---

## 六、Phase 1 落地优化与前后实测对比（2026-12-26）

### 6.1 香港 2C8G 实盘触发背景与 Phase 1 改动范围

2026-12-26 香港线上 `m4-outflows.sqlite` 实测已累积 **`5,608` 行**（`ADOPTED_SUBLIMITS_1` 模式），在 HK 2C8G ESSD 隔离副本上单次 `journal_state() = 20.34 ms`、`authorization_usage() = 52.56 ms`、单对 `begin+finish p50 = 144.4 ms`、`c=12` p95 飙升至 **`2,302.4 ms`**（吞吐锁死 `~6.0–6.7 pairs/s`）。

本 Phase 1 专项改动在 **100% 保留 `fcntl.flock(LOCK_EX)`、`PRAGMA synchronous=FULL`、`WRITE_INTENT → SQLite COMMIT → ADOPTED / ADOPTED_SUBLIMITS_1` 双存储锚点协议与 `attempts_sha256` / `sublimits_sha256` 逐字节等价性** 的前提下，落地四项零协议变更优化：

1. **同事务读复用（`backend/usage/cj_usage/authorization_budget.py`）**：`mutation()` 内 `require_producer(db)` 调用 `_read_journal_state(db)` 读取 `attempt` 全表后，经线程局部快照（绑定 `(db, db.total_changes)`）将 `rows` 传递给 `begin()` 中的 `authorization_usage(db, rows=rows)` 复用（并向后兼容原 `authorization_usage(db)` 签名，同时自动惠及 8 个子服务 `*_budget.py` 模块），彻底消除 `begin()` 中的第二次全表扫描；
2. **`journal_state` 与 `_price_receipt` 零语义变更热路径优化**：
   - 对只读不可变的 `(id, kind, input_sha, state, receipt)` 5-元组字符串行使用严格有界 LRU 编码缓存（`maxsize=12_288`），拼接 `b'[' + b','.join(parts) + b']'` 后全量 SHA-256，与 `canonical(rows)` 逐字节完全等价；
   - `_price_receipt` 预编译 64-hex 正则、消除每行 5 次模块 `import` 与字典重建，并对默认不可变费率表下的 `(kind, raw)` 计价结果启用有界 LRU 缓存（`maxsize=12_288`；任意定价常量 monkeypatch 自动绕过）；
   - `backend/usage/cj_usage/sublimits.py` 新增 O(1) `is_active(db)` 消除 `begin()` 内冗余 `snapshot(db)` 全表扫描；对无独立线额（全部策略字段为 `None`）的 `A`/`B` 线在 `admit()` 中跳过未使用的 `usage(db, line)` JOIN 扫描（`C`/`L`/`E`/`F` 等有限额线路逻辑 100% 不变）；
3. **`attempt_model_receipt_sha` 局部表达式索引（零数据/零哈希变更）**：
   - 在可写初始化路径幂等创建（对既有 HK 账本在 `adoption.lock` + `BEGIN IMMEDIATE` + `require_producer(db)` 下创建，对已封存 `transfer.json` 的 Mac 账本绝不写入）：
     ```sql
     CREATE INDEX IF NOT EXISTS attempt_model_receipt_sha
     ON attempt(json_extract(receipt, '$.receipt_sha256'))
     WHERE kind='model' AND receipt IS NOT NULL
     ```
   - `finish()` 查重 SQL 显式补齐 `AND receipt IS NOT NULL`（与原语义 100% 等价，使 SQLite 查询规划器证明局部索引谓词），彻底消灭全表 `json_extract` 扫描；
4. **经审批的旧账本安全归档轮转工具与 Runbook**：
   - 新增 `deploy/hk/budget_ledger_archive.py`（`plan` / `rotate` / `verify`）、单测 `deploy/tests/test_budget_ledger_archive.py` 与运维手册 [`docs/release/hk-budget-ledger-archive-runbook.md`](./hk-budget-ledger-archive-runbook.md)，支持在停 `worker` 维护窗口、经 JT 审批后先备份再归档将活跃账本安全控制在 `< 1,000` 行（默认 `800` 行），并通过 `CJ_M4_LIMITS_JSON` 保守收紧累计上限，确保 ADR-0003 冻结与 `sublimits` 精确守恒、绝不在生产静默删行。

### 6.2 `EXPLAIN QUERY PLAN` 与 `attempts_sha256` 逐字节一致性证明

测试环境：macOS（Apple Silicon NVMe）, CPython `3.14.7`, SQLite `3.53.4`, `origin/main @ 4ebba2980`（Baseline）vs `perf/new-001-budget-phase1-index-reuse`（Phase 1）同数据集对照：

- **`finish()` 查重 `EXPLAIN QUERY PLAN`**：
  - 优化前：`SCAN attempt`（`N=5,608` 耗时 **`1.4267 ms`**）
  - 优化后：`SEARCH attempt USING INDEX attempt_model_receipt_sha (<expr>=?)`（`N=5,608` 耗时 **`0.0043 ms`**，**331× 加速**）
- **哈希逐字节一致性（`hashes_byte_identical = true`）**：
  - `N=800`：`attempts_sha256 = ff19c59c3ad019ef...`、`sublimits_sha256 = 9c20bc8e16a02e7a...`（前后完全一致）
  - `N=1,000`：`attempts_sha256 = 152a4bc59d16717e...`、`sublimits_sha256 = bae4dee7d9b7b9c0...`（前后完全一致）
  - `N=5,608`：`attempts_sha256 = 64e45a20b3030ed7...`、`sublimits_sha256 = f0482fffdfcca7ee...`（前后完全一致）

### 6.3 单对操作前后对比（`HK_PRODUCER`, 串行 $C=1$）

| 场景（账本行数 / 锚点模式） | `journal_state` (1×) 前 → 后 | `authorization_usage` (1×) 前 → 后 | `finish` 查重 前 → 后 | `begin()` p50 前 → 后 | `finish()` p50 前 → 后 | **`begin+finish` p50 前 → 后** | 降幅 / 倍数 |
|---|---:|---:|---:|---:|---:|---:|---:|
| `N=1,000`（`ADOPTED`） | 1.29 → **0.77 ms** | 2.64 → **0.45 ms** | 0.193 → **0.0043 ms** | 6.01 → **2.63 ms** | 3.58 → **2.43 ms** | 9.59 → **5.10 ms** | **-46.8%（1.88×）** |
| `N=1,000`（`ADOPTED_SUBLIMITS_1`） | 1.34 → **0.77 ms** | 2.64 → **0.46 ms** | 0.228 → **0.0044 ms** | 10.84 → **3.37 ms** | 4.80 → **3.19 ms** | 15.74 → **6.58 ms** | **-58.2%（2.39×）** |
| `N=5,608`（`ADOPTED`） | 8.08 → **5.13 ms** | 14.45 → **2.80 ms** | 1.332 → **0.0041 ms** | 33.34 → **12.42 ms** | 19.20 → **11.68 ms** | 52.87 → **24.07 ms** | **-54.5%（2.20×）** |
| **`N=5,608`（`ADOPTED_SUBLIMITS_1`，香港实盘态）** | 8.41 → **5.20 ms** | 14.30 → **2.80 ms** | 1.427 → **0.0043 ms** | 59.94 → **17.23 ms** | 26.24 → **16.13 ms** | **86.02 → 33.43 ms** | **-61.1%（2.57×）** |
| **归档轮转后 `N=800`（`ADOPTED_SUBLIMITS_1`）** | 8.41 → **0.62 ms** | 14.30 → **0.38 ms** | 1.427 → **0.0042 ms** | 59.94 → **2.89 ms** | 26.24 → **2.70 ms** | **86.02 → 5.57 ms** | **-93.5%（15.4×）** |

> 注：表中 `authorization_usage` 列为独立调用 `authorization_usage(db)`（含一次 SQL 读）的耗时；在 `begin()` 内部因直接复用 `require_producer(db)` 已读取的 `rows`，实际零 SQL 全表扫描（单测 `test_begin_reuses_require_producer_rows_without_second_attempt_full_scan` 通过 SQLite `set_trace_callback` 验证 `SELECT kind,state,receipt FROM attempt` 执行次数为 `0`）。

### 6.4 并发阶梯前后对比（$C \in \{1, 6, 8, 10, 12\}$，每线程 3 对 `begin+finish`）

#### A. 香港实盘态 `ADOPTED_SUBLIMITS_1`（`N=5,608`、`N=1,000` 及归档后 `N=800`）

| 场景 | 并发 $C$ | 吞吐（pairs/s）前 → 后 | p50 延迟 前 → 后 | p95 延迟 前 → 后 | Max 延迟 前 → 后 |
|---|---:|---:|---:|---:|---:|
| `N=5,608`（实盘不归档） | 1 | 11.72 → **29.46**（2.51×） | 84.95 → **33.87 ms** | 85.89 → **33.87 ms** | 85.89 → **33.87 ms** |
| `N=5,608`（实盘不归档） | 6 | 11.67 → **30.06**（2.58×） | 509.77 → **198.81 ms** | 518.73 → **200.40 ms** | 518.73 → **200.40 ms** |
| `N=5,608`（实盘不归档） | 8 | 11.70 → **29.94**（2.56×） | 682.29 → **266.15 ms** | 685.22 → **268.15 ms** | 685.64 → **268.44 ms** |
| `N=5,608`（实盘不归档） | 10 | 11.70 → **26.66**（2.28×） | 854.51 → **368.35 ms** | 855.83 → **379.40 ms** | 856.81 → **379.56 ms** |
| **`N=5,608`（实盘不归档）** | **12** | **11.71 → 27.83（2.38×）** | **1,026.21 → 430.42 ms** | **1,027.62 → 431.68 ms** | **1,027.87 → 431.71 ms** |
| `N=1,000` | 1 | 66.38 → **150.24**（2.26×） | 14.81 → **6.61 ms** | 15.41 → **6.64 ms** | 15.41 → **6.64 ms** |
| `N=1,000` | 6 | 63.93 → **148.20**（2.32×） | 90.99 → **40.09 ms** | 97.85 → **40.52 ms** | 97.85 → **40.52 ms** |
| `N=1,000` | 8 | 65.38 → **148.51**（2.27×） | 120.29 → **53.26 ms** | 125.62 → **54.20 ms** | 125.69 → **54.28 ms** |
| `N=1,000` | 10 | 64.22 → **135.08**（2.10×） | 155.08 → **70.63 ms** | 155.67 → **76.34 ms** | 155.95 → **78.62 ms** |
| **`N=1,000`** | **12** | **63.70 → 146.01（2.29×）** | **188.14 → 80.08 ms** | **188.98 → 81.63 ms** | **189.05 → 85.01 ms** |
| **归档后 `N=800` vs 原 `N=5,608`** | **1** | **11.72 → 178.92（15.3×）** | **84.95 → 5.45 ms** | **85.89 → 5.74 ms** | **85.89 → 5.74 ms** |
| **归档后 `N=800` vs 原 `N=5,608`** | **6** | **11.67 → 177.96（15.2×）** | **509.77 → 33.42 ms** | **518.73 → 33.73 ms** | **518.73 → 33.73 ms** |
| **归档后 `N=800` vs 原 `N=5,608`** | **8** | **11.70 → 176.34（15.1×）** | **682.29 → 44.74 ms** | **685.22 → 46.48 ms** | **685.64 → 46.56 ms** |
| **归档后 `N=800` vs 原 `N=5,608`** | **10** | **11.70 → 172.28（14.7×）** | **854.51 → 57.05 ms** | **855.83 → 59.17 ms** | **856.81 → 59.39 ms** |
| **归档后 `N=800` vs 原 `N=5,608`** | **12** | **11.71 → 173.58（14.8×）** | **1,026.21 → 68.46 ms** | **1,027.62 → 69.01 ms** | **1,027.87 → 69.03 ms** |

#### B. 基础模式 `ADOPTED`（无 `sublimits`，同第三节基线口径对照）

| 场景 | 并发 $C$ | 吞吐（pairs/s）前 → 后 | p50 延迟 前 → 后 | p95 延迟 前 → 后 | Max 延迟 前 → 后 |
|---|---:|---:|---:|---:|---:|
| `N=5,608` | 1 | 20.31 → **41.30**（2.03×） | 49.51 → **24.06 ms** | 49.72 → **24.41 ms** | 49.72 → **24.41 ms** |
| `N=5,608` | 6 | 20.06 → **39.70**（1.98×） | 293.86 → **145.13 ms** | 301.73 → **162.97 ms** | 301.73 → **162.97 ms** |
| `N=5,608` | 8 | 19.97 → **41.23**（2.06×） | 397.72 → **193.08 ms** | 406.80 → **194.10 ms** | 407.53 → **194.57 ms** |
| `N=5,608` | 10 | 19.41 → **40.58**（2.09×） | 507.16 → **246.06 ms** | 522.48 → **248.39 ms** | 522.66 → **248.78 ms** |
| **`N=5,608`** | **12** | **18.94 → 40.97（2.16×）** | **621.29 → 290.97 ms** | **658.61 → 294.11 ms** | **659.12 → 294.21 ms** |
| `N=1,000` | 1 | 101.30 → **194.08**（1.92×） | 9.80 → **5.09 ms** | 9.82 → **5.20 ms** | 9.82 → **5.20 ms** |
| `N=1,000` | 6 | 99.89 → **195.23**（1.95×） | 59.56 → **30.43 ms** | 61.42 → **31.00 ms** | 61.42 → **31.00 ms** |
| `N=1,000` | 8 | 100.28 → **194.39**（1.94×） | 78.81 → **40.92 ms** | 79.30 → **41.08 ms** | 80.90 → **41.16 ms** |
| `N=1,000` | 10 | 99.51 → **196.07**（1.97×） | 99.87 → **50.31 ms** | 100.90 → **51.26 ms** | 101.43 → **51.29 ms** |
| **`N=1,000`** | **12** | **100.86 → 195.06（1.93×）** | **116.86 → 60.99 ms** | **119.59 → 61.71 ms** | **119.77 → 61.71 ms** |

> **香港 2C8G ESSD 推算收益**：在 HK 2C8G 上仅部署 Phase 1 代码（不归档、`N=5,608`）预计可将 `begin+finish` 串行 CPU 耗时削减约 **58%–61%**；在维护窗口经审批完成旧账本归档轮转（`N=5,608 → 800`）后，CPU 全表扫描开销再降 ~85%，叠加云盘 ESSD 6 次 `fsync` 固定开销（约 `6–15 ms`），单对 `begin+finish` 预计从 `144.4 ms` 降至 **`~18–30 ms`**，`c=12` 吞吐由 `~6.0–6.7 pairs/s` 提升至 **`~33–55 pairs/s`**，彻底解除 2C8G 调高并发的账本硬瓶颈。
