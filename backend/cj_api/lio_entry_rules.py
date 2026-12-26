"""Entry questions answered from the App's own arrival rules (W2-4, #1731).

With CJ_LIO_ENTRY_RULES=1, a visa, visa-free, transit or arrival-card question is
answered by code from backend/fact/cj_fact/arrival_rules.v1.json, the server copy
of the file the App bundles (#1730), instead of the model or the fixed transit
sentence. The answer quotes the rule summaries word for word, names their
official sources and the check date, and never states personal eligibility.

Nationality comes only from what the traveler wrote in this conversation (the
current message or an earlier one). Nothing stored on the device or in Memory
is used: that would be new outbound personal data and is not part of this
ticket. Without a stated nationality, Lio asks for it once. After the file's
review date, Lio draws no conclusion and points to the official channels, the
same way the App does. A question that also asks for a plan is left to the
planning path (multi-task handling is W2-8); a stay length alone does not ask
for a plan. With a stay length, a message is an entry question when it names
the passport or asks straight out whether a visa is needed (#2581).

A passport the file does not list gets no conclusion: Lio says the list does
not cover it and names the Chinese embassy or consulate and the 12367 hotline.
A transit rule is never used to judge a visit to China alone.
"""
from dataclasses import dataclass
from datetime import date
import functools
import os
import re

from cj_fact.arrival import load_rules, review_due
from cj_fact.policy import FactFailure

_VISA = re.compile(r'签证|免签|入境(?:政策|要求|条件|规定|材料|手续|需要|要带|要准备|要办)|能不能入境|怎么入境|能入境吗|'
                   r'\bvisas?\b|visa[- ]free|\bentry (?:requirements?|rules?|polic(?:y|ies))\b|'
                   r'\b(?:need|require|allowed|can I|how (?:do|can) I)\b[^.?!]{0,30}\benter China\b|\bto enter China\b', re.I)
# A transit or layover only counts together with an entry/visa/passport word, and never when referring to a
# local public-transit fare card/pass ("24-hour transit card", "metro transit pass").
_TRANSIT = re.compile(r'过境|转机|中转|\btransit\b|\blayover\b|\bstopover\b|トランジット|乗り継ぎ|경유|환승|транзит', re.I)
_TRANSIT_LOCAL_CARD = re.compile(
    r'\b(?:metro|subway|bus|public|city|local|rail|daily|day|24[- ]?hour|48[- ]?hour|72[- ]?hour)\s+transit\s+(?:card|pass|ticket)s?\b'
    r'|\btransit\s+(?:card|pass|ticket)s?\b'
    r'|\b(?:metro|subway|bus|public|city|local|rail)\s+transit\b'
    r'|公交卡|交通卡|地铁卡|一卡通',
    re.I,
)
_STRONG_TRANSIT_BORDER = re.compile(
    r'240|出机场|出关|过境免签|\bleave the airport\b|\bimmigration\b|\bvisa[- ]free\s+transit\b',
    re.I,
)
_TRANSIT_ENTRY = re.compile(
    r'签|入境|出机场|出关|护照|\bvisa|\bimmigration\b|\bleave the airport\b|\b24[- ]?hour|\b240\b'
    r'|\bpassports?\b|パスポート|ビザ|여권|비자|паспорт|виз|passeport|pasaporte',
    re.I,
)
# A card payment brand is not a visa.
_PAYMENT_VISA = re.compile(r'\bVisa\b\s*(?:card|credit|debit|or Mastercard)|\b(?:pay|paying|paid|accept\w*|use|using|with)\b[^.?!]{0,15}\bVisa\b|'
                           r'\bMastercard\b|\bAmex\b', re.I)
_CARD = re.compile(r'入境卡|入境登记卡|\barrival card\b|\bentry card\b|\blanding card\b', re.I)
_PLAN = re.compile(r'规划|行程|攻略|(?:帮|给)(?:我|我们)[^。？?!！]{0,15}(?:安排|路线)|'
                   r'安排[^，,。？?!！]{0,10}[0-9一二三四五六七八九十两]+\s*天|\bitinerar\w*|\bplan\b(?!\s+(?:to|on)\b)|'
                   r'\b(?:make|build|suggest|draft|arrange)\b[^.?!]{0,30}\b\d+[- ]days?\b', re.I)
# A stay length reads as a plan request unless the traveler also says whose passport it is, or asks straight
# out whether a visa is needed (#2581 Part 2: the nationality then comes from earlier messages, or Lio asks for it).
_STAY = re.compile(r'[0-9一二三四五六七八九十两]+\s*天|\b\d+\s*days?\b', re.I)
_VISA_ASKED = re.compile(r'(?:需要|要|用|得|须)办?签证|(?:需|要|用)不(?:需|要|用)办?签证|签证(?:要不要|需不需要|用不用)办?|'
                         r'免签吗|免不免签|(?:能|可以|可不可以|能不能|是否|算不算)免签|'
                         r'\b(?:need|needs|needed|require|requires|required)\b[^.?!]{0,20}\bvisas?\b|'
                         r'\bvisas?\b[^.?!]{0,10}\b(?:needed|required)\b|\bvisa[- ]free\b', re.I)
_PASSPORT_SAID = re.compile(r'护照|国籍|我(?:们)?是[\u4e00-\u9fff]{2,6}人|\b[Pp]assports?\b|\b[Cc]itizens?\b|'
                            r"\b(?:I am|I'm|I’m|[Ww]e are|[Ww]e're|[Ww]e’re)\s+(?:an?\s+)?[A-Z][a-z]+(?:an|ish|ese)\b")

