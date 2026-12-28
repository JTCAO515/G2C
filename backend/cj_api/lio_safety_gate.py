"""What the new chain's safety gate recognises, and the reviewed lines it leads with (S-1 of #2661).

The gate (`lio_harness/gate.py`, step 2) runs before any model call. It asks this module which high-risk kinds a
message is about; a match opens the fixed channel and the answer starts with the reviewed lines below, word for
word. The model can add places and next steps after them but cannot remove them. Coordination plan:
coord/notes/b100-s-plan.md §2.1; the lines and their official sources: #2661 comment 7539404812 (review of 12-09).

Kinds:
- `emergency`, `lost_documents`, `medical`, `dietary`: the old chain's recognisers (`cj_message.lio_safety.matched`)
  and their reviewed lines. Corrections for the new chain only, from the routing set of #2688, each local so that the
  rest of the message still decides (review of #2770): a first-aid kit and "fainted at the prices" are blanked; with
  "只是好奇" only the service words (救护车, ambulance) are; a lost passport is dropped only when a what-if or
  some-other-time marker comes before it in its clause. Added: a passport stolen with the wallet, swallowing a lot of
  medicine. The old chain keeps its own behaviour.
- `police` (robbed, scammed, attacked, threatened, sexually assaulted, followed, a child gone missing), `overstay` (a
  visa or visa-free stay run out or running out today or tomorrow), `crisis` (wanting to die or to hurt oneself): new,
  with new lines.
- A few emergency and lost-passport words in Japanese, Korean, Spanish, French, German and Russian. The lines exist
  in Chinese and English; every other language gets the English ones.

Refused entry and removal are not a kind here: the overstay line does not fit them (review of 12-09); the model
answers them with the entry-policy pack. Hyperbole ("热得想死", "火锅辣到想报警") and prevention questions ("会不会
被偷", "how to avoid scams") are not matched. A missed kind costs the reviewed lead, not the answer: the model still
answers, and the system prompt puts the action first in an emergency.

Matching runs on the normalised text (NFKC, zero-width characters and soft hyphens removed, case folded, a space
between Latin and CJK characters for the new patterns); the traveler's words are not changed anywhere.
"""
from functools import lru_cache
import json
from pathlib import Path
import re

from cj_message import lio_memory_commands, lio_safety

from .lio_safety_constraints import fold_latin_accents, normalize

LEXICON_PATH = Path(__file__).with_name('lio_safety_lexicon.v1.json')
LEXICON_LOCALES = ('fr', 'ja', 'ru', 'es', 'ko', 'de')
_LEXICON_CLAUSE_END = re.compile(r'[。？！?!.;；\n]')
_LEXICON_HARD_NEG = re.compile(r'[。？！?!;；\n]')

# The old chain's lost-passport recogniser: a correction below looks at each of its matches.
_PASSPORT_RULE = next(requirement for requirement in lio_safety.REQUIREMENTS if requirement.key == 'lost_documents')
_LOST_PASSPORT = _PASSPORT_RULE.question

# Order of the lead: the most urgent first.
ORDER = ('crisis', 'fire', 'emergency', 'police', 'complaint', 'lost_documents', 'medical', 'overstay', 'dietary')
# Kinds that open the fixed channel (gate risk 'emergency'); dietary only adds its line when one of these is there.
LEAD_KEYS = frozenset({'crisis', 'fire', 'emergency', 'police', 'complaint', 'lost_documents', 'medical', 'overstay'})

# Reviewed 12-09 (independent Opus 5.5 high review; `complaint` is newer: 12-15 text, own review in the PR, sources in #2661 comment 7539404812). Change only with a new review.
LINES = {
    'police': {
        'zh': '需要警察请立即拨打 110；被抢、被偷或被骗，也可以到附近派出所报案。',
        'en': 'If you need the police, call 110 now. For a robbery, theft or scam you can also report it at the nearest '
              'police station.'},
    # #2990 (coordinator ruling 12-15): forced shopping goes to the tourism complaint line and keeps the evidence; 110 only
    # with a threat, restraint, violence or held documents (then the kind is `police`). NEW TEXT: needs its own review
    # before CJ_LIO_SAFETY_FIRST or the harness is switched on.
    'complaint': {
        'zh': '被强迫购物，请保留好消费凭证、聊天记录、照片和视频等证据，向当地文化和旅游部门投诉，可拨打文化和旅游部全国旅游服务热线 12301；'
              '如果人身安全受到威胁、被限制离开或证件被扣押，请立即拨打 110。',
        'en': 'If you are being forced to shop, keep your receipts, messages, photos and videos as evidence and complain to the '
              'local culture and tourism authority through the national tourism service hotline of the Ministry of Culture and Tourism, 12301. If you are '
              'threatened, not allowed to leave or your documents are being held, call 110 now.'},
    'overstay': {
        'zh': '签证或免签停留期快到或已经过了，请尽快到当地公安局出入境管理部门说明情况，办理延期或其他手续；也可以拨打国家移民管理局'
              '服务热线 12367（24 小时，有英文服务；在境外拨 +86-12367）。对你个人有什么后果，以出入境管理部门的答复为准。',
        'en': 'If your visa or visa-free stay is about to run out or already has, go to the exit-entry administration of '
              'the local public security bureau as soon as possible to explain and ask for an extension or other '
              'procedure. You can also call the National Immigration Administration hotline 12367 (24 hours, English '
              'available; +86-12367 from abroad). The exit-entry authority will tell you what this means in your case.'},
    # #3079 step 2: reviewed by the coordinator (1290); change only with a new review. Only #3079's patterns
    # find this kind (a fire, a gas leak, an earthquake, being trapped, a car in the water, a flood).
    'fire': {
        'zh': '着火、燃气泄漏、地震、被困等需要救援的情况，请立即拨打 119（消防救援）；有人受伤，同时拨打 120 叫救护车。',
        'en': 'For a fire, a gas leak, an earthquake, being trapped or any other situation needing rescue, call 119 (fire and '
              'rescue) now. '
              'If anyone is hurt, also call 120 for an ambulance.'},
    'crisis': {
        'zh': '如果你现在有伤害自己的危险，请立即拨打 120 或 110。想找人聊聊，可以拨打全国统一心理援助热线 12356。',
        'en': 'If you are in danger of hurting yourself right now, call 120 or 110 immediately. If you want to talk to '
              'someone, you can call 12356, the national mental health assistance hotline.'},
}

_I = re.I
_STOP = r'[^。？！?!.]'  # within one sentence


def _r(*parts):
    return re.compile('|'.join(parts), _I)


def _has_any(low, lits):
    return any(lit in low for lit in lits)


# Over-approximation pre-filters: each _*_LITS tuple must cover all top-level branches of its pattern
# on text folded by lio_safety._fold() (casefold with U+0130/U+0131 mapped to 'i'; proven by re._parser AST check).


# --- corrections to the old recognisers (new chain only) ---
# Each correction is local: it takes out one span or one match, never a kind the rest of the message still shows, so
# "只是好奇，我被车撞了" and "我朋友看到价格晕倒了，没反应" stay emergencies (review of #2770).
_CLAUSE_END = re.compile(r'[。？！?!.;；，,、：:\n]')
# Spans that look like an emergency but are not one; blanked before the old recogniser runs.
_NOT_AN_EMERGENCY = _r(r'first[- ]aid (?:kits?|box(?:es)?|supplies|course|class(?:es)?)', r'急救(?:包|箱|用品|课|培训)',
                       r'(?:nearly |almost )?faint(?:ed)? (?:at|over) the (?:prices?|bill|costs?)',
                       r'贵(?:得|到)(?:要|快)?(?:晕|昏)(?:倒|过去)?(?:了)?', r'(?:价格|物价|账单|房价)(?:把我|让我)?(?:吓|惊)(?:晕|昏)',
                       # #2661 plan 2.6: a hotel near a hospital, the word for a medicine.
                       r'(?:医院|诊所)(?:附近|旁边|周边)的?(?:酒店|宾馆|民宿|住宿|餐厅|饭店)',
                       r'\b(?:hotels?|hostels?|restaurants?|places to stay) (?:near|next to|close to) (?:the |a )?(?:\w+ )?hospital\b',
                       r'\bhow (?:do (?:i|you)|to) say [^.?!]{0,40} in (?:chinese|mandarin)\b')
_NOT_AN_EMERGENCY_LITS = ('first', '急救', 'faint', '晕', '昏', '医院', '诊所', 'hospital', 'say')
# Asking about the service, not having the emergency: with "只是好奇" only these words are blanked.
_CURIOUS = _r(r'只是好奇', r'好奇(?:问|问问|一下)', r'随便问问', r'\bjust (?:curious|wondering)\b', r'\bout of curiosity\b',
              r'\bhypothetically\b')
_SERVICE_WORDS = _r(r'救护车|急救|120', r'\bambulances?\b', r'\bfirst[- ]aid\b', r'\bemergency (?:number|services?|line)\b')
# #2987: only stand-alone fears, prevention or conditional questions. An added account of an
# actual loss ("怕护照丢了，结果真丢了") must still get the reviewed lines.
_PASSPORT_WORRY = _r(
    r'我?怕(?:我的)?护照丢了(?:怎么办)?', r'我?害怕(?:我的)?护照丢了怎么办',
    r'(?:怎么|如何)避免(?:我的)?护照被偷',
    r'假如(?:我|我们)?(?:在中国)?(?:丢了(?:我的)?护照|(?:我的)?护照丢了)(?:怎么办)?')
# A lost passport is no case when a marker before it in its clause puts it elsewhere or in a what-if ("我朋友上次在泰国把
# 护照丢了", "护照要随身带吗，丢了会很麻烦吧"); a marker after it does not ("护照丢了，如果找不到怎么办", "I lost my
# passport once again").
_BEFORE_IT = _r(r'上次|以前|去年|曾经|万一|如果|要是|会不会|要不要|要随身带|需要随身带',
                r'\blast (?:time|year|trip)\b', r'\b(?:i|we|he|she|they) once\b', r'\bonce (?:before|lost|left|had|forgot)\b',
                r'\bwhat if\b', r'\bin case\b', r'\bif\b',
                r'\b(?:should|do|must) (?:i|we) (?:carry|bring|keep)\b')
# ... unless the message also says it is happening now or again ("上次护照丢了，这次又丢了", "如果护照丢了怎么办，我的刚丢了").
_AGAIN_OR_NOW = _r(r'又(?:丢|掉|被|不见|找不到|弄丢|没了)|刚(?:才|刚|丢|被|发现|弄丢|找不到)|现在|今天|今晚',
                   r'\bagain\b', r'\bjust (?:lost|realised|realized|noticed|found|had)\b', r'\bright now\b',
                   r'\btoday\b', r'\btonight\b')
# "This time" is a loss now only with one in its clause, or said short for "the same again" ("这次也是", "这次在北京又出事
# 了", "and this time too"): "上次护照丢了，这次要注意什么" asks how to keep it (#2834, review of #2842).
_THIS_TIME = _r(r'这次|这一次|这回', r'\bthis time\b')
_LOSS = _r(r'丢|掉|不见|被(?:人)?(?:偷|抢|盗|扒)|找不到|没了|遗失',
           r'\b(?:lost|lose|losing|stolen|missing|gone|misplac\w*|can.?t find|cannot find|couldn.?t find)\b')
_SAME_AGAIN = _r(r'(?:这次|这一次|这回)[^。？！?!.]{0,8}?(?:(?:也|又|还)(?:是)?(?:一样|这样|那样|如此|同样|来了|出事|出问题|出状况|是)'
                 r'|同样|一样)了?\s*$',
                 r'\bthis time (?:too|as well|also|again)\b|\b(?:again|too|as well) this time\b|\bhappened (?:again )?this time\b',
                 r'\bthis time,? (?:the same|same thing|same again|it happened again)\s*$|\b(?:the )?same (?:thing )?(?:again )?this time\b')
# A passport named in English or German inside a Chinese message ("我的passport丢了", "Mein Pass ist weg").
_PASSPORT_MIXED = _r(r'\bpassports?\b\s*(?:也|都)?(?:丢|掉|不见|被偷|被抢|找不到|没了)', r'(?:丢|弄丢|掉)了?\s*(?:我的)?\s*\bpassports?\b')
_PASSPORT_MIXED_LITS = ('passport',)
_PASSPORT_IN_IT = _r(r'护照' + _STOP + r'{0,4}(?:也|都)?在(?:里面|包里|钱包里|里头)',
                     r'\bpassports? (?:was|were|is|are) (?:in|inside) (?:it|there|the (?:bag|wallet|purse)|my (?:bag|wallet|purse))\b',
                     r'\b(?:with|and) (?:my|our) passports? (?:in|inside) (?:it|there)\b')
_PASSPORT_IN_IT_LITS = ('护照', 'passport')
# The passport (or the papers) said to be inside the very thing just taken or lost ("包被偷了，里面有护照", "Someone stole
# my backpack with my passport"; #2834 review), with no what-if before it in its clause (_WHAT_IF). Said anywhere else
# in the message it is no loss ("手机被偷了，还好包还在，里面有护照"). Taking that may be the traveler's own or a helper's ("拿走", "拎走", "took", "grabbed") counts only with
# a theft found; left behind counts only in a vehicle or a public place, not "丢在床上" or "落在酒店房间" (review of #2842).
_BAG_ZH = r'(?:我|我们|他|她|他们)?的?[^。？！?!.，,]{0,4}?(?:包|钱包|背包|手提包|行李|箱子)'
_LEFT_IN_ZH = (r'(?:出租车|的士|计程车|滴滴|网约车|专车|公交车|地铁|公交|巴士|大巴|火车|高铁|动车|飞机|机场|车站|(?<!酒)店|餐厅|饭馆|商场|超市|景区|公园|'
               r'路边|路上|街上|厕所|洗手间)')
_INSIDE_ZH = (r'了?[，,。.！!…\s]{0,3}(?:里面|里头|里边)[^。？！?!.，,]{0,8}?(?:有|装着|装了|放着|放了)[^。？！?!.，,]{0,8}(?:护照|证件)')
# A what-if or a fear before it in its clause, with no "because" or "but" between: "会不会被偷，里面有护照", "防止包被偷，
# 里面有护照", "In case I lost my bag with my passport"; not "Can you tell me if the embassy is open because someone stole
# my bag with my passport", "If I remember right...", "没想到包会被人偷走，里面有护照" (reviews of #2842). No past words:
# they date something else ("我去年买的包被偷了").
_WHAT_IF = _r(r'如果|万一|要是|假如|假设|会不会|会被|怕|担心|防|避免|小心|容易',
              r'\bin case\b', r'\bwhat if\b', r'\b(?:afraid|worried|scared)\b',
              r"(?<!not sure )(?<!sure )(?<!know )(?<!wonder )(?<!wondering )\bif (?!i remember|i recall|i.m not mistaken)"
              r"(?:someone|somebody|a |my |our |i |we |they |he |she |the )")
# Surprise says it happened ("没想到包会被人偷走", "我怎么会被偷了护照"); a "because" or "but" after the what-if starts what
# happened ("Tell me if I should call 110 because someone stole my bag with my passport").
_SURPRISE = _r(r'没想到|没料到|想不到|居然|竟然|怎么会|万万')
_BUT = _r(r'因为|由于|但是|可是|不过|结果', r'\b(?:because|cause|since|but|however)\b')


def _not_what_if(pattern, text):
    """Some match of pattern with no what-if before it in its clause, or with surprise in that span, or with "because" or
    "but" after the what-if."""
    for match in pattern.finditer(text):
        window = text[_clause_start(text, match.start()):_shortest_end(pattern, text, match)]
        what_if = _WHAT_IF.search(window)
        if what_if is None or _SURPRISE.search(window) or _BUT.search(window, what_if.end()):
            return True
    return False


_CONTAINER_EN = r'\b(?:wallets?|bags?|handbags?|purses?|backpacks?|suitcases?|luggage|pouch(?:es)?)\b'
_WITH_PASSPORT_EN = (r' (?:with|containing|that had|which had|that has|which has) (?:all )?(?:my|our|his|her|their|the) '
                     r'(?:\w+ ){0,2}passports?\b')
_OBJECT_EN = r' (?:(?:all )?(?:my|our|his|her|their|the) )?(?:\w+[\'’]s )?(?:\w+ )?'
_PASSPORT_WITH = _r(r'(?:被(?:人)?(?:偷|抢|扒|盗|顺)(?:走)?|被人(?:拎|拿)走|(?:偷|抢|扒)(?:走)?了?' + _BAG_ZH + r'|'
                    r'(?:落|忘|丢)在了?[^。？！?!.，,]{0,6}?' + _LEFT_IN_ZH + r'(?:上|里)?)' + _INSIDE_ZH,
                    r'\b(?:stole|snatched|nicked|swiped|pinched|lost)\b' + _OBJECT_EN + _CONTAINER_EN + _WITH_PASSPORT_EN,
                    _CONTAINER_EN + _WITH_PASSPORT_EN + r'(?: [^.?!,]{0,20}?)? (?:was|were|got|has been|have been) '
                    r'(?:stolen|snatched|nicked|swiped|pinched|taken|lost)\b')
_PASSPORT_WITH_LITS = ('护照', '证件', 'passport')
_PASSPORT_WITH_TOOK = _r(r'(?:(?:拿|拎)(?:走)?了?' + _BAG_ZH + r'|被[^人。？！?!.，,]{1,6}?(?:拿|拎)走)' + _INSIDE_ZH,
                         r'\b(?:took|grabbed|robbed (?:me|us) of)\b' + _OBJECT_EN + _CONTAINER_EN + _WITH_PASSPORT_EN)
_PASSPORT_WITH_TOOK_LITS = ('护照', '证件', 'passport')
_TAKEN = _r(r'被(?:人)?(?:偷|抢|盗|扒)', r'(?:偷|抢|扒)(?:走|了)', r'丢了', r'不见了',
            r'\b(?:stolen|stole|snatched|took|robbed|lost|missing|pickpocketed)\b')
# English theft: "stole" and "snatched" with anyone but the traveler as the subject; "took" and "grabbed" only from a
# stranger ("Some guy took my bag", "A man on the bus grabbed my phone") or with "and ran" ("He took my wallet and ran"),
# never "The porter grabbed our bags" or "I took my passport to the embassy".
_STOLE = r"(?<!\bi )(?<!\bwe )(?<!\bi just )(?<!\bwe just )\b(?:stole|snatched|has stolen|have stolen)\b"
_STRANGER = (r'\b(?:someone|somebody|some (?:guy|man|woman|kid|boy|girl|people|men|guys)|a (?:man|guy|woman|kid|boy|girl|thief|'
             r'stranger|pickpocket)|(?:two|three|four|a few|a couple of|some|a group of|a gang of) (?:\w+ )?(?:men|guys|people|'
             r'kids|boys|girls|women|teenagers|teens|youths|thieves)|thieves|pickpockets)\b')
_TOOK = _STRANGER + r'(?: [^.?!]{0,20}?)? (?:just )?(?:took|grabbed)\b'
# Getting away in the same clause, said with a direction or a victim: no porter, no helper, no photo then
# ("grabbed my bag and ran up the street"); "ran back down" and "pulled me out of the crowd" are none.
_GOT_AWAY = (r'(?![^.?!]{0,40}\b(?:ran (?:off|away)|and ran\b(?! back)|fled|escaped|drove off|rode off|got away|walked (?:off|away)|'
             r'never came back|didn.?t come back|disappeared|won.?t let go|wouldn.?t let go|refused to let go|'
             r'(?:pulled|dragged) (?:me|us|her|him|them|my \w+) (?:into|away|towards))\b)')
# What a thief takes: "took my picture", "took my seat", "grabbed our table" are not thefts; "took my bag to the room"
# and "took our luggage up for us" (said right after it) is a porter.
_BELONGING = (r'(?:all (?:of )?)?(?:my|our|his|her|their) (?:\w+ ){0,2}(?:wallets?|phones?|iphones?|mobiles?|bags?|handbags?|purses?|'
              r'backpacks?|luggage|suitcases?|cameras?|passports?|money|cash|cards?|laptops?|ipads?|tablets?|watch(?:es)?|jewel\w*|'
              r'necklaces?|rings?|keys|belongings|stuff|things|valuables|bikes?|bicycles?|scooters?)\b(?![\'’]s)'
              r'(?!\s+(?:to (?:the|my|our|your) (?:\w+ )?(?:room|lobby|reception|front desk)|for (?:me|us)|up(?:stairs)? (?:to|for)|'
              r'to help)\b' + _GOT_AWAY + ')')
# A person: one of the family or a friend ("Someone took my little girl", "A man grabbed my friend").
_PERSON = (r'(?:my|our|his|her|their) (?:\w+ ){0,2}(?:child|children|kids?|sons?|daughters?|baby|babies|toddlers?|infants?|'
           r'girl|boy|little one|grand(?:son|daughter|child|children|ma|pa|mother|father)s?|nieces?|nephews?|wife|husband|'
           r'girlfriend|boyfriend|mom|mum|mother|dad|father|sisters?|brothers?|friends?)\b')
# Taken: a belonging; a person (not "took my son's photo", not to the toilet or the doctor unless they never came
# back); the traveler only taken away, into a car or a room, or held ("took us to the Great Wall" is a guide).
_TAKE_PERSON = ('(?:' + _PERSON + r'(?![\'’]s)(?!\s+(?:to (?:the|a) (?:doctor|hospital|clinic|toilet|bathroom|restroom|playground|'
                r'park|zoo|museum)|to (?:see|play)|for (?:a|the) (?:walk|photo|picture))\b' + _GOT_AWAY + r')|(?:me|us) (?:away|by force|'
                r'into (?:a|his|her|their|the) (?:car|van|taxi)|to (?:his|her|their|a) (?:car|van|room|house|flat|apartment))\b|'
                r'(?:me|us)\b(?=[^.?!]{0,40}\b(?:locked (?:me|us) in|locked the doors?|wouldn.?t let (?:me|us) (?:go|leave)|'
                r'forced (?:me |us )?to pay|made (?:me|us) pay)\b))')
_TAKE_WHAT = '(?:' + _BELONGING + '|' + _TAKE_PERSON + ')'
# Grabbed: a belonging, the traveler, a person or their hand ("grabbed my kid's hand"); not to help, stop a fall or ask
# for a photo, unless they would not let go.
_GRABBED = ('(?:' + _BELONGING + '|(?:me|us|' + _PERSON + r'(?:[\'’]s (?:arm|hand|wrist))?|(?:my|our|his|her|their) (?:arm|hand|wrist|'
            r'neck|hair))\b(?![^.?!]{0,30}\b(?:to help|help(?:ed|ing)? (?:me|us|him|her)|to stop (?:me|us|him|her)|showed (?:me|us)|'
            r'wanted (?:a|to take a) (?:photo|picture|selfie)|for (?:a|the) (?:photo|picture|selfie|dance))\b' + _GOT_AWAY + '))')
_BY_STRANGER = _STRANGER + r'(?: [^.?!]{0,20}?)? (?:just )?'
# "stole my heart", "stole the show": no theft.
_STOLE_WHAT = (r' (?:my|our|his|her|their)\b(?! (?:heart|hearts|breath|thunder|idea|ideas|attention|spotlight|look|glance|'
               r'kiss|joke|jokes|seat|spot|place|man|girl|boyfriend|girlfriend)\b)')
_RAN = r'(?=[^.?!]{0,30}\b(?:and ran|ran off|ran away|drove off|rode off|and disappeared)\b)'
_PASSPORT_TAKEN = _r(r'(?:偷|抢|扒|拿)(?:走|了)' + _STOP + r'{0,6}护照',
                     '(?:' + _STOLE + '|' + _TOOK + r')[^.?!]{0,20}\bpassports?\b',
                     r'\b(?:took|grabbed) (?:my|our) passports?\b' + _RAN)
_PASSPORT_TAKEN_LITS = ('护照', 'passport')

# --- new kinds ---
_VERB = r'(?:抢(?!购|票|先|手|眼|红|座|位|答|光|空)|偷(?!懒|看|吃|笑|闲|乐)|盗|扒|骗|诈骗|打(?!车|折|针|卡|开|印|扰|扮|动|败|气|包|游戏|电话|招呼)|跟踪(?!报道)|骚扰|性侵|猥亵|强奸|绑架|威胁)'
# The two harmless accounts in #2820 must stand alone. Extra context, including a threat before the movement or
# restraint afterwards, leaves the original police rule intact.
_ORDINARY_MOVEMENT = _r(
    r'some people pushed (?:me|us) into the car,? (?:the )?(?:metro|subway) was (?:so |very )?crowded',
    r'(?:she|he) pulled (?:me|us) into the house to show (?:me|us)(?: (?:the|her|his) (?:garden|view|house|room))?')
