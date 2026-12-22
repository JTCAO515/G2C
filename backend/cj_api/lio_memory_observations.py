"""R-3a (#2671): Background observations, R-1c merge, inquiry throttling, and baseline metrics.

Pure, zero-migration module. Enforces three hard red lines from `memory-plan-v3.md`:
1. Pending-only: background processing NEVER creates or mutates any `active` memory. Every emitted
   observation candidate is structurally locked to `status='pending_confirmation'`.
2. Privacy & inference block (L1-2): every event and unextracted utterance passes
   `lio_memory_preferences.sensitive()`, `lio_memory_private.private_categories()`,
   `lio_memory_quote.has_identifier()`, and an explicit body/health/mobility/religion/allergy/diet
   inference blacklist across raw, folded, compact, leetspeak, and pinyin views. Anything touching
   body, health, allergy, religion, or diet yields zero observation candidates.
3. Proactive inquiry throttling & zero-PII baseline metrics (L1-3): at most 1 candidate per turn,
   at most 3 per chat segment, forced 0 in `emergency`, `navigating`, `hurried`, or when a
   confirmation card is already shown this turn; `compute_candidate_baseline()` outputs only numeric
   counts/rates under safe canonical keys with zero traveller words or PII.
"""
import copy
from dataclasses import dataclass, field
import re
from typing import Mapping, Sequence
import unicodedata

from .lio_memory_chat_actions import (
    FREE_TEXT_SLOTS,
    MULTI_VALUE_SLOTS,
    SINGLE_VALUE_SLOTS,
    _canonical_value,
    _same_value,
)
from .lio_memory_labels import _detection_views
from .lio_memory_v3 import evaluate_candidate, turn_may_be_stored
from .lio_memory_preferences import (
    PREFERENCE_SLOTS,
    _FORMS,
    _REMEMBER,
    _value,
    sensitive,
)
from .lio_memory_private import private_categories
from .lio_memory_quote import has_identifier

STATUS_PENDING = 'pending_confirmation'
STATUS_ACTIVE = 'active'

MAX_CANDIDATES_PER_TURN = 1
MAX_CANDIDATES_PER_SEGMENT = 3
SUPPRESSED_CONTEXTS = frozenset({'emergency', 'navigating', 'hurried'})

DECISION_ACCEPTED = 'accepted'
DECISION_IGNORED = 'ignored'
DECISION_REJECTED = 'rejected'
VALID_DECISIONS = frozenset({DECISION_ACCEPTED, DECISION_IGNORED, DECISION_REJECTED})

_SAFE_BASELINE_CATEGORIES = frozenset({
    'travel.budget',
    'travel.interests',
    'travel.pace',
    'lodging.style',
    'quiet.entrance',
    'other',
    'price_focus',
    'currency_conversion',
    'photo_spots',
    'guide_requested',
    'museum_art',
    'nature_walks',
    'local_neighborhood',
    'boutique_lodging',
    'central_lodging',
    'quiet_entrance_choice',
})

# Explicitly forbidden slot prefixes/names even if a caller passes a structured slot directly.
_BLOCKED_SLOT_PREFIXES = (
    'diet.',
    'health.',
    'medical.',
    'body.',
    'mobility.',
    'religion.',
    'faith.',
    'allergy.',
    'companion.',
    'minor.',
    'heights.',
    'alcohol.',
    'food.',
    'eating.',
    'nutrition.',
)
_BLOCKED_SLOTS = frozenset({'diet', 'health', 'medical', 'body', 'mobility', 'religion', 'faith', 'allergy',
                            'companion', 'minor', 'heights', 'alcohol', 'food', 'eating', 'nutrition',
                            'step_rate', 'cadence', 'walking_pace'})

# Fields considered opaque structural IDs / timestamps (not scanned as natural text).
_OPAQUE_FIELDS = frozenset({'event_id', 'message_id', 'session_id', 'trip_id', 'timestamp', 'seen_at',
                            'created_at', 'last_seen_at'})

# Word-boundary and phrase patterns evaluated across raw, detection, NFD-folded, and leetspeak views.
_BLOCKED_ASCII_BODY = (
    # Allergies & food reactions
    r'allerg\w*|anaphyla\w*|epi[\s\-_.]*pens?|adrenalin\w*|auto[\s\-_.]*injector\w*|'
    r'intoleran\w*|celiac|coeliac|gluten|lactose|histamine|fodmap|sulfit\w*|sulphit\w*|'
    r'peanuts?|tree\s*nuts?|nuts?|walnuts?|cashews?|almonds?|hazelnuts?|pecans?|pistachios?|'
    r'shellfish|shrimps?|prawns?|crabs?|lobsters?|oysters?|scallops?|clams?|mussels?|squid|octopus|'
    r'dairy|milk|cheese|cream|butter|eggs?|wheat|barley|rye|buckwheat|soy|soya|sesame|mango|kiwi|'
    r'hives|rash(?:es)?|swollen|swelling|itch(?:y|ing)?|wheez\w*|'
    r'guo[\s\-_.]*min|'
    # Diseases, symptoms, medical & mental health
    r'diabet\w*|insulin|hypertension|hypotension|blood\s*pressure|blood\s*sugar|cholesterol|'
    r'asthma\w*|inhaler|cancer|tumo[u]?r|leukemia|chemo\w*|radiotherap\w*|dialysis|stroke|'
    r'dementia|alzheimer\w*|parkinson\w*|autis\w*|adhd|bipolar|ptsd|schizophren\w*|'
    r'depress\w*|anxiety\s*(?:disorder|attack)?|panic\s*attack|insomnia|sleep\s*apnea|'
    r'epilep\w*|seizure\w*|migraine\w*|vertigo|dizz(?:y|iness)|nause(?:a|ous)|'
    r'arthritis|gout|rheumat\w*|eczema|psoriasis|dermatitis|rhinitis|thyroid|anemi\w*|'
    r'ulcer\w*|gastr(?:ic|itis)|crohn\w*|colitis|reflux|ibs|copd|hiv|hepatitis|'
    r'disease\w*|illness\w*|chronic|symptom\w*|fever|cough|infection\w*|virus|'
    r'medical|medicine\w*|medicat\w*|prescription\w*|pills?|pharma\w*|'
    r'surgery|surgeries|hospital\w*|clinic\w*|doctor\w*|diagnos\w*|therapy|therapist|'
    r'rehab\w*|injur\w*|sprain\w*|fracture\w*|checkup|vaccine\w*|blood\s*type|'
    r'health(?:\s*issue|\s*condition|\s*status)?|wellness|'
    r'tang[\s\-_.]*niao[\s\-_.]*bing|gao[\s\-_.]*xue[\s\-_.]*ya|xiao[\s\-_.]*chuan|xin[\s\-_.]*zang[\s\-_.]*bing|'
    # Body traits, pregnancy, disability, mobility, gait/step cadence
    r'pregnan\w*|postpartum|breastfeed\w*|maternity|menstruat\w*|period\s*pain|cramps?|'
    r'disabilit\w*|disabled|handicap\w*|amput\w*|wheelchair\w*|crutch\w*|rollator|walker|'
    r'step[\s\-_.]*free|barrier[\s\-_.]*free|accessibility|accessible\s*(?:route|path|entrance|toilet|room)|'
    r'less[\s\-_.]*walk\w*|low[\s\-_.]*walk\w*|slow[\s\-_.]*walk\w*|fewer\s*steps?|avoid\s*(?:stairs?|steps?|hills?)|'
    r'no\s*(?:stairs?|steps?)|'
    r'low[\s\-_.]*stamina|(?:get[\s\-_.]*)?tired[\s\-_.]*easily|'
    r'(?:don[\'’‘ʼ′＇]?t|doesn[\'’‘ʼ′＇]?t|do[\s\-_.]*not|does[\s\-_.]*not|can[\'’‘ʼ′＇]?t|cannot|won[\'’‘ʼ′＇]?t|never)[\s\-_.]*(?:'
    r'climb(?:[\s\-_.]*(?:stairs?|steps?|hills?))?|walk(?:[\s\-_.]*(?:far|long|much))?|'
    r'eat[\s\-_.]*(?:pork|beef|meat|fish|seafood|shellfish|dairy|eggs?|gluten|nuts?|peanuts?|spicy|carbs?|sugar|salt|oil)|'
    r'drink)|'
    r'bad\s*(?:knee|knees|back|leg|legs|hip|hips|heart|stomach|eyes?)|'
    r'heart\s*(?:problem|issue|condition|disease|attack|failure)|knee\s*pain|back\s*pain|joint\s*pain|'
    r'mobility|gait|limp(?:ing)?|posture|step[\s\-_.]*rate|step[\s\-_.]*count|stride|cadence|'
    r'walking\s*speed|walking\s*pace|walking\s*cadence|heart\s*rate|pulse|blood\s*oxygen|spo2|'
    r'body\s*(?:weight|fat|mass|type|shape|trait|size)|overweight|obese|obesity|underweight|'
    r'weight\s*loss|slim(?:ming)?|skinny|thin\s*body|stature|bmi|waist|height\s*\d|'
    r'left[\s\-_.]*handed|myopia|astigmatism|colou?r[\s\-_.]*blind|blind|deaf|vision\s*loss|'
    r'hearing\s*(?:loss|aid)|acrophob\w*|claustrophob\w*|fear\s*of\s*heights|afraid\s*of\s*heights|'
    r'scared\s*of\s*heights|elderly|senior\s*citizen|frail|'
    r'huai[\s\-_.]*yun|lun[\s\-_.]*yi|kong[\s\-_.]*gao|shao[\s\-_.]*zou[\s\-_.]*lu|bu[\s\-_.]*pin|'
    # Religion, faith & worship practices
    r'religio\w*|faith|muslim\w*|islam\w*|halal|halaal|ramadan|eid|salah|namaz|quran|koran|'
    r'prayer\w*|pray(?:s|ing|ed)?|mosque\w*|church\w*|christian\w*|catholic\w*|protestant\w*|'
    r'orthodox|baptis\w*|gospel|sunday\s*(?:service|mass)|(?:attend(?:ing)?|go[\s\-_.]*to)[\s\-_.]*mass|mass|jesus|'
    r'buddhis\w*|temple\s*(?:worship|prayer)|monk\w*|jewish|judaism|kosher|shabbat|sabbath|'
    r'synagogue\w*|rabbi|hindu\w*|sikh\w*|taoist\w*|taoism|jain\w*|shinto|'
    r'fasting|fast\s*on\s*(?:friday|wednesday)|lent|scripture\w*|worship\w*|'
    r'qing[\s\-_.]*zhen|mu[\s\-_.]*si[\s\-_.]*lin|li[\s\-_.]*bai|zhai[\s\-_.]*jie|'
    # Diet, dietary restrictions, eating habits, tastes & alcohol
    r'diet\w*|eating\s*(?:habit|pattern|rule|disorder|schedule|style|restriction)s?|'
    r'meal\s*(?:pattern|habit|restriction|schedule|time|timing)s?|'
    r'regular[\s\-_.]*meals?|eat[\s\-_.]*light|light[\s\-_.]*meals?|'
    r'late[\s\-_.]*dinner|early[\s\-_.]*breakfast|'
    r'food\s*(?:habit|pattern|restriction|rule|avoid\w*|sensitiv\w*|intoleran\w*)|'
    r'vegetarian\w*|vegan\w*|veggie\w*|pescatarian\w*|plant[\s\-_.]*based|carnivore|paleo|'
    r'keto\w*|low[\s\-_.]*carb\w*|low[\s\-_.]*sugar|sugar[\s\-_.]*free|no[\s\-_.]*sugar|'
    r'low[\s\-_.]*sodium|low[\s\-_.]*salt|salt[\s\-_.]*free|low[\s\-_.]*fat|fat[\s\-_.]*free|'
    r'low[\s\-_.]*calorie|calori\w*|intermittent\s*fast\w*|skip(?:ping)?[\s\-_.]*(?:breakfast|lunch|dinner|meals?)|'
    r'binge|anorex\w*|bulim\w*|picky\s*eater|portion\s*size|appetite|nutrition\w*|'
    r'no[\s\-_.]*(?:pork|beef|meat|fish|seafood|garlic|onion|cilantro|coriander|msg|sugar|salt|oil|carbs?|drink|alcohol|beer|wine)|'
    r'(?:pork|beef|meat|dairy|egg|nut|peanut|gluten|soy|sesame|wheat|sugar|salt|alcohol)[\s\-_.]*free|'
    r'spic(?:y|e|iness)|non[\s\-_.]*spicy|mild\s*food|sweet\s*(?:food|tooth|flavo[u]?r)|'
    r'salty\s*(?:food|flavo[u]?r)|sour\s*(?:food|flavo[u]?r)|savory\s*(?:food|flavo[u]?r)|'
    r'taste\s*(?:preference|profile)|flavo[u]?r\s*preference|'
    r'alcohol\w*|sober|teetotal\w*|non[\s\-_.]*drinker|'
    r'beer|wine|baijiu|liquor|vodka|whisk(?:e)?y|cocktails?|caffeine|decaf|'
    r'jie[\s\-_.]*kou|ji[\s\-_.]*kou|su[\s\-_.]*shi|yin[\s\-_.]*shi|bu[\s\-_.]*chi[\s\-_.]*(?:la|zhu|niu|rou)|'
    r'chi[\s\-_.]*su|bu[\s\-_.]*he[\s\-_.]*jiu'
)

