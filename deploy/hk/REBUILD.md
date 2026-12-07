# 香港合成测试后端：新机器从零重建手册（#1752）

状态：草稿，未演练。演练要等 JT 批预算。本文不授权买机器、改 DNS、动旧机或任何花钱的操作。<!-- 出处: deploy/hk/README.md:3-5 -->
写本文时没有连任何主机。下文的「现状」都来自仓库，不代表香港现网；现网事实以演练当场读回为准。<!-- 出处: deploy/hk/README.md:190-191 -->
出处约定：普通行写在行尾注释；代码块写在块后注释，按块内行序。查不到出处的写「待演练时补」，并列入文末「已知缺口」。

## 0. 适用范围与前提

- 目标：在一台新的香港 ECS 上重建现役组合 `compose.yaml` + `compose.local-pg.yaml`（香港本机 PG17，Unix socket）。<!-- 出处: deploy/hk/README.md:5-6 -->
- 不含 B-only 的 `compose.runtime.yaml` 覆盖层，由 B 另定。<!-- 出处: deploy/hk/README.md:11-13; deploy/hk/compose.runtime.yaml:1-3 -->
- 先由 JT 定是哪种情形：
  - **A 迁移**：旧机还在。旧机停服后，把 `/srv/g2c-beta` 下的状态原样搬到新机。
  - **B 灾备**：旧机已丢，只剩 OSS 日备。仓库目前没有把 OSS 日备恢复成现役库的流程，情形 B 现在做不完（见缺口 G3–G5）。
- 期限：应用入口在 `CJ_TRIAL_VALID_UNTIL` 与 `hk_demo` 截止中较早者之后拒绝启动。<!-- 出处: deploy/hk/configuration.py:163-172 -->
  现行 `hk_demo` 截止是北京时间 2027-02-01 00:00，过期后无法演练。<!-- 出处: backend/usage/cj_usage/authorization_deadlines.json:8 -->
- 单一可写侧：任何时刻只能有一台机器的 api/worker 在写。新机起服务前，旧机 api、worker、日备必须已停。<!-- 出处: 「保持单一可写侧」deploy/hk/README.md:361；「旧机须已停」是本手册据此的推论 --> 结果不明的步骤先只读核原状态，不重跑、不换 ID。<!-- 出处: deploy/hk/README.md:151 -->

### 0.1 只能由 JT 本人做的事

手册里不写任何密钥值，只写「哪个文件哪一行由 JT 填」。凭据不进仓库、镜像、日志、命令参数或聊天。<!-- 出处: deploy/hk/README.md:228-229 -->

| 事项 | 落点 |
|---|---|
| 购买/开通新 ECS；核免费试用期、到期时间和收费提示 | 控制台操作。<!-- 出处: deploy/hk/README.md:3-5 --> |
| 给执行人 SSH 入口：只交私钥文件路径 `G2C_HK_SSH_KEY_FILE` 和主机 `G2C_HK_HOST` | <!-- 出处: deploy/hk/README.md:89-96 --> 新机 host key 写入 known_hosts：待演练时补（G17） |
| DNS：Spaceship 上 `api-beta`、`jtadmin` 两条 A 记录改指新机 | <!-- 出处: 两个域名 deploy/hk/Caddyfile:8,19；DNS 托管在 Spaceship 见 deploy/hk/jt-workbench/README.md:45（该行讲撤下，不是改指） --> |
| `api.env`：`CJ_BETA_CONFIRMATION_B64`、`CJ_BETA_HISTORY_B64`；可选 `CJ_DIDI_MCP_KEY`、`CJ_QWEATHER_KEY`、`CJ_VARIFLIGHT_MCP_KEY` | <!-- 出处: deploy/hk/configuration.py:27,58-60,106-107 --> |
| `worker.env`：`CJ_BETA_SIGNING_PRIVATE_B64`、`CJ_MODEL_API_KEY`、`CJ_AMAP_WEB_KEY`；可选 `CJ_DEEPSEEK_API_KEY` | <!-- 出处: deploy/hk/configuration.py:28,66 --> |
| `backup.env`：`OSS_ACCESS_KEY_ID`、`OSS_ACCESS_KEY_SECRET` | <!-- 出处: deploy/hk/backup.env.example:2-3 --> |
| `operator.env`：`CJ_BETA_RECOVERY_PRIVATE_B64`；`rehearsal.env`：`CJ_REHEARSAL_SIGNING_PRIVATE_B64`、`CJ_BETA_CLEANUP_B64` | <!-- 出处: deploy/hk/configuration.py:29; deploy/hk/rehearsal.env.example:5-6 --> |
| OSS 授权文件 `/srv/g2c-beta/authorizations/oss.json`：只在 JT 明确答复后由宿主 root 安装 | <!-- 出处: deploy/hk/README.md:342 --> |
| 企业微信 webhook：`/srv/g2c-beta/ops/alert.env` 的 `ALERT_WEBHOOK_URL` 行，`ALERT_WEBHOOK_FORMAT=wecom` | <!-- 出处: deploy/hk/README.md:369; deploy/hk/ops_alerts.py:49 --> |
| GitHub 外部探活：仓库 secret `HK_ALERT_WEBHOOK_URL`、变量 `HK_READINESS_MONITOR_ENABLED` | <!-- 出处: deploy/hk/README.md:367 --> |
| 工作台首个管理员 `jtcao01` 的密码：JT 在自己的 TTY 里输入 | <!-- 出处: deploy/hk/jt-workbench/README.md:13-21 --> |
| 快速冒烟花费（单轮上限 ¥5）；旧机处置 | <!-- 出处: deploy/hk/SERVER-SMOKE.md:7 --> |

