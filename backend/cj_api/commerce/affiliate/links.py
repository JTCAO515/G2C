"""L1 controlled affiliate link builder, anonymous sub_id generator, and officialOnly guard.

Design rules (ADR-0018 sections 2.5, 3, 4.1):
  - All affiliate IDs come exclusively from environment variables.
  - When commerce/affiliate switches are off OR a partner's affiliate ID is unset, return the
    plain public URL with zero tracking params and affiliate_active=False.
  - Every generated sub_id is an anonymous HMAC-SHA256 / SHA-256 hex digest with zero PII.
  - Official-only venues (all 30 ADR-0018 zero-commission venues aligned 1:1 with
    `knowledge/attractions/booking-rules.v1.json`) ALWAYS return their official booking URL
    with official_only=True and affiliate_active=False — even if runtime `cj_fact` loading degrades.
  - Destination URLs must use HTTPS on the partner's explicit host allowlist (no open redirect).
"""
from dataclasses import dataclass
import hashlib
import hmac
import logging
import os
import re
import secrets
import unicodedata
from urllib.parse import parse_qsl, unquote_plus, urlencode, urlparse, urlunparse
from typing import Mapping

from ..registry import CommerceSwitches

ENV_SUB_ID_SECRET = 'CJ_COMMERCE_AFFILIATE_SUB_ID_SECRET'
_MAX_UNQUOTE_ROUNDS = 8
_PERCENT_ESCAPE_RE = re.compile(r'%[0-9a-fA-F]{2}')
_SEPARATOR_FOLD_RE = re.compile(r'[-_./+]+')
_PAREN_CHARS_RE = re.compile(r'[()（）\[\]【】]')
_APOSTROPHE_FOLD_TABLE = str.maketrans({
    '\u2018': "'",
    '\u2019': "'",
    '\u02bc': "'",
    '\uff07': "'",
    '`': "'",
})
_TRAD_TO_SIMP_TABLE = str.maketrans({
    '宮': '宫', '館': '馆', '陝': '陕', '歷': '历', '歴': '历', '東': '东', '廣': '广', '広': '广',
    '場': '场', '樓': '楼', '澤': '泽', '沢': '泽', '紀': '纪', '記': '记', '國': '国', '華': '华',
    '門': '门', '陽': '阳', '陰': '阴', '萬': '万', '壽': '寿', '園': '园', '臺': '台', '區': '区',
    '藝': '艺', '術': '术', '號': '号', '開': '开', '關': '关', '體': '体', '實': '实', '預': '预',
    '約': '约', '購': '购', '搶': '抢', '黃': '黄', '無': '无', '書': '书', '畫': '画', '廟': '庙',
    '廳': '厅', '專': '专', '會': '会', '長': '长', '進': '进', '運': '运', '這': '这', '個': '个',
    '為': '为', '與': '与', '來': '来', '從': '从', '後': '后', '裡': '里', '內': '内', '觀': '观',
    '覽': '览', '證': '证', '請': '请', '買': '买', '賣': '卖', '網': '网', '鐵': '铁', '務': '务',
    '經': '经', '線': '线', '蘇': '苏', '廈': '厦', '嶼': '屿', '輪': '轮', '靈': '灵', '霊': '灵',
    '隱': '隐', '隠': '隐', '飛': '飞', '峯': '峰', '遺': '遗', '峽': '峡', '慶': '庆', '漢': '汉',
    '馬': '马', '達': '达', '龍': '龙', '竜': '龙', '麗': '丽', '學': '学', '殺': '杀', '難': '难',
    '軍': '军', '島': '岛', '薩': '萨', '粵': '粤', '臨': '临', '寢': '寝', '孫': '孙', '寶': '宝',
    '仏': '佛', '氷': '冰', '纜': '缆', '遊': '游', '際': '际', '跡': '迹',
})


@dataclass(frozen=True)
class AffiliatePartnerSpec:
    partner_id: str
    supplier_key: str
    display_name: str
    env_var: str
    id_param: str
    sub_id_param: str
    allowed_hosts: frozenset[str]
    default_url: str


PARTNER_SPECS: Mapping[str, AffiliatePartnerSpec] = {
    'travelpayouts': AffiliatePartnerSpec(
        'travelpayouts', 'travelpayouts', 'Travelpayouts',
        'CJ_AFFILIATE_TRAVELPAYOUTS_MARKER', 'marker', 'sub_id',
        frozenset(('tp.media', 'c121.travelpayouts.com', 'travelpayouts.com', 'www.travelpayouts.com')),
        'https://www.travelpayouts.com/',
    ),
    'tripcom_flight': AffiliatePartnerSpec(
        'tripcom_flight', 'tripcom_affiliate', 'Trip.com Flights',
        'CJ_AFFILIATE_TRIPCOM_ID', 'Allianceid', 'SID',
        frozenset(('www.trip.com', 'trip.com', 'us.trip.com', 'uk.trip.com')),
        'https://www.trip.com/flights/',
    ),
    'tripcom_hotel': AffiliatePartnerSpec(
        'tripcom_hotel', 'tripcom_affiliate', 'Trip.com Hotels',
        'CJ_AFFILIATE_TRIPCOM_ID', 'Allianceid', 'SID',
        frozenset(('www.trip.com', 'trip.com', 'us.trip.com', 'uk.trip.com')),
        'https://www.trip.com/hotels/',
    ),
    'tripcom_train': AffiliatePartnerSpec(
        'tripcom_train', 'tripcom_affiliate', 'Trip.com Trains',
        'CJ_AFFILIATE_TRIPCOM_ID', 'Allianceid', 'SID',
        frozenset(('www.trip.com', 'trip.com', 'us.trip.com', 'uk.trip.com')),
        'https://www.trip.com/trains/',
    ),
    'tripcom_ticket': AffiliatePartnerSpec(
        'tripcom_ticket', 'tripcom_affiliate', 'Trip.com Tickets',
        'CJ_AFFILIATE_TRIPCOM_ID', 'Allianceid', 'SID',
        frozenset(('www.trip.com', 'trip.com', 'us.trip.com', 'uk.trip.com')),
        'https://www.trip.com/things-to-do/',
    ),
    'klook': AffiliatePartnerSpec(
        'klook', 'klook_affiliate', 'Klook',
        'CJ_AFFILIATE_KLOOK_ID', 'aid', 'sub_id',
        frozenset(('www.klook.com', 'klook.com')),
        'https://www.klook.com/',
    ),
    'viator': AffiliatePartnerSpec(
        'viator', 'viator_affiliate', 'Viator',
        'CJ_AFFILIATE_VIATOR_ID', 'pid', 'mcid',
        frozenset(('www.viator.com', 'viator.com')),
        'https://www.viator.com/',
    ),
    '12go': AffiliatePartnerSpec(
        '12go', '12go_affiliate', '12Go',
        'CJ_AFFILIATE_12GO_ID', 'z', 'sub_id',
        frozenset(('12go.asia', 'www.12go.asia', '12go.com', 'www.12go.com')),
        'https://12go.asia/en',
    ),
    'wise': AffiliatePartnerSpec(
        'wise', 'wise_affiliate', 'Wise',
        'CJ_AFFILIATE_WISE_ID', 'utm_source', 'utm_content',
        frozenset(('wise.com', 'www.wise.com')),
        'https://wise.com/',
    ),
    'bounce': AffiliatePartnerSpec(
        'bounce', 'bounce_affiliate', 'Bounce',
        'CJ_AFFILIATE_BOUNCE_ID', 'ref', 'sub_id',
        frozenset(('usebounce.com', 'www.usebounce.com', 'bounce.com', 'www.bounce.com')),
        'https://bounce.com/',
    ),
    'meituan': AffiliatePartnerSpec(
        'meituan', 'meituan_affiliate', 'Meituan',
        'CJ_AFFILIATE_MEITUAN_ID', 'app_key', 'sid',
        frozenset(('www.meituan.com', 'meituan.com', 'i.meituan.com')),
        'https://www.meituan.com/',
    ),
    'douyin': AffiliatePartnerSpec(
        'douyin', 'douyin_affiliate', 'Douyin',
        'CJ_AFFILIATE_DOUYIN_ID', 'alliance_id', 'sub_id',
        frozenset(('www.douyin.com', 'douyin.com', 'v.douyin.com')),
        'https://www.douyin.com/',
    ),
}


