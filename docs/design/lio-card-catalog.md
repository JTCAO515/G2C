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
| 询问卡 `ask` | `Reply.cards` | `failure.ask_card`（#2655 保守回答的 ask_card 档） | `cards.py` | 服务端已在生成；App 侧要等接线 M-7（#2687） |
| 给司机看 `driver` | `Reply.cards` | 还没有生成方 | `cards.py` | 字段已定。App 现有的 `LioDriverSign` 从工具结果自己生成 |
| 来源卡 `source` | `Reply.cards` | 还没有生成方（U-3 #2838） | `cards.py` | 字段已定 |
| 步骤卡 `steps` | `Reply.cards` | 还没有生成方（how_to_get_there） | `cards.py` | 字段已定 |
| 打车、地铁、大交通、汇率 | `rich.cards`（LIO-answer-rich.1） | `cj_message.lio_cards` | 写入时和每次读出时都查（同一模块） | 已上线，开关控制 |
| 地点（正文里可点的地名） | `rich.entities`（LIO-answer-rich.1） | `cj_message.lio_entities` | 同上 | 已上线，开关控制 |
| 出示卡 `LioShowCard` | App 本地 | App 根据旅客档案生成 | App | 已上线 |
| 行程卡 | 行程接口 | 行程服务 | 行程契约 | 已上线 |
| 行程修改卡 | App 本地 | App 根据出行数据生成（`LioTripChange`，P4 #2865） | App | U-4（#2839） |

## 3. 走 `Reply.cards` 的四种卡片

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
| `gloss` | 是 | 单行，≤200 | 小字，用旅客的语言说明这张卡做什么用 |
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

`publisher`、`published_on` 是 U-3（#2838）要的，在 cards.1 还没有上线时加入，版本号不变（停点 6，总控 969 批准）。依据：构建 61 和香港现役用的源 `64d6a23a` 里没有 `lio_harness`，也没有 App 的卡片解码；main 上 source 卡也还没有生成方。从 rich.2 上线起，再改字段就要升 `cards.2`。两项缺一，`cards.check` 就不放行这张卡，不靠生成方自觉。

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

### 一条回答里的数量

一条回答每种卡最多 1 张，按出现顺序处理，同类的第二张报 `card:duplicate_kind` 被丢掉。总数上限 `MAX_CARDS` 等于种类数（4），所以每种一张总能放下，不会因为先后顺序丢掉哪一张；以后加了新种类，要同时定优先级再调上限，超出的报 `card:too_many`。

### 问题代码

检查出问题时，问题代码写成 `card:<问题>:<字段>` 的形式：

| 问题 | 意思 |
|---|---|
| `missing` | 必填字段缺失 |
| `blank` | 为空，或首尾有空白 |
| `too_long` | 超过字数上限 |
| `character` | 有不允许的字符 |
| `type` | 类型不对 |
| `count` | 步骤条数不在 2–6 之间 |
| `url` | 链接不合格 |
| `date` | 日期不合格 |
| `unmasked` | 原话里还有没遮掉的敏感信息 |
| `unknown_field` | 有目录里没有的字段 |

另有几个不带字段的代码：`card:unknown_kind`（不认识的卡片类型）、`card:unreadable`（卡片读不出来）、`card:duplicate_kind`、`card:too_many`。

## 4. 服务端怎么接

- `compose.compose(..., show=, trace=)` 先用 `cards.keep(show)` 检查每张卡，合格的放进 `Reply.cards`，丢掉的写进 `trace['show_dropped']`。
- turn.py 里保守回答那一处调用会把 `trace` 传进来。
- 检查只看卡片自身的数据，不看开关，不读数据库。

## 5. 线上格式（LIO-answer-rich.2）

契约：`contracts/message/LIO-ANSWER-RICH-V2.md`。要点：

- **写入**：宿主在回答的来源之后、文字之前，写一条 `effect_committed`，值是 `cards.effect(reply.cards)`，即 `lio_show:{"cards":[…],"version":"cards.1"}`。没有卡片就不写。
  - 键排序、紧凑分隔、非 ASCII 原样写；可选字段没有值就省掉，不写 `null`。
  - 每个效果最多 8192 字节。唯一没有长度上限的字段是询问卡的 `original`（旅客原话），超出时省掉它，所以效果总能写下。
  - `original` 里的控制字符（包括 NUL）会被 JSON 转义成 `\u0000` 这样的 ASCII。接线 PR 要核对：RUN 效果如果存在 PG 的 jsonb 里，jsonb 不收 `\u0000`，要先处理。
  - 孤立代理字符没法按 UTF-8 写出：`failure.ask_card` 先把它换成 U+FFFD；仍带着它的卡，在写入和读出时都按 `character` 丢掉。
- **读出**：时间线取最后一条 `lio_show:`，用 `cards.wire(value)` 按本次读出时的目录逐张再查一遍：不合格的单张丢掉，同种第二张和超过上限的丢掉。整段读不出、版本不是 `cards.1`，或者一张都不剩，就不带卡片。
- **给 App**：只有声明 `accepts=LIO-answer-rich.2` 的轮询，`completed` 且正文非空的行上才有 `rich.show`。不声明或声明旧值的，拿到的行和今天逐字节相同。
- **兼容**：旧服务端对 rich.2 回 400，App 退回 rich.1 重读同一页。

App 这边（UI-1）：
- 每种卡片一个原生视图，复用 R1 组件和 `lioTypeface`；
- 不认识的类型直接忽略；
- 中英文、浅色深色、最大辅助字号下都要有截图。

接线时，M4M5 的 `Ports.shows_cards` 要改成 True，三处「the card below」的注释也一起改。验证方法：名单账号触发一次 ask_card 档的保守回答，确认文字和卡片都能看到。

## 6. 验收进度（#2836）

- [x] 目录文档和 JSON Schema，每种卡片都附了例子（本 PR）
- [x] 服务端校验：每种卡片都有「数据坏了退回纯文字」的测试（本 PR）
- [x] 线上格式：契约 LIO-answer-rich.2、`cards.effect` / `cards.wire` 和测试
- [ ] App：四种卡片的原生视图（`LioCatalogCards.swift`）、读取与「未知类型被忽略」测试、中英文/深浅色/最大字号截图测试已有；声明 rich.2、解码 `rich.show`、回退 rich.1 由 UI-1 做
- [x] 服务端：宿主写 `lio_show:`（来源之后、文字之前，`Ports.shows_cards=True`）、时间线读出 `rich.show`、`/v2/lio/timeline` 接受 rich.2 的声明（#2836 接线 PR；测试 `test_lio_rich_show_row.py`）
- [ ] 回归集抽查：能做成卡片的内容不再写成段落（等接线和 M-5 的结构检查）