# Demonyms and extra names for the countries in the rules file; the main names come from the file.
_DEMONYMS = {'US': ('American',), 'GB': ('British',), 'CA': ('Canadian',), 'DE': ('German',), 'FR': ('French',),
             'IT': ('Italian',), 'ES': ('Spanish',), 'NL': ('Dutch',), 'AU': ('Australian',),
             'NZ': ('New Zealander', 'New Zealand'), 'JP': ('Japanese',), 'KR': ('Korean', 'South Korean'),
             'SG': ('Singaporean',), 'AD': ('Andorran',), 'AE': ('Emirati',), 'AL': ('Albanian',),
             'AR': ('Argentine', 'Argentinian', 'Argentinean'), 'AT': ('Austrian',), 'BA': ('Bosnian',),
             'BE': ('Belgian',), 'BG': ('Bulgarian',), 'BH': ('Bahraini',), 'BN': ('Bruneian',), 'BR': ('Brazilian',),
             'BY': ('Belarusian',), 'CH': ('Swiss',), 'CL': ('Chilean',), 'CY': ('Cypriot',), 'CZ': ('Czech',),
             'DK': ('Danish', 'Dane'), 'EE': ('Estonian',), 'FI': ('Finnish', 'Finn'), 'GR': ('Greek',),
             'HR': ('Croatian',), 'HU': ('Hungarian',), 'ID': ('Indonesian',), 'IE': ('Irish',),
             'IS': ('Icelandic', 'Icelander'), 'KG': ('Kyrgyz', 'Kyrgyzstani'), 'KW': ('Kuwaiti',),
             'LI': ('Liechtensteiner',), 'LT': ('Lithuanian',), 'LU': ('Luxembourger', 'Luxembourgish'),
             'LV': ('Latvian',), 'MC': ('Monegasque', 'Monacan'), 'ME': ('Montenegrin',),
             'MK': ('Macedonian', 'North Macedonian'), 'MT': ('Maltese',), 'MX': ('Mexican',), 'NO': ('Norwegian',),
             'OM': ('Omani',), 'PE': ('Peruvian',), 'PL': ('Polish', 'Pole'), 'PT': ('Portuguese',), 'QA': ('Qatari',),
             'RO': ('Romanian',), 'RS': ('Serbian',), 'RU': ('Russian',), 'SA': ('Saudi', 'Saudi Arabian'),
             'SE': ('Swedish', 'Swede'), 'SI': ('Slovenian', 'Slovene'), 'SK': ('Slovak', 'Slovakian'),
             'UA': ('Ukrainian',), 'UY': ('Uruguayan',), 'VN': ('Vietnamese',)}
_EXTRA_NAMES = {'US': ('USA', 'US', 'U.S.', 'America', 'United States of America'),
                'GB': ('UK', 'U.K.', 'Britain', 'Great Britain', 'England', 'Scotland', 'Wales', 'Northern Ireland',
                       'Scottish', 'Welsh', 'Northern Irish'),
                'KR': ('Korea', 'Republic of Korea'), 'NL': ('Holland',), 'AE': ('UAE', 'U.A.E.'),
                'BA': ('Bosnia', 'Herzegovina'), 'BN': ('Brunei Darussalam',), 'CZ': ('Czechia',), 'MK': ('Macedonia',),
                'VN': ('Viet Nam',)}
_ZH_EXTRA = {'US': ('美利坚',), 'KR': ('南韩',), 'GB': ('英格兰', '苏格兰', '威尔士', '北爱尔兰'), 'SA': ('沙特',),
             'AE': ('阿拉伯联合酋长国',), 'BA': ('波斯尼亚',), 'CZ': ('捷克共和国',), 'ID': ('印尼',),
             'KG': ('吉尔吉斯',), 'MK': ('马其顿',)}