@dataclass(frozen=True)
class OfficialVenueRule:
    venue_id: str
    official_name_en: str
    official_name_zh: str
    official_url: str
    keywords: tuple[str, ...]
    official_hosts: frozenset[str]
    exact_keywords: tuple[str, ...] = ()
    official_url_prefixes: tuple[tuple[str, str], ...] = ()


# Complete 30/30 static official-only venue rules (aligned 1:1 with `knowledge/attractions/booking-rules.v1.json`
# `official_only: true` / `partner_links: false` SSOT and `HardenedOfficialNeutralityGate`, including complete
# 8-locale en/zh/fr/ja/ru/es/ko/de + Traditional/Shinjitai + parenthetical aliases so degraded mode stays 100% fail-closed).
_STATIC_OFFICIAL_ONLY_RULES: tuple[OfficialVenueRule, ...] = (
    OfficialVenueRule(
        'beijing.palace-museum',
        'The Palace Museum',
        '故宫博物院',
        'https://ticket.dpm.org.cn/',
        (
            '故宫', '故宫博物院', '紫禁城', '北京故宫', 'フォビドゥンシティ',
            'the palace museum', 'palace museum', 'forbidden city', 'palacemuseum', 'forbiddencity',
            'verbotene stadt', 'palastmuseum peking', 'palastmuseum',
            'cite interdite', 'musee du palais', 'palais imperial de pekin',
            'ciudad prohibida', 'museo del palacio',
            'запретный город', 'дворец гугун', 'гугун', 'музей гугун',
            '자금성', '고궁박물원', '고궁',
        ),
        frozenset(('dpm.org.cn', 'ticket.dpm.org.cn', 'www.dpm.org.cn')),
    ),
    OfficialVenueRule(
        'beijing.national-museum',
        'National Museum of China',
        '中国国家博物馆',
        'https://www.chnmuseum.cn/',
        (
            '国家博物馆', '中国国家博物馆', '国博', 'national museum of china', 'china national museum',
            'beijing national museum', 'chinesisches nationalmuseum', 'nationalmuseum chinas',
            'musee national de chine', 'museo nacional de china', 'национальный музей китая',
            '중국국가박물관', '중국 국가박물관',
        ),
        frozenset(('chnmuseum.cn', 'www.chnmuseum.cn', 'pcticket.chnmuseum.cn')),
        exact_keywords=('national museum', 'the national museum'),
    ),
    OfficialVenueRule(
        'beijing.mao-mausoleum',
        'Chairman Mao Memorial Hall',
        '毛主席纪念堂',
        'https://cpc.people.com.cn/GB/143527/143528/index.html',
        (
            '毛主席纪念堂', '毛泽东纪念堂', '毛主席纪念馆', '毛泽东纪念馆',
            '毛主席记念堂', '毛泽东记念堂',
            'chairman mao memorial hall', 'chairman mao memorial', 'chairman mao mausoleum',
            'mao mausoleum', 'mausoleum of mao zedong', 'mao zedong memorial hall',
            'mausoleum mao zedongs', 'mao-zedong-mausoleum', 'gedenkhalle des vorsitzenden mao',
            'mausolee de mao zedong', 'memorial du president mao',
            'mausoleo de mao zedong', 'salon conmemorativo del presidente mao',
            'мавзолей мао цзэдуна', '마오쩌둥 기념당', '모주석 기념당', '마오쩌둥기념당',
        ),
        frozenset(),
        official_url_prefixes=(
            ('cpc.people.com.cn', '/gb/143527/143528'),
            ('cpc.people.com.cn', '/n1/2023/1118/c143528-40121116.html'),
        ),
    ),
    OfficialVenueRule(
        'beijing.tiananmen-rostrum',
        "Tian'anmen Rostrum",
        '天安门城楼',
        'https://www.tiananmenchenglou.com/',
        (
            '天安门城楼', '天安门楼', '天安門の城楼',
            'tiananmen rostrum', "tian'anmen rostrum", 'tiananmen gate tower', "tian'anmen gate tower",
            'tiananmen-tor', 'tribune am tiananmen', 'tor des himmlischen friedens',
            'tribune de tiananmen', "tribune de tian'anmen", 'porte tiananmen',
            'tribuna de tiananmen', 'puerta de tiananmen',
            'трибуна тяньаньмэнь', 'ворота тяньаньмэнь',
            '천안문 성루', '톈안먼 성루', '천안문성루',
        ),
        frozenset(('tiananmenchenglou.com', 'www.tiananmenchenglou.com')),
        official_url_prefixes=(
            ('english.beijing.gov.cn', '/latest/news/202509/t20250906_4192380.html'),
        ),
    ),
    OfficialVenueRule(
        'beijing.tiananmen-square',
        "Tian'anmen Square",
        '天安门广场',
        'https://english.beijing.gov.cn/latest/news/202409/t20240923_3903395.html',
        (
            '天安门广场', '天安门',
            'tiananmen square', "tian'anmen square", 'tiananmen', "tian'anmen",
            'tiananmen-platz', 'platz des himmlischen friedens',
            'place tiananmen', "place tian'anmen", 'plaza de tiananmen',
            'площадь тяньаньмэнь', '천안문 광장', '톈안먼 광장', '천안문광장',
        ),
        frozenset(('tamgw.beijing.gov.cn',)),
        official_url_prefixes=(
            ('english.beijing.gov.cn', '/latest/news/202409/t20240923_3903395.html'),
        ),
    ),
    OfficialVenueRule(
        'beijing.prince-gong-mansion',
        "Prince Gong's Mansion",
        '恭王府博物馆',
        'https://www.pgm.org.cn/',
        (
            '恭王府博物馆', '恭王府',
            "prince gong's mansion", 'prince gong mansion', "prince kung's mansion",
            "prince gong's mansion museum", "prince kung's palace museum", 'princegongmansion',
            'residenz des prinzen gong', 'prinz-gong-palast', 'prinzenpalast gong',
            'residence du prince gong', 'palais du prince gong', 'demeure du prince gong',
            'mansion del principe gong', 'palacio del principe gong',
            'дворец князя гуна', 'резиденция князя гуна',
            '공왕부', '공왕부 박물관', '공왕부박물관',
        ),
        frozenset(('pgm.org.cn', 'www.pgm.org.cn')),
    ),
    OfficialVenueRule(
        'xian.shaanxi-history-museum',
        'Shaanxi History Museum',
        '陕西历史博物馆',
        'https://www.sxhm.com/guide.html',
        (
            '陕西历史博物馆', '陕西历史博物馆本馆', '陕西历史博物馆小寨馆', '陕历博',
            'shaanxi history museum', 'shaanxihistorymuseum',
            'shaanxi-geschichtsmuseum', 'geschichtsmuseum shaanxi', 'historisches museum shaanxi',
            "musee d'histoire du shaanxi", 'musee historique du shaanxi',
            'museo de historia de shaanxi',
            'исторический музей шэньси', '산시역사박물관', '섬서역사박물관', '산시 역사박물관',
        ),
        frozenset(('sxhm.com', 'www.sxhm.com', 'en.sxhm.com')),
    ),
    OfficialVenueRule(
        'xian.beilin-museum',
        "Xi'an Beilin Museum",
        '西安碑林博物馆',
        'https://www.beilin-museum.com/',
        (
            '西安碑林博物馆', '西安碑林', '碑林博物馆', '碑林',
            "xi'an beilin museum", 'xian beilin museum', 'beilin museum', 'beilinmuseum',
            'forest of stone steles', 'forest of steles',
            'beilin-museum', 'stelenwald-museum', "stelenwald-museum xi'an",
            'musee de la foret de steles', "musee beilin de xi'an", 'musee beilin',
            'museo del bosque de estelas', "museo beilin de xi'an", 'museo beilin',
            'музей бэйлинь', 'лес стел', 'сианьский музей бэйлинь',
            '시안 비림박물관', '비림박물관', '서안 비림박물관',
        ),
        frozenset(('beilin-museum.com', 'www.beilin-museum.com', 'pcticket.xablbwg.cn', 'xablbwg.cn')),
    ),
    OfficialVenueRule(
        'chengdu.museum',
        'Chengdu Museum',
        '成都博物馆',
        'https://www.cdmuseum.com/zhinan/',
        (
            '成都博物馆', '成都博物馆新馆', '成都市博物馆', '成博',
            'chengdu museum', 'chengdumuseum', 'chengdu-museum', 'museum chengdu',
            'musee de chengdu', 'museo de chengdu', 'музей чэнду',
            '청두박물관', '청두 박물관', '성도박물관',
        ),
        frozenset(('cdmuseum.com', 'www.cdmuseum.com')),
    ),
    OfficialVenueRule(
        'shanghai.museum-east',
        'Shanghai Museum East',
        '上海博物馆东馆',
        'https://reservation.shanghaimuseum.net/',
        (
            '上海博物馆东馆', '上博东馆', '上海博物馆(东馆)', '上海博物馆（东馆）', '上博(东馆)', '上博（东馆）',
            '上海博物馆 东馆',
            'shanghai museum east', 'shanghai museum (east)', 'shanghai museum east wing',
            'shanghaimuseumeast', 'shanghai-museum ost', 'shanghai museum ost',
            'musee de shanghai est', 'musee de shanghai (est)',
            'museo de shanghai este', 'museo de shanghai (este)',
            'шанхайский музей восточный корпус', 'шанхайский музей (восточный корпус)',
            '상하이박물관 동관', '상하이 박물관 동관',
        ),
        frozenset(('reservation.shanghaimuseum.net', 'shanghaimuseum.net')),
        official_url_prefixes=(
            ('shanghaimuseum.cn', '/mu/frontend/pg/service/visit-east'),
            ('www.shanghaimuseum.cn', '/mu/frontend/pg/service/visit-east'),
        ),
    ),
    OfficialVenueRule(
        'suzhou.suzhou-museum-main',
        'Suzhou Museum (Main Branch)',
        '苏州博物馆本馆',
        'https://www.szmuseum.com/News/Index/OpenGuide',
        (
            '苏州博物馆本馆', '苏博本馆', '苏州博物馆 本馆',
            'suzhou museum (main branch)', 'suzhou museum main', 'i.m. pei museum', 'im pei museum',
            'musee de suzhou (site principal)', 'musee de suzhou principal', 'musee de suzhou batiment principal',
            'музей сучжоу (главный корпус)', 'музей сучжоу главный корпус', 'главный корпус музея сучжоу',
            'museo de suzhou (sede principal)', 'museo de suzhou sede principal',
            '쑤저우박물관 본관', '쑤저우 박물관 본관', '소주박물관 본관',
            'suzhou-museum hauptgebaude', 'suzhou museum hauptgebaude', 'suzhou-museum (hauptgebaude)',
        ),
        frozenset(),
        exact_keywords=(
            '苏州博物馆', 'suzhou museum', 'musee de suzhou', 'museo de suzhou',
            'музей сучжоу', '쑤저우박물관', '쑤저우 박물관', '소주박물관',
            'suzhou-museum', 'museum suzhou',
        ),
        official_url_prefixes=(
            ('www.szmuseum.com', '/news/index/openguide'),
            ('szmuseum.com', '/news/index/openguide'),
            ('www.szmuseum.com', '/other/reservationtip'),
            ('szmuseum.com', '/other/reservationtip'),
            ('www.szmuseum.com', '/news/details/0aa7486c-1d6a-49d1-8fe5-9ac80a915623'),
            ('szmuseum.com', '/news/details/0aa7486c-1d6a-49d1-8fe5-9ac80a915623'),
        ),
    ),
    OfficialVenueRule(
        'deyang.sanxingdui-museum',
        'Sanxingdui Museum',
        '三星堆博物馆',
        'https://www.sxd.cn/SocialEducation?type=203',
        (
            '三星堆博物馆', '三星堆', '广汉三星堆博物馆',
            'sanxingdui museum', 'sanxingdui', 'sanxingduimuseum',
            'musee de sanxingdui', 'musee sanxingdui',
            'музей саньсиндуй', 'саньсиндуй',
            'museo de sanxingdui', 'museo sanxingdui',
            '삼성퇴박물관', '삼성퇴 박물관', '싼싱두이 박물관', '싼싱두이박물관', '삼성퇴',
            'sanxingdui-museum', 'museum sanxingdui',
        ),
        frozenset(('sxd.cn', 'www.sxd.cn')),
    ),
    OfficialVenueRule(
        'nanjing.nanjing-museum',
        'Nanjing Museum',
        '南京博物院',
        'https://www.njmuseum.com/',
        (
            '南京博物院',
            'nanjing bowuyuan', 'nanjing museum (main)', 'nanjing museum zhongshan',
            'musee provincial de nanjing', 'musee de nanjing (nanjing bowuyuan)',
            'нанкинский исторический музей', 'нанкинский музей (наньбо)',
            'museo provincial de nanjing', 'museo de nanjing (nanjing bowuyuan)',
            '난징박물원', '난징 박물원', '남경박물원',
            'provinzmuseum nanjing', 'nanjing-museum (nanjing bowuyuan)',
        ),
        frozenset(('njmuseum.com', 'www.njmuseum.com')),
        exact_keywords=(
            'nanjing museum', '南京博物馆', '南博',
            'musee de nanjing', 'musee de nankin',
            'museo de nanjing', 'museo de nankin',
            'нанкинский музей', 'музей нанкина',
            '난징박물관', '난징 박물관',
            'nanjing-museum', 'museum nanjing',
        ),
        official_url_prefixes=(
            ('www.xhby.net', '/content/s669868a9e4b03f2293aa7e38.html'),
            ('xhby.net', '/content/s669868a9e4b03f2293aa7e38.html'),
        ),
    ),
    OfficialVenueRule(
        'nanjing.sun-yat-sen-mausoleum',
        'Sun Yat-sen Mausoleum',
        '南京中山陵',
        'https://zschina.nanjing.gov.cn/zszx/dtxx/202506/t20250626_5593899.html',
        (
            '南京中山陵', '中山陵', '中山陵陵寝', '孙文陵',
            'sun yat-sen mausoleum', 'sun yatsen mausoleum', 'zhongshan mausoleum', "dr. sun yat-sen's mausoleum",
            'mausolee de sun yat-sen', 'mausolee sun yat-sen',
            'мавзолей сунь ятсена', 'мавзолей чжуншань',
            'mausoleo de sun yat-sen',
            '중산릉', '난징 중산릉', '쑨원 능묘', '손문릉',
            'sun-yat-sen-mausoleum', 'mausoleum von sun yat-sen',
        ),
        frozenset(),
        official_url_prefixes=(
            ('zschina.nanjing.gov.cn', '/zszx/dtxx/202506/t20250626_5593899.html'),
        ),
    ),
    OfficialVenueRule(
        'nanjing.nanjing-massacre-memorial',
        'Memorial Hall of the Victims in Nanjing Massacre',
        '侵华日军南京大屠杀遇难同胞纪念馆',
        'https://www.19371213.com.cn/',
        (
            '侵华日军南京大屠杀遇难同胞纪念馆', '南京大屠杀遇难同胞纪念馆', '江东门纪念馆', '南京大屠杀纪念馆',
            '南京大虐杀纪念馆', '侵华日军南京大虐杀遭难同胞纪念馆', '南京大虐杀记念馆', '江东门记念馆',
            'memorial hall of the victims in nanjing massacre', 'nanjing massacre memorial',
            'nanjing massacre memorial hall', 'nanking massacre memorial',
            'memorial du massacre de nankin', 'memorial du massacre de nanjing',
            'memorial des victimes du massacre de nankin',
            'мемориал жертвам нанкинской резни', 'мемориальный зал жертв нанкинской резни',
            'мемориал нанкинской резни',
            'memorial de la masacre de nankin', 'memorial de la masacre de nanjing',
            'salon conmemorativo de la masacre de nanjing',
            '난징대학살기념관', '난징 대학살 기념관', '난징대학살 희생동포 기념관', '남경대학살기념관',
            'gedenkstatte des massakers von nanjing', 'gedenkstatte des massakers von nanking',
            'nanjing-massaker-gedenkstatte',
        ),
        frozenset(('19371213.com.cn', 'www.19371213.com.cn')),
        official_url_prefixes=(
            ('www.xinhuanet.com', '/politics/2020-03/19/c_1125735841.htm'),
            ('xinhuanet.com', '/politics/2020-03/19/c_1125735841.htm'),
        ),
    ),
    OfficialVenueRule(
        'xiamen.gulangyu-ferry',
        'Gulangyu Island Official Tourist Ferry (Xiamen Ferry)',
        '鼓浪屿轮渡游客航线（厦门轮渡有限公司）',
        'https://www.xmferry.com/wybm/wshlk/wlgpp/index.htm',
        (
            '鼓浪屿轮渡游客航线（厦门轮渡有限公司）', '鼓浪屿船票', '鼓浪屿轮渡', '厦门轮渡', '屿见厦门轮渡',
            'コロンス岛フェリー', '鼓浪屿フェリー', '厦门フェリー', '鼓浪屿渡轮',
            'gulangyu island official tourist ferry (xiamen ferry)', 'gulangyu island official tourist ferry',
            'gulangyu ferry', 'kulangsu ferry', 'xiamen ferry', 'gulangyu ferry ticket',
            'ferry de gulangyu', 'ferry pour gulangyu', 'ferry ile de gulangyu', 'traversee gulangyu',
            'паром на гуланъюй', 'паром гуланъюй', 'сямыньский паром',
            'ferri a gulangyu', 'ferry a la isla gulangyu', 'ferry de xiamen',
            '구랑위 페리', '구랑위 여객선', '구랑위 배표', '샤먼 페리', '고랑서 페리',
            'gulangyu-fahre', 'fahre nach gulangyu', 'xiamen-fahre',
        ),
        frozenset(('xmferry.com', 'www.xmferry.com', 'm.xmferry.com')),
    ),
    OfficialVenueRule(
        'xiamen.xiamen-university',
        'Xiamen University (Siming Campus)',
        '厦门大学思明校区',
        'https://baowei.xmu.edu.cn/info/1003/1005.htm',
        (
            '厦门大学思明校区', '厦门大学', '厦大', 'アモイ大学', '厦门大学思明キャンパス',
            'xiamen university (siming campus)', 'xiamen university', 'xiamen university siming campus',
            'universite de xiamen',
            'сямыньский университет',
            'universidad de xiamen',
            '샤먼대학교', '샤먼 대학교', '샤먼대학', '하문대학교',
            'universitat xiamen', 'xiamen-universitat',
        ),
        frozenset(('baowei.xmu.edu.cn',)),
        exact_keywords=('xmu',),
        official_url_prefixes=(
            ('news.xmnn.cn', '/xmxw/202601/t20260118_389334.html'),
        ),
    ),
    OfficialVenueRule(
        'hangzhou.lingyin-feilaifeng',
        'Lingyin Temple & Feilai Peak Scenic Area',
        '杭州灵隐飞来峰景区（含灵隐寺）',
        'https://www.hzzx.gov.cn/cshz/content/2025-11/20/content_9127903.htm',
        (
            '杭州灵隐飞来峰景区（含灵隐寺）', '灵隐寺', '飞来峰', '灵隐飞来峰景区', '灵隐飞来峰',
            'lingyin temple & feilai peak scenic area', 'lingyin temple', 'feilai peak', 'feilaifeng',
            'temple lingyin', 'temple de lingyin', 'pic feilai',
            'храм линьинь', 'храм линьиньсы', 'пик фэйлайфэн',
            'templo lingyin', 'templo de lingyin', 'pico feilai',
            '영은사', '링인사', '링인쓰', '비래봉', '항저우 영은사',
            'lingyin-tempel', 'lingyin tempel', 'feilai-gipfel',
        ),
        frozenset(('lingyinsi.org', 'www.lingyinsi.org', 'en.lingyinsi.org')),
        official_url_prefixes=(
            ('www.hzzx.gov.cn', '/cshz/content/2025-11/20/content_9127903.htm'),
            ('hzzx.gov.cn', '/cshz/content/2025-11/20/content_9127903.htm'),
            ('www.hzzx.gov.cn', '/cshz/content/2025-11/24/content_9130285.htm'),
            ('hzzx.gov.cn', '/cshz/content/2025-11/24/content_9130285.htm'),
        ),
    ),
    OfficialVenueRule(
        'hangzhou.liangzhu-archaeological-ruins',
        'Archaeological Ruins of Liangzhu City',
        '良渚古城遗址公园',
        'https://www.liangzhusite.com/class/2/index.html',
        (
            '良渚古城遗址公园', '良渚遗址公园', '良渚古城', '良渚古城遗址',
            '良渚古城遗迹公园', '良渚古城遗迹', '良渚遗迹',
            'archaeological ruins of liangzhu city', 'liangzhu ruins',
            'liangzhu archaeological ruins', 'liangzhu ancient city',
            'ruines archeologiques de liangzhu', 'cite antique de liangzhu', 'ruines de liangzhu',
            'археологические руины лянчжу', 'древний город лянчжу', 'руины лянчжу',
            'ruinas arqueologicas de liangzhu', 'ciudad antigua de liangzhu', 'ruinas de liangzhu',
            '량주 고성 유적 공원', '량주 고성 유적', '량주유적공원', '양저고성유적',
            'archaologische ruinen von liangzhu', 'ruinenstadt liangzhu', 'liangzhu-ruinen',
        ),
        frozenset(('liangzhusite.com', 'www.liangzhusite.com')),
    ),
    OfficialVenueRule(
        'hangzhou.zhejiang-provincial-museum',
        'Zhejiang Provincial Museum (Zhijiang Branch)',
        '浙江省博物馆之江馆区',
        'https://www.zjmuseum.com.cn/cn/',
        (
            '浙江省博物馆之江馆区', '浙博之江馆', '浙江省博物馆', '浙博', '浙江省博物馆之江馆',
            'zhejiang provincial museum (zhijiang branch)', 'zhejiang provincial museum', 'zhejiang museum',
            'musee provincial du zhejiang', 'musee du zhejiang',
            'музей провинции чжэцзян', 'чжэцзянский музей',
            'museo provincial de zhejiang', 'museo de zhejiang',
            '저장성박물관', '저장성 박물관', '절강성박물관', '저장박물관',
            'provinzmuseum zhejiang', 'zhejiang-provinzmuseum', 'zhejiang-museum',
        ),
        frozenset(('zjmuseum.com.cn', 'www.zjmuseum.com.cn', 'zjpc.zjmuseum.com.cn')),
    ),
    OfficialVenueRule(
        'wuhan.hubei-provincial-museum',
        'Hubei Provincial Museum',
        '湖北省博物馆',
        'https://pcticket.hbww.org.cn/',
        (
            '湖北省博物馆', '鄂博', '湖北省博',
            'hubei provincial museum', 'hubei museum',
            'musee provincial du hubei', 'musee du hubei',
            'музей провинции хубэй', 'хубэйский музей',
            'museo provincial de hubei', 'museo de hubei',
            '후베이성박물관', '후베이성 박물관', '호북성박물관', '후베이박물관',
            'provinzmuseum hubei', 'hubei-provinzmuseum', 'hubei-museum',
        ),
        frozenset(('hbww.org.cn', 'www.hbww.org.cn', 'pcticket.hbww.org.cn')),
    ),
    OfficialVenueRule(
        'changsha.hunan-museum',
        'Hunan Museum',
        '湖南博物院',
        'https://yuyues.hnmuseum.com/w/home',
        (
            '湖南博物院', '湖南省博物馆', '湘博', '马王堆博物馆',
            'hunan museum', 'hunan provincial museum', 'mawangdui museum',
            'musee du hunan', 'musee provincial du hunan',
            'музей хунань', 'музей провинции хунань', 'хунаньский музей',
            'museo de hunan', 'museo provincial de hunan',
            '후난박물원', '후난 박물원', '후난성박물관', '호남박물원', '호남성박물관',
            'hunan-museum', 'provinzmuseum hunan', 'museum hunan',
        ),
        frozenset(('yuyues.hnmuseum.com', 'hnmuseum.com', 'www.hnmuseum.com')),
    ),
    OfficialVenueRule(
        'dunhuang.mogao-caves',
        'Mogao Caves (Dunhuang)',
        '敦煌莫高窟',
        'https://www.mgk.org.cn/',
        (
            '敦煌莫高窟', '莫高窟', '千佛洞',
            'mogao caves (dunhuang)', 'mogao caves', 'mogao grottoes',
            'caves of the thousand buddhas', 'dunhuang mogao',
            'grottes de mogao', 'grottes de dunhuang',
            'пещеры могао', 'гроты могао', 'могао',
            'cuevas de mogao', 'grutas de mogao',
            '막고굴', '둔황 막고굴', '모가오 석굴', '모가오 동굴',
            'mogao-grotten', 'mogao-hohlen', 'mogao grotten',
        ),
        frozenset(('mgk.org.cn', 'www.mgk.org.cn', 'dha.ac.cn', 'www.dha.ac.cn')),
    ),
    OfficialVenueRule(
        'lhasa.potala-palace',
        'Potala Palace',
        '拉萨布达拉宫',
        'https://wlt.xizang.gov.cn/xccx/lytg/202609/t20260907_557022.html',
        (
            '拉萨布达拉宫', '布达拉宫', 'ポタラ宫', 'ポタラきゅう',
            'potala palace', 'potalapalace',
            'palais du potala', 'palais de potala',
            'дворец потала', 'потала',
            'palacio de potala', 'palacio potala',
            '포탈라궁', '포탈라 궁', '라싸 포탈라궁',
            'potala-palast', 'potala palast',
        ),
        frozenset(),
        official_url_prefixes=(
            ('wlt.xizang.gov.cn', '/xccx/lytg/202609/t20260907_557022.html'),
            ('wlt.xizang.gov.cn', '/xccx/lytg/202612/t20261211_572983.html'),
            ('www.xizang.gov.cn', '/zwgk/xxfb/gsgg_428/201902/t20190223_61151.html'),
            ('xizang.gov.cn', '/zwgk/xxfb/gsgg_428/201902/t20190223_61151.html'),
        ),
    ),
    OfficialVenueRule(
        'beijing.lama-temple',
        'Lama Temple (Yonghegong)',
        '北京雍和宫',
        'https://english.beijing.gov.cn/latest/news/202201/t20220106_2584077.html',
        (
            '北京雍和宫', '雍和宫', 'ラマ教寺院雍和宫',
            'lama temple (yonghegong)', 'lama temple', 'yonghe temple', 'yonghegong', 'yonghe palace',
            'temple des lamas', 'temple yonghe', 'palais yonghe',
            'храм юнхэгун', 'юнхэгун', 'ламаистский храм юнхэгун',
            'templo del lama', 'templo de los lamas', 'templo yonghe',
            '용화궁', '융허궁', '라마사원', '베이징 용화궁', '베이징 융허궁',
            'lamatempel', 'lama-tempel', 'yonghe-tempel', 'yonghegong-tempel',
        ),
        frozenset(),
        official_url_prefixes=(
            ('english.beijing.gov.cn', '/latest/news/202201/t20220106_2584077.html'),
        ),
    ),
    OfficialVenueRule(
        'shanghai.astronomy-museum',
        'Shanghai Astronomy Museum',
        '上海天文馆',
        'https://www.sstm-sam.org.cn/',
        (
            '上海天文馆', '上海科技馆分馆天文馆', '临港天文馆', '上海プラネタリウム',
            'shanghai astronomy museum', 'shanghai planetarium',
            "musee d'astronomie de shanghai", 'planetarium de shanghai',
            'шанхайский музей астрономии', 'шанхайский планетарий',
            'museo de astronomia de shanghai', 'planetario de shanghai',
            '상하이천문관', '상하이 천문관',
            'astronomie-museum shanghai', 'astronomiemuseum shanghai',
            'shanghai-astronomiemuseum', 'planetarium shanghai',
        ),
        frozenset(('sstm-sam.org.cn', 'www.sstm-sam.org.cn')),
    ),
    OfficialVenueRule(
        'guangzhou.guangdong-museum',
        'Guangdong Museum',
        '广东省博物馆',
        'https://www.gdmuseum.com/col843/list',
        (
            '广东省博物馆', '粤博', '广东博物馆',
            'guangdong provincial museum',
            'musee provincial du guangdong',
            'музей провинции гуандун', 'гуандунский провинциальный музей',
            'museo provincial de guangdong',
            '광둥성박물관', '광둥성 박물관', '광동성박물관',
            'provinzmuseum guangdong', 'guangdong-provinzmuseum',
        ),
        frozenset(('gdmuseum.com', 'www.gdmuseum.com', 'gdmuseum.org.cn', 'www.gdmuseum.org.cn')),
        exact_keywords=(
            'guangdong museum', 'musee du guangdong', 'museo de guangdong',
            'музей гуандуна', '광둥박물관', '광둥 박물관',
            'guangdong-museum', 'museum guangdong',
        ),
        official_url_prefixes=(
            ('www.gz.gov.cn', '/zwgk/zdly/shgysyjs/ggwhty/ggwh/content/post_9864493.html'),
            ('gz.gov.cn', '/zwgk/zdly/shgysyjs/ggwhty/ggwh/content/post_9864493.html'),
        ),
    ),
    OfficialVenueRule(
        'zhengzhou.henan-museum',
        'Henan Museum',
        '河南博物院',
        'https://www.chnmus.net/ch/service/index.html',
        (
            '河南博物院', '豫博', '河南省博物馆',
            'henan museum', 'henan provincial museum',
            'musee du henan', 'musee provincial du henan',
            'музей хэнань', 'музей провинции хэнань', 'хэнаньский музей',
            'museo de henan', 'museo provincial de henan',
            '허난박물원', '허난 박물원', '하남박물원', '허난성박물관',
            'henan-museum', 'provinzmuseum henan', 'museum henan',
        ),
        frozenset(('chnmus.net', 'www.chnmus.net')),
    ),
    OfficialVenueRule(
        'lijiang.jade-dragon-snow-mountain-cableway',
        'Jade Dragon Snow Mountain Glacier Park Cableway',
        '丽江玉龙雪山冰川公园大索道',
        'https://www.lijiang.cn/news/travel/article/180993.html',
        (
            '丽江玉龙雪山冰川公园大索道', '玉龙雪山大索道', '玉龙雪山冰川公园索道', '冰川公园索道', '冰川公园大索道',
            '玉龙雪山冰河公园ロープウェイ', '玉龙雪山大ロープウェイ', '玉龙雪山ロープウェイ', '冰河公园ロープウェイ',
            'jade dragon snow mountain glacier park cableway', 'jade dragon snow mountain cableway',
            'yulong snow mountain cableway', 'glacier park cableway', 'jade dragon cableway',
            'telepherique de la montagne enneigee du dragon de jade', 'telepherique du parc glaciaire yulong',
            'telepherique montagne du dragon de jade',
            'канатная дорога снежной горы нефритового дракона', 'канатная дорога юйлун',
            'канатная дорога ледникового парка',
            'teleferico de la montana nevada del dragon de jade', 'teleferico del parque glaciar yulong',
            'teleferico dragon de jade',
            '옥룡설산 빙하공원 케이블카', '옥룡설산 대케이블카', '옥룡설산 케이블카', '위룽설산 케이블카',
            'seilbahn jadedrachen-schneeberg', 'jadedrachen-schneeberg gletscherpark-seilbahn',
            'yulong-schneeberg-seilbahn',
        ),
        frozenset(),
        official_url_prefixes=(
            ('www.lijiang.cn', '/news/travel/article/180993.html'),
            ('lijiang.cn', '/news/travel/article/180993.html'),
            ('www.ctnews.com.cn', '/dongtai/content/2025-06/25/content_175505.html'),
            ('ctnews.com.cn', '/dongtai/content/2025-06/25/content_175505.html'),
        ),
    ),
    OfficialVenueRule(
        'chongqing.three-gorges-museum',
        'Chongqing China Three Gorges Museum',
        '重庆中国三峡博物馆',
        'https://www.3gmuseum.cn/',
        (
            '重庆中国三峡博物馆', '中国三峡博物馆', '三峡博物馆', '重庆博物馆',
            'chongqing china three gorges museum', 'china three gorges museum',
            'three gorges museum', 'chongqing museum',
            'musee des trois gorges', 'musee des trois gorges de chongqing', 'musee de chongqing',
            'музей трех ущелий', 'музей трех ущелий чунцина', 'чунцинский музей трех ущелий',
            'museo de las tres gargantas', 'museo de las tres gargantas de chongqing', 'museo de chongqing',
            '충칭 중국삼협박물관', '충칭 삼협박물관', '삼협박물관', '중경삼협박물관',
            'drei-schluchten-museum', 'drei-schluchten-museum chongqing', 'chinesisches drei-schluchten-museum',
        ),
        frozenset(('3gmuseum.cn', 'www.3gmuseum.cn')),
        official_url_prefixes=(
            ('www.cq.gov.cn', '/zwgk/zfxxgkml/zdlyxxgk/ggwh/ly/zxdt/202607/t20260722_15842998.html'),
            ('cq.gov.cn', '/zwgk/zfxxgkml/zdlyxxgk/ggwh/ly/zxdt/202607/t20260722_15842998.html'),
            ('www.cq.gov.cn', '/zjcq/cycq/jplyxl/dsy/dsjp/202608/t20260826_15982331.html'),
            ('cq.gov.cn', '/zjcq/cycq/jplyxl/dsy/dsjp/202608/t20260826_15982331.html'),
        ),
    ),
    OfficialVenueRule(
        'guangzhou.nanyue-king-museum',
        'Nanyue King Museum',
        '南越王博物院',
        'https://duc.nywmuseum.org.cn/News/VisitIndex/Visit',
        (
            '南越王博物院', '南越王博物院（王墓展区）', '南越王博物院（王宫展区）', '南越王博物馆', '南越王博物館',
            'nanyue king museum', 'nanyue king museum (tomb exhibition area)', 'nanyue king museum (palace exhibition area)',
            'musee du roi de nanyue', 'музей царя наньюэ', 'museo del rey de nanyue', '남월왕박물원', 'nanyue-konig-museum',
        ),
        frozenset(('nywmuseum.org.cn', 'www.nywmuseum.org.cn', 'duc.nywmuseum.org.cn')),
    ),
    OfficialVenueRule(
        'guangzhou.chen-clan-ancestral-hall',
        'Chen Clan Ancestral Hall',
        '陈家祠',
        'https://www.gzcjc.com.cn/',
        (
            '陈家祠', '广东民间工艺博物馆', '陈家祠堂', '陳家祠',
            'chen clan ancestral hall', 'guangdong folk arts museum', 'chen clan academy',
            'temple des ancetres de la famille chen', 'храм предков клана чэнь', 'templo ancestral del clan chen', '진가사', 'ahnenhalle des chen-clans',
        ),
        frozenset(('gzcjc.com.cn', 'www.gzcjc.com.cn')),
    ),
    OfficialVenueRule(
        'shenzhen.shenzhen-museum',
        'Shenzhen Museum',
        '深圳博物馆',
        'https://www.shenzhenmuseum.com/',
        (
            '深圳博物馆', '深圳博物馆（金田路馆·历史民俗）', '深圳博物馆历史民俗馆', '深セン博物館',
            'shenzhen museum', 'shenzhen museum (jintian road branch · history and folk culture)',
            'musee de shenzhen', 'музей шэньчжэня', 'museo de shenzhen', '선전박물관', 'shenzhen-museum',
        ),
        frozenset(('shenzhenmuseum.com', 'www.shenzhenmuseum.com', 'mobile.shenzhenmuseum.com')),
    ),
    OfficialVenueRule(
        'shenzhen.mocape',
        'Shenzhen Museum of Contemporary Art and Urban Planning',
        '深圳市当代艺术与城市规划馆',
        'https://www.mocaup.com/',
        (
            '深圳市当代艺术与城市规划馆', '深圳两馆', '深圳当代艺术与城市规划馆', '深セン現代美術館',
            'shenzhen museum of contemporary art and urban planning', 'mocape', 'mocaup',
            'musee art contemporain shenzhen', 'музей современного искусства шэньчжэня', 'museo de arte contemporaneo de shenzhen', '선전 현대미술관', 'museum fur zeitgenossische kunst shenzhen',
        ),
        frozenset(('mocaup.com', 'www.mocaup.com')),
    ),
    OfficialVenueRule(
        'chengdu.sichuan-museum',
        'Sichuan Museum',
        '四川博物院',
        'https://www.scmuseum.cn/',
        (
            '四川博物院', '川博', '四川博物館',
            'sichuan museum', 'sichuan provincial museum',
            'musee du sichuan', 'музей сычуани', 'museo de sichuan', '쓰촨박물원', 'sichuan-museum',
        ),
        frozenset(('scmuseum.cn', 'www.scmuseum.cn')),
    ),
    OfficialVenueRule(
        'hangzhou.china-national-silk-museum',
        'China National Silk Museum',
        '中国丝绸博物馆',
        'https://www.chinasilkmuseum.com/cgjyy/info_6.aspx?itemid=31404',
        (
            '中国丝绸博物馆', '国丝馆', '丝绸博物馆', '中国シルク博物館',
            'china national silk museum',
            'musee national de la soie de chine', 'национальный музей шелка китая', 'museo nacional de la seda de china', '중국실크박물관', 'chinesisches seidenmuseum',
        ),
        frozenset(('chinasilkmuseum.com', 'www.chinasilkmuseum.com')),
    ),
    OfficialVenueRule(
        'guilin.elephant-trunk-hill',
        'Elephant Trunk Hill',
        '象鼻山',
        'https://www.glljsh.com/post/13772.html',
        (
            '象鼻山', '象鼻山景区', '象山公园', '象鼻山公園',
            'elephant trunk hill', 'elephant trunk hill scenic area',
            'colline de la trompe d elephant', 'холм слоновий хобот', 'colina trompa de elefante', '상비산', 'elefantenrusselhugel',
        ),
        frozenset(),
        official_url_prefixes=(
            ('www.glljsh.com', '/post/13772.html'),
            ('glljsh.com', '/post/13772.html'),
        ),
    ),
    OfficialVenueRule(
        'harbin.unit-731-museum',
        'Exhibition Hall of Evidences of Crime Committed by Unit 731',
        '侵华日军第七三一部队罪证陈列馆',
        'https://wlt.hlj.gov.cn/wlt/c114254/202508/c00_31864192.shtml',
        (
            '侵华日军第七三一部队罪证陈列馆', '731陈列馆', '731罪证陈列馆', '侵华日军第731部队罪证陈列馆', '731部隊罪証陳列館',
            'exhibition hall of evidences of crime committed by unit 731', 'unit 731 museum',
            'musee unite 731', 'музей отряда 731', 'museo unidad 731', '731부대 죄증진열관', 'einheit-731-museum',
        ),
        frozenset(),
        official_url_prefixes=(
            ('wlt.hlj.gov.cn', '/wlt/c114254/202508/c00_31864192.shtml'),
        ),
    ),
    OfficialVenueRule(
        'macau.grand-prix-museum',
        'Macao Grand Prix Museum',
        '澳门大赛车博物馆',
        'https://mgpm.macaotourism.gov.mo/',
        (
            '澳门大赛车博物馆', '大赛车博物馆', 'マカオグランプリ博物館',
            'macao grand prix museum', 'macau grand prix museum',
            'musee du grand prix de macao', 'музей гран-при макао', 'museo del gran premio de macao', '마카오 그랑프리 박물관', 'macao-grand-prix-museum',
        ),
        frozenset(('mgpm.macaotourism.gov.mo',)),
    ),
    OfficialVenueRule(
        'beijing.china-science-technology-museum',
        'China Science and Technology Museum',
        '中国科学技术馆',
        'https://cstm.org.cn/ykfw/yygp/index.html',
        (
            '中国科学技术馆', '中国科技馆', '北京科技馆', 'cstm', '中国科学技術館',
            'china science and technology museum',
            'musee des sciences et technologies de chine', 'китайский музей науки и техники', 'museo de ciencia y tecnologia de china', '중국과학기술관', 'chinesisches museum fur wissenschaft und technik',
        ),
        frozenset(('cstm.org.cn', 'www.cstm.org.cn', 'cstm.cdstm.cn')),
    ),
    OfficialVenueRule(
        'chengdu.wuhou-shrine',
        'Wuhou Shrine Museum',
        '成都武侯祠博物馆',
        'https://www.wuhouci.net.cn/pwxx',
        (
            '成都武侯祠博物馆', '武侯祠', '成都武侯祠', '武侯祠博物館',
            'wuhou shrine museum', 'wuhou temple', 'temple of marquis wu',
            'sanctuaire wuhou', 'храм ухоу', 'templo wuhou', '무후사', 'wuhou-schrein',
        ),
        frozenset(('wuhouci.net.cn', 'www.wuhouci.net.cn')),
    ),
    OfficialVenueRule(
        'nanjing.presidential-palace',
        'Presidential Palace, Nanjing',
        '南京总统府景区',
        'https://www.njztf.cn/index.sh',
        (
            '南京总统府景区', '南京总统府', '总统府', '南京総統府',
            'presidential palace, nanjing', 'nanjing presidential palace',
            'palais presidentiel de nankin', 'президентский дворец в нанкине', 'palacio presidencial de nanjing', '난징 총통부', 'prasidentenpalast nanjing',
        ),
        frozenset(('njztf.cn', 'www.njztf.cn')),
    ),
)