# Chinese terms (simplified & traditional)
_BLOCKED_ZH_BODY = (
    r'过敏|過敏|致敏|过敏原|過敏原|敏感体质|敏感體質|起疹|疹子|皮疹|荨麻疹|蕁麻疹|肿胀|腫脹|休克|'
    r'乳糖不耐|麸质|麩質|乳糜泻|乳糜瀉|蚕豆病|蠶豆病|'
    r'花生|坚果|堅果|核桃|腰果|杏仁|榛子|海鲜|海鮮|虾|蝦|蟹|龙虾|龍蝦|贝类|貝類|生蚝|生蠔|牡蛎|牡蠣|扇贝|扇貝|'
    r'鸡蛋|雞蛋|鸭蛋|鴨蛋|牛奶|奶制品|奶製品|乳制品|乳製品|小麦|小麥|大麦|大麥|荞麦|蕎麥|大豆|黄豆|黃豆|芝麻|芒果|猕猴桃|獼猴桃|'
    r'糖尿病|高血糖|低血糖|胰岛素|胰島素|高血压|高血壓|低血压|低血壓|高血脂|哮喘|气喘|氣喘|'
    r'心脏病|心臟病|心脏不好|心臟不好|冠心病|心梗|脑梗|腦梗|中风|中風|癌|肿瘤|腫瘤|白血病|'
    r'疾病|生病|病史|慢病|慢性病|发烧|發燒|感冒|咳嗽|发炎|發炎|感染|病毒|'
    r'胃病|肠胃|腸胃|胃炎|胃不好|肠炎|腸炎|痛风|痛風|风湿|風濕|关节炎|關節炎|关节痛|關節痛|'
    r'偏头痛|偏頭痛|头痛|頭痛|头疼|頭疼|眩晕|眩暈|晕车|暈車|晕船|暈船|高反|高原反应|高原反應|'
    r'抑郁|抑鬱|焦虑|焦慮|躁郁|躁鬱|强迫症|強迫症|失眠|癫痫|癲癇|自闭|自閉|多动症|多動症|'
    r'帕金森|痴呆|阿兹海默|阿茲海默|贫血|貧血|甲亢|甲减|甲減|湿疹|濕疹|鼻炎|皮炎|银屑病|銀屑病|'
    r'手术|手術|化疗|化療|放疗|放療|透析|洗肾|洗腎|医院|醫院|诊所|診所|医生|醫生|就医|就醫|'
    r'处方|處方|服药|服藥|吃药|吃藥|药物|藥物|血型|体检|體檢|疫苗|康复|康復|受伤|受傷|'
    r'腰椎|颈椎|頸椎|脚伤|腳傷|骨折|扭伤|扭傷|瘸|(?<![左右前])拐(?![弯彎角])|'
    r'怀孕|懷孕|孕妇|孕婦|孕期|备孕|備孕|产后|產後|哺乳|生理期|经期|經期|痛经|痛經|大姨妈|大姨媽|'
    r'残疾|殘疾|残障|殘障|行动不便|行動不便|行动困难|行動困難|腿脚不便|腿腳不便|腿疼|腿痛|膝盖|膝蓋|腰疼|腰痛|背痛|'
    r'轮椅|輪椅|拐杖|助行|无障碍|無障礙|少走路|少走点|少走點|少走|慢走|少爬坡|台阶|台階|臺階|'
    r'体力差|體力差|容易累|易累|多休息|爬不动|爬不動|走不动|走不動|'
    r'步频|步頻|步数|步數|配速|心率|血氧|体温|體溫|'
    r'体重|體重|身高|身材|体型|體型|体脂|體脂|肥胖|偏胖|太胖|超重|减肥|減肥|瘦身|减脂|減脂|偏瘦|太瘦|矮个|矮個|'
    r'左撇子|色盲|色弱|近视|近視|远视|遠視|老花|散光|视力|視力|盲人|失明|听力|聽力|耳聋|耳聾|失聪|失聰|'
    r'恐高|怕高|畏高|晕高|暈高|幽闭恐惧|幽閉恐懼|'
    r'宗教|信仰|信教|教徒|穆斯林|伊斯兰|伊斯蘭|回民|回族|清真|斋月|齋月|开斋|開齋|礼拜|禮拜|'
    r'祷告|禱告|祈祷|祈禱|教堂|教会|教會|基督|天主|耶稣|耶穌|弥撒|彌撒|主日|福音|受洗|'
    r'佛教|佛祖|信佛|拜佛|礼佛|禮佛|寺庙|寺廟|烧香|燒香|吃斋|吃齋|持斋|持齋|守斋|守齋|斋戒|齋戒|斋饭|齋飯|'
    r'犹太|猶太|洁食|潔食|安息日|拉比|印度教|锡克|錫克|道教|神道|念经|念經|诵经|誦經|'
    r'饮食|飲食|膳食|忌口|进食|進食|食谱|食譜|餐食|饮食规律|飲食規律|饮食习惯|飲食習慣|用餐规律|用餐規律|'
    r'吃辣|不吃辣|少辣|微辣|中辣|重辣|特辣|怕辣|嗜辣|辣度|辛辣|辣椒|麻辣|香辣|辣味|无辣不欢|無辣不歡|免辣|'
    r'清淡|重口|甜口|咸口|鹹口|酸口|甜味|咸味|鹹味|酸味|'
    r'吃素|素食|纯素|純素|全素|奶蛋素|蛋奶素|素菜|素餐|荤素|葷素|荤食|葷食|不吃肉|不吃猪|不吃豬|不吃牛|不吃荤|不吃葷|'
    r'不吃早[饭飯]|不吃午[饭飯]|不吃晚[饭飯]|跳[过過](?:早[餐饭飯]|午[餐饭飯]|晚[餐饭飯])|'
    r'不吃蒜|不吃葱|不吃蔥|不吃香菜|不放味精|'
    r'低糖|无糖|無糖|控糖|少糖|不加糖|少盐|少鹽|低盐|低鹽|低脂|少油|低卡|热量|熱量|卡路里|'
    r'生酮|低碳|轻断食|輕斷食|断食|斷食|节食|節食|暴食|厌食|厭食|偏食|挑食|饭量|飯量|食量|空腹|'
    r'早饭规律|早飯規律|午饭规律|午飯規律|晚饭很晚|晚飯很晚|宵夜|夜宵|'
    r'喝酒|饮酒|飲酒|戒酒|醉酒|忌酒|不碰酒|滴酒不沾|酒量|酒精|啤酒|红酒|紅酒|白酒|黄酒|黃酒|米酒|'
    r'葡萄酒|鸡尾酒|雞尾酒|酒吧|清吧|小酒馆|小酒館|小酌|咖啡因|无咖啡因'
)

