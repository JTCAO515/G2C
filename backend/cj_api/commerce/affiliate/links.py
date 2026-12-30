"""L1 controlled affiliate link builder, anonymous sub_id generator, and officialOnly guard.

Design rules (ADR-0018 sections 2.5, 3, 4.1):
  - All affiliate IDs come exclusively from environment variables.
  - When commerce/affiliate switches are off OR a partner's affiliate ID is unset, return the
    plain public URL with zero tracking params and affiliate_active=False.
  - Every generated sub_id is an anonymous HMAC-SHA256 / SHA-256 hex digest with zero PII.
  - Official-only venues (Palace Museum / Forbidden City, National Museum of China, Chairman
    Mao Memorial Hall, Tian'anmen Rostrum & Square, Shaanxi History Museum) ALWAYS return their
    official booking URL with official_only=True and affiliate_active=False.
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
    '經': '经', '線': '线',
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


# Complete 10/10 static official-only venue rules (aligned 1:1 with `cj_fact` `partner_links: false` SSOT
# and `HardenedOfficialNeutralityGate`, including 8-locale + Traditional/Simplified + parenthetical aliases).
_STATIC_OFFICIAL_ONLY_RULES: tuple[OfficialVenueRule, ...] = (
    OfficialVenueRule(
        'beijing.palace-museum',
        'The Palace Museum',
        '故宫博物院',
        'https://ticket.dpm.org.cn/',
        (
            '故宫', '故宫博物院', '紫禁城', 'palace museum', 'forbidden city', 'palacemuseum', 'forbiddencity',
            'verbotene stadt', 'palastmuseum peking', 'palastmuseum',
            'cite interdite', 'musee du palais', 'ciudad prohibida', 'museo del palacio',
            'запретный город', 'дворец гугун', 'гугун',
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
            'chairman mao memorial hall', 'chairman mao memorial', 'chairman mao mausoleum',
            'mao mausoleum', 'mausoleum of mao zedong', 'mao zedong memorial hall',
            'mausoleum mao zedongs', 'mausolee de mao zedong', 'mausoleo de mao zedong',
            'мавзолей мао цзэдуна', '마오쩌둥 기념당', '모주석 기념당',
        ),
        frozenset(),
        official_url_prefixes=(('cpc.people.com.cn', '/gb/143527/143528'),),
    ),
    OfficialVenueRule(
        'beijing.tiananmen-rostrum',
        "Tian'anmen Rostrum",
        '天安门城楼',
        'https://www.tiananmenchenglou.com/',
        (
            '天安门城楼', '天安门楼',
            'tiananmen rostrum', "tian'anmen rostrum", 'tiananmen gate tower', "tian'anmen gate tower",
            'tiananmen-tor', 'tribune am tiananmen', 'tribune de tiananmen', "tribune de tian'anmen",
            'tribuna de tiananmen', 'трибуна тяньаньмэнь', '천안문 성루', '톈안먼 성루',
        ),
        frozenset(('tiananmenchenglou.com', 'www.tiananmenchenglou.com')),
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
            'площадь тяньаньмэнь', '천안문 광장', '톈안먼 광장',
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
            'residenz des prinzen gong', 'prinz-gong-palast',
            'residence du prince gong', 'palais du prince gong',
            'mansion del principe gong', 'дворец князя гуна',
            '공왕부', '공왕부 박물관',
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
            'shaanxi-geschichtsmuseum', 'geschichtsmuseum shaanxi',
            "musee d'histoire du shaanxi", 'museo de historia de shaanxi',
            'исторический музей шэньси', '산시역사박물관', '섬서역사박물관',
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
            'beilin-museum', 'stelenwald-museum',
            'musee de la foret de steles', 'museo del bosque de estelas',
            'музей бэйлинь', 'лес стел', '시안 비림박물관', '비림박물관',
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
            'chengdu museum', 'chengdumuseum', 'chengdu-museum',
            'musee de chengdu', 'museo de chengdu', 'музей чэнду',
            '청두박물관', '청두 박물관',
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
            'shanghai museum east', 'shanghai museum (east)', 'shanghai museum east wing',
            'shanghaimuseumeast', 'shanghai-museum ost',
            'musee de shanghai est', 'museo de shanghai este',
            'шанхайский музей восточный корпус', 'шанхайский музей (восточный корпус)',
            '상하이박물관 동관', '상하이 박물관 동관',
        ),
        frozenset(('reservation.shanghaimuseum.net', 'shanghaimuseum.net')),
        official_url_prefixes=(
            ('shanghaimuseum.cn', '/mu/frontend/pg/service/visit-east'),
            ('www.shanghaimuseum.cn', '/mu/frontend/pg/service/visit-east'),
        ),
    ),
)

_GENERIC_GOV_HOSTS = frozenset((
    'english.beijing.gov.cn', 'cpc.people.com.cn', 'www.gov.cn', 'gov.cn',
    'shanghaimuseum.cn', 'www.shanghaimuseum.cn',
    'szmuseum.com', 'www.szmuseum.com',
    'hzzx.gov.cn', 'www.hzzx.gov.cn',
    'xizang.gov.cn', 'www.xizang.gov.cn', 'wlt.xizang.gov.cn',
    'lijiang.cn', 'www.lijiang.cn',
    'gz.gov.cn', 'www.gz.gov.cn',
    'cq.gov.cn', 'www.cq.gov.cn',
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
))
_audit = logging.getLogger('cj_usage.audit')


def _load_official_only_rules() -> tuple[OfficialVenueRule, ...]:
    """Merge static 10/10 rules with all `partner_links: false` venues & aliases from `cj_fact` SSOT."""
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
        if not isinstance(item, dict) or item.get('partner_links', True) is not False:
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
            if vname_forms and norm_exact in vname_forms:
                return rule
        for kw in rule.keywords:
            norm_kw = _normalize_match_text(kw)
            folded_kw = _fold_separators(norm_kw)
            no_apos_kw = folded_kw.replace("'", '')
            compact_kw = no_apos_kw.replace(' ', '')
            kw_variants = tuple(dict.fromkeys(v for v in (norm_kw, folded_kw, no_apos_kw) if v))
            if vname_forms:
                for cand in vname_forms:
                    if any(kv in cand for kv in kw_variants):
                        return rule
                    if compact_kw and len(compact_kw) >= 4 and compact_kw in cand:
                        return rule
            if target_forms:
                for cand in target_forms:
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
