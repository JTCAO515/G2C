# 全国出行事实卡

Lab ①（#2435）：Lab 实测跨境、入境类问题的低分题缺的是事实，这里放全国通用的卡。内容由内容线（C7）按 COLLECTION-STANDARD 核对，对话线接进 Lio 的回答提示词。

- `national.v1.json`（`g2c-travel-knowledge.1`）：结构和 `knowledge/business/` 相同，每条有 `id`、`topic`、中英文标题和正文、官方来源 `source_urls`、核对日 `checked_on`、复核期限 `expires_on`。全国通用，没有 `city`，`id` 以 `travel.` 开头。
- `validate.py`：严格校验，规则和商务目录一样：未知或重复的键、主题、中英文缺失、复核期限 1–90 天，来源必须是下表 hostname 上的具体 https 页面。CI 由 `backend/tests/test_travel_knowledge.py` 运行。校验不读系统时钟。
- 服务端副本：`backend/fact/cj_fact/travel_national.v1.json`，与 `national.v1.json` 逐字节一致，不要手改。读取入口是 `cj_fact.travel` 的 `load_catalogue()`、`by_topic(doc, 主题, today=...)`；到 `expires_on` 当天起条目不再返回。CI 由 `backend/fact/tests/test_travel_knowledge_copy.py` 比对副本。
- 接线：`backend/cj_api/lio_fact_blocks.py` 的 `travel_blocks`。问句命中某个主题时，把卡片正文、核对日和官方链接作为数据加进回答提示词，官方链接作为来源返回。和景点、商务事实块一样挂在 `CJ_LIO_FACT_BLOCKS` 下，开关关着时什么都不加。

| topic | 卡片 | 问句举例 |
|---|---|---|
| `cross_border_rail_immigration` | `travel.xwk-co-location` 西九龙一地两检 | 坐高铁去香港在哪里过关；West Kowloon immigration |
| `departure_tax_refund` | `travel.departure-tax-refund` 离境退税（起退 200 元、同店同日、90 天） | 离境退税最低买多少；tax refund when leaving |
| `rail_luggage` | `travel.rail-luggage` 高铁行李 | 高铁行李能带多重；suitcases on the train |
| `visa_free_stay_period` | `travel.visa-free-stay-periods` 免签停留期各自计算（官方没有写可以相加） | 免签能待多久；30 天和 240 小时能不能叠加 |
| `stay_overstay` | `travel.stay-overstay` 停留期或居留期快到期、已逾期怎么办（F-8 #2740，风险 high；#2931 起含居留证件） | 签证快到期怎么办；我逾期了；居留许可过期了 |

只问「要不要签证」「我能不能免签」不会命中免签卡：这张卡只讲停留期怎么算，不判断谁有资格。

逾期卡只供新链路使用：overstay 行由安全护栏触发，M 线接入后带上这张卡。旧链路的 `lio_fact_blocks` 没有为它加问句规则，所以旧链路的回答不变。卡里不写免签资格、不写可停留天数、不写罚款金额。

## 口径

- 来源只用 S1（主管部门、运营方自己发布的内容）。每条陈述都能在该条 `source_urls` 里找到；没读到或有冲突的内容不写进卡片，留在内容线的核对记录里。
- 免签卡不概括谁有资格、不列国家；两项政策的天数官方没有写可以相加，卡片写「不要自己叠加」。
- 改条目：先重读官方来源，再改 JSON，`checked_on` 写重读当天；在仓库根目录运行 `python3 -B knowledge/travel/validate.py --write`，把 JSON 和副本一起提交，在 `reviews/` 下记录逐条依据。

## 已批准的来源 hostname（只限本目录的出行卡）

| hostname | 机构 | 用途 |
|---|---|---|
| www.gov.cn | 中国政府网 | 一地两检合作安排、离境退税政策解读、移民管理局公告转载 |
| www.nia.gov.cn | 国家移民管理局 | 免签政策（沿用原有批准，#843） |
| kyfw.12306.cn | 中国铁路 12306 | 跨境列车常见问题、随身携带品 |
| fgk.chinatax.gov.cn | 国家税务总局政策法规库 | 离境退税管理办法及财政部公告转载 |
| www.highspeed.mtr.com.hk | 港铁高速铁路 | 跨境高铁行李规章 |
| se.china-embassy.gov.cn | 中国驻瑞典使馆 | 单方面免签常见问题 |

批准出处：总控「G2C - 61」2026-12-07 按 JT 预授权批准（参照 2026-11-26 统筹批商务目录 4 个 hostname 的先例）；只收 https，`szs.mof.gov.cn`（只有 http 版本）不收；`www.nia.gov.cn` 沿用原批准（#843）。允许的 hostname 清单写在 `validate.py` 的 `HOSTS`，不扩展到子域。`knowledge/visitor/SOURCES.md` 由内容线补一行引用指向本节。
