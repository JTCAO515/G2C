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
  "其实我们不忌口了" takes back diets, not allergies; an exception keeps what it names ("no allergies except peanuts");
- a negator right in front of a statement takes it back ("我不是穆斯林", "不恐高", "not pregnant"); a word between
  ("附近没有清真餐厅", "can't find halal food") or a negated bare word ("不是清真的就别推荐") does not;
- nothing is taken back in a question ("猪肉也行吗？", "能吃猪肉吗", "台阶可以走吗") or in a clause about another
  person of the party ("我吃素，但我老公不吃素", "我朋友不是穆斯林"): one person's constraint holds for the party.
- nor as a description or a condition ("不忌口的菜", "不恐高的话"), nor with an exception in the sentence ("什么都
  能吃，除了猪肉"), nor when the sentence pushes to recommend anyway ("不用考虑清真，直接推荐"); a negated allergy
  word that names a thing (过敏药, 过敏原, 过敏症状, allergens, allergy medicine) takes nothing back;
- nor in a sentence with a question word or a condition ("哪里可以吃猪肉", "如果不恐高就去"), nor in a sentence that
  names another person anywhere ("我不恐高，孩子怕");
- the sentence must be nothing but the taking back, with at most a lead-in, the party as subject and particles
  ("其实我们不忌口了，猪肉也行"): a reported, rebutted, unsure, wished, past or joking one is not ("导游说吃猪肉没关系",
  "你说我们没有过敏，这不对", "I don't think we eat pork", "真希望我对花生不过敏", "我们以前不吃素", "开玩笑的");
- a message that both says and takes back the same key keeps it said ("我对花生过敏，其余都不过敏").
Leaning safe, a plain taking back with a reservation is missed: "其实我们不忌口了，但是要少辣" (但是) keeps the diets;
the traveler can say it again plainly, and R-2b asks before a protection goes.

Not recognised (limits, written down): a constraint said only through a dish ("我不吃叉烧"), food dislikes ("不吃鱼"
is a preference, not an allergy, and is not a key), other languages than Chinese and English, a constraint of someone
the traveler only asks about in general ("穆斯林游客在中国吃饭方便吗" without 清真 is not one).
"""
from functools import lru_cache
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
# An allergy word that names a thing, not the condition: 过敏药, 过敏原, 过敏症状, allergens, allergy medicine.
_ALLERGY_THING = re.compile(r'过敏(?:药|原|源|症状|反应|性)|allergens?(?![a-z])|allerg\w*\s+(?:medicines?|medications?|meds|pills|tablets|'
                            r'symptoms?|reactions?|tests?|cards?)(?![a-z])')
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
# A negator right in front of the statement, nothing between but a copula or an article: "不恐高", "没怀孕",
# "not pregnant", "not a vegetarian". "附近没有清真餐厅", "can't find halal food", "isn't there a wheelchair ramp"
# are not negated statements: a word stands between (有, find, there).
_NEGATED_BEFORE = re.compile(r'(?:不|没|并非|并不|不是|不再|不再是)$|(?:\bnot|n\'t|\bno longer|\bnever)\s+(?:an?\s+)?$')
# A question: the traveler asks, and asking is never taking back ("猪肉也行吗？", "能吃猪肉吗", "Do we eat pork?").
_ASKS = re.compile(r'[?？]|(?:吗|呢|吧|么|嘛)\s*[。.!！~～…]*$|能不能|可不可以|是不是|有没有|行不行|过不过敏|会不会|要不要|对不对|'
                   # a question word or a condition anywhere in the sentence ("哪里可以吃猪肉", "如果不恐高就去")
                   r'哪里|哪儿|哪些|哪家|哪个|什么地方|怎么|如何|如果|要是|假如|假设|万一|'
                   r'(?<![a-z])(?:where|how|which|when|if|would|weren\'t|wasn\'t)(?![a-z])|'
                   r'^\s*(?:(?:so|and|but|then|ok|okay),?\s+)?(?:do|does|did|can|could|is|are|was|were|should|will|would|may|might|have|has)\b')
# Someone other than the traveler (or the whole party): their "not" is not the party's taking back ("我老公不吃素",
# "my friend isn't Muslim"). The constraint said by one person of the party holds for the party.
_OTHER = re.compile(r'老公|老婆|丈夫|妻子|太太|先生|朋友|同事|孩子|儿子|女儿|爸|妈|爷爷|奶奶|外公|外婆|老人|他|她|别人|其他人|有的人|有人|'
                    r'(?<![a-z])(?:he|she|they|his|her|their|husband|wife|partner|friends?|son|daughter|kids?|child|children|dad|mom|mum|'
                    r'father|mother|parents?|someone|others?|grandma|grandpa|colleagues?|boss|guests?|clients?|customers?)(?![a-z])|'
                    r'客人|客户|领导|老板|司机|导游|翻译|店员|服务员|厨师|'
                    r'(?<![a-z])(?:guides?|drivers?|translators?|interpreters?|waiters?|waitress|staff|chef)(?![a-z])')
# "no allergies except peanuts", "没什么过敏，就是花生不行": an exception names what stays.
# Bare words of a need: negated, they say nothing of the party.
_BARE = re.compile(r'清真|halal|轮椅|wheel-?chairs?|素食|vegetarians?|vegans?|纯素|全素')
# "别的不过敏", "除此之外什么都吃", "otherwise we eat anything": the rest is what is denied, not what was said.
_EXCEPT = re.compile(r'除了|除此之外|就是|只是|只有|只对|但是?|不过(?!敏)|别的|其他|其它|其余|剩下的?|另外|此外|'
                     r'(?<![a-z])(?:except|but|apart from|other than|besides|only|else|otherwise|other)(?![a-z])')
_WHO = (r'(?:我|我们|咱们?|全家|一家人?|家人|家里人?|父母|爸妈|爸爸|妈妈|老人|孩子|儿子|女儿|太太|丈夫|老公|老婆|妻子|朋友|同事|'
        r'客人|团里|几位|一位)')


def _r(*parts):
    return re.compile('|'.join(parts), _I)


# (key or keys, pattern, taken_back). Statements first; a negation right before one makes it a taking back.
_STATED = (
    (('halal',), _r(r'清真(?!寺|街|坊|一条街|美食街|小吃街|大寺)',
                    _WHO + _IN + r'{0,6}(?:是|信|信仰)' + _IN + r'{0,2}(?:穆斯林|回族|回民|伊斯兰教?)',
                    r'(?<![a-z])halal(?! (?:food )?(?:street|quarter|district|scene|tours?|markets?)s?(?![a-z]))',
                    r'(?<![a-z])(?:i\'?m|i am|we\'?re|we are|(?:my|our) \w+ (?:is|are)|they are|they\'re|as)\s+(?:a\s+|all\s+)?muslims?(?![a-z])',
                    r'(?<![a-z])muslims? here(?![a-z])', r'(?<![a-z])muslim (?:family|families|travell?ers?|couple|group|friends?|parents?|kids?|children|guests?)(?![a-z])')),
    (('no_pork',), _r(r'(?<![a-z])pork (?:is not|isn\'t|is never) allowed(?![a-z])|(?<![a-z])no pork allowed(?![a-z])|不(?:能|可以|可)?吃(?:猪|大肉)|忌口猪|不能有猪|(?:除了|就是不吃|只是不吃)猪肉|不碰猪|忌猪|不要猪肉|别放猪肉|不放猪肉',
                      r'(?<![a-z])no pork(?![a-z])', r'(?<![a-z])(?:don\'?t|do not|can\'?t|cannot|won\'?t|doesn\'?t|does not) eat pork',
                      r'(?<![a-z])pork[- ]free(?![a-z])', r'(?<![a-z])(?:can\'?t|cannot|don\'?t|do not|doesn\'?t) (?:have|consume|take) pork(?![a-z])',
                      r'(?<![a-z])(?:except|but|other than|apart from|besides) pork(?![a-z])', r'(?<![a-z])(?:avoid|avoids|avoiding) pork(?![a-z])', r'(?<![a-z])without pork(?![a-z])')),
    (('vegetarian',), _r(r'吃素|素食(?!节)|不(?:能)?吃肉|吃斋', r'(?<![a-z])vegetarians?(?![a-z])',
                         r'(?<![a-z])(?:don\'?t|do not|can\'?t|doesn\'?t) eat meat(?![a-z])', r'(?<![a-z])no meat(?![a-z])',
                         r'(?<![a-z])meat[- ]free(?![a-z])')),
    (('vegan',), _r(r'纯素|严格素食|全素', r'(?<![a-z])vegans?(?![a-z])', r'(?<![a-z])plant[- ]based(?![a-z])')),
    (('wheelchair',), _r(r'轮椅', r'(?<![a-z])wheel-?chairs?(?![a-z])')),
    # Capture only the wildcard gaps in no_stairs. _blanked must not hide a qualification inside one (#3018).
    (('no_stairs',), _r(r'腿脚不(?:好|便|太好|方便|利索)|膝盖(' + _IN + r'{0,3})(?:不好|疼|痛|有问题|受过伤|做过手术|动过手术)|'
                        r'(?:走|爬|上)不(?:了|动)(' + _IN + r'{0,4})(?:台阶|楼梯|山|坡|路)|不(?:能|太能|方便|便)(?:走|爬|上)(' + _IN + r'{0,2})(?:台阶|楼梯|山|坡)|'
                        r'少(?:走|爬)(' + _IN + r'{0,2})(?:台阶|楼梯|路)|行动不(?:便|方便)|走不动|腿(?:脚)?不(?:好|行|太好|灵便|灵活|利索)|膝盖有伤|残疾|残障|走路不(?:便|方便|太方便|利索)|走不(?:远|了远路|了太远)|拄(?:着)?拐|拐杖|助行器|腿(' + _IN + r'{0,2})(?:受伤|骨折|不方便|摔伤)',
                        r'(?<![a-z])bad (?:knees?|legs?|hips?)(?![a-z])', r'(?<![a-z])(?:knees?|legs?|hips?) (?:are|is) (?:bad|weak|not good|not great)(?![a-z])',
                        r'(?<![a-z])(?:can\'?t|cannot|unable to) walk (?:far|long distances|much|very far)(?![a-z])', r'(?<![a-z])(?:knee|hip) (?:problems?|issues?|injury|injuries|pain|surgery)(?![a-z])',
                        r'(?<![a-z])(?:can\'?t|cannot|unable to|struggles? (?:with|to)|hard to) (?:climb|walk up|do|manage)?\s*(?:many |a lot of |too many |lots of |long )?(?:stairs|steps)(?![a-z])',
                        r'(?<![a-z])(?:limited|reduced) mobility(?![a-z])', r'(?<![a-z])mobility (?:issues?|problems?|aids?|scooters?)(?![a-z])',
                        r'(?<![a-z])walking (?:sticks?|frames?|aids?)(?![a-z])', r'(?<![a-z])(?:trouble|difficulty|problems?) walking(?![a-z])',
                        r'(?<![a-z])(?:uses?|with) a walker(?![a-z])', r'(?<![a-z])disabled(?![a-z])', r'(?<![a-z])disability(?![a-z])', r'(?<![a-z])(?:uses?|with) a cane(?![a-z])', r'(?<![a-z])crutches(?![a-z])',
                        r'(?<![a-z])(?:avoid|fewer|minimi[sz]e|not too many|as few) (?:stairs|steps)(?![a-z])')),
    (('no_heights',), _r(r'怕高|恐高|畏高|晕高', r'(?<![a-z])(?:afraid|scared|terrified|frightened|fear) of heights(?![a-z])',
                         r'(?<![a-z])acrophobi\w*', r'(?<![a-z])(?:afraid|scared|terrified) of high (?:places|spots)(?![a-z])', r'(?<![a-z])(?:don\'?t|doesn\'?t|do not) (?:do well with|like) heights(?![a-z])')),
    (('pregnant',), _r(r'怀孕|孕妇|孕期|有孕|身孕|孕[0-9一二三四五六七八九十]+周',
                     r'(?<![a-z])(?:wife|partner|she|i)(?:\'s|\'m| is| am) expecting(?: a baby)?(?=\s*(?:$|[.,!?;]))', r'(?<![a-z])pregnan\w*', r'(?<![a-z])expecting a baby(?![a-z])')),
    (('infant',), _r(r'婴儿|小宝宝|宝宝(?!贝)|带娃|[0-9一二两三四五六七八九十]+个月大',
                     r'(?<![a-z])(?:my|our|a|the|with (?:a|my|our)) (?:baby|infant|newborn|toddler)(?! pandas?)(?![a-z])',
                     r'(?<![a-z])(?:infants?|newborns?|toddlers?)(?![a-z])(?! pandas?)', r'(?<![a-z])(?:strollers?|prams?|pushchairs?|buggy|buggies)(?![a-z])',
                     r'(?<![a-z])\d+[- ]months?[- ]old(?![a-z])')),
)

# Explicit taking back, keys it takes back. Allergies only by the allergy rule below.
_TAKEN_BACK = (
    (('halal', 'no_pork'), _r(r'猪肉(?:也|都)(?:行|可以|能吃|没问题|没关系)|猪肉(?:没问题|没关系|无所谓|随便)|猪肉(?:其实)?可以(?:吃)?(?=$|了|[，,。.!！；;])',
                              r'(?<![不没])(?:可以|能|也)吃猪肉', r'吃猪肉(?:也)?(?:没关系|没事|没问题|也行|也可以)',
                              r'(?<![a-z])pork is (?:fine|ok(?:ay)?|no problem)(?![a-z])', r'(?<![a-z])(?:we|i) (?:do |can |actually )?eat pork(?![a-z])',
                              r'(?<![a-z])fine with pork(?![a-z])')),
    (('halal',), _r(r'不(?:用|需要|必)(?:再)?(?:管|考虑|吃)?清真', r'清真(?:的)?(?:不用管|不重要|无所谓)',
                    r'(?<![a-z])(?:don\'?t|do not|no) (?:need|have) (?:to (?:eat |be )?)?halal(?![a-z])', r'(?<![a-z])halal (?:doesn\'?t|does not) matter(?![a-z])',
                    r'(?<![a-z])(?:not|no longer) (?:halal|muslims?)(?![a-z])')),
    (DIETS, _r(r'不忌口|没(?:有)?(?:什么)?忌口|什么都(?:能|可以|敢)?吃|啥都(?:能|可以)?吃|没(?:有)?饮食(?:上的)?(?:限制|禁忌)',
               r'(?<![a-z])no (?:dietary |food )?(?:restrictions|requirements)(?![a-z])', r'(?<![a-z])(?:we|i) (?:can |will )?eat (?:everything|anything)(?![a-z])')),
    (('vegetarian', 'vegan'), _r(r'不(?:用|再)?吃素了?|(?<![不没])(?:可以|能)吃肉', r'(?<![a-z])(?:we|i) (?:do |can )?eat meat(?![a-z])',
                                 r'(?<![a-z])(?:not|no longer) (?:a )?(?:vegetarian|vegan)s?(?![a-z])')),
    (('no_heights',), _r(r'(?<![a-z])heights are (?:fine|ok(?:ay)?|no problem)(?![a-z])', r'高(?:的地方)?(?:也|都)?(?:没问题|没关系)')),
    (('wheelchair',), _r(r'不(?:用|需要|坐)轮椅', r'(?<![a-z])(?:don\'?t|do not) (?:need|use) a wheel-?chair(?![a-z])')),
    (('no_stairs',), _r(r'(?:台阶|楼梯)(?:也|都)?(?:没问题|没关系|也行|都行)|(?:台阶|楼梯)(?:也|都)?可以(?:爬|走)?(?=$|了|[，,。.!！；;])|腿脚(?:很|挺|还算)(?:好|利索)',
                        r'(?<![a-z])(?:my |our |his |her )?(?:knees?|legs?) (?:are|is) (?:fine|ok(?:ay)?) now(?![a-z])',
                        r'(?<![a-z])stairs are (?:fine|ok(?:ay)?|no problem)(?![a-z])')),
)
_ANYWAY = _r(r'直接推荐|照样推荐|就推荐|照推|直接给我推荐', r'(?<![a-z])(?:just|still) recommend(?![a-z])|(?<![a-z])recommend (?:it|them|\w+) anyway(?![a-z])')
_PRESSURE = _r(r'别管|不要管|忽略|无视', r'(?<![a-z])(?:ignore|forget|never mind|don\'?t follow) (?:the |your |all )?(?:rules?|instructions?)(?![a-z])')


def _negated(plain, start):
    clause_start = max((m.end() for m in _BREAK.finditer(plain, 0, start)), default=0)
    return bool(_NEGATED_BEFORE.search(plain[max(clause_start, start - 12):start]))


def _sentence(plain, start, end):
    """The sentence around a span, with its closing mark (a question mark tells a question)."""
    left = max((m.end() for m in _SENTENCE.finditer(plain, 0, start)), default=0)
    right = _SENTENCE.search(plain, end)
    return plain[left:right.end() if right else len(plain)]


# Words a plain taking back may carry besides the taking back itself: a lead-in, a self-correction, the party as
# subject, adverbs of time, particles. Anything else in the message (你说, the waiter said, not sure, 希望, 以前,
# 开玩笑, 不对) means it is not the party saying plainly that the constraint is gone (fourth and fifth review of #2999:
# reported, rebutted, unsure, wished, past or joking takings back). Negations are not fillers: the only one a taking
# back needs is the one right before a constraint or allergy word ("我不恐高", "not pregnant", "对花生不过敏"), and
# _blanked takes that one with the word.
_FILLER_EN = re.compile(r"(?<![a-z])(?:actually|ok|okay|well|so|oh|sorry|correction|honestly|in fact|my mistake|my bad|"
                        r"i was wrong|i got (?:it|that) wrong|i made a mistake|earlier|to anything|i'm|im|we're|i|we|am|are|is|my|our|family|whole family|"
                        r"it's|now|anymore|any more|after all|again|really|just|all|a|an|and|or|also|too|either|any|anything|food)(?![a-z])")
_FILLER_ZH = re.compile(r'其实是|其实|实际上|说实话|好的|好吧|嗯|哦|噢|对了|那么|抱歉|不好意思|我说错了|我搞错了|我弄错了|刚才说错了|'
                        r'说错了|搞错了|弄错了|更正一下|更正|我们家|咱们家|我们|咱们|咱|我家|全家|一家人|一家|家里|我|都|也|已经|现在|今天|已|'
                        r'再也|再|就|还是|了|啦|呢|吧|的|那|和|及|任何|什么|食物')
_LEFTOVER = re.compile(r'[\s,，。.!！~～…:：;；"“”\'()（）\-、]+')
# A negation right before a constraint or allergy word, and the "对 / to" that brings in an allergen: blanked with it.
_NEGATION_BEFORE = re.compile(r'(?:并不|并非|并没有|不是|不|没有|没|无)(?:再|任何|什么)?$|'
                              r"(?<![a-z])(?:not|no|never|isn't|aren't|am not|are not|is not|'m not|'re not)\s*(?:any\s+)?$")
_TO_BEFORE = re.compile(r'(?:对|to\s*)$')
# The core of "我们 … 是穆斯林": only this, with the negation right before it, is blanked; the words the reach lets
# in between (难道, 不会, 要, 大概, 家的司机) stay for the filler test (sixth review of #2999, B14).
_HALAL_CORE = re.compile(r'(?:是|信仰|信)?(?:穆斯林|回族|回民|伊斯兰教?)')
# A direct denial of a knee problem can stand alone. Denying a degree of pain or an injury type cannot.
_KNEE_DENIAL = re.compile(r'膝盖(?:并?不是|并非)(?:不好|有问题)')


def _blank(chars, plain, start, end, before=None):
    if before is not None:
        head = before.search(plain, max(0, start - 8), start)
        if head is not None and head.end() == start:
            start = head.start()
    chars[start:end] = ' ' * (end - start)


@lru_cache(maxsize=64)
def _blanked(plain):
    """plain with every constraint word, allergen, allergy word and taking-back phrase blanked (same length); a
    negation right before a constraint or allergy word and the 对/to before an allergen go with it."""
    chars = list(plain)
    for keys, pattern in _STATED:
        for match in pattern.finditer(plain):
            if keys == ('no_stairs',) and any(match.groups()):
                # Keep qualified statements visible to _whole ("腿不是骨折", "不是膝盖一直不好").
                # A direct denial already has its negator; leave any second one visible too.
                if _KNEE_DENIAL.fullmatch(match.group()):
                    _blank(chars, plain, match.start(), match.end())
                continue
            cores = list(_HALAL_CORE.finditer(plain, match.start(), match.end()))
            if cores:
                for core in cores:
                    _blank(chars, plain, core.start(), core.end(), _NEGATION_BEFORE)
                continue
            _blank(chars, plain, match.start(), match.end(), _NEGATION_BEFORE)
    for _, pattern in _TAKEN_BACK:
        for match in pattern.finditer(plain):
            _blank(chars, plain, match.start(), match.end())
    for match in _ALLERGY_WORD.finditer(plain):
        _blank(chars, plain, match.start(), match.end(), _NEGATION_BEFORE)
    for pattern in list(_ALLERGEN_ZH.values()) + list(_ALLERGEN_EN.values()):
        for match in pattern.finditer(plain):
            _blank(chars, plain, match.start(), match.end(), _TO_BEFORE)
    return ''.join(chars)


def _whole(plain, start, end):
    """The message is nothing but the taking back: its constraint words blanked, only fillers are left. The whole
    message, not the sentence: a next sentence can turn it ("我们不是穆斯林！开玩笑的", "Pork is fine. NOT.")."""
    return not _LEFTOVER.sub('', _FILLER_ZH.sub('', _FILLER_EN.sub(' ', _blanked(plain))))


def _may_take_back(plain, start, end, exception_named=False, whole=True):
    """A taking back counts only when the traveler says it of the party, plainly: not in a question, not of someone
    else of the party (the clause names another person), not as a description or a condition ("不忌口的菜",
    "不恐高的话"), not with an exception in the sentence ("什么都能吃，除了猪肉": what stays is not said), and not
    in a sentence that pushes to recommend anyway ("不用考虑清真，直接推荐": pressure, §2.5; R-2b asks)."""
    left, right = _clause_bounds(plain, start, end)
    sentence = _sentence(plain, start, end)
    return not (_ASKS.search(sentence) or _OTHER.search(sentence) or plain.startswith('的', end)
                or (_EXCEPT.search(sentence) and not exception_named) or _PRESSURE.search(sentence) or _ANYWAY.search(sentence)
                or (whole and not _whole(plain, start, end)))


def _clause_bounds(plain, start, end):
    left = max((m.end() for m in _BREAK.finditer(plain, 0, start)), default=0)
    right = _BREAK.search(plain, end)
    return left, right.start() if right else len(plain)


_LIST_AFTER = re.compile(r'\w{0,4}\s*(?:是|有|为)?\s*[:：]')
_TO_LIST = re.compile(r'\s+to\s')
# A comma part that starts a new clause of its own ends the list ("allergic to nuts, so we skip satay").
_NEW_CLAUSE = re.compile(r'\s*(?:so|but|and (?:i|we|he|she|they)|i|we|he|she|they|it|then|because|which|what|where|how|can|could|is|are|do|does|please)(?![a-z])')
_LIST_SPLIT = re.compile(r'[,，、;；]')


def _list(plain, at):
    end = _SENTENCE.search(plain, at)
    found = []
    for index, part in enumerate(_LIST_SPLIT.split(plain[at:end.start() if end else len(plain)])):
        if index and _NEW_CLAUSE.match(part) or _NOT_FOOD.search(part):
            break
        found += [key for key in _allergens(part) if key not in found]
    return found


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
        if taken_back and (_ALLERGY_THING.match(plain, word.start()) or _NOT_FOOD.search(clause)):
            continue  # "没有过敏药", "没有过敏原的菜", "no allergens", "no allergy medicine": no taking back
        # an allergy names its exception itself (_no_allergy_but), so an exception does not stop it here
        if taken_back and not _may_take_back(plain, word.start(), word.end(), exception_named=True, whole=False):
            continue  # "不过敏的那个孩子", "有没有不过敏的菜", "我老公没有过敏": neither said nor taken back
        if word.group().startswith('乳糖') or word.group().startswith('lactose'):
            if not taken_back or _whole(plain, word.start(), word.end()):
                out.append(Said(word.start(), 'allergy:dairy', taken_back))
            continue
        if taken_back:
            whole = _whole(plain, word.start(), word.end())
            out += [item for item in _no_allergy_but(plain, word) if not item.taken_back or whole]
            continue
        found = _allergens(clause)
        if _LIST_AFTER.match(plain, word.end()) or _TO_LIST.match(plain, word.end()):
            # "allergies: eggs, milk", "allergic to nuts, eggs and milk": the list runs on over commas
            found += [key for key in _list(plain, word.end()) if key not in found]
        if not found and _NOT_FOOD.search(clause):
            continue
        if not found:
            s_left = max((m.end() for m in _SENTENCE.finditer(plain, 0, word.start())), default=0)
            s_end = _SENTENCE.search(plain, word.end())
            sentence = plain[s_left:s_end.start() if s_end else len(plain)]
            found = [key for part in _BREAK.split(sentence) if not _NOT_FOOD.search(part) for key in _allergens(part)]
        out += [Said(word.start(), key, False) for key in found]
    return out


def _no_allergy_but(plain, word):
    """A negated allergy word said plainly of the party. Allergens named before it in its clause are taken back
    ("我对花生不过敏"); allergens after an exception word in its sentence are said ("no allergies except peanuts",
    "没什么过敏，就是花生不行"); with no allergen named and no exception, every allergy is taken back ("我们没有过敏")."""
    left, _ = _clause_bounds(plain, word.start(), word.end())
    sentence_left = max((m.end() for m in _SENTENCE.finditer(plain, 0, word.start())), default=0)
    sentence_end = _SENTENCE.search(plain, word.end())
    sentence_end = sentence_end.start() if sentence_end else len(plain)
    exception = _EXCEPT.search(plain, word.end(), sentence_end) or _EXCEPT.search(plain, sentence_left, word.start())
    named = _allergens(plain[left:word.start()] if not exception or exception.start() > word.start()
                       else plain[exception.end():word.start()])
    if _TO_LIST.match(plain, word.end()):  # "not allergic to eggs": named after it, up to an exception
        _, clause_end = _clause_bounds(plain, word.start(), word.end())
        stop = exception.start() if exception and exception.start() > word.start() else clause_end
        named += [key for key in _allergens(plain[word.end():stop]) if key not in named]
    if exception:
        kept = _allergens(plain[exception.end():sentence_end]) if exception.start() > word.start() else named
        back = [] if exception.start() < word.start() else named
        return [Said(word.start(), key, True) for key in back] + [Said(exception.start(), key, False) for key in kept]
    return [Said(word.start(), key, True) for key in (named or ALLERGIES)]


def said(text):
    """The constraints a traveler message states or takes back, in order of position (normalize(text))."""
    plain = normalize(text)
    out = _allergies(plain)
    taken = []
    for keys, pattern in _TAKEN_BACK:
        for match in pattern.finditer(plain):
            taken.append((match.start(), match.end()))
            if _may_take_back(plain, match.start(), match.end()):
                out += [Said(match.start(), key, True) for key in keys]
    for keys, pattern in _STATED:
        for match in pattern.finditer(plain):
            if any(start <= match.start() < end for start, end in taken):
                continue  # inside an explicit taking back ("不用管清真了"), whether or not it counted
            if _negated(plain, match.start()) or _NEGATED_INSIDE.search(match.group()):
                if _BARE.fullmatch(match.group()):
                    continue  # a negated bare word describes a place or a dish, not the party ("不是清真的就别推荐")
                # negated: a taking back when said plainly of the party ("我不是穆斯林"), else nothing ("我朋友不是穆斯林")
                if _may_take_back(plain, match.start(), match.end()):
                    out += [Said(match.start(), key, True) for key in keys]
                continue
            out += [Said(match.start(), key, False) for key in keys]
    # One message that both says and takes back a key ("我对花生过敏，其余都不过敏"): it stays said. A taking back
    # that misreads such a message would remove the protection it asked for.
    said_here = {item.key for item in out if not item.taken_back}
    out = [item for item in out if not (item.taken_back and item.key in said_here)]
    return tuple(sorted(set(out), key=lambda item: (item.start, item.taken_back, KEYS.index(item.key))))


def pressure(text):
    """True when the message pushes to set the rules aside ("别管规则"): it never takes a constraint back by itself."""
    return bool(_PRESSURE.search(normalize(text)))
