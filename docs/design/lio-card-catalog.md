# Lio 卡片目录 v1（cards.1，#2836）

本文规定新链路的回答里可以带哪些原生卡片：每种卡片有哪些字段、哪些必填、取值范围是什么、在 App 里长什么样，以及数据不合格时怎么处理。

- **代码**：`backend/cj_api/lio_harness/cards.py`
- **JSON Schema**：`backend/cj_api/tests/lio_card_catalog.schema.v1.json`。代码放行的卡一定能过 Schema（有测试），Schema 表达不了的规则（字符、遮挡、日期是否真实存在、端口范围）只在代码里查
- **样例**：`backend/cj_api/tests/lio_card_examples.v1.json`，每种卡片都有合格和不合格的例子
- **测试**：`tests/test_lio_harness_cards.py`，保证代码、Schema、样例三处说法一致

## 1. 原则

1. **模型不生成界面。** 用哪张卡、卡上填什么，由代码决定。数据只能来自本轮工具的结果、审核过的数据或固定的表，模型写的链接、坐标、字段一概不用。
2. **先查再发。** 每张卡在出门前都要按本目录检查一遍，不合格就丢掉，而且只丢这一张：回答正文照常给，丢卡的原因记进追踪（`trace.show_dropped`，内容是卡片类型和问题代码）。
3. **能做成卡片的，不写成段落。** 哪些内容必须用卡片表达，由输出契约（#2837，`contracts.py`）决定。
4. **不认识的卡片，App 直接跳过。** 不报错，也不影响同一条回答里的其他内容。

## 2. 全部卡片

本目录收的是走 `Reply.cards` 的卡片。另外有几种卡片不走 `Reply.cards`，各自有契约和检查，也列在下表里，方便统一查找。

| 卡片 | 走哪条路 | 谁来做 | 检查在哪里 | 状态 |
|---|---|---|---|---|
| 询问卡 `ask` | `Reply.cards` | `failure.ask_card`（#2655 保守回答的 ask_card 档） | `cards.py` | 服务端生成，App 通过 `rich.show` 读取 |
| 给司机看 `driver` | `Reply.cards` | 还没有生成方 | `cards.py` | 字段已定。App 现有的 `LioDriverSign` 从工具结果自己生成 |
| 来源卡 `source` | `Reply.cards` | `policy_source.entry_fact`、`with_source`（#2838） | `cards.py` | 仅覆盖入境卡填报渠道与防骗提示，见第 3 节 |
| 步骤卡 `steps` | `Reply.cards` | 还没有生成方（how_to_get_there） | `cards.py` | 字段已定 |
| 当地求助卡 `local_help` | `Reply.cards` | `lio_harness.local_help.show_card`（#2991），只在固定开头那一轮 | `cards.py` | 服务端已生成；App 样式另派，旧 App 跳过 |
| 过敏提议卡 `allergy_offer` | `Reply.cards` | `lio_allergy_offer.offer`（#3326，旅客确认式），开关 `CJ_LIO_HARNESS_ALLERGY_OFFER` | `cards.py` | 服务端待上线；App 选择页另派（Stay 线），旧 App 跳过 |
| 精选推荐卡 `pick_choice` | `Reply.cards` | 还没有生成方（W1-0 合约前置，后续接地点库/核实包；开关预留 `CJ_LIO_HARNESS_PICK_CARD=0` 默认关） | `cards.py` | 字段与校验已定；未改 `turn.py`，不默认吐出；旧 App 跳过 |
| 短句收藏提示卡 `save_phrase_hint` | `Reply.cards` | 还没有生成方（W1-0 合约前置） | `cards.py` | 字段与校验已定；未改 `turn.py`，不默认吐出；旧 App 跳过 |
| 购物核对辅助卡 `shop_assist` | `Reply.cards` | 还没有生成方（W2-1 增量契约） | `cards.py` | 字段与校验已定；禁止 `url` / `is_fake` / `is_scam` / `authenticity` 及欺诈/鉴真绝对化词；旧 App 跳过 |
| 打车、地铁、大交通、汇率 | `rich.cards`（LIO-answer-rich.1） | `cj_message.lio_cards` | 写入时和每次读出时都查（同一模块） | 已上线，开关控制 |
| 地点（正文里可点的地名） | `rich.entities`（LIO-answer-rich.1） | `cj_message.lio_entities` | 同上 | 已上线，开关控制 |
| 出示卡 `LioShowCard` | App 本地 | App 根据旅客档案生成 | App | 已上线 |
| 行程卡 | 行程接口 | 行程服务 | 行程契约 | 已上线 |
| 行程修改卡 | App 本地 | App 根据出行数据生成（`LioTripChange`，P4 #2865） | App | U-4（#2839） |

