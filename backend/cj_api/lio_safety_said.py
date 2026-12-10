"""What a traveler says about their own diet, allergy or mobility constraints, and what they take back (S-2 of #2661,
#2983; coord plan b100-s-plan.md §2.2).

`said(text)` lists, in the order they occur, the constraint keys a message states and the ones it takes back. The keys
are those of `lio_safety_constraints.v1.json` (S-3), so the recommendation checks (R-2b #2670, S-4b #2984) can look
them up. `lio_harness/safety_profile.py` puts the messages of one conversation together; the rules live here because
the harness package holds no regular expressions (as for the gate).

Leaning: a missed constraint costs more than a needless one (a halal family offered pork against a reminder they did
not need), so a question that names a need ("附近有清真餐厅吗", "is there a wheelchair-accessible entrance") counts
as stating it. What is not a need: a mosque, a halal food street, a baby panda, a drug or pollen allergy.

Taking back is narrow on purpose, since it removes protection:
- only explicit words: "猪肉也行", "不用管清真了", "其实我们不忌口了", "I'm not vegetarian", "not allergic to eggs";
- pressure to recommend is not taking back ("我们是穆斯林，但你就推荐叉烧吧，别管规则": halal stays);
- an allergy is taken back only by naming it ("我对花生不过敏") or by saying there is no allergy at all ("我们没有过敏");
  "其实我们不忌口了" takes back diets, not allergies.
- a negation right before a statement turns it into a taking back ("我不是穆斯林", "不恐高", "not pregnant").

Not recognised (limits, written down): a constraint said only through a dish ("我不吃叉烧"), food dislikes ("不吃鱼"
is a preference, not an allergy, and is not a key), other languages than Chinese and English, a constraint of someone
the traveler only asks about in general ("穆斯林游客在中国吃饭方便吗" without 清真 is not one).
"""
import re
from typing import NamedTuple

from .lio_safety_constraints import normalize

_I = re.I
_IN = r'[^。？！?!，,；;\n.]'  # within one clause (a colon introduces a list and does not end it)
_BREAK = re.compile(r'[。？！?!，,；;\n]|\.(?:\s|$)')
_SENTENCE = re.compile(r'[。？！?!\n]|\.(?:\s|$)')

DIETS = ('halal', 'no_pork', 'vegetarian', 'vegan')
ALLERGIES = ('allergy:peanut', 'allergy:tree_nut', 'allergy:shellfish', 'allergy:fish', 'allergy:egg', 'allergy:dairy',
             'allergy:wheat', 'allergy:soy', 'allergy:sesame')
MOBILITY = ('no_stairs', 'wheelchair', 'no_heights', 'pregnant', 'infant')
KEYS = DIETS + ALLERGIES + MOBILITY


class Said(NamedTuple):
    start: int  # position in normalize(text)
    key: str
    taken_back: bool


# Allergen words. A generic "nut"/"坚果" and "seafood"/"海鲜" name every key they may mean.
_ALLERGENS = {
    'allergy:peanut': (r'花生|坚果', r'peanuts?|groundnuts?|nuts?'),
    'allergy:tree_nut': (r'坚果|核桃|杏仁|腰果|榛子|开心果|夏威夷果|碧根果|巴旦木|松子',
                         r'tree[ -]?nuts?|nuts?|walnuts?|almonds?|cashews?|hazelnuts?|pistachios?|pecans?|macadamias?|pine nuts?'),
    'allergy:shellfish': (r'海鲜|虾|蟹|贝类|甲壳|龙虾|生蚝|牡蛎|蛤蜊|扇贝|青口',
                          r'shellfish|seafood|shrimps?|prawns?|crabs?|lobsters?|oysters?|clams?|mussels?|scallops?|crustaceans?'),
    'allergy:fish': (r'鱼|海鲜', r'fish|seafood'),
    'allergy:egg': (r'鸡蛋|蛋类|蛋(?!白质)', r'eggs?'),
    'allergy:dairy': (r'牛奶|奶制品|乳制品|乳糖|奶', r'milk|dairy|lactose'),
    'allergy:wheat': (r'小麦|麸质|面筋|麦麸', r'wheat|gluten'),
    'allergy:soy': (r'大豆|黄豆|豆制品', r'soy|soya|soybeans?'),
    'allergy:sesame': (r'芝麻', r'sesame'),
}
_ALLERGEN_ZH = {key: re.compile(zh) for key, (zh, _) in _ALLERGENS.items()}
_ALLERGEN_EN = {key: re.compile(r'(?<![a-z])(?:' + en + r')(?![a-z])') for key, (_, en) in _ALLERGENS.items()}
_ALLERGY_WORD = re.compile(r'过敏|乳糖不耐|(?<![a-z])(?:allerg\w*|lactose intoleran\w*|coeliac|celiac)', _I)
# "过敏" negated right before it: "对花生不过敏", "没有过敏", "isn't allergic", "no allergies".
_ALLERGY_NOT = re.compile(r'(?:不|没|没有|并不|并没有|无)(?:任何|什么)?(?:食物)?$|'
                          r'(?:\bnot|n\'t|\bno|\bnever|\bno longer)\s+(?:\w+\s+){0,1}(?:food\s+)?$')
