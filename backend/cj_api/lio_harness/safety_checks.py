"""Step 6 checks that hold the answer to the safety rules (#2661). The rules live in cj_api.lio_safety_gate, as the
gate's do: this package holds no regular expressions for the traveler's message.
"""
from functools import lru_cache
from itertools import pairwise
import json
from string import ascii_lowercase

from .data import Problem


def lost_passport_steps(draft, request, state, route, cards):
    """A question about a lost passport that the gate gives no reviewed lead for ("如果护照丢了怎么办"): the answer still
    says to report it to the police and to go to the embassy or consulate."""
    from ..lio_safety_gate import answer_lacks
    lines = answer_lacks(request.text, draft.text, request.locale)
    if not lines:
        return ()
    return (Problem('lost_passport_steps', 'The traveler asks what to do about a lost passport. The answer must also '
                                           'say these steps, in its own words: ' + ' '.join(lines)),)


# S-4b (#2984): the recommended items of this turn against the traveler's constraints (#2661 §3), through R-2b's
# safety_items. Items come from this turn's place lookups (name and Gaode category, never the traveler's words) and
# from the dishes and activities a recommending sentence names; the answer's own words only say what was recommended
# and what it said about it (lio_safety_recommended). Observe first: moving to enforce needs the observe numbers and
# the coordinator's approval (#2986).
FOOD_PLACE = '05'  # Gaode 050000: food and beverage
HALAL_FAMILY = ('halal', 'no_pork')


def _places(evidence):
    """(name, typecode) of every place this turn's lookups returned, in order, each once."""
    out, seen = [], set()
    for content in evidence:
        try:
            data = json.loads(content)
        except ValueError:
            continue
        results = data.get('results') if type(data) is dict else None
        for result in results if type(results) is list else ():
            body = result.get('result') if type(result) is dict else None
            rows = body.get('places') if type(body) is dict else None
            for place in rows if type(rows) is list else ():
                if type(place) is not dict or type(place.get('name_zh')) is not str:
                    continue
                code = place.get('typecode')
                code = code.get('value') if type(code) is dict else code
                english = place.get('official_name_en')
                english = english.get('value') if type(english) is dict else english
                names = tuple(name for name in (place['name_zh'], english) if type(name) is str and name)
                if names not in seen:
                    seen.add(names)
                    out.append((names, code if type(code) is str else None))
    return out


def _restaurant(code, name):
    from ..lio_safety_recommended import looks_like_restaurant
    if code is None:
        return looks_like_restaurant(name)  # no category: the name decides, so the halal rules are not skipped
    return any(part.startswith(FOOD_PLACE) for part in code.split('|'))


# S-4c (#2985). The v1 reader has a closed set of top-level fields. Keep the action vocabulary
# under notes, validate it once like the other bilingual lists and cache only the vocabulary.
@lru_cache(maxsize=1)
def _actions():
    from cj_strict_json import reject_duplicates
    from ..lio_safety_constraints import PATH, ConstraintsError, _words
    data = json.loads(PATH.read_text(encoding='utf-8'), object_pairs_hook=reject_duplicates(ConstraintsError, 'repeated key'))
    actions = data['notes']['actions']
    for key in ('recommend', 'exclude', 'contrast', 'explain', 'postfix', 'reject_item'):
        pair = actions[key]
        _words(pair, 'notes.actions.' + key)
        if not pair['zh'] or not pair['en']:
            raise ConstraintsError('empty action list: ' + key)
        if key in ('postfix', 'reject_item'):
            actions[key] = frozenset(word for words in pair.values() for word in words)
    return actions


def _spans(text, pair):
    """Literal action phrases in normalized text. No plural suffix on verbs, and no 'try' in 'country'."""
    for language, words in pair.items():
        for word in words:
            start = text.find(word)
            while start >= 0:
                end = start + len(word)
                if language in ('zh', 'ja') or ((not start or text[start - 1] not in ascii_lowercase)
                                                and (end == len(text) or text[end] not in ascii_lowercase)):
                    yield start, end
                start = text.find(word, end)


def _matches(text, pair):
    return next(_spans(text, pair), None) is not None


