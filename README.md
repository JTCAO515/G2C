# G2C

G2C 是面向来华旅客的中英双语 iOS 应用。后端是 CJ Agent，网站是 [go2china.space](web/)。旅客可以问 Lio、查看和调整行程、使用在华办事工具，并在「我的」管理账号和记忆。场景覆盖旅行、商务与在华就医协助，具体服务边界见 [ADR-0010](docs/adr/0010-local-assistant-and-scene-packs.md)。

## 从哪里开始

| 要做的事 | 入口 |
|---|---|
| 在 Xcode 打开 App，区分预览、Beta 和本地验收 | [App 运行与验收](ios/App/README.md) · [Swift 包与测试](ios/README.md) |
| 找到 Ask Lio、行程、工具和「我的」 | [CJLioUser 与 CJShell](ios/Modules/CJShell/README.md) · [页面容器](ios/Modules/CJShell/Sources/CJLioUser/LioTabContainer.swift) |
| 启动本地 API、检查迁移 | [后端](backend/README.md) · [数据库](backend/migrations/README.md) |
| 跟踪一条消息如何生成回复 | [Worker](scripts/run_worker.py) → [新旧链路分派](backend/cj_api/lio_harness_host.py) → [Harness 单轮处理](backend/cj_api/lio_harness/turn.py) |
| 复核回答质量 | [多轮回归集](eval/multiturn/README.md) · [Lab](lab/README.md) · [评测与切换条件](https://github.com/JTCAO515/G2C/issues/2657) |
| 查产品决策与接口 | [ADR 索引](docs/adr/README.md) · [架构](docs/architecture.md) · [契约约定](docs/contracts.md) · [API 定义](contracts/api/openapi.json) |
| 找到工作包和未完验收 | [Build 101 产品票（#18）](https://github.com/JTCAO515/G2C/milestone/18) · [工程与运维（#15）](https://github.com/JTCAO515/G2C/milestone/15) · [七条责任线与队列](docs/plan/issue-plan.md#责任线与工作包) |
| 接手任务、验证和提交 PR | [AGENTS.md](AGENTS.md) 的阅读顺序 · [工程协作](docs/engineering.md) · [关票规则](docs/adr/0007-issue-closure-workflow.md) |

**查进度**请看 [里程碑](https://github.com/JTCAO515/G2C/milestones)、[Issue](https://github.com/JTCAO515/G2C/issues)、[开放 PR](https://github.com/JTCAO515/G2C/pulls) 和[对应提交的 CI](https://github.com/JTCAO515/G2C/actions/workflows/ci.yml)。[规划](docs/plan/issue-plan.md)与[依赖索引](https://github.com/JTCAO515/G2C/issues/5)解释任务关系，[交接快照](HANDOFF.md)帮助续作。早期的[范围](docs/scope.md)、[界面规格](docs/ui.md)和[准备清单](docs/readiness.md)保留当时的设计依据，实际入口与放行状态要按目标版本核对。

## 开发时要保护什么

- **正式行程由旅客确认。** Lio 提出改动，旅客确认后由服务端校验身份、归属和版本并提交。本机「想去」、对话建议和正式行程是不同状态。回执不明时先查原操作，避免重复写入。见 [ADR-0014](docs/adr/0014-journey-and-trip-ops.md)。
- **记忆按授权使用。** 核对主体、适用范围、同意和当前状态。停用、撤回或删除后，旧会话与缓存也要遵守限制。见[记忆规格](docs/memory.md)、[数据模型](docs/adr/0015-memory-data-model.md)和[删除与同意](docs/adr/0016-memory-erasure-and-consent.md)。新账号与数据独立，不继承旧账号、行程、订阅或权益。
- **区分代码和实际启用范围。** Lio 新链路由[开关和账号范围](backend/cj_api/lio_harness/switch.py)控制，默认关闭。未启用或新链路在计量与写入前明确不接管时，沿用原路径。已经开始的调用不能因报错而转到旧链路重做。保留授权、计量和记忆检查。[设计方案](docs/plan/build100/README.md)和本地评测都不能证明线上已切换。

## 本地检查

从仓库根目录按改动范围选用。Python 版本见 [.python-version](.python-version)，依赖由 [uv.lock](uv.lock) 锁定。非数据库套件还会用 Node.js 运行网站测试。

```sh
uv sync --locked
uv run --locked python -B scripts/test.py       # 非 PostgreSQL 检查
uv run --locked python -B scripts/pg_suites.py  # 私有 PostgreSQL 测试集群
python3 -B .github/scripts/swift_packages.py    # 核对 Swift 包清单，不编译
```

PostgreSQL 套件需要本机数据库工具，完整运行需准备 16 和 17，见[后端说明](backend/README.md)。Swift 单包测试和 App 构建见 [iOS 指南](ios/README.md)。合并看[精确提交的 CI 与独立审查](docs/engineering.md#测试与交付证据)。开发权限不包含发布、付费调用或删除旧数据，仓库公开可读也不等于授予开源许可。
