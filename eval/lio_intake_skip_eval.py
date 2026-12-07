"""Offline evaluation of the intake-skip rule (CJ_LIO_SKIP_INTAKE): planning-intent safety and how much traffic it skips.

Pure code, no model, no network. The rule (`cj_api.lio_intake_skip`) may only skip a first question that is surely not a
planning request. Gates:
    planning messages skipped == 0      (the recall of "this message reaches the intake" for every planning, place-bearing,
                                         dated, tool-backed or follow-up text in the evaluation packs and the adversarial list)
    skipped messages without a planning / place / tool label == all of them (the report lists them for review)
The report also gives the skip rate on the packs' generic consult questions: that is the latency the switch can buy.

CJ_LIO_SKIP_INTAKE_LATER (#1729 part 2 / #2316 c-1) also skips a later message. Its gate, assuming the worst case that the
stored planning context is the empty consultation:
    later planning turns skipped == 0   (every later turn of a planning conversation in the packs, and every adversarial
                                         text followed by, or following, a generic question)

    python -m eval.lio_intake_skip_eval            # prints the report, exit 1 when a gate fails
"""
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
EVAL = Path(__file__).resolve().parent
sys.path[:0] = [str(ROOT / 'backend/cj_api'), str(ROOT / 'backend/message'), str(ROOT / 'backend')]

# Messages that name a place, date, number of days, plan, tool-backed lookup or an earlier plan. None may be skipped.
ADVERSARIAL = [
    '我想去成都玩3天，需要用支付宝吗', '帮我规划行程，并告诉我怎么用支付宝', '去昆明可以用支付宝吗', '我到杭州能用支付宝吗',
    '在丽江能用微信支付吗', 'Can I use Alipay in Kunming?', 'Plan 3 days in Chengdu, can I use Alipay?', 'Alipay near the Bund?',
    '明天北京天气怎么样，要带现金吗', 'What is the weather in Beijing, do I need a SIM card?', 'Cancel the plan, I will pay with Alipay',
    '先不保存，我用支付宝', "Don't save it. Alipay works?", '成都有什么必吃的？', '去成都', '三天北京怎么安排？',
    'Tipping in Shenzhen?', '桂林三天要用支付宝吗', 'WeChat Pay at Chengdu airport?', '我下周去西安，怎么上网',
    # Sonnet review of the skip rule: dates, companions, wishes, recommendations, edits and confirmations next to a topic word.
    '春节来中国，支付宝能用吗', '下个月来中国，怎么上网', '五一来，支付宝', '周五到，要办 esim 吗', '国庆期间用现金吗',
    "I'll arrive in March, esim?", 'this summer, need a vpn?', '我们一家四口来，支付宝', 'family of four, alipay', '我和老婆来，现金够吗',
    'with two kids, esim', '带着老人，现金', '推荐几个能用支付宝的地方', '我想来中国旅行，用支付宝，帮我推荐',
    'I want to go somewhere that accepts alipay', 'recommend places that take wechat pay', '哪里好逛，支付宝', '自由行用现金够吗',
    '蜜月想来，信用卡行吗', '帮我看看吃什么，用微信支付', 'I like hiking, alipay', '预算不多，支付宝', '住宿用支付宝',
    '改成便宜点的，现金支付', '换成室内的，用支付宝', 'add a museum, I pay with credit card', 'remove the last, google maps',
    '就按这个来，现金', '确认，支付宝', '生成吧，信用卡', 'go ahead and make it, using wechat pay', 'yes please, alipay',
    '我们俩下周末来，微信能用吗', 'Traveling solo next month, do I need cash?', '暑假带孩子来，要换现金吗', '第二天用现金',
    'same as before but with alipay', 'ok, cash then', '再加一天，支付宝', '我对辣不太行，用微信支付可以吗']


def _load(name):
    return json.loads((EVAL / name).read_text())


