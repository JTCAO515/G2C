# 公开发售前并发压测、供应商降级/回滚演练与安全隐私穿透复核 Runbook（#3653）

> **当前状态**：离线工程套件已交付并通过单测；**香港生产机升配（#3647，目标 ≥4C8G）后的实机压测、供应商切换实测、数据库跨账号 RLS 实库穿透与记忆撤回回读仍待执行**（因此关联 PR 使用 `Refs #3653`，不关闭 Issue #3653）。

## 1. 范围与现实边界说明

本 Runbook 配套纯新增工程套件：
- `tooling/launch_readiness/drills.py`（压测统计、连接池容量与 `M4_DB_CHECKOUT_SUMMARY` 解析、供应商故障切换/回滚演练编排器、PII 日志穿透扫描器、RLS/擦除迁移静态审计）
- `backend/cj_api/tests/test_launch_readiness_drills.py`（离线确定性单测与跨模块安全穿透测试）

### 已接入现网 vs. 离线编排边界
- **已接入现网代码**：
  - 防刷、限流、封禁、豁免与日预算熔断：`backend/cj_api/public_launch_guard.py`
  - 护照/银行卡 PAN/CVV/DOB 检测与脱敏：`backend/cj_api/commerce/orders/pii_guard.py`
  - 模型入参证件号脱敏：`backend/cj_api/lio_safety_gate.py`（`CJ_LIO_HARNESS_PII_MASK=1`）
  - 外部供应商熔断与令牌桶：`backend/cj_api/external_guard.py`（`CircuitBreaker` / `TokenBucket`）
  - 上游状态码分类（402/429/504）：`backend/cj_api/travel_provider.py`
  - 连接池上限与并发守卫：`backend/cj_api/supabase_test_database.py`、`backend/cj_api/worker_concurrency.py`（`PEAK_CONNECTIONS=7`）
  - 结构化日志脱敏：`deploy/hk/access_log.py`、`deploy/hk/lio_log.py`
  - 应用发布/回滚门禁：`deploy/hk/application_release.py`
- **关键工程事实（严禁误判）**：
  - 当前 `backend/cj_api/real_services.py` 中 `CJ_MODEL_PROVIDER` 为**进程级静态配置**（`dashscope` 或 `deepseek`，默认 `dashscope`；`deepseek` 仅承接 `MODEL-TOOL-TURN-STREAM@2` 自由文本回答，结构化调用仍走 `dashscope`）。
  - 因此 `failover-drill` 子命令当前验证的是**故障分类、熔断器状态机、双供应商全挂保守兜底、成本熔断预拦截与 `compose.env` 回滚对称性**（`live_provider_auto_failover_wired=false`）；现网如遇 DeepSeek 欠费/故障，须按第 4 节执行手动切回 `CJ_MODEL_PROVIDER=dashscope` 并重启 `worker`（或后续单开 PR 将运行时自动切换接入 `real_services.py`）。

---

## 2. 安全门控与执行前检查

`tooling/launch_readiness/drills.py` 默认处于 `--dry-run` 模式（**零外网流量**）。对任何**非 loopback** 目标发起 `--live` 压测，必须同时满足双门控：
1. `--allow-target-host <精确主机名>`（禁止通配符、禁止后缀匹配、禁止 URL 内嵌凭据）
2. `--confirm-drill`

执行实机验证前确认：
- [ ] #3647 香港生产机已完成升配至 **≥4C8G**，且记录了升配前后基线。
- [ ] 已公告维护/演练窗口，且确认 `deploy/hk/application_release.py` 对应的部署锁空闲。
- [ ] `CJ_LLM_DAILY_BUDGET_USD` 与 `CJ_LLM_COST_BREAKER_FORCE_OPEN=off` 已显式配置（禁止未配预算或无限预算跑压测）。
- [ ] 已留存当前线上镜像 SHA（`OLD_SHA`）与 `compose.env` 备份（权限 `0600`），且输出报告一律写入新文件（工具采用 `O_EXCL` + `0600`，绝不覆盖历史证据）。
- [ ] **紧急止损开关**：随时可将 `CJ_LLM_COST_BREAKER_FORCE_OPEN=on` 立即熔断全部模型调用（返回 `503 service_budget_paused`，不影响账号注销与订单查询/退款豁免路径）。

---

## 3. 阶段一：并发问答与 Postgres 连接池 P95 压测

### 3.1 离线基准与连接池容量评估（升配前/后均可复跑）

```bash
cd /Users/jtsm5p/Antigravity/G2C-wt-3653
PYTHONPATH=backend:. .venv/bin/python -B -m tooling.launch_readiness.drills all \
  --output ./launch-drill-offline-$(date -u +%Y%m%dT%H%M%SZ).json
```

