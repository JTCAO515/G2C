# 香港生产预算账本（`m4-outflows.sqlite`）安全归档轮转 Runbook

- **关联事项**：`NEW-001` Phase 1（`Refs #3653`, `Refs #2505`）
- **配套工具**：`deploy/hk/budget_ledger_archive.py`（单测：`deploy/tests/test_budget_ledger_archive.py`）
- **适用对象**：香港生产 `/srv/g2c-beta/budget/m4-outflows.sqlite` 与 `/srv/g2c-beta/control/budget/adoption.json`
- **运维目标**：当活跃账本行数接近或超过 `2,000` 行（如 2026-12-26 实盘已达 `5,608` 行）时，经 JT 显式审批后，将活跃账本安全轮转控制在 **`< 1,000` 行**（默认目标 `800` 行），将账本串行临界区延迟压低一个数量级，同时 **100% 守恒 ADR-0003、`sublimits` 与 M4 累计额度红线**。

---

## 一、绝对红线与守恒保证

1. **绝不在生产自动静默删行**：
   - `deploy/hk/budget_ledger_archive.py` 仅为手工运维工具，**不挂载于任何容器启动、定时任务或后台循环**。
   - `plan` 与 `verify` 强制使用 SQLite `?mode=ro` + `PRAGMA query_only=ON`，且校验回滚日志头字节（`0x01 0x01`，严禁 WAL）。
   - `rotate` 必须同时显式传入 `--apply`、`--approval-ref <审批单号>`、**尚不存在**的新目录 `--archive-dir <path>`，以及 `--common-env <path>` 或 `--current-limits-json <json>`（严禁在缺参时静默回退 `{}` 代码默认天花板，防止多轮轮转误放宽累计限额）；并通过 `fcntl.flock(LOCK_EX | LOCK_NB)` 校验 `adoption.lock` 空闲（若 `worker` 仍在运行持有锁则直接 fail-closed 退出）。
2. **零协议升级、零计量弱化**：
   - 100% 保留 `fcntl.flock(LOCK_EX)`、`PRAGMA synchronous=FULL`、`WRITE_INTENT → SQLite COMMIT → ADOPTED / ADOPTED_SUBLIMITS_1` 双存储锚点协议与 `adoption.json` 原有字段结构。
   - 轮转前后活跃账本均通过 `scripts/m4_budget_transfer.py:attempts()` 全行结构与摘要校验，并确保 `attempt_model_receipt_sha` 表达式索引存在。
3. **永久钉住（绝不归档出活跃库）的行类别**：
   - **所有未结 `INTENT`（`UNKNOWN`）行**：ADR-0003 红线，保留原始冻结额度；
   - **所有不可计价的 `RECEIVED` 行**（`_price_receipt(...) is None`）：保留保守全额冻结；
   - **所有带限额 `sublimits` 线路的行**（`L` / `C` / `E` / `F` 等任意策略字段非空的线路）：仅归档无独立线额、直走父天花板的 `A` / `B` 线路行，确保 `sublimits.usage(db, line)` 与 `C` 线冒烟基线策略 100% 逐字不变；
   - **所有不可通过 `CJ_M4_LIMITS_JSON` 收紧的固定限额行**：`fact`、`currency` 以及 `roadbook.1`、`menu.1`、`reminder.1` 服务子限额行；
   - **所有近 `keep_days`（默认 7 个自然日，最低 1 日）北京日期内的行**：防止任何按日配额（`DAILY_*`）被弱化；
   - **多阶段 `translation.1` 完整性保护**：若同一请求任一阶段被钉住或跨截断边界，整组请求全部保留，绝不拆半；
   - **最近至少 `min_keep_recent`（默认 200）行最新可归档行**：保留热重放窗口，且确保 `attempt` 表永不为空。
4. **累计额度精确 / 保守守恒（通过既有 `CJ_M4_LIMITS_JSON`）**：
   - **所有累计调用次数**（`model_calls`、`lio_place`、`lio_route`、`lio_weather`、`hotel`、`metro_nearby`、`transit`、`roadbook_amap`）按归档行数**精确扣减 1:1**；`nearby` 按三种 operation（`convert`/`search`/`reverse`）归档数的最大值扣减（严格不放宽任一 operation 剩余次数）。
   - **所有累计金额天花板**（`model_cny`、`tool_cny`、`translation_cny`）按归档固定点金额（`10^-7 CNY`）**向上取整到整元**（`ceil(archived_1e7 / 10_000_000)`）扣减。数学上严格保证：
     $$\text{轮转后剩余可用额度} \le \text{轮转前剩余可用额度}$$
     绝不因归档放宽哪怕 `10^-7 CNY` 的额度上限。