## 1. 计时表

每步开始前记开始时间，结束后记结束时间和耗时；卡住或仓库没写的写进「缺的东西」。

| # | 步骤 | 执行人 | 开始 | 结束 | 耗时 | 缺的东西 |
|---|---|---|---|---|---|---|
| 0 | 预算批准、情形 A/B、开机、SSH 入口 | JT | | | | |
| 1 | 主机准备（Docker） | B | | | | |
| 2 | 目录与属主权限 | B | | | | |
| 3 | env 与非秘密配置文件 | JT + B | | | | |
| 4 | 宿主部署文件同步 | B | | | | |
| 5 | 镜像构建与传输 | B | | | | |
| 6 | 数据库 | B | | | | |
| 7 | compose 起服务 | B | | | | |
| 8 | Caddy 与证书 | B（DNS 由 JT） | | | | |
| 9 | systemd 定时器 | B | | | | |
| 10 | 告警接通 | JT + B | | | | |
| 11 | 员工工作台 | B + JT | | | | |
| 12 | 验证（切 DNS 前） | B | | | | |
| 13 | 切 DNS 与切后验证 | JT + B | | | | |
| 14 | 旧机处置 | JT | | | | |

## 2. 步骤

### 步骤 1 主机准备
- `host-prepare.sh` 只在操作员用 `CJ_PREPARE_HOSTNAME` 指定的主机上运行（要求 root、x86_64）；新机上把它设成新机 hostname。<!-- 出处: deploy/hk/host-prepare.sh:7 -->
  它还要求 `CJ_TRIAL_ZERO_CONFIRMED=1`，当前时间早于 `CJ_TRIAL_VALID_UNTIL` 和硬上限 1801411200（= `authorization_deadlines.json` 的 hk_demo，2027-02-01 00:00 北京时间，由测试锁住两者相等）。<!-- 出处: deploy/hk/host-prepare.sh:8-13; deploy/tests/test_host_prepare.py -->
  G1 已修（原来写死旧机 hostname 和已过期的 1796054400）。
- 可照搬的前提：Alibaba Cloud Linux；无 `/etc/docker/daemon.json`、无已装容器包；`/srv/g2c-beta` 与 `host-prepare` 子目录为 root `0700`。<!-- 出处: deploy/hk/host-prepare.sh:14-24 -->
- 装 Docker CE、compose 插件、buildx，`systemctl enable --now docker`；记录实际版本（旧机文档写兼容 Compose 2.27）。<!-- 出处: deploy/hk/host-prepare.sh:58-62; deploy/hk/README.md:230 -->
- 宿主还要 `python3`（仓库写 3.6、仅标准库）、`/usr/lib/systemd/systemd-socket-proxyd`、`/usr/bin/setpriv`。<!-- 出处: deploy/hk/README.md:368; deploy/hk/daily-backup.sh:15; deploy/hk/jt-workbench/install.sh:30 -->

### 步骤 2 目录与属主权限
容器内应用、operator、PG 都以 UID 10001 运行。<!-- 出处: deploy/hk/compose.yaml:5; deploy/hk/compose.local-pg.yaml:6 -->