_GENERIC_GOV_HOSTS = frozenset((
    'english.beijing.gov.cn', 'cpc.people.com.cn', 'www.gov.cn', 'gov.cn',
    'shanghaimuseum.cn', 'www.shanghaimuseum.cn',
    'szmuseum.com', 'www.szmuseum.com',
    'hzzx.gov.cn', 'www.hzzx.gov.cn',
    'xizang.gov.cn', 'www.xizang.gov.cn', 'wlt.xizang.gov.cn',
    'lijiang.cn', 'www.lijiang.cn',
    'gz.gov.cn', 'www.gz.gov.cn', 'wglj.gz.gov.cn',
    'wtl.sz.gov.cn', 'szft.gov.cn', 'www.szft.gov.cn',
    'wwj.sc.gov.cn', 'ehangzhou.gov.cn', 'www.ehangzhou.gov.cn',
    'wglj.guilin.gov.cn', 'hlj.news.cn',
    'cq.gov.cn', 'www.cq.gov.cn',
    'glljsh.com', 'www.glljsh.com',
    'wlt.hlj.gov.cn',
    'wlj.nanjing.gov.cn',
    'zschina.nanjing.gov.cn',
    'xinhuanet.com', 'www.xinhuanet.com',
    'xhby.net', 'www.xhby.net',
    'hznews.hangzhou.com.cn',
    'ctnews.com.cn', 'www.ctnews.com.cn',
    'news.xmnn.cn', 'xmnn.cn',
    'cq.cnr.cn', 'cnr.cn', 'www.cnr.cn',
    'm.tibetcti.com', 'tibetcti.com',
))
_EXACT_ONLY_ALIASES = frozenset((
    'national museum',
    'the national museum',
    'suzhou museum',
    '苏州博物馆',
    'guangdong museum',
    'nanjing museum',
    '南博',
    'xmu',
))
_audit = logging.getLogger('cj_usage.audit')


