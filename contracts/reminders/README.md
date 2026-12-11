# REMINDER-TRIGGER.1

主动提醒的触发记录（#2663「A 主动提醒与在途」）。方案见 A-1 文档 `docs/plan/build100/proactive-reminders.md`（#2859）第三节。

- 服务端计算：`backend/feasibility/cj_feasibility/reminders.py`，纯函数 `triggers(trip, facts, now, enabled_kinds)`。
  不连数据库、不联网、不调模型。现在算四类：`booking_release`、`closed_day`（A-2 #2846），`last_service`（A-3 #2847，见下文），以及 `weather_alert`（A-4 #2848，预警由调用方先查好再传进来，见下文）。
- 本机计算的类别（免签、车次、该出发了）产出同一种记录，由 A-5、A-6、A-8 落实。
- 读取路由 `GET /v1/trip-reminders` 和服务端开关 `CJ_LIO_TRIP_REMINDERS`：见本目录 `TRIP-REMINDERS.1.md`。
- 卡片文字（A-7 #2851）：`TRIP-REMINDERS.2.md`。同一个路由，请求里带 `version=TRIP-REMINDERS.2&language=zh|en`，每条记录外面多一个 `text`。记录本身仍是 REMINDER-TRIGGER.1。

## 记录

```json
{
  "version": "REMINDER-TRIGGER.1",
  "kind": "booking_release",
  "subject": {"trip_id": "trip-1", "item_id": "f", "key": "beijing.palace-museum"},
  "day": "2026-12-19",
  "fire_at": "2026-12-12T19:50:00+08:00",
  "expires_at": "2026-12-19T23:59:59+08:00",
  "level": "notify",
  "facts": {"visit_day": "2026-12-19", "window_days": 7, "first_day": "2026-12-12", "opens_at": "2026-12-12T20:00:00+08:00"},
  "sources": [{"title": "故宫博物院官方购票", "url": "https://ticket.dpm.org.cn/", "checked_at": "2026-12-07"}],
  "dedupe_key": "booking_release:beijing.palace-museum:2026-12-19",
  "proposal": ["open_official", "set_reminder", "dismiss", "mute_kind"]
}
```

- 时刻一律是北京时间（`+08:00`）。
- `fire_at` 为 null：只出卡，不排本机通知。放票类在提醒时刻已过时如此：`opens_at` 晚于现在，就是「几分钟后放票」；否则就是「已开放预约」。没有放票时刻的规则，`opens_at` 为 null，`first_day` 当天 9:00 以后就算已开放。
- `fire_at` 不为 null 只说明「可以排在这个时刻」，排不排看这一类的档位和旅客的选择（A-8）。`closed_day` 的 `fire_at` 是参观前一天 18:00，只有旅客在卡上点了 `set_reminder` 才排；这个时刻已过，或落在事实的复核到期日当天或之后，则为 null，`proposal` 里也不再有 `set_reminder`。
- `closed_day` 的 `facts.weekday` 按 ISO 计：1 是周一，7 是周日。App 的 `Calendar.weekday` 和 `LioAttractionBookingRule.closedWeekdays` 是 1 = 周日，读的时候要换算。
- `proposal` 里没有 `open_official`：这条事实没有官方页面地址。
- `dedupe_key`：`<kind>:<subject.key>:<day>`，`subject.key` 是数据文件里的原始 id（预约规则 id 或地点库 id）。

## weather_alert（A-4 #2848，2026-12-10 新增）

只新增这一类的说明，记录格式 REMINDER-TRIGGER.1 一个字段都不变。服务端由开关 `CJ_LIO_TRIP_WEATHER_ALERTS` 控制，默认关（见 `TRIP-REMINDERS.1.md` 末尾的「实现状态」）。

