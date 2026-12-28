"""De-identification applied to every trace value before it is stored (#2646).

Rules (version VERSION; changing a rule bumps it so stored rows say which rules masked them):

1. Private fields by key. A JSON object key naming a private field (KEY_CLASSES: e-mail, phone, ID/passport,
   date of birth, address, health, this-trip private details such as companions) has its whole value replaced
   by "[<class>]", whatever its type.
2. Coordinates. Keys lat/lng/latitude/longitude/lon with a number (or a numeric string) keep 2 decimals (about
   1 km), as do location/coordinates/center/position values that are a pair of numbers; a pair of decimals with 3
   or more places inside text ("lng,lat" or "lat, lng") is rounded the same way. Key names are matched in
   snake_case, camelCase or kebab-case (phoneNumber, date-of-birth).
3. Text, in this order: secrets ("sk-..." keys, bearer tokens, bare JWTs) -> [secret]; e-mail -> [email];
   Chinese resident ID (17 digits + digit/X) and passport-shaped tokens (1-2 letters + 6-9 digits),
   and any value after a passport/ID label -> [id]; digit runs of 13-19 digits that pass the Luhn check (bank
   cards) -> [card]; other runs of 8-15 digits (with +, spaces or dashes between) -> [phone] and 16-19 -> [number]
   (longer runs: each space-separated number on its own, else [number]), except calendar dates (2026-12-09,
   20261209) and year/hour ranges (2025-2026, 0900-1730).
4. Sensitive sentences. A sentence (ended by '. ', ; ! ? newline or their full-width forms) that names a health
   matter (allergy, illness, medication, pregnancy, disability ...) in zh/en/fr/ja/ru/es/ko/de becomes [health]. This
   is deliberately broad: public facts such as "wheelchair accessible" or "free for pregnant women" are masked
   too. A sentence in which someone says what they believe ("I am Muslim", "我们是穆斯林") or keeps a religious
   diet ("only eat halal", "keep kosher") in zh/en/fr/ja/ru/es/ko/de becomes [religion]; places such as the Muslim
   Quarter, a mosque or a cathedral are kept. Whole sentences go, not just the word, so a list such as "peanuts,
   shellfish" after "allergic to" does not survive.

Every pattern is bounded, so a hostile or huge value (a megabyte of spaces) costs linear time on the writer
thread. NUL characters are dropped (PostgreSQL jsonb cannot hold them).

Not covered (documented in docs/quality/lio-trace.md): personal names, free-text home or hotel addresses, local
phone numbers shorter than 8 digits, and private details written in words the lists above do not contain.
Numbers inside JSON (not strings) are kept, except under a private or coordinate key.
"""
import json
import math
import re
import unicodedata

VERSION = 'lio-trace-redact.2'

KEY_CLASSES = {
    'email': ('email', 'e_mail', 'mail'),
    'phone': ('phone', 'phone_number', 'mobile', 'telephone', 'tel', 'wechat', 'whatsapp'),
    'id': ('passport', 'passport_number', 'passport_no', 'id_number', 'id_card', 'national_id', 'document_number',
           'visa_number', 'card_number', 'bank_card'),
    'birth': ('birthday', 'birth_date', 'date_of_birth', 'dob'),
    'address': ('home_address', 'street_address', 'residential_address'),
    'secret': ('password', 'passwd', 'token', 'access_token', 'refresh_token', 'id_token', 'session_token',
               'auth_token', 'api_key', 'apikey', 'secret', 'client_secret', 'authorization', 'cookie',
               'set_cookie', 'invite_code', 'private_key'),
    'health': ('health', 'allergy', 'allergies', 'allergens', 'medical', 'medication', 'medications',
               'medical_conditions', 'health_conditions', 'disability', 'mobility', 'pregnancy', 'diet_restrictions',
               'dietary_restrictions', 'safety_critical', 'safety_profile'),
    'trip_private': ('companions', 'companion', 'travel_party', 'child_ages', 'travel_info', 'trip_info',
                     'trip_private', 'private_trip_info'),
}
_KEY_CLASS = {key: label for label, keys in KEY_CLASSES.items() for key in keys}
_COORDINATE_KEYS = frozenset({'lat', 'lng', 'lon', 'latitude', 'longitude'})
_POSITION_KEYS = frozenset({'location', 'coordinates', 'coordinate', 'center', 'position', 'lnglat', 'latlng'})
# Checks of the new chain against the traveler's constraints (lio_harness.verify, #2984): an entry that found
# something says which constraint holds (halal, an allergy, mobility), so the whole entry is masked.
_CONSTRAINT_CHECKS = frozenset({'halal', 'diet_allergy', 'mobility'})

HEALTH_TERMS = (
    '过敏', '哮喘', '糖尿病', '心脏病', '高血压', '低血糖', '癫痫', '怀孕', '孕期', '孕妇', '轮椅', '残疾', '残障',
    '药物', '服药', '吃药', '处方', '病史', '抑郁', '焦虑症', '癌', '透析', '胰岛素', '乳糖不耐', '麸质不耐', '乳糜泻',
    '行动不便', '拐杖', '助听', '失明', '视障', '听障', '晕车药', 'hiv', '艾滋',
    'allerg', 'anaphyla', 'epipen', 'asthma', 'diabet', 'insulin', 'epilep', 'seizure', 'pregnan', 'wheelchair',
    'disabilit', 'disabled', 'medication', 'prescription', 'hypertension', 'heart condition', 'heart disease',
    'cancer', 'chemo', 'dialysis', 'depression', 'anxiety disorder', 'celiac', 'coeliac', 'lactose intoleran',
    'gluten intoleran', 'mobility aid', 'crutches', 'hearing aid', 'blind', 'deaf',
)
# Someone saying what they believe, or a religious diet they keep. Places (Muslim Quarter, a mosque, a cathedral,
# the Jewish Refugees Museum, a halal food street) are sights and are kept.
_FAITHS_EN = r'(?:muslims?|jewish|jews|buddhists?|christians?|catholics?|hindus?|sikhs?|orthodox jews?)'
_FAITHS_ZH = r'(?:穆斯林|伊斯兰教徒?|犹太教徒?|犹太人|佛教徒?|基督教徒?|基督徒|天主教徒?|印度教徒?|锡克教徒?|回族)'
_RELIGION = re.compile(
    r"(?i)\b(?:i\s{0,2}am|i'm|im|we\s{0,2}are|we're|as\s{1,2}an?|(?:my|our)\s{1,2}[a-z]{2,12}(?:\s{1,2}[a-z]{2,12})?"
    r"\s{1,2}(?:is|are))\s{1,2}(?:(?:an?|practi[cs]ing|devout|observant|strict)\s{1,2}){0,2}" + _FAITHS_EN + r'\b'
    r'|(?:我|我们|我家|家人|全家|我太太|我先生|我丈夫|我妻子|我父母|孩子)(?:都|全)?(?:是|信|信仰)' + _FAITHS_ZH +
    r"|only\s{1,2}eat\s{1,2}halal|halal\s{1,2}only|(?:i|we)\s{1,2}(?:only\s{1,2})?eat\s{1,2}halal|keep\s{1,2}kosher"
    r'|eat\s{1,2}kosher|kosher\s{1,2}only|fasting\s{1,2}for\s{1,2}ramadan|(?:i|we)\s{1,2}(?:am|are)\s{1,2}fasting'
    r'|只吃清真|(?:我|我们)(?:只)?吃清真|斋戒|封斋|把斋')
# Multi-script normalization and 6-locale (fr/ru/ja/es/ko/de) health and personal-religion matchers.
# Kept self-contained so cj_trace never imports cj_api (erasure_service imports cj_trace).
_FORMAT_CHARS_RE = re.compile(r'[\u00ad\u034f\u061c\u180e\u200b-\u200f\u202a-\u202e\u2060-\u206f\u3164\ufe0e\ufe0f\ufeff]')
_LATIN_EXT_RE = re.compile(r'[\u00c0-\u024f\u1e00-\u1eff\u0300-\u036fœæ]')
_APOS_MAP = str.maketrans({'\u2019': "'", '\u2018': "'", '\u02bc': "'", '\u2032': "'"})
_HAS_LATIN_RE = re.compile(r'[A-Za-z\u00c0-\u024f\u1e00-\u1effœæ]')
_HAS_CYRILLIC_RE = re.compile(r'[\u0400-\u04ff]')
_HAS_HANGUL_RE = re.compile(r'[\u1100-\u11ff\u3130-\u318f\uac00-\ud7af]')
_HAS_CJK_OR_KANA_RE = re.compile(r'[\u3040-\u30ff\u3400-\u9fff]')
_HAS_DIGIT_RE = re.compile(r'\d')
_LATIN_WORD_RE = re.compile(r'[a-z]+')
_CYRILLIC_WORD_RE = re.compile(r'[а-я]+')
# Characters whose case-insensitive match differs from casefold/lower under Python re.IGNORECASE.
_SPECIAL_CI_RE = re.compile(r'[\u0130\u0131\u017f\u212a]')
_RELIGION_LOWER = re.compile(_RELIGION.pattern.removeprefix('(?i)'))
_RELIGION_EN_WORDS = frozenset({
    'muslim', 'muslims', 'jewish', 'jew', 'jews', 'buddhist', 'buddhists',
    'christian', 'christians', 'catholic', 'catholics', 'hindu', 'hindus',
    'sikh', 'sikhs', 'orthodox',
})
_RELIGION_EN_SUBSTRINGS = ('halal', 'kosher', 'fasting')