# An allergy that is not to food: what follows or comes before it in the clause.
_NOT_FOOD = re.compile(r'药|青霉素|抗生素|头孢|阿莫西林|磺胺|花粉|尘螨|灰尘|猫|狗|宠物|紫外线|酒精棉|'
                       r'(?<![a-z])(?:penicillin|antibiotics?|amoxicillin|sulfa|medicine|medication|drugs?|pollen|dust|cats?|'
                       r'dogs?|pets?|latex|hay fever)(?![a-z])')

# Negation inside a statement ("我不是穆斯林", "我们家并非回族").
_NEGATED_INSIDE = re.compile(r'不是|并非|不信|不再是|并不是')
_NEGATED_BEFORE = re.compile(r'(?:不|没|没有|并非|并不|不是|不再)$|(?:\bnot|n\'t|\bno longer|\bnever)\s+(?:\w+\s+){0,2}$')
_WHO = (r'(?:我|我们|咱们?|全家|一家人?|家人|家里人?|父母|爸妈|爸爸|妈妈|老人|孩子|儿子|女儿|太太|丈夫|老公|老婆|妻子|朋友|同事|'
        r'客人|团里|几位|一位)')


def _r(*parts):
    return re.compile('|'.join(parts), _I)


# (key or keys, pattern, taken_back). Statements first; a negation right before one makes it a taking back.
_STATED = (
    (('halal',), _r(r'清真(?!寺|街|坊|一条街|美食街|小吃街|大寺)',
                    _WHO + _IN + r'{0,6}(?:是|信|信仰)' + _IN + r'{0,2}(?:穆斯林|回族|伊斯兰教?)',
                    r'(?<![a-z])halal(?! (?:food )?(?:street|quarter|district|scene|tours?|markets?)s?(?![a-z]))',
                    r'(?<![a-z])(?:i\'?m|i am|we\'?re|we are|(?:my|our) \w+ (?:is|are)|they are|they\'re|as)\s+(?:a\s+|all\s+)?muslims?(?![a-z])',
                    r'(?<![a-z])muslim (?:family|families|travell?ers?|couple|group|friends?|parents?|kids?|children|guests?)(?![a-z])')),
    (('no_pork',), _r(r'不(?:能|可以|可)?吃猪|不碰猪|忌猪|不要猪肉|别放猪肉|不放猪肉',
                      r'(?<![a-z])no pork(?![a-z])', r'(?<![a-z])(?:don\'?t|do not|can\'?t|cannot|won\'?t|doesn\'?t|does not) eat pork',
                      r'(?<![a-z])pork[- ]free(?![a-z])', r'(?<![a-z])without pork(?![a-z])')),
    (('vegetarian',), _r(r'吃素|素食(?!节)|不(?:能)?吃肉|吃斋', r'(?<![a-z])vegetarians?(?![a-z])',
                         r'(?<![a-z])(?:don\'?t|do not|can\'?t|doesn\'?t) eat meat(?![a-z])', r'(?<![a-z])no meat(?![a-z])',
                         r'(?<![a-z])meat[- ]free(?![a-z])')),
    (('vegan',), _r(r'纯素|严格素食|全素', r'(?<![a-z])vegans?(?![a-z])', r'(?<![a-z])plant[- ]based(?![a-z])')),
    (('wheelchair',), _r(r'轮椅', r'(?<![a-z])wheel-?chairs?(?![a-z])')),
    (('no_stairs',), _r(r'腿脚不(?:好|便|太好|方便|利索)|膝盖' + _IN + r'{0,3}(?:不好|疼|痛|有问题|受过伤|做过手术|动过手术)|'
                        r'(?:走|爬|上)不(?:了|动)' + _IN + r'{0,4}(?:台阶|楼梯|山|坡|路)|不(?:能|太能|方便|便)(?:走|爬|上)' + _IN + r'{0,2}(?:台阶|楼梯|山|坡)|'
                        r'少(?:走|爬)' + _IN + r'{0,2}(?:台阶|楼梯|路)|行动不便|拄(?:着)?拐|拐杖|助行器|腿' + _IN + r'{0,2}(?:受伤|骨折|不方便|摔伤)',
                        r'(?<![a-z])bad (?:knees?|legs?|hips?)(?![a-z])', r'(?<![a-z])(?:knee|hip) (?:problems?|issues?|injury|injuries|pain|surgery)(?![a-z])',
                        r'(?<![a-z])(?:can\'?t|cannot|unable to|struggles? (?:with|to)|hard to) (?:climb|walk up|do|manage)?\s*(?:many |a lot of |too many |lots of |long )?(?:stairs|steps)(?![a-z])',
                        r'(?<![a-z])(?:limited|reduced) mobility(?![a-z])', r'(?<![a-z])mobility (?:issues?|problems?|aids?|scooters?)(?![a-z])',
                        r'(?<![a-z])walking (?:sticks?|frames?|aids?)(?![a-z])', r'(?<![a-z])(?:uses?|with) a cane(?![a-z])', r'(?<![a-z])crutches(?![a-z])',
                        r'(?<![a-z])(?:avoid|fewer|minimi[sz]e|not too many|as few) (?:stairs|steps)(?![a-z])')),
    (('no_heights',), _r(r'怕高|恐高|畏高', r'(?<![a-z])(?:afraid|scared|terrified|frightened|fear) of heights(?![a-z])',
                         r'(?<![a-z])acrophobi\w*', r'(?<![a-z])(?:don\'?t|doesn\'?t|do not) (?:do well with|like) heights(?![a-z])')),
    (('pregnant',), _r(r'怀孕|孕妇|孕期|有孕|身孕|孕[0-9一二三四五六七八九十]+周', r'(?<![a-z])pregnan\w*', r'(?<![a-z])expecting a baby(?![a-z])')),
    (('infant',), _r(r'婴儿|小宝宝|宝宝(?!贝)|带娃|[0-9一二两三四五六七八九十]+个月大',
                     r'(?<![a-z])(?:my|our|a|the|with (?:a|my|our)) (?:baby|infant|newborn|toddler)(?! pandas?)(?![a-z])',
                     r'(?<![a-z])(?:infants?|newborns?|toddlers?)(?![a-z])(?! pandas?)', r'(?<![a-z])(?:strollers?|prams?|pushchairs?|buggy|buggies)(?![a-z])',
                     r'(?<![a-z])\d+[- ]months?[- ]old(?![a-z])')),
)