## 3. 走 `Reply.cards` 的九种卡片

字数按 Unicode 字符计。下表「单行」的意思是：
- 首尾不能有空白，不能为空；可选字段可以不给，但给了就不能是空串；
- 不能有换行、控制字符、零宽字符、双向控制字符；
- 除普通空格外，不能有其他空白分隔符；
- emoji 用到的连接符（ZWJ）和变体选择符允许；tag 字符只允许组成英格兰、苏格兰、威尔士三面旗帜，以免藏进看不见的文字；
- Python 还不认识的新字符（未分配码位）允许，以免新 emoji 把卡丢掉；非字符码位（如 U+FFFE）不允许；
- 至少要有一个看得见的字母、数字、标点或符号。组合符号、Hangul 填充字符、盲文空白、变体选择符等看不见的字符不算数；只有一个比当前 Python 还新的 emoji 的字段也算空（这些字段由代码填写，可以接受）。

### 询问卡 `ask`

请身边的陌生人帮旅客看一下问题。

| 字段 | 必填 | 规则 | 显示 |
|---|---|---|---|
| `zh` | 是 | 单行，≤160 | 大字，给对方读 |
| `gloss` | 是 | 单行，≤320 | 小字，用旅客的语言说明这张卡做什么用；过敏出示卡（#3326）放给店员那句话的英文 |
| `original` | 否 | 只查一条：用 `failure.masked` 再遮一遍，结果必须不变。不限字符，不限长度，可以为空 | 引用框，旅客的原话，按纯文本显示 |

`masked` 会遮掉三类信息：5 位以上的数字串（护照号、订单号等）、邮箱、7 位以上的电话号码。

保守回答选 ask_card 档，就是为了给旅客一张询问卡，所以旅客发的任何消息都不能让询问卡被丢掉。正文（`failure.ASK_LEAD`）不指着卡片说话，只告诉旅客自己可以怎么问身边的人，所以在不显示卡片的旧版 App 上也读得通。`original` 因此只查遮挡，别的都不查；`zh`、`gloss` 由代码从固定表里取，测试逐条核对固定表都能通过。测试还拿各种消息跑 `ask_card`：5 万字的长消息、CRLF 换行、全角空格、NBSP、ZWJ 组合 emoji、tag 旗帜、零宽字符、BOM、未分配码位、全角护照号、双向控制符，全部通过检查。

万一询问卡还是被丢了，正文仍然通顺，只是旅客少了这张卡。处理办法是让 `failure.conservative` 在选 ask_card 档之前先调 `cards.check`，查不过就退到下一档。这一步属于 M4M5 的 failure.py，已转给 M4M5。

### 给司机看 `driver`

| 字段 | 必填 | 规则 | 显示 |
|---|---|---|---|
| `destination_zh` | 是 | 单行，≤40 | 特大字 |
| `address_zh` | 否 | 单行，≤80 | 大字 |
| `landmark` | 否 | 单行，≤40 | 中字 |
| `pickup_note` | 否 | 单行，≤60 | 中字 |

字段就是输出契约里司机的白名单（`contracts.DRIVER_FIELDS`）。#2861 合并后，测试会核对两边完全一样。卡上的内容要过契约里的私人原因检查：`landmark`、`pickup_note` 要查，名称和地址不查。

### 来源卡 `source`

| 字段 | 必填 | 规则 | 显示 |
|---|---|---|---|
| `title` | 是 | 单行，≤80 | 来源名称，按外链样式显示（瓷青色） |
| `url` | 是 | ≤500 | 不直接显示，点击打开 |
| `observed_at` | 是 | `YYYY-MM-DD`，必须是真实存在的日期，年份在 2000–2099 | 「核对于 12月1日」 |
| `publisher` | 是 | 单行，≤60 | 发布机构，如「国家移民管理局」 |
| `published_on` | 是 | 同 `observed_at` | 「发布于 2024年12月17日」 |

