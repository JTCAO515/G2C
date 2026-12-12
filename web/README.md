# go2china.space 网页

G2C 官网落地页：介绍 CJ Agent 和 App 里已上线的工具，提供网页版 Ask Lio 登录入口，App 报名按钮为 `Apply Early Access`（所有语言固定使用该文案）。静态页面加 Vercel Functions，无构建步骤、无前端依赖。改页面前先读 [DESIGN.md](DESIGN.md)。

- `index.html` — 页面结构
- `styles.css` — 样式（字体自托管，见 `assets/fonts/`）
- `i18n.js` — 六种语言文案（英、简中、俄、西、阿、法），含聊天演示、照片墙地名、表单选项、使用说明和照片署名页导读。整页只写已上线的能力（#1839）：脱敏、JT Agent 后台跟进、工单与真人同事接手的承诺和演示已撤下，每项上线后再写回
- `showcase*.js`、`showcase.css` 用中英文截图展示 App 的 8 个场景。
- `travel-*.js`、`travel-tools.css` 分 6 组展示 App 内工具，区分第三方下单、操作指南和未开放的礼宾服务。
- `app.js` — 渲染与交互：聊天演示（预设问题打字/删除，仅动效）、照片墙轮换、报名表单
- `api/early-access.js` — 报名接口：校验后经 Jotform 官方 API 写入现有 Jotform 表单
- `service-request.js`、`api/service-request.js`、`api/_service-request-destination.js` — 广州中英商务陪同的申请表与接口（#1777），开关默认关，见下文「服务申请入口」
- `credits.html`、`credits.js`、`assets/travel/CREDITS.md` — 景点照片作者与许可（CC BY / BY-SA 需署名，勿删）
- `assets/` — LOGO、吉祥物、景点照片、字体

## 本地预览

```bash
python3 -m http.server 8080 --directory web
```

静态预览下 `/api/early-access` 不可用，提交会显示失败提示和备用表单链接；完整流程以 Vercel Preview 为准。

报名接口离线回归检查：`node --test scripts/test_web_early_access.cjs`；服务申请入口：`node --test scripts/test_web_service_request.cjs`（都在仓库根目录运行）。

## Vercel

Root Directory 设为 `web`，Framework Preset 选 Other，Build Command 与 Output Directory 留空。`api/` 下的文件自动成为 Vercel Function（Node.js）。`vercel.json` 设置缓存与安全响应头，以及跳过构建的判断 `ignoreCommand`。

只在 `web/` 变化时部署（#1719）：`ignoreCommand` 在 `web/` 目录里比较本次提交与该分支上次成功部署（`VERCEL_GIT_PREVIOUS_SHA`）之间 `web/` 有没有变化，没变化就跳过构建。上次部署的提交不在 Vercel 的浅克隆里时，生产部署改为比较合并提交与它的第一个父提交（即整个 PR 的改动）；预览部署拿不到可比较的提交时照常构建。命令出错一律构建，不会漏部署。它会覆盖 Vercel 项目设置里的 Ignored Build Step，所以要改跳过规则就改这里。离线检查：`python3 -B -m unittest -v scripts.test_web_vercel_ignore`（`scripts/test.py` 会跑）。

需要在 Vercel 项目 Settings → Environment Variables 配置（Production 与 Preview）：

| 变量 | 必填 | 说明 |
|---|---|---|
| `JOTFORM_API_KEY` | 是 | Jotform → My Account → API → Create New Key，权限选 Full Access。只放在 Vercel，不入库 |
| `JOTFORM_FORM_ID` | 否 | 默认 `263094082842055`（当前报名表） |
| `JOTFORM_API_BASE` | 否 | 允许 `https://api.jotform.com`（默认）、`https://eu-api.jotform.com`、`https://hipaa-api.jotform.com` |

未配置 `JOTFORM_API_KEY` 时接口返回 503，页面提示失败并给出备用 Jotform 链接与邮箱。

## Early Access 报名与中国大陆访问

Jotform 自身的页面在中国大陆经常打不开（Jotform 支持论坛与 GreatFire 均有记录），所以页面不再跳转到 Jotform，而是把表单直接做在官网上：

1. 浏览器只请求 `go2china.space`：表单 POST 到同域的 `/api/early-access`。
2. Vercel Function 在服务器端校验（必填项、邮箱格式、选项白名单、长度上限、蜜罐字段与最短填写时间），再用 Jotform 官方 API（`POST /form/{id}/submissions`）写入原表单。报名记录仍在 Jotform 后台查看。
3. 失败时页面显示错误、备用 Jotform 链接和 hello@go2china.space。

