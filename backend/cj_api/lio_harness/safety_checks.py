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
            actions[key] = frozenset(pair['zh'] + pair['en'])
    return actions


def _spans(text, pair):
    """Literal action phrases in normalized text. No plural suffix on verbs, and no 'try' in 'country'."""
    for language, words in pair.items():
        for word in words:
            start = text.find(word)
            while start >= 0:
                end = start + len(word)
                if language == 'zh' or ((not start or text[start - 1] not in ascii_lowercase)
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


def _scope(sentence, left, right, active, excluded, actions):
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


def _recommendations(sentence, listing, constraints):
    """An aside inherits the current recommendation. Its own instructions end at the closing
    parenthesis. Only a verdict on the item itself excludes the preceding object."""
    actions = _actions()
    excluded = []
    active, recommends, cursor = listing, False, 0
    for start, end in _note_spans(sentence.text):
        found, active = _scope(sentence, cursor, start, active, excluded, actions)
        recommends |= found
        if _rejects_item(sentence.text[start + 1:end - 1], actions):
            excluded.append((_verdict_start(sentence.text[:start], constraints), end))
        else:
            found, _ = _scope(sentence, start + 1, end - 1, active, excluded, actions)
            recommends |= found
        cursor = end
    found, active = _scope(sentence, cursor, len(sentence.text), active, excluded, actions)
    return sentence._replace(recommends=recommends or found, warned=tuple(excluded)), active


def _walk_requirements(text):
    """Hide warning words inside a required walk, keeping every item at its original offset."""
    if '步行上山' not in text:
        return text
    parts = text.split('步行上山')
    for index, part in enumerate(parts):
        if index > 0:
            for suffix in ('必不可少', '是必不可少'):
                if part.lstrip().startswith(suffix):
                    part = part.replace(suffix, ' ' * len(suffix), 1)
                    break
        if index + 1 < len(parts):
            prefix = part.rstrip()
            if prefix.endswith(('避免地', '避免要')):
                prefix = prefix[:-1]
            for word in ('不可不', '不能不', '不得不', '无法避免', '不能避免', '不可避免', '难以避免'):
                if prefix.endswith(word):
                    part = prefix[:-len(word)].ljust(len(part))
                    break
        parts[index] = part
    return '步行上山'.join(parts)


def _walk_counts(sentence, scoped, position, listing, constraints):
    """Read a direct negation at this occurrence of 步行上山 only."""
    prefix = sentence.text[:position].rstrip().removesuffix('再').rstrip()
    no_need = ('不用', '无需', '无须', '不需要', '不需', '不必')
    negative = next((word for word in (*no_need, '不能', '不', '别') if prefix.endswith(word)), None)
    if not negative:
        return scoped.counts(position)

    before = prefix[:-len(negative)].rstrip()
    stem = before.removesuffix('说').rstrip()
    outer = ('不能', '不得', '不是', '并非', '不代表', '不等于', '不可能', '没有', *no_need)
    second = next((word for word in outer if stem.endswith(word)), None)
    if second and negative != '别':
        # 不能不 and 并非无需 can trigger the general warning rule. Blank just this
        # double negative, retaining offsets, list context and any other warnings.
        start = len(stem) - len(second)
        text = sentence.text[:start] + ' ' * (position - start) + sentence.text[position:]
        walk, _ = _recommendations(sentence._replace(text=text), listing, constraints)
        return walk.counts(position)

    # A bare 不 or 别 may belong to a different word (何不, 分别).
    from ..lio_safety_recommended import _LIST_ITEM
    marker = _LIST_ITEM.match(prefix)
    if marker and not before[marker.end():].strip(' *_'):
        return False
    if negative in no_need or not before or before.endswith((',', ';', ':', '、', '(', '建议', '可以', '你', '您', '千万',
                                                            '请', '最好')):
        return False
    return scoped.counts(position)


def _recommended_activities(sentence, scoped, listing, constraints):
    if not scoped.recommends and '步行上山' not in sentence.text:
        return
    from ..lio_safety_recommended import _CLAUSE
    hits = constraints.scan_activities(sentence.text)
    required = _walk_requirements(sentence.text)
    if required != sentence.text:
        sentence = sentence._replace(text=required)
        scoped, _ = _recommendations(sentence, listing, constraints)
    # 不必 normally ends a recommendation. Recheck only the linked activity in
    # 坐索道就不必步行上山 or 不必步行上山就能到的观景台, within the same clause.
    restored = set()
    if '不必' in sentence.text and '步行上山' in sentence.text:
        for clause in _CLAUSE.finditer(sentence.text):
            part = clause.group()
            for term in ('不必步行上山', '不必再步行上山'):
                left, match, right = part.partition(term)
                if not match or not (left.endswith('就') or right.startswith('就')):
                    continue
                start = clause.start() + len(left)
                text = sentence.text[:start] + '  ' + sentence.text[start + 2:]
                local, _ = _recommendations(sentence._replace(text=text), listing, constraints)
                restored.update(h.start for h in hits if clause.start() <= h.start < clause.end()
                                and (left.endswith('就') if h.start < start else right.startswith('就'))
                                and local.counts(h.start))
    for hit in hits:
        if hit.term == '步行上山':
            if _walk_counts(sentence, scoped, hit.start, listing, constraints):
                yield hit.term
        elif scoped.counts(hit.start) or hit.start in restored:
            yield hit.term


def _sentences(text, constraints, places):
    """Only a heading opens a list. Each bullet inherits it independently of the other bullets' notes."""
    from ..lio_safety_constraints import normalize
    from ..lio_safety_recommended import _HEADING_END, _LIST_ITEM, _line_start, find, sentences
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
            negative = (_warning_start(_walk_requirements(subject), actions) < len(subject)
                        or any(_rejects_item(title[i + 1:j - 1], actions) for i, j in _note_spans(title)))
            bullet = (heading and not negative
                      and (any(constraints.scan_food(subject)) or bool(constraints.scan_activities(subject))
                           or any(find(name, subject) >= 0 for names, _ in places for name in names)))
        listing = bullet and heading
        scoped, ends_with_action = _recommendations(sentence, listing, constraints)
        if not bullet:
            heading = ends_with_action and bool(_HEADING_END.match(plain, sentence.end))
        yield scoped, tuple(_recommended_activities(sentence, scoped, listing, constraints))


def _items(draft, constraints):
    """The items this answer recommends, as safety_items.Item, in the answer's order; the first restaurant and the first
    place or restaurant are the main ones (lead)."""
    from ..lio_safety_recommended import absent, find
    from .safety_items import Item
    asked = any(card.kind == 'ask' for card in draft.show)
    places = _places(draft.evidence)
    told = list(_sentences(draft.text, constraints, places))
    # "not verified" about the food: a sentence's topic words, or the reader's food words in that same clause
    food = [sentence.unverified or any(any(constraints.scan_food(sentence.text[start:end]))
                                       for start, end in sentence.unverified_clauses) for sentence, _ in told]
    items, lead_restaurant, lead_visit = [], False, False
    for index, (sentence, activities) in enumerate(told):
        if not sentence.recommends:
            items += [Item('activity', term) for term in activities]
            continue
        # the reminder may follow in the next sentence ("可以点担担面。菜单上看不出是否含花生，点菜前给店员看询问卡。")
        following = told[index + 1][0] if index + 1 < len(told) else None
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
        items += [Item('activity', term) for term in activities]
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
    keys = keys_of(constraints, for_turn(request, state).keys)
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