# Only an explicit nationality statement counts; "Japanese food" or "from the airport" do not.
_NAME_ZH = r'([\u4e00-\u9fff]{2,6}?)'
# Periods belong to initials such as U.S., never to the start of the next sentence.
_WORD_EN = r'(?:[A-Z](?:\.[A-Z])+\.?|[A-Z][A-Za-z]+)'
_NAME_EN = rf'({_WORD_EN}(?: {_WORD_EN}){{0,3}})'
_ZH_TAIL = r'(?=[，,。.!！?？；;\s的]|$)'
# (pattern, accepts a country that is not in the rules file)
_STATEMENTS = (
    (re.compile(r'我(?:们)?(?:是|不是|并非)' + _NAME_ZH + r'人'), True),
    (re.compile(r'持(?:有)?' + _NAME_ZH + r'(?:的)?(?:普通)?护照'), True),
    (re.compile(_NAME_ZH + r'(?:的)?(?:普通)?护照'), True),
    (re.compile(_NAME_ZH + r'国籍'), True),
    # In "Japan or Canada passport" each mentioned issuer must be considered.
    # A visa or ticket before the conjunction is a separate item, not a second passport issuer.
    (re.compile(_NAME_ZH + r'(?<!证)(?<!票)\s*(?:和|或|以及|及|与|、|[/／]|也(?:没(?:有)?|不持(?:有)?))\s*'
                + _NAME_ZH + r'(?:的)?(?:普通)?护照'), True),
    (re.compile(r'\b' + _NAME_EN + r'(?:\s+(?:and|or|nor)\s+|\s*[/／&]\s*)(?:an?\s+)?' + _NAME_EN
                + r'\s+(?:(?:ordinary|regular)\s+)?passports?\b'), True),
    # Within an explicit neither/nor passport declaration, lowercase issuer names are also unambiguous.
    (re.compile(r'\bneither\s+(?:an?\s+)?' + _NAME_EN + r'\s+nor\s+(?:an?\s+)?' + _NAME_EN
                + r'\s+(?:(?:ordinary|regular)\s+)?passports?\b', re.I), True),
    (re.compile(r'\bneither\s+(?:an?\s+)?' + _NAME_EN + r'\s+passports?\s+nor\s+(?:an?\s+)?' + _NAME_EN
                + r'\s+(?:ones?|passports?)\b', re.I), True),
    (re.compile(r'\bpassports?\s*,?\s*(?:but|and)\s+(?:(?:I|we)\s+)?(?:do\s+)?(?:hold|have|own)\s+an?\s+'
                + _NAME_EN + r' one\b'), True),
    (re.compile(r'我(?:们)?是' + r'([\u4e00-\u9fff]{1,3}籍)'), True),
    (re.compile(r'国籍(?:是|为|[:：])\s*([\u4e00-\u9fff]{2,6})' + _ZH_TAIL), True),
    (re.compile(r'我(?:们)?来自([\u4e00-\u9fff]{2,6})' + _ZH_TAIL), True),
    # "I'm Tom" is not a nationality: a bare "I am X" only counts for a known demonym or name.
    (re.compile(r"\b(?:I am|I'm|I’m|[Ww]e are|[Ww]e're|[Ww]e’re)\s+(?:not\s+)?(?:an?\s+)?" + _NAME_EN + r'(?=$|[\s,.;!?])'), False),
    (re.compile(r'\b' + _NAME_EN + r'\s+(?:(?:ordinary|regular)\s+)?(?:passport|citizen|national)s?\b'), True),
    (re.compile(r"\b(?:I am|I'm|I’m|[Ww]e are|[Ww]e're|[Ww]e’re|I come|[Ww]e come)\s+from\s+(?:the\s+)?" + _NAME_EN + r'(?=$|[\s,.;!?])'), True),
    (re.compile(r'\bcitizens? of\s+(?:the\s+)?' + _NAME_EN + r'(?=$|[\s,.;!?])'), True),
    (re.compile(r"\bpassport (?:is(?: not)?|isn['’]t)\s+(?:an?\s+)?" + _NAME_EN + r'(?=$|[\s,.;!?])'), True),
)
# #2581: a third-person nationality ("智利人旅游12天要签证吗", "Do Chileans need a visa?") is the traveler's only when
# the same message is the visa question and says nothing in the first person, and only for the current message: it
# is never kept for a later turn (#2724 review: "美国人说中国很安全，我要签证吗", "Do Americans need to tip?" first).
# Chinese takes the full name of a country in the rules file at the start of a clause; English only need/require.
_THIRD_PERSON = (
    # The visa question follows in the same clause with no other subject in between: not "日本人的老婆…",
    # "美国人开的旅行社说…", "德国人导游问…", "日本人都说…", "智利人和日本人…" (#2724 review 3).
    (re.compile(r'(?:^|(?<=[，,。.!！?？；;\s]))' + _NAME_ZH + r'人(?![员民们口气家士])'
                r'(?=[^，,。.!！?？；;、的说讲告开都导问朋友老妻夫孩家同和与及跟]{0,14}(?:签证|免签))'), 'zh'),
    (re.compile(r'\b(?:Do|Does|Can|Are|Must|Should|Would|Will)\s+' + _NAME_EN
                + r'\s+(?:need|require|have to|qualify for)\b'), 'en'),
)
_FIRST_PERSON = re.compile(r'我|咱|\b(?:I|me|my|we|us|our)\b|\bI[\'’]', re.I)
_PLACE_WORDS = frozenset(('Airport', 'Station', 'Hotel', 'Street', 'Road', 'District', 'City', 'Province', 'Hostel',
                          'Terminal', 'Beijing', 'Shanghai', 'Chengdu', 'Guangzhou', 'Shenzhen', 'Hangzhou', "Xi'an",
                          'Hong', 'Kong', 'Macau', 'Taiwan', 'Pudong', 'Hongqiao', 'Daxing', 'Capital'))
_ZH_NOT_COUNTRY = re.compile(r'中国|个|地|城|本|次|的|游|客|生|人|外|家|们|这|那|一|两|普通|自己|学|老|朋友|有效|过期|新|旧|护照|证件|籍|华|侨|裔|拿|持|用|张|本人|和|双|重|多')
# 美籍华人 is a US national: X籍 takes the one- or two-character country abbreviation.
_ZH_ABBREVIATION = {'美': 'US', '英': 'GB', '加': 'CA', '德': 'DE', '法': 'FR', '意': 'IT', '西': 'ES', '荷': 'NL',
                    '澳': 'AU', '新西兰': 'NZ', '日': 'JP', '韩': 'KR', '新加坡': 'SG', '新': 'SG'}
_EN_WORDS = frozenset(('Chinese', 'China', 'Going', 'Planning', 'Travelling', 'Traveling', 'Visiting', 'Not',
                       'Here', 'Lio', 'Hello', 'Hi', 'Sorry', 'Ok', 'OK', 'Thanks', 'Ready', 'Back', 'New', 'Just',
                       'Also', 'Still', 'Staying', 'Arriving', 'Leaving', 'Flying', 'The', 'My', 'Our'))
_ZH_NEGATIVE_OWNERSHIP = r'(?:没(?:有)?|(?:从)?未(?:曾)?|不(?:再)?)(?:持有|拥有|拿到|取得|领取|申领|办理|申请|使用|持|拿|带|有|办|领|用)'
_NEGATED = re.compile(_ZH_NEGATIVE_OWNERSHIP + r"|不是|并非|没有|并无|"
                      r"\b(?:not|no|never|without)\b|\b(?:do|does|did|is|are|was|were|have|has|had)n['’]t\b", re.I)
