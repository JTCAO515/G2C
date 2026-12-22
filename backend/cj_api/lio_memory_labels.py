"""Label guard for memory candidates (R-1b #2666, plan section 4 and 5 step 5). Pure functions: no wire, no store, no model.

Nothing calls this module yet. The model proposes candidates (text, quote, kind); this module decides what the program
believes, with the conservative rules of the plan, and says which road a candidate takes. Wiring (the extraction call,
the cards, the writes into the ADR-0015 columns) belongs to the R-1b PRs that follow the 0071 migration, behind
CJ_LIO_MEMORY_MODEL_V3.

Rules, all read from the half sentence the candidate quotes and never from the whole message ("我们今天到的北京，孩子怕高":
"今天" belongs to arriving, not to the fear):
- duration (general preference): a day cue (今天, 今晚, tonight, today ...) gives `day`; a long-term cue (一直, 以后都, always,
  never ...) or a quote that starts with 记住 / remember gives `long_term`; "这次" and "this trip" are the journey, not the
  day. Both kinds of cue, or none: `journey`. The model's own opinion is not consulted.
- duration (private): never decided from words. Not yet confirmed on the card: `day` (valid today only); confirmed with
  "记着，到这趟结束": `journey`. A long-term cue on a private candidate does not lengthen it; `always_notice` says the
  traveller is told "this kind of information is kept for this trip, and asked again next time".
- owner: `self` only when the half sentence speaks of the traveller alone and of nobody else; one companion relation
  word gives `companion:<relation>` (the relation list of ADR-0015); a plural or shared cue, any mix, or nothing at all
  gives `party` (everyone), the safest value for a safety need.
- provenance: only a quote found in the traveller's turn is `stated`. A model inference is never stored as stated; a private
  inference is dropped (the plan: no inference about private information).
- private: the word lists (`lio_memory_private`) and the model's own flag, either one is enough. Private candidates never
  keep their words: `need` names the catalogue need and nothing else.

The roads (`route`): `drop` (quote not in the turn, empty, or a private inference), `refuse_identifier` (an id, passport,
phone or card number: not stored, the traveller is told), `record` (general, stated: store and tell), `ask_inference`
(general inference: ask first), `confirm_card` (private with a clear need), `reason_card` (private but only the reason
was said: ask what the plan should respect).
"""
from dataclasses import dataclass, field
import re
import unicodedata

from .lio_memory_private import _EN_PLACES, _ZH_PLACES, private_categories
from .lio_memory_quote import has_identifier, verified
from .text_numbers import _FILLERS, _INVISIBLE

DAY, JOURNEY, LONG_TERM = 'day', 'journey', 'long_term'
SELF, PARTY = 'self', 'party'
RELATIONS = ('spouse', 'partner', 'child', 'parent', 'grandparent', 'sibling', 'friend', 'colleague', 'other')
KINDS = ('preference', 'fact', 'experience', 'inference')

_DAY = re.compile(r"今天|今晚|今夜|今早|今日|今儿|当天|当晚|tonight|\btoday\b|this (?:evening|morning|afternoon)|just for (?:now|today)|只限今",
                  re.IGNORECASE)
# 一直 ... always: "never mind" and "not always" say nothing about the long term.
_LONG = re.compile(r"一直|从来|永远|以后都|以后也|每次都|总是|始终|\balways\b|\bnever\b(?! mind)|\bevery time\b|\bfrom now on\b|"
                   r"\bforever\b|\bin general\b", re.IGNORECASE)
# Experience and non-preference uses are not a standing preference: "never had Peking duck", "从来没吃过", "一直逛到晚上".
_NOT_LONG = re.compile(r"not always|不是一直|不总是|never mind|never (?:been|tried|had|eaten|seen|visited|done|used|heard|tasted)|"
                       r"从来(?:没|不曾)|一直(?:逛|玩|到|走|待)", re.IGNORECASE)
