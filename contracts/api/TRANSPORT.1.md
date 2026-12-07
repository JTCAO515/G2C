# TRANSPORT.1 · 城际交通

`POST /v1/tools/transport/search`，供「工具 → 城际交通」比较两座城市之间的火车和飞机（[#1517](https://github.com/JTCAO515/G2C/issues/1517)）。只读：不下单、不付款，订票在 12306 或 Trip.com 完成。使用现有 App Bearer 和内部测试名单（G2C@01–99）。香港默认关闭，有 Bearer 格式的请求返回 `403 not_enabled`。请求体上限 4 KiB，响应带 `Cache-Control: no-store`。客户端用现有 `X-Request-ID` 关联请求。授权见 `docs/authorizations/M4.md` 条目 11、12④、14（JT 2026-11-25，[#1518](https://github.com/JTCAO515/G2C/issues/1518)）。

## 请求

```json
{"version": "TRANSPORT.1", "origin": "shanghai", "destination": "beijing", "date": "2026-12-03", "modes": ["rail", "flight"], "depart_period": "evening"}
```

- `origin`、`destination`：城市 id，取值为 `beijing`、`shanghai`、`guangzhou`、`shenzhen`、`chengdu`、`chongqing`、`xian`、`hangzhou`、`nanjing`、`wuhan`、`guilin`、`kunming`（与 App 的城市表一致），两者必须不同。
- `date`：`YYYY-MM-DD`，Asia/Shanghai 的今天到 60 天后。
- `modes`：`rail`、`flight` 中的一到两个，不重复。大巴没有接口，App 只给静态指引。
- `depart_period`（可选，[#1657](https://github.com/JTCAO515/G2C/issues/1657)）：火车按哪个出发时段查，`morning`、`midday`、`evening`，分别对应高德 `time` 参数 08:00、13:00、18:00；不传等于 `morning`。只影响火车，机票和 `links` 不变。换时段就是重新发一次请求，仍然只调一次高德、计一次火车额度。
  - 兼容：在 #1657 之前的服务端版本（含可能的回滚目标）不认识这个字段，带上它会整次 `400 invalid_request`。客户端选早上时不要带这个字段；选中午、晚上收到 `400` 时，按「暂时只能查早上」处理，不要当成请求写错。
  - 服务端内部：API 和 worker 切换不同步的短时间里（新 API、旧 worker），中午、晚上的请求整次仍是 `200`，但 `rail.status = unavailable`；早上不受影响。发布时先换 worker 再换 API 可避开。
- 未知字段、其他取值一律 `400 invalid_request`，并且不调用任何供应商。

## 响应

```json
{
  "version": "TRANSPORT.1",
  "date": "2026-12-03",
  "depart_period": "evening",
  "origin": {"id": "shanghai", "name_zh": "上海", "name_en": "Shanghai"},
  "destination": {"id": "beijing", "name_zh": "北京", "name_en": "Beijing"},
  "rail": {"status": "ok", "source": "AMap", "items": [
    {"number": "G2", "depart_station": {"name_zh": "上海虹桥站", "name_en": "Shanghai Hongqiao Railway Station"},
     "arrive_station": {"name_zh": "北京南站", "name_en": "Beijing South Railway Station"},
     "depart_time": "08:00", "arrive_time": "12:28", "duration_min": 268, "next_day": false,
     "seats": [{"class_zh": "二等座", "class_en": "Second class", "price_cny_minor": 62600}],
     "availability": null}],
    "availability_note_zh": "余票以 12306 为准", "availability_note_en": "Seats left: check on 12306"},
  "flight": {"status": "ok", "source": "VariFlight", "items": [
    {"number": "MU5101", "carrier": {"name_zh": "东方航空", "name_en": "China Eastern"},
     "depart_airport": {"iata": "SHA", "name_zh": "上海虹桥国际机场", "name_en": "Shanghai Hongqiao International Airport"},
     "arrive_airport": {"iata": "PEK", "name_zh": "北京首都国际机场", "name_en": "Beijing Capital International Airport"},
     "depart_time": "07:30", "arrive_time": "09:40", "duration_min": 130, "next_day": false}],
    "price_note_zh": "价格随时变动，以订票页为准", "price_note_en": "Prices change often; check when booking"},
  "links": [
    {"mode": "rail", "provider": "12306", "url": "https://www.12306.cn/en/index.html"},
    {"mode": "rail", "provider": "trip.com", "url": "https://www.trip.com/trains/china/route/shanghai-to-beijing/"},
    {"mode": "flight", "provider": "trip.com", "url": "https://www.trip.com/flights/showfarefirst?dcity=sha&acity=bjs&ddate=2026-12-03&triptype=ow&class=y&quantity=1"}]
}
```

- `depart_period` 回显本次实际查询用的时段（没传就是 `morning`），客户端可以据此丢弃用户已经换了时段之后才回来的旧结果。
- 只返回请求了的方式。每种方式各自带 `status`：`ok`（有结果）、`empty`（供应商没有结果）、`unavailable`（供应商出错、超时、限流或结果无法校验）、`not_enabled`（这种方式没有配置，或因出现扣费已停用）、`quota_exceeded`（这种方式的额度用完）。某一方式失败不影响另一方式，整次请求仍返回 200。
- 火车：最多 20 条，按出发时间排序，同一车次同一出发时间只保留一条。站名缺「站」时补上；英文站名只在城市表里有时给出。`seats` 每个席别一项，取该席别最低价，按价格从低到高排列，价格大于 0、不超过 100000 元、最多两位小数。席别只认 9 类：商务座、特等座、一等座、二等座、软卧、硬卧、软座、硬座、无座。高德给的是中文名（如「火车二等座」「火车硬卧下铺」），去掉「火车」前缀，上中下铺合并进软卧或硬卧；12306 字母代码 `9`、`P`、`M`、`O`、`4`、`3`、`1` 也认。「不分仓位级别」和其他名称丢弃，不猜（#1521 冒烟）。`availability` 恒为 `null`：本接口不提供余票，客户端必须显示「余票以 12306 为准」。高德只返回所给时间（`depart_period` 对应的 08:00、13:00 或 18:00）附近的少量方案，客户端不得把列表称为全天时刻表。
- 机票：每次搜索调用一次飞常准 `getFlightList`，`dep` 和 `arr` 分别是两城的机场代码，用逗号连接（每边最多 3 个，取自城市表），合并后最多 20 条，按出发时间排序；同一起降机场与时刻的代码共享航班只保留执飞航班；只保留请求当天出发、时间可解析的航班。机场中英名取城市表。`carrier.name_en` 只取纯 ASCII 文字；飞常准给了中文航司名、没有可用英文名，且航班号是两位航司代码开头时，按这两位查静态表补英文名（同 FLIGHTS.1，#1657）。暂不返回价格。
- `links` 是公开订票页面。Trip.com 联盟凭据交接后（#1368），服务端可把 Trip.com 链接换成服务端交接链接；联盟 ID 只在服务端，客户端按 #225 显示推广披露。
- `next_day` 为 `true` 表示到达时间是次日；跨越多日的车次按时刻差计算，可能少算整天。

## 额度与停用

Asia/Shanghai 每日按账号计数，鉴权和请求校验通过后、调用供应商前持久预留：

| 计数 | 上限 | 用尽时 |
|---|---|---|
| 路由 `/v1/tools/transport/search` | 每人每天 50 次 | 整次请求 `429 quota_exceeded` |
| 火车（worker 预算 `amap-transit.1`，按 request_id 计） | 每人每天 30 次；所有账号合计 1500 次，登记在与附近、酒店共用高德现金（合计 ¥500）的服务表 | `rail.status = quota_exceeded` |
| 机票（与 `FLIGHTS.1` 路由共用同一计数） | 每人每天 50 次（两处合计） | `flight.status = quota_exceeded` |

火车经 API 进程之外的私有 worker 中转：API 把调用者自己的 Bearer 和一次性 request_id 转给 worker，worker 重新鉴权、按人计数、记高德现金账本后调用高德公交路径规划（`/v3/direction/transit/integrated`，跨城）一次，只发送两城市中心坐标、中文城市名、日期和时段对应的固定时刻。高德 Key 只在 worker，API 进程没有。每次机票查询调用飞常准一次 `getFlightList`（计入 `variflight:dispatch`），只发送机场代码和日期。服务端只允许调用 `getFlightList` 和 `getFlightStatus` 这两个只读工具，飞常准的下单、支付、关注航班等工具一律在发出请求前拒绝。不发送账号、手机号或其他身份信息。飞常准返回需要付费（HTTP 402 或 RPC 402）时，与航班插件共用的停用标记立即生效，两处都停止调用飞常准，直到人工确认后移除；此时 `flight.status = not_enabled`。供应商错误信息不回显，响应中出现密钥的结果整体丢弃。

## 错误

整次请求的错误只有：`400 invalid_request`、`401 sign_in_required`、`403 not_enabled`、`413 request_too_large`、`429 quota_exceeded`（路由次数）、`503 unavailable`（本地计数不可用）。错误正文为 `{"error": "<代码>"}`。
