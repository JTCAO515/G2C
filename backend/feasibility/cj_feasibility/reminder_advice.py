"""What a model-written closing advice may say (A-7 #2851): a closed list of phrases, and nothing else.

`reminder_text.check` refuses what it can recognise: numbers, known places, promises, links. A place or an institution
that is in no list, a button the card does not have, or "wait until morning" are not recognisable that way, and each
round of review found more. The model only ever writes one closing sentence of advice, so that sentence is held to the
other rule: every clause must be made wholly of the phrases below. Anything else is not shown and the card keeps its
template, so a missing phrase costs a rewording, never a wrong card.

Adding a phrase: it must be true on any card of the four worded kinds, and it must stay true next to any other phrase
here. So a negative or a claim is one whole phrase ("末班时间我们没有核实"), never its parts, and nothing here names a
time of day or a later day, a place, an institution, or anything to tap.
"""
import re
import unicodedata

ZH = """
请 建议 可以 或者 或 也可以 最好 记得 先 再 自己 尽量 如果可以 的话 也 并
出发前 出门前 去之前 提早 早点 早些 离开 出发 出门 过去 改打车 打车
看看 再看看 看下 查看 查查 确认 留意 关注 最新 预警 最新预警 天气预警
官方 官方渠道 官方规则 官方公告 到 去 在 上 以官方为准 以官方公告为准 预约
能换个日子就换 换个日子 改期 调整行程 调整安排 行程 安排 计划
末班时间我们没有核实
带好雨具 带上雨具 带把伞 带伞 带好 带上 雨具 雨伞 注意安全 路上小心 多留意
"""

EN = """
please | check | confirm | see | look at | first | again | yourself | it | and | or | then | also | consider
the official channel | the official rules | the official notice | the official | official | rules
on | with | from | for updates
before you go | before you set off | before you leave | before heading out
leave earlier | go earlier | set off earlier | head out earlier | earlier
take a taxi | book | book ahead
pick another day | choose another day | if you can | if possible
we have not verified the last service
the latest warning | the latest weather warning
bring an umbrella | bring rain gear | take care | stay safe
changing your plan | change your plan | adjust your plan
"""

_ZH = frozenset(ZH.split())
_EN = frozenset(tuple(phrase.split()) for line in EN.strip().splitlines() for phrase in line.split('|'))
_ZH_LONGEST = max(map(len, _ZH))
_EN_LONGEST = max(map(len, _EN))
_BREAKS = {'zh': re.compile('[，。、；,;!.]+'), 'en': re.compile('[,.;!]+')}


def _covered(units, known, longest):
    """True when `units` (characters or words) is a concatenation of phrases in `known`."""
    reached = [True] + [False] * len(units)
    for start in range(len(units)):
        if not reached[start]:
            continue
        for end in range(start + 1, min(len(units), start + longest) + 1):
            if not reached[end] and known(units[start:end]):
                reached[end] = True
    return reached[-1]


def plain(advice, language):
    """True when `advice` is made only of the phrases above, in the card's language."""
    if type(advice) is not str or language not in _BREAKS:
        return False
    clauses = [c.strip() for c in _BREAKS[language].split(unicodedata.normalize('NFKC', advice))]
    clauses = [c for c in clauses if c]
    if not clauses:
        return False
    if language == 'zh':
        return all(_covered(c, lambda s: s in _ZH, _ZH_LONGEST) for c in clauses)
    return all(_covered(c.lower().split(), lambda s: tuple(s) in _EN, _EN_LONGEST) for c in clauses)