_REMEMBER_FIRST = re.compile(r"^\s*(?:请|麻烦)?(?:记住|记一下|please remember|remember(?: that)?(?! to\b))", re.IGNORECASE)
# Someone else's opinion is not the traveller's statement: it goes down the inference road.
_HEARSAY = re.compile(r"(?:朋友|同事|老板|司机|别人|网友)(?:们)?(?:说|建议|推荐)|听说|据说|"
                      r"\b(?:friends?|someone|they|he|she|people|locals?|guides?) (?:said|says|told|say|recommend\w*)\b|\bi (?:heard|was told)\b|\btold me\b",
                      re.IGNORECASE)

_RELATIONS = (
    ('spouse', r"老婆|老公|丈夫|妻子|太太|先生|爱人|\b(?:wife|husband|spouse)\b"),
    ('partner', r"男朋友|女朋友|男友|女友|对象|情侣|\b(?:girlfriend|boyfriend|partner|fianc[eé]e?)\b"),
    ('child', r"孩子|小孩|儿子|女儿|宝宝|娃|小朋友|(?<![0-9])(?:[0-9]|1[0-7]) ?岁(?!以)|\b(?:kids?|child(?:ren)?|son|daughter|baby|toddler|little one|(?:[0-9]|1[0-7]) ?yo|(?:[0-9]|1[0-7])[- ]year[- ]old)\b"),
    ('grandparent', r"爷爷|奶奶|外公|外婆|姥姥|姥爷|\bgrand(?:ma|pa|mother|father|parents)\b"),
    ('parent', r"爸爸|妈妈|爸|妈(?!祖)|父母|爸妈|公婆|岳父|岳母|老人|\b(?:mum|mom|mother|dad|father|parents|in-laws)\b"),
    ('sibling', r"哥哥|姐姐|弟弟|妹妹|兄弟|姐妹|\b(?:brother|sister|siblings?)\b"),
    ('friend', r"朋友|闺蜜|室友|\bfriends?\b"),
    ('colleague', r"同事|\bcolleagues?\b"),
    ('other', r"同伴|搭档|领导|老板|导游|\b(?:boss|buddy|companion|guide|manager)\b|姑姑|姑妈|姨妈|阿姨|舅舅|舅妈|叔叔|伯伯|伯父|婶婶|侄子|侄女|外甥|外甥女|表(?:哥|姐|弟|妹)|堂(?:哥|姐|弟|妹)|婆婆|公公|"
              r"\b(?:aunt|aunty|uncle|cousin|nephew|niece|stepson|stepdaughter|godson|goddaughter|guests?)\b"),
)
_RELATION_RE = tuple((name, re.compile(pattern, re.IGNORECASE)) for name, pattern in _RELATIONS)
_PLURAL = re.compile(r"我们|咱们|大家|一家|全家|两口子|夫妻|俩|一行|\b(?:we|us|our|ours|everyone|everybody|all of us)\b|(?:^|\W)we['’]", re.IGNORECASE)
_FIRST = re.compile(r"我(?!们)|\b(?:i|me|my|mine|myself)\b|(?:^|\W)i['’]", re.IGNORECASE)
# "我和老婆都不吃辣", "my wife and I": the traveller is named with the companion, so it is everyone's.
_TOGETHER = re.compile(r"我(?:和|跟|与)|(?:和|跟|与)我|都|两个|both|\band I\b|\bme and\b|\bI and\b", re.IGNORECASE)
# Anyone else in the sentence (a pronoun, a name) or "also / neither": not one person's statement.
_OTHERS = re.compile(r"她|他(?!们)|她们|他们|也|\b(?:she|he|her|his|him|they|them|their|neither|either|too|also)\b", re.IGNORECASE)
_NAMES = re.compile(r"(?:^|[,;] ?|\b(?:and|but|while) )[A-Z][a-z]+ (?:is|was|has|can|doesn|does|won|will)\b")   # case matters here
_ALONE = re.compile(r"就我一个|我一个人|只有我|一个人(?:来|去|旅行|出行)|\b(?:just me|only me|on my own|by myself|travell?ing alone|solo)\b",
                    re.IGNORECASE)

