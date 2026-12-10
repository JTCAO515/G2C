# Lio 输出契约：任务类型 × 给谁看（contracts.1，#2837）

U 线负责。代码在 `backend/cj_api/lio_harness/contracts.py`，样例题在 `backend/cj_api/tests/lio_contract_cases.v1.json`。

各部分归属：

| 内容 | 负责的线 | 位置 |
|---|---|---|
| 检查 | M4M5 | `checks.py`（#2656） |
| 保守回答的分级 | M4M5 | `failure.py`（#2655） |
| 哪一行意图用哪个契约键 | M | `intents.py` |

## 1. 为什么要两维

回答要包含哪些要素，取决于两件事：问的是什么，以及给谁看。同一条打车路线：

- 给旅客看，要讲清怎么走、怎么付钱、走不通怎么办；
- 给司机看，只要目的地、地址和上车点。

司机、店员、保安只需要办这件事的信息。旅客为什么要这样（病情、过敏原因、怀孕、宗教、行程目的），不应该出现在给他们看的那一面上。

## 2. 读者

| 读者 | 是谁 | 能拿到什么 |
|---|---|---|
| `traveler` | 旅客本人 | 完整的回答 |
| `driver` | 司机 | 出示卡，只有白名单里的字段 |
| `staff` | 店员、前台、售票员、药店店员 | 同上 |
| `officer` | 保安、警察、边检 | 同上 |
| `companion` | 同行人、分享出去的内容 | 回答正文，但不能带旅客档案里的私密条目 |

医生、急救人员不算这里的第三方。旅客自己出示的医疗卡属于旅客本人选择公开的信息，不在本表范围内。

## 3. 表（contracts.1）

| 契约键 | 读者 | 必含要素 | 前提 | 白名单字段 | 保守回答的顺序 |
|---|---|---|---|---|---|
| `plain` | traveler | 无 | 无 | 无 | trimmed → ask_card → plain |
| `plain` | staff | 无 | 无 | request_zh、item_zh、quantity、time | plain |
| `plain` | officer | 无 | 无 | request_zh、place_zh、time | plain |
| `plain` | companion | 无（禁止带私人原因） | 无 | 无 | trimmed → plain |
| `policy` | traveler | conclusion、conditions、checked_on、official_channel | 有来源 | 无 | trimmed → official → plain |
| `how_to_get_there` | traveler | conclusion、steps、payment、fallback | 无 | 无 | trimmed → ask_card → plain |
| `how_to_get_there` | driver | 无 | 无 | destination_zh、address_zh、landmark、pickup_note | plain |
| `how_to_get_there` | companion | steps（禁止带私人原因） | 无 | 无 | trimmed → plain |
| `fixed_safety` | traveler | action_first | 无 | 无 | plain |
| `fixed_safety` | staff | 无 | 无 | 同 plain/staff | plain |
| `fixed_safety` | officer | 无 | 无 | 同 plain/officer | plain |

旅客这一栏和原来的一维表 `intents.CONTRACTS` 一致：`policy` 原来的 `source` 要素，现在改成了「前提：有来源」。原来的要素名都没改，检查代码可以照旧按名字读。过渡期可以用 `contracts.ELEMENTS` 和 `contracts.wanted(key)` 取到原来的一维形状。

## 4. 要素怎么算「有」

- `requires` 是元组，目前只能是 `()` 或 `('source',)`。
- **`source:<attr>`**：本轮事实卡里，来源的这一项（title、url、observed_at）出现在回答里。卡片本来就没有这一项时，不查，因为缺证据不是回答的错。比对时会先做归一化，由检查代码完成：
  - 渠道认这几种写法：完整标题、冒号前的机构名、链接、域名；
  - 日期认这三种写法：`2026-12-09`、`2026年12月9日`、`Dec 9, 2026`。
- **`text_label`**：回答里出现了这个要素的某个标签词。标签表在 `contracts.py` 里，中英文各一套。标签是弱证据，模型可以写一个标签凑数，所以这类要素一律先只记录（observe）。

## 5. 只记录还是执行（mode）

- **只记录（observe）**：新要素一律从这里开始。结果写进追踪的 `checks[].mode`，不影响回答。
- **执行（enforce）**：看过回归集（#2647）上的触发率和误拦率之后，才改成执行。改的时候只动一个词，但要单独开 PR、过审查。
- **要素缺失时没有可删的原句**。保守回答的第一级 trimmed 是「删句后复查」，对缺要素的情况永远复查不过。所以改成执行的要素，要么在复查里排除，要么就一直只记录。