| 宿主路径 | 属主:模式 | 出处 |
|---|---|---|
| `/srv/g2c-beta` | root:0700 | <!-- 出处: deploy/hk/host-prepare.sh:24; deploy/hk/README.md:228 --> |
| `control` | 0755，属主待演练时补 | <!-- 出处: deploy/hk/README.md:304 --> |
| `heartbeat`、`budget` | 10001 | <!-- 出处: deploy/hk/README.md:304 --> |
| `backups` | 0700，属主待演练时补 | <!-- 出处: deploy/hk/README.md:304 --> |
| `tls`（Caddy `/data`）、`caddy-config` | 私有，属主待演练时补 | <!-- 出处: deploy/hk/README.md:244,304; deploy/hk/compose.yaml:88-89 --> |
| `access-log`、`lio-log` | 10001:10001 0700 | <!-- 出处: deploy/hk/README.md:182,222 --> |
| `rejected-intakes`、`rehearsals`、`demo-auth-socket` | 10001 0700 | <!-- 出处: backend/cj_api/REJECTED-INTAKE.md:35-36; deploy/hk/README.md:692,502 --> |
| `local-pg`、`local-pg-socket` | 10001 0700（容器内检查属主=自身 UID） | <!-- 出处: deploy/hk/local_postgres.py:30-34,135-136; deploy/hk/compose.local-pg.yaml:18-19 --> |
| `authorizations` / `oss.json` | root:0755 / root:0644 | <!-- 出处: deploy/hk/README.md:342 --> |
| `ops/alert.env`；`demo-batches` | root:0600；root 0700 | <!-- 出处: deploy/hk/README.md:369,579 --> |
| `switches/switches.env` | root，组和其他人不可写 | <!-- 出处: deploy/hk/hot_switches.py:6-7 --> |
| `plugin-state`、`probes` | 待演练时补 | <!-- 出处: deploy/hk/compose.yaml:35; deploy/hk/application_release_host.py:233 --> |

```sh
install -d -o 10001 -g 10001 -m 0700 /srv/g2c-beta/lio-log
```
<!-- 出处: 第1行 deploy/hk/README.md:222（其余 10001 目录同一写法，路径换成上表） -->

### 步骤 3 env 与非秘密配置文件
- **不要在新机运行 `secret_setup`**。它会生成全新签名和恢复密钥；旧签名 release、邀请会话会对不上。<!-- 出处: deploy/hk/README.md:234-235 -->
  它也写死了旧机 hostname，新机上会拒绝。<!-- 出处: deploy/hk/secret_setup.py:168 -->
- 情形 A：从旧机原样搬现有 env 文件，保持字节、属主、权限不变，搬运方式待演练时补（G2）。情形 B：由 JT 从钥匙串恢复，待演练时补（G16）。
- 秘密文件必须是普通文件、`0600`、属主等于容器 UID（10001），否则拒绝启动。<!-- 出处: deploy/hk/configuration.py:118-119; deploy/hk/README.md:232 -->
- `*.env.example` 只有占位符，且落后于现网键集（G10）；不能只照示例重建。<!-- 出处: deploy/hk/README.md:228 -->