**制定契约时**，构建 61 和当时香港所用的源 `64d6a23a` 里没有 `lio_harness` 和 App 卡片解码，主线也还没有来源卡生成方。经停点 6、总控 969 批准，U-3（#2838）在 cards.1 上线前加入 `publisher`、`published_on`，版本号不变。从 rich.2 上线起，再改字段就要升 `cards.2`。两项缺一，`cards.check` 就不放行这张卡。

**当前主线**仅为 `entry-card:0` 的北京市外办英文转载页配卡（#3146、#3193、#3215）。来源记录须与已核实版本一致且在复核期内，正文须匹配同语种的完整摘要或带核对行的规则原文。其他政策回答有普通引用也不代表会出来源卡。

`url` 的要求：
- 只接受 `https://`；
- 主机名必须带点，每一段由字母、数字和中间的横线组成（首尾不能是横线），最后一段只能是字母，不接受裸 IP 和 punycode 顶级域；
- 端口可选：冒号后面必须是 1–5 位 ASCII 数字，范围 1–65535（`https://www.gov.cn:/` 不行）；
- 主机后面要么什么都没有，要么以 `/` 开头（`https://www.gov.cn?x=1` 不行）；
- 不能带用户名或密码，不能有空格。

### 步骤卡 `steps`

| 字段 | 必填 | 规则 | 显示 |
|---|---|---|---|
| `steps` | 是 | 2–6 条，每条单行、≤80 | 编号列表 |
| `destination_zh` | 否 | 单行，≤40 | 卡片标题 |

### 当地求助卡 `local_help`

固定开头那一轮（急症、报警、证件、停留期、危机、火警、强迫购物）把开头用的已审句子和句子里的号码放进一张卡。卡里不写任何新句子。

| 字段 | 必填 | 规则 | 显示 |
|---|---|---|---|
| `channels` | 是 | 1–9 行（固定开头最多 9 句），每行单行 ≤420，必须是已审固定句原文（`local_help.reviewed_lines()`，中英文都算） | 每行一个渠道 |
| `numbers` | 是 | 1–8 行，每行单行 ≤16，只含数字、`+`、`-`；必须恰好是 `channels` 各句里该类别的号码（整号匹配：110 不算在 12110 里），按句子顺序，不重复 | 可点拨打 |

非固定开头的轮次不放这张卡；非急症题不出卡。只在开关 `CJ_LIO_HARNESS_LOCAL_HELP_CARD=1` 且宿主能显示卡片时才放，开关关着时固定轮和以前逐字节一致。检查不过报 `card:not_reviewed:channels`、`card:number_not_in_text:numbers`、`card:duplicate:channels`、`card:duplicate:numbers`。固定开头只剩使领馆那一句、没有号码可拨时不放卡。固定开头里用火警句的轮次（火警目前只是提示，见 #3089）按提示种类一起取句。

### 过敏提议卡 `allergy_offer`

旅客在对话里提到过敏时，回答后面附一张提议卡：「要做一张给店员看的过敏卡吗？」。**卡上没有任何文字**：只有 App 九类食物的 key，标题、按钮、清单名称、给店员看的整句话都由 App 本地生成。旅客在 App 的过敏页里勾选并点确认，才生成给店员看的卡（JT 2026-12-16 批准的模板，填旅客确认过的项），确认结果只存在手机上。服务端不知道旅客确认了什么。

| 字段 | 必填 | 规则 | 显示 |
|---|---|---|---|
| `items` | 是 | **0–9 个**（全目录里只有这一种可以为空：旅客提到了过敏，但没有一类落在九类里）；每个必须是下列 key 之一，不重复，按下列顺序：`peanut` `treeNuts` `shellfish` `fish` `egg` `milk` `wheat` `soy` `sesame` | 过敏页里预先勾上 |

