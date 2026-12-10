# 构建 100 方案文档

构建 100（里程碑 #16「构建 100 · Harness 重做与下一版」，总票 [#2639](https://github.com/JTCAO515/G2C/issues/2639)）的规划依据。2026-12-09 由 [#2641](https://github.com/JTCAO515/G2C/issues/2641) 从本机工作区入库，后续票引用这里的路径。

| 文件 | 内容 |
|---|---|
| [harness-redo-plan.md](harness-redo-plan.md) | 《入境游 agent harness 重做规划》：一条消息的八步、主链路重做、事实与工具、呈现、记忆、评测与护栏；第九节是推进顺序和 12-09 的拍板结果 |
| [memory-plan-v3.md](memory-plan-v3.md) | 《Lio 记忆专项方案》第三版：四层记忆、确认方式、本趟出行信息、记忆页、剧本题 |
| [simulation-comparison.md](simulation-comparison.md) | Codex 四组游客模拟与 12-09 五用户记忆模拟的对照汇总，及其对重做规划的改动 |
| [proactive-reminders.md](proactive-reminders.md) | 主动提醒方案（A-1 #2845）：提醒规则表、触发记录格式、计算位置与送达、本机通知上限、与现有实现的关系、开关与停点 |

说明：

- 三份文档按 12-09 定稿原文入库，只把本机路径换成仓库路径或说明；两份模拟的原件没有入库，剧本和同题已整理进多轮回归集 `eval/multiturn/cases/`（#2647）。
- 文中“你”“负责人”都指 JT；“笔记 01～08”是调研笔记，未入库，结论已写进正文并标了出处。
- 文档写的是方案，不是现状。实现进度以 GitHub Issue 为准；与仓库里的 ADR 冲突时以 ADR 为准。
- 新主链路的模块结构与接口由 M 线另行入库（`docs/design/lio-harness-interfaces.md`，#2698）。