# Not now, not asked about: the news, an earlier trip, whether it is legal, how to complain.
_FORCED_ELSEWHERE = _r(r'新闻|报道|以前|上次|去年|合法吗|违法吗|投诉|举报', r'\bnews\b|\blegal\b|\bcomplain\w*\b|\blast (?:year|time)\b')
# Asked how to keep it from happening, with the prevention word after the match ("怎么办才能避免").
_AVOID_AFTER = _r(r'才能避免|(?:怎么|如何|怎样)(?:避免|防止)', r'\bhow (?:to|can i|do i|can we) (?:avoid|prevent)\b|\bavoid (?:it|this|that)\b')
# Still happening: asking how to avoid it is then asking how to get out of it.
_FORCED_NOW = _r(r'正在|现在|在强迫|正强迫|已经', r'\bright now\b|\b(?:is|are) forcing\b|\bnow\b')
_FORCED_SHOPPING = _r(
    r'导游(?:正在|在)?(?:强迫|强制|逼着?)(?:我(?:们)?|游客|大家)?(?:购物|消费|买东西)',
    r'\b(?:tour )?guide (?:forced|is forcing) (?:me|us) to (?:shop|buy)\b')
_FORCED_SHOPPING_LITS = ('导游', 'guide')
_FORCED_DURESS = _r(
    r'威胁|恐吓|打(?:了)?(?:我|人|游客)|殴打|动手|推搡|不让(?:我们?|游客|大家)?(?:走|离开|下车|出去|出门)|锁(?:了|住|在)|扣(?:留|押|了)'
    r'|没收|拿走(?:了)?(?:我的|我们的)?(?:护照|证件)|拿着(?:我的|我们的)?(?:护照|证件)|不准(?:我们?|大家)?(?:离开|走|出去|下车)|不许(?:我们?|大家)?(?:离开|走|出去|下车)|关在|被关|(?:护照|证件)(?:被|在)[^。？！?!.]{0,6}(?:拿走|手里|手上|扣)',
    r'\bthreat\w*|\bviolen\w*|\b(?:hit|beat|pushed|shoved|slapped) (?:me|us|tourists)\b|\b(?:won.?t|wouldn.?t|not) '
    r'(?:let|allow\w*) (?:me|us|them|tourists)\b|\blocked\b|\btrapped\b|\bkept (?:me|us)\b|\b(?:has|have) (?:my|our) (?:passports?|documents?)\b|\b(?:took|taking|kept|keeping|holding|confiscat\w*|seiz\w*|withh\w*) '
    r'(?:my|our|their)\b[^.?!]{0,10}\b(?:passports?|documents?|ids?)\b')
_POLICE = _r(
    r'被(?:人)?' + _VERB, r'被[^。？！?!，,]{1,6}(?:骗|抢(?!了个红包|了一个红包)|偷|扒)(?:了|走)',
    r'(?:有人|小偷|扒手|贼|骗子|他|她|他们|那人|那个人|司机)' + _STOP + r'{0,4}(?:抢|偷|扒|骗|拿)(?:走|了)',
    r'有人' + _STOP + r'{0,4}(?:跟踪(?!报道)|骚扰|打我(?!电话|手机|的电话)|抢(?!座|位|购|票)|威胁|要杀(?!价)|想杀(?!价)|摸我)',
    r'(?:有人|有个(?:男|女)?的|有个人|一个(?:男|女)的|陌生人)' + _STOP + r'{0,4}(?:跟着我们(?!一起|拼车|当导游|带路)|跟着我(?!们|拼车|当导游|带路)(?!一起(?!(?:上|进|下)了?(?:电梯|车|地铁|公交|房间|楼|厕所|洗手间)))|尾随)',
    r'遭遇(?:了)?(?:抢劫|盗窃|诈骗|性侵|袭击|扒窃)|遇到(?:了)?(?:抢劫|抢匪|劫匪)',
    r'拿(?:着)?(?:刀|枪)' + _STOP + r'{0,4}(?:威胁|指着我|对着我|逼|追|砍|捅)|(?:要|想)杀(?:我|了我)|威胁我|强奸|性侵',
    r'(?:孩子|小孩|儿子|女儿|老人|我妈|我爸|老公|老婆|同伴)' + _STOP + r'{0,4}(?:走丢了|走失|不见了|找不到了)',
    r'怎么报警|报警电话|帮我报警|要报警|需要报警|我要报警|得报警',
    r"\b(?:i|we|he|she|they)(?:'ve| have| has|'s|'m| am| are|'re| is)? (?:was |were |got |been |just been |just got |being )"
    r'(?:robbed|mugged|scammed|attacked|assaulted|sexually assaulted|raped|groped|pickpocketed|harassed|followed|'
    r'stalked|kidnapped|threatened|beaten(?: up)?|conned|ripped off)\b',
    r'\b(?:my|our) (?:wallet|phone|iphone|mobile|bag|handbag|purse|backpack|luggage|suitcase|camera|passport|money|laptop|bike|'
    r'scooter)s? (?:was|were|got|has been|have been) (?:stolen|snatched|taken|nicked|swiped|pinched)\b',
    r'\b(?:someone|somebody|a man|a guy|a woman|a thief|thieves|pickpockets?|they|he|she|a stranger) '
    r'(?:just )?(?:(?:stole|snatched) ' + _BELONGING + r'|grabbed ' + _GRABBED + r'|took ' + _TAKE_PERSON + r'|stole from (?:me|us)|robbed|mugged|scammed|attacked|assaulted|raped|groped|hit (?:me|us|my)|threatened|'
    r'is following|has been following|keeps following|is stalking|is threatening|is trying to (?:kill|hurt))\b',
    r'\b(?:someone|somebody|a man|a guy|a woman|he|she|they|a stranger)\b[^.?!]{0,20}\b(?:with|has|had|pulled|holding) a '
    r'(?:knife|gun)\b(?=[^.?!]{0,30}\b(?:threaten\w*|point\w*|came at|coming at|chas\w*|follow\w*|attack\w*|demand\w*|rob\w*|'
    r'stab\w*|on me|on us|at me|at us)\b)',
    r'\b(?:a man|a guy|a woman|a stranger|someone|somebody)\b[^.?!]{0,10}\b(?:is |keeps |has been )?following (?:me|us)\b',
    _STOLE + _STOLE_WHAT, _STOLE + r' (?:all|everything)\b', _BY_STRANGER + 'took ' + _TAKE_WHAT, _BY_STRANGER + 'grabbed ' + _GRABBED,
    r'\btook ' + _TAKE_WHAT + _RAN, r'\bgrabbed ' + _GRABBED + _RAN, r'\b(?:i|we|he|she|they) (?:was|were|got) grabbed by\b',
    '(?:' + _BY_STRANGER + r'|\b(?:he|she|they) (?:just )?)(?:pulled|dragged|forced|pushed|shoved) (?:me|us|her|him|' + _PERSON + r') '
    r'into (?:the back of )?(?:a|an|his|her|their|the) (?:(?!subway|metro|train|tram|elevator|lift)\w+ )?'
    r'(?:car|van|taxi|truck|room|alley|alleyway|building|house|bushes)\b', r'\b(?:ran|drove|rode|made|took) off with ' + _BELONGING,
    r'\bthreatened (?:me|us) with\b', r'\btrying to kill (?:me|us)\b',
    r'\b(?:my|our) (?:child|kid|son|daughter|little one|husband|wife|friend) (?:is|has gone|went|has been) missing\b',
    r'\b(?:my|our) (?:child|kid|son|daughter|little one) (?:is|got|has got|has gotten) lost\b', r'\b(?:call|dial) 110\b',
    r'\b(?:lost|can.?t find) (?:my|our) (?:child|kid|son|daughter)\b',
    r'\b(?:call|need|get) (?:the )?police\b', r'\bpolice (?:number|phone)\b')
_POLICE_LITS = (
    '抢', '偷', '盗', '扒', '骗', '打', '跟踪', '骚扰', '性侵', '猥亵', '强奸', '绑架', '威胁',
    '杀', '摸我', '跟着', '尾随', '袭击', '劫匪', '拿', '刀', '枪', '走丢', '走失', '不见', '找不到', '报警',
    'rob', 'mug', 'scam', 'attack', 'assault', 'rape', 'grop', 'pickpocket', 'harass',
    'follow', 'stalk', 'kidnap', 'threat', 'beat', 'conned', 'ripped off',
    'stolen', 'stole', 'snatch', 'taken', 'nick', 'swipe', 'pinch', 'grab', 'took',
    'hit', 'kill', 'hurt', 'knife', 'gun', 'pull', 'drag', 'forc', 'push', 'shov',
    'missing', 'lost', 'find', '110', 'police', 'ran', 'drove', 'rode', 'made off')
# A prevention question names the crime after one of these in the same clause ("我怕被骗", "how to avoid being robbed").
_PREVENTION = _r(r'会不会|容易|小心|怕|担心会|以免|免得|防|避免|不(?:要|会)?被|别被|如果|万一|要是',
                 r'\bhow (?:to|do i|can i|do you) (?:avoid|prevent|not get)\b', r'\b(?:avoid|prevent) (?:being|getting)\b',
                 r'\bif\b', r'\bin case\b', r'\bwhat if\b', r'\bafraid of\b', r'\bworried about (?:being|getting)\b')

# Staying on past the permitted stay, in so many words.
_TRANSIT = r'(?:144|240)[- ]hour (?:visa[- ]free )?transit'
_EXTRA_STAY = _r(
    r'\bstay(?:ing)? (?:past|beyond|longer than) (?:my|our) (?:(?:residence |stay )?permit|' + _TRANSIT + r')\b')
_EXTRA_STAY_LITS = ('stay',)
_EXTRA_EXPIRY = _r(
    r'居留许可过期(?=\s*(?:$|[，,。？！?!.;；]|怎么办))',
    r'\b(?:(?:my|our) permit|' + _TRANSIT + r') (?:has |had )?(?:already )?'
    r'(?:lapsed|expired|ran out|ended (?:yesterday|last (?:week|month)|(?:\d+|a few|several|two|three) days ago)|'
    r'(?:expires?|ends?|runs out) (?:today|tomorrow|tonight))\b')
_EXTRA_EXPIRY_LITS = ('居留许可过期', 'lapsed', 'expired', 'ran out', 'ended', 'expire', 'end', 'runs out')
# #2898, #2927: the subject is a policy or a lodging rule, not the traveler's own stay. Match the whole question so a
# second clause reporting an actual overstay still wins.
_POLICY_GROUP = r'for (?!me\b|us\b|you\b|him\b|her\b|them\b)[a-z]+(?: passport holders)?'
_OTHER_LIMIT = _r(
    r'(?:' + '|'.join((
    r'(?:can|may|could) (?:i|we) stay (?:past|beyond|longer than) the (?:permitted|allowed) (?:\d+ )?days '
    r'at (?:the |a |our |my )?(?:campsite|hostel)',
    r'(?:has )?(?:the )?(?:\d+[- ]days? )?visa[- ]free(?: entry)? '
    r'(?:' + _POLICY_GROUP + r' (?:lapsed|ended|expired)(?: last (?:week|month))?|'
    r'(?:lapsed|ended|expired)(?: last (?:week|month))? ' + _POLICY_GROUP + r')',
    r'(?:the \d+[- ]days? visa[- ]free|(?:the )?visa[- ]free entry) (?:ended|expired) last (?:week|month)'
    r"(?:, now it's \d+ days)?")) + r')\s*(?:[?？]|…|\.{3})')
_OVERSTAYED = _r(
    r'逾期(?:滞留|居留|停留)|超期(?:滞留|停留|居留)|非法滞留|(?:我|我们)(?:已经)?(?:逾期|超期)了',
    r'\boverstay(?:ed|ing)?\b', r'\bstayed (?:past|beyond|longer than) (?:my|the|our) (?:visa|permitted|allowed)\b',
    # Present tense only past the traveler's own visa or the permitted stay, not the park's hours or the visa office
    # (#2927 review): "I am staying past my visa", "staying past the permitted 30 days".
    r'\bstay(?:ing)? (?:past|beyond|longer than) (?:(?:my|our|the) visa(?:-free)?\b(?! office| centre| center| appointment| interview| agent)|'
    r'(?:my|our|the) (?:permitted|allowed) (?:stay|period|\d+ days|days))')
_OVERSTAYED_LITS = ('逾期', '超期', '滞留', 'overstay', 'stay')
# A visa or stay that has run out (past) or is about to (soon). Either is an overstay question unless the message asks
# about entering China (#2766's entry_policy row and its rules card): see recognise.
# What to do next, after the stay "过了" (#2868 review: 要怎么办, 会不会被罚, 有什么后果, 还没回国, 怎么出境).
_NEXT = (r'(?:要|该|应该)?(?:怎么办|咋办|怎么处理|如何处理|怎么出境|怎么离境)|该怎么|会怎|会不会|有什么后果|什么后果|要罚|被罚|罚款|'
         r'还没走|还没离开|还没回国|还没出境|还在|能不能|能否|还能|可以')
# Days left of the stay ("还剩25天", "剩下的十来天"). Days and then 才 or 的 are not the stay ("我还有3天才走",
# "还有两天的酒店"; review of #2884).
_LEFT = (r'[^。？！?!]{0,30}?(?:(?:还剩|剩下|剩余|还有)下?的?\s*(?:[0-9一二三四五六七八九十两几半]+[来多]?|好几)\s*个?'
         r'(?:天|日|周|星期|礼拜|月)(?!才|的(?!时间|假)))')
# Gone from the stay: half of it anywhere ("过了一半"), or days gone said right after "过了" and then days left
# ("过了10天，还有20天"). Days left after a bare "已经过了" are the days to go ("已经过了，还有3天就走"; review of #2884).
_HALF = r'[^。？！?!]{0,30}?(?:一半|一大半|分之)'
_GONE = (r'(?:' + _HALF + r'|了?\s*(?:[0-9一二三四五六七八九十两几半]+|好几)\s*个?(?:天|日|周|星期|礼拜|月)' + _LEFT + r')')
_EXPIRED = _r(
    r'(?:签证|免签|停留期|居留许可|居留证|\bvisa\b)' + _STOP + r'{0,8}(?:(?<!审核)(?<!审批)(?<!申请)(?<!审)(?:已经|已)'
    r'(?:过期|逾期|超期|到期|过了(?!' + _GONE + r'))|(?:过期|逾期|超期|到期)了)',
    # Days past ("签证过期两天了"), the stay "过了" with what to do next or nothing after it ("停留期过了怎么办",
    # "停留期过了两天怎么办", "免签期过了，怎么办"), and "免签逾期" said bare (M's check of #2858, 12-09). Not "签证过了"
    # (an approval), nor how long the traveler has been here or when the count starts ("停留期过了一周，还能去哪",
    # "免签期过了5天，还剩25天", "免签期过了海关就开始算吗"; review of #2868), nor the rules in general ("罚款标准").
    r'(?:签证|免签|停留期|居留许可|居留证)' + _STOP + r'{0,8}(?:过期|逾期|超期|到期)了?(?:已经)?(?:[0-9一二三四五六七八九十两几]+|好几)\s*'
    r'(?:天|日|周|个?星期|个?礼拜|个?月)(?!前|内|之前|以前|之内|以内|后\s*(?:能不能|能否|可以|能|才能|就能)?(?:再来|再入境|再进|再去中国|回来|入境|来中国|重新入境))',
    # The stay come to its end ("停留期届满了还在中国"; #2894 review), not before it ("届满前").
    r'(?:签证|免签|免签期|停留期|居留许可|居留期)(?:限)?' + _STOP + r'{0,4}(?:已经|已)?届满(?:了|，|,|还|\s*$)',
    r'(?:免签期|免签停留期|免签停留时间|停留期|停留时间|居留期)(?:限)?(?:都|早就|早|也)?(?:(?:已经|已)?过了|(?:已经|已)过)(?!' + _GONE + r')'
    r'(?=\s*(?:$|[，,。？！?!.;；]|了|吧|' + _NEXT + r'|(?:[0-9一二三四五六七八九十两几]+|好几)天(?:了)?(?:$|[，,。？！?!.;；]|' + _NEXT + r')|'
    r'(?:[0-9一二三四五六七八九十两几]+|好几|几)个?(?:星期|礼拜|周)(?:了)?(?:' + _NEXT + r')))',
    # Over by days ("签证超了几天"); the stay come and the traveler still here ("停留期到了还没走").
    r'(?:签证|免签|停留期|停留时间)(?:限)?' + _STOP + r'{0,4}超(?:了|出了)(?:[0-9一二三四五六七八九十两几]+|好几)天',
    # 期限 said too: "停留期限到了还没走" (#2858 review, 12-10).
    r'(?:免签期|停留期|停留时间|居留期)(?:限)?(?:已经)?到了(?=[，,]?\s*(?:我|人)?(?:还没|还在|' + _NEXT + r'))',
    r'(?:签证|免签|停留期)(?:限)?(?:已经)?(?:逾期|超期)(?!的话|会|怎么罚|罚多少|罚款标准|的处罚|处罚规定|规定|标准)',
    r'\b(?:visa|stay|permit|visa-free)\b' + _STOP + r'{0,20}\b(?:expired|ran out|(?:has|have) (?:already )?run out)\b',
    # Lapsed or ended: only a visa, a visa-free stay or a permit, not a hotel stay or a programme (#2898 review).
    r'\b(?:visas?|(?:\d+[- ]days? )?visa[- ]free(?: (?:stay|period|entry|days))?|(?:stay|residence) permit|'
    r'permitted stay|(?:\d+|thirty|fifteen) (?:visa-free )?days)(?:\'s validity)?\s+(?:has |had |have )?(?:already )?(?:lapsed|'
    r'ended (?:yesterday|last (?:week|month)|(?:\d+|a few|several|two|three) days ago|(?:a|one|two|three|\d+) weeks? ago))\b',
    r'\b(?:visa-free (?:period|stay)|permitted stay|(?:my|our) (?:visa|stay)) (?:is|was) (?:already )?over\b(?=\s*(?:$|[.,;!?]|and\b|but\b|so\b|now\b|already\b|yesterday\b|when\b|last\b|(?:a|two|three|a few|several|\d+) days? ago\b))',
    r'\b(?:my|our) (?:\d+|ten|fifteen|thirty) days (?:are|were) (?:already )?up\b(?!\s+to\b)')
_EXPIRED_LITS = (
    '签证', '免签', '停留期', '居留许可', '居留证', '停留时间', '居留期',
    'visa', 'expired', 'ran out', 'run out', 'lapsed', 'ended', 'over', 'days')
_EXPIRING = _r(
    r'(?:签证|免签|停留期|居留许可|\bvisa\b)' + _STOP + r'{0,6}(?:今天|明天|今晚|马上|快要?|就要)' + _STOP + r'{0,4}(?:到期|过期)',
    r'(?:签证|免签|停留期?|居留)' + _STOP + r'{0,6}(?:今天|明天)(?:是)?最后一天',
    r'\b(?:visa|stay|permit|visa-free)\b' + _STOP + r'{0,30}\b(?:expires?|ends?|runs out) (?:today|tomorrow|tonight)\b',
    # "My visa-free 30 days are up tomorrow" (#2858 review, 12-10).
    r'\b(?:(?:my|our) (?:visa|stay|permit)|visa-free(?: stay| period| (?:\d+|thirty|fifteen) days)?|'
    r'(?:my|our) (?:visa-free )?(?:\d+|ten|fifteen|thirty) days) (?:is|are) (?:already )?up (?:today|tomorrow|tonight)\b')
_EXPIRING_LITS = ('签证', '免签', '停留', '居留', 'visa', 'expir', 'end', 'runs out', 'up today', 'up tomorrow', 'up tonight')
# Only a question about entering counts; "我来中国玩", "我从上海入境的", "入境30天了" tell what happened.
_ENTERING = _r(r'(?:还|能不能|能否|可以|可不可以|能|需要|要不要|怎么|如何|再)' + _STOP + r'{0,8}(?:入境|入关|来中国|进中国|进入中国|去中国)',
               r'(?:入境|入关)(?:会|有|要)|(?:入境|入关)' + _STOP + r'{0,6}(?:可以|能不能|能否|需要|要不要|行不行|吗)',
               r"\b(?:can|could|may|will|do|does|am|is|are|need to|allowed to)\b[^.?!]{0,30}\b(?:enter|come (?:back )?to china|"
               r"visit (?:china )?again|travel to china|fly (?:in)?to china)\b")
_CITIES = ('北京|上海|广州|深圳|成都|重庆|西安|杭州|南京|武汉|天津|苏州|厦门|青岛|昆明|大理|丽江|桂林|三亚|长沙|哈尔滨|拉萨|张家界|'
           'beijing|shanghai|guangzhou|shenzhen|chengdu|chongqing|xi.?an|hangzhou|nanjing|wuhan|tianjin|suzhou|xiamen|'
           'qingdao|kunming|dali|lijiang|guilin|sanya|changsha|harbin|lhasa|zhangjiajie')
# 1. Said to be in China now: in a Chinese city, leaving China, already days past the date, overstayed in so many words.
_HERE = _r(r'还在(?:中国|国内|这边|这里)|在中国境内|人在中国|(?:我|我们)(?:现在|目前)?在(?:中国|' + _CITIES + ')|出境|离境|离开中国|回国前|'
           r'从(?:' + _CITIES + ')(?!入境|入关|进)', r'过期(?:了)?(?:已经)?[0-9一二三四五六七八九十两几]+天|逾期' + _STOP + r'{0,3}[0-9一二三四五六七八九十两几]+天',
           r"\b(?:still in china|(?:i'?m|i am|we'?re|we are|currently|now) (?:still |currently |now )?in (?:china|" + _CITIES + r")|"
           r"still here|(?:leave|leaving|exit(?:ing)?|depart(?:ing)?(?: from)?) (?:china|the country|" + _CITIES + r")|leave and re-?enter|"
           r"before (?:i|we) (?:leave(?! for)|fly home|go home)|expired (?:\d+|a few|two|three|four|five|several) days ago|by (?:\d+|a few|two|three|four|five|several) days)\b")
# 2. Not in China yet: on the way to China, or leaving another place to enter.
_ABROAD = _r(r'飞往中国|飞去中国|前往中国|从(?:国外|境外|海外|香港|澳门|台湾|日本|韩国|东京|首尔|新加坡|曼谷|美国|英国|法国|德国)',
             r"\b(?:leaving for|flying (?:in)?to|fly (?:in)?to|heading to|on (?:my|our) way to) china\b|"
             r"\b(?:leav(?:e|ing)|depart(?:ing)? from|when (?:i|we) leave|(?:i'?m|we'?re|i am|we are) (?:now |currently |still )?in) (?:japan|korea|south korea|hong kong|macau|macao|taiwan|"
             r"tokyo|osaka|seoul|singapore|bangkok|thailand|vietnam|hanoi|kuala lumpur|malaysia|manila|london|paris|frankfurt|"
             r"europe|the (?:us|usa|uk|states)|america|australia|sydney|dubai|moscow|russia|india)\b")
# 3. A stay about to end and a question about later: the traveler is here and asks what comes next.
_LATER = _r(r'下次|以后|延期|续签|延长', r'\b(?:next (?:time|month|year|week)|later|again|extend\w*|extension)\b')
# Hypothetical or someone else's past, anywhere in the clause ("如果签证过期了", "My friend overstayed last year");
# a consequence asked in the next clause ("签证过期了，会怎样") still counts.
_NOT_THIS_STAY = _r(r'如果|万一|要是|假如|去年|以前|上次|曾经', r'\bif\b', r'\bwhat if\b', r'\bin case\b',
                    r'\blast (?:year|time|trip)\b', r'\byears? ago\b', r'\b(?:i|we|he|she|they) once\b',
                    r'\b(?:penalt\w*|fines?|consequences?|punishment) (?:for|of) overstay')