_CONTRAST = re.compile(r'\b(?:but|whereas|however)\b|\band\s+(?=(?:(?:I|we)\s+)?(?:have|hold|own|carry|use)\b)|'
                       r'但(?:是)?|而是|不过|(?:并且|而且)(?=我)|(?:而|只)(?=有|持|拿|用)', re.I)
# Neither/nor scopes over its noun phrase, not a later passport mentioned alongside a denied visa.
_NEGATIVE_DETERMINER = re.compile(r'\b(?:neither|nor)\s+(?:(?:an?|the)\s+)?$', re.I)
# A topicalized passport takes a negative ownership predicate, optionally modified by time/aspect.
# The boundary keeps “没有过期” and “I don't have a visa” from denying ownership.
_ZH_POST_SUBJECT = r'(?:(?:我(?:们)?|本人|这次|本次|这回|这一次|这趟|目前|现在|已经|早就|其实|确实|真的|根本|压根|一直|从来|可|就|也|还|都|并)\s*)*'
_ZH_NOT_MINE = r'(?:(?:不(?:是|属于)|并非)(?:我(?:们)?|本人)(?:自己|本人)?(?:持有)?(?:的)?|不在我(?:们)?名下)'
_DENIED_AFTER = re.compile(r"\s*(?:[，,]\s*)?(?:" + _ZH_POST_SUBJECT + r"(?:" + _ZH_NEGATIVE_OWNERSHIP
                           + r"|没(?:有)?|并无|" + _ZH_NOT_MINE + r")(?:过)?[了的呢啊呀啦嘛吧]*"
                           r"(?=\s*(?:$|[，,。.!！?？;；]|但|而是))|"
                           r"(?:is not|isn['’]t|is no longer) (?:mine|ours|(?:my|our) passport|the one (?:I|we) (?:have|hold|own))\b|"
                           r"(?:does not|doesn['’]t) belong to (?:me|us)\b|"
                           r"(?:I|we) (?:do not|don['’]t|no longer|never) (?:have|hold|own)"
                           r"(?: (?:one|it))?(?: (?:anymore|any longer|any more|now|either|for this trip|this time|"
                           r"at the moment))*(?=$|[,.!?;]|\s+(?:but|and)\b))", re.I)
# Capitalised sentence words that run into a name: "Do Chilean citizens", "With Japanese passport".
_LEAD_WORDS = frozenset(('Do', 'Does', 'Did', 'Are', 'Is', 'Am', 'Can', 'Could', 'Will', 'Would', 'Should', 'Shall', 'May',
                         'Might', 'Must', 'Have', 'Has', 'Had', 'For', 'With', 'On', 'Using', 'Use', 'As', 'If', 'When',
                         'Since', 'Because', 'And', 'But', 'So', 'Also', 'Just', 'Only', 'Both', 'All', 'Any', 'Most',
                         'Some', 'What', 'Which', 'Why', 'How', 'Where', 'Hi', 'Hello', 'Hey', 'Ok', 'OK', 'Please',
                         'The', 'A', 'An', 'My', 'Our', 'Your', 'This', 'That', 'Holding', 'Hold', 'Carrying', 'Got',
                         'Traveling', 'Travelling', 'Visiting', 'Arriving', 'Entering', 'Flying', 'Bring', 'Show',
                         'Need', 'Take', 'Check', 'Scan', 'Renew', 'Valid', 'Ordinary', 'Regular', 'Original',
                         'Foreign', 'Dear', 'We', 'You', 'Neither', 'Nor'))
# Passports that only look like a listed country's: American Samoa, British Virgin Islands, British National (Overseas).
_NOT_THE_COUNTRY = frozenset(('Samoa', 'Virgin', 'Island', 'Islands', 'Overseas'))
# Passports not in the rules file that count when a message gives nothing but the country.
_UNLISTED = frozenset(('印度', '泰国', '马来西亚', '菲律宾', '巴基斯坦', '哥伦比亚', '以色列', '土耳其', '南非', '埃及',
                       '尼日利亚', '哈萨克斯坦', '蒙古', '缅甸', '柬埔寨', '尼泊尔', '孟加拉国', '斯里兰卡', '伊朗', '摩洛哥',
                       'india', 'indian', 'thailand', 'thai', 'malaysia', 'malaysian', 'philippines', 'filipino',
                       'pakistan', 'pakistani', 'colombia', 'colombian', 'israel', 'israeli', 'turkey', 'turkish',
                       'south africa', 'south african', 'egypt', 'egyptian', 'nigeria', 'nigerian', 'kazakhstan',
                       'mongolia', 'myanmar', 'cambodia', 'cambodian', 'nepal', 'nepali', 'bangladesh', 'sri lanka',
                       'iran', 'iranian', 'morocco', 'moroccan'))
# Somebody else's nationality never stands in for the traveler's own.
_OTHER_PERSON = re.compile(r'朋友|同事|同伴|家人|妻子|老婆|丈夫|老公|太太|先生|孩子|儿子|女儿|父母|爸爸|妈妈|父亲|母亲|他们|她们|他|她|'
                           r'\b(?:my|our) (?:friend|wife|husband|partner|colleague|son|daughter|sister|brother|child|children|kids?|parents?|'
                           r'mother|father|mum|mom|dad|family|boyfriend|girlfriend|companion)s?\b|\b(?:he|she|they|his|her|their)\b', re.I)


def entry_rules_enabled():
    """Server switch; off unless explicitly set to 1."""
    value = os.environ.get('CJ_LIO_ENTRY_RULES', '0')
    if value not in ('0', '1'):
        raise ValueError('explicit entry rules switch value required')
    return value == '1'


@dataclass(frozen=True)
class EntryReply:
    text: str
    citations: tuple  # (key, title, url)