```json
{
  "version": "REMINDER-TRIGGER.1",
  "kind": "weather_alert",
  "subject": {"trip_id": "trip-1", "item_id": "item-1", "key": "1003@39.9,116.3"},
  "day": "2026-12-11",
  "fire_at": null,
  "expires_at": "2026-12-11T23:59:59+08:00",
  "level": "ask",
  "facts": {"visit_day": "2026-12-11", "event": "rainstorm", "event_code": "1003", "event_name": "暴雨",
            "color": "yellow", "headline": "北京市气象台发布暴雨黄色预警信号", "alert_id": "202612101000000000000001",
            "issued_at": "2026-12-10T08:00:00+08:00", "expires_at": "2026-12-12T08:00:00+08:00"},
  "sources": [{"title": "北京市气象台", "url": "https://www.qweather.com/", "checked_at": "2026-12-10"}],
  "dedupe_key": "weather_alert:1003@39.9,116.3:2026-12-11",
  "proposal": ["review_change", "dismiss", "mute_kind"]
}
```

- **什么时候有**：今天起 3 天内的行程日，当天条目的地点（按坐标，保留一位小数，约 11 公里）有和风天气给出的官方预警，并且同时满足：
  - 颜色是黄色及以上：`yellow`、`amber`、`orange`、`red`、`purple`、`black`。`blue`、`white`、`gray`、`green` 和没有颜色的都不算。这就是 A-1 留给 A-4 定的「黄色及以上」怎么对应；
  - 类型是方案里的十类之一，按和风的中国事件代码：台风 1001、暴雨 1003、暴雪 1004、寒潮 1005、大风 1006、沙尘暴 1007、高温 1009、雷电 1014、冰雹 1015、大雾 1017、沙尘 1051。其他类型（例如森林火险）不出；
  - 不是取消消息（`messageType` 为 `cancel`），有失效时间，并且在这一天里生效（从开始时刻到失效时刻和这一天有交集），也还没过期。
- **什么时候没有**：普通下雨、降温（没有官方预警，或者只有蓝色预警）；地点没有坐标；查询失败、没有数据，或者服务端本月的和风调用次数到了上限。没数据就不提醒、不猜。
- `fire_at` 一律为 null：天气只出卡，不排本机通知（方案第四节）。`level` 是 `ask`。
- `expires_at`：预警失效时刻和这一天结束时刻里较早的那个。`facts.expires_at` 是预警本身的失效时刻。
- `subject.key`：`<事件代码>@<一位小数坐标>`。同一地点、同一天、同一类预警只出一张卡。
- 以最新的消息为准：先去掉被更新或取消消息点名取代（`supersedes`）的预警，点名了取代对象的取消消息到此用完。然后按发布机构和类型分组，每组只看这一天生效、最新发布的那条：同一机构的同类预警最新是取消或降到蓝色，这一组就不出卡，不会退回去用较早的那条；别的机构的消息不影响这一组。同一类型在各机构剩下的预警里取颜色最高的一条出卡。
- `facts.headline`、`facts.event_name` 是预警原文（中文）。卡片文字由 A-7 按旅客的语言来写；`facts.event` 是固定的英文类型名，本机模板可以直接用。
- `sources`：标题是发布机构（没有就写 QWeather），地址是和风的署名页，`checked_at` 是发布日期。
- `proposal`：`review_change`（把户外项换成室内项的提议）、`dismiss`、`mute_kind`。和风不提供预警原文的官方链接，所以没有 `open_official`。

## last_service（A-3 #2847，2026-12-10 新增）

只新增这一类的说明，记录格式 REMINDER-TRIGGER.1 一个字段都不变。不调用任何外部接口。服务端由开关 `CJ_LIO_TRIP_LAST_SERVICE` 控制，默认关（见 `TRIP-REMINDERS.1.md` 末尾的「实现状态（A-3）」）。

判定直接用 `plan_check` 的末班检查，可行性检查和提醒共用同一个缓冲（`plan_check.RULES.last_service_buffer_minutes`，20 分钟）。

- **公交段从什么时候算**：从前一项的结束时刻出发。前一项跨过午夜、在次日 04:00 以前结束的（例如夜场演出到 00:30），也算当天的段，出发时刻是次日的那个时刻；到次日早上才结束的项目不算。
- **只看哪些段**：已有估算、方式是公共交通（`transit`）的段，在有日期的行程、还没过去的那一天上，而且还没出发。打车、步行的段不出。

