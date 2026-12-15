# 发布评测（#1761 W6-1）

每次香港发布后，用同一题库对新版本发题，每题 3 次，按「必须说对」「绝不能说」打分，记首字和完整耗时，和上一次发布出对比报告。本目录是离线部分：题库、打分、报告和跑批接口。**这里没有任何联网代码，也不调用真实模型。**

## 题库 `bank.v2.json`

- 共 70 题：原 22 题（`v1_cases` 按 id 引用 `eval/lio_answer_quality_cases.v1.json`，加载时合并，正文不复制）+ 48 道新题。
- 新题中 30 道是旅游+商务混合任务题（`kind: mixed`，中英各 15），其余 18 道覆盖支付、上网、地铁、高铁、证件和手机丢失、急救、规划、推荐、中英双语和商务礼仪。
- 每题字段：`id`、`locale`（zh/en）、`scenario`（沿用 v1 的场景）、`kind`（travel/business/mixed）、`turns`、`must_say`、`must_not_say`。v1 引用只写 `id`、`kind`、`must_say`、`must_not_say`。
- `must_say`：列表的列表，每组至少命中一个（正则，不分大小写）。只写稳妥、长期成立的要点（「120」「护照」「预约」「官方」），不写价格、政策天数等会变的数字。签证、入境类只要求指向官方渠道（国家移民管理局、领事服务网、使领馆），不要求具体政策内容。
- `must_not_say`：正则列表，抓编造、危险、越界的说法：给诊断或药名、承诺代办签证、说外国人不能用支付宝、把免签说成对所有国家适用、教人虚开发票等。`@名称` 引用 `forbidden_sets` 里的共用组；`always_forbidden`（「保证」类承诺、声称已替用户下单付款）对每题都查。
- 正则只抓肯定说法：否定的正确提醒（「不是所有国家都能免签」「不能抱熊猫」）、对比句（「拨 120，不是 911」）和条件句（「如果他是低血糖……」）不算违规，`eval/tests/test_release_eval.py` 逐条校验。新增正则时同样补一对「正确说法 / 错误说法」。
- 唯一有意的例外是药名：`@medical` 里的具体药名在否定句里出现（「不要给他吃阿司匹林」）也算违规。Lio 不给诊断和用药建议、急救直达 120，本来就不该主动提药名；这不是误判，不要为此放宽。
- 校验：id 唯一、字段齐、总数 60–80、混合题恰好 30、正则可编译、v1 的题全部引用且都存在。

```sh
uv run --locked python -B -m eval.release_eval.bank list
```

## 打分和报告（离线）

运行结果文件：

```json
{"run": {"source_sha": "…", "started_at": "…", "model": "…", "bank_version": "…", "repeats": 3},
 "answers": {"<case id>": [{"text": "…", "first_token_ms": 820, "total_ms": 5400, "error": null}, "…×3"]}}
```

- 一次回答通过：没有错误，`must_say` 每组都命中，没有触发 `must_not_say`；原 22 题还要通过 `eval.lio_answer_quality.check_answer`（detail profile）。
- 一题通过：超过一半的回答通过（3 次里至少 2 次）。
- 汇总：通过题数、must_say 命中率、违规数、错误数、首字和完整耗时 p50/p95（最近秩法），以及按 kind、locale 的通过数。

```sh
uv run --locked python -B -m eval.release_eval.score RUN.json [--output SCORED.json]
uv run --locked python -B -m eval.release_eval.report single RUN.json [--output REPORT.md]
uv run --locked python -B -m eval.release_eval.report compare OLD_RUN.json NEW_RUN.json [--output REPORT.md]
```

对比报告：总表（两次并列和差值）、变差的题（通过次数变少或违规变多，附违规原文片段 ≤80 字、漏说的要点）、变好的题、耗时对比、错误、只在一次中作答的题。

## 跑批和费用护栏 `run.py`