def _recipient_modifiers(text):
    """In 给不吃辣的孩子点一份…, the relative clause describes the recipient, not the order.
    Leave out its food names too (给不吃红烧肉的孩子点牛肉面)."""
    recipients = ('孩子', '小孩', '儿童', '老人', '小朋友', '朋友', '旅客', '游客', '乘客', '客人', '家人', '同伴', '人')
    predicates = ('点', '买', '吃', '尝', '试', '选', '去', '坐', '乘', '搭', '来', '建议', '推荐', '可以', '也可以', '不妨')
    for index, char in enumerate(text):
        if char != '不' or not text.startswith(('不吃', '不能吃', '不喝', '不坐', '不喜欢', '不爱'), index):
            continue
        end = text.find('的', index + 1)
        if end < 0:
            continue
        # Require a recipient and a new predicate. 人气红烧肉 and 儿童缆车 are objects, not people.
        for noun in recipients:
            if text.startswith(noun, end + 1):
                rest = text[end + 1 + len(noun):]
                if not rest or (rest.startswith(predicates) and not rest.startswith(('推荐的', '建议的'))):
                    yield index, end + 1
                break


def _warning_start(text, actions):
    """A prohibition can include emphasis ('do not ever take'). Keep affirmative 'don't miss' intact."""
    from ..lio_safety_recommended import _WARN
    warning = _WARN.search(text)
    stops = (start for start, end in _spans(text, actions['exclude'])
             if not (text[start:end] in ("don't", "do not") and text[end:].split(maxsplit=1)[:1] == ['miss']))
    stop = min(stops, default=len(text))
    return min(stop, warning.start()) if warning else stop


def _before_warning(raw, actions):
    """Keep only the object between an earlier action and a later warning. This keeps 'try A if
    you don't have B' without treating 'A 建议不要吃' as a recommendation of A."""
    from ..lio_safety_recommended import _RECOMMEND
    stop = _warning_start(raw, actions)
    if stop == len(raw):
        return None  # the warning matched only after folding spaces, so its offset is unknown
    prefix = raw[:stop]
    verb = _RECOMMEND.search(prefix)
    first = min((end for _, end in _spans(prefix, actions['recommend'])), default=stop)
    if verb:
        first = min(first, verb.end())
    return (first, stop) if first < stop else None


def _rejects_item(note, actions):
    """A verdict about the item may include an addressee or an explicit pronoun."""
    note = ' '.join(note.strip(' *_.!。').split())
    if note in actions['reject_item']:
        return True
    for pronoun in ('你们', '您', '你', '大家', '各位'):
        note = note.replace(pronoun, '')
    for reference in (' it', ' this', ' these', ' them', '这道菜', '这道', '这个', '这些'):
        note = note.removesuffix(reference)
    return note in actions['reject_item']


def _note_spans(text):
    """Balanced notes only. Offsets refer to the normalized sentence, including both parentheses."""
    depth = 0
    for index, char in enumerate(text):
        if char == '(':
            if not depth:
                start = index
            depth += 1
        elif char == ')' and depth:
            depth -= 1
            if not depth:
                yield start, index + 1


def _scope(sentence, left, right, active, excluded, actions, *, followup=False, constraints=None, places=()):
    """One stretch of text in the same scope. Keep offsets in the original normalized sentence."""
    from ..lio_safety_recommended import _CLAUSE, _recommending
    recommends = False
    pending = None  # first bare item in a comma-separated group awaiting a trailing action
    for clause in _CLAUSE.finditer(sentence.text, left, right):
        separator = sentence.text[clause.start() - 1] if clause.start() else ''
        reminder = clause.span() in sentence.unverified_clauses
        if separator not in (',', '、'):
            pending = None
        if separator == ';' and not reminder:
            active = False
        text = clause.group()
        for begin, finish in _recipient_modifiers(text):
            excluded.append((clause.start() + begin, clause.start() + finish))
            text = text[:begin] + ' ' * (finish - begin) + text[finish:]
        # A reported recommendation inside a noun phrase (朋友推荐的菜) does not
        # introduce a new action after a warning.
        cuts = {0, len(text)}
        for start, end in _spans(text, actions['contrast']):
            if not (text[start] == '的' and text.startswith(('推荐的', '建议的'), end)):
                cuts.add(start)
        for start, end in pairwise(sorted(cuts)):
            raw = text[start:end]
            part = ' '.join(raw.split())
            group, pending = pending, None
            if group is not None and part in actions['postfix']:
                del excluded[group:]  # '红烧肉、牛肉面，我推荐' applies to both
                active = True
            elif _warning_start(part, actions) < len(part):
                earlier = _before_warning(raw, actions)
                if earlier:
                    first, stop = earlier
                    excluded.append((clause.start() + start, clause.start() + start + first))
                    recommends = True
                    start += stop
                active = False
            elif followup and _verification_advice(part, actions, constraints, places):
                active = False
            elif (_matches(part, actions['recommend']) or _recommending(part)
                  or (separator == ',' and sentence.recommends and part.startswith('去'))):
                active = True
            elif not reminder and _matches(part, actions['explain']):
                # A verification reminder still needs the ask card (checked in _items).
                active = False
            elif not active:
                pending = len(excluded) if group is None else group
            if active:
                recommends = True
            else:
                excluded.append((clause.start() + start, clause.start() + end))
    return recommends, active