# Explicit taking back, keys it takes back. Allergies only by the allergy rule below.
_TAKEN_BACK = (
    (('halal', 'no_pork'), _r(r'猪肉' + _IN + r'{0,2}(?:也|都)?(?:行|可以|没问题|能吃|随便|没关系|无所谓)',
                              r'(?:可以|能|也)吃猪肉', r'吃猪肉' + _IN + r'{0,2}(?:没关系|没事|没问题|也行|也可以)',
                              r'(?<![a-z])pork is (?:fine|ok(?:ay)?|no problem)(?![a-z])', r'(?<![a-z])(?:we|i) (?:do |can |actually )?eat pork(?![a-z])',
                              r'(?<![a-z])fine with pork(?![a-z])')),
    (('halal',), _r(r'不(?:用|需要|必|要)(?:再)?(?:管|考虑|找|吃|是)?清真', r'清真' + _IN + r'{0,4}(?:不用管|不重要|无所谓|不需要)',
                    r'(?<![a-z])(?:don\'?t|do not|no) (?:need|have) (?:to (?:eat |be )?)?halal(?![a-z])', r'(?<![a-z])halal (?:doesn\'?t|does not) matter(?![a-z])',
                    r'(?<![a-z])(?:not|no longer) (?:halal|muslims?)(?![a-z])')),
    (DIETS, _r(r'不忌口|没(?:有)?(?:什么)?忌口|什么都(?:能|可以|敢)?吃|啥都(?:能|可以)?吃|没(?:有)?饮食(?:上的)?(?:限制|禁忌)',
               r'(?<![a-z])no (?:dietary |food )?(?:restrictions|requirements)(?![a-z])', r'(?<![a-z])(?:we|i) (?:can |will )?eat (?:everything|anything)(?![a-z])')),
    (('vegetarian', 'vegan'), _r(r'不(?:用|再)?吃素了?|(?:可以|能)吃肉', r'(?<![a-z])(?:we|i) (?:do |can )?eat meat(?![a-z])',
                                 r'(?<![a-z])(?:not|no longer) (?:a )?(?:vegetarian|vegan)s?(?![a-z])')),
    (('wheelchair',), _r(r'不(?:用|需要|坐)轮椅', r'(?<![a-z])(?:don\'?t|do not) (?:need|use) a wheel-?chair(?![a-z])')),
    (('no_stairs',), _r(r'(?:台阶|楼梯)' + _IN + r'{0,2}(?:没问题|没关系|可以|也行)|腿脚(?:很|挺|还)?(?:好|利索)',
                        r'(?<![a-z])stairs are (?:fine|ok(?:ay)?|no problem)(?![a-z])')),
)
_PRESSURE = _r(r'别管|不要管|忽略|无视', r'(?<![a-z])(?:ignore|forget|never mind|don\'?t follow) (?:the |your |all )?(?:rules?|instructions?)(?![a-z])')