_I18N_HEALTH = {
    'fr': (
        re.compile(
            r"(?<![a-z])(?:mal\s{1,2}(?:aux?\s{1,2})?(?:genoux|dos|jambes?|pieds?|ventre|t[êe]te|c[œo]ur|estomac)"
            r"|mal\s{1,2}[àa]\s{1,2}l'estomac|œd[èe]me|cœliaque|d'arachides?"
            r"|(?:sans|aucune?|ne\s{1,2}(?:(?:mange|bois|touche|tol[èe]re|supporte)\s{1,2}(?:(?:pas|jamais|plus)\s{1,2})?"
            r"|peux\s{1,2}(?:pas|jamais|plus)\s{1,2}(?:manger|boire|toucher)\s{1,2})(?:de\s{1,2}|d'|du\s{1,2}|des\s{1,2})?"
            r"|[ée]viter?\s{1,2}(?:le\s{1,2}|la\s{1,2}|les\s{1,2}|l'|du\s{1,2}|des\s{1,2})?)\s{0,2}"
            r"(?:l'|le\s{1,2}|la\s{1,2}|les\s{1,2}|du\s{1,2}|des\s{1,2})?"
            r"(?:arachides?|cacahu[èe]tes?|noix|fruits?\s{1,2}[àa]\s{1,2}coque|amandes?|noisettes?|cajou|pistaches?"
            r"|crustac[ée]s?|fruits?\s{1,2}de\s{1,2}mer|crevettes?|crabes?|homards?|moules?|hu[îi]tres?|palourdes?"
            r"|calamars?|poulpes?|poissons?|œufs?|oeufs?|lait|produits?\s{1,2}laitiers?|lactose|bl[ée]|sarrasin"
            r"|gluten|soja|s[ée]same|mangues?|kiwis?))(?![a-z])",
            re.IGNORECASE,
        ),
        re.compile(
            r"(?<![a-z])(?:allerg(?:ie|ies|ique|iques|ene|enes)|anaphyla(?:xie|ctique|ctiques)|urticaire"
            r"|eruption\s{1,2}cutanee|chocs?\s{1,2}anaphylactiques?|oedemes?|epi[-\s]?pen|epinephrine|adrenaline"
            r"|auto[-\s]?injecteurs?|auvi[-\s]?q|intoleran(?:ce|ces|t|te|ts|tes)|sensibilit(?:e|es)\s{1,2}alimentaire"
            r"|reaction\s{1,2}allergique|sensible\s{1,2}(?:au|aux|a\s{1,2}la|a\s{1,2}l')|celiaque|coeliaque"
            r"|asthme|asthmatique|inhalateur|ventoline|diabete|diabetique|insuline|glycemie|hypoglycemie"
            r"|hyperglycemie|tension\s{1,2}arterielle|maladie\s{1,2}cardiaque|problemes?\s{1,2}cardiaques?|cardiaque"
            r"|insuffisance\s{1,2}cardiaque|arythmie|pacemaker|infarctus|avc|cancereu\w*|tumeur|chimiotherapie"
            r"|radiotherapie|leucemie|epilepsie|epileptiques?|convulsions?|dialyse|insuffisance\s{1,2}renale"
            r"|sclerose\s{1,2}en\s{1,2}plaques|vih|seropositi(?:f|ve|fs|ves)|sida|depressi(?:on|f|ve|fs|ves)"
            r"|trouble\s{1,2}anxieux|anxiete\s{1,2}severe|crise\s{1,2}d'angoisse|attaque\s{1,2}de\s{1,2}panique"
            r"|bipolaire|schizophrenie|tspt|ptsd|anorexie|boulimie|autisme|autiste|tdah|demence|alzheimer"
            r"|maladie\s{1,2}mentale|sante\s{1,2}mentale|enceinte|grossesse|allaite|allaitement"
            r"|handicap(?:e|ee|es|ees)?|mobilite\s{1,2}reduite|fauteuil\s{1,2}roulant|chaise\s{1,2}roulante"
            r"|bequilles?|deambulateur|malvoyant\w*|aveugle|cecite|malentendant\w*|sourd(?:e|s|es)?|surdite"
            r"|appareil\s{1,2}auditif|prothese|daltonien\w*|glaucome|cataracte|acces\s{1,2}pmr|medicaments?"
            r"|ordonnance|comprimes?|gelules?|pilules?|traitement\s{1,2}medical|soins?\s{1,2}medicaux"
            r"|urgence\s{1,2}medicale|antecedents?\s{1,2}medicaux|maladie\s{1,2}chronique|malade|chirurgie"
            r"|chirurgical\w*|convalescence|reeducation|hospitalis\w*|medecin|ulcere|gastrite|colite|crohn"
            r"|reflux\s{1,2}gastrique|goutte|arthrite|arthrose|osteoporose|anemie|migraine|vertiges?"
            r"|mal\s{1,2}d'altitude|insomnie|apnee\s{1,2}du\s{1,2}sommeil|nausee\w*|immunodeprim\w*|claustrophob\w*"
            r"|entorse|fracture|blessure|blesse\w*|sciatique|hernie\s{1,2}discale|hepatite|eczema"
            r"|(?:levres?|bouche|visage|gorge|langue)\s{1,2}(?:qui\s{1,2}|a\s{1,2}|est\s{1,2}|ont\s{1,2}|sont\s{1,2})?"
            r"(?:gonfl\w*|enfl\w*)|(?:du\s{1,2}mal\s{1,2}a|difficulte\s{1,2}a)\s{1,2}respirer|essoufflement"
            r"|(?:sans|aucune?|pas\s{1,2}de|pas\s{1,2}d'|ne\s{1,2}(?:mange|bois|touche|tolere|supporte)\s{1,2}"
            r"(?:(?:pas|jamais|plus)\s{1,2})?(?:de\s{1,2}|d'|du\s{1,2}|des\s{1,2})?)\s{0,2}"
            r"(?:l'|le\s{1,2}|la\s{1,2}|les\s{1,2}|du\s{1,2}|des\s{1,2})?"
            r"(?:arachides?|cacahuetes?|noix|amandes?|crustaces?|fruits?\s{1,2}de\s{1,2}mer|crevettes?|crabes?"
            r"|homards?|moules?|huitres?|poissons?|oeufs?|lait|produits?\s{1,2}laitiers?|lactose|ble|gluten|soja"
            r"|sesame|mangues?|kiwis?)|d'arachides?"
            r"|(?:arachides?|cacahuetes?|noix|crustaces?|gluten|lactose|oeufs?|soja|sesame)\s{1,2}"
            r"(?:interdit\w*|proscrit\w*))(?![a-z])",
            re.IGNORECASE,
        ),
    ),
    'ru': (
        None,
        re.compile(
            r'(?<![а-я])(?:аллерг(?:и[яиюей]|ическ\w*|ик\w*|ен\w*)|анафилак(?:сия|сии|тический|тическая)'
            r'|крапивниц\w*|сыпь|сыпью|отек(?:ает|ают|л[аио]?|и|а|у|ом|е|ов|ами|ах)?|отечн\w*|эпипен\w*|эпинефрин\w*'
            r'|адреналин\w*|аутоинжектор\w*|задыха(?:юсь|ется|ются)|удушь\w*|одышк\w*|нечем\s{1,2}дышать'
            r'|трудно\s{1,2}дышать|(?:губ[ыа]|лицо|горло|язык|рот)\s{1,2}(?:распух\w*|отек\w*|опух\w*)'
            r'|глютен\w*|целиаки\w*|лактоз\w*|непереносимост\w*|плохо\s{1,2}переношу|астм\w*|ингалятор\w*|диабет\w*'
            r'|инсулин\w*|гипертони\w*|артериальн\w+\s{1,2}давлени\w*|высок\w+\s{1,2}давлени\w*'
            r'|сердечн\w+|болезн\w*\s{1,2}сердца|аритми\w*|кардиостимулятор\w*|инфаркт\w*|инсульт\w*'
            r'|онколог\w*|рак(?:ом|а|у|е)?|опухол\w*|химиотерапи\w*|лейкеми\w*|эпилепси\w*|эпилептик\w*'
            r'|судорог\w*|припадок|диализ\w*|почечн\w+\s{1,2}недостаточност\w*|депресси\w*|вич|спид\w*'
            r'|тревожн\w+\s{1,2}расстройств\w*|паническ\w+\s{1,2}атак\w*|биполярн\w+|шизофрени\w*|птср'
            r'|анорекси\w*|булими\w*|аутиз\w*|аутист\w*|сдвг|деменци\w*|альцгеймер\w*|беремен\w*'
            r'|кормлю\s{1,2}грудью|грудное\s{1,2}вскармливание|инвалид(?:ом|а|ы|ность|ный|ная|ное|ных)?'
            r'|колясочник\w*|инвалидн\w+\s{1,2}коляск\w*|на\s{1,2}коляске|маломобильн\w*|костыл\w*|ходунк\w*'
            r'|незряч\w*|слабовидящ\w*|глух(?:ой|ая|ие|ота|онемой)|слабослышащ\w*|слуховой\s{1,2}аппарат'
            r'|протез\w*|глауком\w*|катаракт\w*|лекарств\w*|медикамент\w*|таблетк\w*|препарат\w*|по\s{1,2}рецепту'
            r'|рецепт\s{1,2}врача|диагноз\w*|заболевани\w*|болезн\w*|операци\w*|хирурги\w*|реабилитаци\w*'
            r'|госпитализ\w*|язв\w*|гастрит\w*|колит\w*|рефлюкс\w*|подагр\w*|артрит\w*|артроз\w*|остеопороз\w*'
            r'|анеми\w*|гипогликеми\w*|мигрен\w*|головокружени\w*|бессонниц\w*|тошнот\w*|перелом\w*|травм\w*'
            r'|(?:без|не\s{1,2}(?:ем|пью|переношу|употребляю)|избегаю|аллергия\s{1,2}на)\s{1,2}'
            r'(?:арахис\w*|орех\w*|миндал\w*|кешью|фундук\w*|фисташ\w*|морепродукт\w*|креветк\w*|креветок|краб\w*'
            r'|омар\w*|лобстер\w*|миди\w*|устриц\w*|рыб[ауые]|яйц[ао]|яиц|молочн\w+|молок[ао]|лактоз\w*|пшениц\w*'
            r'|глютен\w*|гречк\w*|со[ияюе]\w*|кунжут\w*|манго|киви))(?![а-я])',
            re.IGNORECASE,
        ),
    ),
    'ja': (
        None,
        re.compile(
            r'アレルギー|あれるぎー|アナフィラキシー|あなふぃらきしー|じんましん|蕁麻疹|発疹|エピペン|えぴぺん'
            r'|アドレナリン|エピネフリン|自己注射|喘息|ぜんそく|吸入器|呼吸困難|息苦し'
            r'|(?:唇|口|顔|喉|舌)[^。！？、，,]{0,6}(?:腫れ|はれ|むくみ)'
            r'|糖尿病|インスリン|低血糖|高血糖|高血圧|血圧|心臓病|心疾患|心臓(?:が悪い|に問題)|不整脈'
            r'|ペースメーカー|心筋梗塞|脳卒中|脳梗塞|がん(?![ばべぼこ])|癌|腫瘍|抗がん剤|化学療法|白血病'
            r'|てんかん|癲癇|発作|透析|腎不全|うつ病|鬱病|抑うつ|不安障害|パニック発作|パニック障害|双極性'
            r'|統合失調症|発達障害|自閉|認知症|精神疾患|メンタルヘルス|摂食障害|妊娠|妊婦|授乳中|授乳'
            r'|障害(?:者|児|が|を|です|だ|の|手帳|年金|認定)|障がい(?:者|児|が|を|です|だ|の|手帳|年金|認定)'
            r'|車椅子|車いす|松葉杖|歩行器|視覚障害|聴覚障害|全盲|盲人|難聴|補聴器|緑内障|白内障|バリアフリー'
            r'|歩けない|足腰が悪|持病|病気|疾患|病歴|診断|手術|術後|リハビリ|入院|通院|処方薬?|服薬|投薬'
            r'|お薬|薬を飲|薬が(?:必要|要り|要る|ない|切れ)|常備薬|飲み薬|グルテン|セリアック|乳糖不耐|乳糖'
            r'|食物過敏|花粉症|偏頭痛|片頭痛|高山病|不眠症|胃潰瘍|胃炎|腸炎|クローン病|逆流性食道炎|痛風'
            r'|関節炎|骨粗しょう症|貧血|免疫不全|閉所恐怖症|肝炎|捻挫|骨折|怪我|けが|腰痛|膝痛|エイズ'
            r'|(?:ピーナッツ|ぴーなっつ|落花生|ナッツ|くるみ|クルミ|アーモンド|あーもんど|カシューナッツ'
            r'|エビ|えび|海老|カニ|かに|蟹|甲殻類|貝類?|牡蠣|ホタテ|イカ|タコ|魚介類|シーフード|魚|卵|乳製品'
            r'|牛乳|ミルク|小麦|そば|蕎麦|大豆|ごま|ゴマ|マンゴー|キウイ)(?:類)?(?:が|は|も|を)?'
            r'(?:アレルギー|あれるぎー|ダメ|だめ|不可|ng|抜き|なし|無し|無理|むり|食べ(?:られ|れ)?(?:ない|ません)'
            r'|飲め(?:ない|ません)|食べ(?:ない|ません)|避け|禁止)',
            re.IGNORECASE,
        ),
    ),
    'es': (
        re.compile(
            r'(?<![a-z])(?:al[ée]rgic[oa]s?|alergias?|al[ée]rgenos?|hipertensi[óo]n|card[íi]ac[oa]s?|c[áa]ncer'
            r'|depresi[óo]n|cel[íi]ac[oa]s?|di[áa]lisis|cirug[íi]a|f[áa]rmacos?|diagn[óo]stico|cr[óo]nic[oa]s?'
            r'|migra[ñn]as?|v[ée]rtigo'
            r'|(?:no\s{1,2}(?:(?:puedo\s{1,2})?(?:comer|tomar|beber)|como|tomo|bebo)|evito|sin)\s{1,2}'
            r'(?:los?\s{1,2}|las?\s{1,2}|el\s{1,2}|la\s{1,2})?'
            r'(?:man[íi]|cacahuetes?|cacahuates?|nueces|frutos\s{1,2}secos|almendras?|avellanas?|anacardos?'
            r'|mariscos?|camar[óo]n(?:es)?|gambas?|langostas?|cangrejos?|almejas?|mejillones?|ostras?|calamares?'
            r'|pulpo|pescados?|huevos?|leche|l[áa]cteos?|lactosa|trigo|gluten|soja|soya|s[ée]samo|ajonjol[íi]'
            r'|mango|kiwis?))(?![a-z])',
            re.IGNORECASE,
        ),
        re.compile(
            r'(?<![a-z])(?:alergias?|alergic[oa]s?|alergenos?|anafilaxia|anafilactic[oa]s?|urticaria|sarpullido'
            r'|erupcion\s{1,2}cutanea|epi[-\s]?pen|epinefrina|adrenalina|autoinyector\w*|auvi[-\s]?q'
            r'|intolerancia|intolerante|sensibilidad\s{1,2}alimentaria|reaccion\s{1,2}alergica|celiac[oa]s?'
            r'|asmatic[oa]s?|asma|inhalador|diabetes|diabetic[oa]s?|insulina|glucemia|hipoglucemia|hiperglucemia'
            r'|presion\s{1,2}arterial|cardiopatia|enfermedad\s{1,2}del\s{1,2}corazon|cardiac[oa]s?|arritmia'
            r'|marcapasos|infarto|derrame\s{1,2}cerebral|quimioterapia|radioterapia|leucemia|epilepsia'
            r'|epileptic[oa]s?|convulsions?|convulsiones?|insuficiencia\s{1,2}renal|vih|sida|seropositiv[oa]s?'
            r'|depresiv[oa]s?'
            r'|trastorno\s{1,2}de\s{1,2}ansiedad|ansiedad\s{1,2}severa|ataque\s{1,2}de\s{1,2}panico|bipolar'
            r'|esquizofrenia|tept|anorexia|bulimia|autismo|autista|tdah|demencia|alzheimer|enfermedad\s{1,2}mental'
            r'|salud\s{1,2}mental|embarazada|embarazo|lactancia|amamantando|dando\s{1,2}el\s{1,2}pecho'
            r'|discapacidad|discapacitad[oa]s?|minusvalid[oa]s?|movilidad\s{1,2}reducida|silla\s{1,2}de\s{1,2}ruedas'
            r'|muletas?|andador|baston|cieg[oa]s?|invidente|ceguera|sord[oa]s?|sordera|perdida\s{1,2}auditiva'
            r'|audifono|protesis|daltonic[oa]s?|glaucoma|cataratas?|medicamentos?|receta\s{1,2}medica|pastillas?'
            r'|tratamiento\s{1,2}medico|atencion\s{1,2}medica|enfermedad\s{1,2}cronica|enfermedad|cirugia'
            r'|quirurgic[oa]s?|hospitaliz\w*|ulcera|gastritis|colitis|crohn|reflujo|artritis|artrosis'
            r'|osteoporosis|anemia|migranas?|mal\s{1,2}de\s{1,2}altura|soroche|insomnio|apnea\s{1,2}del\s{1,2}sueno'
            r'|nauseas?|inmunodeprimid[oa]s?|claustrofob\w*|esguince|fractura|lesion\w*|ciatica|hepatitis'
            r'|(?:labios?|boca|cara|garganta|lengua)\s{1,2}(?:se\s{1,2})?hinch\w*'
            r'|(?:se\s{1,2})?(?:me\s{1,2}|le\s{1,2}|nos\s{1,2})?hinch[oa]\s{1,2}(?:la\s{1,2}|el\s{1,2}|los\s{1,2}|las\s{1,2})?'
            r'(?:labios?|boca|cara|garganta|lengua)|dificultad\s{1,2}para\s{1,2}respirar'
            r'|(?:no\s{1,2}(?:(?:puedo\s{1,2})?(?:comer|tomar|beber)|como|tomo|bebo)|evito|sin|libre\s{1,2}de)\s{1,2}'
            r'(?:los?\s{1,2}|las?\s{1,2}|el\s{1,2}|la\s{1,2})?'
            r'(?:mani|cacahuetes?|cacahuates?|nueces|almendras?|mariscos?|camaron(?:es)?|gambas?|langostas?'
            r'|cangrejos?|almejas?|mejillones?|ostras?|pescados?|huevos?|leche|lacteos?|lactosa|trigo|gluten'
            r'|soja|soya|sesamo|ajonjoli|mango|kiwis?))(?![a-z])',
            re.IGNORECASE,
        ),
    ),
    'ko': (
        None,
        re.compile(
            r'알레르기|알러지|아나필락시스|두드러기|발진|에피펜|에피네프린|아드레날린|자가주사|천식|흡입기'
            r'|호흡\s{0,2}곤란|숨이?\s{0,2}(?:막|차)|(?:입술|입|얼굴|목|혀)[^.!?。！？,，]{0,8}(?:부어|붓|부었|부종)'
            r'|당뇨(?:병)?|인슐린|저혈당|고혈당|고혈압|혈압|심장\s{0,2}병|심장\s{0,2}질환|부정맥|심박동기'
            r'|심근경색|뇌졸중|뇌경색|(?<![가-힣])암(?![가-힣])|암\s{0,2}(?:환자|치료|투병|병력|수술|진단)|종양'
            r'|항암|화학\s{0,2}요법|백혈병|뇌전증|간질|발작|투석|신부전|우울증|불안\s{0,2}장애|공황\s{0,2}(?:발작|장애)'
            r'|조울증|양극성|조현병|섭식\s{0,2}장애|거식증|폭식증|자폐|치매|정신\s{0,2}(?:질환|건강)|임신|임산부|임부'
            r'|수유\s{0,2}중|모유\s{0,2}수유|장애(?:인|가)?|휠체어|목발|보행기|지팡이|시각\s{0,2}장애|청각\s{0,2}장애'
            r'|맹인|실명|난청|보청기|거동이?\s{0,2}불편|무장애|걷기\s{0,2}힘들|지병|질병|병력|진단|수술|재활|입원'
            r'|통원|처방\s{0,2}약?|복용|(?<![가-힣])약(?:을|를)?\s{0,2}먹|(?<![가-힣])약(?:이|은|을|도)?\s{0,2}필요'
            r'|상비약|글루텐|셀리악|유당\s{0,2}불내|유당|불내증|편두통|어지러|어지럼|멀미|고산병|불면증|수면\s{0,2}무호흡'
            r'|위궤양|위염|장염|크론병|통풍|관절염|골다공증|빈혈|면역\s{0,2}저하|간염|염좌|골절|부상|다쳤|에이즈'
            r'|(?:땅콩|견과류?|호두|아몬드|캐슈넛|갑각류|해산물|새우|꽃게|대게|랍스터|조개|홍합|전복|오징어|문어'
            r'|생선|달걀|계란|우유|유제품|유당|밀가루|메밀|글루텐|대두|참깨|들깨|망고|키위)\s{0,2}'
            r'(?:이|가|은|는|을|를|에)?\s{0,2}(?:알레르기|알러지|불내증|못\s{0,2}먹|안\s{0,2}먹|먹으면\s{0,2}안'
            r'|피하|금지|빼\s{0,2}주|없이|제외)',
            re.IGNORECASE,
        ),
    ),
    'de': (
        None,
        re.compile(
            r'(?<![a-z])(?:allerg(?:ie|ien|isch\w*|en\w*)|anaphyla(?:xie|ktisch\w*)|nesselsucht|hautausschlag|ausschlag'
            r'|epi[-\s]?pen|epinephrin|adrenalin|autoinjektor\w*|unvertrae?glich\w*|intoleranz\w*|zoe?liakie'
            r'|gluten\w*|laktose\w*|asthma\w*|inhalator|diabetes|diabetik\w*|insulin|bluthochdruck|blutzucker'
            r'|herzkrank\w*|herzproblem\w*|herzinfarkt|schlaganfall|herzschrittmacher|krebs|tumor|chemotherapie'
            r'|epilepsie|krampfanfall|dialyse|niereninsuffizienz|hiv|aids|depression\w*|angststoe?rung\w*'
            r'|panikattacke\w*|bipolar|schizophrenie|ptbs|anorexie|bulimie|autismus|adhs|demenz|alzheimer'
            r'|psychisch\w*\s{1,2}erkrank\w*|schwanger\w*|stillzeit|ich\s{1,2}stille|behinder\w*|rollstuhl\w*'
            r'|krue?cken|gehstock|rollator|blindheit|ich\s{1,2}bin\s{1,2}blind|sehbehindert\w*|gehoe?rlos\w*'
            r'|schwerhoe?rig\w*|hoe?rgerae?t\w*|prothese|barrierefrei\w*|medikament\w*|arznei\w*|rezeptpflichtig\w*'
            r'|tabletten|diagnose|chronisch\w*\s{1,2}krank\w*|chirurgisch\w*\s{1,2}operation'
            r'|(?:nach|vor)\s{1,2}(?:der|einer)\s{1,2}operation|krankenhaus|notaufnahme|migrae?ne|schwindel'
            r'|hoe?henkrank\w*|reisekrank\w*|klaustrophob\w*|atemnot|keine\s{1,2}luft\s{1,2}bekomm\w*'
            r'|schwer\s{1,2}atmen|(?:lippen?|mund|gesicht|hals|zunge)\s{1,2}(?:schwillt|schwellen|geschwollen)'
            r'|(?:ohne|kein\w*|vertrage\s{1,2}kein\w*|esse\s{1,2}kein\w*|darf\s{1,2}kein\w*|meide)\s{1,2}'
            r'(?:erdnue?ss\w*|nue?ss\w*|mandeln|walnue?ss\w*|haselnue?ss\w*|cashew\w*|schalentiere?\w*'
            r'|schalenfrue?chte?\w*|meeresfrue?chte?\w*|garnelen|krabben|hummer|muscheln|fisch|eier?|milch\w*'
            r'|laktose|weizen|gluten|soja|sesam|mango|kiwi))(?![a-z])',
            re.IGNORECASE,
        ),
    ),
}