def _load_official_only_rules() -> tuple[OfficialVenueRule, ...]:
    """Merge static 30/30 rules with all `official_only: true` / `partner_links: false` venues from `cj_fact` SSOT."""
    by_id: dict[str, OfficialVenueRule] = {rule.venue_id: rule for rule in _STATIC_OFFICIAL_ONLY_RULES}
    order: list[str] = [rule.venue_id for rule in _STATIC_OFFICIAL_ONLY_RULES]
    try:
        from cj_fact.attraction import load_rules as load_booking_rules
        doc = load_booking_rules()
    except Exception as exc:
        _audit.warning(
            'AFFILIATE_OFFICIAL_ONLY_SSOT_UNAVAILABLE error=%s fallback_count=%d',
            type(exc).__name__,
            len(_STATIC_OFFICIAL_ONLY_RULES),
        )
        return _STATIC_OFFICIAL_ONLY_RULES
    rules = doc.get('rules') if isinstance(doc, dict) else None
    if not isinstance(rules, list):
        return _STATIC_OFFICIAL_ONLY_RULES
    for item in rules:
        if not isinstance(item, dict) or not (
            item.get('partner_links', True) is False or item.get('official_only') is True
        ):
            continue
        vid = str(item.get('id') or '').strip()
        if not vid:
            continue
        names = item.get('name') or item.get('names') or {}
        if not isinstance(names, dict):
            names = {}
        name_zh = str(names.get('zh') or vid).strip()
        name_en = str(names.get('en') or name_zh).strip()
        official = item.get('official_channel') or item.get('official') or {}
        if not isinstance(official, dict):
            official = {}
        candidate_urls = [official.get('url'), *(item.get('sources') or ())]
        url = ''
        for raw_candidate in candidate_urls:
            cand = str(raw_candidate or '').strip()
            if cand.startswith('https://'):
                url = cand
                break
        existing = by_id.get(vid)
        if not url and existing is None:
            continue

        kw_list: list[str] = list(existing.keywords) if existing is not None else []
        exact_list: list[str] = list(existing.exact_keywords) if existing is not None else []
        for candidate in (name_zh, name_en, *(item.get('aliases') or ()), *(item.get('match') or ())):
            text = str(candidate or '').strip()
            if not text:
                continue
            if text.casefold() in _EXACT_ONLY_ALIASES:
                if text not in exact_list:
                    exact_list.append(text)
            elif text not in kw_list:
                kw_list.append(text)

        hosts: set[str] = set(existing.official_hosts) if existing is not None else set()
        prefixes: list[tuple[str, str]] = list(existing.official_url_prefixes) if existing is not None else []
        for raw_u in candidate_urls:
            parsed_u = urlparse(str(raw_u or ''))
            host = (parsed_u.hostname or '').casefold()
            if not host:
                continue
            bare = host[4:] if host.startswith('www.') else host
            if host in _GENERIC_GOV_HOSTS or bare in _GENERIC_GOV_HOSTS:
                path = (parsed_u.path or '').casefold()
                if path and path != '/':
                    for h_var in dict.fromkeys((host, bare, f'www.{bare}' if not bare.startswith('www.') and host.startswith('www.') else host)):
                        if (h_var, path) not in prefixes:
                            prefixes.append((h_var, path))
            else:
                hosts.add(host)
                if host.startswith('www.'):
                    hosts.add(bare)

        merged_rule = OfficialVenueRule(
            vid,
            existing.official_name_en if existing is not None else name_en,
            existing.official_name_zh if existing is not None else name_zh,
            existing.official_url if existing is not None else url,
            tuple(kw_list),
            frozenset(hosts),
            tuple(exact_list),
            tuple(prefixes),
        )
        by_id[vid] = merged_rule
        if vid not in order:
            order.append(vid)
    return tuple(by_id[vid] for vid in order)