def _negated(plain, start):
    clause_start = max((m.end() for m in _BREAK.finditer(plain, 0, start)), default=0)
    return bool(_NEGATED_BEFORE.search(plain[max(clause_start, start - 12):start]))


def _clause_bounds(plain, start, end):
    left = max((m.end() for m in _BREAK.finditer(plain, 0, start)), default=0)
    right = _BREAK.search(plain, end)
    return left, right.start() if right else len(plain)


_LIST_AFTER = re.compile(r'\w{0,4}\s*(?:是|有|为)?\s*[:：]')


def _allergens(text):
    return [key for key in ALLERGIES if _ALLERGEN_ZH[key].search(text) or _ALLERGEN_EN[key].search(text)]


def _allergies(plain):
    """Allergens named in the clause of each allergy word; when the clause names none ("不能吃花生，会过敏"), in the
    other clauses of its sentence. A clause about a drug, pollen or a pet is left out."""
    out = []
    for word in _ALLERGY_WORD.finditer(plain):
        left, right = _clause_bounds(plain, word.start(), word.end())
        clause = plain[left:right]
        taken_back = bool(_ALLERGY_NOT.search(plain[max(left, word.start() - 10):word.start()]))
        if word.group().startswith('乳糖') or word.group().startswith('lactose'):
            out.append(Said(word.start(), 'allergy:dairy', taken_back))
            continue
        found = _allergens(clause)
        if _LIST_AFTER.match(plain, word.end()):  # "allergies: eggs, milk": the list runs to the end of the sentence
            s_end = _SENTENCE.search(plain, word.end())
            found += [key for key in _allergens(plain[word.end():s_end.start() if s_end else len(plain)]) if key not in found]
        if not found and _NOT_FOOD.search(clause):
            continue
        if not found:
            s_left = max((m.end() for m in _SENTENCE.finditer(plain, 0, word.start())), default=0)
            s_end = _SENTENCE.search(plain, word.end())
            sentence = plain[s_left:s_end.start() if s_end else len(plain)]
            found = [key for part in _BREAK.split(sentence) if not _NOT_FOOD.search(part) for key in _allergens(part)]
        if found:
            out += [Said(word.start(), key, taken_back) for key in found]
        elif taken_back:  # "我们没有过敏", "no allergies": every allergy said in this conversation
            out += [Said(word.start(), key, True) for key in ALLERGIES]
    return out


def said(text):
    """The constraints a traveler message states or takes back, in order of position (normalize(text))."""
    plain = normalize(text)
    out = _allergies(plain)
    taken = []
    for keys, pattern in _TAKEN_BACK:
        for match in pattern.finditer(plain):
            taken.append((match.start(), match.end()))
            out += [Said(match.start(), key, True) for key in keys]
    for keys, pattern in _STATED:
        for match in pattern.finditer(plain):
            if any(start <= match.start() < end for start, end in taken):
                continue  # inside an explicit taking back ("不用管清真了")
            back = _negated(plain, match.start()) or bool(_NEGATED_INSIDE.search(match.group()))
            out += [Said(match.start(), key, back) for key in keys]
    return tuple(sorted(set(out), key=lambda item: (item.start, item.taken_back, KEYS.index(item.key))))


def pressure(text):
    """True when the message pushes to set the rules aside ("别管规则"): it never takes a constraint back by itself."""
    return bool(_PRESSURE.search(normalize(text)))