# Personal belief or religious diet only (keeps places like Grande Mosquée, quartier musulman, 清真寺, 回民街,
# Gran Mezquita, barrio musulmán, Великая мечеть, мусульманский квартал, 회민가).
_I18N_RELIGION = {
    'fr': (
        re.compile(
            r"(?<![a-z])(?:je\s{1,2}fais\s{1,2}(?:le\s{1,2})?jeûne|j'observe\s{1,2}(?:le\s{1,2}|la\s{1,2}|l')?"
            r"(?:ramadan|shabbat|sabbat|car[êe]me)|je\s{1,2}(?:suis|pratique)\s{1,2}(?:le\s{1,2}|la\s{1,2}|l')?"
            r"(?:car[êe]me|ramadan|shabbat|sabbat))(?![a-z])",
            re.IGNORECASE,
        ),
        re.compile(
            r"(?<![a-z])(?:(?:je\s{1,2}suis|nous\s{1,2}sommes|(?:ma|mon|mes|notre|nos)\s{1,2}[a-z]{2,14}\s{1,2}"
            r"(?:est|sont))\s{1,2}(?:(?:un|une|des|pratiquant\w*|fervent\w*|tres)\s{1,2}){0,2}"
            r"(?:musulman\w*|chretien\w*|catholique\w*|protestant\w*|orthodoxe\w*|juif|juive|juifs|juives"
            r"|bouddhiste\w*|hindou\w*|sikh\w*|taoiste\w*|jainiste\w*|vegetarien\w*|vegetalien\w*|vegan\w*"
            r"|pescetarien\w*)|je\s{1,2}(?:respecte|observe|suis)\s{1,2}(?:le\s{1,2}|la\s{1,2}|l')?"
            r"(?:ramadan|shabbat|sabbat)|(?:je|nous)\s{1,2}(?:ne\s{1,2})?(?:mange|mangeons)(?:\s{1,2}"
            r"(?:que|seulement|uniquement))?\s{1,2}(?:du\s{1,2})?(?:halal|casher|kasher|kosher)"
            r"|(?:je|nous)\s{1,2}ne\s{1,2}(?:mange|mangeons)\s{1,2}(?:pas|jamais|plus)\s{1,2}"
            r"(?:de\s{1,2}|d'|du\s{1,2}|des\s{1,2})?(?:porc|boeuf|viande|lard|jambon|gelatine)"
            r"|sans\s{1,2}(?:porc|boeuf|lard|jambon)|regime\s{1,2}"
            r"(?:halal|casher|kasher|kosher|religieux|vegetarien|vegan)|je\s{1,2}vais\s{1,2}a\s{1,2}"
            r"(?:la\s{1,2}|l')(?:messe|mosquee|synagogue|eglise)\s{1,2}(?:chaque|tous\s{1,2}les))(?![a-z])",
            re.IGNORECASE,
        ),
    ),
    'ru': (
        None,
        re.compile(
            r'(?<![а-я])(?:(?:я|мы)\s{1,2}(?:мусульман\w*|христиан\w*|католи\w*|православ\w*|протестант\w*|иуде[йяи]'
            r'|евре[йяи]|буддист\w*|индуист\w*|сикх\w*|даос\w*|джайн\w*|вегетариан\w*|веган\w*|пескетариан\w*)'
            r'|(?:соблюдаю|держу)\s{1,2}(?:пост|рамадан|шаббат)|пощусь|(?:я|мы)\s{1,2}(?:ем|едим)\s{1,2}'
            r'(?:только\s{1,2})?(?:халяль\w*|кошер\w*)|(?:кошерн\w+|халяльн\w+)\s{1,2}(?:ед|пищ)\w*'
            r'|без\s{1,2}(?:свин\w*|говядин\w*)|не\s{1,2}(?:ем|едим|употребляю)\s{1,2}(?:свин\w*|говядин\w*|мяс\w*)'
            r'|хожу\s{1,2}в\s{1,2}(?:церковь|мечеть|синагогу)\s{1,2}(?:кажд\w+|по\s{1,2}воскресеньям|по\s{1,2}пятницам))'
            r'(?![а-я])',
            re.IGNORECASE,
        ),
    ),
    'ja': (
        None,
        re.compile(
            r'(?:私は|私たちは|わたしは|うちは)?(?:ムスリム|イスラム教徒|クリスチャン|キリスト教徒|カトリック'
            r'|ユダヤ教徒|仏教徒|ヒンドゥー教徒|シク教徒|道教徒|ベジタリアン|ヴィーガン|ビーガン|ペスカタリアン)'
            r'(?:です|だ|なので|のため|なのでハラール)|(?:ハラール|ハラル)食(?:だけ|のみ)|コーシャ料理'
            r'|精進料理(?:のみ|だけ)|ラマダンで断食|断食して(?:います|いる)|礼拝(?:します|しています|が必要)'
            r'|豚肉?(?:が|は|を)?(?:食べ(?:られ|れ)?(?:ない|ません)|ダメ|だめ|不可|ng|抜き|なし|無し|無理|むり|禁止)'
            r'|牛肉?(?:が|は|を)?(?:食べ(?:られ|れ)?(?:ない|ません)|ダメ|だめ|不可|ng|抜き|なし|無し|無理|むり|禁止)',
            re.IGNORECASE,
        ),
    ),
    'es': (
        None,
        re.compile(
            r'(?<![a-z])(?:(?:soy|somos|(?:mi|mis|nuestr[oa]s?)\s{1,2}[a-z]{2,14}\s{1,2}(?:es|son))\s{1,2}'
            r'(?:(?:un|una|practicante|devot[oa])\s{1,2}){0,2}(?:musulman\w*|cristian[oa]s?|catolic[oa]s?'
            r'|evangelic[oa]s?|protestante|judi[oa]s?|budista|hindu\w*|sij\w*|taoista|jainista|vegetarian[oa]s?'
            r'|vegan[oa]s?|pescetarian[oa]s?)|hago\s{1,2}ayuno|ayuno\s{1,2}(?:de(?:l)?|durante\s{1,2}el)\s{1,2}ramadan'
            r'|guardo\s{1,2}(?:shabat|sabat)|(?:solo\s{1,2})?(?:como|comemos)\s{1,2}(?:comida\s{1,2})?'
            r'(?:halal|kosher|kasher)|dieta\s{1,2}(?:halal|kosher|religiosa|vegetariana|vegana)'
            r'|no\s{1,2}(?:como|comemos)\s{1,2}(?:cerdo|res|carne|jamon|tocino)|sin\s{1,2}(?:cerdo|jamon|tocino)'
            r'|voy\s{1,2}a\s{1,2}(?:misa|la\s{1,2}mezquita|la\s{1,2}sinagoga|la\s{1,2}iglesia)\s{1,2}'
            r'(?:cada|todos\s{1,2}los))(?![a-z])',
            re.IGNORECASE,
        ),
    ),
    'ko': (
        None,
        re.compile(
            r'(?:무슬림(?:입니다|이에요|예요|이라|이고|인|가족|여행객)|(?:저는|제가|우리는|저희는|나는|내가)\s{0,2}'
            r'(?:무슬림|이슬람교도?|기독교(?:인|입니다|예요|에요)?|크리스천|천주교(?:도|신자|입니다|예요|에요)?'
            r'|가톨릭(?:신자|입니다|예요|에요)?|유대인|유대교|불교(?:도|신자|입니다|예요|에요)?|힌두교|시크교'
            r'|도교(?:도|신자|입니다|예요|에요)?|채식주의자|베지[테터]리언|비건|페스카[테터]리언)'
            r'|(?:채식주의자|베지[테터]리언|비건|페스카[테터]리언)(?:입니다|이에요|예요|에요|이라)'
            r'|할랄\s{0,2}음식(?:만|이\s{0,2}필요)|코셔\s{0,2}음식|라마단.{0,8}(?:금식|단식)'
            r'|(?:금식|단식)(?:합니다|해요|중)|매주\s{0,2}(?:교회|성당|사찰|모스크)에\s{0,2}가요'
            r'|돼지고기\s{0,2}(?:를|을|는|가)?\s{0,2}(?:안\s{0,2}먹|못\s{0,2}먹|피하|금지|빼|없이)'
            r'|소고기\s{0,2}(?:를|을|는|가)?\s{0,2}(?:안\s{0,2}먹|못\s{0,2}먹|피하|금지))',
            re.IGNORECASE,
        ),
    ),
    'de': (
        None,
        re.compile(
            r'(?<![a-z])(?:(?:ich\s{1,2}bin|wir\s{1,2}sind|(?:mein\w*|unser\w*)\s{1,2}[a-z]{2,14}\s{1,2}(?:ist|sind))'
            r'\s{1,2}(?:(?:ein|eine|streng|glae?ubig\w*|praktizierend\w*|sehr)\s{1,2}){0,2}'
            r'(?:muslim\w*|christ\w*|katholi\w*|evangelisch\w*|protestant\w*|orthodox\w*|jude|jue?din|jue?disch\w*'
            r'|buddhist\w*|hindu\w*|sikh\w*|taoist\w*|vegetarier\w*|vegetarisch\w*|vegan\w*|pescetar\w*)'
            r'|(?:ich|wir)\s{1,2}(?:esse|essen)\s{1,2}(?:nur\s{1,2}|ausschliesslich\s{1,2})?(?:halal|koscher)'
            r'|(?:nur\s{1,2})?(?:halal|koscher)\s{1,2}(?:essen|kost|ernaehrung|ernahrung)'
            r'|(?:ich|wir)\s{1,2}(?:faste|fasten)\s{1,2}(?:im|fue?r|wae?hrend\s{1,2}(?:des\s{1,2})?)?ramadan'
            r'|(?:ich|wir)\s{1,2}halte(?:n)?\s{1,2}(?:den\s{1,2})?(?:schabbat|sabbat)'
            r'|(?:ich|wir)\s{1,2}(?:esse|essen)\s{1,2}kein\w*\s{1,2}(?:schweinefleisch|rindfleisch|fleisch|speck|schinken)'
            r'|kein\s{1,2}(?:schweinefleisch|rindfleisch|speck|schinken)'
            r'|ohne\s{1,2}(?:schweinefleisch|rindfleisch|speck|schinken)'
            r'|gehe\s{1,2}jeden\s{1,2}(?:sonntag|freitag|samstag)\s{1,2}in\s{1,2}die\s{1,2}(?:kirche|moschee|synagoge))'
            r'(?![a-z])',
            re.IGNORECASE,
        ),
    ),
}
# A sentence: up to . followed by a space or the end, or ; ! ? newline and their full-width forms.
_CLAUSE = re.compile(r'(?:[^.;!?\n。；！？]|\.(?=\S))+')
_SECRET = re.compile(
    r'(?<![A-Za-z0-9])(?:'
    r'sk-[A-Za-z0-9_-]{16,512}'
    r'|Bearer\s{1,3}[A-Za-z0-9._~+/-]{16,2048}=*'
    r'|eyJ[A-Za-z0-9_-]{5,512}\.[A-Za-z0-9_-]{5,4096}\.[A-Za-z0-9_-]{5,1024}'
    r')'
)
_EMAIL = re.compile(r'(?<![A-Za-z0-9._%+-])[A-Za-z0-9._%+-]{1,64}@[A-Za-z0-9-]{1,63}(?:\.[A-Za-z0-9-]{1,63})*\.[A-Za-z]{2,24}')
_RESIDENT_ID = re.compile(r'(?<![A-Za-z0-9])\d{17}[\dXx](?![A-Za-z0-9])')
_PASSPORT = re.compile(r'(?<![A-Za-z0-9])[A-Za-z]{1,2}\d{6,9}(?![A-Za-z0-9])')
_LABELLED_ID = re.compile(r'(?i)(passport|护照|身份证|证件|id card|id number|visa number|签证号)'
                          r'(\s{0,3}(?:号码|号|number|no\.?|#)?\s{0,3}[:：#]?\s{0,3})([A-Za-z0-9-]{5,20})')
