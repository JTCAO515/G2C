# 香港员工工作台上线（#1886 Part 2）

上线源须为已审合并提交，同时记录 SHA、CI、同机 CJ 就绪证据与现场负责人。将该提交的 `git archive` 和 SHA-256 通过既有验签 SSH 送至只含本次资源的 0700 暂存目录。归档必须包含 `jt/`、本工作台部署目录、`deploy/__init__.py`、`deploy/hk/__init__.py`、`deploy/hk/configuration.py`、`deploy/hk/hot_switches.py`、`deploy/hk/Caddyfile`、`backend/storage-registry.json`、`ios/Modules/CJShell/Sources/CJLioUser/Resources/LioPlaces.v1.json`、`backend/fact/cj_fact/`、`backend/trace/cj_trace/`、`scripts/fact_cards_due.py`、`scripts/nia_watch.py` 以及 `knowledge/`（至少含 `knowledge/places/`、`knowledge/places/i18n/`、`knowledge/places/community/`、`knowledge/attractions/booking-rules.v1.json`、`knowledge/domains/`、`knowledge/sourcing/`、`knowledge/visitor/entries/` 和 `knowledge/watch/nia-seen.v1.json`；`jt/workbench/Dockerfile` 会自动剔除其中的脚本与文档，只以非 root 只读权限打入 JSON 资产，并在构建期烟测强校验门店目录、官方事实规则集、知识库全景 `load_knowledge_snapshot` 与 `deploy.hk.hot_switches` 齐备可导入）。验证 SHA-256 后，在该私有目录中用 `tar --extract --gzip --file=source.tar.gz --same-permissions --no-same-owner` 解包，保留 Git 文件读取权限。这样构建时的容器 UID 10031 才能读取 `jt/`。先核对实际主机文件、现役镜像和维护状态，再在主机用 `bash <源码>/deploy/hk/jt-workbench/install.sh <源码> <提交 SHA>`。使用已有镜像和锁定依赖，在无构建网络的条件下构建独立工作台镜像。脚本持有 CJ 既有部署锁，若备份运行、资源不足或 Caddy 现役不是预期基线则停在公网站点切换之前。

PostgreSQL 沿用服务器上的现有实例。现有套接字权限、CJ 的 HBA 行及角色保持原样。systemd 的 Unix 代理只打开独立的组控套接字。工作台两个登录仅限专用数据库和 SCRAM，应用只能挂运行角色连接文件。迁移角色单独执行，连接文件为各目标容器 UID 600。工作台容器没有网络或公开端口。Caddy 沿用现有 `/config` 绑定，在专用子目录仅具组读与查找权限，只有工作台 UID 能更改目录。服务器原有配置原地追加新域名，Caddy 2.11 SIGUSR1 热重载保留旧监听。接下来从公网用有效证书访问 `/login`，检查 `/`、`/admin/knowledge`、`/admin/picks`、`/admin/facts`、`/admin/early-access` 未登录重定向（同时确认旧合成演练入口 `/queue`、`/cases`、`/operations` 在生产模式返回 404），并复查既有 CJ `/health/ready`。

现有每日备份完成后，systemd 独立启动工作台 PostgreSQL 导出。工作台备份容器只挂专用库连接、私有工作台备份目录和只读备份程序。它没有网络、CJ 凭据或现有 OSS 账本访问权。工作台首轮使用现有服务器上的私有目录，已验证档案与 SHA-256；工作台异地备份待单独落实，不占现有 CJ 的 OSS 日备额度。恢复前关闭入口，验证对应工作台备份清单和 SHA-256，向隔离库恢复。重新开入口前，停工作台容器，将最新有效名单写入仅工作台 UID 可读的 `recovery-roster.json`（员工名映射到当前角色，只列归档中仍启用的人员）。使用下方受控恢复入口清空归档里的全部旧密码和会话，并由被指定的恢复管理员本人在终端输入新密码。管理员登录后，在「员工账号」页为名单中的其他员工逐一重设密码。工作台存储及其离职清理入口在 `backend/storage-registry.json` 的 `staff_stores` 中登记。CJ 注销流程只读取同一文件的 `stores`，员工标识不映射到 CJ 用户。

## 登录方式与首个管理员（2026-11-27 起）

