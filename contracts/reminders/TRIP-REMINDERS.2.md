# TRIP-REMINDERS.2

在 `TRIP-REMINDERS.1` 的基础上，给每条触发记录加上卡片要显示的文字（A-7 #2851，总控 reminders 957 批准开 .2）。

- 只新增：路由、鉴权、错误、`kinds` 的规则、服务端开关 `CJ_LIO_TRIP_REMINDERS`、事实来源，都和 `TRIP-REMINDERS.1.md` 一样，本文不重复。
- `TRIP-REMINDERS.1` 一字不改，照常可用。
- 记录本身仍是 `REMINDER-TRIGGER.1`，字段和含义都不变。.2 只在每条记录外面多加一个 `text` 字段。

实现：`backend/trip/cj_trip/local_reminder_read.py`；文字由 `backend/feasibility/cj_feasibility/reminder_text.py` 生成和校验。

## 请求

```
GET /v1/trip-reminders?trip_id=<trip_id>&kinds=<kind>,<kind>&version=TRIP-REMINDERS.2&language=<zh|en>
Authorization: Bearer <token>
```

- 查询参数恰好四个，各出现一次：`trip_id`、`kinds`、`version`、`language`。
- `version` 必须正好是 `TRIP-REMINDERS.2`，`language` 必须是 `zh` 或 `en`。
- 只带 `trip_id` 和 `kinds` 两个参数时，就是 `TRIP-REMINDERS.1` 的请求，应答也是 .1。
- 除此之外的组合都返回 400 `INVALID_INPUT`，不会去读行程。例如：只带 `version` 或只带 `language`、版本写错、语言不是 zh 或 en、参数重复。

## 应答

```json
{
  "version": "TRIP-REMINDERS.2",
  "request_id": "…",
  "trip_id": "trip-1",
  "trip_version": 3,
  "triggers": [
    {
      "version": "REMINDER-TRIGGER.1",
      "kind": "closed_day",
      "…": "REMINDER-TRIGGER.1 的其余字段，原样",
      "text": {
        "language": "zh",
        "title": "故宫博物院 12月14日闭馆",
        "body": "按你上次打开 App 时的行程，你12月14日（周一）要去故宫博物院，那天闭馆。请以官方为准，能换一天就换一天。",
        "actions": [{"action": "review_change", "label": "问 Lio 怎么调整"}, {"action": "set_reminder", "label": "提醒我"},
                    {"action": "open_official", "label": "打开官方页面"}, {"action": "dismiss", "label": "知道了"},
                    {"action": "mute_kind", "label": "这类不再提醒"}],
        "by": "template"
      }
    }
  ]
}
```

- **先看顶层 `version`**。服务端开关 `CJ_LIO_TRIP_REMINDER_TEXT` 关着时，.2 请求按 .1 应答：`version` 是 `TRIP-REMINDERS.1`，记录里没有 `text`。所以 App 必须两个版本都认。
- **`triggers`**：每一条都是一条完整的 `REMINDER-TRIGGER.1` 记录，外加 `text`。去掉 `text` 以后，和同一时刻的 .1 应答逐条相同。
- **`text`**：这条记录在卡片上的文字。
  - 只有服务端算的类别才有：`booking_release`、`closed_day`、`last_service`、`weather_alert`。其他类别是 `null`，但这些类别服务端本来也不返回记录。
  - 某一条的文字生成出错时，这一条的 `text` 也是 `null`，记录照常返回（服务端只记类别，不记行程）。App 这时用自己的固定文字。
  - `language`：和请求里的一样。
  - `title`：一行。中文不超过 30 个字，英文不超过 80 个字符。
  - `body`：中文不超过 140 个字，英文不超过 320 个字符，可以有换行。天气卡在换行前引用预警原文。
  - `actions`：按钮文字，`action` 只会是这条记录 `proposal` 里有的动作，每个动作最多出现一次。可能比 `proposal` 少；少了的按钮，App 用自己的固定文字。五个动作的文字一律是 App 自己的固定文字。
  - `by`：`template` 是服务端的固定模板，`model` 是模型写的、并已通过校验。第一步一律是 `template`。