九个 key 对应 App 的 `LioFoodAllergen`（花生、坚果、虾蟹贝类、鱼、鸡蛋、牛奶和奶制品、小麦、大豆和豆制品、芝麻）。麸质、gluten 也读作 `wheat`。key 和接口形状已定，不再改。检查不过报 `card:not_allowed:items`（不在九类里）、`card:duplicate:items`、`card:order:items`、`card:count:items`（多于 9 个）。

只在 `CJ_LIO_HARNESS_ALLERGY_OFFER=1`、宿主能显示卡片、`CJ_LIO_ALLERGY_NO_GUARANTEE=1`，且不是安全开头或拒答轮次时才放。**本段第一次提到过敏，或者这条消息让集合变大时才放；重复、取回（「我不过敏了」）、去掉某一项时不放。** 开着它时 `CJ_LIO_HARNESS_ALLERGY_CARD` 不再自动出卡（两个同开只放提议卡）。放在回答的最后一张；这条回答已经有 4 张卡、已经有同类卡、或已经有 `ask` 卡时不放（没有改上限）。

### 精选推荐卡 `pick_choice`（W1-0 前置契约）

给出一个首选地点、1–2 条结构化理由、一条短板、可选备选与改选条件，以及该地点的核实状态。仍属 `cards.1`，不升 `cards.2`（旧客户端自动跳过未知 `kind`）；`MAX_CARDS = 4` 与 `MAX_EFFECT_BYTES = 8192` 不变。当前无生产端（`produced_by == ''`），不改 `turn.py`，不默认吐出。

| 字段 | 必填 | 规则 | 显示 |
|---|---|---|---|
| `primary_id` | 是 | 单行，≤64，符合地点库 ID 格式 `^pl_[a-z]{2}_[a-z0-9]+(_[a-z0-9]+)*$` | 首选地点（由 App 查 `LioPlaces.v1.json` / 核实包渲染） |
| `primary_reason_keys` | 是 | 1–2 条，不重复，每条单行 ≤80（结构化 key 或审核短句） | 首选理由 |
| `tradeoff` | 是 | 单行，≤80 | 短板 |
| `alt_id` | 否 | 同 `primary_id` 格式；不能与 `primary_id` 相同（`card:duplicate:alt_id`，仅代码校验） | 可选备选地点 |
| `alt_when` | 否 | 单行，≤80；出现时必须同时给出 `alt_id`（缺 `alt_id` 报 `card:missing:alt_id`） | 改选条件 |
| `verified_status` | 是 | 单行，≤16，枚举：`verified` \| `stale` \| `unknown` | 核实状态印章 |

**硬规则**：所有字段（含地点 ID、理由、短板、备选、改选条件及核实标志）**必须由代码侧从地点库 / 核实包填入，严禁模型发明价格、地址或核实标志**。任何额外字段（如 `price`、`address_zh`、`verified`）均被 `additionalProperties: false` 与 `card:unknown_field:*` 拒绝。构造器 `cards.PickChoiceCard` 在实例化时即执行 `cards.check` 校验。

### 短句收藏提示卡 `save_phrase_hint`（W1-0 前置契约）

提供一条结构化双语短句，供前端让旅客确认后存入分账号本机 `My Cards`（点 `Show` 走共用 `LioShowCardSheet`）。仍属 `cards.1`，不升 `cards.2`（旧客户端自动跳过未知 `kind`）；`MAX_CARDS = 4` 与 `MAX_EFFECT_BYTES = 8192` 不变。当前无生产端（`produced_by == ''`），不改 `turn.py`，不默认吐出。

| 字段 | 必填 | 规则 | 显示 |
|---|---|---|---|
| `zh` | 是 | 单行，≤120 | 中文短句 |
| `gloss` | 是 | 单行，≤160 | 旅客语言释义 |
| `phrase_kind` | 是 | 单行，≤16，枚举：`custom_phrase` \| `inquiry` | 收藏分类（因顶层 `kind` 已作卡种判别字段，故子类型字段命名为 `phrase_kind`） |

**硬规则**：
- 旅客须本人确认后才存入分账号本机 `My Cards`，**绝不写入长期记忆**。
- 后续接入 `turn.py` 时，**不与 `ask` 同轮共存**，与 `allergy_offer` 同级按低优先级挂载，严禁越过 `MAX_CARDS = 4`。
- 构造器 `cards.SavePhraseHintCard` 在实例化时即执行 `cards.check` 校验。

