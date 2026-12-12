# 工程协作与验证

从 [AGENTS.md](../AGENTS.md) 的阅读顺序开始。核对当前任务和父票、最新主线、开放 PR、CI 与冻结状态。[Issue](https://github.com/JTCAO515/G2C/issues) 记录进度，[规划](plan/issue-plan.md)说明依赖，[ADR](adr/README.md)记录决策。交接快照里的旧分工或旧授权不能替代当前指派。

## 角色与写权

**任务写清预期结果、允许改动的范围、必须保留的行为和验收证据。** 按[子票模板](../.github/ISSUE_TEMPLATE/slice.md)列出 2–6 个可核对的验收项，标明证据级别。实现方法由执行者根据仓库现状选择，优先复用已有模块和验证入口。

- 从最新 `origin/main` 建独立分支，只改获分配的文件，保留他人的在途工作。开 PR 前按 [ADR-0007 §2](adr/0007-issue-closure-workflow.md) 逐一核对开放 PR 的变更文件，遵守共享文件与[互斥范围](../.github/scripts/pr_overlap.py)。有依赖的 PR 按依赖顺序合并。
- 新功能默认关。遇到跨线写权冲突，或需要调整既有测试断言、开关默认值，先报总控。不得为通过检查删除、跳过或放宽测试。一般阻塞写明受阻的验收项、证据与解除条件，继续已授权且不受影响的部分。
- 改 `AGENTS.md`、ADR、放宽门禁、变更已应用迁移或冻结契约，以及超出[授权清单](authorizations/)的外部操作，按仓库停点交总控转 JT 决定。写清拟做动作、影响、建议与完成条件。账号权限、费用、真实数据删除、生产和对外发布都要核实具体授权。收到 STOP 后停止新动作，通知相关负责人，只做安全收尾与只读核对，等明确恢复指令。

例如，修复行程确认超时，验收要能证明断网重启后按原操作查回结果、只写一次、其他账号读不到。具体如何组织代码和复现故障由执行者决定。

写法参考 OpenAI 的 [Codex 目标与验证](https://developers.openai.com/cookbook/examples/codex/using_goals_in_codex) 和 [GPT-6.3 提示建议](https://developers.openai.com/api/docs/guides/latest-model#prompting-best-practices)。票据、权限与门禁由本仓库规定。

## 信任边界

新增或修改校验时，先确定数据进入系统的边界及校验的安全职责（#185）。

- **边界必须校验并 fail-closed**：HTTP/客户端输入、数据库读出的行、外部服务返回值（模型、地点、JWKS、邮件等）、配置与环境变量、反序列化的持久数据，以及跨用户 scope、鉴权和签名。保留这些检查及其负例。
- **领域对象只校验一次**：在构造函数（`__post_init__`）或工厂函数建立有效对象；之后进程内传递时信任该对象，不重复检查类型和字段。
- **严格 JSON 解码只有一个实现**：Python 用 `cj_strict_json.reject_duplicates`，Swift 用 `CJStrictJSON` 的 `StrictJSONReader` 加本模块 `StrictJSONPolicy`。不复制解析器；边界间的差异（深度、根类型、fragments）写在策略里。
- **紧凑 JSON 编码只有一个实现**：Python 用 `cj_strict_json.compact`；`sort_keys` / `ensure_ascii` / `allow_nan` 决定落库与参与哈希的字节，由各调用方按其既定格式显式给出，不得为了统一而改动。
- 项目自己的函数、仓储和 frozen dataclass 返回值，不再逐层做类型防御；内部适配器由类型注解和测试约束，不用 `inspect` / `callable()` 反射判断。
- 仅为防范项目内部代码写错的运行时自查交给测试，不新增此类检查。
- **持久数据一致性**：冗余字段可能与事件不一致时，在仓储读出边界核对一次；消费方不重复重放同一份已验证数据。不同时间点对可变外部状态的必要复核，以及安全/隔离职责，不能当成内部重复校验删除。
- 清理前逐处确认边界与职责。检查承担边界或安全职责时，保留并在 PR 说明；不改契约、迁移或权限来绕过它。只删除专门测试内部防御的用例，逐条说明；边界、隔离、安全相关测试保留。
- PR 列出删除的检查（文件:行与理由）、保留的检查及理由、删除的测试。新增校验的审查问题是：“是否在信任边界上，内部是否重复防御”。

## 测试与交付证据

按受影响的行为选择[本地检查](../README.md#本地检查)和专项验收。契约、迁移、鉴权、签名、计量与数据删除等高风险变更，逐项覆盖 [ADR-0007 §3](adr/0007-issue-closure-workflow.md) 的追加检查。保留跨账号拒绝、重启恢复、旧任务晚到与备份恢复后数据不复活等相关反例。严重事实错误、隔离、确认或撤回失效不能用平均分抵消。

| 级别 | 证据能证明什么 |
|---|---|
| L0 | 可重复的单测、契约检查、模拟响应或静态检查 |
| L1 | 本地真实组合，如私有数据库配本地 API 和 FakeProvider，或指定系统的模拟器操作 |
| L2 | 获准的真实服务调用、身份、数据与回执，注明环境、用量与未知费用 |
| L3 | 真机、受邀内测或目标网络中的实际体验，注明设备、版本、语言与覆盖范围 |

功能票的 L0/L1 项全部通过才可关闭。只能在 L2/L3 证明的项目保留原框，按 [ADR-0007 §1](adr/0007-issue-closure-workflow.md) 标注 `→ L2 #32` 或 `→ L3 #29` 并在对应验证票回链。验证、决策和发布票沿用原验收。写入结果未知时先只读核对原动作，再决定能否重试。平台拒绝后不得换身份、路径或工具绕过。

### 提交与合并

- 按 [PR 模板](../.github/pull_request_template.md) 首行用 `Closes #子票号` 关联完整交付，写明精确 base/head、红线类别和逐项证据。标注环境、范围、复现入口及 PASS / FAIL / UNRUN / UNKNOWN。分段交付用 `Refs #子票号` 加 `Part n/m` 说明缺口。PR 挂所属里程碑。
- 合并前核对精确 head 的全部适用检查与独立审查。审查者不得继承作者上下文或自批，放行评论首行写 `Review: APPROVE <40 位 head SHA>` 并附逐项结论。head 变化后复核。总控按[合并脚本](../.github/scripts/merge_pr.py)检查冻结与冲突，锁定 head 合并。禁止直推 main、强推或改写历史。
- [CI](../.github/workflows/ci.yml) 按[路径规则](../.github/scripts/ci_paths.py)决定 PR 跑哪些任务。只有 `docs/` 与根 `HANDOFF.md` 属于 `docs_only`，根 `README.md` 和 `ios/` 下的说明都不在其中。按规则跳过的检查没有实际执行。合并后核对 main 全量 CI，取消或被替换的运行不能作为发布证据。
- 开 PR、阻塞和合并时在子票简记 head、结果与未跑项。合并后回填验收框和 PR 链接，同步父票。交接按 [AGENTS.md](../AGENTS.md) 单独处理，修改 [JSON 源](handoff.json) 后用 `python3 -B scripts/handoff.py render` 重新生成，再用 `python3 -B scripts/handoff.py check` 校验。不要手改生成文件。

## 环境与敏感信息

工具版本与命令见[后端](../backend/README.md)和 [iOS](../ios/README.md)，迁移顺序看[清单](../backend/migrations/manifest.json)。按目标入口的配置读取代码确认环境、必需项和缺失行为。测试与生产隔离，缺配置不得静默连接旧资源。凭据走安全渠道，服务端秘密不进 App。仓库和 PR 不写凭据、本机绝对路径或原始旅客数据。日志、录屏与构建产物留在仓库外，仅引用[脱敏证据](evidence.md)。