有两种记录：

1. **末班未核实**（没有可用的末班事实卡，出发时刻在 22:00 或以后）：

```json
{
  "version": "REMINDER-TRIGGER.1",
  "kind": "last_service",
  "subject": {"trip_id": "trip-1", "item_id": "a", "key": "a>b"},
  "day": "2026-12-14",
  "fire_at": null,
  "expires_at": "2026-12-14T22:30:00+08:00",
  "level": "ask",
  "facts": {"day": "2026-12-14", "line": null, "last_departure": null, "planned_departure": "22:30", "buffer_minutes": 20},
  "sources": [],
  "dedupe_key": "last_service:a>b:2026-12-14:unverified",
  "proposal": ["review_change", "dismiss", "mute_kind"]
}
```

   - 只出卡，不排通知，不写任何末班时刻。卡上只能说「末班时间未核实，请自己确认或改打车」，与 `plan_check` 的 `last_service_unverified` 一致。
   - `subject.key` 是这一段的两项 id，写成 `<前一项>><后一项>`，因为没有数据文件可以引用。`sources` 是空的。
   - **现在事实库里没有任何末班卡（数据源见 #2982），所以服务端只会出这一种。**

2. **赶不上末班**（有可用的末班事实卡，出发时刻加缓冲晚于末班）：`subject.key` 是事实卡的 key；`facts.line` 取卡里的 `line`（没有就是 null）；`last_departure` 是末班时刻；`sources` 是卡的来源。`fire_at` 是当天 16:00，只有旅客在卡上点了 `set_reminder` 才排。这个时刻已过、晚于出发时刻，或落在卡的复核到期日当天或之后，`fire_at` 就为 null，`proposal` 里也不再有 `set_reminder`。

两种记录都满足：
- `expires_at` 是计划的出发时刻；
- `facts.planned_departure` 和 `last_departure` 都是 `HH:MM` 北京时间，跨午夜的不带日期，`day` 是这一段所在的行程日；
- `review_change` 的意思是「看改交通或提早离开的提议」（走 U-4），不代办。

## 共享测试向量

`booking-release-vectors.v1.json`：放票提醒的规则在本机（`LioAttractionReminder.plan`，预约页手选的景点）和服务端（`reminders.booking_plan`，行程里的景点）各有一份实现。两边的测试都跑这份向量，结果必须相同：

- iOS：`ios/Modules/CJShell/Tests/CJLioUserTests/LioAttractionReminderVectorTests.swift`
- 服务端：`backend/feasibility/tests/test_reminders.py`

App 的 `plan` 只在 exact、opens_soon 两种结果里带放票时刻，所以 already_open 的 `opens` 只有服务端比对。

向量里的规则是为用例编的，不引用真实规则表，所以规则表复核改数时不会让向量失效。改规则逻辑时两边一起改，并补向量。

免签停留倒计时（A-5 #2849）的规则也是本机（`LioArrivalRules.evaluate`、`LioReminderPlanner.stayTriggers`，排通知走 `stay` → `stayRequests`）和服务端（`cj_feasibility.visa_stay`）各一份，两边跑同一组向量：

- `visa-stay-vectors.v1.json`：主向量，已冻结，不再改。
- `visa-stay-boundary-vectors.v1.json`：后补的边界（政策生效日、最后有效日当天入境；没有截止日的免签政策照常倒计时），每个边界都有正例和紧挨着的那一天的负例。规则是 v1 的规则加一条测试政策 `p-free-20-open` 和一个测试国家 `XA`（v1 里的 `ZZ` 表示不在规则里的国家，这里不复用），只在向量里，不进线上规则文件。
- iOS：`ios/Modules/CJShell/Tests/CJLioUserTests/LioVisaStayVectorTests.swift`（两份都跑；另核对本机实际排的通知时刻等于记录的 `fire_at`）
- 服务端：`backend/feasibility/tests/test_visa_stay.py`