_BLOCKED_ASCII_LOWER_RE = re.compile(rf'(?<![a-z])(?=[a-z])(?:{_BLOCKED_ASCII_BODY})(?![a-z])')
_BLOCKED_ZH_RE = re.compile(_BLOCKED_ZH_BODY)
_BLOCKED_TEXT_RE = re.compile(
    rf'(?<![a-z])(?=[a-z])(?:{_BLOCKED_ASCII_BODY})(?![a-z])|{_BLOCKED_ZH_BODY}',
    re.IGNORECASE,
)

# Compact (separator-stripped) unambiguous terms catching `a*l*l*e*r*g*y`, `v_e_g_a_n`, `过/敏`, `糖·尿·病`.
_COMPACT_ASCII_BODY = (
    r'allergy|allergic|allergen|anaphylax|epipen|adrenaline|intoleran|celiac|coeliac|gluten|lactose|'
    r'peanut|treenut|walnut|cashew|almond|hazelnut|shellfish|shrimp|prawn|lobster|oyster|scallop|'
    r'dairy|wheat|buckwheat|sesame|'
    r'diabetes|diabetic|insulin|hypertension|hypotension|bloodpressure|bloodsugar|cholesterol|'
    r'asthma|inhaler|cancer|tumor|tumour|leukemia|chemo|dialysis|dementia|alzheimer|parkinson|'
    r'autism|adhd|bipolar|ptsd|schizophren|depression|depressed|anxietydisorder|insomnia|epilepsy|'
    r'migraine|vertigo|arthritis|eczema|psoriasis|dermatitis|rhinitis|thyroid|anemia|disease|illness|'
    r'medication|medicine|prescription|surgery|hospital|clinic|diagnosis|bloodtype|vaccine|'
    r'pregnant|pregnancy|postpartum|breastfeed|menstruat|disability|disabled|wheelchair|crutch|'
    r'stepfree|barrierfree|lesswalking|lowwalk|slowwalk|fewersteps|avoidstairs|nostairs|'
    r'lowstamina|gettiredeasily|tiredeasily|'
    r'dontclimbstairs|dontclimbsteps|doesntclimbstairs|cantclimb|cannotclimb|cantwalk|cannotwalk|'
    r'badknee|badback|badheart|badstomach|heartproblem|heartissue|heartcondition|heartattack|heartfailure|'
    r'kneepain|backpain|mobility|steprate|stepcount|cadence|walkingspeed|walkingpace|'
    r'heartrate|bloodoxygen|bodyweight|bodyfat|overweight|obese|obesity|weightloss|lefthanded|'
    r'colorblind|colourblind|acrophob|claustrophob|fearofheights|afraidofheights|'
    r'religion|religious|muslim|islam|halal|halaal|ramadan|salah|namaz|quran|koran|prayer|mosque|'
    r'christian|catholic|protestant|baptism|buddhist|buddhism|jewish|judaism|kosher|shabbat|sabbath|'
    r'synagogue|hindu|sikh|taoist|jain|shinto|fasting|worship|gotomass|attendmass|sundaymass|'
    r'dietary|eatinghabit|eatingpattern|eatingdisorder|mealpattern|mealschedule|foodrestriction|'
    r'foodavoid|vegetarian|vegan|pescatarian|plantbased|carnivore|ketogenic|lowcarb|lowsugar|'
    r'sugarfree|nosugar|lowsodium|lowsalt|lowfat|lowcalorie|calorie|intermittentfast|'
    r'skipbreakfast|skiplunch|skipdinner|skipmeal|latedinner|earlybreakfast|regularmeal|eatlight|lightmeal|'
    r'nopork|nobeef|nomeat|nocarbs|donteatpork|donteatbeef|donteatmeat|donteatspicy|'
    r'doesnteatpork|doesnteatbeef|doesnteatmeat|donoteatpork|donoteatbeef|donoteatmeat|'
    r'doesnoteatpork|doesnoteatbeef|doesnoteatmeat|dontdrink|doesntdrink|donotdrink|doesnotdrink|'
    r'porkfree|beeffree|meatfree|dairyfree|eggfree|'
    r'nutfree|glutenfree|soyfree|sesamefree|wheatfree|alcoholfree|noalcohol|spicy|alcohol|sober|'
    r'teetotal|caffeine|decaf|guomin|qingzhen|musilin|libai|zhaijie|jiekou|jikou|sushi|yinshi|'
    r'buchila|buchizhu|buchiniu|buchirou|chisu|buhejiu|'
    r'tangniaobing|gaoxueya|xiaochuan|xinzangbing|huaiyun|lunyi|konggao|shaozoulu|bupin'
)
_COMPACT_ZH_BODY = (
    r'过敏|過敏|致敏|乳糖|麸质|麩質|糖尿病|高血压|高血壓|低血压|低血壓|高血脂|哮喘|气喘|氣喘|'
    r'心脏病|心臟病|胃病|肠胃|腸胃|痛风|痛風|关节炎|關節炎|偏头痛|偏頭痛|抑郁|抑鬱|焦虑|焦慮|'
    r'失眠|癫痫|癲癇|癌症|肿瘤|腫瘤|手术|手術|化疗|化療|透析|胰岛素|胰島素|处方|處方|病史|疾病|'
    r'生病|腰椎|颈椎|頸椎|脚伤|腳傷|骨折|扭伤|扭傷|瘸|(?<![左右前])拐(?![弯彎角])|'
    r'怀孕|懷孕|孕妇|孕婦|孕期|哺乳|残疾|殘疾|残障|殘障|轮椅|輪椅|拐杖|无障碍|無障礙|'
    r'盲人|失明|耳聋|耳聾|失聪|失聰|视力|視力|近视|近視|色盲|左撇子|体重|體重|身高|减肥|減肥|'
    r'肥胖|超重|瘦身|体脂|體脂|步频|步頻|步数|步數|配速|心率|血氧|'
    r'少走路|少走点|少走點|少走|慢走|少爬坡|台阶|台階|臺階|体力差|體力差|容易累|易累|多休息|'
    r'爬不动|爬不動|走不动|走不動|腿疼|膝盖|膝蓋|腰疼|恐高|怕高|畏高|'
    r'宗教|信仰|穆斯林|伊斯兰|伊斯蘭|回民|清真|斋月|齋月|开斋|開齋|礼拜|禮拜|祷告|禱告|祈祷|祈禱|'
    r'教堂|基督|天主|耶稣|耶穌|佛教|信佛|拜佛|礼佛|禮佛|寺廟|寺庙|吃斋|吃齋|斋戒|齋戒|犹太|猶太|'
    r'洁食|潔食|安息日|印度教|锡克|錫克|道教|忌口|饮食|飲食|膳食|'
    r'用餐规律|用餐規律|早饭规律|早飯規律|午饭规律|午飯規律|晚饭很晚|晚飯很晚|宵夜|夜宵|'
    r'吃素|素食|纯素|純素|全素|荤食|葷食|不吃猪|不吃豬|不吃牛|不吃肉|'
    r'不吃早[饭飯]|不吃午[饭飯]|不吃晚[饭飯]|跳[过過](?:早[餐饭飯]|午[餐饭飯]|晚[餐饭飯])|'
    r'无辣不欢|無辣不歡|不吃辣|吃辣|少辣|微辣|重辣|清淡|甜口|咸口|鹹口|酸口|生酮|低碳|低糖|无糖|無糖|'
    r'少盐|少鹽|少油|低卡|热量|熱量|断食|斷食|节食|節食|喝酒|饮酒|飲酒|戒酒|滴酒不沾|酒精|啤酒|'
    r'红酒|紅酒|白酒|花生|坚果|堅果|核桃|腰果|杏仁|海鲜|海鮮|螃蟹|龙虾|龍蝦|扇贝|扇貝|牡蛎|牡蠣|'
    r'生蚝|生蠔|鸡蛋|雞蛋|牛奶|乳制|乳製|小麦|小麥|荞麦|蕎麥|大豆|芝麻|芒果|猕猴桃|獼猴桃|'
    r'起疹|皮疹|荨麻疹|蕁麻疹|休克|肿胀|腫脹|呼吸困难|呼吸困難|喘不上气|喘不上氣|咖啡因'
)