5. **先备份再归档、不可变离线审计证据留存**：
   - 变更活跃库前，先以 SQLite Online Backup API 完整落盘 `pre-rotation-m4-outflows.sqlite`（`0600` + `fsync`）并回读核验 `journal_state` 与 `sublimits.snapshot` 一致，同时原样留存 `pre-rotation-adoption.json`。
   - 将被归档行及其 `attempt_sublimit` 归属完整落盘至不可变 `archived-attempts.sqlite` 作为**离线审计证据**（在线 `receipt_sha256` / client `request_id` 查重覆盖活跃库保留窗口，历史累计额度守恒由收紧后的 `CJ_M4_LIMITS_JSON` 保障），并写入含全部文件 SHA-256、`current_overrides`、归档明细与 `recommended_effective_limits` 的 `archive-manifest.json`。

---

## 二、标准执行流程（维护窗口）

> **前提**：先通过离线演练（见第三节）验证新镜像内的工具与单测；生产执行必须先停 `worker` 确认空闲并获 JT 书面批准。

### 步骤 1：确认当前 `CJ_M4_LIMITS_JSON` 并生成只读预演计划（可在线只读执行）

```bash
# 显式读取当前 /srv/g2c-beta/common.env 中的 CJ_M4_LIMITS_JSON（若宿主机确未配置则显式传 '{}'）
CURRENT_LIMITS="$(grep '^CJ_M4_LIMITS_JSON=' /srv/g2c-beta/common.env | cut -d= -f2- || true)"
CURRENT_LIMITS="${CURRENT_LIMITS:-{}}"

docker compose --env-file /srv/g2c-beta/compose.env \
  -f /srv/g2c-beta/deploy/hk/compose.yaml \
  -f /srv/g2c-beta/deploy/hk/compose.local-pg.yaml \
  exec -T worker python -B -m deploy.hk.budget_ledger_archive plan \
    --journal-root /home/cj/.local/share/g2c/m4-real-services \
    --anchor /control/budget/adoption.json \
    --target-max-rows 800 \
    --min-keep-recent 200 \
    --keep-days 7 \
    --current-limits-json "${CURRENT_LIMITS}"
```

核对输出 JSON：
- `status == "READY_FOR_APPROVED_ROTATION"`（若为 `"NOOP_ALREADY_WITHIN_TARGET"` 则无需轮转）；
- `post_preview.attempt_count < 1000`（默认 `800`）；
- `archive_preview.pin_reason_counts` 中所有未结 `INTENT`、限额线 `C/L/E/F`、近期行均保留；
- 核对 `accounting.current_overrides` 与 `/srv/g2c-beta/common.env` 一致，记录 `plan_sha256` 与 `accounting.recommended_m4_limits_json`，提交 JT 审批。

### 步骤 2：获批后进入维护窗口，停止 `worker`（确认无在途 RUN）

1. 确认无 `queued/running` RUN 与 `pending/inflight` 后台任务。
2. 停止 `worker`（避免持有 `adoption.lock` 或并发写入账本）：
   ```bash
   docker compose --env-file /srv/g2c-beta/compose.env \
     -f /srv/g2c-beta/deploy/hk/compose.yaml \
     -f /srv/g2c-beta/deploy/hk/compose.local-pg.yaml \
     stop worker
   ```
3. 备份当前 `/srv/g2c-beta/common.env`（权限 `0600`）：
   ```bash
   STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
   install -m 0600 /srv/g2c-beta/common.env "/srv/g2c-beta/common.env.before-budget-archive-${STAMP}"
   ```

### 步骤 3：执行经审批的先备份再归档轮转

在独立只挂载账本、锚点、`common.env`（只读）与新归档目录的一次性容器（同 UID `10001:10001`）中运行 `rotate`；推荐直接传 `--common-env /run/config/common.env` 由工具 fail-closed 实时解析 `CJ_M4_LIMITS_JSON`（若改为传 `--current-limits-json`，必须在本维护窗口终端重新从 `/srv/g2c-beta/common.env` 读取，绝不沿用空变量）：