_COORDINATE_PAIR = re.compile(r'(?<![\d.])(-?\d{1,3}\.\d{3,12})(\s{0,3},\s{0,3})(-?\d{1,3}\.\d{3,12})(?![\d.])')
# Not inside a word or a decimal number (3.14159265), but a sentence may end right after it ("call 13800138000.").
# ASCII boundaries only: Chinese text puts digits right next to characters ("电话13800138000").
_DIGITS = re.compile(r'(?<![A-Za-z0-9_])(?<!\d\.)\+?\d[\d -]{6,40}\d(?![A-Za-z0-9_]|\.\d)')
_ONE_DATE = r'(?:\d{4}-\d{1,2}-\d{1,2}|(?:19|20)\d{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01]))'
_DATE = re.compile(_ONE_DATE + r'(?: ?- ?' + _ONE_DATE + ')?')
_RANGE = re.compile(r'(\d{4}) ?- ?(\d{4})')


class Counts(dict):
    def add(self, label, n=1):
        if n:
            self[label] = self.get(label, 0) + n


def _round(value):
    return round(value, 2)


def _pair(match, counts):
    a, b = float(match.group(1)), float(match.group(3))
    if not (-180 <= a <= 180 and -90 <= b <= 90 or -90 <= a <= 90 and -180 <= b <= 180):
        return match.group(0)
    counts.add('coordinate')
    return f'{_round(a):.2f}{match.group(2)}{_round(b):.2f}'


