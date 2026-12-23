# 香港发布工具（deploy/release-tools）

香港 beta 的发布链脚本（#1950）。以前这些脚本只放在开发机的 `~/.local/share/g2c/b-server-smoke-20261118/`，没有版本管理。现在代码放在仓库里，改动一律走 PR，**按红线审查**。

## 代码和状态分开

- **代码**：本目录。脚本之间按仓库里的相对路径互相调用（`CODE = Path(__file__).parent`）。以前各脚本运行时会互相核对 sha256，现在去掉了，改由 PR 审查来保证代码正确。
- **冒烟登录**：`s-build52-quick.py`、s55、s60、s63、s65、`s-build53-batch-smoke.py`、`s-build53-batch-smoke-late.py` 都借用 `build52-quick-translation.py` 的 LOGIN，再统一经 `translation_login.py` 改写：改用翻译名单检查并加 consent。检查时会传入正式号池 `formal_pool()`，因为 `s-signin-pool-roster.py plugins` 之后翻译名单里会有池号，不传就登录失败（#2612）。镜像里没有 #2565 时仍然只传一个参数。新工具要登录的话也调它，不要自己再写一份 replace。
- **状态**：都在仓库外，由环境变量 `G2C_RELEASE_STATE` 指定，默认是 `~/.local/share/g2c/b-server-smoke-20261118`。包括：
  - gate：`<run>-forward-gate.json`；
  - 证据：`release-*-evidence.json`、`*-hk-identity.json`、`*-image-proof.stdout`；
  - 每一步的 stdout 和 stderr；
  - ABI 策略副本：`policy-*.json`；
  - C 会话令牌：`c-20261119-zh.jwt`；
  - 翻译冒烟夹具：`translation-supplement-20261123-fixtures/`。
- **状态目录的同级目录**（`$G2C_RELEASE_STATE/..`）：
  - `b1048-m1-deploy-20261116/`：G2C 组合成测试邀请 `A1124-198-shortcode-samples-20261117/group-g2c.invite`，以及回滚驱动 `app-release-idle55-compat3-gatebytes-20261117.py`；
  - `b759-national-20261112-03/zh.jwt`：旧冒烟入口用的 C 会话。
- **不进仓库的东西**：令牌、邀请码、样本凭据、发布证据、日志和主机数据。仓库里只记它们的路径约定。私有文件的权限必须是 600，脚本会拒绝软链接。
- 本机副本和「禁止清理」说明放在 `~/.local/share/g2c/keep/`。**`~/.local/share/g2c/` 下的东西任何线都不能清理**：2026-11-27，清理脚本删掉了 b1048，当晚的发布因此中止。
- SSH 私钥默认是 `~/.ssh/g2c-beta.pem`，可以用 `G2C_RELEASE_SSH_KEY` 改。

## 怎么运行

- 当前目录必须是**发布源的精确检出**，并且干净（脚本会断言 `git rev-parse HEAD == 源`）。脚本用绝对路径调用本目录里的文件：
  ```
  cd <worktree at S>
  python3 -B <这份仓库检出>/deploy/release-tools/s-build53-batch-stage.py stage-permanent $S $P $R
  ```
- 要导入仓库模块的脚本，用发布源的环境去跑：
  ```
  env -u HTTP_PROXY -u HTTPS_PROXY -u NO_PROXY -u http_proxy -u https_proxy -u no_proxy -u ALL_PROXY -u all_proxy \
    sh -c "export PYTHONPATH=.:scripts:backend; uv run --offline --locked python -B <tools>/x.py ..."
  ```
  这类脚本包括 pre-cutover、batch smoke、drain、quick-restore、s55、verify。
- 所有命令都在沙箱外运行，因为要用到 SSH 和本机状态目录。
- `rel.sh`（#2318）把上面这段包装固化下来：`G2C_RELEASE_WORKTREE=<发布源检出> <工具检出>/deploy/release-tools/rel.sh <本目录里的工具名> 参数…`。它只跑**本目录里审过的工具**，不跑状态目录里的副本。它会检查工具检出和发布检出都是干净的 git 检出，要求 `G2C_RELEASE_STATE` 是绝对路径，去掉代理变量，最后一行固定打印 `EXIT <工具> <码>`。状态目录里还留着 #1950 之前的旧版脚本，不要再直接跑它们。
- **工具检出必须干净，并且正好是 main 上已审的提交**：开跑前执行 `git -C <tools> status --porcelain`，输出必须为空；再确认 `git -C <tools> rev-parse HEAD` 是已合并的提交。脚本之间已经不再互相核对哈希，这一步就是对应的保证。
- `G2C_RELEASE_STATE` 会解析成绝对路径，**不能放在任何 git 工作树里**，否则证据和令牌可能被误提交。
- 通过 `s54-release-transport.py` 启动时，传给 relay 的哈希是当场从 relay 文件算出来的，所以 relay 的自校验在这条路径上只能保证「本次运行全程用的是同一份字节」。relay 的内容是否正确，靠上一条的干净检出来保证。

## 普通应用发布（L 发布，schema 不变）的顺序

| 步骤 | 命令 | 前置条件 |
|---|---|---|
| 1 verify local | `s54-release-verify.py local $S <主 PR>` | 源提交首轮 CI 全绿；范围内每个 PR 的精确 head 都有 `Review: APPROVE`；ABI 策略已换代（见下）。 |
| 2 hk-verify | `s54-release-verify.py hk-verify $S <主 PR>` | 镜像已用 `deploy.hk.build --platform linux/amd64` 构建，并通过 `docker save \| gzip \| ssh 'gunzip \| docker load'` 传到香港；本机和香港的 config、layers 一致。 |
| 3 stage-permanent | `s-build53-batch-stage.py stage-permanent $S $P $R` | 香港上 `probes/$R` 必须还不存在：每个 run 号只能用一次。 |
| 4 write-gate | `s-build53-batch-stage.py write-gate $S $P $R` | 窗口 29 分钟，从写入时刻算起；香港端用 `xb` 方式写入，**只能写一次**。要在 apply 前约 8 分钟写，让窗口盖住 apply 之后的读回和冒烟。 |
| 5 pre-cutover | `s-build52-pre-cutover-preflight.py $R` | 在旧服务上用 C 会话和 G2C 组合成会话各登录一次，provider 调用为 0；需要上面的邀请码文件。 |
| 5b 主机文件（#2243） | `host-files.py diff $S`；有差异时 `host-files.py apply $S <accept.json>` | 只读的 diff 列出主机上 deploy/hk 文件（compose、Caddyfile、日备脚本、ops_alerts.py、systemd 单元，清单见脚本 `MANIFEST`）与源提交的每处差异，退出码 0 表示一致、3 表示有差异；完整 diff 和接受模板写在状态目录。有差异时按下面「第 5b 步细则」写接受文件、apply、让改动生效；**apply 之后第 6 步没完成，要在下一次日备前 restore**（见细则）。 |
| 6 apply | `python3 -I -B s54-release-transport.py apply $S <launcher sha256> $R`（GH_HOST=github.com） | **不能重跑**。失败就保持现状，对账后换新的 run 号。 |
| 7 readback | `s-build53-batch-stage.py readback $S $P $R` | |
| 8 batch smoke | `s-build53-batch-smoke.py $R` | 窗口剩余不到 145 秒时，改用 `s-build53-batch-smoke-late.py`。 |
| 9 drain | `s-build52-drain.py $R drain $S <新镜像 ID>` | |
| 10 quick-restore | `s-build52-quick-restore.py $R` | |
| 11 s55 功能冒烟 | `s55-smoke.py $R taxi\|nearby\|english` | 每项最后一行 `status` 为 `PASS` 才算通过。**`QUOTA`（退出码 3）= 未验证，不能当 PASS**（#2536）：只在打车搜索或 link 返回 `429 {"error":"quota_exceeded"}` 时出现，说明 @88 这个账号当天（上海日）的打车次数已用完（每项每天 50 次；taxi 加 english 每轮用 5 次搜索、1 次 link）。执行记录里要写明「该项未验证」，等 00:00 Asia/Shanghai 配额重置后补跑这一项，补跑结果 PASS 才算完成；如果补跑不了（run 号或窗口限制），就在下一次发布里补，补上之前一直算未验证。其他 429、5xx 和结构错误仍然是 `FAIL`，按冒烟失败处理。执行单里每次都要写上这一条。 `s55-smoke.py $R currency`（1b 第 7b 项，总控 12-09）：用 @88 调一次汇率插件（`POST /v1/tools/currency/rates`，欧洲央行参考汇率，没有每日配额），回答要有 `source=ECB`、`base=EUR`、`EUR=1` 和 `CNY`，只输出日期和币种数。池号名单写坏时启动不拒绝，但九个带名单的插件对 G2C@01–99 一起关掉，所以 1b 和补号窗口每次写过名单、启动之后都要跑它，不通过就按 1b「中途失败」还原。它不是发布冒烟：用当前在跑镜像对应的发布 R（forward-gate、batch、smoke-restore 都要已产生）；同一个 R 上每个证据名只能用一次，再跑一次用 `currency2`…`currency5`。任何 4xx/5xx（包括 429）都是 `FAIL`，不会出 `QUOTA`；超时和断连是 `UNKNOWN`（退出码 1），同样不算通过。判读（#2611 审查 P2-1）：`http_403` 是汇率名单把 @88 关掉了，也就是名单写坏时的样子；登录阶段就失败（没有 JSON 状态行，`roster_smoke_admission_unverified`）说明翻译名单没过检查，也是名单问题；`http_502`/`http_503`/`http_504` 是欧洲央行取数或当天缓存的问题（某个法兰克福日第一次取数失败后，到柏林时间 17:00 换日之前都会返回 503），不能据此判定名单坏了，停下报总控；`UNKNOWN` 可以用 `currency2` 重跑一次。 |
| 12 规划、保存、读回（**必跑**，#1726） | `s60-lio-smoke.py $R plan3` | 接在 s55 后面。期望最后一行 `{"kind":"plan3","status":"PASS","trip_saved":true,"trip_read":true}`：@88 在日历路由规划北京 2 天，时间线报告已存入行程，再用 `GET /v3/lio/trip` 独立读回同一个行程（`trip_readback` 行只有版本、是否同一行程、天数）。FAIL 按冒烟失败处理；结果原样贴进本次发布记录。 |

