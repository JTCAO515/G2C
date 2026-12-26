# ADR-0019：正式号扩容与账号登记表 `cj_account`

- 状态：**accepted**（2026-12-25 JT 正式签字批准 #2563；迁移编号 `0081`、ADR 编号 `0019`）
- 日期：2026-12-26
- Issue：[#2563](https://github.com/JTCAO515/G2C/issues/2563)（总票 [#1883](https://github.com/JTCAO515/G2C/issues/1883)）
- 关联：
  - [ADR-0007](0007-issue-closure-workflow.md) 第 2、3 条（跨 scope 角色与 `SECURITY DEFINER` 例外、红线独立审查）
  - [ADR-0011](0011-formal-sign-in.md) 第 2、3、6、7、10 条（在其上替代「静态预建号池 + 256 启动名单上限」约束；保留香港自建、HMAC 身份存储、账号合并、注销退役语义与 `m4-synthetic-demo-*` 前缀兼容性）
  - [ADR-0013](0013-password-sign-in.md)（邮箱 + 密码注册/重设在动态入库后照常抬高 `demo_session_floor`）
  - [ADR-0017](0017-open-beta-admission-1231.md)（第 4 节全站每日新开户/发信上限继续生效，作为防滥用护栏）
  - 执行单：[hk-cj-account-0081-runbook.md](../release/hk-cj-account-0081-runbook.md)
  - 迁移：`backend/migrations/0081_cj_account_roster.sql`（含 `down/0081_cj_account_roster.down.sql`）

## 背景

既有正式登录链路（ADR-0011、#2558）依赖两道静态上限：

1. 每个正式新账号都必须先由运维在停服窗口通过 `s-signin-pool-roster.py` + `demo_accounts.py pool` 预建 `cj_signin_pool` 未绑定行，并写入 `CJ_BETA_DEMO_SUBJECTS_JSON` 与 `CJ_BETA_SUBJECTS_JSON`；
2. `deploy/hk/configuration.py` 中的 `MAX_DEMO_SUBJECTS = 256` 硬锁限制了 `CJ_BETA_DEMO_SUBJECTS_JSON` 的长度（206 既有 + 50 号池 = 256），号池耗尽后新用户收到 `503 ACCOUNT_SIGNIN_UNAVAILABLE`（worker 日志 `ACCOUNT_POOL_EXHAUSTED`）。

按照 #2563 与既有 R2 研究约束（P2/P4），需要以数据库表 `public.cj_account` 替代启动环境变量名单作为「谁是用户」的权威来源，彻底移除 256 硬上限并消除停服建号池运维操作。

## 决定

1. **新增权威账号登记表 `public.cj_account`（迁移 0081，零 PII）。**
   - 列：`scope`（主键）、`subject`（唯一）、`source`（`pool_backfill` / `invite_backfill` / `dynamic` / `env_canary`）、`state`（`active` / `suspended` / `erased`）、`created_at`、`updated_at`、`suspended_at`、`erased_at`、`expires_at`。
   - **严禁存储明文邮箱、手机号、姓名或任何第三方身份原文**；`scope` 与 `subject` 受 CHECK 约束强制为 `local:https://local.g2c.invalid:<subject>` 与 `m4-synthetic-[a-z0-9-]{1,80}`，兼容所有既有 `m4-synthetic-demo-*` 与未来前缀演化。
   - **升级窗口双写护栏**：迁移 `0081` 完成后即便 `CJ_ACCOUNT_ROSTER_ENABLED=off`，`FormalSignin._claim()` 认领 `cj_signin_pool.state='unbound'` 槽位时也会幂等补写 `cj_account(source='pool_backfill')`，确保 `off → on` 热切换零锁死。
   - 状态机触发器 `public.cj_account_transition()`（`SECURITY INVOKER`，固定 `search_path`）：插入必须从 `active` 开始；`scope`/`subject`/`source`/`created_at` 不可变；允许 `active ↔ suspended` 与 `active|suspended → erased`；`erased` 永久不可逆；禁止 `TRUNCATE`。

2. **与既有 `cj_signin_pool` / `cj_signin_identity` / `cj_message_scope` 的关系及平滑回填。**
   - 既有外键（`cj_signin_identity`、`cj_signin_password`、`cj_signin_challenge.link_scope`、`cj_signin_staff_audit.scope`）继续指向 `public.cj_signin_pool(scope)`，**零外键破坏、零锁表重构**。
   - 迁移 0081 事务内幂等回填：
     - `cj_signin_pool` 中 `state IN ('bound','retired')` 的账号 → `source='pool_backfill'`（未绑定槽位 `unbound` 不是用户，不回填）；
     - `cj_message_scope` 中 `demo_invite_digest IS NOT NULL` 且不在 `cj_signin_pool` 的邀请码账号 → `source='invite_backfill'`；
     - 对应 `demo_revoked_at IS NOT NULL` 的账号置为 `suspended`；对应 `cj_signin_pool.state='retired'` 或 `NOT cj_account_scope_current(scope)` 的账号置为 `erased`。
   - 既有 `m4-synthetic-demo-*` 历史绑定、邀请码账号、会话续期与记忆/注销/RLS 隔离 100% 向后兼容。

3. **动态入库，告别停服建号池（门控开关 `CJ_ACCOUNT_ROSTER_ENABLED`，默认 `off`）。**
   - `CJ_ACCOUNT_ROSTER_ENABLED=off`（默认）时，所有路径保持现状，仍受 `MAX_DEMO_SUBJECTS = 256` 与静态号池保护。
   - `CJ_ACCOUNT_ROSTER_ENABLED=on` 时，正式登录 worker（`FormalSignin._claim`）在同一事务内：
     1. 继续执行 ADR-0017 `daily_accounts` 24 小时新开户护栏（可通过 `CJ_FORMAL_SIGNIN_DAILY_ACCOUNTS` 配置）；
     2. 优先消费迁移期遗留的 `cj_signin_pool.state='unbound'` 槽位，并确保 `cj_account` 补写 `pool_backfill` 行（`off` 期认领同样双写）；
     3. 当无未绑定槽位时，不再报 `ACCOUNT_POOL_EXHAUSTED`，而是动态生成唯一的 `m4-synthetic-demo-<12>` 主体：先写入 `cj_account(source='dynamic', state='active', expires_at=...)`，再写入 `cj_signin_pool`（`unbound` → `bound`），并调用受限 `SECURITY DEFINER` 函数 `public.cj_account_provision_dynamic(scope, expires_at)` 原子初始化 `cj_message_scope`（`demo_invite_digest=NULL, demo_session_floor=0, demo_invite_expires_at<=2027-02-01`）、前置两张无计费数据标记表 `cj_local_run_protection` / `cj_local_metered_profile` 与 `cj_message_context_profile`（`message-travel.1`），随后绑定身份并签发会话（包括邮箱 + 密码首次 `password-setup` 抬高 `demo_session_floor`）。
   - **动态账本闭环与跨期自动初始化**：专用 `NOLOGIN` 属主 `cj_account_provisioner` 另拥有 `public.cj_account_provision_ledger(...)`（仅授权 `cj_m1_runtime` 执行）：
     - 严格校验 `p_scope = current_setting('cj.message_scope')`、`p_ledger_scope = current_setting('cj.usage_scope')`、SQL 端重算 SHA-256 `ledger_scope_for`、活跃 `source='dynamic'` `cj_account`、已绑定 `cj_signin_pool`、未吊销未过期 `cj_message_scope` 与标记行存在，参数受硬界约束（`budget 1..800`、`max_steps 1..64`、`max_tools 1..64`、`max_output 1..131072`、`max_seconds 1..600`）；
     - 以 `INSERT ... ON CONFLICT (scope_id) DO NOTHING RETURNING scope_id` 创建初始账本，**永不重置、补额或静默升级既有账本**；`CJ-LOCAL-RUN@2` 新建账本直接创建 format-2 并同步登记 `cj_native4_usage_profile('lio-native4.1')`；
     - 在 `hk_demo` 截止日（2027-02-01）前，动态账号 `expires_at` 严格受现有授权截止约束；未来续期 `hk_demo` 须同步新增迁移更新 SQL 上界。

4. **准入与按主体门禁改为查询 `cj_account`；环境变量仅留作内部灰度覆盖。**
   - `backend/cj_api/local_app.py` 的 `InvitedSubjects` 增加可选 `roster_database` 参数：开关 `on` 时，若调用方指定了 `selected_subjects`，仍以 `selected_subjects` 为严格上界（绝不绕过）；仅当 `selected_subjects is None` 时，先匹配内部灰度名单（`auth/invited.json` / `CJ_BETA_DEMO_SUBJECTS_JSON`），未命中则在调用方自身已绑定 `cj.message_scope` 的运行时连接上查询 `public.cj_account`（`state='active'` 且未过期）。
   - `backend/cj_api/local_account_admission_v2.py` 暴露唯一 fail-closed `account_roster_enabled()`（`supabase_test_database.py` 与 `deploy/hk/configuration.py` 共用），并在开关 `on` 时同时核对 `cj_account.state='active'` 与未过期；停用（`suspended`）或注销（`erased`）立即失效。
   - Worker 端（`deploy/hk/entrypoint.py` → `scripts/run_worker.py` + `backend/cj_api/real_services.py`）：开关 `on` 时通过 worker 自有的 `cj_signin_worker` 连接只读枚举活跃 `cj_account` 主体（不赋予 `cj_m1_runtime` 跨账号枚举权，不赋予 `cj_signin_worker` 消息/记忆读权），逐账号用独立 scoped `cj_m1_runtime` 连接扫描待处理投递、`RealServices.require_scope`/`dispatch_scopes` 与 `RealTools.is_buffered_streaming` 校验活跃状态，支持 `CJ_BETA_SUBJECTS_JSON=[]` 正常启动；`lio_candidates`、`TypedRuntimeConfiguration`、`CurrentScopeEpochReader` 在开关 `on` 时复用已包裹 `_PilotMemoryProfile` 写门禁的模板策略。
   - `deploy/hk/configuration.py` 与 `deploy/hk/application_release_host.py`：保留 `MAX_DEMO_SUBJECTS = 256` 作为关闭开关时兼容旧版/内部名单工具的约束；开启 `CJ_ACCOUNT_ROSTER_ENABLED=on` 后，解除 `CJ_BETA_DEMO_SUBJECTS_JSON` 的 256 硬锁，允许为空列表 `[]`；`CJ_ACCOUNT_ROSTER_ENABLED` 注册进 `deploy/hk/hot_switches.py` 与 `jt/workbench/server_switches.tsv`。
   - **不在本票**：`deploy/hk/plugin_roster.py`（G2C@01–99 插件名单）保持不动，待 JT 另行决定；`docs/adr/0006` 与 ADR-0018/Apple IAP 开关均不动。

5. **RLS 隔离、最小角色权限与 `SECURITY DEFINER` 边界（沿用 0066 范式）。**
   - `public.cj_account` 开启 `ENABLE + FORCE ROW LEVEL SECURITY`，`REVOKE ALL FROM PUBLIC`，**所有角色均无 `DELETE` 与 `TRUNCATE` 权限，且全部采用最小列级授权**（无表级授权）：
     - `cj_m1_runtime`：仅 `SELECT(scope, subject, state, expires_at)`，RLS `USING (scope = nullif(current_setting('cj.message_scope', true), ''))`（严格单账号隔离，跨账号不可见、不可枚举）；
     - `cj_signin_worker`：`SELECT` 全部业务列 + `INSERT(scope, subject, source, expires_at)`（仅限 `dynamic` 或已存在 `cj_signin_pool` 行的 `pool_backfill`），另对 `cj_signin_pool` 新增 `INSERT(scope)`（RLS 要求对应 `cj_account` 已存在且 `source='dynamic' AND state='active'`）；**不扩大 `cj_signin_worker` 对 `cj_message_scope` 的列级权限**；
     - `cj_local_cleanup`：`SELECT(scope, subject, source, state, erased_at)` + `UPDATE(state)`，RLS 绑定原注销操作（`WITH CHECK (state='erased')`）；
     - `cj_signin_admin`：`SELECT` 全部业务列 + `UPDATE(state)`，RLS 仅限 `active ↔ suspended`，不可写入或离开 `erased`。
   - 专用属主角色 `cj_account_provisioner`（全局 `NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS`，零成员）拥有 `public.cj_account_provision_dynamic(text, timestamptz)`（仅 `cj_signin_worker` 可执行）与 `public.cj_account_provision_ledger(...)`（仅 `cj_m1_runtime` 可执行）：均为 `SECURITY DEFINER`、固定 `search_path=pg_catalog, public, pg_temp`、`REVOKE ALL FROM PUBLIC` 与属主自身；登记于 `deploy/hk/schema.py:DEFINER_FUNCTIONS`、`deploy/hk/demo_schema.py:require_account_provisioner` 与 `deploy/hk/checkpoint.py` 恢复检查。
   - `cj_demo_guard_invitation()` 保留 0067 既有全部三个分支原文，仅新增 `cj_account_provisioner` 分支，只允许对 `dynamic+active` 账号插入初始 `(NULL, expires_at, 0, NULL)` 或做无字段变更的 `FOR UPDATE` 行锁。

6. **账号注销闭环（`CLEANUP@1.1`）。**
   - `backend/auth/cj_auth/signin_cleanup.py` 的 `SigninIdentityHook` 在退役 `cj_signin_pool` 之后、锁三张登录表之前，将 `public.cj_account.state` 置为不可逆 `erased`，并校验状态确为 `erased` 或不存在（兼容邀请码账号）。
   - `backend/storage-registry.json` 的 `business/signin-identities` 登记 `cj_account`（不新增 cleanup target，既有清理清单兼容）。
   - `deploy/hk/memory_erasure_recover_tool.py` 同步升级 pin 至 `S27_11_SOURCES`（含新的 `storage-registry.json` 与相关变更文件 SHA-256）。

7. **香港不停服切换与回滚。**
   - 切换顺序：备份 → 应用 `demo_schema --target 81`（幂等回填存量账号，开关保持 `off`）→ 核对回填数量、角色 `NOLOGIN` 与 `definer_function` 属主 → 发布镜像并验证旧路径回归 → 仅通过 `switches.env` + SIGHUP 开启 `CJ_ACCOUNT_ROSTER_ENABLED=on` 并小流量验证动态注册、登录、续期、停用/恢复与注销 → 若异常，立即将 `CJ_ACCOUNT_ROSTER_ENABLED` 切回 `off` 并 HUP 热更，无需停服回退表结构。
   - `down/0081_cj_account_roster.down.sql` 强制检查 `NOT row_security_active('public.cj_account')`、`transaction_isolation IN ('read committed','read uncommitted')`，且在 `cj_account` 非空时拒绝执行（遵循 ADR-0007 不静默删数据红线）。

## 不做

- 不改动 `deploy/hk/plugin_roster.py`（G2C@01–99 插件名单）。
- 不改动 `docs/adr/0006` 或任何 Apple IAP / ADR-0018 商业化开关。
- 不开放 `cj_m1_runtime` 直接 `INSERT` `cj_usage_ledger_candidate` 或重置/补额权限（仅限 `cj_account_provision_ledger` 惰性创建初始不可重置账本）。
- 不改 `m4-synthetic-demo-*` 前缀（保持与既有 `cj_demo_invitation_shape`、日志口径、工具正则兼容）。

## 验证与证据

- `scripts/migrate.py verify`：`1..81` 全量 `up → down to empty → up` 通过；
- PG 集成套件 `cj_account_roster`（`backend/auth/tests/cj_account_roster_pg.py`）：回填、`>256` 动态账号创建/登录、`password-setup`、跨账号 RLS 隔离、池槽位兼容、停用/恢复/注销闭环、权限负例、`down` 拒绝非空；
- 既有回归套件：`signin_schema`、`signin_password`、`signin_admin`、`signin_admin_actions`、`workbench_readonly_rls`、`test_registry_drift`、`test_hk_boundaries`、`test_memory_erasure_recover`、`check-erasure-recover-pins.py`、`test_signin_hk_tools`、`test_migrations_manifest`、`test_server_switches`。
