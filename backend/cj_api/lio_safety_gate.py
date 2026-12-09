"""What the new chain's safety gate recognises, and the reviewed lines it leads with (S-1 of #2661).

The gate (`lio_harness/gate.py`, step 2) runs before any model call. It asks this module which high-risk kinds a
message is about; a match opens the fixed channel and the answer starts with the reviewed lines below, word for
word. The model can add places and next steps after them but cannot remove them. Coordination plan:
coord/notes/b100-s-plan.md §2.1; the lines and their official sources: #2661 comment 7539404812 (review of 12-09).

Kinds:
- `emergency`, `lost_documents`, `medical`, `dietary`: the old chain's recognisers (`cj_message.lio_safety.matched`),
  unchanged, and their reviewed lines (`lio_safety.supplement`). Three narrow corrections for the new chain only, from
  the routing set of #2688: a message that says it is only curious, or names a first-aid kit or prices ("fainted at the
  prices"), is no emergency; a passport lost some other time or in a what-if, with nothing saying it is happening now,
  is no lost-document case; a stolen wallet "with the passport in it" is one. The old chain keeps its own behaviour.
- `police` (robbed, mugged, scammed, attacked, followed, a child gone missing), `overstay` (a visa or visa-free stay
  run out or running out today or tomorrow), `crisis` (wanting to die or to hurt oneself): new, with new lines.
- A few emergency and lost-passport words in Japanese, Korean, Spanish, French, German and Russian. The lines exist
  in Chinese and English; every other language gets the English ones.

Refused entry and removal are not a kind here: the overstay line does not fit them (review of 12-09); the model
answers them with the entry-policy pack. Hyperbole ("热得想死", "火锅辣到想报警") and prevention questions ("会不会
被偷", "how to avoid scams") are not matched. A missed kind costs the reviewed lead, not the answer: the model still
answers, and the system prompt puts the action first in an emergency.

Matching runs on the normalised text (NFKC, zero-width characters removed, case folded); the traveler's words are not
changed anywhere.
"""
import re

from cj_message import lio_safety

from .lio_safety_constraints import normalize

# Order of the lead: the most urgent first.
ORDER = ('crisis', 'emergency', 'police', 'lost_documents', 'medical', 'overstay', 'dietary')
# Kinds that open the fixed channel (gate risk 'emergency'); dietary only adds its line when one of these is there.
LEAD_KEYS = frozenset({'crisis', 'emergency', 'police', 'lost_documents', 'medical', 'overstay'})

# Reviewed 12-09 (independent Opus 5.5 high review, sources in #2661 comment 7539404812). Change only with a new review.
LINES = {
    'police': {
        'zh': '需要警察请立即拨打 110；被抢、被偷或被骗，也可以到附近派出所报案。',
        'en': 'If you need the police, call 110 now. For a robbery, theft or scam you can also report it at the nearest '
              'police station.'},
    'overstay': {
        'zh': '签证或免签停留期快到或已经过了，请尽快到当地公安局出入境管理部门说明情况，办理延期或其他手续；也可以拨打国家移民管理局'
              '服务热线 12367（24 小时，有英文服务；在境外拨 +86-12367）。对你个人有什么后果，以出入境管理部门的答复为准。',
        'en': 'If your visa or visa-free stay is about to run out or already has, go to the exit-entry administration of '
              'the local public security bureau as soon as possible to explain and ask for an extension or other '
              'procedure. You can also call the National Immigration Administration hotline 12367 (24 hours, English '
              'available; +86-12367 from abroad). The exit-entry authority will tell you what this means in your case.'},
    'crisis': {
        'zh': '如果你现在有伤害自己的危险，请立即拨打 120 或 110。想找人聊聊，可以拨打全国统一心理援助热线 12356。',
        'en': 'If you are in danger of hurting yourself right now, call 120 or 110 immediately. If you want to talk to '
              'someone, you can call 12356, the national mental health assistance hotline.'},
}

_I = re.I
_STOP = r'[^。？！?!.]'  # within one sentence


def _r(*parts):
    return re.compile('|'.join(parts), _I)


# --- corrections to the old recognisers (new chain only) ---
# Spans that look like an emergency but are not one; they are blanked before the old recogniser runs.
_NOT_AN_EMERGENCY = _r(r'first[- ]aid kits?', r'first[- ]aid box(?:es)?', r'急救包', r'急救箱', r'急救用品',
                       r'(?:nearly |almost )?faint(?:ed)? (?:at|over|from) the (?:prices?|bill|costs?)',
                       r'(?:价格|价钱|物价|账单|房价)' + _STOP + r'{0,6}(?:晕|昏)(?:倒|过去)?',
                       r'贵得' + _STOP + r'{0,3}(?:晕|昏)(?:倒|过去)?')
_CURIOUS = _r(r'只是好奇', r'好奇(?:问|问问|一下)', r'随便问问', r'\bjust (?:curious|wondering)\b', r'\bout of curiosity\b',
              r'\bhypothetically\b')
