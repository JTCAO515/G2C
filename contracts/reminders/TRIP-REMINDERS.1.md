# TRIP-REMINDERS.1

读取一条已保存行程的服务端提醒触发记录（A-2 #2846）。App 端的使用方是 A-8（#2852）的提醒设置和统一排程，以及 A-7（#2851）的提议卡。

实现：`backend/trip/cj_trip/local_reminder_read.py`。触发记录由 `cj_feasibility.reminders.triggers` 计算，格式见本目录 `README.md`（REMINDER-TRIGGER.1）。

## 请求

```
GET /v1/trip-reminders?trip_id=<trip_id>&kinds=<kind>,<kind>
Authorization: Bearer <token>
```

- **只能本人读**：与 `GET /v7/trip-structured` 走同一个边界，读的是令牌本人的行程。
  - 行程不是本人的、不存在，或已删除，返回 200，`trip_version` 为 null，`triggers` 为空。不区分这几种情况，防止借此探测别人的行程。
- **查询参数恰好两个，各出现一次**：`trip_id` 和 `kinds`。缺参数、参数重复、多出参数，都返回 400 `INVALID_INPUT`，这时不会去读行程。
- **`kinds`**：用逗号分隔，不能重复参数。
  - 每一项必须是这 8 个类别之一：`visa_stay`、`closed_day`、`last_service`、`booking_release`、`train_check`、`leave`、`weather_alert`、`flight_change`。
  - 不能为空，不能有重复项，不能有空项（比如末尾多一个逗号）。
  - 只传本机开着的类别，也就是档位不是 off 的。所有类别都关着时，不要发请求。
  - 服务端现在只算 `booking_release` 和 `closed_day`。其他类别可以照传，不会出错，也不会返回记录。

## 应答

```json
{
  "version": "TRIP-REMINDERS.1",
  "request_id": "…",
  "trip_id": "trip-1",
  "trip_version": 3,
  "triggers": [ REMINDER-TRIGGER.1, … ]
}
```

- `trip_version`：算这批记录时用的行程版本。App 拿它和本机缓存的版本比对，不一致就再取一次。
- `triggers`：已按日期、类别顺序、事实 id 排好，并按 `dedupe_key` 去过重。只有行程内容是 `structured.3` 或 `structured.4` 才会算；`structured.3` 的条目没有类别和地点，所以返回空。
- 响应头带 `Cache-Control: no-store` 和 `X-Request-ID`。

## 错误

| 状态 | `error.code` | 含义 | App 怎么办 |
|---|---|---|---|
| 404 | `NOT_FOUND` | 服务端开关关着。对 GET 来说，和请求一个没有注册的路径得到的应答完全一样（其他方法不论开关都是 405） | 当作「服务端没有提醒」，只用本机算的；不要提示错误 |
| 401 | `ACCESS_DENIED` | 没有 `Authorization` 头，或者不是一个格式正确的 `Bearer` 令牌 | 照常走登录流程 |
| 400 | `INVALID_INPUT` | 查询参数不合规定 | 不要重试，这是 App 的问题 |
| 503 | `TRIP_UNAVAILABLE` | 见下 | `retry_safe_read`：稍后再取；这一次沿用上次的结果 |

503 包括这几种情况，和 `GET /v7/trip-structured` 一样，不分开报，以免泄漏账户状态：
- 令牌格式正确，但无效、过期或已被撤销；
- 账户不在演示名单里；
- 应答编码之后才发现令牌已被撤销（整页扣下）；
- 应答超过大小上限；
- 规则读不出、数据库不可用等依赖故障。

所以 App 不能用 503 判断「该重新登录了」，登录状态以别的接口的 401 为准。

## 服务端开关

- `CJ_LIO_TRIP_REMINDERS`，在 api 读取，每次请求都会重新读，属于热开关。
- 只有值恰好是 `1` 才开。没设、设成 `0` 或其他任何值都是关，关着时返回上表的 404。
- 已登记进 `deploy/hk/configuration.py` 的 `LIO_SWITCHES`，只是登记，没有写入任何环境文件。
- 路由只对演示账户（`demo_subjects`）注册，和 Lio 的行程读取一致。

## 事实来源

- **预约规则**：用的是服务端打包的 `backend/fact/cj_fact/attraction_booking_rules.v1.json`，复核期 30 天。
- **匹配**：按条目地点的中文名、再按英文名或别名精确匹配，和 App 的 `LioAttractionBookingRule.match` 一样。条目的自由文字不读。
- **可用的值**：放票类用规则的预约要求、提前天数、放票时刻；闭馆类用规则的 `closed_weekdays`，换算成 ISO 星期。规则没写闭馆日，就不出闭馆提醒。
- **`sources`**：只列规则自己的来源。来源地址正是官方购票渠道的，标题用渠道名；其余来源的标题用域名。
- **地点库的闭馆日暂不使用**：地点库的记录没有复核期，提醒不能引用不会过期的事实。

## 版本

只新增版本，不改已冻结的版本。字段的加减、含义的变化，都要另开一个 `TRIP-REMINDERS.2`。

## 实现状态（2026-12-10，A-4 #2848）

本节只追加说明，以上内容不变（总控 reminders 860）。请求、应答和记录格式都没有改。

- 服务端开始计算 `weather_alert`，这是上文 8 个类别之一。记录的写法见 `README.md` 的「weather_alert」一节。上文说「服务端现在只算 `booking_release` 和 `closed_day`」，自本节起还要加上开关打开时的 `weather_alert`。
- 开关是 `CJ_LIO_TRIP_WEATHER_ALERTS`，在 api 读取，每次请求都重新读，是热开关；只有值恰好是 `1` 才开。默认关，已登记进 `LIO_SWITCHES`，没有写入任何环境文件。关着时 `kinds` 里有 `weather_alert` 也照常应答，只是没有这一类的记录。等 App 确认能显示、能关掉这一类、本机文案齐了以后才开（#2852）。
- 开关打开、`kinds` 里有 `weather_alert`、香港的天气中转也已配置时，服务端会：
  - 在本人的边界内读出行程地点；
  - 在数据库事务外查和风预警，只发送一位小数坐标，不带账户和行程；
  - 再读一次行程作答。两次读到的行程版本不同，这一次就没有预警记录。
- 费用：和风预警的查询结果按地点缓存 6 小时，所有账户共用；查询失败缓存 5 分钟。全服务的和风调用（天气中转和提醒加在一起）每个北京自然月最多 40000 次，到上限就不再查（没有记录），并记一行审计。
- 预警查询失败或没有数据时，照常应答 200，只是没有这一类的记录，不报错。

## 实现状态（2026-12-10，A-3 #2847）

本节只追加说明，以上内容不变（同 A-4 的做法，总控 reminders 860 和 957）。请求、应答和记录格式都没有改。

- 服务端开始计算 `last_service`，这是上文 8 个类别之一。记录的写法见 `README.md` 的「last_service」一节。
- 开关是 `CJ_LIO_TRIP_LAST_SERVICE`：在 api 读取，每次请求都重新读，是热开关；只有值恰好是 `1` 才开。默认关，已登记进 `LIO_SWITCHES`，没有写入任何环境文件。
- 开关关着时，`kinds` 里有 `last_service` 也照常应答，只是没有这一类的记录。等 App 能显示、能单独关掉这一类以后才开（#2852，总控 reminders 961）。
- 不调用外部接口。开关打开、`kinds` 里带了 `last_service` 才会算。
- 现在事实库里没有末班卡，所以只会出「末班未核实」这一种记录（`dedupe_key` 以 `:unverified` 结尾）：没有任何末班时刻，也不排通知。