## 6. 保守回答的顺序（fallback）

- 契约里的 fallback 是一串级别，取值只能用 `contracts.TIERS` 里的四个，顺序也要和那里一致：trimmed → ask_card → official → plain。契约决定用哪几级，不决定顺序。
- `failure.conservative` 按旅客格的 fallback 逐级试，第一级条件满足的就用（#2656 后续 3）。每个旅客格都以 plain 收尾，`failure.py` 加载时检查。
- 要素缺失时，先带着 `contract_missing:<要素>` 的反馈让模型重写；重试用完，才按这个顺序往下走。
- ask_card 还有几个前提，契约管不到：
  - 宿主能画卡（`Ports.shows_cards`）；
  - 意图有卡片固定句（`failure.ASK_NEARBY`：交通、付款、吃饭、通用）。weather 的契约允许 ask_card，但没有固定句，所以仍给 plain；
  - 有已经确认的城市；
  - 不是被内容审核拦下的；
  - 卡片通过 `share_leaks` 检查。
- official 只在 `policy` 契约里有，原来的 `failure.ASK_OFFICIAL` 已删；它还要求本轮事实卡来源带链接。

## 7. 私人原因（给第三方看的内容）

规则是：给对方看的内容只写对方要做什么，不写旅客为什么需要这样。例如「请不要放花生」可以，「因为我会休克」不行。

- **(a) 饮食、过敏这类要求**：给对方看的中文句子由代码生成，每条要求对应一句固定的话，不收模型写的文字。这样原因根本进不来。
- **(b) 说「要做什么」的字段**（`REASON_FIELDS`：`request_zh`、`landmark`、`pickup_note`），以及给同行人看的正文：
  - 和旅客档案里标为安全相关（safety=true）的条目逐字比对，不分大小写；
  - 再查这个条目所属类别的专用词（`CATEGORY_WORDS`）。类别由条目的 key 前缀决定（`category()`，`.` 和 `:` 都算分隔，所以安全约束的 key `allergy:peanut` 也认得：`diet.allergy`、`allergy` 归过敏；`medical`、`health`、`pregnant` 归医疗；`medication` 归用药），其他 key（如 `diet.spicy`、`religion`）没有类别词，只做原话比对。
  - 给同行人的正文整段都查，名称也不豁免，这是有意的：旅客去哪儿看病，由旅客自己决定要不要告诉同行人。
  - 名称和地址字段（`NAME_FIELDS`：`destination_zh`、`address_zh`、`place_zh`、`item_zh`）不查。目的地本身就是要办的事，「北京糖尿病专科医院」「血液透析中心」不能因为带了类别词被拦。
  - 类别词故意收得很窄：单个「病」会命中「病房」，单个「孕」会命中「孕婴店」；「清真」是要求本身，不是原因。
- **(c) 通用的原因词表**（`REASON_WORDS`，如「因为」「由于」「because」）：只记录，不拦。它也会命中「因为地铁口在对面」这种正常说明。
- **白名单**：给第三方的卡片只能带白名单里的结构化字段。多出来的字段报 `card_field:<字段>`。
- **问题代码**：私人原因报 `share_leak:reason`。处理方式和现在的 `share_leaks` 检查一样：这张卡不出，正文照常给旅客本人看。给同行人的内容被拦时，不发给同行人，旅客本人的回答照常显示。
- **`ShowCard.original`**（旅客自己说的那句话）：只给旅客本人看，不印在出示给对方的那一面（UI-2 已确认，12-09）。

## 8. 样例题

`lio_contract_cases.v1.json` 里，每一格至少有一道「该拦」和一道「不该拦」。`plain`×traveler 没有必含要素，所以只有「不该拦」。

每道题写明意图、契约格、该报的问题代码（`expect`）和只记录的代码（`observe`）。M4M5 的检查测试可以直接拿来用。

`test_lio_harness_contracts.py` 用一份参考读法核对每道题和规则自洽。这份参考读法不是线上运行的检查，线上检查以 `checks.py` 为准。

## 9. 还没做、待定

- `intents.py` 换成从本文件导入（`from .contracts import CONTRACTS`）由 M 线来改。在那之前，`checks.contract` 读的仍是一维表。换导入后表变成两维，M 和 M4M5 要连同使用 `CONTRACTS` 的地方一起改。
- (a) 里「每条要求对应一句固定的话」的那张要求表，还没有落地。它和出示卡、饮食卡一起，在卡片目录 #2836 里定。
- 新的契约键，以及每行意图用哪个键，仍然由 M 线在 `intents.py` 里决定。