### 第 5b 步细则（host-files.py，#2243）
- **接受文件**：执行单逐个列出差异文件。同步写 `{"from","to"}`，有意保留主机版写 `{"from","keep":true}`；必须正好覆盖全部差异，否则整个拒绝。**涉及隐私的变化**（新的日志落盘、新挂载）先经总控单独确认，没确认就用 keep。
- **apply**：要求发布锁空闲、日备不在运行（开始时查一次，每写一个文件前再查一次）。离日备时间（每天 19:00 UTC）不足 15 分钟时不要跑。先把主机原文件备份到 `probes/host-files-<S>-<接受文件>-<时间>/`（含 `manifest.json`：主机路径、sha256、权限、属主），再逐个替换并读回。不重启、不重载任何东西。
  - 主机上是符号链接的路径一律拒绝，要人工处理。
  - Caddyfile 原地写入（同一个 inode），因为 caddy 是单文件挂载，换 inode 后容器看不到新内容；其余文件写临时文件、校验后改名。
- **报告里的 `needs` 说明怎么生效**，C9 在执行单里逐项做：
  - `compose up`：随第 6 步的 up 生效。
  - `systemctl daemon-reload`：单独执行。
  - `caddy reload`：先校验主机上的新文件 `docker exec -i <caddy 容器> caddy validate --config - --adapter caddyfile < /srv/g2c-beta/deploy/hk/Caddyfile`（与 jt-workbench 相同），不通过就 restore，不发信号；通过后 `docker kill --signal USR1 <caddy 容器>`，再用 `curl --resolve api-beta.go2china.space:443:127.0.0.1 https://api-beta.go2china.space/health/ready` 确认；配置有错时 Caddy 保留旧配置，看 caddy 日志里的 reload 错误。不要重启 caddy 容器（会断开连接；配置有错时入口起不来）。
  - `next daily backup`、`next alert or backup run`：下一次定时运行时生效。
- **apply 之后第 6 步没完成**（失败按规定保持现状、换 run 号，或发布中止）：主机上的 compose 已是新版，而镜像还是旧版。下一次日备走离线路径时会执行 `compose up -d --no-deps api worker`，用新 compose 加旧镜像重建 api 和 worker。所以要么在下一次日备之前完成发布，要么先 `host-files.py restore <报告里的 backup>`。restore 之后，同一个源提交可以重新 diff、apply（备份目录名带时间，不会冲突）。
- **restore**：只在每个文件仍是 apply 写入的版本、且备份副本 sha256 等于原文件时才动手，否则什么都不写。apply 新建的文件移进备份目录，不删除。报告同样带 `needs`，按上面的办法执行（compose 改回后要 `compose up` 才生效）。发布回滚时一起跑。
- **apply 报 FAIL**：工具已把动过的文件放回原样，报告里 `restored` 是放回的，`not_restored` 是没放回的。`not_restored` 里的文件按备份目录 `manifest.json` 手工放回：内容用备份副本，权限、属主照 manifest，读回 sha256 等于 `from`；新建的文件移走。restore 报 FAIL 时同样看 `not_restored`；这时报告里没有 `needs`，已放回的文件照上面的生效方式逐项处理（compose 放回后要 `compose up`）。**Caddyfile 在 `not_restored` 里，或 apply、restore 被中途打断时**，先不要 reload 或重启 caddy（磁盘上的文件可能是空的或半截），按备份放回、读回 sha256 后再处理。处理完先跑一次 `diff` 确认状态，再报总控。

第 12 步之后按需跑其余 @88 冒烟：`s60-lio-smoke.py $R plan3plain|plan2d|lio|ask`、`s63-tripfacts-smoke.py $R facts`（只在 CJ_LIO_TRIP_FACTS 打开时）。它们和 s55 一样依赖 batch 与 quick-restore 的结果文件，必须串在后面。`plan3plain` 复用 plan3，同样要求读回通过。`s60-lio-smoke.py $R status lio-dialogue-<另一个账号的会话 id>`（#2230，CJ_LIO_TIMELINE_STATUS=1 时）用 @88 的冒烟凭据跑 `deploy/hk/lio_status_smoke.py` 的带登录三项：自己的会话 200 且字段正好、别人的会话 400、连发 80 次出现 429 quota；约 85 次只读 GET，不发消息，接在第 12 步后。注意：单跑 `status` 时 own_explicit 读的是 @88 的**默认**会话，而每次冒烟都开新会话，默认会话一直是空的（契约规定返回 null），所以 own_explicit 会以「no conversation yet」失败（12-08 第十六步就是这样；跑过 `richpre` 之后默认会话有了一行，own_explicit 就会通过）。要验证 own_explicit，改跑 `s60-lio-smoke.py $R plan3status lio-dialogue-<同上>`（#2230）：先跑一遍 plan3（同样要求读回通过），再在同一次登录里用它刚规划的会话做状态检查，多出一行 `own_planned`；只有「默认会话为空」这一项失败可以由 own_planned 代替，其他任何一项失败都判 FAIL。代价是多一次规划（模型和高德各一次规划的量）。会话 id 在本机是命令行参数，到香港只经 stdin，不进输出和证据文件；要用另一个真实账号已有的会话 id（不存在的 id 也会得到 400，验证不到「别人的会话」）。第 12 步只适用于 L 发布：s60 要求 `$R` 是本次 L 发布的 `b-smoke-20261118-NN`，并且 forward-gate、batch-chat-verdict、smoke-restore 都已产生；schema 升级（step 程序）发布不产生这些文件，规划冒烟按该次执行单另行安排，不要拿旧 run 号凑数。

v2 与日历路由的判定口径（#2510，12-08 定）：App 正式组装和 Demo 走 v2（`/v2/lio/messages`）。61 不切日历路由，切换另见 #2513。
- **行程保存的主判是 `plan3` 和 `plan3plain`**，它们走日历路由（v3）。
- **`plan2d`**：v2 上带日期、按天列景点的规划。
  - 能不能存出行程，取决于 `CJ_LIO_FIXED_PARTIAL_SAVE_SUBJECTS_JSON`。S17 发布后的 0b 起，香港这个值是 `all`，对所有账号生效，所以 `trip_save` 要判：PASS 要求行程已存出，并且能从 `/v2/lio/trip` 读回同一个行程。
  - 名单退回成具体账号时，只有名单内的账号能 PASS（@88 在名单里）。
  - `sights` 只记录三个景点有几个出现在卡上，不判定。