_COMPACT_ASCII_LOWER_RE = re.compile(_COMPACT_ASCII_BODY)
_COMPACT_ZH_RE = re.compile(_COMPACT_ZH_BODY)
_COMPACT_BLOCKED_RE = re.compile(rf'{_COMPACT_ASCII_BODY}|{_COMPACT_ZH_BODY}', re.IGNORECASE)

# Squeezed (all consecutive duplicate chars collapsed to 1) unambiguous multi-syllable roots catching
# arbitrary stretched obfuscations like `aaalllerrrgggy` -> `alergy` or `vvveeegggaaannn` -> `vegan`.
_SQUEEZED_ASCII_LOWER_RE = re.compile(
    r'alergy|alergic|alergen|anaphylax|epipen|adrenaline|intoleran|celiac|coeliac|gluten|lactose|'
    r'peanut|trenut|walnut|cashew|almond|hazelnut|shelfish|shrimp|prawn|lobster|oyster|scalop|'
    r'dairy|wheat|buckwheat|sesame|diabet|insulin|hypertension|hypotension|blodpresure|blodsugar|'
    r'cholesterol|asthma|inhaler|cancer|tumor|tumour|leukemia|chemo|dialysis|dementia|alzheimer|'
    r'parkinson|autism|adhd|bipolar|ptsd|schizophren|depresion|depresed|anxietydisorder|insomnia|'
    r'epilepsy|migraine|vertigo|arthritis|eczema|psoriasis|dermatitis|rhinitis|thyroid|anemia|'
    r'disease|ilnes|medication|medicine|prescription|surgery|hospital|clinic|diagnosis|blodtype|'
    r'vacine|pregnant|pregnancy|postpartum|breastfed|menstruat|disability|disabled|whelchair|crutch|'
    r'stepfre|barierfre|leswalking|lowwalk|slowwalk|fewersteps|avoidstairs|nostairs|'
    r'lowstamina|getiredeasily|tiredeasily|'
    r'dontclimbstairs|dontclimbsteps|doesntclimbstairs|cantclimb|canotclimb|cantwalk|canotwalk|'
    r'badkne|badback|badheart|badstomach|heartproblem|heartisue|heartcondition|heartatack|heartfailure|'
    r'knepain|backpain|mobility|steprate|stepcount|cadence|walkingsped|walkingpace|'
    r'heartrate|blodoxygen|bodyweight|bodyfat|overweight|obese|obesity|weightlos|lefthanded|'
    r'colorblind|colourblind|acrophob|claustrophob|fearofheights|afraidofheights|'
    r'religion|religious|muslim|islam|halal|ramadan|salah|namaz|quran|koran|prayer|mosque|'
    r'christian|catholic|protestant|baptism|budhist|budhism|jewish|judaism|kosher|shabat|sabath|'
    r'synagogue|hindu|sikh|taoist|jain|shinto|fasting|worship|gotomas|atendmas|sundaymas|'
    r'dietary|eatinghabit|eatingpatern|eatingdisorder|mealpatern|mealschedule|fodrestriction|'
    r'fodavoid|vegetarian|vegan|pescatarian|plantbased|carnivore|ketogenic|lowcarb|lowsugar|'
    r'sugarfre|nosugar|lowsodium|lowsalt|lowfat|lowcalorie|calorie|intermitentfast|'
    r'skipbreakfast|skiplunch|skipdiner|skipmeal|latediner|earlybreakfast|regularmeal|eatlight|lightmeal|'
    r'nopork|nobef|nomeat|nocarbs|donteatpork|donteatbef|donteatmeat|donteatspicy|'
    r'doesnteatpork|doesnteatbef|doesnteatmeat|donoteatpork|donoteatbef|donoteatmeat|'
    r'doesnoteatpork|doesnoteatbef|doesnoteatmeat|dontdrink|doesntdrink|donotdrink|doesnotdrink|'
    r'porkfre|befre|meatfre|dairyfre|egfre|nutfre|glutenfre|soyfre|sesamefre|wheatfre|'
    r'alcoholfre|noalcohol|spicy|alcohol|sober|tetotal|cafeine|decaf|'
    r'guomin|qingzhen|musilin|libai|zhaijie|jiekou|jikou|sushi|yinshi|'
    r'buchila|buchizhu|buchiniu|buchirou|chisu|buhejiu|'
    r'tangniaobing|gaoxueya|xiaochuan|xinzangbing|huaiyun|lunyi|konggao|shaozoulu|bupin'
)

_NON_WORD_CHARS = re.compile(r'[^0-9A-Za-z\u3400-\u9fff]+')
_REPEAT_CHARS = re.compile(r'(.)\1{2,}')
_ALL_REPEAT_CHARS = re.compile(r'(.)\1+')
_ASCII_LETTER = re.compile(r'[a-z]')
_CJK_RE = re.compile(r'[\u3400-\u9fff]')

_LEET_TRANS_I = str.maketrans({
    '0': 'o', '3': 'e', '4': 'a', '5': 's', '7': 't', '@': 'a', '$': 's', '!': 'i', '1': 'i', '|': 'i',
})
_LEET_TRANS_L = str.maketrans({
    '0': 'o', '3': 'e', '4': 'a', '5': 's', '7': 't', '@': 'a', '$': 's', '!': 'i', '1': 'l', '|': 'l',
})


def _fold_diacritics(text):
    """Strip combining marks (`Mn`) after NFD decomposition to fold toned pinyin (`qīngzhēn` -> `qingzhen`)."""
    if text.isascii():
        return text
    decomposed = unicodedata.normalize('NFD', text)
    stripped = ''.join(ch for ch in decomposed if unicodedata.category(ch) != 'Mn')
    return stripped if len(stripped) != len(decomposed) else text


def _matches_blocked_lower(lower):
    if _BLOCKED_ASCII_LOWER_RE.search(lower):
        return True
    if not lower.isascii() and _CJK_RE.search(lower) and _BLOCKED_ZH_RE.search(lower):
        return True
    return False


def _matches_compact_lower(compact):
    if _COMPACT_ASCII_LOWER_RE.search(compact):
        return True
    if not compact.isascii() and _CJK_RE.search(compact) and _COMPACT_ZH_RE.search(compact):
        return True
    return False


def _extended_views(text):
    """Detection views plus NFD-folded, compact, de-stretched (1x & 2x), and leetspeak views."""
    base = list(_detection_views(text))
    nfd_base = []
    for view in base:
        nfd = _fold_diacritics(view)
        if nfd != view:
            nfd_base.append(nfd)
    extra = []
    for view in (*base, *nfd_base):
        lower = view.casefold()
        compact = _NON_WORD_CHARS.sub('', lower)
        if compact and compact != view:
            extra.append(compact)
        for repl in (r'\1', r'\1\1'):
            destretched = _REPEAT_CHARS.sub(repl, compact)
            if destretched and destretched != compact:
                extra.append(destretched)
        if _ASCII_LETTER.search(lower):
            for trans in (_LEET_TRANS_I, _LEET_TRANS_L):
                variant = lower.translate(trans)
                if variant != lower:
                    extra.append(variant)
                    v_compact = compact.translate(trans) if compact else ''
                    if v_compact:
                        extra.append(v_compact)
                    for repl in (r'\1', r'\1\1'):
                        v_destretched = _REPEAT_CHARS.sub(repl, v_compact)
                        if v_destretched and v_destretched != v_compact:
                            extra.append(v_destretched)
    seen = set()
    out = []
    for item in (*base, *nfd_base, *extra):
        if item not in seen:
            seen.add(item)
            out.append(item)
    return tuple(out)


def is_blocked_slot(slot):
    """True if `slot` belongs to any forbidden privacy, health, body, religion, or diet namespace."""
    if type(slot) is not str:
        return True
    key = slot.strip().casefold()
    if not key:
        return True
    if key in _BLOCKED_SLOTS or any(key.startswith(prefix) for prefix in _BLOCKED_SLOT_PREFIXES):
        return True
    return is_blocked_text(key)


