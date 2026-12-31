"""Zero-dependency, fail-closed multilingual lexicon, morphology, T2S, and Pinyin phonetic engine.

Backs `cj_api.domain_knowledge` and `cj_api.domain_kb_grounding` for 8+ language China travel
retrieval (`en`, `zh`, `zh-Hant`, `ko`, `ru`, `ja`, `de`, `fr`, `es`) without external packages,
network calls, paid APIs, or ReDoS-prone regexes.

Loaded locally from two immutable JSON packs packaged inside `backend/cj_api/data/`:
  - `china_travel_8lang_synonyms.v1.json` (#KB68: 100 cities, 72 venues, 332 concepts, morphology)
  - `china_travel_8lang_supplement.v1.json` (Unicode T2S + Shinjitai, HK/TW regional terms,
    408 official Mandarin Pinyin -> NIKL Korean / Palladius Russian syllables, 96 extra cities &
    provinces, 7-lang stopwords, and crisp 1-to-1 travel bilingual glossary)
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
import json
from pathlib import Path
import re
import sys
import threading
from types import MappingProxyType
from typing import Any, Callable, Mapping
import unicodedata

DATA_DIR = Path(__file__).resolve().parent / 'data'
PRIMARY_LEXICON_PATH = DATA_DIR / 'china_travel_8lang_synonyms.v1.json'
SUPPLEMENT_LEXICON_PATH = DATA_DIR / 'china_travel_8lang_supplement.v1.json'

FOREIGN_LANGS: tuple[str, ...] = ('ko', 'ru', 'ja', 'de', 'fr', 'es')
MAX_FOREIGN_QUERY_CHARS = 512
MAX_FOREIGN_TOKENS = 64
MAX_GERMAN_DECOMPOUND_LEN = 64

_ASCII_TOKEN_RE = re.compile(r'[a-z0-9]+')
_CJK_RUN_RE = re.compile(r'[\u4e00-\u9fff]+')
_HANGUL_RE = re.compile(r'[\uac00-\ud7a3]')
_CYRILLIC_RE = re.compile(r'[\u0400-\u04ff]')
_KANA_RE = re.compile(r'[\u3040-\u30ff]')
_KATAKANA_RUN_RE = re.compile(r'[\u30a1-\u30f6ー]+')
_LATIN_WORD_RE = re.compile(r'[a-zäöüßéèêëàâùûîïôçñáíóú]+')
_FR_ELISION_HINT_RE = re.compile(r"\b(?:j|l|d|qu|n|s|c)['’]")
_MULTI_SPACE_RE = re.compile(r'\s+')
# Unified token/phrase delimiter: splits on whitespace, hyphens, apostrophes, and punctuation so
# hyphenated/apostrophe phrases (e.g. 'такс-фри', 'hong-kong', 'terrakotta-armee', "porte d'embarquement")
# and French elisions ("l'aéroport") share one exact canonical token boundary at build and query time.
_SPLIT_FOREIGN_RE = re.compile(r"[\s\-_,.;:!?¿¡()\[\]\"'«»„“”/|+~·—–]+")

# High-frequency Chinese functional bigrams that add noise and latency without topical signal.
ZH_STOP_BIGRAMS: frozenset[str] = frozenset((
    '我们', '你们', '他们', '自己', '一个', '两个', '什么', '怎么', '怎样', '如何', '可以', '能够',
    '能不能', '有没有', '是不是', '要不要', '好不好', '行不行', '如果', '还是', '或者', '但是',
    '不过', '因为', '所以', '而且', '然后', '已经', '现在', '目前', '这里', '那里', '这个', '那个',
    '这些', '那些', '没有', '不是', '不能', '不会', '不用', '不要', '需要', '应该', '想要', '准备',
    '打算', '请问', '一下', '知道', '的话', '时候', '地方', '问题', '情况', '比较', '非常', '直接',
    '一般', '通常', '其实', '确实', '可能', '大概', '左右', '以后', '之后', '之前', '以前', '里面',
    '外面', '旁边', '附近', '大家', '别人', '朋友', '家人', '工作人员', '工作', '人员',
))

# High-signal domain numbers that should retain full weight inside foreign queries.
_DOMAIN_NUMERIC_CODES: frozenset[str] = frozenset((
    '240', '12306', '120', '110', '119', '122', '183', '200', '144', '1039',
    '12308', '12367', '220', '72', '81', '108', '65', '15', '16', '24', '30', '60', '360',
))
_CALENDAR_YEAR_TOKENS: frozenset[str] = frozenset(('2024', '2025', '2026', '2027', '2028'))

# Language-detection markers for pure-Latin scripts (calibrated so English + loanwords like "café" stay 'en').
_DE_MARKERS: frozenset[str] = frozenset((
    'ich', 'wir', 'mein', 'meine', 'meinem', 'meinen', 'ein', 'eine', 'einem', 'einen', 'einer',
    'der', 'die', 'das', 'den', 'dem', 'des', 'mit', 'für', 'nicht', 'und', 'oder', 'ist', 'sind',
    'habe', 'kann', 'möchte', 'muss', 'bei', 'vom', 'zum', 'zur', 'nach', 'auf', 'auch', 'noch',
    'aber', 'wenn', 'bitte', 'gibt', 'schon', 'wofür', 'reicht', 'fahre', 'kühlt',
))
_FR_MARKERS: frozenset[str] = frozenset((
    'je', 'nous', 'vous', 'mon', 'ma', 'mes', 'une', 'des', 'les', 'aux', 'est', 'sont', 'suis',
    'avons', 'pour', 'avec', 'dans', 'sur', 'chez', 'mais', 'pas', 'plus', 'aussi', 'où', 'quand',
    'comment', 'pourquoi', 'quel', 'quelle', 'puis', 'peux', 'voudrais', 'dois', 'faut', 'déjà',
    'très', 'sans', 'entre', 'vers', 'après', 'avant', 'cette', 'notre', 'pourtant',
))
_ES_MARKERS: frozenset[str] = frozenset((
    'yo', 'nosotros', 'mi', 'mis', 'una', 'unos', 'unas', 'los', 'las', 'del', 'estoy', 'tengo',
    'quiero', 'puedo', 'debo', 'hay', 'para', 'por', 'con', 'sin', 'sobre', 'entre', 'desde',
    'hasta', 'pero', 'también', 'solo', 'sólo', 'muy', 'más', 'qué', 'cómo', 'dónde', 'cuándo',
    'cuál', 'porque', 'aquí', 'voy', 'vamos', 'necesito', 'sirve', 'esta', 'este', 'eso', 'cuando',
))

# Homograph disambiguation guards (prevents false triggers like Korean '지난'->jinan, '무한'->wuhan,
# '호주'->huzhou, '구강'->jiujiang, Russian 'дали'->dali, 'сред'->wednesday, 'остр'->island, German 'fahre'->fähre).
_BLOCKED_SURFACES: Mapping[str, frozenset[str]] = MappingProxyType({
    'ko': frozenset((
        '다리', '소주', '지난', '차',
        '무한', '구강', '호주', '저장', '오진', '유방', '개봉', '대리',
        '신장', '서장', '진화', '금화', '건수', '회화', '이리',
    )),
    'ru': frozenset(('час', 'часы', 'часов', 'дали', 'среди', 'сред', 'остр')),
    'de': frozenset(('fahre', 'fahren', 'uhr', 'uhrzeit', 'alt', 'bar', 'art', 'tag', 'ort', 'rot', 'gut', 'tor')),
    'fr': frozenset(('est', 'son', 'par', 'pas', 'car', 'air', 'bar', 'art', 'mer', 'vue', 'van', 'lac', 'ile')),
    'es': frozenset((
        'sin', 'son', 'con', 'por', 'sol', 'mar', 'bar', 'par', 'pan', 'paz', 'luz', 'red', 'sur',
        'dos', 'mes', 'dia', 'una', 'las', 'los', 'del',
    )),
    'ja': frozenset((
        '車', '線', '店', '円', '日', '月', '年', '人', '前', '後', '上', '下', '中', '大', '小',
        '新', '高', '本', '方', '所', '場', '館', '園', '門', '口', '号', '番',
    )),
})

# Specific airline/hospital/airport/brand tokens stripped from generic #KB68 policy concepts so
# generic words (e.g. 'airline', 'hospital', 'coffee', 'hotel') never leak unrelated brand names.
_POLICY_SPECIFIC_NOISE: frozenset[str] = frozenset((
    '9c', 'ho', 'mf', 'cz', 'mu', 'ca', 'hu', 'ruijin', 'pumch', 'huashan', 'pvg', 'pek', 'pkx', 'can',
    'sha', 'szx', 'tfu', 'ctu', 'xmn', 'kmg', 'hkg', 'shanghai', 'beijing', 'guangzhou', 'shenzhen',
    'website', 'app', 'college', 'dept', '200', '3c', '100wh',
    'heytea', 'luckin', 'starbucks', 'aloft', 'moxy', 'sheraton', 'marriott', 'hilton', 'hyatt',
))

# Korean compound head suffixes (2-pass stripping: e.g. '관인공항역' -> '관인' + 'airport' + 'station').
# Single-char geographic suffixes ('호', '산', '섬', '역', '대', '문', '궁', '탑', '강', '선', '로')
# are kept conservative and exclude ambiguous '사' (which collides with '카드사' card issuer).
_KO_HEAD_SUFFIX_MAP: Mapping[str, tuple[str, ...]] = MappingProxyType({
    '국제공항': ('international', 'airport'),
    '공항역': ('airport', 'station'),
    '공항': ('airport',),
    '고속철도역': ('hsr', 'station'),
    '기차역': ('train', 'station'),
    '지하철역': ('metro', 'station'),
    '서역': ('west', 'station'),
    '동역': ('east', 'station'),
    '남역': ('south', 'station'),
    '북역': ('north', 'station'),
    '역': ('station',),
    '항공': ('airlines',),
    '박물원': ('museum',),
    '박물관': ('museum',),
    '미술관': ('art', 'museum'),
    '과학관': ('science', 'museum'),
    '풍경구': ('scenic', 'area'),
    '수리시설': ('irrigation',),
    '세탁실': ('laundry',),
    '보관소': ('storage',),
    '보관함': ('locker',),
    '안내소': ('service', 'desk'),
    '매표소': ('ticket', 'window'),
    '대사관': ('embassy',),
    '영사관': ('consulate',),
    '파출소': ('police',),
    '경찰서': ('police',),
    '병원': ('hospital',),
    '약국': ('pharmacy',),
    '식당': ('restaurant',),
    '호텔': ('hotel',),
    '시장': ('market',),
    '정원': ('garden',),
    '공원': ('park',),
    '광장': ('square',),
    '부두': ('pier',),
    '항구': ('port',),
    '터미널': ('terminal',),
    '출구': ('exit',),
    '입구': ('entrance',),
    '게이트': ('gate',),
    '카드': ('card',),
    '비자': ('visa',),
    '여권': ('passport',),
    '티켓': ('ticket',),
    '입장권': ('ticket',),
    '버스': ('bus',),
    '택시': ('taxi',),
    '열차': ('train',),
    '기차': ('train',),
    '지하철': ('metro',),
    '셔틀': ('shuttle',),
    '페리': ('ferry',),
    '케이블카': ('cable', 'car'),
    '알레르기': ('allergy',),
    '면세점': ('duty', 'free'),
    '호수': ('lake',),
    '호': ('lake',),
    '산': ('mountain',),
    '섬': ('island',),
    '대학': ('university',),
    '대': ('university',),
    '문': ('gate',),
    '궁': ('palace',),
    '탑': ('tower',),
    '강': ('river',),
    '선': ('line',),
    '로': ('road',),
})
_KO_COMPOUND_SUFFIXES: tuple[str, ...] = tuple(sorted(_KO_HEAD_SUFFIX_MAP.keys(), key=lambda x: -len(x)))

# Extra Korean polite verb/predicate endings complementing #KB68's postposition table.
_KO_EXTRA_ENDINGS: tuple[str, ...] = (
    '했어요', '해요', '합니다', '하는', '하고', '하면', '해서', '해도', '해야', '할게요', '할까요',
    '었어요', '았어요', '였어요', '어요', '아요', '여요', '습니다', '세요', '으세요', '려고요', '려고',
    '이에요', '예요', '이었어요', '인가요', '인지요', '인지', '가요', '나요', '는데요', '는데',
    '지만', '거나', '으면', '다면', '에서요', '으로요', '인데요', '라는데', '라고', '라며', '인데',
    '에는', '에도', '에다가', '들이', '들을', '들의', '들에', '들로', '들은', '들도', '들',
    '만요', '부터요', '까지요',
)

# Common English/international brand words excluded from Pinyin syllable decomposition.
_COMMON_NON_PINYIN_ENGLISH: frozenset[str] = frozenset((
    'china', 'hotel', 'train', 'metro', 'ticket', 'card', 'bank', 'cash', 'free', 'open', 'gate',
    'line', 'time', 'area', 'park', 'city', 'food', 'menu', 'room', 'trip', 'tour', 'pass', 'port',
    'bus', 'taxi', 'ferry', 'shop', 'mall', 'plan', 'data', 'call', 'text', 'mail', 'visa', 'name',
    'date', 'year', 'hour', 'days', 'week', 'late', 'near', 'east', 'west', 'main', 'high', 'long',
    'full', 'real', 'only', 'same', 'good', 'best', 'more', 'most', 'less', 'also', 'home', 'back',
    'down', 'over', 'into', 'from', 'with', 'that', 'this', 'your', 'they', 'have', 'will', 'need',
    'want', 'take', 'make', 'give', 'find', 'keep', 'hold', 'wait', 'walk', 'ride', 'stay', 'paid',
    'cost', 'fees', 'rate', 'fare', 'sale', 'gift', 'baby', 'kids', 'milk', 'meat', 'beef', 'pork',
    'fish', 'soup', 'rice', 'cake', 'wine', 'beer', 'cold', 'warm', 'rain', 'snow', 'wind', 'hand',
    'foot', 'head', 'face', 'body', 'care', 'help', 'safe', 'risk', 'rule', 'laws', 'form', 'sign',
    'copy', 'list', 'note', 'page', 'site', 'link', 'wifi', 'esim', 'code', 'scan', 'apps', 'chat',
    'send', 'post', 'drop', 'pick', 'pack', 'bags', 'lock', 'keys', 'door', 'exit', 'lift', 'ramp',
    'seat', 'beds', 'crib', 'bath', 'wash', 'soap', 'heat', 'cool', 'plug', 'volt', 'band', 'show',
    'film', 'arts', 'play', 'live', 'jazz', 'club', 'bars', 'cafe', 'teas', 'dish', 'bowl', 'nuts',
    'eggs', 'oats', 'soya', 'tofu', 'halal', 'vegan', 'diet', 'cure', 'drug', 'pill', 'pain', 'sick',
    'doctor', 'nurse', 'clinic', 'check', 'asian', 'local', 'extra', 'quiet', 'human', 'child',
    'adult', 'older', 'minor', 'guide', 'staff', 'guest', 'owner', 'agent', 'group', 'class',
    'level', 'order', 'point', 'place', 'space', 'state', 'house', 'tower', 'court', 'plaza',
    'world', 'grand', 'royal', 'crown', 'pearl', 'green', 'white', 'black', 'brown', 'golden',
    'silver', 'stone', 'water', 'river', 'ocean', 'beach', 'mount', 'hills', 'north', 'south',
    'inner', 'outer', 'upper', 'lower', 'front', 'enter', 'leave', 'start', 'begin', 'close',
    'until', 'after', 'since', 'while', 'where', 'which', 'whose', 'every', 'other', 'first',
    'third', 'three', 'seven', 'eight', 'money', 'price', 'value', 'total', 'limit', 'range',
    'scale', 'ratio', 'share', 'split', 'count', 'match', 'valid', 'wrong', 'false', 'error',
    'issue', 'fault', 'delay', 'queue', 'crowd', 'alert', 'proof', 'claim', 'print', 'paper',
    'stamp', 'label', 'badge', 'token', 'phone', 'voice', 'video', 'photo', 'image', 'audio',
    'radio', 'media', 'press', 'power', 'light', 'sound', 'speed', 'track', 'route', 'rails',
    'coach', 'plane', 'ships', 'boats', 'drive', 'motor', 'wheel', 'chair', 'table', 'bench',
    'floor', 'rooms', 'suite', 'lobby', 'store', 'stand', 'booth', 'kiosk', 'cabin', 'berth',
    'lounge', 'entry', 'lanes', 'gates', 'stops', 'zones', 'wards', 'towns', 'lands', 'parks',
    'lakes', 'caves', 'peaks', 'paths', 'canal', 'basin', 'delta', 'gorge', 'falls', 'woods',
    'trees', 'flora', 'panda', 'bears', 'tigers', 'birds', 'ducks', 'horse', 'camel', 'sheep',
    'geese', 'crabs', 'clams', 'squid', 'chili', 'spice', 'curry', 'broth', 'stock', 'sauce',
    'sugar', 'honey', 'cream', 'flour', 'wheat', 'yeast', 'grain', 'beans', 'seeds', 'herbs',
    'fruit', 'mango', 'apple', 'peach', 'lemon', 'melon', 'grape', 'berry', 'olive', 'onion',
    'chive', 'leeks', 'lotus', 'mochi', 'sushi', 'ramen', 'pizza', 'pasta', 'bread', 'toast',
    'salad', 'steak', 'roast', 'grill', 'fried', 'baked', 'sweet', 'salty', 'spicy', 'fresh',
    'clean', 'clear', 'smart', 'quick', 'short', 'small', 'large', 'heavy', 'thick', 'broad',
    'round', 'empty', 'whole', 'alone', 'apart', 'ready', 'bound', 'fixed', 'mixed', 'solid',
    'spare', 'daily', 'early', 'night', 'lunch', 'diner', 'feast', 'snack', 'drink', 'juice',
    'cocoa', 'latte', 'mocha', 'hong', 'kong', 'macau', 'macao', 'korea', 'japan', 'india',
    'spain', 'italy', 'swiss', 'dutch', 'irish', 'welsh', 'malay', 'saudi', 'qatar', 'dubai',
    'paris', 'milan', 'tokyo', 'seoul', 'busan', 'hanoi', 'delhi', 'perth', 'miami', 'texas',
    'hilton', 'hyatt', 'indigo', 'sheraton', 'marriott', 'westin', 'renaissance', 'holiday',
    'pullman', 'sofitel', 'novotel', 'radisson', 'shangri', 'mandarin', 'oriental', 'peninsula',
    'fairmont', 'kempinski', 'waldorf', 'conrad', 'regent', 'banyan', 'alila', 'aman', 'capella',
    'edition', 'hampton', 'courtyard', 'fairfield', 'moxy', 'aloft', 'element', 'tribute',
    'autograph', 'accor', 'wyndham', 'ramada', 'howard', 'johnson', 'mercure', 'ibis', 'langham',
    'cordis', 'marco', 'polo', 'nikko', 'okura', 'world', 'rosewood', 'ritz', 'carlton', 'regis',
    'four', 'seasons', 'andaz', 'centric', 'huawei', 'xiaomi', 'lenovo', 'samsung', 'google',
    'pixel', 'iphone', 'android', 'windows', 'airalo', 'holafly', 'ubigi', 'nomad', 'wise',
    'revolut', 'stripe', 'paypal', 'alipay', 'wechat', 'weixin', 'unionpay', 'mastercard', 'amex',
    'discover', 'diners', 'icbc', 'hsbc', 'citibank', 'meituan', 'dianping', 'eleme', 'didi',
    'amap', 'gaode', 'baidu', 'ctrip', 'klook', 'fliggy', 'taobao', 'tmall', 'pinduoduo', 'douyin',
    'xiaohongshu', 'rednote', 'bilibili', 'weibo', 'zhihu', 'fedex', 'cainiao', 'turbojet',
    'cotai', 'skypier', 'chimelong', 'disney', 'disneyland', 'universal', 'legoland', 'starbucks',
    'luckin', 'mcdonalds', 'subway', 'minute', 'maid', 'coca', 'cola', 'pepsi', 'nestle', 'danone',
    'rimowa', 'nikon', 'sony', 'playstation', 'bagel', 'avocado', 'wetland', 'ringha', 'central',
    'barra', 'lanyard', 'sunflower', 'sensory', 'corner',
))

# Standard Cyrillic -> Latin table (BGN/PCGN) for international loanword recovery.
_CYR_TO_LAT: Mapping[str, str] = MappingProxyType({
    'а': 'a', 'б': 'b', 'в': 'v', 'г': 'g', 'д': 'd', 'е': 'e', 'ж': 'zh', 'з': 'z', 'и': 'i',
    'й': 'y', 'к': 'k', 'л': 'l', 'м': 'm', 'н': 'n', 'о': 'o', 'п': 'p', 'р': 'r', 'с': 's',
    'т': 't', 'у': 'u', 'ф': 'f', 'х': 'h', 'ц': 'ts', 'ч': 'ch', 'ш': 'sh', 'щ': 'shch',
    'ъ': '', 'ы': 'y', 'ь': '', 'э': 'e', 'ю': 'yu', 'я': 'ya',
})

# Standard Hangul -> Revised Romanization tables (for exact English loanword recovery).
_KO_CHO_ROM: tuple[str, ...] = (
    'g', 'kk', 'n', 'd', 'tt', 'r', 'm', 'b', 'pp', 's', 'ss', '', 'j', 'jj', 'ch', 'k', 't', 'p', 'h',
)
_KO_JUNG_ROM: tuple[str, ...] = (
    'a', 'ae', 'ya', 'yae', 'eo', 'e', 'yeo', 'ye', 'o', 'wa', 'wae', 'oe', 'yo', 'u', 'wo', 'we',
    'wi', 'yu', 'eu', 'ui', 'i',
)
_KO_JONG_ROM: tuple[str, ...] = (
    '', 'k', 'k', 'k', 'n', 'n', 'n', 't', 'l', 'l', 'l', 'l', 'l', 'l', 'l', 'l', 'm', 'p', 'p',
    't', 't', 'ng', 't', 't', 'k', 't', 'p', 't',
)

# Standard Japanese Katakana -> Romaji table (for exact brand/loanword recovery).
_KATA_MAP: Mapping[str, str] = MappingProxyType({
    'キャ': 'kya', 'キュ': 'kyu', 'キョ': 'kyo', 'シャ': 'sha', 'シュ': 'shu', 'ショ': 'sho',
    'チャ': 'cha', 'チュ': 'chu', 'チョ': 'cho', 'ニャ': 'nya', 'ニュ': 'nyu', 'ニョ': 'nyo',
    'ヒャ': 'hya', 'ヒュ': 'hyu', 'ヒョ': 'hyo', 'ミャ': 'mya', 'ミュ': 'myu', 'ミョ': 'myo',
    'リャ': 'rya', 'リュ': 'ryu', 'リョ': 'ryo', 'ギャ': 'gya', 'ギュ': 'gyu', 'ギョ': 'gyo',
    'ジャ': 'ja', 'ジュ': 'ju', 'ジョ': 'jo', 'ビャ': 'bya', 'ビュ': 'byu', 'ビョ': 'byo',
    'ピャ': 'pya', 'ピュ': 'pyu', 'ピョ': 'pyo', 'ティ': 'ti', 'ディ': 'di', 'ファ': 'fa',
    'フィ': 'fi', 'フェ': 'fe', 'フォ': 'fo', 'ウィ': 'wi', 'ウェ': 'we', 'ウォ': 'wo',
    'ヴァ': 'va', 'ヴィ': 'vi', 'ヴェ': 've', 'ヴォ': 'vo', 'チェ': 'che', 'シェ': 'she',
    'ジェ': 'je', 'ツァ': 'tsa', 'デュ': 'du', 'トゥ': 'tu',
    'ア': 'a', 'イ': 'i', 'ウ': 'u', 'エ': 'e', 'オ': 'o', 'カ': 'ka', 'キ': 'ki', 'ク': 'ku',
    'ケ': 'ke', 'コ': 'ko', 'サ': 'sa', 'シ': 'shi', 'ス': 'su', 'セ': 'se', 'ソ': 'so',
    'タ': 'ta', 'チ': 'chi', 'ツ': 'tsu', 'テ': 'te', 'ト': 'to', 'ナ': 'na', 'ニ': 'ni',
    'ヌ': 'nu', 'ネ': 'ne', 'ノ': 'no', 'ハ': 'ha', 'ヒ': 'hi', 'フ': 'fu', 'ヘ': 'he',
    'ホ': 'ho', 'マ': 'ma', 'ミ': 'mi', 'ム': 'mu', 'メ': 'me', 'モ': 'mo', 'ヤ': 'ya',
    'ユ': 'yu', 'ヨ': 'yo', 'ラ': 'ra', 'リ': 'ri', 'ル': 'ru', 'レ': 're', 'ロ': 'ro',
    'ワ': 'wa', 'ヲ': 'o', 'ン': 'n', 'ガ': 'ga', 'ギ': 'gi', 'グ': 'gu', 'ゲ': 'ge',
    'ゴ': 'go', 'ザ': 'za', 'ジ': 'ji', 'ズ': 'zu', 'ゼ': 'ze', 'ゾ': 'zo', 'ダ': 'da',
    'ヂ': 'ji', 'ヅ': 'zu', 'デ': 'de', 'ド': 'do', 'バ': 'ba', 'ビ': 'bi', 'ブ': 'bu',
    'ベ': 'be', 'ボ': 'bo', 'パ': 'pa', 'ピ': 'pi', 'プ': 'pu', 'ペ': 'pe', 'ポ': 'po',
    'ァ': 'a', 'ィ': 'i', 'ゥ': 'u', 'ェ': 'e', 'ォ': 'o', 'ッ': '', 'ー': '',
})


LexPayload = tuple[tuple[str, ...], tuple[str, ...], str | None]


@dataclass(frozen=True)
class MultilingualLexicon:
    """Deeply frozen runtime multilingual lexicon and morphology bundle."""

    t2s_trans: Mapping[int, int | str | None]
    zh_hant_regional: tuple[tuple[str, str], ...]
    pinyin_syllables: Mapping[str, tuple[str, str]]
    stop_en: frozenset[str]
    stop_by_lang: Mapping[str, frozenset[str]]
    ko_particles: tuple[str, ...]
    ru_suffixes: tuple[str, ...]
    ru_invariant_cities: Mapping[str, str]
    exact_map: Mapping[str, Mapping[str, LexPayload]]
    phrase_by_first: Mapping[str, Mapping[str, tuple[tuple[str, LexPayload], ...]]]
    ru_stem_map: Mapping[str, LexPayload]
    ja_max_len: int
    ko_max_len: int


@dataclass(frozen=True)
class ForeignQueryExpansion:
    """Bounded weighted query terms + detected city slugs produced for a non-en/zh query."""

    lang: str
    en_terms: tuple[tuple[str, float], ...]
    zh_terms: tuple[tuple[str, float], ...]
    detected_cities: tuple[str, ...]


def _strict_load_json(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise ValueError(f'missing_multilingual_lexicon:{path}')
    raw = path.read_text(encoding='utf-8')

    def _no_dup(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        out: dict[str, Any] = {}
        for k, v in pairs:
            if k in out:
                raise ValueError(f'duplicate_json_key:{path.name}:{k!r}')
            out[k] = v
        return out

    doc = json.loads(raw, object_pairs_hook=_no_dup)
    if not isinstance(doc, dict):
        raise ValueError(f'invalid_multilingual_lexicon_root:{path.name}')
    return doc


def norm_surface(text: str) -> str:
    """Unicode NFC + casefold + Russian ё->е + smart-quote/space normalization."""
    s = unicodedata.normalize('NFC', text).casefold()
    s = s.replace('ё', 'е').replace('’', "'").replace('‘', "'").replace('ʼ', "'")
    return _MULTI_SPACE_RE.sub(' ', s).strip()


def fold_latin_accents(text: str) -> str:
    """NFKD diacritic stripping plus German ß->ss (used for French/Spanish fallback only)."""
    s = text.replace('ß', 'ss')
    return ''.join(ch for ch in unicodedata.normalize('NFKD', s) if not unicodedata.combining(ch))


def stem_english_token(tok: str) -> str:
    """Conservative inflectional English stemmer preserving short exact tokens (e.g. 'bus')."""
    n = len(tok)
    if n <= 4 or not tok.isalpha():
        return tok
    if tok.endswith('ies') and n >= 5:
        return tok[:-3] + 'y'
    if tok.endswith('ing') and n >= 6:
        base = tok[:-3]
        if len(base) >= 3 and base[-1] == base[-2] and base[-1] not in 'lsz':
            base = base[:-1]
        return base
    if tok.endswith('ied') and n >= 5:
        return tok[:-3] + 'y'
    if tok.endswith('ed') and n >= 5:
        base = tok[:-2]
        if len(base) >= 3 and base[-1] == base[-2] and base[-1] not in 'lsz':
            base = base[:-1]
        return base
    if tok.endswith('es') and n >= 5 and (tok[-3] in 'sxz' or tok[-4:-2] in ('ch', 'sh')):
        return tok[:-2]
    if tok.endswith('s') and not tok.endswith(('ss', 'us', 'is')):
        return tok[:-1]
    return tok


def _ru_candidate_stems(word: str, suffixes: tuple[str, ...]) -> list[str]:
    out = [word]
    for suf in suffixes:
        if word.endswith(suf) and len(word) - len(suf) >= 3:
            out.append(word[: -len(suf)])
            break
    return out


def _ru_phonetic_key(text: str) -> str:
    return text.replace('ъ', '').replace('ь', '').replace('ё', 'е')


def _cyr_to_latin(word: str) -> str:
    return ''.join(_CYR_TO_LAT.get(ch, ch) for ch in word)


def _hangul_to_roman(text: str) -> str:
    out: list[str] = []
    for ch in text:
        cp = ord(ch)
        if 0xAC00 <= cp <= 0xD7A3:
            c = cp - 0xAC00
            out.append(_KO_CHO_ROM[c // 588])
            out.append(_KO_JUNG_ROM[(c % 588) // 28])
            out.append(_KO_JONG_ROM[c % 28])
        else:
            out.append(ch)
    return ''.join(out)


def _kata_to_romaji(text: str) -> str:
    out: list[str] = []
    i = 0
    n = len(text)
    while i < n:
        if i + 1 < n and text[i : i + 2] in _KATA_MAP:
            out.append(_KATA_MAP[text[i : i + 2]])
            i += 2
        else:
            out.append(_KATA_MAP.get(text[i], ''))
            i += 1
    return ''.join(out)


_LEXICON_LOCK = threading.Lock()
_LEXICON_CACHE: MultilingualLexicon | None = None


def _normalize_phrase_tokens(ns: str) -> tuple[str, ...]:
    return tuple(t for t in _SPLIT_FOREIGN_RE.split(ns) if t)


def _build_multilingual_lexicon() -> MultilingualLexicon:
    """Load, validate, index, and deeply freeze the 8-language lexicon + supplement."""
    # Load supplement first, extract compact tables, and release full JSON before loading #KB68
    # so both raw JSON object trees are never resident in memory simultaneously.
    supp_doc = _strict_load_json(SUPPLEMENT_LEXICON_PATH)
    t2s_src = supp_doc['t2s_chars']['src']
    t2s_dst = supp_doc['t2s_chars']['dst']
    if len(t2s_src) != len(t2s_dst):
        raise ValueError('invalid_t2s_table_length_mismatch')
    t2s_trans = MappingProxyType(str.maketrans(t2s_src, t2s_dst))

    zh_hant_regional = tuple(
        sorted(supp_doc['zh_hant_regional_terms'].items(), key=lambda kv: -len(kv[0]))
    )
    pinyin_syllables = MappingProxyType({
        sys.intern(str(k)): (sys.intern(str(v[0])), sys.intern(str(v[1])))
        for k, v in supp_doc['pinyin_syllables'].items()
    })

    stop_by_lang_raw = {
        lg: frozenset(sys.intern(str(w)) for w in words)
        for lg, words in supp_doc['stopwords_by_lang'].items()
    }
    stop_en = stop_by_lang_raw['en']
    latin_stops = stop_en | stop_by_lang_raw['de'] | stop_by_lang_raw['fr'] | stop_by_lang_raw['es']
    extra_geo_list = supp_doc['extra_cities_and_provinces']
    bilingual_glossary_map = supp_doc['bilingual_glossary']
    del supp_doc

    lex_doc = _strict_load_json(PRIMARY_LEXICON_PATH)
    morph = lex_doc['morphology_stem_rules']
    ko_particles = tuple(sorted(
        set(morph['korean_ko']['postposition_particles_longest_first']) | set(_KO_EXTRA_ENDINGS),
        key=lambda x: -len(x),
    ))
    ru_suffixes = tuple(morph['russian_ru']['inflection_suffixes_longest_first'])
    blocked_ru = _BLOCKED_SURFACES['ru']
    ru_invariant_cities = MappingProxyType({
        norm_surface(str(k)): sys.intern(str(v))
        for k, v in morph['russian_ru']['invariant_city_stems'].items()
        if norm_surface(str(k)) not in blocked_ru
    })

    exact_map: dict[str, dict[str, LexPayload]] = {lg: {} for lg in FOREIGN_LANGS}
    phrase_map: dict[str, dict[str, LexPayload]] = {lg: {} for lg in FOREIGN_LANGS}
    ru_stem_map: dict[str, LexPayload] = {}
    payload_pool: dict[LexPayload, LexPayload] = {}

    def _make_payload(
        en_toks: tuple[str, ...],
        zh_toks: tuple[str, ...],
        city_slug: str | None = None,
    ) -> LexPayload:
        norm_en = tuple(sys.intern(t) for t in en_toks)
        norm_zh = tuple(sys.intern(t) for t in zh_toks)
        norm_slug = sys.intern(city_slug) if city_slug is not None else None
        key: LexPayload = (norm_en, norm_zh, norm_slug)
        return payload_pool.setdefault(key, key)

    def _register(
        lang: str,
        surface: str,
        payload: LexPayload,
        *,
        overwrite: bool = False,
    ) -> None:
        ns = norm_surface(surface)
        if not ns or len(ns) < 2:
            return
        blocked_lg = _BLOCKED_SURFACES.get(lang, ())
        if ns in blocked_lg:
            return
        if ns.isascii() and ns in latin_stops:
            return
        # Japanese uses longest-substring matching directly over exact_map['ja'] (no whitespace tokenization).
        if lang == 'ja':
            if overwrite or ns not in exact_map['ja']:
                exact_map['ja'][ns] = payload
            return
        toks = _normalize_phrase_tokens(ns)
        if not toks:
            return
        if len(toks) >= 2:
            phr_key = ' '.join(toks)
            if overwrite or phr_key not in phrase_map[lang]:
                phrase_map[lang][phr_key] = payload
            if lang in ('fr', 'es'):
                fl_phr = fold_latin_accents(phr_key)
                if fl_phr != phr_key and (overwrite or fl_phr not in phrase_map[lang]):
                    phrase_map[lang][fl_phr] = payload
        else:
            tok = toks[0]
            if len(tok) < 2 or tok in blocked_lg or (tok.isascii() and tok in latin_stops):
                return
            if overwrite or tok not in exact_map[lang]:
                exact_map[lang][tok] = payload
            if lang in ('fr', 'es'):
                fl = fold_latin_accents(tok)
                if fl != tok and len(fl) >= 4 and fl not in blocked_lg:
                    if overwrite or fl not in exact_map[lang]:
                        exact_map[lang][fl] = payload
            if lang == 'ru' and _CYRILLIC_RE.search(tok):
                for st in _ru_candidate_stems(tok, ru_suffixes)[1:]:
                    if len(st) >= 4 and st not in blocked_ru and (overwrite or st not in ru_stem_map):
                        ru_stem_map[st] = payload

    # Priority 1: #KB68 cities_100 (emit canonical EN only — avoids EN+ZH double-counting in BM25F!)
    for c in lex_doc['cities_100']:
        slug = str(c['domain_kb_slug'])
        en_t = tuple(_ASCII_TOKEN_RE.findall(str(c['canonical_query_en']).lower()))
        payload = _make_payload(en_t, (), slug)
        for lg in FOREIGN_LANGS:
            for alias in c[lg]:
                _register(lg, str(alias), payload, overwrite=True)
        for st in c.get('ru_stems', ()):
            ns = norm_surface(str(st))
            if len(ns) >= 3 and ns not in blocked_ru:
                ru_stem_map[ns] = payload

    # Priority 2: Supplement extra cities & provinces (incl. 43 R17 cities)
    for c in extra_geo_list:
        slug = str(c['slug'])
        en_t = tuple(_ASCII_TOKEN_RE.findall(str(c['en']).lower()))
        payload = _make_payload(en_t, (), slug)
        for lg in FOREIGN_LANGS:
            for alias in c.get(lg, ()):
                _register(lg, str(alias), payload, overwrite=False)
    del extra_geo_list

    # Priority 3: #KB68 top60_venues (concise top-3 EN tokens; keep 1 ZH token only if <2 EN tokens)
    for v in lex_doc['top60_venues']:
        slug = str(v['domain_kb_city_slug'])
        en_t = tuple(t.lower() for t in v['search_tokens_en'][:3] if t.lower() not in stop_en)
        zh_t = tuple(v['search_tokens_zh'][:1]) if len(en_t) < 2 else ()
        payload = _make_payload(en_t, zh_t, slug)
        for lg in FOREIGN_LANGS:
            for alias in v[lg]:
                _register(lg, str(alias), payload, overwrite=True)

    # Priority 4: Crisp 1-to-1 general travel bilingual glossary (highest semantic precision)
    for lg, gmap in bilingual_glossary_map.items():
        if lg not in exact_map:
            continue
        for surf, canon_en in gmap.items():
            en_t = tuple(_ASCII_TOKEN_RE.findall(str(canon_en).lower())[:3])
            if en_t:
                _register(lg, str(surf), _make_payload(en_t, (), None), overwrite=True)
    del bilingual_glossary_map

    # Priority 5: #KB68 policy_transport_payment_terms (filtered of brand/airport noise; never overwrites crisp 1-to-1)
    for pt in lex_doc['policy_transport_payment_terms']:
        raw_en = [
            t.lower()
            for t in pt.get('search_tokens_en', ())
            if t.lower() not in stop_en and len(t) >= 2 and t.lower() not in _POLICY_SPECIFIC_NOISE
        ]
        if not raw_en:
            raw_en = [
                t
                for t in _ASCII_TOKEN_RE.findall(str(pt.get('canonical_en', '')).lower())
                if t not in stop_en and len(t) >= 2 and t not in _POLICY_SPECIFIC_NOISE
            ]
        if not raw_en:
            continue
        en_multi = tuple(dict.fromkeys(raw_en))[:3]
        en_single = tuple(dict.fromkeys(raw_en))[:2]
        p_multi = _make_payload(en_multi, (), None)
        p_single = _make_payload(en_single, (), None)
        for lg in FOREIGN_LANGS:
            for alias in pt[lg]:
                ns = norm_surface(str(alias))
                if len(_normalize_phrase_tokens(ns)) >= 2:
                    _register(lg, str(alias), p_multi, overwrite=False)
                elif len(ns) >= 3:
                    _register(lg, str(alias), p_single, overwrite=False)
    del lex_doc, payload_pool

    # Build O(1) first-token phrase index per language and immediately free raw phrase_map
    phrase_by_first: dict[str, Mapping[str, tuple[tuple[str, LexPayload], ...]]] = {}
    for lg in FOREIGN_LANGS:
        buckets: dict[str, list[tuple[str, LexPayload]]] = defaultdict(list)
        for phr, payload in phrase_map[lg].items():
            first = phr.split(' ', 1)[0]
            if first:
                buckets[first].append((phr, payload))
        phrase_by_first[lg] = MappingProxyType({
            k: tuple(sorted(v, key=lambda item: -len(item[0])))
            for k, v in buckets.items()
        })
        phrase_map[lg].clear()
    del phrase_map

    ja_max_len = min(10, max((len(k) for k in exact_map['ja']), default=2))
    ko_max_len = min(
        10,
        max((len(k) for k in exact_map['ko'] if _HANGUL_RE.search(k)), default=2),
    )

    return MultilingualLexicon(
        t2s_trans=t2s_trans,
        zh_hant_regional=zh_hant_regional,
        pinyin_syllables=pinyin_syllables,
        stop_en=stop_en,
        stop_by_lang=MappingProxyType(stop_by_lang_raw),
        ko_particles=ko_particles,
        ru_suffixes=ru_suffixes,
        ru_invariant_cities=ru_invariant_cities,
        exact_map=MappingProxyType({lg: MappingProxyType(m) for lg, m in exact_map.items()}),
        phrase_by_first=MappingProxyType(phrase_by_first),
        ru_stem_map=MappingProxyType(ru_stem_map),
        ja_max_len=ja_max_len,
        ko_max_len=ko_max_len,
    )


def load_multilingual_lexicon() -> MultilingualLexicon:
    """Thread-safe double-checked loader for the deeply frozen 8-language lexicon."""
    global _LEXICON_CACHE
    cached = _LEXICON_CACHE
    if cached is not None:
        return cached
    with _LEXICON_LOCK:
        cached = _LEXICON_CACHE
        if cached is not None:
            return cached
        built = _build_multilingual_lexicon()
        _LEXICON_CACHE = built
        return built


def clear_multilingual_lexicon_cache() -> None:
    """Clear the frozen multilingual lexicon cache (useful in isolated tests)."""
    global _LEXICON_CACHE
    with _LEXICON_LOCK:
        _LEXICON_CACHE = None


def fold_traditional_to_simplified(text: str, lex: MultilingualLexicon | None = None) -> str:
    """Fold Traditional Chinese & Japanese Shinjitai characters to Simplified Chinese."""
    active = load_multilingual_lexicon() if lex is None else lex
    return text.translate(active.t2s_trans)


def detect_query_language(text: str, lex: MultilingualLexicon | None = None) -> str:
    """Fast O(L) zero-dependency script/language detector (`en`, `zh`, `zh-Hant`, `ko`, `ru`, `ja`, `de`, `fr`, `es`)."""
    text = unicodedata.normalize('NFC', text)
    if _HANGUL_RE.search(text):
        return 'ko'
    if _CYRILLIC_RE.search(text):
        return 'ru'
    if _KANA_RE.search(text):
        return 'ja'
    if _CJK_RUN_RE.search(text):
        active = load_multilingual_lexicon() if lex is None else lex
        if text.translate(active.t2s_trans) != text:
            return 'zh-Hant'
        return 'zh'
    low = text.casefold()
    if '¿' in text or '¡' in text or 'ñ' in low:
        return 'es'
    if 'ß' in text:
        return 'de'
    if 'œ' in low or 'ç' in low:
        return 'fr'
    words = _LATIN_WORD_RE.findall(low)
    de_c = sum(1 for w in words if w in _DE_MARKERS) + (2 if any(c in low for c in 'äöü') else 0)
    fr_c = sum(1 for w in words if w in _FR_MARKERS) + (1 if _FR_ELISION_HINT_RE.search(low) else 0)
    es_c = sum(1 for w in words if w in _ES_MARKERS) + (1 if any(c in low for c in 'áíóú') else 0)
    best_c, best_lg = max((de_c, 'de'), (fr_c, 'fr'), (es_c, 'es'))
    if best_c >= 2:
        return best_lg
    return 'en'


def _segment_pinyin(word: str, pinyin_syl: Mapping[str, tuple[str, str]], skip_words: frozenset[str]) -> list[str] | None:
    if len(word) < 4 or len(word) > 16 or not word.isalpha() or word in skip_words:
        return None
    n = len(word)
    dp: list[list[str] | None] = [None] * (n + 1)
    dp[0] = []
    for i in range(n):
        if dp[i] is None:
            continue
        for ln in range(min(6, n - i), 0, -1):
            sub = word[i : i + ln]
            if sub in pinyin_syl:
                cand = dp[i] + [sub]
                if dp[i + ln] is None or len(cand) < len(dp[i + ln]):
                    dp[i + ln] = cand
    res = dp[n]
    if res is not None and 2 <= len(res) <= 5:
        return res
    return None


def build_corpus_phonetic_tables(
    title_meta_vocab: frozenset[str],
    lex: MultilingualLexicon | None = None,
) -> tuple[Mapping[str, tuple[str, ...]], Mapping[str, tuple[str, ...]]]:
    """Derive corpus-driven Korean NIKL & Russian Palladius reverse maps from KB Pinyin tokens."""
    active = load_multilingual_lexicon() if lex is None else lex
    pinyin_syl = active.pinyin_syllables
    skip_words = _COMMON_NON_PINYIN_ENGLISH | active.stop_en
    ko_rev: dict[str, list[str]] = defaultdict(list)
    ru_rev: dict[str, list[str]] = defaultdict(list)

    blocked_ko = _BLOCKED_SURFACES['ko']
    blocked_ru = _BLOCKED_SURFACES['ru']
    for tok in sorted(title_meta_vocab):
        syls = _segment_pinyin(tok, pinyin_syl, skip_words)
        if not syls:
            continue
        ko_form = ''.join(pinyin_syl[s][0] for s in syls)
        ru_form = _ru_phonetic_key(''.join(pinyin_syl[s][1] for s in syls))
        if len(ko_form) >= 2 and ko_form not in blocked_ko and tok not in ko_rev[ko_form]:
            ko_rev[ko_form].append(tok)
        if len(ru_form) >= 4 and ru_form not in blocked_ru:
            if tok not in ru_rev[ru_form]:
                ru_rev[ru_form].append(tok)
            ru_st = ru_form.rstrip('аяиейоуыэю')
            if len(ru_st) >= 4 and ru_st not in blocked_ru and tok not in ru_rev[ru_st]:
                ru_rev[ru_st].append(tok)

    return (
        MappingProxyType({k: tuple(v) for k, v in ko_rev.items()}),
        MappingProxyType({k: tuple(v) for k, v in ru_rev.items()}),
    )


def _strip_korean_token(tok: str, lex: MultilingualLexicon) -> tuple[list[str], list[str]]:
    """2-pass longest postposition/verb stripping + 2-pass compound head splitting."""
    exact_ko = lex.exact_map['ko']
    stop_ko = lex.stop_by_lang['ko']
    cands = [tok]
    head_en: list[str] = []
    if tok in exact_ko or tok in stop_ko:
        return cands, head_en

    cur = tok
    for _ in range(2):
        stripped = False
        for p in lex.ko_particles:
            if cur.endswith(p) and len(cur) - len(p) >= 2:
                cur = cur[: -len(p)]
                cands.append(cur)
                stripped = True
                break
        if not stripped or cur in exact_ko:
            break

    base = cands[-1]
    for _ in range(2):
        if base in exact_ko or len(base) < 3:
            break
        split_done = False
        for suf in _KO_COMPOUND_SUFFIXES:
            if base.endswith(suf) and len(base) - len(suf) >= 2:
                prefix = base[: -len(suf)]
                cands.append(prefix)
                head_en.extend(_KO_HEAD_SUFFIX_MAP[suf])
                base = prefix
                split_done = True
                break
        if not split_done:
            break
    return cands, head_en


def _decompound_german(
    word: str,
    lex: MultilingualLexicon,
    kb_vocab_has: Callable[[str], bool],
) -> list[str]:
    """Bounded O(len) German compound noun decomposer (hard length cap prevents CPU abuse)."""
    if len(word) < 8 or len(word) > MAX_GERMAN_DECOMPOUND_LEN:
        return []
    de_map = lex.exact_map['de']
    stop_de = lex.stop_by_lang['de']
    for i in range(4, len(word) - 3):
        left = word[:i]
        right = word[i:]
        left_ok = (left in de_map) or (kb_vocab_has(left) and left not in stop_de)
        if not left_ok and len(left) >= 5 and left[-1] in 'sn' and left[:-1] in de_map:
            left = left[:-1]
            left_ok = True
        elif not left_ok and len(left) >= 6 and left.endswith(('en', 'es')) and left[:-2] in de_map:
            left = left[:-2]
            left_ok = True
        if not left_ok:
            continue
        if right in de_map or (kb_vocab_has(right) and right not in stop_de):
            return [left, right]
        for suf in ('en', 'er', 'es', 'n', 's', 'e'):
            if right.endswith(suf) and len(right) - len(suf) >= 4:
                rb = right[: -len(suf)]
                if rb in de_map or (kb_vocab_has(rb) and rb not in stop_de):
                    return [left, rb]
    return []


def expand_foreign_query(
    query: str,
    lang: str,
    *,
    kb_df_fn: Callable[[str], int],
    kb_title_meta_vocab: frozenset[str],
    city_keys: frozenset[str],
    pinyin_ko_rev: Mapping[str, tuple[str, ...]],
    pinyin_ru_rev: Mapping[str, tuple[str, ...]],
    normalize_ascii_fn: Callable[[str], str],
    lex: MultilingualLexicon | None = None,
) -> ForeignQueryExpansion:
    """Expand a foreign-language query (`ko/ru/ja/de/fr/es`) into weighted canonical KB terms."""
    active = load_multilingual_lexicon() if lex is None else lex
    # Defensive hard input ceiling (prevents O(L^2) CPU stall even when called directly).
    if len(query) > MAX_FOREIGN_QUERY_CHARS:
        query = query[:MAX_FOREIGN_QUERY_CHARS]
    q = norm_surface(query)
    stop_en = active.stop_en
    lang_stops = active.stop_by_lang.get(lang, frozenset())
    blocked_lg = _BLOCKED_SURFACES.get(lang, frozenset())

    en_weights: dict[str, float] = {}
    zh_weights: dict[str, float] = {}
    cities: list[str] = []

    def _add_en(tok: str, w: float) -> None:
        if not tok or tok in stop_en or (len(tok) < 2 and not tok.isdigit()):
            return
        if w > en_weights.get(tok, 0.0):
            en_weights[tok] = w

    def _add_zh(term: str, w: float) -> None:
        if len(term) < 2 or term in ZH_STOP_BIGRAMS:
            return
        if w > zh_weights.get(term, 0.0):
            zh_weights[term] = w

    def _absorb(payload: LexPayload, w: float) -> None:
        en_t, zh_t, cslug = payload
        for idx_t, t in enumerate(en_t):
            # Keep primary translation full weight; slight decay for secondary synonym to prevent inflation.
            _add_en(t, w if idx_t == 0 else w * 0.90)
        for z in zh_t:
            _add_zh(z, w)
        if cslug and cslug in city_keys and cslug not in cities:
            cities.append(cslug)

    def _vocab_has(tok: str) -> bool:
        return kb_df_fn(tok) > 0

    # 1. Preserve genuine raw English / proper noun / brand / code tokens in the query.
    seen_ascii: set[str] = set()
    for tok in _ASCII_TOKEN_RE.findall(normalize_ascii_fn(query)):
        if tok in seen_ascii or tok in stop_en or tok in lang_stops:
            continue
        seen_ascii.add(tok)
        if len(seen_ascii) > MAX_FOREIGN_TOKENS:
            break
        if len(tok) < 2 and not tok.isdigit():
            continue
        df = kb_df_fn(tok)
        st_df = df if df > 0 else kb_df_fn(stem_english_token(tok))
        if st_df <= 0:
            continue
        if tok.isdigit():
            if tok in _DOMAIN_NUMERIC_CODES:
                _add_en(tok, 0.90)
            elif tok in _CALENDAR_YEAR_TOKENS:
                _add_en(tok, 0.20)
            else:
                _add_en(tok, 0.30)
        elif 1 <= df <= 25:
            # Explicit rare brand/proper noun/code typed in Latin inside a foreign query (e.g. RIMOWA, CN23, IHG).
            _add_en(tok, 1.45)
        else:
            _add_en(tok, 1.20)

    # 2. Preserve & fold any embedded CJK characters (Japanese Kanji, Chinese signs/dishes in ko/ru/fr/es).
    q_sc = query.translate(active.t2s_trans)
    for run in _CJK_RUN_RE.findall(q_sc):
        if len(run) >= 2:
            _add_zh(run, 1.20)
            if len(run) > 2:
                for i in range(len(run) - 1):
                    _add_zh(run[i : i + 2], 0.95)

    # 3. Language-specific dictionary, morphology, compound splitting & phonetic recovery.
    if lang == 'ja':
        ja_dict = active.exact_map['ja']
        ja_max = active.ja_max_len
        i = 0
        n = len(q)
        while i < n:
            matched = False
            for ln in range(min(ja_max, n - i), 1, -1):
                sub = q[i : i + ln]
                if sub in ja_dict:
                    _absorb(ja_dict[sub], 1.10)
                    i += ln
                    matched = True
                    break
            if not matched:
                i += 1
        seen_kata: set[str] = set()
        for krun in _KATAKANA_RUN_RE.findall(query):
            if len(krun) >= 3 and krun not in seen_kata:
                seen_kata.add(krun)
                rom = _kata_to_romaji(krun)
                if len(rom) >= 4 and rom in kb_title_meta_vocab and rom not in stop_en:
                    _add_en(rom, 1.25)

    elif lang == 'ko':
        exact_ko = active.exact_map['ko']
        phrase_ko = active.phrase_by_first['ko']
        ko_max = active.ko_max_len
        q_toks = _normalize_phrase_tokens(q)
        q_spaced = ' ' + ' '.join(q_toks) + ' ' if q_toks else ''
        seen_toks: set[str] = set()
        seen_phrase_heads: set[str] = set()
        for tok in q_toks:
            if tok in seen_toks:
                continue
            seen_toks.add(tok)
            if len(seen_toks) > MAX_FOREIGN_TOKENS:
                break
            cands, head_en = _strip_korean_token(tok, active)
            # Multi-word phrase check runs even if head token is a stopword/blocked bare homograph
            # (e.g. '윈난 다리'), deduped per head token to guarantee O(L) worst-case runtime.
            for c in cands:
                if c in seen_phrase_heads:
                    continue
                seen_phrase_heads.add(c)
                phrs = phrase_ko.get(c)
                if phrs:
                    for phr, payload in phrs:
                        if f' {phr}' in q_spaced:
                            _absorb(payload, 1.25)
                            break
            if tok in lang_stops or tok in blocked_lg:
                continue
            for ht in head_en:
                _add_en(ht, 1.00)
            matched_dict = False
            for c in cands:
                if c in blocked_lg:
                    continue
                payload = exact_ko.get(c)
                if payload is not None:
                    _absorb(payload, 1.10)
                    matched_dict = True
                    break
            if not matched_dict:
                for c in cands:
                    if c in blocked_lg:
                        continue
                    py_hits = pinyin_ko_rev.get(c)
                    if py_hits:
                        for py_tok in py_hits[:2]:
                            if len(c) >= 3 or py_tok in city_keys or 0 < kb_df_fn(py_tok) <= 35:
                                _add_en(py_tok, 1.35)
                                if py_tok in city_keys and py_tok not in cities:
                                    cities.append(py_tok)
                                matched_dict = True
                        if matched_dict:
                            break
            base_ko = cands[-1]
            if (
                not matched_dict
                and base_ko not in blocked_lg
                and _HANGUL_RE.search(tok)
                and len(base_ko) >= 2
            ):
                rom = _hangul_to_roman(base_ko)
                if len(rom) >= 4 and rom in kb_title_meta_vocab and rom not in stop_en:
                    _add_en(rom, 1.25)
                    matched_dict = True
            if not matched_dict and _HANGUL_RE.search(tok) and len(tok) >= 4:
                i = 0
                nt = len(tok)
                while i < nt:
                    hit_sub = False
                    for ln in range(min(ko_max, nt - i), 1, -1):
                        sub = tok[i : i + ln]
                        if sub in blocked_lg:
                            continue
                        sub_payload = exact_ko.get(sub) if _HANGUL_RE.search(sub) else None
                        if sub_payload is not None:
                            _absorb(sub_payload, 1.00)
                            i += ln
                            hit_sub = True
                            break
                        if ln >= 3:
                            py_hits = pinyin_ko_rev.get(sub)
                            if py_hits:
                                for py_tok in py_hits[:2]:
                                    _add_en(py_tok, 1.30)
                                i += ln
                                hit_sub = True
                                break
                    if not hit_sub:
                        i += 1

    elif lang == 'ru':
        exact_ru = active.exact_map['ru']
        phrase_ru = active.phrase_by_first['ru']
        ru_stem_map = active.ru_stem_map
        ru_inv_cities = active.ru_invariant_cities
        ru_suffixes = active.ru_suffixes
        q_toks = _normalize_phrase_tokens(q)
        q_spaced = ' ' + ' '.join(q_toks) + ' ' if q_toks else ''
        seen_toks = set()
        seen_phrase_heads = set()
        for tok in q_toks:
            if tok in seen_toks:
                continue
            seen_toks.add(tok)
            if len(seen_toks) > MAX_FOREIGN_TOKENS:
                break
            stems = _ru_candidate_stems(tok, ru_suffixes)
            # Check multi-word/hyphenated phrases BEFORE stopword/homograph skip so phrases like
            # 'такс-фри', 'по-английски', 'город дали', and 'дали юньнань' remain reachable.
            for st in stems:
                if st in seen_phrase_heads:
                    continue
                seen_phrase_heads.add(st)
                phrs = phrase_ru.get(st)
                if phrs:
                    for phr, payload in phrs:
                        if f' {phr}' in q_spaced:
                            _absorb(payload, 1.25)
                            break
            if tok in lang_stops or tok in blocked_lg:
                continue
            matched_ru = False
            exact_p = exact_ru.get(tok)
            if exact_p is not None:
                _absorb(exact_p, 1.10)
                matched_ru = True
            else:
                for st in stems:
                    if st in blocked_lg or st in lang_stops:
                        continue
                    p = exact_ru.get(st)
                    if p is not None:
                        _absorb(p, 1.05)
                        matched_ru = True
                        break
                    p = ru_stem_map.get(st)
                    if p is not None:
                        _absorb(p, 1.00)
                        matched_ru = True
                        break
                    cslug = ru_inv_cities.get(st)
                    if cslug is not None:
                        for part in cslug.split('_'):
                            _add_en(part, 1.15)
                        if cslug in city_keys and cslug not in cities:
                            cities.append(cslug)
                        matched_ru = True
                        break
            if not matched_ru and _CYRILLIC_RE.search(tok):
                for st in stems:
                    if st in blocked_lg or st in lang_stops:
                        continue
                    pk = _ru_phonetic_key(st)
                    if pk in blocked_lg:
                        continue
                    py_hits = pinyin_ru_rev.get(pk)
                    if py_hits:
                        for py_tok in py_hits[:2]:
                            _add_en(py_tok, 1.35)
                            if py_tok in city_keys and py_tok not in cities:
                                cities.append(py_tok)
                        matched_ru = True
                        break
            if not matched_ru and _CYRILLIC_RE.search(tok) and len(tok) >= 4:
                for st in stems:
                    if st in blocked_lg or st in lang_stops:
                        continue
                    lat = _cyr_to_latin(st)
                    if (
                        len(lat) >= 4
                        and (lat in kb_title_meta_vocab or stem_english_token(lat) in kb_title_meta_vocab)
                        and lat not in stop_en
                    ):
                        _add_en(lat, 1.15)
                        break

    else:  # de, fr, es
        exact_lg = active.exact_map[lang]
        phrase_lg = active.phrase_by_first[lang]
        q_toks = _normalize_phrase_tokens(q)
        q_spaced = ' ' + ' '.join(q_toks) + ' ' if q_toks else ''
        q_spaced_folded = fold_latin_accents(q_spaced) if lang in ('fr', 'es') else q_spaced
        seen_toks = set()
        seen_phrase_heads = set()
        for tok in q_toks:
            if tok in seen_toks:
                continue
            seen_toks.add(tok)
            if len(seen_toks) > MAX_FOREIGN_TOKENS:
                break
            head_cands = (tok, fold_latin_accents(tok)) if lang in ('fr', 'es') else (tok,)
            for hc in head_cands:
                if hc in seen_phrase_heads:
                    continue
                seen_phrase_heads.add(hc)
                phrs = phrase_lg.get(hc)
                if phrs:
                    for phr, payload in phrs:
                        if f' {phr}' in q_spaced or (lang in ('fr', 'es') and f' {phr}' in q_spaced_folded):
                            _absorb(payload, 1.25)
                            break
            if tok in lang_stops or tok in blocked_lg:
                continue
            matched_lat = False
            exact_p = exact_lg.get(tok)
            if exact_p is not None:
                _absorb(exact_p, 1.10)
                matched_lat = True
            else:
                if lang in ('fr', 'es'):
                    fl = fold_latin_accents(tok)
                    if fl not in blocked_lg:
                        fp = exact_lg.get(fl)
                        if fp is not None:
                            _absorb(fp, 1.05)
                            matched_lat = True
                if not matched_lat and len(tok) >= 5:
                    sufs = ('es', 'en', 'er', 'em', 's', 'n', 'e') if lang == 'de' else ('es', 's', 'e', 'r')
                    for suf in sufs:
                        if tok.endswith(suf) and len(tok) - len(suf) >= 4:
                            base = tok[: -len(suf)]
                            if base in blocked_lg:
                                continue
                            bp = exact_lg.get(base)
                            if bp is not None:
                                _absorb(bp, 1.00)
                                matched_lat = True
                                break
                            if lang in ('fr', 'es'):
                                fbase = fold_latin_accents(base)
                                if fbase not in blocked_lg:
                                    fbp = exact_lg.get(fbase)
                                    if fbp is not None:
                                        _absorb(fbp, 1.00)
                                        matched_lat = True
                                        break
                if not matched_lat and lang == 'de' and 8 <= len(tok) <= MAX_GERMAN_DECOMPOUND_LEN:
                    for part in _decompound_german(tok, active, _vocab_has):
                        if part in blocked_lg:
                            continue
                        pp = exact_lg.get(part)
                        if pp is not None:
                            _absorb(pp, 1.00)
                        elif _vocab_has(part):
                            _add_en(part, 1.00)

    en_list = sorted(
        en_weights.items(),
        key=lambda kv: (-kv[1], kb_df_fn(kv[0]) or 999_999),
    )[:40]
    zh_list = sorted(zh_weights.items(), key=lambda kv: (-kv[1], -len(kv[0])))[:36]
    return ForeignQueryExpansion(
        lang=lang,
        en_terms=tuple(en_list),
        zh_terms=tuple(zh_list),
        detected_cities=tuple(cities),
    )