- **`lio`**：v2 上没写日期的规划。按设计走讨论回复，不保存行程，所以最后一行 `trip_saved=false`、`status=FAIL`、exit 3 都是预期结果，不算冒烟失败。**#2633 修复上线并读回之前，`lio` 只判 `followup_question` 行的 `status=completed`，followups 不判**（62 总控 12-09 定）。原因：第二轮「故宫需要提前预约吗？」虽然判为 consult，但这个会话里 `planning` 仍为真（authority 不为 none，规划请求仍指向第一轮），consult 分支全部跳过，回到 `plan_preview` 讨论回复。这条路不写版式，所以 `layout=single`、actions 0、chips 0 是已知路由问题，不算失败。追问 chips 由 `ask` 项覆盖（判据：`layout=split`，并且 actions 或 chips 不为空）。S17 的 -76/-77 能拿到 split，是因为当时 intake 被 `core:overlap` 拒收，落到了回答路径；#2518 之后不再如此。#2633 上线并按它的执行单读回后，恢复判 followups（actions 或 chips 不为空）。App 切到日历路由（#2513）之后，再把 App 实际走的路由设为主判。
- `s65-content-smoke.py` 没有规划模式，不受这一条影响。

s-step68 第 2 步（api 开 `CJ_LIO_ANSWER_RICH=on`，并去掉自动保存开关；这个开关已在 #2657 第 1 批清退，发布工具不再写它）的功能读回分两次跑，都不带参数、用同一个 `$R`：
- **开关之前**跑 `s60-lio-smoke.py $R richpre`：不带 accepts、不带 conversation_id 读 @88 的 v2 时间线（默认会话），只留原始字节的 sha256 和长度（`rich_pre` 行），正文不进输出和证据文件。默认会话为空时（每次冒烟都开新会话，所以通常是空的），先往默认会话发一条普通问题（两个会话字段都不写），等它答完再读；代价是一次普通回答。要求每一行都已结束（completed 或 failed）。
- **开关之后**（脚本 ok、进程读到 RICH=on 之后）跑 `s60-lio-smoke.py $R richpost`：从这个 `$R` 最后一次 richpre（`richpre`，重跑过就是编号最大的 `richpreN`）的证据文件取 sha256 和长度（那次没有 PASS 就在登录前拒绝，见下面重跑一条），再用同样的请求读一次，逐字节相同才 PASS（`rich_post` 行 `same_bytes`）。不发消息。
- 两次都检查：`accepts=LIO-answer-rich.1` 返回 200；`LIO-answer-rich.2`、逗号列表、重复的 accepts 参数都返回 400（`rich_accepts` 行列出 4 个状态码）；rich.1 那一页任何深度都没有 `trip_receipt` 键（`rich_receipt` 行，`rows_with_rich` 只是参考：开关后带 `rich` 的行数）。RICH 关着时 rich.1 也返回 200（读起来和 followups.1 一样），所以 pre 也必须全过。
- pre 在读到之后等 15 秒再读一次，两次字节相同才 PASS（`stable`）：回答刚结束时记忆任务可能还在写这一行的 `memory`。`rows_with_memory` 是带 `memory` 的行数，只供判断失败原因。
- 每个证据文件名只能用一次。某次失败（网络抖动、503、429 等）要重跑同一阶段时，用同一个 `$R` 跑 `richpre2`…`richpre5` 或 `richpost2`…`richpost5`（例如 `s60-lio-smoke.py $R richpost2`）。post 只认这个 `$R` 编号最大的那次 pre，它必须是 PASS，并且有输出（那次 ssh 断掉没留下输出时 post 拒绝，不回落到更早的 pre）；开关之后不能再补 pre，这个 `$R` 已经跑过任何一次 richpost 时 richpre 在登录前就拒绝。post 因记忆在 15 秒之后才写入而字节不同（`rows_with_memory` 变了）时，按执行单撤回该步。
- **s-step68 第 3 步之后**（worker 读到 `CJ_LIO_PLAN_MEMORY=on`）跑 `s60-lio-smoke.py $R memplan`，这是 M-5 的行为抽查，用的是 @88。
  - 怎么跑：先读 `/v2/memories`。@88 已有表示慢节奏的 active `travel.pace` 记忆时只读，不改；没有就手动写入一条「我喜欢慢节奏的旅行」。然后在 v2 问一次「帮我规划北京两天」。v2 上没写日期的规划走讨论回复，按设计不保存。最后把刚才写入的那条暂停。
  - 输出两行：`memplan_state` 写 @88 记忆的变化；`memplan` 写 PASS 条件。
  - `seat_memory` 的取值：`unchanged`；`added_then_paused`；`not_added`；`added_not_paused`，表示暂停被拒，这一条还是 active，要人工暂停；`unknown_check_by_hand`，表示时间不够、没能读回，要人工核对。
  - 规划等到超时后，清理仍会尝试暂停，只要还剩一次短请求的时间。
  - 写入的那条只暂停、不删除，因为香港的删除操作要先经批准。每跑一次、写入一次，@88 上就多一条 disabled 的节奏记忆。
  - PASS 条件：completed、未保存行程、回复里提到节奏。只输出计数和布尔值。
  - 不写任何健康或宗教类记忆。只有 @88 原本就有这类 active 记忆时，才检查回复。检查用的是服务端的整条敏感词规则，不只是已有的那几条，所以回复里出现「礼拜天」这类词也会判 FAIL。@88 没有这类记忆时，`sensitive_absent` 记 `not_applicable`。
  - `mentions_pace` 是关键词匹配。普通规划回答里也常见「轻松」「慢慢」这类词，所以它只能说明回复没有和偏好相反，不能证明用了记忆。
  - 这是抽查，模型不一定说出依据；FAIL 记进 #2010，不触发撤回。
  - @88 原本已有别的节奏偏好时，不覆盖，直接 FAIL。
- **s-step68 第 4 步**（worker 读到 `CJ_LIO_MEMORY_USED=on`，镜像含 #2521）跑 `s60-lio-smoke.py $R memused`。它既是开关的读回，也是 M-3 的行为抽查。只用 @88，只跑一次。
  - 依赖的开关（都要读到要求值）：
    - worker：`CJ_LIO_MEMORY_USED=on`（本步打开）、`CJ_LIO_PLAN_MEMORY=on`（第 3 步，规划回复只在它打开时写 used）、`CJ_LIO_MEMORY_GUARD=on`；
    - api：`CJ_LIO_ANSWER_RICH=on`（第 2 步，关着时 rich.1 读起来和 followups.1 一样，没有 used）；
    - `CJ_LIO_MEMORY_CONSENT_REQUIRED` 打开时，@88 的记忆同意必须是 granted。
  - 前提：@88 在 api 的 `title_scopes` 里，也就是同时在 `CJ_BETA_DEMO_SUBJECTS_JSON` 和 typed 记忆策略的 profiles 里（#2519）。不在的话，标题恒为空，读回一定不过。
  - 怎么跑：
    1. 先读 `/v2/memories`。
    2. @88 有可用的 active 节奏记忆（`travel.pace`，不是健康或宗教类）就直接用；只认节奏槽，因为 worker 只把香港策略选定槽位的记忆交给模型，M-5 读的就是节奏。没有的话，把以前 memplan 留下、已暂停的那条 `s68-memplan-*` 节奏记忆恢复成 active；连这条也没有，就像 memplan 那样写入一条「我喜欢慢节奏的旅行」。节奏槽里已有一条健康或宗教类的 active 记忆时，什么都不动，直接 FAIL。
    3. 在 v2 问一次「帮我规划北京两天」，用 `accepts=LIO-answer-rich.1` 读这一行，数 `rich.memory.used` 里有几个标题。
    4. 暂停其中一条，优先暂停第 2 步恢复或写入的那条，然后重读同一行：这一条的标题应当消失，其余标题照旧。
    5. 收尾：每条动过的记忆都改回跑之前的状态。原本 active 的恢复，第 2 步恢复的那条重新暂停，新写入的那条保持暂停。不删除任何记忆。
  - 输出两行：
    - `memused_state`：`seed` 是 none、resumed、created 或 slot_holds_another_pace；`target` 是 seed、existing 或 none；`seat_memory`。
    - `memused`：只有计数和布尔值，不输出 id、标题、记忆原文或回答原文。
  - `seat_memory` 的取值：
    - `restored`：都回到了原状；
    - `created_then_paused`：新写入的那条已暂停，@88 多一条 disabled 的节奏记忆，和 memplan 一样；
    - `created_not_found`：写入请求被拒，或者应答丢失，读回时没看到这一条。它可能稍后才落库，所以要人工再读一次 @88 的记忆，看到 `s68-memused-*` 是 active 就把它暂停；
    - `unchanged`；
    - `not_restored`：有一条没改回去，要人工按 `memused_state` 处理，原本 active 的就恢复，其余的就暂停；
    - `unknown_check_by_hand`：时间不够，没能读回，要人工核对。
  - 常见情形是 @88 只有种子那一条，`used_before=1`。这时 `target_gone`、`used_after`、`others_kept` 只能说明标题不见了：暂停会让标题消失，标题因为别的原因整体消失（比如读同意状态失败）也会这样。所以这一条是抽查，不是「暂停生效」的证明。
  - PASS 条件：completed；`used_before` ≥ 1；`target_gone=true`；`used_after = used_before − 1`；`others_kept=true`；`sensitive_in_used` 为 0 或 not_applicable（@88 原本没有健康或宗教类 active 记忆时是 not_applicable）；`seat_memory` 是 restored、created_then_paused 或 unchanged。
  - 读回不过（`used_before=0`）时，先把两行原样记下，再按执行单撤回 USED，原因由 C2 查。可能的原因有四种：开关没生效；@88 的记忆同意不是 granted；节奏槽不在香港记忆策略的选定槽位里；RICH 没开。其他 FAIL 记进 #2001 和 #2010。