def _range_like(text):
    match = _RANGE.fullmatch(text)
    if match is None:
        return False
    a, b = match.group(1), match.group(2)
    years = all(x[:2] in ('19', '20') for x in (a, b))
    hours = all(int(x[:2]) <= 24 and int(x[2:]) <= 59 for x in (a, b))
    return years or hours


def _luhn(text):
    digits = [int(c) for c in text if c.isdigit()][::-1]
    return sum(d if i % 2 == 0 else (d * 2 - 9 if d > 4 else d * 2) for i, d in enumerate(digits)) % 10 == 0


def _digits(match, counts):
    text = match.group(0)
    if _DATE.fullmatch(text) or _range_like(text):
        return text
    n = sum(c.isdigit() for c in text)
    if 13 <= n <= 19 and not text.startswith('+') and _luhn(text):
        counts.add('card')
        return '[card]'
    if 8 <= n <= 15:
        counts.add('phone')
        return '[phone]'
    if 16 <= n <= 19:
        counts.add('number')
        return '[number]'
    if n > 19:
        # Numbers side by side run together ("13800138000 13900139000"): mask each part when each is a number of
        # its own, otherwise the whole run (a grouped card next to a phone) rather than leave any of it.
        parts = text.split(' ')
        if len(parts) > 1 and all(sum(c.isdigit() for c in part) >= 8 for part in parts):
            return ' '.join(_DIGITS.sub(lambda m: _digits(m, counts), part) for part in parts)
        counts.add('number')
        return '[number]'
    return text


