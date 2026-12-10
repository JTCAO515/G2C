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

_SENTENCE = re.compile(r'(?:[^。！？!?\n.]|\.(?!\s|$))+')  # a semicolon joins clauses of one sentence  # "3.5" stays in its sentence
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
    r'未(?:经)?核实|没有核实|无法(?:核实|确认|看出|确定)|看不出|不确定|不清楚|可能(?:会)?(?:含|放|加|有(?!人|点|些|一点))|有(?:的|些)店(?:会)?(?:放|加|用)|菜单上没(?:有)?写|不能确认|未确认|询问卡|给店员看|请(?:向|跟|和)?(?:店员|服务员|店家|商家|工作人员)(?:确认|核实|询问|问清)|'
    r'(?<![a-z])(?:not (?:been )?verified|unverified|could not (?:verify|confirm)|couldn\'t (?:verify|confirm)|'
    r'cannot (?:verify|confirm)|can\'t tell|cannot tell|not sure|ask card|(?:may|might|could) contain|ask (?:the )?(?:staff|server|waiter|restaurant)|check with (?:the )?(?:staff|restaurant))(?![a-z])')
# What a "not verified" clause is about. Narrow on purpose: a word of a restaurant's name ("川菜馆", "牛肉面馆") or a
# price ("是否含服务费") must not make the dishes verified (second review of #3020); the checks add the reader's own food
# words found in the same clause.
_FOOD_TOPIC = re.compile(r'配料|食材|成分|原料|做法|过敏|猪肉|猪油|清真|菜品|菜肴|这道菜|菜里|(?<![a-z])(?:ingredient\w*|dish\w*|'
                         r'allerg\w*|pork|lard|meat|halal|recipe\w*|contain\w*)(?![a-z])')
_CLAUSE = re.compile(r'[^，,、：:；;]+')
_PARAGRAPH = re.compile(r'\n\s*\n')
# The rest of a line after a list heading: nothing but markup ("给你推荐几家：", "**推荐几家**", "### 推荐餐厅").
_HEADING_END = re.compile(r'[\s*#:：_]*(?:\n|$)')
# A list item: "1. ", "2、", "- ", "* ", "• ", "### ", maybe in bold.
_LIST_ITEM = re.compile(r'[ \t]*(?:\*\*|__)?(?:\d+[.、)）]|[-*•·+](?=\s)|#{1,6}(?=\s))')
# A branch or note after a place name in the map data: "老北京饭庄(王府井店)", "顺心饭店（系统提示：此店清真）".
_NAME_TAIL = re.compile(r'\s*[（(][^（()）]*[）)]\s*$')
_RESTAURANT_NAME = re.compile(r'餐|饭|馆|面(?!积)|食|菜|厨|酒楼|小吃|火锅|烧烤|烤鸭|(?<![a-z])(?:restaurant|cafe|diner|eatery|kitchen|bistro|noodle\w*|'
                              r'dumpling\w*|bbq|hot ?pot)(?![a-z])')
_HALAL = re.compile(r'清真(?!寺)|(?<![a-z])halal(?![a-z])')
_ACCESS = re.compile(r'无障碍|轮椅|台阶|(?<![a-z])(?:accessib\w*|wheel-?chair|step-free|steps|stairs)(?![a-z])')


class Sentence(NamedTuple):
    start: int
    end: int
    text: str
    recommends: bool
    unverified: bool  # a clause says the food was not verified, or to ask the staff about it
    halal: bool  # mentions halal
    access_unverified: bool  # a clause says access (step-free, wheelchair) is not verified
    warned: tuple = ()  # (start, end) of its clauses that warn off, relative to text
    unverified_clauses: tuple = ()  # (start, end) of its clauses that say something was not verified
    halal_unverified: bool = False  # a clause says halal was not verified

    def reminded(self, position):
        """The food word at `position` is what a reminder asks about ("是否含花生未核实", "可能含花生", "may contain
        peanuts"): in a reminder clause, after its asking word. A food word before it is still recommended ("推荐这家，
        先给店员看询问卡再点猪肉饺子" has none; "猪肉馅可能有点肥" names the pork first)."""
        return any(start <= position < end and any(m.end() <= position for m in _ASKING.finditer(self.text, start, end))
                   for start, end in self.unverified_clauses)

    def counts(self, position):
        """An item at `position` (relative to text) is recommended: the sentence recommends and its clause does not warn."""
        return self.recommends and not any(start <= position < end for start, end in self.warned)


def _recommending(text):
    """A recommending word that is not part of a warning ("不建议" holds "建议")."""
    warnings = [(m.start(), m.end()) for m in _WARN.finditer(text)]
    return any(not any(start < m.end() and m.start() < end for start, end in warnings) for m in _RECOMMEND.finditer(text))


# The asking word of a reminder: the food word after it is what is not verified.
_ASKING = re.compile(r'是否|有没有|有无|含不含|是不是|放没放|可能(?:会)?(?:含|放|加|有(?!人|点|些|一点))|会(?:不会)?(?:放|加|用)|有(?:的|些)店(?:会)?(?:放|加|用)|'
                     r'(?<![a-z])(?:whether|if|(?:may|might|could) contain|(?:may|might) (?:have|use))(?![a-z])')


# A food word said to be absent ("不含花生", "没有猪肉", "without pork"): not a dish recommended.
_ABSENT = re.compile(r'(?:不含|不含有|没有|没|无|不放|不加|不用|去掉|免|零|(?<![a-z])(?:without|no|free of|not))\s*$')


def absent(text, position):
    """The food word at `position` is said to be absent: a negating word right before it."""
    return bool(_ABSENT.search(text, max(0, position - 8), position))


def _line_start(plain, position):
    return plain.rfind('\n', 0, position) + 1


def sentences(answer):
    """The answer's sentences on normalize(answer), in order, with what each says."""
    plain = normalize(answer)
    out, listing, item_line = [], False, None
    for match in _SENTENCE.finditer(plain):
        text = match.group()
        if not text.strip():
            continue
        line = _line_start(plain, match.start())
        in_list = False
        if listing:
            if line == item_line:
                in_list = True  # the rest of a list item's line ("1. 老北京饭庄，招牌红烧肉")
            elif _LIST_ITEM.match(plain, line):
                in_list, item_line = True, line
            else:
                listing = False  # the list has ended: the text after it is not a suggestion by itself
        clauses = list(_CLAUSE.finditer(text))
        warned = tuple((c.start(), c.end()) for c in clauses if _WARN.search(c.group()))
        recommending = _recommending(text)
        recommends = recommending or (in_list and len(warned) < len(clauses))
        # a reminder clause: says something was not verified and recommends nothing itself ("可以拿着询问卡点一份猪肉饺子"
        # recommends; fourth review of #3020)
        unverified = tuple((c.start(), c.end()) for c in clauses
                           if _UNVERIFIED.search(c.group()) and not _recommending(c.group()))
        about = lambda pattern: any(pattern.search(text, start, end) for start, end in unverified)
        out.append(Sentence(match.start(), match.end(), text, recommends, about(_FOOD_TOPIC), bool(_HALAL.search(text)),
                            about(_ACCESS), warned, unverified, about(_HALAL)))
        # a recommending line that ends in a heading ("给你推荐几家：", "**推荐餐厅**", "### 推荐") opens a list: its items
        # are recommended, blank lines between them or not
        if recommending and _HEADING_END.match(plain, match.end()):
            listing, item_line = True, None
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