| 文件（`/srv/g2c-beta/`） | 属主:模式 | 必填键（来自示例/代码） |
|---|---|---|
| `common.env` | 待演练时补（docker 以 env_file 读取） | `CJ_ENV`、`CJ_DEPLOY_TARGET`、`CJ_M4_SYNTHETIC_ONLY`、`CJ_TRIAL_VALID_UNTIL`、`CJ_SUPABASE_CA_FILE`、`CJ_DEPLOY_CONTROL`、`CJ_DEPLOY_HEARTBEAT`、`CJ_BETA_SUBJECTS_JSON`、`CJ_BETA_SIGNING_PUBLIC_B64`、`CJ_BETA_RECOVERY_PUBLIC_B64`、`CJ_BETA_RUN_CONTEXT_JSON`，以及整行 `CJ_BETA_DB_TARGET=hk-local` <!-- 出处: deploy/hk/common.env.example:1-11; deploy/hk/daily-backup.sh:6; deploy/hk/README.md:482 --> |
| `api.env` | 10001:0600 | `CJ_SUPABASE_RUNTIME_URI`、`CJ_BETA_CONFIRMATION_B64`、`CJ_BETA_HISTORY_B64` <!-- 出处: deploy/hk/configuration.py:27 --> |
| `worker.env` | 10001:0600 | `CJ_SUPABASE_RUNTIME_URI`、`CJ_BETA_SIGNING_PRIVATE_B64`、`CJ_MODEL_API_KEY`、`CJ_AMAP_WEB_KEY` <!-- 出处: deploy/hk/configuration.py:28 --> |
| `operator.env` | 10001:0600 | `CJ_SUPABASE_OPERATOR_URI`、`CJ_BETA_RECOVERY_PRIVATE_B64` <!-- 出处: deploy/hk/configuration.py:29-30 --> |
| `backup.env` | 10001:0600 | `CJ_BETA_BACKUP_ROOT`、`OSS_ACCESS_KEY_ID`、`OSS_ACCESS_KEY_SECRET` <!-- 出处: deploy/hk/configuration.py:33-34 --> |
| `rehearsal.env` | 10001:0600 | `CJ_SUPABASE_RUNTIME_URI`、`CJ_SUPABASE_CLEANUP_URI`、`CJ_REHEARSAL_SUBJECTS_JSON`、`CJ_REHEARSAL_SIGNING_PUBLIC_B64`、`CJ_REHEARSAL_SIGNING_PRIVATE_B64`、`CJ_BETA_CLEANUP_B64` <!-- 出处: deploy/hk/configuration.py:31-32 --> |
| `compose.env` | 无秘密，属主待演练时补 | `CJ_BETA_IMAGE`、`CJ_BETA_OPERATOR_IMAGE` <!-- 出处: deploy/hk/compose.env.example:1-3; deploy/hk/README.md:236-237 --> |
| `backup.image` | root:0600 | 一行：`g2c-beta-operator:<40位source>`、空格、`sha256:<64位image ID>` <!-- 出处: deploy/hk/README.md:340 --> |
| `rejected-intake-gc.env` | root:0600 | 一行 `REJECTION_GC_IMAGE=<固定 image ID>` <!-- 出处: deploy/hk/application_release_host.py:379-389 --> |
| `supabase-ca.crt` | 待演练时补 | 所有应用服务都挂载它（G8） <!-- 出处: deploy/hk/compose.yaml:22,31,67 --> |
| `ops/alert.env` | root:0600 | `ALERT_CHANNEL`、`ALERT_WEBHOOK_URL`、`ALERT_WEBHOOK_FORMAT` <!-- 出处: deploy/hk/README.md:369 --> |

- 本机 PG 连接串键名仍叫 `CJ_SUPABASE_*_URI`，指向 `/run/g2c-pg`；值随 PG 数据生成（`local-pg/local-db.env`）并已装进各角色文件，搬 PG 数据时一并保持。<!-- 出处: deploy/hk/local_postgres.py:83-91; backend/cj_api/supabase_test_database.py:34; deploy/hk/README.md:489 -->

### 步骤 4 宿主部署文件同步
- 宿主要有 `/srv/g2c-beta/deploy/hk/` 下的 compose 文件、`Caddyfile`、`daily-backup.sh`、`daily_backup_image.py`、`ops_alerts.py`。<!-- 出处: deploy/hk/compose.yaml:87; deploy/hk/g2c-beta-backup.service:11,13; deploy/hk/daily-backup.sh:15; deploy/hk/README.md:370 -->
- 宿主文件不随镜像更新，须按已审源码 hash 核对后同步。<!-- 出处: deploy/hk/README.md:213 --> 仓库只有工作台的写法（`git archive` + SHA-256，经验签 SSH 送 0700 暂存目录）；主目录同步命令待演练时补（G9）。<!-- 出处: deploy/hk/jt-workbench/README.md:3 -->

### 步骤 5 镜像构建与传输
源提交由 B 固定，不取浮动 main/latest；平台 `linux/amd64`。<!-- 出处: deploy/hk/README.md:66-67 -->

```sh
uv sync --locked --group dev
CJ_ENV=local PYTHONPATH=.:scripts uv run --locked python -B -m deploy.hk.build --platform linux/amd64
docker image inspect "g2c-beta:$G2C_RELEASE_SOURCE" \
  --format '{{.Architecture}} {{index .Config.Labels "org.opencontainers.image.revision"}}'
set -o pipefail
docker image save "g2c-beta:$G2C_RELEASE_SOURCE" | \
  ssh -i "$G2C_HK_SSH_KEY_FILE" -o BatchMode=yes -o StrictHostKeyChecking=yes \
  "$G2C_HK_HOST" 'docker image load'
```
<!-- 出处: 第1-2行 deploy/hk/README.md:76-77; 第3-4行 README.md:78-79; 第5-8行 README.md:92-96 -->