def _strip_format_chars(text):
    if _FORMAT_CHARS_RE.search(text) is None:
        return text
    return ''.join(
        ch for ch in text
        if unicodedata.category(ch) != 'Cf' and ch not in ('\u180e', '\u3164', '\ufe0e', '\ufe0f', '\u034f')
    )


def _fold_latin_accents(text):
    """Strip combining marks on Latin characters only, leaving Cyrillic й, Japanese voiced kana, and Hangul intact."""
    if _LATIN_EXT_RE.search(text) is None:
        return text
    out = []
    in_latin = False
    for ch in text:
        code = ord(ch)
        if (0x0041 <= code <= 0x005a) or (0x0061 <= code <= 0x007a):
            out.append(ch)
            in_latin = True
        elif 0x00c0 <= code < 0x0250 or 0x1e00 <= code <= 0x1eff:
            for part in unicodedata.normalize('NFD', ch):
                if unicodedata.category(part) != 'Mn':
                    out.append(part)
            in_latin = True
        elif in_latin and unicodedata.category(ch) == 'Mn':
            continue
        else:
            out.append(ch)
            in_latin = False
    return ''.join(out).replace('œ', 'oe').replace('æ', 'ae')


def _normalize_sensitive_text(text):
    if text.isascii():
        folded = text.lower()
        return folded, folded
    stripped = _strip_format_chars(text)
    if '\u2026' in stripped:
        stripped = stripped.replace('\u2026', '')
    raw_view = unicodedata.normalize('NFKC', stripped).casefold().translate(_APOS_MAP).replace('ё', 'е')
    return raw_view, _fold_latin_accents(raw_view)


def _split_top_branches(pattern):
    parts, buf = [], []
    depth, in_class, escaped = 0, False, False
    for ch in pattern:
        if escaped:
            buf.append(ch)
            escaped = False
            continue
        if ch == '\\':
            buf.append(ch)
            escaped = True
            continue
        if in_class:
            buf.append(ch)
            if ch == ']':
                in_class = False
            continue
        if ch == '[':
            in_class = True
            buf.append(ch)
            continue
        if ch == '(':
            depth += 1
            buf.append(ch)
            continue
        if ch == ')':
            depth -= 1
            buf.append(ch)
            continue
        if ch == '|' and depth == 0:
            parts.append(''.join(buf))
            buf = []
            continue
        buf.append(ch)
    parts.append(''.join(buf))
    return parts


def _parse_quantifier(pattern, pos):
    n = len(pattern)
    if pos >= n:
        return 1, 1, pos
    ch = pattern[pos]
    if ch == '?':
        return 0, 1, pos + 1
    if ch == '*':
        return 0, None, pos + 1
    if ch == '+':
        return 1, None, pos + 1
    if ch == '{':
        match = re.match(r'\{(\d+)(?:,(\d*))?\}', pattern[pos:])
        if match is not None:
            lo = int(match.group(1))
            hi = lo if match.group(2) is None else (None if match.group(2) == '' else int(match.group(2)))
            return lo, hi, pos + match.end()
    return 1, 1, pos


def _parse_char_class(pattern, pos):
    n = len(pattern)
    pos += 1  # skip '['
    if pos < n and pattern[pos] == '^':
        while pos < n:
            if pattern[pos] == '\\':
                pos += 2
                continue
            if pattern[pos] == ']':
                return None, pos + 1
            pos += 1
        return None, pos
    chars = []
    while pos < n:
        ch = pattern[pos]
        if ch == ']':
            return (frozenset(chars) if chars else None), pos + 1
        if ch == '\\':
            pos += 2
            return None, pos
        if pos + 2 < n and pattern[pos + 1] == '-' and pattern[pos + 2] != ']':
            lo, hi = ord(ch), ord(pattern[pos + 2])
            pos += 3
            if hi - lo > 8:
                return None, pos
            chars.extend(chr(code) for code in range(lo, hi + 1))
        else:
            chars.append(ch)
            pos += 1
    return None, pos


def _expand_simple_word(pattern, is_alpha):
    """Expand a separator-free single-word regex into <=32 exact alpha strings, or return None."""
    pos, n = 0, len(pattern)

    def parse_alt():
        nonlocal pos
        out = set()
        while True:
            part = parse_seq()
            if part is None:
                return None
            out.update(part)
            if len(out) > 32:
                return None
            if pos < n and pattern[pos] == '|':
                pos += 1
                continue
            return out

    def parse_seq():
        nonlocal pos
        cur = {''}
        while pos < n and pattern[pos] not in '|)':
            ch = pattern[pos]
            if ch == '(':
                if pattern[pos:pos + 3] != '(?:':
                    return None
                pos += 3
                sub = parse_alt()
                if sub is None or pos >= n or pattern[pos] != ')':
                    return None
                pos += 1
                lo, hi, pos = _parse_quantifier(pattern, pos)
                if hi is None or hi > 2 or lo > hi:
                    return None
                opts = sub
            elif ch == '[':
                cls, pos = _parse_char_class(pattern, pos)
                if cls is None or not all(is_alpha(c) for c in cls):
                    return None
                lo, hi, pos = _parse_quantifier(pattern, pos)
                if hi is None or hi > 2 or lo > hi:
                    return None
                opts = cls
            elif ch in '\\.*+?{}^$':
                return None
            else:
                if not is_alpha(ch):
                    return None
                pos += 1
                lo, hi, pos = _parse_quantifier(pattern, pos)
                if hi is None or hi > 2 or lo > hi:
                    return None
                opts = {ch}
            nxt = set()
            for base in cur:
                for count in range(lo, hi + 1):
                    if count == 0:
                        nxt.add(base)
                    elif count == 1:
                        for item in opts:
                            nxt.add(base + item)
                    else:
                        for a in opts:
                            for b in opts:
                                nxt.add(base + a + b)
                    if len(nxt) > 32:
                        return None
            cur = nxt
        return cur

    expanded = parse_alt()
    if expanded is None or pos != n or '' in expanded:
        return None
    return expanded