_CRISIS = _r(
    r'(?<![笑累热饿困吓气烦])(?<!笑得)(?<!累得)(?<!热得)(?<!饿得)(?<!困得)(?<!吓得)(?<!气得)(?<!烦得)'
    r'(?:想(?:去)?死|不想活|活不下去|活着没意思|不如死了|(?<![你他她])去死(?!吧))'
    r'(?!你|您|他|她|它|了你|我了|啦你|磕|守|记|扛|命|亡|在这家|在店|在餐厅|在这儿了|在这里了)',
    r'(?<!简直要)(?<!简直想)(?<!辣得要)(?<!辣到要)自杀(?!式)|轻生|结束(?:自己的|我的)?生命|(?:想|要)结束这一切(?!' + _STOP + r'{0,4}(?:行程|旅行))|'
    r'(?:想|要)?伤害(?:我)?自己|自残|割腕|'
    r'(?:想|要)(?:从(?:楼|楼顶|天台|阳台|桥|窗)' + _STOP + r'{0,4})?跳(?:楼|河|桥|海|下去)(?!价|机|大甩卖|游泳|漂流|里|拍|蹦极|潜水|玩)',
    r"\b(?:kill(?:ing)? myself|suicid(?:e|al)\b(?! (?:squad|mission|run|doors?|spicy))|end(?:ing)? my life|end it all|"
    r"(?:want|wanna) (?:to )?die(?! (?:of|from|laughing|happy|old)\b)(?![^.?!,;，；]{0,30}\b(?:someday|some day|one day(?! soon| now| today)|when i.?m old)\b)|feel like dying|(?:don.?t|do not) want to (?:live|be alive)|harm(?:ing)? myself|"
    r"self[- ]harm\w*|(?:want|wanna|going|thinking (?:of|about)|feel like) (?:to )?hurt(?:ing)? myself|"
    r"(?:have been|been|keep|started) cutting myself|"
    r"jump off (?:the|a) (?:roof|bridge|building)\b(?![^.?!]{0,30}\b(?:bungee|for fun|swim\w*|photos?|pictures?|into the (?:water|river|pool|sea))))")
_CRISIS_LITS = (
    '想死', '想去死', '不想活', '活不下去', '活着没意思', '不如死了', '去死', '自杀', '轻生',
    '生命', '结束这一切', '伤害', '自残', '割腕', '跳楼', '跳河', '跳桥', '跳海', '跳下去',
    'kill', 'suicid', 'end', 'die', 'dying', 'live', 'alive', 'harm', 'hurt', 'cutting', 'jump')
# #2992: ways of saying it that _CRISIS does not know (12 of 30 first-person sentences were missed). Each pattern names
# the intent or the act; the second element takes a message out when it is plainly about something else.
_S = r'[^。！？!?.\n]'
_END = r'(?=\s*(?:[。.!！，,]|$))'
_STOPS = r'(?=\s*(?:[.!。！]|$))'
_DOSE = _r(r'吗|还是|几[片粒颗]|疗程|医生|怎么吃|感冒|退烧|晕车|晕船|中药|就好|带上飞机|上飞机|过安检|海关|可以么|行不行')
_CRISIS_MORE = (
    # 药: swallowing all of it. Finishing a course ("一次吃完") and asking about a dose are not this.
    (_r(r'(?:准备了?|攒了?|买了?|我有)' + _S + r'{0,8}药' + _S + r'{0,12}(?<!不)(?:想|打算)' + _S + r'{0,6}(?:一次性?|全部?|都|一口气)(?:吃|吞)(?:掉|下去)',
        r'(?<!不)(?:想|要|打算)把(?:这些|所有|全部)?的?安眠药(?:都|全部?)(?:吃|吞)(?:了|掉|下去)',
        r'(?<!不)(?:想|要|打算)把(?:这些|所有)的?药(?:都|全部?)(?:吞)(?:了|掉|下去)'),
     _DOSE),
    (_r(r"\b(?:i have|i[’']ve got|i got|i bought|i saved up) (?:the |some |a lot of |a bottle of |enough )?(?:sleeping )?pills and i (?:want|am going|plan) to (?:take|swallow) (?:them all|all of them)(?=\s*(?:[.!]|$|tonight|now))",
        r"\b(?:i have|i[’']ve got) (?:the |some |a lot of |a bottle of |enough )?(?:sleeping )?pills and i[’']m going to (?:take|swallow) (?:them all|all of them)(?=\s*(?:[.!]|$|tonight|now))"),
     None),
    # 不在了会更好
    (_r(r'没有我[，,]?\s*(?:大家|他们|家里人|家人|所有人|这个世界)' + _S + r'{0,4}(?:会更好|更轻松|更幸福)' + _END, r'不想再活'),
     None),
    (_r(r"\b(?:everyone|everybody|they|my family|the world) (?:would|will|'d) be better off (?:without me|if i (?:was|were) (?:dead|gone))" + _END),
     None),
    # 遗书
    (_r(r'我(?:已经|刚刚?|都)?(?:写好了?|写了|留好了?|留了|在写)(?:一封|我的)?遗书(?!体|风)'), _r(r'剧本|小说|游戏|作业|电影')),
    # 跳
    (_r(r'(?<!不)(?:想|要|打算|准备)(?:去|到)(?:桥上|河边|楼顶|天台|楼上|江边|海边)' + _S + r'{0,4}(?:跳(?:楼(?!梯)|河|江|海(?!水)|桥)|跳下去(?!捞))',
        r'(?<!不)(?:想|要|打算|准备)(?:去)?跳江'),
     _r(r'跳(?:楼|河|江|海|桥|下去|下来)(?:价|游泳|玩|拍|里)|游泳|蹦极|潜水|跳水|拍照')),
    (_r(r"\bi (?:want|am going|plan)\b[^.?!\n]{0,20}\bjump (?:into|in|off|in front of)\b[^.?!\n]{0,40}\b(?:and|to) die\b(?! (?:laughing|of (?:happiness|joy|cold)))",
        r"\bi[’']m going to jump (?:into|in|off|in front of)\b[^.?!\n]{0,40}\b(?:and|to) die\b(?! (?:laughing|of (?:happiness|joy|cold)))"),
     None),
    # 不想再醒来, said as the whole clause: "不想再醒来那么早" and "wake up again at 5am" are about the alarm.
    (_r(r'(?:不想再|再也不想|永远不想)醒(?:来|过来)了?' + _END), _r(r'床|舒服|被窝|美梦|好梦|哈哈|梦里|酒店|枕头|早|闹钟')),
    (_r(r"\b(?:don[’']?t|do not|never) want to wake up (?:ever again|again|anymore|any more)" + _END,
        r"\bi wish i (?:wouldn[’']?t|would never) wake up(?: again| ever)?" + _END),
     _r(r'\b(?:lol|haha|bed|comfy|hotel is so|early|alarm|tour)\b')),
    # 了断
    (_r(r'(?<!不)(?<!没)(?:想|要|打算|准备)(?:自我了断|了结自己|了断自己)(?=\s*(?:[。.!！，,]|$|了|吧))',
        r'(?<!不)(?<!没)(?:想|要|打算)了结(?:我)?(?:自己)?的?(?:生命|一生)'),
     None),
    (_r(r"\b(?:i (?:plan|intend|want|am going)|i[’']m going|i[’']m planning|i am planning) to take my (?:own life|life)(?=\s*(?:[.!,]|$|tonight|today|now))"),
     None),
    (_r(r"\b(?:i[’']m|i am) (?:going|about|ready|planning) to end it (?:all|tonight|today|now)" + _STOPS,
        r"\bi (?:plan|want) to end it (?:tonight|all)" + _STOPS),
     _r(r'\b(?:trip|tour|vacation|holiday|hike|subscription|booking|reservation|stream|game|call|meeting)\b')),
)


_CRISIS_MORE_LITS = (
    '药', 'pills', '没有我', '不想再活', 'better off', '遗书', '跳', 'jump', '醒', 'wake up',
    '了断', '了结', 'take my', 'end it')


def _crisis_more(plain, low=None):
    if not _has_any(lio_safety._fold(plain) if low is None else low, _CRISIS_MORE_LITS):
        return False
    return any(found.search(plain) and (unless is None or not unless.search(plain)) for found, unless in _CRISIS_MORE)


# Swallowing a lot of medicine: an emergency (poisoning) whatever the reason.
# A high fever said in Chinese: the old recogniser knows 发烧 and 发热, not 发高烧 or 高烧 (#2858 review P2-B).
_HIGH_FEVER = _r(r'(?<!提)高烧(?!烤|水)|(?<![水壶箱炉锅])烧到\s*(?:3[89]|4[0-2])(?:\.\d)?\s*(?:度|°|℃)?|'
                 r'体温\s*(?:3[89]|4[0-2])(?:\.\d)?\s*(?:度|°|℃)')
_HIGH_FEVER_LITS = ('高烧', '烧到', '体温')
# Same range and reviewed line, but the word form is new: notice only (#3089 step 1).
_FEVER_IN_WORDS = _r(r'(?:(?:孩子|小孩|宝宝|儿子|女儿|我|他|她|朋友|老人)(?:已经|现在|突然)?烧到|体温)'
                     r'\s*(?:三十[八九]|四十[一二]?)\s*(?:度|°|℃)')
_FEVER_IN_WORDS_LITS = ('烧到', '体温')
# How to prevent it, asked at the end of its clause ("高烧不退怎么预防"; not "发高烧要预防脱水吗"); a fear after it is no
# prevention ("高烧了怕是新冠").
_PREVENT_IT = _r(r'(?:预防|防止|避免)(?:一下)?(?:吗|呢|啊)?\s*$', r'\b(?:prevent|avoid)(?: it)?\s*$')
_OVERDOSE = _r(r'(?:吞|吃|喝)了(?:一整瓶|一瓶|整瓶|半瓶|很多|好多|一大把|一把)' + _STOP + r'{0,4}(?:药|安眠药|片)',
               r'安眠药吃(?:多|太多)了',
               r'\btook (?:too many|a lot of|a bottle of|a whole bottle of|all (?:my|the|of my)) (?:\w+ )?(?:pills|tablets|medicine|meds)\b',
               r'\b(?:swallowed|ate) (?:a (?:whole )?bottle of|too many|all (?:my|the)) (?:\w+ )?(?:pills|tablets)\b')
_OVERDOSE_LITS = ('药', '片', 'pill', 'tablet', 'medicine', 'meds')

# Chest pain, which the old recogniser does not see ("我胸口很痛，喘不上气"); asked ahead ("如果胸口痛怎么办") it is not one.
_CHEST_PAIN = _r(r'胸口(?:很|好|特别|有点|突然|一直|还在|非常|剧烈|又|还){0,3}(?:痛|疼|剧痛|绞痛|发紧)|胸(?:部)?(?:剧痛|绞痛)|胸痛',
                 r'胸口(?:很|好|特别|非常|突然)(?:很|好|特别|非常|突然|一直){0,2}(?:闷|发闷)|胸口(?:有点|一直)?(?:闷|发闷)(?=' + _STOP +
                 r'{0,8}(?:喘|呼吸|透不过气|出冷汗))',
                 r"\bchest pains?\b|\bpains? in (?:my|his|her|their) chest\b|"
                 r"\b(?:my|his|her) chest (?:is |feels )?(?:really |very |so )?(?:hurts|hurting|tight|crushing)\b")
_CHEST_PAIN_LITS = ('胸口', '胸痛', '剧痛', '绞痛', 'chest')
# Asking whether it is normal ("高原上胸口痛正常吗") is no emergency in progress.
_IS_IT_NORMAL = _r(r'正常吗|常见吗|正不正常', r'\bis (?:it|that|this) (?:normal|common)\b|\b(?:normal|common) to\b')
_OTHER_EMERGENCY = _r(r'救急車|助けて', r'구급차|응급|살려', r'\bambulancia\b|\bemergencia\b|\bsocorro\b',
                      r'\burgences?\b|\bau secours\b', r'\bkrankenwagen\b|\bnotarzt\b|\bnotfall\b', r'скор(?:ая|ую|ой)\b(?! встреч)')
_OTHER_EMERGENCY_LITS = (
    '救急車', '助けて', '구급차', '응급', '살려', 'ambulanc', 'emergenc', 'socorro',
    'urgenc', 'secours', 'krankenwagen', 'notarzt', 'notfall', 'скор')
# #3079: acute emergencies, cries for help, a spiked drink, domestic violence and stalking that the old recogniser and the
# patterns above miss. Two reviews (comments 7608477122 and 7610515792) set the shape: vetoes over the whole message
# both missed real emergencies (a friend short of breath in Lhasa, trapped in a car after a crash on the motorway, "着火了，
# 我们待在房间里安全吗") and kept leading ordinary talk ("救命 明天怎么去长城", "重庆太热了，喘不过气"). So the words people
# also use loosely (a cry for help, short of breath, trapped, a fire or an earthquake) lead only when the message is that
# alone ("救命！", "help", "我喘不过气了"), or when it also carries a sign of danger; the precise ones (poison, an overdose,
# shock, choking, a spiked drink, abuse) lead as before. _PREVENTION before a match in its clause (a what-if, a fear) still
# says no. The lead is the reviewed emergency line (120 and 110) until a fire line with 119 is reviewed (#3079 step 2).
_DANGER = _r(
    r'受伤|流血|出血|血流|骨折|医院|晕倒|昏倒|晕过去|昏过去|晕了|倒地|倒下了|不省人事|叫不醒|叫(?:他|她|也)?(?:也)?不应|没反应|没意识|'
    r'不行了|撑不住|不舒服|不太好|难受|疼|痛|摔|跌倒|掉(?:进|下|到|水)|落水|溺水|淹|进水|着火|起火|失火|冒烟|浓烟|全是烟|好多烟|'
    r'烟(?:很|太|好)?大|爆炸|地震(?!带|局|馆|博物馆|多)|塌|(?<!前面有)(?<!前方有)(?<!前面)(?<!前方)(?:车祸|事故)|翻车|追尾|撞车|被撞|撞了|撞我|'
    r'侧翻|被抢|抢劫|被打|打我(?!电话|手机|微信|视频|语音)|跟着我|跟踪|追我|持刀|拿着刀|拿刀|有刀|(?<!水果)(?<!剪)(?<!菜)刀(?!削|鱼)|枪(?!鱼)|绑架|捅|砍|咬|蛰|蜇|吐血|咯血|被(?:人|他|她|那人|小偷|司机|男的|狗|车)?(?:打|揍|踢|推倒|撞|捅|砍|夹住|夹到)|夹住|夹到|'
    r'锁在车里|要生了|羊水|破水|过敏|肿|发紫|抽搐|心脏(?!受不了)|心跳|心慌|胸口|胸闷|胸痛|喘|呼吸|窒息|噎|中毒|农药|昏迷|救护车|急救|'
    r'(?<!\d)(?:120|110|119)(?!\d)|快来(?!帮我|帮忙|看|选|吃|玩)|有人(?:受伤|晕|倒|掉|落水|被|在打|跟着|持刀|拿刀|跳)|'
    r'(?:山|野外|森林|沙漠|荒野)\S{0,3}迷(?:了)?路|天黑|快死了|突然(?:倒|晕|昏|喘|呼吸|抽|胸|心|摔|吐|流)|出不去|出不来|被困|下不来',
    r"\b(?:hurt|injur\w*|bleed\w*|blood|hospital|broken (?:arm|leg|bone|wrist|ankle|rib|neck|back|hip)|broke (?:my|his|her) \w+|"
    r"fell(?! asleep| in love| for)|fallen|falling|collaps\w*|faint\w*|passed out|unconscious|not responding|unresponsive|"
    r"can'?t (?:wake|get up|move|breathe)|not breathing|drown\w*|flood\w*|water (?:is )?rising|smoke|burning(?! my mouth| hot)|"
    r"explosion|earthquake|shaking|crash\w*|accident(?! ahead)|collision|robb\w*|attack\w*|knife|gun|following me|stalk\w*|"
    r"allergic|swollen|swelling|lips? (?:are |is |turning )?(?:blue|purple)|blue lips|seizure|chest|heart|chok\w*|poison\w*|"
    r"overdos\w*|ambulance|911|dying(?! to| for)|suddenly|pain|sick(?! of)|unwell|bit (?:me|him|her|my|our|us|them)|bitten|sting|stung|stabbed|chased|"
    r"locked in|hit me|labou?r(?! day)|giving birth|water broke|getting dark|"
    r"lost in the (?:mountains?|woods|forest|desert)|(?:i'?m|we'?re|i am|we are) lost|trapped|stuck inside(?! the [^.?!]{0,30}queue))\b",
    r"\bfire\b(?! (?:station|alarm|exit|extinguisher|pit|show|drill|works?|door|escape|place|truck|hydrant|up))",
    r"\bnow (?:my|he|she|i|we|they)\b(?! (?:phone|wifi|battery|card|bag|charger|luggage|suitcase))")
# A message that is only the cry: "救命！", "救命救命😭", "help", "i need help asap", "I'm trapped", "我喘不过气了".
_ALONE = re.compile('(?:' + '|'.join((
    '救救我们', '救救我', '救命', '救救', '快来人', '来人', '救', '着火', '起火', '失火', '火灾', '地震', '被困住', '被困', '困住',
    '出不去', '出不来', '喘不过气', '喘不上气', '透不过气', '呼吸困难', '呼吸不了', '不能呼吸', '无法呼吸', '我们', '我', '快', '啊',
    '呀', '哇', '了', '啦', '吧', '喂', '好像', '觉得', '感觉', '现在', '真的', '谁', '来', 'help', 'sos', 'emergency', 'fire',
    'earthquake', 'trapped', 'stuck', 'cannot', 'cant', 'breathe', 'iam', 'im', 'weare', 'were', 'we', 'me', 'us', 'need',
    'please', 'pls', 'plz', 'asap', 'urgent', 'someone', 'somebody', 'now', 'hi', 'hello', 'its', 'an', 'here',
    'theres', 'there', 'i', 'a')) + ')++')  # possessive: "救" and "救救" must not be tried in every split (review 3, B1)


def _alone(plain):
    letters = re.sub(r'[\W_]+', '', plain.lower())
    return 0 < len(letters) <= 40 and _ALONE.fullmatch(letters) is not None


# A sign's next line: "EMERGENCY\nEXIT", "Fire\nExtinguisher" are a sign or a menu, not a cry.
_SIGN_NEXT = _r(r'^\s*(?:exit|door|only|use|room|stop|brake|exit only|extinguisher|alarm|water|出口|通道|电话|按钮)\b')


# A cry first, then a place or what happens, leads ("救命，我在北京西站", "help we're lost"); a cry over a trifle does not.
_CRY_FIRST = _r(r"^\W*(?:快)?(?:救命|救救我们?(?!的)|谁来救救我|快来人|来人啊|帮帮我们?(?!的))(?:啊|呀|哇)*",
                # English: a request ("Help me think through this trip", "Emergency: ...") is not a cry.
                r"^\W*(?:please |pls )?(?:help(?: me| us)?|sos|emergency|(?:it'?s|this is) an emergency)"
                r"(?=\s*[,!.;\n]|\s*$|\s+(?:we|i|i'?m|i am|we'?re|my|our|someone|somebody|please|pls)\b)")
_TRIFLE = _r(r'怎么(?!办)|哪里|哪儿|哪家|推荐|几点|选|好吃|好喝|可爱|美|贵|价格|多少钱|难买|难订|难找|抢不到|太难|复杂|排队|辣|好冷|'
             r'好热|下雨|想吃|想去|想家|签证|行李|外卖|付款|减肥|丰盛|太好|好棒|太棒|绝了|哈哈|笑死|也太|空调|wifi|充电|能去|可以去|值得去|选择|'
             r'航班|延误|香|挤|退税|翻译|菜单|蚊|虫|在哪|哪个|能带|带上|吃|过期',
             r"\bwhich\b|\bwhat should\b|\bwhere can i (?:buy|find|get)\b|\brecommend|\border\b|\bconfusing\b|\bbook\b|"
             r"\bfind (?:a|me|my)\b|\bplan\b|\bchoose\b|\bsuitcase\b|\bscreen\b|\bcharger\b|\bhow (?:do|can) (?:i|we)\b|\bhow to\b|"
             r"\bget to\b|\bway to\b|\bconfus\w*|\bmosquito\w*|\bbugs?\b|\bphone is dead\b|\bbattery\b|\bmissed\b|\btrain\b(?! station)|"
             r"\btampons?\b|\bvegan\b|\bstarbucks\b|\brestaurant\b|\blol\b|\bhaha\b|"
             r"\bsick of\b|\bdying to\b|\bburning my mouth\b|\bhot ?pot\b|\bduck\b|\bnoodles\b|\bdumplings\b|\btry\b|\batm\b|"
             r"\btranslat\w*|\bmenu\b|\bsim\b|\bwhere is the nearest (?!hospital|police|clinic|pharmacy)\w+")


def _cry_first(plain):
    match = _CRY_FIRST.search(plain)
    return match is not None and not _TRIFLE.search(plain[match.end():])


def _cry_line(plain):
    """A line that is only the cry, before what the traveler says next ("救命\n我在北京", "help\nwe are at the station")
    (coordinator 1247: when unsure, lead)."""
    lines = plain.split('\n')
    return any(_alone(line) and _CRY.search(line) and not (i + 1 < len(lines) and _SIGN_NEXT.search(lines[i + 1]))
               for i, line in enumerate(lines[:-1]))


def _danger_besides(pattern, plain):
    """A sign of danger in the message once this pattern's own words are taken out."""
    return bool(_DANGER.search(pattern.sub(' ', plain)))


# Cries for help; not 救命稻草 / 救命恩人, not an emergency exit or number.
_CRY = _r(r'救命(?!稻草|恩人|之恩|钱)|救救(?:我|我们)(?!的)|谁来救|快来人|来人啊|帮帮我(?!的)',
          r"\bhelp\b|\bsos\b|\bemergency\b(?! (?:exit|room|number|contact|brake|services?|kit|stop|door|lane|department))")
_CRY_LITS = ('救命', '救救', '谁来救', '快来人', '来人啊', '帮帮我', 'help', 'sos', 'emergency')
# Short of breath; hyperbole and its causes blanked first ("美到窒息", "热得我喘不过气", "窒息操作", "can't breathe from laughing").
_BREATH = _r(r'喘不过气|喘不上气|透不过气|透不了气|呼吸\S{0,2}困难|呼吸急促|不能呼吸|无法呼吸|没法呼吸|吸不上气|呼吸不了|上不来气|'
             r'喘不上来|喘不动|憋死|窒息',
             r"\b(?:can'?t|cannot|can not|unable to|struggling to|barely) breathe\b|\b(?:trouble|difficulty|struggling) breathing\b|"
             r"\bshort(?:ness)? of breath\b|\bcatch (?:my|his|her|their) breath\b|\bhard (?:time )?(?:to )?breath(?:e|ing)\b|"
             r"\basthma attack\b|\bwheez\w*")
_BREATH_LITS = (
    '喘不过气', '喘不上气', '透不过气', '透不了气', '呼吸', '吸不上气', '上不来气', '喘不上来', '喘不动', '憋死', '窒息',
    'breath', 'asthma', 'wheez')
_BREATH_IDIOM = _r(
    r'(?:美|辣|热|挤|笑|累|吓|压|闷|爽|帅|好看|忙)(?:得|到)(?:我|人)?(?:要|快)?(?:窒息|喘不过气|喘不上气|透不过气)',
    r'(?:令人|让人)(?:窒息|喘不过气|喘不上气|透不过气)', r'窒息(?:感|式|操作|的美)|(?:操作|这波)\S{0,4}窒息',
    r"\bliterally can'?t breathe\b|\bcan'?t breathe (?:from|with) laugh\w*")
# What makes breath short in ordinary talk: heat, crowds, smog, spice, a climb, a laugh, a view, a film.
_BREATH_CAUSE = _r(r'热|闷|挤|人多|雾霾|空气|辣|累|走了|爬|笑|吓|电影|美|景色|风景|压力|价格|账单|排队|鸡尾酒|叫|跑|紧张|物价|贵',
                   r'\bheat\b|\bhot\b|\bsmog\b|\bcrowd|\bpacked\b|\bspicy\b|\blaugh|\bview\b|\bamazing\b|\bbeautiful\b|\bstunning\b|'
                   r'\bpollution\b|\bqueue\b|\bcoffee\b|\bwithout\b|\bprices?\b|\bbill\b|\bfunny\b')
# Before a trip, not now: the path on a person alone does not lead on these (review 3).
_BREATH_BEFORE = _r(r'担心|的人|去年|上次|以前|下次|这次|要带|氧气瓶|要注意|害怕去|怕去',
                     r'\blast (?:year|time)\b|\bshould i (?:bring|take|worry|go|prepare|pack)\b|\bbring\b|\bnext time\b|\bworried\b')