- 时刻一律是北京时间，模板里写明「北京时间」。旅客所在地的当地时间由 App 自己换算后加在后面，服务端不知道旅客在哪个时区。
- 文字里的地点名，是旅客自己行程里这一项的名字（`zh` 优先用中文名，`en` 优先用英文名，都没有就用条目文字）。只取第一行；超过中文 14 个字、英文 40 个字符时不写名字，改用「这个景点」「上一项」。天气卡不写地点名。
- 英文日期写成 `14 Dec`，预警类型的英文和 App 一致（如 `high heat`、`blowing sand`）。英文句子里不夹中文线路名。
- `last_service`（卡上的日期和时刻只来自模板，见下文「文字的规矩」）：
  - 过了午夜才出发的一段（`expires_at` 的日期比 `day` 晚一天），出发时刻写在它真正的日期上：「12月15日凌晨北京时间 00:30」「at 00:30 Beijing time on 15 Dec」。标题仍用行程日，写作「12月14日晚上」。
  - 出发时刻已经到了或过了末班本身（末班早于 04:00 的按次日算，和 A-3 的规则相同），写成「出发时末班已过」「you leave after the last service」，不再写「不到 20 分钟」。

## 文字的规矩（`reminder_text.check`）

模型只能把已经触发的事实写成人话，不能决定发不发，也不能加事实。模型写的文字有下面任何一种情况，就退回固定模板（`by` 为 `template`）：

- **数字**：出现了这条记录没有的数字。
  - 先做 NFKC 归一化，全角数字按半角算。
  - 日期和时刻要整体出现，并且是记录里某个值的常见短形式，例如 `12月14日`、`14 Dec`、`20:00`。单独的数字只能是记录里某个整数值，并且只能用模板自己的说法：`window_days` 写成「提前 7 天」或 `7 days ahead / in advance`；`buffer_minutes` 写成「不到 / 少于 / 不足 / 留不出 20 分钟」或 `under / less than / fewer than / without 20 min`。所以「7 点」「14 号」「7 天后」「还有 20 分钟末班」都不行。「末班未核实」的记录里不放行余量分钟数。地点名、来源标题、预警原文里的数字不算。
  - 带单位的中文数字（「九点」「二十分钟」）、英文数字词（`eleven`、`noon`）、和记录不同的星期，都算多出的数字。
  - 「末班未核实」的记录里，「末班」「最后一班」「停运」「收车」「停止运营」「last train / service / bus / subway / metro / run」「stops running」后面 15 个字以内（中间没有句号、逗号）的时刻不行；前面的时刻只在紧挨着时不行（中间只能有「后、以后、之后、左右、就、会」这类字），所以「你 22:30 出发后末班时间未确认」可以。
  - `last_service` 卡上的日期和时刻一律由模板从结构化数据填写，模型不写（总控 1186）：
    - 标题和正文第一句必须和模板逐字相同。所有日期和时刻都在这两处：行程日、出发的真正日期和时刻、末班时刻。
    - 模型只能改写正文第一句之后的部分，这部分不能出现记录里的任何日期或时刻。
    - 第二步接模型时，模型只写这部分，服务端负责拼接；校验器照样逐字核对。
    - 原因：前几轮试过「让模型写日期，事后校验」，日期和时刻怎么配对总有漏洞，跨午夜时会把出发说早一天，或者把末班说晚一天。
- **地点**：出现了已知的地点名或城市名，而记录里没有。「北京时间」不算地点。
  - 已知地名现在只有服务端的预约规则名称和别名，以及地铁城市名。地点库的名字和拼音还不在里面，所以第一步拦不住「改去南锣鼓巷」「Try Gugong」这类说法。第二步接模型之前，要把地点库的中英名和拼音加进来。
  - 名单按子串匹配，可能误拦（如「南京路」含「南京」）。误拦只是退回模板。
