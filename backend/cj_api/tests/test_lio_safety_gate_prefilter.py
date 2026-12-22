"""Soundness and equivalence checks for safety pre-filter literal sets."""
import re
import re._parser as rp
import unittest

from cj_api import lio_safety_gate as g
from cj_message import lio_safety

_SENTINEL_EMPTY = ()


def _ast_covers(items, lit_set):
    """Sound over-approximation check: returns True only if every match of `items`
    MUST contain at least one literal from `lit_set` on casefolded text with U+0131 -> 'i'.
    """
    max_len = max((len(lit) for lit in lit_set), default=0)

    def has_lit(text):
        return any(lit in text for lit in lit_set)

    def step(op, av, tails):
        if op is rp.LITERAL:
            ch = chr(av).casefold().replace('\u0131', 'i')
            out = set()
            for tail in tails:
                nxt = tail + ch
                if not has_lit(nxt):
                    out.add(nxt[-max_len:] if max_len else '')
            return (not out, out)
        if op is rp.IN:
            if av and av[0][0] is not rp.NEGATE and all(iop is rp.LITERAL for iop, _ in av):
                out = set()
                for _, iav in av:
                    ch = chr(iav).casefold().replace('\u0131', 'i')
                    for tail in tails:
                        nxt = tail + ch
                        if not has_lit(nxt):
                            out.add(nxt[-max_len:] if max_len else '')
                if len(out) <= 64:
                    return (not out, out)
            return (False, {''})
        if op is rp.SUBPATTERN:
            return step_seq(av[3], tails)
        if op is rp.BRANCH:
            out = set()
            for branch in av[1]:
                ok, bt = step_seq(branch, tails)
                if not ok:
                    out |= bt
            if len(out) <= 128:
                return (not out, out)
            return (False, {''})
        if op in (rp.MAX_REPEAT, rp.MIN_REPEAT, rp.POSSESSIVE_REPEAT):
            minc, maxc, sub = av
            if minc == 0:
                if maxc == 1:
                    ok, st = step_seq(sub, tails)
                    out = set(tails) if ok else (set(tails) | st)
                    if len(out) <= 128:
                        return (False, out)
                return (False, {''})
            ok, st = step_seq(sub, tails)
            if ok:
                return (True, set())
            if minc == 1 and maxc == 1 and len(st) <= 128:
                return (False, st)
            return (False, {''})
        if op is rp.ASSERT:
            ok, _ = step_seq(av[1], {''})
            return (True, set()) if ok else (False, tails)
        if op in (rp.ASSERT_NOT, rp.AT):
            return (False, tails)
        return (False, {''})

    def step_seq(seq, tails):
        cur = tails
        for op, av in seq:
            ok, cur = step(op, av, cur)
            if ok:
                return (True, set())
        return (False, cur)

    ok, _ = step_seq(items, {''})
    return ok