- 构建需 `CJ_PG_BINDIR` 指向 PG17；同一次构建产出应用和 operator 两个镜像，都要传。<!-- 出处: deploy/hk/README.md:74,82,253,257 -->
- 新机还需要：Caddy 固定摘要镜像 `caddy:2.11.7-alpine@sha256:e70b…`（拉取需外网）<!-- 出处: deploy/hk/compose.yaml:77 -->；`backup.image` 钉住的 operator 镜像<!-- 出处: deploy/hk/README.md:340 -->；
  拒收清理 GC 镜像（按 image ID 校验，须从旧机搬，G7）<!-- 出处: deploy/hk/application_release_host.py:379; backend/cj_api/REJECTED-INTAKE.md:41-44 -->；上一兼容版回退镜像。<!-- 出处: deploy/hk/README.md:38 -->

### 步骤 6 数据库
**情形 A（迁移，推荐演练这个）**

以下第 1–3 条直接动香港现网旧机：须 JT 批准并选定维护窗口后才执行。

1. 旧机：按维护窗口停入口，核空在途，停 api、worker，暂停日备 timer。<!-- 出处: deploy/hk/README.md:486 -->
2. 旧机：停 `postgres` 服务后，把 `local-pg`（含 `pg/data`、`pg/birth.json`、`local-db.env`）原样搬到新机。具体命令待演练时补（G2）。
3. 同时搬 `control`（含 `oss-quota`、`budget`）、`budget`、`backups`。`control` 不随数据库恢复，是连续信任锚，丢了不能凭旧签名重开。<!-- 出处: deploy/hk/README.md:331-332,349-350; deploy/hk/compose.yaml:70-71 -->
4. 新机 `serve` 会核 `birth.json`、PG 版本 17 和 `pg_controldata` 的 system identifier，不一致拒绝启动。<!-- 出处: deploy/hk/local_postgres.py:139-148 -->

**情形 B（灾备，仅能验证备份可恢复）**

- 日备是 `g2c-beta-data-checkpoint.1` 包（`database.dump` + 签名 `manifest.json`），存私有桶 `g2c-beta-backup` 的 `backups/` 前缀。<!-- 出处: deploy/hk/README.md:329; deploy/hk/oss_backup.py:12,87 -->
- OSS 用香港内网端点 `oss-cn-hongkong-internal.aliyuncs.com`；新机须在同地域才能访问。<!-- 出处: deploy/hk/oss_backup.py:19 -->
- 现有隔离恢复只恢复到 `/rehearsals/<32位ID>` 下的新 PG17，验证后撤销目标，不替换现役库、不开公网。<!-- 出处: deploy/hk/README.md:354,362-363,692 -->

```sh
docker compose --env-file /srv/g2c-beta/compose.env -f /srv/g2c-beta/deploy/hk/compose.yaml run --rm --entrypoint python backup -B -m deploy.hk.recovery --base /backups/BASE_ID --safety /backups/SAFETY_ID --rehearsal-id ORIGINAL_32_HEX_ID
```
<!-- 出处: 第1行 deploy/hk/README.md:695；hk-local 下需加 -f deploy/hk/compose.local-pg.yaml，见 deploy/hk/daily-backup.sh:7 与 compose.local-pg.yaml:31-33（G13） -->

- 中断后同一命令加 `--resume`，用原 ID；失败不销毁目标。<!-- 出处: deploy/hk/README.md:698 --> 它需要 `/control` 的最新状态和恢复密钥，缺少则保持不可读写。<!-- 出处: deploy/hk/README.md:331-332 -->
- 把恢复结果升为现役库：仓库没有流程（G5）。`local_postgres stage` 只适用于从 Supabase 源一次性切换。<!-- 出处: deploy/hk/local_postgres.py:110-113 -->

### 步骤 7 compose 起服务
顺序：`postgres` → `migrate`（完成后）→ `api`、`worker` → `caddy`。<!-- 出处: deploy/hk/README.md:305,490; deploy/hk/compose.yaml:39,75,90 -->

```sh
cd /srv/g2c-beta
docker compose --env-file compose.env -f deploy/hk/compose.yaml -f deploy/hk/compose.local-pg.yaml up -d postgres
docker compose --env-file compose.env -f deploy/hk/compose.yaml -f deploy/hk/compose.local-pg.yaml up -d api worker
```
<!-- 出处: 第1行 deploy/hk/daily-backup.sh:3; 第2-3行 文件组合 daily-backup.sh:7，服务名 compose.local-pg.yaml:2、compose.yaml:25,45，api/worker 经 depends_on 先跑 migrate（compose.yaml:39,75） -->