def entry_question(text):
    """'card', 'visa' or None. A plan request goes to the planning path."""
    if _PLAN.search(text) or (_STAY.search(text) and not _VISA_ASKED.search(text) and not _PASSPORT_SAID.search(text)
                              and not _nationality_said(text)):
        return None
    if _CARD.search(text):
        return 'card'
    if _PAYMENT_VISA.search(text) and not re.search(r'签证|免签|visa[- ]free|\bvisas\b|\btourist visa\b|\bvisa (?:on arrival|application|requirement)', text, re.I):
        return None
    if _VISA.search(text):
        return 'visa'
    if _TRANSIT.search(text) and _TRANSIT_ENTRY.search(text) and (
        not _TRANSIT_LOCAL_CARD.search(text) or _STRONG_TRANSIT_BORDER.search(text)
    ):
        return 'visa'
    return None


def _nationality_said(text):
    """#2581: the message itself says the traveler's nationality ("我来自智利", "智利人", "I am from Japan")."""
    if not (_VISA.search(text) or _TRANSIT.search(text)):
        return False
    try:
        return stated_nationality([text], load_rules()) is not None
    except FactFailure:
        return False


def _lookup(rules):
    names = {}
    for country in rules['countries']:
        code = country['code']
        for name in (country['name']['zh'], *_ZH_EXTRA.get(code, ())):
            names[name] = code
        for name in (country['name']['en'], *_EXTRA_NAMES.get(code, ()), *_DEMONYMS.get(code, ())):
            names[name.casefold()] = code
    return names


_CLAUSE_BREAK = re.compile(r'[，,。!！?？;；\n]|(?<!\b[A-Za-z])\.')


def _clause_before(text, start):
    # The dots in U.S. and U.K. belong to the issuer, including within a coordinated denial.
    return _CLAUSE_BREAK.split(text[:start])[-1]


def _clause_negated(text, match, names):
    before = _clause_before(text, match.start(1))
    name = match.group(1)
    prefix = _CONTRAST.split(before + name)[-1]
    # 没 can stand directly before an issuer (我没美国护照). A different object, e.g. 没签证, is unrelated.
    _, bare_no, issuer = prefix.rpartition('没')
    return (_NEGATED.search(prefix) is not None or _NEGATIVE_DETERMINER.search(before) is not None
            or match.group().casefold().startswith(('neither ', 'nor '))
            or (bare_no == '没' and (issuer in names or issuer in _UNLISTED))
            or _DENIED_AFTER.match(text, match.end()) is not None)


# "passport from X", "passport issued by X" and, after a passport was mentioned, "one from X" / "nor from X".
_FROM = (r'(?i:\b(?:passports?(?:\s+(?:is|was))?(?:\s+(?:not|no\s+longer))?|(?P<again>ones?|nor))'
         r'\s+(?:from|issued\s+by)\s+(?:the\s+)?)')


# Other states and territories that may follow "from"; with the rules file and _UNLISTED these are the only issuers there.
_OTHER_STATES = tuple(name.casefold() for name in (
    'Afghanistan|Algeria|Angola|Antigua and Barbuda|Armenia|Azerbaijan|Bahamas|Barbados|Belize|Benin|Bhutan|Bolivia|'
    'Botswana|Burkina Faso|Burundi|Cabo Verde|Cape Verde|Cameroon|Central African Republic|Chad|Comoros|Congo|Costa Rica|'
    'Cuba|Djibouti|Dominica|Dominican Republic|Ecuador|El Salvador|Equatorial Guinea|Eritrea|Eswatini|Ethiopia|Fiji|Gabon|'
    'Gambia|Georgia|Ghana|Grenada|Guatemala|Guinea|Guinea-Bissau|Guyana|Haiti|Honduras|Iraq|Ivory Coast|Jamaica|Jordan|'
    'Kenya|Kiribati|North Korea|Laos|Lebanon|Lesotho|Liberia|Libya|Madagascar|Malawi|Maldives|Mali|Marshall Islands|'
    'Mauritania|Mauritius|Micronesia|Moldova|Mozambique|Namibia|Nauru|Nicaragua|Niger|Palau|Palestine|Panama|'
    'Papua New Guinea|Paraguay|Rwanda|Saint Kitts and Nevis|Saint Lucia|Saint Vincent and the Grenadines|Samoa|'
    'San Marino|Sao Tome and Principe|Senegal|Seychelles|Sierra Leone|Solomon Islands|Somalia|South Sudan|Sudan|Suriname|'
    'Syria|Tajikistan|Tanzania|Timor-Leste|Togo|Tonga|Trinidad and Tobago|Tunisia|Turkmenistan|Tuvalu|Uganda|Uzbekistan|'
    'Vanuatu|Venezuela|Yemen|Zambia|Zimbabwe|British Virgin Islands|American Samoa|'
    # #2581 (#2604 review): names that were not recognised when the traveler corrected an earlier passport.
    'Kosovo|Democratic Republic of the Congo|DR Congo|Republic of the Congo|Burma').split('|'))
