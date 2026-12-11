# 统一事实卡（F-1，#2733）

新链路读事实只经过统一事实卡这一个视图。旧数据文件、旧读法和旧链路都不改。卡由 `backend/fact/cj_fact/card_adapters.py` 从下面五种现有数据读出：

- 入境规则：`cj_fact/arrival_rules.v1.json`
- 景点预约：`cj_fact/attraction_booking_rules.v1.json`
- 全国出行：`cj_fact/travel_national.v1.json`
- 广州商务：`cj_fact/business_guangzhou.v1.json`
- 旅客须知：`knowledge/visitor/entries`。服务器读部署副本 `share/g2c/visitor/entries`，没有部署副本时读仓库里的这份。

`knowledge/visitor/entries-v2`、`entries-v3` 只有行程在用，服务器不提供，`names` 和 `places_*` 不是事实结论，这几份都不进事实卡。

## 字段

| 字段 | 含义 | 谁填 | 缺了怎么办 |
|---|---|---|---|
| `key` | 主题键，规则见下节 | 适配器从旧 `id` 和 `topic` 推出；F-8 起可以直接写进数据 | 推不出或不合规时加载失败（`FactFailure`），不会静默跳过 |
| `source_id` | 对应的旧条目，例如 `attraction:beijing.palace-museum`、`arrival:country:CL` | 适配器 | 不可缺 |
| `title` | 卡名（中英） | 数据自带的 title 或 name；旅客须知用 topic 的固定名称 | 不可缺 |
| `conclusion` | 结论（中英） | 入境政策取 `summary`；国家卡由适用政策生成；景点按 `requirement` 套固定句；文本类取 `text_zh/en` | 不可缺 |
| `applies` | 适用条件与要点 | 入境政策：有效期、最长停留；景点：预约窗口、放票时间、闭馆日、护照、`limits` | 空表示数据里没有单列，渲染时不写 |
| `exceptions` | 例外与限制 | 入境 `not_covered`；国家 `visa_required` 对应的固定句；景点 `notes` | 同上 |
| `covers` | 覆盖范围：城市、景点、国家、政策 | 适配器 | 不可缺 |
| `unknown` | 这张卡本该说明、但数据没给的项 | 景点中值为 null 的 `window_days`、`release_time`、`closed_weekdays`，以及 `passport` 不是 `accepted` 的情况；国家卡 `otherwise=check_official` 时的「其他情况」；入境政策的「名单外国家」；文本类只覆盖部分城市时的「其他城市」 | 渲染时逐项写「未知」或「unknown」，不省略 |
| `sources` | 来源：机构、链接、发布日期 | 入境规则自带机构和发布日期；其他数据只有链接 | 机构名缺失时显示主机名，发布日期缺失时写「发布日期未知」。真实值由 F-8 补进数据，适配器不自己编机构名 |
| `official` | 不下结论时留给旅客的官方入口 | 入境：`official_fallback`；景点：`official_channel`；文本类：第一条来源 | 不可缺 |
| `hotline` | 热线 | `entry` 域为 12367，其余为空 | 为空就不写 |
| `verified_on` | 最近核实日期 | 旧 `checked_at` 或 `checked_on` | 不可缺 |
| `verified_by` | 核实人 | `cj_fact/card_reviews.v1.json`（F-8 #2740）：按卡片主题键记“哪条内容线、哪份复核记录”，写成 `内容 A · knowledge/business/reviews/2026-12-07.md`。只有表里的 `verified_on` 和卡片当前的核实日期相同才填 | 为空时不对旅客显示，只供追踪和报表使用 |
| `review_on` | 下次复核日期 | 见「过期两级」 | 不可缺 |
| `hard_deadline` | 硬期限 | 见「过期两级」 | 不可缺 |
| `values` | 机器可读的值，供 F-5 行程可行性检查使用。键名是闭集 `card_keys.VALUE_KEYS`，每个键类型固定：`requirement`、`window_days`、`release_time`（HH:MM）、`closed_weekdays`（1=周一…7=周日，空元组表示没有固定闭馆日）、`passport_accepted`；`opens`、`closes`、`last_entry`、`last_service`（HH:MM）、`min_lead_days`、`visit_minutes`（int）、`walking_load`（low/medium/high）、`stairs`、`outdoor`（bool）预留给 F-8 | 适配器从景点数据取 | 数据里为 null 的值不放进 values，同时列入 `unknown`。景点 `passport` 为 `not_stated` 时也一样：`passport_accepted` 只会是 True 或者不存在，从不写成 False。读值一律用 `card.values_on(card, today)`，过了硬期限返回空，所有值按未知处理 |
| `place_ids` | 这张卡对应地点的高德 id | F-8 补进数据 | 现在为空，F-2 的 `card_for_place` 先按城市加名称或别名匹配 |
| `risk` | 风险等级 | 由主题键第一段（domain）查 `card_keys.RISK` 得出 | 新 domain 必须先在表里定好风险等级，否则加载失败 |