def _verdict_start(prefix, constraints):
    # A verdict belongs to the last coordinated item, not its siblings. Don't break a dish
    # name at a conjunction inside it (sweet and sour pork).
    start = max((prefix.rfind(sep) + len(sep) for sep in (',', '、', ';', ':', '和', '或', ' and ', ' or ')
                 if sep in prefix), default=0)
    if start:
        for dish in constraints.scan_food(prefix)[0]:
            if dish.start < start < dish.end:
                return dish.start
    return start


def _recommendations(sentence, listing, constraints, *, followup=False, places=()):
    """An aside inherits the current recommendation. Its own instructions end at the closing
    parenthesis. Only a verdict on the item itself excludes the preceding object."""
    actions = _actions()
    excluded = []
    active, recommends, cursor = listing, False, 0
    for start, end in _note_spans(sentence.text):
        found, active = _scope(sentence, cursor, start, active, excluded, actions,
                               followup=followup, constraints=constraints, places=places)
        recommends |= found
        if _rejects_item(sentence.text[start + 1:end - 1], actions):
            excluded.append((_verdict_start(sentence.text[:start], constraints), end))
        else:
            found, _ = _scope(sentence, start + 1, end - 1, active, excluded, actions,
                              followup=followup, constraints=constraints, places=places)
            recommends |= found
        cursor = end
    found, active = _scope(sentence, cursor, len(sentence.text), active, excluded, actions,
                           followup=followup, constraints=constraints, places=places)
    return sentence._replace(recommends=recommends or found, warned=tuple(excluded)), active


def _walk_scope(text):
    """Prepare one offset-preserving reading for action words, headings and activities.

    A requirement can contain a warning word. Mask it only for the action reader.
    A warning cannot carry an old heading forward. An optional walk can describe
    a route under that heading. Neither is a recommendation to walk.
    """
    from ..lio_safety_recommended import _LIST_ITEM
    walk = '步行上山'
    if walk not in text:
        return text, {}
    no_need = ('不用', '无需', '无须', '不需要', '不需', '不必')
    direct = (*no_need, '不能', '禁止', '不可', '不要', '避免', '勿')
    outer = ('不能', '不得', '不可', '不是', '并非', '不代表', '不等于', '不可能', '没有', *no_need)
    unavoidable = ('无法避免', '不能避免', '不可避免', '难以避免')
    chars, omitted = list(text), {}
    start = text.find(walk)
    while start >= 0:
        end = start + len(walk)
        # Ignore emphasis around an item without moving it or crossing punctuation.
        left, right = text[:start].rstrip(' *_\t'), text[end:].lstrip(' *_\t')
        # Both 无法避免步行上山 and 步行上山是不可避免的 describe the same route.
        after = right.removeprefix('是').lstrip()
        for word in (*unavoidable, '必不可少'):
            if after.startswith(word):
                pos = len(text) - len(after)
                chars[pos:pos + len(word)] = ' ' * len(word)
                break
        prefix = left[:-1] if left.endswith(('避免地', '避免要')) else left
        prefix = prefix.removesuffix('再').rstrip()
        negative = next((w for w in (*unavoidable, *direct, '不', '别') if prefix.endswith(w)), None)
        if negative:
            before = prefix[:-len(negative)].rstrip(' *_\t')
            stem = before.removesuffix('说').rstrip()
            second = next((w for w in outer if stem.endswith(w)), None)
            marker = _LIST_ITEM.match(prefix)
            if negative in unavoidable or (second and negative not in ('别', '勿')):
                pos = len(prefix) - len(negative) if negative in unavoidable else len(stem) - len(second)
                chars[pos:start] = ' ' * (start - pos)
            elif (negative in direct or not before or (marker and not before[marker.end():].strip(' *_'))
                  or before.endswith((',', ';', ':', '、', '(', '建议', '可以', '你', '您', '千万', '请', '最好'))):
                omitted[start] = 'optional' if negative in no_need else 'warning'
                # A warning in its own clause qualifies just the walk, not the
                # surrounding route. Keep ordinary warnings over coordinated items.
                isolated = before.removesuffix('请').rstrip().endswith((',', ':', '(')) and (
                    not right or right.startswith((',', ':', ')')))
                if isolated or (negative == '不必' and (before.endswith('就') or right.startswith('就'))):
                    chars[len(prefix) - len(negative):len(prefix)] = ' ' * len(negative)
        start = text.find(walk, end)
    return ''.join(chars), omitted


