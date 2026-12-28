# ADR 索引

`accepted` 仅表示明确确认的范围/行为；`proposed` 是待验证建议，不是已实现或不可替换栈。实现状态仍由 Issue 和版本证据说明。新证据改变结论时，以新 ADR 引用并 supersede 原记录，保留历史，不原地把提议伪装成确认。

| ADR | 状态 | 决策 |
|---|---|---|
| [0001 产品与用户控制边界](0001-product-boundaries.md) | accepted | 当前品牌、受众、双语四 Tab、完整长记忆、Muse、全新数据与开工边界 |
| [0002 技术候选与替换条件](0002-runtime-candidates.md) | proposed | SwiftUI / Auth / OpenAPI、Python API、单主 Agent / 持久执行 / 内部记忆与旅行工具 |
| [0003 正式状态、恢复与撤回](0003-state-and-recovery.md) | proposed | 单一业务权威、确认与版本、幂等/未知结果、记忆有效性与撤回 fence |
| [0004 交付流程收敛与仓库卫生](0004-delivery-flow-and-repo-hygiene.md) | accepted | 交接回仓库、CI 为唯一绿、证据出仓、去本机路径、删除同仓 hash pin、流程精简；P2 北京 / 邮箱 OTP / iOS 17（可见性修订见该 ADR；主登录 2026-12-08 改为邮箱 + 密码，见 ADR-0013） |
| [0005 主动式履约（V2）](0005-proactive-fulfillment.md) | 决策 accepted（第 5 条 2026-11-25 修订；第 10、11 条 2026-11-26 修订） | 后台 JT Agent：监听、理解、决策三层，判断模型按评测选定；P0 全员协助；最小披露；具名真人服务事先明示，陪同按次收费、App 外支付 |
| [0006 V2 会员分档与记忆保留](0006-membership-and-memory-retention.md) | accepted（2026-12-28 解冻重构） | 非自动续期 Trip Pass 矩阵（7天 `$11.99` / 14天主力 `$19.99` / 30天 `$29.99` / 双人14天 `$34.99` / Guardian `$49.99` / 商旅年卡 `$59.99`）、StoreKit 2 真 IAP（3.1.1）、跨端 Web 同步（3.1.3(b)）、会员专享实体立减券（eSIM `$5` + 接机 `$8`，3.1.3(e) 账本隔离）；P0 永久免费；系统不主动删除记忆，用户要求删除必须执行 |
| [0007 以关闭 Issue 为中心的交付流程](0007-issue-closure-workflow.md) | accepted | 证据分级 L0–L3、功能票 L1 关闭、子票与在制上限、Codex 自审与 JT 停点、里程碑授权清单、自动续作；替代 ADR-0004 第 6 条的合并条件 |
| [0008 消息发送许可](0008-message-send-permit.md) | accepted | 服务端会话头 CAS 作为不可回退的首次发送证据；原子发送状态读取与结果未知判定表；App 激活条件；`MESSAGE-SEND@1` |
| [0009 JT Agent 契约预留](0009-jt-agent-contract-reservation.md) | accepted | 只预留不实现：事件 outbox（只带引用）、主动助手消息推进同一会话头、服务会话类型、候选记忆来源；JT 存储不占位登记；M3 #23/#26/#27 约束 |
| [0010 本地助手与场景包](0010-local-assistant-and-scene-packs.md) | accepted（以 JT 批准合并为准） | 一个 Lio、按任务分场景（tasks[]）；旅游、商务两份场景包（知识、工具、流程、风险规则、可承诺结果）与开关；第三方平台与真人服务两种履约分开显示；记忆按用途分开 |
| [0011 正式登录与账号池](0011-formal-sign-in.md) | accepted（以统筹审定合并为准） | 香港自建：Apple / Google / 邮箱验证码由香港验证、沿用现有会话签发；预开户账号池加身份绑定；撞邮箱验证码确认后才关联；邀请码不变；新行为默认关 |
| [0012 聊天回答自动保存到行程](0012-chat-autosave-to-trip.md) | 已放弃（JT 12-09，开关在 #2657 清退第 1 批删除；原为 accepted） | 只写本账号当前对话绑定的 Trip；点按版本带 origin（lio/user，用户动过即永久 user，Lio 不改不删）；每次写入出 24 小时可撤的回执（复用 TRIP-lio-undo.3，只撤当前版本）；审计补提交时间；外部接受仍要确认引用；开关默认关，隐私政策先上线 |
| [0013 正式登录加入邮箱 + 密码](0013-password-sign-in.md) | accepted（以统筹审定合并为准） | 新方式 `password` 与 `password-setup`（注册、找回、加密码同一请求，验证码证明邮箱）；scrypt 只在 worker、独立密码通道；统一 401 与等时；按账号冷却递增；重设抬高 `demo_session_floor`（签名角色可改该列，第二处跨 scope 例外）；默认关；改 ADR-0004 第 3 条 |
| [0014 这趟出行与按操作修改行程](0014-journey-and-trip-ops.md) | accepted（以总控审定合并为准） | 账号级「这趟出行」（每号最多一趟进行中，可无行程）；行程内容仍是 structured.3/.4，预订与抵达进出行 NEEDS，「想去」单独建表；所有修改都是一组操作，代码应用后走唯一提交点；Lio 一律先提议、旅客确认才写；旅客确认过的改动算 origin=user（改 ADR-0012 决定 2；决定 3 与不变量 1 收窄到只约束 writer=lio 的自动保存）；收编旧行程是原样复制；修订合同 README 确认规则（`jc1.`）；四态回执；App 只读这一个对象；开关默认关 |
| [0015 记忆数据模型与迁移 0071](0015-memory-data-model.md) | accepted（总控审定，reminders 528、551；决定 3、4.3、6 由 0016 修订） | 仍是 `cj_memory_item` 一行一条、只加列；谁的沿用 subject（self/party/companion:关系），管多久是生成列（day/journey/long_term），怎么来的只有明说和确认过的推测进提示词；七种状态（新增取代、过期、存档，删除只留无内容记录）；私密类用目录代码不存原话，同意记录只追加；半句位置给 P-3；旧条目不改字节、回填并请旅客核对；存档等法务、默认关；系统删除与同意拆到 ADR-0016（出行信息写入等它落地） |
| [0016 记忆删除与同意](0016-memory-erasure-and-consent.md) | accepted（总控 12-09 审定，reminders 545；出行信息构建 100 只对名单账号开，且须 P-3 截断收窄先上线） | 系统删除（出行结束、当天结束、撤回同意、重新启用）走同一条擦除链路，借账号自己的维护请求执行、不新增权限；只推进 pending 和认回丢失的回执，卡住告警不重派；行程提议默认一并清，逐字段证明不存私密内容后才排除；确认卡条目带精确 origin，不围住整段历史；删除原因写进删除记录；删除不受开关和名单影响；出行信息写入要求 P-3 已上线且截断收窄；跨账号驱动与保存期限到构建 200；修订 0015 决定 3、4.3、6 |
| [0017 内测期间正式登录全部放行](0017-open-beta-admission-1231.md) | proposed（待总控审定；JT 12-10 定不等法律意见、池保持 50） | 内测到 2026-12-31，期间准入 `open`（默认值不改，香港 env 由 C9 改）；JT 本人决定不等补充法律意见、风险自担；号池保持 50、不回收，首批 20、开放前补足 30；开放前补每日开户上限与全站每日发信上限；池账号仍用 `m4-synthetic-demo-*` 但口径改为外部真人；到期改回 `closed`，已注册账号去留与删除全部账号由 JT 定（删除须另写工具）；修订 ADR-0011 第 2、6、9、10 条 |
| [0018 V2 第三方交易、履约分层与多主体结算架构（Commerce）](0018-commerce-and-third-party-fulfillment.md) | accepted（JT 2026-12-24 审定确认） | 确立 V2 商业化（默认关闭）五层接入架构（L0–L4：免费信任基建、L1 联盟深链、L2 供应商 MoR 优先酒店、L3 短周期自收单 eSIM/顺丰等、L4 真人陪同与试点直签 App 外支付）；多主体分工（`CN_GZ` 保留 App/IAP 与境内持牌分账、`HK` 承接国际收单与海外供应商、`US_NM` 备选过渡）；三本账（订单/佣金/实收）与幂等状态机（沿用 ADR-0014）；排序中立、Apple 3.1.3(e)/IAP 隔离、防无证打包与防二清、就医/购物/官方独家场馆红线；`ADR-0006` 会员暂不改动，按阶段 0→P0→P1→P2–P3 与 6 级实证门禁推进 |
| [0019 正式号扩容与账号登记表 `cj_account`](0019-formal-account-roster-cj-account.md) | accepted（2026-12-25 JT 正式签字批准 #2563） | 以数据库表 `public.cj_account`（零 PII、FORCE RLS、最小列权、不可逆 `erased`）替代 `CJ_BETA_DEMO_SUBJECTS_JSON` 的 256 上限；兼容并幂等回填既有 `cj_signin_pool` / `cj_message_scope` 账号；开关 `CJ_ACCOUNT_ROSTER_ENABLED`（默认 `off`）开启后支持动态入库并经专用 `NOLOGIN` 属主函数 `cj_account_provision_dynamic` 原子初始化 `cj_message_scope` / `cj_message_context_profile`，告别停服建号池；环境变量仅作内部灰度覆盖；接入 `SigninIdentityHook` 与 `S27_11_SOURCES`；不动 `plugin_roster.py` / `ADR-0006` / 商业化开关 |
| [0020 AI 战略路线锁定（`M3`）、训练合规守卫与 LioLab 评测校准门禁](0020-ai-strategy-m3-and-training-compliance.md) | accepted（2026-12-28 JT 正式拍板批准） | 永久锁定 `M3`（Frontier API + Harness v4 + 知识与范例体系），Build 109 与上架前权重训练预算 `$0`（否决 4B 路由、14B/30B 自训、独立 GPU 与端侧小模型）；限定 DeepSeek/Qwen/OpenAI/Gemini/腾讯混元 5 家白名单且全链路零 Anthropic；禁 OpenAI 自助微调假设与开源/闭源许可混用；代码级高德 §3.4 `training_ineligible: true` 禁训守卫；落实 `2026-07-15`《拟人化互动服务管理暂行办法》克制旅行助手人格边界与 ShowCard 静态优先；固化 LioLab 5 项评测护栏与上架后两步重启门禁（200 题人工润色因果试验 → 单语 `n >= 480` 克制试点） |

依据是 CJ Planning（官方 `read_thread` 完整分页读取，线程 `01a15d68-fd8d-7473-991e-2d604486ae75`）、JT 本轮补充与 GitHub r3 Issue。较早三 Tab、弱化首批长记忆等建议已被后续明确确认替代。各 ADR 的验证项仅是未来任务，不在本轮试验。