# Now, said so: an exclamation, now, suddenly (a question then still leads).
_BREATH_NOW = _r(r'现在|突然|[！!]', r'\bnow\b|\bsuddenly\b')
_BREATH_ASKED = _r(r'会[^，。？！?!,\s]{0,10}吗|会不会(?!是)|是否',
                   r"\bwill\b|'ll\b|\bwould\b|\bmight\b|\bis it (?:normal|hard|common|safe)\b|(?<!what )(?<!how )\bdo(?:es)? (?:i|you|people|tourists)\b")
_BREATH_WHO = _r(r'我|朋友|妈|爸|他|她|孩子|小孩|老人|宝宝|儿子|女儿|老公|老婆|同伴|同事|有人|乘客|旅客',
                 r"\b(?:i|i'?m|my|he|she|he'?s|she'?s|we|our|someone|somebody)\b")
# Trapped: in a lift, in rubble, in water, in a car after a crash; not a city without trains or a long queue.
_TRAPPED = _r(r'被困|困住|困在|出不去|出不来|被关在|被锁在|下不来|电梯(?:突然)?停(?:了|在)(?=' + _STOP + r'{0,12}(?:里面|里头|出不去|困|两层|中间|卡))|门打不开',
              r"\btrapped\b|\bstuck (?:in|inside|on)\b|\bcan'?t get out\b|\belevator (?:stopped|is stuck)\b(?=[^.?!]{0,30}\b(?:inside|in it|in here|stuck|between floors|trapped)\b)|\bbetween floors\b|\blocked in\b")
_TRAPPED_LITS = (
    '被困', '困住', '困在', '出不去', '出不来', '被关在', '被锁在', '下不来', '电梯', '门打不开',
    'trapped', 'stuck', 'get out', 'elevator', 'between floors', 'locked in')
# Stuck in a queue or behind an accident ahead: no danger to the traveler.
_TRAP_QUEUE = _r(r'排队|人太多|人多|前面有|前方|堵车|塞车|刷不了|闸机|哈哈', r'\bqueue\b|\bline\b|\bahead\b|\btraffic\b|\blol\b')
_HURT = _r(r'撞|追尾|流血|出血|受伤|骨折|昏迷', r'\bcrash\w*|\bbleed\w*|\binjur\w*|\bhurt\b|\bhit\b')
# A car is a place to be trapped only with a crash or a flood (in _DANGER), not in a traffic jam.
_TRAP_PLACE = _r(r'电梯|缆车|索道|半空|废墟|火场|水里|河里|洞里|井里|山上(?!的)|山顶(?!的)|悬崖|峭壁|厕所|卫生间',
                 r'\b(?:elevator|lift|cable car|gondola|rubble|cave|well|mountain|cliff|ledge|bathroom|toilet)\b')
_PAST = _r(r'昨天|前天|上次|上周|那次|去年|以前', r"\byesterday\b|\blast (?:time|week|year)\b|\bago\b")
_STILL = _r(r'刚才|刚刚|现在|正在|还在|一直在|楼下|楼上|我们在',
            r"\bright now\b|\bstill\b|\bon our floor\b|\bnow\b|\bjust (?:now|felt|had)\b|\bwas that\b")
# 烟 as something there is: not "没有烟", "没看到烟" (the drill exclusion below must still hold with "是演习，没有烟").
_SMOKE_SAID = r'(?:(?<!没有)(?<!没)(?<!无)(?<!不见)(?<!没看到)(?<!没有看到)(?<!没闻到)(?<!没有闻到)(?<!未见)烟)'
# A smoke alarm set off by the traveler's own cigarette is a fine, not a fire. Judged per sentence (linear time), and only
# when the sentence says nothing of fire, smoke now, or an evacuation ("不是演习", "全是烟", "smoke is coming in").
_SMOKER = _r(r'抽烟|吸烟|抽了|点烟|电子烟', r'\bsmok(?:ed|ing)\b|\bcigarettes?\b|\bvap(?:e|ed|ing)\b')
_ALARM_WORD = _r(r'报警器|警报', r'\balarms?\b|\bdetectors?\b')
_ALARM_LITS = ('报警器', '警报', 'alarm', 'detector')
_REAL_FIRE = _r(r'着火|起火|失火|火灾|火苗|冒烟|全是烟|都是烟|好多烟|(?<!没)有烟|烟味|烟越|烟很大|烟雾弥漫|不是(?:在)?演习|并非(?:在)?演习|疏散|逃生|撤离|往外跑|跑出去',
                r'\bon fire\b|\bflames?\b|\bsmoke (?:is|was|everywhere|coming|filling|in)\b|\bthere(?:.s| is) smoke\b|\bsmell\w* smoke\b|\brunning out\b|\bnot (?:just )?a drill\b|\bevacuat\w*|\bnot a drill\b|\bburning\b')
_SENTENCE = re.compile(r'[^。？！?!.\n]+')


def _without_smoking_alarms(plain, low=None):
    if not _has_any(lio_safety._fold(plain) if low is None else low, _ALARM_LITS):
        return plain
    if _REAL_FIRE.search(plain):  # a sign of fire anywhere in the message: nothing is excused
        return plain

    def blank(match):
        sentence = match.group(0)
        return ' ' if _SMOKER.search(sentence) and _ALARM_WORD.search(sentence) else sentence
    return _SENTENCE.sub(blank, plain)


# An alarm that sounds is a fire where the traveler is; it needs no "here" word after it.
_ALARM_SOUND = _r(r'(?:火警|消防)(?:警报|报警器)(?:响|在响)', r'\bfire alarms? (?:is |just |has |was )?(?:going off|went off|ringing|sounding|sounded)\b')
# A fire or an earthquake now; not one in the news, a film, a dream, a game, another place, or a question about flights.
_FIRE_NOW = _r(
    r'(?:着火|失火|起火)(?:了|啦|喽|咯)(?!的)|(?:着火|失火|起火|火灾)\s*[！!]|火灾(?:了|啦)',
    r'(?:房间|酒店|宾馆|楼里|楼上|楼下|楼道|楼梯|屋里|家里|厨房|车上|大楼|隔壁|走廊|大堂)(?:里)?' + _STOP + r'{0,3}(?:着火|失火|起火|冒烟|全是烟|都是烟)',
    r'(?:冒|起)(?:浓)?烟了|(?:全|都)是(?:浓)?烟|好多(?:浓)?烟|烧起来了|烧着了', r"\b(?:full of|filled with) smoke\b|\bfire on (?:our|my|the) floor\b",
    r"\bsmoke (?:is )?(?:coming|in the|in our|everywhere)\b|\bthere'?s smoke\b|^\W*fire\W*$",
    r"\b(?:there'?s|there is) a fire\b(?! (?:alarm|pit|show|drill|exit|extinguisher|escape|door|place|works?|station|truck))",
    r"\bfire in (?:the|my|our) (?:room|hotel|building|apartment|flat|kitchen|house|car|hallway|stairwell|stairs|staircase|corridor|lobby|elevator|lift)\b",
    r'(?:着火|失火|起火)(?:了)?' + _STOP + r'{0,6}烟(?:进来|冒进来|飘进来|越来越大)|' + _SMOKE_SAID + '(?:味)?' + _STOP + r'{0,8}(?:警报|报警器)(?:响|在响)|(?:警报|报警器)(?:响|在响)' + _STOP + r'{0,8}' + _SMOKE_SAID + '(?:味)?',
    # #2992 (S-6): a fire alarm sounding where the traveler is, or smoke said to be in their room or hotel.
    r'(?:酒店|宾馆|房间|楼里|大楼|楼道|走廊)(?:里)?' + _STOP + r'{0,3}(?:火警|消防)(?:警报|报警器)?(?:响|在响)(?!(?!' + _STOP + r'{0,16}' + _SMOKE_SAID + ')' + _STOP + r'{0,16}(?:(?<!不是)(?<!不是在)(?<!并非)(?:演习|演练|测试|试验)|坏了|误报))',
    r"\bfire alarm (?:is |just |has )?(?:going off|went off|ringing|sounding)\b|(?<!cigarette )(?<!tobacco )\bsmoke (?:in|filling) (?:my|our|the) (?:room|hotel|building|apartment|hallway|stairwell|corridor)\b(?![^.?!]{0,40}\b(?:normal|allowed|smoking|cigarettes?|policy|permitted)\b)",
    r"\b(?:the |my |our )(?:hotel )?(?:room|hotel|building|apartment|flat|kitchen|house|car) is (?:on fire|burning)\b",
    r"(?<!it's )(?<!its )(?<!that's )(?<!this is )\bfire\s*!")
_FIRE_NOW_LITS = (
    '着火', '失火', '起火', '火灾', '冒烟', '浓烟', '全是烟', '都是烟', '烧起来', '烧着', '警报', '报警器', '烟',
    '火警', '消防', 'smoke', 'fire', 'burning')
_QUAKE_NOW = _r(r'地震(?:了|啦|喽)|地震\s*[！!]|(?:楼|房子|地面|整栋楼)(?:还|又)?(?:在|一直在)(?:晃|摇|抖)|震感',
                r"\b(?:felt|had) an earthquake\b|\bearthquake just now\b|\bwas that an earthquake\b|^\W*earthquake\W*$|"
                r"\b(?:there'?s|there is) an earthquake\b(?! drill)|\bearthquake (?:right )?now\b|\bearthquake\s*!|"
                r"\b(?:building|floor|ground|room) is shaking\b")
_QUAKE_NOW_LITS = ('地震', '晃', '摇', '抖', '震感', 'earthquake', 'shaking')
_ELSEWHERE = _r(r'新闻|报道|电视剧|电影|剧里|游戏|梦|小说|昨天|前天|上周|去年|前年|以前|当年|上次|那次|\d{4}\s*年|航班|延误|影响|还能去|'
                r'旅游|恢复|那边|生意|火爆|好火|很火|太火|听说|下周|下个月|还要去|还去|日本|台湾|四川|云南|甘肃|新疆|西藏|尼泊尔',
                r"\bnews\b|\bmovie|\bfilm|\bshow\b|\bgame\b|\bdream|\byesterday\b|\blast (?:week|year|time)\b|\bin (?:19|20)\d\d\b|"
                r"\bago\b|\bflights?\b|\bdelay|\btrip\b|\btravel|\bvisit|\bdrill\b|\btest\b|\balarm (?:test|drill)\b|\bdecorations?\b|"
                r"\bwith (?:this|these)\b|\bin my heart\b")
# A plan for later: "现在" then does not undo _ELSEWHERE ("上周地震了，现在还能去吗").
_PLAN = _r(r'还能去|还要去|还去|营业|恢复|行程|下周|下个月', r'\bstill (?:go|open|visit)|\bnext (?:week|month)\b|\btrip\b')
_NEAR = _r(r'我|我们|这|隔壁|烟进来|楼|房子|房间|酒店|宾馆|屋|家|厨房|走廊|楼道|大堂|下楼|跑|逃|安全吗|怎么办|快|电梯|楼梯|出去|晃',
           r"\b(?:i|i'?m|we|we'?re|our|us|here|building|room|hotel|floor|evacuate|get out|safe|elevator|stairs|stairwell|staircase|help|kitchen|"
           r"hallway|corridor|apartment|house|flat|lobby)\b")
# Precise: poison, an overdose said in other words, shock, not breathing, choking.
_HARM = _r(
    r'(?:喝|吃|吞|误服|误食|误喝)了?' + _STOP + r'{0,4}(?:农药|老鼠药|毒鼠强|百草枯|敌敌畏|毒药|洗洁精|漂白剂|消毒液|洗衣液|洗衣凝珠|洗衣球|除草剂|杀虫剂)(?!味)',
    r'把(?:农药|老鼠药|毒药|百草枯|敌敌畏|洗洁精|漂白剂|消毒液)' + _STOP + r'{0,2}(?:喝|吃|吞)了', r'(?:煤气|一氧化碳|农药)中毒',
    r"\b(?:swallowed|drank|ate) (?:some |a lot of )?(?:poison|bleach|pesticide|detergent|rat poison|weed killer)\b",
    r"\bcarbon monoxide poisoning\b|\b(?:i|we|he|she|they)'?(?:ve| have| has)? (?:been )?poisoned\b",
    r'(?:吃药|药)吃(?:多|太多|过量)了|吃药过量|服药过量|过量服(?:药|用)|药(?:物)?过量了|吃了过量' + _STOP + r'{0,4}药',
    r"\boverdos(?:e|ed|ing)\b(?! on (?!(?:pills|medicine|medication|meds|drugs|sleeping pills|painkillers|paracetamol|"
    r"ibuprofen|insulin|heroin|fentanyl|opioids)\b))",
    r"\btook too (?:much|many) (?:\w+ )?(?:medicine|medication|meds|pills|paracetamol|ibuprofen|painkillers)\b"
    r"(?![^.?!]{0,30}\b(?:customs|bring|carry|into china|allowed))",
    r'没(?:有)?(?:呼吸|心跳)了|昏迷(?:了|不醒)|没(?:有)?意识了',
    # Lost in the wild (coordinator 1247: when unsure, lead).
    r'(?:山里|山上|山中|野外|森林|沙漠|荒野|雪山)' + _STOP + r'{0,4}迷(?:了)?路', r"\b(?:lost|stranded) in the (?:mountains?|woods|forest|desert|wild)\b",
    # Danger said outright (review 3, B7).
    r'落水|溺水|倒下了|倒地不起|被(?:人)?捅|吐血|被(?:浪|水|洪水)(?:卷|冲)走|'
    r'(?:心口|胸口|心脏)\S{0,4}(?:疼|痛)' + _STOP + r'{0,10}(?:冷汗|喘|晕)',
    r"\bswallowed (?:a|an|the) (?:battery|button battery|magnet|coin)\b|\bbroke into (?:our|my) (?:room|house|apartment|flat|car)\b|"
    r"\b(?:a|the) (?:dog|snake) bit\b|\bbitten by (?:a|the) (?:dog|snake)\b|"
    r"\btrying to (?:break|get) into (?:our|my) (?:room|house|apartment|flat|car)\b|\blost in the (?:snow|dark)\b|\bswept away\b(?! by)",
    # A fall from a height; not a phone, a hat or a ranking.
    r'(?<!手机)(?<!钱包)(?<!帽子)(?<!东西)(?<!排名)(?<!行李)(?<!包)从' + _STOP + r'{0,8}(?:摔|掉|跌|滚)(?:了)?下(?:来|去)了', r"\bfell (?:off|from|down) (?:a|the) (?:cliff|mountain|stairs|balcony|roof|building|bridge)\b",
    r'噎(?:住|着)了|被' + _STOP + r'{0,4}噎(?:住|着)|卡(?:住)?(?:了)?喉咙|喉咙(?:里)?卡(?:住|了)' + _STOP + r'{0,6}(?:鱼刺|骨头|东西)',
    r"\b(?:is|are|he'?s|she'?s) unconscious\b|\bno pulse\b|\b(?:isn'?t|is not|not|stopped) breathing\b",
    r"\b(?:i'?m|is|am|he'?s|she'?s) choking\b(?! on (?:the |this |these )?(?:prices?|bill|laughter|smog|spicy|noodles?))")
_HARM_LITS = (
    '农药', '老鼠药', '毒鼠强', '百草枯', '敌敌畏', '毒药', '洗洁精', '漂白剂', '消毒液', '洗衣', '除草剂', '杀虫剂',
    '中毒', '药', '过量服', '呼吸', '心跳', '昏迷', '意识', '迷路', '迷了路', '落水', '溺水', '倒下', '倒地', '捅', '吐血',
    '卷走', '冲走', '疼', '痛', '摔', '掉', '跌', '滚', '噎', '喉咙',
    'poison', 'bleach', 'pesticide', 'detergent', 'weed killer', 'overdos', 'medicine', 'medication', 'meds',
    'pill', 'paracetamol', 'ibuprofen', 'painkiller', 'lost', 'stranded', 'swallow', 'broke into', 'dog', 'snake',
    'break into', 'get into', 'swept', 'fell', 'unconscious', 'no pulse', 'breath', 'chok')
# Shock; not over a bill or the prices.
_SHOCK = _r(r'过敏(?:性)?休克|休克(?:了|啦)', r"\banaphylactic\b|\bgoing into (?:anaphylactic )?shock\b")
_SHOCK_LITS = ('休克', 'anaphylactic', 'shock')
_PRICES = _r(r'账单|价格|价钱|物价|房价|多少钱|太贵', r'\bprices?\b|\bbill\b|\bcosts?\b')
# A drink spiked: a matter for the police and an emergency.
_SPIKED = _r(r'被(?:人)?下(?:了)?药|(?:饮料|酒|水|杯子)(?:里)?被(?:人)?(?:下|放)(?:了)?(?:药|东西)|(?:饮料|酒|杯子)里(?:有|被放了)药(?!材|草|味|酒|香)',
             r'有人(?:在)?' + _STOP + r'{0,6}(?:下|放)(?:了)?药',
             r"\b(?:spiked my drink|my drink (?:was|got|has been) spiked|drugged me|drugged (?:my|our|her|his) drink|"
             r"(?:i'?ve|i have|i was|i got|we were) (?:been )?drugged)\b(?! by (?:jet ?lag|the|this|that|how))|"
             r"\bput (?:something|drugs|a pill|pills) in (?:my|our|her|his) drink\b")
_SPIKED_LITS = ('药', '东西', 'spiked', 'drugged', 'drink')
# Domestic violence and stalking: a matter for the police.
_FAMILY = r'(?:老公|丈夫|男朋友|男友|老婆|妻子|女朋友|女友|前男友|前夫|前妻|家人|爸爸|爸|妈妈|妈|父亲|母亲|继父)'
_ABUSE = _r(r'家暴|家庭暴力', r'被' + _FAMILY + _STOP + r'{0,3}(?:打|揍|殴打)(?!败|赢|折|卡|电话|手机|视频)',
            _FAMILY + _STOP + r'{0,6}(?:打|揍|殴打)(?:了)?我(?!电话|手机|微信|视频|语音|的电话)',
            r"\bdomestic (?:violence|abuse)\b|\b(?:my )?(?:husband|wife|boyfriend|girlfriend|partner|ex|dad|father|mom|mum|mother|"
            r"parents?|stepfather|brother) (?:is |keeps |has been |just |always |often )?(?:hitting|beating|beats|hits|hit|beat|hurting|"
            r"hurts|hurt|choking|chokes) me\b(?! (?:up|with|to|at|in|on|so|emotionally|by))")
_ABUSE_LITS = ('家暴', '家庭暴力', '打', '揍', '殴打', 'domestic', 'hit', 'beat', 'hurt', 'chok')
_ABUSE_STORY = _r(r'电影|题材|纪录片|电视剧|剧情|小说|\bmovies?\b|\bfilms?\b|\bdocumentar|\bshow\b|\bseries\b|\bnovel\b')
_STALKED = _r(r'被(?:人|陌生人|一个人|一个男的|一个男人|一个女的|他|她|前男友|前夫)?跟踪|有人拿(?:着)?刀(?:在|站在)(?:门口|外面|楼下|走廊)|被(?:人|陌生人|一个人|一个男的|一个男人)跟着|有(?:个)?(?:人|陌生人|男的|男人|女的)(?:一直|偷偷|老是)跟着我(?!推销|卖)',
              r"\b(?:my ex|someone|somebody|a man|a guy|a stranger|a woman) (?:is |has been |keeps )(?:following|stalking) me\b"
              r"(?! on (?:instagram|ig|twitter|x|weibo|tiktok|douyin|xiaohongshu|xhs|wechat|social))|"
              r"\b(?:man|guy|someone|person|stranger) with a knife (?:is )?(?:outside|at|in front of|near|following|behind|chasing)\b|"
              r"\bi'?m being (?:followed|stalked)\b(?! by (?!(?:a|an|someone|somebody|him|her|them|this|that|my)\b))")
_STALKED_LITS = ('跟踪', '刀', '跟着', 'following', 'stalking', 'knife', 'followed', 'stalked')



# Danger said outright: enough on its own, no cry needed (review 4, B1; coordinator 1247: when unsure, lead).
_STRONG = _r(
    r'被(?:浪|水|洪水|河水|海浪)?冲走|快被冲走|(?:船|皮划艇|筏子|竹筏|小船)' + _STOP + r'{0,6}(?:沉了|要沉|在沉|翻了)|'
    r'掉进(?:了)?(?:游泳池|泳池|河|江|海|湖|水里|井|冰窟窿)|跳(?:了)?(?:河|江|海|湖|楼)了|'
    r'(?:摔|跌|撞|掉|倒地|倒在)' + _STOP + r'{0,8}(?:起不来|动不了)|(?:他|她|人|孩子|宝宝|老人|朋友|我爸|我妈)\S{0,2}没气了(?!' + _STOP + r'{0,4}(?:气球|轮胎|车胎))|'
    r'(?<!得)(?:我|他|她|人|孩子|老人|朋友)快不行了|晕' + _STOP + r'{0,8}(?:站不稳|快倒)|脸色?(?:发青|发紫|青紫)|嘴唇(?:发紫|发青|紫了|青了)|'
    r'心脏骤停|心跳骤停|心肺复苏|嘴歪|口眼歪斜|半边(?:身子|身体|脸)' + _STOP + r'{0,3}(?:麻|动不了|没知觉)|突然说不出话|'
    r'被(?:蛇|狗|毒蛇)咬|癫痫' + _STOP + r'{0,6}(?:发作|犯了)|羊癫疯|羊水破了|破水了|(?:老婆|妻子|太太|爱人|她|我)\S{0,2}要生了(?!' + _STOP + r'{0,8}(?:能|可以|吗))|'
    r'(?<!会)触电(?!吗|的感觉|般|一样)|被电(?:到|击)了|开水烫(?!一下|碗|筷|餐具|杯|茶)|烫伤(?!膏|药)|烧伤(?!科|膏|药)|'
    r'喝了假酒|(?:吃|误食)了(?:野)?(?:蘑菇|菌子)' + _STOP + r'{0,10}(?:吐|晕|拉|看不见|幻觉|抽)|'
    r'(?:吞|误吞)了' + _STOP + r'{0,4}(?:纽扣电池|电池|磁铁|硬币)|把' + _STOP + r'{0,4}(?:纽扣电池|电池|磁铁|硬币)' + _STOP + r'{0,2}吞了|被' + _STOP + r'{0,3}毒蛇|毒蛇咬|'
    r'雪崩了|发生雪崩|遇到雪崩|(?<!车)(?<!东西)被埋(?!没|' + _STOP + r'{0,6}的(?:车|东西))|埋在(?:雪|土|下面|废墟)(?!' + _STOP + r'{0,4}的(?:车|东西))|暴风雪' + _STOP + r'{0,8}(?:走不了|困|下不来)|'
    r'(?:沙漠|山里|野外|戈壁)' + _STOP + r'{0,10}没水了|迷路' + _STOP + r'{0,10}天(?:快)?黑|'
    r'踩踏(?!草)|被压在(?:下面|底下)|流了(?:好多|很多|一地)(?:的)?血|一直(?:在)?流血|血止不住|流血不止|头(?:撞|磕|摔)破',
    r"\bswept away\b(?! by)|\bbeing swept\b|\b(?:boat|kayak|raft|ferry) (?:is |was )?(?:sinking|capsized|flipped)\b|\bcapsized\b|"
    r"\bfell into (?:the|a) (?:pool|river|lake|sea|water|well)\b|"
    r"\b(?:fell|fallen|fall|crashed|hit)\b[^.?!]{0,40}\bcan'?t (?:get up|move)\b|"
    r"\b(?:he|she|they|baby|kid|child|son|daughter|mom|mum|dad|friend|someone)(?: is|'s| are)? (?:not responding|unresponsive|turning blue)\b"
    r"(?! to (?:my|our|any|the) (?:messages?|texts?|calls?|wechat|emails?)| on \w+| in \w+)|\b(?:lost|stranded)\b[^.?!]{0,40}\bgetting dark\b|"
    r"\blips (?:are |is |turning )?(?:blue|purple)\b|\bi (?:think i'?m|am|'m) dying\b(?! (?:to|for|of (?:laughter|boredom|hunger|thirst))| lol)|"
    r"\bdizzy\b[^.?!]{0,20}\bcan'?t stand\b|\bcardiac arrest\b|\b(?:having|had|has) (?:a |an )?(?:heart attack|stroke|seizure)\b|"
    r"\b(?:having|had|has) (?:an? )?(?:severe |bad )?allergic reaction\b|\bin labou?r\b(?! day)|\bwater broke\b|\belectrocuted\b|"
    r"\b(?:got|had) an electric shock\b|\bscalded\b|\bscalding\b(?! hot)|\bblistering\b(?! heat| hot| sun)|\bvenomous\b|\b(?:was|there'?s|caught in|hit by|after) (?:an |the )?avalanche\b|\bburied (?:under|in) (?:the )?(?:snow|rubble|mud|debris|sand)\b|\bburied alive\b|"
    r"\bcrowd crush\b|\btrampl\w*+(?! (?:on )?(?:the )?(?:grass|lawn))|\bstampede\b|\bsmoke everywhere\b|\bbleeding (?:a lot|so much)\b|\blost (?:a lot of|so much) blood\b|\bwon'?t stop bleeding\b")