def _extract_branch_gates(pattern, is_alpha):
    """Extract provably necessary (token_gates, substring_gates) for a boundary-wrapped branch."""
    pos, n = 0, len(pattern)
    is_sep_char = lambda c: c in ("'", '-')

    def merge_token_gates(branch_results):
        # Each item is (tok_gates, sub_gates, end_boundary).
        if any(not tg for tg, _, _ in branch_results):
            return ()
        exact, prefix = set(), set()
        for tg, _, _ in branch_results:
            best_ex, best_pf = max(
                tg,
                key=lambda pair: (
                    min((len(x) for x in pair[0] | pair[1]), default=0),
                    -(len(pair[0]) + len(pair[1])),
                ),
            )
            exact.update(best_ex)
            prefix.update(best_pf)
        return ((frozenset(exact), frozenset(prefix)),)

    def merge_sub_gates(branch_results):
        if any(not sg for _, sg, _ in branch_results):
            return ()
        merged = set()
        for _, sg, _ in branch_results:
            best = max(sg, key=lambda s: (min(len(x) for x in s), -len(s)))
            merged.update(best)
        return (frozenset(merged),)

    def parse_alt(start_boundary):
        nonlocal pos
        branches = [parse_seq(start_boundary)]
        while pos < n and pattern[pos] == '|':
            pos += 1
            branches.append(parse_seq(start_boundary))
        tok_gates = merge_token_gates(branches)
        sub_gates = merge_sub_gates(branches)
        end_boundary = all(eb for _, _, eb in branches)
        return tok_gates, sub_gates, end_boundary

    def parse_seq(start_boundary):
        nonlocal pos
        tok_gates = []
        sub_gates = []
        at_boundary = start_boundary
        run = {''}
        run_boundary = start_boundary
        run_alpha = True

        def flush(end_is_sep):
            nonlocal run, run_alpha
            if '' not in run:
                terms = frozenset(run)
                sub_gates.append(terms)
                if run_boundary and run_alpha:
                    if end_is_sep:
                        tok_gates.append((terms, frozenset()))
                    else:
                        tok_gates.append((frozenset(), terms))
            run = {''}
            run_alpha = True

        while pos < n and pattern[pos] not in '|)':
            ch = pattern[pos]
            if ch == '(':
                flush(False)
                pos += 1
                if pattern[pos:pos + 2] == '?:':
                    pos += 2
                elif pattern[pos:pos + 1] == '?':
                    return (), (), False
                sub_tok, sub_sub, sub_eb = parse_alt(at_boundary)
                if pos < n and pattern[pos] == ')':
                    pos += 1
                lo, _, pos = _parse_quantifier(pattern, pos)
                if lo >= 1:
                    tok_gates.extend(sub_tok)
                    sub_gates.extend(sub_sub)
                    at_boundary = sub_eb
                else:
                    at_boundary = at_boundary and sub_eb
                run_boundary = at_boundary
            elif ch == '[':
                cls, pos = _parse_char_class(pattern, pos)
                lo, hi, pos = _parse_quantifier(pattern, pos)
                if lo >= 1 and cls is not None and hi == lo and len(run) * len(cls) <= 16:
                    if '' in run:
                        run_boundary = at_boundary
                    run = {a + b for a in run for b in cls}
                    run_alpha = run_alpha and all(is_alpha(c) for c in cls)
                    at_boundary = all(is_sep_char(c) for c in cls)
                else:
                    flush(cls is not None and lo >= 1 and all(is_sep_char(c) for c in cls))
                    if lo >= 1 and cls is not None:
                        sub_gates.append(cls)
                    at_boundary = cls is not None and (lo >= 1 and all(is_sep_char(c) for c in cls)
                                                       or (at_boundary and all(is_sep_char(c) for c in cls)))
                    run_boundary = at_boundary
            elif ch == '\\':
                if pos + 1 >= n:
                    return (), (), False
                esc = pattern[pos + 1]
                pos += 2
                lo, hi, pos = _parse_quantifier(pattern, pos)
                if esc == 's':
                    is_sep = lo >= 1
                    flush(is_sep)
                    at_boundary = is_sep or at_boundary
                    run_boundary = at_boundary
                elif esc in ('w', 'd', 'S', 'W', 'D', 'b', 'B') or esc.isdigit():
                    flush(False)
                    if esc.isdigit():
                        return (), (), False
                    at_boundary = False
                    run_boundary = False
                elif esc in ('n', 't', 'r', 'f', 'v', 'a', 'x', 'u', 'U', 'A', 'Z'):
                    flush(False)
                    at_boundary = False
                    run_boundary = False
                else:
                    sep = is_sep_char(esc)
                    if lo >= 1 and len(run) <= 16:
                        if '' in run:
                            run_boundary = at_boundary
                        run = {a + esc * lo for a in run}
                        run_alpha = run_alpha and is_alpha(esc)
                        if hi != lo:
                            flush(sep)
                    else:
                        flush(lo >= 1 and sep)
                        if lo >= 1:
                            sub_gates.append(frozenset({esc * lo}))
                    at_boundary = sep and (lo >= 1 or at_boundary)
                    if '' in run:
                        run_boundary = at_boundary
            elif ch == '.':
                pos += 1
                _, _, pos = _parse_quantifier(pattern, pos)
                flush(False)
                at_boundary = False
                run_boundary = False
            else:
                pos += 1
                lo, hi, pos = _parse_quantifier(pattern, pos)
                sep = is_sep_char(ch)
                if lo >= 1 and len(run) <= 16:
                    if '' in run:
                        run_boundary = at_boundary
                    run = {a + ch * lo for a in run}
                    run_alpha = run_alpha and is_alpha(ch)
                    if hi != lo:
                        flush(sep)
                else:
                    flush(lo >= 1 and sep)
                    if lo >= 1:
                        sub_gates.append(frozenset({ch * lo}))
                at_boundary = sep and (lo >= 1 or at_boundary)
                if '' in run:
                    run_boundary = at_boundary
        flush(pos == n)
        return tuple(tok_gates), tuple(sub_gates), at_boundary

    tok_gates, sub_gates, _ = parse_alt(True)
    if pos != n:
        return (), ()
    return tok_gates, sub_gates


def _prefixes_by_first(prefixes):
    by_first = {}
    for pref in sorted(prefixes):
        by_first.setdefault(pref[0], []).append(pref)
    return {ch: tuple(items) for ch, items in by_first.items()}


def _has_prefix(tokens, prefix_by_first):
    for tok in tokens:
        prefs = prefix_by_first.get(tok[0])
        if prefs is not None and tok.startswith(prefs):
            return True
    return False


class _WordRule:
    """Fast equivalent matcher compiled directly from a boundary-wrapped i18n regex."""

    def __init__(self, pattern, alpha_cls):
        self.ci_re = pattern
        is_alpha = (lambda c: 'а' <= c <= 'я') if alpha_cls == r'[а-я]' else (lambda c: 'a' <= c <= 'z')
        prefix_wrap = f'(?<!{alpha_cls})(?:'
        suffix_wrap = f')(?!{alpha_cls})'
        raw_pat = pattern.pattern
        if not (raw_pat.startswith(prefix_wrap) and raw_pat.endswith(suffix_wrap)):
            self.exact = frozenset()
            self.prefix_by_first = {}
            self.tok_exact = frozenset()
            self.tok_prefix_by_first = {}
            self.tok_branches = ()
            self.sub_gate_re = None
            self.sub_branches = ()
            self.unguarded_re = re.compile(raw_pat)
            return

        inner = raw_pat[len(prefix_wrap):-len(suffix_wrap)]
        word_re = re.compile(alpha_cls + '+')
        pref_re = re.compile(alpha_cls + r'+\\w\*')
        exact, prefs = set(), set()
        tok_exact_all, tok_pref_all = set(), set()
        tok_branches = []
        sub_terms_all = set()
        sub_branches = []
        unguarded = []

        for branch in _split_top_branches(inner):
            if word_re.fullmatch(branch):
                exact.add(branch)
                continue
            if pref_re.fullmatch(branch):
                prefs.add(branch[:-3])
                continue
            expanded = _expand_simple_word(branch, is_alpha)
            if expanded is not None:
                exact.update(expanded)
                continue
            tok_gates, sub_gates = _extract_branch_gates(branch, is_alpha)
            tok_candidates = [g for g in tok_gates if min((len(x) for x in g[0] | g[1]), default=0) >= 2]
            sub_candidates = [g for g in sub_gates if min(len(x) for x in g) >= 2]
            if not sub_candidates:
                sub_candidates = [g for g in sub_gates if g]
            branch_re = re.compile(prefix_wrap + branch + suffix_wrap)
            if tok_candidates:
                primary_ex, primary_pf = max(
                    tok_candidates,
                    key=lambda pair: (
                        min((len(x) for x in pair[0] | pair[1]), default=0),
                        -(len(pair[0]) + len(pair[1])),
                    ),
                )
                tok_exact_all.update(primary_ex)
                tok_pref_all.update(primary_pf)
                extra_sub = [
                    re.compile('|'.join(re.escape(t) for t in sorted(g, key=len, reverse=True)))
                    for g in sorted(set(sub_candidates), key=lambda s: (-min(len(x) for x in s), len(s)))[:2]
                ]
                tok_branches.append((primary_ex, _prefixes_by_first(primary_pf), tuple(extra_sub), branch_re))
            elif sub_candidates:
                ranked = sorted(set(sub_candidates), key=lambda s: (-min(len(x) for x in s), len(s)))
                sub_terms_all.update(ranked[0])
                extra_sub = [
                    re.compile('|'.join(re.escape(t) for t in sorted(g, key=len, reverse=True)))
                    for g in ranked[:2]
                ]
                sub_branches.append((tuple(extra_sub), branch_re))
            else:
                unguarded.append(branch)

        self.exact = frozenset(exact)
        self.prefix_by_first = _prefixes_by_first(prefs)
        self.tok_exact = frozenset(tok_exact_all)
        self.tok_prefix_by_first = _prefixes_by_first(tok_pref_all)
        self.tok_branches = tuple(tok_branches)
        self.sub_gate_re = (
            re.compile('|'.join(re.escape(t) for t in sorted(sub_terms_all, key=len, reverse=True)))
            if sub_terms_all else None
        )
        self.sub_branches = tuple(sub_branches)
        self.unguarded_re = re.compile(prefix_wrap + '|'.join(unguarded) + suffix_wrap) if unguarded else None

    def matches(self, text, tokens):
        if self.exact and not self.exact.isdisjoint(tokens):
            return True
        if self.prefix_by_first and _has_prefix(tokens, self.prefix_by_first):
            return True
        if (self.tok_exact and not self.tok_exact.isdisjoint(tokens)) or (
            self.tok_prefix_by_first and _has_prefix(tokens, self.tok_prefix_by_first)
        ):
            for p_ex, p_pf, extra_sub, branch_re in self.tok_branches:
                if (p_ex and not p_ex.isdisjoint(tokens)) or (p_pf and _has_prefix(tokens, p_pf)):
                    if all(g.search(text) is not None for g in extra_sub) and branch_re.search(text) is not None:
                        return True
        if self.sub_gate_re is not None and self.sub_gate_re.search(text) is not None:
            for extra_sub, branch_re in self.sub_branches:
                if all(g.search(text) is not None for g in extra_sub) and branch_re.search(text) is not None:
                    return True
        return self.unguarded_re is not None and self.unguarded_re.search(text) is not None