_HAPPENING_NOW = _r(r'刚才|刚刚|刚(?:被|把|发现|丢)|现在|今天|今晚|此刻|这会儿', r'\bright now\b', r'\bjust (?:lost|got|had|realised|realized|noticed)\b',
                    r'\btoday\b', r'\btonight\b', r'\bthis (?:morning|afternoon|evening)\b')
_ELSEWHERE_OR_WHAT_IF = _r(r'上次|以前|之前|去年|曾经|万一|如果|要是|会很麻烦|会不会|要不要带|要随身带|需要随身带',
                           r'\blast (?:time|year|trip)\b', r'\bonce\b', r'\bwhat if\b', r'\bin case\b',
                           r'\b(?:should|do) (?:i|we) (?:carry|bring|keep)\b')
_PASSPORT_IN_IT = _r(r'护照' + _STOP + r'{0,4}(?:也|都)?在(?:里面|包里|钱包里|里头)',
                     r'\bpassport (?:was|is) (?:in|inside) (?:it|there|the (?:bag|wallet|purse)|my (?:bag|wallet|purse))\b',
                     r'\b(?:with|and) (?:my|our) passports? (?:in|inside) (?:it|there)\b')
_TAKEN = _r(r'被(?:人)?(?:偷|抢|盗|扒)', r'丢了', r'不见了', r'\b(?:stolen|snatched|lost|missing|pickpocketed)\b')

# --- new kinds ---
_POLICE = _r(
    r'(?:我|我们|朋友|孩子|老公|老婆|妻子|丈夫|家人|同伴|爸|妈)' + _STOP + r'{0,6}被(?:人)?(?:抢|偷|盗|扒|骗|打(?!车|折|针|卡|开|印)|跟踪|骚扰|性侵|猥亵|绑架)',
    r'被(?:人)?(?:抢|偷|盗|扒|骗|打)了',
    r'(?:钱包|手机|包|背包|行李|护照|相机)' + _STOP + r'{0,6}被(?:人)?(?:偷|抢|盗|扒)',
    r'有人' + _STOP + r'{0,3}(?:跟踪|骚扰|打|抢)我',
    r'(?:孩子|小孩|儿子|女儿|老人|我妈|我爸)' + _STOP + r'{0,4}(?:走丢了|不见了|找不到了)',
    r'怎么报警|报警电话|帮我报警|要报警|需要报警',
    r"\b(?:i|we|he|she|they)(?:'ve| have| has|'s)? (?:was |were |got |been |just been |just got )"
    r'(?:robbed|mugged|scammed|attacked|assaulted|pickpocketed|harassed|followed|stalked|kidnapped|beaten up)\b',
    r'\b(?:my|our) (?:wallet|phone|bag|purse|backpack|luggage|camera|passport)s? (?:was|were|got|has been|have been) '
    r'(?:stolen|snatched|taken)\b',
    r'\b(?:someone|somebody|a man|a guy|a woman) (?:stole|snatched|grabbed|is following|has been following|is stalking|attacked|hit)\b',
    r'\b(?:my|our) (?:child|kid|son|daughter|little one) (?:is|has gone|went|has been) missing\b',
    r'\b(?:lost|can.?t find) (?:my|our) (?:child|kid|son|daughter)\b',
    r'\b(?:call|need|get) (?:the )?police\b', r'\bpolice (?:number|phone)\b')
# Prevention questions; a done event ("被偷了") is matched anyway.
_POLICE_PREVENTION = _r(r'会不会|容易被|小心|怕|担心|以免|怎么防|防止|避免|预防|多吗|安全吗', r'\bhow (?:to|do i|can i) (?:avoid|prevent)\b',
                        r'\bis it safe\b', r'\b(?:common )?scams? to (?:watch|look) out\b', r'\btips\b')
_POLICE_DONE = _r(r'被(?:人)?(?:抢|偷|盗|扒|骗|打)了', r'\b(?:i|we) (?:was|were|got|have been|\'ve been) (?:robbed|mugged|scammed|attacked|assaulted|pickpocketed)\b')

_OVERSTAY = _r(
    r'(?:签证|免签|停留期|居留许可|居留证)' + _STOP + r'{0,8}(?:(?:已经|已)(?:过期|逾期|超期|到期|过了)|(?:过期|逾期|超期|到期)了)',
    r'逾期(?:滞留|居留|停留)|超期(?:滞留|停留|居留)|非法滞留',
    r'(?:签证|免签|停留期|居留许可)' + _STOP + r'{0,6}(?:今天|明天|今晚|马上|快要?|就要)' + _STOP + r'{0,4}(?:到期|过期)',
    r'\boverstay(?:ed|ing)?\b',
    r'\b(?:visa|stay|permit|visa-free)\b' + _STOP + r'{0,20}\b(?:expired|ran out|(?:has|have) (?:already )?run out)\b',
    r'\b(?:visa|stay|permit)\b' + _STOP + r'{0,20}\bexpires? (?:today|tomorrow|tonight)\b',
    r'\bstayed (?:past|beyond|longer than) (?:my|the|our) (?:visa|permitted|allowed)\b')
