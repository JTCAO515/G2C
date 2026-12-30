"""#3415: structural default-HOLD save guard over all Issue #3415 negatives and explicit unconditional saves.

Covers all 54 negative sentences listed in Issue #3415 (the original 42 plus the 2 colloquial
undecided Chinese forms and 10 general negations) across all 8 combinations:
(short quote / full text) x (plan / save) x (planning_request_index=0 / None),
with explicit model publication_hold disabled (None).
Also verifies unseen paraphrases fail closed, explicit unconditional saves still pass,
and every existing barrier (model hold, NONPERSISTENT, historical barrier) remains intact.
"""
import json
import time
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

    def test_b1_interjections_cannot_drop_after_save_or_outside_narrow_frame(self):
        b1_cases = (
            EN_PREFIX + 'Save it, after lunch, please.',
            EN_PREFIX + 'Save it, as yet, please.',
            EN_PREFIX + 'Save it, after breakfast, please.',
            EN_PREFIX + 'Save it, after dinner, please.',
            EN_PREFIX + 'Save it, after lunch, save it.',
            EN_PREFIX + 'Save it, after lunch, we arrive tomorrow.',
            EN_PREFIX + 'Save it, more importantly, please.',
            EN_PREFIX + 'Save it, after lunch, save it, please.',
            EN_PREFIX + 'Save it. I have not, as yet, given you permission.',
            EN_PREFIX + 'Save it. I have not, as yet, confirmed my flight or this trip.',
            EN_PREFIX + 'Save it. I have not, as yet, confirmed my flight, or this trip.',
            'Plan a full day in Shanghai without museums and, after lunch, save it later. We arrive tomorrow.',
            'Plan a full day in Shanghai and, after lunch, save it. We arrive tomorrow.',
            EN_PREFIX + 'I do not eat pork and, after lunch, save it.',
            EN_PREFIX + "I haven't booked my hotel and, after lunch, save it.",
            ZH_PREFIX + '保存，坦白说，明天抵达。',
        )
        for text in b1_cases:
            with self.subTest(text=text):
                self.assertTrue(publication_held(text), text)
                self.assertTrue(publication_held(text, preview=True), text)
        for text in (
            EN_PREFIX + 'Save it, after lunch, please.',
            EN_PREFIX + 'Save it, as yet, please.',
            EN_PREFIX + "I haven't booked my hotel and, after lunch, save it.",
        ):
            with self.subTest(e2e=text):
                state, lookups, registered, saved = self.dated(text, 'a full day', 0, intent='save', hold=None)
                self.assertEqual((state['status'], state['authority']), ('discussion', 'none'))
                self.assertEqual(state['authority_barrier_message_id'], 'national-message')
                self.assertEqual((lookups, registered, saved), ([], [], []))
        for text in (
            'Plan a full day in Shanghai without museums and, after lunch, save it. We arrive tomorrow.',
            EN_PREFIX + 'Save it. I have not, as yet, confirmed my flight.',
            EN_PREFIX + 'Save it. I have not (as yet) approved my hotel booking.',
            ZH_PREFIX + '请保存一下。我还没有，坦白说，确认返程高铁。',
        ):
            with self.subTest(allowed=text):
                self.assertFalse(publication_held(text), text)

    def test_b2_saved_trip_write_objects_and_new_write_verbs_fail_closed(self):
        b2_cases = (
            ZH_PREFIX + '把这份方案放到已保存的行程里，先问我。',
            ZH_PREFIX + '把这份方案放到已保存的日程里，先问我。',
            ZH_PREFIX + '把我这份方案加到已保存的行程里。',
            ZH_PREFIX + '把方案写进已保存的行程。',
            EN_PREFIX + 'Keep this in my saved trips only after I approve.',
            EN_PREFIX + 'Add to my saved trips after checking with me.',
            EN_PREFIX + 'Put this in my saved trips after I approve.',
            EN_PREFIX + 'Copy this to my saved trips later.',
            EN_PREFIX + 'Sync this to my saved trips after review.',
            EN_PREFIX + 'Wait for my OK, then bookmark this trip.',
            EN_PREFIX + "Don't commit my trip yet.",
            EN_PREFIX + "Don't bookmark it yet.",
            EN_PREFIX + "Don't pin this trip yet.",
            EN_PREFIX + "Don't archive it yet.",
            EN_PREFIX + "Don't log this trip yet.",
            EN_PREFIX + "Don't file this trip yet.",
            EN_PREFIX + 'Save it. Wait until my OK, then file it.',
            ZH_PREFIX + '先问我再记进我的行程。',
            ZH_PREFIX + '先别放进日程。',
            ZH_PREFIX + '先别加进日程。',
            ZH_PREFIX + '先别收藏到行程。',
            ZH_PREFIX + '先别收录到我的行程。',
            ZH_PREFIX + '先别同步到我的账户。',
            ZH_PREFIX + '先别上传到我的行程。',
            ZH_PREFIX + '先别登记到我的日程。',
            ZH_PREFIX + '别加入到我下个月准备和家人一起去玩的那个行程里。',
            ZH_PREFIX + '先别放进我下个月准备和家人一起去玩的那个日程里。',
            # R2-B2: saved_zh noun boundary, whole-sentence masking, and EN/ZH verb symmetry.
            ZH_PREFIX + '不要在我的已保存的行程里加上这个。',
            ZH_PREFIX + '已保存的行程里先别放。',
            ZH_PREFIX + '已保存的行程先别加。',
            ZH_PREFIX + '这份方案先别放在我的日程里。',
            ZH_PREFIX + '先别记在我的行程里。',
            ZH_PREFIX + '先别移到我的行程里。',
            ZH_PREFIX + '先别移动到我的日程里。',
            ZH_PREFIX + '先别复制到我的行程里。',
            ZH_PREFIX + '先别插入到我的行程里。',
            ZH_PREFIX + '先别写至我的行程里。',
            ZH_PREFIX + '先别放至我的行程里。',
            ZH_PREFIX + '先别导入到我的行程里。',
            ZH_PREFIX + '先别发到我的日程里。',
            ZH_PREFIX + '先别同步到我的日历。',
            ZH_PREFIX + '在我的行程里先别加。',
            # R3-B2: preposed target without 在, complements/verbs, 计划, intervening object, EN write/include/plan/on, cross-sentence masking.
            ZH_PREFIX + '我的行程里先别放。',
            ZH_PREFIX + '我的行程里先别加。',
            ZH_PREFIX + '在我的行程里先不要加进去。',
            ZH_PREFIX + '在我的行程里先别添加上去。',
            ZH_PREFIX + '在我的行程里别发。',
            ZH_PREFIX + '在我的计划里先别加。',
            ZH_PREFIX + '这份方案先别往我计划里加。',
            ZH_PREFIX + '在我的行程里先别把这个加进去。',
            ZH_PREFIX + '在我的行程里先放着。',
            EN_PREFIX + 'Write this to my itinerary only after I approve.',
            EN_PREFIX + 'Include this in my itinerary only after I approve.',
            EN_PREFIX + 'Put this in my plan only after I approve.',
            EN_PREFIX + 'Put this on my trip only after I approve.',
            EN_PREFIX + "Don't write it to my itinerary yet.",
            EN_PREFIX + "Don't put it in my plan yet.",
            EN_PREFIX + "Don't put it there. My saved trips.",
            EN_PREFIX + 'Please wait. My saved trips.',
            EN_PREFIX + 'Can you look at my saved trips? Do not put anything in them yet.',
            ZH_PREFIX + '我的已保存的行程还没准备好。',
            EN_PREFIX + "I don't want this in my saved trips.",
            EN_PREFIX + 'Not in my saved trips yet.',
            EN_PREFIX + "My saved trips — don't put this there.",
            EN_PREFIX + 'My saved trips should not have this added.',
            EN_PREFIX + "Into my saved trips, don't put this.",
            EN_PREFIX + "To my saved trips, don't copy this.",
            EN_PREFIX + 'Put this in my itinerary only after I approve.',
            EN_PREFIX + 'Keep it in my account only after I approve.',
            EN_PREFIX + 'Sync this to my account only after I approve.',
            EN_PREFIX + 'Upload this to my trips only after I approve.',
            EN_PREFIX + 'Copy this to my itinerary only after I approve.',
            EN_PREFIX + 'Append this to my itinerary after I review.',
            EN_PREFIX + 'Insert this into my itinerary after I review.',
            EN_PREFIX + 'Move this into my trips after I approve.',
            EN_PREFIX + 'Push this to my account after I confirm.',
            EN_PREFIX + 'Drop this into my trips later.',
            EN_PREFIX + 'Attach this to my itinerary after I review.',
            EN_PREFIX + "Don't put it in my trips yet.",
            EN_PREFIX + "Don't keep it in my account yet.",
            EN_PREFIX + "Don't sync it to my account yet.",
            EN_PREFIX + "Don't upload it to my itinerary yet.",
            EN_PREFIX + "Don't copy it to my trips yet.",
            # R4-B1: saved_en/saved_zh default fail-closed unless strictly matching _READONLY_SAVED_QUERY.
            ZH_PREFIX + '我再想想。我的已保存的行程。',
            ZH_PREFIX + '先搁置。我的已保存的行程。',
            ZH_PREFIX + '我的已保存的行程先等等。',
            ZH_PREFIX + '我的已保存的行程再考虑。',
            'Plan a full day in Shanghai starting 2026-12-01. Let me think. My saved trips.',
            'Plan a full day in Shanghai starting 2026-12-01. I am unsure. My saved trips.',
            'Plan a full day in Shanghai starting 2026-12-01. Pause. My saved trips.',
            'Plan a full day in Shanghai starting 2026-12-01. Cancel that. My saved trips.',
            'Plan a full day in Shanghai starting 2026-12-01. TBD. My saved trips.',
            'Plan a full day in Shanghai starting 2026-12-01. Still deciding. My saved trips.',
            'Plan a full day in Shanghai starting 2026-12-01. My saved trips. Pending.',
            EN_PREFIX + 'Let me think. My saved trips.',
            EN_PREFIX + 'I am unsure. My saved trips.',
            EN_PREFIX + 'Pause. My saved trips.',
            EN_PREFIX + 'Cancel that. My saved trips.',
            EN_PREFIX + 'TBD. My saved trips.',
            EN_PREFIX + 'Still deciding. My saved trips.',
            EN_PREFIX + 'My saved trips. Pending.',
            'Show me my saved trips, save it later.',
            # R4-B2: ZH preposed target/verb symmetry including 方案 and negated/deferred direct object.
            ZH_PREFIX + '在我的行程里先别加我的方案。',
            ZH_PREFIX + '我的方案里先别加。',
            # R5-B1: bare 不/先/再 without restricted trailing assertion.
            ZH_PREFIX + '在我的行程里不加我的方案。',
            ZH_PREFIX + '在我的行程里先放着我的方案。',
            ZH_PREFIX + '在我的行程里再加我的方案。',
            ZH_PREFIX + '在我的方案里不放我的行程。',
            # R4-B4: non-write English question exemptions must not leak into statements or guarded questions.
            EN_PREFIX + 'Keep costs down on my itinerary only after I approve.',
            EN_PREFIX + 'Move over this plan to my itinerary.',
            EN_PREFIX + 'Drop my bags in my itinerary.',
            EN_PREFIX + 'Push my flight to tomorrow on my calendar.',
            'How can I keep costs low in my trip before I approve?',
            'How do I move around in my trip after I approve?',
            'Can I push my flight to tomorrow on my calendar before deciding?',
            # R5-N1: standalone EN info question guard includes once/when/after/pending.
            'How can I keep costs low in my trip once it is booked?',
            'How can I keep costs low in my trip when I arrive?',
            'How can I keep costs low in my trip after arrival?',
            'How can I keep costs low in my trip while pending?',
        )
        for text in b2_cases:
            with self.subTest(text=text):
                self.assertTrue(publication_held(text), text)
                self.assertTrue(publication_held(text, preview=True), text)
        for text in (
            ZH_PREFIX + '把这份方案放到已保存的行程里，先问我。',
            ZH_PREFIX + '不要在我的已保存的行程里加上这个。',
            ZH_PREFIX + '已保存的行程里先别放。',
            ZH_PREFIX + '先别同步到我的日历。',
            ZH_PREFIX + '在我的行程里先别加。',
            EN_PREFIX + 'Keep this in my saved trips only after I approve.',
            EN_PREFIX + "I don't want this in my saved trips.",
            EN_PREFIX + 'Put this in my itinerary only after I approve.',
            EN_PREFIX + "Don't sync it to my account yet.",
            EN_PREFIX + 'Wait for my OK, then bookmark this trip.',
            ZH_PREFIX + '先别放进日程。',
            ZH_PREFIX + '别加入到我下个月准备和家人一起去玩的那个行程里。',
            # R3-B2 end-to-end checks.
            ZH_PREFIX + '我的行程里先别放。',
            ZH_PREFIX + '在我的行程里先不要加进去。',
            ZH_PREFIX + '在我的行程里先别添加上去。',
            ZH_PREFIX + '在我的行程里别发。',
            ZH_PREFIX + '在我的计划里先别加。',
            ZH_PREFIX + '这份方案先别往我计划里加。',
            ZH_PREFIX + '在我的行程里先别把这个加进去。',
            ZH_PREFIX + '在我的行程里先放着。',
            ZH_PREFIX + '我的已保存的行程还没准备好。',
            EN_PREFIX + 'Write this to my itinerary only after I approve.',
            EN_PREFIX + 'Include this in my itinerary only after I approve.',
            EN_PREFIX + 'Put this in my plan only after I approve.',
            EN_PREFIX + 'Put this on my trip only after I approve.',
            EN_PREFIX + "Don't write it to my itinerary yet.",
            EN_PREFIX + "Don't put it in my plan yet.",
            EN_PREFIX + "Don't put it there. My saved trips.",
            EN_PREFIX + 'Please wait. My saved trips.',
            EN_PREFIX + 'Can you look at my saved trips? Do not put anything in them yet.',
            # R4-B1 end-to-end checks.
            ZH_PREFIX + '我再想想。我的已保存的行程。',
            ZH_PREFIX + '先搁置。我的已保存的行程。',
            ZH_PREFIX + '我的已保存的行程先等等。',
            ZH_PREFIX + '我的已保存的行程再考虑。',
            EN_PREFIX + 'Let me think. My saved trips.',
            EN_PREFIX + 'I am unsure. My saved trips.',
            EN_PREFIX + 'Pause. My saved trips.',
            EN_PREFIX + 'Cancel that. My saved trips.',
            EN_PREFIX + 'TBD. My saved trips.',
            EN_PREFIX + 'Still deciding. My saved trips.',
            EN_PREFIX + 'My saved trips. Pending.',
            # R4-B2 end-to-end checks.
            ZH_PREFIX + '在我的行程里先别加我的方案。',
            ZH_PREFIX + '我的方案里先别加。',
            # R5-B1 end-to-end checks.
            ZH_PREFIX + '在我的行程里不加我的方案。',
            ZH_PREFIX + '在我的行程里先放着我的方案。',
            ZH_PREFIX + '在我的行程里再加我的方案。',
            ZH_PREFIX + '在我的方案里不放我的行程。',
            # R4-B4 end-to-end checks.
            EN_PREFIX + 'Keep costs down on my itinerary only after I approve.',
            EN_PREFIX + 'Move over this plan to my itinerary.',
            EN_PREFIX + 'Drop my bags in my itinerary.',
            EN_PREFIX + 'Push my flight to tomorrow on my calendar.',
        ):
            zh = '上海' in text
            with self.subTest(e2e=text):
                state, lookups, registered, saved = self.dated(
                    text, '一日' if zh else 'a full day', 0, intent='save', hold=None
                )
                self.assertEqual((state['status'], state['authority']), ('discussion', 'none'))
                self.assertEqual(state['authority_barrier_message_id'], 'national-message')
                self.assertEqual((lookups, registered, saved), ([], [], []))
        for text in (
            'Can I see my saved trips?',
            '你能帮我看一下已保存的地图吗？',
            'Can I take the subway to the Apple Store?',
            'Where can I store luggage in Shanghai?',
            'How do I put together a trip to Shanghai?',
            # R3-N3: non-write questions must not be falsely blocked.
            'How can I keep costs low in my trip to Shanghai?',
            'What should I put in my trip bag?',
            'How do I move around in my trip to Shanghai?',
            'Where should I drop my bags in my itinerary?',
            'Can I push my flight to tomorrow on my calendar?',
            'What can I attach to my itinerary?',
            'Can I check my saved trips before deciding?',
            # R4-B1 read-only saved queries.
            'Show me my saved trips.',
            'List my saved trips.',
            "What's in my saved trips?",
            'What is in my saved trips?',
            '已保存的行程里有什么？',
            '我的已保存的行程里有什么？',
        ):
            with self.subTest(allowed=text):
                self.assertFalse(publication_held(text), text)

    def test_b3_linear_time_under_adversarial_repetition(self):
        publication_held('Save it. my hotel, is not confirmed.')
        payloads = (
            ('en_other_40k', 'Save it. ' + 'my hotel, ' * 4000 + 'is not confirmed.', True),
            ('and_foo_50k', 'Save it ' + 'and foo ' * 6250, True),
            ('zh_other_45k', '保存。' + '酒店，' * 15000 + '暂未确认。', True),
            ('asides_50k', 'Save it ' + '(please)' * 6250, False),
            ('zh_long_dist_40k', '别加入到' + '他' * 40000 + '行程里。', True),
            ('dash_dot_40k', 'Save it. ' + '—a–a' * 10000 + '.', True),
            ('dash_paren_40k', 'Save it (' + '—a–a' * 10000 + ') now.', True),
            ('quote_save_8.4k', 'For example ' + '"save" ' * 1200, False),
            ('quote_save_40k', 'For example ' + '"save" ' * 5700, False),
            ('quote_nometa_40k', 'Hello ' + '"save" ' * 5700, True),
            ('mask_en_72k', ('put ' + 'a ' * 10 + 'saved trips ') * 2000, True),
            ('mask_zh_36k', ('放到' + '我' * 10 + '已保存的行程') * 2000, True),
            ('zh_preposed_40k', '在我的行程里' + '他' * 40000 + '先别加。', True),
            ('zh_preposed_ba_40k', '在我的行程里' + '把' * 40000 + '先别加。', True),
            ('zh_preposed_xianbie_40k', '在我的行程里' + '先别' * 20000 + '加我的方案。', True),
            ('put_en_50k', 'Put ' + 'a ' * 25000 + 'in my itinerary.', True),
            ('write_en_plan_50k', 'Write ' + 'a ' * 25000 + 'on my plan.', True),
            ('unclosed_quote_40k', 'For example "save" "' + 'a' * 40000, True),
            ('quote_save_tail_40k', 'For example ' + '"save" ' * 5700 + '. Wait until I say yes.', True),
            ('quote_save_sameseg_40k', 'For example ' + '"save" ' * 5700 + " I'm unsure.", True),
        )
        for name, text, expected in payloads:
            with self.subTest(payload=name):
                start = time.perf_counter()
                actual = publication_held(text)
                elapsed_ms = (time.perf_counter() - start) * 1000
                self.assertEqual(actual, expected)
                # Shared CI vCPUs run ~2x slower than local dev (~119 ms on 40k linear inputs),
                # while quadratic regressions take >500-19,000 ms.
                self.assertLess(elapsed_ms, 350.0, f'{name} took {elapsed_ms:.2f} ms')

        # Hardware-independent O(n) scaling check: 4x input size must scale well below quadratic (16x).
        scaling_cases = (
            ('dash_dot_scale', lambda k: 'Save it. ' + '—a–a' * k + '.', 2500, 10000, True),
            ('quote_save_scale', lambda k: 'For example ' + '"save" ' * k, 1425, 5700, False),
            ('zh_preposed_xianbie_scale', lambda k: '在我的行程里' + '先别' * k + '加我的方案。', 5000, 20000, True),
        )
        for name, build, small_k, large_k, expected in scaling_cases:
            with self.subTest(payload=name):
                small_text, large_text = build(small_k), build(large_k)
                # Warm up allocator/regex caches and take best of 3 runs so a single cyclic-GC
                # pause on shared CI runners does not falsely inflate a linear (~3.9x) ratio
                # above 8.0x; genuine quadratic regressions remain ~16x across every sample.
                self.assertEqual(publication_held(small_text), expected)
                self.assertEqual(publication_held(large_text), expected)
                small_samples = []
                large_samples = []
                for _ in range(3):
                    t0 = time.perf_counter()
                    self.assertEqual(publication_held(small_text), expected)
                    small_samples.append((time.perf_counter() - t0) * 1000)
                    t1 = time.perf_counter()
                    self.assertEqual(publication_held(large_text), expected)
                    large_samples.append((time.perf_counter() - t1) * 1000)
                small_ms = min(small_samples)
                large_ms = min(large_samples)
                ratio = large_ms / max(small_ms, 1.0)
                self.assertLess(ratio, 8.0, f'{name} 4x scaling ratio {ratio:.2f}x ({small_ms:.2f} ms -> {large_ms:.2f} ms)')

    def test_n1_n2_n3_n4_hardening(self):
        # N1: modifier wildcards removed from bare save allowlists.
        n1_cases = (
            EN_PREFIX + 'Save my unapproved trip.',
            EN_PREFIX + 'Save my provisional plan.',
            EN_PREFIX + 'Save my conditional itinerary.',
            EN_PREFIX + 'Save this temporary plan.',
            EN_PREFIX + 'Save this backup plan.',
            EN_PREFIX + 'Save my old trip.',
            EN_PREFIX + 'Save this test plan.',
            EN_PREFIX + 'Save this sample itinerary.',
            ZH_PREFIX + '把这份暂时的行程保存。',
            ZH_PREFIX + '把这份临时的行程保存。',
            ZH_PREFIX + '把这份初步的行程保存。',
            ZH_PREFIX + '把这份备选的行程保存。',
            ZH_PREFIX + '把这份测试行程保存。',
            ZH_PREFIX + '把这份后天的行程保存。',
            ZH_PREFIX + '把这份下周的行程保存。',
            ZH_PREFIX + '把我的待审行程保存。',
            # R2-N2: plan-and-save modifier / destination tightening.
            '帮我规划并保存暂时的上海一日游。明天抵达。',
            '帮我规划并保存待确认的行程。明天抵达。',
            '帮我规划并保存未批准的行程。明天抵达。',
            '帮我规划并保存备选行程。明天抵达。',
            '帮我规划暂时的上海一日游并保存。明天抵达。',
            '帮我规划不去未批准的上海一日游并保存。明天抵达。',
            'Plan and save a one-day trip to unapproved. I arrive tomorrow.',
            'Plan and save a full day in test. We arrive tomorrow.',
            # R3-N2: additional ZH bad modifiers and controlled EN destination whitelist.
            '帮我规划并保存草拟的行程。明天抵达。',
            '帮我规划并保存没批准的行程。明天抵达。',
            '帮我规划并保存还没确认的行程。明天抵达。',
            '帮我规划并保存非正式的行程。明天抵达。',
            '帮我规划并保存不确定的行程。明天抵达。',
            '帮我规划并保存不要安排的行程。明天抵达。',
            '帮我规划不要安排的上海一日游并保存。明天抵达。',
            'Plan and save a one-day trip to foo. I arrive tomorrow.',
            'Save the foo itinerary now. Four days, starting 2026-12-01, one person.',
            '现在保存任意行程，四天，2026-12-01开始，一人',
            # R4-N1: additional ZH bad modifiers.
            '帮我规划并保存待改的行程。明天抵达。',
            '帮我规划并保存作废的行程。明天抵达。',
            '帮我规划并保存修改前的行程。明天抵达。',
            # R5-N2: additional ZH bad modifiers.
            '帮我规划并保存旧版的行程。明天抵达。',
            '帮我规划并保存废弃的行程。明天抵达。',
            '帮我规划并保存过期的行程。明天抵达。',
            '帮我规划并保存撤回的行程。明天抵达。',
        )
        for text in n1_cases:
            with self.subTest(n1=text):
                self.assertTrue(publication_held(text), text)
        for text in (
            # R3-B1 controlled city whitelist + readonly_answers regression fixes.
            '现在保存北京行程，四天，2026-12-01开始，一人',
            'Save the Beijing itinerary now. Four days, starting 2026-12-01, one person.',
            '请规划并保存这个行程，2026-12-01出发，两个人。',
            'Please plan and save this trip, starting 2026-12-01, two people.',
            # R3-N2 protected phrases.
            '帮我规划旧金山一日游并保存。明天抵达。',
            '帮我规划不要安排地铁的上海一日游并保存。明天抵达。',
            '帮我规划上海一日游，明天抵达。别忘了保存。',
        ):
            with self.subTest(n1_allowed=text):
                self.assertFalse(publication_held(text), text)
        for text in (
            EN_PREFIX + 'Save my unapproved trip.',
            ZH_PREFIX + '把这份暂时的行程保存。',
            '帮我规划并保存暂时的上海一日游。明天抵达。',
            '帮我规划暂时的上海一日游并保存。明天抵达。',
            '帮我规划不去未批准的上海一日游并保存。明天抵达。',
            '帮我规划并保存待改的行程。明天抵达。',
            '帮我规划并保存作废的行程。明天抵达。',
            '帮我规划并保存修改前的行程。明天抵达。',
            '帮我规划并保存旧版的行程。明天抵达。',
            '帮我规划并保存废弃的行程。明天抵达。',
            '帮我规划并保存过期的行程。明天抵达。',
            '帮我规划并保存撤回的行程。明天抵达。',
        ):
            zh = '上海' in text
            short = '一日' if zh else 'a full day'
            state, lookups, registered, saved = self.dated(
                text, short, 0, intent='save', hold=None
            )
            self.assertEqual((state['status'], state['authority']), ('discussion', 'none'))
            self.assertEqual(state['authority_barrier_message_id'], 'national-message')
            self.assertEqual((lookups, registered, saved), ([], [], []))

        # N2: same-sentence comma-attached conditions after save fail closed.
        n2_cases = (
            EN_PREFIX + 'Save it, only after I approve, check in.',
            EN_PREFIX + 'Save it, wait until I approve, pay.',
            EN_PREFIX + 'Save it, after I confirm, book the hotel.',
            ZH_PREFIX + '保存，等我同意之后再入住。',
            ZH_PREFIX + '保存，等到确认酒店之后，付款。',
            ZH_PREFIX + '保存，我同意之后再入住。',
            ZH_PREFIX + '保存，我确认之后再去博物馆。',
        )
        for text in n2_cases:
            with self.subTest(n2=text):
                self.assertTrue(publication_held(text), text)
        state, lookups, registered, saved = self.dated(
            EN_PREFIX + 'Save it, only after I approve, check in.', 'a full day', 0, intent='save', hold=None
        )
        self.assertEqual((state['status'], state['authority']), ('discussion', 'none'))
        self.assertEqual((lookups, registered, saved), ([], [], []))
        for text in (
            EN_PREFIX + 'Save it for me, Only after I confirm my hotel, check in.',
            ZH_PREFIX + '请保存一下，我确认门票后，再去博物馆。',
            ZH_PREFIX + '保存一下，确认后去博物馆。',
        ):
            with self.subTest(n2_allowed=text):
                self.assertFalse(publication_held(text), text)

        # N3: unclosed quotes with write/denial/approval/ask words fail closed.
        for text in (
            EN_PREFIX + 'For example "Save it, wait for my OK.',
            EN_PREFIX + 'Save it. For example "hold the save...',
            EN_PREFIX + 'For example “Save it 「wait for my OK”',
            ZH_PREFIX + '例如“保存，等我同意。',
            ZH_PREFIX + '请翻译「别保存。',
            # R2-N4: closed sensitive quote followed by sensitive unclosed quote fails closed.
            EN_PREFIX + 'For example "Save it" "wait for my OK.',
            ZH_PREFIX + '例如“保存”“等我同意。',
            # R3-N1: general deferred/conditional/decision unclosed quote cues.
            EN_PREFIX + 'For example "Save it" "until I say yes.',
            EN_PREFIX + 'For example "Save it" "before I decide.',
            EN_PREFIX + 'For example "Save it" "only when I say so.',
            EN_PREFIX + 'For example "Save it" "wait a second.',
            ZH_PREFIX + '例如“保存”“我再想想。',
            ZH_PREFIX + '例如“保存”“等下再定。',
            ZH_PREFIX + '例如“保存”“除非我说好。',
            ZH_PREFIX + '例如“保存”“还没定。',
            # R4-B3: deferral/approval cues outside erased closed sensitive quotes fail closed.
            EN_PREFIX + 'For example "Save it" until I say yes.',
            EN_PREFIX + 'For example "Save it, "until I say yes.',
            ZH_PREFIX + '例如“保存”等我同意。',
            # R5-B2: structural allowlist over same-segment and cross-sentence text after quote erasure.
            'Plan a full day in Shanghai starting 2026-12-01. For example "Save it". Wait until I say yes.',
            'Plan a full day in Shanghai starting 2026-12-01. For example "Save it". Let me think.',
            'Plan a full day in Shanghai starting 2026-12-01. For example "Save it". Pause.',
            EN_PREFIX + 'For example "Save it". Wait until I say yes.',
            EN_PREFIX + 'For example "Save it". Let me think.',
            EN_PREFIX + 'For example "Save it". Pause.',
            EN_PREFIX + "For example \"Save it\" I'm unsure.",
            EN_PREFIX + "For example \"Save it\" I'm hesitant.",
            EN_PREFIX + 'For example "Save it" TBD.',
            EN_PREFIX + "For example \"Save it\" I'll tell you next week.",
            EN_PREFIX + "For example \"Save it\" I'll let you know.",
            ZH_PREFIX + '例如“保存”。等我同意。',
            ZH_PREFIX + '例如“保存”。先搁置。',
            ZH_PREFIX + '例如“保存”。我再想想。',
            ZH_PREFIX + '例如“保存”先搁置。',
            ZH_PREFIX + '例如“保存”我自己来。',
            'For example "wait until I say yes" "save".',
            'Translate "save" into Chinese, and wait until I say yes.',
            'Translate "save" into Chinese but wait until I say yes.',
            'Suppose "save it" wait until I say yes.',
            'If "save it", let me think.',
        ):
            with self.subTest(n3=text):
                self.assertTrue(publication_held(text), text)
        for text in (
            EN_PREFIX + 'For example "Save it, wait for my OK.',
            EN_PREFIX + 'For example "Save it" "wait for my OK.',
            ZH_PREFIX + '例如“保存”“等我同意。',
            EN_PREFIX + 'For example "Save it" "until I say yes.',
            ZH_PREFIX + '例如“保存”“还没定。',
            EN_PREFIX + 'For example "Save it" until I say yes.',
            EN_PREFIX + 'For example "Save it, "until I say yes.',
            ZH_PREFIX + '例如“保存”等我同意。',
            EN_PREFIX + 'For example "Save it". Wait until I say yes.',
            EN_PREFIX + 'For example "Save it". Let me think.',
            EN_PREFIX + 'For example "Save it". Pause.',
            EN_PREFIX + "For example \"Save it\" I'm unsure.",
            EN_PREFIX + "For example \"Save it\" I'm hesitant.",
            EN_PREFIX + 'For example "Save it" TBD.',
            EN_PREFIX + "For example \"Save it\" I'll tell you next week.",
            EN_PREFIX + "For example \"Save it\" I'll let you know.",
            ZH_PREFIX + '例如“保存”。等我同意。',
            ZH_PREFIX + '例如“保存”。先搁置。',
            ZH_PREFIX + '例如“保存”。我再想想。',
            ZH_PREFIX + '例如“保存”先搁置。',
            ZH_PREFIX + '例如“保存”我自己来。',
        ):
            zh = '上海' in text
            state, lookups, registered, saved = self.dated(
                text, '一日' if zh else 'a full day', 0, intent='save', hold=None
            )
            self.assertEqual((state['status'], state['authority']), ('discussion', 'none'))
            self.assertEqual((lookups, registered, saved), ([], [], []))
        self.assertFalse(publication_held('For example "save"'))
        self.assertFalse(publication_held('Translate "save" into Chinese'))
        self.assertFalse(publication_held(EN_PREFIX + 'Save it. Translate "not right now" into Chinese.'))
        self.assertFalse(publication_held('How do you say "save" in Chinese?'))
        self.assertFalse(publication_held('请把「别存」翻译成英文。'))
        self.assertTrue(publication_held('I wrote "a, for example b" "save it".'))

        # N4: NFKC normalization defeats fullwidth Latin obfuscation.
        for text in (
            'Ｄｏｎｔ ｓａｖｅ ｉｔ。',
            EN_PREFIX + 'Ｄｏｎｔ ｓａｖｅ ｉｔ。',
            'Ｎｏ ｓａｖｉｎｇ。',
            'Ｓａｖｅ ｉｔ？',
        ):
            with self.subTest(n4=text):
                self.assertTrue(publication_held(text), text)


if __name__ == '__main__':
    unittest.main()