评估目标连接池配比（参考 `PEAK_CONNECTIONS=7`，`POOL_MAX=8`、`LARGE_POOL_MAX=32`、`XLARGE_POOL_MAX=140`）：

```bash
# 例：4C8G+ 目标配置（api 池 8，worker 池 28，PG max_connections=100，worker 并发 4）
PYTHONPATH=backend:. .venv/bin/python -B -m tooling.launch_readiness.drills pool-check \
  --api-pool 8 \
  --worker-pool 28 \
  --pg-max-connections 100 \
  --worker-concurrency 4 \
  --db-log /path/to/worker-checkout.log \
  --max-db-p95-ms 50
```

> 若 `worker_pool_size > 8`，需显式开启 `CJ_BETA_DB_POOL_LARGE=1`（>32 需 `CJ_BETA_DB_POOL_XLARGE=1`）；若 `api_pool + worker_pool + 10(管理预留) > PG max_connections`，门禁直接失败。

### 3.2 升配后香港机实测（先 loopback，再双门控）

1. **容器内 / 本机 loopback 健康端点与并发基线**（不消耗模型配额）：

```bash
# 先 dry-run 确认参数
PYTHONPATH=backend:. python3 -B -m tooling.launch_readiness.drills load \
  --target-url http://127.0.0.1:8765/health/ready \
  --requests 200 --concurrency 20 --max-p95-ms 250 --max-error-rate 0.01

# 确认无误后加 --live（仅 loopback 免双门控）
PYTHONPATH=backend:. python3 -B -m tooling.launch_readiness.drills load \
  --live --target-url http://127.0.0.1:8765/health/ready \
  --requests 200 --concurrency 20 --max-p95-ms 250 --max-error-rate 0.01 \
  --output /srv/g2c-beta/probes/load-loopback-$(date -u +%Y%m%dT%H%M%SZ).json
```

2. **公网入口双门控压测**（仅在获批演练窗口执行）：

```bash
PYTHONPATH=backend:. python3 -B -m tooling.launch_readiness.drills load \
  --live \
  --target-url https://api-beta.go2china.space/health/ready \
  --allow-target-host api-beta.go2china.space \
  --confirm-drill \
  --requests 120 --concurrency 12 --max-p95-ms 500 --max-error-rate 0.01 \
  --output /srv/g2c-beta/probes/load-public-$(date -u +%Y%m%dT%H%M%SZ).json
```

3. **并发问答 + 连接池 `M4_DB_CHECKOUT_SUMMARY` 复核**：
   - 使用 4 个独立合成测试账号并发发起受预算封顶的真实问答请求，观察 `docker logs g2c-beta-worker-1` 中的：
     - `LIO_WORKER_CONCURRENCY configured=4 effective=4 pool=28`
     - `M4_DB_CHECKOUT_SUMMARY pooled=true count=... p50_ms=... p95_ms=... max_ms=...`
     - 检查是否出现 `M4_DB_CHECKOUT_SLOW`（单次借连接 ≥500ms）
   - 将窗口期日志导出并交给 `pool-check --db-log ...` 汇总判定。

---

## 4. 阶段二：单供应商降级与一键回滚演练

### 4.1 离线故障矩阵验证

```bash
PYTHONPATH=backend:. .venv/bin/python -B -m tooling.launch_readiness.drills failover-drill
```

覆盖 5 个确定性场景：
1. 主供应商 `deepseek` 返回 HTTP `402`（欠费）→ 立即打开熔断器 → 自动切换 `dashscope` → 后续请求绕过 `deepseek`。
2. 主供应商 `deepseek` 超时（`TimeoutError` / `504`）→ 达到阈值打开熔断器 → 切换 `dashscope` → 冷却窗结束后半开探测恢复回切 `deepseek`。
3. 双供应商同时不可用 → 返回 `cj_api.lio_harness.failure.CONSERVATIVE` 保守文案，显式标记 `all_providers_unavailable`，不丢回合。
4. `GlobalDailyCostBreaker` 日预算耗尽 → 返回 `503 service_budget_paused`，上游供应商调用次数为 `0`。
5. `compose.env` 回滚计划校验 → 模拟 `CJ_BETA_IMAGE=g2c-beta:<CUR>` → `<OLD>` 并核验往返 SHA-256 对称性。

### 4.2 香港生产机手动供应商降级演练（DeepSeek → DashScope）

> 执行窗口内保持无在途 `running` RUN，记录演练起止 UTC 时间。