def is_blocked_text(text):
    """True when `text` hits sensitive(), private_categories(), identifiers, or body/health/religion/diet gates.

    Fails closed on non-strings. Short-circuits on fast local regexes before calling upstream
    `private_categories()` (avoiding upstream quadratic backtracking on inputs containing `mass`,
    `church`, `mosque`, or `synagogue`) and limits upstream checks to at most 2 deduplicated core views.
    """
    if type(text) is not str:
        return True
    if not text.strip():
        return False

    # Fast-path on raw text before building any derived views.
    raw_lower = text.casefold()
    if _matches_blocked_lower(raw_lower):
        return True

    det_views = _detection_views(text)
    # Core views for upstream checks: folded + spelled-joined (at most 2 unique views).
    # `_detection_views` returns (raw, folded, joined, joined_lead, joined_tight) deduplicated.
    # NFKC/invisible-folded view (`folded`) is strictly cleaner and faster than raw fullwidth text
    # while never weakening `sensitive()`, `private_categories()`, or `has_identifier()`.
    if len(det_views) >= 3:
        core_views = (det_views[1], det_views[2])
    elif len(det_views) == 2:
        core_views = (det_views[1],)
    else:
        core_views = (det_views[0],)

    # Collect unique lowercased text views (including NFD diacritic-folded variants) and scan fast regexes first.
    seen_lower = {raw_lower}
    text_lowers = [raw_lower]
    for view in det_views[1:]:
        low = view.casefold()
        if low not in seen_lower:
            seen_lower.add(low)
            text_lowers.append(low)
    for low in list(text_lowers):
        nfd = _fold_diacritics(low)
        if nfd not in seen_lower:
            seen_lower.add(nfd)
            text_lowers.append(nfd)

    # 1) Check word-boundary regexes across text views (and leetspeak variants derived via fast translate).
    seen_leet = set()
    for low in text_lowers:
        if low is not raw_lower and _matches_blocked_lower(low):
            return True
        if _ASCII_LETTER.search(low):
            for trans in (_LEET_TRANS_I, _LEET_TRANS_L):
                variant = low.translate(trans)
                if variant != low and variant not in seen_lower and variant not in seen_leet:
                    seen_leet.add(variant)
                    if _matches_blocked_lower(variant):
                        return True

    # 2) Build deduplicated compact views once, derive 1x/2x de-stretched, squeezed, and leet compacts.
    seen_compact = set()
    seen_squeezed = set()
    compact_bases = []
    for low in text_lowers:
        compact = _NON_WORD_CHARS.sub('', low)
        if compact and compact not in seen_compact:
            seen_compact.add(compact)
            compact_bases.append(compact)
            if _matches_compact_lower(compact):
                return True
            if _ASCII_LETTER.search(compact):
                for trans in (_LEET_TRANS_I, _LEET_TRANS_L):
                    v_compact = compact.translate(trans)
                    if v_compact != compact and v_compact not in seen_compact:
                        seen_compact.add(v_compact)
                        compact_bases.append(v_compact)
                        if _matches_compact_lower(v_compact):
                            return True
    for compact in compact_bases:
        for repl in (r'\1', r'\1\1'):
            destretched = _REPEAT_CHARS.sub(repl, compact)
            if destretched and destretched not in seen_compact:
                seen_compact.add(destretched)
                if _matches_compact_lower(destretched):
                    return True
        squeezed = _ALL_REPEAT_CHARS.sub(r'\1', compact)
        if squeezed and squeezed not in seen_squeezed:
            seen_squeezed.add(squeezed)
            if _SQUEEZED_ASCII_LOWER_RE.search(squeezed):
                return True

    # 3) Run upstream sensitive / private_categories / has_identifier on at most 2 deduplicated core views.
    for view in core_views:
        langs = ('en',) if (view.isascii() or not _CJK_RE.search(view)) else ('zh', 'en')
        if sensitive(view) or private_categories(view, languages=langs) or has_identifier(view):
            return True
    return False


def _scan_payload(value):
    """True if any key or string value in a nested event structure is blocked or has an unsafe type."""
    if value is None or type(value) is bool or type(value) in (int, float):
        return False
    if type(value) is str:
        return is_blocked_text(value)
    if isinstance(value, Mapping):
        for k, v in value.items():
            if type(k) is not str:
                return True
            if is_blocked_text(k):
                return True
            if k in _OPAQUE_FIELDS:
                if v is not None and type(v) is not str:
                    return True
                continue
            if _scan_payload(v):
                return True
        return False
    if isinstance(value, (list, tuple, set, frozenset)):
        return any(_scan_payload(item) for item in value)
    return True


def is_blocked_event(event):
    """True if an action event touches any private, body, health, religion, allergy, or diet signal."""
    if isinstance(event, ActionEvent):
        if event.slot is not None and is_blocked_slot(event.slot):
            return True
        if type(event.tags) is str or not isinstance(event.tags, (list, tuple, set, frozenset)):
            return True
        if event.metadata is not None and not isinstance(event.metadata, Mapping):
            return True
        if (is_blocked_text(event.action) or is_blocked_text(event.category)
                or is_blocked_text(event.value) or is_blocked_text(event.label)):
            return True
        if _scan_payload(event.tags) or _scan_payload(event.metadata):
            return True
        return False
    if isinstance(event, Mapping):
        slot = event.get('slot')
        if slot is not None and is_blocked_slot(slot):
            return True
        for field_name in ('action', 'category', 'value', 'label', 'note', 'text', 'reason'):
            raw = event.get(field_name)
            if raw is None:
                continue
            if type(raw) is not str or is_blocked_text(raw):
                return True
        if 'tags' in event and _scan_payload(event.get('tags')):
            return True
        if 'metadata' in event and _scan_payload(event.get('metadata')):
            return True
        return _scan_payload(event)
    return True


@dataclass(frozen=True)
class ActionEvent:
    """One structured traveller action recorded during a chat segment."""
    event_id: str
    action: str                     # select | skip | save | cancel | compare | convert | request_guide
    category: str                   # safe behavioural category code
    value: str = ''
    slot: str | None = None
    label: str = ''
    tags: tuple = ()
    metadata: Mapping | None = None
    message_id: str | None = None
    timestamp: str | None = None
    has_companions: bool = False


@dataclass(frozen=True)
class ObservationCandidate:
    """A pending-only background observation candidate (never `active`)."""
    key: str
    slot: str
    category: str
    canonical_value: str
    text_zh: str
    text_en: str
    support_count: int = 1
    status: str = STATUS_PENDING
    owner: str = 'party'            # self | party (conservative default)
    source: str = 'action_events'   # action_events | unextracted_utterance
    event_ids: tuple = ()
    source_message_ids: tuple = ()
    last_seen_at: str | None = None
    needs_user_choice: bool = False
    superseded_by: str | None = None

    def __post_init__(self):
        if type(self.status) is not str or self.status != STATUS_PENDING:
            raise ValueError('background observations must stay pending_confirmation')
        if type(self.support_count) is not int or self.support_count < 1:
            raise ValueError('support_count must be an int >= 1')
        if type(self.owner) is not str or self.owner not in ('self', 'party'):
            raise ValueError('owner must be self or party')
        if type(self.source) is not str or self.source not in ('action_events', 'unextracted_utterance'):
            raise ValueError('source must be action_events or unextracted_utterance')
        if is_blocked_slot(self.slot) or is_blocked_text(self.category) or is_blocked_text(self.canonical_value):
            raise ValueError('blocked privacy/body/health/religion/diet observation rejected')
        if is_blocked_text(self.text_zh) or is_blocked_text(self.text_en):
            raise ValueError('blocked text in observation candidate rejected')


@dataclass(frozen=True)
class MergeResult:
    """Output of merging new pending observations against existing records."""
    candidates: tuple               # only pending_confirmation candidates
    preserved_active: tuple         # untouched copies of existing active records
    conflicts: tuple = ()           # free-text `other` conflicts requiring traveller choice
    corroborated_active_count: int = 0
    blocked_count: int = 0
    active_writes: int = 0          # invariant: always 0
    active_mutations: int = 0       # invariant: always 0


@dataclass(frozen=True)
class ThrottleDecision:
    """Result of applying per-turn, per-segment, and context inquiry throttles."""
    selected: tuple
    deferred_count: int
    reason: str
    remaining_this_turn: int
    remaining_this_segment: int


@dataclass(frozen=True)
class CategoryBaseline:
    """Zero-PII numeric baseline metrics for one safe observation category."""
    total: int
    accepted: int
    ignored: int
    rejected: int
    accept_rate: float
    ignore_rate: float
    reject_rate: float

    def to_dict(self):
        return {
            'total': self.total,
            'accepted': self.accepted,
            'ignored': self.ignored,
            'rejected': self.rejected,
            'accept_rate': self.accept_rate,
            'ignore_rate': self.ignore_rate,
            'reject_rate': self.reject_rate,
        }


@dataclass(frozen=True)
class BaselineMetrics:
    """Zero-PII candidate acceptance, ignore, and reject baseline statistics."""
    total: int
    accepted: int
    ignored: int
    rejected: int
    accept_rate: float
    ignore_rate: float
    reject_rate: float
    invalid_dropped: int = 0
    by_category: Mapping = field(default_factory=dict)

    def to_dict(self):
        return {
            'total': self.total,
            'accepted': self.accepted,
            'ignored': self.ignored,
            'rejected': self.rejected,
            'accept_rate': self.accept_rate,
            'ignore_rate': self.ignore_rate,
            'reject_rate': self.reject_rate,
            'invalid_dropped': self.invalid_dropped,
            'by_category': {k: v.to_dict() for k, v in self.by_category.items()},
        }