- **代办**：说了已经或将要替旅客做什么，比如「已为你（们）预约」「已为大家预约」「已为你全家预约」「已成功预约」「帮你订好了」「已经给你挪到」「已开启提醒」「门票抢到了」「预约已完成」「I've booked」「I went ahead and reserved」「I've taken care of」「is now rescheduled」「Tickets secured」「You're booked」。
  - 有些字词出现在哪里都不行，因为提醒要旅客自己点按钮才会设：「提醒你」「通知你」「告诉你」「搞定」「到手」「拿下」「下单」，以及 `booked`、`reserved`、`secured`、`purchased`、`bought`、`remind you`、`let you know`、`got your tickets`。用了这些字词的正常句子也会退回模板。
  - 「您」按「你」算，弯引号按直引号算。「现在已开放预约」「线上预约已开通」不算。「官方已调整开放时间」这类句子会被误拦，只是退回模板。
- **按钮**：按钮对应的动作不在 `proposal` 里；同一动作出现两次；文字不是 App 自己的固定文字（五个动作都一样，按钮做的事要和它写的一致）。
- **链接**：出现网址。全角的点、中文句号、「点」、`dot` 当作点也算。官方页面有专门的按钮。
- **语言**：中文的标题或正文里没有中文；英文文字里出现中文，记录本身带的地点名和预警原文除外。
- **形状、长度**：标题或正文为空，标题超过一行，或者超过上面的长度。

本机通知的文字一律用 App 自己的固定模板，不经过模型，也不用这里的 `text`（方案第四节）。`text` 只用于今日页和对话里的卡片。

## 服务端开关

- `CJ_LIO_TRIP_REMINDER_TEXT`，在 api 读取，每次请求都重新读，是热开关。
- 只有值恰好是 `1` 才开。关着时，.2 请求按 .1 应答（见上）。
- 已登记进 `LIO_SWITCHES`，没有写入任何环境文件。默认关，等 App 能读 .2 以后再开（#2852）。
- 路由本身仍由 `CJ_LIO_TRIP_REMINDERS` 控制，那个开关关着时，.1 和 .2 请求都是 404。

## 第二步（还没做）

新链路（M-7 #2687）和输出校验框架（M-5 #2656）合并后。**硬性前置条件**，缺一条就不开模型写文字：
- 接模型的那个 PR 要先把地点库的中英名和拼音加进已知地名表；
- 对抗题 `eval/callsites/reminder_text_adversarial.v1.json`（三轮审查试过的写法，测试 `test_every_adversarial_phrasing_is_refused`）全部被拒；模型实际写出的新漏网写法要补进这个题集。

做法：
- 在新链路加一个调用点，只给模型这条记录（kind、facts、sources、proposal）、地点名和语言，不带聊天历史和记忆；
- 模型写的文字过了 `check` 才用，否则仍是模板；
- 调用点登记进 E-5（#2650）的调用点 × 模型表；
- 同题对比和回归题用 `eval/callsites/reminder_text_cases.v1.json`（每类服务端提醒 5 条记录，中英各一份）。

模型只写一段收尾建议 `advice`（模块 `reminder_text_writer`，未接线）：标题和事实句子一律是模板的（last_service 的第一句、天气的预警原文和发布方、放票和闭馆卡除最后一句外的各句）；`advice` 里有数字、数字词或「今天、明天」这类相对日子就不用；模板只有一句、没有单独收尾句的卡（放票马上开放、已开放）不让模型改写。`advice` 按标点断开后，每个分句还必须整句等于 `reminder_advice` 里为这张卡登记的一句（按类别分，末班未核实、暴雨另有几句），有一句不在就用模板：表外的地名和机构、正文里编的按钮、「等到早晨再走」这类说法靠黑名单拦不全，靠这张白名单拦。地点库的中英名、别名和拼音已并入 `known_names`。

应答格式不变，只是 `by` 会出现 `model`。

## 版本

只新增版本，不改已冻结的版本。