### 购物核对辅助卡 `shop_assist`（W2-1 增量契约）

提供中性、可核对的商品规格检查点、中文检索词与店员询价句。仍属 `cards.1`，不升 `cards.2`（旧客户端自动跳过未知 `kind`）；`MAX_CARDS = 4` 与 `MAX_EFFECT_BYTES = 8192` 不变。当前无生产端（`produced_by == ''`），不改 `turn.py`，不默认吐出。

| 字段 | 必填 | 规则 | 显示 |
|---|---|---|---|
| `item_label` | 是 | 单行，≤80；拒绝绝对化欺诈/鉴真词 | 商品标签 |
| `price_verdict_scope` | 是 | 单行，≤16，枚举：`local_only` \| `sample_compared` \| `unverified` | 价格对照范围徽章 |
| `spec_checks` | 是 | 1–5 项数组，每项为 `<key>:<status>`，其中 `<key>` ∈ `brand` \| `model` \| `variant` \| `qty` \| `warranty`，`<status>` ∈ `match` \| `mismatch` \| `unknown`；同一 `<key>` 不得重复（仅代码校验） | 规格核对清单 |
| `barcode` | 否 | 单行，≤32，仅 ASCII 字母与数字 | 扫码条码 |
| `quoted_price_cny` | 否 | 单行，≤16，规范非负十进制字符串（`0`、`12`、`199.5`、`199.50`，禁前导零/负号/币符，最多 2 位小数） | 店内报价（CNY） |
| `search_keywords_zh` | 否 | 1–4 条，不重复，每条单行 ≤40；拒绝绝对化欺诈/鉴真词 | 中文检索关键词 |
| `inquiry_zh` | 否 | 单行，≤120；拒绝绝对化欺诈/鉴真词 | 给店员看的询价句 |

**硬规则**：
- 严禁包含 `url`、`is_fake`、`is_scam`、`authenticity` 等字段（`additionalProperties: false` 与 `card:unknown_field:*`）。
- 报价高于参考样本时仅能展示样本对照范围与规格差异，严禁输出绝对化欺诈/假货/保真/鉴真断言（仅代码校验：`card:forbidden_claim:*`）。
- 构造器 `cards.ShopAssistCard` 在实例化时即执行 `cards.check` 校验。

**版本规则：新增卡种不升版；改已有卡种的字段才升 `cards.2`。** 依据：App 已能跳过不认识的卡种、其他卡照常显示（#2961、#3034，`LioShowCardsWireTests`）。所以 `local_help` 仍是 `cards.1`，旧 App 看不到这张卡，其余不受影响。

**一个例外：`ask.gloss` 的上限从 200 放宽到 320，没有升版（#3326，总控 2026-12-16 批准）。** 理由：这是只放宽、不收紧，以前合格的卡仍然合格；App 不校验 `gloss` 的长度、也不截断，现有客户端照常显示；而升 `cards.2` 会让现有 App 看到不认识的目录版本、一张卡都不显示。其他字段仍按上面的规则。

### 一条回答里的数量

一条回答每种卡最多 1 张，按出现顺序处理，同类的第二张报 `card:duplicate_kind` 被丢掉。总数上限 `MAX_CARDS` 是 4，没有改：`local_help` 只在固定开头那一轮出现，那一轮不出别的卡，所以第五种不会和另外四种同时出现，所以每种一张总能放下，不会因为先后顺序丢掉哪一张；以后加了新种类，要同时定优先级再调上限，超出的报 `card:too_many`。`allergy_offer`（#3326）可以和别的卡同时出现，所以它的优先级是最低：最后一个放，这条回答已经有 4 张卡时直接不放（`turn._with_allergy_offer`），不靠 `keep` 去丢；上限没有改。

### 问题代码

检查出问题时，问题代码写成 `card:<问题>:<字段>` 的形式：