OFFICIAL_ONLY_RULES: tuple[OfficialVenueRule, ...] = _load_official_only_rules()

OFFICIAL_ONLY_IDS: frozenset[str] = frozenset(rule.venue_id for rule in OFFICIAL_ONLY_RULES)


class UnsafeDestinationError(ValueError):
    """Raised when a destination URL is non-HTTPS or outside the partner host allowlist."""


@dataclass(frozen=True)
class AffiliateLinkResult:
    partner_id: str
    product_type: str
    url: str
    destination_url_hash: str
    sub_id: str
    affiliate_active: bool
    official_only: bool
    disclosure: str | None = None
    official_guidance_en: str | None = None
    official_guidance_zh: str | None = None


def _strip_invisible_and_diacritics(value: str) -> str:
    # Strip zero-width & invisible Unicode format controls (Cf, e.g. \u200b..\u200f, \ufeff, \u2060, \u00ad).
    cleaned = ''.join(ch for ch in value if unicodedata.category(ch) != 'Cf')
    nfkc = unicodedata.normalize('NFKC', cleaned).translate(_APOSTROPHE_FOLD_TABLE).translate(_TRAD_TO_SIMP_TABLE)
    decomposed = unicodedata.normalize('NFKD', nfkc)
    return ''.join(ch for ch in decomposed if unicodedata.category(ch) != 'Mn')


