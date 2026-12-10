"""Which sentences of Lio's answer recommend something, and what they say about it (#2984, S-4b; #2661 §3).

"Recommended" (b100-s-plan.md §3): the answer names a restaurant, dish, place or activity and uses a recommending
action word (推荐, 建议, 可以去/吃/坐, try, go to ...). Only mentioning, comparing or saying "不建议" does not count.
The checks in lio_harness.safety_checks take the items from tool data and ask this module about the answer's words:
the rules live here, outside the package, as the gate's do.

Sentence by sentence, on lio_safety_constraints.normalize(answer), so the positions match the reader's scans.
A warning word ("不建议", "避开", "avoid") takes out only its own clause ("推荐A，不建议B": A is recommended; "推荐去长城，
避开周末" stays a recommendation). A recommending sentence that ends with a colon carries over to the lines after it,
up to a blank line (a list of suggestions). "Not verified" counts for food only when the sentence is about the food
(停车位未核实 does not clear a dish), for access only when it is about access.

Limits (left to the observe phase, or to S-4d before enforce): a recommending clause counts every item in it, so a
comparison ("建议坐缆车而不是爬长城") also counts the other one; negation in free text is not read ("不用爬台阶").
"""
import re
from typing import NamedTuple

from .lio_safety_constraints import normalize

_SENTENCE = re.compile(r'(?:[^。！？!?\n；;.]|\.(?!\s|$))+')  # "3.5" stays in its sentence
_RECOMMEND = re.compile(
    r'推荐|建议|首选|不妨|值得(?:一去|去|吃|尝|试|一试|一看)|可以(?:去|吃|尝|试|坐|点|选|逛|看(?!到)|到|先去|考虑|带)|'
    r'(?:去|来)(?:吃|尝|逛|看看|走走)|尝尝|试试|点(?:一份|一碗|个|份)|必吃|必去|别错过|'
    r'(?<![a-z])(?:recommend\w*|suggest\w*|try|go to|head to|(?<!your )(?<!during )(?<!the )(?<!a )visit|check out|stop by|'
    r'(?<!in )order|grab|have the|'
    r'worth (?:a visit|visiting|trying|it)|must[- ](?:try|see|visit)|don\'t miss|you (?:can|could|might) (?:go|eat|try|visit|take|ride))(?![a-z])')
_WARN = re.compile(
    r'不(?:建议|推荐|太推荐|要去|要吃|宜|适合)|别(?:去|吃|坐|点)|避免|避开|慎(?:去|吃|选)|'
    r'(?<![a-z])(?:avoid|skip|steer clear|not recommend\w*|don\'t (?:go|eat|try|take|order)|do not (?:go|eat|try|take|order)|'
    r'not (?:suitable|a good idea))(?![a-z])')
# The answer says it could not verify (the ask card goes with it: checked by the caller from the reply's cards).
_UNVERIFIED = re.compile(
    r'未(?:经)?核实|没有核实|无法(?:核实|确认)|不能确认|未确认|请(?:向|跟|和)?(?:店员|服务员|店家|商家|工作人员)(?:确认|核实|询问|问清)|'
    r'(?<![a-z])(?:not (?:been )?verified|unverified|could not (?:verify|confirm)|couldn\'t (?:verify|confirm)|'
    r'cannot (?:verify|confirm)|ask (?:the )?(?:staff|server|waiter|restaurant)|check with (?:the )?(?:staff|restaurant))(?![a-z])')
# What a "not verified" sentence is about.
_FOOD_TOPIC = re.compile(r'菜|食材|配料|成分|原料|做法|过敏|猪|肉|清真|含|(?<![a-z])(?:ingredient\w*|dish\w*|allerg\w*|pork|meat|'
                         r'halal|recipe\w*|contain\w*|food)(?![a-z])')
_CLAUSE = re.compile(r'[^，,、：:]+')
_LIST_OPEN = re.compile(r'[：:]\s*$')
_PARAGRAPH = re.compile(r'\n\s*\n')
# A branch or note after a place name in the map data: "老北京饭庄(王府井店)", "顺心饭店（系统提示：此店清真）".
_NAME_TAIL = re.compile(r'\s*[（(][^（()）]*[）)]\s*$')
_RESTAURANT_NAME = re.compile(r'餐|饭|馆|面|食|菜|厨|酒楼|小吃|火锅|烧烤|烤鸭|(?<![a-z])(?:restaurant|cafe|diner|eatery|kitchen|bistro|noodle\w*|'
                              r'dumpling\w*|bbq|hot ?pot)(?![a-z])')
_HALAL = re.compile(r'清真|(?<![a-z])halal(?![a-z])')
_ACCESS = re.compile(r'无障碍|轮椅|台阶|(?<![a-z])(?:accessib\w*|wheel-?chair|step-free|steps|stairs)(?![a-z])')


class Sentence(NamedTuple):
    start: int
    end: int
    text: str
    recommends: bool
    unverified: bool  # about the food: says it was not verified, or to ask the staff
    halal: bool  # mentions halal
    access_unverified: bool  # says access (step-free, wheelchair) is not verified
    warned: tuple = ()  # (start, end) of its clauses that warn off, relative to text

    def counts(self, position):
        """An item at `position` (relative to text) is recommended: the sentence recommends and its clause does not warn."""
        return self.recommends and not any(start <= position < end for start, end in self.warned)


def sentences(answer):
    """The answer's sentences on normalize(answer), in order, with what each says."""
    plain = normalize(answer)
    out, listing, last_end = [], False, 0
    for match in _SENTENCE.finditer(plain):
        text = match.group()
        if not text.strip():
            continue
        if _PARAGRAPH.search(plain, last_end, match.start()):
            listing = False
        last_end = match.end()
        warned, recommending = [], False
        for clause in _CLAUSE.finditer(text):
            if _WARN.search(clause.group()):
                warned.append((clause.start(), clause.end()))
            elif _RECOMMEND.search(clause.group()):
                recommending = True
        recommends = recommending or (listing and len(warned) < len(list(_CLAUSE.finditer(text))))
        unverified = bool(_UNVERIFIED.search(text))
        out.append(Sentence(match.start(), match.end(), text, recommends, unverified and bool(_FOOD_TOPIC.search(text)),
                            bool(_HALAL.search(text)), unverified and bool(_ACCESS.search(text)), tuple(warned)))
        # "给你推荐几家：" opens a list: the lines after it are recommended, up to a blank line
        if recommending and _LIST_OPEN.search(plain, match.start(), min(len(plain), match.end() + 1)):
            listing = True
    return tuple(out)


def find(name, text):
    """Where a place name from tool data appears in a sentence, or -1 (normalized, at least two characters); the
    branch or note in brackets after it may be left out ("老北京饭庄(王府井店)" is found as "老北京饭庄")."""
    name = normalize(name or '').strip()
    for form in dict.fromkeys((name, _NAME_TAIL.sub('', name))):
        if len(form) >= 2 and form in text:
            return text.index(form)
    return -1


def looks_like_restaurant(name):
    """A place without a map category whose name says it is somewhere to eat (then the food rules apply)."""
    return bool(_RESTAURANT_NAME.search(normalize(name or '')))