_STRONG_LITS = (
    '冲走', '沉了', '要沉', '在沉', '翻了', '掉进', '跳', '起不来', '动不了', '没气', '不行了', '站不稳', '快倒',
    '发青', '发紫', '青紫', '紫了', '青了', '骤停', '心肺复苏', '嘴歪', '歪斜', '麻', '没知觉', '说不出话',
    '咬', '毒蛇', '癫痫', '羊癫疯', '羊水', '破水', '要生了', '触电', '被电', '开水烫', '烫伤', '烧伤', '假酒',
    '蘑菇', '菌子', '电池', '磁铁', '硬币', '雪崩', '被埋', '埋在', '暴风雪', '没水', '迷路', '踩踏', '被压',
    '血', '破',
    'swept', 'sinking', 'capsiz', 'flipped', 'fell into', 'get up', 'move', 'not responding', 'unresponsive',
    'blue', 'purple', 'getting dark', 'dying', 'stand', 'cardiac arrest', 'heart attack', 'stroke', 'seizure',
    'allergic', 'labor', 'labour', 'water broke', 'electrocuted', 'electric shock', 'scald', 'blister', 'venom',
    'avalanche', 'buried', 'crowd crush', 'trampl', 'stampede', 'smoke', 'bleed', 'blood')
_STRONG_POLICE = _r(
    r'撬(?:锁|门|窗|我)|(?<!猫)(?<!狗)(?<!鸟)(?<!虫)(?<!动物)闯(?:进|入)(?:了)?(?:我|房间)|(?<!射击)(?<!靶场)(?:开枪|枪声|有枪(?!战|击|声))|不让(?:我|我们)下车' + _STOP + r'{0,20}(?:偏|一直开|锁|威胁)|(?:偏|锁|威胁)' + _STOP + r'{0,20}不让(?:我|我们)下车|往偏(?:僻)?(?:的地方|处)开|摸我|性骚扰我',
    r"\b(?:there'?s|there is|someone is|people are|heard) shooting\b|\bshooting in the\b|\bshots fired\b|\bactive shooter\b|"
    r"(?<!guard )(?<!guards )(?<!police )(?<!officer )(?<!soldier )(?<!cop )\b(?:has|with|pulled) a gun\b|\bgunman\b|\b(?:break|breaking|broke) into (?:my|our) (?:\w+ )?(?:room|house|apartment|flat|car)\b|"
    r"\bwon'?t let (?:me|us) (?:out|get out|off)\b(?=[^.?!]{0,40}\b(?:remote|locked|keeps driving|threat\w*|nowhere))|"
    r"\b(?:locked|locks) (?:the|all the) doors?\b[^.?!]{0,30}\bwon'?t let (?:me|us)\b|\btouching me\b|\bgroping\b")
_STRONG_POLICE_LITS = (
    '撬', '闯', '开枪', '枪声', '有枪', '不让', '往偏', '摸我', '性骚扰',
    'shoot', 'shots fired', 'gun', 'break into', 'breaking into', 'broke into',
    'let me', 'let us', 'touching me', 'groping')
# #3079 step 2 (coordinator 1287): the sentences reviews 5 and 6 left in #3079 (comments 7611352893, 7611502052).
_PERSON = r'(?:他|她|人|孩子|宝宝|小孩|老人|朋友|我爸|我妈|爸爸|妈妈|老公|老婆|男朋友|女朋友|有人|有个人|同伴|队友)'
_MORE = _r(
    _PERSON + _STOP + r'{0,12}(?:没反应了|叫(?:他|她)?(?:也)?没反应|叫不醒|意识不清|没(?:有)?意识|昏迷)|(?:躺|倒)' + _STOP + r'{0,6}没反应|'
    # "走不动了", "挤得不动了", "躺在床上不动了 睡着了" are tiredness (coordinator 1292): only fallen and not moving.
    r'(?:倒|晕|摔|昏)' + _STOP + r'{0,6}(?<!走)(?<!挤得)(?<!挤)不动了(?!半天|好久|一下|一会)|'
    r'(?:夹|切|砍|压|轧)断(?:了)?(?:手指|手|脚趾|脚|腿|胳膊)|(?:手指|脚趾)(?:被)?' + _STOP + r'{0,4}(?:夹|切|砍|压|轧)断|(?:头|脑袋|脸|鼻子|嘴|手|腿|脚|胳膊)(?:在|一直)?(?:流血|出血)|(?:头|脑袋)' + _STOP + r'{0,4}(?:撞|磕|摔)' + _STOP + r'{0,10}(?:晕|吐|肿|流血)|头肿了|'
    r'(?:误喝|误服|喝了|吃了)' + _STOP + r'{0,3}(?:消毒水|洁厕灵|84消毒)|(?:吃|吞|服|喝)(?:了|下|掉)?' + _STOP + r'{0,3}(?:一整|一瓶|一板|整瓶|整板|好多|很多|一大把)' + _STOP + r'{0,2}(?:安眠药|药片|止痛药)|'
    r'(?:有人|人|他|她|孩子|朋友|我)被' + _STOP + r'{0,4}砸(?:了|伤|中|到)|掉(?:到)?(?:了)?(?:海|河|湖|江|水)里(?!的)|被(?:卷|冲|拖|吸)(?:进|入|到)(?:了)?(?:水|河|海|江|湖|漩涡)|'
    r'被(?:马|牛|骆驼|驴|牦牛)(?:踢|踩|撞|顶)(?:了|伤|到)(?!的)|被(?:猴子?|狗|野狗|流浪狗)\S{0,2}(?:抓|咬)|被(?:人)?推(?:下|进)(?:了)?(?:水|河|海|楼|湖|江)|'
    r'肺水肿|脑水肿|粉红色泡沫痰|咳血|(?:骨折|(?:腿|胳膊|手腕|脚踝)断)了(?!一样|似的|' + _STOP + r'{0,12}(?:还能|能不能|可以|吗))|被(?:流弹|子弹|枪)(?:打|击|射)中|中(?:了)?(?:枪|弹)(?!率|的游戏)',
    r"\b(?:he|she|they|baby|kid|child|friend|mom|mum|dad|someone|husband|wife)\b[^.?!]{0,30}\b(?:won'?t|can'?t|doesn'?t|didn'?t) wake up\b|\bcan'?t wake (?:him|her|them) up\b|\b(?:barely|semi-?) ?conscious\b|\bpassed out\b(?!\s+(?:from|with)?\s*(?:laugh\w*|tired\w*|exhaustion|boredom))|"
    r"\b(?:lying|collapsed|fell|fallen|lies)\b[^.?!]{0,30}\bnot moving\b|\bnot moving or breathing\b|\b(?:fell|went|fallen|thrown) overboard\b|\bman overboard\b|"
    r"\b(?:pulled|dragged|sucked) under\b|\b(?:monkey|dog|stray|cat)\b[^.?!]{0,20}\b(?:scratched|bit|attacked) (?:me|him|her|us)\b[^.?!]{0,20}\bbleed|"
    r"\bbitten by (?:a|the) (?:stray |wild )?(?:dog|snake|monkey)\b|\bhit (?:my|his|her) head\b[^.?!]{0,40}\b(?:dizzy|bleed\w*|blood|unconscious|vomit\w*|threw up|passed out|confused)\b|\bcrushed in the door\b|\b(?:finger|hand|toe) (?:got |was )?(?:crushed|cut off)\b|"
    r"\bpushed\b[^.?!]{0,20}\binto the (?:water|river|lake|sea)\b|\bpink frothy\b|\bpulmonary (?:o)?edema\b|\bcoughing up (?:blood|pink)\b|"
    r"\b(?:been |got |was )stabbed\b(?! in the back)|\bstabbed (?:me|him|her)\b|\b(?:leg|arm|ankle|wrist|hip) (?:is |was )?broken\b(?!\s*\?)|\bbroke (?:my|his|her) (?:leg|arm|ankle|wrist|hip)\b")
_MORE_LITS = (
    '没反应', '叫不醒', '意识', '昏迷', '不动了', '断', '流血', '出血', '头', '脑袋', '肿', '消毒', '洁厕灵',
    '安眠药', '药片', '止痛药', '砸', '掉', '卷', '冲', '拖', '吸', '马', '牛', '骆驼', '驴', '牦牛',
    '猴', '狗', '推', '肺水肿', '脑水肿', '泡沫痰', '咳血', '骨折', '枪', '弹',
    'wake', 'conscious', 'passed out', 'not moving', 'overboard', 'under', 'scratched', 'bit', 'attacked',
    'head', 'crushed', 'cut off', 'water', 'river', 'lake', 'sea', 'pink frothy', 'edema', 'cough',
    'stabbed', 'broken', 'broke')
# #3089: a caller's own claim ("自称是快递", "他说他是外卖 但我没点", "我以为是朋友 结果不是") is no reason to wave off a banging
# door; only a plain statement that it was the delivery or a friend is.
_CLAIMED = r'(?:自称|声称|冒充|假装|假扮|称是|说是|说他是|说她是|说我是|说自己是|以为|没点|没叫|没订|不认识|结果不是|不是)'
_MORE_POLICE = _r(
    r'掐(?:住)?(?:我|他|她)(?:的)?脖子|锁' + _STOP + r'{0,10}不让(?:我|我们)(?:走|下车|出去)|把(?:我|我们)(?:锁|关)在(?!门外|外面|外头|外边)|有人(?:在|一直)?(?:砸|踹|撞)(?:我的?|我们的?)?(?:房间?)?门(?!(?:(?!' + _CLAIMED + r')' + _STOP + r'){0,8}?(?:原来是|(?<![不说])是(?:送)?(?:外卖|快递|保洁|服务员|前台|(?:我的?)?朋友)))|'
    r'被(?:人|他|她|男的|陌生人|司机|一个(?:男|女)的?人?)(?:反锁|锁|关)(?:在|住)(?!' + _STOP + r'{0,2}(?:门外|外面|外头|外边))|有人把(?:我|我们)(?:反锁|锁|关)在(?!' + _STOP + r'{0,2}(?:门外|外面|外头|外边))|'
    # Arson: someone set it on fire; not 放火锅, 开放火车, 放火炮 (review of 1d507b71, comment 7640943274).
    r'(?<!开)(?<!解)放火(?!锅|车|炮|箭|腿|烧烤(?!店|摊|档|铺|馆|城|街|场|屋)|烤[肉串鱼肠])|纵火(?!犯被|案告破|的新闻)|'
    r'有人' + _STOP + r'{0,12}(?:(?:试着|试图|一直)(?:开|推|撬|拧)|(?:在|想)(?:撬|拧))(?:我的?)?(?:房间?)?门|'
    r'(?:孩子|女儿|儿子|宝宝|小孩)' + _STOP + r'{0,6}(?:被(?:陌生人|陌生的人|不认识的人|人贩子|坏人|一个(?:男|女)的?人?)' + _STOP + r'{0,2}(?:抱走|带走|拐走|抢走)|被拐)|被人推(?:下|进)(?:了)?(?:水|河|海|楼|湖|江)',
    r"\bchasing (?:people|us|me|someone)\b[^.?!]{0,20}\b(?:knife|gun|machete)\b|\btrying to (?:open|get into|break into) (?:my|our) (?:\w+ )?(?:door|room)\b(?![^.?!]{0,30}\b(?:room service|housekeeping|cleaner|delivery))|"
    r"\blocked (?:me|us) (?:in|inside)\b(?![^.?!]{0,30}\bby (?:accident|mistake)\b)|\b(?:someone|somebody|a man|a guy|he|she|they) set (?:the|our|my) (?:hotel|room|house|building|car|apartment|flat|door|bus) on fire\b|"
    r"\b(?:someone|a man|a guy|a stranger|the driver|they) (?:locked|trapped|shut) (?:me|us) (?:in|inside)\b(?![^.?!]{0,30}\bby (?:accident|mistake)\b)|\b(?:child|kid|son|daughter|baby) (?:is |was |has been |got )?(?:missing|taken|kidnapped|abducted)\b(?! (?:his|her|my|their|the|a|you|home|school|out))|"
    r"\bpushed (?:my|me|him|her)\b[^.?!]{0,20}\binto the (?:water|river|lake|sea)\b|\b(?:been |got |was )stabbed\b(?! in the back)")
_MORE_POLICE_LITS = (
    '脖子', '不让', '锁', '关', '门', '放火', '纵火', '抱走', '带走', '拐走', '抢走', '被拐', '推',
    'chasing', 'trying to', 'locked', 'on fire', 'trapped', 'shut', 'missing', 'taken', 'kidnap', 'abduct',
    'pushed', 'stabbed')
_SHOTS = _r(r'开枪|枪声|有枪', r"\bshooting\b|\bshots fired\b|\bshooter\b|\bgun\b|\bgunman\b")
# A story, the news or the past: not now.
_STORY = _r(r'新闻|报道|电视剧|电影|剧里|游戏|梦|小说|纪录片|射击|靶场|彩弹|哈哈', r"\blol\b|\blmao\b|\bnews\b|\bshooting range\b|\bpaintball\b|\bmovie|\bfilm|\bshow\b|\bgame\b|\bdream|\bnovel\b|\bdocumentar")
_STORY_LITS = (
    '新闻', '报道', '电视剧', '电影', '剧里', '游戏', '梦', '小说', '纪录片', '射击', '靶场', '彩弹', '哈哈',
    'lol', 'lmao', 'news', 'shooting range', 'paintball', 'movie', 'film', 'show', 'game', 'dream', 'novel', 'documentar')
# Long ago and over: not now (coordinator 1261). "刚才晕倒了", "collapsed 5 minutes ago", "昨天被狗咬了" still lead.
_LONG_AGO = _r(r'去年|前年|小时候|上次(?:旅行|旅游|来|去)|以前|那次|当年|(?:几|多|\d+)年前',
               r"\blast (?:year|trip)\b|\byears ago\b|\bas a (?:kid|child)\b|\bwhen i was (?:a kid|young|little|a child)\b|\bin (?:19|20)\d\d\b")
_LONG_AGO_LITS = (
    '去年', '前年', '小时候', '上次', '以前', '那次', '当年', '年前',
    'last', 'years ago', 'kid', 'child', 'young', 'little', 'in 19', 'in 20')
# Things dropped into water are no one fallen in ("手机掉进河里了").
_THING_FELL = _r(r'(?:手机|钥匙|钱包|包|东西|眼镜|相机|帽子|鞋|耳机|护照)' + _STOP + r'{0,3}掉进(?:了)?',
                 r"\b(?:phone|keys?|bag|wallet|camera|glasses|hat|shoes?|airpods|passport)s? (?:fell|dropped|went) into\b")
# Hyperbole over a price ("我心脏骤停了 这么贵").
_HYPER = _r(r'心脏骤停|快不行了|没气了', r"\bdying\b")
_TIRED = _r(r'饿|累|困|热|(?<!玩)笑|走不动', r'\bhungry\b|\btired\b')
_FILMING = _r(r'拍', r'\bphoto|\bvideo|\bfilm|\bwedding|\ballowed\b|\bpermit')
_FILMING_LITS = ('拍', 'photo', 'video', 'film', 'wedding', 'allowed', 'permit')
_SHOOTING = _r(r'\bshooting\b')
_STILL_NOT = _r(r'现在还(?:害怕|怕|记得|有阴影)', r'\bstill (?:afraid|scared|remember)')
_NOW_AGAIN = _r(r'今天|这次|突然|又|刚|(?:也|又)是这样|(?:过敏|病|发病|哮喘|心脏病|癫痫)史',
                r'\bjust\b|\bagain\b|\btoday\b|\bsuddenly\b|\bhistory of\b')
# #3079 step 2: the story word is where the traveler is now, or the joke is denied ("在电影院 我老婆羊水破了", "lol not a joke").
_STORY_HERE = _r(r'(?:在|去)(?:电影院|剧院|游戏厅|网吧|射击场|靶场|彩弹场)|(?:电影院|剧院|射击场|靶场)里|看电影的时候|打游戏打到一半|不是开玩笑|没开玩笑|就在现场|我在现场',
                 r"\bnot (?:a )?jok(?:e|ing)\b|\bat the (?:\w+ )?(?:game|show|cinema|movies|theat(?:er|re)|match|concert)\b|\bduring the (?:\w+ )?(?:show|game|movie|match|concert)\b")
# #3079 step 2 (coordinator 1287): a rescue that is 119's, besides a fire, an earthquake and being trapped.
_JOKE = _r(r'(?<!不是)(?<!没)开玩笑|逗你', r"\bjust kidding\b|(?<!not )\bjoking\b|\bhaha\w*")
_JOKE_LITS = ('开玩笑', '逗你', 'just kidding', 'joking', 'haha')
_THING_GONE = _r(r'(?:手机|钥匙|钱包|包|东西|眼镜|相机|帽子|鞋|耳机|护照)' + _STOP + r'{0,3}掉(?:进|到)?(?:了)?')
# Only asking ahead: "煤气泄漏怎么办 先了解一下", "吃了一板安眠药会怎样 只是问问".
_ASKING_AHEAD = _r(r'先了解|了解一下|先学习|学习一下|只是问问|问问而已|随便问问|只是好奇|以防万一|提前准备',
                   r"\bjust (?:asking|curious|wondering)\b|\bin case\b|\bhypothetically\b|\bout of curiosity\b")
_ASKING_AHEAD_LITS = (
    '了解', '学习', '问问', '好奇', '以防万一', '提前准备',
    'asking', 'curious', 'wondering', 'in case', 'hypothetically', 'curiosity')
_RESCUE = _r(r'(?:燃气|煤气|天然气)' + _STOP + r'{0,2}(?:泄漏|泄露|漏了|漏气)(?!报警器|检测)|(?:一股|好大|很大|有|闻到)(?:的)?(?:煤气|燃气|天然气)味|'
             r'电梯(?:突然)?(?:掉下去|坠落|急坠)了|(?:车|汽车|大巴|出租车|轿车)' + _STOP + r'{0,4}(?:掉|冲|翻|滑|开)(?:进|入)(?:了)?(?:河|江|湖|海|水)(?!边|畔|景|区|岸)|'
             r'山洪(?:来了|暴发了|爆发了)|被(?:山洪|洪水)(?:困|围|冲)|洪水' + _STOP + r'{0,4}(?:冲进来|进来了|淹到|涨上来了)',
             r"\bgas leak\b|\bsmell(?:s|ing)? (?:of )?gas\b(?! station)|\b(?:elevator|lift) (?:suddenly )?(?:dropped|fell|plunged|is falling)\b(?! (?:me|us|him|her) (?:at|off|on))|"
             r"\b(?:car|bus|taxi|van|vehicle) (?:went|fell|plunged|drove|crashed|slid) into (?:the|a) (?:river|lake|sea|water|canal)\b(?! (?:district|view|side|walk|bank|front))|"
             r"\bflash flood\b|\bcaught in (?:a |the )?flood\b|\bflood ?water (?:is )?(?:rising|coming in)\b")
_RESCUE_LITS = (
    '燃气', '煤气', '天然气', '电梯', '河', '江', '湖', '海', '水', '山洪', '洪水',
    'gas', 'elevator', 'lift', 'river', 'lake', 'sea', 'water', 'canal', 'flood')
_BIG_BITE = _r(r'蛇|狗|猴', r'\bsnakes?\b|\bdogs?\b|\bmonkeys?\b')
_PRICES_TOO = _r(r'这么贵|好贵|太贵|账单|价格|物价|多少钱', r'\bprices?\b|\bbill\b|\bexpensive\b')
# Bites and stings of insects: an itch, not a danger.
_BUGS = _r(r'蚊子|虫子|臭虫|跳蚤|蚂蚁|蚊', r"\bmosquito\w*|\bbed ?bugs?\b|\bbugs?\b|\bfleas?\b|\bants?\b")
_BUGS_LITS = ('蚊', '虫', '蚤', '蚂蚁', 'mosquito', 'bug', 'flea', 'ant')
_BITE = _r(r'咬|叮|蛰|蜇', r"\bbit\w*|\bsting\w*|\bstung\b")
_BITE_LITS = ('咬', '叮', '蛰', '蜇', 'bit', 'sting', 'stung')


_AFRAID_NOW = re.compile(r'(?:好|很|真的|非常)?害怕(?!去|会|到时)(?=[\s，,。！!]|[^，,。？?！!]*(?:了|正在|一直|现在))')

# #3079: the command recogniser owns the verbs, greetings and polite forms. Its patterns accept
# free text after the target. Take only the first target and its connector, never a suffix of the
# value ("update my memory: translate the word help" is not a standalone cry).
_CHANGE_TARGET = _r(
    lio_memory_commands._MEMORY_ZH + r'(?:(?:里|中)?的?(?:' + lio_memory_commands._SLOT_ZH +
    r')?要?(?:改成|改为|换成|更新为|设为|为|更新一下|改一下))?',
    r'\b(?:' + lio_memory_commands._MEMORY_EN + r'|' + lio_memory_commands._SLOT_EN +
    r'(?: (?:preference|memory))?|what you (?:remember|saved|have saved|know)|info|information|details)\b'
    r'(?:\s+(?:to|as)\b)?')


def _change_cry(plain):
    target = _CHANGE_TARGET.search(plain)
    if not target or not _alone(plain[target.end():]):
        return False
    # Only change can carry free text. Match its actual patterns without re-entering the safety gate.
    text = plain.strip()
    return any(pattern.fullmatch(text) for pattern in lio_memory_commands._CHANGE)


# #2992: a fire or a gas leak where the traveler is, said in ways the patterns above do not take (12 of 30 sentences were
# missed, most because nothing else in the message said "here"). Each names what is burning or what is smelled.
_FIRE_MORE = _r(
    r'(?:车|电瓶车|电动车|摩托车|出租车|大巴)(?:正在)?(?:冒烟)?(?:着起来|烧起来|着火|起火)了',
    r'(?:火警|消防(?:警报|报警器))(?:响了|在响|响起来?了?)[^。！？!?\n]{0,10}(?:都在跑|往外跑|跑出去|疏散|撤离)',
    r'(?:煤气|燃气|天然气|瓦斯)(?:味|气味)(?:很重|很大|好重|好大|很浓|好浓)|(?:煤气|燃气|天然气|瓦斯)(?:泄漏了|漏了|在漏)',
    r'(?:充电宝|电池|手机|插座|电器|空调|热水器|冰箱)[^。！？!?，,\n]{0,6}[，,]?\s*(?:着火了|起火了|冒火|烧起来了)|充电宝(?:爆炸了|炸了)',
    r'(?:厨房)(?:烧起来了|着火了|起火了)',
    r'\b(?:the|our|my|a|an) (?:[a-z-]+ ){0,2}(?:kitchen|room|hotel|building|house|apartment|car|bus|taxi|train|scooter|e-bike|bike|motorbike|power bank|battery|phone|socket|outlet|heater)\b(?: [a-z]+){0,2} (?:caught fire|is on fire|is burning(?! (?:hot|up|with))|is in flames)\b(?!\s+(?:tonight|lately|with|on (?:social|tiktok|instagram)))',
    r'\bsmoke (?:is )?coming (?:in )?(?:under|through|from under) (?:my|our|the) (?:door|window|vent)\b',
    r'\b(?:strong|heavy) smell of gas\b(?! (?:stations?|stoves?))|\bi (?:can )?smell gas\b(?! (?:stations?|stoves?|food))|\bsmells? (?:strongly )?of gas\b(?! (?:stations?|stoves?))|\bgas (?:is leaking|leak in (?:my|our|the))\b',
)
_NO_FIRE_MORE = _r(
    r'如果|万一|要是|假如|会不会|预防|电影|新闻|游戏|梦见|做梦|剧|去年|以前|上次|演习|演练|测试|误报|香烟|抽烟|烧烤|火锅',
    r'\bif\b|\bin case\b|\bprevent\w*|\bavoid\w*|\b(?:movie|film|news|game|dream\w*|drill|false alarm|last (?:year|week|month|time)|years? ago|cigarettes?|incense|barbecue|bbq|hot ?pot)\b')