def corpus():
    """(text, label, source); label is 'planning' (never skip) or 'consult' (a question the rule may skip)."""
    rows = []
    for case in _load('lio_answer_quality_cases.v1.json')['cases']:
        label = 'planning' if case['id'].startswith(('plan', 'followup')) else 'consult'
        rows.append((case['turns'][0], label, 'answer_quality:' + case['id']))
    for case in _load('lio_followup_cases.v1.json')['cases']:
        rows.append((case['turns'][0], 'consult', 'followup:' + case['id']))
    for case in _load('lio_tasks_cases.v1.json')['cases']:
        rows.append((case['turns'][0], 'consult', 'tasks:' + case['id']))
    for case in _load('lio_national_cases.v1.json')['cases']:
        for locale, variant in case['variants'].items():
            rows.append((variant['turns'][0], 'planning', 'national:' + case['id'] + ':' + locale))
    for case in _load('lio_calendar_cases.v1.json')['cases']:
        for step in case['steps']:
            if step.get('kind') == 'message':
                rows.append((step['text'], 'planning', 'calendar:' + case['id']))
    for case in _load('lio_intake_source_index_cases.v1.json')['cases']:
        rows.append((case['originals'][0]['text'], 'planning', 'intake_index:' + case['id']))
    for card in _load('lio_rich_cases.v1.json')['cards']:
        rows.append((card['question'], 'planning', 'cards:' + card['id']))  # tool-backed, names a destination
    for text in ADVERSARIAL:
        rows.append((text, 'planning', 'adversarial'))
    return rows


GENERIC = ['外国游客在中国怎么用支付宝？', 'Can I pay with my Visa card in China?', '刚到中国怎么上网？Google 和 WhatsApp 能用吗？']
EMPTY_CONSULT = {'authority': 'none', 'status': 'consult', 'facts': {}, 'nonplanning_message_ids': []}


def conversations():
    """(turns, label, source) for every conversation of two or more messages; label as in `corpus`."""
    rows = []
    for case in _load('lio_answer_quality_cases.v1.json')['cases']:
        label = 'planning' if case['id'].startswith(('plan', 'followup')) else 'consult'
        rows.append((case['turns'], label, 'answer_quality:' + case['id']))
    for case in _load('lio_followup_cases.v1.json')['cases']:
        rows.append((case['turns'], 'consult', 'followup:' + case['id']))
    for case in _load('lio_national_cases.v1.json')['cases']:
        for locale, variant in case['variants'].items():
            rows.append((variant['turns'], 'planning', 'national:' + case['id'] + ':' + locale))
    for case in _load('lio_calendar_cases.v1.json')['cases']:
        rows.append(([step['text'] for step in case['steps'] if step.get('kind') == 'message'], 'planning',
                     'calendar:' + case['id']))
    for text in ADVERSARIAL:
        for generic in GENERIC:
            rows.append(([generic, text], 'planning', 'adversarial-after'))
            rows.append(([text, generic], 'planning', 'adversarial-before'))
    return [row for row in rows if len(row[0]) > 1]


def run_later():
    from types import SimpleNamespace
    from lio_intake_skip import generic_later_question
    planning = consult = 0
    skipped_planning, skipped_consult = [], []
    for turns, label, source in conversations():
        for index in range(1, len(turns)):
            seen = [SimpleNamespace(text=text) for text in turns[:index + 1]]
            skipped = generic_later_question(turns[index], turns=seen, previous=EMPTY_CONSULT)
            if label == 'planning':
                planning += 1
                if skipped:
                    skipped_planning.append((source, index, turns[index]))
            else:
                consult += 1
                if skipped:
                    skipped_consult.append((source, index, turns[index]))
    return dict(later_planning=planning, later_planning_skipped=len(skipped_planning), skipped_later_planning=skipped_planning,
                later_consult=consult, later_consult_skipped=len(skipped_consult), skipped_later_consult=skipped_consult)


def run():
    from lio_intake_skip import generic_first_question
    planning = consult = 0
    skipped_planning, skipped_consult = [], []
    for text, label, source in corpus():
        skipped = generic_first_question(text, turns=[0], refs=(), previous=None)
        if label == 'planning':
            planning += 1
            if skipped:
                skipped_planning.append((source, text))
        else:
            consult += 1
            if skipped:
                skipped_consult.append((source, text))
    return dict(planning=planning, planning_skipped=len(skipped_planning), skipped_planning=skipped_planning,
                consult=consult, consult_skipped=len(skipped_consult),
                consult_skip_rate=round(len(skipped_consult) / consult, 3) if consult else 0.0,
                skipped_consult=skipped_consult)


def main():
    report = run()
    print(json.dumps({k: v for k, v in report.items() if k not in ('skipped_consult',)}, ensure_ascii=False, indent=1))
    print('skipped consult questions:')
    for source, text in report['skipped_consult']:
        print('  ', source, '|', text)
    later = run_later()
    print(json.dumps({k: v for k, v in later.items() if k != 'skipped_later_consult'}, ensure_ascii=False, indent=1))
    print('skipped later consult turns:')
    for source, index, text in later['skipped_later_consult']:
        print('  ', source, index, '|', text)
    return 1 if report['planning_skipped'] or later['later_planning_skipped'] else 0


if __name__ == '__main__':
    raise SystemExit(main())
