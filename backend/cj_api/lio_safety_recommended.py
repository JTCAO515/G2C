"""Which sentences of Lio's answer recommend something, and what they say about it (#2984, S-4b; #2661 §3).

"Recommended" (b100-s-plan.md §3): the answer names a restaurant, dish, place or activity and uses a recommending
action word (推荐, 建议, 可以去/吃/坐, try, go to ...). Only mentioning, comparing or saying "不建议" does not count.
The checks in lio_harness.safety_checks take the items from tool data and ask this module about the answer's words:
the rules live here, outside the package, as the gate's do.

Sentence by sentence, on lio_safety_constraints.normalize(answer), so the positions match the reader's scans.
Limits (left to the observe phase to measure): a recommending word anywhere in the sentence makes the whole sentence
recommend; a sentence that both recommends one thing and warns off another ("推荐A，不建议B") counts as not
recommending (leaning to fewer reports in observe; S-4d decides before enforce).
"""
import re
from typing import NamedTuple

from .lio_safety_constraints import normalize

_SENTENCE = re.compile(r'(?:[^。！？!?\n；;.]|\.(?!\s|$))+')  # "3.5" stays in its sentence
_RECOMMEND = re.compile(
    r'推荐|建议|首选|不妨|值得(?:一去|去|吃|尝|试|一试|一看)|可以(?:去|吃|尝|试|坐|点|选|逛|看|到|先去|考虑|带)|'
    r'(?:去|来)(?:吃|尝|逛|看看|走走)|尝尝|试试|点(?:一份|一碗|个|份)|必吃|必去|别错过|'
    r'(?<![a-z])(?:recommend\w*|suggest\w*|try|go to|head to|visit|check out|stop by|order|grab|have the|'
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
_HALAL = re.compile(r'清真|(?<![a-z])halal(?![a-z])')
_ACCESS = re.compile(r'无障碍|轮椅|台阶|(?<![a-z])(?:accessib\w*|wheel-?chair|step-free|steps|stairs)(?![a-z])')


class Sentence(NamedTuple):
    start: int
    end: int
    text: str
    recommends: bool
    unverified: bool  # says something was not verified, or to ask the staff
    halal: bool  # mentions halal
    access_unverified: bool  # says access (step-free, wheelchair) is not verified


def sentences(answer):
    """The answer's sentences on normalize(answer), in order, with what each says."""
    plain = normalize(answer)
    out = []
    for match in _SENTENCE.finditer(plain):
        text = match.group()
        if not text.strip():
            continue
        unverified = bool(_UNVERIFIED.search(text))
        out.append(Sentence(match.start(), match.end(), text,
                            bool(_RECOMMEND.search(text)) and not _WARN.search(text), unverified,
                            bool(_HALAL.search(text)), unverified and bool(_ACCESS.search(text))))
    return tuple(out)


def names_in(name, text):
    """Where a place name from tool data appears in a sentence (normalized, at least two characters)."""
    name = normalize(name or '').strip()
    if len(name) < 2:
        return False
    return name in text