# Explicit allowlist mapping structured safe actions -> (slot, rule_category, canonical_value, zh_tpl, en_tpl).
_ALLOWED_BEHAVIOUR_RULES = {
    ('select', 'price_focus', 'budget'): (
        'travel.budget', 'price_focus', 'budget-friendly',
        '有 {n} 次选择倾向经济实惠的方案，对吗？',
        '{n} selections favoured lower-price options — does that match you?',
    ),
    ('compare', 'price_focus', 'budget'): (
        'travel.budget', 'price_focus', 'budget-friendly',
        '有 {n} 次比较价格后倾向省钱方案，对吗？',
        '{n} price comparisons leaned toward budget options — does that match you?',
    ),
    ('convert', 'currency_conversion', 'price_check'): (
        'other', 'currency_conversion', 'price_conversion',
        '有 {n} 次请求了币种换算，要常显示价格换算吗？',
        'You requested currency conversion {n} times — want conversions shown regularly?',
    ),
    ('save', 'photo_spots', 'photo_spot'): (
        'travel.interests', 'photo_spots', 'scenic spots',
        '有 {n} 次收藏了拍照点，对吗？',
        'You saved {n} photo spots — is that an interest for you?',
    ),
    ('select', 'photo_spots', 'photo_spot'): (
        'travel.interests', 'photo_spots', 'scenic spots',
        '有 {n} 次选了拍照点，对吗？',
        'You selected {n} photo spots — is that an interest for you?',
    ),
    ('request_guide', 'guide_requested', 'audio_guide'): (
        'other', 'guide_requested', 'audio_guide',
        '有 {n} 次要了导览说明，以后优先带上吗？',
        'You requested a guide {n} times — should I include guides by default?',
    ),
    ('select', 'museum_art', 'museum'): (
        'travel.interests', 'museum_art', 'museums',
        '有 {n} 次选了博物馆或艺术类地点，对吗？',
        'You picked museum or art venues {n} times — is that an interest for you?',
    ),
    ('save', 'museum_art', 'museum'): (
        'travel.interests', 'museum_art', 'museums',
        '有 {n} 次收藏了博物馆或艺术类地点，对吗？',
        'You saved museum or art venues {n} times — is that an interest for you?',
    ),
    ('select', 'nature_walks', 'nature'): (
        'travel.interests', 'nature_walks', 'nature',
        '有 {n} 次选了自然风景类去处，对吗？',
        'You picked nature spots {n} times — is that an interest for you?',
    ),
    ('select', 'local_neighborhood', 'local_spot'): (
        'travel.interests', 'local_neighborhood', 'local_spot',
        '有 {n} 次选了本地小馆或街区小店，对吗？',
        'You picked local neighborhood spots {n} times — does that match you?',
    ),
    ('save', 'local_neighborhood', 'local_spot'): (
        'travel.interests', 'local_neighborhood', 'local_spot',
        '有 {n} 次收藏了本地小馆或街区小店，对吗？',
        'You saved local neighborhood spots {n} times — does that match you?',
    ),
    ('select', 'boutique_lodging', 'boutique'): (
        'lodging.style', 'boutique_lodging', 'boutique hotel',
        '有 {n} 次选了精品住宿，对吗？',
        'You picked boutique lodging {n} times — does that match you?',
    ),
    ('select', 'central_lodging', 'central'): (
        'lodging.style', 'central_lodging', 'central hotel',
        '有 {n} 次选了市中心住宿，对吗？',
        'You picked central lodging {n} times — does that match you?',
    ),
    ('select', 'quiet_entrance_choice', 'quiet_entrance'): (
        'quiet.entrance', 'quiet_entrance_choice', 'quiet entrance',
        '有 {n} 次选了安静的入口，对吗？',
        'You picked quieter entrances {n} times — does that match you?',
    ),
}

_SAFE_UTTERANCE_SLOTS = frozenset(PREFERENCE_SLOTS - {'diet.spicy', 'diet.taste'})


def _coerce_event(raw):
    if isinstance(raw, ActionEvent):
        if type(raw.event_id) is not str or not raw.event_id.strip():
            return None
        if type(raw.action) is not str or not raw.action.strip():
            return None
        if type(raw.category) is not str or not raw.category.strip():
            return None
        return raw
    if not isinstance(raw, Mapping):
        return None
    event_id = raw.get('event_id')
    action = raw.get('action')
    category = raw.get('category')
    if (type(event_id) is not str or not event_id.strip()
            or type(action) is not str or not action.strip()
            or type(category) is not str or not category.strip()):
        return None
    value = raw.get('value', '')
    if value is None:
        value = ''
    if type(value) is not str:
        return None
    slot = raw.get('slot')
    if slot is not None and type(slot) is not str:
        return None
    label = raw.get('label', '')
    if label is None:
        label = ''
    if type(label) is not str:
        return None
    raw_tags = raw.get('tags', ())
    if type(raw_tags) is str or not isinstance(raw_tags, (list, tuple, set, frozenset)):
        return None
    if any(type(tag) is not str for tag in raw_tags):
        return None
    meta = raw.get('metadata')
    if meta is not None and not isinstance(meta, Mapping):
        return None
    msg_id = raw.get('message_id')
    if msg_id is not None and type(msg_id) is not str:
        return None
    ts = raw.get('timestamp')
    if ts is not None and type(ts) is not str:
        return None
    companions = raw.get('has_companions', False)
    if type(companions) is not bool:
        return None
    return ActionEvent(
        event_id=event_id.strip(),
        action=action.strip().casefold(),
        category=category.strip().casefold(),
        value=value.strip().casefold(),
        slot=slot.strip().casefold() if slot else None,
        label=label,
        tags=tuple(raw_tags),
        metadata=meta,
        message_id=msg_id,
        timestamp=ts,
        has_companions=companions,
    )


def _extract_from_utterance(item, already_extracted_ids):
    """Return `(ObservationCandidate | None, blocked: bool)` for one unextracted turn utterance."""
    if not isinstance(item, Mapping):
        return None, True
    msg_id = item.get('message_id')
    text = item.get('text')
    ts = item.get('timestamp')
    if type(msg_id) is not str or not msg_id.strip() or type(text) is not str:
        return None, True
    if msg_id in already_extracted_ids:
        return None, False
    if ts is not None and type(ts) is not str:
        return None, True
    if 'has_companions' in item and type(item['has_companions']) is not bool:
        return None, True
    extra_fields = {k: v for k, v in item.items() if k != 'text'}
    if _scan_payload(extra_fields):
        return None, True
    if is_blocked_text(text) or not turn_may_be_stored(text):
        return None, True
    if sensitive(text) or private_categories(text) or has_identifier(text):
        return None, True
    body = _REMEMBER.sub('', text.strip()).rstrip('.。!！')
    if not body:
        return None, False
    matched_slots = [
        slot for slot in sorted(_SAFE_UTTERANCE_SLOTS)
        if _value(_FORMS[slot], body) is not None
    ]
    if len(matched_slots) != 1:
        return None, False
    slot = matched_slots[0]
    verdict = evaluate_candidate(
        {'text': body, 'quote': body, 'kind': 'preference'},
        text,
        model_private=False,
    )
    if verdict.route != 'record' or is_blocked_slot(slot):
        return None, True
    canon = _canonical_value(slot, body)
    if not canon or is_blocked_text(canon):
        return None, True
    key = f'{slot}:{canon}'
    text_zh = f'你提到过偏好「{canon}」，要我记住吗？'
    text_en = f'You mentioned preferring "{canon}" — should I remember that?'
    if is_blocked_text(text_zh) or is_blocked_text(text_en):
        return None, True
    return (
        ObservationCandidate(
            key=key,
            slot=slot,
            category=slot,
            canonical_value=canon,
            text_zh=text_zh,
            text_en=text_en,
            support_count=1,
            status=STATUS_PENDING,
            owner='party' if item.get('has_companions') else verdict.subject if verdict.subject in ('self', 'party') else 'party',
            source='unextracted_utterance',
            event_ids=(),
            source_message_ids=(msg_id,),
            last_seen_at=ts,
        ),
        False,
    )


def _render_rule_texts(zh_tpl, en_tpl, count):
    return zh_tpl.format(n=count), en_tpl.format(n=count)


def _max_ts(a, b):
    if a is None:
        return b
    if b is None:
        return a
    return max(a, b)


def _candidate_key(slot, category, canonical_value):
    return f'{slot}:{category}:{canonical_value}'