- 默认会话这一页只有普通问答，`trip_receipt` 检查在这里是附带的；「回执读出已关闭」按执行单靠代码证明，`/v4/lio/trip-undos` 404、进程环境和 api 日志不在本模式里，照执行单另查。
第十五步起另有 `s65-content-smoke.py $R idle5|idle5b|one1|badaling|badaling_city|metro|fact_palace`（@88；idle5 发 5 条基线、每条回答完再空闲 12 秒；idle5b 是同样的 5 条换个名字，供 idle5 已用过的 R 再测一次基线；one1 只发 idle5 的第一条（手机付款），完成且有回答即 PASS；badaling_city 是带「北京 / Beijing」的同一问法，不带城市的问法在第十六步修好前会重复查询失败；它按北京访客条目判定，必需护照、现场两项（现场含 on-site / onsite / in person / ticket office 等写法，不要求 badaling.cn），「长城内外」和预约 / 订票只记录不判定，出现「不能用护照」一类否定判 FAIL，条目 12-21 失效；badaling、badaling_city、metro 只在主机上做关键词判定，只输出命中项；metro 在 2026-12-10 00:00 北京时间前直接拒绝），依赖同 s63。`fact_palace`（#2435，s-step66 附节 F）中英各问一次「故宫要不要预约」：回答正文或该行 sources 的 URL 里有 `ticket.dpm.org.cn` 判 PASS，只输出 `in_answer`、`in_sources` 两个布尔和 sources 条数；它是 `CJ_LIO_FACT_BLOCKS=1` 的读回，开关关着时预期 FAIL。

`s-worker-flag.sh`：worker.env 开关的唯一写入工具（12-18、12-19、12-20、12-21 各步共用；用法、顺序和 `lab-off` 见文件头注释）。从本机经 ssh 在香港执行，只重建 worker，失败时自动写回原文件并再重建；`rollback-check` 只读，任何镜像回滚或 quick-restore 之前都要跑，必须退出 0（`CJ_LIO_ARRIVAL_BUTTON` 早于 bdbb25ca 的镜像都不认识，包括第十六步的 8c80b542；检查不看回滚目标，这一行在就拦；`CJ_LIO_SAFETY_LINES` 同理，#2529 之前构建的镜像都不认识；对话历史两个键（`CJ_LIO_DIALOGUE_HISTORY` 和它的 `_SUBJECTS_JSON` 名单）0e595168 之前构建的镜像不认识；`CJ_LIO_ENTRY_RULES` 190c0b81 之前构建的镜像不认识；`CJ_LIO_NO_TRAILING_QUESTION` efc0d333 之前构建的镜像不认识；`CJ_LIO_SAFETY_FIRST` 9773f466（#3078）之前构建的镜像不认识，S23 4d5cebfe 也不认识；`CJ_LIO_INTAKE_DEDUPE` 1c9a8e1c（#3317）之前构建的镜像不认识；`CJ_LIO_SAVE_WORDING` 从 fee19912（#3345）起才支持，S25.1 88ee21d4 等更早镜像不认识；新链路两个键（`CJ_LIO_HARNESS` 和它的 `_SUBJECTS_JSON` 名单）16c61426 之前构建的镜像不认识）。`CJ_LIO_SAFETY_LINES`（#2527/#2529）只登记、默认关：`set` 只接受 `=1`，关闭用 `unset`，只写 worker.env，common.env 或 api.env 里有这个名字时 `set` 拒绝。`CJ_LIO_ENTRY_RULES`（#2576/#2578）规则相同。`CJ_LIO_NO_TRAILING_QUESTION`（#2650/#2975）规则也相同，另外 `set` 要求 common.env 里恰好有一行 `CJ_LIO_PROMPT_TEMPLATE=1`（这个开关只在模板路径上起作用；只比较、不打印），`unset` 不受限制。`CJ_LIO_SAFETY_FIRST`（#3076/#3078，危及生命等高风险消息先出审过的提示句、这一轮不动记忆）只写 `1`、只写 worker.env，common.env 或 api.env 里有这个名字时 `set` 拒绝；worker.env 里有 `CJ_LIO_MEMORY_COMMANDS` 行时 `unset` 拒绝（`unchecked` 也一样；总控 1207、1210：记忆指令只能在它开着时开）。`CJ_LIO_INTAKE_DEDUPE`（#3317：模型在 unknown_fields 里重复写的字段名只留一个，不再拒收；S25 第 13 步打开，总控 12-16）规则同 `CJ_LIO_ENTRY_RULES`：只写 `1`、只写 worker.env，common.env 或 api.env 里有这个名字时 `set` 拒绝，与其他键没有先后顺序。对话历史（#2580）先写名单（`all`，或逗号分隔、都在 `CJ_BETA_SUBJECTS_JSON` 里的受邀主体），再写开关 `=1`；读回只显示 `all` 或 `n=<个数>`。新链路（build 100，#2657）同样先写名单、再写开关 `=1`，名单只收逗号分隔、都在 `CJ_BETA_SUBJECTS_JSON` 里的试用账号（`m4-synthetic-demo-` 加 12 位），不收 `all`；读回只显示 `n=<个数>`（手工写进去的 `all` 读回如实显示 `all`，这时 `set CJ_LIO_HARNESS=1` 拒绝）。worker.env 里还留着已退役的自动保存开关或它的名单（#2657 第一批清退，名字见脚本文件头注释）时，任何写入都拒绝。

`CJ_LIO_SAVE_WORDING`（#3325）默认关闭，仅允许在 `worker.env` 写入 `1`。回退到 fee19912 之前的镜像时，若该键存在，先用 `s-worker-flag.sh unset CJ_LIO_SAVE_WORDING <sha256>` 移除该键并读回。确认 `worker.env`、`api.env` 和 `common.env` 均无该键，且 `s-worker-flag.sh rollback-check` 退出 0 后才能回滚。`lab-off` 不会移除该键。

`s-api-flag.sh` 只管理 api.env 中的 `CJ_ME_PROFILE`、`CJ_ME_MEMORY_UPDATES` 和 `CJ_ME_AVATAR`，不写年龄限制。先用 `show` 核对镜像登记和当前状态。确认 S26 的 0076、当前披露与授权后才可设置记忆更新时间，头像还要核对 0075，等内部组安装 102 并实测更换和删除入口。每次 `set <键>=on` 只追加一行，记录该次 before 摘要，核对读回。失败时按脚本回写并重建。回旧镜像前，对它不认识的键按启用逆序运行 `unset <键> <该次操作前的 SHA-256>`，核对其余字节不变。脚本与其他开关共用锁，拒绝跨配置重复、镜像不识别或日备中的操作，不复制或打印 api.env。每次只重建 API，提前通知短暂停服。