表单字段与 Jotform 题目一一对应（qid：名字 11、邮箱 3、来源 4、国家或地区 5、来华时间 6、目的地 7 含“其他”、需求 8、留言 9）；选项值与 Jotform 中的英文值完全一致，界面按语言显示译文。若在 Jotform 中改题目或选项，须同步修改 `api/early-access.js` 与 `app.js` 中的 `VALUES`。

页面其余资源（字体、图片、脚本）全部来自本域，不请求 Google Fonts 等第三方服务。

## 服务申请入口（#1777，默认关）

申请一位广州的中英商务陪同：称呼、邮箱、日期、说明（选填，提示简单说需要什么帮助、时间地点由我们邮件确认、不要填证件号和健康信息），以及四个必勾的勾选框：已阅读隐私政策，和三项分项同意（行踪信息、提供给陪同人员、传到中国大陆以外（中国香港和美国）处理；PIPIA 增补 13.4），每项链接到隐私政策对应段落（`/privacy#website-requests`、`#in-person-services`、`#cross-border`，锚点由合规文档线在 12-01 定稿里补上）。四项缺任一项，页面拦下，服务器返回 400。城市固定广州，服务只有「中英商务陪同」一项，城市由服务器写入，不由浏览器提交。页面写明通常在 1 个工作日内（北京时间）从 hello@go2china.space 邮件回复（JT 2026-11-26 定）；这个地址在回复说明、提交成功和失败提示里都以可选中的普通文字显示，不只做成 mailto 链接。不经过 Jotform。服务器校验与报名接口一致：超出长度上限的文字截断到上限，请求体超过 16 KB 拒绝（413）。

开关打开时有两个入口：顶部导航（窄屏随导航一起隐藏）和首屏文字下方的链接（所有屏宽可见），都跳到表单区块。

开关是仓库常量 `SERVICE_REQUEST_ENABLED`，页面（`service-request.js`）和函数（`api/service-request.js`）各有一份，离线测试检查两者一致。不用 Vercel 后台设置。关着时：

- `service-request.js` 第一行就返回：页面没有表单，顶部导航和首屏文字下方都没有入口链接，不发任何请求。`index.html` 里只有这个脚本的 `<script>` 标签，`app.js` 不知道这个入口的存在（语言由 `service-request.js` 自己跟随语言选择框）。
- `/api/service-request` 对任何请求返回 404，不读请求体，不记日志，不转发。

申请经 `api/_service-request-destination.js` 的「去向」送出（下划线开头，Vercel 不把它当作单独的函数）。现在只有一个只写日志的替身 `LOG_ONLY`：只记字段长度和是否填了日期，不记称呼、邮箱、日期和说明原文，也不记由它们算出的哈希。开关打开而去向仍是 `LOG_ONLY` 时离线测试失败。

打开开关前须全部满足（打开时只改两处常量，并把去向换成真实实现）：

1. 隐私政策（草稿 `docs/privacy/privacy-policy.md`）已在官网 `/privacy` 公开。表单里的隐私政策链接指向 `/privacy`，现在这个页面还不存在。隐私政策首次公开须 JT 本人确认。
2. `DEFAULT_DESTINATION` 换成服务线的服务请求后端（W9，契约 #1768）。
3. 统筹指定收件人，并有一条测试申请到达人工（#32）。

## 图片

`assets/travel/` 的 27 张旅行照片来自 Wikimedia Commons，按原比例缩放并转为 WebP。长边为 2560–3840 像素。每张照片只分配给一个展示位置，仅封面选择器使用 previews/ 中的 240 像素缩略图，选中才下载对应高清图。页脚“Photo credits”列出原作和许可，换图时同步更新 `credits.html` 和 `assets/travel/CREDITS.md`。旧版 `assets/sights/` 留给旧链接和缓存，当前页面不引用。

`assets/app/` 取自 [App 内测截图](../docs/design/redesign/screens/README.md)，[采集说明](../docs/design/redesign/notes/RA-5.md)。使用模拟器中的示例数据。15 张 1206×2622 PNG 保留原文件，中文和英文均使用同一张司机中文亮卡。对应原文件为 07-03-existing-chat、07-05-questions、07-10-canvas、07-18-landing、07-11-tools、07-12-driver、07-12-front、07-14-passport 的浅色版本。

## Logo 来源

`assets/g2c-logo.png` 与 `ios/Branding/Assets/BrandAvatar.png` 逐字节一致（SHA-256 `dc2ca11638328f658669c21d5ff5d24010ee70f5f704f46354b09334e1560f4d`），来源为 `digital-assets/ios-avatar/2026-10-21/roamlion-symbol-original.png`，对应关系见 `ios/Branding/source-and-derived.json`。原始数字资产未修改。

## 字体

Onest（拉丁、西里尔）与 IBM Plex Sans Arabic 来自 Fontsource，均为 SIL Open Font License 1.1，许可证见 `assets/fonts/`。中文使用系统字体。

