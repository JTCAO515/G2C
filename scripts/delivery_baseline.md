# 离线复算交付基线

从仓库根目录用 Python 标准库运行。只读取命令行指定的脱敏 CSV，向标准输出写 JSON。输入和输出留在仓库外。工具不联网、不访问会话或凭据、不触发 CI，也不判断能否合并。

```sh
python3 -B scripts/delivery_baseline.py --prs "$DATA/PR-120.csv" \
  --ci "$DATA/CI-339.csv" --jobs "$DATA/job-3894.csv" \
  --lint "$DATA/pr-lint-492.csv" --group-by milestone
python3 -B -m unittest -v scripts.test_delivery_baseline
```

`DATA` 指向本地 CSV 目录。文件名和行数可变。同一仓库、同一截止时间的快照一起使用。只抽取部分 PR 时，同步筛选关联表。按工作包分析时，在 PR 表添加 `package` 列并使用 `--group-by package`。每个 PR 只指定一个事先约定的工作包。分组标签会原样输出，请用脱敏代号。里程碑取 `m`，缺标签归入 `(unassigned)`，不从标题或票号推断。全体见 `all`。

## 输入

UTF-8，可带 BOM。时间使用带时区的 ISO 8601。除 Token 汇总外允许多余列。计数为非负整数，表头必须保留。时间、首次审查分钟和退回次数缺证据时留空。

| 参数 | 必需列 | 约定 |
|---|---|---|
| `--prs` | `pr,head,ci,openUTC,mergedUTC,approvedUTC,first,changes` | 最终 head、选定的最终 CI 运行号、创建、合并、同 head 最后批准时间。首次合规审查耗时（分钟）和 REQUEST CHANGES 次数来自上游审查汇总。可选 `ciRuns` 用于核对运行总数。 |
| `--ci` | `pr,run,head,result,attempts,createdUTC,endUTC,jobs` | 每个 run 一行，含最后结论、尝试总次数和全部尝试的 Job 行数。 |
| `--jobs` | `pr,run,id,name,conclusion,started_at,completed_at,run_attempt,runnerOrSteps` | 每次尝试的每个 Job 一行。尝试从 1 起。执行器或步骤证据为 1、0、unknown 或空。 |
| `--lint` 可选 | `number,id,head_sha,conclusion,updated_at` | number 是 PR 号。缺表时检查后等待未知。 |
| `--tokens` 可选 | `input_tokens,cached_input_tokens,output_tokens,reasoning_output_tokens` | 只接受这四列和一行全样本汇总。缓存属于输入，推理属于输出，分别校验上限。未缓存输入由相减得到。缺表为 null。禁止传入会话明细，不向工作包分摊。 |

同表内按 PR 号、运行号、Job ID 或 lint ID 去掉完全重复的行。同 ID 冲突、孤立关联、跨 PR 的 Job 或越界尝试会报错退出。PR、CI 的 `head` 和 lint 的 `head_sha` 必须为完整的 40 位十六进制 SHA，统一小写后精确匹配，短值或空值会报错。相同 head 的不同运行各自计算占用，`heads` 只计一次。每次运行超过首次的尝试计入 `extra_attempts`。CI 结论分别统计，空结论为 pending。取消、跳过、未完成均不计为失败或通过。

## 重试前发生了什么

`ci.results` 统计工作流最终结论。另看 `attempts.before_retry`（所有非最后一次尝试）和 `attempts.last_by_result`（最后一次尝试，按工作流最终结论分组）。每组的 `total` 按运行号和尝试序号去重。每次尝试里每种证据最多计一次，同一次可以命中多种，不能把类别相加当作尝试总数。

- 有执行器或步骤记录时，`executed_failure`、`executed_cancelled`、`executed_success` 分别表示至少一个 Job 失败、取消、成功。先失败再重试通过会在前一组保留失败，在后一组保留成功。
- `skipped` 为跳过，`unassigned_cancelled` 为未获执行器就取消，`unassigned` 为其他未分配。缺执行器明细但有成功结论时单列 `inferred_success`。
- 已声明的尝试没有 Job 记录，或有 Job 无法判定执行情况或结论，记 `unknown`。仅有工作流失败不能推断某个 Job 执行失败，部分记录缺失还需核对 `jobs.incomplete_runs`。

## 读结果

- `minutes` 按 PR 给出有效数 n、缺样本数 missing、中位数 P50 和排序第 ⌈0.9 × n⌉ 位 P90。无样本为 null。创建至合并为 lead，创建至首次审查和最终批准为 first_review 和 approval。reviews.known 是有退回计数的 PR 数。工具不核验审查者身份。
- 只用 PR 指定、同 head、合并前成功结束的最终 CI 计算 ci_wall（创建到结束）和 queue（创建到首次执行，含重试前的尝试）。post_checks 从该 CI 结束、同 head 最近一次合并前成功的 lint、最终批准三者最晚时间算到合并。缺任一证据不推算。不能将并行阶段相加，也不能把等待全部归因于调度。
- `estimated_minutes.runner` 是所有尝试逐 Job 结束减开始之和，含已执行的失败和取消。pg 只计 postgres-shard 前缀，swift 只计同名 Job，final_head 计最终提交上的所有运行。三者均为子集。跳过不计，未分配的非跳过项只在 unassigned 单列，倒序或缺失区间单独计数。成功但缺执行器明细按历史口径估算，计入 inferred_from_success。其他无执行证据的未知项不计分钟。
- `jobs` 中的 cancelled_runs_with_work、cancelled_runs_without_work 和 cancelled_runs_unknown 区分取消前是否执行过。zero_job_runs 表示快照声明 0 个 Job。计数器省略未出现的类别。缺运行、Job 或尝试不全、执行不明、时长无效时查看 runner_sample_partial 及对应计数。部分总数只覆盖可算记录。缺最终运行见 unmatched_final_run，缺 CI 样本见 no_ci_sample。输入未提供的历史无法自行恢复。
- 执行器分钟不折算为账单。仅凭合并记录无法认定旅客结果有效、真机已验、七日无回退或效率改善。比较试点前应另核对同类样本、验收证据与观察窗。