`s-signin-flag.py`：正式登录开关（`CJ_FORMAL_SIGNIN_*`，signin-hk-runbook-open.md）的唯一写入工具，经 `rel.sh` 运行（用法见文件头注释）。worker.env 写 METHODS、ADMISSION、MAILER、两个 AUDIENCE、Apple 的 TEAM_ID 和 KEY_ID（#2408 登记之后才能写），以及 ALLOWLIST（只从 `probes/allowlist-<时间>.json` 读，不打印摘要）；api.env 只写 METHODS。JT 录入的 8 个密钥（含 #2408 的 Apple 私钥和撤销密钥）只能删、不能写。每次写入前先用**候选文件**在一次性容器里离线预检（`--network=none --user 10001:10001`，带 common.env，跑 `load_secret_environment`、`Runtime.load` 和 worker 的 `load_worker()`），不过就不写、不重建；只重建对应的一个角色，失败自动写回。顺序：打开先 worker 后 API，关闭先 API 后 worker（API 的 METHODS 必须是 worker 的子集）。`unset … --stopped` 只在该角色容器没有运行时可用（1b 窗口、灾备重开）：照常加锁、检查顺序、离线预检，然后只换文件、不重建；之后必须用 `up -d --no-deps --force-recreate <角色>` 启动，不用 `docker start`（执行单规定一律重建，这样容器也会带上当前的 common.env 和 compose 配置）；写入期间已经在运行的容器仍读旧文件（单文件绑定挂载），所以写入期间被启动算失败。`check [--assume email]` 只读预检现有文件；`--assume` 只在一次性预检进程里临时把 worker 的 METHODS 设成给定值，文件里已有的 METHODS 也会被覆盖，什么都不写（第 1 步 METHODS 为空时用；第 4b 步开 apple 之前用 `--assume apple,email,password` 检查 Apple 的四个键；四个键一个都没有时也会通过，所以先用 `show` 确认四个键的计数都是 1）；`rollback-check` 只读，镜像回滚或 quick-restore 之前与 `s-worker-flag.sh rollback-check` 一起跑，必须退出 0。


正式登录可为每个提供方额外登记一个 Web 客户端。保留原生 `*_AUDIENCE` 的单值。Apple 在 `CJ_FORMAL_SIGNIN_APPLE_WEB_AUDIENCE` 登记与原 App 关联的 Services ID，Google 在 `CJ_FORMAL_SIGNIN_GOOGLE_WEB_AUDIENCE` 登记 Web OAuth client ID。这两个键只进 `worker.env`；不用时整行删掉，不留空值（`KEY=` 会让 worker 拒绝启动）。它们分别与网站的 `G2C_WEB_APPLE_CLIENT_ID`、`G2C_WEB_GOOGLE_CLIENT_ID` 对应。Google 的 `aud` 必须是一个已登记的字符串，`azp` 存在时必须与本次令牌的 `aud` 相等。Apple 注销仍由 iOS 获取新的原生授权码并用原生主 audience 撤销；Web 客户端签发的授权码不适用于这条撤销路径。

正式登录有两个全站每日上限（ADR-0017 第 4 节，按最近 24 小时计）：`CJ_FORMAL_SIGNIN_DAILY_ACCOUNTS` 是新开户数，默认 20，范围 1–1000；`CJ_FORMAL_SIGNIN_DAILY_MAILS` 是验证码和关联码的发信数，默认 300，范围 1–10000。这两个键只进 `worker.env`，不用时整行删掉，用代码默认值；值必须是不带符号、空格和前导零的十进制数，否则 worker 拒绝启动。到达上限时，新开户返回 503，与号池用完时相同；发信则不写验证码、不发信，回复与不发信时相同。worker 日志分别记 `ACCOUNT_POOL_DAILY_CAP`、`ACCOUNT_SIGNIN_MAIL_DAILY_CAP`，主机上的 `ops_alerts.py check` 会对这两个词和 `ACCOUNT_POOL_EXHAUSTED` 计数，出现就告警；`s-signin-hk.py` 的日志计数也包含这三个词。

**开放前。** 已冻结的 ACCOUNT-SIGNIN@1 和 @1.1 原范围未包含 Web。先就 Web 客户端取得适用范围的补充批准：沿用同一账号签发、身份绑定、准入和额度规则，每个提供方只额外接受明确登记的 Web audience，并确认回调与数据处理范围。候选代码通过本地验证仅说明兼容性，不代表这项合同扩展已获批。按红线流程合入并发布包含新键的镜像，在 worker 注册表读回新键、通过离线预检及原生兼容测试后，才可在获准窗口配置和开放对应入口。

**验收。** 分别验证受邀旅客 App→Web、Web→App 登录时，同一提供方返回相同 `sub`，两端获得相同 G2C 账号 subject/owner、可读取同一份业务数据，注销路径仍正常。如果两端 `sub` 或账号不同，停止该提供方的 Web 入口，核对注册的客户端及身份关联。一个账号每种提供方只允许绑定一个身份，已验证邮箱和换绑码也不能把同一提供方的另一个 `sub` 并入已有绑定。

**关闭 Web 增量。** 关闭对应网页按钮，用当前 `s-signin-flag.py unset worker` 移除本次配置的 Web audience 键，核对只有获准的键被移除，保留现役镜像并复核原生登录。这样即可关闭 Web 受众。若需回滚镜像或 quick-restore，另走完整回滚执行单，核对所有角色配置和目标镜像，在操作前确认 `s-signin-flag.py rollback-check` 与 `s-worker-flag.sh rollback-check` 均退出 0，并通过其余既有门禁；只移除 Web 键不构成换镜像许可。

`s-signin-pool-roster.py`：第 1b 步把正式登录池号加进启动检查要读的名单（signin-hk-runbook-open.md；用法见文件头注释）。`show` 只读，报三个文件的 sha256、各名单大小，以及 add 要照抄的记忆模板（#2565 总控 12-08：至少 95% 的 demo 号完全一致的那一套，报它的 sha256、共用的号数，其余号只报 demo 下标和不同的字段名，不打印值）；`add N`（1–50）在宿主上生成 N 个 `m4-synthetic-demo-<12 位>` 主体，加进 common.env 的 SUBJECTS、DEMO_SUBJECTS 和全量名单 `CJ_LIO_MEMORY_EXTRACT_GATE_SUBJECTS_JSON`（总控 12-08 P3-8：存在时必须包含全部 demo 号，否则拒绝；不存在就不加）、正式池号名单 `CJ_SIGNIN_POOL_SUBJECTS_JSON`（#2565：第一次 add 新写这一行，以后追加）、api.env 的 Typed 策略和 typed message 名单、worker.env 的记忆运行策略，配置照抄上面的多数模板（不到 95% 就拒绝；和多数不同的号原样保留，绝不改它们），报告里也带模板 sha256，执行单第 1b 步前先用 `show` 核对它；只加不删，不碰 ASSEMBLY_*、灰度名单（ANSWER_LAYOUT、SKIP_INTAKE）和插件名单。`plugins`（#2565，总控 12-08）把池号名单里的号补进每一份已有的插件名单（api.env 的打车、汇率，worker.env 的翻译、附近、酒店、公交、路书、地铁、菜单；没有这一行的插件仍然关着）；候选文件还要过镜像里的 `check_plugin_rosters`，不认识池号的旧镜像会拒绝，所以先上 #2565 的镜像。每次 add 之后、ADMISSION 改 `open` 之前跑一次。`show` 另报 GATE 名单大小和是否全量、池号名单大小，以及每份插件名单的大小和其中的池号数。要求 API、worker 已停，三份候选文件先在一次性容器里过 api、worker 两边的 `Runtime.load`，通过才替换；失败按内容还原。`restore <probe>` 按 add 或 plugins 留下的旧行还原（add 新写的池号名单行整行去掉），结果必须等于那次运行之前的 sha256；文件必须仍是那次运行写的样子，所以先还原后面的 plugins，再还原 add。`readd <probe>` 把某次 add 的主体（已被 restore 撤下、数据库里可能已有池号的）重新加回名单：要求它们现在不在任何名单里，其余与 add 相同，并留下新的 probe，可以再 restore。与 `s-signin-flag.py` 等共用 `common-flag.lock`。

2026-12-03 起状态目录里较新的改动已并回本目录，来源和对照见 `ALIGNMENT-20261203.md`。

读回检查：`cj_ops_console` 是 NOLOGIN；jt-workbench 是 healthy；告警 check 为 0；GC 日志正常。

## schema 升级（一次一级，或一条审过的链）

