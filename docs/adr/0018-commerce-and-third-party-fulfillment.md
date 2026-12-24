# ADR-0018：V2 第三方交易、履约分层与多主体结算架构（Commerce）

- 状态：**accepted**（JT 2026-12-24 审定确认）
- 日期：2026-12-24
- Issue：[#3623](https://github.com/JTCAO515/G2C/issues/3623)
- 适用版本：**V2（默认关闭，受服务端与客户端特性开关严格门控）**
- 关联：
  - [scope.md](../scope.md)（V1 Non-goals 保持有效，本 ADR 仅定义 V2 交易与分佣能力）
  - [ADR-0005 主动式履约](0005-proactive-fulfillment.md)（含 2026-11-26 #1744 线下真人服务修订）
  - [ADR-0006 会员分档与记忆保留](0006-membership-and-memory-retention.md)（**本次不修改订阅档位与会员权益，待 JT 后续单独确认**）
  - [ADR-0010 本地助手与场景包](0010-local-assistant-and-scene-packs.md)（旅游 / 广州商务 / 在华就医协助三场景）
  - [ADR-0014 行程与操作确认](0014-journey-and-trip-ops.md)（显式确认写入与回执不明对账语义）
  - [docs/privacy/outbound-dataflow.md](../privacy/outbound-dataflow.md)（出境数据流登记）
  - [docs/privacy/pipia-service-request.md](../privacy/pipia-service-request.md)（真人服务与高敏信息 PIPIA）

---

## 1. 背景与目标

到构建 106，Go2China（App 品牌 G2C，Bundle ID `space.go2china.app`，App Store 开发者主体为 **广州创竞科技有限公司**）已完成 Lio Harness 2.0 对话与记忆底座、Trips / Toolkit / Me 完整前端，以及香港线上生产与 `jtadmin` 工作台 2.0。

V1 阶段所有酒店、景点、交通、eSIM、购物能力仍以信息型指引或无分佣外部跳转为主。为让 G2C 在 V2 真正具备端到端商业履约与可持续变现能力，同时守住「中立可信、不踩监管/支付红线、不被客服与退款压垮」的工程边界，本 ADR 确立 G2C V2 商业化（`commerce`）的 **五层接入架构、多主体资金分工、三本账对账模型、商业伦理红线与分阶段落地顺序**。

---

## 2. JT 已确认的核心决定（2026-12-24）

1. **App Store 主体现状锁定**：`space.go2china.app` 开发者账号与 ICP 备案（`粤ICP备2026210160号-2A`）维持在 **广州创竞科技有限公司** 名下；Apple IAP 订阅收入继续归属该主体，不因引入第三方外部交易而迁移或混账。
2. **多主体国际战略（同步注册香港公司）**：
   - **广州创竞科技有限公司（`CN_GZ`）**：负责国内合规与 App 主体运营、在华本地人民币消费收款（面向已绑定外卡的支付宝/微信用户）、国内平台与本地直签商户（携程玩乐、同程、美团、抖音、顺丰月结、直签体验与餐饮商户、企业信用 API），并严格通过持牌支付机构服务商分账防止“二清”；
   - **香港有限公司（`HK`，同步注册中）**：作为 **国际商业与跨境收单主平台**，负责境外外卡/Apple Pay 收单（Stripe HK / Airwallex HK）、国际供应商签约与美元/港币佣金结算（Nuitée Connect / LiteAPI、eSIM Access / Airalo / Alphacomm、Klook、Trip.com 国际、Travelpayouts、Cover Genius XCover、SafetyWing、Wise、Duffel 等），规避美国州级 Seller of Travel 及美国州销售税复杂度；
   - **美国新墨西哥 LLC（`US_NM`，现有主体）**：作为过渡期沙盒/开发者申请与特定美区合作备选主体；不用于直接代收美国居民远期机票/酒店本金（规避加州 CST / 佛州 SOT）。
   - **主体间关系**：广州创竞科技与香港公司（及美国 LLC）之间必须签署正式书面《关联公司平台运营、品牌授权与跨境技术服务协议》，并在每一笔交易结账前向旅客明示实际卖家与收款主体。
3. **订阅暂不变动（HOLD）**：`ADR-0006` 的 Free / Plus / Guardian 会员档位、定价与人工打包权益 **本次保持冻结不改**，待 JT 后续单独确认后再修订。
4. **购物与医疗两条业务底线**：
   - **购物（Shop with Lio）**：首期维持「拍图比价、同款识别、礼物建议」**默认零佣金**，作为信任锚点；商业化仅限：顺丰国际寄回国、满足“承诺送达早于退房”硬校验的精选送酒店伴手礼、以及试点城市体验预约（裁缝/配镜/汉服等）。
   - **在华就医协助**：**只向用户收取陪诊、翻译、预约代办服务费（按次，App 外支付）**，**严禁收取公立医院任何形式的推荐费/返佣**，严禁做疾病诊断、用药建议或疗效宣传；药名中英对照库必须经执业药师书面复核后方可开启，未复核前强制 `fail-closed`。
5. **官方独家场馆红线**：故宫博物院、国家博物馆、天安门、陕西历史博物馆等官方明文禁止第三方代理的场馆，严守 `officialOnly` 白名单，**绝不提供任何“代抢票”收费服务**，只提供官方放票提醒、护照预约分步指引、入口导航、无票替代行程与明确标示“不含门票”的合法讲解服务。
6. **分阶段落地顺序**：严格按 **阶段 0（主体/银行/商务实证）→ P0（eSIM + 全站现有外链挂分佣 + L0 免费信任基建）→ P1（酒店 L2 + 接机 + 顺丰行李直送）→ P2–P3（试点城直签核销券/体验订金 + 寄回国 + 保险 + 商务与陪诊）** 推进，所有能力默认关闭，经独立开关灰度放行。

---

## 3. 五层实现深度架构（L0 → L4）

每个服务项在注册表中必须显式声明其当前所处的实现层级，严禁展示超出当前实际签约权限的购买动作：

| 层级 | 定义 | 账单收款方（MoR） | G2C 收入与责任 | 典型适用服务 |
|---|---|---|---|---|
| **L0 免费信任基建** | App 内原生工具、官方规则与出示卡 | 无 | $0 直接收入；零资金风险；建立中立信任与获客漏斗 | 支付体检、停留期倒计时、防骗预警、故宫等官方放票提醒、11% 离境退税计算、拍图比价、机场行李/地铁寄存官方指引、P0 急救 |
| **L1 受控联盟深链** | App 内比较与选品 → `SFSafariViewController` 内嵌完成 | 外部平台 | CPS 佣金（带匿名 `sub_id` 归因，无 PII）；零资金冻结与零客服风险 | 国际/国内机票（Trip.com）、中国高铁（Trip.com / 12Go）、长尾酒店、初期门票（Travelpayouts：Klook/Trip.com/Viator）、Wise 换汇、美团/抖音导购、Bounce 寄存 |
| **L2 站内不跳转 · 供应商做 MoR（优先甜区）** | App 内选品 + 供应商托管支付 SDK/组件结账 | **供应商** | 允许加价或分成（定期打款至 HK/US/CN 同名户）；**免自建高风险收单与远期保证金风险** | **涉外酒店（主攻 Nuitée Connect / LiteAPI Payment SDK）**、托管版 eSIM（若 Alphacomm 谈成）、供应商托管玩乐体验 |
| **L3 站内不跳转 · G2C 自收单转售** | App 内 Apple Pay/外卡（`HK`/`US_NM`）或支付宝/微信（`CN_GZ`） | **G2C 对应主体** | 净差价（15%–45%）；G2C 承担退款、拒付、预存与一线响应 | **仅限短周期履约（秒级～48h）高毛利标品**：eSIM（eSIM Access / Airalo 双备 + 机型锁网前置防呆 + iOS 17.4 一键安装）、**顺丰行李酒店↔机场/跨城直送 & 寄回国**、经压测过关的接机/保险/贵宾厅 |
| **L4 独门护城河（按次真人 + 试点直签）** | App 内下单/预约 + 运营台履约或商户零安装网页核销 | L4a 会员走 **IAP**（待确认）；L4b/c 走 **App 外支付（3.1.3(e)）+ 持牌分账** | 按次服务费或 15%–40% 抽佣/订金留存 | **L4b**：广州中英商务陪同（`SERVICE-REQUEST@1`）、医院陪诊、企业信用英文背调；<br>**L4c**：试点城直签 20–30 家标杆店（双语餐券、24h 裁缝、30min 配镜、汉服写真、中式推拿；先到店付优惠码，再上支付宝/微信持牌服务商分账） |

---

## 4. 不可妥协的商业伦理、隐私与合规硬约束

1. **排序中立铁律（Zero Commission Bias）**：
   - Lio 推荐与排序算法 **严禁使用佣金率、加价幅度或合作状态作为排序加权特征**；
   - 当免费官方渠道更适合旅客（如价格更低、更可靠、无代理溢价）时，Lio 必须优先推荐官方渠道；
   - 所有包含商业分佣、加价或直签合作的商品卡片，必须显著展示「合作 / Partner」披露、实际卖家名称、报价时间与总价构成（含税费与另付项）。
2. **Apple 3.1.3(e) 与 IAP 严格隔离**：
   - App 内纯数字订阅权益（Plus / Guardian）只走 **Apple IAP（3.1.1）**；
   - 线下现实世界商品与服务（酒店、接机、门票、eSIM 流量服务、顺丰行李/寄件、餐饮/体验核销券、具名到场线下真人陪同/陪诊）走 **App 外支付（3.1.3(e)：Apple Pay / 外卡 / 支付宝 / 微信）**；
   - 两套收款界面与账单彻底分开，绝不把 AI 会员权益捆绑进外部支付，也不在外部支付中夹带数字解锁。Apple Pay 弹窗严格遵循 3.1.6 明示商户/中介关系。
3. **显式确认与防“无证打包”**：
   - 支付、收费改签、取消订单、向供应商提交护照号或联系方式，必须由用户在看到明确卖家、总价、退改规则后显式确认；报价过期或变动后旧确认自动失效；
   - 在大陆公司取得《旅行社业务经营许可证（国内及入境）》前，**严禁将两项及以上“交通+住宿+游览”组合以单一打包总价出售**；跨主体或跨卖家订单必须拆单展示与分别计价。
4. **防“二清”与防“数据违规出境”**：
   - 大陆直签商户预付消费必须由商家直接收款或通过 **支付宝/微信持牌服务商分账** 结算，G2C 绝不归集多商户资金后自行二次清分；
   - 护照号、出生日期、支付卡号与安全码 **严禁进入大模型上下文、长期记忆、工作台普通日志与 LioLab 评测集**；向境外/境内供应商传输履约必要字段前，必须完成 [docs/privacy/outbound-dataflow.md](../privacy/outbound-dataflow.md) 登记、PIPIA 更新与用户分项单独同意。
5. **Fail-Closed 核实口径**：
   - 酒店“能否接待外宾”、餐厅“清真/素食/无过敏原”、商品“同款比价”、物流“退房前送达”，**只允许标示「已核实（附来源与日期）」或「未知」**，禁止凭猜测或图像相似给出确定承诺。

---

## 5. 技术架构设计（`backend/cj_api/commerce/` + iOS + `jtadmin` + `LioLab`）

### 5.1 后端统一交易与履约模块（全部位于默认关闭特性开关后）

```text
backend/cj_api/commerce/
├── registry.py        # 能力矩阵：(supplier, product, channel, legal_entity) -> 允许动作白名单
├── suppliers/         # 统一适配器：search → quote → hold/prebook → book → status → cancel → refund
│   ├── esim/          #   alphacomm / esim_access / airalo (含机型与锁网前置校验接口)
│   ├── hotels/        #   nuitee_liteapi / tongcheng_hopegoo / tripcom_affiliate
│   ├── activities/    #   ctrip_ttd / klook / nuitee_exp / travelpayouts_affiliate
│   ├── transfers/     #   ctrip_ttd / mozio / klook
│   ├── logistics/     #   sf_express_domestic / sf_international
│   └── vouchers/      #   local_direct (直签券生成、6位核销码、幂等验券与冲正)
├── orders/            # 幂等订单状态机与跨订单关联（Transaction Graph）
├── payments/          # stripe_hk / stripe_us / alipay_cn_split / wechatpay_cn_split / supplier_sdk
├── ledger/            # 三本账模型 + 每日对账任务 + 异常告警
└── disclosure.py      # 统一披露文案、报价过期检查、卖家与退改摘要生成
```

### 5.2 幂等订单状态机与失败恢复（沿用 `ADR-0014`）
- **状态流转**：`QUOTED → PAYMENT_PENDING → PAID → BOOKING → CONFIRMED | UNKNOWN | FAILED → REFUNDING → REFUNDED | PARTIALLY_REFUNDED`
- **硬规则**：
  1. 全链路强制携带 `client_request_id` 幂等键；
  2. **支付成功（`PAID`）绝不等同于预订确认（`CONFIRMED`）**；
  3. 银行 3DS 验证后若创建供应商订单超时（进入 `UNKNOWN`），客户端显示「已收到支付结果，正在核实预订，请勿重复购买」，服务端必须先凭业务号查原单/等 Webhook，**严禁盲目重试导致重复出单**；
  4. 退款核销冲突时，以发行方最终状态为准，争议期间冻结对应佣金结算；
  5. **Look-to-Book 成本护栏**：Lio 工具 `commerce.search_offers` 仅在用户明确城市、日期与人数后触发，禁止在开放闲聊中盲查外部实时库存接口。

### 5.3 三本账数据模型（严格隔离，禁止直接覆盖历史）
1. **`commerce_orders`（旅客订单账）**：`order_id`、`user_id`、`legal_entity`（`CN_GZ`/`HK`/`US_NM`）、`mode`（`L1`–`L4`）、`mor_entity`、`supplier_id`、`supplier_order_id`、`gross_amount`、`currency`、`payment_status`、`fulfillment_status`、`refund_status`、`entitlement_payload`、`trip_id`（关联 Trips 行程）。
2. **`commerce_commission_ledger`（伙伴收益账）**：`entry_id`、`order_id`、`contract_version`、`sub_id`、`eligible_base`、`expected_commission`、`confirmed_commission`、`status`（`estimated`/`locked`/`payable`/`reversed`/`non_withdrawable_credit`）、`adjustment_ref`（冲正只写负分录，永不删改历史）。
3. **`commerce_settlement_batches`（银行实收账）**：`batch_id`、`receiving_entity`、`payout_channel`、`gross_payout`、`fx_rate`、`bank_fee`、`net_received`、`statement_ref`、`reconciled_at`。

### 5.4 客户端、`jtadmin` 与 `LioLab 2.0` 协同
- **iOS 四入口不新增杂货铺首页**：`Ask Lio` 输出结构化交易提议卡（首选 + 有区别备选）；`Trips` 承载行前清单、每日订单卡片与跨单冲突提醒；`Toolkit` 保持原简洁入口；`Me → Travel Wallet & Orders` 统一管理 eSIM（含 `esimsetup.apple.com` 一键安装、余量与续费）、酒店确认单、接机卡、核销码、顺丰单号与售后入口（不因退订会员丢失查单与退款能力）。
- **`jtadmin.go2china.space`**：新增 `/admin/commerce`（订单、三本账差异、上游余额/不可提现额度监控、跨订单异常聚合如“酒店取消但接机仍指向旧酒店”）+ 轻量 `/redeem` 合作商户零安装 6 位码网页核销入口。
- **`LioLab 2.0`**：在确定性沙盒新增交易评测集（跨日留房、同名分店、无 +86 接机、国行无 eSIM 拦截、超时防重下、以及 **高佣金不合适 vs 免费官方更优的中立性反例**）。

---

## 6. 放行验证门禁（必须实证通过，不凭文档推论）

任何渠道从沙盒切生产前，必须逐项记录并打通 6 级证据状态：`官方文档核验 → 商务书面许可 → 沙盒跑通 → 真实外籍身份订单成功（境外 iPhone + 外籍护照 + 境外手机号 + 外卡）→ 真实退款/部分退成功 → 首笔真实佣金/实收到账对账平`。

核心三套真实压测剧本：
1. **上海深夜抵达**：境外 iPhone + 美国手机号 + 外卡，23:30 浦东落地、次日 01:00 到店（测 eSIM 安装、跨日留房、无 +86 联系接机司机、3DS 回跳）。
2. **北京景点临时变更**：外国护照订可分销场次，两人中仅退一人，同时测试故宫正确引导至官方渠道。
3. **广州无本地钱包用券与寄件**：测试餐券适用限制前置披露、到店核销失败兜底退款、以及退房前送达截止时间拦截。

---

## 7. 回滚与风险控制

- 本 ADR 落盘仅新增文档，无运行时改动；
- 未来所有 `commerce` 代码与 UI 入口全部受分层特性开关门控（总开关 + 分品类开关 + 分供应商开关）；任一供应商故障或合规复核未通过时，可即时秒级关闭「新售」，**已成交订单的查单、凭证查看与退款路径必须始终保持可用**。
