# Vercel Prebuilt 部署工作流（Phase 2 · 方案 B）

本文档说明 `Refs #3573` 新增的 GitHub Actions 精准触发构建与 `vercel deploy --prebuilt` 流程，以及配置 `VERCEL_TOKEN` 后的验证与切流清单。

## 工作流与触发范围

| 工作流 | 项目 / Project ID | 触发事件与 `paths:` | 部署行为 |
| --- | --- | --- | --- |
| `.github/workflows/deploy-web.yml` | `go2china`（`prj_FrwJTY713VvcDKvk6J7QrBgpsbn2`，`rootDirectory=web`） | `push: main`、`pull_request: main`（`web/**`、`backend/fact/cj_fact/**`、`knowledge/visitor/entries/**`、`ios/Modules/CJShell/Sources/CJLioUser/Resources/LioPlaces.v1.json`、工作流自身）、`workflow_dispatch`（`preview` / `production`） | 生产 `deploy-production` 与预览 `deploy-preview`（仅同仓 PR，幂等更新一条 PR 评论；均显式传 `--regions hkg1`） |
| `.github/workflows/deploy-lab.yml` | `lio-lab`（`prj_otUqWHKC94n4yNeMdfSx0hegXQe9`，`rootDirectory=lab`） | `push: main`（`lab/**`、工作流自身）、`workflow_dispatch` | 仅生产 `deploy-production`（不打无用 PR preview） |

- Team / Org ID 默认 `team_vLT8SL2mQJJSnXbD9GzVLP4K`，支持通过仓库 Variables `VERCEL_ORG_ID`、`VERCEL_WEB_PROJECT_ID`、`VERCEL_LAB_PROJECT_ID` 覆盖。
- 固定 Vercel CLI 版本 `vercel@68.9.0`（Node 26，对齐线上 Vercel `go2china` 与 `lio-lab` 项目配置 `Node.js 26.x`；Node 26 Lithium 已为 Active LTS，`actions/node-versions` 清单稳定提供 `26.15.x`）。

## 关键工程约束

1. **必须在仓库根目录执行 `vercel pull / build / deploy`**：
   两个 Vercel 项目在平台侧设置了 `rootDirectory`（`web` / `lab`）。在子目录内执行会导致 Vercel CLI 拼接出 `web/web` 或 `lab/lab` 并报 `BUILD_ROOT_DIRECTORY_NOT_FOUND`。
2. **安全隔离**：
   - `VERCEL_TOKEN` 仅通过环境变量传给 `vercel pull` 与 `vercel deploy`，不使用 `--token` 参数，也不暴露给 `vercel build`（防止构建脚本/依赖读取 token）或 PR 评论步骤。
   - `deploy-preview` 限定 `github.event.pull_request.head.repo.full_name == github.repository`，防止 fork PR 触发或泄露信息；PR 评论通过 `env:` 传参，不在 JS 脚本内插值 `${{ }}`。
   - 顶层 `permissions: {}`；生产 job 仅 `contents: read` 且 `cancel-in-progress: false`，预览 job 仅 `contents: read` + `pull-requests: write` 且 `cancel-in-progress: true`。
   - `workflow_dispatch` 执行生产部署时强制校验 `github.ref == 'refs/heads/main'`。
3. **缺 `VERCEL_TOKEN` 平滑跳过**：
   在 `VERCEL_TOKEN` 尚未写入 GitHub Repository Secrets 前，两个工作流会输出 `::notice::` 提示并正常结束，避免无关 PR 变红。
4. **事实快照校验**：
   `deploy-web.yml` 在构建前执行 `node web/scripts/sync-facts.mjs --check`，并在 `paths:` 中覆盖全部规范数据源（`backend/fact/cj_fact/**`、`knowledge/visitor/entries/**` 与 `ios/Modules/CJShell/Sources/CJLioUser/Resources/LioPlaces.v1.json`），确保不会带旧快照上线。
5. **显式钉死香港区域（合规红线）**：
   `vercel build` 不会把 `web/vercel.json` 的 `regions: ["hkg1"]` 写入 `.vercel/output`，因此 `deploy-web.yml` 的 `deploy-production` 与 `deploy-preview` 两个 `vercel deploy --prebuilt` 命令均显式传递 `--regions hkg1`，防止 `/api/early-access` 等表单路由回退到默认区域 `iad1`。

## 配置 `VERCEL_TOKEN` 后的验证与切换清单

1. 在 Vercel Account Settings → Tokens 创建绑定团队 `jtcao515s-projects` 的 Token，写入 GitHub Repo Settings → Secrets and variables → Actions → `VERCEL_TOKEN`（Secret）。
2. 验证 `deploy-web.yml`：
   - 触发一次 `workflow_dispatch`（`environment=preview`）或同仓 `web/` PR，确认 `vercel pull` → `vercel build` → `vercel deploy --prebuilt` 全绿且 PR 评论幂等更新；
   - 合入或对 `main` 手动触发 `environment=production`，验证 `go2china.space` 首页、`/guides`、`/api/*` 函数正常（`hkg1` 区域与响应头完整）。
3. 验证 `deploy-lab.yml`：
   - 对 `main` 触发 `workflow_dispatch`，确认 `--prebuilt --prod` 绿灯并核实 `lio-lab` 页面与定时任务路由正常。
4. **确认全部绿灯后再发起极简切换 PR**：
   - 在 `web/vercel.json` 与 `lab/vercel.json` 增加 `"git": { "deploymentEnabled": false }` 并移除旧 `ignoreCommand`；
   - 同步更新 `scripts/test_web_vercel_ignore.py`（移除/替换已废弃的 `ignoreCommand` 用例，保留 `regions: ["hkg1"]` 等合规断言）。
5. 观察一个账单周期，确认非 `web/`/`lab/` 提交不再产生 Vercel Webhook/构建，Build CPU 超额费趋近 `$0`。

## 离线校验

```bash
uv run --locked python -B .github/scripts/test_deploy_workflows.py
python3 -B .github/scripts/test_ci_paths.py
node web/scripts/sync-facts.mjs --check
```
