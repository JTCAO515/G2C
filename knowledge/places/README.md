# 自有收录库（places）

行程与收录库线维护（#1985 F-3）。收景点、餐饮、购物、酒店、交通枢纽、体验和便利设施，只收适合外国游客的地点。**数据由 AI 起草，必须校验后再导入。2026-12-02 JT 决定改为 AI 审核（Codex 互审或 Claude）。2026-12-02～12-03 的批次由 Codex 审核与抽查；2026-12-03 起改由 Claude Code 接手，独立抽查由不继承作者上下文的 Claude 子代理执行。** 流程照 `knowledge/attractions`：JSON 唯一数据源 → validate → generate → 服务端副本和 App 副本 → CI 逐字节比对。

## 文件

| 路径 | 作用 |
|---|---|
| `<城市>.v1.json` | **唯一数据源**。城市取 见 `placelib.CITIES`（14 城）。只放通过审核的条目 |
| `placelib.py` | 字段规则（草稿和库两种形态） |
| `import/fetch_city_boxes.py`、`city-boxes.amap.json` | 从高德行政区边界生成 8 个新城的 GCJ-02 范围框。没有 key 时结果文件可以缺省，新城候选仍可离线导入 |
| `validate.py` | 校验全部城市文件，并比对副本；`--write` 规范化源文件并重写副本 |
| `generate.py` | 生成服务端副本、App 精简版和大交通枢纽副本；`validate.py` 调用，也可单独运行 |
| `import/import_drafts.py`、`import/amap.py`、`score.py` | 导入 Codex 草稿、高德补坐标、打分、审核表（#1986） |
| `candidates/<城市>.cand.json` | 候选（待审、已决定的都在这里；不是库） |
| `review/<城市>.review.csv`、`.md` | 给 AI 审核者的审核表 |
| `SOURCES.md` | 数据来源条款核对结论 |
| `placeimages.py`、`images/check_images.py`、`images/manifest.v1.json` | 图片清单：生成、校验（#1987） |

生成物（不要手改）：
- 服务端副本 `backend/fact/cj_fact/places_<城市>.v1.json`，与源文件**逐字节一致**，读取入口 `cj_fact.places`（`load_city`、`by_id`、`by_category`、`match_name`）。
- App 精简版 `ios/Modules/CJShell/Sources/CJLioUser/Resources/LioPlaces.v1.json`：只有 id、城市、类别、`kind`、等级、排名、中英名、别名、GCJ-02 坐标、amap_id、酒店的 `price_band` / `star` / `accepts_foreigners`（其他类别为 null，「住」按它们筛选并与高德结果取交集）、一句话简介、缩略图文件名。App 在问服务端之前就能显示的就这些。精简版继续收现有五类，体验和便利设施的预约、服务信息保留在完整服务端副本；新品类有 App 支持后再纳入精简版。
- 大交通页的枢纽副本 `ios/Modules/CJShell/Sources/CJLioUser/Resources/LioTransportHubs.v1.json`（TL-4，#2007 约定）：库里**审核通过**的机场和火车站，形状是 `{version: "g2c-transport-hubs.1", status: "approved", places: [...]}`，每条 `id, city, hub_type, name_zh, name_en, code, terminals[{name, note_zh, note_en}], to_city_zh/en, foreigner_tips_zh/en, official_url, checked_on`（库里的原值，snake_case）；机场在前、火车站在后，同类按名次。机场没有 3 位大写 `code` 会在生成时就报错（App 会整包拒载）。北京、上海、广州、深圳、成都、重庆都至少有一条审核通过的枢纽后，才在此路径发布 `status: approved` 的副本。分城入库期间保留整份 `status: draft` 草稿，现有六城在内测中仍可查看。缺少六城审核覆盖的 `status: approved` 副本视为过期，由 `--write` 删除。 当前大交通页面只接收这六城。新城枢纽照常进入原库、服务端副本及 App 通用地点精简版。App 怎么接入（草稿开关换成已审核包、`Package.swift` 资源声明）放 58.2。`terminals` 里的 `note_en` 是可选字段（C7 草稿只有中文说明）。
- CI：`backend/tests/test_places_pipeline.py` 与 `backend/fact/tests/test_places_copy.py`。数据改了却没重新生成，`python` job 失败。App 副本也在 Python job 里比对（只改 `knowledge/` 的 PR 不跑 Swift job）。
- 一个城市文件被删除时，它的副本也算过期，`--write` 会一并删掉。

## 与 Codex 草稿的关系