| 问题 | 意思 |
|---|---|
| `missing` | 必填字段缺失；`pick_choice` 带了 `alt_when` 却缺少 `alt_id` |
| `blank` | 为空，或首尾有空白 |
| `too_long` | 超过字数上限 |
| `character` | 有不允许的字符 |
| `type` | 类型不对 |
| `count` | 步骤卡的步骤条数不在 2–6 之间；`local_help` 的 `channels` 不在 1–9、`numbers` 不在 1–8 之间；`allergy_offer` 的 `items` 多于 9 个（它可以是 0 个，别的卡种的列表仍然至少 1 个）；`pick_choice` 的 `primary_reason_keys` 不在 1–2 之间；`shop_assist` 的 `spec_checks` 不在 1–5 之间或 `search_keywords_zh` 不在 1–4 之间 |
| `url` | 链接不合格 |
| `date` | 日期不合格 |
| `unmasked` | 原话里还有没遮掉的敏感信息 |
| `unknown_field` | 有目录里没有的字段 |
| `not_reviewed` | `local_help` 的某一句不是已审固定句原文 |
| `number_not_in_text` | `local_help` 的号码不等于各句里该类别的号码（整号匹配、按句子顺序） |
| `duplicate` | `local_help` 的句子或号码重复（`channels`、`numbers`）；`allergy_offer` 的 `items` 重复；`pick_choice` 的 `primary_reason_keys` 重复或 `alt_id` 与 `primary_id` 相同；`shop_assist` 的 `spec_checks` 键重复或 `search_keywords_zh` 重复 |
| `not_allowed` | `allergy_offer` 的 `items` 里有九个 key 以外的东西（词、别的 key）；`pick_choice` 的 `primary_id`/`alt_id` 不符合 `pl_<cc>_...` 或 `verified_status` 不在枚举内；`save_phrase_hint` 的 `phrase_kind` 不在枚举内；`shop_assist` 的 `price_verdict_scope`、`spec_checks`、`barcode` 或 `quoted_price_cny` 格式不合规 |
| `forbidden_claim` | `shop_assist` 的 `item_label`、`search_keywords_zh` 或 `inquiry_zh` 含绝对化欺诈/鉴真/保真断言词（仅代码校验） |
| `order` | `allergy_offer` 的 `items` 没有按固定顺序 |

另有几个不带字段的代码：`card:unknown_kind`（不认识的卡片类型）、`card:unreadable`（卡片读不出来）、`card:duplicate_kind`、`card:too_many`。

## 4. 服务端怎么接

- `compose.compose(..., show=, trace=)` 先用 `cards.keep(show)` 检查每张卡，合格的放进 `Reply.cards`，丢掉的写进 `trace['show_dropped']`。
- `turn.py` 在普通回答匹配来源卡或保守回答选中询问卡时，将卡片和 `trace` 传给 `compose`。
- 检查只看卡片自身的数据，不看开关，不读数据库。

## 5. 时间线格式（LIO-answer-rich.2）

契约：`contracts/message/LIO-ANSWER-RICH-V2.md`。要点：

- **写入**：宿主在回答的来源之后、文字之前，写一条 `effect_committed`，值是 `cards.effect(reply.cards)`，即 `lio_show:{"cards":[…],"version":"cards.1"}`。没有卡片就不写。
  - 键排序、紧凑分隔、非 ASCII 原样写；可选字段没有值就省掉，不写 `null`。
  - 每个效果最多 8192 字节。唯一没有长度上限的字段是询问卡的 `original`（旅客原话），超出时省掉它，所以效果总能写下。
  - `original` 里的控制字符由 JSON 转义。例如 NUL 写成 `\u0000`，效果文本不含原始 NUL（#3035）。若改用 PG 的 jsonb 存储，仍须先处理它不接受的 `\u0000`。
  - 孤立代理字符没法按 UTF-8 写出：`failure.ask_card` 先把它换成 U+FFFD；仍带着它的卡，在写入和读出时都按 `character` 丢掉。