`deploy/hk/demo_schema.upgrade` 要求镜像的迁移正好是 `1..target`，库里是 `_previous(target)`：一般是 `1..target-1`，所以一个镜像只带一个新迁移、每升一级单独发一次。例外是 `deploy/hk/schema_chain.py` 的 `CHAIN_FROM` 里审过的链：`{59:55, 67:63, 71:67, 76:72}`。67 这条链（总控 12-08 方案 b）让库在 63 的香港用一个镜像、一次停服把 0064–0067 一起升上去，只写一个锚点 `demo-schema67.json`（`from_version: 63`）。64、65、66 不是香港可能的 schema：没有自己的锚点，`demo_schema --target 64/65/66`、`--check-rollback 64/65/66` 都拒绝，最新迁移落在 64–66 的镜像在香港启动时拒启（`entrypoint._runtime_gate` 按 `schema_chain.signed_anchors` 只查 60–63 和 67）。中途失败的恢复和单级一样：同一个镜像跑 `--resume-schema67`。71 这条链（S24）同理：库在 67 的香港一个镜像、一次停服升上 0068–0071，只写 `demo-schema71.json`（`from_version: 67`）；68、69、70 没有锚点、不能作命令目标，最新迁移落在 68–70 的镜像拒启；中途失败用同一镜像跑 `--resume-schema71`。0068–0070 只建新表；0071（#3278）还给 `cj_memory_item` 加 9 列（含一个生成列）、给 `cj_memory_history_origin` 加 `origin_kind`，并为旧行填值。step 程序比对原有行时剔除这些列（`ADDED_COLUMNS`），再按 0071 的旧数据映射逐行核对填进去的值。0071 进源前曾按 70:67 审过一版，那一版从没在香港用过，这次直接改成 71:67。回滚 71→67：先 `--check-rollback 71`，它查 0071–0068 要删的表全空，并按 0071 down 自己的条件查新格式记忆行和 card 来源（`demo_schema.ROLLBACK_RETAINED`）；查过再按 0071→0068 的顺序跑 down，换回旧镜像。

### S27 使用 step77（76 → 77 单步，0077_i18n_7lang）

从已核实的 76 单步应用 `0077_i18n_7lang`（Refs #1702），写独立签名锚点 `demo-schema77`（`77` 不在 `CHAIN_FROM` 中，`schema_chain.py` blob 保持 `b3fe42e9c70f38b9114c9ee620ec7ee6ac4418dc`）。`step-release-program.py` 保留 S26 全部 44 条读回（更新 `PROFILE_COLUMNS`、`PROFILE_CHECKS`，新增 7 语种 `cj_demo_dialogue_origin` 读回与 5 条 S27 专项读回，共 50 条），并校验 `cj_traveler_profile.preferred_language IS NULL`。

- 不带 `--apply` 是只读 preflight，期望输出 `STEP77_PREFLIGHT_PASS`。
- 带 `--apply` 才切换，期望输出 `STEP77_CUTOVER_PASS`，同样不能重跑。
- 发布目录为 `probes/step77-release-2026MMDD`；`SOURCE_CONTAINS` 含 12 项合并。
- 回滚：先 `--check-rollback 77`（同一 READ COMMITTED 快照下核对 `cj_traveler_profile.preferred_language IS NOT NULL` 与 `cj_message_receipt.demo_dialogue_locale` 非 `zh`/`en` 均为 0），先关闭 7 语种开关，再跑锁定版 `0077` down 回到 76 并恢复旧镜像、`backup.image.before`；有任一保留数据时停下并前向修复。
- ABI 策略换代：`make-abi-policy.py` 未在本 PR 修改；上线前先确认香港现役策略摘要，再单独生成并安装 S27 策略副本。

**S27.1 应用发布**按上文普通应用发布顺序执行。仅第 3、4、7 步改用 `s-build53-batch-stage.py --s27-1 PHASE S P R`，PHASE 依次为 `stage-permanent`、`write-gate`、`readback`。P 固定为 `3cfd83eea76c825b3e5323bffae64789d8aa4141`，S 取 S27 之后包含 `#3415` 保存拦截与 `#3535` 7 语种/记忆散文化 4 开关登记的受审 main 第一父链合并点（禁触迁移文件）。两套原证据均须 schema 77、C0 exact，R 末两位 30–99，29 分钟窗口仅供本次应用切换与冒烟。

**S27.2 应用发布**按上文普通应用发布顺序执行。仅第 3、4、7 步改用 `s-build53-batch-stage.py --s27-2 PHASE S P R`，PHASE 依次为 `stage-permanent`、`write-gate`、`readback`。P 固定为 S27.1 源 `4091e65f7f131573dfca5e9edfe4c1dbd2b6d9a2`（镜像 `sha256:47bddb14a411b505114bc9bb7e03bb7b428f7a97ee20ebc38685c8b5c2fb76c1`），S 固定为 `a696e232129c642af0d0f8a8ff35bf3d3978115e`（PR `#3559` 合并点，含 `#3547` HARNESS B-Tree 分片修复、`#3554` 正式登录安全与门禁缓存及脱敏、`#3556` 热开关校验与备份告警加固、`#3559` 7 语种全链路贯通与 `lio_safety` 必带行；禁触 `backend/migrations/`，并在 `origin/main` 第一父链上核验关键后端/部署文件）。两套原证据均须 schema 77、C0 exact，R 末两位 30–99，29 分钟窗口仅供本次应用切换与冒烟。

### S26 历史记录（step76）

从已核实的 72 一次应用 0073 到 0076，仅写一个 demo-schema76 签名锚点。当前脚本和验证项见下文 S26 模板及 ABI 策略。API 开关和来源核验入口禁止 Python 优化模式。

### 历史记录（S24、S25，仅供核对旧版本）

