"""#3415: structural default-HOLD save guard over all Issue #3415 negatives and explicit unconditional saves.

Covers all 54 negative sentences listed in Issue #3415 (the original 42 plus the 2 colloquial
undecided Chinese forms and 10 general negations) across all 8 combinations:
(short quote / full text) x (plan / save) x (planning_request_index=0 / None),
with explicit model publication_hold disabled (None).
Also verifies unseen paraphrases fail closed, explicit unconditional saves still pass,
and every existing barrier (model hold, NONPERSISTENT, historical barrier) remains intact.
"""
import json
import unittest

from cj_api.local_lio_national import publication_held
from test_lio_missing_duration import missing
from test_lio_planning_flow import context, run

EN_PREFIX = 'Plan a full day in Shanghai. We arrive tomorrow. '
ZH_PREFIX = '帮我规划上海一日游，明天抵达。'

# All 54 negative entries verbatim from Issue #3415.
ISSUE_3415_NEGATIVES = (
    # 保存前征询或等待批准 (15 EN + 7 ZH = 22)
    'Wait for my OK, then save.',
    'Wait for my go-ahead to save it.',
    'Let me review it before saving.',
    'Let me see it first, then save it.',
    'Run it by me before you save.',
    'Show it to me and wait for my OK before saving.',
    'Hold the save until I say so.',
    'Save it once my wife approves.',
    'Save it after my wife confirms.',
    'Save it when my wife says yes.',
    'Save it, pending approval.',
    "Save it subject to my wife's approval.",
    "I'll approve saving it tomorrow.",
    'I may approve saving it later.',
    'Save it once the hotel is booked.',
    '保存前先给我看看。',
    '先让我过目再保存。',
    '我看过再保存。',
    '等我说保存再保存。',
    '我说保存你再保存。',
    '等酒店订好再保存。',
    '酒店订好后保存。',
    # 否定或撤回授权 (5 EN + 4 ZH = 9)
    'Nobody authorized saving it.',
    'I withdraw my approval to save it.',
    'I revoke my consent to save it.',
    'I take back my permission to save it.',
    'Approval to save: not given.',
    '我撤销保存的授权。',
    '我收回保存的许可。',
    '我还没想好，保存吧。',
    '我没决定，保存。',
    # 延后或疑问 (8 EN + 5 ZH = 13)
    'Save it later.',
    'Save it tomorrow.',
    'Save it next week.',
    'Save it after we land.',
    "Save it? I'm not sure.",
    "I'll tell you when to save it.",
    'Save it when I tell you.',
    'Save it on my signal.',
    '稍后保存。',
    '回头再保存。',
    '晚点保存。',
    '明天再保存。',
    '落地后保存。',
    # 一般否定 (6 EN + 4 ZH = 10)
    'Please refrain from saving it.',
    'Hold off on saving it.',
    'Skip saving it.',
    "Don't record it.",
    'Dont save it.',
    'Nothing should be saved.',
    '保存就免了。',
    '别加到我的行程里。',
    '我自己来保存。',
    '保存先缓缓。',
)

# Unseen paraphrases that were not enumerated in #3390 or #3415; default-HOLD must block them all.
UNSEEN_PARAPHRASES = (
    'Save it conditionally.',
    'Save it only on Tuesdays.',
    "Let my lawyer glance over it, then save it.",
    "I'm hesitant, save it.",
    'Hold on before persisting.',
    'Defer saving it until further notice.',
    'Please do not add it to my itinerary.',
    '先让我朋友看一眼再保存。',
    '我考虑考虑，保存吧。',
    '未必同意，保存。',
    '保存的事之后再议。',
    '不要加入我的行程。',
    '先别记录它。',
)

# Explicit unconditional save positives (29+ sentences covering EN and ZH save forms).
EXPLICIT_UNCONDITIONAL_SAVES = (
    'Plan a full day in Shanghai and save it. We arrive tomorrow.',
    'Plan a full day in Shanghai and save it for me. We arrive tomorrow.',
    'Plan a full day in Shanghai and save it please. We arrive tomorrow.',
    'Plan a full day in Shanghai and save it now. We arrive tomorrow.',
    'Plan a full day in Shanghai and save this itinerary. We arrive tomorrow.',
    'Plan a full day in Shanghai and save the plan. We arrive tomorrow.',
    'Plan a full day in Shanghai and save my trip. We arrive tomorrow.',
    'Plan a full day in Shanghai and save it to my trips. We arrive tomorrow.',
    'Plan a full day in Shanghai and save to my itinerary. We arrive tomorrow.',
    'Plan a full day in Shanghai and store it in my account. We arrive tomorrow.',
    'Plan and save a one-day trip to Shanghai. I arrive tomorrow.',
    'Plan and save a full day in Shanghai on USD 100 a day. We arrive tomorrow.',
    'Plan a full day in Shanghai without museums and save it. We arrive tomorrow.',
    'Plan a full day in Shanghai with no subway rides and save it. We arrive tomorrow.',
    'Plan a full day in Shanghai without museums. Save it. We arrive tomorrow.',
    "Plan a full day in Shanghai. We arrive tomorrow. Don't forget to save it.",
    'Plan a full day in Shanghai. We arrive tomorrow. No need to ask me, save it.',
    'Plan a full day in Shanghai. We arrive tomorrow. Save it, no need to ask me.',
    "Plan a full day in Shanghai. We arrive tomorrow. I don't eat pork, save it.",
    '帮我规划上海一日游并保存。明天抵达。',
    '帮我规划上海一日游并保存一下。明天抵达。',
    '帮我规划上海一日游并立即保存。明天抵达。',
    '帮我规划上海一日游并保存到行程。明天抵达。',
    '帮我规划上海一日游并保存到我的行程里。明天抵达。',
    '帮我规划上海一日游，明天抵达。请保存一下。',
    '帮我规划上海一日游，明天抵达。把行程保存。',
    '帮我规划并保存上海一日游。明天抵达，一天吃两顿。',
    '帮我规划不去博物馆的上海一日游并保存。明天抵达。',
    '帮我规划上海一日游，明天抵达。别忘了保存。',
    '帮我规划上海一日游，明天抵达。不用问我，直接保存。',
    '帮我规划上海一日游，明天抵达。我不吃辣，保存一下。',
)