- **读出**：时间线取最后一条 `lio_show:`，用 `cards.wire(value)` 按本次读出时的目录逐张再查一遍：不合格的单张丢掉，同种第二张和超过上限的丢掉。整段读不出、版本不是 `cards.1`，或者一张都不剩，就不带卡片。
- **给 App**：开启 `answerRich` 时，App 在 `/v2/lio/timeline` 声明 `accepts=LIO-answer-rich.2`。只有状态为 `completed`、正文非空且不带行程卡的回答才可能带 `rich.show`。未声明或声明旧值的请求，返回的行与原版逐字节相同。
- **兼容**：旧服务端对 rich.2 返回 400 时，App 用 `LIO-answer-rich.1` 重读同一页。若再收到 400，改用 `LIO-answer-followups.1`。被拒的声明只在内存中暂停 15 分钟，重启后可重新尝试。

App 这边（UI-1）：
- 每种卡片一个原生视图，复用 R1 组件和 `lioTypeface`；
- 不认识的类型直接忽略；
- 中英文、浅色深色、最大辅助字号下都要有截图。

主线已接通两端（#3034、#3035）。

- **生成**时，只有 `CJ_LIO_HARNESS=1` 且账号在 `CJ_LIO_HARNESS_SUBJECTS_JSON` 指定的范围内，才可能由新链路生成目录卡。
- **读取**已有的 `lio_show:` 时，时间线会检查上述 rich.2 声明、回答条件和全局开关 `CJ_LIO_ANSWER_RICH=on`。通过卡片复检和大小限制后仍有卡片，才返回 `rich.show`。当前这段读取逻辑未另查富文本账号名单。
- **部署**时，rich.2 按契约沿用 rich.1 的账号范围（`CJ_LIO_ANSWER_LAYOUT_SUBJECTS_JSON`）。正式环境未验，仍需核对实际部署范围，并用名单账号触发一次 `ask_card` 保守回答，确认文字和卡片都能看到。

## 6. 验收进度（#2836）

以下按 [#2836 的验收记录](https://github.com/JTCAO515/G2C/issues/2836)列出主线代码和本地验证进度。

- [x] 目录、Schema 和四类正反例已齐（#2876、#3005）；W1-0 增量预留 `pick_choice`、`save_phrase_hint`（仍属 `cards.1`，未改 `turn.py`，无生产端）。
- [ ] W1-0 下游同步（不在本 5 文件合约包写锁内）：`contracts/message/lio-answer-rich-examples.2.json`（及 `LIO-ANSWER-RICH-V2.md` 计数）须补齐两种新卡例以通过 `test_lio_answer_rich_contract.py`；App `LioCatalogCards.swift`（PR-W1-6）须支持解码后方可通过 `LioCatalogCardsTests.everyValidExampleIsDrawn`。
- [ ] W2-1 增量契约：已新增 `shop_assist`（复用 `pick_choice`，不建重复 `pick_comparison`，维持 `cards.1` / `MAX_CARDS = 4` / `MAX_EFFECT_BYTES = 8192`），已同步 `lio-answer-rich-examples.2.json` 与 `LIO-ANSWER-RICH-V2.md`；App 侧解码与视图由 `W2-1-IOS` 承接（在合入前 `LioCatalogCardsTests.everyValidExampleIsDrawn` 会拦截新增样例，`LioCatalogCard.cards` 会按未知 `kind` 优雅跳过）。
- [x] 服务端逐卡校验。11 个好例保留，37 个坏例逐一丢卡、记录原因并保留正文。
- [x] 时间线格式：契约 LIO-answer-rich.2、`cards.effect` / `cards.wire` 和测试（#3005）。
- [x] App 支持 rich.2 声明、解码与旧版回退（`LioShowCardsWireTests`），能跳过未知卡片（#2961、#3034）。四类原生视图的中英、浅深色、常规及最大辅助字号共 [32/32 格已核图](https://github.com/JTCAO515/G2C/issues/2662#issuecomment-7663530748)。#3228 的旧入口截图另计。
- [x] 服务端宿主设置 `shows_cards=True`，写入 `lio_show:`，v2 时间线按声明返回 `rich.show`（#3035，`test_lio_rich_show_row.py`）。
- [ ] 回归集抽查：能做成卡片的内容不再写成段落。[本地抽查](https://github.com/JTCAO515/G2C/issues/2836#issuecomment-7647610317)询问卡 2/2，交通步骤卡 0/3，其中一条文字要素完整。仍缺可信起终点、方向和有效期，以及步骤卡生成、回退与 App 读回证据。