Codex 产出放在 `codex-inbox/C1`（景点）、`C7`（枢纽）、`C8`（餐饮、购物、酒店）、`C10`（体验）和 `C11`（便利设施），字段名和类型就是 `coord/codex/` 里的格式，**库的字段是它的超集**。新城枢纽若只给了航站楼名称，导入器会补成同一结构，说明留空。

| 草稿 | 库 |
|---|---|
| `external_signals`（评分、排名） | **不进库**。留在候选文件里，仅内部用于决定收不收、排第几 |
| 不带坐标（有坐标即判错） | 加 `location`：`gcj02.lat/lng`、`amap_id`、`amap_name`、`method`、`geocoded_on` |
| — | 加 `rank`（同城同类别内排名，不重复，可为 null）和 `review`（`status`、`reviewer`、`reviewed_on`、`note`） |
| 缺的字段可省略 | 库里每个字段都在，没把握就是 `null`；需要非空的见下 |

草稿检查（`placelib.check_draft`）：必须有 id、city、category、中英文名、sources、checked_on、confidence；便利设施候选可缺英文名，但正式入库前必须补齐。多出的字段只警告并丢弃；有错的条目不导入，进拒绝清单。

## 库里的规则（validate 强制）

- **id** `pl_<缩写>_<短名>`，缩写（老城 bj sh gz sz cd cq，新城 xa hz su nj xm gl km qd）必须和城市一致，小写加下划线，全库唯一。
- **来源**：`sources`、`hours_source`、`official_url`、`ticket.booking_url` 必须是 https 网页；点评、攻略、聚合站（Tripadvisor、携程、马蜂窝、大众点评、小红书、百科、订房站等）一律拒绝，列表在 `placelib.THIRD_PARTY_HOSTS`。是不是官方，由 AI 审核者判断。每条至少 1 个来源，写 `checked_on`。
- **门牌出处分两级**（`address_source`，JT 2026-12-03）：`official` = 本条目的某个官方来源写着这个门牌（路名与号码在一起）；`map` = 次级出处，只在高德记录里查到。**官方来源优先**：能在官方页面读到就必须标 `official`。`address_zh` 有门牌时这个字段必填，没有门牌时必须是 `null`；标 `map` 的条目必须有匹配到的 `amap_id`。这里的门牌指“数字（含中文数字）+号”（含 `2号-1` 这类支号），景区、园区、大院内部写明的门牌号同样算；后面紧跟的词是 `线、楼、门、口、厅、馆、座、铺、站台、航站、登机、登船、码头、展厅、出入口、柜台` 等编号对象时不算（按整词判断，`7号航天科技大厦` 算门牌；完整清单见 `placelib._NOT_A_DOOR`），`SS02号` 这类铺位编号也不算；只写“弄”不写“号”的地址不在本规则内。逐号的依据记在候选条目的 `address_evidence`（`url`，或高德记录的 `amap_id`；可能是同一场所另一个出入口的记录，不一定等于 `location.amap_id`）。校验只能检查“有门牌就必须标级别”，标得对不对由审核人核对。来源是景区名录里的“办公地址”（如北京市文旅局招标文件的景区表）时也按 `official` 标，但办公地址不一定是游客入口，补坐标、做导航时以游客入口为准。
- **高德许可（JT 2026-12-07 已确认，[#495 评论](https://github.com/JTCAO515/G2C/issues/495#issuecomment-7469470910)）**：map 级地址文字可以存储并在 App 中展示，覆盖 TestFlight 外部分发与上架；仍按 `official` / `map` 分级、官方来源优先，展示时按级别区分。
- **坐标**：GCJ-02，最多 6 位小数，必须落在该城的范围框里（防止高德匹配到外地同名地点）；`(0,0)` 过不了。新城的范围框由脚本生成，缺框时仍可保留未定位候选，坐标校验和正式入库继续拦截。`method` 为 `amap-*` 时必须有 `amap_id`；`manual` 可以没有。
- **文字**：单行、无首尾空格。字数限制：`intro_short_zh` ≤ 40、`intro_short_en` ≤ 90、`intro_long_zh` ≤ 200、`intro_long_en` ≤ 450。简介必须是我们自己写的，不复制原文。
- **名称唯一**：同一城市里，中英文名和别名不能重复（实体链接靠它匹配，歧义宁可不收）。
- **`ticket.closed_weekdays`**：ISO 星期，1 = 周一，7 = 周日；`null` 表示来源没写，`[]` 表示没有固定闭馆日。
- **预约规则只认 `knowledge/attractions/booking-rules.v1.json`**：同一景点（名称或别名精确匹配）在这里写的预约要求或闭馆日和那张表矛盾，validate 报错，先解决矛盾再入库。`ticket` 只用于地点页展示。
- **景点 `subcategory`**：`history museum park street landmark experience`；餐饮、购物、酒店的 `subcategory` 是小写短词（如 `international_brand`），由收录时统一。
- **体验**：正式收录需有具体到访地址和中英文短、长简介。可填 `booking`（required / recommended / none）、`booking_channel_zh`（≤ 80 字）、`duration_minutes`（1–1440）、`language_support`（布尔）和 `price_cny`（0–100000），未知保留 null。
- **便利设施**：子类为 `bank_atm exchange luggage sim tax_refund visitor_center`，需要地址、`services_zh`（≤ 80 字），正式收录另需英文名和中英文短简介。可填 `needs_passport` 和 `english_support`（布尔）。ATM 入库时需核对银行官网的具体网点。
- **酒店**：必须 `accepts_foreigners: true` 并附 `foreigner_signals.evidence`（不收民宿、短租）；`price_band` 取 `<500 500-1000 1000-2000 >2000`。
- **枢纽**：`hub_type` 为 `airport` 或 `rail`，必须有 `code`；没有简介字段。
- **库里只放 `review.status` 为 `approved` 或 `retired` 的条目**；候选和被拒绝的留在 `candidates/`。`places` 按 id 排序，源文件必须是 `validate.py --write` 写出的规范格式（稳定 diff，副本才能逐字节一致）。
- 校验不读系统时钟；到期提醒由 `scripts/fact_expiry.py` 负责（后续接入）。

## 改库

1. 用 #1986 的 `import/` 生成审核表，按下方「审核结果入库」填写 AI 审核决定。
2. 在仓库根目录运行 `python3 -B knowledge/places/validate.py --write`：校验、规范化、重写副本。
3. 把源文件和全部副本一起提交。改到 App 副本的 PR 受 `coord/main-freeze.md` 的 `ios/**` 约束。

## 导入 Codex 草稿（#1986）

```bash
# 有安全配置的 CJ_AMAP_WEB_KEY 时，仅需执行一次并提交结果
python3 -B knowledge/places/import/fetch_city_boxes.py
# 离线：只校验、打分、出审核表（不查高德）
python3 -B knowledge/places/import/import_drafts.py --inbox ../codex-inbox --today 2026-11-29 --city beijing --category experience --category service
# 联网：用高德补 GCJ-02 坐标和 amap_id（key 只从环境变量读，不进日志、不进文件）
CJ_AMAP_WEB_KEY=… python3 -B knowledge/places/import/import_drafts.py --inbox ../codex-inbox --today 2026-11-29 --live
```

- 读 `C1/<城市>.json`、`C7/hubs.json` 和 `C7/hubs-new.json`、`C8/<城市>-{food,shopping,hotel}.json`、`C10/<城市>-experience.json`、`C11/<城市>-service.json`。老六城 C1、C8 的 `-extra` 文件随后读入，重复 ID 以基础草稿为准。可用 `--city` 更新单城，附重复的 `--category` 保留该城其他品类候选。**校验不过的条目进 `candidates/rejected-<日期>.json`，不导入**；已在库里的 id 跳过；同城同中文名只警告。
- 高德匹配分四档：`exact`（名称或别名一致）、`close`（互相包含且长度占 60% 以上）、`weak`（只是第一条结果，审核人必须核对）、`none`；POI 没找到再用地址地理编码（`address-only`，没有 amap_id）。结果不在该城范围框内的丢弃，防止匹配到外地同名地点。高德临时错误只标这一条，key 无效或额度用完则整次中止。
- 打分只用来排审核顺序（主档在前，再按分数），不决定收不收；构成见 `score.py`。**外部评分和排名默认不计分**，要等统筹按 Codex G3 的条款结论决定后才加 `--use-external-signals`。
- 审核表：`review/<城市>.review.csv`（Excel 可直接打开，批次 25 条，空的 `decision` 列填 accept / reject / edit，另有 `rank`、`note` 列）和 `.md`（逐条卡片）。表里以 `= + - @` 开头的单元格会加引号前缀，避免草稿里的公式在表格软件里执行。
- 重跑安全：已有决定的条目保持不变，待审的刷新；**Codex 从文件里撤掉的待审条目会从审核表里去掉**（说明里列出 id），已有决定的撤掉了也保留。
- `C1/aliases.json` 和 `C1/aliases-new.json`（别名清单）和 `C1/recheck.json`（字段级复核）会叠在景点草稿上：别名并入草稿自己的别名（原有全保留，按 NFKC 与大小写去重），逐条证据存在候选的 `alias_evidence`；复核的新值只有在草稿仍是复核时的旧值、且改完仍能通过校验时才应用，否则只在说明里记一笔；`new: null` 的行表示官方页面没能确认，审核表「提醒」里写「请手工核对」。复核只认白名单字段（`hours_zh`、`hours_source`、`official_url` 和 `ticket.*`），其他字段的行记一条说明后跳过；单个别名过不了草稿规则也只丢它自己。Codex 撤掉的待审条目：有 `review_note`（被标 edit）或审核表里已填答案的保留，源文件读不出时也一律保留。
- 价格规则（C8，JT 2026-11-27）：**订房、点评渠道的价格一律不进数据**。这些站点（订房和旅行平台）在 `placelib.THIRD_PARTY_HOSTS` 里，出现在 `sources`、`official_url` 等任何来源字段都会被拒，所以带价格的条目只可能引用经营方自己的页面。没有价格档的酒店在审核表里提醒「no price band」，补上之前进不了库。
- 酒店草稿的 `hotel_class`（economy / midscale / upscale / luxury，Codex 按品牌档次填）现在是库的可选字段，供「住」在价格档缺失时作参考；它不在 App 精简副本里。
- 示意图：`--images`（默认 `<收件箱>/C2`）里有图的条目，审核表 CSV 多一列「示意图」、md 里标「示意图：有」；加 `--preview-dir <目录>` 会另写 `<城市>.preview.html`，缩略图挨着条目，给审核人本地看。预览页写着本机路径，**放在仓库之外，不提交**。
- 高德应答缓存在 `<收件箱>/.amap-cache`（仓库之外），只用于避免重复计费，不提交。

## 图片（#1987）

地点图是 AI 生成的**示意插画**（JT 2026-11-27 定），地点页和气泡卡都标「示意图」，不使用第三方图片。大图 1600×1200、缩略图 512×512 的 PNG 太大，不进 git，存放位置由服务端线的图片存储登记决定；进仓库的是 `images/manifest.v1.json`：每张图的文件名、实测尺寸、SHA-256、`license`、`label_zh`/`label_en`、生成提示词、模型、日期。

```bash
# Codex 交付 codex-inbox/C2（manifest.json + PNG）后：实测尺寸和哈希、拒绝不合规条目、写清单
python3 -B knowledge/places/images/check_images.py build ../codex-inbox/C2 --today 2026-11-30
# 校验清单；--files 同时核对图片文件；--release 要求每张图对应库里的地点、每个主档景点都有图
python3 -B knowledge/places/images/check_images.py check --files ../codex-inbox/C2 --release
```

- `license` 只能是 `ai-generated`，`label_zh` 必须是「示意图」、`label_en` 是 Illustration，尺寸必须精确，缩略图不能是同一个文件；不合规的条目被**拒绝而不是修**，退回 Codex 重做。
- 图里不许有文字、Logo、水印、能认出脸的人物，这一点脚本看不出来，由审核表上的人工抽查负责。
- 清单是 `validate.py` 的一部分，CI 每次校验；App 精简版的 `thumb` 字段取自清单。App 副本一旦生成，`Package.swift` 要声明 `Resources/LioPlaces.v1.json`（有测试守着）。

## 开发用数据包（未经审核，只给开发用）

实体链接（对话线 D-1）、地点页（App 线 D-4）和行程画布开发需要待审数据，所以由 `candidates/` 里所有待审候选生成一份**开发用数据包** `dev/places-dev-pack.v1.json`：库的字段形态，但每条 `review.status` 都是 `unreviewed`，`rank` 为空，坐标等高德跑完才有（之前为 null）。**它不是库，也不是事实**。

- 开发包需要两个可显示的名称。便利设施草稿缺英文名时，生成的开发包用中文名作为回退；候选原文、审核记录和正式库规则保持原样。
- 生成与校验：`validate.py --write` 重新生成，`validate.py` 检查与候选一致；被 accept 的条目离开开发包（进了正式库），被 reject 的不在里面。校验拒绝任何看起来已审核的条目。
- **生产不读**：不在 `backend/fact/cj_fact/` 里（不进服务端镜像），不是 App 的打包资源，也不在任何部署文件里；`test_places_devpack.py` 逐项守着。
- 服务端：`cj_fact.places_dev`，**两个环境变量都设了才放行**：`CJ_PLACES_DEV_ENABLED=1` 和 `CJ_PLACES_DEV_PACK=<包的路径>`；否则一律 `FactFailure('places_dev_disabled')`。香港环境永远不设这两个变量（测试扫 deploy、.github、tooling 里的文件）。
- App：`LioDevPlacesPack`（`#if DEBUG`，Release 和 Beta 编译里整个文件都没有），从启动参数 `--places-dev-pack <路径>` 或环境变量 `G2C_PLACES_DEV_PACK` 读；读不到、版本不对、有任何已审核条目就当没有。用到开发数据的界面必须标明这是开发数据。
- 审核决定应用后，开发包自动缩小直至没有（没有待审候选时 `validate.py --write` 删除它）。

## 审核结果入库（#1988）

AI 审核者按每批约 25 条核对，在 `review/<城市>.review.csv` 的 `decision` 列填 `accept`、`reject` 或 `edit`，在 `note` 简写依据，可在 `rank` 写同类别内的名次。用 `--reviewer codex-ai` 记录审核人。

- `accept`：适合外国游客，至少有一个经核实的官方来源。点评、攻略和订房站不算官方来源。简介为自写，描述具体且不夸张。酒店必须有 `accepts_foreigners: true` 及外宾入住依据。名称和别名在同城无冲突。高德匹配须为 `exact` 或 `close`，或经核对名称和地址均指向同一地点的 `weak`。
- `reject`：已停业、不适合外国游客、核对后无官方来源、属于商务或医疗用途，或高德指向另一个地点。证据不足以作出决定时，保留为候选，在状态文件记录待查事项。
- 地址带门牌的条目，`accept` 前在候选草稿里填 `address_source`（`official` 或 `map`，见上面的分级）并记 `address_evidence`；没填的话 `apply_review.py` 的整城试校验会拦下。
- `edit`：错字、简介超长、别名冲突等小问题，在 `note` 写明原因。修正后重新核对，通过再填 `accept`。
- 老六城的景点、餐饮、购物、酒店和枢纽可在 `CJ_AMAP_WEB_KEY` 缺失时离线导入，并给 `apply_review.py` 加 `--offline`。审核只跳过高德匹配这一项，`location` 保持 `null`，App 副本的 `lat`、`lng`、`amap_id` 也保持 `null`。已联网查询但未命中的条目不能用此方式入库。拿到 key 后另开 PR 用高德补齐坐标。
- 审查线对每个数据 PR 随机抽查 10% 的 `accept` 条目，向上取整且至少 5 条。`accept` 少于 5 条则全查。发现有问题的条目超过 2 条，退回本批重审。PR 作者不能审自己的 PR，合并前需有针对精确 head 的 `Review: APPROVE <完整 SHA>` 并通过 CI。

应用决定并生成副本：

```bash
python3 -B knowledge/places/import/apply_review.py beijing --reviewer codex-ai --on 2026-12-02
python3 -B knowledge/places/validate.py --write     # 重写副本，并与预约规则表交叉核对
```

- `accept` 的条目拿候选里的草稿字段（去掉 `external_signals`）加高德坐标、`rank`、审核记录（审核人、日期、备注）进库。离线审核按上述规则保留空坐标。
- 整个城市文件先用 `validate.py` 同一套规则试校验，**有一条不过就整城都不写**并列出全部问题（常见的是同城名称重复）。
- `reject` 留在候选文件里标 `rejected`，不进库；`edit` 保持待审，修完草稿重新导入。
- 只有**待审**的候选能被决定；候选已经 accepted / rejected 的再填 decision 会被拦下并说明（改主意：先在候选文件里把它的 `status` 改回 `pending`）。reject 一个已进库的 id 也会被拦：库里的条目要在库文件里下架。
- 库里已有的 id 再 accept 默认被拦（旧条目带着原审核人、日期、名次）；确实要改审，加 `--replace`（只用于候选已是 accepted 的条目），汇总会逐个列出被替换的 id。上一次运行写完库文件、没来得及改候选状态就被中断时，用同样的 `--reviewer`、`--on` 和答案再跑一遍就行（同一个答案得到同一个条目，只补上候选状态，不需要 `--replace`）。
- 库文件和候选文件都是先写同目录临时文件再改名，写到一半被杀或磁盘满，旧文件原样还在；表头缺 `id` 或 `decision` 列、候选文件结构坏了，都是一条清楚的失败，不写任何文件。
- `apply_review.py` 是把审核通过的候选加入正式库的入口。