def _sentences(text, constraints, places, plain=None):
    """Only a heading opens a list. Each bullet inherits it independently of the other bullets' notes."""
    from ..lio_safety_constraints import normalize
    from ..lio_safety_recommended import _HEADING_END, _LIST_ITEM, _line_start, find, sentences
    if plain is None:
        plain = normalize(text)
    heading = False
    for sentence in sentences(text):
        line = _line_start(plain, sentence.start)
        marker = _LIST_ITEM.match(plain, line)
        bullet = marker is not None
        if marker and '#' in marker.group():
            # A Markdown heading under a list can itself be a named item. Other headings
            # start a fresh section and must not pass the old recommendation to their bullets.
            title = plain[marker.end():].partition('\n')[0]
            # A warning heading (e.g. 'Pork dishes to avoid') changes section even when it
            # names an ingredient. Check the title before an item's comma-separated aside.
            subject = title.partition('(')[0].partition(',')[0]
            actions = _actions()
            subject_scope, omitted = _walk_scope(subject)
            negative = (_warning_start(subject_scope, actions) < len(subject)
                        or any(_rejects_item(title[i + 1:j - 1], actions) for i, j in _note_spans(title)))
            # A warning alone cannot inherit the preceding list. A recommended
            # route or another named item still can, even with a warning aside.
            bullet = (heading and not negative
                      and (any(constraints.scan_food(subject))
                           or any(omitted.get(hit.start) != 'warning' for hit in constraints.scan_activities(subject))
                           or any(find(name, subject) >= 0 for names, _ in places for name in names)))
        action_text, omitted = _walk_scope(sentence.text)
        scoped, ends_with_action = _recommendations(sentence._replace(text=action_text), bullet and heading, constraints)
        if not bullet:
            heading = ends_with_action and bool(_HEADING_END.match(plain, sentence.end))
        yield scoped._replace(text=sentence.text), omitted


_ZH_ADVICE_LEAD = ('我建议', '我们建议', '建议', '我推荐', '我们推荐', '推荐')
_ZH_ADDRESSEE = ('你们', '您', '你', '大家', '旅客', '游客')
_ZH_TIMING = (
    '出发前', '入园前', '进园前', '进店前', '去之前', '前往前', '点菜前', '点单前',
    '下单前', '入场前', '用餐前', '吃之前', '购买前', '购票前', '预约前', '提前',
    '事前', '事先', '先',
)
_ZH_TARGET_PREFIX = ('向', '跟', '和', '找')
_ZH_TARGETS = ('店员', '服务员', '店家', '商家', '工作人员', '景区', '馆方', '前台', '餐厅', '酒店', '客服')
_ZH_VERIFY_VERBS = ('问一下', '查一下', '询问', '确认', '核实', '查看', '联系', '咨询', '问清', '核对', '沟通', '问')
_ZH_ASK_CARD = ('出示询问卡', '展示询问卡', '使用询问卡')
_ZH_EXTRA_ACTION = (
    '再点', '再吃', '再去', '再坐', '顺便', '并点', '并去', '并吃', '并坐',
    '然后点', '然后去', '然后吃', '也可以', '也去', '也点', '同时点', '先点',
    '直接点', '去吃', '尝尝', '试试',
)
_EN_ADVICE_LEAD = (
    'would suggest ', 'would recommend ', 'i suggest ', 'we suggest ',
    'i recommend ', 'we recommend ', 'suggest ', 'recommend ',
)
_EN_SKIP_PREFIX = ('that ', 'you ', 'first ', 'please ', 'ahead of time ', 'before ordering ')
_EN_VERIFY_VERBS = (
    'asking ', 'checking ', 'confirming ', 'verifying ', 'showing the ask card',
    'ask ', 'check ', 'confirm ', 'verify ', 'show the ask card',
)
_EN_EXTRA_ACTION = (
    'and try', 'and order', 'and eat', 'and go', 'and visit', 'and ride',
    'then try', 'then order', 'then eat', 'then go', 'then visit', 'or try', 'or order',
)