- 第二十五步（S25，总控 12-16，停点 6 批 A）：`step-release-program.py` 和 `step-gate.sh` 原地改成71 → 72 单步（0072_traveler_profile，#3315，只建 `cj_traveler_profile` 一张表）。72 不在 `CHAIN_FROM` 里，新 operator 单独应用 0072、签自己的 demo-schema72；preflight 从新 operator 读 `CHAIN_FROM.get(72)` 和 `chain_versions(72)`，必须是 `[None, [72]]`。和第二十四步版相比：源清单换成 4 项（#3315、#3320、#3327、#3328）；`ADDED_COLUMNS` 为空，0071 回填的计数检查（MEMORY_FROM、memory_fill、MEMORY_AT_TARGET）不再需要；EXPECT 在 71 上核对三个登录角色、`cj_traveler_profile` 还不存在、0035 的 `cj_account_scope_current` 存在、没有默认权限；`MIGRATION_SHA256` 只有 0072 的正反两个文件；READBACK 保留第二十四步的全部 37 条（在 72 上仍成立），另加 8 条读回新表：RLS 开且强制、两条策略、没有自己的触发器、表授权（运行时只有 SELECT、INSERT）、列授权（UPDATE 只有迁移列出的 6 列，不含 scope）、属主、到 `cj_message_scope` 的外键 ON DELETE CASCADE、5 条 CHECK 都已生效。池账号三次计数相等照旧保留。发布目录是 `probes/step72-release-<日期>`。`step-gate.sh` 的检查与第二十四步版逐条相同，只换程序、目录、清单项数和 schema_chain 那几行（blob 仍是 049739c3，`CHAIN_FROM` 里没有 72）。`scripts/hk_demo_local_check.py` 现在原样跑这个程序的 EXPECT、POOL_COUNT 和 QUALIFY，并给 8 条新读回各制造一次漂移。第二十四步版本在 59fef782（S24 现役源）里；回滚到 S24 用那份检出（W 工作树）里的工具，不用新程序。
- `step-release-program.py`：schema 发布程序，在香港运行，按红线送审后使用。下面是第二十四步版本的说明（S25 的改动见上一条）：67 → 71 一条链，迁移 0068_journey（#2723）、0069_lio_turn_trace（#2722）、0070_lio_chat_review_consent（#2802）、0071_memory_model（#3278）。每次发布要在程序里填好 `FROM`、`TARGET`、`ADDED_COLUMNS` 和本次迁移的预期。从 63 版起，`SOURCE`、`OLD`、`OLD_OPERATOR` 改由 gate 的 `source`、`previous_source`、`previous_operator_source` 给出：每个都必须是 40 位小写十六进制，新源不能等于后两个；每个镜像仍按 id 和 revision 标签核对。`OLD` 和 `OLD_OPERATOR` 以香港 `compose.env` 的两个选择器（`CJ_BETA_IMAGE`、`CJ_BETA_OPERATOR_IMAGE`）为准，**不是** `backup.image`：日备钉住的 operator 可能和选择器不同（12-07 读回：选择器是 9c2deba0，backup.image 是 86effffb），按 backup.image 填会在 preflight 失败（停服之前）。preflight 会把这三个值打印出来，执行人要和执行单逐字核对。
  - 第二十四步的源清单：程序常量 `SOURCE_CONTAINS` 是 10 个合并：四个迁移（#2723、#2722、#2802、#3278），安全四项 #3077、#3078、#3080、#3092，#3098（发布中继），以及 #2844（`GET /v1/journey` 的 `adopted_from`）。带来 71 链的这次合并（0071 工具 PR）本身不能列进清单（会引用自己）：`step-gate.sh` 另外核对 SOURCE 的 `deploy/hk/schema_chain.py` 正好是这次的 git blob（049739c3，内含 `CHAIN_FROM={59:55,67:63,71:67}`），preflight 再从新 operator 镜像读 `CHAIN_FROM[71]`。S21 清单的 18 项不再列出：它们都在 S23 4d5cebfe 里，而 4d5cebfe 是清单里 #2844 c3bd6be1 的祖先，这一点由测试按常量核对。#3098 只改发布中继，不进镜像；中继在本机检出运行，执行单要求中继检出包含 e6c18ede。gate 的 `source_contains` 必须恰好是清单这几项，否则拒绝。
  - 新 operator 镜像里 0068–0071 四个迁移和四个 down 文件的 sha256 必须等于程序写死的审过版本（`MIGRATION_SHA256`，与 `backend/migrations/manifest.json` 一致），并且镜像的 `schema_chain.CHAIN_FROM[71]` 必须是 67，QUALIFY 要调用的每个 `demo_schema`、`schema_chain` 名字在新镜像里都存在，都在停服前只读核对。
  - 升级前（67）只读核对：号池行 0、`cj_signin_worker`、`cj_signin_admin`、`cj_signin_email_match` 都已有、十张新表（0068–0070 的 `cj_journey`、`cj_journey_wish`、`cj_trip_ops_proposal`、`cj_trip_ops_basis`、`cj_lio_turn_trace`、`cj_lio_chat_review_consent`，0071 的 `cj_memory_item_span`、`cj_memory_consent_event`、`cj_memory_deletion_record`、`cj_memory_erasure_pre0071`）都还没有、`pg_default_acl` 为空（否则新表会多出 READBACK 不认的授权）；0071 的前提：擦除清单 0 行、每条记忆的 kind 都能映射、history_origin 不缺 job、每条记忆的 subject 都过 0071 的新 CHECK（`MEMORY_FROM` 的 `bad_subjects`，停服前和停 worker 后各查一次）。升级后核对：`applied` 是 1..71；`--check-rollback 71` 同款检查（0071→0068 每个 down 要删的表都空，0071 down 会拒的新格式记忆行和 card 来源为 0）；0071 回填逐行谓词和按计数核对（停 worker 后的 kind|status 推出 provenance、origin_kind 的计数，升级后必须相等）；`cj_ops_console` 和登录门控角色 NOLOGIN；`cj_signin_email_match` NOLOGIN、无成员；锚点 59（from 55）、60–63、67（from 63）、71（from 67）都 COMPLETE、同一 lineage，64–66、68–70 没有锚点。
  - 升级后的 `READBACK`（29 条只读查询，逐行比对）：S21 的 13 条在 71 上仍成立，原样保留（0068–0071 不给登录角色授权、不加 SECURITY DEFINER 函数、不给 `cj_message_scope` 加非内部触发器）；新增 8 条读回六张新表：RLS 开且强制、每条策略（命令、PERMISSIVE/RESTRICTIVE、角色）、触发器（启用状态和所调函数）、除属主外的表授权和列授权（运行时没有 DELETE；追踪表运行时只能插 19 列、读 4 列、清空 3 列）、表属主、触发器函数的 SECURITY INVOKER、固定 search_path、属主和只有属主能 EXECUTE；再 8 条读回 0071：四张新表的同类项、`cj_memory_item` 的 `memory_legacy_insert` 策略和运行时对 4 个新列的 UPDATE、两张旧表的 CHECK 约束全部已生效（含 `cj_memory_subject`）。新增查询按 name 和 sql_identifier 类型的列排序，`privilege_type` 例外，但它只有 DELETE、INSERT、SELECT、UPDATE 这几个大写 ASCII 值，所以香港库用什么排序规则都不影响结果。QUALIFY 只打印一行 `SCHEMA71_QUALIFIED`，程序核对这一行；所有镜像内程序在 `python -O`（断言失效）下直接拒跑。`scripts/hk_demo_local_check.py` 在真 PG 上原样执行 EXPECT 和 QUALIFY（resume 路径和一次直接升级各一遍），并逐一制造漂移（旧的和新增的读回各有覆盖），确认 QUALIFY 在对应查询上失败、撤销后通过。
### 当前 S26 操作入口