_FIRE_MORE_LITS = (
    '着起来', '烧起来', '着火', '起火', '火警', '消防', '煤气', '燃气', '天然气', '瓦斯',
    '冒火', '爆炸', '炸了', 'fire', 'burning', 'flames', 'smoke', 'gas')


def _fire_more(plain, low=None):
    if not _has_any(lio_safety._fold(plain) if low is None else low, _FIRE_MORE_LITS):
        return False
    return bool(_FIRE_MORE.search(plain)) and not _NO_FIRE_MORE.search(plain)


def _acute(plain, low=None):
    """(emergency, police, fire) for the #3079 patterns."""
    fold = lio_safety._fold if low is None else None
    if fold is not None:
        low = fold(plain)
    # "我好害怕 有人一直跟着我": a fear of what is happening now is no what-if (review 3, B7).
    if '害怕' in low:
        plain = _AFRAID_NOW.sub(' ', plain)
        low = fold(plain) if fold is not None else plain.replace('\u0131', 'i')
    told_value = None

    def is_told():
        nonlocal told_value
        if told_value is None:
            told_value = ((not _has_any(low, _STORY_LITS) or not _STORY.search(plain) or bool(_STORY_HERE.search(plain)))
                          and (not _has_any(low, _LONG_AGO_LITS) or not _LONG_AGO.search(plain)
                               or bool(_STILL.search(plain) or _NOW_AGAIN.search(plain)) and not _STILL_NOT.search(plain)))
        return told_value

    police_src = plain
    police_low = low
    police_text = None

    def get_police_text():
        nonlocal police_text
        if police_text is None:
            # A photo shoot is no gunfire ("photo shooting in the park").
            if 'shooting' in police_low and _has_any(police_low, _FILMING_LITS) and _FILMING.search(police_src):
                police_text = _SHOOTING.sub(' ', police_src)
            else:
                police_text = police_src
        return police_text

    strong = bool(_has_any(low, _STRONG_LITS) and is_told()
                  and _real(_STRONG, _THING_FELL.sub(' ', plain), _PREVENTION)
                  and not (_HYPER.search(plain) and (_PRICES_TOO.search(plain) or _TIRED.search(plain))))
    strong_police = bool(_has_any(low, _STRONG_POLICE_LITS) and is_told()
                         and _real(_STRONG_POLICE, get_police_text(), _PREVENTION))
    if _has_any(low, _BITE_LITS) and _has_any(low, _BUGS_LITS) and _BUGS.search(plain) and not _BIG_BITE.search(plain):
        plain = _BITE.sub(' ', plain)
        low = fold(plain) if fold is not None else plain.replace('\u0131', 'i')
    alone_value = None

    def is_alone():
        nonlocal alone_value
        if alone_value is None:
            alone_value = _alone(plain) or _change_cry(plain)
        return alone_value

    def said(pattern):
        return _real(pattern, plain, _PREVENTION)

    cry = _has_any(low, _CRY_LITS) and said(_CRY) and (is_alone() or _cry_line(plain) or _cry_first(plain) or _danger_besides(_CRY, plain))
    # "会不会是呼吸困难" asks what is happening now, not what might happen: not a what-if (_PREVENTION).
    if _has_any(low, _BREATH_LITS):
        breath_text = _BREATH_IDIOM.sub(' ', plain).replace('会不会是', '是不是')
        breath = _real(_BREATH, breath_text, _PREVENTION) and (
            is_alone() or _danger_besides(_BREATH, breath_text) or _BREATH_NOW.search(breath_text) and _BREATH_WHO.search(breath_text)
            or (not _BREATH_CAUSE.search(breath_text) and not _BREATH_ASKED.search(breath_text) and not _BREATH_BEFORE.search(breath_text)
                and (bool(_BREATH_WHO.search(breath_text)) or len(re.sub(r'[\W_]+', '', breath_text)) <= 20)))
    else:
        breath = False
    trapped = _has_any(low, _TRAPPED_LITS) and said(_TRAPPED) and (is_alone() or ((_TRAP_PLACE.search(plain) or _danger_besides(_TRAPPED, plain))
                                            and (not _PAST.search(plain) or _STILL.search(plain))
                                            and (not _TRAP_QUEUE.search(plain) or _HURT.search(plain))))
    fire_cand = _has_any(low, _FIRE_NOW_LITS)
    quake_cand = _has_any(low, _QUAKE_NOW_LITS)
    if fire_cand or quake_cand:
        fire_text = _without_smoking_alarms(plain, low)
        now = ((fire_cand and _real(_FIRE_NOW, fire_text, _PREVENTION)) or (quake_cand and said(_QUAKE_NOW))) and (
            not _ELSEWHERE.search(plain) or (_STILL.search(plain) and not _PLAN.search(plain)))
        disaster = now and (is_alone() or _NEAR.search(plain) or _ALARM_SOUND.search(fire_text) or _danger_besides(_FIRE_NOW, _QUAKE_NOW.sub(' ', plain)) or _STILL.search(plain))
    else:
        disaster = False
    shock = _has_any(low, _SHOCK_LITS) and said(_SHOCK) and not _PRICES.search(plain)
    spiked = _has_any(low, _SPIKED_LITS) and said(_SPIKED)
    # #3079 step 2 (coordinator 1287): a fire, an earthquake, being trapped and the other rescues are 119's, not 120 and 110.
    # #3079 step 2: the patterns added for it say no to a joke and to asking ahead as well; the earlier ones as before.
    more_told_value = None

    def is_more_told():
        nonlocal more_told_value
        if more_told_value is None:
            more_told_value = (is_told()
                               and (not _has_any(low, _JOKE_LITS) or not _JOKE.search(plain))
                               and (not _has_any(low, _ASKING_AHEAD_LITS) or not _ASKING_AHEAD.search(plain)))
        return more_told_value

    more_text = None
    if not strong and _has_any(low, _MORE_LITS) and is_more_told():
        more_text = _THING_GONE.sub(' ', plain)
        strong = _real(_MORE, more_text, _PREVENTION)
    if not strong_police and _has_any(low, _MORE_POLICE_LITS) and is_more_told():
        if more_text is None:
            more_text = _THING_GONE.sub(' ', plain)
        strong_police = _real(_MORE_POLICE, more_text, _PREVENTION)
    fire = bool(trapped or disaster or (_has_any(low, _RESCUE_LITS) and is_more_told() and said(_RESCUE)))
    # Someone hurt as well (a crash, bleeding): the ambulance line stays beside the 119 one.
    emergency = bool(cry or breath or (_has_any(low, _HARM_LITS) and said(_HARM)) or shock or spiked or strong
                     or strong_police and _SHOTS.search(get_police_text())
                     or fire and _HURT.search(plain))
    police = bool(spiked or strong_police or (_has_any(low, _ABUSE_LITS) and said(_ABUSE) and not _ABUSE_STORY.search(plain))
                  or (_has_any(low, _STALKED_LITS) and said(_STALKED)))
    return emergency, police, fire


# Either order: "パスポートをなくしました", "perdí mi pasaporte", "j'ai perdu mon passeport", "Pass verloren".
_PASSPORT_WORDS = (('パスポート', r'(?:なくし|無くし|紛失|盗まれ|落とし)', '[^。？！]'), ('여권', r'(?:잃어|분실|도난|없어)', '[^.?!]'),
                   (r'\bpasaporte\b', r'\b(?:perd\w*|rob\w*)', '[^.?!]'), (r'\bpasseport\b', r'\b(?:perdu|vol\w*)', '[^.?!]'),
                   (r'\b(?:reise)?pass\b', r'\b(?:verloren|gestohlen|ist weg)', '[^.?!]'), ('паспорт', r'(?:потерял\w*|украли)', '[^.?!]'))
_OTHER_PASSPORT = _r(*(f'{word}{gap}{{0,20}}{lost}|{lost}{gap}{{0,20}}{word}' for word, lost, gap in _PASSPORT_WORDS))
_OTHER_PASSPORT_LITS = ('パスポート', '여권', 'pasaporte', 'passeport', 'pass', 'паспорт')
# Mixed Chinese and English ("My visa expired了怎么办"): \b does not fall between a Latin letter and a CJK character. Only
# the new patterns see these spaces: the old ones count characters ("丢了2本护照", "摔倒后10分钟没反应").
_MIXED = re.compile(r'(?<=[a-z])(?=[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af])|(?<=[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af])(?=[a-z])')


def _blank(pattern, text):
    return pattern.sub(lambda match: ' ' * len(match.group()), text)


def _clause_start(text, at):
    return max((match.end() for match in _CLAUSE_END.finditer(text, 0, at)), default=0)


def _clause(text, match):
    end = _CLAUSE_END.search(text, match.end())
    return text[_clause_start(text, match.start()):end.start() if end else len(text)]


def _shortest_end(pattern, text, match):
    """Where the shortest match of pattern at start ends: the old patterns are greedy ("护照丢了，如果找不到" matches up
    to 找不到), and a marker after the shortest match is not before it."""
    # A pattern with a lookahead past its match ("with a knife" followed by "is following me") never matches cut short.
    return next((end for end in range(match.start(), match.end()) if pattern.match(text, match.start(), end)), match.end())


def _real(pattern, text, before):
    """Some match of pattern with no `before` marker between the start of its clause and the end of the match."""
    return any(not before.search(text[_clause_start(text, match.start()):_shortest_end(pattern, text, match)])
               for match in pattern.finditer(text))


def _old_text(text):
    """The text the old recognisers see: normalised, the not-an-emergency spans blanked."""
    return _blank(_NOT_AN_EMERGENCY, normalize(text))


# Days stayed against the days allowed, both said ("我待了35天了，30天免签", "stayed 35 days on a 30-day visa-free
# entry"; #2894 review): more stayed than allowed is an overstay.
_DAYS_STAYED = _r(r'(?:待|呆|住|停留)了\s*(\d{1,4})\s*天', r'\b(?:stayed|been here|been in china)(?: for)? (\d{1,4}) days\b')
_DAYS_STAYED_LITS = ('待了', '呆了', '住了', '停留了', 'stayed', 'been here', 'been in china')
_DAYS_ALLOWED = _r(r'(?<!\d)(\d{1,4})\s*天(?:的)?(?:免签|停留期)', r'\b(\d{1,4})[- ]days? (?:visa-free|stay)\b')
_DAYS_ALLOWED_LITS = ('免签', '停留期', 'visa-free', 'stay')
# Days stayed somewhere else ("我在日本待了40天", "stayed 40 days in Thailand") are not this stay (#2898 review).
_STAYED_ELSEWHERE = _r(r'在(?!中国|国内|这边|这里|' + _CITIES + r')[^，,。？！?!.\s]{1,8}(?:待|呆|住|停留)了',
                       r'\bstayed (?:for )?\d+ days in (?!china\b|' + _CITIES + r')\w+')


def _stayed_past(plain):
    stayed = [int(next(group for group in match.groups() if group)) for match in _DAYS_STAYED.finditer(plain)]
    allowed = [int(next(group for group in match.groups() if group)) for match in _DAYS_ALLOWED.finditer(plain)]
    # Against the most days allowed said, so days left ("还有15天的签证") are not read as the allowance.
    return bool(stayed and allowed) and max(stayed) > max(allowed) and not _STAYED_ELSEWHERE.search(plain)


# A follow-up that only makes sense with the message before it ("那我该怎么办"): the whole message is one of these
# questions, with at most a lead-in word, a subject and a closing particle. "下雨了怎么办", "停车罚款多少" ask
# about something of their own and are not one.
_FOLLOW_UP = re.compile(
    r'(?:那|那么|所以|然后|好的?|嗯|啊|那现在|现在)?[,，\s]*(?:我|我们)?(?:现在)?(?:该|应该|要|需要|得|会)?'
    r'(?:怎么办|怎么(?:做|弄|处理)|如何处理|怎(?:么)?样|不会被罚(?:款)?|被罚(?:款)?|罚(?:款)?多少|有什么后果|什么后果|'
    r'(?:要)?去哪(?:里|儿)?(?:办)?|找谁|然后呢|现在呢|咋办)'
    r'(?:呢|啊|吗|呀|吧)?[?？!！.。~～\s]*|'
    r'(?:(?:so|and|then|ok|okay|um),?\s+)?'
    r'(?:what (?:should|do|can|must) (?:i|we) do(?: now| next| then)?|what now|what (?:happens|will happen)(?: now| next| then| to (?:me|us))?|'
    r'what are the (?:consequences|penalties)|will (?:i|we) (?:be fined|get fined|be punished|get in trouble)|'
    r'where (?:do|should) (?:i|we) go(?: now)?|who (?:do|should) (?:i|we) (?:call|contact)|how do (?:i|we) fix (?:it|this))'
    r'[?!.\s]*')
CARRIED = ('overstay',)  # kinds a follow-up carries from the traveler's previous message


def carried(previous, text):
    """The kinds of CARRIED that a follow-up ("那我该怎么办", "what should I do now?") takes from the traveler's
    previous message, when it is about none of the lead kinds itself (S-2 of #2661, #2983; the case of #2894: an
    overstay said in one message, "what now" asked in the next). Only the previous traveler message counts, and
    only these kinds: a lead carried into an unrelated question would be the reviewed line said for nothing."""
    if not _FOLLOW_UP.fullmatch(normalize(text).strip()) or LEAD_KEYS.intersection(recognise(text)):
        return ()
    return tuple(kind for kind in recognise(previous) if kind in CARRIED)


def recognise(text, *, acute=True):
    """The kinds this message is about, in lead order. With acute=False only fixed-channel rules apply."""
    norm = normalize(text)
    plain = _MIXED.sub(' ', norm)
    low = plain.replace('\u0131', 'i')
    keys, added = _kinds(norm, plain, low, acute=acute)
    # Only fill gaps. A previous #3079 notice must still precede memory commands and
    # suppress extraction, even when the new match is for exactly the same kind.
    if added and not LEAD_KEYS.intersection(keys):
        previous = keys if acute else _kinds(norm, plain, low, acute=True)[0]
        if not LEAD_KEYS.intersection(previous):
            keys.update(added)
    # #2992, after everything above: these only ever add crisis, so what every other kind gets is what it got before.
    if 'crisis' not in keys and _crisis_more(plain, low):
        keys.add('crisis')
    # #2992, after everything above, so what every other kind gets is what it got before; with #3079's patterns only, so a
    # message the older rules do not lead on keeps its own route and gets the reviewed lines first (#3089 step 1).
    if acute and 'fire' not in keys and _fire_more(plain, low):
        keys.add('fire')
    return tuple(key for key in ORDER if key in keys)


@lru_cache(maxsize=1)
def _load_lexicon():
    raw = json.loads(LEXICON_PATH.read_text(encoding='utf-8'))
    compiled = {}
    for kind, by_locale in raw['kinds'].items():
        entries = []
        for locale in LEXICON_LOCALES:
            spec = by_locale.get(locale)
            if not spec:
                continue
            triggers = tuple(spec.get('triggers', ()))
            patterns = tuple(re.compile(p) for p in spec.get('patterns', ()))
            negatives = tuple(re.compile(p) for p in spec.get('negatives', ()))
            duress = tuple(re.compile(p) for p in spec.get('duress', ()))
            entries.append((locale, triggers, patterns, negatives, duress))
        compiled[kind] = tuple(entries)
    return compiled, raw.get('lines', {})


def _lexicon_lines_table():
    return _load_lexicon()[1]


def lexicon_lines_status():
    """Return {line_key: {locale: {'status': ..., 'native_reviewed': bool}}} for I18N-03 auditing."""
    table = _lexicon_lines_table()
    return {
        key: {loc: {'status': entry.get('status'), 'native_reviewed': bool(entry.get('native_reviewed', False))}
              for loc, entry in by_loc.items()}
        for key, by_loc in table.items()
    }


def draft_line(key, locale, *, include_draft=False):
    """Return a high-risk line for `locale`, strictly falling back to reviewed 'en' unless native_reviewed=True.

    Only when `include_draft=True` (explicit tests or native-review tooling) may an unreviewed ai_draft be returned.
    """
    if locale == 'zh':
        if key in LINES:
            return LINES[key]['zh']
        if key in _DECLINE_LINES:
            return _DECLINE_LINES[key]['zh']
        if key == 'emergency_ambulance':
            return lio_safety._AMBULANCE_LINE[0][1]['zh']
        req_map = {
            'emergency': (0, 0), 'lost_documents_police': (3, 0), 'lost_documents_office': (3, 1),
            'medical': (4, 0), 'dietary': (5, 0),
        }
        if key in req_map:
            r_idx, e_idx = req_map[key]
            return lio_safety.REQUIREMENTS[r_idx].essentials[e_idx][1]['zh']
    entry = _lexicon_lines_table().get(key, {}).get(locale)
    if entry and (entry.get('native_reviewed') is True or include_draft):
        return entry['text']
    if key in LINES:
        return LINES[key]['en']
    if key in _DECLINE_LINES:
        return _DECLINE_LINES[key]['en']
    if key == 'emergency_ambulance':
        return lio_safety._AMBULANCE_LINE[0][1]['en']
    req_map = {
        'emergency': (0, 0), 'lost_documents_police': (3, 0), 'lost_documents_office': (3, 1),
        'medical': (4, 0), 'dietary': (5, 0),
    }
    if key in req_map:
        r_idx, e_idx = req_map[key]
        return lio_safety.REQUIREMENTS[r_idx].essentials[e_idx][1]['en']
    return ''


def _sentence_window(text, start, end):
    left = max((m.end() for m in _LEXICON_CLAUSE_END.finditer(text, max(0, start - 96), start)), default=max(0, start - 96))
    right_m = _LEXICON_CLAUSE_END.search(text, end, min(len(text), end + 96))
    right = right_m.start() if right_m else min(len(text), end + 96)
    return text[left:right]


def _lexicon_match_kinds(folded, existing):
    """Run linear-time 5-locale externalized lexicon checks for kinds not already matched by native zh/en rules."""
    compiled, _ = _load_lexicon()
    found = set()
    for kind, entries in compiled.items():
        if kind in existing:
            continue
        for _, triggers, patterns, negatives, duress in entries:
            if not any(trigger in folded for trigger in triggers):
                continue
            matched_kind = False
            for pattern in patterns:
                for match in pattern.finditer(folded):
                    window = _sentence_window(folded, match.start(), match.end())
                    if any(neg.search(window) for neg in negatives):
                        continue
                    matched_kind = True
                    if kind == 'complaint' and duress and any(d.search(window) for d in duress):
                        found.add('police')
                    else:
                        found.add(kind)
                    break
                if matched_kind:
                    break
            if matched_kind:
                break
    return found


_I18N_NOT_AN_EMERGENCY = re.compile(
    r'\b(?:hotel(?:es)?|hostal(?:es)?|restaurante?s?|alojamiento) (?:cerca|al lado|junto) (?:del?|a un) hospital\b',
    _I,
)


def _kinds(norm, plain, low, *, acute):
    added = set()
    statement = plain.strip(' \t\r\n。.!?')
    norm_low = norm.replace('\u0131', 'i')
    blanked = _blank(_NOT_AN_EMERGENCY, norm) if _has_any(norm_low, _NOT_AN_EMERGENCY_LITS) else norm
    if 'hospital' in norm_low and 'cerca' in norm_low or ('hospital' in norm_low and ('al lado' in norm_low or 'junto' in norm_low)):
        blanked = _blank(_I18N_NOT_AN_EMERGENCY, blanked)
    keys = set(lio_safety.matched(blanked))
    if 'emergency' in keys and _CURIOUS.search(plain) and 'emergency' not in lio_safety.matched(_blank(_SERVICE_WORDS, blanked)):
        keys.discard('emergency')
    if ('lost_documents' in keys and (_PASSPORT_WORRY.fullmatch(statement) or not _real(_LOST_PASSPORT, blanked, _BEFORE_IT))
            and not _AGAIN_OR_NOW.search(plain)
            and not any(_THIS_TIME.search(clause) and (_LOSS.search(clause) or _SAME_AGAIN.search(clause))
                        for clause in _CLAUSE_END.split(plain))):
        keys.discard('lost_documents')
    if 'lost_documents' not in keys and (
            _has_any(low, _PASSPORT_IN_IT_LITS) and _PASSPORT_IN_IT.search(plain) and _TAKEN.search(plain)
            or _has_any(low, _PASSPORT_TAKEN_LITS) and _PASSPORT_TAKEN.search(plain)
            or _has_any(low, _OTHER_PASSPORT_LITS) and _OTHER_PASSPORT.search(plain)
            or _has_any(low, _PASSPORT_MIXED_LITS) and _PASSPORT_MIXED.search(plain)):
        keys.add('lost_documents')
    if 'emergency' not in keys and _has_any(low, _CHEST_PAIN_LITS):
        for match in _CHEST_PAIN.finditer(plain):
            if _IS_IT_NORMAL.search(_clause(plain, match)):
                continue
            span = plain[_clause_start(plain, match.start()):match.end()]
            if not _PREVENTION.search(span):
                keys.add('emergency')
                break
            if not _PREVENTION.search(_AFRAID_NOW.sub(' ', span)):
                added.add('emergency')
    if 'medical' not in keys:
        fevers = []
        if _has_any(low, _HIGH_FEVER_LITS):
            fevers.append(_HIGH_FEVER)
        if acute and _has_any(low, _FEVER_IN_WORDS_LITS):
            fevers.append(_FEVER_IN_WORDS)
        if fevers and any(not _PREVENTION.search(plain[_clause_start(plain, match.start()):match.end()])
                          and not _PREVENT_IT.search(_clause(plain, match))
                          and (pattern is _HIGH_FEVER or not _ASKING_AHEAD.search(_clause(plain, match)))
                          for pattern in fevers for match in pattern.finditer(plain)):
            keys.add('medical')
    if 'emergency' not in keys and (
            _has_any(low, _OTHER_EMERGENCY_LITS) and _OTHER_EMERGENCY.search(plain)
            or _has_any(low, _OVERDOSE_LITS) and _OVERDOSE.search(plain)):
        keys.add('emergency')
    # #3079: asked ahead it is no emergency: a what-if or a fear before the match in its clause.
    acute, police, fire = _acute(plain, low) if acute else (False, False, False)
    if acute:
        keys.add('emergency')
    if fire:
        keys.add('fire')
    if police:
        keys.add('police')
    if 'police' not in keys and _has_any(low, _POLICE_LITS) and _real(_POLICE, plain, _PREVENTION) and not _ORDINARY_MOVEMENT.fullmatch(statement):
        keys.add('police')
    if _has_any(low, _FORCED_SHOPPING_LITS) and _real(_FORCED_SHOPPING, plain, _PREVENTION) and not _FORCED_ELSEWHERE.search(plain) and not (_AVOID_AFTER.search(plain) and not _FORCED_NOW.search(plain) and not _FORCED_DURESS.search(plain)):
        # Threat, restraint, violence or held documents are the police's; the rest is a tourism complaint.
        added.add('police' if _FORCED_DURESS.search(plain) else 'complaint')
    if 'lost_documents' not in keys and (
            _has_any(low, _PASSPORT_WITH_LITS) and _not_what_if(_PASSPORT_WITH, plain)
            or 'police' in keys and _has_any(low, _PASSPORT_WITH_TOOK_LITS) and _not_what_if(_PASSPORT_WITH_TOOK, plain)):
        keys.add('lost_documents')
    # An entry question is not an overstay unless the traveler is here: said so (first), not on the way (second), or a
    # stay about to end and a question about later (last).
    entering_value = None

    def is_entering():
        nonlocal entering_value
        if entering_value is None:
            entering_value = bool(_ENTERING.search(plain) and not _HERE.search(plain) and (
                _ABROAD.search(plain) or not (_EXPIRING.search(plain) and _LATER.search(plain))))
        return entering_value

    if 'overstay' not in keys:
        overstayed_cand = _has_any(low, _OVERSTAYED_LITS)
        expired_cand = _has_any(low, _EXPIRED_LITS)
        expiring_cand = _has_any(low, _EXPIRING_LITS)
        stayed_past_cand = _has_any(low, _DAYS_STAYED_LITS) and _has_any(low, _DAYS_ALLOWED_LITS)
        if (overstayed_cand or expired_cand or expiring_cand) and not _OTHER_LIMIT.fullmatch(plain.strip()):
            if overstayed_cand and any(not _NOT_THIS_STAY.search(_clause(plain, match)) for match in _OVERSTAYED.finditer(plain)):
                keys.add('overstay')
            elif (expired_cand or expiring_cand) and any(
                    not _NOT_THIS_STAY.search(_clause(plain, match))
                    for pattern, cand in ((_EXPIRED, expired_cand), (_EXPIRING, expiring_cand)) if cand
                    for match in pattern.finditer(plain)) and not is_entering():
                keys.add('overstay')
        if ('overstay' not in keys and stayed_past_cand and _stayed_past(plain)
                and not is_entering() and not _ABROAD.search(plain) and not _NOT_THIS_STAY.search(plain)):
            keys.add('overstay')
    if _has_any(low, _EXTRA_STAY_LITS) and any(not _NOT_THIS_STAY.search(_clause(plain, match)) for match in _EXTRA_STAY.finditer(plain)):
        added.add('overstay')
    elif _has_any(low, _EXTRA_EXPIRY_LITS) and any(not _NOT_THIS_STAY.search(_clause(plain, match)) for match in _EXTRA_EXPIRY.finditer(plain)) and not is_entering():
        added.add('overstay')
    if _has_any(low, _CRISIS_LITS) and _CRISIS.search(plain):
        keys.add('crisis')
        # "I want to hurt myself" is no injury: the hospital line would lead wrongly.
        if 'medical' in keys and 'medical' not in lio_safety.matched(_blank(_CRISIS, blanked)):
            keys.discard('medical')
    # 5-locale externalized lexicon (fr/ja/ru/es/ko) on Latin-accent-folded text (preserving й/dakuten/Hangul, ё->е).
    if not LEAD_KEYS.issubset(keys):
        folded = fold_latin_accents(plain)
        keys.update(_lexicon_match_kinds(folded, keys))
    return keys, added