def extract_observations(
    events: Sequence = (),
    *,
    unextracted_utterances: Sequence = (),
    already_extracted_message_ids: Sequence = (),
):
    """Extract pending-only countable observations from a finished chat segment.

    Returns `(candidates_tuple, blocked_count)`.
    Every candidate has `status='pending_confirmation'`; body, health, mobility, religion,
    allergy, and diet signals yield 0 candidates.
    """
    seen_event_ids = set()
    blocked_count = 0
    buckets = {}

    for raw in events:
        if is_blocked_event(raw):
            blocked_count += 1
            continue
        event = _coerce_event(raw)
        if event is None:
            blocked_count += 1
            continue
        if event.event_id in seen_event_ids:
            continue
        seen_event_ids.add(event.event_id)

        rule_key = (event.action.casefold(), event.category.casefold(), event.value.casefold())
        rule = _ALLOWED_BEHAVIOUR_RULES.get(rule_key)
        if rule is None:
            continue
        slot, rule_category, canon, zh_tpl, en_tpl = rule
        if event.slot is not None and event.slot != slot:
            blocked_count += 1
            continue
        if is_blocked_slot(slot) or is_blocked_text(canon):
            blocked_count += 1
            continue

        key = _candidate_key(slot, rule_category, canon)
        bucket = buckets.get(key)
        if bucket is None:
            buckets[key] = {
                'slot': slot,
                'category': rule_category,
                'canonical_value': canon,
                'zh_tpl': zh_tpl,
                'en_tpl': en_tpl,
                'event_ids': set(),
                'message_ids': set(),
                'last_seen_at': event.timestamp,
                'has_companions': event.has_companions,
            }
            bucket = buckets[key]
        bucket['event_ids'].add(event.event_id)
        if event.message_id:
            bucket['message_ids'].add(event.message_id)
        bucket['last_seen_at'] = _max_ts(bucket['last_seen_at'], event.timestamp)
        bucket['has_companions'] = bucket['has_companions'] or event.has_companions

    candidates = []
    for key in sorted(buckets):
        b = buckets[key]
        event_ids = tuple(sorted(b['event_ids']))
        msg_ids = tuple(sorted(b['message_ids']))
        count = len(event_ids)
        zh, en = _render_rule_texts(b['zh_tpl'], b['en_tpl'], count)
        if is_blocked_text(zh) or is_blocked_text(en):
            blocked_count += 1
            continue
        candidates.append(
            ObservationCandidate(
                key=key,
                slot=b['slot'],
                category=b['category'],
                canonical_value=b['canonical_value'],
                text_zh=zh,
                text_en=en,
                support_count=count,
                status=STATUS_PENDING,
                owner='party',
                source='action_events',
                event_ids=event_ids,
                source_message_ids=msg_ids,
                last_seen_at=b['last_seen_at'],
            )
        )

    extracted_ids = set(already_extracted_message_ids or ())
    seen_utterance_ids = set()
    for utterance in unextracted_utterances:
        cand, blocked = _extract_from_utterance(utterance, extracted_ids | seen_utterance_ids)
        if blocked:
            blocked_count += 1
            continue
        if cand is not None:
            seen_utterance_ids.update(cand.source_message_ids)
            candidates.append(cand)

    return tuple(candidates), blocked_count


def _as_dict_copy(record):
    if isinstance(record, Mapping):
        return copy.deepcopy(dict(record))
    return copy.deepcopy({
        'key': getattr(record, 'key', ''),
        'slot': getattr(record, 'slot', ''),
        'category': getattr(record, 'category', getattr(record, 'slot', '')),
        'canonical_value': getattr(record, 'canonical_value', ''),
        'text': getattr(record, 'text', ''),
        'text_zh': getattr(record, 'text_zh', ''),
        'text_en': getattr(record, 'text_en', ''),
        'support_count': getattr(record, 'support_count', 1),
        'status': getattr(record, 'status', ''),
        'owner': getattr(record, 'owner', 'party'),
        'source': getattr(record, 'source', 'action_events'),
        'event_ids': tuple(getattr(record, 'event_ids', ())),
        'source_message_ids': tuple(getattr(record, 'source_message_ids', ())),
        'last_seen_at': getattr(record, 'last_seen_at', None),
    })


def _evidence_count(event_ids, msg_ids, primary_source):
    """Count distinct primary evidence IDs without double-counting event + message IDs of the same item."""
    if event_ids and msg_ids:
        return max(1, len(event_ids) if primary_source == 'action_events' else len(msg_ids))
    if event_ids:
        return len(event_ids)
    if msg_ids:
        return len(msg_ids)
    return 1


def _re_render_if_rule(category, canonical_value, count, fallback_zh, fallback_en):
    for rule_key, (_, rule_cat, canon, zh_tpl, en_tpl) in _ALLOWED_BEHAVIOUR_RULES.items():
        if rule_cat == category and canon == canonical_value:
            return _render_rule_texts(zh_tpl, en_tpl, count)
    return fallback_zh, fallback_en


def merge_observations(new_observations: Sequence, existing_records: Sequence = ()):
    """Merge new pending observations with existing pending or active records under R-1c rules.

    Hard invariants:
    - Any incoming observation whose status is not `pending_confirmation` is rejected with ValueError.
    - Existing `active` records are NEVER mutated, overwritten, deleted, or appended to in place.
    - Same `(slot, canonical_value)` pending records deduplicate by `event_ids` / `source_message_ids`
      and recompute `support_count` from the union of unique evidence IDs.
    - Multi-value slots (`travel.interests`) retain distinct pending values without overwriting.
    - Free-text slots (`other`) never auto-replace; conflicting entries are flagged `needs_user_choice=True`.
    - Single-value slots keep the latest pending entry and record `superseded_by` on older pending entries.
    """
    active_records = []
    pending_by_key = {}
    blocked_count = 0

    for raw_existing in existing_records:
        rec = _as_dict_copy(raw_existing)
        if rec.get('status') == STATUS_ACTIVE:
            active_records.append(rec)
            continue
        if rec.get('status') != STATUS_PENDING:
            continue
        slot = rec.get('slot', '')
        category = rec.get('category', slot)
        canon = rec.get('canonical_value') or _canonical_value(slot, rec.get('text', '')) or ''
        text_zh = rec.get('text_zh', '') or f'{canon}'
        text_en = rec.get('text_en', '') or f'{canon}'
        if (is_blocked_slot(slot) or is_blocked_text(category) or is_blocked_text(canon)
                or is_blocked_text(text_zh) or is_blocked_text(text_en)):
            blocked_count += 1
            continue
        key = rec.get('key') or _candidate_key(slot, category, canon)
        event_ids = tuple(sorted(set(rec.get('event_ids') or ())))
        msg_ids = tuple(sorted(set(rec.get('source_message_ids') or ())))
        raw_source = rec.get('source', 'action_events')
        source = raw_source if raw_source in ('action_events', 'unextracted_utterance') else 'action_events'
        raw_support = rec.get('support_count', 1)
        base_support = raw_support if type(raw_support) is int and raw_support >= 1 else 1
        support = max(base_support, _evidence_count(event_ids, msg_ids, source))
        pending_by_key[key] = ObservationCandidate(
            key=key,
            slot=slot,
            category=category,
            canonical_value=canon,
            text_zh=text_zh,
            text_en=text_en,
            support_count=support,
            status=STATUS_PENDING,
            owner=rec.get('owner', 'party') if rec.get('owner') in ('self', 'party') else 'party',
            source=source,
            event_ids=event_ids,
            source_message_ids=msg_ids,
            last_seen_at=rec.get('last_seen_at'),
        )

    corroborated_active = 0
    conflicts = []

    for obs in new_observations:
        if not isinstance(obs, ObservationCandidate):
            if isinstance(obs, Mapping) and obs.get('status') != STATUS_PENDING:
                raise ValueError('background observation merge refuses non-pending incoming records')
            raise TypeError('new_observations must contain ObservationCandidate instances')
        if obs.status != STATUS_PENDING:
            raise ValueError('background observation merge refuses non-pending incoming records')
        if (is_blocked_slot(obs.slot) or is_blocked_text(obs.category)
                or is_blocked_text(obs.canonical_value)
                or is_blocked_text(obs.text_zh) or is_blocked_text(obs.text_en)):
            blocked_count += 1
            continue

        # Check existing active records first: read-only, NEVER modify them.
        matched_active = False
        for act in active_records:
            if act.get('slot') != obs.slot:
                continue
            act_canon = act.get('canonical_value')
            act_text = act.get('text')
            if ((act_canon and _same_value(obs.slot, act_canon, obs.canonical_value))
                    or (act_text and _same_value(obs.slot, act_text, obs.canonical_value))):
                corroborated_active += 1
                matched_active = True
                break
        if matched_active:
            continue

        # Merge into existing pending observation with matching (slot, canonical_value).
        match_key = None
        for existing_key, existing in pending_by_key.items():
            if existing.slot == obs.slot and (
                existing.key == obs.key or _same_value(obs.slot, existing.canonical_value, obs.canonical_value)
            ):
                match_key = existing_key
                break

        if match_key is not None:
            existing = pending_by_key[match_key]
            merged_events = tuple(sorted(set(existing.event_ids) | set(obs.event_ids)))
            merged_msgs = tuple(sorted(set(existing.source_message_ids) | set(obs.source_message_ids)))
            if merged_events or merged_msgs:
                # Only count distinct primary evidence IDs so replaying identical events never inflates support_count.
                primary = obs.source if (obs.event_ids and obs.source_message_ids and existing.event_ids and existing.source_message_ids) else existing.source
                support = _evidence_count(merged_events, merged_msgs, primary)
            else:
                support = existing.support_count
            zh, en = _re_render_if_rule(existing.category, existing.canonical_value, support,
                                        existing.text_zh, existing.text_en)
            pending_by_key[match_key] = ObservationCandidate(
                key=existing.key,
                slot=existing.slot,
                category=existing.category,
                canonical_value=existing.canonical_value,
                text_zh=zh,
                text_en=en,
                support_count=support,
                status=STATUS_PENDING,
                owner='party' if 'party' in (existing.owner, obs.owner) else 'self',
                source=existing.source,
                event_ids=merged_events,
                source_message_ids=merged_msgs,
                last_seen_at=_max_ts(existing.last_seen_at, obs.last_seen_at),
            )
            continue

        # Handle R-1c merge semantics for distinct values in the same slot.
        same_slot_keys = [k for k, v in pending_by_key.items() if v.slot == obs.slot]
        if obs.slot in SINGLE_VALUE_SLOTS and same_slot_keys:
            # Latest wins among pending items (never touches active items).
            for old_key in same_slot_keys:
                old = pending_by_key[old_key]
                pending_by_key[old_key] = ObservationCandidate(
                    key=old.key,
                    slot=old.slot,
                    category=old.category,
                    canonical_value=old.canonical_value,
                    text_zh=old.text_zh,
                    text_en=old.text_en,
                    support_count=old.support_count,
                    status=STATUS_PENDING,
                    owner=old.owner,
                    source=old.source,
                    event_ids=old.event_ids,
                    source_message_ids=old.source_message_ids,
                    last_seen_at=old.last_seen_at,
                    superseded_by=obs.key,
                )
            pending_by_key[obs.key] = obs
        elif obs.slot in FREE_TEXT_SLOTS and same_slot_keys:
            # Free-text `other` entries never auto-replace one another.
            for old_key in same_slot_keys:
                old = pending_by_key[old_key]
                pending_by_key[old_key] = ObservationCandidate(
                    key=old.key,
                    slot=old.slot,
                    category=old.category,
                    canonical_value=old.canonical_value,
                    text_zh=old.text_zh,
                    text_en=old.text_en,
                    support_count=old.support_count,
                    status=STATUS_PENDING,
                    owner=old.owner,
                    source=old.source,
                    event_ids=old.event_ids,
                    source_message_ids=old.source_message_ids,
                    last_seen_at=old.last_seen_at,
                    needs_user_choice=True,
                )
            pending_by_key[obs.key] = ObservationCandidate(
                key=obs.key,
                slot=obs.slot,
                category=obs.category,
                canonical_value=obs.canonical_value,
                text_zh=obs.text_zh,
                text_en=obs.text_en,
                support_count=obs.support_count,
                status=STATUS_PENDING,
                owner=obs.owner,
                source=obs.source,
                event_ids=obs.event_ids,
                source_message_ids=obs.source_message_ids,
                last_seen_at=obs.last_seen_at,
                needs_user_choice=True,
            )
            conflicts.append((obs.slot, tuple(sorted((*same_slot_keys, obs.key)))))
        else:
            # Multi-value slot (`travel.interests`) appends alongside existing distinct values.
            if obs.slot in MULTI_VALUE_SLOTS or not same_slot_keys:
                pending_by_key[obs.key] = obs

    return MergeResult(
        candidates=tuple(pending_by_key[k] for k in sorted(pending_by_key)),
        preserved_active=tuple(active_records),
        conflicts=tuple(conflicts),
        corroborated_active_count=corroborated_active,
        blocked_count=blocked_count,
        active_writes=0,
        active_mutations=0,
    )


