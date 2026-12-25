# 香港不停服执行单：`cj_account` 账号登记表与迁移 `0081`（#2563 / ADR-0019）

> 审批依据：JT 2026-12-25 正式签字批准 #2563（ADR-0019，迁移 `0081`）。  
> 适用范围：香港本地 PG17 实例（`CJ_BETA_DB_TARGET=hk-local`），目标 schema `80 -> 81`。  
> 默认安全态：迁移完成后 `CJ_ACCOUNT_ROSTER_ENABLED` 默认仍为 `off`（未写入），仅在独立核验通过后按灰度开启。  
> 不在本执行单范围：`deploy/hk/plugin_roster.py`（G2C@01–99 插件名单）、`docs/adr/0006`、Apple IAP / ADR-0018 开关、动态新号的计费账本（`cj_usage_ledger_candidate`）自动开户授权。

---

## 0. 前置检查（只读，不停服）

1. 确认当前线上镜像、schema 与恢复锚点均为 `80`（`demo-schema80.json` 为 `COMPLETE`）：
   - `cj.schema_migrations` 连续 `1..80`；
   - `CJ_ACCOUNT_ROSTER_ENABLED` 当前在 `common.env`、`api.env`、`worker.env`、`switches.env` 均未设置；
   - 核对 `deploy/release-tools/check-erasure-recover-pins.py --root /app` 对应新镜像返回 `MEMORY_ERASURE_RECOVER_PINS_OK`。
2. 记录切换前基线计数（只读，仅计数，不导出身份/邮箱/摘要）：
   - `cj_signin_pool` 按 `state`（`unbound` / `bound` / `retired`）分组计数；
   - `cj_message_scope` 中 `demo_invite_digest IS NOT NULL` 计数与 `demo_revoked_at IS NOT NULL` 计数；
   - `cj_signin_identity`、`cj_signin_password`、`cj_account_fence` 总行数；
   - `cj_message_delivery WHERE NOT acknowledged` 与 `cj_run_record WHERE status IN ('queued','running')` 确认为 `0`。
3. 检查 `CJ_FORMAL_SIGNIN_DAILY_ACCOUNTS`（默认 20，范围 1–1000）与 `CJ_FORMAL_SIGNIN_DAILY_MAILS`（默认 300，范围 1–10000）现值，确认是否满足扩容后预期。
4. **注意计费账本边界**：`0081` 中的 `cj_account_provision_dynamic` 只负责原子创建 `cj_message_scope`、无计费数据标记表 `cj_local_run_protection` / `cj_local_metered_profile` 与 `cj_message_context_profile`（`message-travel.1`），**不**写 `cj_usage_ledger_candidate`。在开放大量动态新号进入需要计费的 LLM 对话前，须确认已具备对应计费账本供给方案或单独授权 PR。

## 1. 签名备份（执行前强制）

1. 确认当日 `daily-backup` 已完成且上传 OSS 校验 `COMPLETE`，记录对应 `dump_sha256` 与 `lineage`。
2. 如距最近一次备份超过 1 小时，先执行一次 `checkpoint.export`（在线模式或短维护窗口），确认新的 `release.json` 与 `latest.json` 已签名落盘。

## 2. 应用迁移 `0081`（幂等回填存量账号，开关保持 `off`）

1. 使用已通过 CI + 独立复审 + pin 校验的新 operator 镜像执行：
   ```bash
   python -B -m deploy.hk.demo_schema --target 81
   ```
2. 迁移在同一事务内完成：
   - 创建 `NOLOGIN` 非超级用户属主角色 `cj_account_provisioner`；
   - 创建 `public.cj_account`（FORCE RLS、最小列权、不可逆 `erased`、禁止 `TRUNCATE`）；
   - **幂等回填**：
     - `cj_signin_pool` 中 `bound`/`retired` → `source='pool_backfill'`（`unbound` 不回填）；
     - `cj_message_scope` 中 `demo_invite_digest IS NOT NULL` 且不在 `cj_signin_pool` → `source='invite_backfill'`；
     - `demo_revoked_at IS NOT NULL` → `state='suspended'`；
     - `cj_signin_pool.state='retired'` 或 `NOT cj_account_scope_current(scope)` → `state='erased'`；
   - 授予 `cj_signin_worker` 在 `cj_account`（`dynamic` / 已在池 `pool_backfill`）登记并联动向 `cj_signin_pool` 插入 `unbound` 行的最小权限；
   - 安装 `public.cj_account_provision_dynamic(text, timestamptz)`（属主 `cj_account_provisioner`，仅 `cj_signin_worker` 可执行）并在 `cj_demo_guard_invitation()` 增加 `cj_account_provisioner` 窄分支（既有三个分支原文不变）；
   - 导出新的签名本地备份基准并将 `demo-schema81.json` 标为 `COMPLETE`。
3. 如中途中断，仅允许执行 `python -B -m deploy.hk.demo_schema --resume-schema81` 核对原 intent，禁止手工改 `cj.schema_migrations`。

## 3. 零停机回填与权限只读核验

执行只读查询逐项核对（全部须通过）：