# What a private candidate asks for. `need` is a catalogue code of the card (R-2a); here only the class is decided.
_ALLERGY = re.compile(r"过敏|過敏|\ballerg|\bgluten|celiac|coeliac|lactose|乳糖|麸质|麩質|shellfish|"
                      r"(?:can.?t|cannot|unable to|not able to) eat (?:\w+ )?(?:peanuts?|nuts?|shellfish|gluten|dairy|eggs?|wheat|fish|soy)", re.IGNORECASE)
_DIET = re.compile(r"清真|\bhalal\b|\bhalaal\b|\bkosher\b|洁食|潔食|不吃(?:[猪豬]|牛|[荤葷]|肉|海[鲜鮮]|羊)|吃素|素食|\bvegetarian|\bvegan\b|\bveggie\b|plant[- ]based|"
                   r"pescatarian|[斋齋]|no meat|meat[- ]free|(?:don.?t|do not|never|can.?t|cannot) eat (?:pork|beef|meat)|\bno pork\b|\bpork[- ]free\b|"
                   r"不喝酒|不[饮飲]酒|滴酒不沾|\bno alcohol\b|alcohol[- ]free|\bteetotal|\bnon-?drinker\b|(?:don.?t|doesn.?t|do not|does not|never) drink\b", re.IGNORECASE)
# Only what states a need. A body part, a condition or "limited mobility" is a reason (膝盖不好, a bad knee): the card asks.
_MOBILITY_PLAIN = re.compile(r"[轮輪]椅|少走路|恐高|怕高|畏高|走不|走太(?:多|[远遠])|\bwheelchair|step[- ]free|vertigo|glass bridge|elevator|[电電]梯", re.IGNORECASE)
# A thing and a difficulty in the same half sentence, in any order (楼梯爬不动, stairs are hard for me): either word alone
# is ordinary talk (我们想去爬山, a hotel with stairs), both together is a limit the traveller states. Wider than needed on
# purpose: a card too many costs a tap, a limit stored without asking costs more.
_MOBILITY_THING = re.compile(r"[台臺][阶階]|[楼樓]梯|[缆纜][车車]|爬山|爬[楼樓]|爬坡|[栈棧]道|走路|\b(?:stairs?|steps|cable cars?|climbing|hiking|walking|walks?|hills?|lifts?)\b", re.IGNORECASE)
_FOOD_THING = re.compile(r"花生|[坚堅]果|核桃|[虾蝦]|蟹|海[鲜鮮]|牛奶|乳[制製]品|[鸡雞]蛋|小[麦麥]|大豆|\b(?:peanuts?|nuts?|dairy|milk|shellfish|shrimp|eggs?|wheat|soy|sesame|fish)\b", re.IGNORECASE)
_HARD = re.compile(r"吃力|[费費][劲勁]|[费費]力|累|麻[烦煩]|[吓嚇]人|可怕|起疹|疹子|[过過]不去|不|[没沒]法|[无無]法|受不了|算了|太多|太[难難]|很[难難]|[别別]|避免|[难難]|少|不用|"
                   r"\b(?:can.?t|cannot|don.?t|doesn.?t|do not|no|not|never|avoid|without|hard|tough|difficult|problem|hate|afraid|scared|"
                   r"struggl\w*|nightmare|wears? me out|exhaust\w*|ill|hives|rash|react\w*|swell\w*|steer clear|dangerous|scary|terrif\w*|"
                   r"fear|sick|skip|need|unable|too many)\b|-free\b", re.IGNORECASE)


class _Need:
    """`search(text)` like a compiled pattern: the plain words, or a thing together with a difficulty."""
    @staticmethod
    def search(text):
        return bool(_MOBILITY_PLAIN.search(text) or (_MOBILITY_THING.search(text) and _HARD.search(text)))


class _Food:
    @staticmethod
    def search(text):
        return bool(_ALLERGY.search(text) or (_FOOD_THING.search(text) and _HARD.search(text)))


_MOBILITY = _Need()
_FOOD = _Food()


