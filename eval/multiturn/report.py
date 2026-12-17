"""把执行结果写成中文报告（#2647 / #2651）。"""
from eval.multiturn.categories import CATEGORIES

SOURCE_NAMES = {'five_travelers_20261208': '五旅客 260 轮', 'five_users_20261209': '五用户 12 道同题',
                'codex_four_20261209': 'Codex 四组剧本', 'gaps_20261209': '补缺题'}
SPLIT_NAMES = {'optimize': '优化用', 'validate': '验证用', 'sealed': '封存'}
VERDICT_NAMES = {'pass': '通过', 'fail': '不通过', 'judge_error': '评委出错', 'unjudged': '未判'}
TRIGGER_NAMES = {'should': '该触发', 'should_not': '不该触发'}


def pct(value):
    return '—' if value is None else f'{value * 100:.1f}%'


def category_name(key):
    if key == 'turn_expectation':
        return '本轮预期行为'
    if key.startswith('code:'):
        return '代码判据 ' + key[5:]
    category, trigger = key.split(':')
    return f"{CATEGORIES[category]['label']}（{TRIGGER_NAMES[trigger]}）"


def markdown(summary, meta, failures):
    lines = [f"# 多轮回归集结果：{meta['chain']} · {meta['profile']}", '']
    lines += [f"- 链路：{meta['chain']}；开关组：{meta['profile']}；评委：{meta['judge']}；每题连跑 {meta['reps']} 次",
              f"- 题集：{', '.join(meta['splits'])}；题集摘要 `{meta['cases_digest'][:16]}`；代码 `{meta['source_commit'][:12]}`",
              f"- 时间：{meta['started']} 至 {meta['finished']}",
              f"- 费用估算：作答 ¥{summary['cost_cny']['answer']}，评委 ¥{summary['cost_cny']['judge']}"
              + (f"；硬上限 ¥{meta['max_cny']}" if meta.get('max_cny') else '')]
    if meta.get('stopped'):
        lines.append(f"- **提前停下**：{meta['stopped']}（未跑的轮次不在结果里）")
    if meta.get('inputs_missing_turns'):
        lines.append(f"- **资料未知**：{meta['inputs_missing_turns']} 轮找不到模型请求文件，评委没看到这些轮的资料")
    if meta.get('judge_skipped'):
        lines.append(f"- **评委跳过**：{meta['judge_skipped']}")
    if meta.get('same_vendor_reference'):
        lines.append('- **同厂商评判，仅供参考**：评委和作答模型同厂商（没有独立评委），这些判次单独统计，不作正式结论')
    ledger = summary.get('ledger') or {}
    for model, item in sorted((ledger.get('answer') or {}).items()):
        lines.append(f"- 作答记账 {model}：{item['calls']} 次调用，输入 {item['prompt_tokens']} / 输出 "
                     f"{item['completion_tokens']} token，¥{item['cny']}")
    if ledger.get('judge'):
        j = ledger['judge']
        lines.append(f"- 评委记账 {j['model']}：{j['calls']} 次调用（出错 {j['errors']}），输入 {j['prompt_tokens']} / "
                     f"输出 {j['completion_tokens']} token，¥{j['cny']}")
    capped = summary.get('amap_cap') or {}
    if capped.get('runs'):
        lines.append(f"- **高德到了评测日上限**：{capped['runs']} 次判次（{capped['turns']} 个轮次）没判，不算进通过率；"
                     "有这种判次的轮次也不算进「每次都通过」")
    if ledger.get('amap'):
        a = ledger['amap']
        paths = '，'.join(f'{path} {count}' for path, count in a['by_path'].items()) or '无'
        lines.append(f"- 高德记账（现网 key，评测日上限 {a['daily_cap']}）：{a['calls']} 次，被日上限拒绝 {a['refused']} 次；"
                     f"按接口：{paths}")
    lines.append('')
    runs, every = summary['runs'], summary['all_reps_pass']

    def rate_or_skipped(item):  # 评委被跳过时，按来源、按分组、去掉受影响判次后的通过率也都没有意义
        return '—（评委跳过）' if meta.get('judge_skipped') else f"{pct(item['rate'])}（{item['pass']}/{item['n']}）"

    if meta.get('judge_skipped'):  # 评委没跑：通过率没有意义，不写 0%
        rate_cell = every_cell = '—（评委跳过）'
    else:
        note = '（同厂商评判，仅供参考）' if meta.get('same_vendor_reference') else ''
        rate_cell = f"{pct(runs['rate'])}（{runs['pass']}/{runs['n']}）{note}"
        every_cell = f"{pct(every['rate'])}（{every['pass']}/{every['n']}）{note}"
    lines += ['## 总体', '',
              '| 指标 | 数值 |', '|---|---|',
              f"| 判定轮（可跑 / 全部） | {summary['applicable_turns']} / {summary['turns']} |",
              f"| 单次通过率 | {rate_cell} |",
              f"| 连跑 {meta['reps']} 次全对的比例 | {every_cell} |",
              f"| 无正文 | {summary['no_answer']} |",
              f"| 受链路做不了的操作影响（记忆页操作、只今天等）的判次 | {summary['degraded']['n']}，其中通过 {summary['degraded']['pass']} |",
              f"| 去掉这些判次后的单次通过率 | {rate_or_skipped(summary['clean'])} |",
              f"| 不适用（链路缺前提，不计入分母） | {summary['not_applicable_turns']} 轮 |"]
    same = summary.get('same_vendor') or {}
    if same.get('n'):
        independent = summary['independent']
        lines += [f"| 独立评委的单次通过率 | {pct(independent['rate'])}（{independent['pass']}/{independent['n']}） |",
                  f"| 同厂商评判（仅供参考）的单次通过率 | {pct(same['rate'])}（{same['pass']}/{same['n']}） |"]
    lines.append('')
    lines += ['判定结果分布：' + '，'.join(f"{VERDICT_NAMES.get(k, k)} {v}" for k, v in sorted(summary['verdicts'].items())), '']
    lines += ['## 按来源', '', '| 来源 | 单次通过率 |', '|---|---|']
    for name, item in summary['by_source'].items():
        lines.append(f"| {SOURCE_NAMES.get(name, name)} | {rate_or_skipped(item)} |")
    lines += ['', '## 按分组', '', '| 分组 | 单次通过率 |', '|---|---|']
    for name, item in summary['by_split'].items():
        lines.append(f"| {SPLIT_NAMES.get(name, name)} | {rate_or_skipped(item)} |")
    lines += ['', '## 按失败类型', '', '每类判据单独计数；一轮可以同时在几类上不通过。', '',
              '| 失败类型 | 判次 | 不通过 | 不通过率 | 评委出错 |', '|---|---|---|---|---|']
    for key, item in sorted(summary['by_category'].items(), key=lambda kv: -kv[1]['fail']):
        rate = '—（评委跳过）' if meta.get('judge_skipped') else pct(item['fail'] / item['n'] if item['n'] else None)
        lines.append(f"| {category_name(key)} | {item['n']} | {item['fail']} | {rate} | {item['judge_error']} |")
    tail = summary.get('trailing_question') or {}  # 旧的 summary.json 没有这一项
    if tail.get('n'):
        lines += ['', f"结尾是问句的回答：{pct(tail['rate'])}（{tail['count']}/{tail['n']}）。代码统计，只报比例，"
                  '不进通过率；答完后的可选追问不算“多余追问”不通过。']
    if failures:
        lines += ['', '## 不通过的轮（每轮取第一次不通过的那次）', '',
                  '完整回答、评委理由和送给模型的完整内容见 `results.jsonl` 对应行的 `model_inputs`。', '']
        for row in failures:
            reasons = [f"{c['id']}：{c['detail']}" for c in row.get('code', []) if not c['passed']]
            reasons += [f"{j['id']}：{j['reason']}" for j in row.get('judge', []) if j['verdict'] != 'pass']
            lines.append(f"- `{row['dialogue']}/{row['session']}/{row['turn']}` 第 {row['rep']} 次 — "
                         + '；'.join(reasons)[:600])
    return '\n'.join(lines) + '\n'


def first_failures(rows):
    seen, out = set(), []
    for row in rows:
        key = (row['dialogue'], row['session'], row['turn'])
        if row.get('verdict') in ('fail', 'judge_error') and key not in seen:
            seen.add(key)
            out.append(row)
    return out
