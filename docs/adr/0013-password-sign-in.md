# ADR-0013：正式登录加入邮箱 + 密码

- 状态：**accepted**（以统筹审定合并为准；合并前是待批草稿。Claude L1 服务端线起草。改用真密码由 JT 2026-12-08 决定，规则由 61 总控按 JT 授权审定，见「决定来源」）
- 日期：2026-12-08
- Issue：[#2540](https://github.com/JTCAO515/G2C/issues/2540)（总票 [#1883](https://github.com/JTCAO515/G2C/issues/1883)）
- 关联：
  - [ADR-0004](0004-delivery-flow-and-repo-hygiene.md)「JT 决定」第 3 条：原定主登录「邮箱一次性登录（OTP）」，本 ADR 改为邮箱 + 密码，验证码改作注册和找回密码的邮箱证明。
  - [ADR-0011](0011-formal-sign-in.md)：在其上增补，第 1、2、3、5、6、7 条不变；第 4 条加一种方式，第 8、9 条按本 ADR 扩充。
  - [ADR-0007](0007-issue-closure-workflow.md) 第 2 条（迁移预授权边界）、第 3 条（红线审查）。
  - 契约 [ACCOUNT-SIGNIN@1.1](../../contracts/auth/ACCOUNT-SIGNIN-V1.md)；迁移 0065（实现 PR）。

## 背景

JT 2026-12-08 定了两件事：登录页用 UI 线的设计 A（`coord/design-signin-A/SPEC.md`）；正式登录**用真密码**。注册和忘记密码都走「发码 → 输入验证码并设密码」。

**仓库现状**（`origin/main` `7ac8c1f7`）：

- `ACCOUNT-SIGNIN@1` 只有 Apple、Google、邮箱验证码三种方式（迁移 0063，库版本到 0064）。全部开关默认关，香港还没有打开任何一种方式。
- 签发全部在 Demo 签名 worker 里完成。API 进程只校验请求形状，经私有 Unix socket（`/run/g2c-demo/login.sock`）转发。worker 用 `cj_signin_worker` 角色连库，持有两把 HMAC 密钥。
- 签名 socket 是单线程的 `UnixStreamServer`，一次只处理一个请求。验证码「最多 5 次」的计数就依赖这一点（`cj_auth/formal_signin.py` 文件头）。
- 会话失效靠 `cj_message_scope.demo_session_floor`：每个业务请求都核对 `demo_session_floor <= iat`（`local_account_admission_v2._current_account`），续期也核对。只有运维角色能改这一列（`cj_demo_guard_invitation` 拒绝 `cj_m1_runtime`）；`cj_signin_worker` 对任何业务表都没有权限。
- `jt/workbench/security.py` 已用 `hashlib.scrypt`，参数 n=2^17、r=8、p=1，盐 16 字节，`maxmem=2**28`。用项目 Python 3.14 在本机实测一次约 0.19 秒；香港 ECS 预计 0.3–0.6 秒，上线前由 C9 实测。每次哈希要占 128 MiB 内存（128·r·n 字节）。

## 决定

1. **新增方式 `password`，默认关。**
   - `CJ_FORMAL_SIGNIN_METHODS` 可以加 `password`，默认不含。options 接口的固定顺序变为 apple、google、email、password。
   - 开了 `password`，发码接口 `/v2/account-email-challenges` 就会注册（注册和找回密码要用）；只开 `password` 不开 `email` 时，「验证码直接登录」（`method:"email"`）仍然关着。
   - `email` 或 `password` 任一开启，都要有发信实现，规则沿用 ACCOUNT-SIGNIN@1。

2. **登录**：`POST /v2/account-sessions` 提交 `{"method":"password","email","password"}`，成功返回现有四字段 grant（`ACCOUNT-session.1`）。
   - 下面几种情况一律回 401 `ACCOUNT_SIGNIN_DENIED`，响应体相同：邮箱未知、密码错、账号没有设密码、账号已注销退役、处于冷却期。
   - **耗时一致**：每个请求都恰好算一次 scrypt，参数相同。找不到可比对的哈希时（未知邮箱、无密码、冷却中、密码长度不合规），就对 worker 启动时生成的一条假哈希算一次。数据库往返的差别只有毫秒级，远小于哈希本身。
   - 查找路径：邮箱规范化后算 HMAC，找到身份 `(email, HMAC(E))` 和它所在的账号（pool 状态为 bound），再按账号 scope 读密码行。密码表不存邮箱。

3. **注册与找回密码是同一个请求**：`{"method":"password-setup","challenge_id","code","password"}`。
   - 先用现有发码接口拿到 challenge。仍然对所有请求回 202，不暴露账号是否存在。只有账号已持有该邮箱，或该邮箱在准入范围内，才会真的发码。每个邮箱每小时 5 次、每天 10 次的发码限额与验证码登录共用。
   - 验证码证明邮箱归属。之后在**同一个事务**里完成：
     - 找到持有已验证邮箱 E 的账号；没有就按 `CJ_FORMAL_SIGNIN_ADMISSION` 判断准入，通过后从池里取一个账号，并绑定 `(email, HMAC(E))`。
     - 写入或覆盖密码哈希，失败计数和冷却清零。
     - 抬高该账号的 `demo_session_floor`（第 6 条）。
     - 用掉验证码。
   - 然后签发新会话返回。
   - Apple、Google 或验证码账号，只要持有已验证邮箱，也能用这个请求加上密码。
   - 密码不合规时回 400 `ACCOUNT_PASSWORD_REJECTED`，响应体多一个字段 `password_rule`，取值 `length`、`common`、`email` 之一。这一步在核对验证码**之前**，不消耗验证码的尝试次数，用户可以用同一个码换一个密码再试。
   - 验证码错、过期或已用过：401；未准入：403；号池用完、密码通道忙、依赖故障：503。

4. **密码规则（NIST SP 800-63B）。**
   - 先做 NFKC 规范化，再按 Unicode 码点计长度，要求 8–128 个字符。不能含控制字符（Unicode Cc 类）；空格和其他可打印字符都可以。
   - 不做组成规则，不强制定期更换。
   - 拒绝常见密码：仓库内置约一万条的常见密码表，比较时不分大小写。来源要能核对许可，见「待审定」第 1 项。
   - 拒绝与邮箱相同的密码：把密码当邮箱规范化后算 HMAC，与 challenge 里的邮箱摘要比对。worker 本来就只拿得到邮箱摘要，所以不需要存明文邮箱。

5. **哈希。**
   - `hashlib.scrypt`，n=2^17、r=8、p=1，盐 16 字节随机，输出 32 字节，`maxmem=2**28`。参数与 `jt/workbench/security.py` 相同，不加新依赖。
   - 存储用 PHC 格式，带参数前缀：`$scrypt$ln=17,r=8,p=1$<盐，base64 无填充>$<哈希，base64 无填充>`。以后升级参数时，按前缀识别旧哈希，用户下次登录成功后重新计算。
   - 只在 worker 里算哈希。API 进程只检查类型和长度，然后原样转发。
   - 密码不进日志、错误体、异常信息、socket 应答和数据库（数据库只存哈希）。L0 测试要逐条断言这一点。

6. **重设后旧会话全部失效（跨 scope 例外，第二处）。**
   - password-setup 成功时，把该账号的 `demo_session_floor` 抬到数据库当前时间（取整秒）。它会在每个业务请求和续期时生效，旧会话立即失效。
   - 新会话在事务提交后签发，`iat` 不小于新的 floor。
   - 已知边界：与重设同一秒内签出的旧会话还能用。我们接受这一点。
   - 每次 password-setup 都抬 floor，包括第一次加密码。这样「加或改密码会让其他设备退出登录」，行为统一。
   - 这需要 `cj_signin_worker` 能改业务表 `cj_message_scope` 的**一列**。这是 0063 例外之外的新例外，见第 9 条。

7. **限速与冷却。**
   - **每个邮箱（按账号）**：先计数后比对。
     - 一次尝试先在一条语句里把失败计数加 1，再去比对；比对成功才清零。这样并发请求也绕不过计数。
     - 加 1 后计数达到 5，就设冷却截止时间。冷却时长随失败次数增长：第 5 次 15 分钟，第 6 次 30 分钟，第 7 次 1 小时，第 8 次 2 小时，第 9 次起 4 小时封顶。
     - 冷却期内的请求不计数，照样算一次假哈希，照样回 401，不暴露是否被锁。
     - 用户随时可以走 password-setup 找回密码。它会清零计数并解除冷却，所以别人恶意试错最多让用户多走一次找回流程。
   - **每个 IP**：沿用现有的正式登录限速（与 `ACCOUNT-SIGNIN@1` 同一份预算，失败才计数）。全局上限也沿用，它同时限制了 scrypt 被滥用时的最大开销。

8. **签名 socket 单线程的处理：独立的密码通道。**
   - **问题**：scrypt 每次 0.2–0.6 秒，占 128 MiB 内存。如果放进单线程签名 socket，几个密码请求排队就会拖住邀请码登录、续期和 Apple/Google 登录，它们的 socket 超时只有 4–5 秒。
   - **方案**：worker 另开一个私有 socket `/run/g2c-demo/password.sock`，与 `login.sock` 同目录、同属主，权限 0600。目录里已有 `hotel.sock`、`menu.sock` 等先例，compose 不用改。它只接 `password` 和 `password-setup` 两种命令，只在 `password` 开启时创建。
   - **并发上限**：
     - 一个接收线程，加 1 个固定的哈希工作线程，最多 4 个请求排队。
     - 队满就立刻回「不可用」，API 返回 503。
     - 峰值内存只多 128 MiB。香港 worker 容器的上限是 768m，打开开关前要由 C9 读回现网峰值内存，确认有余量；不够就先停下报总控，不在本 ADR 改上限。
     - 4 个排队请求在香港最多等约 2.5 秒，低于 API 端 15 秒的 socket 超时。
   - **验证码计数的前提不变**：
     - password-setup 先在密码通道里算新密码的哈希。这一步不持锁，而且不管验证码对不对都要算，所以耗时一致。
     - 然后取一把进程内的 `SIGNER_LOCK`，在锁里做核对验证码、写库、用掉验证码这一个短事务。
     - 原签名 socket 处理每个请求时也持这把锁。所以涉及验证码的数据库操作仍然一次只有一个，验证码「最多 5 次」的计数依旧成立。
     - password 登录不碰验证码表，靠第 7 条的「先计数后比对」应对并发，不取这把锁。
   - **不选的做法**：
     - 把签名 socket 整个改成多线程：会打破验证码计数的前提，改动面也大。
     - 在原 socket 里排队：哈希仍然会挡住其他请求。

9. **迁移 0065 与跨 scope 例外**（照 0063 的写法，需由统筹按 JT 预授权**单独批准**，不在 ADR-0007 第 2 条预授权内）。
   - 新表 `cj_signin_password`：
     - 字段：`scope`（主键，外键到 `cj_signin_pool`）、`password_hash`（CHECK 校验 PHC 格式）、`updated_at`、`failed_count`、`cooldown_until`。开 RLS 并 FORCE，禁止 TRUNCATE，`REVOKE ALL FROM PUBLIC`。
     - 守卫触发器：
       - 插入时账号必须是 bound，计数为 0、没有冷却，`updated_at` 取数据库时钟。
       - `scope` 不能改。
       - 改哈希时必须同时清零计数和冷却，并刷新 `updated_at`。
       - 不改哈希时，计数只能加 1 或清零；冷却截止只能清空，或设到不超过「现在 + 4 小时」。
   - `cj_signin_worker`：对该表只有 `SELECT`、`INSERT(scope, password_hash)` 和 `UPDATE(password_hash, failed_count, cooldown_until)`，没有 `DELETE`。`cj_m1_runtime`（API 和业务）对该表没有任何权限。
   - `cj_local_cleanup`：在原账号注销操作下有 `SELECT`、`DELETE`，策略写法同 0063 的 identity 表。`SigninIdentityHook` 在同一事务里删掉密码行，并确认已删净。
   - **新例外：`cj_message_scope` 的一列。**
     - 权限：`cj_signin_worker` 获得 `SELECT(scope, demo_invite_digest, demo_session_floor)` 和 `UPDATE(demo_session_floor)`。RLS 策略只放行**邀请码摘要为空、且 pool 状态为 bound** 的正式账号行。
     - 触发器：`cj_demo_guard_invitation` 加一个分支。对这个角色只允许 UPDATE；其他 Demo 列都不能变；写入的值一律忽略，改为 `greatest(旧值, floor(数据库当前 epoch))`，所以 floor 只升不降。
     - 这是签名角色第一次拿到业务表权限。范围只有「让本账号的旧会话失效」这一个效果：读不到业务数据，改不了邀请码、到期时间或吊销状态，也碰不到邀请码账号。
     - 不选 `SECURITY DEFINER` 函数，理由同 ADR-0011 第 2 条。
     - 不另建一张会话下限表：那样要改每个请求的准入查询，API 角色还要读一张登录表，改动面更大。
   - **写入顺序**（与注销互不死锁）：
     - worker 在一个事务里依次写身份表、密码表、`cj_message_scope` 的 floor，最后才锁或改验证码行。
     - 注销钩子先退役 pool 行，再按身份、密码、验证码的顺序对三张表取 SHARE 锁，然后删除。
     - 密码登录的事务也先改身份（`last_signin_at`），再改密码行。

10. **注销与留存。**
    - 账号注销时，密码行与身份行在同一事务里删除。
    - 密码行随账号存在，没有单独的保留期。
    - 登记进 `backend/storage-registry.json`：并入 `signin-identities` 条目，写明数据类别「密码哈希」。

11. **隐私（停点：合规文档线 / JT）。**
    - 隐私政策新增数据类别「密码哈希」：只存加盐的单向哈希，不存明文，也无法还原；随账号注销删除；不向任何第三方提供。
    - 没有新增接收方，发信仍是 ADR-0011 第 9 条的邮件发送商。
    - 本线只起草条目，交总控转 JT，不自己发布。隐私政策更新后才能打开 `password`。
    - App Store 隐私标签不用新增类别（「用户 ID / 邮箱」已覆盖）；最终以合规线核对为准。

## 待审定（停点：统筹按 JT 授权）

1. **常见密码表的来源。**
   - 建议用 SecLists 的 `Passwords/Common-Credentials/10k-most-common.txt`（MIT 许可）。只保留 NFKC 后长度为 8–128 的条目，转小写后排序入库，并在 CREDITS 或文件头注明来源和许可。
   - 下载这个文件需要批准。如果不批，就改用 NCSC 的 PwnedPasswordsTop100k 前一万条（开放政府许可），同样要批准。
2. 第 6 条与第 9 条的**新例外**：签名角色可以改 `cj_message_scope.demo_session_floor` 这一列。
3. 第 8 条的密码通道参数：1 个哈希线程、最多 4 个排队，以及「开关打开前由 C9 读回 worker 峰值内存」这道前置。
4. 第 6 条「每次 password-setup 都让其他设备退出」。

## 决定来源

- JT 2026-12-08（转记于 `coord/design-signin-A/PASSWORD-REQUIREMENTS.md`）：登录页用设计 A；用真密码登录；注册和忘记密码都走「发码 → 验证码 + 设密码」。
- 本 ADR 的第 1–11 条依据同一文件第一节的建议规则；与建议不同的地方（第 3 条先校验密码规则、第 7 条的冷却阶梯、第 8 条的独立通道、第 9 条的 floor 例外）列在「待审定」里，由 61 总控按 JT 授权审定。

## 不做

- 不做「记住我」或更长的会话。会话仍是 7 天滚动，上限是 Demo 截止日。
- 不做 App 内改密码（已登录时改密码）。要改就走 password-setup。
- 不做密码强度评分、组成规则或定期更换。
- 不做第三方泄露库在线查询（例如 HIBP API）：会把密码哈希前缀发到境外，而且是新的接收方。
- 不改 Apple、Google、邮箱验证码三种方式，也不改邀请码。

## 后果与验证

- 新增迁移 0065、契约 ACCOUNT-SIGNIN@1.1，以及 worker 密码通道。均为红线，按 ADR-0007 第 3 条独立审查。第 9 条例外须在实现 PR 合并前由统筹单独批准。
- 开关关闭时（默认），新路由行为和新 socket 都不存在，和现状一致。0065 只建表、加授权，不动现有数据。
- **L0**：
  - 错密码、未知邮箱、无密码账号三种情况：响应相同，耗时在容差内一致，并断言每条路径都恰好算一次哈希。
  - 冷却：第 5 次失败后锁定，冷却期内回 401；冷却随失败次数增长；password-setup 解除冷却。
  - 重设后旧会话续期被拒，业务请求也被拒。
  - 注册准入的 closed、allowlist、open 三种情况。
  - 同一邮箱并发注册只开一个账号。
  - API 角色读不到密码表；签名角色改不了 floor 以外的列，也碰不到邀请码账号行。
  - 日志与错误体不含密码。
  - 常见密码表生效；与邮箱相同的密码被拒。
  - 注销时删掉密码行。
  - 密码通道队满回 503，且不拖慢签名 socket。
  - PostgreSQL 套件在本地跑通。
- **L1**：L2 线 App 接上后，在模拟器里走通注册、登录、忘记密码、退出。
- **香港**：0065 跟在 0064（第 21 步）之后的那次发布里上线，由 C9 执行。打开 `password` 前要满足四项：隐私政策已更新、发信已就绪、C9 读回内存余量、JT 确认。

## 回滚

本 PR 只改文档，revert 即可。实现 PR 在开关关闭时行为与现状一致；0065 有 down 迁移（删表、收回授权、触发器恢复为 0063 版本）。