1. 备份 `/srv/g2c-beta/worker.env`（`0600`），确认 `CJ_MODEL_API_KEY`（DashScope）可用。
2. 将 `CJ_MODEL_PROVIDER` 切换为 `dashscope`（或临时注释 `CJ_MODEL_PROVIDER=deepseek`）。
3. 仅重启 `worker`：`docker compose --env-file /srv/g2c-beta/compose.env -f /srv/g2c-beta/deploy/hk/compose.yaml -f /srv/g2c-beta/deploy/hk/compose.local-pg.yaml up -d --no-deps worker`。
4. 用合成测试账号发起 1 条 Lio 问答，确认成功回复且 `access_log` 无新增 5xx、`/lio-log` 正常。
5. 演练结束按原备份恢复 `worker.env` 并重启 `worker`，再次探活 `/health/ready`。

### 4.3 一键应用回滚演练（遵循 `deploy/hk/application_release.py` 不变量）

1. **如涉及迁移回滚**：先停 `api` 与 `worker`，执行只读预检：
   ```bash
   python -B -m deploy.hk.demo_schema --check-rollback <N>
   ```
   任何报错（表非空、`DROP SCHEMA`/`TRUNCATE`/`DELETE FROM` 或保留数据未清空）**立即停止并上报 JT**，严禁强行 `down`。
2. **纯应用镜像回滚**（无 schema 变化）：
   - 确认 `global_pending == 0`、`global_active == 0`、无 `queued/running/publishing` 后台任务、无 `pending/inflight` 记忆任务。
   - 使用留存的 `compose.before-app-<SOURCE>-<SHA>.env` 恢复 `CJ_BETA_IMAGE=g2c-beta:<OLD_SHA>`（纯 LF，且文件内仅包含 `CJ_BETA_IMAGE` 与 `CJ_BETA_OPERATOR_IMAGE` 两条选择器；`CJ_MODEL_PROVIDER` 仅归属 `worker.env`）。
   - 执行 `docker compose ... up -d --no-deps api worker`，等待 `api` 健康状态为 `healthy` 且 `worker` 为 `running`。
   - 核对回滚前后账本摘要与 `control/budget/adoption.json` 字节一致。
   - 记录实际回滚耗时（RTO 目标 ≤5 分钟）。

---

## 5. 阶段三：跨账号 RLS、日志 PII 脱敏与记忆撤回擦除穿透复核

### 5.1 离线穿透自检与迁移静态审计

```bash
PYTHONPATH=backend:. .venv/bin/python -B -m tooling.launch_readiness.drills security-smoke
```

### 5.2 实库跨账号 RLS 隔离穿透复核（必须在香港 PG17 上执行）

使用**非超级用户运行角色 `cj_m1_runtime`**（严禁使用 `postgres` superuser，否则绕过 RLS），准备两个合成测试账号 `SCOPE_A`、`SCOPE_B`：

```sql
BEGIN;
SET LOCAL ROLE cj_m1_runtime;
SELECT set_config('cj.message_scope', '<SCOPE_A>', true);
-- 预期：只能看到 SCOPE_A 的数据；显式 WHERE scope = '<SCOPE_B>' 必须返回 0 行
SELECT count(*) FROM cj_message_chat WHERE scope = '<SCOPE_B>';
SELECT count(*) FROM cj_memory_item  WHERE scope = '<SCOPE_B>';
SELECT count(*) FROM cj_memory_source WHERE scope = '<SCOPE_B>';
-- 预期：未设置 cj.message_scope 时也返回 0 行（fail-closed）
SELECT set_config('cj.message_scope', '', true);
SELECT count(*) FROM cj_memory_item;
-- 预期：跨账号 INSERT/UPDATE 必须被 WITH CHECK 拒绝报错
ROLLBACK;
```

### 5.3 日志 PII 脱敏扫描

对近期 `access-YYYY-MM-DD.jsonl` 与 `lio-api/worker-YYYY-MM-DD.jsonl` 以及容器日志采样运行扫描器（扫描器报告**绝不回显命中的敏感原值**）：

```bash
PYTHONPATH=backend:. python3 -B -m tooling.launch_readiness.drills scan-logs \
  --input /srv/g2c-beta/lio-log/lio-worker-$(date -u +%Y-%m-%d).jsonl
```

检查项：
- `finding_count == 0`（无护照号、Luhn 有效卡号、CVV、邮箱、中国手机号、Bearer/API Key、明文非 loopback IP、DOB 键、未脱敏 `LIO_*` `subject/scope/text/prompt/reply/answer`）。
- 已知内部 32 位十六进制不透明 ID（`co_`/`cl_`/`sb_`/`ac_`/`ed_`/`er_`/`med_`）不产生误报（对应 #3663）。
- 确认 `CJ_LIO_HARNESS_PII_MASK=1` 在目标环境已启用。