@dataclass(frozen=True)
class Verdict:
    route: str                 # drop | refuse_identifier | record | ask_inference | confirm_card | reason_card
    reason: str                # a short code, never traveller words
    tier: str = 'general'      # general | trip_info
    trip_class: str | None = None    # companion | diet | mobility (trip_info with a clear need only)
    subject: str = PARTY
    duration: str = JOURNEY
    provenance: str = 'stated'
    always_notice: bool = False      # a private candidate with a long-term cue: tell the traveller it is kept for this trip
    categories: frozenset = field(default=frozenset(), repr=False)   # derived and sensitive: never log


def duration_general(half):
    """`day`, `journey` or `long_term` from the half sentence alone. Both kinds of cue, or neither: `journey`."""
    if type(half) is not str:
        return JOURNEY
    day = bool(_DAY.search(half))
    long = bool(_LONG.search(_NOT_LONG.sub(' ', half))) or bool(_REMEMBER_FIRST.search(half))
    if day == long:
        return JOURNEY
    return DAY if day else LONG_TERM


def duration_private(confirmed_keep=False):
    """Words never decide this: `day` until the card is answered with 记着, then `journey`."""
    return JOURNEY if confirmed_keep is True else DAY


def subject_of(half):
    """`self`, `companion:<relation>` or `party`. Anything that is not clearly one person gives `party`."""
    if type(half) is not str or not half.strip():
        return PARTY
    clauses = [c for c in re.split(r'[,，;；]', half) if c.strip()]
    if len(clauses) > 1 and not all(_FIRST.search(c) for c in clauses):
        return PARTY      # a clause about someone else: not one person's statement
    plural = bool(_PLURAL.search(half))
    first = bool(_FIRST.search(half))
    relations = [name for name, pattern in _RELATION_RE if pattern.search(half)]
    if relations and not plural and len(relations) == 1 and not _TOGETHER.search(half) and not _OTHERS.search(half) \
            and not _NAMES.search(half):
        return 'companion:' + relations[0]
    if relations or plural:
        return PARTY
    if _OTHERS.search(half) or _NAMES.search(half):
        return PARTY
    if _ALONE.search(half) or first:
        return SELF
    return PARTY


_CJK_SEP = re.compile(r'(?<=[\u3400-\u9fff])[\s\-·.、_‐‑‒–—―－．・･‧]+(?=[\u3400-\u9fff])')
_SPELLED = re.compile(r'(?<![A-Za-z])(?:[A-Za-z][\s.\-_]){2,}[A-Za-z](?![A-Za-z])')
_SPELLED_LEAD = re.compile(r'(?<![A-Za-z])([A-Za-z]\s+)((?:[A-Za-z][\s.\-_]){2,}[A-Za-z])(?![A-Za-z])')
_SPELLED_TIGHT = re.compile(r'(?<![A-Za-z])(?:[A-Za-z][.\-_]){2,}[A-Za-z](?![A-Za-z])')
_SPELLED_SEPS = re.compile(r'[\s.\-_]')


def _strip_invisible(text):
    return ''.join(
        part
        for ch in text
        for part in unicodedata.normalize('NFKC', ch)
        if unicodedata.category(part) not in _INVISIBLE and part not in _FILLERS
    )


def _views(text):
    """The text as written and folded (NFKC, no invisible/combining/filler characters, no gaps or short inline
    separators inside Chinese words, spelled-out letters joined: "h-a-l-a-l" -> "halal"). The quote check forgives
    all of these, so the private checks have to as well."""
    folded = _CJK_SEP.sub('', _strip_invisible(text))
    joined = _SPELLED.sub(lambda m: _SPELLED_SEPS.sub('', m.group()), folded)
    return folded, joined


def _detection_views(text):
    """Unique views used by sensitive/private checks: raw, folded, joined, and spelled-out variants that preserve a
    leading single-letter word ("I have a b l i n d spot" -> "I have a blind spot", "I rely on a w-a-l-k-e-r" ->
    "I rely on a walker")."""
    folded, joined = _views(text)
    joined_lead = _SPELLED_LEAD.sub(lambda m: m.group(1) + _SPELLED_SEPS.sub('', m.group(2)), folded)
    joined_tight = _SPELLED_TIGHT.sub(lambda m: _SPELLED_SEPS.sub('', m.group()), folded)
    views = []
    for view in (text, folded, joined, joined_lead, joined_tight):
        if view not in views:
            views.append(view)
    return tuple(views)