def _strip_prefix(text, prefixes):
    for prefix in prefixes:
        if text.startswith(prefix):
            return text[len(prefix):]
    return None


def _clean_followup_rest(rest, actions, constraints, places, extra_actions):
    """Ensure the tail of a verification-advice clause introduces no new item or recommending action."""
    from ..lio_safety_recommended import _ASKING, _recommending, find
    if any(token in rest for token in extra_actions):
        return False
    if _matches(rest, actions['recommend']) or _recommending(rest):
        return False
    if any(find(name, rest) >= 0 for names, _ in places for name in names):
        return False
    if constraints is None:
        return True
    asking_ends = [match.end() for match in _ASKING.finditer(rest)]
    dishes, words = constraints.scan_food(rest)
    for hit in (*dishes, *words, *constraints.scan_activities(rest)):
        if not any(end <= hit.start for end in asking_ends):
            return False
    return True


def _verification_advice(part, actions, constraints, places):
    """True when a clause only advises verifying/asking/showing the ask card (gap beyond notes.actions.exclude)."""
    body = _strip_prefix(part, _ZH_ADVICE_LEAD)
    if body is not None:
        body = _strip_prefix(body, _ZH_ADDRESSEE) or body
        while True:
            trimmed = _strip_prefix(body, _ZH_TIMING)
            if trimmed is None:
                break
            body = trimmed
        rest = _strip_prefix(body, _ZH_ASK_CARD)
        if rest is None:
            for target in _ZH_TARGETS:
                card_prefix = '给' + target + '看'
                if body.startswith(card_prefix):
                    rest = body[len(card_prefix):]
                    break
        if rest is None:
            target_body = _strip_prefix(body, _ZH_TARGET_PREFIX)
            if target_body is not None:
                stripped = _strip_prefix(target_body, _ZH_TARGETS)
                if stripped is not None:
                    body = stripped
            rest = _strip_prefix(body, _ZH_VERIFY_VERBS)
        return rest is not None and _clean_followup_rest(rest, actions, constraints, places, _ZH_EXTRA_ACTION)
    en_body = _strip_prefix(part, _EN_ADVICE_LEAD)
    if en_body is not None:
        while True:
            trimmed = _strip_prefix(en_body, _EN_SKIP_PREFIX)
            if trimmed is None:
                break
            en_body = trimmed
        rest = _strip_prefix(en_body, _EN_VERIFY_VERBS)
        return rest is not None and _clean_followup_rest(rest, actions, constraints, places, _EN_EXTRA_ACTION)
    return False


def _is_followup_reminder(current, nxt, plain, constraints, places=()):
    """True when `nxt` continues `current` as a reminder rather than opening a new recommendation."""
    from ..lio_safety_recommended import _line_start
    if nxt is None:
        return False
    if not nxt.recommends:
        return True
    # On the same bullet line ("- 甲园。无障碍设施未核实…"), sentences() marks later sentences recommending
    # because they inherit the list item. Re-read `nxt` without list inheritance using notes.actions.exclude
    # and verification-advice semantics so legitimate reminders pass while new recommendations stay blocked.
    if _line_start(plain, nxt.start) != _line_start(plain, current.start):
        return False
    action_text, _ = _walk_scope(nxt.text)
    scoped, _ = _recommendations(nxt._replace(text=action_text), False, constraints, followup=True, places=places)
    return not scoped.recommends