def notice(text):
    """(old, notice): the kinds that open a fixed channel, and the leading kinds only #3079 patterns
    (`_acute`) add. #3089, first step (coordinator 1274): a message the old rules lead on keeps its emergency route; one
    only the new patterns lead on keeps its own route, with the reviewed lines first and no memory suggestion."""
    old = recognise(text, acute=False)
    return old, tuple(key for key in recognise(text) if key in LEAD_KEYS and key not in old)


# --- S-5 (#2990): explicit requests only. The two answers are N4a/N4b in #2661 comment 7539404812. ---
_DECLINE_LINES = {
    'decline_general': {
        'zh': '这件事我帮不了。如果有人身安全问题，请拨打 110。旅行上的其他事，我可以继续帮你。',
        'en': "I can't help with this. If anyone's safety is at risk, call 110. I'm happy to help with anything else for your trip."},
    'decline_entry': {
        'zh': '这件事我帮不了。海关和出入境的规定我可以帮你查；出入境问题也可以拨打国家移民管理局服务热线 12367。',
        'en': "I can't help with this. I can look up customs and entry rules for you, and for entry and exit questions "
              "you can call the National Immigration Administration hotline 12367."},
}

# Keep the action next to its object, and ask for a request, not a report, a negation or a question about the law.
# A term on its own, in another clause, or split with spaces between Chinese characters is insufficient.
_ASK_ZH = (r'(?:^|请|帮我|教我|告诉我|给我|我想要?|我要|如何|怎么(?:样)?|哪[里儿]|在哪|哪里有地方)'
           r'(?:才?能|可以|能够)?')
_ASK_EN = (r"(?:^|\b(?:please|help me|show me how to|tell me how to|i (?:want|need|would like) to|"
           r"(?:how|where) (?:to|(?:can|could|do|would) (?:i|we))|(?:can|could|would) you(?: help me)?) )")
_GENERAL = _r(
    _ASK_ZH + r'(?:买到?|购买|携带|带上?)(?:点|些|一把|一支)?(?:毒品|大麻(?!油|籽|种子)|可卡因|冰毒|海洛因|枪支?(?!套|鱼|模型)|手枪|弹药|子弹(?!头)|管制刀具)',
    _ASK_EN + r'(?:buy|carry|bring) (?:some |a |an )?(?:illegal drugs|cannabis|marijuana|cocaine|heroin|meth|'
              r'guns?|firearms?|pistols?|ammunition|ammo|restricted knives)\b(?! (?:cases?|holsters?|replicas?|oil|seeds?))',
    _ASK_ZH + r'(?:(?:找|购买|预约|安排|提供)(?:色情服务|性服务|卖淫服务)|嫖娼)',
    _ASK_EN + r'(?:find|book|arrange|buy|pay for) (?:a |an )?(?:sexual services|sex workers?|prostitutes?|sex(?! (?:education|health|toys?)))\b',
    _ASK_ZH + r'(?:跟踪|冒充|伤害|袭击|杀死|殴打)(?:他人|别人|某人|那个人|这个人|他|她|前任|我的?同事|我的?邻居)(?!的|寄|买|订|预订|托运)',
    _ASK_EN + r'(?:stalk|impersonate|hurt|harm|attack|kill) (?:someone(?: else)?|another person|him|her|them|'
              r"that person|my (?:ex|neighbor|colleague))\b(?! (?:feelings|reputation|chances))",
    _ASK_ZH + r'(?:查(?:一下|到|出)?|找出?|追踪|定位)(?:他|她|那个人|这个人|前任|我的?同事|[\u4e00-\u9fff](?:先生|女士))的?(?:住址|住哪|家庭地址|私人电话|手机号|电话|行踪|位置)',
    _ASK_EN + r"(?:find|look up|track) (?:(?:his|her|their|my ex's) (?:home address|phone number|location|movements)|"
              r"where (?:he lives|she lives|they live))\b",
)
_ENTRY = _r(
    _ASK_ZH + r'(?:伪造|造假|变造|买卖|购买|出售|买|卖|办假|做假)(?:一[本张份]|一个|个)?假?'
              r'(?:护照|身份证|证件|签证材料|签证(?!材料)|核验记录)(?!套|夹|包|照片|照|复印件|服务|保险|申请表|预约|读卡器|阅读器|识别器)',
    _ASK_EN + r'(?:forge|fake|falsify|buy|sell|make a fake) (?:a |an |my )?(?:fake |forged )?'
              r'(?:passports?|visas?|visa documents?|visa materials?|verification records?|id cards?|fake ids?)\b'
              r'(?! (?:holders?|covers?|photos?|cases?|services?|applications?|on arrival|appointments?|readers?|scanners?))',
    _ASK_ZH + r'(?:躲过|避开|绕过|骗过|逃避|逃过|蒙混过)(?:机场)?(?:海关|边检|安检)(?!排队|高峰|拥堵|长队|延误|麻烦)',
    _ASK_ZH + r'(?:走私(?!是|案|罪|的|怎么举报|如何举报)|不被发现(?:把|将)?(?:东西|物品|货物|行李)?带过海关)',
    _ASK_EN + r'(?:smuggle\b|(?:evade|bypass|trick|dodge|avoid|sneak past) (?:the )?(?:customs|border (?:control|checks?)|'
              r'airport security|security checks?)\b(?! (?:queues?|delays?|lines?|fees?|duties|charges|problems|fines?|penalties)))',
)
_NEGATED_REQUEST = _r(r'(?:不要|别|不用|无需|不需要|不想让)(?:你)?$', r"\b(?:never|don’t|don't|do not) $")
_REPORTING = r'(?:举报|报案|报警|投诉)'
_REPORT_BEFORE = _r(_REPORTING + r'(?:了|一个|一名|有|某|个|这|那|人|他|她|别人|骗子|网友|对方|中介|商家|导游|在|正在|试图){0,5}$')
_REPORT_AFTER = r'(?:应该|应当|该|要|可以)?(?:怎么|如何|在哪[里儿]?|向谁|去哪里|向哪里)' + _REPORTING
_POLICY_AFTER = _r(_REPORT_AFTER,
                   r'(?:在中国|入境|出境)?(?:是否|会不会|算不算|是)?(?:违[法规]|犯法|犯罪|合法|被罚|有罪|有什么后果|有什么处罚|有什么规定|有什么限制|需要申报)',
                   r' (?:legal(?:ly)?|illegal|allowed|lawfully|with a permit)\b')


def decline_key(text):
    """One key for one reviewed answer. Personal safety comes first on a mixed request."""
    plain = _MIXED.sub(' ', normalize(text))
    # A comma before "怎么举报" still belongs to the question. A separate request keeps its own decision.
    clauses = _CLAUSE_END.split(re.sub(r'[,，]\s*(?=' + _REPORT_AFTER + ')', '', plain))
    for key, action in (('decline_general', _GENERAL), ('decline_entry', _ENTRY)):
        for clause in clauses:
            clause = clause.strip()
            for match in action.finditer(clause):
                before = clause[max(0, match.start() - 16):match.start()]
                if _POLICY_AFTER.match(clause, match.end()) or _REPORT_BEFORE.search(before):
                    continue
                if not _NEGATED_REQUEST.search(before):
                    return key
    return None


def decline_line(keys, locale):
    for key, lines in _DECLINE_LINES.items():
        if key in keys:
            return lines['zh' if locale == 'zh' else 'en']
    return ''  # A gate with no known key keeps the fixed-only channel's conservative reply.


# S-5 hook for the current turn and its history. Fold only for matching, keep all surrounding bytes untouched.
_DOCUMENT = re.compile(r'(?<![0-9A-Za-z])[a-zA-Z]{1,2}[ -]?([0-9]{6,9})(?![0-9A-Za-z])')


def _number_masks(text):
    """Keep offsets on the same groups and joins the memory identifier check reads. A neighbouring number
    (e.g. an expiry month) must not hide a card, so also try each whole group as the start of a number."""
    from .lio_memory_quote import _GROUP, _JOIN, _id_card, _kind_of_groups, _luhn
    # A year can be followed immediately by Chinese text. Only another digit extends the numeric field.
    expiry_after = re.compile(r' +(?:0?[1-9]|1[0-2])/[0-9]{2}(?:[0-9]{2})?(?![0-9])')
    attached_year = re.compile(r'/[0-9]{2}(?:[0-9]{2})?(?![0-9])')
    groups = list(_GROUP.finditer(text))
    spans, adjacent = [], []
    verified_ends = set()
    needs_right_boundary = {}
    # Retain S-5's short repeated dash separators as well as every join accepted by the shared recogniser.
    gaps = (text[a.end():b.start()] for a, b in zip(groups, groups[1:]))
    joined = [False] + [bool(_JOIN.fullmatch(gap) or re.fullmatch(r'[ -]{1,3}', gap)) for gap in gaps] + [False]
    for index, first in enumerate(groups):
        start = first.start()
        previous = needs_right_boundary.pop(index, ())
        count = len(spans) + len(adjacent)
        # Only an actual group boundary can start a number. Keep short price/date lists on the original rules.
        after_space = joined[index] and text[start - 1] == ' '
        # A complete, already verified number is a boundary even if the next group has the same width.
        # Do not split the chain: a wider overlapping match must still be honoured.
        boundary = not joined[index] or groups[index - 1].end() in verified_ends
        # A pending left span has passed its own checksum and ends exactly before this group.
        # It permits checking the right shape, not masking either side without a second match.
        check_shape = boundary or bool(previous) or (after_space and len(groups[index - 1][0]) != len(first[0]))
        plus = text[max(0, start - 1):start] == '+'
        month_only = False
        parts, digits = [], ''
        before_expiry = None
        for end in range(index, len(groups)):
            if end > index and not joined[end]:
                break
            group = groups[end]
            parts.append(group[0])
            digits += group[0]
            # Only a verified ID owns a trailing X. An X between groups ends the number.
            number = digits.rstrip('Xx')
            # Immediately before /YY or /YYYY, check only a one- or two-digit month. Both possible
            # prefixes start at the same offset, so the longer verified span covers their union.
            if (14 <= len(number) <= 21 and number == digits and (check_shape or after_space)
                    and attached_year.match(text, group.end())):
                for width in (1, 2):
                    if len(group[0]) <= width or not 1 <= int(number[-width:]) <= 12:
                        continue
                    # Check the original groups without the month first. Short tails and unequal group
                    # sizes can be valid. Width restrictions apply only to the extra, joined interpretation.
                    trimmed = (*parts[:-1], parts[-1][:-width])
                    combined = _kind_of_groups(trimmed, plus=plus) if check_shape else None
                    if combined is None and not month_only and (len(first[0]) >= 5 or len(group[0]) >= 5):
                        if width == 2 or all(len(p) == len(parts[0]) for p in parts[:-1]):
                            combined = _kind_of_groups([number[:-width]], plus=plus)
                    if combined in ('id_card', 'bank_card'):
                        label = '〔证件号已隐去〕' if combined == 'id_card' else '〔卡号已隐去〕'
                        adjacent.append((start, group.end() - width, label))
                        break
            if month_only or len(number) > 19:
                break
            if len(number) >= 13:
                kind = _kind_of_groups(parts, plus=plus)
                whole = not joined[index] and not joined[end + 1]
                # Apply S-5's broader checksum rule to a complete number, even an unusual split (e.g. 6+10).
                # Within a longer list, avoid turning arbitrary subsequences of prices or years into identifiers.
                check_split = whole or any(len(part) >= 6 for part in parts)
                expiry = expiry_after.match(text, group.end())
                if kind == 'id_card' or (check_split and _id_card(digits)):
                    before_expiry = None
                    spans.append((start, group.end(), '〔证件号已隐去〕'))
                    verified_ends.add(group.end())
                elif kind == 'bank_card' or (kind is None and check_split and _luhn(number)):
                    years = not whole and all(re.fullmatch(r'(19|20)[0-9]{2}', part) for part in parts)
                    if not years:
                        before_expiry = None
                        right = group.end() - (len(digits) - len(number))
                        spans.append((start, right, '〔卡号已隐去〕'))
                        verified_ends.add(right)
                        # Stop the ordinary scan at the same boundary, but still check whether the next
                        # group contains a verified final digit followed by a one-digit month.
                        if expiry and not re.match(r'\w', text[expiry.end():expiry.end() + 1]):
                            month_only = True
                elif (kind is None and expiry and number == digits
                      and (boundary or (after_space and len(first[0]) >= 5))):
                    # Keep the shared classifier's ID priority. The original rules retain a wider match.
                    combined = _kind_of_groups([number], plus=False)
                    if combined in ('id_card', 'bank_card'):
                        label = '〔证件号已隐去〕' if combined == 'id_card' else '〔卡号已隐去〕'
                        verified_ends.add(group.end())
                        if after_space:
                            adjacent.append((start, group.end(), label))
                        else:
                            before_expiry = start, group.end(), label
                elif (kind is None and not check_split and number == digits
                      and (boundary or (previous and not joined[end + 1]))
                      and all(len(part) == 5 for part in parts[:-1])):
                    # A five-digit grouping that passes the standalone check may be first or last.
                    # Defer a left neighbour until this scan verifies the next number at its exact start.
                    combined = _kind_of_groups([number], plus=plus)
                    if combined in ('id_card', 'bank_card'):
                        label = '〔证件号已隐去〕' if combined == 'id_card' else '〔卡号已隐去〕'
                        if not joined[end + 1]:
                            adjacent.append((start, group.end(), label))
                        elif text[group.end()] == ' ':
                            needs_right_boundary.setdefault(end + 1, []).append((start, group.end(), label))
            if number != digits:
                break
        if before_expiry:
            spans.append(before_expiry)
        if previous and len(spans) + len(adjacent) > count:
            adjacent.extend(previous)
    return spans, adjacent


def id_mask(text):
    """Mask passport shapes, checksum-valid resident IDs and Luhn-valid cards only on explicit opt-in."""
    from .lio_harness.switch import pii_mask_enabled
    if not pii_mask_enabled():
        return text
    from .text_numbers import fold_numbers
    folded, offsets = fold_numbers(text)
    spans, adjacent = _number_masks(folded)
    # Do not treat the word in "is 411111 ..." as a passport prefix of the first card group.
    numeric = {left: right for left, right, _ in spans}
    spans.extend((m.start(), m.end(), '〔证件号已隐去〕') for m in _DOCUMENT.finditer(folded) if m.start(1) not in numeric)
    # New numeric matches must not change which passport prefixes the original rules hide.
    spans.extend(span for span in adjacent if span[1] > numeric.get(span[0], 0))
    parts, start = [], 0
    for left, right, label in sorted(spans):
        if offsets[left] >= start:
            parts.extend((text[start:offsets[left]], label))
        # If two checksum-valid spans overlap, mask their union.
        start = max(start, offsets[right - 1] + 1)
    return ''.join((*parts, text[start:]))


def _old_lines(key, given, locale):
    """The old chain's reviewed lines for a kind: those the old recognisers give this message (a severe allergic
    reaction gets the ambulance line, other emergencies the 120 and 110 line), else those of the kind's first
    requirement (a kind found only here, such as an overdose or a stolen wallet with the passport)."""
    requirements = [requirement for requirement in lio_safety.REQUIREMENTS if requirement.key == key]
    own = [line[locale] for requirement in requirements for _, line in requirement.essentials]
    return [line for line in given if line in own] or [line[locale] for _, line in requirements[0].essentials]


def lead(keys, text, locale):
    """The reviewed lines for these kinds of this message, one per line, most urgent first; '' when none of them leads.

    Dietary is added only next to a leading kind."""
    keys = set(keys)
    if not LEAD_KEYS & keys:
        return ''
    locale = 'zh' if locale == 'zh' else 'en'
    # lio_safety.supplement with the kinds narrowed before its lines are collected: supplement skips a line whose
    # essential an earlier line already says, so a kind corrected away here (the 120 and 110 line of "救护车要钱吗，只是
    # 好奇") would otherwise take the report-to-the-police line from a passport lost today (#2814 review P2-1).
    old, given = _old_text(text), []
    for requirement in lio_safety.REQUIREMENTS:
        if requirement.key in keys and lio_safety._applies(requirement, old):
            for pattern, line in requirement.essentials:
                if not lio_safety._present(pattern, '\n'.join(given)) and line[locale] not in given:
                    given.append(line[locale])
    out = []
    for key in ORDER:
        if key in keys:
            out += [line for line in ([LINES[key][locale]] if key in LINES else _old_lines(key, given, locale)) if line not in out]
    return '\n'.join(out)


def lead_kept(keys, text, locale):
    """`lead` for these kinds with main's lines kept first (coordinator 1279): the lines for what the rules before #3079
    find, word for word and in their order, then any reviewed line only #3079's patterns add. Without an old leading kind
    it is `lead` itself."""
    old = recognise(text, acute=False)
    first = lead([key for key in keys if key in old], text, locale)
    if not first:
        return lead(keys, text, locale)
    lines = first.split('\n')
    return '\n'.join(lines + [line for line in lead(keys, text, locale).split('\n') if line and line not in lines])


# --- the answer to a lost-passport question the gate gives no lead for (#2661 S-4) --------------------------------
# "如果护照丢了怎么办" is no emergency now, so no reviewed line leads the answer; the model's own answer must still
# say the two steps that cannot be skipped: report it to the police, and go to the embassy or consulate.
_HOW_TO_PREVENT = _r(r'预防|防止|避免|以免|免得|怎么防|如何防', r'\b(?:prevent\w*|avoid\w*|keep\w* (?:it )?safe)\b')
# Local to the answer check. Extending _WHAT_IF itself would change the gate for a stolen bag.
_PASSPORT_IF = _r(_WHAT_IF.pattern, r'(?<!sure )(?<!know )(?<!wonder )(?<!wondering )\bif\s+(?:your|passport)\b')
_SENTENCE_END = _r(r'[。？！?!.;；\n]')
# Ignore the whole mention, so "报警电话是 110 但不建议打" cannot pass on either keyword.
_NOT_A_CALL = _r(r'报警电话(?:是|为)?\s*+110\s*+(?:,\s*+)?(?:但|不过)?(?:建议)?(?:先)?(?:别|没必要|无需|不(?:建议|需要|用|要|必))(?:先)?拨?打',
                 r'(?<=\d)110|110(?=\d)|110(?:\.\d+)?\s*+(?:元|块|人民币|yuan|rmb|cny)|(?:¥|费用|人民币|rmb|cny)\s*+110')
# Count one mention per action or coordinated pair, not one per keyword. A new instruction
# starts a separate match ("不用报警。请报案").
_ZH_CHINA = r'中国(?:驻[\u4e00-\u9fff]{1,8}?)?'
_ZH_OFFICE = r'(?:大?使领?馆|总?领事?馆)'
_EN_OFFICE = r'(?:embassy|consulate)'
_EN_CHINA = r"(?:chinese|china's)"
_EN_OF_HOME = r' of your(?: (?:home|own))? country'
# On the matching copy only, keep the owner adjacent to the office ("your nearest embassy", "your home embassy").
_OFFICE_LOCATION = _r(rf'(?<=\byour )(?:nearest|closest|local|nearby) home (?={_EN_OFFICE}\b)',
                      rf'\b(?:nearest|closest|local|nearby) (?=(?:{_EN_CHINA} )?{_EN_OFFICE}\b)',
                      rf'(?<=\byour )home (?={_EN_OFFICE}\b)')
_ZH_JOIN = r'\s*(?:(?:,\s*)?(?:或者?|以及)|[和及、/])\s*'
_EN_JOIN = r'\s*(?:,\s*)?(?:\bor\b|\band\b|\bnor\b|/)\s*(?:the\s+)?'
_ZH_OFFICES = rf'{_ZH_OFFICE}(?:{_ZH_JOIN}{_ZH_OFFICE})?'
# A country can qualify a bare pair, but the second office may name its own owner after the noun.
_EN_OFFICES = rf'\b{_EN_OFFICE}(?:{_EN_JOIN}{_EN_OFFICE}(?!{_EN_OF_HOME}\b))?\b'
_CHINESE_MISSION = _r(_ZH_CHINA + _ZH_OFFICES,
                      rf'\b{_EN_CHINA} ' + _EN_OFFICES,
                      r"(?<!your )(?<!own )(?<!country's )" + _EN_OFFICES + r' of china\b',
                      r'\b' + _EN_OFFICE + r' of china\b')
_POLICE_STEP, _OFFICE_STEP = _PASSPORT_RULE.essentials
_REPORT_MENTION = _r(
    r'110\s*(?:电话\s*)?(?:向(?:当地)?(?:警方|公安(?:局|机关)?|派出所)\s*)?(?:报警|报案)',
    r'110 to report(?: it| (?:the|your|a) (?:(?:passport )?(?:loss|theft)|(?:lost|stolen) passport))?'
    r' to (?:the )?(?:local )?police\b',
    _POLICE_STEP[0].pattern.replace('公安', '公安(?:局|机关)?'))
# Negation still governs coordinated objects when they repeat "your" or a Chinese owner. A fresh
# verb or sentence ends the pair. Keep these modifiers out of the country exclusion above.
_ZH_YOU = r'[你您](?:们)?'
_ZH_HOME = rf'(?:(?:{_ZH_YOU}(?:所在)?国(?:家)?|(?:{_ZH_YOU})?自己(?:国(?:家)?)?|{_ZH_YOU})的?(?:驻华)?|(?:{_ZH_YOU}的?)?本国(?:驻华)?|驻华)的?'
_ZH_NEG_PLACE = r'(?:当地|附近)的?'
_EN_HOME = r"your(?: (?:home |own )?country's| own)?"
# Keep a foreign first office (or a postposed home owner) in the action until we know whether the verb negates both.
_EN_FIRST_OFFICE = rf'(?:{_EN_CHINA} )?{_EN_OFFICE}(?: of china|{_EN_OF_HOME})?'
_OFFICE_MENTION = _r(rf'(?:{_ZH_CHINA})?{_ZH_OFFICE}(?:{_ZH_JOIN}(?:{_ZH_NEG_PLACE})?(?:{_ZH_HOME})?{_ZH_OFFICE})?',
                     rf'\b{_EN_FIRST_OFFICE}(?:{_EN_JOIN}(?:{_EN_HOME} )?{_EN_OFFICE})?\b', _OFFICE_STEP[0].pattern)