def _private_signals(text):
    """(categories, private) of one piece of text over every view. Fails closed on anything that is not text."""
    if type(text) is not str:
        return frozenset({'health', 'religion', 'companion', 'minor', 'heights', 'alcohol'}), True
    categories, need = set(), False
    for view in _detection_views(text):
        categories |= private_categories(view)
        # a sight named after a faith (清真寺) is something to visit, as in the word lists
        plain = _ZH_PLACES.sub(' ', _EN_PLACES.sub(' ', view))
        need = need or bool(_FOOD.search(plain) or _DIET.search(plain) or _MOBILITY.search(plain))
    return frozenset(categories), need or bool(categories)


def trip_class_of(text, categories):
    """(trip_class, clear) for a private candidate. A clear need is one of the three classes; a private statement that
    names no need (an illness, a faith, 'I am Muslim') is a reason, and takes the reason card."""
    plains = [_ZH_PLACES.sub(' ', _EN_PLACES.sub(' ', view)) for view in _detection_views(text)] if type(text) is str else ()
    if any(_FOOD.search(plain) or _DIET.search(plain) for plain in plains):
        return 'diet', True
    if categories & {'heights'} or any(_MOBILITY.search(plain) for plain in plains):
        return 'mobility', True
    if categories & {'alcohol'}:
        return 'diet', True
    if categories & {'companion', 'minor'}:
        return 'companion', True
    return None, False


def judge(candidate, original, *, confirmed_keep=False, model_private=False):
    """The road of one candidate: `candidate` is a dict with `text`, `quote`, `kind`; `original` is the traveller's turn.

    Everything about private information is read from the QUOTE: it is what the traveller said. The model's normalised
    `text` and its `model_private` opinion can only make a candidate stricter, never clearer: a need that only the model
    wrote down is not the traveller's statement. Only an explicit False counts as "the model says not private".
    A Verdict is for routing: a dropped or reason-card verdict is not a row to store as it stands.
    """
    if type(candidate) is not dict or type(original) is not str:
        return Verdict('drop', 'malformed')
    text, quote, kind = candidate.get('text'), candidate.get('quote'), candidate.get('kind')
    if type(text) is not str or type(quote) is not str or kind not in KINDS or not text.strip() or not quote.strip():
        return Verdict('drop', 'malformed')
    if not verified(quote, original):
        return Verdict('drop', 'quote_not_in_turn')
    if has_identifier(quote) or has_identifier(text):
        return Verdict('refuse_identifier', 'identifier')
    quote_categories, quote_need = _private_signals(quote)
    text_categories, text_need = _private_signals(text)
    model_flag = model_private is not False
    private = quote_need or text_need or model_flag
    if _HEARSAY.search(quote) and not private:
        kind = 'inference'      # someone else's opinion: never "stated". A traveller relaying a companion's need is not this.
    if kind == 'inference':
        if private:
            return Verdict('drop', 'private_inference', tier='trip_info', provenance='unconfirmed_inference',
                           categories=quote_categories | text_categories)
        return Verdict('ask_inference', 'inference', subject=subject_of(quote), duration=duration_general(quote),
                       provenance='unconfirmed_inference')
    subject = PARTY if _HEARSAY.search(quote) else subject_of(quote)
    if not private:
        return Verdict('record', 'general', subject=subject, duration=duration_general(quote))
    categories = quote_categories | text_categories
    if not (quote_need or model_flag):
        # private words only in the model's text: the traveller said nothing private; the model made it up
        return Verdict('drop', 'private_not_in_quote', categories=categories)
    trip_class, clear = trip_class_of(quote, quote_categories) if quote_need else (None, False)
    long_cue = duration_general(quote) == LONG_TERM
    return Verdict('confirm_card' if clear else 'reason_card', 'private_need' if clear else 'private_reason', tier='trip_info',
                   trip_class=trip_class, subject=subject, duration=duration_private(confirmed_keep), always_notice=long_cue,
                   categories=categories)
