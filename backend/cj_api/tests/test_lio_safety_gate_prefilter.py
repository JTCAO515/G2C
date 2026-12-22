"""Soundness and equivalence checks for safety pre-filter literal sets."""
import re
import re._parser as rp
import unittest

from cj_api import lio_safety_gate as g
from cj_message import lio_safety

_SENTINEL_EMPTY = ()


def _has_inline_flags(items):
    """Return True if any SUBPATTERN node in the parsed AST sets or clears flags."""
    for op, av in items:
        if op is rp.SUBPATTERN:
            _, add_flags, del_flags, sub = av
            if add_flags or del_flags or _has_inline_flags(sub):
                return True
        elif op is rp.BRANCH:
            if any(_has_inline_flags(branch) for branch in av[1]):
                return True
        elif op in (rp.MAX_REPEAT, rp.MIN_REPEAT, rp.POSSESSIVE_REPEAT):
            if _has_inline_flags(av[2]):
                return True
        elif op in (rp.ASSERT, rp.ASSERT_NOT):
            if _has_inline_flags(av[1]):
                return True
    return False


def _ast_covers(items, lit_set):
    """Sound over-approximation check: returns True only if every match of `items`
    MUST contain at least one literal from `lit_set` on text folded by lio_safety._fold().
    """
    max_len = max((len(lit) for lit in lit_set), default=0)

    def has_lit(text):
        return any(lit in text for lit in lit_set)

    def step(op, av, tails):
        if op is rp.LITERAL:
            ch = lio_safety._fold(chr(av))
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
                    ch = lio_safety._fold(chr(iav))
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
        entries = _all_entries()
        self.assertEqual(len(entries), 64)
        for name, pattern, lits in entries:
            with self.subTest(name=name):
                self.assertEqual(pattern.flags, re.I | re.UNICODE, f'{name} unexpected flags {pattern.flags!r}')
                parsed = rp.parse(pattern.pattern)
                self.assertFalse(_has_inline_flags(parsed), f'{name} contains inline flags')
                self.assertTrue(lits, f'{name} has empty literal tuple')
                for lit in lits:
                    self.assertEqual(lit, lio_safety._fold(lit), f'{name} literal {lit!r} not folded')
                self.assertTrue(_ast_covers(parsed, lits),
                                f'{name} literals do not soundly cover every regex branch')

    def test_unicode_casefold_covers_re_ignorecase_for_all_literal_chars(self):
        chars = sorted({ch for _, _, lits in _all_entries() for lit in lits for ch in lit})
        # Use C-level findall over a single string containing every valid non-surrogate code point.
        all_unicode = ''.join(chr(cp) for cp in range(0x110000) if not (0xD800 <= cp <= 0xDFFF))
        for ch in chars:
            with self.subTest(char=ch):
                for matched in set(re.compile(re.escape(ch), re.I).findall(all_unicode)):
                    self.assertEqual(ch, lio_safety._fold(matched),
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
        # _STRONG_LITS, _STRONG_POLICE_LITS, _MORE_LITS and _MORE_POLICE_LITS are checked on `low`
        # before _THING_FELL.sub(' ', ...), _SHOOTING.sub(' ', ...) and _THING_GONE.sub(' ', ...).
        # Space-containing literals are single-space ASCII word phrases (e.g. 'passed out', 'on fire'):
        # after _MIXED inserts spaces at Latin/CJK boundaries, replacing a CJK match yields >= 3 spaces,
        # and the ASCII patterns (_SHOOTING, English _THING_FELL) are \b-bounded so replacing them with ' '
        # cannot join two letters across a single space.
        for name in ('_STRONG_LITS', '_STRONG_POLICE_LITS', '_MORE_LITS', '_MORE_POLICE_LITS'):
            for lit in getattr(g, name):
                if ' ' in lit:
                    self.assertRegex(lit, r'^[a-z]+(?: [a-z]+)+$',
                                     f'{name} space-containing literal {lit!r} must be single-space ASCII words')
        # Verify every top-level branch of _SHOOTING, _THING_FELL and _THING_GONE is either \b-bounded
        # or starts and ends strictly with CJK characters separated from [a-z] by _MIXED.
        def _is_cjk(cp):
            return 0x3040 <= cp <= 0x30FF or 0x3400 <= cp <= 0x9FFF or 0xAC00 <= cp <= 0xD7AF

        def _node_all_cjk(node):
            op, av = node
            if op is rp.LITERAL:
                return _is_cjk(av)
            if op is rp.IN and av and av[0][0] is not rp.NEGATE:
                return all(iop is rp.LITERAL and _is_cjk(iav) for iop, iav in av)
            if op is rp.SUBPATTERN:
                return bool(av[3]) and all(_node_all_cjk(child) for child in av[3])
            if op is rp.BRANCH:
                return all(bool(b) and all(_node_all_cjk(child) for child in b) for b in av[1])
            return False

        def _cjk_end(seq):
            idx = len(seq) - 1
            while idx >= 0:
                op, av = seq[idx]
                if op in (rp.MAX_REPEAT, rp.MIN_REPEAT, rp.POSSESSIVE_REPEAT) and av[0] == 0:
                    if not (av[2] and all(_node_all_cjk(child) for child in av[2])):
                        return False
                    idx -= 1
                    continue
                return _node_all_cjk((op, av))
            return False

        def _cjk_start(seq):
            for op, av in seq:
                if op is rp.SUBPATTERN and av[3]:
                    if not _cjk_start(av[3]):
                        return False
                    return True
                return _node_all_cjk((op, av))
            return False

        def _top_branches(pattern):
            parsed = list(rp.parse(pattern.pattern))
            if len(parsed) == 1 and parsed[0][0] is rp.BRANCH:
                return [list(b) for b in parsed[0][1][1]]
            return [parsed]

        for name, sub_pat in (('_SHOOTING', g._SHOOTING), ('_THING_FELL', g._THING_FELL), ('_THING_GONE', g._THING_GONE)):
            for branch in _top_branches(sub_pat):
                word_bounded = (branch[0] == (rp.AT, rp.AT_BOUNDARY) and branch[-1] == (rp.AT, rp.AT_BOUNDARY))
                cjk_bounded = _cjk_start(branch) and _cjk_end(branch)
                self.assertTrue(word_bounded or cjk_bounded, f'{name} branch lacks safe boundary: {branch!r}')

        for name, sub_pat, lits in (
            ('_THING_FELL', g._THING_FELL, g._STRONG_LITS),
            ('_SHOOTING', g._SHOOTING, g._STRONG_POLICE_LITS),
            ('_THING_GONE', g._THING_GONE, g._MORE_LITS + g._MORE_POLICE_LITS),
        ):
            checked = 0
            for lit in lits:
                if ' ' not in lit:
                    continue
                left, right = lit.split(' ', 1)
                for sample_match in ('手机掉进了', '手机掉了', 'shooting', 'phone fell into'):
                    if not sub_pat.fullmatch(sample_match):
                        continue
                    for lsep, rsep in (('', ''), (' ', ''), ('', ' '), (' ', ' ')):
                        mixed = g._MIXED.sub(' ', left + lsep + sample_match + rsep + right)
                        replaced = sub_pat.sub(' ', mixed)
                        if replaced == mixed:
                            continue
                        checked += 1
                        self.assertNotIn(lit, lio_safety._fold(replaced),
                                         f'{name} bridged {lit!r} via {sample_match!r} ({lsep!r},{rsep!r})')
            self.assertGreater(checked, 0, f'{name} exercised no actual substitution')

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

    def test_turkish_dotted_and_dotless_i_regression(self):
        # P1-1 regression: U+0130 ('İ') expands to 'i\u0307' under str.casefold(), which previously
        # caused lio_safety.matched() / supplement() to drop matches on unnormalized input.
        safety_cases = (
            ('HİT BY A CAR', ('emergency',)),
            ('CAR ACCİDENT', ('emergency',)),
            ('HİT BY A BİKE', ('emergency',)),
            ('FİRST AİD', ('emergency',)),
            ('CHEST PAİN', ('emergency',)),
            ('NOT BREATHİNG', ('emergency',)),
            ('BLEEDİNG A LOT', ('emergency',)),
            ('POİSONİNG', ('emergency',)),
            ('UNRESPONSİVE', ('emergency',)),
            ('FAİNTED', ('emergency',)),
            ('SEİZURE', ('emergency',)),
            ('CHOKİNG', ('emergency',)),
            ('HOSPİTAL', ('medical',)),
            ('CLİNİC', ('medical',)),
            ('I AM SİCK', ('medical',)),
            ('I AM İLL', ('medical',)),
            ('VOMİTİNG', ('medical',)),
            ('DİARRHEA', ('medical',)),
            ('İNJURED', ('medical',)),
            ('I AM VEGETARİAN', ('dietary',)),
        )
        for text, expected in safety_cases:
            with self.subTest(safety=text):
                self.assertEqual(lio_safety.matched(text), expected)
                self.assertEqual(lio_safety.matched(text), _raw_matched(text))
                self.assertTrue(lio_safety.supplement(text, 'ok', 'en'))
                self.assertTrue(lio_safety.supplement(text, '好的', 'zh'))

        # Gate recognise() normalises via str.casefold() first (same as baseline).
        self.assertIn('fire', g.recognise('my room ıs on fıre'))
        self.assertIn('overstay', g.recognise('my vısa expıred yesterday'))
        self.assertIn('crisis', g.recognise('i want to dıe'))
        self.assertIn('lost_documents', g.recognise('i lost my passport'))
        self.assertEqual(g.recognise('HİT BY A CAR'), ())
        self.assertEqual(g.recognise('MY ROOM İS ON FİRE'), ())

        # Direct helper calls with low=None retain casefold() + U+0130/U+0131 consistency.
        self.assertEqual(g._acute('HELP'), (True, False, False))
        self.assertEqual(g._acute('MY ROOM İS ON FİRE'), (False, False, True))
        self.assertEqual(g._acute('我好害怕 MY ROOM İS ON FİRE'), (False, False, True))
        self.assertTrue(g._fire_more('MY KITCHEN IS ON FIRE'))
        self.assertTrue(g._fire_more('MY KİTCHEN İS ON FİRE'))
        self.assertTrue(g._crisis_more('I bought sleeping PILLS and I want to take them all'))
        self.assertEqual(g._without_smoking_alarms('I smoked and the ALARM went off'), ' ')


if __name__ == '__main__':
    unittest.main()
