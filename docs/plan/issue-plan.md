# Issue 总体规划

## 当前队列

- [Build 101 · 里程碑 #18](https://github.com/JTCAO515/G2C/milestone/18) 管产品候选与构建 100 余项。原范围见 [#2639](https://github.com/JTCAO515/G2C/issues/2639)，构建 100 真机验收见 [#2640](https://github.com/JTCAO515/G2C/issues/2640)。入池不代表发布承诺。
- [工程与运维 · 里程碑 #15](https://github.com/JTCAO515/G2C/milestone/15) 管跨版本工程事项，包括 [#3182 工作流试点](https://github.com/JTCAO515/G2C/issues/3182)。跨池依赖回链原票，保留原验收、时间窗口和授权，不搬票凑进度。
- 进度看实时 Issue、PR 和 CI。先修主线，再解锁多票依赖，其余按用户影响和等待时间安排。里程碑收尾须核对原验收、关联依赖及最终主线，不能只看未关票数。

## 责任线与工作包

七条长期责任线维护领域知识、接口和队列。总控按可执行任务、文件归属、独审吞吐与机器容量动态调度，开发并发无固定人数上限。空闲责任线无需常驻会话。执行线与协助线由总控统一派工、向总控汇报，线内不再开会话，只可用一次性子代理做独立审查和只读核对；需要 JT 人工执行、授权、批准、决策的事项统一发给协助线，执行线可直接发并抄报总控（JT 2026-12-15 两层结构）。

| 主责线 | 交付结果 | 常见协作边界 |
|---|---|---|
| 记忆与同意 | 正确读写，撤回后停止使用 | 归属、历史遮盖与删除 |
| 评测与运行 | 效果可复验，放行有证据 | Lab、评测集、CI 与发布记录 |
| 安全与隐私 | 高风险提示准确，私人原因不外泄 | 安全规则、出示卡与准入 |
| 对话与模型 | 回答本轮问题，状态符合真实回执 | Harness、宿主与路由 |
| 事实与工具 | 地点、时间、来源可核，计量不重复 | 工具注册、地图与内容许可 |
| 行程与写入 | 确认后写入，跨页一致、可撤销 | 出行、提议、存档与时区 |
| 旅客界面 | 入口清楚，可返回，弱网可继续 | iOS 容器、地图、卡片与无障碍 |

按同一旅客或工程结果组织相关票。例如把一天的景点改到另一天，由行程与写入线负责确认、写入和读回，对话与界面沿用同一场景分别验证。共用场景不转移接口写权。每票保留独立验收与回滚边界，拆合 PR 见 [ADR-0007 §2](../adr/0007-issue-closure-workflow.md)。

## 现行流程

1. **待准备**。核对每票未完验收、负责人、前置、权限和锁。阻塞写清解除条件，待外部结果不占执行席位。
2. **可开工**。在原票或 Goal 写明本包范围与回滚方式。同包可多人协作，每人只持明确分配的写锁。相关改动写完再一次提交，减少 PR 和 CI 次数，质量要求不变。独审单独安排。
3. **实现与验证**。所有开放 PR 之间文件互斥，改名核对新旧路径。[现有脚本](../../.github/scripts/pr_overlap.py)还将 `contracts/`、`docs/plan/`、`backend/migrations/`、`scripts/test.py` 分别视为互斥区。另按约定把契约与生成代码、交接 JSON 与 HANDOFF 各作一组加锁。迁移号与 ADR 号由总控分配。共享宿主、`backend/runtime_adapter/c0.source.json`、`scripts/pg_suites.py` 等按文件协调，跨线写入先核对归属并在相关票声明。只读分析和隔离实验可并行。
4. **待集成**。PR 进 CI 即交回，保留在途锁。按 [ADR-0007 §3](../adr/0007-issue-closure-workflow.md) 完成精确 head 独审、全部适用检查和主线组合验证。总控调度，获授权的原开发者在串行锁内执行仓库合并脚本。
5. **待验收**。读回实际提交与主线验证结果，回填对应框并同步父票。普通合并冻结、故障修复及原线续作见 ADR-0007 §7。真机和真实服务仍须各自证据。

锁记录包、负责人、路径或共享区、base、PR、最近活动和释放条件。超时仅提示核查。交接或释放前与原负责人核对未提交、未推送、已归档和远端在途工作，禁止按超时清理。

## 历史规划

以下仅保留原阶段的范围和证据。旧队列、角色、并发、审批和合并安排均已由上文与 [ADR-0007](../adr/0007-issue-closure-workflow.md) 取代。

<details>
<summary>构建 100、构建 200 原规划及更早记录</summary>

## 构建 100 与构建 200（2026-12-09）

依据：总票 [#2639](https://github.com/JTCAO515/G2C/issues/2639)；方案文档 [docs/plan/build100/](build100/README.md)（重做规划、记忆专项方案第三版、两份模拟对照）。2026-12-09 里程碑重排：62（#10）、Harness 体验优化（#8）、61（#14）三个里程碑关闭，剩下的票按下表迁入新里程碑；重排前快照与逐票迁移记录留在构建 100 总控的工作区，回滚按记录逐票改回。

### 里程碑

| 里程碑 | 目标 | 总票 / 说明 |
|---|---|---|
| #16 构建 100 · Harness 重做与下一版 | 三个目标：① Lio Harness 重做——测评换尺子、主链路事实与工具、记忆安全与呈现；② 按 61 的 R1 前端重做风格（[#2136](https://github.com/JTCAO515/G2C/issues/2136)「印·眼·字」）继续优化前端；③ 正常修复。以下一版 TestFlight 收尾 | [#2639](https://github.com/JTCAO515/G2C/issues/2639)；出包 [#2640](https://github.com/JTCAO515/G2C/issues/2640) |
| #17 构建 200 · 线下陪同与任务发布 | 承接 62：真人陪同服务、订单与收款、运营台、官网接单入口 | 总票沿用 [#1715](https://github.com/JTCAO515/G2C/issues/1715)；子票见下文 |
| #15 工程与运维（不绑版本） | CI、香港发布、告警与备份、主机配置、事实内容到期复核；不决定任何版本能否出包 | 按票推进 |

### 构建 100 的阶段与票

顺序原则（重做规划第九节）：每一步都要能被上一步建好的尺子验收——先换尺子，再搭骨架，然后才是事实、记忆和界面。前提满足就开，不按日期排。

| 阶段 | 做什么 | 票 |
|---|---|---|
| 〇 方案入库 | 三份方案进 `docs/plan/build100/`，本文件和交接文件改成构建 100 口径 | P-1 [#2641](https://github.com/JTCAO515/G2C/issues/2641) |
| 一 换尺子 | 每轮完整输入输出可回看；多轮回归集入库；Lab 评整条产品链路；错误分析；调用点 × 模型表；旧链路基线 | E-1 [#2646](https://github.com/JTCAO515/G2C/issues/2646)、E-2 [#2647](https://github.com/JTCAO515/G2C/issues/2647)、E-3 [#2648](https://github.com/JTCAO515/G2C/issues/2648)、E-4 [#2649](https://github.com/JTCAO515/G2C/issues/2649)、E-5 [#2650](https://github.com/JTCAO515/G2C/issues/2650)、E-6 [#2651](https://github.com/JTCAO515/G2C/issues/2651) |
| 二 主链路骨架 | 意图表取代分支链；原则式系统提示词与七段式上下文；真实交替历史与当前问题声明；长会话历史压缩；失败处理；输出校验与写操作四种结果状态；新链路接线 | M-1 [#2652](https://github.com/JTCAO515/G2C/issues/2652)（M-1b [#2688](https://github.com/JTCAO515/G2C/issues/2688)）、M-2 [#2653](https://github.com/JTCAO515/G2C/issues/2653)（M-2b [#2689](https://github.com/JTCAO515/G2C/issues/2689)）、M-3 [#2654](https://github.com/JTCAO515/G2C/issues/2654)、P-5 [#2645](https://github.com/JTCAO515/G2C/issues/2645)、M-4 [#2655](https://github.com/JTCAO515/G2C/issues/2655)、M-5 [#2656](https://github.com/JTCAO515/G2C/issues/2656)（M-5b [#2690](https://github.com/JTCAO515/G2C/issues/2690)）、M-7 接线 [#2687](https://github.com/JTCAO515/G2C/issues/2687) |
| 三 事实、工具与安全 | 事实库统一字段与复核；工具重组；高风险话题规则优先 | F [#2658](https://github.com/JTCAO515/G2C/issues/2658)（阶段票，先拆子票）、S [#2661](https://github.com/JTCAO515/G2C/issues/2661)（阶段票） |
| 四 记忆 | 按记忆专项方案第三版：记忆止血、停用后的历史按条目遮盖、记忆页硬故障 | R [#2659](https://github.com/JTCAO515/G2C/issues/2659)（阶段票）：R-0 [#2660](https://github.com/JTCAO515/G2C/issues/2660)、P-3 [#2643](https://github.com/JTCAO515/G2C/issues/2643)、[#2614](https://github.com/JTCAO515/G2C/issues/2614)、[#2622](https://github.com/JTCAO515/G2C/issues/2622)；P-2 [#2642](https://github.com/JTCAO515/G2C/issues/2642) |
| 五 呈现与行程 | 聊天与行程打通（同一个行程对象，聊天里改行程真改）；卡片目录、输出契约、来源卡、行程的差异式修改 | P-4 [#2644](https://github.com/JTCAO515/G2C/issues/2644)（P4-a [#2700](https://github.com/JTCAO515/G2C/issues/2700)、P4-b [#2701](https://github.com/JTCAO515/G2C/issues/2701)，并 [#1723](https://github.com/JTCAO515/G2C/issues/1723)、[#2426](https://github.com/JTCAO515/G2C/issues/2426)、[#2428](https://github.com/JTCAO515/G2C/issues/2428)、[#2211](https://github.com/JTCAO515/G2C/issues/2211)）；U [#2662](https://github.com/JTCAO515/G2C/issues/2662)（阶段票） |
| 六 主动与在途 | 规则触发的提醒、出示卡联动、离线 | A [#2663](https://github.com/JTCAO515/G2C/issues/2663)（阶段票） |
| 七 切换与清退 | 新旧链路并行、同题对比后切换，旧开关与旧版本清退 | M-6 [#2657](https://github.com/JTCAO515/G2C/issues/2657) |
| 收尾 | 出包、真机核对与 TestFlight 上传 | B [#2640](https://github.com/JTCAO515/G2C/issues/2640) |

并行的另两个目标：

| 目标 | 票 |
|---|---|
| 前端优化（按 R1 风格） | UI-1 首页、行程、地图：UI1-1 [#2691](https://github.com/JTCAO515/G2C/issues/2691) 至 UI1-7 [#2697](https://github.com/JTCAO515/G2C/issues/2697)；UI-2 其余页面（工具、入境、设置、账号与登录、引导）：UI2-1 [#2675](https://github.com/JTCAO515/G2C/issues/2675) 至 UI2-12 [#2686](https://github.com/JTCAO515/G2C/issues/2686)。记忆页和 Lio 对话页不在 UI 线，分属 P-2 和 U 阶段 |
| 正常修复 | 后端：[#2596](https://github.com/JTCAO515/G2C/issues/2596)、[#2585](https://github.com/JTCAO515/G2C/issues/2585)、[#2581](https://github.com/JTCAO515/G2C/issues/2581)、[#2529](https://github.com/JTCAO515/G2C/issues/2529)、[#2465](https://github.com/JTCAO515/G2C/issues/2465)、[#2453](https://github.com/JTCAO515/G2C/issues/2453)、[#2437](https://github.com/JTCAO515/G2C/issues/2437)；App：[#2443](https://github.com/JTCAO515/G2C/issues/2443)、[#2444](https://github.com/JTCAO515/G2C/issues/2444)、[#2353](https://github.com/JTCAO515/G2C/issues/2353)、[#1999](https://github.com/JTCAO515/G2C/issues/1999) |

法务与外部确认（等 JT）：L [#2664](https://github.com/JTCAO515/G2C/issues/2664)。

### 构建 200 的票

总票 [#1715](https://github.com/JTCAO515/G2C/issues/1715)。承接 58/59 留下的服务线和收款线：W9-5 [#1772](https://github.com/JTCAO515/G2C/issues/1772)、W9-6 [#1773](https://github.com/JTCAO515/G2C/issues/1773)、W9-7 [#1774](https://github.com/JTCAO515/G2C/issues/1774)、W10-1 [#1775](https://github.com/JTCAO515/G2C/issues/1775)、W10-2 [#1776](https://github.com/JTCAO515/G2C/issues/1776)、W10-3 [#1777](https://github.com/JTCAO515/G2C/issues/1777)；59A-1～59A-5 [#1778](https://github.com/JTCAO515/G2C/issues/1778)～[#1782](https://github.com/JTCAO515/G2C/issues/1782)；59C-5 [#1793](https://github.com/JTCAO515/G2C/issues/1793)；服务请求与运营台 [#1881](https://github.com/JTCAO515/G2C/issues/1881)、[#1915](https://github.com/JTCAO515/G2C/issues/1915)、[#1917](https://github.com/JTCAO515/G2C/issues/1917)、[#1920](https://github.com/JTCAO515/G2C/issues/1920)；工作台与公网部署 [#1702](https://github.com/JTCAO515/G2C/issues/1702)、[#1712](https://github.com/JTCAO515/G2C/issues/1712)、[#1713](https://github.com/JTCAO515/G2C/issues/1713)、[#1886](https://github.com/JTCAO515/G2C/issues/1886)、[#1887](https://github.com/JTCAO515/G2C/issues/1887)、[#2582](https://github.com/JTCAO515/G2C/issues/2582)。构建 100 期间不开发，阶段与拆分到时再定。

## 规划原则

1. **保留原票，不重写。** 35 张原票（CJ-001～CJ-035）作为父票保留原文，作为总验收。每张父票顶部有“ADR-0007 规划”块，写明里程碑、队列位置、子票和 L2/L3 转记。
2. **按里程碑纵向推进。** 一个里程碑走完一条可演示的链路，而不是按领域横向铺开。
3. **滚动细化。** 只有当前里程碑拆成了子票。下一个里程碑在当前里程碑接近完成时再拆，避免子票提前过期。
4. **证据分级。** 功能票在 L0/L1 关闭；L2（真实服务）框转记 [#32](https://github.com/JTCAO515/G2C/issues/32)，L3（真机与内测）框转记 [#29](https://github.com/JTCAO515/G2C/issues/29)。父票验收框末尾的 `→ #N` 或 `→ L2 #32` 标明了每个框由谁承接。
5. **“I 前置”只约束 L2/L3。** 上游票是否完成，只影响集中验证；功能票达到 L1 即可关闭。

## 里程碑

| 里程碑 | 目标 | 父票 |
|---|---|---|
| M0 范围与关键技术验证 | 2026-11-04 关闭；剩余真实调用与真机部分随 #2、#4、#6 移入 M4 | — |
| **M1 主链路闭环（模拟器 L1）** | 账号 → 聊天 → 流式回答 → 草稿 → 确认 → 正式行程，在 iOS 17.5 模拟器上以本地真实组合跑通 | #20、#5、#7、#8、#10、#11、#19；流程票 [#151](https://github.com/JTCAO515/G2C/issues/151) |
| M2 记忆与行程能力 | 长记忆、需求、地点/天气、可行性、行程页与编辑 | #9、#12、#17、#14、#13、#16、#18、#21、#22、#25 |
| M3 数据生命周期与反馈 | 记忆沉淀与删除、离线行程、问题反馈、注销与清理（2026-11-04 关闭，26 张票） | #23、#26、#24、#15、#27 |
| M4 真实环境与受邀内测 | 集中承接 L2/L3：真实服务、真机、环境重建、效果与成本、内测；高德地图接入 | #495（JT 决策）、#2、#4、#6、#225、#28、#29、#30、#32、#33、#398 |
| M5 公开首发准备 | 商店资料、隐私、发布候选确认 | #34、#35；#31（仅在决定收费时启用） |

## M1 队列

剩余子票按下面“并行线”分三条线同时推进（2026-10-28 JT 批准）；每条线内按顺序执行。当前插入段的唯一顺序为 **#161 → #176 → #182 → #185 → #163**，之后继续原队列至 #170（JT 2026-10-28 授权）。#176 的方案以[收紧后的验收评论](https://github.com/JTCAO515/G2C/issues/176#issuecomment-6460752372)为准；票面早期“不进入 M1”是历史记录。

| 序 | 父票 | 子票（按顺序） | 转 L2 #32 的框 |
|---|---|---|---|
| 0 | [#151](https://github.com/JTCAO515/G2C/issues/151) S0 关票流程 | Part 2/2：iOS 测试全部进 CI、pr-lint（在 #154 之后、#155 之前做） | — |
| 1 | [#20](https://github.com/JTCAO515/G2C/issues/20) CJ-015 确认草稿保存正式行程 | [#154](https://github.com/JTCAO515/G2C/issues/154) DEBUG 会话与模拟器确认端到端（已关闭，PR #172）→ [#155](https://github.com/JTCAO515/G2C/issues/155) 服务端幂等/冲突/并发/原子性负例 | 无 |
| 2 | [#5](https://github.com/JTCAO515/G2C/issues/5) CJ-005 工程基线 | [#156](https://github.com/JTCAO515/G2C/issues/156) 工程基线核验 | 框 2 |
| 3 | [#7](https://github.com/JTCAO515/G2C/issues/7) CJ-006 四 Tab 外壳 | [#157](https://github.com/JTCAO515/G2C/issues/157) 结构与语言 → [#158](https://github.com/JTCAO515/G2C/issues/158) 无障碍与状态样例 → [#194](https://github.com/JTCAO515/G2C/issues/194) 插件 Tab 滴滴占位（文案需 JT）→ [#159](https://github.com/JTCAO515/G2C/issues/159) 帮助/隐私/支持（文案需 JT） | 无 |
| 4 | [#8](https://github.com/JTCAO515/G2C/issues/8) CJ-007 账号与隔离 | [#160](https://github.com/JTCAO515/G2C/issues/160) API/DB 隔离与资格门禁 → [#161](https://github.com/JTCAO515/G2C/issues/161) App 开发身份登录与切换 | 框 6、8（真实 OTP 与 SDK 行为） |
| 4.1 | M1 插入修复（关联 CJ-035 / #18，不提前启动 M2 整票） | [#176](https://github.com/JTCAO515/G2C/issues/176) 求解器冷启动测量、进程预载与预算回归（#161 之后） | 无 |
| 4.2 | [#8](https://github.com/JTCAO515/G2C/issues/8) CJ-007 账号与隔离（续） | [#182](https://github.com/JTCAO515/G2C/issues/182) 事务级 scope、物理连接复用拒绝与 pooler 激活门禁（#176 之后） | 云端 pooler 实测留 C2，需 JT 资源授权 |
| 4.3 | M1 基线规则补充（关联已关闭 #5，不重开整票） | [#185](https://github.com/JTCAO515/G2C/issues/185) 信任边界规则及三个限定例子的内部防御清理（#182 之后） | 无 |
| 5 | [#10](https://github.com/JTCAO515/G2C/issues/10) CJ-009 聊天与消息 | [#162](https://github.com/JTCAO515/G2C/issues/162) 发送许可方案（**Claude**）→ [#163](https://github.com/JTCAO515/G2C/issues/163) 服务端实现 → [#198](https://github.com/JTCAO515/G2C/issues/198) 本地入口接历史配置 → [#164](https://github.com/JTCAO515/G2C/issues/164) App 发送与历史 | 无 |
| 6 | [#11](https://github.com/JTCAO515/G2C/issues/11) CJ-010 流式与停止 | [#165](https://github.com/JTCAO515/G2C/issues/165) 停止生成接口 → [#166](https://github.com/JTCAO515/G2C/issues/166) 顺序/互斥/恢复 → [#167](https://github.com/JTCAO515/G2C/issues/167) App 流式与停止按钮 | 无（框 1 真实模型部分在子票内注明 → L2） |
| 7 | [#19](https://github.com/JTCAO515/G2C/issues/19) CJ-014 草稿 | [#168](https://github.com/JTCAO515/G2C/issues/168) 约束校验 → [#169](https://github.com/JTCAO515/G2C/issues/169) 来源标注 → [#170](https://github.com/JTCAO515/G2C/issues/170) 失败路径与过期 fence | 框 1（真实工具与模型） |

### 依赖与并行

- **#162 由 Claude 负责**，可以和 Codex 的队列并行进行。Codex 不认领它；轮到 #163 时如果 #162 还没关闭，跳到 #165 继续。
- 完整依赖以各子票正文的“前置子票”行为准；下面列出会导致跳过的几条。
- #176 排在 #161 完成后；#182 依赖 #160，并在 #176 完成后执行。
- #185 在 #182 完成后执行，先写规则，再处理三个限定例子；保留全部边界/安全检查，不作全仓库清理。
- #163 依赖 #162、#182 和 #185；#164 依赖 #163。恢复 #163 时基于最新 main 重放其本地候选并遵循新规则，新迁移按最新 manifest 顺延到已应用 0011 之后，不覆盖 1–11。
- 父票 #8 包含 #160、#161、#182；#161 完成后仍须等待 #182。其余未完成子票等待 #176 时，#8 按既有规则挂起，不占在制名额。
- #159 依赖 #157；#169 依赖 #168。#194（滴滴打车占位，JT 2026-10-28 授权）与 #159 都要等 JT 确认最终中英文案后再做。
- #161 依赖 #157（账号入口在记忆页）和 #160。
- #164 依赖 #198（本地正式入口接历史/游标配置，JT 2026-10-29 授权）。
- #167 依赖 #164（App 能发消息）和 #165（停止接口）。
- #170 依赖 #168 和 #165。
- #170 的 App 草稿结果呈现由 A 线 [#212](https://github.com/JTCAO515/G2C/issues/212) 承接（父票 #19），依赖 #164 和 B 线版本化草稿结果切片；后端与原生证据分别回写。
- **跨票转移：** #11 框 7 和 #19 框 6 中“记忆版本”的部分，转入 M2 的 [#17](https://github.com/JTCAO515/G2C/issues/17) CJ-019 的明确 fence 验收框；[#227](https://github.com/JTCAO515/G2C/issues/227) 复用其版本/撤回语义做消费验收，不另写约束引擎，也不以调用方 Context、版本或 hash 相等充当发布许可。
- **跨票转移：** 按 [JT 对 #168 的决定](https://github.com/JTCAO515/G2C/issues/168#issuecomment-6485249974)，#19 框 2 的“结构化日程时间 × NEEDS/FEAS 冲突校验”转入 M2 [#204](https://github.com/JTCAO515/G2C/issues/204)，挂在 #21 每日时间线之前或之内；依赖 TRIP 结构化行程契约新版本，复用 FEAS `ITEM_TIME_*` 与现有重叠检查，不另写约束引擎。M1 #168 整份拒绝对象条目或结构化时间字段；文本时间仅为 `pending`、`evidence=[]` 的描述，服务端不做时间校验或已校验声明。用户可见的草稿校验失败状态由 B 线 #170 承接。

本次插入段冻结求解预算数值、TIMEOUT/UNKNOWN 与既有断言，以及 RLS 隔离语义、运行角色权限上限、已应用迁移 1–11、契约和 CI 门禁。#176 先记录冷/热分阶段耗时，采用启动预载且失败即退出，最后在新 checkout 连续三次完整 PG 11/11；#182 必须覆盖 12 张 M1 表的同物理连接复用 SELECT/UPDATE/INSERT 负例并保留 #181 e2e。若修复需改变这些边界、碰云资源或真实账号，停止并在票中说明，等待 JT 决定。#159 文案、L2 授权、分支保护和生产 key 仍由 JT 决定。

### 并行线（2026-10-28 起；M2 修订：JT 批准，2026-10-30）

每条线一个 Codex 会话，可同时推进多张票、同时开多个 PR（JT 2026-11-15 修订，条件见 ADR-0007 第 2 条：开放 PR 之间文件不重叠，依赖用堆叠 PR 按序合并）。线内依赖未满足时按子票级停点跳过或等待。M1 已交付记录保留在 Issue 与本线 handoff；#194、#159 仍等 JT 确认文案。

| 线 | 队列 | 本线拥有的文件 | 跨线依赖 |
|---|---|---|---|
| A App | #398/#498/#4 CLOSED → #29 按 JT 修订验收；#605 和 PR658 已关闭 | ios/**、本线获准文档 | 等 B 公域候选后验及两小时功能窗口，见 M4 现行队列 |
| B 后端消息与运行 | 本轮[#354](https://github.com/JTCAO515/G2C/issues/354)/[#360](https://github.com/JTCAO515/G2C/issues/360)/[#378](https://github.com/JTCAO515/G2C/issues/378)均CLOSED（PR359/379/380/382）；goal结束仅B交接，C实际B接口缺口优先响应360/343；315按JT保持OPEN不投入 | `backend/run/**`、`backend/message/**`、`backend/needs/**`、`backend/usage/**`、`backend/cj_api/**`、`backend/place/**`、`backend/fact/**`、`scripts/dev_auth.py`；下列 B 线协调文件 | source1 needs-structured.1与source2 needs-current-trip.1独立正式入口；publisher@2/M29同cursor结果与新读版本供C336/A337。C381/M30生产交付由C负责，A App/真实资源按各owner验，不由B probe/后端验收代称全M2完成；业务锁已释放 |
| C M2后端记忆、草稿与可行性 | M2本线已派后端均交：366/374/336及25后端完成；保持原M2 goal，继续处理真实C-owner联调缺口，当前唯一剩余21地图按JT暂缓UNRUN | backend/trip/**、backend/draft/**、backend/feasibility/**、backend/agent/cj_agent/draft.py、backend/memory/**、backend/memory_management/**、backend/memory_jobs/**、backend/memory_withdrawal/**、backend/manual_edit/**；只做后端 | B354/360/378及A337/373/286/22/25均已交闭；C381同RUN cursor结果/受保护读取与M30已合并。实时M2仅21地图综合余项，JT决定授权调整、A实施；无独立C项时保留实际停点，不重复测试/handoff或求同一地图授权，不将M2标complete。 |

- 未列出的目录由 JT 指定归属；本线只改拥有且获准的文件。A 同时只推进一张父票（#244 属 #9，#228 属 #12）；当前票剩余框全部被前置卡住时，先记停点再换另一张。
- **共享文件按文件加锁**：每个共享文件同一时间只能有一个开着的 PR 修改，不同共享文件可以同时被不同 PR 修改。`contracts/**` 与生成代码算一组；`docs/handoff.json` 与生成的 `HANDOFF.md` 算一组，组内共用锁。
- 当时的共享文件清单：`contracts/**` 与生成代码、`backend/migrations/**`、`scripts/test.py`、`scripts/pg_suites.py`、`docs/plan/**`、`docs/handoff.json` 与生成的 `HANDOFF.md`、`backend/agent/tests/e2e_local.py`。除上述两组外按具体文件加锁，目录模式不构成整目录锁。
- **B 线协调文件**：`backend/agent/cj_agent/worker.py`、`backend/agent/cj_agent/provider.py`、`backend/cj_api/local_app.py`、`scripts/run_worker.py`。其他线确需修改时，先确认没有开着的 PR 修改同一文件，并在本线票和 B 线当前票上声明改动范围；占用规则同共享文件，按文件加锁。声明不替代本轮具体写入授权。
- 开 PR 前运行 `gh pr list`，对每个开着的 PR 运行 `gh pr diff --name-only`，逐文件核对占用；被占用就等待或先做不触碰该文件的部分。M2 拆子票同步 `docs/plan/**` 时同样适用。

### 停点与跳过

停点分两级（ADR-0007 第 7 条）：

- **子票级**，跳过这张子票，继续队列：
  - 需要 JT 的文案或产品决策（例如 #159）；
  - owner 为 Claude 且未关闭（#162）；
  - 前置子票未关闭（例如 #162 未关时的 #163、#164，#164 未关时的 #167）；
  - 同一张子票连续 3 轮审查未通过；
  - 需要改别的线拥有的文件，或共享文件正被别的线的 PR 占用（等待或先做别的部分）。
- **仓库级**，停止整个会话：ADR-0007 第 3 条停点清单各项；main 变红且修复与 revert 都无法恢复；需要修改本文件的里程碑或队列结构。

跳过的做法：

1. 在子票评论阻塞原因、需要谁做什么，并写进 handoff 的 `blockers`。
2. 跳过子票所属的父票，如果剩余子票全部被卡住，就算“挂起”，不占在制名额，队列转到下一张父票。
3. 每次开新子票之前，先检查之前跳过的子票是否已经解除；解除的优先做。
4. 父票等全部子票关闭后再关闭。

## M2 拆分预案

按上面的并行线规则，各线 M1 队列完成后滚动拆分 M2；已有子票按顺序执行，其余仍为预案，开工时以代码实况为准。

| 序 | 父票 | 预计子票 |
|---|---|---|
| 1 | #9 CJ-008 用量与运行上限 | [#242](https://github.com/JTCAO515/G2C/issues/242) 统一计量出口与超限拒绝 → [#243](https://github.com/JTCAO515/G2C/issues/243) 并发/重复与工具后台限额；[#244](https://github.com/JTCAO515/G2C/issues/244) App超限/未知用量/原结果恢复（A线，依赖#242，复用#167） |
| 2 | #12 CJ-011 结构化长记忆 | [#226](https://github.com/JTCAO515/G2C/issues/226) 保存/受保护读取；B [#273](https://github.com/JTCAO515/G2C/issues/273) 旅行上下文身份、MESSAGE新引用/lease供 C [#227](https://github.com/JTCAO515/G2C/issues/227) 框2和 A [#228](https://github.com/JTCAO515/G2C/issues/228) 框4消费；#228框1–3可先于#227。新增版本/追加本地迁移与最小列权限按JT常设授权，敏感资源例外交JT；B桥接票不代闭#227/#228或父#12 |
| 3 | #17 CJ-019 记忆编辑与启停 | [#269](https://github.com/JTCAO515/G2C/issues/269) 后端编辑/逐条启停 → [#270](https://github.com/JTCAO515/G2C/issues/270) 旧结果覆盖与版本/撤回fence；[#271](https://github.com/JTCAO515/G2C/issues/271) App编辑/启停交A。#270回补#227框4；新增版本、追加本地迁移/最小列权限按JT2026-10-30常设授权执行，仅既有门禁/冻结版本/外部资源等例外停JT |
| 4 | #14 CJ-013 需求整理与纠正 | [#303](https://github.com/JTCAO515/G2C/issues/303) 正式契约先于#16；[#305](https://github.com/JTCAO515/G2C/issues/305) B本地提取预览/显式纠正/版本持久与当前性；[#320](https://github.com/JTCAO515/G2C/issues/320) A原生查看/纠正与原动作恢复，排期由A/JT决定 |
| 5 | #13 CJ-012、#16 CJ-034 | #13子票[#263](https://github.com/JTCAO515/G2C/issues/263) PLACE合同、[#264](https://github.com/JTCAO515/G2C/issues/264) 解析/来源、[#265](https://github.com/JTCAO515/G2C/issues/265) 正式工具；A[#266](https://github.com/JTCAO515/G2C/issues/266) App引用。#16 B[#306](https://github.com/JTCAO515/G2C/issues/306) 合成FACT正式工具、A[#321](https://github.com/JTCAO515/G2C/issues/321) App来源/时效。真实接口与采集→L2 #32须资源授权，合成不称录制；按JT顺序在#303之后、#305之前实施#306 |
| 6 | #18 CJ-035 可行性 | [#280](https://github.com/JTCAO515/G2C/issues/280) FEASIBILITY@1.0核心/有界求解复用；[#281](https://github.com/JTCAO515/G2C/issues/281) B正式PLACE/NEEDS producer与来源/当前性组合。原六框保留，未冻结字段只阻相应子票，不以candidate冒称正式合同 |
| 7 | #21 CJ-016 行程页 | 每日时间线、地图与地点信息 |
| 8 | #22 CJ-017、#25 CJ-018 | #22拆[#285](https://github.com/JTCAO515/G2C/issues/285) C后端正式手动保存/固定状态/共享可行性保护、[#286](https://github.com/JTCAO515/G2C/issues/286) A App编辑/diff/确认与恢复；原五框保留。Trip typed/time/lock与受保护manual ingress由C负责；NEEDS未冻结仅阻相应来源/发布组合。#204由C在draft/feasibility/trip接共享校验；C优先补充子票[#361](https://github.com/JTCAO515/G2C/issues/361)已由PR362关闭：受保护legacy同Trip来源绑定初始化，旧INITIALIZE拒绝保留，App消费归A；#25后续助手限定修改单独执行 |

#9 父票六框映射：框1/5由#242承接；框2/6由#243承接；框3的入口注册/拒绝由#242、实际工具循环由#243承接；后台部分经JT 2026-10-31批准转M3 #23，仍UNRUN；框4及App日志/缓存由#244承接。真实身份、模型/工具费用、真实结算与晚到回执登记L2 #32，设备部分按适用范围留L3 #29；本地合成回调不替代实际生产者。三张票已建立原生sub-issue，#243/#244原生依赖#242。新契约、迁移语义、别线写权和外部资源仍适用既有停点，拆票本身不授予这些权限。 2026-10-31核实#242/#243/#244均关闭，M2父#9六框已按L1/转记回填关闭；不表示后台、真实费用或全M2/发布通过。

### C线 #227 分段与 #17 拆分（JT 2026-10-30）

- #227第一部分只交lease/capture/实际worker与证据完整的框1/3；框2“另一旅行”与框4完整生命周期组合仍保留，不以跨conversation或过滤fixture替代。#227不因Part1关闭。
- #227框2等待B提供并冻结旅行上下文身份/MESSAGE/lease（JT已插入B的#13之前，具体子票/版本以B本线交付为准）；typed迁移具体DDL须再批。框4依赖#269/#270正式生产者，后者完成后回补。
- #12对C线剩余工作全部被前置卡住时挂起，不占本线父票名额，转#17；不要求整张#227或#12关闭后才起工#269。C只推进后端两票，#271由A按其本线排期认领，C不改ios或A既有队列。
- #269负责新编辑来源/历史、逐条启停、item/source CAS及原动作回执；#270负责复用同一scope epoch/条目/来源当前性，拒绝旧回答/草稿/整理结果，并承接#11/#19转入的Memory fence。候选撤回read model不冒充权威writer，未就绪部分登记子票停点。
- #17七框映射：框1由#269/#271、框2由#269/#270、框3由#270、框4由#269（原CJ018/CJ025组合边界保留）、框5由#270、框6由#269/#270/#271、框7由#270并回补#227。全部对应L0/L1子票完成后才关#17；真实后台生产者/App/外部服务证据各归其owner。
- 新编辑协议/来源历史、运行角色权限和正式管理API启用先提交[设计](../../backend/memory_management/EDIT-ENABLE-DESIGN.md)等JT批准；不改冻结pause/resume wire，不执行未批准的新迁移，不借本线目录写权绕过B/共享文件规则。

## 修订规则

- 新增或调整子票：直接在 GitHub 上改，并同步本文件的 M1 队列表。
- 里程碑重排、父票合并或拆分、L2/L3 转记规则变化：由 Claude 修订本文件，JT 批准。

### B线旅行上下文插队（JT 2026-10-30）

- [历史2026-10-30，见下方2026-10-31更新] #243框3的实际工具/后台生产者依赖保持在#13/#16/#23对应功能票，不制造回调验收；按子票级停点挂起后先取#273。这里只记录依赖/队列结构，进度以Issue为准。
- #273归B且挂父#12，先与C的3b1c0df typed设计对齐身份、MESSAGE新引用、lease/键和锁序。方向及新增版本/追加本地迁移/最小列权限按JT2026-10-30常设授权；具体设计和证据记对应Issue，敏感资源例外仍停JT。
- #273不修改MESSAGE-send.1、MEMORY旧语义、已应用迁移或C/ios文件；交付后在#227/#228通知真实冻结版本/键及head。随后回#13→#303（NEEDS契约先行）→#306（#16合成）→#305（#14后端）；App与后台生产者按各自owner子票验收，不代闭父票。

### B线本轮交付及M3归位（JT 2026-10-31）

- #330已由PR342锁head85acf4ec合并e88f9a5a，精确CI41166636674全绿并完成独立红线审查/逐字一致main整合复用；send.3/trip-reference.1及原结果版本供A #21/#25消费，旧send.1/send.2/已应用迁移未改。仅讨论型profile：升级scope拒新send.2，既有MEMORY无适配拒升级；不把travel_context冒充Trip，不以该协议授予#25写入/确认权。
- #315本轮调查与安全诊断随342交付；100次实际Unicode CLI未复现，原历史FAIL/实际失败计数/rootUNKNOWN保留，315保持OPEN。89个原断言条件不变；受控报告1→0仅验证诊断，不当产品复现或已修复。
- JT已批准把#243框3后台部分完整转记M3 #23并保留UNRUN；PLACE/FACT工具证据保留，#243和#9已关闭。真实结算/外部服务/费用仍→L2 #32，设备适用部分→L3 #29；不制造后台验收或新增B自主队列。

### B线 #343追加producer交付（JT本轮新goal，2026-10-31）

- 旧交接“不再开业务PR/无JT指令不接队列”不适用于本轮明确指派343。336/337/343/344已补入M2，均为25子票。343四框经契约PR349/e107eda/96808a4b和运行PR350/74fa0bc2/1e3af625完成，精确CI/独立红线通过，每次合并均已通知四个消费票，不等回执/main CI。
- 新修改意图、Trip/version/hash/day或item、实际独立travel namespace/NEEDS与原message/run关联；Memory/publisher显式新ABI/实际依赖。publication按RUN→M→TRAVEL→MEMORY/NEEDS→Trip UPDATE，用同cursor写C唯一Proposal与RUNeffect，不另写版本/范围/资格引擎。C336/344生产模块、A337与真实服务仍另验；C344捕获短source检查和并发P2记录保留。
- 327已按支持history.2实际原bytes/hash/text/ref/分页/owner/auth/损坏拒绝证据关闭，旧v1拒typed与原13PASS1FAIL保留。315按JT不再投入，等下次真实失败；本轮不自主扩展其他业务，C真实接口缺口按343优先响应。

### B线入口与结果恢复本轮交付（JT 2026-11-01）

- #354由PR359锁head490ecaf合ae417da6：显式needs-structured.1复用C source-input.1，未patch正式run_once/实际CLI＋签名API/受限PG/Fake/Meter→原确认/structured2/NEEDS basis；默认legacy保持，C来源INITIALIZE另见361/362。精确CI全绿，已通知286/21/22/373/C。
- #360（parent25）L0 PR379锁19332a15合35fb4b3f，先冻结publisher@2/configCJ-MESSAGE-EDIT-RESULT@1/profile message-edit-result.1、两类非可接受结果/独立effect、新status/history/display及正负例并立即通知336/337；L1 PR380锁37b95f0f合c138fced交M29与同cursor结果/原ID恢复，精确CI全绿/PG33、一次独立P1返修后APPROVE。B桥接真实C函数/lease不冒称C生产；C381/M30及336随后由C交付。原FAIL与schema关联P2保留，无新权限或第二版本引擎。
- #378（parent22）PR382锁2bb54fed合2d0a1011：独立needs-current-trip.1/C source-input.2正式run_once+CLI，实际registered输入Trip/proposed_fields、手动文本/独立fixed后的原Trip v3→不同新Trip v1、原bytes/receipt/status/history及NEEDS/selection/owner/cancel/UNKNOWN均PASS。六类CI全绿；含C M30实际合并树复验PASS，通知22/286/373/21/C，不等main CI/回执。B业务/共享锁释放，最后B-only handoff与本节合一文档PR。

### M2 最终退出与下一线程边界（JT 2026-11-02）

- M2 milestone3 已关闭（47 closed/0 open）。最后 #332 由 [PR392](https://github.com/JTCAO515/G2C/pull/392) 关闭；#21 由 [PR387](https://github.com/JTCAO515/G2C/pull/387) 按 L0/L1 关闭。原验收与历史 FAIL 保留，真实物理点位验证明确在 #32/#29 既有地图行承接 UNRUN，不计 PASS。上表 B/C 为保留的 owner 历史快照，实时 Issue 和本段优先；本轮 B/C 已交付，统一依据 [C 通知6567906580](https://github.com/JTCAO515/G2C/issues/21#issuecomment-6567906580)，不再要求各写 handoff。
- 正式地点链需显式 `LocalPlaceDraftTools` 与 `PlaceDraftConfiguration(publisher=PlaceDraftAdapter(...))`，`run_once` 默认不开启。App 仅消费正式 Trip place source，原 provider ID/坐标/hash 不变；MapKit 不做坐标转换。
- #398 是 M3 高德替换，不阻 M2：企业技术服务许可/档位/费用、绑定 Bundle ID 的 iOS Key（非后端 Web Key）、第三方 SDK 与创建前隐私同意仍由 JT 处理；MapKit 保留到替换验收通过。MapKit 查看区域发送 Apple 已在 #34/#225 通知，隐私/合规评估不计 PASS。M3 由 JT 另开新线程，本线程不实施、不恢复旧监控。
- #315/#329 保持 OPEN/UNKNOWN；不重复碰绿、不自动重试、不放宽 guard。#186 OPEN 归其 owner，#356 已由 PR357 关闭；#395/#397 非 M2，本轮不处理或等待。当前迁移最高 0030_trip_scoped_result；冻结版本与已应用迁移保持。#194/#159 跳过，真实资源/账号/费用/云/生产/真机继续按既有授权停点与 #32/#29。

### M3 并行线（JT 2026-11-02）

本节替代上方并行线表中的 M2 队列，文件归属和锁规则不变。三条线均为新会话，M2 旧线不续用。

| 线 | 队列 | 新增拥有的文件 | 跨线依赖 |
|---|---|---|---|
| A App | #24 离线行程 → #15 App 原生证据 → #23 历史整理开关和候选确认气泡 → #26、#27 App 入口与设备清理 | 无新增 | 消费 #402 的 `CLEANUP@1.0`、C 的 Memory 新版本、B 的 `FEEDBACK@1.0` |
| B 后端基座 | #402 设计和钩子协议 → #403 → #402 清理角色迁移 → #15 → #27 余项及 B 域钩子 | `backend/feedback/**`、`backend/cleanup/**`、`backend/storage-registry.json` | C 新存储依赖 #402 协议，C #23 依赖 #403 |
| C 记忆 | #23（按 PG 队列、增量沉淀、会话结束摘要、检索入上下文、后台 Meter 拆子票）→ #26 及 C 域钩子 | 无新增 | 依赖 #402、#403 |

- #398 已于 2026-11-04 移到 M4：高德官方 SDK 无 Apple Silicon 模拟器可运行包，需真机测试授权，或高德提供带 arm64 模拟器的 XCFramework。iOS Key 已就绪（Bundle ID `space.go2china.app`），M3 授权条目 1 未使用。
- `backend/storage-registry.json` 同一时间只允许一个开着的 PR 修改；C、A 需要登记时按文件锁处理，C 可在自己的 PR 内登记，不改他人条目。
- 迁移按 `backend/migrations/**` 文件锁串行，下一号 0031。
- JT 的本地清理 DELETE 批准只覆盖 #26/#27 清理路径，范围见两票评论。其他 M3 票不能使用该角色。
- `backend/strict_json/**` 是叶子包，修改时先查文件锁。
- JT 2026-11-02 决定：M3 走 PG 受控路线，不接 ReMe、Mem0、向量或 embedding；离线可读期限为最后成功同步起 14 天；历史整理默认关闭，用户按会话启用（详见 [scope](../scope.md)）。留存期限已定：记忆、聊天、行程、反馈保留到用户删除或注销；运行日志和诊断数据 90 天；备份 30 天滚动。#402 映射数据分类，90 天清理由 #27 落地，备份验证归 #30。

#### M3 A App 子票映射（进度以实时 Issue 为准）

| 父票 | A App 切片 | 正式消费依赖与恢复入口 |
|---|---|---|
| #24 | [#408](https://github.com/JTCAO515/G2C/issues/408) 明确14天策略与注入时钟；余下正式源/时钟锚/App只读接线保留父票 | #402/#27 设备失效/重连清理原调用桥；`CLEANUP@1.0` 域ABI不替代App接口 |
| #15 | 回答与记忆已有入口核查；正式提交及原生证据仍归父票 | B `FEEDBACK@1.0` 固定版本及原动作查询 |
| #23 | 按会话历史整理默认关闭、候选编辑确认气泡由A消费 | C正式授权启停/候选API；B #403 MESSAGE-SOURCE 候选不是C App API |
| #26 | 整条删除、停止使用/清理进度分开显示由A消费 | C删除到原清理操作可信关联，B清理进度版本 |
| #27 | [#418](https://github.com/JTCAO515/G2C/issues/418) 三类设备物理原语；[#415](https://github.com/JTCAO515/G2C/issues/415) 双语入口/范围/原生AX；全设备钩子与原注销接线仍在父票 | B原注销确认、撤权后受限进度HTTP、设备桥；其余已提供缓存一起纳入 |

以上不新增队列或文件归属；不把局部原语、布局fixture或接口ABI当作正式App组合。当前可恢复字段与逐项缺口看各父票及A handoff；接口到达后沿24→15→23→26→27推进，#27由最后交付线关闭，M3里程碑不在本线关闭。

### 58/59 并行线（JT 2026-11-26 批准拆票，线的划分优先于下方各节）

依据：总票 [#1714](https://github.com/JTCAO515/G2C/issues/1714)（构建 58，里程碑 B58）、[#1715](https://github.com/JTCAO515/G2C/issues/1715)（构建 59，里程碑 B59），子票 #1716–#1796；拆票稿与方向稿在 JT 本地工作区（`strategy/build58-merged-tickets.md`、`strategy/g2c-local-assistant-plan.html`），不入仓库。每张子票正文写明负责的线、波次、前置子票、验收框和停点；**谁负责以子票的 `lane:*` 标签为准**，本表只是索引，进度以实时 Issue 为准。

一条统筹线程（「G2C - 58/59 - 三项本地助手」）按波次派出子线程，子线程内可开 Sub Agent。审查、CI、合并脚本、冻结规则沿用下一节第 1、6、7 条，不放宽。

| 线 | 标签 | 本线子票 | 备注 |
|---|---|---|---|
| 统筹（协调） | `lane:coord` | #1751 W4-7、#1776 W10-2、#1782 59A-5 | 派票、合并顺序、迁移编号与 `backend/storage-registry.json` 排队、发版冻结（`main-freeze.md`）；不写业务代码 |
| S 线 | `lane:s` | #1716 W0-1、#1718 W0-3、#1720 W0-5、#1723 W1-3、#1727 W2-1、#1737 W8-1、#1749 W4-5、#1752 W4-8、#1754 W4-10、#1787 59B-4、#1791 59C-3、#1792 59C-4、#1793 59C-5 | 服务端红线；W8-1 定场景包配置格式 |
| 服务线（新开） | `lane:svc` | #1768 W9-1、#1769 W9-2、#1770 W9-3、#1771 W9-4、#1773 W9-6、#1774 W9-7、#1778 59A-1、#1779 59A-2、#1780 59A-3、#1782 59A-5、#1788 59B-5 | 真人服务服务端：SERVICE-REQUEST@1 契约、存储、服务会话、运营台、外部收款 |
| 对话线 | `lane:dlg` | #1722 W1-2、#1726 W1-5、#1727 W2-1、#1728 W2-2、#1729 W2-3、#1731 W2-4、#1732 W2-5、#1733 W2-6、#1734 W2-7、#1738 W2-8、#1750 W4-6、#1763 W6-4、#1785 59B-3、#1794 59C-6 | 提示词模板只由本线改 |
| A 线 | `lane:a` | #1724 W3-2、#1727 W2-1、#1747 W4-3、#1748 W4-4、#1753 W4-9、#1772 W9-5、#1773 W9-6、#1781 59A-4、#1793 59C-5、#1795 59C-7 | W3-2 先行 |
| 行程重做线 | `lane:trip` | #1721 W1-1、#1723 W1-3、#1725 W1-4、#1739 W3-1、#1740 W3-3、#1741 W3-4（含 #1689）、#1765 W8-2 | 统筹 11-26 记录 W1-1 改由 A 线执行，标签未改 |
| 出示卡线 | `lane:show` | #1742 W3-5、#1766 W8-3、#1767 W8-4、#1784 59B-2 | |
| 合规文档线 | `lane:doc` | #1735 W7-1、#1744 W7-2、#1764 W7-3、#1743 W4-1、#1745 W7-4、#1746 W4-2、#1786 59B-6 | ADR 与隐私文案交 JT 批准后合并；不替 JT 定文案和主体信息 |
| 事实数据线（新开） | `lane:fact` | #1717 W0-2、#1730 W5-2、#1755 W5-1、#1756 W5-3、#1758 W5-5、#1759 W5-6、#1783 59B-1、#1791 59C-3 | 每条事实带来源、核对日、复核期限 |
| CI 评测线 | `lane:ci` | #1719 W0-4、#1757 W5-4、#1760 W6-3、#1761 W6-1、#1762 W6-2、#1777 W10-3 | 改 CI 门禁须 JT 批准 |
| 工具线（59 复工） | `lane:tool` | #1789 59C-1、#1790 59C-2、#1796 59C-8 | 波次 4 复工，复用 W3-2 注册表 |
| 运营（JT 本人） | `lane:ops` | #1775 W10-1 | 陪同人员、协议、报价、收款账号不进公开仓库 |

#1657（大交通收尾）挂在 #1714 下，沿用原线。几张票有两条线的标签（W1-3、W2-1、W9-6、59A-5、59C-3、59C-5），按票正文分工，同一时间只有一个开着的 PR 改同一批文件。

**热点（同一时间只有一个开着的 PR，动之前先向统筹要名额）**

1. `docs/plan/**`、`contracts/**`、`backend/storage-registry.json`、`backend/migrations/**` 的新迁移编号（统筹按合并顺序分配）。
2. W3-2（#1724，App 路由与工具注册表）进行中，其他线不往 main 合并 `ios/**`；合并后整体回归，其余 App 票再进。注册表定好后只追加。
3. 对话执行与消息发送路径：W2-3（#1729）→ W4-6（#1750）→ W9-3（#1770）顺序合并，W9-3 审查时带并发用例。
4. 提示词模板全在对话线，W2-5（#1732）先合。
5. 场景包配置：W8-1（#1737）先定格式，W2-8、W8-2 只读。
6. `web/`：W0-4（#1719）先合；隐私政策页（W4-2）与官网接单入口（W10-3）不同时改同一页。

**停点**：香港真实环境删除；新账号、证书、权限；花钱；对外发布（外部 TestFlight、官网接单入口、隐私政策公开）；ADR、隐私文案、`docs/authorizations/**` 的批准；CI 门禁、合并脚本改动；开关默认值从关改开；修改已应用迁移或已冻结契约。遇到只停那张票，同线其他票继续。

### 历史线程与开发流程（2026-11-24）

依据：JT 2026-11-24 把 G2C 全部开发交给 Claude Code，并授权 Claude 决定线程与流程（[#495](https://github.com/JTCAO515/G2C/issues/495)）。原 Codex 的 A、S、Q、R 四条常驻线改为**两条独立的常驻开发线（G2C - A、G2C - S）+ 一条不写代码的协调线程 + 按需审查与验收**。下一节（2026-11-23）保留为历史；冲突时以本节和实时 Issue 为准。

| 线 | 线程名称 | 拥有的文件 | 职责 |
|---|---|---|---|
| A | G2C - A | `ios/**`、`docs/ui.md`、`docs/design/**`、`docs/beta/**`、`docs/quality/**`、`eval/**` 中与 App 验收相关的部分 | App 开发、TestFlight 构建上传、三处同源说明；每个构建发出后的验收与内测反馈分拣（原 Q） |
| S | G2C - S | 原 S 线全部文件（服务端、`deploy/**`、迁移、插件接口、契约 `contracts/**`、C0 文件） | 香港平台、对话与规划、插件服务端；修复、部署、快速冒烟一条线完成 |
| 协调 | G2C - 协调 | `docs/plan/**`、#495 决定记录 | 不写产品代码。向 JT 汇报进度，接收 JT 的新规划与想法并给出反馈，拆成任务派给 A/S，跨线取舍与构建范围；汇总 #759 与等 JT 清单 |

1. **审查（原 R）由作者线按需启动，但每个 PR 都要审查**：合并条件以 AGENTS.md「工作规则」为准，本节不放宽。**每个 PR（含非红线、文档与本文件）**合并前，都由作者线启动一个不继承作者上下文的只读审查子会话，在 PR 评论写 `Review: APPROVE <head SHA>` 并附逐项核对；精确 head CI 全绿后锁该 head 合并。作者不审自己的代码。否决写 `Review: REQUEST CHANGES <head SHA>`（空格，不用下划线；香港部署门禁按空格写法识别否决）。
   - 红线 PR 与 AGENTS.md 同一清单：迁移/表结构、契约、鉴权权限、签名密钥、删除用户数据、付费计费、CI 与门禁（含部署门禁）；本项目另把密钥使用、会话与外部服务调用按红线处理。红线审查评论须逐条写明 ADR-0007 第 3 条追加必查项。
   - 放宽门禁、修改 ADR 或 `AGENTS.md` 的 PR，须 JT 本人合并或明确授权合并（AGENTS.md 工作规则）；协调线程转达时在 PR 注明授权出处。
   - 更正记录：本条 2026-11-24 初版（PR #1438）写成「非红线 PR 精确 head CI 全绿即锁 head 合并」，与 AGENTS.md 不符；据此合并而缺审查的 PR 已在 2026-11-25 补审，结论贴在各 PR。
2. **验收（原 Q）并入发布**：发版线负责发布前快速冒烟与发布后读回；完整验收清单与内测群反馈分拣由 A 线在每个构建发出后集中做一次，反馈拆成子票挂当前构建父票。真机项仍登记 #29 给 JT。
3. **并行**：每条线内可同时开多个 PR，开放 PR 之间文件不重叠，依赖用堆叠 PR 按序合并；共享文件（`contracts/**`、`docs/plan/**`、`backend/migrations/**`、`scripts/test.py`）同一时间只允许一个开放 PR。需要更多并行时由协调线程或作者线临时开会话，完成后归档，不再预设常驻线。
4. **跨线依赖**：S → A 接口或服务端就绪即在当前构建父票通知；A 发版以 S 的「服务端就绪」回执为前提；两线阻塞或需要取舍时交协调线程。
5. **沟通从简**：PR 描述只写精确 base/head、是否红线、验收框→证据表（PASS / FAIL / UNRUN / UNKNOWN）；评论结论先行；A、S 在 #759 各原地维护一条「【App 线状态】」「【S 线状态】」。
6. **发版冻结 main**（2026-11-25 改为现行做法）：A 选定构建源提交后通知协调线程冻结 main；协调更新 main-freeze.md 并通知各线。冻结只持续到源提交首轮 CI 全绿，CI 一绿协调就解冻：打包从固定提交出，不受后续合并影响。main 编译或测试不过时，协调把 main-freeze.md 改为「暂停合并」，这期间只允许修复 main 的 PR 合并（`merge_pr.py` 加 `--fix-main`）。冻结期间任何线不往 main 合并；冻结只限制合并，不限制香港部署。
7. **合并统一用脚本**（2026-11-25 起，起因：#1604 与 #1616 各自 CI 绿，合并后 main f687a32f 编译失败）：各线手动或后台合并 PR 时，一律在仓库的 worktree 里运行
   `python3 .github/scripts/merge_pr.py <PR> --head <精确 head SHA> --freeze-note <协调的 main-freeze.md 路径>`
   （也可以用环境变量 `G2C_FREEZE_NOTE` 给出路径；`--dry-run` 只检查、不合并）。不再直接调用 `gh pr merge`，也不开 GitHub auto-merge。脚本依次核对以下各项，全部通过后才用 `--match-head-commit` 合并，并读回合并结果：
   - main-freeze.md 的「当前」为未冻结；为「暂停合并」时，只有加了 `--fix-main` 的修复 PR 可以合并。合并前会再读一次；
   - PR 开放、不是草稿、目标是 main，head 与给定的一致；
   - 该 head 最新的成员审查结论是 `Review: APPROVE <head>`；
   - 该 head 最新的 ci.yml 运行成功，head 上所有检查都已通过；
   - 这次 CI 开始后才进入 main 的提交，没有改到本 PR 改过的文件，或同一共享区（`contracts/`、`docs/plan/`、`backend/migrations/`、`scripts/test.py`）。PR head 已经包含的 main 提交（例如更新分支时合进来的）不计入重叠（#1682 起）。

   退出码：0 已合并；2 有条件不满足；3 main 冻结中，要告诉协调线程；1 GitHub 或 git 暂时不可用，或合并结果读不回来，先看一眼 PR 状态再重试；64 参数错误。因文件重叠被拦下时，按提示把分支更新到最新 main（`gh pr update-branch <PR>` 或合并 `origin/main`），等新 head 的 CI 跑完并重新审查后再运行。pr-lint 会在 PR 上用警告列出与之改同一文件的其他开放 PR，只报告、不失败，用来尽早发现违反第 3 条的情况。同一 Swift 模块里不同文件之间的冲突，例如两处同名声明，脚本查不出来，仍靠合并后的 main CI 发现：main 变红后，由造成问题的线立即修复或 revert。
8. **底线不变**：密钥只在服务器；不在 App 里收钱；只限内部测试者；费用上限与守卫不放宽；停下来问 JT 的事项（#225 合规、外部内测、收费、追加预算、新的外部账号或密钥、真实环境不可逆操作）不变。

### 历史线程与开发流程（JT 2026-11-23，已由上一节取代，保留为历史）

依据：JT 2026-11-23 决定合并线程、加速上线（[#495](https://github.com/JTCAO515/G2C/issues/495)，构建 52 目标见 [#1341](https://github.com/JTCAO515/G2C/issues/1341)）。原 B、L 合并为 S，原 C、J 合并为 Q；D、E、F、G 归档（T1 训练启动时另开）。下一节「现行线与文件归属（2026-11-12）」保留为历史；冲突时以本节和实时 Issue 为准。

| 线 | 线程名称 | 拥有的文件 | 职责 |
|---|---|---|---|
| A | G2C - A - iOS App | `ios/**`、`docs/ui.md`、`docs/design/**` | App 开发、TestFlight 构建与上传、三处同源更新说明 |
| S | G2C - S - 服务端 | 原 B、L 的全部文件（`deploy/**`、`backend/usage/**`、`backend/run/**`、`backend/auth/**`、`backend/agent/**`、`backend/migrations/**`、`backend/cj_api/lio_*`、`backend/cj_api/local_lio_*`、`backend/message/cj_message/lio_*`、`backend/fact/**`、翻译与打车接口、协调文件），以及 C0 文件 | 香港平台、对话与规划、插件服务端；修复、部署、快速冒烟一条线完成 |
| Q | G2C - Q - 验收内测 | 原 C、J 的全部文件（`eval/**`、`docs/quality/**`、`docs/beta/**`、`.github/ISSUE_TEMPLATE/beta-feedback.md`、`backend/trip/**`、`backend/draft/**`、`backend/feasibility/**` 等原 C 文件） | 发布后验收、全国 16 条、内测反馈每日分拣 |
| R | G2C - R - 独立审查 | 无（只读，不占开发名额） | 红线 PR 审查、C0 叶子核对 |
| H | G2C - H - 预设知识 | `knowledge/visitor/**` | 由「G2C - H 线派工」线程派工 |

**归档的线（D、E、F、G）**：暂停，不合并，以后需要时开新线程，不复用原线程。归档期间原文件由现役线照看：

| 原线 | 原文件 | 归档期间 | 以后重启 |
|---|---|---|---|
| D 对话评分 | `eval/optimization/**` | 归 Q 照看 | 与 E 合为「质量优化」线：构建 52 分发后 1–2 周，且 #225、#714 定案后评估 |
| E 提示词优化 | `tooling/optimization/**`、`backend/runtime_adapter/**` | `backend/runtime_adapter/**` 归 S 照看；`tooling/optimization/**` 冻结 | 同上，与 D 合并 |
| F 训练数据 | `tooling/datasets/**` | 冻结，不改 | 与 G 合为「训练」线：M4 完成后、JT 决定启动 T1 时 |
| G 训练环境 | `tooling/training/**` | 冻结，不改 | 同上，与 F 合并 |

**开发流程：**
1. **谁改谁上线**：S 修代码 → CI → 红线才过 R → 合并 → 自行部署 → 10 分钟快速冒烟。A 修代码 → CI → 合并 → 按批构建上传。
2. **跨线依赖只有两条**：S → A（接口就绪即通知）；A、S → Q（新版本即通知验收）。
3. **合并规则**：非红线 PR，精确 head CI 全绿即可锁 head 合并；红线 PR（密钥、计费、鉴权与会话、部署门禁、迁移）须有 R 的 `Review: APPROVE <head>`。
4. **发布节奏**：服务端随时部署，只跑快速冒烟（中文问答、文字翻译、打车链接），只有服务出错（5xx、超时、无回答）才回滚，内容质量不挡。App 有一批用户可见修复就发新构建。完整验收、全国 16 条、JT 真机走查放在发布之后。
5. **反馈闭环**：内部测试群 → Q 每日去敏分拣成子票（挂 #1341）→ 分给 A 或 S → 下一版修复。
6. **底线不变**：密钥只在服务器；打车只生成链接、不下单；费用上限照旧；守卫不放宽。
7. **停下来问 JT**：#225 合规、外部内测、收费方向、追加预算、新的外部账号或密钥、真实环境不可逆操作。
8. **状态**：各线在 [#759](https://github.com/JTCAO515/G2C/issues/759) 维护一条「【X 线状态】」评论，原地更新。

### 历史线与文件归属（JT 2026-11-12，已由上一节取代，保留为历史）

依据：8 条开发线、无常驻 Main、Claude 统一规划（[#495/6813752426](https://github.com/JTCAO515/G2C/issues/495#issuecomment-6813752426)）；B 拆为 B/L（[#495/6814548220](https://github.com/JTCAO515/G2C/issues/495#issuecomment-6814548220)）；线程名称（[#495/6814680193](https://github.com/JTCAO515/G2C/issues/495#issuecomment-6814680193)）。里程碑：M4（受邀内测）、M5（公开首发）、T1（训练，条件研发）、Harness（不阻断内测）。下方旧节保留为历史；冲突时以本节和实时 Issue 为准。

| 线 | 线程名称 | 拥有的文件 | 当前队列 |
|---|---|---|---|
| A | G2C - A - iOS App | `ios/**`、`docs/ui.md`、`docs/design/**` | Lio UI 重设计 #806、#872、#878、#880 → 无日期行程显示 #863；每次可见变化上传内部 TestFlight |
| B | G2C - B - 平台运维 | `deploy/**`、`backend/usage/**`、`backend/run/**`、`backend/auth/**`、`backend/agent/**`、`backend/migrations/**`（共享锁）；协调文件 `backend/cj_api/real_services.py`、`backend/agent/cj_agent/worker.py`、`backend/agent/cj_agent/provider.py`、`backend/cj_api/local_app.py` | 香港窗口与子额度、实际 source/image 观测冻结 → #691 → #630 → #766（等 #765） |
| C | G2C - C - 质量验收 | `eval/**`（D 的 `eval/optimization/**` 除外）、`backend/trip/**`、`backend/draft/**`、`backend/feasibility/**`、`backend/memory*/**`、`backend/manual_edit/**` | #815 全国 16 条 → #864 无日期评测 → #844 回答体验集 → #32 六格、正式 66、JT 审阅 → #6 |
| D | G2C - D - 对话评分 | `eval/optimization/**`（模块归属见 [eval 模块清单](eval-module-ownership-2026-11-11.md)） | #764 跨 binding fixture 证据规格冻结（与 R）→ #788 真实质检 → #765 |
| E | G2C - E - 提示词优化 | `tooling/optimization/**`、`backend/runtime_adapter/**`（G 暂停后接手） | fixture 证据类型实现 → #764 有限实验 |
| F | G2C - F - 训练数据 | `tooling/datasets/**` | #789 真实小批（等真实入口与教师来源准入） |
| G | G2C - G - 训练环境 | `tooling/training/**` | 暂停；训练恢复时另开 |
| H | G2C - H - 预设知识 | `knowledge/visitor/**` | #841 30 天复核（下次 2026-11-25 前）；新增城市/主题须 JT 确认来源 |
| L | G2C - L - 对话优化 | `backend/cj_api/lio_*`、`backend/cj_api/local_lio_*`、`backend/message/cj_message/lio_*`、`backend/message/cj_message/demo_dialogue.py`、`backend/fact/**` | #847 事实工具 → #862 无日期保存与补日期 → #739、#680 |
| R | G2C - R - 独立审查 | 无（只读，不占开发名额） | 按需审查 |

- **共享文件**：`contracts/**` 与生成代码、`backend/migrations/**`、`scripts/test.py`、`scripts/pg_suites.py`、`docs/plan/**`、`docs/handoff.json` 与 `HANDOFF.md`，同一时间只允许一个开放 PR 修改。修改他线协调文件须在 PR 中声明并遵守文件锁。
- **香港资源**：B 是窗口、账本、子额度与基础设施配置的唯一执行者；各线在 B 公布的固定窗口和自身子额度内使用，L 按 `deploy/hk/README.md` 自行部署 API/worker 镜像。
- **Lio 回答体系**：规格见 [Lio 回答体系规划](../lio-voice.md)（#840，JT 2026-11-12 确认）。人设、场景注入、事实工具归 L；事实条目归 H；回答评测归 C。

### Lio 探索式对话与规划 v2 队列（#922，JT 2026-11-13）

规格与验收唯一来源：[#922](https://github.com/JTCAO515/G2C/issues/922)（JT 2026-11-13 逐项批准）。子票 WP0–WP15 为 #923–#938。各线文件归属见上节；契约只新增版本，WP2、WP7 为红线需独立审查；外部资源只用 WP0 合并后的额度。

| 阶段 | 工作包（子票 · 负责） | 前置 | 可并行 |
|---|---|---|---|
| 一（立即） | WP0 [#923](https://github.com/JTCAO515/G2C/issues/923) 授权清单 · Claude 起草 / JT 合并；WP1 [#924](https://github.com/JTCAO515/G2C/issues/924) 快速修正 · L；WP2 [#925](https://github.com/JTCAO515/G2C/issues/925) 消息新契约 · L（A 确认）；WP6 [#929](https://github.com/JTCAO515/G2C/issues/929) 管线 v2 设计 · L（C 会签）；WP12 [#935](https://github.com/JTCAO515/G2C/issues/935) 事实库扩展 · H；WP13 [#936](https://github.com/JTCAO515/G2C/issues/936) 模拟用户基线 · C；WP15 [#938](https://github.com/JTCAO515/G2C/issues/938) 回答规范文档 · Claude | WP1 等 #919；WP12 等 WP0；WP15 等 PR894 | 各线之间并行；同线可多 PR 并行（文件不重叠，依赖用堆叠 PR） |
| 二 | WP3 [#926](https://github.com/JTCAO515/G2C/issues/926) 因子表与画像 · L；WP4 [#927](https://github.com/JTCAO515/G2C/issues/927) 场景策略与选题 · L；WP7 [#930](https://github.com/JTCAO515/G2C/issues/930) structured.4 · C；WP10 [#933](https://github.com/JTCAO515/G2C/issues/933) App 探索交互 · A 或 #913 线程（待 JT 定） | WP3 等 WP2 设计；WP4 等 WP3；WP7 等 WP6；WP10 等 WP2 | L 内 WP3→WP4 串行；C 的 WP7、A/#913 的 WP10 与 L 并行 |
| 三 | WP5 [#928](https://github.com/JTCAO515/G2C/issues/928) 调整模式 · L；WP8 [#931](https://github.com/JTCAO515/G2C/issues/931) 管线 v2 编排 · L；WP9 [#932](https://github.com/JTCAO515/G2C/issues/932) 组装排程与提醒 · C；WP11 [#934](https://github.com/JTCAO515/G2C/issues/934) App 丰富行程 · A；WP14 [#937](https://github.com/JTCAO515/G2C/issues/937) 丰富度与理由评测 · C | WP5 等 WP4；WP8 等 WP0、WP6、WP7；WP9 等 WP7；WP11 等 WP7；WP14 等 WP8、WP9 | L 的 WP5、WP8 串行；C 的 WP9→WP14 串行；A 的 WP11 并行 |
| 四 | 香港部署、内部 TestFlight、#922 G12 走查、WP13 模拟评测回归 | 一至三阶段完成 | — |

- **L 线顺序**：#919 → #862（JT 要求优先完成）→ WP1 → WP2 → WP6 → WP3 → WP4 → WP8 → WP5。
- **C 线顺序**：WP13 基线（最先）→ WP6 会签 → WP7 → WP9 → WP14（扩展 #844）；#864、#815 照原队列穿插。
- **A 线**：WP11；WP10 若归 A 则排在 WP11 前；#913（Claude 线程）消费 WP2 的 `progress`，与 A 按文件锁协调。
- **H 线**：WP12；新增网站来源须先在 #843 经 JT 确认。
- 原计划的「进度语、规划信号与结尾选项（L）」已并入 WP2、WP4；#842 的探索规则由 WP4、WP5 吸收；#844 由 WP14 扩展。

### M4 剩余队列：Lio 用户版 → 正式评测 → 受邀内测（JT 2026-11-09，优先于下方各节）

JT 决定：Lio 用户版（[#495/6736601057](https://github.com/JTCAO515/G2C/issues/495#issuecomment-6736601057)，跟踪票 [#702](https://github.com/JTCAO515/G2C/issues/702)，修订见 [#702/6736604817](https://github.com/JTCAO515/G2C/issues/702#issuecomment-6736604817)）是 #33 受邀内测的前提；剩余路线图见 [#495/6737151903](https://github.com/JTCAO515/G2C/issues/495#issuecomment-6737151903)。三条线为新会话；文件归属和锁规则不变。已完成的 Demo 快线（#685，已关闭）保留为历史。

| 线 | 队列 | 依赖 |
|---|---|---|
| A App | #702 用户版外壳：① 问答 → ② 规划自动保存与行程时间线 → ③ 对话修改、撤销、记忆标签 → ④ 首次使用、Lio 人设、打磨；每阶段 TestFlight 内部构建 → #33 外部 TestFlight 准备 | B 的对话时间线接口；C 的保存与撤销接口；同意文案等 #225/#714 |
| B 后端与平台 | #702 对话时间线接口、对话规划直接保存（PR717 改造）、Lio 人设、对话修改 → 阶段 ①–③ 后做内测就绪（备份演练、监控、压测、账号流程） | 规划与撤销的写入与 C 对齐 |
| C 质量与行程/记忆后端 | #702 规划自动保存与撤销、对话修改生效、记忆标签、陌生人测试清单与各阶段冒烟 → #32 六格冒烟、正式 66 例、JT 人工审阅表 → #6 成本复核 | B 的编排；JT 审阅 |

- 用户版界面禁止出现后端词汇（原、运行、RUN、投递、上下文、回执、候选、Needs、版本号、UNKNOWN、scope 等），自动扫描为 0；旧 `CJShell`、开发 profile 与负例只留在 Debug。
- 规划与修改直接保存为新的行程版本，可查看历史、撤销到上一版；记忆标签点一下才保存。写入不重复执行、未知结果不重派等安全规则由 App 与后端自动执行。
- 验收：#702 陌生人测试（JT 本人，之后一位朋友）；#32 在 Lio 后端上重新评测；#33 约 5 位朋友的外部 TestFlight 测试，开始前须 #225 定案、#714 同意界面、Apple Beta 审核与 JT 批准。#705 定位读取随 #225 结论决定。
- 工作方式：非红线 PR 自检 + exact CI；红线 PR 每线合成一个并独立审查；每线每天在 #702 写一行进度；阻塞时核一次即交接；只在 goal 结束时写一次 handoff。

### M4 并行线（2026-11-04）

本节替代 M3 并行线的队列，文件归属和锁规则不变。三条线均为新会话。

| 线 | 队列 | 新增拥有的文件 | 依赖 |
|---|---|---|---|
| A App | #660 App 组装已合，L1 未验；[#29](https://github.com/JTCAO515/G2C/issues/29) 等中英连续真机验收。PR677 已部署，原草稿校验见 #680 | 无新增，仍仅本线 ios 与获准文档 | 等 B 公域候选及新 0600 两小时功能窗口。窗口结束后等 (b2) 迁移完成再续窗。原离线到期只作被动观察 |
| B 后端与平台 | #2/#496/#527/#539/#523/#593 已关闭。#32/#630 延迟 Goal BLOCKED，#30 待已批 OSS 核验窗口 | 新增部署目录、备份恢复脚本 | JT 模型流与合成 beta-b 凭据时长批准，A 渲染及 C 核证，见 #495/#630 |
| C 质量 | #28 不变量（本机 L1）→ #497 评测集与判定程序 → #32 真实复跑 | `eval/**`（JT 本轮明确归C） | 真实复跑等 #2、#495、#225 及B正式真实入口 |

- C 子票结构：#28 → #501 身份/执行恢复、#502 原回执/正式提交并发、#503 记忆撤回/注销在途、#504 文本/网络边界；每张3–4框。#497 属 #32，负责合成中英/固定留出/独立判定/报告。真实模型与费用转#32、真实存储备份转#30、设备转#29；进度仍以实时Issue为准。
- #495 汇总全部 JT 决策和资源；各线遇到对应停点在 #495 写一行，跳到本线下一项，不结束 goal。
- #33 受邀内测最后执行，前置是 #29、#32 通过、#225 定案、#495 的分发与准入完成。
- #32 目标网络（JT 2026-11-06）：以现有 Codex 开发 Mac（境内网络 + VPN）访问 `https://api-beta.go2china.space` 的实测为准，由 C 执行；不再要求境内、海外各一台独立客户端，证据记为“境内 Mac + VPN”，不写成海外客户端。A 在指定 iPhone 上接 api-beta 的结果只算 #498/#4/#29 真机证据，如实记录网络条件，不补 #32 网络格；A 现有队列与授权不变。
- M1 授权条目 1（DashScope）、2（Supabase 测试项目）只用合成数据，有效期以 [docs/authorizations/M1.md](../authorizations/M1.md) 为准（当前至 2026-12-31，JT 2026-11-09 由 11-30 延长）。
- 高德 SDK 只进本机构建配置，CI 的 arm64 模拟器构建不能因此失败。

- A（2026-11-08，本 Goal 整线阻塞交接）已交指定真机候选 65/66、注销 69 本机 31 域、离线 77、锁屏 81、系统时区 105、WGS84 131。PR642 锁 head 合并，精确 CI 全部通过。恢复顺序和剩余层级见 [#29](https://github.com/JTCAO515/G2C/issues/29)、[#605](https://github.com/JTCAO515/G2C/issues/605) 和 handoff。历史 FAIL、UNRUN 和 UNKNOWN 保留。

- A（2026-11-07，PR611 历史阻塞快照）：PR597/602/604/606/608/610已锁head合并；610锁039fd1b9合cbf8c02e，精确独审/10job/latest lint/外部检查SUCCESS。离线12/13、反馈21/22/24、结构33–44和独立删除49/51按原head/方法通过并收尾；候选53仅旧2691英文PASS，新039中英仍UNRUN，54/57/58/59历史保留；609注销55/56 FAIL，60临时类别诊断仅构建，未绕Confirm或放宽TLS。第三device-v4 group已获JT批准并portal/profile18实际PASS；本机TLS每24小时原条件续期也已批，不重复审批。三连续Goal turn核实无设备/PG live：本机候选/注销等JT看着指定iPhone完成新XCTest系统验证；公域等B新600窗口、完整profile等593/JT owner批准；4原型Contrast等spikes owner605，其他设备仍不在本轮范围。只保留默认字号/完整.all及原业务/字节/隔离；最大字号/VO取消不计PASS。63与合并main整个ios树相同，冻结3cd/9f公域包和所有原证据保留，按影响复用不重跑；无输入/PG遗留。#498/#4/#29 OPEN、Goal BLOCKED未完成，不替C补32网络格、不冒M4完成；本次只一次A交接，B/C不改。

- A（2026-11-06，PR584历史blocked快照，已由上条实时交接替代）：PR573/576/580已锁head合并，适用独审与exact CI全成功；#398 CLOSED，#498/#4/#29仍OPEN。默认字号下的本机/真机选定PASS按实时#498表和原head复用，整套不继承；离线完整08/entry09及公域中文06旧FAIL保留。3cd77fa9业务分支已保存，三个独立签名准备包（原05中文恢复优先、手动Needs、一般Feedback）均核head/方法/设备/工程/产物，执行UNRUN。所有剩余实际App验收均受JT当前手机暂缓约束，已连续三轮核实；注销device-v4的group关联还等#495/6679809178，最低系统设备资源另批，正式云Trip/Memory/cleanup等B。#30当前bb/28f5仅已交手动Needs/Feedback及既有读取；不拿本机/Fake代云端或C的#32网络格。保持默认L/50%/关闭及VO关闭；取消要求不计PASS。不得触碰手机/mint/新调用或重复旧矩阵；收到JT重连/授权/服务变化后才续作。本次仅A handoff，不更新B/C快照，不关闭父票或M4。以下2026-11-04的A条目保留为历史，实时Issue优先。

- A（本轮恢复Goal唯一blocked交接，2026-11-04）：PR525锁c4cf3ca0合a00c7b07，独立APPROVE与精确head11检查SUCCESS；无Key/无签名SDK设备编译、四个选定原生方法及同步B最新main的API/受限PG/Fake中英地图补验通过，原PLACE驱动PARTIAL_PASS不提升。M4条目1/2已生效；真机、SDK运行、中英标注和VoiceOver按JT指令等连接通知，#398/#498/#4/#29保持OPEN；不是缺Apple账号/指定设备授权。#30未通知测试域名就绪；使用记录由文档owner更新，本轮Key未读/0地图/0其他服务/0元。历史FAIL/P2和PR506原矩阵保留，暂缓期间不接触设备或重复跑矩阵。

- A（2026-11-04，PR506）：Production正式ID/隔离/签名占位/模板与本机20范围、34原生测试已交，精确head11 checks PASS；#4补iOS18原型运行记录。历史FAIL保留。#398/#498/#4/#29均OPEN，余项仅等#495资源/批准；不以矩阵分切片、编译或AX冒真机、连续真实账号E2E或VoiceOver。高德0地图/0其他业务/0元，Key仅进忽略本地候选；使用记录待授权文档owner同步。

</details>