# #2581: other states in Chinese, for a bare reply to "你持哪国护照？" (肯尼亚). Not in the rules file or _UNLISTED.
_ZH_OTHER_STATES = frozenset((
    '阿富汗', '阿尔及利亚', '安哥拉', '亚美尼亚', '阿塞拜疆', '巴哈马', '巴巴多斯', '伯利兹', '贝宁', '不丹', '玻利维亚',
    '博茨瓦纳', '布基纳法索', '布隆迪', '佛得角', '喀麦隆', '中非', '乍得', '科摩罗', '刚果', '刚果（金）', '刚果（布）',
    '刚果民主共和国', '哥斯达黎加', '古巴', '吉布提', '多米尼克', '多米尼加', '厄瓜多尔', '萨尔瓦多', '赤道几内亚',
    '厄立特里亚', '斯威士兰', '埃塞俄比亚', '斐济', '加蓬', '冈比亚', '格鲁吉亚', '加纳', '格林纳达', '危地马拉', '几内亚',
    '几内亚比绍', '圭亚那', '海地', '洪都拉斯', '伊拉克', '科特迪瓦', '牙买加', '约旦', '肯尼亚', '基里巴斯', '朝鲜', '老挝',
    '黎巴嫩', '莱索托', '利比里亚', '利比亚', '马达加斯加', '马拉维', '马尔代夫', '马里', '马绍尔群岛', '毛里塔尼亚',
    '毛里求斯', '密克罗尼西亚', '摩尔多瓦', '莫桑比克', '纳米比亚', '瑙鲁', '尼加拉瓜', '尼日尔', '帕劳', '巴勒斯坦',
    '巴拿马', '巴布亚新几内亚', '巴拉圭', '卢旺达', '萨摩亚', '圣马力诺', '塞内加尔', '塞舌尔', '塞拉利昂', '所罗门群岛',
    '索马里', '南苏丹', '苏丹', '苏里南', '叙利亚', '塔吉克斯坦', '坦桑尼亚', '东帝汶', '多哥', '汤加', '特立尼达和多巴哥',
    '突尼斯', '土库曼斯坦', '图瓦卢', '乌干达', '乌兹别克斯坦', '瓦努阿图', '委内瑞拉', '也门', '赞比亚', '津巴布韦',
    '科索沃', '缅甸'))
# "from the Japanese Embassy" or "from Japan Post" is where a passport is collected, not who issued it: a known name
# followed by such a word, or by any other capitalised word, is not an issuer.
_NOT_AN_ISSUER = (r'(?!\s+(?i:embassy|consulate|post|visa|office|airport|counter|desk|cent(?:er|re)|mission'
                  # #2581 (#2604 review): "from the Korean travel agency", "the Japanese school", "the German receptionist".
                  r'|travel|agency|agent|school|university|college|company|firm|hotel|airline|bank|receptionist|friend'
                  r'|colleague|teacher|shop|store|courier|service|staff|guide|host|landlord)\b)'
                  r'(?!\s+(?!(?:I|And|Or|But|Nor|So|For|Now|Anymore|Either|Do|Does|Can|Will|Is|What|How|Government|'
                  r'Department|Ministry|Passport)\b)[A-Z])')


@functools.lru_cache(maxsize=4)
def _issued(vocabulary):
    """The issuer after "from" is a known country name, so words such as "anymore" or "for this trip" never join it,
    and a city, an authority or any other word there is not a country."""
    known = '|'.join(re.escape(name) for name in sorted(vocabulary, key=len, reverse=True) if name != 'us')
    return re.compile(_FROM + r'(?P<name>(?i:' + known + r')|US)(?![A-Za-z])' + _NOT_AN_ISSUER)


def _issued_statements(text, names):
    """(match, name, denied) for every issuer named after "from" or "issued by"."""
    vocabulary = frozenset(name for name in (*names, *_UNLISTED, *_OTHER_STATES) if name.isascii())
    for match in _issued(vocabulary).finditer(text):
        if match.group('again') and 'passport' not in text[:match.start()].casefold():
            continue
        before = _CONTRAST.split(text[:match.start('name')])[-1]
        before = _CLAUSE_BREAK.split(before)[-1]
        denied = (_NEGATED.search(before) is not None or re.search(r'\b(?:neither|nor)\b', before, re.I) is not None
                  or _DENIED_AFTER.match(text, match.end()) is not None)
        yield match, match.group('name'), denied


def _someone_else(text, start, end):
    """The statement is about another person (a friend's or a spouse's passport)."""
    clause_end = min([position for position in (text.find(mark, end) for mark in '，,。.!！?？;；\n') if position >= 0]
                     or [len(text)])
    after = re.split(r'\s(?:and|but|while|whereas)\s|和|而|但', text[end:clause_end], maxsplit=1, flags=re.I)[0]
    # 马耳他 (Malta) ends with the character for "he"; the country name is not another person.
    return _OTHER_PERSON.search((_clause_before(text, start) + text[start:end] + after).replace('马耳他', '')) is not None


def _classify(name, names, *, coordinated=False):
    """('rules', code), ('other', name) or None for a captured nationality name."""
    if name in names:
        return 'rules', names[name]
    if name.casefold() in names:
        return 'rules', names[name.casefold()]
    if name.casefold() in _OTHER_STATES:
        return 'other', name           # #2581: "Papua New Guinea", "Democratic Republic of the Congo" ('New', 'The')
    if re.fullmatch(r'[\u4e00-\u9fff]+', name):
        # #2581: "我要去日本大使馆取护照" names where the passport is collected, not who issued it.
        if re.search(r'使馆|领馆|领事|大使|旅行社|学校|公司|中心|机构|酒店|那里|那儿|这里', name):
            return None
        if '籍' in name:
            prefix = name.split('籍')[0]
            return ('rules', _ZH_ABBREVIATION[prefix]) if prefix in _ZH_ABBREVIATION else None
        for known, code in sorted(names.items(), key=lambda row: -len(row[0])):
            if len(known) >= 2 and re.fullmatch(r'[\u4e00-\u9fff]+', known) and (name.startswith(known) or name.endswith(known)):
                return 'rules', code
        return None if _ZH_NOT_COUNTRY.search(name) else ('other', name)
    words = name.rstrip('.').split()
    while words and words[0] in _LEAD_WORDS:
        words = words[1:]
    name = ' '.join(words)
    if name.casefold() in names:
        return 'rules', names[name.casefold()]
    if not words or any(word in _EN_WORDS or word in _PLACE_WORDS for word in words):
        return None
    if _NOT_THE_COUNTRY.intersection(words):
        return 'other', name
    if not coordinated:
        # #2581: a word in front that is not in the lead list ("Under Japanese passport", "Tourist Japanese citizens"):
        # the longest known name at the end.
        for start in range(1, len(words)):
            suffix = ' '.join(words[start:])
            if suffix.casefold() in names:
                return 'rules', names[suffix.casefold()]
    if len(words) == 1 and words[0].endswith('s') and words[0][:-1].casefold() in names:
        return 'rules', names[words[0][:-1].casefold()]
    # In a list, “US visa nor a Japanese passport” denies a visa, not a US passport.
    # Only a complete issuer name shares the passport noun at the end of the list.
    if not coordinated:
        for size in range(len(words), 0, -1):
            prefix = ' '.join(words[:size])
            if prefix.casefold() in names:
                return 'rules', names[prefix.casefold()]
    return 'other', name