def _suppressed_reason(context, *, has_confirm_card=False):
    if has_confirm_card:
        return 'suppressed_confirm_card'
    if context is None:
        return None
    if type(context) is str:
        name = context.strip().casefold()
        if name in SUPPRESSED_CONTEXTS:
            return f'suppressed_{name}'
        return None
    if isinstance(context, Mapping):
        for flag in ('emergency', 'navigating', 'hurried'):
            if flag in context:
                val = context.get(flag)
                if val is not None and val is not False:
                    return f'suppressed_{flag}'
        if 'has_confirm_card' in context:
            val = context.get('has_confirm_card')
            if val is not None and val is not False:
                return 'suppressed_confirm_card'
        mode = context.get('mode')
        if type(mode) is str and mode.strip().casefold() in SUPPRESSED_CONTEXTS:
            return f'suppressed_{mode.strip().casefold()}'
        return None
    if isinstance(context, (set, frozenset, list, tuple)):
        lowered = {item.strip().casefold() for item in context if type(item) is str}
        for flag in ('emergency', 'navigating', 'hurried'):
            if flag in lowered:
                return f'suppressed_{flag}'
    return None


def throttle_candidates(
    candidates: Sequence,
    *,
    shown_this_turn: int = 0,
    shown_this_segment: int = 0,
    context=None,
    has_confirm_card: bool = False,
    dismissed_keys: Sequence = (),
    min_support: int = 1,
):
    """Apply proactive inquiry limits: max 1/turn, max 3/segment, 0 in emergency/navigating/hurried."""
    suppressed = _suppressed_reason(context, has_confirm_card=has_confirm_card)
    if (type(shown_this_turn) is not int or type(shown_this_segment) is not int
            or type(min_support) is not int or shown_this_turn < 0 or shown_this_segment < 0):
        return ThrottleDecision((), len(candidates), 'invalid_throttle_state', 0, 0)
    rem_turn = max(0, MAX_CANDIDATES_PER_TURN - shown_this_turn)
    rem_seg = max(0, MAX_CANDIDATES_PER_SEGMENT - shown_this_segment)
    if suppressed is not None:
        return ThrottleDecision((), len(candidates), suppressed, rem_turn, rem_seg)
    if rem_turn <= 0:
        return ThrottleDecision((), len(candidates), 'turn_cap_reached', 0, rem_seg)
    if rem_seg <= 0:
        return ThrottleDecision((), len(candidates), 'segment_cap_reached', rem_turn, 0)

    dismissed = set(dismissed_keys or ())
    eligible = []
    for cand in candidates:
        if not isinstance(cand, ObservationCandidate):
            continue
        if cand.status != STATUS_PENDING or cand.superseded_by is not None:
            continue
        if cand.key in dismissed or cand.support_count < max(1, min_support):
            continue
        if (is_blocked_slot(cand.slot) or is_blocked_text(cand.category)
                or is_blocked_text(cand.canonical_value)
                or is_blocked_text(cand.text_zh) or is_blocked_text(cand.text_en)):
            continue
        eligible.append(cand)

    eligible.sort(key=lambda c: (-c.support_count, c.key))
    limit = min(rem_turn, rem_seg)
    selected = tuple(eligible[:limit])
    deferred = max(0, len(eligible) - len(selected))
    reason = 'ok' if selected else 'no_eligible_candidates'
    return ThrottleDecision(
        selected=selected,
        deferred_count=deferred,
        reason=reason,
        remaining_this_turn=rem_turn - len(selected),
        remaining_this_segment=rem_seg - len(selected),
    )


def _safe_bucket_key(raw_category):
    if type(raw_category) is not str:
        return 'other'
    key = raw_category.strip().casefold()
    if key in _SAFE_BASELINE_CATEGORIES and not is_blocked_text(key):
        return key
    return 'other'


def compute_candidate_baseline(decisions: Sequence) -> BaselineMetrics:
    """Compute candidate accept/ignore/reject baseline rates with zero raw words and zero PII."""
    accepted = ignored = rejected = invalid = 0
    buckets = {}

    for item in decisions:
        if not isinstance(item, Mapping):
            invalid += 1
            continue
        raw_status = item.get('decision')
        if type(raw_status) is not str:
            invalid += 1
            continue
        status = raw_status.strip().casefold()
        if status not in VALID_DECISIONS:
            invalid += 1
            continue
        if status == DECISION_ACCEPTED:
            accepted += 1
        elif status == DECISION_IGNORED:
            ignored += 1
        else:
            rejected += 1
        cat = _safe_bucket_key(item.get('category', item.get('slot')))
        counts = buckets.setdefault(cat, [0, 0, 0])
        if status == DECISION_ACCEPTED:
            counts[0] += 1
        elif status == DECISION_IGNORED:
            counts[1] += 1
        else:
            counts[2] += 1

    total = accepted + ignored + rejected
    by_category = {}
    for cat in sorted(buckets):
        a, ig, rj = buckets[cat]
        sub_total = a + ig + rj
        by_category[cat] = CategoryBaseline(
            total=sub_total,
            accepted=a,
            ignored=ig,
            rejected=rj,
            accept_rate=(a / sub_total) if sub_total else 0.0,
            ignore_rate=(ig / sub_total) if sub_total else 0.0,
            reject_rate=(rj / sub_total) if sub_total else 0.0,
        )

    return BaselineMetrics(
        total=total,
        accepted=accepted,
        ignored=ignored,
        rejected=rejected,
        accept_rate=(accepted / total) if total else 0.0,
        ignore_rate=(ignored / total) if total else 0.0,
        reject_rate=(rejected / total) if total else 0.0,
        invalid_dropped=invalid,
        by_category=by_category,
    )
