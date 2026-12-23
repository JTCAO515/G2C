# Go2China (G2C)

**Go2China（G2C）** 是面向来华旅客的 AI 旅行随行应用，由 **iOS 客户端**、**CJ Agent 后端** 与官网 [go2china.space](web/) 组成。旅客可以通过 **Ask Lio** 随时提问与调整行程，在 **Trips** 查看当日安排、分城日程、地图与离线随行路书，在 **Toolkit & Lio's Picks** 使用在华实用工具与精选推荐，并在 **Me** 管理账号、出示卡、明信片邀请与个人记忆。

服务场景覆盖旅行、商务与在华就医协助，具体边界见 [ADR-0010](docs/adr/0010-local-assistant-and-scene-packs.md)。界面与问答以中英为核心，并按统一多语种架构向 7 语种（`zh / en / fr / ja / ru / es / ko`）演进，高风险安全与过敏提示严格遵循 fail-closed 复核门禁。

---

## 系统概览

```text
iOS App (Swift 6 / SwiftUI · CJShell & CJLioUser)
  ├── Ask Lio（对话、上下文标签、行程差异提议、记忆确认）
  ├── Trips（Today / Itinerary / Map / Roadbook · Journey 单一真相源）
  ├── Toolkit & Lio's Picks（精选橱窗、翻译/汇率/打车/点餐工具、Ed25519 验签内容热更）
  └── Me（正式登录与邀请码、偏好与记忆管理、出示卡、明信片邀请）
          │
          ▼ HTTPS / JSON 契约（contracts/api/openapi.json）
CJ Agent Backend (Python 3.14 / FastAPI / PostgreSQL 16–17)
  ├── API 边界（认证、RLS 租户隔离、限流、计量预算、热开关门禁）
  ├── Worker（run_worker → lio_harness_host → lio_harness 单轮与工具链路）
  └── 数据层（PostgreSQL 迁移、行级安全 RLS、对象存储加密日备）
          │
          ├── Web 官网（web/）与运营工作台（jt/ · vercel-beta-admin/）
          └── 香港 Beta 运维与审计发布链（deploy/hk/ · deploy/release-tools/）
```

---

## 目录结构

| 目录 / 文件 | 说明 |
|---|---|
| [ios/](ios/README.md) | Swift 6 iOS 客户端与模块化 Swift Packages（主壳 `ios/Modules/CJShell/`、App 工程与验收 `ios/App/`） |
| [backend/](backend/README.md) | CJ Agent 后端服务、认证、记忆、行程、工具、安全闸门与 [PostgreSQL 迁移](backend/migrations/README.md) |
| [contracts/](contracts/api/openapi.json) | API OpenAPI 定义、消息/行程/工具契约与 UI 契约 |
| [knowledge/](knowledge/places/picks/PILOT-SH-BJ.md) | 九城访客事实库、景点/酒店/餐饮数据、多语种词库与 Lio's Picks 内容覆盖层 |
| [deploy/](deploy/hk/README.md) | 香港 Beta 容器编排、热开关、监控告警、日备恢复与[审计发布工具](deploy/release-tools/README.md) |
| [web/](web/) · [jt/](jt/) · [vercel-beta-admin/](vercel-beta-admin/) | 面向旅客的官网（`go2china.space`）、本地运营工作台与 Beta 管理后台 |
| [eval/](eval/multiturn/README.md) · [lab/](lab/README.md) · [tooling/](tooling/) | 多轮对话回归评测集、Lio Lab 评测实验台与离线优化工具链 |
| [scripts/](scripts/run_worker.py) | 本地测试入口（`test.py`、`pg_suites.py`）、Worker 启动器、迁移与内容打包脚本 |
| [docs/](docs/architecture.md) | [架构说明](docs/architecture.md)、[ADR 决策索引](docs/adr/README.md)、[契约约定](docs/contracts.md)、[工程规范](docs/engineering.md)与[规划队列](docs/plan/issue-plan.md) |

---

## 从哪里开始

