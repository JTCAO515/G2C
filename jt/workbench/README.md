# JT 工作台

工作台在仓库根目录启动。阶段一的队列、案件和服务运营演练只使用合成数据，进程监听 `127.0.0.1` 上的 HTTPS。默认的内存适配器在进程退出时清空数据。启用 PostgreSQL 后，员工账号、会话、限速、合成队列、复核和审计在工作台独立库内持久化。

## 本地启动

使用仓库锁定的 Python 环境。首次启动时在终端隐式输入管理员密码（两次）。登录只用账号和密码，没有第二因素（JT 2026-11-27 的决定，见 #1886）；密码至少 12 位，加盐 scrypt 存储。

用已信任且包含 `127.0.0.1` IP SAN 的本地证书，或者生成一张仅用于本次演练的自签证书。

```sh
jt_tls=$(mktemp -d)
openssl req -x509 -newkey rsa:2048 -nodes -days 1 \
  -subj '/CN=127.0.0.1' -addext 'subjectAltName=IP:127.0.0.1' \
  -keyout "$jt_tls/key.pem" -out "$jt_tls/cert.pem"
uv run --locked python -m jt.workbench --cert "$jt_tls/cert.pem" --key "$jt_tls/key.pem"
```

启动后打开 `https://127.0.0.1:8443/login`。自签证书只用于本次本地会话。管理员在「员工账号」页添加账号（账号、角色、密码两次）、重设密码、改角色、解锁、停用、启用，以及删除已停用的账号（清除密码，用户名保留以维持审计）。停用、删除、改角色和重设密码都会撤销该员工的现有会话；管理员不能停用、删除或降级自己，可以重设自己的密码（之后需重新登录）。每个操作写审计，审计与页面都不含密码。现阶段不要求员工首次登录改密码。

本地会话最长 60 分钟，连续 15 分钟未使用则过期。单账号连续失败 5 次锁定 15 分钟。整个工作台每分钟接受最多 20 次登录尝试。退出后服务端撤销当前会话。

## 运行测试

```sh
uv run --locked python -B -m pytest -q -p no:cacheprovider jt
```

鉴权测试使用合成账号和固定时间。审计接口支持追加登录、失败、查看、标注、揭示事件。工作人员查看信号与复核员提交标注、导出评测样本均写入追加审计。字段揭示功能属于后续阶段。

## 使用队列与导出

管理员创建值班处理员或复核员账号后，使用该员工账号登录，在导航中打开「待办队列」。默认加载 `jt.synthetic.generate_dataset(seed=1706)` 的合成信号。队列按级别、响应截止、发现时间和内部顺序字段排列，筛选与详情由服务器渲染。队列时间显示为北京时间。

P0 横幅在打开队列时可见。页面每两秒刷新本机的告警数量，轮询不会延长会话。点击「开启提醒」可启用本地声音和已获权限的浏览器通知，权限不足时仍可看到横幅。

复核员可标注真实级别、误报、漏报与备注，并查看历史。误报样本的真实级别为空。导出按钮下载 `jt-review-samples.json`，使用 `jt-workbench-review-export.v1`。每个已复核信号取最后一条标注，包含信号类型、识别级别、脱敏证据与版本，以及 `review.actual_severity`、`review.false_positive`、`review.missed`、`review.note` 和 UTC 时间。Case 关联只使用 `case_id`，源事件引用、员工账号和内部信号编号均不进入导出。

引擎联调通过 `jt.common.SignalSink` 调用 `MemoryQueue.publish(signal)`。同 ID 同内容的重复交付只入队一次，同 ID 不同内容会拒绝。阶段一的默认种子未建单。


## 外测用户

管理员在「外测用户」页查看 Go2China 账号池的编号和绑定状态。数据来自香港登录库的只读快照，带快照时间（北京时间）；缺少快照时页面显示暂不可用。快照只含账号注销后按登记仍保留的字段（账号池编号和状态）；登录方式、绑定和最近登录时间随账号注销删除，不进快照。快照超过一小时或时间晚于工作台时钟时不再显示账号，只提示重新导出。工作台容器继续使用自己的数据库。