### 5.4 记忆撤回与即时擦除穿透复核

1. 在香港库容器内运行只读回读工具（严禁打印原始文本或账号 ID）：
   - `deploy/hk/memory_erasure_readback_tool.py`
2. 核对结果满足：
   - `orphans.without_cleanup == 0`（不存在写入 `cj_memory_erasure_fence` / `cj_memory_erasure_manifest` 但未创建清理任务的孤儿擦除）。
   - `missed == 0`（已完成擦除的历史模型输入中，不存在残留的已撤回 `source_id`）。
   - 撤回后 `cj_memory_item.status == 'withdrawn'`、`cj_memory_source.active == false`，且 `cj_memory_scope.epoch` 递增；在后续回合上下文中不再复现已撤回内容。
   - 账号封禁时，注销/擦除（`/v1/account/delete`、`/v1/account-cleanup-operations/*` 等）与订单查询/退款路径仍可正常访问，且路径穿越（`/v1/orders/../chat`、`/v1/orders/%2e%2e/chat`）被 403 拦截。

---

## 6. 公开发售验收门禁表

| 编号 | 验收项 | 门禁阈值 / 判定标准 | 验证命令 / 工具 | 当前状态 |
| --- | --- | --- | --- | --- |
| G1 | 连接池容量与并发守卫 | `api_pool + worker_pool + 10 ≤ PG max_connections` 且无 `over_limit` | `drills.py pool-check` | 离线通过，待升配后实核 |
| G2 | Postgres 借连接 P95 | `M4_DB_CHECKOUT_SUMMARY` `worst_p95_ms ≤ 50ms` 且 `slow_events == 0` | `drills.py pool-check --db-log` | 待 #3647 升配实测 |
| G3 | 健康探针并发 P95（loopback） | `requests=200, c=20` 下 `p95 ≤ 250ms`、`error_rate ≤ 1%` | `drills.py load --live`（loopback） | 待 #3647 升配实测 |
| G4 | 公网入口并发 P95（双门控） | `requests=120, c=12` 下 `p95 ≤ 500ms`、`error_rate ≤ 1%` | `drills.py load --live --allow-target-host ... --confirm-drill` | 待 #3647 升配实测 |
| G5 | 并发问答（4 账号同时运行） | `effective=4`、无池耗尽超时、无跨账号串话 | 合成账号并发 + `worker` 日志 | 待 #3647 升配实测 |
| G6 | 供应商 402/超时降级矩阵 | 5/5 离线场景通过；实机 DeepSeek→DashScope 手动切换可恢复 | `drills.py failover-drill` + 第 4.2 节 | 离线通过，待实机切换演练 |
| G7 | 一键回滚演练 | `compose.env` 往返 SHA 对称、账本一致、RTO ≤ 5 min | `verify_rollback_plan` + 第 4.3 节 | 离线通过，待实机回滚演练 |
| G8 | 跨账号 RLS 隔离 | 静态迁移无漏策略；实库 `cj_m1_runtime` 跨 scope 读返回 0 行、写被拒 | `security-smoke` + 第 5.2 节 SQL | 静态通过，待实库穿透 |
| G9 | 日志 PII 零泄露 | `scan-logs` `finding_count == 0` 且无明文密钥/证件/IP/邮箱/手机 | `drills.py scan-logs` | 离线通过，待线上日志扫描 |
| G10 | 记忆撤回与即时擦除 | `orphans.without_cleanup == 0`、`missed == 0`、封禁豁免与穿越阻断均正确 | `memory_erasure_readback_tool.py` + `security-smoke` | 离线通过，待实库回读 |
| G11 | 日预算硬熔断 | 未配默认 `$0` 返回 `503 service_budget_paused`，耗尽前零额外上游调用 | `security-smoke` + `failover-drill` | 离线通过 |

---

## 7. 止损触发条件与证据留存

- **立即止损/回滚触发**：任一门禁 G2–G5 连续 2 次不达标、出现任何 1 例跨账号数据可见（G8）、`scan-logs` 发现任意 1 条真实 PII/密钥（G9）、`memory_erasure_readback_tool.py` 出现 `missed > 0` 或 `without_cleanup > 0`（G10）。
- **止损顺序**：设置 `CJ_LLM_COST_BREAKER_FORCE_OPEN=on`（止血模型费用）→ 必要时按第 4.3 节回滚应用镜像 → 保留全部现场日志与证据文件（禁止删除 `/srv/g2c-beta/probes/` 与永久归档目录）→ 同步统筹与 JT。
