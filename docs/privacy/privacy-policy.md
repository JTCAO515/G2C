# Go2China 隐私政策 / Privacy Policy

<!--
同源：本文件是官网 go2china.space/privacy 与 App 内隐私页的唯一文本来源，两处都从这里生成，不各自手写。
原则：只写已经上线的事。尚未开放的能力放在第 12 节「开放后适用」，开放前不对外承诺。
事实来源：出站数据流登记表 docs/privacy/outbound-dataflow.md；PIPIA 增补 docs/privacy/pipia-service-request.md；#225 正式法律相关意见。
发布：JT 本人定 2026-12-01 正式公开（统筹转达）。公开首发（App Store 上架）前另请法律意见复核本文。
运营主体出处：JT 2026-11-09 更正为广州创竞科技有限公司（#225 正文「JT 2026-11-09 事实更正 · 运营主体」、docs/scope.md「处理方与地域」行）；此前 #159 与构建 57 App 内说明写的 Context Jump LLC 是主体假设。#225 正式意见以美国主体为前提的段落是否需补充意见，见 #33 放行清单「需要 JT 确认」第 3 项。
营业执照信息：JT 本人 2026-11-26 提供（统筹转达）。英文名称 JT 原写「Guangzhou Chuangjing Technology Co.LTd」，按通行写法规范为「Guangzhou Chuangjing Technology Co., Ltd.」，只是格式规范，不是改名。
1.2（2026-12-09，构建 100 L 线，Refs #2664）：第 5 节接收方加 DirectMail，第 6 节加新加坡一条，第 12 节加「把手机上的行程信息同步到账号」（P4 #2644）。阿里云一方「阿里云计算有限公司」照中国站公开的《邮件推送服务条款》《阿里云产品服务协议》《阿里云用户协议》原文（2026-12-09 读，见 coord 笔记 research-r2-phase2-directmail-crossborder.md 第 10 节）；协议写以盖章文本为准，PR 审查时由 JT 下载签署件复核。英文法定名称未核实，英文版只写 Alibaba Cloud，不自译。DirectMail 的单独同意与否（E1/E2）、发信记录保存期限（E7）等律师和 JT 答复后再改，见 #2664。
1.3（2026-12-09 起草，构建 100 E-4 #2649）：JT 定「改政策，选C」「不等律师」（coord reminders 326、327）。第 3 节加「为改进服务阅读对话」（目的、去标识办法、读完即删），第 5 节接收方加 Anthropic（美国），第 6 节加美国一条及依据说明，第 7 节加保存期限，第 8 节加撤回同意的办法。JT 12-09 答复「1A 2C 3A」（协助线转达）：阅读电脑在中国大陆，第 6 节照实写从大陆提供到美国；Claude 为个人账号并关闭用于训练，第 5 节写 Anthropic 按个人条款自行处理、不是受托；开读前在 App 内弹单独同意，第 3、6、8 节改为以单独同意为依据、可撤回。审查（#2775 Opus high）后按 P1/P2 改：去标识只写常见格式并照实写认不出的内容，对照表导出后即删，数据经工作人员电脑到 Anthropic，30 天含本机会话记录。第三轮复审（#2775）后补齐单独同意的告知项（第二十三、三十、三十九条）：Anthropic 联系方式 privacy@anthropic.com 与隐私政策网址（2026-12-09 按其隐私政策页核对，上线前再核一次）、向 Anthropic 行使权利的途径、可能含敏感信息的必要性和影响；只读同意之后的对话（PIPIA #2784 第 11 节第 2 项，JT 可改）；App 内撤回标为同意弹窗上线后适用。第 5 节「已关闭」用于改进模型：JT 2026-12-09 原话「已关」（协助线转达）。第 6 节写的 Anthropic 自己的处理目的，按其隐私政策页（2026-12-09）摘要，开读当天再核一次（PIPIA #2784 第 13 节第 4 项）。生效日期在 JT 批准文本后定；按第 11 节，开始阅读之前先提示外部测试者。中国律师意见（B-8）回来后按意见调整，尤其是第 6 节出境机制。
1.4（2026-12-10，构建 100 E1）：JT 定行程不自动保存（coord reminders 579），批准见 reminders 588。第 12 节删去「对话中的行程建议自动保存」；第 3 节写明 Lio 的行程建议不会自动保存，要你确认后才保存；第 12 节「同步到账号」去掉对它的引用。
1.5（2026-12-10，构建 100 E1，Refs #2946）：JT 定「A 到 D 全部同意」并授权协助线定细节（coord reminders 792–794）。第 3 节加「保存在你设备上的信息」（含饮食要求与健康、宗教信息只在设备上的说明），第 7 节加它的保存与清除；App 内隐私摘要「我们处理什么」同步补一句。
1.6（2026-12-10，构建 100 A1，Refs #1883）：JT 定内测到 2026-12-31、期间对所有注册用户开放（ADR-0017，已合并 a9451bcd）。第 2 节改开放范围和到期处理；第 3 节加「登录方式」（把第 12 节的 Apple、Google、邮箱验证码、邮箱 + 密码两条移入正文）；第 5、6 节去掉邮件推送「开放后适用」；第 6 节删去「邮箱登录开放前按法律意见确定是否另取单独同意」一句（JT 2026-12-10「1B」：不等补充法律意见，风险由 JT 承担，ADR-0017 第 3 节①）；第 7 节加内测结束后的处理。位置、记忆建议、问题反馈仍由各自开关和同意控制，未写成已开放。本文需 JT 定稿后才可发布到官网（合并即部署 web/privacy.html）：总控 989 定合并放在 C9 切准入 open 的同一窗口，生效日期那天填，合并前须无占位。位置、记忆建议按总控 989 选甲（总控 994 修正：只不进会用设备位置的插件名单，记忆由 CJ_SIGNIN_POOL_MEMORY_OFF 在使用点关闭），第 6 节该句不改。JT 2026-12-10「7A 8A 9B」（总控 1000）：删除账号前在 App 和官网公告、至少提前 7 天；第 6 节末「公开首发前」改为「App Store 正式上架前」；JT 须看过 1.6 全文并明确同意后才可合并发布。
公开页不出现占位（官网生成器 `scripts/build_privacy_page.cjs --strict`）。
1.8（2026-12-21，Refs #3436、#3378、#3419）：按实际可用性说明头像、变动时间、静音类别、提醒建议、反馈和 Apple 驾车路线。登录及撤回路径按 101 后实际界面更新。独立选择和服务就绪条件仍适用。
依赖（统筹 2026-11-26 按 JT 预授权决定，随 12-01 一起上线）：
- 第 5、6 节 Vercel 香港区域：#1872（`web/vercel.json` 固定 `/api/*` 到 hkg1）须在公开前合并。
- 第 6 节抢先体验申请的境外处理勾选：#1878（政策页与勾选框）随政策一起合并。
- 第 4 节位置精度：#1875（#1833）已随源提交 47c89be1 在香港上线（切换 2026-11-26 09:43Z；S 线读回证据在 [#1833 评论](https://github.com/JTCAO515/G2C/issues/1833#issuecomment-7188449226)：现网镜像 `COARSE_DECIMALS = 3`，三类高德请求和缓存键都是 3 位小数，附近冒烟通过，香港容器日志里没有精确坐标）。
锚点按生成器写法写在对应行的行尾（生成器只给英文版写 id，所以第 12 节中英两条都写）：recipients（第 5 节，避免生成器按节号默认给第 5 节 cross-border）、cross-border（第 6 节）、in-person-services、website-requests、trip-sync（第 12 节）。
-->

- 版本：1.8　生效日期：本版在官网隐私政策页实际公布时（北京时间，最早为 2026 年 12 月 21 日）。不追溯此前的处理。
- Version: 1.8　Effective when published on our website’s privacy policy page (Beijing time, no earlier than 21 December 2026). This version does not apply retroactively.
- 中英文如有不一致，以中文版为准。/ If the Chinese and English versions differ, the Chinese version prevails.

## 1. 我们是谁 / Who we are

Go2China（以下简称「我们」）是帮助外国人在中国办事的本地助手，包括 Go2China iOS App 和网站 go2china.space。运营主体：广州创竞科技有限公司，注册地址：广州市天河区黄埔大道西100号富力盈泰广场A座410A室。联系我们：hello@go2china.space。

Go2China ("we") is a local assistant that helps foreigners get things done in China, made up of the Go2China iOS app and the website go2china.space. Operator: Guangzhou Chuangjing Technology Co., Ltd., registered at Room 410A, Tower A, R&F Yingtai Plaza, No. 100 Huangpu Avenue West, Tianhe District, Guangzhou, China. Contact: hello@go2china.space.

## 2. 适用范围与当前状态 / Scope and current status

本政策适用于 Go2China iOS App 和官网 go2china.space。

- App 目前通过 Apple TestFlight 提供，还没有在 App Store 上架。
- 内测期到 2026 年 12 月 31 日（北京时间）。内测期间分批开放，注册资格和名额以登录页及服务端实际开放情况为准。位置、记忆建议、问题反馈等功能的开放范围取决于你的版本、账号和相关选择。下文标明条件的处理只在条件满足后进行。阅读或关闭更新提示不会改变你的选择。
- 内测期结束后停止新注册；已注册账号可以继续登录使用，最晚到 2027 年 2 月 1 日 0 点（北京时间）。是否删除账号及其数据，由我们另行决定，删除前会通知你（见第 7 节）；账号停用后，你仍可以发邮件到 hello@go2china.space 要求删除。
- 官网目前提供产品介绍、「抢先体验」申请表和网页聊天（`go2china.space/chat`）。
- 你通过我们跳转到第三方平台（例如滴滴、Trip.com、Klook、12306、景点官网）后，由该平台按其隐私政策处理你的信息。