def _normalize_match_text(value: str | None) -> str:
    if not value:
        return ''
    return ' '.join(_strip_invisible_and_diacritics(value).casefold().split()).strip()


def _fold_separators(value: str) -> str:
    unwrapped = _PAREN_CHARS_RE.sub(' ', value)
    return ' '.join(_SEPARATOR_FOLD_RE.sub(' ', unwrapped).split())


def _match_forms(value: str | None) -> tuple[str, ...]:
    base = _normalize_match_text(value)
    if not base:
        return ()
    forms: list[str] = [base]
    unwrapped = ' '.join(_PAREN_CHARS_RE.sub('', base).split()).strip()
    if unwrapped and unwrapped not in forms:
        forms.append(unwrapped)
    folded = _fold_separators(base)
    if folded and folded not in forms:
        forms.append(folded)
    no_apos = folded.replace("'", '')
    if no_apos and no_apos not in forms:
        forms.append(no_apos)
    compact = no_apos.replace(' ', '')
    if compact and compact not in forms:
        forms.append(compact)
    return tuple(forms)


def _decode_to_fixed_point(value: str) -> str:
    """Iteratively unquote_plus up to _MAX_UNQUOTE_ROUNDS; fail-closed if escapes remain at cap."""
    current = value
    for _ in range(_MAX_UNQUOTE_ROUNDS):
        decoded = unquote_plus(current)
        if decoded == current:
            return current
        current = decoded
    if _PERCENT_ESCAPE_RE.search(current):
        raise UnsafeDestinationError('excessively encoded destination URL rejected')
    return current