原四参数 `s-build53-batch-stage.py PHASE S P R` 仅适用 S25.1（`88ee21d496e924646c2bf73fdfa00e37ed7d6b7f`）到 S26（`827ec5dd000541941faaf00e2b8c4c83f13a6c2e`）的预检与冒烟。三个阶段在调用主机工具前均核对完整前版和目标，主 PR 证据须分别匹配两端。JT 12 月 21 日授权记录见 [#3436](https://github.com/JTCAO515/G2C/issues/3436#issuecomment-7902955122)。切换由 step76 单独执行，不能用普通应用发布的 apply。

**S26.1 应用发布**按上文普通应用发布顺序执行。仅第 3、4、7 步改用 `s-build53-batch-stage.py --s26-1 PHASE S P R`，PHASE 依次为 `stage-permanent`、`write-gate`、`readback`。P 固定为 `827ec5dd000541941faaf00e2b8c4c83f13a6c2e`，S 取 Build 102（06160be58）之后包含本批过敏提议与正式登录池工具的受审 main 第一父链合并点。两套原证据均须 schema 76、C0 exact。R 用获分配的全称，末两位 30–99。29 分钟窗口仅供这次应用切换与冒烟。保留现役 Compose operator 和日备镜像。正式池的原账本追加另按 [#3451](https://github.com/JTCAO515/G2C/issues/3451) 执行，过敏提议启用另核 [#3436](https://github.com/JTCAO515/G2C/issues/3436)。

以下仅适用于原 72→76 迁移程序 `step-release-program.py`。

- 不带 `--apply` 是只读 preflight，期望输出 `STEP76_PREFLIGHT_PASS`。
- 带 `--apply` 才切换，期望输出 `STEP76_CUTOVER_PASS`，同样不能重跑。
- `step-gate.sh` 和 `step-ledger.sh` 是 gate 和账本锚点的模板。`step-ledger.sh` 的参数是 API 现在跑的镜像 id（`sha256:` 加 64 位），经 ssh 在香港跑：`ssh … 'sh -s sha256:…' < step-ledger.sh`。`step-gate.sh` 使用第二十六步版本，`DIR`（step76-release-YYYYMMDD）、三个身份（`SOURCE`、`OLD`、`OLD_OPERATOR`）、四个镜像 ID 和三项 audit（reviews、hk_verify、range_check）都是 `FILL` 占位，没填完直接退出、不连香港。填好后在本机仓库（`G2C_REPO`，默认是脚本所在仓库）依次核对，任何一项不过就退出 2、什么都不写、不连香港：
  1. 程序 `SOURCE_CONTAINS` 的每一项都是 SOURCE 的祖先（`git merge-base --is-ancestor`），逐行打印 `in source:`。
  2. 重新 fetch `origin main`，fetch 失败就拒绝，不当作 main 没动；SOURCE 必须在 `origin/main` 的首父链上，PR 分支上的提交，或者只带同样文件的旁支都过不了。
  3. `OLD` 在本机仓库里，并且是 SOURCE 的祖先。
  4. SOURCE 的 `schema_chain.py` 与 S26 锚定的 blob 一致，发布程序与工具副本一致。
  5. 第四项 audit `source_ci` 不手填：脚本读 `G2C_RELEASE_STATE` 里 `s54-release-verify.py local $SOURCE <PR>` 写下的 `release-20261119-<SOURCE 前 8 位>-evidence.json`，要求其中的 `source`、`primary.source` 等于 SOURCE，`image` 等于 `IMAGE_ID`，再把文件名和 sha256 写进 audit。这个文件只有在源提交的 main push ci.yml 全绿、每个 PR 的精确 head 都有 APPROVE 之后才会写出来。

  全部通过才上传程序、写 gate。香港那边从已上传、已核 sha 的程序里取同一份清单写进 gate。另外，#2466（f0fdb46c）到 #2473（9b18b62c）之间构建的镜像在香港会拒启：SOURCE 必须含 9b18b62c，脚本单独核对；`OLD`、`OLD_OPERATOR` 是失败时的回退目标，脚本也会拒绝落在这个区间里的值（含 f0fdb46c 而不含 9b18b62c）。
- gate 的时间必须写成 `2026-11-27T17:00:00.000000+00:00` 这种格式，写成 `Z` 结尾会报 `ValueError`。
- 回滚：先跑 `--check-rollback <target>`。新表里有一行数据就停下，转 JT。67 这条链：`--check-rollback 67` 按 0067、0066、0065、0064 逐个打印一行 PASS（0067 的 down 不删表，打印 0 张表），全部通过后 down 一次回到 63（`migrate.down` 按 0067→0064 的顺序跑，每个 down 自己的守卫仍然生效：0067 有写操作审计行、0066 有审计行、0065 有密码哈希、0064 有缓存行都会拒绝），再换回旧镜像和 `backup.image.before`。71 这条链（真要回滚先报总控）：`--check-rollback 71` 按 0071、0070、0069、0068 逐个打印一行 PASS（0071 那行另报它 down 会拒的新格式记忆行、card 来源为 0），全部通过后 down 一次回到 67（`migrate.down` 按 0071→0068 的顺序跑；0071 有新格式记忆数据、0070 有同意记录、0069 有未清空的追踪行、0068 有出行数据都会拒绝；追踪行即使已清空，`--check-rollback 71` 也照样拒绝，比 0069 的 down 更严）。0071 的 down 只删它加的列、表、函数、策略和约束，恢复旧约束，记忆原有列不动。
- **日备镜像跟着前移**：每日备份跑 `backup.image` 钉住的 operator 镜像。step 程序的 preflight 会检查新 operator 的迁移数正好等于目标 schema，并且日备没有在运行；切换时和选择器在同一阶段把 `backup.image` 改成新 operator，旧值留在本次目录的 `backup.image.before`。回滚到上一级 schema 时，要把它一起还原。2026-11-28 第三步升到 61 后，日备还钉在只认 55 的镜像上，03:00 的日备失败，停服 45 分钟。
- `deploy/hk/daily-backup.sh`：只要它停过 api 和 worker，不管导出失败、发布核对失败、原备份容器还在运行，还是被 systemd 超时杀掉，都会把原本在运行的服务拉回来，并发 `ALERT …`。

## ABI 策略换代

每次换源都要做：

1. `make-abi-policy.py`：把 `PREVIOUS`、`PREVIOUS_SHA` 指向现役策略，在源检出里运行，生成 `policy-<现役>-<新源>-<日期>.json`，写到状态目录。
2. `install-reviewed-abi-*.py`：模板。填入新旧策略的哈希、现役源和现役镜像，审查后在发布锁下装到香港，然后读回核对哈希。
3. 把 `s54-release-verify.py` 里的策略文件名和哈希改指新策略，随 PR 送审。

S27（12-22 候选）从 S26（`827ec5dd`）的 `d87b4dd6` 换至 `policy-827ec5dd-380bb37c-20261222.json`（`d7b316f4`）。仅 `backend/migrations/manifest.json` 变化（新增 `0077_i18n_7lang`）。发布前用最终源重算四项并核对两组摘要。审查后用 `install-reviewed-abi-20261222-step27.py` 在锁下安装，原策略备份在 `probes/b-smoke-20261118-80/prior-app-release-policy-20261222-step27.json`。安装步骤不切换服务。

S26（12-21 候选）从 S25.1 的 f62fcb47 换至 `policy-88ee21d4-80892308-20261221.json`（d87b4dd6）。仅 `backend/migrations/manifest.json` 变化（0073–0076）。发布前用最终源重算四项并核对两组摘要。审查后用 `install-reviewed-abi-20261221-step26.py` 在锁下安装，原策略备份在 `probes/b-smoke-20261118-80/prior-app-release-policy-20261221-step26.json`。安装步骤不切换服务。

本轮仅从 72 升到 76。先验证备份与恢复、清理单排空、恢复工具钉值、双端环境和热开关文件，绑定已审源、CI、镜像和执行窗口。不得跨版本续跑旧单。通知停服后按 step76 执行，读回 44 项和双进程健康。回退先运行 `--check-rollback 76`，六项中任一不通过时停止回退，保留数据并向前修复。

S25（12-16）：现役策略 7d9e3028（第二十四步装上）换成 `policy-59fef782-4007d79e-20261216.json`（f62fcb47）。四个 ABI 文件里只有 `backend/migrations/manifest.json` 变了（0072）。安装脚本是 `install-reviewed-abi-20261216-step25.py`，香港上原策略备份为 `probes/b-smoke-20261118-80/prior-app-release-policy-20261216-step25.json`。策略只记哈希、不记提交，所以 S25 源只要这四个文件和 4007d79e 相同就能通过；执行单在第 2 步之前核对。

策略里只有四个 ABI 文件的哈希，不记提交号。第二十四步（S23 4d5cebfe → S24）的策略起初按 main 55fa95e5 生成（30b8292d，只含 0068–0070），没有装到香港。0071（#3278）进源后，改为从香港现装的第二十一步策略 6ed2bd42 重新换代：`policy-4d5cebfe-ffa67190-20261215.json`（7d9e3028），accepted[1] 和 S23 差 `backend/migrations/manifest.json`（0068–0071）、`backend/usage/cj_usage/registered_exit.py`（#2646）和 `backend/usage/cj_usage/authorization_budget.py`（#3279）。只要 S24 源这四个文件的哈希等于 accepted[1]，就不用重做；执行单在第 2 步前核对，对不上（例如定源前又有 PR 改了这四个文件，或源里多了 0072）就停下重做这一步。

## 已知怪癖

- 新 worktree 第一次 merge 会报 stash failed，重试即可。`c0.source.json` 冲突时取 theirs，再按 source_c0 重新生成。
- 源提交首轮 CI 必须全绿，verify local 会检查。CI 排队时只能等。
- 57 条以上审查时，中继的 GitHub 读请求会超过 256，后来改成 512；S22 的 -87（64d6a23a..a9451bcd，218 个 first-parent 合并、56 条 related）又超过了 512，上限改为 1024（#3066）。中继在 apply 读 GitHub 之前，先用本地 git 和 gate 算出最少要读的次数，并检查范围内的提交总数：读取下限达到 1024，或提交总数超过 1000（香港 compare 最多读 10 页），就几秒内拒绝，不会读了十几分钟才失败。但 stage-permanent 和 write-gate 已经用掉这个 run 号，重试要换号。读一次约 1.6 秒，600 次要 16 分钟左右，write-gate 窗口一共 29 分钟：写完门禁就马上 apply。
- 范围内任何一个 PR 缺精确 head 的 APPROVE，香港端 `verify_release_range` 就会拒绝。所以要在 apply 之前先在本机核对一遍范围。
- 包含 #1769 或 #1770 的发布，切换前要先把香港 schema 升到 0056 和 0057。
- C 会话令牌有效期 7 天；过期后发布需要重新走签发授权，由 JT 决定。
- Docker Desktop 重启后要手动拉起来。

## 迁移状态

本目录在 #1950 中从本机原样搬入：先做一次逐字节复制的提交，再在单独的提交里改路径和去掉代码哈希互钉，方便对照审查。下一次香港发布前，本机已审版本仍然有效；正式改用仓库版本跑完整条链，是 #1950 的 L1 验收。
- 读回（#2345 审查）：冒烟脚本对 worker 允许 `starting` 或 `healthy`，**不保证**它最后变成 healthy。切换后稳定期内要再读一次 `docker inspect` 的健康状态，确认 api、worker 都是 `healthy`。

## 换香港镜像时：记忆删除恢复工具的钉值（#3304）

`deploy/hk/memory_erasure_recover_tool.py` 只在文件内容与 `PINNED_SOURCES` 完全一致的镜像上运行，否则在碰数据库之前拒绝（`image_sources_not_pinned`）。换新源之前，发布执行单里加一行：

```
python3 -B deploy/release-tools/check-erasure-recover-pins.py --commit <发布源提交>
```

退出 0 才放行；退出 1 会列出对不上的文件，先重钉（逐个审差异，红线审查）再发版。也可以对解出的镜像目录用 `--root <目录>`。