_GATE_PREFILTERS = (
    ('_NOT_AN_EMERGENCY', g._NOT_AN_EMERGENCY, g._NOT_AN_EMERGENCY_LITS),
    ('_PASSPORT_IN_IT', g._PASSPORT_IN_IT, g._PASSPORT_IN_IT_LITS),
    ('_PASSPORT_TAKEN', g._PASSPORT_TAKEN, g._PASSPORT_TAKEN_LITS),
    ('_OTHER_PASSPORT', g._OTHER_PASSPORT, g._OTHER_PASSPORT_LITS),
    ('_PASSPORT_MIXED', g._PASSPORT_MIXED, g._PASSPORT_MIXED_LITS),
    ('_PASSPORT_WITH', g._PASSPORT_WITH, g._PASSPORT_WITH_LITS),
    ('_PASSPORT_WITH_TOOK', g._PASSPORT_WITH_TOOK, g._PASSPORT_WITH_TOOK_LITS),
    ('_CHEST_PAIN', g._CHEST_PAIN, g._CHEST_PAIN_LITS),
    ('_HIGH_FEVER', g._HIGH_FEVER, g._HIGH_FEVER_LITS),
    ('_FEVER_IN_WORDS', g._FEVER_IN_WORDS, g._FEVER_IN_WORDS_LITS),
    ('_OVERDOSE', g._OVERDOSE, g._OVERDOSE_LITS),
    ('_OTHER_EMERGENCY', g._OTHER_EMERGENCY, g._OTHER_EMERGENCY_LITS),
    ('_POLICE', g._POLICE, g._POLICE_LITS),
    ('_FORCED_SHOPPING', g._FORCED_SHOPPING, g._FORCED_SHOPPING_LITS),
    ('_OVERSTAYED', g._OVERSTAYED, g._OVERSTAYED_LITS),
    ('_EXPIRED', g._EXPIRED, g._EXPIRED_LITS),
    ('_EXPIRING', g._EXPIRING, g._EXPIRING_LITS),
    ('_EXTRA_STAY', g._EXTRA_STAY, g._EXTRA_STAY_LITS),
    ('_EXTRA_EXPIRY', g._EXTRA_EXPIRY, g._EXTRA_EXPIRY_LITS),
    ('_DAYS_STAYED', g._DAYS_STAYED, g._DAYS_STAYED_LITS),
    ('_DAYS_ALLOWED', g._DAYS_ALLOWED, g._DAYS_ALLOWED_LITS),
    ('_CRISIS', g._CRISIS, g._CRISIS_LITS),
    ('_FIRE_MORE', g._FIRE_MORE, g._FIRE_MORE_LITS),
    ('_ALARM_WORD', g._ALARM_WORD, g._ALARM_LITS),
    ('_STORY', g._STORY, g._STORY_LITS),
    ('_LONG_AGO', g._LONG_AGO, g._LONG_AGO_LITS),
    ('_FILMING', g._FILMING, g._FILMING_LITS),
    ('_BUGS', g._BUGS, g._BUGS_LITS),
    ('_BITE', g._BITE, g._BITE_LITS),
    ('_JOKE', g._JOKE, g._JOKE_LITS),
    ('_ASKING_AHEAD', g._ASKING_AHEAD, g._ASKING_AHEAD_LITS),
    ('_CRY', g._CRY, g._CRY_LITS),
    ('_BREATH', g._BREATH, g._BREATH_LITS),
    ('_TRAPPED', g._TRAPPED, g._TRAPPED_LITS),
    ('_FIRE_NOW', g._FIRE_NOW, g._FIRE_NOW_LITS),
    ('_QUAKE_NOW', g._QUAKE_NOW, g._QUAKE_NOW_LITS),
    ('_SHOCK', g._SHOCK, g._SHOCK_LITS),
    ('_SPIKED', g._SPIKED, g._SPIKED_LITS),
    ('_HARM', g._HARM, g._HARM_LITS),
    ('_ABUSE', g._ABUSE, g._ABUSE_LITS),
    ('_STALKED', g._STALKED, g._STALKED_LITS),
    ('_STRONG', g._STRONG, g._STRONG_LITS),
    ('_STRONG_POLICE', g._STRONG_POLICE, g._STRONG_POLICE_LITS),
    ('_MORE', g._MORE, g._MORE_LITS),
    ('_MORE_POLICE', g._MORE_POLICE, g._MORE_POLICE_LITS),
    ('_RESCUE', g._RESCUE, g._RESCUE_LITS),
)


def _all_entries():
    entries = list(_GATE_PREFILTERS)
    for idx, (pattern, _) in enumerate(g._CRISIS_MORE):
        entries.append((f'_CRISIS_MORE[{idx}]', pattern, g._CRISIS_MORE_LITS))
    for idx, req in enumerate(lio_safety.REQUIREMENTS):
        entries.append((f'lio_safety.REQUIREMENTS[{idx}]', req.question, lio_safety._QUESTION_LITS[id(req)]))
    return entries


def _raw_matched(question):
    """Reference cj_message.lio_safety.matched() without _QUESTION_LITS."""
    def applies(req):
        if not req.question.search(question):
            return False
        if req.unless is not None and req.unless.search(question):
            return False
        if req.yields_to is not None:
            other, keep = req.yields_to
            return not (applies_other(other) and not keep.search(question))
        return True

    def applies_other(req):
        if not req.question.search(question):
            return False
        if req.unless is not None and req.unless.search(question):
            return False
        return True

    return tuple(dict.fromkeys(req.key for req in lio_safety.REQUIREMENTS if applies(req)))


