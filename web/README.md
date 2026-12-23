# go2china.space 网页（Website 2.0 · Astro 纯静态架构）

面向国际入华旅客的 Go2China 官网 2.0：品牌 **Go2China** + AI 顾问 **Lio**。采用 **Astro 纯静态输出**（`output: 'static'`，无 SSR 适配器），保留现有 Vercel Hong Kong (`hkg1`) Serverless Functions（`/api/early-access`、`/api/chat`、`/api/service-request`）及 `/login`、`/chat`、`/privacy`、`/credits`。设计规范见 [DESIGN.md](DESIGN.md)。

## 目录结构

- `src/` — Astro 2.0 单一源码真源
  - `pages/` — 8 语种首页（`/`、`/zh`、`/ja`、`/ko`、`/fr`、`/es`、`/ru`、`/ar`）、`/methodology`、`sitemap.xml.ts`、`robots.txt.ts`、`llms.txt.ts`、`llms-full.txt.ts`
  - `components/` — 黄金 5 屏首页、4 场景免登录互动台（Decide / Trips / On the street / Memory）、Toolkit 6 格 + Lio's Picks、两步 Early Access 表单、明信片 `?ref=` 承接条、页脚
  - `data/` — 8 语种文案字典与 `@id` 实体关联 JSON-LD / `hreflang` 元数据
  - `styles/v2.css` — App 2.0 视觉系统（暖白底 + 克制柔光 + 深梅紫 `#463549`/`#573652` + 轻玻璃 + 自托管字体）
  - `scripts/v2-interactive.ts` — 轻量渐进增强交互脚本（核心文案全量 SSR 静态直出）
- `scripts/sync-static.mjs` — 构建后同步桥接：将保留的遗留页面/静态资源复制到 `dist/`，并将 Astro 产出的轻量 HTML/SEO 文件镜像回 `web/` 供离线 CI 检查
- `api/` — Vercel Serverless Functions（`hkg1` 区域）
- `privacy.html`、`privacy.js` — 仍由 `scripts/build_privacy_page.cjs` 从 `docs/privacy/privacy-policy.md` 生成并校验
- `credits.html`、`credits.js`、`assets/travel/CREDITS.md` — 景点照片作者与许可（勿删）
- `assets/sights/` — 供 App 与 Swift 测试引用（勿删）
- `assets/v2/` — 新中式水彩插画（紧凑 JPEG）
- `assets/og.jpg` — 1200×630 分享预览图

## 本地构建与检查

```bash
cd web && npm ci && npm run build
cd .. && python3 -B -m unittest -v scripts.test_web_vercel_ignore
node --test scripts/test_*.cjs
```

## Vercel 部署

- Root Directory：`web`
- `vercel.json` 设置 `git.deploymentEnabled: false`（改由 `.github/workflows/deploy-web.yml` 构建并执行 `vercel deploy --prebuilt --regions hkg1`），保留 `regions: ["hkg1"]` 与安全响应头，并声明 `framework: "astro"`、`installCommand: "npm ci"`、`buildCommand: "npm run build"`、`outputDirectory: "dist"`。
- `api/*.js` 仍从 Root Directory（`web/`）自动部署为 Hong Kong 区域 Node.js Functions。
- 所有静态资源、字体与图标均本域自托管，零第三方 CDN / 追踪脚本，保障中国大陆直连访问。
- 环境变量配置沿用原说明：`JOTFORM_API_KEY`、`JOTFORM_FORM_ID`、`JOTFORM_API_BASE`、`G2C_WEB_CHAT_ENABLED`、`G2C_WEB_SESSION_KEY`、`G2C_WEB_APPLE_CLIENT_ID`、`G2C_WEB_GOOGLE_CLIENT_ID`。

## 服务申请入口（默认关）

`service-request.js` 与 `api/service-request.js` 继续保持 `SERVICE_REQUEST_ENABLED = false`，离线测试 `scripts/test_web_service_request.cjs` 校验两者一致。