接入快照配置后管理员可逐行录入邮箱，下载一批最多 50 个地址的 JSON 名单。表单不会把邮箱存入工作台数据库或审计。下载的名单含邮箱，只交授权发布人员处理。下载和访问均经员工权限检查并写审计，下载单独记为「下载外测名单」。发布人员按 [外测接入步骤](../../deploy/hk/jt-workbench/README.md#接入外测用户页1883) 生成并应用现有登录准入配置，再通过 TestFlight 邀请外测用户。

## 本地 PostgreSQL

使用工作台专用的 `jt_workbench` 数据库，迁移角色为 `jt_workbench_owner`，应用角色为 `jt_workbench_runtime`。两个角色分别由部署侧预设，均为非超级用户，运行角色不加入迁移角色。连接串 `JT_WORKBENCH_DATABASE_URL` 显式指定 `host`、`dbname` 和 `user`。连接可以使用专用 Unix 套接字。

- 启动迁移进程使用所有者的连接串，执行 `uv run --locked python -m jt.workbench.postgres up`。空库本地验证可运行同一命令的 `down`，已有业务数据时会拒绝。
- 常驻应用用运行角色的连接串执行前面的启动命令。应用检查数据库、角色和审计权限，再加载确定性合成信号。已有管理员时可直接启动。迁移和常驻应用使用同一变量名，各进程只接收自己的连接串。
- 运行角色对审计表仅有 SELECT 和 INSERT。身份、限速、会话和队列动作通过同一数据库级事务锁串行化，复核和审计使用同一事务提交。会话与限速时间使用数据库时钟，让多个进程共享同一时基。

可通过 `JT_WORKBENCH_TEST_PG_BINDIR="$(pg_config --bindir)" uv run --locked python -B -m pytest -q -p no:cacheprovider jt/workbench` 运行工作台测试。集成测试自行建立临时 Unix 套接字数据库，禁止 TCP 监听，测试完成后清理临时集群。常规测试继续使用内存适配器。

## 容器入口与 S 线接入

从仓库根目录构建。传入由同一 `pyproject.toml` / `uv.lock` 构建的、S 线已批准的 G2C Python 运行镜像。工作台镜像仅新增 JT 源码与迁移，运行入口和 UID 与 CJ 运行容器分开。

```sh
docker build --pull=false --network=none \
  --build-arg JT_WORKBENCH_RUNTIME_IMAGE="$JT_APPROVED_RUNTIME_IMAGE" \
  -f jt/workbench/Dockerfile -t jt-workbench:local .
```

| 入口命令 | 配置 | 用途 |
| --- | --- | --- |
| `migrate` | 所有者的 `JT_WORKBENCH_DATABASE_URL` | 一次性启动任务，应用工作台迁移，成功后才启动常驻应用 |
| `bootstrap-admin --username <账号>` | 运行角色的 `JT_WORKBENCH_DATABASE_URL` | 在受控终端用隐藏提示输入密码（两次）创建首个管理员；已有启用的管理员时拒绝执行 |
| `serve`（默认） | 运行角色的 `JT_WORKBENCH_DATABASE_URL`、`JT_WORKBENCH_PUBLIC_HOST=jtadmin.go2china.space`、`JT_WORKBENCH_HTTP_SOCKET=/run/jt-workbench/http.sock` | 通过 Unix socket 处理工作台 HTTP |
| `healthcheck` | `JT_WORKBENCH_HTTP_SOCKET` | 走同一 socket 上的内部 Host 检查数据库，不托管公开健康路由 |

迁移任务和常驻应用各接收自己的 600 环境文件，连接串显式包含 `host`、`dbname=jt_workbench` 与角色名。迁移用 `jt_workbench_owner`，常驻和受控引导用 `jt_workbench_runtime`。现有 PostgreSQL 的角色、库、认证规则、备份和恢复由 S 线接入。应用连接只授独立库 CONNECT、工作台 schema USAGE 和迁移列出的表权限。运行角色对审计仅有 SELECT/INSERT，不加入所有者或 CJ 角色。数据库认证应按库与角色限定，保留 CJ 的 peer 映射并阻断工作台使用它。Docker 默认工作台 UID/GID 为 10031，接入时核对与 CJ peer 映射无冲突。

将独立 HTTP socket 目录挂给这两个服务。工作台写入、Caddy 只读，目录归工作台 UID 所有，建议 0750，Caddy 用共享 GID 访问；socket 为 0660。Caddy 的 HTTPS 站点将 `unix//run/jt-workbench/http.sock` 作为上游，显式传送规范 Host，并用 HTTPS 站点的单个 `X-Forwarded-Proto: https` 覆盖来路同名值。常驻应用仅在 Unix socket 接收 HTTP，无 TCP 监听及端口映射。数据库使用另一条专用 Unix socket 挂载。

本机单进程导入与 scrypt 峰值约 186 MiB。ARM64 的离线容器启动与健康检查峰值约 192–200 MiB，建议在 S 线部署验证时以 256 MiB 单容器上限作为起点，按现有主机监控和并发验收调整。此值为本地估算。首个管理员引导由 S 线在目标库私有环境完成。生产访问的公网负例和同机 CJ 回归属于 #1886 Part 2。

## 演练案件

值班处理员登录后可从「案件」认领一个未分配的合成案件。详情、动作与已认领列表都按当前员工隔离。管理员通过只读审计查看操作，复核员继续使用信号队列。

案件详情由 `jt.playbook.CaseWorkflow` 计算当前步骤与版本。员工可以推进、生成合成草稿、确认或驳回。涉及改行程或付费的步骤显示独立客户同意门槛，员工页面没有录入客户同意的接口。客户同意只由可信本地演练入口录入。动作审计记录案件、员工、步骤、版本、结果和固定拒绝原因，未授权请求也不会进入 playbook。

演练案件和认领状态保存在进程内。网页部署启动会加载 JT1 的五个中英脱敏案例，覆盖 P0–P4。重启恢复各案例的初始演示状态，案件编号保持稳定。随案例初始化的合成历史不会追加到员工审计。启用 PostgreSQL 后，历史审计独立保留。审计写入失败后停止展示本实例演练案件，避免返回未登记的步骤变化。迁移 002 追加案件审计字段并保留原有基础 schema 标记，原入口可继续读取原字段。

## 演示运营台与首个管理员

值班处理员从「运营台」进入服务请求和官网线索。Part 0 的数据源仅包含合成记录，演示动作在当前进程内保留，启用 PostgreSQL 时操作审计独立保留。状态与凭据按 SERVICE-REQUEST@1 渲染，对客状态历史和员工凭据分别放在两个区域。每个相关页面标注「演示数据」。种子信号使用 JT1 合成 playbook 建单，处理员可从信号详情认领并进入案件。

首个管理员由 JT 在自己的终端运行 `bootstrap-admin --username jtcao01` 创建，密码由 JT 在隐藏提示里自己输入，不经过参数、环境变量、日志、聊天或仓库。库里已有启用的管理员时命令拒绝执行；只剩已停用的占位账号时可以再次运行。命令输出里没有任何凭据。完整的现场步骤见 [`deploy/hk/jt-workbench/README.md`](../../deploy/hk/jt-workbench/README.md)。

迁移 006 新增正式账号员工操作的审计动作（`signin_user_lookup` 和 P3 的三个写操作）、两列 `signin_account`（只存 12 位账号 ID）和 `signin_reason`，以及版本标记表 `signin_admin_audit_version`，可用 `down --steps 1` 单步撤销（已有这些动作的审计时拒绝）。即时查询走 CJ 管理 socket（`signin_admin.py`，`JT_WORKBENCH_SIGNIN_ADMIN_SOCKET`），见 `deploy/hk/jt-workbench/README.md`「即时管理通道」。同一通道还有账号操作（结束全部会话、停用、恢复，`POST /admin/beta-users/account`，需要 CJ 迁移 0067），账号 ID 输两次、原因必填，两边审计。

迁移 005 新增审计动作「下载外测名单」（`beta_roster_export`）和版本标记表 `beta_roster_audit_version`，可重复运行，可用 `down --steps 1` 单步撤销（已有该动作的审计时拒绝）。

迁移 004 把审计动作扩充为含「启用、删除、重设密码」，清掉没有密码的半成品账号和所有残留的验证器密钥、设置码，并新增版本标记表 `password_auth_version`。它可重复运行，可用 `python -m jt.workbench.postgres down --steps 1` 单步撤销（审计表已有新动作时拒绝）。

迁移 003 追加演示操作的动作和引用，原有基础 schema 标记不变。提交的演示操作先追加审计，再更新内存快照。应用重启会恢复演示内容，审计按 PostgreSQL 存储配置保留。

## Workbench 2.0 · OW1（生产化一期，#3565 / Refs #1887）

- **生产默认隐藏合成假数据页面**：`jt/workbench/production.py` 以 `demo_routes=False` 启动，不挂载 `/queue`、`/cases`、`/operations`，也不在生产启动时写入合成演示信号。本地/测试模式（无 `ProxyEntry`）仍默认保留上述演练路由。
- **Lio's Picks 门店核实 CMS（`/admin/picks`）PG 持久化上线**：迁移 `007`（标记表 `workbench_v2_ow1_version`）新增 `picks_city_state`、`picks_places`、`picks_facts`、`picks_snapshots`（只追加、`author <> reviewer` 数据库约束）、`picks_change_requests`（只追加复核约束、驳回必填原因）、`picks_correction_tickets`、`picks_audit`（只追加），并在 `jt_workbench.audit` 中新增 `picks_*` 审计动作与 `picks_ref` / `picks_reason` 列。`production.py` 以 `PicksStore(pg=store)` 挂载，零 Ed25519 私钥驻留，仅导出未签名 `g2c-picks-overlay.1` 交离线签名链。
- **官方事实保鲜看板（`/admin/facts`）**：只读加载 `backend/fact/cj_fact/card_reviews.v1.json` 与 5 类规则集，按「已过期 / 7 天内到期 / 正常」排序告警与筛选，展示复核线与官方 `https://` 出处链接，同步服务 App 与官网 2.0 SEO/GEO 新鲜度治理。
- **统一侧栏/顶栏信息架构与细粒度 RBAC**：支持 `admin`（超管）、`ops`（运营）、`content`（内容与核实）、`support`（客服排障）、`auditor`（只读审计）五类岗位角色隔离，并向下兼容既有 `operator` / `reviewer` 历史角色。
- **`vercel-beta-admin` 收编指引**：`vercel-beta-admin/` 已标注退役过渡横幅与迁移文档，统一指向 `jtadmin.go2china.space/admin/beta-users`（保留只读回滚兼容）。

## 本机内容发布和上架准备演练

沿用上面的临时 TLS 证书，在未设置工作台数据库的终端启动。两个可选入口默认关闭，可单独启用。演练结束后退出进程，账号、申请、签名密钥、内容和回执都不会保留。

```sh
uv run --locked python -m jt.workbench --cert "$jt_tls/cert.pem" --key "$jt_tls/key.pem" \
  --content-lab editor review --feed-port 8444 --review-rehearsal
```

1. 在终端为 editor 设置密码。登录「员工账号」创建名为 review 的独立管理员，使用两个浏览器会话。这里只使用合成材料和账号。
2. 首页「服务器功能开关」可查目录、依赖和运行证据。仅两个示例有模拟状态和申请路径。申请不会改变香港配置，也不能代表实际生效。
3. 在「内容发布」选北京地铁图、酒店简介与智能排序，核对灰度和有效期，提交预览。review 复核后由 editor 确认发布。回滚需要重新复核，产生更高版本号。该流程仅供本机 103 测试宿主使用。测试宿主需单独信任本轮公钥及证书。8444 仅分发已签名清单与图片，不提供员工页面。发布成功不代表客户端已采用。
4. 「上架准备」位于 `/admin/app-review`。核对脱敏底稿、首发资格和订阅验收。这里不连接 Apple。演练记录不能代替真实证据。正式提审、回复和发布由 JT 本人执行。

### 上架演练的材料来源

不传 `--review-rehearsal` 时不挂载上架页。单独传这个开关只显示虚构的合成样本，不读取本机目录或环境变量。样本里的资格、商品和构建号只用于验证流程。页面不提供正式审核、放行或实际下载结论。

如需本机预览已人工脱敏、获准查看的文本，在仓库及容器构建上下文之外准备独立目录。以下命令中的 `review_dir` 为当前终端指定的绝对目录。不要把底稿、目录值、账号或凭据写进仓库、命令脚本或部署配置。

```sh
uv run --locked python -m jt.workbench --cert "$jt_tls/cert.pem" --key "$jt_tls/key.pem" \
  --review-rehearsal "${review_dir:?请先指定独立的脱敏材料目录}"
```

- 目录须是实际路径，不能含上级跳转或符号链接。只放 `01.txt` 到 `06.txt` 六个 UTF-8 纯文本文件，使用 LF 换行。每份最多 16 KiB，不允许硬链接、特殊文件、目录或文件对组和其他人可写。建议目录权限 0700，文件 0600。不要上传材料或将目录挂载到容器。
- 格式示例见 `app_review_sources.sample_docs()`。按顺序为双语商店字段、26 项数据及接收方清单、地区声明、双语审核备注、A1–E4 共 21 项核对、P1–P4 与 S1 选择及双语增补。保留标题、表格列、编号和分隔格式。不得放入私信原文、个人信息、账号、联系方式、内部路径、合同、凭据或原始回执。程序只筛查常见敏感格式，不能替代人工脱敏。
- 只在回环 HTTPS 内存模式下启用。私有预览限定启动时唯一的本地管理员，后续新增管理员不可见。原管理员密码或权限有变时，退出进程后重新启动。启动时一次性只读加载，拒绝异常目录或不完整底稿，不退回样本。更换文件须重新启动。演练记录不写回底稿，不进入内容分发服务。