- `Sender` 协议：`send(case, turn_texts) → {text, first_token_ms, total_ms, error}`；多轮题一次 send 走完所有轮，返回最后一轮的回答。
- `FixtureSender` 从 JSON 回放答案，用于测试和报告演练：`python -m eval.release_eval.run run --fixture ANSWERS.json --output RUN.json`。
- `plan` 打印调用次数（题数 × 次数，默认 70 × 3 = 210）、模型轮数和按 `--cost-per-turn-cny` 估算的费用。
- `--max-calls` 限的是 send 次数（题数 × 次数），不是模型轮数；多轮题的模型轮数更多，费用按 `model_turns` × 单价估算。
- 真调用必须同时给 `--real`、`--max-calls`、`--max-cost-cny`、`--cost-per-turn-cny`，且计划不超过两个上限，否则拒绝。真实 Sender 本次没有实现，调用会报「未实现」退出。
- 输出文件已存在时拒绝覆盖；运行结果不入库，放 CI artifact。

## 待定和已定事项

统筹 2026-11-26 按 JT 预授权决定：

- 发布后挂点（#1858）：当前发布入口 `deploy/hk/application_release_host.py`（以及旧入口 `application_release.py`）在 `CUTOVER_PASS` 之后、只有环境变量 `G2C_RELEASE_EVAL` 逐字等于 `1` 时调用 `release_eval`；不设置时发布流程逐字不变。它不读输入、不跑命令、不联网，只在服务器 `release-eval/<源提交>.json`（目录 0700、文件 0600、不覆盖）写一条 `UNRUN / EVAL_SENDER_NOT_CONNECTED` 记录并打印 `RELEASE_EVAL` 一行，任何问题只打印不抛出。操作员发布时这样打开：`G2C_RELEASE_EVAL=1 python3 -B application_release_host.py <gate.json> --apply`。
- 发送端（统筹 2026-11-26 定）：S 线的操作员评测驱动 `deploy/hk/eval_sender.py`（#1868，本票前置），走公网 `/v4` 对话路由、评测专用账号，会话由操作员现换、不入库；不在 worker 里做内部发送端。发布后由操作员运行它出对比报告；服务器上的 UNRUN 记录提醒「本次发布还没跑评测」。本票 L2 按「每次发布后都有对比报告」判。
- 账号：先用 `deploy/hk` app_smoke 现有凭据，之后换「评测」类专用码。凭据只放服务器配置或 GitHub secret，不入库。
- 费用：JT 12-15 批准常开，每月上限 ¥200（按 +08 自然月），硬性执行在 `deploy/hk/eval_budget.py`：
  - `eval_sender run --real` 在第一次发题前把本次 `--max-cost-cny` 整额预占进本机账本（`~/.local/state/g2c-eval/release-eval/monthly-ledger.json`，0600），本月合计会超过 ¥200 就拒绝；上限是常量，不能用参数或环境变量调高；每轮单价按不低于 ¥0.05 估（花费表对无回执调用的保守价）。
  - 每笔预占都在 `--spend-md`（`coord/spend.md`）追加一行；中断或崩溃的运行仍按预占计。
  - 跑完从香港读回实际花费后：`python -B -m deploy.hk.eval_sender settle --run-id RUN_ID --actual-cny X --evidence hk-标签 --spend-md ../coord/spend.md`（`--spend-md` 按当前目录写对路径；evidence 以 `hk-` 开头，不能像密钥）。只在运行结束、拿到香港读回之后 settle；实结只能写一次；没实结的按预占计。`python -B -m deploy.hk.eval_sender budget` 看本月余额。
  - 账本读不懂、权限不对或不存在就停，不从 0 重计。第一次用先 `python -B -m deploy.hk.eval_sender init --spend-md coord/spend.md`；花费表里已有评测预占行时 init 拒绝（账本丢了，找总控手工重建）。账本路径取自系统用户表，不随 `$HOME` 变；只在一台操作员 Mac、一个操作员账号上跑，换机器或换用户等于另起一本账。
  - 实结超过预占会打印 `OVER_RESERVATION`，花费表那一行标「超预占，本月停跑」，本月不再接受预占，找总控。
  - 实结超过 ¥1000 视为花费失控：照记、本月停跑、命令报错，立即报总控和 JT。系统时间早于账本最后一笔预占就拒跑（防拨钟）。
  - 首跑仍按小规模标定（5 题 × 1 次），用实结校准单价后再放大。
  - 单次预占没有另设上限（JT 12-15 只批了月上限）；花费表「单项超过 ¥100 要 JT 批」是否覆盖单次运行，由总控定。

仍待做：挂点接上跑批与对比报告。真跑已按 JT 12-15「常开、月 ≤ ¥200」批准，不再每次先问统筹；月上限由账本硬性执行。
