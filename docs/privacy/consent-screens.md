# App 内同意界面：范围、对照与文案（W4-3 #1747 / RT-01 & EX-02 #3649）

- 状态：**已按 2027-01-01 双地域参数化 SSOT 与 Apple 5.1.1 / 5.1.2(i) 合规红线更新生效**。本文件与 `ios/Modules/CJShell/Sources/CJLioUser/LioConsentCopy.swift` 保持逐字一致（由单测 `LioConsentTests.everyStringOnThePagesIsInTheApprovedText` 对两套地域强校验）。
- 依据：隐私政策 2.0（[go2china.space/privacy](https://go2china.space/privacy)，源文件 `docs/privacy/privacy-policy.md`）；[#225 正式法律相关意见](https://github.com/JTCAO515/G2C/issues/225#issuecomment-6735366219)；[#1748 定位决定](https://github.com/JTCAO515/G2C/issues/1748#issuecomment-7182096789)；`#3649` RT-01 / EX-02 整改要求。
- **原则**：文案里的接收方、处理地、数据类别，一律与政策原文和实际生效地域保持 100% 一致；政策没有的承诺不写。政策一改，本文件对应处同步改。
- **2027-01-01 变更（双地域参数化 SSOT & RT-01 / EX-02，Refs #3649）**：
  1. **按 `aiProcessingRegion` 参数化双套 8 语 SSOT（零第三方旧路由）**：
     - **默认配置 `cn-beijing`（v1.0.0 正式版默认）**：阿里云百炼中国北京节点（Alibaba Cloud Model Studio / DashScope, Beijing，通义千问 Qwen，文本与实时语音统一复用），对应 `aiDisclosureVersion = "2027-01-bj-v2"`；
     - **可扩展配置 `ap-southeast-1`**：阿里云百炼国际站（Alibaba Cloud Model Studio / DashScope International，新加坡 `ap-southeast-1`，不含中国内地节点），对应 `aiDisclosureVersion = "2027-01-sg-v2"`；
     - 彻底移除所有生产链路中的第三方旧路由描述。
  2. **显式 Opt-In 前置同意**：取消新安装默认静默开启 `aiProcessing = true` 的旧做法。登录页保留「服务条款」与「隐私政策」链接；账号登录后，**AI 处理默认为关闭状态**，首次使用 AI 功能前弹出显式 Opt-In 确认窗（`LioAIOptInConsentSheet`），不预选、提供同等权重的「开启 AI 处理」与「暂不开启」选项。
  3. **版本与地域绑定重授权**：`LioConsentStore.Record` 持久化 `aiDisclosureVersion` 与 `aiProcessingRegion`。历史旧版记录或地域在 `ap-southeast-1` 与 `cn-beijing` 之间切换时，旧同意自动失效并强制重新弹窗确认，确认前不会向 AI 模型发送任何用户内容。
  4. **拒绝不锁死 App**：依据《个人信息保护法》第 16 条及 Apple 5.1.1 / 5.1.2(i)，用户选择「暂不开启」或随时在隐私设置中关闭 AI 处理后，仍可正常使用离线工具箱、收藏、出示卡、地图与 SOS 等全部非 AI 功能。

## 1. 范围

| 项 | 触发时机 | 可否撤回 | 在哪里更改/撤回 | 不同意会怎样 |
|---|---|---|---|---|
| **数据存放**：账号、对话、行程、记忆存在中国香港的服务器，每日备份在香港 | 登录即同意（登录页直接链接条款与政策） | 不能单独撤回 | 注销账号（「问 Lio」→「设置」→「账号」/「我的」，政策 §8） | 不创建登录会话，不发送账号数据 |
| **AI 处理**：对话文字、行程内容、翻译的文字语音图片、菜单照片，以及打车、酒店、地铁周边搜索结果里的地点名和地址、路书里的地点名、营业时间和地铁站名，从香港发到当前生效的阿里云百炼地域（默认中国北京节点 `cn-beijing`；支持按地域配置并经重新确认后扩展至新加坡国际站 `ap-southeast-1` 等节点） | **首次使用 AI 功能前显式 Opt-In 弹窗**（不预选；旧版/跨地域切换触发重新确认）：「开启 AI 处理」/「暂不开启」 | **可以**，也可以之后再开 | 「问 Lio」→「设置」→「隐私与数据」/「我的」→「隐私」 | **照样使用 App**，AI 功能关闭，离线工具箱、收藏、出示卡与 SOS 全部照常 |
| **记忆**：Lio 根据对话提出可记住的偏好，点「记住」后才成为记忆 | **单独询问**。第一次要生成记忆候选之前单独询问，不预勾选 | **可以** | 「我的」→「隐私」/「Lio 对你的了解」 | 不生成候选、不保存；其他功能照常。AI 处理没开时不弹这一页 |
| **定位** | **单独询问**（`LioLocationConsentView.swift`，#1853），第一次用打车「当前位置」或「附近」时弹出 | **可以** | 「我的」→「位置」，或 iOS 设置 | 手动输入地点，其他功能照常（#1748 决定） |

### 1.1 AI 处理关闭后，哪些功能停、哪些照常

规则：凡是把内容发给阿里云百炼的功能都停；不走 AI 模型的照常。

| 停用 | 原因 |
|---|---|
| Lio 对话、行程规划 | 对话文字和行程内容发往当前生效的阿里云百炼地域 |
| 记忆建议 | 为生成候选，对话内容发往当前生效的阿里云百炼地域 |
| AI 翻译（文字、语音、图片） | 发往当前生效的阿里云百炼地域 |
| 点餐（菜单照片识别与解释） | 菜单照片发往当前生效的阿里云百炼地域 |
| 地点英译（打车、酒店、地铁周边的英文地名）、路书的地点补充内容 | 地点名与行程上下文发往当前生效的阿里云百炼地域；关闭后仅显示中文名 |

| 照常 | |
|---|---|
| 离线工具箱、收藏、出示卡、商务常用语、离线资料、SOS、地图、打车（中文地名）、附近、航班、火车、酒店、汇率、景点预约与提醒 | 不把用户内容发给 AI 模型 |

停用的位置都显示一句：中「已关闭 AI 处理，可在「我的」→「隐私」里重新开启。」／ EN "AI processing is off. You can turn it back on under Me → Privacy."

撤回的效果：撤回后不再向阿里云百炼发送新内容；**已经发出的无法在传输途中召回，但我们会依法协助删除**（政策 §8）。

## 2. 经审定的双地域界面文案（与 `LioConsentCopy.swift` 逐字对齐）

### 2.1 通用标题与按钮

- 页面标题：中「隐私」／ EN "Privacy"
- 开关标题：中「AI 处理」／ EN "AI processing"
- 关闭时副标题：中「已关闭 AI 处理，可在这里重新开启。」／ EN "AI processing is off. You can turn it back on here."
- 首次弹窗标题：中「要开启 AI 处理吗？」／ EN "Turn on AI processing?"
- 版本/地域变更重确认标题：中「请确认更新后的 AI 处理说明」／ EN "Confirm updated AI processing"
- 拒绝可用性说明：
  - 中：如果暂不开启，离线工具箱、收藏、出示卡和 SOS 仍可正常使用。你可以随时在隐私设置中更改。
  - EN: If you keep AI off, offline tools, saved items, show cards and SOS stay fully available. You can change this anytime in Privacy settings.
- 按钮（不预选）：
  - 首次/重确认同意：中「开启 AI 处理」／ EN "Turn on AI processing"
  - 首次/重确认拒绝：中「暂不开启」／ EN "Keep AI off"
  - 关闭确认：中「关闭 AI 处理」「取消」／ EN "Turn off AI processing" "Cancel"
  - 重新开启：中「开启」「取消」／ EN "Turn on" "Cancel"

### 2.2 地域 A（默认，v1.0.0 正式版）：中国北京节点 `cn-beijing`（`aiDisclosureVersion = "2027-01-bj-v2"`）

- 首次弹窗正文：
  - 中：为回答对话、规划行程、翻译和识别菜单，Go2China 会将你输入的内容发送至中国北京的阿里云百炼节点处理。你的输入不会用于训练 AI 模型。
  - EN: To answer chats, plan trips, translate and read menus, Go2China sends your input to Alibaba Cloud Model Studio in Beijing, mainland China, for processing. Your inputs are not used to train AI models.
- 地域/版本变更重确认正文：
  - 中：Go2China 现已统一通过中国北京的阿里云百炼节点处理 AI 功能。请确认是否继续开启 AI 处理。
  - EN: Go2China now processes AI features exclusively through Alibaba Cloud Model Studio in Beijing, mainland China. Please confirm whether you want to keep AI processing on.
- 开启时副标题：
  - 中：已开启：你的对话、翻译内容和查到的地点名会发到中国北京的阿里云百炼节点处理。
  - EN: On: your chats, translation content and the place names you look up are sent to Alibaba Cloud Model Studio in Beijing, mainland China, for processing.
- 关闭时的确认：
  - 中：关闭后，聊天、行程规划、翻译和点餐会停用，不再向中国北京的阿里云百炼节点发送新的内容。已经发出的请求无法在传输途中召回，但我们会依法协助删除。离线工具、收藏、SOS 与其他功能照常使用，地点名只显示中文。
  - EN: Chat, trip planning, translation and the menu helper will stop, and no new content will be sent to Alibaba Cloud Model Studio in Beijing. Requests already sent cannot be recalled in transit, but we will help delete them as the law requires. Offline tools, saved items, SOS and everything else keep working; place names show in Chinese only.
- 重新开启时的确认：
  - 中：开启后，你的对话、行程和翻译内容会发到中国北京的阿里云百炼节点处理。
  - EN: Once on, your chats, trip content and translation content are sent to Alibaba Cloud Model Studio in Beijing, mainland China, for processing.

### 2.3 地域 B（可扩展参数化配置）：新加坡国际站 `ap-southeast-1`（`aiDisclosureVersion = "2027-01-sg-v2"`）

- 首次弹窗正文：
  - 中：为回答对话、规划行程、翻译和识别菜单，Go2China 会将你输入的内容发送至新加坡的阿里云百炼国际站处理（不含中国内地节点）。你的输入不会用于训练 AI 模型。
  - EN: To answer chats, plan trips, translate and read menus, Go2China sends your input to Alibaba Cloud Model Studio (International) in Singapore for processing, excluding mainland China nodes. Your inputs are not used to train AI models.
- 地域/版本变更重确认正文：
  - 中：Go2China 现已统一通过新加坡的阿里云百炼国际站处理 AI 功能（不含中国内地节点）。请确认是否继续开启 AI 处理。
  - EN: Go2China now processes AI features exclusively through Alibaba Cloud Model Studio (International) in Singapore, excluding mainland China nodes. Please confirm whether you want to keep AI processing on.
- 开启时副标题：
  - 中：已开启：你的对话、翻译内容和查到的地点名会发到新加坡的阿里云百炼国际站处理（不含中国内地节点）。
  - EN: On: your chats, translation content and the place names you look up are sent to Alibaba Cloud Model Studio (International) in Singapore for processing, excluding mainland China nodes.
- 关闭时的确认：
  - 中：关闭后，聊天、行程规划、翻译和点餐会停用，不再向新加坡的阿里云百炼国际站发送新的内容。已经发出的请求无法在传输途中召回，但我们会依法协助删除。离线工具、收藏、SOS 与其他功能照常使用，地点名只显示中文。
  - EN: Chat, trip planning, translation and the menu helper will stop, and no new content will be sent to Alibaba Cloud Model Studio in Singapore. Requests already sent cannot be recalled in transit, but we will help delete them as the law requires. Offline tools, saved items, SOS and everything else keep working; place names show in Chinese only.
- 重新开启时的确认：
  - 中：开启后，你的对话、行程和翻译内容会发到新加坡的阿里云百炼国际站处理（不含中国内地节点）。
  - EN: Once on, your chats, trip content and translation content are sent to Alibaba Cloud Model Studio (International) in Singapore for processing, excluding mainland China nodes.

### 2.4 记忆（第一次要生成候选之前）

**标题**：中「要让 Lio 记住你的偏好吗？」／ EN "Let Lio remember your preferences?"

- 中：开启后，Lio 会根据对话提出可以记住的偏好与事实（为此，对话内容会发给 AI 模型）。这些建议会随你的账号保存在服务器上；你点「记住」后才成为记忆，用于以后的对话。你可以随时查看、修改和删除记忆，或在「我的」里关闭。请不要让它记住健康、证件、宗教等敏感信息，或可识别他人的信息。
- EN: Once on, Lio suggests preferences and facts it could remember from your chats (the chat content goes to the AI model for this). These suggestions are stored on our servers with your account; they become memories used in later chats only when you tap Remember. You can view, edit and delete memories at any time, or turn this off under Me. Please do not let it remember health, ID or religious information, or information that identifies other people.
- **按钮**：中「开启记忆」「暂不开启」／ EN "Turn on memory" "Not now"（不预选）
- AI 处理没开时不弹这一页（记忆建议依赖 AI）。

### 2.5 位置（已实现，不重复）

`LioLocationConsentView.swift`（#1853 / #1748）逐项对齐政策 §4：用途、何时（用时才读、不后台）、去向（精确位置发到香港服务；打车转滴滴；附近降到约 100 米后发高德）、留存（不和账号一起保存）、撤回（「我的」→「位置」，或 iOS 设置）、不同意（手动输入）都一致。本方案不改它。
