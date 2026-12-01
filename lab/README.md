# Lio Lab：Lio 自训练工作台

全天候自问自答的工作台：模型自己出题，几个模型同题作答，代码检查加三家裁判盲评打分，反思模型读低分题后提出新版提示词，新版和现役同台再比。JT 在网页上抽查、改答案、写意见、自己出题。

第一版只练“对话问答”一科。工具调用、意图解析、翻译、行程、知识与记忆是后续科目，总览页上列为“待解锁”。

它和线上 Lio 完全分开：不连香港服务器、不读真实用户对话、不改线上提示词。“推荐进产品”只是一个标记，真要改线上仍走仓库 PR。

## 怎么转起来

每次 tick（Vercel Cron 每 10 分钟一次，或页面上的按钮）：

1. 模型出题的保有量不够，或每隔几轮，轮流请一个出题模型出 5 道新题。
2. 选一道题：你出的、还没答过的题最先；其余在“现役得分最低”和“跑得最少”之间随机。
3. 每个启用的选手作答（多轮题逐轮对话）。
4. 代码检查（规则移植自 `eval/lio_answer_quality.py`）+ 三家裁判盲评（不给同厂商打分）。综合分 = 代码 25% + 裁判 75%，泄露内部信息封顶 30。
5. 裁判分歧大、你出的题、有人出错的轮次进抽查队列。
6. 每隔几轮：取上线组第一名的提示词，交给反思模型（轮流）读它的低分题、同题高分回答、你的规则和改写答案，提出新版。删改任何一条底线句（事实、入境、保存、紧急、内部信息）的提案直接作废。上线组最多保留 3 个变体，跑够轮数还垫底的停用。

上线组 = 现役模型（百炼 `qwen3.8-flash` 不思考），只比提示词。参照组 = 六家供应商的 12 个模型，每家用自己的密钥直连，不经过任何网关：百炼（千问 3.8 Flash 开思考、千问 4 Max）、DeepSeek（V4 Pro、Flash）、火山方舟（豆包 Seed 2.1 Pro、Lite）、智谱（GLM-5.3、GLM-5.3 Flash）、OpenAI（GPT-6.2 Astra、Sol）、Google（Gemini 4 Argon、3.5 Flash），用同一份现役提示词，每轮轮流上 6 个。裁判每轮从六家里抽 3 家不同供应商，答题的模型也当裁判，但不评自家。没填密钥的供应商自动跳过。

“模型选型”页按题型和语言列出每个模型的分数、耗时和样本数，是以后“哪类问题交给哪个模型”的路由训练数据。

现役提示词和题库来自仓库快照 `data/repo-snapshot.json`，由 `python3 -B lab/scripts/sync_repo.py`（在仓库根目录运行）生成，记着来源提交。

## 本机试用（不花钱）

```bash
cd lab
npm ci
LAB_FAKE_MODELS=1 npm run dev
```

打开 http://localhost:3100 。假模型模式的回答和分数都是随机的，只用来看页面和流程。本机不设 `LAB_PASSWORD` 就不需要登录，数据存在 `lab/.data/pglite`。

要接真模型：把 `.env.example` 复制成 `.env.local`，填各家密钥，去掉 `LAB_FAKE_MODELS`，再开一个终端跑 `npm run loop` 代替定时任务。

## 部署到 Vercel

1. 新建 Vercel 项目，连这个仓库，Root Directory 设为 `lab`，Framework 选 Next.js。
2. Storage → 加一个 Postgres（例如 Marketplace 里的 Neon），它会写入 `DATABASE_URL`。表在第一次访问时自动建好并灌入题库。
3. Environment Variables：`LAB_PASSWORD`（必填）、`CRON_SECRET`（随机长串），以及六家的密钥：`DASHSCOPE_API_KEY`、`DEEPSEEK_API_KEY`、`ARK_API_KEY`、`ZHIPU_API_KEY`、`OPENAI_API_KEY`、`GOOGLE_GENERATIVE_AI_API_KEY`（用哪家填哪家，设置页显示每家是否已配置）。
4. 部署。`vercel.json` 里的 Cron 每 5 分钟调一次 `/api/tick`（需要 Pro 套餐）；`lab/` 没变的提交跳过构建。
5. 绑一个自己的域名：默认的 vercel.app 域名在中国大陆经常打不开。

## 费用和保护

- 每个模型每天调用上限（默认 600 次，设置页可改），到了就跳过。
- 一个模型连续失败 5 次暂停 1 小时。
- 一轮大约 6–12 次调用（5 个选手 + 3 个裁判，多轮题更多）。账单以各家控制台为准，设置页只记次数和 token。
- 页面有密码；Cron 用 `CRON_SECRET`；密钥只在环境变量里。

## 文件

| 路径 | 内容 |
|---|---|
| `lib/engine.ts` | 出题、对战、打分、进化 |
| `lib/prompts.ts` | 裁判、出题、反思模型的提示词原文（评分标准页原样显示） |
| `lib/checks.ts` | 代码检查 |
| `lib/models.ts` | 模型调用、每日上限、失败熔断 |
| `lib/db.ts` | 表结构、首次灌数据（Neon 或本机 PGlite） |
| `lib/fake.ts` | 假模型 |
| `app/(lab)/` | 页面：总览、抽查、题库与出题、选手与提示词、评分标准、设置 |

单测：`npm test`；类型检查：`npm run typecheck`。