1. 回填数量核对：
   - `cj_account WHERE source='pool_backfill'` 总数 == `cj_signin_pool WHERE state IN ('bound','retired')` 总数；
   - `cj_account WHERE source='pool_backfill' AND state='erased'` 总数 == `cj_signin_pool WHERE state='retired'` 总数；
   - `cj_account WHERE source='invite_backfill'` 总数 == `cj_message_scope WHERE demo_invite_digest IS NOT NULL` 且不在 `cj_signin_pool` 的数量；
   - `cj_account WHERE source='dynamic'` 在开关未打开前 == `0`。
2. 角色与 `SECURITY DEFINER` 核对：
   - `cj_account_provisioner`：`rolcanlogin = false`、`rolsuper = false`、`rolbypassrls = false`、`pg_auth_members` 成员数 `0`；
   - `public.cj_account_provision_dynamic(text, timestamptz)`：属主 `cj_account_provisioner`、`prosecdef = true`、`proconfig = '{search_path=pg_catalog, public, pg_temp}'`、ACL 仅 `cj_signin_worker=X/cj_account_provisioner`（无 `PUBLIC`、无属主自身）；
   - `cj_signin_worker` / `cj_m1_runtime` / `cj_local_cleanup` / `cj_signin_admin` 对 `public.cj_account` 无 `DELETE`、无 `TRUNCATE`、无表级授权；
   - 既有 `cj_signin_worker` 对 `cj_message_scope` 仍仅有 `SELECT(scope, demo_session_floor)` 与 `UPDATE(demo_session_floor)`。
3. `CJ_ACCOUNT_ROSTER_ENABLED` 仍为 `off` 状态下，验证既有邀请码登录、既有正式号登录、续期与对话 smoke 全绿。

## 4. 灰度启用（不停服热切换）

1. 先确认新镜像已在 `g2c-beta-api-1` 与 `g2c-beta-worker-1` 运行（回滚镜像也需至少能识别 `CJ_ACCOUNT_ROSTER_ENABLED` 字段名或回滚前先从 `switches.env` 移除该行）。
2. 在 `/srv/g2c-beta/switches/switches.env`（root 0644/0600，仅热更文件持有该键，不得同时写入 `common.env`/`api.env`/`worker.env`）加入：
   ```text
   CJ_ACCOUNT_ROSTER_ENABLED=on
   ```
3. 先对 `g2c-beta-worker-1` 发送 `SIGHUP`（核对启动摘要含 `CJ_ACCOUNT_ROSTER_ENABLED=on`），再对 `g2c-beta-api-1` 发送 `SIGHUP`（API 多进程逐个平滑替换）。
4. 保持既有 `CJ_BETA_DEMO_SUBJECTS_JSON` 原样作为内部灰度/兼容名单（无需删空）。
5. 灰度验收：
   - 既有邀请码与既有正式号登录、续期、对话、记忆读取全部正常；
   - 用内部测试身份在 `cj_signin_pool` 无未绑定槽位条件下完成一次新账号注册（及密码 `password-setup`），验证 `cj_account` 新增 `source='dynamic', state='active'`、`cj_signin_pool` 对应 `bound`、`cj_message_scope` 与 `cj_message_context_profile` 就绪；
   - 用测试账号执行 `suspend` → 验证请求与续期被拒 → `resume` → 验证恢复；
   - 用测试账号完成注销 → 验证 `cj_account.state='erased'`（不可逆）、`cj_signin_pool.state='retired'`、身份/密码/关联码清除；
   - 观察 1 小时 worker 日志无异常 `ACCOUNT_POOL_EXHAUSTED`（若有 `ACCOUNT_POOL_DAILY_CAP` 属 ADR-0017 日上限正常触发）。

## 5. 回滚预案

### 5.1 运行时紧急回滚（推荐，秒级不停服）

1. 从 `/srv/g2c-beta/switches/switches.env` 删除 `CJ_ACCOUNT_ROSTER_ENABLED=on`（或改为 `CJ_ACCOUNT_ROSTER_ENABLED=off`）；
2. 对 `g2c-beta-api-1` 与 `g2c-beta-worker-1` 发送 `SIGHUP`；
3. 核对进程日志恢复为 `CJ_ACCOUNT_ROSTER_ENABLED=off`（或 `-`）。
4. 注意：回滚后已生成的 `source='dynamic'` 账号不会丢失；如需继续服务这部分账号，须保持 `CJ_ACCOUNT_ROSTER_ENABLED=on` 或经批准导出并补录至回滚名单。

### 5.2 数据库 `down` 回滚（仅空表可逆）

1. 执行只读检查：
   ```bash
   python -B -m deploy.hk.demo_schema --check-rollback 81
   ```
2. `0081` 含存量回填数据，正常生产/内测库中 `cj_account` 非空，`--check-rollback 81` 与 `0081_cj_account_roster.down.sql` 均会拒绝执行。**禁止强行清空或删表，必须停下报 JT 决定。**
3. 仅在 `cj_account` 为空的演练库或恢复后空库上允许执行 `down/0081_cj_account_roster.down.sql`。