def _host_matches_text(text: str, host: str) -> bool:
    pattern = re.compile(rf'(?<![a-z0-9-]){re.escape(host)}(?![a-z0-9-]|(?:\.[a-z0-9]))')
    return bool(pattern.search(text))


def match_official_only(
    *,
    venue_id: str | None = None,
    venue_name: str | None = None,
    destination_url: str | None = None,
) -> OfficialVenueRule | None:
    """Return the matching OfficialVenueRule if the target must stay strictly official-only."""
    vid = _normalize_match_text(venue_id)
    vname_forms = _match_forms(venue_name)
    parsed_host = ''
    parsed_path = ''
    decoded_target = ''
    target_forms: tuple[str, ...] = ()
    if destination_url:
        try:
            parsed = urlparse(destination_url)
            parsed_host = (parsed.hostname or '').casefold()
            parsed_path = _decode_to_fixed_point(parsed.path or '').casefold()
        except ValueError as exc:
            raise UnsafeDestinationError('malformed destination URL') from exc
        raw_target = f'{parsed.path} {parsed.query} {parsed.fragment}'
        decoded_raw = _decode_to_fixed_point(raw_target)
        decoded_target = _normalize_match_text(decoded_raw)
        target_forms = _match_forms(decoded_raw)

    for rule in OFFICIAL_ONLY_RULES:
        if vid and vid == rule.venue_id:
            return rule
        for official_host in rule.official_hosts:
            if parsed_host and (parsed_host == official_host or parsed_host.endswith('.' + official_host)):
                return rule
            if decoded_target and _host_matches_text(decoded_target, official_host):
                return rule
        for pref_host, pref_path in rule.official_url_prefixes:
            if parsed_host == pref_host and parsed_path.startswith(pref_path):
                return rule
            if decoded_target and pref_host in decoded_target and pref_path in decoded_target:
                return rule
        for exact_kw in rule.exact_keywords:
            norm_exact = _normalize_match_text(exact_kw)
            folded_exact = _fold_separators(norm_exact)
            if vname_forms and (norm_exact in vname_forms or folded_exact in vname_forms):
                return rule
        for kw in rule.keywords:
            norm_kw = _normalize_match_text(kw)
            folded_kw = _fold_separators(norm_kw)
            no_apos_kw = folded_kw.replace("'", '')
            compact_kw = no_apos_kw.replace(' ', '')
            kw_variants = tuple(dict.fromkeys(v for v in (norm_kw, folded_kw, no_apos_kw) if v))
            if vname_forms:
                for cand in vname_forms:
                    if rule.venue_id == 'beijing.palace-museum' and any(
                        hk in cand for hk in ('hong kong', 'hongkong', '香港', 'hkpm')
                    ):
                        continue
                    if any(kv in cand for kv in kw_variants):
                        return rule
                    if compact_kw and len(compact_kw) >= 4 and compact_kw in cand:
                        return rule
            if target_forms:
                for cand in target_forms:
                    if rule.venue_id == 'beijing.palace-museum' and any(
                        hk in cand for hk in ('hong kong', 'hongkong', '香港', 'hkpm')
                    ):
                        continue
                    if any(kv in cand or kv.replace(' ', '-') in cand for kv in kw_variants):
                        return rule
                    if compact_kw and len(compact_kw) >= 4 and compact_kw in cand:
                        return rule
    return None