- `migrate` 只执行已提交的追加链；有原 release 的重启不会重建已注销 namespace。<!-- 出处: deploy/hk/README.md:306 -->
- 起来后 `/health/ready` 要求签名 release、库 identity/schema 和 15 秒内的 worker 心跳；未就绪时业务读写全是 503。<!-- 出处: deploy/hk/README.md:319-320 -->

### 步骤 8 Caddy 与证书
- Caddy 只发布 80/443，反代 `api:8765`，`jtadmin` 走 `unix//config/jt-workbench/http.sock`。<!-- 出处: deploy/hk/compose.yaml:85; deploy/hk/Caddyfile:14,25 --> 证书由 Caddy 经 Let's Encrypt ACME 自动签，存 `/srv/g2c-beta/tls`。<!-- 出处: deploy/hk/Caddyfile:9-13; deploy/hk/compose.yaml:88; deploy/hk/README.md:244 -->
- DNS 未切前新机签不到新证书。情形 A 可搬旧机 `tls` 目录；否则 Caddy 等切 DNS 后再起（G15）。

```sh
docker compose --env-file compose.env -f deploy/hk/compose.yaml -f deploy/hk/compose.local-pg.yaml up -d caddy
```
<!-- 出处: 第1行 文件组合 deploy/hk/daily-backup.sh:7，服务名 deploy/hk/compose.yaml:76 -->

### 步骤 9 systemd 定时器
单元文件放 `/etc/systemd/system/`。<!-- 出处: deploy/hk/README.md:325,370 -->

| 单元 | 作用 | 出处 |
|---|---|---|
| `g2c-beta-backup.{service,timer}` | 每天 19:00 UTC 日备；成功后写心跳 | <!-- 出处: deploy/hk/g2c-beta-backup.timer:5; deploy/hk/g2c-beta-backup.service:11-13 --> |
| `g2c-beta-ops-alerts.{service,timer}` | 心跳与磁盘检查；定时器实际间隔 2 分钟 | <!-- 出处: deploy/hk/g2c-beta-ops-alerts.timer:5-6 --> |
| `g2c-rejected-intakes-prune.{service,timer}` | 每分钟清理 7 天前的拒收输出 | <!-- 出处: deploy/hk/g2c-rejected-intakes-prune.timer:2,6; deploy/hk/g2c-rejected-intakes-prune.service:8-9 --> |

```sh
systemctl daemon-reload
systemctl enable --now g2c-beta-backup.timer
```
<!-- 出处: 第1行 deploy/hk/README.md:370; 第2行 写法同 README.md:370 与 g2c-beta-backup.timer:9-10 -->

- 告警定时器等第一次日备成功写出心跳后再开，不手写心跳<!-- 出处: deploy/hk/README.md:370 -->；拒收清理定时器等 GC 镜像和 `rejected-intake-gc.env` 就位后再开。<!-- 出处: backend/cj_api/REJECTED-INTAKE.md:40-45 -->
- 情形 A 的新机首日：日备会接着 `control/daily.json` 的状态走；当天已备份时不会再导出。<!-- 出处: deploy/hk/backup.py:30-50 -->

### 步骤 10 告警接通
- JT 填 `/srv/g2c-beta/ops/alert.env`（见 0.1），然后演练一条：<!-- 出处: deploy/hk/README.md:369 -->

```sh
python3 /srv/g2c-beta/deploy/hk/ops_alerts.py drill
python3 /srv/g2c-beta/deploy/hk/ops_alerts.py check
```
<!-- 出处: 第1行 deploy/hk/README.md:369（脚本放置位置 README.md:370）; 第2行 deploy/hk/ops_alerts.py:343-344 -->

- `check` 输出 `active_alerts`、`failed_deliveries`、`channel`；渠道为 `none` 且有告警时退出 1。<!-- 出处: deploy/hk/ops_alerts.py:361-362 --> 外部探活按域名跑，不用改；切 DNS 后看一次 `hk-readiness.yml` 结果。<!-- 出处: deploy/hk/readiness_monitor.py:9; deploy/hk/README.md:367 -->

