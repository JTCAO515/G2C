# Vercel Prebuilt 部署工作流（Phase 2 · 方案 B）

本文档说明 `Closes #3573` 落地的 GitHub Actions 精准触发构建、`vercel deploy --prebuilt` 流程、CLI 输出解析修复及关闭 Vercel Git 自动监听后的运维基线。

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
   若 `VERCEL_TOKEN` 未写入 GitHub Repository Secrets，两个工作流会输出 `::notice::` 提示并正常结束，避免无关 PR 变红。
4. **事实快照校验**：
   `deploy-web.yml` 在构建前执行 `node web/scripts/sync-facts.mjs --check`，并在 `paths:` 中覆盖全部规范数据源（`backend/fact/cj_fact/**`、`knowledge/visitor/entries/**` 与 `ios/Modules/CJShell/Sources/CJLioUser/Resources/LioPlaces.v1.json`），确保不会带旧快照上线。
5. **显式钉死香港区域（合规红线）**：
   `vercel build` 不会把 `web/vercel.json` 的 `regions: ["hkg1"]` 写入 `.vercel/output`，因此 `deploy-web.yml` 的 `deploy-production` 与 `deploy-preview` 两个 `vercel deploy --prebuilt` 命令均显式传递 `--regions hkg1`，防止 `/api/early-access` 等表单路由回退到默认区域 `iad1`。
6. **`vercel@68.9.0` 非交互输出解析**：
   `vercel@68.9.0` 即使指定 `--no-color`，仍会将 `Preview         https://...vercel.app` / `Production      https://...vercel.app`（带 ANSI 清行/光标控制符，且后续跟随 `Completing…` 与 `▲ Aliased ...`）写入 stderr，导致纯 stdout `tail -n 1` 捕获为空。工作流现统一使用 `set -euo pipefail` + `2>&1 | tee "$deploy_log"`（退出时清理临时文件并保留原始退出码），剥离 ANSI OSC/CSI 序列并按 `\r` 换行后，优先提取最后一条 `^(?:Preview|Production)\s+(https://[A-Za-z0-9._-]+\.vercel\.app)$`，兜底匹配纯 `^https://[A-Za-z0-9._-]+\.vercel\.app$`，避免误抓 `Inspect https://vercel.com/...` 或自定义域名别名。

## 切流记录（已完成）

1. 已配置 GitHub Repository Secret `VERCEL_TOKEN` 并实测跑通两个 `--prebuilt` 工作流：
   - `deploy-web.yml`（run `51252696607`）：成功构建 322 文件并部署至 `go2china`（`dpl_7TfAvsHgJnw8rQ4AJ8obhwxFpm5g`，`READY`，`regions: ["hkg1"]`，耗时 3.7s）。
   - `deploy-lab.yml`（run `51252708097`）：成功构建 852 文件并部署至 `lio-lab`（`dpl_5pUkS8mG5c3VTmwRuoJfu7ErzRVC`，`READY`，aliased to `lab.cjtech.space`，耗时 6.6s）。
2. 已关闭 Vercel Git 自动监听（方案 B 切流）：
   - `web/vercel.json`、`lab/vercel.json` 与 `vercel-beta-admin/vercel.json` 均配置 `"git": { "deploymentEnabled": false }`；
   - `web/vercel.json` 与 `lab/vercel.json` 已移除废弃的 `"ignoreCommand"`（`lab/scripts/ignore-build.sh` 暂保留作回滚备用）；
   - `web/vercel.json` 仍保留 `"regions": ["hkg1"]` 及全部构建、响应头与路由配置。
3. 后续观察：跟踪一个账单周期，确认非 `web/`/`lab/` 提交不再产生 Vercel Webhook/构建，Build CPU 超额费趋近 `$0`。

## 离线校验

```bash
uv run --locked python -B .github/scripts/test_deploy_workflows.py -v
python3 -B -m unittest -v scripts.test_web_vercel_ignore
python3 -B .github/scripts/test_ci_paths.py
python3 -m json.tool web/vercel.json > /dev/null && python3 -m json.tool lab/vercel.json > /dev/null
node web/scripts/sync-facts.mjs --check
```