后台只用「用户名 + 密码」登录，没有第二因素：这是 JT 2026-11-27 的决定，风险记录在 [#1886 的评论](https://github.com/JTCAO515/G2C/issues/1886)。其余防护不变：服务端限速（全站每分钟 20 次尝试）、单账号连续失败 5 次锁定 15 分钟、仅 HTTPS、会话最长 60 分钟且闲置 15 分钟失效、安全响应头和 noindex。密码至少 12 位，用加盐 scrypt 存储，永远不进日志、审计或命令行参数。

库里没有可用管理员时，由 JT 在自己的终端运行下面的一次性命令，建首个管理员 `jtcao01`。密码由 JT 在隐藏输入提示里自己输入两次，部署者和 Claude 都不经手。库里已经有一个启用的管理员时，命令直接拒绝执行。

```sh
# 先用 ssh -t 登录香港主机（必须有 TTY），然后：
cd /srv/g2c-beta
docker compose --env-file jt-workbench/images.env -f deploy/hk/jt-workbench/compose.yaml exec app /bin/sh -ec 'export JT_WORKBENCH_DATABASE_URL="$(cat /run/jt-workbench-connection)"; exec python -B -m jt.workbench.production bootstrap-admin --username "$1"' jt-workbench jtcao01
```

终端要有 TTY（`ssh -t`，不要加 `-T`，不要用管道或重定向喂入密码）。命令只输出「管理员 jtcao01 已创建。」。之后用该账号登录 `https://jtadmin.go2china.space/login`，在顶部「员工账号」添加其他员工：填账号、角色和密码（两次），交接密码走私下渠道，不进聊天、PR、仓库或日志。现阶段不要求员工首次登录改密码。

管理员可在「员工账号」页：添加账号；重设任何启用账号的密码（含自己，重设后该账号所有会话立即失效，需重新登录）；改角色；解除锁定；停用；启用已停用的账号；删除已停用的账号（清除密码、撤销会话，用户名保留以维持审计引用，不可恢复）。管理员不能停用、删除或降级自己。所有操作都写审计（时间、操作者、动作、目标、结果），审计和页面不含密码；表单有 CSRF 令牌和同源检查；非管理员访问这些页面一律 403。

归档恢复专用入口。在旧工作台实例已停止、当前角色清单核对后，在私有交互终端（需要 TTY）执行；恢复管理员本人在隐藏提示里输入新密码，不出现在参数或日志里。

```sh
docker compose --env-file jt-workbench/images.env -f deploy/hk/jt-workbench/compose.yaml --profile operator run --rm --no-deps recover-admin '<获准管理员名>'
```

员工离职时，管理员先在「员工账号」页停用该账号（会话立即失效），再点「删除账号」清除密码并保留审计与不可重用的登录标识。网页删除已经够用；下面的命令是兜底，由部署操作者在数据库所有者层面对已停用的账号再清一遍会话、限速状态和任何残留凭据，参数替换为对应员工名。

```sh
docker compose --env-file jt-workbench/images.env -f deploy/hk/jt-workbench/compose.yaml --profile operator run --rm --no-deps -T offboard '<username>'
```

## 接入外测用户页（#1883）

1. 香港正式登录镜像和 0063 必须通过发布验收。用对应镜像的现有 operator 执行 `python -B -m deploy.hk.beta_users export-snapshot`。该命令先核对香港的已签名发布检查点，在只读事务中只导出账号池编号和绑定状态（待绑定、已绑定、已退役）。登录方式、绑定和最近登录时间随账号注销删除（`backend/storage-registry.json` 的 `business/signin-identities`），不写进会长期留在磁盘上的快照；快照也不含邮箱、身份摘要或验证码。
2. 发布人员将有效输出写入专用目录 `/srv/g2c-beta/jt-workbench/beta-read` 的 `users.json`，属组合规授予工作台读取，推荐目录 0750、文件 0640。先写同一目录里的临时文件，校验命令成功后原子替换。`install.sh` 以这个目录是否存在作为开关：目录在（且不是软链），重装时自动在主 Compose 之后叠加 `compose.external-beta.yaml`，只读挂载该目录；`images.env` 里已批准的 `JT_WORKBENCH_BETA_FRONTEND_ORIGIN` 在重写时保留。只设了来源却没有该目录、来源不是 `*.go2china.space`、或写了两行来源时，脚本在改动任何东西之前退出。快照超过一小时或时间晚于工作台时钟，页面和 Vercel 片段都不再显示账号，只提示重新导出；每次核对现场状态时用同一命令刷新。回退功能：删掉 `images.env` 里的来源行，删除 `users.json` 并把目录移走（如改名为 `beta-read.off`），再重装或用主 Compose 重建 app。它只配快照，不改 CJ 数据库 ACL 或网络。
3. 管理员在「外测用户」页录入并下载名单。每次下载（含格式不合格被拒的）都单独记为审计动作「下载外测名单」（`beta_roster_export`，迁移 005），和「导出评测」分开。取得外测开放批准后，发布人员在对应香港 worker 内执行 `python -B -m deploy.hk.beta_users prepare-allowlist`，从标准输入传入名单 JSON。命令在 worker 内用现有身份密钥算邮箱摘要，和当前生效配置合并，输出一份候选 JSON。输入名单、输出候选和凭据均走受控渠道。
4. 核对候选变更、剩余账号池及共享的 50 名外测名额。由既有发布流程写入 `CJ_FORMAL_SIGNIN_ALLOWLIST_JSON` 并读回，再小范围验证。下载名单和两个工具命令均不会自己写入准入配置、开户或发信。

## 即时管理通道（#1883 用户管理 P2）

范围见 `coord/design-signin-A/USER-ADMIN-SCOPE.md`。接通后，「外测用户」页不再读快照，而是即时向 CJ 查询账号池：显示账号 ID、状态、登录方式和各自的最近登录时间、绑定时间、停用时间、最近一次强制下线，不显示邮箱。页面上另有「按邮箱查账号」，只返回账号 ID；邮箱不保存、不回显、不写审计。只有 `admin` 能用；每个管理员每分钟最多 10 次查询，超出返回 429。

- 通道：CJ worker 在 `CJ_SIGNIN_ADMIN_ENABLED=1` 时，在宿主目录 `/srv/g2c-beta/signin-admin-socket` 里提供 `admin.sock`（`deploy/hk/signin_admin.py`，连接用 `cj_signin_admin` 角色）。工作台只读挂载这个目录（`compose.signin-admin.yaml`），通过 `JT_WORKBENCH_SIGNIN_ADMIN_SOCKET` 连接，拿不到任何 CJ 凭据。
- 开关：`install.sh` 只在这个目录已准备好（属主 10001、属组 10031、权限 2750，且不是软链）时叠加 overlay。CJ 的 compose 在目录不存在时会建一个 root 的空目录，这种目录不算开启。`JT_WORKBENCH_BETA_FRONTEND_ORIGIN` 只要有任一外测 overlay 就保留。
- 审计：两边各一条。CJ 侧在回答前写 `cj_signin_staff_audit`（`list` 或 `lookup`）；工作台在显示结果前写「查看」或「按邮箱查正式账号」（`signin_user_lookup`，目标只写账号 ID 或空）。工作台审计写不进去时，结果不显示。
- Vercel 外壳只读：片段只有账号列表和跳回工作台的链接，名单录入、按邮箱查和账号操作只接受工作台同源提交。
- 账号操作（P3，需要 CJ 迁移 0067）：页面上的「账号操作」可以对一个正式账号执行「结束全部会话」「停用」「恢复」。账号 ID 要输两次，原因必填（1 至 200 字），只有 `admin` 能用，和按邮箱查共用每分钟 10 次的限额。
  - 两边审计：CJ 在同一事务里先写 `cj_signin_staff_audit` 再改账号；工作台在 CJ 回答后写「让正式账号会话失效」「停用正式账号」或「恢复正式账号」（账号 ID 和原因），然后才显示结果。
  - 已知差异：CJ 改动成功后，如果工作台审计写不进去（工作台数据库故障），改动仍然生效，CJ 侧有记录，工作台侧少一条，页面报错。刷新列表可看到实际状态。
  - 管理员在 CJ 处理请求期间会话失效时，工作台仍按开始时核对过的管理员写入这次查询或操作的审计，只是不再显示结果页。
  - 工作台审计里记为「不可用」（503）的写操作表示结果未知：CJ 可能已经提交（例如等待超时）。以刷新后的列表和 CJ 侧员工审计为准。写操作最多等 30 秒。
  - 原因栏只写操作原因，不要填邮箱、姓名等个人信息，原因会长期保留在工作台审计里。
  - 表单不合格（未知操作、账号 ID 不是 12 位小写字母数字）直接返回 400，不请求 CJ，也不写审计，因为审计必须带账号 ID。
  - 把邮箱从外测名单里去掉，只会挡住还没绑定的新账号，不会停用已经绑定的账号。要停用请用账号操作。
- 快照：接通即时通道后，`beta-read` 快照不再使用。删除快照目录属于删除操作，按「真实环境删除需批准」另行申请。
- 回退：从 CJ 的 worker.env 删掉 `CJ_SIGNIN_ADMIN_ENABLED`，或把目录改回非 2750，然后重装工作台。页面回到快照（若还在）或「暂不可用」。

## 迁移 006（正式账号员工操作审计）

- 迁移 `006`（schema 版本 6）的内容：
  - 审计动作新增 `signin_user_lookup`、`signin_sessions_revoked`、`signin_account_suspended`、`signin_account_resumed`。后三个给 P3 的写操作用。
  - 审计表新增两列 `signin_account`（12 位账号 ID）和 `signin_reason`（不超过 200 字），用约束限定只有这几个动作能填。
  - 新增只读版本标记表 `signin_admin_audit_version`。
  不改账号、会话或既有审计行，不碰 CJ。
- 回滚应用：上一版忽略新列和新版本标记表。上一版审计页渲染不了新动作的记录，需要先升回新版。
- 回滚数据库结构：`down --steps 1` 只撤销 006。审计表里已有这些动作的记录时，拒绝执行。

## 迁移 005（外测名单下载审计）与回滚

- 迁移 `005`（schema 版本 5）由同一 `migrate` 一次性任务应用，可重复运行，整体在一个事务内。内容只有两项：审计动作取值新增 `beta_roster_export`；新增只读版本标记表 `beta_roster_audit_version`。不改账号、会话或既有审计行，不碰 CJ 的库、角色和 Caddy。
- 回滚应用：`images.env` 改回上一个 `JT_WORKBENCH_IMAGE` 重建 app，上一版忽略新增的版本标记表。回滚期间已写入的「下载外测名单」审计，上一版审计页无法渲染，需先升回新版。
- 回滚数据库结构：`python -m jt.workbench.postgres down --steps 1` 只撤销 005；审计表已有 `beta_roster_export` 记录时拒绝执行（审计只追加）。

## 现场验证和回滚

上线前确认同机 CJ 的维护窗口与快测资格，保留切换前 API/worker 版本、公开健康返回和备份服务状态。切换后先读回工作台 HTTPS 登录页（只有账号和密码两项）、三条匿名重定向以及 CJ 现役版本和健康返回，再按 [CJ API 快速冒烟](../SERVER-SMOKE.md) 用获准合成会话执行问答、文字翻译、滴滴链接。保留原回执。快测 `FAIL` 即执行回滚，`HOLD` 或 `UNRUN` 保持为待验收。

工作台端由 JT 运行上面的首管理员命令并登录，再在「员工账号」建一个独立的测试员工，验证首页驾驶舱 `/`、知识库全景 `/admin/knowledge`（含 4 个 Tab、详情页与 `/admin/knowledge/summary.json` 以及手机竖屏无横向溢出）、门店核实 `/admin/picks`、官方事实保鲜 `/admin/facts` 与 Early Access 审批队列 `/admin/early-access`（并确认 `/queue`、`/cases`、`/operations` 返回 404）。用该可停用的测试账号验证错误密码与连续失败锁定，用 `content` / `auditor` / `support` 会话验证越权写操作拒绝，用非管理员会话验证「员工账号」被拒绝。验收记录只留状态和脱敏截图。备份读回检查同一每日任务的实际工作台 `pg_dump`、归档清单以及哈希。

## 迁移 008 与 OW2 只读指标 / Early Access 通道（#3566）

- 迁移 `008`（schema 版本 8，版本标记表 `workbench_v2_ow2_version`）：
  1. 吸收 OW1 R2 加固：收紧 `picks_audit.action` 为 14 项封闭枚举 CHECK，并将 `jt_workbench_runtime` 在 `picks_change_requests` / `picks_correction_tickets` 上的 `UPDATE` 权限收窄至列级可变状态列。
  2. 新增 `early_access_requests`（不落明文邮箱，仅存脱敏掩码 `email_mask` 与 keyed `email_hmac`，强制 `consent_abroad IS TRUE` 与 9 项 `ref_channel` 枚举；列级 `UPDATE` 权限）与只追加 `early_access_audit`（仅 `SELECT, INSERT`）。
  3. 审计表 `jt_workbench.audit` 扩充 `early_access_*` 动作及 `early_access_ref`（正则禁用 `@`）/ `early_access_reason` 列。
- 回滚：审计或 Early Access 表已有数据时 `down --steps 1` 拒绝回滚；空库回滚自动恢复到 schema 版本 7。
- 香港只读经营与 AI Token 成本通道（默认关闭，不触碰 `SIGNIN-ADMIN.1`）：
  - 宿主机独立进程 `deploy/hk/ops_metrics_socket.py serve` 仅在 `CJ_OPS_METRICS_ENABLED=1` 时启用，需显式配置只读数据库 URI `CJ_OPS_METRICS_URI`；可选挂载 `CJ_OPS_METRICS_ACCESS_LOG_DIR`（只读）、`CJ_OPS_METRICS_BACKUP_STATUS_FILE`（只读）及 `CJ_OPS_METRICS_MODEL_PRICING_JSON`。
  - **RLS 前置条件（已由 CJ 迁移 `0080` 落地，#3650 F1-3）**：`backend/migrations/0080_workbench_readonly_rls.sql` 已创建最小权限只读角色 `cj_ops_metrics_ro`（`NOINHERIT` / `NOBYPASSRLS`，零表级授权与零写权限，香港默认 `NOLOGIN`，纳入 `deploy/hk/schema.py` `HK_NOLOGIN_ROLES` 与 `deploy/hk/demo_schema.py` `WORKBENCH_RO_ROLES`）：
    - `public.cj_signin_pool`：仅 `SELECT(scope, state, bound_at)`，`FOR SELECT USING (true)`；
    - `public.cj_message_receipt`：仅 `SELECT(scope, demo_question_day, demo_chip_free)`，`FOR SELECT USING (true)`；
    - `public.cj_lio_turn_trace`：仅 `SELECT(scope, kind, name, created_at, input_tokens, output_tokens, cached_tokens)`，`FOR SELECT USING (kind = 'model')`（严禁授予 `input`、`output`、`meta`；保留已过期/擦除行的数值 token 统计）；
    - `public.cj_lio_chat_review_consent`：仅 `SELECT(scope, seq, state)`，`FOR SELECT USING (true)`（必须可见最新 `'withdrawn'` 行以免被历史 `'granted'` 掩盖）。
    - **香港启用前置步骤**：应用迁移 `0080` 后，由 JT 显式执行 `ALTER ROLE cj_ops_metrics_ro LOGIN PASSWORD ...`、添加受限 `pg_hba.conf` SCRAM 行并运行 `python -B -m deploy.hk.demo_schema --mark-role-login cj_ops_metrics_ro` 记录签名 `role-login-cj_ops_metrics_ro.json` 标记，再配置 `CJ_OPS_METRICS_URI` 与 `CJ_OPS_METRICS_ENABLED=1`。
  - 工作台侧通过可选 overlay `deploy/hk/jt-workbench/compose.ops-metrics.yaml`（设置 `JT_WORKBENCH_OPS_METRICS_SOCKET=/run/g2c-ops-metrics/metrics.sock`）接入；未配置时 `/` 首页诚实显示“香港只读指标通道未接入”。

## 迁移 009 与 OW3 反馈只读通道 / 热开关代理（#3567）

- 迁移 `009`（schema 版本 9，版本标记表 `workbench_v2_ow3_version`）：
  1. 审计表 `jt_workbench.audit` 扩充 `feedback_view`、`feedback_export`、`switch_request_create`、`switch_request_approve`、`switch_request_reject`、`switch_request_cancel`、`switch_apply`、`switch_kill` 动作及 `feedback_ref`（正则禁用 `@`）、`feedback_reason`、`switch_key`、`switch_reason` 列。
  2. 新增只追加 `jt_workbench.feedback_audit`（`jt_workbench_runtime` 仅 `SELECT, INSERT`），并在数据库 `CHECK` 层强制：`export_badcase` 成功记录必须满足 `consent_verified IS TRUE`。
  3. 新增 `jt_workbench.switch_change_requests`（数据库 `CHECK` 层强制 `reviewer <> author`、`applied_by <> author` 且 `applied` 必须满足 `readback_verified IS TRUE`；运行时仅授可变状态列级 `UPDATE`）与只追加 `jt_workbench.switch_audit`（仅 `SELECT, INSERT`）。
- 回滚：存在 OW3 审计记录或变更单时 `down --steps 1` 拒绝回滚；空表回滚自动恢复到 schema 版本 8。
- **真实用户反馈与排障台（`OPS-FEEDBACK.1`，默认关闭）**：
  - 宿主机独立进程 `PYTHONPATH=<源码>:<源码>/backend/trace:<源码>/backend/strict_json python -B -m deploy.hk.ops_feedback_socket serve` 仅在 `CJ_OPS_FEEDBACK_ENABLED=1` 时启动，需显式配置只读数据库 URI `CJ_OPS_FEEDBACK_URI`；Socket 目录必须属当前服务用户、非软链、权限 `0750` 或 `2750`（属组 10031），单进程 `flock`，Socket 权限 `0660`。
  - **0070 同意红线（P0）**：通道层与工作台层双重校验 `public.cj_lio_chat_review_consent`（迁移 `0070`），仅当最新行 `state = 'granted'` 时才读取脱敏反馈文本与未过期/未擦除 `0069` trace 摘要并允许导出 `g2c-liolab-badcase.1` JSON；缺失、撤回或未授权条目 fail-closed 严禁返回原文/trace/导出。
  - **RLS 前置条件（已由 CJ 迁移 `0080` 落地，#3650 F1-3）**：`backend/migrations/0080_workbench_readonly_rls.sql` 已创建最小权限只读角色 `cj_ops_feedback_ro`（`NOINHERIT` / `NOBYPASSRLS`，零表级授权与零写权限，香港默认 `NOLOGIN`，纳入 `HK_NOLOGIN_ROLES` 与 `WORKBENCH_RO_ROLES`）：
    - `public.cj_feedback_action`：仅 `SELECT(scope, operation, action_id, original_input, source_reference, submitted_at)`，`FOR SELECT USING (true)`（因 `list_items(consent='all'|'unconsented')`、`detail()/export_*` 返回 `consent_required` 与 `cleanup_expired()` 需读取未授权/过期行元数据，且原生 RLS 按行而非按列掩码，故 `original_input` 的 0070 门禁由 `ops_feedback_socket.py` 的 SQL `CASE WHEN c.state = 'granted' AND f.submitted_at > cutoff` 与 Python fail-closed 双重校验执行）；
    - `public.cj_lio_chat_review_consent`：仅 `SELECT(scope, seq, state, consent_text_version)`，`FOR SELECT USING (true)`（必须保留最新 `'withdrawn'` 行可见，严禁改为 `state = 'granted'`，否则撤回会被历史授权掩盖）；
    - `public.cj_lio_turn_trace`：仅 `SELECT(id, scope, run_id, kind, name, status, started_at, duration_ms, input_tokens, output_tokens, input, output, expires_at, erased_at)`（不授 `meta`），并在 RLS 层直接强制 `expires_at > clock_timestamp() AND erased_at IS NULL` 且该 `scope` 按 `seq DESC LIMIT 1` 的最新 0070 同意状态必须为 `'granted'`（缺失或撤回均 fail-closed 返回 0 行）。
    - **香港启用前置步骤**：应用迁移 `0080` 后，由 JT 显式执行 `ALTER ROLE cj_ops_feedback_ro LOGIN PASSWORD ...`、添加受限 `pg_hba.conf` SCRAM 行并运行 `python -B -m deploy.hk.demo_schema --mark-role-login cj_ops_feedback_ro` 记录签名 `role-login-cj_ops_feedback_ro.json` 标记，再配置 `CJ_OPS_FEEDBACK_URI` 与 `CJ_OPS_FEEDBACK_ENABLED=1`。
  - 工作台侧通过可选 overlay `deploy/hk/jt-workbench/compose.ops-feedback.yaml`（设置 `JT_WORKBENCH_FEEDBACK_SOCKET=/run/g2c-ops-feedback/feedback.sock`）接入；未配置时 `/admin/feedback` 诚实显示“香港反馈只读通道未接入”（零假数据）。
- **热开关真实在线灰度与紧急熔断台（`HOT-SWITCH-AGENT.1`，默认关闭）**：
  - 宿主机受控代理 `PYTHONPATH=<源码>:<源码>/backend/strict_json python -B -m deploy.hk.hot_switch_agent serve` 仅在 `CJ_HOT_SWITCH_AGENT_ENABLED=1` 时启动，直接复用 `deploy/hk/hot_switches.py` 校验器（零平行校验逻辑）：
    - `read_live`：返回线上 `switches.env` 真实生效值、SHA-256 与 API/Worker 容器加载时间；
    - `apply_approved`：复核 `author != reviewer`、`staff != author`、基线 SHA-256 一致，经 `hot_switches.read('api'/'worker')` 预校验后以临时文件 `fsync` + `os.replace` 原子写入，按需发送受控 `SIGHUP` 并执行自动读回验证；
    - `kill_switch`：仅允许熔断显式白名单内的非安全护栏功能开关（`CJ_LIO_SAFETY_FIRST`、`CJ_LIO_ALLERGY_NO_GUARANTEE`、`CJ_LIO_MEMORY_CONSENT_REQUIRED`、`CJ_LIO_SAFETY_LINES`、`CJ_EXTERNAL_GUARD`、`CJ_I18N_PIVOT_SAFETY`、`CJ_LIO_HARNESS_PII_MASK`、`CJ_LIO_HARNESS_SAFETY_PROFILE`、`CJ_LIO_MEMORY_FENCE_ONLY`、`CJ_LIO_MEMORY_GUARD`、`CJ_LIO_MEMORY_MASK` 等安全/隐私开关禁止熔断），强制由代理写入安全关闭态 `off`/`0` 并自动读回验证；
    - 可选 `CJ_HOT_SWITCH_AGENT_AUDIT_LOG` 开启宿主机侧只追加 JSONL 审计（`O_APPEND|O_NOFOLLOW` + `fsync`），与工作台 PostgreSQL 审计构成双边不可篡改记录。
  - 工作台侧通过可选 overlay `deploy/hk/jt-workbench/compose.hot-switch-agent.yaml`（设置 `JT_WORKBENCH_HOT_SWITCH_SOCKET=/run/g2c-hot-switch-agent/agent.sock`）接入；未配置时 `/admin/server-switches` 诚实显示“在线读回通道未接入”并保留离线目录审阅。
- Early Access 入队与批准投递通道（默认关闭）：
  - `JT_WORKBENCH_EARLY_ACCESS_HMAC_KEY`（>=32 字节）启用 JSON 导入、Webhook 与 HMAC 反查；
  - `JT_WORKBENCH_EARLY_ACCESS_WEBHOOK_SECRET`（>=32 字节）启用 `POST /webhooks/early-access`（`X-G2C-Timestamp` ±300s + `X-G2C-Signature: sha256=<hex>`）；
  - `JT_WORKBENCH_EARLY_ACCESS_DISPATCH_SOCKET`（绝对路径 `.../early-access.sock`）对接外部受控 `EARLY-ACCESS-DISPATCH.1` 代理执行白名单写入与欢迎邀请邮件投递；**幂等契约**：该代理必须按 `request_id` 严格幂等（并发或重试相同 `request_id` 不得重复写入白名单或重复发信）；未配置时点击「批准」fail-closed 拒绝并保持待审状态。

## 迁移 010 与 OW4 人工礼宾履约 / 增长归因 / Apple IAP 售后（#3568）

- 迁移 `010`（schema 版本 10，版本标记表 `workbench_v2_ow4_version`）：
  1. 审计表 `jt_workbench.audit` 扩充 `concierge_view`、`concierge_advance`、`concierge_clear_note`、`growth_snapshot_import`、`billing_query`、`billing_promo_create`、`billing_promo_disable`、`billing_refund_create`、`billing_refund_approve`、`billing_refund_reject` 动作及 `concierge_ref`、`concierge_reason`、`growth_ref`、`billing_ref`、`billing_reason` 列（引用正则严禁 `@`）。
  2. 新增只追加 `jt_workbench.concierge_audit`（运行时仅 `SELECT, INSERT`）。
  3. 新增 `jt_workbench.growth_funnels`（官网 2.0 `/guides` 与 4 个免费微工具粗粒度聚合曝光/点击/转化快照，运行时仅可变列级 `UPDATE`，无 `DELETE`/`TRUNCATE`）与只追加 `jt_workbench.growth_postcard_attributions`（绑定 `early_access_requests` 与 `SRC-...` 明信片码）。
  4. 新增 `jt_workbench.billing_promo_batches`（仅存脱敏前缀/掩码与 SHA-256 哈希，零明文兑换码；列级 `UPDATE`）、`jt_workbench.billing_refund_tickets`（数据库 `CHECK` 强制四眼 `reviewer <> author`；列级 `UPDATE`）与只追加 `jt_workbench.billing_audit`（仅 `SELECT, INSERT`）。
- 回滚：存在任意 OW4 记录或全局审计行时 `down --steps 1` 拒绝回滚；空表回滚自动恢复到 schema 版本 9。
- **人工礼宾履约台（`OPS-CONCIERGE.1`，默认关闭，挂载于 `/admin/concierge`；生产模式 `/queue`、`/cases`、`/operations` 仍保持 404）**：
  - 宿主机受控进程 `PYTHONPATH=<源码>:<源码>/backend/service_request:<源码>/backend/strict_json python -B -m deploy.hk.ops_concierge_socket serve` 仅在 `CJ_OPS_CONCIERGE_ENABLED=1` 时启用，需显式配置 `CJ_OPS_CONCIERGE_OPS_URI`、`CJ_OPS_CONCIERGE_RUNTIME_URI` 与 `CJ_OPS_CONCIERGE_POLICY_FILE`（可选 `CJ_OPS_CONCIERGE_AUDIT_LOG` 开启宿主机只追加 JSONL 双边审计，`O_APPEND|O_NOFOLLOW` + `fsync`）。
  - Socket 目录必须属当前服务用户、非软链、权限 `0750` 或 `2750`（属组 10031），单进程 `flock`，Socket 权限 `0660`，重复 JSON 键拒绝。
  - 严格复用 `cj_service_request.ops.OpsConsole`（`list_requests`、`detail`、`advance`、`clear_note`）；写操作发生未知错误返回 `unknown_outcome` 触发对账提醒。
  - 工作台侧通过可选 overlay `deploy/hk/jt-workbench/compose.ops-concierge.yaml`（设置 `JT_WORKBENCH_CONCIERGE_SOCKET=/run/g2c-ops-concierge/concierge.sock`）接入；未配置时诚实显示「人工礼宾通道未接入 / 暂不可用」（零假工单）。
- **增长与归因看板（`/admin/growth`）**：实时聚合 `early_access_requests` 9 渠道漏斗及 `growth_postcard_attributions`（`SRC-...`）转化漏斗；官网 2.0 `/guides` 与 4 个免费微工具粗粒度快照仅通过人工/离线 JSON 导入（零用户 PII/邮箱/IP），未导入前诚实显示外部流量统计尚未接入。
- **Apple IAP 订阅查询与售后（`OPS-BILLING.1`，默认关闭，挂载于 `/admin/billing`）**：
  - 宿主机只读进程 `PYTHONPATH=<源码>:<源码>/backend/strict_json python -B -m deploy.hk.ops_billing_socket serve` 仅在 `CJ_OPS_BILLING_ENABLED=1` 时启用，需显式配置 `CJ_OPS_BILLING_URI`；若 `public.cj_iap_entitlement` 尚未部署则诚实返回 `source_ready: false`。迁移 `0080`（#3650 F1-3）未提前建表或创建悬空 `cj_ops_billing_ro` 角色；待未来 Apple IAP 权益迁移创建 `public.cj_iap_entitlement` 时同步补齐对应最小列级只读角色与 RLS 策略。
  - 工作台侧通过可选 overlay `deploy/hk/jt-workbench/compose.ops-billing.yaml`（设置 `JT_WORKBENCH_BILLING_SOCKET=/run/g2c-ops-billing/billing.sock`）接入；未配置时诚实显示「Apple IAP 账单通道未接入」。
  - 兑换码登记仅存脱敏掩码与 SHA-256 哈希，明文绝不落库或写入审计；客诉退款核验单强制四眼复核（`author != reviewer`）并记录双边不可篡改审计。

故障时持既有部署锁，读回当前站点、应用和备份状态。在原 inode 恢复 `jt-workbench/Caddyfile.before` 后发 SIGUSR1，确认 CJ 就绪并复测失败项。停工作台 app、工作台备份与转发 socket，撤下工作台的每日备份 drop-in，重载 systemd 并读回 CJ 原日备配置和工作台路由已下线。保留工作台数据、审计及备份，以便原地恢复。实存数据库、角色和备份的进一步删除另由 JT 授权。

若 JT 批准永久撤下，先停入口、工作台容器与备份接入，验证导出的工作台备份及其 SHA-256，并由 JT 移除 Spaceship 的 `jtadmin` A 记录。只有在导出和审批均确认后，才以数据库管理员在现有 PostgreSQL 的管理库删除 `jt_workbench`，随后删除 `jt_workbench_runtime`、`jt_workbench_owner`，及仅针对二者的 HBA 规则后热重载。此步骤不会删除或修改 CJ 数据库、角色和备份。

## 升级到「仅密码登录」（迁移 004）与回滚

- 迁移 `004`（schema 版本 4）由现有 `migrate` 一次性任务应用，已经是 4 时什么都不做，可重复运行；整个迁移在一个事务内，失败会整体回滚。内容：放宽审计动作取值（新增启用、删除、重设密码；历史的 TOTP 动作仍可读）；清掉没有设置完密码的半成品账号（没有任何审计或复核记录引用的整行删除，有引用的保留为停用且无凭据的占位，用户名不再可用）；清空所有残留的验证器密钥、设置码和重放计数；新增只读版本标记表 `password_auth_version`。不碰 CJ 的库、角色和 Caddy。现网只有一个没设置完的 `jtadmin`，会按上面规则被清掉。
- 升级前先确认当日日备成功，并再做一次迁移前备份：用既有备份服务单元跑一次，读回备份清单和 SHA-256；记下 `jtadmin` 账号当前状态（只读 `SELECT username, role, enabled, password_digest IS NOT NULL FROM jt_workbench.accounts`）。
- 回滚应用：用上一版镜像（`images.env` 里改回上一个 `JT_WORKBENCH_IMAGE`）重建 app。上一版忽略新增的版本标记表，数据库不用动，能照常启动。注意：上一版要求验证器，升级后创建的账号没有验证器，回滚后需要用上一版的恢复入口重新设置；回滚期间如已写入「启用、删除、重设密码」审计，上一版的审计页会无法渲染这些行，需先升回新版。
- 回滚数据库结构（只在需要时，与应用回滚配合）：`python -m jt.workbench.postgres down --steps 1`（所有者连接串）。它只撤销 004：还原审计动作取值、删除版本标记表；若审计表已有「启用、删除、重设密码」记录则拒绝执行（审计只追加，不为回滚改写）。被清掉的验证器密钥和半成品账号不会恢复，需从迁移前备份取回。不带 `--steps` 的 `down` 会一路回退到空库，已有业务数据时本来就会拒绝。