This policy covers the Go2China iOS app and the website go2china.space.

- The app is currently offered through Apple TestFlight. It is not yet on the App Store.
- The beta runs until 31 December 2026 (Beijing time). Access to the beta is being rolled out in phases. Registration eligibility and available places depend on what the sign-in page shows and what the server currently allows. Location, memory suggestions and in-app feedback depend on your version, account and choices. Conditional processing described below starts only when its conditions are met. Reading or dismissing an update notice does not change your choices.
- When the beta ends, no new accounts can be registered; accounts already registered can still be used to sign in, at the latest until 00:00 on 1 February 2027 (Beijing time). Whether accounts and their data will be deleted will be decided separately, and we will notify you before deleting anything (see section 7); after an account stops working you can still email hello@go2china.space to ask us to delete it.
- The website currently offers product information, an early access application form and web chat (go2china.space/chat).
- When we send you to a third-party platform (for example DiDi, Trip.com, Klook, 12306 or an attraction's official site), that platform handles your information under its own privacy policy.

## 3. 我们处理哪些信息、为什么 / What we process and why

| 功能 | 信息 | 目的 |
|---|---|---|
| 账号 | 邀请码或所选登录方式给出的账号编号和邮箱（只保存加密摘要，见下文「登录方式」）、账号标识、最近一次登录时间；登录凭据保存在你设备的钥匙串里 | 登录、区分账号 |
| 设置资料 | 登录后请你填的称呼、出生年月（只有年和月，没有日）；选填：希望 Lio 帮你的方面，以及你勾选的需要（素食、清真、过敏、行动不便、带小孩、带老人，和你自己写的一句话，见下文「设置资料」）。头像功能开放后，还可选填头像（只记你从预设图案里选的是哪一张，不上传照片） | 称呼你、确认你年满 18 周岁、在账号中显示所选头像和资料，供你查看、修改和删除 |
| 和 Lio 对话、规划行程 | 你发送的文字；Lio 的回答；你保存的行程（Lio 在对话中给出的行程建议不会自动保存到你的行程，要你确认后才保存） | 生成回答、规划和保存行程 |
| 记忆 | 你同意记忆建议后，Lio 会根据对话提出可以记住的偏好与事实（为此对话内容会发给 AI 模型）。这些候选随你的账号保存在服务器上；你点「记住」后才成为记忆、用于以后的对话 | 跨对话记住你，你可以查看、修改和删除记忆；Lio 不会把健康、宗教方面的信息建议为记忆，已记住的这类内容也不会交给 AI 模型 |
| 更新时间 | 资料和可见记忆最近变动的时间（如有记录） | 在「我的」显示更新时间。两者都有时显示较晚的时间。更换头像不改资料更新时间。记忆更新时间不指明改了哪一条，也不表示回答用过记忆 |
| 翻译 | 你输入的文字、录下的语音、拍摄或选择的图片（上传前去掉照片里的位置等元数据） | 翻译、朗读 |
| 点餐 | 菜单照片（服务器不保存照片） | 识别并解释菜品 |
| 打车 | 搜索词、上车点和目的地；选「当前位置」时为设备精确位置 | 查询地点、估价、生成滴滴叫车链接，以及你选择的驾车路线预览（见第 4 节） |
| 附近和「我在哪」 | 设备位置（发给地图服务前降到约 100 米精度） | 查找附近的地点或当前位置的地址 |
| 其他工具 | 城市、地点名、酒店地标、航班号、出行日期等你输入的查询条件 | 查询地点、路线、天气、汇率、航班、火车、酒店 |
| 景点预约提醒 | 你选的景点和日期 | 在你的设备上按时提醒（本机通知，不发给我们的服务器） |
| 对话里的提醒偏好 | 仅在你开启 AI 处理并在「提醒」中选择「与 Lio 分享静音类别」后，新消息才附带当前账号关闭的提醒类别（含默认关闭项），不含具体提醒内容 | 香港服务保存类别，并在适用的回答中告诉模型，减少主动提醒。你主动问、涉及安全或合法停留，或行程无法执行时，Lio 仍可提示 |
| 保存在你设备上的信息 | 出示卡上的预订姓名、常用药、过敏和病况、儿童年龄、口味、饮食要求（如清真、素食）、常用币种和支付钱包；医疗卡（血型、过敏、用药、病史、紧急联系人、保险）；回酒店卡上的酒店名称、地址、房间号和你填的酒店电话；离线路书、已存计划和行程首页上你填的抵达日、城市、航班或车次；翻译记录、打车常用地点、旅行印章、国籍和入境清单进度；紧急求助页里写的草稿 | 在你的设备上显示和离线使用。保存在设备上的这些内容不会上传到我们的服务器，也不会发给 AI 模型。你使用相关功能时发出的内容，按本节对应各行处理：例如打车回酒店时，酒店名称和位置会作为目的地发出；补全路书地点说明时，会发出地点名称和城市；行程首页上的城市和日期会预填进酒店、火车和景点预约的查询。点餐时按你的过敏和饮食要求提醒菜品，是在设备上比对的，只发送菜单照片。其中写在出示卡和医疗卡上的用药、过敏、病况和饮食要求（如清真）只存在你的设备上，可能涉及你的健康或宗教信仰，我们看不到；你在设置资料里另行勾选并同意保存的需要不在此列（见下文「设置资料」）。 |
| 问题反馈 | App 内反馈开放后，“没帮上”和补充说明分别提交。每次发送前都单独征得你的同意。反馈内容、相关提问编号、提交时间和关联处理记录随账号保存在香港。请勿填写个人信息 | 排查问题。拒绝不影响使用。也可在内测群或通过 hello@go2china.space 反馈 |
| 用量与诊断 | 用量计数、错误记录 | 额度控制、排查故障 |
| 改进服务（需你单独同意） | 从 Lio 对话里抽取的一部分（你发的文字和 Lio 的回答），先去标识 | 由我们的工作人员阅读，或用 AI 分析，找出 Lio 答错或没帮上的地方，用来改进 Lio（见本节下文「为改进服务阅读对话」） |
| 官网抢先体验申请 | 称呼、邮箱、得知渠道、所在国家、计划出行时间、目的地、需求、备注 | 处理你的申请、通过邮件联系你 |
| 和我们的邮件往来 | 你发给 hello@go2china.space 的邮件内容与邮箱地址 | 回复你 |

| Feature | Information | Purpose |
|---|---|---|
| Account | Invite code, or the account ID and email given by the sign-in method you choose (we keep only a keyed digest, see "Signing in" below), account identifier, time of your latest sign-in; sign-in credentials stay in your device keychain | Sign-in, keeping accounts apart |
| Your profile | The name you ask Lio to call you and your birth month and year (no day), asked after you sign in; optionally, what you want Lio to help with and the needs you tick (vegetarian, halal, allergies, limited mobility, travelling with children or older people, and one line in your own words; see "Your profile" below). Where available, you can also pick an avatar from our presets (we keep only which one you picked, no photo is uploaded) | Addressing you, checking that you are 18 or over, showing your selected avatar and profile in your account so you can view, change and delete them |
| Chatting with Lio, planning trips | Text you send; Lio's replies; trips you save (trip suggestions Lio makes in chat are not saved to your trip automatically; they are saved only after you confirm) | Replies, planning and saving trips |
| Memory | If you agree to memory suggestions, Lio suggests preferences and facts it could remember from your chats (the chat content goes to the AI model for this). These suggestions are stored on our servers with your account; they become memories used in later chats only when you tap Remember | Remembering you across chats; you can view, edit and delete memories. Lio does not suggest health or religious information as memories, and any such memory is not given to the AI model |
| Update times | When your profile and visible memories last changed, where recorded | Me shows the later time if both are known. Changing your avatar does not change the profile time. The memory update time does not identify an item or show that a reply used a memory |
| Translation | Text you type, voice you record, photos you take or choose (location and other metadata removed before upload) | Translating and reading aloud |
| Menu | Menu photos (our server does not keep them) | Reading and explaining dishes |
| Taxi | Search terms, pickup and destination; your precise device location when you choose "Current location" | Finding places, fare estimates, DiDi ride links and driving route previews you choose (section 4) |
| Nearby and “Where am I?” | Your device location (reduced to about 100 m before it goes to the map service) | Finding nearby places or your current address |
| Other tools | City, place names, hotel landmarks, flight numbers, travel dates and other search terms you enter | Places, routes, weather, exchange rates, flights, trains, hotels |
| Sight booking reminders | The sight and date you choose | Reminders on your device (local notifications, not sent to our servers) |
| Reminder preferences in chat | New messages include muted categories only if AI processing is on and you choose “Share muted categories with Lio” in Reminders. This includes categories that are off by default and excludes reminder details | Our Hong Kong service stores the categories and tells the model when applicable to limit unsolicited reminders. Lio may still mention them if you ask or if safety, legal stay limits or a workable itinerary require it |
| Information kept on your device | Your booking name, regular medicines, allergies, conditions, child's age, taste, dietary needs (such as halal or vegetarian), usual currency and payment wallet on the show cards; your medical card (blood type, allergies, medicines, medical history, emergency contact, insurance); the hotel name, address, room number and the hotel phone you enter on the back-to-hotel card; offline roadbooks, saved plans, and the arrival date, cities and flight or train numbers you enter on the trip home; translation history, recent taxi places, travel stamps, nationality and arrival checklist progress; drafts you write on the emergency help page | Showing them on your device and using them offline. What is kept on your device is not uploaded to our servers or sent to AI models. What a feature sends when you use it is handled as the matching row of this section says: for example, when you take a taxi back to your hotel, the hotel's name and location are sent as the destination; when roadbook place notes are filled in, place names and the city are sent; and the cities and dates on the trip home are pre-filled into hotel, train and sight booking searches. When the menu helper flags dishes against your allergies and dietary needs, the matching happens on your device and only the menu photo is sent. The medicines, allergies, conditions and dietary needs (such as halal) on your show cards and medical card stay only on your device; they may reveal your health or religious beliefs, and we cannot see them. Needs that you separately tick and agree to save in your profile are not covered by this (see "Your profile" below). |
| Feedback | Where available, “Not helpful” and optional details are separate reports. We ask for your consent before each submission. We store your report, the related question ID, submission time and linked processing records with your account in Hong Kong. Please leave out personal information | Investigating issues. Declining does not affect your use of the app. You can also use the beta group or email hello@go2china.space |
| Usage and diagnostics | Usage counts, error records | Quotas, troubleshooting |
| Improving the service (only with your separate consent) | A sample of Lio chats (what you sent and Lio's replies), de-identified first | Read by our staff or analysed with AI to find where Lio got things wrong or did not help, so we can improve Lio (see "Reading chats to improve the service" below in this section) |
| Website early access application | Name, email, how you heard of us, country, planned travel time, destinations, needs, notes | Handling your application and contacting you by email |
| Emails with us | The content of emails you send to hello@go2china.space and your email address | Replying to you |

**我们不收集**护照号等证件号码、支付卡号和你的通讯录；App 内不付款。我们不出售你的个人信息，也不用于广告。除了「设置资料」里由你勾选并同意保存的几项，请不要在对话、翻译或申请表里填写健康、证件、宗教等敏感信息，或可识别他人的信息。

**We do not collect** passport or other ID numbers, payment card numbers, or your contacts, and nothing is paid for in the app. We do not sell your personal information or use it for advertising. Apart from the items you tick and agree to save in your profile, please do not enter health, ID or religious information, or information that identifies other people, in chats, translation or application forms.

**设置资料**：登录后，App 会请你填称呼和出生年月，这两项必填；出生年月显示你未满 18 周岁的，不能继续，这次填写的内容不保存。下一屏选填，可以整屏跳过。其中「有什么需要记在你的资料里」的几项属于或可能属于敏感个人信息：清真可能显示你的宗教信仰，过敏和行动不便属于健康信息，带小孩、带老人涉及与你同行的人，你写的那句话里也可能有这类内容。只有你勾选了某一项，我们才保存这一项；勾选就是你对保存这一项的单独同意，我们逐项记下同意的时间和当时显示的说明版本；改了自己写的那句话，会重新记一次。不勾、跳过都不保存，也不影响你使用其他功能。保存的目的是把你告诉我们的这些情况留在你的账号里，供你查看、修改和删除，它们不是使用 App 所必需的；对你的主要影响是这些内容会和你的账号一起留在我们位于中国香港的服务器和备份里。请只填你自己愿意告诉我们的内容；涉及同行人的，先征得他们同意，不要写他们的姓名或证件信息。头像功能开放后，你还可以从我们提供的几张图案里选一张作为头像，选填，我们只记你选的是哪一张，随时可以在「我的」里换掉或去掉。设置资料不对其他用户展示，不出售，不用于广告。目前这些内容只保存和显示，还不会发给 AI 模型。如果以后要随对话发给阿里云百炼或 DeepSeek 用于生成推荐，需要另改本政策并再次提示。

**行程提醒**：提醒建议功能开放且允许 AI 处理时，我们会从香港向中国大陆的 DeepSeek 发送提醒类别、所需事实（如参观日期、放票或末班时间）、来源标题、按钮名和语言，用于撰写提醒卡末尾的建议。不发送账号、行程编号、行程项名、对话或记忆。本机通知不经过模型。

**生成式 AI 说明与不用于模型训练**：Lio 的对话回答、行程规划、翻译和菜单解释均通过生成式 AI 辅助生成，线上实时处理由第 5 节列明的生产模型服务商（阿里云百炼和 DeepSeek）完成。内部离线评测体系使用五家白名单供应商（DeepSeek、阿里云百炼、OpenAI、Google Gemini、腾讯混元），仅用于离线合成题或质量基准评估，不接入生产实时用户对话路由；Anthropic 已从该离线评测白名单移除运行时依赖，且无生产实时对话出站流量（第 5 节中 Anthropic 的历史条款仅在后台正式开启单独同意抽样前留作说明）。AI 生成的内容可能有误，不构成医疗诊断、处方或法律建议，出行、安全、医疗和票务等重要事项请务必以官方渠道为准。如发现回答不准确、不安全、越界或不当，你可以使用回答下方的「没帮上」与可选「补充说明」反馈入口（每次发送前单独征得你的同意，仅携带必要提问编号与你填写的说明，请勿填写个人信息），或发邮件至 `hello@go2china.space` 告知我们。我们不使用你的对话、行程、记忆或设置资料训练自研模型，也不授权第 5 节所列生产模型服务商按企业接口条款使用你的输入内容训练模型（服务端调用不附带你的账号、邮箱或手机号）。

**为改进服务阅读对话**：只有你在 App 内单独同意后，我们才会读取你的对话；不同意不影响你使用任何功能。在同意的账号里，我们只从你同意之后的对话中不定期抽取一小部分（每次约 100 段对话），只取你发的文字和 Lio 的回答，不取你已记住的记忆。抽出的对话先在我们位于中国香港的服务器上由程序去标识，再传到我们工作人员在中国大陆的工作电脑上，由他们阅读，或者用 Anthropic 的 AI 模型 Claude 分析（见第 5、6 节），找出 Lio 答错或没帮上的地方。去标识只处理常见格式：
- 邮箱、常见格式的电话号码、证件号、银行卡号，换成占位词；
- 程序认出的谈到健康或宗教信仰的句子，整句换成占位词；
- 单独记录的位置坐标只保留到约 1 公里；
- 账号和对话编号换成这一批内部的序号，对照关系在导出后立即删除。

程序认不出的内容会原样留下，例如人名、你在对话里写的住址或酒店名、较短或带括号的电话号码，以及换了说法的健康或宗教信息。这些内容会随样本一起被阅读，也会发给 Anthropic。阅读的人不会尝试辨认你是谁，留下的统计和测试题里也不会有这些内容。健康、证件、宗教信息仍请不要写在对话里（见上文）。

我们不把这些对话用来推断你个人的情况，也不用来训练 AI 模型。读完、归纳出错误类型后，我们手里的这份副本立即删除，包括阅读时在工作电脑上留下的记录，最长保存 30 天（见第 7 节）；Anthropic 一侧的保存见第 5 节。之后只留下不含个人信息的统计，以及改写成虚构内容的测试题。你可以随时撤回这项同意（见第 8 节）。

**Your profile**: after you sign in, the app asks for the name you want Lio to call you and your birth month and year. Both are required. If the month and year show that you are under 18, you cannot continue and nothing you entered that time is saved. The next screen is optional and can be skipped entirely. The items under "Anything to note in your profile?" are, or may be, sensitive personal information: halal may reveal your religious beliefs, allergies and limited mobility are health information, travelling with children or older people concerns the people with you, and the line you write yourself may contain such information too. We save an item only if you tick it. Ticking it is your separate consent to saving that item, and we record, item by item, when you consented and which version of the explanation you were shown; if you change the line you wrote, we record it again. Nothing unticked or skipped is saved, and saying no does not stop you using any other feature. We save these to keep what you have told us with your account, where you can view, change and delete it; they are not needed to use the app. The main effect on you is that they stay with your account on our servers in Hong Kong, China and in our backups. Please enter only what you want to tell us; if it concerns someone travelling with you, ask them first, and do not write their names or ID details. Where available, you can also pick an avatar from the pictures we provide. This is optional. We keep only which one you picked, and you can change or remove it in Me at any time. Your profile is not shown to other users, not sold and not used for advertising. For now this is only stored and displayed and is not sent to AI models. Sending it with chats to Alibaba Cloud Model Studio or DeepSeek later would need this policy changed and a new notice.

**Trip reminders**: When reminder suggestions are available and AI processing is allowed, our Hong Kong service sends DeepSeek in mainland China the reminder category, necessary facts (such as a visit date, booking release time or last departure), source title, button label and language to write a closing suggestion, without account IDs, trip IDs or trip item names. No chats or memories are sent for this. Local notifications do not use the model.

**Generative AI and no model training**: Lio's chat replies, trip planning, translation and menu explanations are generated with generative AI via our live production model providers listed in section 5 (Alibaba Cloud Model Studio and DeepSeek). Our internal offline evaluation whitelist covers five providers (DeepSeek, Alibaba Cloud Model Studio, OpenAI, Google Gemini and Tencent Hunyuan) for offline synthetic benchmarks only and is isolated from live production user chat routing; Anthropic's runtime dependency has been removed from that offline whitelist and receives zero live production chat traffic (its section 5 entry applies only if separately consented error-analysis export is ever started). AI-generated outputs may be inaccurate and do not constitute medical diagnosis, prescription or legal advice; always verify travel, safety, medical and ticketing details with official sources. If an AI output is inaccurate, unsafe, inappropriate or overreaches into medical or legal advice, you can use the "Not helpful" and optional details feedback controls under the reply (each submission asks for your consent and sends only the related question ID and the details you enter—please leave out personal information), or email `hello@go2china.space`. We do not use your chats, trips, memories or profile to train our own AI models, and we do not authorize the production model providers in section 5 to train models on your inputs under enterprise API terms (server API calls carry no account ID, email or phone number).

**Reading chats to improve the service**: we read your chats only after you give your separate consent in the app; saying no does not stop you using any feature. From accounts that have consented, we take a small sample from time to time, only from chats after you consented (about 100 conversations each time), using only what you sent and Lio's replies, never the memories you saved. A program first de-identifies the sample on our servers in Hong Kong, China. It then goes to our staff's work computers in mainland China, where they read it or analyse it with Anthropic's AI model Claude (see sections 5 and 6) to find where Lio got things wrong or did not help. De-identification only handles common formats:
- email addresses, phone numbers in common formats, ID numbers and bank card numbers are replaced with placeholders;
- whole sentences the program recognises as being about health or religious belief are replaced with a placeholder;
- location coordinates recorded on their own are kept only to about 1 km;
- account and conversation identifiers are replaced with numbers used only within that sample, and the link between them is deleted as soon as the sample is exported.

Anything the program does not recognise stays as it is, for example names, a home or hotel address you wrote in the chat, short phone numbers or ones written with brackets, and health or religious information put in other words. That content is read with the sample and also goes to Anthropic. Whoever reads the sample does not try to work out who you are, and none of it goes into the statistics or test questions that remain. Please still do not write health, ID or religious information in chats (see above).

We do not use these chats to draw conclusions about you personally, and we do not use them to train AI models. Once the sample has been read and the errors sorted into types, our copy is deleted at once, including any records left on work computers while reading, and it is never kept longer than 30 days (see section 7); Anthropic's own retention is set out in section 5. All that remains is statistics with no personal information and test questions rewritten with made-up content. You can withdraw this consent at any time (see section 8).

**登录方式**：

- **用 Apple、Google 或邮箱验证码登录**：除了邀请码，你可以选择用 Apple、Google 或邮箱验证码登录。登录方式给出的账号编号和邮箱，我们只保存加密摘要，不保存原文；另外记录最近一次登录时间。某个邮箱已经属于一个账号时，要先输入发到这个邮箱的验证码，新的登录方式才会关联到该账号，不会自动合并。邮箱验证码是 6 位数，10 分钟内有效，最多试 5 次；我们只保存验证码的加密摘要。用 Apple 的「隐藏我的邮件」时，Apple 给出的中转邮箱不用来关联账号，我们也不会主动给它发信。验证码邮件由阿里云计算有限公司的邮件推送服务（DirectMail）发出，服务地域是新加坡：发送时，你的邮箱地址、验证码和邮件语言（支持中文、英文、法语、日语、俄语、西班牙语和韩语）从我们位于中国香港的服务器传到新加坡，只用于发送这封邮件；邮件采用固定模板的精简 HTML 与配套纯文本格式，不含外部图片、不含外链、不带点击跟踪，回复支持邮箱为 `admin@go2china.space`；阿里云会保存发信记录（控制台发送详情最多可查 30 天、发送数据汇总最多可查 90 天，具体保留期限由阿里云确定）。用 Google 或 Apple 登录时，登录过程在你的设备上由 Google 或 Apple 处理；我们的服务器只从它们那里下载公开的验证密钥，不向它们发送你的信息。注销账号时，我们会请 Apple 撤销本 App 的「通过 Apple 登录」授权：App 从 Apple 取得一次性授权码交给我们的服务器，服务器凭它向 Apple 撤销登录令牌。这项功能默认关闭，开通后生效；如果一次撤销没有成功，令牌加密后最多保存 7 天用于重试，撤销成功后立即销毁。保存期限：登录方式的绑定保存到你注销账号，注销时删除，账号编号作废、不再分配给别人；验证码和一次性登录参数在过期 24 小时后删除。
- **邮箱 + 密码登录**：你可以给账号设一个密码，之后用邮箱和密码登录。我们只保存密码的加盐单向哈希，不保存密码本身，也无法把哈希还原成你的密码。连续输错 5 次会暂时锁定这个账号的密码登录：第一次锁 15 分钟，之后再错逐次延长，最长 4 小时；你随时可以用发到你邮箱的验证码重设密码。设置或重设密码后，其他设备上的登录会全部退出。通过网页设置、重设密码或使用密码登录时，密码会经 Vercel 托管的官网接口转发至我们在中国香港的服务器。密码哈希只在我们的香港服务器上处理和保存。密码哈希保存到你注销账号，注销时和登录方式一起删除；重设密码时旧哈希被覆盖，不保留历史。输错次数和锁定截止时间随哈希保存，登录成功或重设密码后清零。

**Signing in**:

- **Sign-in with Apple, Google or an email code**: besides an invite code, you can choose to sign in with Apple, Google or a code sent to your email. For the account ID and email that a sign-in method gives us, we keep only a keyed digest, not the original, together with the time of your latest sign-in. If an email address already belongs to an account, a new sign-in method is linked to that account only after you enter a code sent to that address; accounts are never merged automatically. An email code has 6 digits, is valid for 10 minutes and allows at most 5 tries; we keep only a keyed digest of it. If you use Apple's Hide My Email, the relay address Apple gives us is not used to link accounts, and we never send mail to it on our own initiative. Code emails are sent by Alibaba Cloud's DirectMail service, with Singapore as its service region: when a code is sent, your email address, the code and the email language (supporting English, Chinese, French, Japanese, Russian, Spanish and Korean) go from our servers in Hong Kong, China to Singapore, only to send that email. The email uses a fixed compact HTML and matching plain-text template with no external images, no links and no click tracking, with `admin@go2china.space` as the reply support address; Alibaba Cloud keeps sending records (console send details viewable for up to 30 days and aggregate statistics up to 90 days; exact retention is set by Alibaba Cloud). When you sign in with Google or Apple, the sign-in is handled by Google or Apple on your device; our servers only download their public verification keys and send them none of your information. When you close your account, we ask Apple to revoke this app's Sign in with Apple authorization: the app gets a one-time authorization code from Apple and passes it to our servers, which use it to revoke the sign-in token with Apple. This is off by default and applies once it is turned on; if a revocation fails, the token is kept encrypted for at most 7 days to retry, and destroyed as soon as the revocation succeeds. How long we keep it: sign-in method bindings are kept until you close your account and then deleted, and the account ID is retired and never given to anyone else; codes and one-time sign-in values are deleted 24 hours after they expire.
- **Email + password sign-in**: you can set a password for your account and then sign in with your email and that password. We keep only a salted one-way hash of it, never the password itself, and the hash cannot be turned back into your password. After 5 wrong passwords in a row, password sign-in for that account pauses for a while: 15 minutes at first, longer after each further failure, at most 4 hours. You can reset your password at any time with a code sent to your email. Setting or resetting a password signs you out on every other device. When you set or reset a password or sign in with a password on the web, our website endpoint hosted by Vercel forwards the password to our servers in Hong Kong, China. The password hash is processed and stored only on our servers in Hong Kong. The hash is kept until you close your account, then deleted together with your sign-in methods; resetting your password overwrites the old hash, and no history is kept. The wrong-password count and lock-out time are kept with the hash and cleared on a successful sign-in or a reset.

**网页聊天**：在 `go2china.space/chat` 上可以用与 App 相同的账号（Apple、Google、邮箱验证码或邮箱密码）和 Lio 对话、查看对话记录和确认行程修改。浏览器把登录信息、你的对话和行程操作发给官网接口（由 Vercel 托管，运行在香港区域），接口转发到我们在香港的服务器，并把回答传回浏览器。官网接口不保存、也不记录这些内容。这些对话和行程与在 App 里一样，保存在我们位于中国香港的服务器，并照第 5 节发给 AI 模型服务。网页上的登录凭据保存在你浏览器里一个加密、只有官网接口能读的 cookie 中，最长 7 天，退出登录时清除。登录过程中另有一个加密 cookie，最长约 10 分钟，用完即清除。浏览器还会暂存正在发送的消息编号、所选对话等临时信息；你选的语言保存在浏览器本地，会一直保留，直到你清除浏览器数据。选择用 Apple 或 Google 登录时，浏览器会加载对方的登录脚本，对方会得到你的 IP 地址和浏览器信息。网页聊天不读取你的位置。

**Web chat**: at go2china.space/chat you can use the same account as in the app (Apple, Google, an email code or an email and password) to chat with Lio, read your chat history and confirm trip changes. Your browser sends your sign-in details, your messages and trip actions to our website endpoint (hosted by Vercel and run in its Hong Kong region), which forwards them to our server in Hong Kong and passes the replies back. The endpoint does not store or log their content. These chats and trips are kept on our servers in Hong Kong, China, as in the app, and go to the AI model services as set out in section 5. On the web your sign-in credential is kept in an encrypted cookie in your browser that only our website endpoint can read, for at most 7 days and cleared when you sign out. While you are signing in there is also a second encrypted cookie, kept for at most about 10 minutes and cleared once used. Your browser also keeps temporary details such as the ID of a message being sent and the selected chat; the language you choose is saved in your browser and stays until you clear your browser data. If you choose to sign in with Apple or Google, your browser loads their sign-in script and they receive your IP address and browser information. Web chat does not read your location.

## 4. 位置 / Location

- 只有你在 App 里同意并授予 iOS 定位权限后，打车、附近和「我在哪」才会读取设备位置。每次只读一次，不在后台持续定位。
- 使用当前位置叫车时，香港服务把精确上车点发给滴滴，用于当次请求。我们不记录或保存精确位置。用于就近搜索的位置降到约 100 米精度。查找附近或使用「我在哪」时，香港服务将位置降到约 100 米精度再发给高德。
- 驾车路线预览开放后，每次由你选择是否预览。只有你选择预览，App 才会直接把起点和终点坐标发给 Apple 地图计算路线。手动选点也会发送。若使用当前位置，上车点可能是精确位置。你可以跳过预览。
- 位置不和你的账号一起保存，不写入记忆，也不发给 AI 模型。查找附近时，服务器会在内存里按降精度后的位置短暂缓存查询结果（约 1 分钟），不与账号关联。
- 可以在 App 设置的「位置」里撤回，或在 iOS 设置里关闭 Go2China 定位权限。其他功能照常可用，打车仍可手动选点。

- Taxi, Nearby and “Where am I?” read your location only after you agree in the app and grant iOS permission. The app reads it once per use and never tracks it in the background.
- When you use your current location for a ride, our Hong Kong service sends the precise pickup to DiDi for that request. We do not log or store your precise location. We reduce location to about 100 m for proximity searches. For Nearby and “Where am I?”, our Hong Kong service reduces location to about 100 m before sending it to AMap.
- Where driving route previews are available, you choose each time. Only if you request a preview does the app send pickup and destination coordinates directly to Apple Maps to calculate the route. This includes manually selected points. Your current location may give a precise pickup. You can skip the preview.
- Your location is not stored with your account, not saved to memory, and not sent to the AI model. For Nearby, our server briefly caches results in memory by the reduced location (about 1 minute), not linked to your account.
- Withdraw location access under Location in the app’s settings or in iOS Settings. Other features keep working. You can still select places manually for a ride.

## 5. 我们与谁共享 / Who we share with {#recipients}

我们只把完成你所用功能需要的信息发给下列接收方。我们不接入第三方广告、跨应用追踪或商业统计 SDK，不进行跨应用追踪。发给阿里云百炼、DeepSeek、高德、滴滴、飞常准、Anthropic 的请求不带你的账号，也不单独附上你账号的邮箱或手机号（你自己写在对话里的内容，发给 Anthropic 前怎么处理见第 3 节）。

We send each recipient only what the feature you use needs. We do not integrate third-party advertising, cross-app tracking or commercial analytics SDKs, and we do not track you across apps or websites. Requests to Alibaba Cloud Model Studio, DeepSeek, AMap, DiDi, VariFlight and Anthropic do not include your account and do not attach your account's email or phone number (for what you write in chats yourself, section 3 explains how it is handled before it goes to Anthropic).

| 接收方 / Recipient | 所在地 / Location | 收到什么 / What they receive | 用途 / Purpose |
|---|---|---|---|
| 阿里云（中国香港）/ Alibaba Cloud (Hong Kong) | 中国香港 / Hong Kong, China | 服务器与每日备份上的全部数据 / All data on our servers and daily backups | 代我们托管 / Hosting on our behalf |
| 阿里云百炼（通义千问）/ Alibaba Cloud Model Studio (Qwen) | 中国大陆北京 / Beijing, mainland China | 对话文字和行程内容，以及适用时关闭的提醒类别；翻译的文字、语音、图片；菜单照片；打车、酒店、地铁周边的搜索结果里的地点名和地址（用于生成英文名）；路书里的地点名、营业时间和地铁站名 / Chat text and trip content, including muted reminder categories where applicable; text, voice and images for translation; menu photos; place names and addresses in taxi, hotel and metro-nearby search results (to produce English names); place names, opening hours and station names in roadbooks | 生成回答、翻译、识别菜单、生成地点英文名和路书地点说明 / Replies, translation, menu reading, English place names and roadbook place descriptions |
| DeepSeek（杭州深度求索人工智能基础技术研究有限公司）/ DeepSeek (Hangzhou DeepSeek Artificial Intelligence Co., Ltd.) | 中国大陆 / Mainland China | 部分 Lio 聊天回答所需的对话文字、行程内容、地点和日期、你已记住的记忆，以及工具返回的公开信息，适用时还包括关闭的提醒类别。提醒建议所需字段见第 3 节 / For some Lio chat replies: chat text, trip content, places and dates, memories you saved, and public information returned by tools, plus muted reminder categories where applicable. See section 3 for reminder suggestion fields | 生成 Lio 的聊天回答，以及开放后的提醒建议 / Lio chat replies and reminder suggestions where available |
| 高德地图开放平台 / AMap (Gaode) | 中国大陆 / Mainland China | 地点和路线查询词、城市、酒店地标、火车出发日期；附近和「我在哪」降到约 100 米精度的设备位置 / Place and route queries, city, hotel landmarks, train departure dates; your device location reduced to about 100 m for Nearby and “Where am I?” | 地点、路线、天气、酒店、火车、附近 / Places, routes, weather, hotels, trains, Nearby |
| 滴滴出行 / DiDi | 中国大陆 / Mainland China | 打车搜索词、上车点（可为设备精确位置）、目的地 / Taxi search terms, pickup (may be your precise device location), destination | 估价、生成叫车链接；你在滴滴 App 里下单付款 / Estimates and ride links; you book and pay in the DiDi app |
| 飞常准 / VariFlight | 中国大陆 / Mainland China | 航班号、机场、日期 / Flight number, airports, date | 航班查询 / Flight lookup |
| Vercel Inc. | 美国公司；官网接口运行在 Vercel 香港区域，静态页面与平台访问日志不受该区域设置控制 / A US company; website endpoints run in Vercel's Hong Kong region, while static pages and platform access logs are not bound to that region | 官网访问、你在官网提交的申请，以及网页聊天时的登录信息（登录令牌或邮箱、密码、验证码）、对话文字与回答、行程内容（我们的接口代码转发时不保存、不记录原文；Vercel 平台记录 IP、路径等访问信息）/ Website visits, applications you submit, and, for web chat, your sign-in details (sign-in token, or email, password and code), chat messages and replies and trip content (our endpoint code forwards them without storing or logging them; the Vercel platform logs access details such as IP address and path) | 代我们托管官网、表单接口和网页聊天接口 / Hosting the website, its form endpoints and the web chat endpoint on our behalf |
| Jotform Inc. | 美国 / United States | 抢先体验申请的全部字段 / All fields of the early access application | 代我们保存和管理抢先体验申请 / Storing and managing early access applications on our behalf |
| Spacemail（Spaceship 旗下邮箱服务）/ Spacemail (Spaceship's email service) | 服务商位于美国，邮件可能存储在中国境外 / Provider based in the United States; emails may be stored outside China | 你和 hello@go2china.space 之间的邮件 / Emails between you and hello@go2china.space | 收发邮件 / Sending and receiving email |
| 阿里云计算有限公司（邮件推送，服务地域：新加坡）/ Alibaba Cloud DirectMail, provided by the Alibaba Cloud company named in the Chinese version of this policy | 新加坡（服务地域）/ Singapore (service region) | 你的邮箱地址、验证码和邮件语言（7 种支持语言之一）/ Your email address, the code and the email language (one of 7 supported languages) | 发送登录与验证邮件（邮箱验证码登录、创建账号、关联登录方式、重设密码）。邮件采用固定模板的精简 HTML 与配套纯文本，无外链、无外部图片、不带点击跟踪，回复支持邮箱为 `admin@go2china.space`；阿里云会保存发信记录（控制台明细最多查 30 天、汇总查 90 天，具体保存期限由阿里云确定）/ Sending sign-in and verification emails (email code sign-in, creating an account, linking sign-in methods, password resets). The email uses a fixed compact HTML and matching plain-text template with no links, no external images and no click tracking, with `admin@go2china.space` as reply support; Alibaba Cloud keeps sending records (console details up to 30 days and summary up to 90 days; exact retention is set by Alibaba Cloud) |
| Anthropic, PBC（已从公开发售白名单移除，无生产出站流量）/ Anthropic, PBC (removed from public-launch whitelist; zero production outbound traffic) | 美国 / United States | 历史条款留存说明：当前无任何生产出站流量；原仅拟在单独同意后用于去标识抽样分析 / Historical disclosure retained for auditability: zero production outbound traffic; previously scoped only for separately consented de-identified review | 已从公开发售供应商白名单停用并移除运行时依赖；如历史测试曾启用单独同意，其联系方式仍为 privacy@anthropic.com，隐私政策见 https://www.anthropic.com/legal/privacy / Retired from our public-launch whitelist with runtime dependencies removed; historical reference contact remains privacy@anthropic.com and privacy policy https://www.anthropic.com/legal/privacy |
| Apple | 美国等 / United States and elsewhere | 通过 TestFlight 分发 App；你在 TestFlight 里提交的反馈和崩溃报告；App 内地图由 Apple MapKit 显示，你选择预览驾车路线时还包括起点和终点坐标 / App distribution through TestFlight; feedback and crash reports you submit in TestFlight; in-app maps shown by Apple MapKit, plus pickup and destination coordinates when you choose a driving route preview | 按 Apple 的隐私政策处理 / Handled under Apple's privacy policy |

**你点开的第三方链接**：打开 Trip.com（酒店、火车、机票、景点）时，链接里会带上你查询的城市、酒店、日期和人数；打开滴滴叫车链接时带上车点和目的地坐标；打开高德地图或 Apple 地图导航时带目的地坐标或站名；打开 Klook、12306 和景点官网的链接不带你的信息。打开后由对方按其隐私政策处理。

**Third-party links you open**: Trip.com links (hotels, trains, flights, attractions) carry the city, hotel, dates and number of guests you searched for. DiDi ride links carry the pickup and destination coordinates. Navigation links to AMap or Apple Maps carry the destination coordinates or station name. Links to Klook, 12306 and attraction sites carry none of your information. Once opened, that service handles your information under its own policy.

## 6. 存放地点与跨境 / Where data is stored and cross-border transfers {#cross-border}

你的账号、对话、行程和记忆存放在我们位于中国香港的服务器，每日备份存放在中国香港的对象存储。你的信息会在中国大陆与境外之间传输：

- 你在中国大陆使用 App 时，信息从大陆传到香港。
- 生成回答、翻译、识别菜单、生成地点英文名和路书地点说明时，相关内容从香港发到北京的阿里云百炼（部分 Lio 聊天回答发到位于中国大陆的 DeepSeek）；使用地点、路线、打车、附近、航班工具时，查询条件从香港发到位于中国大陆的高德、滴滴、飞常准。
- 第 3 节所列提醒类别及建议所需字段按第 5 节所列用途从香港发往中国大陆。选择驾车路线预览时，设备会直接把两端坐标发给 Apple 地图，由 Apple 按其隐私政策处理（见第 4、5 节）。
- 用网页聊天时，你的登录信息、对话和行程操作经 Vercel（美国公司）的香港区域转到我们在香港的服务器。
- 官网抢先体验申请先传到中国香港处理（官网接口由 Vercel 托管，运行在香港区域），再转给位于美国的 Jotform；你和我们的邮件由位于美国的 Spacemail 收发，可能存储在中国境外。
- 用邮箱验证码或邮箱密码登录时，发送登录与验证邮件，你的邮箱地址、验证码和邮件语言从香港发到新加坡的阿里云邮件推送。
- 为改进服务，在你单独同意后，去标识后的一小部分对话文字从香港传到我们工作人员在中国大陆的电脑，再从中国大陆提供给位于美国的 Anthropic（见第 3 节）。
- 提交抢先体验申请前，请你勾选「同意传到中国大陆以外（中国香港和美国）处理」；不勾选无法提交。

**设置资料中的敏感项**：你勾选保存的需要，存放和备份都在中国香港；你在中国大陆填写时会从大陆传到香港。处理依据是你勾选时给出的单独同意（《个人信息保护法》第十三条第一款第一项、第二十九条、第三十九条）。

**依据**：上述传输是为向你提供你请求的服务、履行与你之间的约定所必需（《个人信息保护法》第十三条第一款第二项）；向境外提供个人信息，我们按《促进和规范数据跨境流动规定》中为订立、履行个人作为一方当事人的合同所必需的情形处理，并向你告知接收方、目的、方式和信息种类（见第 5 节）。其中设备位置和记忆建议目前只对受邀内部测试账号开放；对外部用户开放前，我们会另行取得你的单独同意（见第 8 节）。为改进服务把去标识后的对话提供给 Anthropic，不属于上面说的为履行约定所必需，依据是你的单独同意（《个人信息保护法》第十三条第一款第一项、第二十三条、第二十九条、第三十九条）：开始阅读前，我们在 App 内单独征得你的同意，你之后可以在 App 设置里随时更改。同意时会告诉你：Anthropic 的名称、所在国家和联系方式；我们的处理目的和方式；Anthropic 自己的处理目的和方式（按其隐私政策，为提供和维护服务、安全与防滥用审查、遵守法律等目的自行处理）；提供的信息种类（去标识后你发的文字和 Lio 的回答）；向 Anthropic 行使权利的方式；以及对话里可能含有程序认不出的敏感信息（例如换了说法的健康信息、行踪），这类信息不是改进服务所必需的，一旦发出，可能由 Anthropic 按其条款保存，这是对你的主要影响。不同意的，我们不读取你的对话。这些依据将在 App Store 正式上架前另请法律意见复核。

**你的权利**：你可以向我们或境外接收方行使查阅、更正、删除等权利，方式见第 8 节；对跨境提供有疑问，可以发邮件到 hello@go2china.space。

Your account, chats, trips and memories are stored on our servers in Hong Kong, China, with daily backups in object storage in Hong Kong. Your information moves between the Chinese mainland and places outside it:

- When you use the app in mainland China, your information goes from the mainland to Hong Kong.
- For replies, translation, menu reading, English place names and roadbook place descriptions, the relevant content goes from Hong Kong to Alibaba Cloud Model Studio in Beijing (some Lio chat replies go to DeepSeek in mainland China); for places, routes, taxi, nearby and flight tools, your search terms go from Hong Kong to AMap, DiDi and VariFlight in mainland China.
- The reminder categories and suggestion fields in section 3 go from Hong Kong to mainland China for the purposes listed in section 5. For a driving route preview you choose, your device sends both coordinates directly to Apple Maps. Apple handles them under its privacy policy (sections 4 and 5).
- When you use web chat, your sign-in details, messages and trip actions go through the Hong Kong region of Vercel, a US company, to our server in Hong Kong.
- Website early access applications are first transferred to Hong Kong, China for processing (the website endpoint is hosted by Vercel and runs in its Hong Kong region), then go to Jotform in the United States; emails between you and us go through Spacemail, a provider in the United States, and may be stored outside China.
- When you sign in with an email code or an email and password, sending a sign-in or verification email moves your email address, the code and the email language from Hong Kong to Alibaba Cloud DirectMail in Singapore.
- To improve the service, once you give separate consent, a small de-identified sample of chat text goes from Hong Kong to our staff's computers in mainland China, and is then provided from mainland China to Anthropic in the United States (see section 3).
- Before you submit an early access application, you tick "I agree to my information being processed outside mainland China (Hong Kong, China and the United States)". Without it, the application cannot be submitted.

**Sensitive items in your profile**: needs you tick are stored and backed up in Hong Kong, China; if you enter them in mainland China, they go from the mainland to Hong Kong. We process them on the basis of the separate consent you give by ticking them (Articles 13(1)(1), 29 and 39 of the Personal Information Protection Law).

**Basis**: These transfers are necessary to provide the services you ask for and to perform our arrangement with you (Article 13(1)(2) of the Personal Information Protection Law). For transfers outside the Chinese mainland we rely on the situation in the Provisions on Promoting and Regulating Cross-Border Data Flows where a transfer is necessary to conclude or perform a contract to which you are a party, and we tell you the recipients, purposes, methods and types of information (see section 5). Device location and memory suggestions are currently available only to invited internal test accounts; before they are offered to external users, we will ask for your separate consent (see section 8). Providing a de-identified sample of chats to Anthropic to improve the service is not necessary to perform our arrangement with you in the sense above; it is based on your separate consent (Articles 13(1)(1), 23, 29 and 39 of the Personal Information Protection Law). Before reading starts, we ask for your separate consent in the app, and you can change it at any time in the app's settings. When we ask, we tell you: Anthropic's name, country and contact details; our purpose and method of processing; Anthropic's own purposes and methods (under its privacy policy, it handles the content itself to provide and maintain its services, for safety and abuse review, to comply with law and for similar purposes); the types of information provided (what you sent and Lio's replies, de-identified); how to exercise your rights with Anthropic; and that chats may contain sensitive information the program does not recognise (for example health information put in other words, or where you go), which is not needed to improve the service and, once sent, may be kept by Anthropic under its terms — this is the main effect on you. If you do not consent, we do not read your chats. These bases will be reviewed by legal counsel before the app is formally released on the App Store.

**Your rights**: You can exercise your rights to access, correct and delete your information with us or with the overseas recipients, as set out in section 8. For questions about cross-border transfers, email hello@go2china.space.

## 7. 保存多久 / How long we keep it

- 记忆、对话、行程：保存到你删除或注销账号；除下面一条所说内测结束的情况外，系统不会因为长期未使用而删除。
- 内测期（到 2026 年 12 月 31 日）结束后：我们可能删除全部账号及其数据。删除前会在 App 里和官网 go2china.space 发公告通知，至少提前 7 天。
- 记忆候选：随账号保存，注销账号时删除。
- 设置资料：保存到你删除对应的项或注销账号；删除一项勾选的需要时，它的同意时间记录一起删除。备份按下面一条滚动保存。
- 静音类别随每条消息的回执保存到注销账号时。清空聊天不会删除消息回执中的类别。改变提醒设置只影响之后的新消息。反馈及其关联记录保存至注销账号。记忆更新时间随账号保留，清空记忆后仍可显示最后变动时间。
- 运行日志与诊断：政策目标 90 天。
- 备份：按对象创建时间滚动保存 30 天；恢复时先重放删除记录，已删除的数据不会因恢复而重新出现。
- 离线行程：最后一次成功同步起最多 14 天可读，到期停止读取。
- 保存在你设备上的信息（见第 3 节）：保存在 App 里，按账号分开（入境清单进度是这台设备上各账号共用的），受 iOS 文件保护；医疗卡和紧急求助草稿另外加密，密钥只存在这台设备上；除国籍和入境清单进度外，都不进 iCloud 或电脑备份。退出登录时，医疗卡和紧急求助草稿立即清除，其他保留在这台设备上，重新登录同一账号可以再看到。注销账号时全部从这台设备清除。你也可以随时在对应页面删除。
- 为改进服务抽取的去标识对话副本（包括阅读时在工作电脑上留下的记录）：读完、归纳出错误类型后删除，最长 30 天；Anthropic 一侧的保存见第 5 节；留下的统计和测试题不含个人信息。
- 抢先体验申请：收集后 12 个月删除。
- 短期对话焦点、回执与菜单参考句柄：服务端短期状态表分为两类——`cj_focus_frame` 仅保存最小不透明句柄与有序城市代码（不存放对话正文或过敏自由文本），`cj_v4_payload_registry` 保存带溯源根标签的短期可擦除 JSON 展示载荷。其中五张表（`cj_dialogue_episode`、`cj_focus_frame`、`cj_decision_slot`、`cj_v4_payload_registry` 默认 24 小时，`cj_turn_binding` 流式游标默认 2 小时）由数据库时钟强制写入有效期；`cj_turn_event` 无独立到期列、随父轮次绑定过期；`cj_v4_revoked_root` 无独立到期列、作为不可逆撤回围栏留存至注销。单条记忆撤回时，系统通过不可逆撤回围栏（`cj_v4_revoked_root` 与 `cj_memory_erasure_fence`）即时阻断受影响内容的可见性与回放，对应载荷到期失效并在注销账号时全部物理删除。本机内存中的短期菜单参考句柄默认 10 分钟（600 秒）后自动失效，渲染候选列表快照默认 1 小时后失效，切换账号或退出时即清空。
- 账号注销受理时限与法定留存例外：你在 App 内确认注销账号后采用两段式不可逆清理：① **即时吊销**当前登录态、会话凭据与访问权限，同步清理本机沙盒与钥匙串数据，并异步即时触发 Apple 登录令牌撤销；② 后台不可逆物理清除服务端各业务表的用户载荷（通常在**数分钟内**完成，异常重试对账**最长不超过 7 个自然日**兜底完成；发往 `hello@go2china.space` 的人工删除请求在 15 个工作日内答复、最迟 30 天内办结）。以下属于必要安全或法定留存例外：① 香港对象存储中的滚动备份在 30 天内自然过期，且任何恢复操作前均先重放删除围栏，已注销数据不会恢复；② Apple 登录令牌撤销若遇临时网络故障，仅在脱离账号关联的前提下加密暂存令牌最多 7 天用于重试，成功后即销毁；③ 工作人员只追加审计日志在账号注销时立即清除账号关联字段，仅保留操作人、时间与动作类型，12 个月后自动清除；④ 账号花名册 `cj_account` 与注销围栏仅保留不含个人明文信息的去标识化不可逆 `erased` 防重放墓碑（零删除与清空权限），用于防止账号编号被复用或数据复活；⑤ 如未来开放商业订单功能，法定税务与财务对账记录会立即与账号及个人凭证解绑后按法定周期匿名留存。
- 和我们的邮件往来：形成服务的，服务完成后 12 个月删除；没有形成服务的询问，最后一次往来后 6 个月删除。

- Memories, chats and trips: kept until you delete them or close your account; apart from the end-of-beta case below, we do not delete them for inactivity.
- After the beta ends (31 December 2026), we may delete all accounts and their data. Before deleting anything we will post a notice in the app and on go2china.space, at least 7 days in advance.
- Memory suggestions: stored with your account and deleted when you close your account.
- Your profile: kept until you delete the item or close your account; deleting a ticked need also deletes the record of when you consented to it. Backups roll over as set out below.
- Muted categories stay with each message receipt until account deletion. Clearing chat history does not delete them. Changing reminder settings affects only new messages. Feedback and linked records are kept until account deletion. The last memory update time stays with the account even after all memories are cleared.
- Operational logs and diagnostics: 90-day policy target.
- Backups: rolling 30 days from object creation; restores replay deletions first, so deleted data does not come back.
- Offline trips: readable for up to 14 days after the last successful sync, then reading stops.
- Information kept on your device (see section 3): stored inside the app, separately for each account (arrival checklist progress is shared by the accounts on this device), under iOS file protection. Your medical card and emergency help drafts are also encrypted with a key that stays on this device. Except nationality and arrival checklist progress, none of it goes into iCloud or computer backups. When you sign out, your medical card and emergency help drafts are deleted at once; the rest stays on this device and you see it again when you sign back in to the same account. When you close your account, all of it is deleted from this device. You can also delete it on the matching page at any time.
- De-identified chat samples taken to improve the service (including records left on work computers while reading): deleted once read and the errors sorted into types, and never kept longer than 30 days; Anthropic's own retention is set out in section 5; the statistics and test questions that remain contain no personal information.
- Early access applications: deleted 12 months after collection.
- Short-lived focus, turn-receipt and menu reference handles: server-side temporary v4 tables separate opaque handles from short-lived display payloads—`cj_focus_frame` holds only minimal opaque handles and ordered city codes (never raw chat or allergy prose), while `cj_v4_payload_registry` holds provenance-tagged, erasable short-lived JSON display payloads. Five tables carry database-enforced expiration timestamps (`cj_dialogue_episode`, `cj_focus_frame`, `cj_decision_slot` and `cj_v4_payload_registry` default to 24 hours; `cj_turn_binding` stream cursors default to 2 hours); `cj_turn_event` has no separate expiry column and follows its parent turn binding; `cj_v4_revoked_root` has no expiry column and serves as an irreversible revocation fence until account deletion. On single-item memory withdrawal, irreversible fences (`cj_v4_revoked_root` and `cj_memory_erasure_fence`) immediately block visibility and replay, and payloads age out by TTL or are physically erased upon account deletion (all seven account-scoped v4 tables are physically erased on account deletion). On-device in-memory menu reference handles expire after 10 minutes (600 seconds) and rendered candidate list snapshots after 1 hour, and both are cleared immediately on sign-out or account switch.
- Account deletion timeline and statutory exceptions: confirming account deletion in the app executes a two-phase irreversible erasure: (1) immediate revocation of active sessions, sign-in credentials and API access, immediate on-device sandbox and keychain cleanup, and immediate asynchronous trigger of Sign in with Apple token revocation; and (2) background irreversible physical erasure of server-side user payloads across all active tables (typically completed within minutes, and guaranteed within 7 calendar days at the latest including retry reconciliation; manual deletion requests emailed to `hello@go2china.space` are answered within 15 business days and completed within 30 days at the latest). Necessary security and statutory exceptions: (1) rolling backups in Hong Kong object storage expire within 30 days and replay deletion fences before any restore so deleted data never returns; (2) if Sign in with Apple token revocation encounters a temporary network error, only an unlinked encrypted token is staged for at most 7 days to retry and is destroyed upon success; (3) append-only staff audit logs have all account-linkable identifiers cleared immediately on deletion and are purged 12 months after the action; (4) the account roster `cj_account` and retirement fences keep only plaintext-free, de-identified irreversible `erased` tombstones (with zero `DELETE` or `TRUNCATE` grants) solely to prevent account-ID reuse or data resurrection; and (5) if paid commerce launches in the future, statutory tax and accounting order records are de-linked from your account and entitlement details upon deletion while retained anonymously as required by law.
- Emails with us: if they led to a service, deleted 12 months after the service is completed; other enquiries, 6 months after the last message.

## 8. 你的权利 / Your rights

你可以查阅、更正、删除你的信息，撤回同意，注销账号，并要求我们解释本政策。

- 在「我的」里查看、修改和删除记忆与设置资料。可在「问 Lio」→「设置」→「账号」注销账号。删除勾选的需要，就是撤回对保存那一项的同意。
- 只用网页聊天的用户：查阅、更正、删除信息或注销账号，请发邮件到 hello@go2china.space。
- 登录页提供本政策和服务条款。首次登录且本机没有已存选择时，AI 处理默认开启。你可以在「问 Lio」→「设置」→「隐私与数据」里的 AI 处理选项关闭，旧版在「我的」→「隐私」。关闭后，聊天、行程规划、翻译和点餐停用，不再向阿里云百炼和 DeepSeek 发送新的内容，其他功能照常（打车、酒店、地铁周边的地点名只显示中文，路书不生成地点说明）；已经发出的请求无法在传输途中召回，但我们会依法协助删除。
- 定位、记忆建议和对话审阅分别征求同意。你可以在上述 AI 处理与记忆开关中撤回记忆同意。撤回后，Lio 停止生成新建议，也不再在回答或规划中使用已存记忆。内容仍可查看、修改和删除，重新同意后恢复使用。定位见第 4 节。
- 在发送前，你可以取消本次反馈。取消补充说明不会撤回已发的反馈。App 暂不支持删除单条反馈，其他请求可发邮件给我们。
- 撤回「为改进服务阅读对话」的同意（第 3 节）：在 App 设置的隐私选项中撤回，撤回后从下一次抽取起不再读取你的对话。不需要发邮件；如果不方便在 App 内操作，也可以发邮件到 hello@go2china.space 并说明你的账号（例如邀请码或登录邮箱），我们核对账号后，同样从下一次抽取起不再读取。已经导出的副本里，对照关系导出后就删除了，所以无法再按账号找出你的对话，会按第 7 节到期删除。已经发给 Anthropic 的内容不带账号，我们无法替你按账号找出；你可以按 Anthropic 的隐私政策（网址见第 5 节），直接发邮件到其隐私邮箱（见第 5 节），向 Anthropic 行使查阅、删除等权利；由于这些内容不带你的账号、邮箱或手机号，Anthropic 也可能无法按你的身份找出。
- 其他请求（包括删除抢先体验申请、邮件往来）：发邮件到 hello@go2china.space。我们会先核对你就是当时提交信息时使用的邮箱或账号，在 15 个工作日内答复，最迟 30 天内处理完。
- 撤回同意不影响撤回前已进行的处理；已经发出的请求无法在传输途中召回，但我们会依法协助删除。

You can access, correct and delete your information, withdraw consent, close your account, and ask us to explain this policy.

- Under Me, view, edit and delete memories and profile details. Close your account under Ask Lio → Settings → Account. Deleting a ticked need withdraws your consent to saving that item.
- If you use only web chat: email hello@go2china.space to access, correct or delete your information, or to close your account.
- The sign-in page links to this policy and the terms. At first sign-in without an existing choice on this device, AI processing is on by default. Turn it off in the AI controls under Ask Lio → Settings → Privacy and data, or Me → Privacy on older versions. Once it is off, chat, trip planning, translation and the menu helper stop and no new content is sent to Alibaba Cloud Model Studio or DeepSeek; everything else keeps working (place names in taxi, hotel and metro-nearby results show in Chinese only, and roadbooks have no generated place descriptions). Requests already sent cannot be recalled in transit, but we will help delete them as the law requires.
- We ask separately about location, memory suggestions and chat review. You can withdraw memory consent in the AI and memory controls above. Lio stops making new suggestions and using saved memories for replies or plans. You can still view, change and delete them. We resume use only when you agree again. See section 4 for location.
- You can cancel before sending feedback. Cancelling additional details does not withdraw an earlier report. The app cannot delete individual reports. You can email us with other requests.
- Withdrawing consent to "Reading chats to improve the service" (section 3): withdraw it in the privacy controls in the app’s settings; we stop reading your chats from the next sample on. You do not need to email us; if you cannot do it in the app, you can also email hello@go2china.space and tell us which account is yours (for example your invite code or sign-in email); once we have checked it, we likewise stop reading your chats from the next sample on. In samples already exported, the link to accounts was deleted at export, so your chats can no longer be picked out by account; those copies are deleted on schedule as set out in section 7. What was already sent to Anthropic carries no account, so we cannot pick it out by account for you; you can exercise your rights to access, deletion and so on directly with Anthropic by emailing privacy@anthropic.com, as described in Anthropic's privacy policy (https://www.anthropic.com/legal/privacy); because the content carries no account, email address or phone number of yours, Anthropic may also be unable to find it by your identity.
- Other requests (including deleting an early access application or emails with us): email hello@go2china.space. We first check that you are using the same email address or account you used when you gave us the information, reply within 15 business days, and complete the request within 30 days at the latest.
- Withdrawing consent does not affect processing before withdrawal. Requests already sent cannot be recalled in transit, but we will help delete them as the law requires.

## 9. 未成年人 / Children

Go2China 面向 18 周岁及以上的成年人。我们不会在知情的情况下收集未满 18 周岁者的个人信息；发现后会删除。

Go2China is for adults aged 18 and over. We do not knowingly collect personal information from anyone under 18, and we delete it if we find out.

## 10. 安全 / Security

传输加密；服务密钥只放在服务器，不在 App 里；照片上传前去掉位置等元数据；发给地图、打车、航班服务商的请求不带账号信息。

Data is encrypted in transit; service keys are kept on our servers, never in the app; location and other metadata are removed from photos before upload; requests to map, taxi and flight providers carry no account details.

## 11. 政策更新 / Changes

我们会在本页公布新版本和生效日期。涉及处理目的、接收方或跨境的重大变化，会在 App 内或通过邮件提示，需要时重新征得你的同意。

We post new versions and their effective dates on this page. For material changes to purposes, recipients or cross-border transfers, we notify you in the app or by email and ask for consent again where required.

## 12. 开放后适用 / Applies once launched

第 3、4 节中的可选功能各自有启用条件。头像要能在「我的」里更换和去掉。分享静音类别默认关闭。关闭分享或 AI 处理后，新消息不再附带这些类别。重新开启 AI 处理不会自动恢复分享，AI 处理关闭时不请求模型撰写提醒建议。每次发送反馈前都会单独询问。每次预览驾车路线前，你都可以选择跳过。这些功能可能不会同时开放。

The optional features in sections 3 and 4 may launch separately. Avatars require the ability to change or remove them in Me. Sharing muted categories is off by default. Turning off sharing or AI processing stops new messages from including these categories. Turning AI processing back on does not restart sharing. When AI processing is off, we do not ask a model to write reminder suggestions. We ask separately before each feedback submission. You can skip each driving route preview.

以下能力还没有开放。开放时我们会先更新本政策；需要你另行同意的，会先在 App 或官网上单独征得你的同意，再开始处理相关信息。

- **真人服务**（首个是广州中英商务陪同）：由真人提供，提交前确认页会列出将与陪同人员共享的信息并分项征得同意；陪同人员受我们委托、只看到完成本次服务需要的信息；按次收费，在 App 外付款。 {#in-person-services}
- **官网真人服务请求表**：在官网「广州中英商务陪同」表单提出请求，收集称呼、邮箱、日期和说明（选填），提交到我们自己的后端，由工作人员通过邮件跟进，不经过第三方表单服务；谈妥后再转成正式的服务请求。提交前请你确认已阅读本政策，并分三项征得你的同意：处理时间地点等行踪信息；提供给陪同人员；传到中国大陆以外（中国香港和美国）处理（官网接口由 Vercel 托管，运行在香港区域；App 服务在阿里云香港；回复邮件由美国的 Spacemail 收发）。具体时间、地点、会面对象和当天联系电话，我们在回复邮件里和你确认后再记录，在此之前陪同人员看不到你的任何联系方式。 {#website-requests}
- **把手机上的行程信息同步到账号**：这项开放后，第一次打开 App 时会问你：是否把手机上已经保存的抵达日、航班、酒店，以及你在行程里自己加的地点和想去的地方同步到你的账号，用于 Lio 规划。你同意才上传；不同意，手机上已有的这些信息不会上传。此后你在行程页填写的抵达日、航班、酒店和人数直接保存到你的账号。这些信息和其他行程内容一样存放在我们位于中国香港的服务器，Lio 规划和回答时会随行程内容发给第 5 节所列的 AI 模型服务。你可以随时在行程页修改或删除它们；之前的版本以及上传、修改和删除的记录（含原来的内容）随你的账号保存，注销账号时一起删除。 {#trip-sync}
- **专项生成式 AI 内容举报表单（本地自动脱敏）**：该入口正式上线后，除现有回答反馈外，你还可以选择特定举报类别并填写可选说明，App 会在发送前自动在本地脱敏邮箱、证件号、护照号、银行卡号、手机号和常见密钥，并在无网络时按账号隔离暂存本机以便联网重试，注销账号时一并清除。

The following are not launched yet. Before launching any of them, we will update this policy; where your separate consent is needed, we will ask for it in the app or on the website before processing the related information.

- **In-person services** (the first is an English–Chinese business companion in Guangzhou): provided by real people. Before you submit, a confirmation page lists the information to be shared with the companion and asks for separate consents. Companions act on our behalf and see only what this service needs. Paid per service, outside the app. {#in-person-services}
- **Website in-person service request form**: request a companion through the "A business companion in Guangzhou" form on the website by giving your name, email, a date and an optional note. It goes to our own backend, where our staff follow up by email, not through any third-party form service; once details are agreed, it becomes a formal service request. Before you submit, the form asks you to confirm you have read this policy and to give three separate consents: processing time and place information; sharing it with the companion; and processing outside mainland China (Hong Kong, China and the United States) (the website endpoint is hosted by Vercel and runs in its Hong Kong region; the app service runs on Alibaba Cloud Hong Kong; reply emails go through Spacemail in the United States). We confirm the exact time, place, who you are meeting and a phone number for the day with you by email before recording them; until then the companion cannot see any of your contact details. {#website-requests}
- **Syncing trip details from your phone to your account**: once this launches, the first time you open the app it asks whether to sync the arrival date, flights and hotels already saved on your phone, and the places and wish-list items you added to your trip yourself, to your account for Lio's planning. They are uploaded only if you agree; if you do not, the details already on your phone are not uploaded. After that, the arrival date, flights, hotels and number of travellers you enter on the trip page are saved to your account directly. They are stored like the rest of your trips on our servers in Hong Kong, China, and go with your trip content to the AI model services listed in section 5 when Lio plans and answers. You can edit or delete them on the trip page at any time; earlier versions and the records of uploads, edits and deletions (including the original details) are kept with your account and deleted when you close your account. {#trip-sync}
- **Dedicated generative AI content report sheet (with local auto-redaction)**: once launched in the app, in addition to the existing answer feedback controls, you will be able to pick a report category and enter an optional note; the app will automatically redact emails, ID numbers, passport numbers, card numbers, phone numbers and common secrets locally before sending, queue reports in an account-isolated local store when offline, and erase them on account deletion.