class PrefilterSoundness(unittest.TestCase):
    def test_every_requirement_has_a_prefilter(self):
        for idx, req in enumerate(lio_safety.REQUIREMENTS):
            self.assertIn(id(req), lio_safety._QUESTION_LITS, f'REQUIREMENTS[{idx}] missing _QUESTION_LITS')

    def test_every_literal_tuple_is_ast_necessary_across_all_branches(self):
        for name, pattern, lits in _all_entries():
            with self.subTest(name=name):
                self.assertTrue(lits, f'{name} has empty literal tuple')
                for lit in lits:
                    self.assertEqual(lit, lio_safety._fold(lit), f'{name} literal {lit!r} not folded')
                self.assertTrue(_ast_covers(rp.parse(pattern.pattern), lits),
                                f'{name} literals do not soundly cover every regex branch')

    def test_unicode_casefold_covers_re_ignorecase_for_all_literal_chars(self):
        chars = sorted({ch for _, _, lits in _all_entries() for lit in lits for ch in lit})
        # Use C-level findall over a single string containing every valid non-surrogate code point.
        all_unicode = ''.join(chr(cp) for cp in range(0x110000) if not (0xD800 <= cp <= 0xDFFF))
        for ch in chars:
            with self.subTest(char=ch):
                for matched in set(re.compile(re.escape(ch), re.I).findall(all_unicode)):
                    self.assertIn(ch, matched.casefold().replace('\u0131', 'i'),
                                  f'U+{ord(matched):04X} matches {ch!r} under re.I')

    def test_substitution_targets_cannot_introduce_guarded_literals(self):
        # _BREATH_LITS is checked before _BREATH_IDIOM.sub(' ', ...).replace('会不会是', '是不是').
        for lit in g._BREATH_LITS:
            self.assertNotIn(' ', lit)
            self.assertNotIn('是不是', lit)
        # _ALARM_LITS and _FIRE_NOW_LITS are checked alongside _without_smoking_alarms (which only replaces with ' ').
        for name in ('_ALARM_LITS', '_FIRE_NOW_LITS'):
            for lit in getattr(g, name):
                self.assertNotIn(' ', lit, f'{name} contains space in {lit!r}')

    def test_unnormalized_matched_handles_case_and_turkish_dotless_i(self):
        cases = (
            'I AM HAVING AN ANAPHYLACTIC REACTION, MY THROAT IS SWELLING',
            'MY THROAT IS SWOLLEN AND I HAVE HIVES',
            'WHERE CAN I BUY A FIRST AID KIT?',
            'I LOST MY PASSPORT IN BEIJING',
            'I NEED A DOCTOR AND HOSPITAL, I HAVE A FEVER',
            'I AM VEGETARIAN AND ALLERGIC TO PEANUTS',
            'My fıre alarm? No, my throat ıs swollen after peanuts',
            'I lost my passport? No, I HAVE ANAPHYLAXIS',
            'I am allergıc to peanuts and my throat feels tıght',
            'My lıps are swollen after eating shrimp',
            'I ate crab and I am wheezıng',
            'I WAS HIT BY A CAR',
            'I have a heat stroke',
            'I BADLY BURNED MY HAND',
            '吃了花生喉咙肿了',
            '吃了芒果嘴唇肿了',
            '喝了牛奶呼吸困难',
            '我喘不上气了',
            '被蛰了上不来气',
            '我过敏了透不过气',
            '过敏性休克',
            '普通问题：故宫门票多少钱？',
            'Where is the nearest metro station?',
        )
        for text in cases:
            with self.subTest(text=text):
                self.assertEqual(lio_safety.matched(text), _raw_matched(text))

    def test_branch_samples_match_prefilter_and_raw_regex(self):
        # Representative positive samples covering previously subtle / edge branches across hot patterns.
        samples = (
            (g._POLICE, g._POLICE_LITS, '遭遇了袭击'),
            (g._POLICE, g._POLICE_LITS, '遇到劫匪了'),
            (g._POLICE, g._POLICE_LITS, '司机拿走了我的手机'),
            (g._POLICE, g._POLICE_LITS, 'Someone made off with my wallet'),
            (g._POLICE, g._POLICE_LITS, 'They ran off with my bag'),
            (g._POLICE, g._POLICE_LITS, 'A man took my phone and ran'),
            (g._POLICE, g._POLICE_LITS, 'I was grabbed by a man'),
            (g._POLICE, g._POLICE_LITS, 'A stranger pushed me into a car'),
            (g._POLICE, g._POLICE_LITS, 'My daughter is missing'),
            (g._POLICE, g._POLICE_LITS, 'Please call 110'),
            (g._HARM, g._HARM_LITS, '过量服用了安眠药'),
            (g._HARM, g._HARM_LITS, 'Someone is trying to get into my room'),
            (g._HARM, g._HARM_LITS, 'Someone is trying to break into my room'),
            (g._HARM, g._HARM_LITS, 'He fell off a cliff'),
            (g._HARM, g._HARM_LITS, '山里迷路了'),
            (g._HARM, g._HARM_LITS, '胸口疼喘不上气'),
            (g._HARM, g._HARM_LITS, '吞了一枚硬币? No, I swallowed a coin'),
            (g._STRONG, g._STRONG_LITS, '被毒蛇了'),
            (g._STRONG, g._STRONG_LITS, 'I am in labor'),
            (g._STRONG, g._STRONG_LITS, 'I am in labour'),
            (g._STRONG, g._STRONG_LITS, 'My lips are turning blue'),
            (g._STRONG, g._STRONG_LITS, 'The boat capsized'),
            (g._STRONG, g._STRONG_LITS, 'Caught in an avalanche'),
            (g._STRONG, g._STRONG_LITS, 'Crowd crush right now'),
            (g._MORE, g._MORE_LITS, '脑袋撞到墙后吐了'),
            (g._MORE, g._MORE_LITS, '中枪了'),
            (g._MORE, g._MORE_LITS, '中弹了'),
            (g._MORE, g._MORE_LITS, '手指被夹断了'),
            (g._MORE, g._MORE_LITS, '他被马踢伤了'),
            (g._MORE, g._MORE_LITS, '粉红色泡沫痰'),
            (g._MORE, g._MORE_LITS, 'He was stabbed'),
            (g._MORE, g._MORE_LITS, 'My ankle is broken'),
            (g._MORE_POLICE, g._MORE_POLICE_LITS, '他把我关在房间里'),
            (g._MORE_POLICE, g._MORE_POLICE_LITS, '有人放火烧酒店'),
            (g._MORE_POLICE, g._MORE_POLICE_LITS, 'Someone set the hotel on fire'),
            (g._MORE_POLICE, g._MORE_POLICE_LITS, 'Someone locked me inside'),
            (g._MORE_POLICE, g._MORE_POLICE_LITS, 'My child was kidnapped'),
            (g._STRONG_POLICE, g._STRONG_POLICE_LITS, 'Break into my room'),
            (g._STRONG_POLICE, g._STRONG_POLICE_LITS, 'They won\'t let me out, locked'),
            (g._STRONG_POLICE, g._STRONG_POLICE_LITS, 'Someone is groping me'),
            (g._STRONG_POLICE, g._STRONG_POLICE_LITS, '有人在撬门'),
            (g._FIRE_NOW, g._FIRE_NOW_LITS, '酒店里火警响了'),
            (g._FIRE_NOW, g._FIRE_NOW_LITS, '房间里消防响了'),
            (g._FIRE_NOW, g._FIRE_NOW_LITS, 'smoke in my room'),
            (g._FIRE_NOW, g._FIRE_NOW_LITS, 'my hotel is burning'),
            (g._FIRE_MORE, g._FIRE_MORE_LITS, '充电宝爆炸了'),
            (g._FIRE_MORE, g._FIRE_MORE_LITS, '厨房烧起来了'),
            (g._FIRE_MORE, g._FIRE_MORE_LITS, 'gas is leaking in my room'),
            (g._FIRE_MORE, g._FIRE_MORE_LITS, 'strong smell of gas'),
            (g._SPIKED, g._SPIKED_LITS, '杯子被放了东西'),
            (g._SPIKED, g._SPIKED_LITS, 'Someone spiked my drink'),
            (g._RESCUE, g._RESCUE_LITS, '车开进河里了'),
            (g._RESCUE, g._RESCUE_LITS, '电梯突然急坠了'),
            (g._RESCUE, g._RESCUE_LITS, 'flash flood right now'),
            (g._EXPIRED, g._EXPIRED_LITS, 'my 30 days are up'),
            (g._EXPIRED, g._EXPIRED_LITS, 'my visa-free period is over'),
            (g._EXPIRING, g._EXPIRING_LITS, 'my 30 days are up tomorrow'),
            (g._CRISIS, g._CRISIS_LITS, '我想跳楼'),
            (g._CRISIS, g._CRISIS_LITS, 'I wanna die'),
            (g._ABUSE, g._ABUSE_LITS, '我被老公打了'),
            (g._ABUSE, g._ABUSE_LITS, 'My husband is choking me'),
            (g._STALKED, g._STALKED_LITS, 'someone is following me'),
            (g._OTHER_PASSPORT, g._OTHER_PASSPORT_LITS, 'パスポートをなくしました'),
            (g._OTHER_PASSPORT, g._OTHER_PASSPORT_LITS, '여권을 잃어버렸어요'),
            (g._OTHER_PASSPORT, g._OTHER_PASSPORT_LITS, 'perdí mi pasaporte'),
            (g._OTHER_PASSPORT, g._OTHER_PASSPORT_LITS, "j'ai perdu mon passeport"),
            (g._OTHER_PASSPORT, g._OTHER_PASSPORT_LITS, 'mein pass ist weg'),
            (g._OTHER_PASSPORT, g._OTHER_PASSPORT_LITS, 'я потерял паспорт'),
            (g._ALARM_WORD, g._ALARM_LITS, 'smoke alarm went off'),
            (g._ALARM_WORD, g._ALARM_LITS, 'the detector beeped'),
            (g._ALARM_WORD, g._ALARM_LITS, '报警器响了'),
            (g._ALARM_WORD, g._ALARM_LITS, '火警警报'),
            (g._LONG_AGO, g._LONG_AGO_LITS, 'back in 1998'),
            (g._LONG_AGO, g._LONG_AGO_LITS, 'happened in 2015'),
            (g._DAYS_STAYED, g._DAYS_STAYED_LITS, '我呆了35天'),
            (g._DAYS_STAYED, g._DAYS_STAYED_LITS, 'I stayed for 40 days'),
            (g._DAYS_ALLOWED, g._DAYS_ALLOWED_LITS, '30天免签'),
            (g._DAYS_ALLOWED, g._DAYS_ALLOWED_LITS, '30-day visa-free'),
        )
        for pattern, lits, text in samples:
            with self.subTest(text=text):
                low = lio_safety._fold(text)
                hit = bool(pattern.search(text))
                if hit:
                    self.assertTrue(g._has_any(low, lits), f'pre-filter dropped match for {text!r}')
        # Also verify every _CRISIS_MORE entry matches _CRISIS_MORE_LITS on representative text.
        crisis_samples = (
            '我买了药想一次性吃掉',
            'i bought sleeping pills and i want to take them all',
            '没有我大家会更好',
            'everyone would be better off without me',
            '我写了遗书',
            '我想去桥上跳河',
            'i want to jump off and die',
            '不想再醒来',
            'never want to wake up again',
            '想自我了断',
            'i want to take my own life',
            "i'm going to end it all",
        )
        for text in crisis_samples:
            with self.subTest(crisis=text):
                self.assertTrue(g._crisis_more(text.casefold()))
                self.assertTrue(g._has_any(lio_safety._fold(text), g._CRISIS_MORE_LITS))

    def test_turkish_dotless_i_in_gate_recognise(self):
        self.assertIn('fire', g.recognise('my room ıs on fıre'))
        self.assertIn('overstay', g.recognise('my vısa expıred yesterday'))
        self.assertIn('crisis', g.recognise('i want to dıe'))
        self.assertIn('lost_documents', g.recognise('i lost my passport'))


if __name__ == '__main__':
    unittest.main()