def stated_nationality(texts, rules):
    """The last nationality the traveler stated: ('rules', code), ('other', name) or None."""
    latest = None
    names = _lookup(rules)
    previous = ''
    for text in texts:
        responds_to_visa = latest is None and entry_question(previous) == 'visa'
        previous = text
        if responds_to_visa:
            selected = nationality_reply(text, rules)
            if selected is not None:
                latest = selected
                continue
        affirmed, denied = set(), set()
        for pattern, other in _STATEMENTS:
            for match in pattern.finditer(text):
                if _someone_else(text, match.start(), match.end()):
                    continue
                statements = denied if _clause_negated(text, match, names) else affirmed
                issuers = match.groups()
                for name in issuers:
                    value = _classify(name.strip(), names, coordinated=len(issuers) > 1)
                    if value is not None and (other or value[0] == 'rules'):
                        statements.add(value)
        for match, name, negative in _issued_statements(text, names):
            if _someone_else(text, match.start(), match.end()):
                continue
            value = _classify(name.strip(), names)
            if value is not None:
                (denied if negative else affirmed).add(value)
        if affirmed:
            latest = next(iter(affirmed)) if len(affirmed) == 1 and affirmed.isdisjoint(denied) else None
        elif latest in denied:
            latest = None
    if texts:
        third = _third_person(texts[-1], rules, names)
        if third is not None and not _stated_in_first_person(texts[-1], names):
            return third
    return latest


def _third_person(text, rules, names):
    """#2581: the nationality of "智利人…要签证吗" / "Do Chileans need a visa?" when that is the whole visa question."""
    if _FIRST_PERSON.search(text) or not (_VISA.search(text) or _TRANSIT.search(text)):
        return None
    zh = {country['name']['zh']: country['code'] for country in rules['countries']}
    found = set()
    for pattern, kind in _THIRD_PERSON:
        for match in pattern.finditer(text):
            name = match.group(1).strip()
            if kind == 'zh':
                if name in zh:
                    found.add(('rules', zh[name]))
            else:
                value = _classify(name, names)
                if value is not None and value[0] == 'rules':
                    found.add(value)
    return next(iter(found)) if len(found) == 1 else None


def _stated_in_first_person(text, names):
    return any(_classify(name.strip(), names) is not None
               for pattern, _ in _STATEMENTS for match in pattern.finditer(text) for name in match.groups())


_REPLY_PREFIX = re.compile(r"^(?:我(?:们)?(?:这次|本次)?(?:是|持有|持|用|拿的是|拿|来自)?\s*|来自\s*|"
                           r"(?:I am|I['’]m|I hold|I have|We are|We['’]re|(?:I|we)(?:['’]ll| will) use)"
                           r"\s+(?:from\s+)?(?:(?:an?|the)\s+)?|an?\s+|from\s+(?:the\s+)?)", re.I)
_REPLY_SUFFIX = re.compile(r'(?:的)?(?:普通)?(?:人|护照|国籍)$|(?:\s+(?:ordinary|regular))?\s+(?:passport|citizen|national)s?$', re.I)
_ASK_EMBASSY = {'zh': '请向中国驻该国使领馆确认，或拨打国家移民管理局热线 12367。',
                'en': 'Please confirm with the Chinese embassy or consulate in that country, or call the National '
                      'Immigration Administration hotline 12367.'}


def nationality_reply(text, rules):
    """The nationality when the whole message is only that, such as 美国, 我持美国护照 or "American"."""
    value = re.sub(r'[\s。.!！]+$', '', text.strip())
    value = _REPLY_SUFFIX.sub('', _REPLY_PREFIX.sub('', value)).strip()
    names = _lookup(rules)
    if value in names:
        return 'rules', names[value]
    if value.casefold() in names:
        return 'rules', names[value.casefold()]
    if value.endswith('s') and value[:-1].casefold() in names:
        return 'rules', names[value[:-1].casefold()]
    if value.casefold() in _UNLISTED or value.casefold() in _OTHER_STATES or value in _ZH_OTHER_STATES:
        return 'other', value
    return None


def entry_turn(question, prior_texts, locale, today, rules=None):
    """entry_reply for this message, or for the previous visa question when this one only gives a nationality."""
    if entry_question(question) is not None:
        return entry_reply(question, prior_texts, locale, today, rules)
    rules = load_rules() if rules is None else rules
    if not prior_texts or entry_question(prior_texts[-1]) != 'visa':
        return None
    nationality = nationality_reply(question, rules)
    if nationality is None:
        return None
    # After an already-answered question a bare country may be a destination. An explicit
    # passport statement can still correct it; a bare choice only fills a missing issuer.
    if stated_nationality([question], rules) is None and stated_nationality(prior_texts, rules) is not None:
        return None
    return entry_reply(prior_texts[-1], prior_texts[:-1], locale, today, rules, selected_passport=nationality)