| 目标 | 入口 |
|---|---|
| 在 Xcode 打开 App，区分预览、Beta 与本地验收 | [App 运行与验收](ios/App/README.md) · [Swift 包与测试](ios/README.md) |
| 定位 Ask Lio、Trips、Toolkit/Picks 与 Me 页面 | [CJLioUser 与 CJShell](ios/Modules/CJShell/README.md) · [底部标签容器](ios/Modules/CJShell/Sources/CJLioUser/LioTabContainer.swift) |
| 启动本地 API、查看数据模型与迁移 | [后端指南](backend/README.md) · [数据库迁移](backend/migrations/README.md) |
| 追踪一条消息从入站到生成回复的完整链路 | [Worker](scripts/run_worker.py) → [新旧链路分派](backend/cj_api/lio_harness_host.py) → [Harness 单轮](backend/cj_api/lio_harness/turn.py) · [规划流程](LIO-PLANNING-FLOW.md) |
| 核查多轮回答质量与切换门槛 | [多轮回归集](eval/multiturn/README.md) · [Lab](lab/README.md) · [评测与切换条件](https://github.com/JTCAO515/G2C/issues/2657) |
| 查阅架构决策、接口契约与项目进度 | [ADR 索引](docs/adr/README.md) · [架构](docs/architecture.md) · [契约](docs/contracts.md) · [API 定义](contracts/api/openapi.json) · [交接快照](HANDOFF.md) |
| 查看里程碑、任务单与发布运维手册 | [Build 101（#18）](https://github.com/JTCAO515/G2C/milestone/18) · [工程与运维（#15）](https://github.com/JTCAO515/G2C/milestone/15) · [香港部署](deploy/hk/README.md) · [发布链](deploy/release-tools/README.md) |
| 接手开发、自测与提交 PR | [AGENTS.md](AGENTS.md) · [工程协作](docs/engineering.md) · [关票规则](docs/adr/0007-issue-closure-workflow.md) |

实时工程进展以 GitHub [里程碑](https://github.com/JTCAO515/G2C/milestones)、[Issue](https://github.com/JTCAO515/G2C/issues)、[开放 PR](https://github.com/JTCAO515/G2C/pulls) 与[对应提交的 CI](https://github.com/JTCAO515/G2C/actions/workflows/ci.yml) 为准。早期 [范围](docs/scope.md)、[界面规格](docs/ui.md) 和 [准备清单](docs/readiness.md) 保留原始设计依据，实际放行口径以目标版本及最新 ADR 为准。

---

## 开发时必须守住的红线

- **正式行程由旅客确认（[ADR-0014](docs/adr/0014-journey-and-trip-ops.md)）**：Lio 只提出差异化建议，旅客确认后由服务端校验身份、归属与版本号再提交。本机「想去」、对话提议与已确认正式行程保持清晰状态隔离；回执不明时必须先对账原操作，防止重复写入。
- **记忆按授权使用与擦除闭环（[记忆规格](docs/memory.md) · [ADR-0015](docs/adr/0015-memory-data-model.md) · [ADR-0016](docs/adr/0016-memory-erasure-and-consent.md)）**：严格校验主体、适用范围、显式同意与当前状态；停用、撤回或删除后，历史会话与缓存同步生效。新账号完全隔离，不继承旧账号的数据、行程或权益。
- **安全与事实诚实（Fail-Closed）**：未做实地或官方复核的门店事实槽位必须保持未知（绝不伪造 `Verified by Lio` 或酒店星级）；高风险安全与过敏提示在未获母语复核前强制回退已审英文；客户端热更新内容包必须通过 Ed25519 验签与防回滚校验。
- **严格区分代码合入与线上启用**：服务端功能开关由 [开关配置](deploy/hk/configuration.py) 与 [热开关机制](deploy/hk/hot_switches.py) 显式登记控制，Lio 新链路默认受[开关和范围](backend/cj_api/lio_harness/switch.py)门控；已经开始的调用绝不因报错静默回退重做。设计文档与本地评测均不能替代线上真实读回证据。
- **审查与合入纪律**：任何改动均须走 PR、通过精确提交的独立审查与必需 CI 绿灯后再合入（见 [AGENTS.md](AGENTS.md) 与 [测试与交付证据](docs/engineering.md#测试与交付证据)）；数据库迁移、ABI 锁定文件与 `c0.source.json` 须遵循专项审批与重签流程。

---

## 本地检查与测试

从仓库根目录按改动范围选择执行。Python 版本由 [.python-version](.python-version) 指定（`3.14`），依赖由 [uv.lock](uv.lock) 锁定；非数据库套件同时会调用 Node.js 执行网站相关测试。

```sh
# 1. 同步 Python 锁定依赖
uv sync --locked

# 2. 非 PostgreSQL 单元与契约检查
uv run --locked python -B scripts/test.py

# 3. 私有 PostgreSQL 集成套件（完整运行需本机准备 PG 16 / 17，见 backend/README.md）
uv run --locked python -B scripts/pg_suites.py

# 4. Swift 包清单核对与核心包单元测试（完整 App 构建见 ios/README.md）
python3 -B .github/scripts/swift_packages.py
swift test --package-path ios/Modules/CJShell
```

---

## 权限与许可声明

开发权限不包含线上发布、付费外部调用或删除既有数据；本仓库即使公开可读也不代表授予开源许可。