### 步骤 11 员工工作台
- 情形 A 搬了 `local-pg` 后，工作台库在同一 PG 集群内；其备份只在本机私有目录，不在 OSS（G3）。<!-- 出处: deploy/hk/jt-workbench/install.sh:10; deploy/hk/jt-workbench/README.md:7 -->
- 安装脚本要求 `probes/application-deploy.lock` 已存在、日备 timer 在跑、api healthy。<!-- 出处: deploy/hk/jt-workbench/install.sh:17-21 -->

```sh
bash <源码>/deploy/hk/jt-workbench/install.sh <源码> <提交 SHA>
```
<!-- 出处: 第1行 deploy/hk/jt-workbench/README.md:3 -->

- 库里无可用管理员时，JT 按工作台 README 建 `jtcao01`。<!-- 出处: deploy/hk/jt-workbench/README.md:13-18 -->

### 步骤 12 验证（切 DNS 前）
```sh
docker inspect --format '{{.State.Health.Status}}' g2c-beta-api-1
docker inspect --format '{{.State.Health.Status}}' g2c-beta-worker-1
curl --noproxy '*' --fail --silent --show-error --retry 2 --max-time 6 \
  --resolve api-beta.go2china.space:443:127.0.0.1 https://api-beta.go2china.space/health/ready >/dev/null
systemctl is-active --quiet g2c-beta-backup.timer
```
<!-- 出处: 第1行 deploy/hk/jt-workbench/install.sh:21; 第2行 容器名 deploy/hk/ops_alerts.py:44，要求 healthy 见 deploy/release-tools/README.md:97; 第3-4行 deploy/hk/jt-workbench/install.sh:156-157（需有效证书，见步骤 8）; 第5行 deploy/hk/jt-workbench/install.sh:19 -->

- 镜像架构与 revision 和源提交一致（步骤 5 的 `docker image inspect`）。<!-- 出处: deploy/hk/README.md:78-79 --> worker 日志读 `HostConfig.LogConfig` 应为 `local`、`50m × 20`。<!-- 出处: deploy/hk/README.md:211-214 -->
- 镜像内 `python -B -m deploy.hk.runtime_check`：无网络、不读真实 key。<!-- 出处: deploy/hk/README.md:630 -->
- 读回检查：`cj_ops_console` 是 NOLOGIN；jt-workbench healthy；告警 check 为 0；GC 日志正常。<!-- 出处: deploy/release-tools/README.md:61 -->
- `/health/ready` 200 不等于端到端 PASS；健康检查不调用付费模型。<!-- 出处: deploy/hk/README.md:132-134 -->

### 步骤 13 切 DNS（JT）与切后验证
须 JT 批准并选定切换时间后才执行；第 1 条停旧机属于香港现网写操作。
1. 确认旧机 api、worker、日备都已停（单一可写侧）。<!-- 出处: deploy/hk/README.md:361 -->
2. JT 在 Spaceship 把 `api-beta`、`jtadmin` 的 A 记录改到新机。<!-- 出处: deploy/hk/jt-workbench/README.md:45 -->
3. 公网读 `/health/live`、`/health/ready`；工作台读回 `/login`。<!-- 出处: deploy/hk/MONITORING.md:17-18; deploy/hk/jt-workbench/README.md:5 -->
4. 按服务端快速冒烟做中文问答、文字翻译、滴滴链接；需 JT 批的 ¥5 上限和 C 会话。<!-- 出处: deploy/hk/SERVER-SMOKE.md:3,7; deploy/release-tools/README.md:91 -->
5. 次日 03:00（北京）后确认日备成功、心跳写出，再 `systemctl enable --now g2c-beta-ops-alerts.timer`。<!-- 出处: deploy/hk/README.md:325,370 -->
6. 发布链工具仍写死旧机 IP，切换后要改（G12）。<!-- 出处: deploy/release-tools/hk-operator.py:28; deploy/release-tools/step-gate.sh:6 -->

### 步骤 14 旧机处置（JT 决定）
- 不删任何数据、镜像或备份；不改安全组、规格、计费。<!-- 出处: deploy/hk/README.md:4-5,146-149 --> 释放实例、删除数据由 JT 另行批准。
- 建议先只停旧机定时器，避免两台机重复写 OSS、重复计 OSS 额度。<!-- 出处: deploy/hk/README.md:345,349 -->

## 3. 已知缺口