def _active(policy, today):
    start = policy['valid_from']
    end = policy['valid_until']
    return (start is None or date.fromisoformat(start) <= today) and (end is None or today <= date.fromisoformat(end))


def _sources(rows, locale, prefix):
    return tuple((f'{prefix}:{index}', row['publisher'][locale], row['url']) for index, row in enumerate(rows))


def _policy_sources(policy, country, locale, today):
    """Label the two checks where the selected country and policy are still known.
    Neither is the page's publication date or a live observation timestamp.
    """
    rows = _sources(policy['sources'], locale, 'entry-' + policy['id'])
    listed, checked = country.get('checked_at'), policy.get('checked_at')
    for value in (listed, checked):
        try:
            day = date.fromisoformat(value)
        except (TypeError, ValueError):
            return rows
        if day.isoformat() != value or day > today:
            return rows
    if locale == 'zh':
        suffix = (f'（国别名单与政策已于 {listed} 核对）' if listed == checked else
                  f'（国别名单已于 {listed} 核对，政策已于 {checked} 核对）')
    else:
        suffix = (f' (country list and policy checked {listed})' if listed == checked else
                  f' (country list checked {listed}, policy checked {checked})')
    return tuple((key, title + suffix if title and url else title, url)
                 for key, title, url in rows)


def _official(rules, locale, lead):
    names = '、'.join(row['publisher']['zh'] for row in rules['official_fallback']) if locale == 'zh' else \
        ', '.join(row['publisher']['en'] for row in rules['official_fallback'])
    text = lead + ('请以官方为准：' + names + '。' if locale == 'zh' else ' Please check the official sources: ' + names + '.')
    return EntryReply(text, _sources(rules['official_fallback'], locale, 'entry-official'))


def entry_reply(question, prior_texts, locale, today, rules=None, *, selected_passport=None):
    """The code answer for an entry question, or None when it is not one."""
    kind = entry_question(question)
    if kind is None:
        return None
    rules = load_rules() if rules is None else rules
    if today >= review_due(rules):
        lead = ('入境政策可能已经更新，我这里的资料过了复核期，先不下结论。' if locale == 'zh'
                else 'Entry rules may have changed and my copy is past its review date, so I will not draw a conclusion.')
        return _official(rules, locale, lead)
    if kind == 'card':
        card = rules['arrival_card']
        tail = (f'（核对日 {card["checked_at"]}，以官方为准）' if locale == 'zh'
                else f' (checked {card["checked_at"]}; the official channel decides.)')
        return EntryReply(card['summary'][locale] + tail, _sources(card['sources'], locale, 'entry-card'))
    nationality = selected_passport or stated_nationality((*prior_texts, question), rules)
    if nationality is None:
        return EntryReply('入境免签和过境政策按护照国家不同。你持哪国护照？' if locale == 'zh' else
                          'Visa-free entry and transit rules depend on your passport. Which country issued your passport?', ())
    source, value = nationality
    if source == 'other':
        lead = (f'我手头的名单没有覆盖这个国家（{value}），所以不下结论。' + _ASK_EMBASSY['zh'] if locale == 'zh'
                else f'The list I have does not cover your passport ({value}), so I will not draw a conclusion. '
                     + _ASK_EMBASSY['en'])
        return _official(rules, locale, lead)
    country = next(row for row in rules['countries'] if row['code'] == value)
    policies = {row['id']: row for row in rules['policies']}
    active = [policies[key] for key in country['policies'] if key in policies and _active(policies[key], today)]
    transit_first = re.search(r'过境|转机|\btransit\b|\blayover\b', question, re.I) is not None
    active.sort(key=lambda row: (row['kind'] != 'transit') if transit_first else (row['kind'] == 'transit'))
    name = country['name'][locale]
    article = 'the ' if locale == 'en' and name in ('United States', 'United Kingdom', 'Netherlands',
                                                    'United Arab Emirates', 'Czech Republic') else ''
    parts = [(f'持{name}普通护照：' if locale == 'zh' else f'With an ordinary passport issued by {article}{name}:')]
    citations = []
    for policy in active:
        parts.append(policy['summary'][locale] + ('' if locale == 'zh' else ' ') + policy['not_covered'][locale])
        citations += _policy_sources(policy, country, locale, today)
    if not active or country['otherwise'] == 'check_official':
        if active and all(row['kind'] == 'transit' for row in active):
            parts.append(('上面是过境政策，只适用于经中国前往第三国或地区，不能用来判断单纯来华旅游要不要签证。'
                          if locale == 'zh' else
                          'The above is a transit rule for travellers going on to a third country or region. It does not '
                          'tell whether a visit to China alone needs a visa. ') + _ASK_EMBASSY[locale])
        else:
            parts.append('其他情况请以官方为准。' if locale == 'zh' else 'For anything else, check the official sources.')
        citations += _sources(rules['official_fallback'], locale, 'entry-official')
    elif country['otherwise'] == 'visa_required':
        parts.append('不符合以上条件的，需要在出发前办好签证。' if locale == 'zh'
                     else 'If none of these apply, get a visa before you travel.')
    parts.append(f'（核对日 {country["checked_at"]}，个人是否适用以官方为准）' if locale == 'zh'
                 else f'(Checked {country["checked_at"]}; whether it applies to you is decided by the official sources.)')
    return EntryReply('\n\n'.join(parts), tuple(citations))