def make_anonymous_sub_id(
    session_seed: str | None,
    partner_id: str,
    product_type: str,
    *,
    secret: str | None = None,
) -> str:
    """Return a 32-char lowercase hex digest with zero PII (never embeds raw user/session values).

    When secret is configured, uses HMAC-SHA256. Without a secret, always mixes a fresh random
    nonce so low-entropy seeds can never be reversed via unsalted deterministic hashing.
    """
    clean_secret = (secret or '').strip()
    if clean_secret:
        seed = session_seed if (session_seed and session_seed.strip()) else secrets.token_hex(16)
        message = f'{partner_id}:{product_type}:{seed}'.encode('utf-8')
        return hmac.new(clean_secret.encode('utf-8'), message, hashlib.sha256).hexdigest()[:32]
    nonce = secrets.token_hex(16)
    message = f'{partner_id}:{product_type}:{nonce}'.encode('utf-8')
    return hashlib.sha256(message).hexdigest()[:32]


def hash_destination_url(url: str) -> str:
    return hashlib.sha256(url.encode('utf-8')).hexdigest()


def _validate_https_host(url: str, allowed_hosts: frozenset[str]) -> str:
    try:
        parsed = urlparse(url)
        port = parsed.port
    except ValueError as exc:
        raise UnsafeDestinationError('malformed destination URL') from exc
    host = (parsed.hostname or '').casefold()
    if parsed.username is not None or parsed.password is not None:
        raise UnsafeDestinationError('destination URL must not contain userinfo')
    if port not in (None, 443):
        raise UnsafeDestinationError('destination URL must use default HTTPS port 443')
    if parsed.scheme != 'https' or not host or host not in allowed_hosts:
        raise UnsafeDestinationError(f'unsafe destination host for partner link: {host or "invalid"}')
    return url


def build_affiliate_link(
    *,
    partner_id: str,
    product_type: str,
    destination_url: str | None = None,
    venue_id: str | None = None,
    venue_name: str | None = None,
    session_seed: str | None = None,
    env: Mapping[str, str] | None = None,
    switches: CommerceSwitches | None = None,
) -> AffiliateLinkResult:
    """Build a controlled L1 affiliate link or safely degrade to public/official-only."""
    source_env = os.environ if env is None else env
    active_switches = CommerceSwitches.from_env(source_env) if switches is None else switches

    official_rule = match_official_only(
        venue_id=venue_id,
        venue_name=venue_name,
        destination_url=destination_url,
    )
    if official_rule is not None:
        sub_id = make_anonymous_sub_id(
            session_seed,
            'official',
            product_type,
            secret=source_env.get(ENV_SUB_ID_SECRET),
        )
        return AffiliateLinkResult(
            partner_id='official',
            product_type=product_type,
            url=official_rule.official_url,
            destination_url_hash=hash_destination_url(official_rule.official_url),
            sub_id=sub_id,
            affiliate_active=False,
            official_only=True,
            disclosure=None,
            official_guidance_en=(
                f'{official_rule.official_name_en} sells tickets only through its official channel; '
                'Go2China never generates third-party affiliate or ticket-sniping links.'
            ),
            official_guidance_zh=(
                f'{official_rule.official_name_zh}仅限官方渠道预约购票，Go2China 不提供任何第三方分佣或代抢票链接。'
            ),
        )

    spec = PARTNER_SPECS.get(partner_id)
    if spec is None:
        raise ValueError(f'unsupported affiliate partner: {partner_id}')

    base_url = _validate_https_host(destination_url or spec.default_url, spec.allowed_hosts)
    sub_id = make_anonymous_sub_id(
        session_seed,
        spec.partner_id,
        product_type,
        secret=source_env.get(ENV_SUB_ID_SECRET),
    )

    affiliate_id = (source_env.get(spec.env_var) or '').strip()
    switch_allows = active_switches.new_sales_allowed(spec.supplier_key, product_type, is_affiliate=True)

    # Strip any caller-injected affiliate parameters (case-insensitively) when degrading or tagging.
    parsed = urlparse(base_url)
    reserved_params = {spec.id_param.casefold(), spec.sub_id_param.casefold()}
    clean_query = [
        (k, v) for k, v in parse_qsl(parsed.query, keep_blank_values=False)
        if k.casefold() not in reserved_params
    ]

    if not switch_allows or not affiliate_id:
        plain_url = urlunparse(parsed._replace(query=urlencode(clean_query)))
        return AffiliateLinkResult(
            partner_id=spec.partner_id,
            product_type=product_type,
            url=plain_url,
            destination_url_hash=hash_destination_url(plain_url),
            sub_id=sub_id,
            affiliate_active=False,
            official_only=False,
            disclosure=None,
        )

    tagged_query = clean_query + [(spec.id_param, affiliate_id), (spec.sub_id_param, sub_id)]
    tagged_url = urlunparse(parsed._replace(query=urlencode(tagged_query)))
    return AffiliateLinkResult(
        partner_id=spec.partner_id,
        product_type=product_type,
        url=tagged_url,
        destination_url_hash=hash_destination_url(tagged_url),
        sub_id=sub_id,
        affiliate_active=True,
        official_only=False,
        disclosure=f'Partner link ({spec.display_name}): booking and payment happen on the partner site.',
    )