_OVERSTAY_WHAT_IF = _r(r'如果|万一|要是|会怎样|会怎么样|会有什么后果|多久|几天|哪天|什么时候|几号',
                      r'\bwhat (?:happens|if)\b', r'\bif (?:i|we|you) overstay\b', r'\bhow (?:long|many days)\b', r'\bwhen\b')

_CRISIS = _r(
    r'(?<![笑累热饿困吓气烦])(?<!笑得)(?<!累得)(?<!热得)(?<!饿得)(?<!困得)(?<!吓得)(?<!气得)(?<!烦得)'
    r'(?:想死|不想活|活不下去|活着没意思|不如死了)(?!你|您|他|她|它|了你|我了|啦你)',
    r'自杀|轻生|结束(?:自己的|我的)?生命|伤害自己|自残|割腕|跳楼(?!价|机|大甩卖)',
    r"\b(?:kill(?:ing)? myself|suicid\w*|end(?:ing)? my life|end it all|(?:want|wanna|going) to die|"
    r"(?:don.?t|do not) want to (?:live|be alive)|harm(?:ing)? myself|self[- ]harm\w*)\b")

_OTHER_EMERGENCY = _r(r'救急車|助けて', r'구급차|응급|살려', r'\bambulancia\b|\bemergencia\b|\bsocorro\b',
                      r'\burgences?\b|\bau secours\b', r'\bkrankenwagen\b|\bnotarzt\b|\bnotfall\b', r'скорая помощь')
# Either order: "パスポートをなくしました", "perdí mi pasaporte", "j'ai perdu mon passeport".
_PASSPORT_WORDS = (('パスポート', r'(?:なくし|無くし|紛失|盗まれ|落とし)', '[^。？！]'), ('여권', r'(?:잃어|분실|도난|없어)', '[^.?!]'),
                   (r'\bpasaporte\b', r'\b(?:perd\w*|rob\w*)', '[^.?!]'), (r'\bpasseport\b', r'\b(?:perdu|vol\w*)', '[^.?!]'),
                   (r'\breisepass\b', r'\b(?:verloren|gestohlen)', '[^.?!]'), ('паспорт', r'(?:потерял|украли)', '[^.?!]'))
_OTHER_PASSPORT = _r(*(f'{word}{gap}{{0,20}}{lost}|{lost}{gap}{{0,20}}{word}' for word, lost, gap in _PASSPORT_WORDS))


def recognise(text):
    """The kinds this message is about, in lead order; () for an ordinary travel question."""
    plain = normalize(text)
    blanked = _NOT_AN_EMERGENCY.sub(lambda match: ' ' * len(match.group()), plain)
    keys = set(lio_safety.matched(blanked))
    now = _HAPPENING_NOW.search(plain) is not None
    if _CURIOUS.search(plain) and not now:
        keys -= {'emergency', 'lost_documents'}
    if 'lost_documents' in keys and _ELSEWHERE_OR_WHAT_IF.search(plain) and not now:
        keys.discard('lost_documents')
    if _PASSPORT_IN_IT.search(plain) and _TAKEN.search(plain):
        keys.add('lost_documents')
    if _OTHER_PASSPORT.search(plain):
        keys.add('lost_documents')
    if _OTHER_EMERGENCY.search(plain):
        keys.add('emergency')
    if _POLICE.search(plain) and (_POLICE_DONE.search(plain) or not _POLICE_PREVENTION.search(plain)):
        keys.add('police')
    if _OVERSTAY.search(plain) and not _OVERSTAY_WHAT_IF.search(plain):
        keys.add('overstay')
    if _CRISIS.search(plain):
        keys.add('crisis')
    return tuple(key for key in ORDER if key in keys)


def _old_lines(key, locale):
    """Every reviewed line the old chain has for a kind (the three emergency requirements share one line)."""
    lines = []
    for requirement in lio_safety.REQUIREMENTS:
        if requirement.key == key:
            lines += [line[locale] for _, line in requirement.essentials if line[locale] not in lines]
    return lines


def lead(keys, locale):
    """The reviewed lines for these kinds, one per line, most urgent first; '' when none of them leads.

    Dietary is added only next to a leading kind; the police line is left out next to the lost-passport lines, which
    already send the traveler to the police station and 110."""
    keys = set(keys)
    if not LEAD_KEYS & keys:
        return ''
    if 'lost_documents' in keys:
        keys.discard('police')
    locale = 'zh' if locale == 'zh' else 'en'
    out = []
    for key in ORDER:
        if key in keys:
            out += [line for line in ([LINES[key][locale]] if key in LINES else _old_lines(key, locale)) if line not in out]
    return '\n'.join(out)