- G1（已修）`host-prepare.sh` 原来写死旧机 hostname 和已过期的截止 1796054400；现在由 `CJ_PREPARE_HOSTNAME` 指定主机，上限跟 hk_demo 授权截止。它装的 Docker/Compose 仍未钉版本，文档只写兼容 Compose 2.27。<!-- 出处: deploy/hk/host-prepare.sh:7-13,58-62; deploy/hk/README.md:230 -->
- G2 没有「从旧机搬 `/srv/g2c-beta` 状态到新机」的流程：搬哪些目录、用什么命令、如何保持属主/权限/inode、谁执行，都没写。
- G3 OSS 日备只含 CJ 业务库；`control`（release、latest、oss-quota、budget 锚）、`budget` SQLite、`plugin-state`、TLS、`demo-batches`、工作台库都不在异地。旧机丢失时这些无法恢复；工作台异地备份写明「待单独落实」。<!-- 出处: deploy/hk/README.md:328,331-332; deploy/hk/compose.yaml:35,70-71; deploy/hk/jt-workbench/README.md:7 -->
- G4 没有命令行入口把 OSS 日备下载到新机；`download_package` 还要求本地已有原包的 `manifest.json`；OSS 只走香港内网端点，新机地域/VPC 要求未写进开机清单。<!-- 出处: deploy/hk/oss_backup.py:19,126-136 -->
- G5 没有把 OSS 恢复结果升为香港现役库的流程：`recovery` 只做隔离演练，`local_postgres stage` 只接 Supabase 源。<!-- 出处: deploy/hk/README.md:363; deploy/hk/local_postgres.py:111 -->
- G6 预算 producer 标识 `hk-beta-47.83.147.176` 含旧机 IP，写死在 compose 和代码里；新 IP 下是否保留、改了是否让原账 HOLD，未写。<!-- 出处: deploy/hk/compose.yaml:55; backend/usage/cj_usage/authorization_budget.py:79 -->
- G7 拒收 GC 镜像按固定 image ID 校验，新机须有同一镜像；搬运方式未写。<!-- 出处: deploy/hk/application_release_host.py:379 -->
- G8 hk-local 模式下所有服务仍挂 `supabase-ca.crt`，`common.env` 仍有 `CJ_SUPABASE_CA_FILE`；新机是否必须有、从哪来，未写。<!-- 出处: deploy/hk/compose.yaml:22; deploy/hk/common.env.example:5 -->
- G9 `/srv/g2c-beta/deploy/hk/` 宿主文件的同步命令未写，只说按 hash 核对后同步。<!-- 出处: deploy/hk/README.md:213 -->
- G10 `*.env.example` 落后于现网：缺 `CJ_BETA_DB_TARGET`、`CJ_BETA_DEMO_SUBJECTS_JSON`、`CJ_DIDI_MCP_KEY` 等；只凭示例写不出能启动的配置。<!-- 出处: deploy/hk/daily-backup.sh:6; deploy/hk/README.md:500; deploy/hk/configuration.py:58 -->
- G11 部分目录和文件属主未写：`control`、`backups`、`tls`、`caddy-config`、`plugin-state`、`probes`、`common.env`、`compose.env`。<!-- 出处: deploy/hk/README.md:304 -->
- G12 发布链工具写死 `root@47.83.147.176`；切机后要改，否则发布会连到旧机。<!-- 出处: deploy/release-tools/hk-operator.py:28; deploy/release-tools/step-gate.sh:6; deploy/release-tools/c-session-reissue-20261203.py:43 -->
- G13 README 的隔离恢复示例只用 `compose.yaml`；hk-local 下 backup 服务要靠 `compose.local-pg.yaml` 挂 socket，示例是否仍可用未核。<!-- 出处: deploy/hk/README.md:695; deploy/hk/compose.local-pg.yaml:31-33 -->
- G14 README 说告警每 15 分钟检查，定时器实际是 2 分钟。<!-- 出处: deploy/hk/README.md:368; deploy/hk/g2c-beta-ops-alerts.timer:5-6 -->
- G15 切 DNS 前新机拿不到 ACME 证书，`--resolve` 自检会失败；是否搬旧 `tls` 目录、Let's Encrypt 签发限额，未写。<!-- 出处: deploy/hk/Caddyfile:9-13; deploy/hk/jt-workbench/install.sh:156-157 -->
- G16 env 密钥的「指定钥匙串」是哪一个、旧机丢失时由谁从哪里恢复，未写。<!-- 出处: deploy/hk/README.md:229 -->
- G17 SSH 用 `StrictHostKeyChecking=yes`，新机 host key 如何核实并写入 known_hosts，未写。<!-- 出处: deploy/hk/README.md:95 -->