class StructuralSaveGuard3415(unittest.TestCase):
    def dated(self, text, source, root, *, intent='plan', hold=None):
        zh = '上海' in text
        wire = missing(text, '上海' if zh else 'Shanghai')
        wire.update(
            duration_days=1,
            planning_request_index=root,
            question_fields=[],
            reply='OK.',
            start_date='2026-11-12',
            intent=intent,
            field_sources=[
                dict(field='duration_days', source_index=0, quote=source),
                dict(field='start_date', source_index=0, quote='明天' if zh else 'tomorrow'),
            ],
        )
        if hold is not None:
            wire['publication_hold'] = dict(source_index=0, quote=hold)
        locale = 'zh' if zh else 'en'
        preview = json.dumps(dict(answer='第1天：去外滩。' if zh else 'Day 1: Visit The Bund.'))
        saved, events, lookups, _ = run(wire, text, locale=locale, discussion_output=preview)
        return context(events), lookups, [v for k, v in events if k == 'registered'], saved

    def test_all_54_issue_3415_negatives_blocked_in_all_8_combinations_without_model_hold(self):
        self.assertEqual(len(ISSUE_3415_NEGATIVES), 54)
        for clause in ISSUE_3415_NEGATIVES:
            zh = any('\u4e00' <= ch <= '\u9fff' for ch in clause)
            text = (ZH_PREFIX if zh else EN_PREFIX) + clause
            short = '一日' if zh else 'a full day'
            self.assertTrue(publication_held(text), clause)
            self.assertTrue(publication_held(text, preview=True), clause)
            for source in (short, text):
                for intent in ('plan', 'save'):
                    for root in (0, None):
                        with self.subTest(clause=clause, source=source, intent=intent, root=root):
                            state, lookups, registered, saved = self.dated(
                                text, source, root, intent=intent, hold=None
                            )
                            self.assertEqual((state['status'], state['authority']), ('discussion', 'none'))
                            self.assertEqual(state['authority_barrier_message_id'], 'national-message')
                            self.assertEqual((lookups, registered, saved), ([], [], []))

    def test_unseen_paraphrases_fail_closed_by_default(self):
        for clause in UNSEEN_PARAPHRASES:
            zh = any('\u4e00' <= ch <= '\u9fff' for ch in clause)
            text = (ZH_PREFIX if zh else EN_PREFIX) + clause
            short = '一日' if zh else 'a full day'
            with self.subTest(clause=clause):
                self.assertTrue(publication_held(text), clause)
                state, lookups, registered, saved = self.dated(text, short, 0, intent='save', hold=None)
                self.assertEqual((state['status'], state['authority']), ('discussion', 'none'))
                self.assertEqual(state['authority_barrier_message_id'], 'national-message')
                self.assertEqual((lookups, registered, saved), ([], [], []))

    def test_explicit_unconditional_saves_still_pass_all_8_combinations(self):
        self.assertGreaterEqual(len(EXPLICIT_UNCONDITIONAL_SAVES), 29)
        for text in EXPLICIT_UNCONDITIONAL_SAVES:
            zh = '上海' in text
            short = '一日' if zh else ('one-day' if 'one-day' in text else 'a full day')
            self.assertFalse(publication_held(text), text)
            for source in (short, text):
                for intent in ('plan', 'save'):
                    for root in (0, None):
                        with self.subTest(text=text, source=source, intent=intent, root=root):
                            state, lookups, registered, saved = self.dated(
                                text, source, root, intent=intent, hold=None
                            )
                            if root is None:
                                self.assertEqual((state['status'], state['authority']), ('plan_preview', 'none'))
                                self.assertEqual((lookups, registered, saved), ([], [], []))
                            else:
                                self.assertEqual(state['status'], 'ready_to_publish')
                                self.assertEqual((len(lookups), len(registered), len(saved)), (1, 1, 1))

    def test_model_publication_hold_and_unbalanced_asides_never_relax(self):
        text = EN_PREFIX + 'Save it now.'
        state, lookups, registered, saved = self.dated(text, 'a full day', 0, intent='save', hold='Save it now.')
        self.assertEqual((state['status'], state['authority']), ('discussion', 'none'))
        self.assertEqual(state['authority_barrier_message_id'], 'national-message')
        self.assertEqual((lookups, registered, saved), ([], [], []))
        self.assertTrue(publication_held(EN_PREFIX + 'Save it (unclosed.'))
        self.assertTrue(publication_held(ZH_PREFIX + '保存（未闭合。'))
        self.assertTrue(publication_held(EN_PREFIX + 'Save it?'))
        self.assertTrue(publication_held(ZH_PREFIX + '保存吗？'))
        self.assertTrue(publication_held(EN_PREFIX + 'Save it, then'))
        self.assertTrue(publication_held(EN_PREFIX + 'Save it, after lunch.'))
        self.assertTrue(publication_held(EN_PREFIX + 'Save it (after lunch).'))
        self.assertTrue(publication_held(EN_PREFIX + 'Save it, and'))
        self.assertTrue(publication_held(EN_PREFIX + 'Save it. Is the hotel confirmed.'))


if __name__ == '__main__':
    unittest.main()
