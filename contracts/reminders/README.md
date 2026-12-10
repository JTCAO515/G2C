# REMINDER-TRIGGER.1

主动提醒的触发记录（#2663「A 主动提醒与在途」）。方案见 A-1 文档 `docs/plan/build100/proactive-reminders.md`（#2859）第三节。

- 服务端计算：`backend/feasibility/cj_feasibility/reminders.py`，纯函数 `triggers(trip, facts, now, enabled_kinds)`。
  不连数据库、不联网、不调模型。现在算两类：`booking_release`、`closed_day`（A-2 #2846）。
- 本机计算的类别（免签、车次、该出发了）产出同一种记录，由 A-5、A-6、A-8 落实。
- 读取路由 `GET /v1/trip-reminders` 和服务端开关 `CJ_LIO_TRIP_REMINDERS`：见本目录 `TRIP-REMINDERS.1.md`。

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