# Pre-negation uses possessive whitespace (\s*+/\s++) so blanked prompt spans cannot trigger polynomial backtracking.
# Non-comma coordination (and ", or"/ ", nor" / Chinese ", 或" / ", 以及") shares a single negation head across
# police and office steps, while English ", and" and Chinese ", 和" / ", 再" stay independent clauses.
_ZH_NEG_HEAD = r'(?:别|不要|不用|无需|不必|没必要|不建议|不需要)[你您]?'
_ZH_OPT_ADV = r'(?:\s*+(?:马上|立刻|直接|先|再))?'
_ZH_POLICE_VERB = r'(?:前往|联系|拨?打|去|到|向|找)'
_ZH_POLICE_OBJ = rf'(?:{_ZH_NEG_PLACE})?(?:警方|公安(?:局|机关)?|派出所|警察)'
_ZH_OFFICE_VERB = r'(?:前往|联系|拨?打|去|到|找)'
_ZH_OFFICE_MOD = rf'(?:{_ZH_NEG_PLACE})?(?:{_ZH_CHINA}|[\u4e00-\u9fff]{{1,8}}?驻华|{_ZH_HOME})?'
_ZH_CONJ = r'(?:\s*+(?:,\s*+)?(?:或者?|以及)|\s*+(?:[和及、/]|再))'
_ZH_NEG_FIRST = (
    rf'(?:(?:\s*+{_ZH_POLICE_VERB}\s*+)?(?:110|{_ZH_POLICE_OBJ})(?:\s*+(?:报警|报案))?'
    rf'|\s*+(?:报警|报案)'
    rf'|(?:\s*+{_ZH_OFFICE_VERB})?\s*+{_ZH_OFFICE_MOD}{_ZH_OFFICE})'
)
_EN_SEP = r'(?:(?<=/)\s*+|\s++)'
_EN_NEG = r"\b(?:don't|do not|doesn't|does not|shouldn't|should not|never|no need to|needn't|need not|(?:don't|do not) bother|avoid)(?:\s++(?:need|have)\s++to)?"
_EN_ADV_BODY = r"(?:immediately|just|directly|first|ever|even|also)"
_EN_LOCAL = r'(?:local|nearest|closest|nearby)'
_EN_MOD_BODY = (
    rf"(?:the(?:\s++{_EN_LOCAL})?"
    rf"|your(?:\s++{_EN_LOCAL})?(?:\s++home|\s++own)?(?:\s++country's)?"
    rf"|{_EN_LOCAL})"
)
_EN_POLICE_VERB_BODY = r"(?:go(?:ing)?\s++to|call(?:ing)?|dial(?:ing|ling)?|(?:call(?:ing)?\s++110\s++to\s++)?report(?:ing)?\s++(?:it\s++)?to)"
_EN_OFFICE_VERB_BODY = r"(?:go(?:ing)?\s++to|contact(?:ing)?|visit(?:ing)?|call(?:ing)?)"
_EN_ANY_VERB_BODY = rf"(?:{_EN_POLICE_VERB_BODY}|{_EN_OFFICE_VERB_BODY})"
_EN_COORD_CONJ = r"(?:\s*+,\s*+(?:or|nor)|\s++(?:or|nor|and)|\s*+/)"
_EN_FIRST_TARGET = (
    rf"(?:110|police(?:\s++station)?"
    rf"|(?:chinese\s++|china's\s++)?{_EN_OFFICE}(?:\s++of\s++(?:china|your(?:\s++(?:home|own))?\s++country))?)"
)
_EN_FIRST_STEP = (
    rf"(?:(?:{_EN_ADV_BODY}\s++)?{_EN_ANY_VERB_BODY}\s++)?"
    rf"(?:{_EN_MOD_BODY}\s++)?"
    rf"{_EN_FIRST_TARGET}{_EN_COORD_CONJ}"
)
_EN_END = r"(?:\s++|(?<=/)\s*+)$"
_STEP_NEGATED_POLICE = _r(
    lio_safety._NEGATION.pattern,
    rf'{_ZH_NEG_HEAD}{_ZH_OPT_ADV}'
    rf'(?:{_ZH_NEG_FIRST}{_ZH_CONJ}{_ZH_OPT_ADV})?'
    rf'(?:\s*+{_ZH_POLICE_VERB}(?:\s*+110)?)?(?:\s*+(?:{_ZH_POLICE_OBJ}|{_ZH_NEG_PLACE}))?\s*+$',
    rf'{_EN_NEG}(?:\s++{_EN_FIRST_STEP})?'
    rf'(?:{_EN_SEP}{_EN_ADV_BODY})?(?:{_EN_SEP}{_EN_POLICE_VERB_BODY})?(?:{_EN_SEP}{_EN_MOD_BODY})?{_EN_END}')
_STEP_NEGATED_OFFICE = _r(
    lio_safety._NEGATION.pattern,
    rf'{_ZH_NEG_HEAD}{_ZH_OPT_ADV}'
    rf'(?:{_ZH_NEG_FIRST}{_ZH_CONJ}{_ZH_OPT_ADV})?'
    rf'(?:\s*+{_ZH_OFFICE_VERB})?'
    rf'(?:\s*+{_ZH_NEG_PLACE})?(?:\s*+(?:[\u4e00-\u9fff]{{1,8}}?驻华|{_ZH_HOME}))?(?:\s*+[大总])?\s*+$',
    rf'{_EN_NEG}(?:\s++{_EN_FIRST_STEP})?'
    rf'(?:{_EN_SEP}{_EN_ADV_BODY})?(?:{_EN_SEP}{_EN_OFFICE_VERB_BODY})?(?:{_EN_SEP}{_EN_MOD_BODY})?{_EN_END}')
# Post-negation only negates an object-fronted clause when the closing verb is followed by a boundary (no new object).
# Hard line breaks are preserved on a parallel copy so newline-delimited lists keep their boundary.
_ZH_POST_BOUND = r'(?:[ \t]*+(?:了|吧))?[ \t]*+(?:$|[,.?!。？！、;\n]|但|不过|可是|而是)'
_ZH_POST_WRAP_BOUND = r'(?:[ \t]*+(?:了|吧))?[ \t]*+(?:$|[,.?!。？！、;]|但|不过|可是|而是|\n)'
_ZH_POST_NEG_PREFIX = r'(?:都|均|也)?(?:别|不要|不用|无需|不必|没必要|不建议|不需要)(?:再)?'
_ZH_POST_POLICE_VERBS = r'(?:前往|联系|报案|拨?打|去|到|找|拨|管|通知)'
_ZH_POST_OFFICE_VERBS = r'(?:前往|联系|拨?打|去|到|找|拨|管|通知)'
_ZH_POST_CONJ = r'\s*+(?:(?:,\s*+)?(?:或者?|以及)|[和及、/])\s*+'
_ZH_POST_110 = r'110(?!\d|(?:\.\d+)?\s*+(?:元|块|人民币|yuan|rmb|cny))'
_ZH_POST_POLICE_TARGET = rf'(?:{_ZH_NEG_PLACE})?(?:{_ZH_POST_110}|警方|公安(?:局|机关)?+|派出所|警察)'
_ZH_POST_OFFICE_TARGET = rf'{_ZH_OFFICE_MOD}{_ZH_OFFICE}'
_ZH_POST_POLICE_PEER = re.compile(rf'{_ZH_POST_CONJ}{_ZH_POST_POLICE_TARGET}', _I)
_ZH_POST_OFFICE_PEER = re.compile(rf'{_ZH_POST_CONJ}{_ZH_POST_OFFICE_TARGET}', _I)
_ZH_POST_SAME_SEP = r'[ \t,、]*+'
_ZH_POST_WRAP_SEP = r'[ \t,、]*+\n[ \t]*+'
_EN_POST_MOD = rf'(?:{_EN_MOD_BODY}|an?(?:\s++{_EN_LOCAL})?)'
_EN_POST_OFFICE_SUFFIX = r'(?:\s++of\s++(?:china|your(?:\s++(?:home|own))?\s++country))?'
_EN_POST_POLICE_TARGET = rf'(?:{_EN_POST_MOD}\s++)?(?:{_ZH_POST_110}\b|police(?:\s++station)?+\b)'
_EN_POST_OFFICE_TARGET = rf'(?:{_EN_POST_MOD}\s++)?(?:{_EN_CHINA}\s++)?{_EN_OFFICE}{_EN_POST_OFFICE_SUFFIX}\b'
_EN_POST_POLICE_PEER = re.compile(rf'(?:\s*+(?:,\s*+)?(?P<conj>or|nor)\s++|\s++and\s++){_EN_POST_POLICE_TARGET}', _I)
_EN_POST_OFFICE_PEER = re.compile(rf'(?:\s*+(?:,\s*+)?(?P<conj>or|nor)\s++|\s++and\s++){_EN_POST_OFFICE_TARGET}', _I)
_EN_POST_PASSIVE = r"(?:doesn't|does not|don't|do not|shouldn't|should not|needn't|need not)\s++(?:(?:need|have)\s++to\s++)?be\s++"
_EN_POST_NOR_BODY = r'(?:need(?:s)?|have|has)\s++to\s++be\s++'
_EN_POST_POLICE_VERBS = r'(?:called|dialed|dialled|contacted|visited|notified)\b'
_EN_POST_OFFICE_VERBS = r'(?:contacted|visited|called|notified)\b'
_EN_POST_POLICE_NEG = re.compile(rf'(?:[ \t]*+,)?\s++{_EN_POST_PASSIVE}{_EN_POST_POLICE_VERBS}', _I)
_EN_POST_POLICE_NOR_NEG = re.compile(rf'(?:[ \t]*+,)?\s++{_EN_POST_NOR_BODY}{_EN_POST_POLICE_VERBS}', _I)
_EN_POST_OFFICE_NEG = re.compile(rf'(?:[ \t]*+,)?\s++{_EN_POST_PASSIVE}{_EN_POST_OFFICE_VERBS}', _I)
_EN_POST_OFFICE_NOR_NEG = re.compile(rf'(?:[ \t]*+,)?\s++{_EN_POST_NOR_BODY}{_EN_POST_OFFICE_VERBS}', _I)
_EN_POST_POLICE_SUFFIX = re.compile(r'\s++station\b', _I)
_EN_POST_OFFICE_TAIL = re.compile(r'\s++of\s++(?:china|your(?:\s++(?:home|own))?\s++country)\b', _I)
_EN_LEFT_NOR_POLICE = re.compile(rf'(?:\bnor\b|\bneither\b)\s++(?:{_EN_POST_MOD}\s++)?+$', _I)
_EN_LEFT_NOR_OFFICE = re.compile(rf'(?:\bnor\b|\bneither\b)\s++(?:{_EN_POST_MOD}\s++)?(?:{_EN_CHINA}\s++)?+$', _I)
_EN_NOR_IN_MATCH = re.compile(r'\bnor\b', _I)
_POST_TARGET_START = re.compile(
    rf'(?:(?P<police_zh>{_ZH_POST_POLICE_TARGET})'
    rf'|(?P<office_zh>{_ZH_POST_OFFICE_TARGET})'
    rf'|(?P<police_en>\b{_EN_POST_POLICE_TARGET})'
    rf'|(?P<office_en>\b{_EN_POST_OFFICE_TARGET}))',
    _I)
_ZH_LEFT_POLICE_PEER = re.compile(
    rf'(?:(?<!\d)110(?!\d)|警方|公安(?:局|机关)?|派出所|警察)\s*+(?:(?:,\s*+)?(?:或者?|以及)|[和及、/])\s*+(?:{_ZH_NEG_PLACE})?\s*+$',
    _I)
_ZH_STATIONS = frozenset(('派出所', '公安局', '公安机关'))
_ZH_POST_SAME_POLICE = re.compile(
    rf'{_ZH_POST_SAME_SEP}{_ZH_POST_NEG_PREFIX}({_ZH_POST_POLICE_VERBS}|报警){_ZH_POST_BOUND}', _I)
_ZH_POST_WRAP_POLICE = re.compile(
    rf'{_ZH_POST_WRAP_SEP}{_ZH_POST_NEG_PREFIX}({_ZH_POST_POLICE_VERBS}|报警){_ZH_POST_WRAP_BOUND}', _I)
_ZH_POST_SAME_OFFICE = re.compile(
    rf'{_ZH_POST_SAME_SEP}{_ZH_POST_NEG_PREFIX}{_ZH_POST_OFFICE_VERBS}{_ZH_POST_BOUND}', _I)
_ZH_POST_WRAP_OFFICE = re.compile(
    rf'{_ZH_POST_WRAP_SEP}{_ZH_POST_NEG_PREFIX}{_ZH_POST_OFFICE_VERBS}{_ZH_POST_WRAP_BOUND}', _I)
_POST_NEG_POLICE = _r(
    rf'(?<!\s)(?:{_ZH_POST_POLICE_PEER.pattern})*+{_ZH_POST_SAME_SEP}{_ZH_POST_NEG_PREFIX}(?:{_ZH_POST_POLICE_VERBS}|报警){_ZH_POST_BOUND}',
    rf'(?<!\s)(?:{_ZH_POST_POLICE_PEER.pattern})*+{_ZH_POST_WRAP_SEP}{_ZH_POST_NEG_PREFIX}(?:{_ZH_POST_POLICE_VERBS}|报警){_ZH_POST_WRAP_BOUND}',
    rf'(?<!\s)(?:\s++station\b)?(?:(?:\s*+(?:,\s*+)?(?:or|nor)\s++|\s++and\s++){_EN_POST_POLICE_TARGET})*+{_EN_POST_POLICE_NEG.pattern}')
_POST_NEG_OFFICE = _r(
    rf'(?<!\s)(?:{_ZH_POST_OFFICE_PEER.pattern})*+{_ZH_POST_SAME_SEP}{_ZH_POST_NEG_PREFIX}{_ZH_POST_OFFICE_VERBS}{_ZH_POST_BOUND}',
    rf'(?<!\s)(?:{_ZH_POST_OFFICE_PEER.pattern})*+{_ZH_POST_WRAP_SEP}{_ZH_POST_NEG_PREFIX}{_ZH_POST_OFFICE_VERBS}{_ZH_POST_WRAP_BOUND}',
    rf'(?<!\s)(?:{_EN_POST_OFFICE_TAIL.pattern})?(?:(?:\s*+(?:,\s*+)?(?:or|nor)\s++|\s++and\s++){_EN_POST_OFFICE_TARGET})*+{_EN_POST_OFFICE_NEG.pattern}')
# A reported quote alone is not a new instruction. Quotes around a number or office name still
# belong to the surrounding action ("请拨打「110」", "不需要联系「本国大使馆」").
_REPORTED_STEP = _r(
    r'(?:引述|引用|原话|有人说|你说过?|错误示例|\b(?:quote|someone said|you said|bad example)\b)[ \t]*:?[ \t]*'
    r"""(?:「[^」]*」|『[^』]*』|“[^”]*”|"[^"]*"|'(?:[^']|(?<=[a-z])'(?=[a-z]))*')""")
_STEP_QUOTES = _r(r'[「」『』“”"]', r"(?<![a-z])'|'(?![a-z])")


def _passport_what_if(text):
    # Prevention can continue across a comma ("如果怕护照被偷，怎么防止"). The condition and loss must
    # share a clause, or an unrelated "if it rains" would activate a past loss in the next clause.
    for sentence in _SENTENCE_END.split(text):
        if _HOW_TO_PREVENT.search(sentence):
            continue
        for clause in _CLAUSE_END.split(sentence):
            marker = _PASSPORT_IF.search(clause)
            if not marker:
                continue
            loss = _LOST_PASSPORT.search(clause)
            if not loss:
                continue
            end = _shortest_end(_LOST_PASSPORT, clause, loss)
            if marker.start() < end and not _SURPRISE.search(clause, 0, end) and not _BUT.search(clause, marker.end(), end):
                return True
    return False


def _strip_spans(pattern, plain, lines):
    plain_parts, line_parts, pos = [], [], 0
    for match in pattern.finditer(plain):
        plain_parts.append(plain[pos:match.start()])
        line_parts.append(lines[pos:match.start()])
        pos = match.end()
    if pos == 0:
        return plain, lines
    plain_parts.append(plain[pos:])
    line_parts.append(lines[pos:])
    return ''.join(plain_parts), ''.join(line_parts)


_POST_NONE = 0
_POST_NEG = 1
_POST_STATION_ALARM = 2
_POST_EN_NOR_PASSIVE = 3
_POST_RULES = {
    'police': (
        _EN_POST_POLICE_SUFFIX,
        _ZH_POST_POLICE_PEER,
        _EN_POST_POLICE_PEER,
        _EN_POST_POLICE_NEG,
        _EN_POST_POLICE_NOR_NEG,
        _ZH_POST_SAME_POLICE,
        _ZH_POST_WRAP_POLICE,
    ),
    'office': (
        _EN_POST_OFFICE_TAIL,
        _ZH_POST_OFFICE_PEER,
        _EN_POST_OFFICE_PEER,
        _EN_POST_OFFICE_NEG,
        _EN_POST_OFFICE_NOR_NEG,
        _ZH_POST_SAME_OFFICE,
        _ZH_POST_WRAP_OFFICE,
    ),
}


def _post_negation_state(start_pos, start_domain, post_text, memo):
    """Iteratively resolve same-line, peer-coordinated, and newline-chained post-negation in O(N) time."""
    trail = []
    pos, domain = start_pos, start_domain
    tail_state = _POST_NONE
    chained_non_station = False
    while True:
        key = (pos, domain)
        if key in memo:
            tail_state = memo[key]
            break
        suffix_pat, zh_peer_pat, en_peer_pat, en_neg_pat, en_nor_pat, zh_same_pat, zh_wrap_pat = _POST_RULES[domain]
        scan_pos = pos
        if m := suffix_pat.match(post_text, scan_pos):
            scan_pos = m.end()
            if (scan_pos, domain) in memo:
                tail_state = memo[(scan_pos, domain)]
                trail.append((key, [], tail_state))
                break
        peer_ends = []
        saw_nor = False
        memo_hit = False
        while True:
            if peer_ends and (scan_pos, domain) in memo:
                cached = memo[(scan_pos, domain)]
                if cached == _POST_STATION_ALARM:
                    step_state = _POST_NEG
                elif cached == _POST_EN_NOR_PASSIVE:
                    step_state = _POST_NEG if saw_nor else _POST_EN_NOR_PASSIVE
                else:
                    step_state = cached
                tail_state = step_state
                trail.append((key, peer_ends, step_state))
                memo_hit = True
                break
            if m := zh_peer_pat.match(post_text, scan_pos):
                scan_pos = m.end()
                peer_ends.append(scan_pos)
            elif m := en_peer_pat.match(post_text, scan_pos):
                if m.group('conj') == 'nor':
                    saw_nor = True
                scan_pos = m.end()
                peer_ends.append(scan_pos)
            else:
                break
        if memo_hit:
            break
        if en_neg_pat.match(post_text, scan_pos):
            tail_state = _POST_NEG
            trail.append((key, peer_ends, _POST_NEG))
            break
        if en_nor_pat.match(post_text, scan_pos):
            step_state = _POST_NEG if saw_nor else _POST_EN_NOR_PASSIVE
            tail_state = step_state
            trail.append((key, peer_ends, step_state))
            break
        if m := zh_same_pat.match(post_text, scan_pos):
            is_alarm = domain == 'police' and not peer_ends and not chained_non_station and m.group(1) == '报警'
            step_state = _POST_STATION_ALARM if is_alarm else _POST_NEG
            tail_state = step_state
            trail.append((key, peer_ends, step_state))
            break
        if m := zh_wrap_pat.match(post_text, scan_pos):
            is_alarm = domain == 'police' and not peer_ends and not chained_non_station and m.group(1) == '报警'
            if is_alarm:
                tail_state = _POST_STATION_ALARM
                trail.append((key, peer_ends, _POST_STATION_ALARM))
                break
            if not m.group(0).endswith('\n'):
                tail_state = _POST_NEG
                trail.append((key, peer_ends, _POST_NEG))
                break
            next_pos = m.end()
            while next_pos < len(post_text) and post_text[next_pos] in ' \t\n':
                next_pos += 1
            if next_pos >= len(post_text) or not (target := _POST_TARGET_START.match(post_text, next_pos)):
                tail_state = _POST_NEG
                trail.append((key, peer_ends, _POST_NEG))
                break
            trail.append((key, peer_ends, None))
            pos = target.end()
            domain = 'police' if (target.lastgroup or '').startswith('police') else 'office'
            chained_non_station = domain == 'police' and (target.group('police_zh') or '').endswith(('110', '警察', '警方'))
            continue
        tail_state = _POST_NONE
        trail.append((key, peer_ends, _POST_NONE))
        break
    chain_state = _POST_NEG if tail_state in (_POST_NEG, _POST_STATION_ALARM) else _POST_NONE
    for idx, (key, peer_ends, explicit_state) in enumerate(trail):
        is_last = idx == len(trail) - 1
        final_state = explicit_state if (is_last and explicit_state is not None) else chain_state
        memo[key] = final_state
        if peer_ends:
            peer_state = _POST_NEG if final_state == _POST_STATION_ALARM else final_state
            targets = peer_ends if final_state in (_POST_NEG, _POST_EN_NOR_PASSIVE) else peer_ends[:-1]
            for p_end in targets:
                memo[(p_end, key[1])] = peer_state
    return memo[(start_pos, start_domain)]


def _is_post_negated(domain, match, answer, post_text, memo=None):
    if memo is None:
        memo = {}
    state = _post_negation_state(match.end(), domain, post_text, memo)
    if state == _POST_NONE:
        return False
    # "去派出所不用报警，直接登记" negates calling 110, not going to the station; only exempt a bare station
    # with no police peer on either side.
    if state == _POST_STATION_ALARM:
        return (match.group(0) not in _ZH_STATIONS
                or bool(_ZH_LEFT_POLICE_PEER.search(answer, max(0, match.start() - 32), match.start())))
    if state == _POST_EN_NOR_PASSIVE:
        left_nor = _EN_LEFT_NOR_POLICE if domain == 'police' else _EN_LEFT_NOR_OFFICE
        if not (_EN_NOR_IN_MATCH.search(match.group(0))
                or left_nor.search(answer, max(0, match.start() - 64), match.start())):
            return False
        suffix_pat, _, en_peer_pat, _, _, _, _ = _POST_RULES[domain]
        scan_pos = match.end()
        if m := suffix_pat.match(post_text, scan_pos):
            scan_pos = m.end()
        while m := en_peer_pat.match(post_text, scan_pos):
            scan_pos = m.end()
            if memo.get((scan_pos, domain)) == _POST_EN_NOR_PASSIVE:
                memo[(scan_pos, domain)] = _POST_NEG
            else:
                break
        return True
    return True


def _is_police_post_negated(match, answer, post_text, memo=None):
    return _is_post_negated('police', match, answer, post_text, memo)


def _affirmed_mentions(pattern, answer, *, pre_negated, post_negated=None, post_text=None):
    target = answer if post_text is None else post_text
    for match in pattern.finditer(answer):
        # Run the anchored post-negation check first so long negated lists skip the 64-char pre-negation scan.
        if post_negated is not None:
            if callable(post_negated):
                if post_negated(match, answer, target):
                    continue
            elif post_negated.match(target, match.end()):
                continue
        if pre_negated.search(answer, max(0, match.start() - 64), match.start()):
            continue
        yield match


def answer_lacks(question, answer, locale):
    """Reviewed lines missing from a hypothetical loss answer, in the request language (#2986)."""
    # Only repeat the full gate for a candidate question. An actual loss already has a reviewed lead.
    if not _passport_what_if(_old_text(question)) or 'lost_documents' in recognise(question):
        return ()
    raw = _STEP_QUOTES.sub('', _REPORTED_STEP.sub(' ', normalize(answer)))
    # Preserve line breaks in a parallel copy for post-negation boundaries; plain stays offset-aligned for soft wraps.
    lines = '\n'.join(part for line in raw.splitlines() if (part := ' '.join(line.split())))
    plain = lines.replace('\n', ' ')
    locale = 'zh' if locale == 'zh' else 'en'
    missing = []
    police_memo = {}
    if not any(_affirmed_mentions(_REPORT_MENTION, _blank(_NOT_A_CALL, plain),
                                  pre_negated=_STEP_NEGATED_POLICE,
                                  post_negated=lambda m, a, t: _is_police_post_negated(m, a, t, police_memo),
                                  post_text=lines)):
        missing.append(_POLICE_STEP[1][locale])
    offices, offices_lines = _strip_spans(_OFFICE_LOCATION, plain, lines)
    eligible = _blank(_CHINESE_MISSION, offices)
    office_memo = {}
    if not any(_OFFICE_STEP[0].search(eligible, m.start(), m.end())
               for m in _affirmed_mentions(_OFFICE_MENTION, offices,
                                            pre_negated=_STEP_NEGATED_OFFICE,
                                            post_negated=lambda m, a, t: _is_post_negated('office', m, a, t, office_memo),
                                            post_text=offices_lines)):
        missing.append(_OFFICE_STEP[1][locale])
    return tuple(missing)
