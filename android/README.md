# Go2China Android · 北京离线样例

仅生成 debug 包，包名 `cn.go2china.android.sandbox`。所有操作使用本机合成账号和固定问答。没有联网权限、正式登录、模型、真实预订或跨端同步。请勿输入个人信息。

## 本地复核

在仓库根目录运行 `python3 -B android/beijing.py`，核对行程引擎与地点目录。更新样例时才用 `--write`。在本目录使用 JDK 17、Android SDK 35 和 Gradle 8.11.1 运行 `./gradlew :app:testDebugUnitTest :app:assembleDebug`。产物位于 `app/build/outputs/apk/debug/app-debug.apk`，支持 API 26 起的设备。

1. 冷启动进入 Lio，右上角切换语言。账号 A 在 Trips 查看北京三日游 v1，回 Lio 点室内示例。此时 Trips 仍为北海公园。取消不改行程。
2. 再点一次示例，核对第 2 天 14:00 从北海公园改为首都博物馆，18:30 烤鸭晚餐不变。确认后查 v2。可继续问晚餐，或提出换回北海公园。
3. 提议卡的模拟菜单可选版本冲突或回执中断。前者在确认时模拟另一端更名，拒绝旧提议并读回最新版本。后者保留旧视图和原操作 ID，重启后仍需用同一 ID 查询。查不到回执时结果保持未知。
4. 在 Trips 或 Toolkit 保存路书与司机卡。断网并结束进程，重开后从 Toolkit 出示中文地址。再改行程并核对已保存版本随确认结果更新。
5. 留一条草稿和待处理提议，在 Me 切换到 B。检查四个入口和重启结果，确认无法看到 A 的信息。切回 A 恢复其行程、对话和提议，未发送草稿已清空。

## 边界

仅模拟 JOURNEY@1 的单个替换操作。提议与已展示的版本、固定差异和引用绑定，样例有效期 30 分钟。合成回执和已核实版本一起原子落盘，界面只展示读回结果。没有实现服务端签发、HTTP 契约或真实账号鉴权。

每个账号单独保存最近 100 条问答或操作结果。司机卡和两套路线随包内置，保存时记录已核实版本、样例摘要和保存时间。账号文件在应用私有的免备份目录，内容损坏、归属错误或样例摘要变化时停止读取。摘要只检测损坏。此存储只适用于本地演示，接入真实账号前需另行实现正式持久化和会话隔离。

## JOURNEY@1 离线协议测试

`src/main` 的 `JourneyProtocol` 仅构造请求并处理响应。在「我的 → 跨端行程演练」中，账号 A 可通过本地模拟传输查看重算差异。页面展示旧提议 14:00 与当前 v2 的 14:30。先查看重算差异，再取消或明确确认。勾选模拟丢回执后，强停并切回 A，从同一入口按原 ID 核对 v3。此演练独立于原 Trips 和路书，已核实后才可重新演练。测试样例由仓库的 `apply_ops`、`journey_wire` 和 `WriteResult.wire` 生成，确认引用的签名部分为无效占位值。在仓库根目录用 `python3 -B android/journey_sample.py | cmp - android/app/src/debug/resources/journey.json` 核对。在 android 目录用 `gradle --offline :app:testDebugUnitTest` 运行已缓存依赖下的测试。

- 单线程串行调用。登录会话改变时调用 `bind`，作用域由可信认证层提供。请求和响应必须使用同一账号与同一 Request 实例。服务端从认证主体取得账号，响应本身不证明归属。
- `refresh` 读取当前行程。只提供单项 `replace_item` 的确认入口。展示 `Review.change` 中服务端重新计算的前后内容和标记。只在用户明确同意后把原 Review 交给 `accept`。新读取、换号或过期会使旧卡失效。
- `receive` 遇到丢回执、未知状态或查不到原动作时，下一次 `refresh` 只查询原 ID。`saved` 之后再读取当前行程。只有 `Verified` 表示对应版本、摘要与替换内容均已核实。`Superseded` 表示当前行程已变化。
- 范围限纯引擎按 `packed` 编码的 structured.4 子集。旧版本、非规范原始字节或无法复现摘要的编码会拒绝读取。未知字段按契约忽略。未覆盖完整地点、来源、NEEDS 或多操作校验。演练在写前保存原 ID 和固定样例摘要，按阶段模拟提交和查回。强停在写前记录与提交之间时查不到回执，保持未知。匹配的 not_saved/busy 仅允许在原确认有效期内由调用方显式 retryBusy，沿用原请求字节和 ID。真实接入前还需可信账号绑定、通用持久化、传输层与服务端联验。

## 默认对话的离线演练

离线 Lio 页面使用 G 线的 LIO-message.4 编码和回执、查询、时间线校验。顶部 ⋮ 可发送中英文样例，或模拟丢回执。输入和快捷提问也走这一默认会话。问答取自本地规则和 `contracts/message/lio-exploration-examples.4.json` 的 zh/en 样例。没有模型或计量调用。

发送前在当前账号的私有文件保存原 ID、字节及摘要。模拟回执丢失时可以强停、切换账号，再切回原账号点击核对。原 ID 与原 SHA-256 只用于读取，未查到时保持未知。收到正确回执后才从默认时间线核对该条回复。保留最近 100 条本机记录，模拟接口只投影最近 20 条消息。旧离线存档仍可读，新格式写入后不供旧包降级读取。仅限合成内容。

## 香港联调与独立验收

常规构建只启用原来的离线 debug。香港构建需在本目录显式选择，release 仍关闭。

| 用途 | Gradle 命令 | 包名后缀 | 网络与身份 |
|---|---|---|---|
| 原北京样例 | `gradle --offline :app:assembleDebug` | `.sandbox` | 无联网权限，A/B 合成账号 |
| 香港模块验收 | `gradle --offline -Pg2cHk=true :app:assembleHkProbe` | `.sandbox.hkprobe` | 无联网权限，显式进入本地测试会话 |
| 香港联调 | `gradle --offline -Pg2cHk=true :app:assembleHk` | `.sandbox.hk` | 独立联网权限，需真实登录，无模拟入口 |

`--offline` 只控制 Gradle 解析依赖。联网包的访问能力由清单和会话实现决定。仅在获授权的设备和环境中使用，不把真实资料填入验收包。联调包打开后停在账号页面，登录失效后移除原会话页面。登录材料留在内存中。重新创建 Activity 需要重新登录。

验收包从「进入模拟会话」进入，复用联调包的四个页面和业务客户端，替换最外层传输，不连接服务。可以读取 Lio 默认对话并发送本地问题、读取 Trips 空状态、在 Toolkit 试算汇率、在 Me 读取固定资料和头像。未提供样例的请求返回失败。该入口不验证真实身份、真实服务或部署状态。

在本目录用 `gradle --offline -Pg2cHk=true :app:testDebugUnitTest :app:testHkUnitTest :app:testHkProbeUnitTest` 运行各构建适用测试。原北京界面相关测试归 testDebug，无网宿主串测归 testHkProbe，公共协议测试跨构建复用。