## 隐私政策页（`/privacy`）

- `privacy.html` 由 `scripts/build_privacy_page.cjs` 从 `docs/privacy/privacy-policy.md` 生成，不手改。改政策后在仓库根目录运行 `node scripts/build_privacy_page.cjs`；`--check` 检查页面是否与政策一致，`--strict` 另外要求没有【待…】、`[JT: …]` 这类占位符，也没有下面列出的拆分或锚点问题（公开前用）。离线测试：`node --test scripts/test_web_privacy_page.cjs`（页面与政策不一致就失败）。
- 政策是中英双语（每节先中文后英文）。生成时按有没有汉字把段落、列表项分到中文和英文两份；写成「中文 / English」一行的标题、表格单元格、段落和列表项按斜杠拆成中英两条（斜杠后面要有空格，代码里的路径不算）。拆不开、仍然中英混排的行会报出原文，`--strict` 失败。Markdown 里的 HTML 注释是起草说明，不上页面；H1 由页面标题代替。
- 页面只出中文和英文：网站语言选中文时显示中文，其他语言显示英文；选俄、西、法、阿语时页面写明政策只有中英文版本（`privacy.js`，文案在 `i18n.js` 的 `privacyPage`）。
- 锚点只认政策里写的：标题、段落或列表项行尾的 ` {#锚点名}`。双语标题写一次，中英两份都有；段落和列表项要在中文和英文那条各写一次。服务申请表（#1862）链接的 `#website-requests`、`#in-person-services`、`#cross-border` 缺任何一个，或者只在一种语言里有、在同一种语言里出现两次，都会报出来，`--strict` 失败。页面上只有当前显示的那份带 `id`（切换语言时脚本把 `id` 移过去，页面加载完再跳一次），所以选中文或英文时 `/privacy#cross-border` 都能跳到对应段落。
- 页脚有「隐私政策」链接（`/privacy`，`cleanUrls` 会把它对应到 `privacy.html`）。

## Early Access 的中国大陆以外处理同意

报名表在提交按钮上方写明「提交即表示你已阅读隐私政策，你的申请会由 Jotform（美国）处理」，并加一个必勾的勾选框「我同意传到中国大陆以外（中国香港和美国）处理」（统筹 2026-11-26 定）。不勾时页面拦下；服务端 `api/early-access.js` 要求 `consentAbroad === true`，否则返回 400 `consent_required`，不转发 Jotform。Jotform 表单里没有对应题目，所以这个同意只在服务端校验，不写进 Jotform。

## Ask Lio 网页版

`/login` 和 `/chat` 是同一网页应用的两个入口，使用中英文。首页只用 `GET /api/chat?op=status` 判断显示「登录」还是「继续聊天」，不存会话信息。旅行灵感只通过站内链接传递固定目的地名（例如 `/chat?trip=hangzhou`）。登录后按聊天语言预填可编辑问题，用户自行发送。未完成的发送恢复优先。首页报名继续由 `/api/early-access` 处理。`/api/chat` 只把列出的账号和 Lio 操作转交现有香港 G2C API。服务端用旅客自己的会话检查账号和额度、读消息和记忆、运行 Harness、确认行程变更。网页只在收到真实结果后更新状态。

在 Vercel `go2china` 项目中单独配置生产环境。会话封装使用 `G2C_WEB_SESSION_KEY`（32 个随机字节，base64url 无填充，通过秘密管理入口写入）。`G2C_WEB_CHAT_ENABLED=1` 允许网页转发真实账号请求。未设置开关时，登录及聊天 API 关闭，页面显示当前不可用。停用开关并重新部署可关闭网页入口。轮换封装密钥会退出已有的网页会话。

启用前按当前香港正式账号执行单核对 `/v2/account-signin-options` 与名单准入。Apple、Google 另需 `G2C_WEB_APPLE_CLIENT_ID`（与原 App 分组的 Services ID）和 `G2C_WEB_GOOGLE_CLIENT_ID`（同一 Google 项目的 Web client）。需在提供商控制台登记 `https://go2china.space`，Apple 的完整返回地址是 `https://go2china.space/chat/provider-login`；香港签名服务必须分别验证 App 和 Web 的获准 audience。邮箱注册/找回使用 App 的验证邮件和密码设置接口。ID token、原始 nonce 和聊天内容不进入链接。网页不接收测试邀请码。

登录和业务请求经 Vercel 香港区函数转交，正式登录开通需涵盖该数据处理路径。使用已批准的正式账号验证网页登录、发送、从 App 续聊和更新行程；同一账号不同会话的消息、仅存于手机的内容与已授权跨对话记忆分别处理。App 的账户级 Journey 能力是否可用由香港后端决定。模型、提供商和正式邮箱的上线状态应以现场实测为准。
