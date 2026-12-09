# 主动提醒方案：提醒规则表、计算位置、送达与开关

A-1（[#2845](https://github.com/JTCAO515/G2C/issues/2845)），父票 [#2663](https://github.com/JTCAO515/G2C/issues/2663)「A 主动提醒与在途」。A-2 到 A-10 按这份表实现；要改表，先改这份文档。依据是《入境游 agent harness 重做规划》的「主动提醒：先提议、不代办，触发条件用客观规则」一节（[harness-redo-plan.md](harness-redo-plan.md)）。2026-12-09 与 origin/main 对过现状。

## 一、四条原则

1. **触发全由代码决定。** 提醒发不发、什么时候发，由规则和数据决定。模型只把已经触发的提醒写成人话（A-7），不新增事实，也不生成待办。行程首页的待办「只来自有出处的规则和各工具的本机状态」，这条现行规则保留。
2. **默认先提议、不代办。** 一条提醒最多给出下面五种动作，不自动改行程、不预约、不下单、不替旅客联系任何人：
   - `open_official`：打开官方页面
   - `set_reminder`：到时候用本机通知提醒我
   - `review_change`：看改期或改交通的提议，旅客逐项接受（U-4 [#2839](https://github.com/JTCAO515/G2C/issues/2839)）
   - `dismiss`：知道了
   - `mute_kind`：这类不再提醒
3. **每一类都能关。** 关掉的类，本机不排通知，App 里不显示卡，Lio 在对话里也不提。
4. **没有数据就不提醒。** 没有事实卡、规则过了复核期、接口查不到，这三种情况都不提醒，也不猜。规则快过期时，提醒的触发时间不能晚于复核到期日。

打扰程度分三级，沿用规划里的三级：

- **只通知**：例如「明天是免签停留的最后一天」。
- **提问**：例如「后天故宫闭馆，要不要看看改到别的日子？」。
- **给方案待确认**：改好的行程以差异的形式呈现，旅客逐项接受。

## 二、提醒规则表

时间一律用北京时间。「默认」指一个新账户、对这一类什么都没设过时的状态。设置分三档：**关 / 只在 App 里 / App 里 + 本机通知**。默认停在「只在 App 里」，也就是只在今日页或对话里出一张提议卡。本机通知要旅客在卡上点了「到时候提醒我」，或在设置页打开，才会排上。这样做的原因：一是按「先提议」的原则，二是请求系统通知权限应该发生在旅客自己要通知的那一刻。

| 类别 `kind` | 触发条件 | 数据与复核 | 计算位置 | 送达 | 打扰 | 默认 | 允许的动作 |
|---|---|---|---|---|---|---|---|
| 预约放票 `booking_release` | 行程第 D 天有一处景点，它的预约规则要求预约（必须预约，或预约与现场二选一），并且有提前天数 `window_days`。<br>有放票时刻：在 D−window 那天的放票时刻前 10 分钟提醒。<br>没有放票时刻：在 D−window 那天 9:00 提醒。<br>放票时刻已过：卡片写「已开放预约」，不排通知。 | `attraction_booking_rules`，共 15 条：11 条有提前天数，6 条有放票时刻。复核期 30 天。 | 行程里的景点在服务端计算（A-2）。预约页里旅客手选的，在本机计算（现有的 `LioAttractionReminder`）。两边规则必须一致，见第六节。 | 提议卡；同意后排本机通知 | 只通知 | App 里 | open_official、set_reminder、dismiss、mute_kind |
| 闭馆日 `closed_day` | 行程第 D 天有一处景点，D 是它的闭馆日：按 `closed_weekdays` 算出闭馆，并且没有被节假日例外改成开放；或者节假日例外本身规定当天闭馆。<br>算出来就出提议卡；如果到 D−1 的 18:00 冲突还在，再排一次本机通知。 | 地点库的 `ticket.closed_weekdays`（43 条）、预约规则里的 `closed_weekdays`（15 条），节假日例外用 `cj_trip.rich_calendar`。判定复用 `plan_check._closed`。 | 服务端（A-2） | 提议卡；同意后排本机通知 | 提问 | App 里 | review_change、open_official、dismiss、mute_kind |
| 末班车 `last_service` | 当天最后一项的结束时间，加上回住处的公共交通时间（行程的 `legs`，或路线工具的结果），晚于末班时间减 20 分钟：当天 16:00 提醒。<br>没有末班数据时：只在 App 里对 22:00 以后出发的公共交通段注一句「末班未核实」，不写具体时刻，不排通知。这与 `plan_check` 的 `last_service_unverified` 一致。 | 现在没有数据（41 城的地铁图只有线路拓扑），要等 F-8（[#2740](https://github.com/JTCAO515/G2C/issues/2740)）的末班事实卡。只用官方来源。 | 服务端（A-3） | 提议卡；同意后排本机通知 | 提问 | App 里 | review_change（改打车或提早离开）、dismiss、mute_kind |
| 天气 `weather_alert` | 行程城市在行程第 D 天（只看今天起 3 天以内）有官方气象预警，等级为黄色及以上（与和风返回的级别字段怎么对应，由 A-4 定），类型包括暴雨、高温、台风、大风、寒潮、暴雪、雷电、冰雹、大雾、沙尘。<br>普通下雨、降温、没有预警，都不提醒。这条原则来自 #974。 | 和风天气预警接口：预警原文、发布机构、发布时间。每位旅客每个行程日最多查一次，缓存 6 小时。 | 服务端（A-4） | 只出提议卡，第一版不排本机通知（见第四节） | 提问 | App 里 | review_change（户外项换室内）、open_official（预警原文）、dismiss、mute_kind |
| 免签停留期 `visa_stay` | 落地模式的规则把这趟行程判为免签或过境免签。<br>最后合法日的前 3 天和前 1 天，各在 9:00 提醒一次。只有这两天落在入境日与计划最后一天之间、并且没过规则复核期，才提醒。<br>计划最后一天晚于最后合法日时：马上出一张提议卡，说明「计划停留超出免签天数」。 | `LioArrivalRules.v1.json` 与 `arrival_rules.v1.json`（两份内容一致）：3 条政策，65 国，核对于 2026-12-08，30 天复核。另以内容 B 的免签条目为准，单方面免签已延期到 2028-12-31。 | 本机（A-5），因为国籍和入境日不上传 | 提议卡；同意后排本机通知 | 只通知；超期的提问 | App 里 | open_official、set_reminder、review_change（超期时）、dismiss、mute_kind |
| 航班变动 `flight_change` | 旅客保存的航班在起飞前 24 小时内，打开 App 或今日页时查一次状态；与上次查询至少隔 30 分钟。<br>出现以下变化就提醒：延误 30 分钟以上、取消、起飞时间改动 30 分钟以上。<br>查询失败或超出配额：不提醒，也不向旅客报错。 | 飞常准 `getFlightStatus`，每个账户每天 50 次。只用一次性查询，供应商的关注、订阅接口禁用。 | 本机发起查询，经服务端转发；航班号只随这一次请求走，服务端不落库、不进日志（A-6 要核） | 只出提议卡 | 只通知 | App 里 | set_reminder（调整「该出发了」）、open_official（航司或机场）、dismiss、mute_kind |
| 车次核对 `train_check` | 旅客保存了车次号：出发前一天 18:00 提醒「去 12306 核对车次」。不显示任何状态。 | 没有车次状态的数据源（`LioTrainLookup` 只校验车次号）。 | 本机（A-6） | 本机通知（要旅客打开） | 只通知 | 关 | open_official（12306）、dismiss、mute_kind |
| 该出发了 `leave` | 行程里有开始时间的一项，在开始前 30、60 或 90 分钟提醒，默认 60 分钟。只排今天起 7 天内的。 | 本机保存的行程（`LioTravelProfile.stops`） | 本机（现有，#1790） | 本机通知 | 只通知 | 关（现有默认） | dismiss、mute_kind |

三类各说明一下：

- **闭馆日**：F-5 在旅客接受行程之前就会把闭馆冲突拦下来。这里补的是两种情况：行程是早先定的；或者规则后来改了。
- **免签停留期**：算错日子的后果最重。A-5 要用 Opus high 审，并且先解决两个口径问题：
  1. 入境当天算不算第 1 天。现有代码按「算第 1 天」处理。
  2. 240 小时过境是按小时算，还是按天算。现有代码把它当作 10 天。
  两点都要写进 A-5 的测试向量，并标出官方原文。在这两点解决之前，过境免签只做「只在 App 里」，不排本机通知。
- **该出发了**、**车次核对**：默认关，因为这两类最容易打扰。

## 三、触发记录的统一格式

A-2 到 A-6 产出的都是同一种记录，只放结构化事实；A-7 只拿这份记录写人话。

```json
{
  "version": "REMINDER-TRIGGER.1",
  "kind": "booking_release",
  "subject": {"trip_id": "...", "item_id": "...", "place_key": "attraction.booking.beijing-palace-museum"},
  "day": "2026-12-20",
  "fire_at": "2026-12-13T19:50:00+08:00",
  "expires_at": "2026-12-20T23:59:59+08:00",
  "level": "notify",
  "facts": {"opens_at": "2026-12-13T20:00:00+08:00", "window_days": 7, "visit_day": "2026-12-20"},
  "sources": [{"title": "故宫博物院官方购票须知", "url": "https://...", "checked_at": "2026-12-01"}],
  "dedupe_key": "booking_release:beijing-palace-museum:2026-12-20",
  "proposal": ["open_official", "set_reminder", "dismiss", "mute_kind"]
}
```

| 字段 | 含义 |
|---|---|
| `fire_at` | 本机通知的时刻。为 null 表示只出卡，不排通知。 |
| `expires_at` | 过了这个时刻，卡片和通知都撤掉。 |
| `level` | 打扰级别：`notify`（只通知）、`ask`（提问）、`propose`（给方案待确认）。 |
| `facts` | 各类别只能有自己的字段，见下表。不放自由文本，不放旅客原话。 |
| `sources` | 来源。没有来源的事实不进记录。 |
| `dedupe_key` | 去重键：`<kind>:<地点或航班键>:<日期>`。服务端和本机对同一件事必须算出同一个键。 |
| `proposal` | 只能是第一节列出的五种动作的子集，并且不能超出第二节表里这一类允许的范围。 |

各类别的 `facts` 字段：

| kind | 字段 |
|---|---|
| booking_release | visit_day、window_days、opens_at（可空）、first_day |
| closed_day | visit_day、weekday、reason（`weekly` 或 `holiday`）、holiday_name（可空） |
| last_service | day、line、last_departure、planned_departure、buffer_minutes |
| weather_alert | day、city、alert_type、alert_level、sender、issued_at |
| visa_stay | policy_id、max_days、arrival_day、last_allowed_day、planned_last_day、days_left |
| flight_change | flight_number、scheduled_departure、new_departure（可空）、status、delay_minutes |
| train_check | train_number、departure_day |
| leave | item_name、starts_at、lead_minutes |

## 四、计算位置与送达

**计算位置的原则**：只依赖公开事实和服务端行程的，放在服务端，用纯函数计算：输入行程、事实、今天、开着的类别，输出触发记录，不连数据库、不联网、不调模型。依赖本机私密信息的，在本机计算：国籍、入境日、停留天数、航班号或车次号。私密信息只有经旅客在出行信息卡里同意（R-2a [#2669](https://github.com/JTCAO515/G2C/issues/2669)）后才上传，上传以后才能改到服务端计算。

**第一版的送达方式：本机通知，加上打开 App 时刷新。**

- App 在启动、回到前台、打开今日页时取一次服务端的触发记录，最多每 30 分钟一次。请求里带上本机开着的类别，服务端不保存这个设置。然后与本机算出的记录合并、去重，出卡、排通知。
- 读取路由和服务端开关（新开关默认关，登记进 `LIO_SWITCHES`）放进 A-2 的范围。
- 本机通知只能在事先算好的时刻弹出，跟不上事后才发生的变化。所以天气预警和航班变动在第一版里只出卡、不排通知：旅客要打开 App 才看得到。要做到「不打开 App 也能收到」，需要远程推送或后台刷新，这单列在 A-11（[#2855](https://github.com/JTCAO515/G2C/issues/2855)），等 JT 决定。
- 本机通知的文字一律用固定模板，不经过模型，没网也能用。今日页和对话里的卡片用 A-7 由模型写的版本，校验不过就退回同一份模板。

## 五、本机通知的上限与去重

系统给每个 App 最多保留 64 条待发的本机通知。按下面的上限分配，合计 59 条，留 5 条余量：

| 类别 | 上限 | 说明 |
|---|---|---|
| visa_stay | 2 | 前 3 天、前 1 天 |
| closed_day | 6 | 只排 7 天内的 |
| last_service | 7 | 每天最多一条，只排 7 天内的 |
| booking_release | 20 | 放票可能在很多天以后，按触发时间由近到远取 |
| train_check | 4 | |
| leave | 20 | 现有上限 |

总数超出时，按这个顺序先保留：免签 > 闭馆日 > 末班车 > 放票 > 车次 > 该出发了。同一类里先保留触发时间早的。

- **去重**：同一个 `dedupe_key` 只排一条，服务端和本机算出同一件事时只留一份。
- **通知 ID**：沿用现有前缀 `g2c.attraction.<账户段>.`，再接 `<kind>-...`。这样删除账户时，现有的清除步骤（`LioAttractionReminderPurge`）会一并删掉，别的账户看不到也删不掉。
- **注销或删除账户时全部清除**：这是 #1790 的验收项，由 A-8 承接。

## 六、与现有实现的关系

| 现有 | 处理 |
|---|---|
| `LioAttractionReminder`（#1588，景点放票，已上线） | 保留，继续负责预约页里旅客手选的景点。A-2 在服务端用 Python 实现同一条规则，处理行程里的景点。两边共用一份 JSON 测试向量（规则、参观日、当前时刻、期望结果），各自的测试都跑它，保证同一条规则、同一天算出的时刻相同。 |
| `LioReminderPlanner.leaveRequests` / `stayRequests`（#1790，`G2C_REMINDERS_ENABLED` 默认关） | 留在本机。A-5 给免签补共享测试向量和边界。A-8 把它与放票提醒并进一个统一的排程（第五节的分配），设置页也合成一个。 |
| `LioRemindersView` 的两个开关 | 由 A-8 的统一设置页取代：每类三档，旧选项迁移过去（leave、stay 已开的，变为「App 里 + 本机通知」）。 |
| `plan_check`（F5-a，没接进产品） | A-2 的闭馆日复用 `_closed`，A-3 的末班复用 `_last_service`，不另写一套判定。 |
| #1790 的验收（本机通知按时触发、注销后清除） | 由 A-8（[#2852](https://github.com/JTCAO515/G2C/issues/2852)）承接。 |
| #1592（行程、路书、Lio 回答里挂预约入口） | 不受影响。行程里的放票提议卡点开以后，就是这个入口。 |

## 七、开关与停点

- **App 开关**：沿用 `G2C_REMINDERS_ENABLED`。它要不要进 `release.on`，由总控单独决定，本线不顺手改。
- **服务端开关**：A-2 新登记一个，默认关。
- **配额**：
  - 天气（每个账户每天 200 次）和航班（每个账户每天 50 次），是本仓库自己设的每账户上限。
  - 供应商那一侧的套餐额度和费用，A-4、A-6 开工前要先报总控：按预估的旅客量算出每天调用量，以及要不要升级套餐。
  - 新增费用超过 ¥100 的，由 JT 决定。
- **数据**：末班数据如果要用付费来源，属于新供应商或新费用，由 JT 批准。
- **推送**：远程推送和后台刷新（A-11），由 JT 决定。决定之前，以上各类都按「本机通知 + 打开 App 时刷新」来做。
- **权限**：只申请本机通知权限，不申请远程推送权限，也不申请位置权限。离线地图如果要用定位，先报停点。

## 八、子票与本表的对应

| 子票 | 本表里的部分 |
|---|---|
| A-2 [#2846](https://github.com/JTCAO515/G2C/issues/2846) | booking_release、closed_day；触发记录格式；读取路由与服务端开关 |
| A-3 [#2847](https://github.com/JTCAO515/G2C/issues/2847) | last_service |
| A-4 [#2848](https://github.com/JTCAO515/G2C/issues/2848) | weather_alert |
| A-5 [#2849](https://github.com/JTCAO515/G2C/issues/2849) | visa_stay（Opus high 审） |
| A-6 [#2850](https://github.com/JTCAO515/G2C/issues/2850) | flight_change、train_check |
| A-7 [#2851](https://github.com/JTCAO515/G2C/issues/2851) | 卡片和通知的文字：模型版与模板 |
| A-8 [#2852](https://github.com/JTCAO515/G2C/issues/2852) | 提议卡、统一设置页（每类三档）、第五节的排程与上限、注销清除 |
| A-9 [#2853](https://github.com/JTCAO515/G2C/issues/2853)、A-10 [#2854](https://github.com/JTCAO515/G2C/issues/2854) | 出示卡联动、离线（不在本表，按各自的票做） |
| A-11 [#2855](https://github.com/JTCAO515/G2C/issues/2855) | 远程推送与后台刷新（等 JT） |