## 主题键

- 格式：`<domain>.<subject>[.<qualifier>]`，共 2 到 4 段。每段匹配 `[a-z0-9][a-z0-9_-]{0,47}`，整个键不超过 120 字符。
- domain 是闭集，每个 domain 对应一个风险等级（`card_keys.RISK`）：
  - high：`entry`、`payment`、`emergency`
  - medium：`attraction`、`booking`、`transport`、`business`
  - low：`internet`、`travel`
- 由旧数据推出，同一份数据每次都得到同一个键：
  - 入境政策：`entry.<kind>.<id 去掉年份和 kind 词>`，例如 `entry.visa_free.unilateral`、`entry.visa_free.uk-canada`、`entry.transit.240h`
  - 入境国家：`entry.country.<小写 ISO 代码>`，例如 `entry.country.cl`
  - 入境卡：`entry.arrival_card`
  - 景点：`attraction.booking.<id 里的点换成连字符>`，例如 `attraction.booking.beijing-palace-museum`
  - 文本类：`<domain>.<topic>.<id 去掉前缀，点换成连字符>`；topic 与 domain 同名时省去 topic，例如 `payment.mainland-payment-options`、`entry.cross_border_rail_immigration.xwk-co-location`
- 每个 topic 只对应一个 domain，对照表是 `card_keys.TOPIC_DOMAIN`。新增 topic 时要先加进这张表。
- 所有卡的键全局唯一，`card_adapters.all_cards` 发现重复会报错。

## 过期两级

`card.state(card, today)` 按北京日历算出三种状态：

| 状态 | 条件 | `card.render` 的输出 |
|---|---|---|
| `current` | today < `review_on` | 结论、适用、例外、未知项、来源，最后一行「核实于 X」 |
| `review_due` | `review_on` ≤ today < `hard_deadline` | 内容同上，最后一行改为「核实于 X，可能已有变化，以官方为准：官方入口」 |
| `expired` | today ≥ `hard_deadline` | 不给结论，只说「这条资料已过复核期限」，并给官方入口和热线 |

两个日期这样定：

- `review_on` 取旧链路停止提供这条的那天，所以在这一天之前，新旧两条链路的行为一致：
  - 入境规则：`checked_at + review_every_days`，整个文件共用一个日期，和 `lio_entry_rules` 的做法相同；
  - 景点预约：`checked_on + review_days`；
  - 文本类：`expires_on`。
- `hard_deadline` = `review_on` + 宽限天数。宽限天数按风险等级定，是 `card_keys.GRACE_DAYS` 里的常量，不做成开关（总控 reminders 418）：
  - high：0 天。入境、支付、紧急这三类过了复核日就不给结论，和旧链路一致；
  - medium：7 天；
  - low：30 天。
- 入境政策另有上限：硬期限不晚于 `valid_until` 的次日。如果 `valid_until` 比复核日还早，复核日也一起提前到这一天。
- 入境国家卡也按政策日期处理：
  - 核实时已经结束的政策不列入，也不生成政策卡，不会导致加载失败；
  - 还没生效的政策照列，并写明「自某日起」；
  - 列入的政策中，最早的结束日次日就是国家卡的复核日和硬期限。
  - 只适用过境政策的国家，保留旧回答里那句「过境政策不能用来判断单纯来华旅游要不要签证」。

## 以后的迁移（不在 F-1）

- F-2：`lookup_fact` 按主题键取卡，在 `lio_harness/facts.py` 里接入。
- F-8：核实人不写进各数据文件，单独记在 `cj_fact/card_reviews.v1.json`，这样不碰各旧模块的 `KEYS` 白名单、c0 里的 `visitor.py` 和 App 的副本。填法：
  - 复核一张卡，先在 `knowledge/<类>/reviews/<复核日>.md` 写逐条依据：标题写明复核线（如“（内容 A）”），正文用反引号写出数据 id。
  - 再在表里加一行或更新一行：`key`（卡片主题键）、`verified_on`（复核日，与数据里的核对日相同）、`by`（内容线名，不写人名或邮箱）、`record`（上面那份记录）。
  - 测试核对：记录存在、文件名就是复核日、标题写的是这条线、正文写了这个 id。复核后数据日期变了而表没跟着改，这张卡就回到“没有核实人”，不会挂着旧的复核记录。
- F-8 改数据内容时补上来源机构和发布日期，以及明确的 `review_on`、`hard_deadline`。各旧模块的 `KEYS` 白名单那时再放行，并逐个确认旧输出不变。数据里写了这些字段，适配器就优先采用。
- `scripts/fact_expiry.py` 以后改为读 `all_cards()`，报告 `review_on` 和 `hard_deadline` 两条线。
