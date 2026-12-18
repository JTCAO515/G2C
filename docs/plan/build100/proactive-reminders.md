# 主动提醒方案：提醒规则表、计算位置、送达与开关

A-1（[#2845](https://github.com/JTCAO515/G2C/issues/2845)），父票 [#2663](https://github.com/JTCAO515/G2C/issues/2663)「A 主动提醒与在途」。票面写的路径是 `docs/plan/proactive-reminders.md`，现在和构建 100 的其他方案文档一起放在 `docs/plan/build100/` 下。

- A-2 到 A-10 按这份文档实现。子票票面和这份文档不一致的，以这份文档为准；要改规则，先改文档。
- 依据是《入境游 agent harness 重做规划》的「主动提醒：先提议、不代办，触发条件用客观规则」一节（[harness-redo-plan.md](harness-redo-plan.md)）。
- 2026-12-09 已与 origin/main 核对现状，文中现有代码的行为都注了文件名。

## 一、原则

1. **触发全由代码决定。** 发不发、什么时候发，由规则和数据决定。模型只负责把已经触发的提醒写成人话（A-7），不新增事实，不生成待办。这和行程首页待办的现行规则一致：待办「只来自有出处的规则和各工具的本机状态」。
2. **默认先提议、不代办。** 一条提醒最多给出下面五种动作。不自动改行程，不预约，不下单，不替旅客联系任何人。
   - `open_official`：打开官方页面
   - `set_reminder`：到时候用本机通知提醒我
   - `review_change`：看改期或改交通的提议，旅客逐项接受（U-4 [#2839](https://github.com/JTCAO515/G2C/issues/2839)）
   - `dismiss`：知道了
   - `mute_kind`：这类不再提醒
3. **每一类都能关。** 关掉的类，本机不排通知，App 里不出卡，Lio 在对话里也不提。做法是 App 在每次对话请求里带上已关的类别，服务端不把它存成账号设置，只随那条消息保存（见第四节）。
4. **没有数据就不提醒。** 没有事实卡、判定结果是「未核实」、规则过了复核期、接口查不到，都不提醒，也不猜。提醒的触发时间不得晚于规则的复核到期日。

打扰程度沿用规划里的三级：

- **只通知**：例如「明天是免签停留的最后一天」。
- **提问**：例如「后天故宫闭馆，要不要看看改到别的日子？」
- **给方案待确认**：改好的行程以差异的形式呈现，旅客逐项接受。

**时间**：一律用北京时间。服务端的「今天」是北京日期。本机通知的文字只写北京时间，因为文字在排通知时就写好了，旅客的手机换了时区以后，当地时间就会过时。卡片是每次显示时才生成的：手机时区不是北京时间时，卡片同时写出北京时间和手机当地时间（A-7、A-8）。

## 二、提醒规则表

每一类有三档：**关 / 只在 App 里 / App 里 + 本机通知**。「默认」指新账户什么都没设过时的档位。

- 默认档位多数是「只在 App 里」：只在今日页或对话里出一张提议卡。
- 本机通知要等旅客在卡上点「到时候提醒我」（`set_reminder`），或在设置页把这一类调到第三档，才会排上。理由一是先提议，二是系统通知权限应在旅客自己要通知的那一刻才申请。

| 类别 `kind` | 触发条件 | 数据与复核 | 计算位置 | 打扰 | 默认 | 允许的动作 |
|---|---|---|---|---|---|---|
| 预约放票 `booking_release` | 行程第 D 天有一处景点，它的预约规则要求预约（`requirement` 为 `required` 或 `booking_or_on_site`），并且有提前天数 `window_days`。<br>• 有放票时刻：在 D−window 那天的放票时刻前 10 分钟提醒。<br>• 没有放票时刻：在 D−window 那天的 9:00 提醒。<br>• 提醒时刻已过、但还没放票（现有的 `.opensSoon`）：卡片写「几分钟后放票」，不排通知。<br>• 已经放票：卡片写「已开放预约」，不排通知。 | `attraction_booking_rules`：15 条，其中 11 条有 `window_days`，6 条有 `release_time`。复核期 30 天。 | 行程里的景点在服务端算（A-2）；预约页里旅客手选的在本机算（现有 `LioAttractionReminder`）。两边规则一致，见第六节。 | 只通知 | 只在 App 里 | open_official、set_reminder、dismiss、mute_kind |
| 闭馆日 `closed_day` | 行程第 D 天有一处景点，`plan_check._closed` 对它给出 `closed_on_date`（当天按 `closed_weekdays` 闭馆，并且不是法定节假日）。<br>• 算出来就出卡。<br>• 旅客点了 `set_reminder` 时，在 D−1 的 18:00 排一条通知。<br>• `_closed` 给出 `closed_holiday_unverified`（闭馆日恰好是法定节假日，现有假期数据无法判断是否开放；日期超出假期库覆盖的年份时，也会给出这个结果，见 `rich_calendar.statutory_exception`）：按原则 4 不提醒。<br>• 预约规则里的 `open_on_public_holidays` 现在 `_closed` 不读。要不要用它把「未核实」改判为开放，由 A-2 读完规则来源后决定，并写测试。 | 地点库 `ticket.closed_weekdays` 非空的 43 条；预约规则里 `closed_weekdays` 非空的 9 条。 | 服务端（A-2） | 提问 | 只在 App 里 | review_change、set_reminder、open_official、dismiss、mute_kind |
| 末班车 `last_service` | 判定复用 `plan_check._last_service`：当天的公共交通段，出发时刻晚于这条线的末班发车时刻，就是冲突。<br>• A-3 在 `plan_check.Rules` 里加一个缓冲分钟数（起点值 20 分钟），只在这一处定义，提醒和可行性检查共用。<br>• 冲突当天 16:00 可排通知。<br>• 跨午夜的项目现在 `_span` 不检查，A-3 要补上。<br>• 没有末班数据时：只在 App 里对 22:00 以后出发的公共交通段注一句「末班未核实」，不写具体时刻，不排通知。这与 `last_service_unverified` 一致。 | 现在没有数据：41 城的地铁图只有线路拓扑。要等 F-8（[#2740](https://github.com/JTCAO515/G2C/issues/2740)）的末班事实卡，只用官方来源。首批城市：北京、上海、成都、西安（已有预约规则的四城），再加广州、杭州。 | 服务端（A-3） | 提问 | 只在 App 里 | review_change（改打车或提早离开）、set_reminder、dismiss、mute_kind |
| 天气 `weather_alert` | 行程城市在行程第 D 天有官方气象预警（D 在今天起 3 天以内），等级为黄色及以上。<br>• 类型：暴雨、高温、台风、大风、寒潮、暴雪、雷电、冰雹、大雾、沙尘。<br>• 和风返回的级别字段怎么对应黄色及以上，由 A-4 定。<br>• 普通下雨、降温、没有预警，都不提醒（#974）。 | 和风预警接口：预警原文、发布机构、发布时间。每位旅客每个行程日最多查一次，缓存 6 小时。 | 服务端（A-4） | 提问 | 只在 App 里 | review_change（户外项换室内）、open_official（预警原文）、dismiss、mute_kind |
| 免签停留期 `visa_stay` | 见下面「免签」一段。 | `LioArrivalRules.v1.json` 和 `arrival_rules.v1.json`（两份逐字节相同）：3 条政策，65 国，核对于 2026-12-08，30 天复核。以内容 B 的免签条目为准：单方面免签已延期到 2028-12-31。 | 本机（A-5），国籍和入境日不上传 | 只通知；正好多一天时提问 | 只在 App 里 | open_official、set_reminder、dismiss、mute_kind |
| 航班变动 `flight_change` | 默认关。只有旅客同意以后才会自动查询。同意的方式只有两种：在设置页把这一类调到「只在 App 里」或第三档；或者在 R-2a 出行信息卡里同意。卡片上没有「关注这个航班」之类的同意按钮。<br>• 起飞前 24 小时内，打开 App 或今日页时查一次，两次至少隔 2 小时，每个航班最多查 6 次。<br>• 延误 30 分钟以上、取消、起飞时间改动 30 分钟以上，就提醒。<br>• 查询失败或超配额：不提醒，也不报错。 | 飞常准 `getFlightStatus`。每个账户每天 50 次，与机票查询共用，命中缓存也计数。服务端的 `flights_enabled` 没打开时，这个路由返回 `403 not_enabled`。<br>号码来源：现在只有落地模式里的入境航班号 `arrivalNumber`。 | 本机发起，经服务端转发给飞常准（见第四节「隐私」） | 只通知 | 关 | set_reminder（调整「该出发了」）、open_official（航司或机场）、dismiss、mute_kind |
| 车次核对 `train_check` | 旅客保存了车次号：出发前一天 18:00 提醒「去 12306 核对车次」。不显示任何状态。 | 没有车次状态的数据源（`LioTrainLookup` 只校验车次号）。号码来源同航班。 | 本机（A-6） | 只通知 | 关 | open_official（12306）、dismiss、mute_kind |
| 该出发了 `leave` | 行程里有开始时间的一项，开始前 30、60 或 90 分钟提醒（默认 60）。只排今天起 7 天内的。 | 本机的 `LioTravelProfile.stops` | 本机（现有，#1790） | 只通知 | 关（现有默认） | dismiss、mute_kind |

### 免签（`visa_stay`）

算错日子的后果最重。A-5 用 Opus high 审。下面的判定沿用现有的 `LioArrivalRules.evaluate` 和 `LioReminderPlanner.stay`，A-5 不放宽。

**1. 判为免签或过境免签**（`visaFree` 或 `transit`）

- 计数：入境当天算第 1 天。最后合法日 = 入境日 + `max_stay_days` − 1。
- 提醒时间：最后合法日的前 3 天和前 1 天，各 9:00 一次。
- 只在同时满足下面三条时提醒：
  - 那一天不早于入境日；
  - 不晚于计划最后一天；
  - 不晚于规则复核到期日。
- 计划最后一天 = 入境日 + 旅客填的停留天数 `stayDays` − 1，与现有代码一致。
- 行程里最后一项的日期如果晚于这一天，另出一张卡：「行程天数和你填的停留天数不一致，请核对」。这张卡归在 `visa_stay` 下：去重键变体为 `mismatch`；`facts` 为 arrival_day、planned_last_day、trip_last_day；允许的动作为 dismiss、mute_kind；不排通知。

**2. 正好多一天**（`checkOfficial(.stayAtLimit)`）

- 现有规则的口径是：按我们的算法，计划正好比免签天数多一天。有的官方公告从入境次日 0 时起算，所以可能仍然合规，我们不替旅客下结论。
- 处理：出一张提问卡，说「按我们的算法多出一天，请以官方口径核对」。不报剩余天数，不排通知。
- 去重键变体为 `limit`。
- 现有的判定结果只带原因、不带政策，所以填不出 `policy_id` 和 `max_days`。A-5 要扩展这个判定结果，让它带上政策。

**3. 多出两天以上，或规则判为需要签证**

- 落地模式已经会说明要办签证或「请核对官方」，这里不再出免签倒计时。

**4. 两个口径，A-5 先按官方原文定，写进测试向量**

- 入境当天算不算第 1 天：现有代码按「算」处理。用 `stayAtLimit` 兜住差一天的情况。
- 240 小时过境：按小时算还是按天算。#2849 票面写了「按小时」，那是待核实的方向；现有代码把它当作 10 天。另外，过境免签有停留区域的限制，现有规则数据里没有。
- 在这两点定下来、并且补上区域数据之前，过境免签只在 App 里出卡，卡上写明「过境免签有停留区域限制，以官方为准」，不排本机通知。

**5. 复核到期当天算不算过期，两边口径不同**

- 放票：`date >= due` 就算过期。
- 免签：`day <= reviewDay` 仍提醒。
- A-5 统一成一种，两边测试向量都用它。如果要改现有测试的断言，先报停点。

## 三、触发记录的统一格式

A-2 到 A-6 产出同一种记录，只放结构化事实。A-7 只拿这份记录来写人话。

```json
{
  "version": "REMINDER-TRIGGER.1",
  "kind": "booking_release",
  "subject": {"trip_id": "...", "item_id": "...", "key": "beijing.palace-museum"},
  "day": "2026-12-20",
  "fire_at": "2026-12-13T19:50:00+08:00",
  "expires_at": "2026-12-20T23:59:59+08:00",
  "level": "notify",
  "facts": {"visit_day": "2026-12-20", "window_days": 7, "first_day": "2026-12-13", "opens_at": "2026-12-13T20:00:00+08:00"},
  "sources": [{"title": "...", "url": "https://...", "checked_at": "2026-12-01"}],
  "dedupe_key": "booking_release:beijing.palace-museum:2026-12-20",
  "proposal": ["open_official", "set_reminder", "dismiss", "mute_kind"]
}
```

字段说明：

| 字段 | 含义 |
|---|---|
| `subject.key` | 数据文件里的原始 id，不做任何改写。预约规则用规则 id（例如 `beijing.palace-museum`），地点用地点库 id，航班用航班号加日期。 |
| `fire_at` | 本机通知的时刻。为 null 时只出卡，不排通知。 |
| `expires_at` | 过了这个时刻，卡片和通知都撤掉。 |
| `level` | 打扰级别：`notify` 只通知，`ask` 提问，`propose` 给方案待确认。 |
| `facts` | 只能用该类别自己的字段（见下表）。不放自由文本，不放旅客原话。 |
| `sources` | 每条事实的来源。没有来源的事实不进记录。 |
| `dedupe_key` | 格式为 `<kind>:<subject.key>:<day>`。一类在同一天有多条时，再加 `:<variant>`，例如免签写 `visa_stay:<policy_id>:<last_allowed_day>:3`。服务端和本机对同一件事必须算出同一个键。 |
| `proposal` | 第一节五种动作的子集，并且不能超出第二节规则表里这一类允许的范围。 |

各类别的 `facts` 字段：

| kind | facts |
|---|---|
| booking_release | visit_day, window_days, first_day, opens_at（可空） |
| closed_day | visit_day, weekday |
| last_service | day, line, last_departure, planned_departure, buffer_minutes |
| weather_alert | day, city, alert_type, alert_level, sender, issued_at |
| visa_stay | policy_id, kind（visa_free 或 transit）, max_days, arrival_day, last_allowed_day, planned_last_day, days_left；变体 `limit` 不带 last_allowed_day 和 days_left；变体 `mismatch` 见第二节 |
| flight_change | flight_number, scheduled_departure, new_departure（可空）, status, delay_minutes |
| train_check | train_number, departure_day |
| leave | item_name, starts_at, lead_minutes |

## 四、计算位置、刷新与隐私

### 计算位置

- **服务端**：只依赖公开事实和服务端行程的提醒，在服务端用纯函数计算。
  - 函数是 `triggers(trip, facts, now, enabled_kinds) -> [Trigger]`，不连数据库、不联网、不调模型。`now` 要带时区，按北京时间取「今天」（#2866）。
  - 模块放在 `backend/feasibility/cj_feasibility/reminders.py`，与 `plan_check` 同一个包，直接复用它的判定。
- **本机**：依赖本机私密信息的提醒在本机计算。私密信息包括国籍、入境日、停留天数、航班号或车次号。
- 只有经旅客在出行信息卡里同意（R-2a [#2669](https://github.com/JTCAO515/G2C/issues/2669)）并上传之后，才可以改到服务端计算。

### 读取路由与服务端开关（A-2 一并做）

- 路由：`GET /v1/trip-reminders?trip_id=…&kinds=…`，只能本人登录后读。`kinds` 是本机开着的类别，用逗号分隔写成一个参数。契约见 `contracts/reminders/TRIP-REMINDERS.1.md`。
- 服务端开关：`CJ_LIO_TRIP_REMINDERS`，默认关，已登记进 `LIO_SWITCHES`。
- 服务端不保存账号级的类别设置。对话请求带上已关的类别，随那条消息保存，作答时用它来不提这些类（A-7、A-8；契约 `contracts/message/LIO-MUTED-REMINDERS-V1.md`）。

### 第一版送达：本机通知，加上打开 App 时刷新

**什么时候刷新**：App 启动、回到前台、打开今日页、改了行程之后，各取一次服务端的触发记录，最多每 30 分钟一次（改行程不受这个限制）。取回后与本机算的记录合并、去重，再出卡、排通知。

**刷新结果怎么对账**：

- 卡片：新结果里没有的 `dedupe_key`，卡片就撤掉。
- 本机通知：
  - App 按账户另记一张表，记下「按服务端记录排的通知 ID」以及对应的 `dedupe_key`。
  - 对账只撤这张表里的、并且新结果里已经没有的。
  - 旅客在预约页亲手设的放票提醒（#1588）不在表里，所以不受刷新影响。
  - 同一个 ID 如果既是旅客手设的、又是服务端算的，按旅客手设的处理，不撤。
- 刷新失败时（例如没网），已排的通知保留到 `expires_at`，不撤也不新增。

**通知弹出时不会重新核对**：本机通知只能在事先排好的时刻弹出，弹出那一刻不会再查一次。通知文字要写明「按你上次打开 App 时的行程」。

**天气和航班只出卡**：这两类变化是事后才发生的，第一版只出卡、不排通知，旅客要打开 App 才看得到。要做到「不打开 App 也能收到」，需要远程推送或后台刷新，这单列 A-11（[#2855](https://github.com/JTCAO515/G2C/issues/2855)）。JT 12-09 决定：构建 100 不做，留到构建 200 再定。

**文字**：本机通知的文字一律用固定模板，不经过模型，没网也能用。今日页和对话里的卡片用 A-7 让模型写的版本，校验不过就退回同一份模板。

### 隐私

- 国籍、入境日、停留天数：只存在本机，不上传。
- 航班号或车次号：只存在本机。旅客同意关注某个航班后，查询时航班号随那一次请求经服务端转发给飞常准。服务端这边：
  - 不落库：计数表只存日期、账户哈希和路由；
  - 不进访问日志：访问日志不记请求体；
  - 但有一个 60 秒的内存缓存，键里含航班号（`variflight_tools.py`）。
  - 这些情况要写进隐私说明，由 A-6 核对，并写进 A-8 的同意文案。

## 五、本机通知的上限、ID 与去重

**上限**：系统给每个 App 最多保留 64 条待发的本机通知。按下表分配，合计 59 条，留 5 条余量。

| 类别 | 上限 | 说明 |
|---|---|---|
| visa_stay | 2 | 前 3 天、前 1 天 |
| closed_day | 6 | 只排今天起 7 天内的 |
| last_service | 7 | 每天最多一条，只排今天起 7 天内的 |
| booking_release | 20 | 含预约页手选的和行程里的，按触发时刻由近到远取 |
| train_check | 4 | |
| leave | 20 | 现有上限 |

总数超出时：

- 先按这个顺序保留：免签 > 闭馆日 > 末班车 > 放票 > 车次 > 该出发了；
- 同一类里，先保留触发时刻早的；
- #1922 以前留下的、没有账户段的旧放票通知也算在放票名额里。删除账户时清不掉它们，A-8 要处理。

**通知 ID**：

- 现有两种 ID 原样保留，所以服务端和本机对同一景点、同一天会得到同一个 ID，不会重复弹，也不需要迁移：
  - 放票：`g2c.attraction.<账户段>.<规则 id>.<日期>`（现有，不加类别）；
  - 该出发了和免签：现有的 `go-`、`stay-` 前缀。
- 新类别在同一个账户前缀下用新前缀：`closed-`、`last-`、`train-`。删除账户时，现有的 `LioAttractionReminderPurge` 会一并删掉它们。
- A-8 要把这三个前缀加进 `LioReminderPlanner.owns`，但必须在合并排程之后再加。原因：`LioReminderSync.apply` 会删掉 `owns` 认得、但这次要排的列表里没有的通知。如果先改 `owns`，而要排的列表里还只有 leave 和 stay，每次同步都会把这三类新通知删掉。
- 天气和航班不排通知，所以没有 ID。

**去重**：同一个 `dedupe_key` 只出一张卡、只排一条通知。

**清除**：注销或删除账户时全部清除。这是 #1790 的验收项，由 A-8 承接。

## 六、与现有实现的关系

| 现有 | 处理 |
|---|---|
| `LioAttractionReminder`（#1588，景点放票，已上线） | 保留，继续负责预约页里旅客手选的景点。A-2 在服务端用 Python 实现同一条规则，负责行程里的景点。两边共用一份 JSON 测试向量（规则、参观日、当前时刻、期望结果），各自的测试都跑它。 |
| `LioReminderPlanner.leaveRequests`、`stayRequests`（#1790，`G2C_REMINDERS_ENABLED` 默认关） | 留在本机。A-5 给免签补共享测试向量和边界。A-8 把它们和放票并进一个统一排程（按第五节分配），设置页也合成一个。 |
| `LioRemindersView` 的两个开关 | 由 A-8 的统一设置页取代，每类三档，旧选项迁移：已开的 `leave` 改为第三档；已开的 `stay` 只对免签（visa_free）改为第三档，过境仍是「只在 App 里」（见第二节）。现有代码只在显示提醒设置页时才重算，A-8 改为按第四节的时机重算。 |
| `plan_check`（F5-a，没接进产品） | 闭馆日复用 `_closed`，末班复用 `_last_service`，不另写一套。 |
| #1790 的验收（本机通知按时触发、注销后清除） | 由 A-8（[#2852](https://github.com/JTCAO515/G2C/issues/2852)）承接。 |
| #1592（行程、路书、Lio 回答里挂预约入口） | 不受影响。行程里的放票卡点开后就是这个入口。 |

## 七、开关与停点

- **App 开关**：沿用 `G2C_REMINDERS_ENABLED`。要不要进 `release.on`，由总控单独决定，本线不顺手改。
- **服务端开关**：A-2 新登记一个，默认关。
- **配额**：
  - 天气每账户每天 200 次，航班每账户每天 50 次，这是本仓库设的上限。
  - 供应商那边的套餐额度和费用，A-4、A-6 开工前要先报总控，内容包括：按总控给的旅客量算出的每天调用量，以及要不要升级套餐。
  - 新增费用超过 ¥100 的，由 JT 决定。
- **数据**：末班数据如果要用付费来源，属于新供应商或新费用，由 JT 批准。
- **推送**：JT 12-09 决定，构建 100 不做远程推送和后台刷新（A-11 移到构建 200）。所有类别都按「本机通知 + 打开 App 时刷新」来做。
- **权限**：只申请本机通知权限，不申请远程推送权限，也不申请位置权限。离线地图如果要用定位，先报停点。

## 八、子票与本表的对应

| 子票 | 对应本表的部分 |
|---|---|
| A-2 [#2846](https://github.com/JTCAO515/G2C/issues/2846) | booking_release、closed_day；触发记录格式；`cj_feasibility/reminders.py`；读取路由与服务端开关；放票的共享测试向量 |
| A-3 [#2847](https://github.com/JTCAO515/G2C/issues/2847) | last_service；`Rules` 里的缓冲；跨午夜 |
| A-4 [#2848](https://github.com/JTCAO515/G2C/issues/2848) | weather_alert（开工前报费用） |
| A-5 [#2849](https://github.com/JTCAO515/G2C/issues/2849) | visa_stay 和第二节「免签」一段（Opus high 审） |
| A-6 [#2850](https://github.com/JTCAO515/G2C/issues/2850) | flight_change、train_check；号码来源与同意（开工前报费用） |
| A-7 [#2851](https://github.com/JTCAO515/G2C/issues/2851) | 卡片和通知的文字：模型版和模板，北京时间加当地时间 |
| A-8 [#2852](https://github.com/JTCAO515/G2C/issues/2852) | 提议卡；统一设置页（每类三档）；第四节的刷新与对账；第五节的上限、ID、去重；注销清除；旧选项迁移 |
| A-9 [#2853](https://github.com/JTCAO515/G2C/issues/2853)、A-10 [#2854](https://github.com/JTCAO515/G2C/issues/2854) | 出示卡联动、离线（不在本表） |
| A-11 [#2855](https://github.com/JTCAO515/G2C/issues/2855) | 远程推送与后台刷新（JT 12-09 定：移到构建 200） |