```bash
ARCHIVE_DIR="/srv/g2c-beta/budget-archives/rot-${STAMP}"
APPROVAL_REF="JT-2026-12-26-NEW001"  # 替换为实际 JT 审批单号

docker run --rm --user 10001:10001 \
  -v /srv/g2c-beta/budget:/budget \
  -v /srv/g2c-beta/control/budget:/control/budget \
  -v /srv/g2c-beta/common.env:/run/config/common.env:ro \
  -v /srv/g2c-beta/budget-archives:/archives \
  --entrypoint python "${CJ_BETA_IMAGE}" \
  -B -m deploy.hk.budget_ledger_archive rotate \
    --journal-root /budget \
    --anchor /control/budget/adoption.json \
    --archive-dir "/archives/rot-${STAMP}" \
    --approval-ref "${APPROVAL_REF}" \
    --common-env /run/config/common.env \
    --apply \
    --target-max-rows 800 \
    --min-keep-recent 200 \
    --keep-days 7
```

确认输出：
- `status == "ROTATED_AND_VERIFIED"`
- `verification.result == "BUDGET_ARCHIVE_VERIFY_OK"`
- `post_attempt_count <= 800`
- 记录输出中的 `recommended_m4_limits_json`。

### 步骤 4：启动 `worker` 前先收紧 `/srv/g2c-beta/common.env` 中的 `CJ_M4_LIMITS_JSON`

**必须先更新 `common.env` 再启动 `worker`**，确保累计限额严格守恒：
1. 将 `/srv/g2c-beta/common.env` 中的 `CJ_M4_LIMITS_JSON` 更新为步骤 3 输出的 `recommended_m4_limits_json` 紧凑单行 JSON（保留文件权限 `0600`、纯 LF）。
2. 运行独立只读 `verify` 并直接挂载 `--common-env /run/config/common.env` 全量核验全部 12 项有效上限均已满足 `<= recommended_effective_limits`：

```bash
docker run --rm --user 10001:10001 \
  -v /srv/g2c-beta/budget:/budget:ro \
  -v /srv/g2c-beta/control/budget:/control/budget:ro \
  -v /srv/g2c-beta/common.env:/run/config/common.env:ro \
  -v /srv/g2c-beta/budget-archives:/archives:ro \
  --entrypoint python "${CJ_BETA_IMAGE}" \
  -B -m deploy.hk.budget_ledger_archive verify \
    --journal-root /budget \
    --anchor /control/budget/adoption.json \
    --archive-dir "/archives/rot-${STAMP}" \
    --common-env /run/config/common.env
```

必须看到：
- `"result": "BUDGET_ARCHIVE_VERIFY_OK"`
- `"live_receipt_index_present": true`
- `"limits_tightening_verified": true`

### 步骤 5：恢复 `worker` 并验收健康与子限额回读

```bash
docker compose --env-file /srv/g2c-beta/compose.env \
  -f /srv/g2c-beta/deploy/hk/compose.yaml \
  -f /srv/g2c-beta/deploy/hk/compose.local-pg.yaml \
  up -d --no-deps api worker

# 确认 worker 读取新账本与子限额正常（无 BudgetUnknown）
docker compose --env-file /srv/g2c-beta/compose.env \
  -f /srv/g2c-beta/deploy/hk/compose.yaml \
  -f /srv/g2c-beta/deploy/hk/compose.local-pg.yaml \
  exec -T worker python -B /app/scripts/hk_sublimits.py read
```

---

## 三、离线演练与回滚步骤

### 离线安全演练（使用隔离临时副本，零生产触碰）

```bash
CJ_ENV=local PYTHONPATH=.:scripts uv run --locked pytest \
  backend/usage/tests/test_authorization_budget_phase1.py \
  deploy/tests/test_budget_ledger_archive.py -v
```

### 无损回滚（仅限 `worker` 尚未恢复写入前）

若步骤 3–4 任意校验失败或需中止维护窗口（此时 `worker` 仍处于停止状态）：
1. 核对 `${ARCHIVE_DIR}/pre-rotation-m4-outflows.sqlite` 与 `${ARCHIVE_DIR}/pre-rotation-adoption.json` 的 SHA-256 与 `archive-manifest.json` 一致；
2. 用上述两份不可变预备份文件原样恢复 `/srv/g2c-beta/budget/m4-outflows.sqlite`（`0600`）与 `/srv/g2c-beta/control/budget/adoption.json`（`0600`）；
3. 用 `/srv/g2c-beta/common.env.before-budget-archive-${STAMP}` 恢复 `common.env`（`0600`）；
4. 保留 `${ARCHIVE_DIR}` 现场目录（严禁删除审计证据），重启 `worker` 并核验 `hk_sublimits.py read`。

> **永久留存红线**：严禁删除 `/srv/g2c-beta/budget-archives/` 下任意已完成轮转的归档目录及本机 `/Users/jtsm5p/.local/share/g2c/` 历史凭证。