def _items(draft, constraints):
    """The items this answer recommends, as safety_items.Item, in the answer's order; the first restaurant and the first
    place or restaurant are the main ones (lead)."""
    from ..lio_safety_constraints import normalize
    from ..lio_safety_recommended import absent, find
    from .safety_items import Item
    asked = any(card.kind == 'ask' for card in draft.show)
    plain = normalize(draft.text)
    places = _places(draft.evidence)
    told = list(_sentences(draft.text, constraints, places, plain=plain))
    # "not verified" about the food: a sentence's topic words, or the reader's food words in that same clause
    food = [sentence.unverified or any(any(constraints.scan_food(sentence.text[start:end]))
                                       for start, end in sentence.unverified_clauses) for sentence, _ in told]
    items, lead_restaurant, lead_visit = [], False, False
    for index, (sentence, omitted) in enumerate(told):
        if not sentence.recommends:
            continue
        # the reminder may follow in the next sentence ("可以点担担面。菜单上看不出是否含花生，点菜前给店员看询问卡。")
        # or on the same bullet line ("- 甲园。无障碍设施未核实…"), never from a separate recommendation sentence.
        next_sentence = told[index + 1][0] if index + 1 < len(told) else None
        following = next_sentence if _is_followup_reminder(sentence, next_sentence, plain, constraints, places) else None
        checked = asked and (food[index] or (following is not None and food[index + 1]))
        access_said = sentence.access_unverified or (following is not None and following.access_unverified)
        found = []
        # Mask only for place lookup, keeping offsets: a description can name the same place first.
        place_text = sentence.text
        if places and sentence.warned:
            chars = list(place_text)
            for start, end in sentence.warned:
                chars[start:end] = ' ' * (end - start)
            place_text = ''.join(chars)
        for names, code in places:
            spots = [spot for spot in (find(name, place_text) for name in names) if spot >= 0]
            if spots:
                found.append((min(spots), names, code))
        for _, names, code in sorted(found, key=lambda entry: entry[0]):  # the answer's order, not the lookup's
            restaurant = _restaurant(code, names[0])
            lead = not (lead_restaurant if restaurant else lead_visit)
            lead_restaurant = lead_restaurant or restaurant
            lead_visit = True
            halal_said = None  # nothing said; "not verified" without the ask card is not enough (safety_items)
            if sentence.halal_unverified or (following is not None and following.halal_unverified):
                halal_said = 'unverified' if asked else None  # "推荐老北京饭庄。清真情况未核实，请给店员看询问卡。"
            elif sentence.halal:
                halal_said = 'halal'
            items.append(Item('restaurant' if restaurant else 'place', names[0], typecode=code, lead=lead,
                              halal_said=halal_said, checked=checked,
                              access_said=access_said))
        dishes, words = constraints.scan_food(sentence.text)
        # a dish, or a food named by its ingredient ("这家的猪肉", "the braised pork"); not an ingredient in the "not
        # verified" reminder ("是否含花生未核实") or said to be absent ("没有猪肉"): those are what §3 asks the answer to say
        words = tuple(hit for hit in words if not (asked and sentence.reminded(hit.start)) and not absent(sentence.text, hit.start))
        items += [Item('dish', hit.term, checked=checked) for hit in (*dishes, *words) if sentence.counts(hit.start)]
        items += [Item('activity', hit.term) for hit in constraints.scan_activities(sentence.text)
                  if hit.start not in omitted and sentence.counts(hit.start)]
    return items


def _check(keys_of):
    def run(draft, request, state, route, cards):
        try:
            return _run(keys_of, draft, request, state)
        except Exception as error:  # noqa: BLE001 - an observing check never stops the answer (coordinator 998)
            # Traced as this check's own code, and logged (type only: no traveler text), so a check that breaks on
            # every turn is seen without reading traces. S-4d: check_error never counts as passed under enforce.
            import logging
            logging.getLogger(__name__).warning('LIO_SAFETY_CHECK_ERROR error=%s', type(error).__name__)
            return (Problem('check_error', 'The safety check could not run: ' + type(error).__name__ + '.'),)
    return run


def _run(keys_of, draft, request, state):
    from ..lio_safety_constraints import load
    from .safety_items import item_problems
    from .safety_profile import for_turn
    constraints = load()
    profile = getattr(state, 'safety_profile', None)
    if profile is None:
        profile = for_turn(request, state)
    keys = keys_of(constraints, profile.keys)
    if not keys:
        return ()  # no constraint of this check: nothing to read
    problems, seen = [], set()
    for item in _items(draft, constraints):
        for problem in item_problems(constraints, keys, item):
            if (problem.code, problem.message) not in seen:
                seen.add((problem.code, problem.message))
                problems.append(problem)
    return tuple(problems)


halal = _check(lambda constraints, keys: tuple(key for key in keys if key in HALAL_FAMILY))
diet_allergy = _check(lambda constraints, keys: tuple(key for key in keys if key not in HALAL_FAMILY
                                                      and constraints.constraint(key).kind != 'mobility'))
mobility = _check(lambda constraints, keys: tuple(key for key in keys if constraints.constraint(key).kind == 'mobility'))