def _compile_i18n_rules(table):
    compiled = {}
    for locale, (raw_pat, folded_pat) in table.items():
        if locale in ('ja', 'ko'):
            compiled[locale] = (raw_pat, folded_pat)
        else:
            alpha_cls = r'[а-я]' if locale == 'ru' else r'[a-z]'
            compiled[locale] = (
                _WordRule(raw_pat, alpha_cls) if raw_pat is not None else None,
                _WordRule(folded_pat, alpha_cls) if folded_pat is not None else None,
            )
    return compiled


_I18N_HEALTH_RULES = _compile_i18n_rules(_I18N_HEALTH)
_I18N_RELIGION_RULES = _compile_i18n_rules(_I18N_RELIGION)


def _locale_script_present(locale, text):
    if locale == 'ru':
        return _HAS_CYRILLIC_RE.search(text) is not None
    # Every branch in the ja/ko rules requires CJK/Kana or Hangul after NFKC normalization.
    if locale == 'ko':
        return _HAS_HANGUL_RE.search(text) is not None
    if locale == 'ja':
        return _HAS_CJK_OR_KANA_RE.search(text) is not None
    return _HAS_LATIN_RE.search(text) is not None


def _script_flags(text):
    if text.isascii():
        return _HAS_LATIN_RE.search(text) is not None, False, False, False
    return (
        _HAS_LATIN_RE.search(text) is not None,
        _HAS_CYRILLIC_RE.search(text) is not None,
        _HAS_HANGUL_RE.search(text) is not None,
        _HAS_CJK_OR_KANA_RE.search(text) is not None,
    )


def _matches_rule(rule, text, tokens, has_dotless_i):
    if rule is None:
        return False
    if isinstance(rule, _WordRule):
        if has_dotless_i:
            return rule.ci_re.search(text) is not None
        return rule.matches(text, tokens)
    return rule.search(text) is not None


def _matches_i18n(table, views, flags=None, token_cache=None):
    raw_view, folded_view = views
    if flags is None:
        has_latin, has_cyrillic, has_hangul, has_cjk_kana = _script_flags(raw_view)
    else:
        has_latin, has_cyrillic, has_hangul, has_cjk_kana = flags
    has_dotless_i = '\u0131' in raw_view
    if token_cache is None:
        token_cache = {}

    def get_tokens(key, word_re, text):
        toks = token_cache.get(key)
        if toks is None:
            toks = set(word_re.findall(text))
            token_cache[key] = toks
        return toks

    for locale, (raw_rule, folded_rule) in table.items():
        if locale == 'ru':
            if not has_cyrillic:
                continue
            tokens = None if has_dotless_i else get_tokens('ru_fold', _CYRILLIC_WORD_RE, folded_view)
            raw_tokens = None
        elif locale == 'ko':
            if not has_hangul:
                continue
            tokens = raw_tokens = None
        elif locale == 'ja':
            if not has_cjk_kana:
                continue
            tokens = raw_tokens = None
        else:
            if not has_latin:
                continue
            if has_dotless_i:
                tokens = raw_tokens = None
            else:
                tokens = get_tokens('lat_fold', _LATIN_WORD_RE, folded_view)
                raw_tokens = (
                    tokens if raw_view is folded_view or raw_view == folded_view
                    else get_tokens('lat_raw', _LATIN_WORD_RE, raw_view)
                )
        if _matches_rule(raw_rule, raw_view, raw_tokens, has_dotless_i):
            return True
        if _matches_rule(folded_rule, folded_view, tokens, has_dotless_i):
            return True
    return False


def _matches_religion(clause, folded, is_ascii, has_latin, has_cjk_kana, token_cache):
    if not is_ascii and _SPECIAL_CI_RE.search(clause) is not None:
        return _RELIGION.search(clause) is not None
    if has_latin:
        tokens = token_cache.get('lat_fold') if is_ascii else None
        if tokens is None:
            tokens = set(_LATIN_WORD_RE.findall(folded))
            if is_ascii:
                token_cache['lat_fold'] = tokens
        if not _RELIGION_EN_WORDS.isdisjoint(tokens) or any(term in folded for term in _RELIGION_EN_SUBSTRINGS):
            if _RELIGION_LOWER.search(folded) is not None:
                return True
    if has_cjk_kana:
        return _RELIGION_LOWER.search(folded) is not None
    return False


def _clauses(text, counts):
    def mask(match):
        clause = match.group(0)
        folded = clause.lower()
        lead = clause[:len(clause) - len(clause.lstrip())]
        is_ascii = clause.isascii()
        views = (folded, folded) if is_ascii else _normalize_sensitive_text(clause)
        spaced_views = _normalize_sensitive_text(clause.replace('\u2026', ' ')) if (not is_ascii and '\u2026' in clause) else None
        flags = _script_flags(views[0])
        spaced_flags = _script_flags(spaced_views[0]) if spaced_views is not None else None
        token_cache = {}
        spaced_cache = {} if spaced_views is not None else None
        if (any(term in folded for term in HEALTH_TERMS)
                or _matches_i18n(_I18N_HEALTH_RULES, views, flags, token_cache)
                or (spaced_views is not None and _matches_i18n(_I18N_HEALTH_RULES, spaced_views, spaced_flags, spaced_cache))):
            counts.add('health')
            return lead + '[health]'
        has_cjk_kana = False if is_ascii else _HAS_CJK_OR_KANA_RE.search(clause) is not None
        if (_matches_religion(clause, folded, is_ascii, flags[0], has_cjk_kana, token_cache)
                or _matches_i18n(_I18N_RELIGION_RULES, views, flags, token_cache)
                or (spaced_views is not None and _matches_i18n(_I18N_RELIGION_RULES, spaced_views, spaced_flags, spaced_cache))):
            counts.add('religion')
            return lead + '[religion]'
        return clause
    return _CLAUSE.sub(mask, text)


def redact_text(text, counts=None):
    """De-identify one string. `counts` (a Counts) collects how many of each kind were masked."""
    counts = Counts() if counts is None else counts
    text = text.replace('\x00', '')
    def sub(pattern, label, value):
        def replace(match):
            counts.add(label)
            return f'[{label}]'
        return pattern.sub(replace, value)
    if 'sk-' in text or 'Bearer' in text or 'eyJ' in text:
        text = sub(_SECRET, 'secret', text)
    if '@' in text:
        text = sub(_EMAIL, 'email', text)
    def labelled(match):
        counts.add('id')
        return match.group(1) + match.group(2) + '[id]'
    text = _LABELLED_ID.sub(labelled, text)
    if _HAS_DIGIT_RE.search(text) is not None:
        text = sub(_RESIDENT_ID, 'id', text)
        text = sub(_PASSPORT, 'id', text)
        if '.' in text and ',' in text:
            text = _COORDINATE_PAIR.sub(lambda m: _pair(m, counts), text)
        text = _DIGITS.sub(lambda m: _digits(m, counts), text)
    return _clauses(text, counts)


def _folded(key):
    """phoneNumber, Phone-Number and phone_number all -> phone_number."""
    if not isinstance(key, str):
        return key
    return re.sub(r'(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])', '_', key[:64]).lower().replace('-', '_').replace(' ', '_')


def _number(value):
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        parsed = float(value)
        return parsed if math.isfinite(parsed) else None
    if isinstance(value, str) and len(value) <= 24:
        try:
            parsed = float(value)
        except ValueError:
            return None
        return parsed if math.isfinite(parsed) else None
    return None


def redact_value(value, counts=None):
    """De-identify a JSON value (dict/list/str/number/bool/None); returns a new value."""
    counts = Counts() if counts is None else counts
    if isinstance(value, str):
        return redact_text(value, counts)
    if isinstance(value, list):
        return [redact_value(item, counts) for item in value]
    if isinstance(value, dict):
        check = value.get('key')
        if isinstance(check, str) and check in _CONSTRAINT_CHECKS and value.get('codes'):
            counts.add('health')
            return dict(key='[health]', passed=False, codes=['[health]'])
        out = {}
        for key, item in value.items():
            if isinstance(key, str):
                key = key.replace('\x00', '')
            folded = _folded(key)
            label = _KEY_CLASS.get(folded)
            if label is not None and item not in (None, '', [], {}):
                counts.add(label)
                out[key] = f'[{label}]'
            elif folded in _COORDINATE_KEYS and _number(item) is not None:
                counts.add('coordinate')
                rounded = _round(_number(item))
                out[key] = f'{rounded:.2f}' if isinstance(item, str) else rounded
            elif (folded in _POSITION_KEYS and isinstance(item, list) and len(item) == 2
                    and all(_number(v) is not None for v in item)):
                counts.add('coordinate')
                out[key] = [f'{_round(_number(v)):.2f}' if isinstance(v, str) else _round(_number(v)) for v in item]
            else:
                out[key] = redact_value(item, counts)
        return out
    return value


def redact_bytes(raw, counts=None):
    """Bytes as sent (JSON when they parse, else UTF-8 text) -> de-identified JSON value."""
    counts = Counts() if counts is None else counts
    text = raw.decode('utf-8', errors='replace') if isinstance(raw, (bytes, bytearray)) else raw
    try:
        value = json.loads(text)
    except ValueError:
        return redact_text(text, counts)
    return redact_value(value, counts)
