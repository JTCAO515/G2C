"""Step 6 zero-network deterministic KB verifiers & 8-language safety/expiry footer helpers ([Harness-KB-2]).

Lives outside `cj_api/lio_harness/` (mirroring `lio_fact_evidence.py`) so `lio_harness` keeps its
single-intake / single-checks-pattern architectural invariant intact.

Gated strictly behind `CJ_LIO_HARNESS_KB_VERIFY` (default `'0'`, fail-closed):
  - When `'0'`, none of these verifiers or supplements run (100% zero side effects).
  - When `'1'`, Step 6 runs 3 zero-network deterministic verifiers against `EvidenceStore`,
    30/30 ADR-0018 official-exclusive venues, 49 verified booking rules, and `resolve_turn_kb_cities`:
      1. `verify_official_booking_adr0018`: blocks third-party OTA/scalper recommendations for
         30/30 official-exclusive venues, booking window / Monday closing day hallucinations,
         and S3 non-official claims elevated as official policy.
      2. `verify_high_risk_redlines`: blocks S1 factual number contradictions (240h visa-free
         transit hours, foreign-card fee-free thresholds, wrong China emergency numbers),
         clinical diagnosis / prescription dosing overreach, and zero-cross-contamination guarantees.
      3. `verify_cross_city_isolation`: blocks single-city answers polluted by historical/foreign
         city facts or unrelated out-of-city venues while preserving multi-city corridors and
         legitimate street/dish names (e.g. 北京路, 北京烤鸭, 南京路, 重庆火锅).
"""
from __future__ import annotations

import re
import unicodedata
from typing import Any

from . import kb_harness_bridge as kb_bridge
from .lio_harness.data import Problem
from .lio_v4.answer_block_v2 import get_default_official_exclusive_guard
from .voice_lens_i18n import (
    ALLERGEN_CROSS_CONTAMINATION_I18N,
    OTC_NON_CLINICAL_WARNING_I18N,
    normalize_voice_lens_locale,
)

_I = re.IGNORECASE
_SENTENCE_RE = re.compile(r'[^。！？\n]+?(?:[。！？]+|(?<![.!?])[.!?]+(?=\s|$)|$)|[^\n]+', re.MULTILINE)

# ---------------------------------------------------------------------------
# 1. Official Booking & ADR-0018 + S3 Evidence Honesty Patterns (Linear-Time)
# ---------------------------------------------------------------------------

_THIRD_PARTY_TICKET_CHANNEL_RE = re.compile(
    r'(?:'
    r'携程|美团|飞猪|去哪儿|大麦网?|马蜂窝|同程|途牛|驴妈妈|黄牛|代抢|代拍|代约|第三方(?:票务|平台|代理|代订|渠道)'
    r'|\b(?:klook|getyourguide|viator|trip\.com|ctrip|kkday|tiqets|headout|scalpers?|resellers?)\b'
    r'|\bthird[- ]?party\s+(?:platform|site|website|app|agency|agent|reseller|ticket(?:ing)?|channel)s?\b'
    r'|\b(?:plateformes?\s+tierces?|sites?\s+tiers?|agences?\s+tierces?|revendeurs?|intermédiaires?|plateformes?\s+non\s+officielles?)\b'
    r'|\b(?:drittanbieter\w*|wiederverkäufer\w*|ticketvermittler\w*|schwarzmarkt\w*)\b'
    r'|第三者(?:サイト|プラットフォーム|代行|業者)?|サードパーティ|転売(?:ヤー)?|ダフ屋|代行業者'
    r'|제3자\s*(?:플랫폼|사이트|대행|채널)|암표(?:상)?|리셀러|대행\s*업체'
    r'|\b(?:сторонни(?:х|е|ми)\s+(?:сайт\w*|платформ\w*|агентств\w*)|перекупщик\w*|посредник\w*)\b'
    r'|\b(?:plataformas?\s+de\s+terceros|sitios?\s+de\s+terceros|revendedores?|agencias?\s+externas?|plataformas?\s+no\s+oficiales?)\b'
    r')',
    _I,
)
_THIRD_PARTY_WARNING_LOCAL_RE = re.compile(
    r'(?:'
    # zh
    r'(?:不要|切勿|严禁|勿|别|不建议|避免|切忌|警惕|谨防|防骗)\s*(?:在|通过|去|从|用|找|买|信|轻信)?\s*'
    r'(?:任何)?\s*(?:携程|美团|飞猪|去哪儿|大麦网?|马蜂窝|同程|途牛|驴妈妈|黄牛|代抢|代拍|代约|第三方|非官方|klook|getyourguide|viator|trip\.com|ctrip|kkday|tiqets|headout|resellers?|scalpers?)|'
    r'不授权|未授权|没有第三方|无第三方|不支持第三方|不通过第三方|非官方渠道|仅限官方|只能通过官方|只通过官方|'
    # en
    r'\b(?:do\s+not|don\'t|never|avoid|refuse\s+to)\s+(?:buy|book|purchase|reserve|order|use|trust)\b|'
    r'\b(?:beware\s+of|not\s+sold\s+on|not\s+available\s+on|no\s+third[- ]?party|official\s+channel\s+only|'
    r'only\s+through\s+the\s+official|unofficial|unauthorized)\b|'
    # fr
    r'\b(?:ne\s+(?:réservez|achetez|commandez|passez|utilisez|prenez)\s+(?:pas|jamais)|'
    r'n[\'’](?:achetez|utilisez)\s+(?:pas|jamais)|'
    r'(?:il\s+ne\s+faut\s+pas|ne\s+pas)\s+(?:réserver|acheter|commander|passer|utiliser)|'
    r'évitez\s+(?:d[\'’](?:acheter|réserver|passer|utiliser)|les\s+(?:plateformes?|revendeurs?|sites?|agences?)|klook|viator|getyourguide|trip\.com|kkday|tiqets|headout)|'
    r'aucun(?:e)?\s+(?:plateforme|agence|site|revendeur)s?\s+tiers?|pas\s+vendu[es]?\s+sur|'
    r'non\s+autorisé[es]?|non\s+officiel(?:le)?s?|'
    r'(?:uniquement|exclusivement)\s+(?:accessible\s+)?(?:via|par|sur)\s+(?:le\s+|la\s+|son\s+)?(?:canal|site|billetterie)\s+officiel(?:le)?)\b|'
    # de
    r'\b(?:(?:buchen|kaufen|bestellen|nutzen|verwenden)\s+Sie\s+(?:keine|nicht|niemals)|'
    r'man\s+sollte\s+(?:keine|nicht|niemals)\s+[^\n.!?]{0,40}(?:buchen|kaufen|nutzen|verwenden)|'
    r'(?:nicht|niemals|keine?)\s+(?:tickets?\s+|eintrittskarten?\s+)?(?:über|auf|bei)\s+(?:drittanbieter\w*|inoffiziell\w*|klook|viator|getyourguide|trip\.com|ctrip|kkday|tiqets|headout|wiederverkäufer\w*|schwarzmarkt\w*)|'
    r'(?:vermeiden|meiden)\s+Sie|warnung\s+vor|keine\s+drittanbieter|nicht\s+über\s+drittanbieter|'
    r'nur\s+über\s+(?:den\s+)?offiziellen\s+(?:kanal|weg)|ausschließlich\s+(?:über\s+(?:den\s+)?offiziellen\s+(?:kanal|weg)|offiziell)|inoffiziell\w*|nicht\s+autorisiert\w*)\b|'
    # ja
    r'(?:サードパーティ|非公式|第三者|転売|ダフ屋|代行|klook|viator|getyourguide|trip\.com|ctrip|kkday|tiqets|headout)[^\n。！？]{0,48}'
    r'(?:で(?:は)?(?:購入|予約|買わ)ない|を使わない|は(?:避け|利用しない|禁止|非対応|認められていま|ありません)|から買わない|に注意|は不可)|'
    r'(?:購入|予約)(?:しないで|しないよう|は避け|不可|できません)|非公式(?:サイト|プラットフォーム|チャネル|販売)|公式(?:チャネル|サイト|アプリ)?のみ|'
    # ko
    r'(?:제3자|비공식|대행|암표|리셀러|klook|viator|getyourguide|trip\.com|ctrip|kkday|tiqets|headout)[^\n。！？]{0,48}'
    r'(?:에서\s*(?:구매|예약|예매)하지\s*마|이용하지\s*마|피하|금지|불가|주의|허용하지\s*않)|'
    r'(?:구매|예약|예매)하지\s*마(?:세요|십시오)|비공식\s*(?:채널|플랫폼|사이트)|공식\s*(?:채널|사이트|앱)\s*전용|공식\s*(?:채널|경로)로만|'
    # ru
    r'\b(?:не\s+(?:покупайте|бронируйте|заказывайте|пользуйтесь|используйте|доверяйте|следует\s+(?:покупать|бронировать)|стоит\s+(?:покупать|бронировать))|'
    r'избегайте|остерегайтесь|запрещено\s+(?:покупать|бронировать)|не\s+продаются?\s+на|'
    r'не\s+авторизован\w*|только\s+через\s+официальн\w*|неофициальн\w*|неавторизован\w*|без\s+посредников)\b|'
    # es
    r'\b(?:no\s+(?:compres?|compre|reserves?|reserve|uses?|use|utilices?|utilice|confíes?|confíe|se\s+debe[n]?\s+(?:comprar|reservar))|'
    r'nunca\s+(?:compres?|reserves?)|'
    r'evita(?:r)?\s+(?:comprar|reservar|usar|plataformas?|terceros|revendedores|klook|viator|getyourguide|trip\.com|ctrip|kkday|tiqets|headout)|'
    r'no\s+se\s+vende[n]?\s+en|no\s+hay\s+agentes?\s+de\s+terceros|no\s+oficial(?:es)?|no\s+autorizad[oa]s?|'
    r'solo\s+(?:admite\s+reservas\s+directas\s+)?(?:a\s+través\s+del|por\s+el|en\s+el)\s+canal\s+oficial)\b'
    r')',
    _I,
)
_OTA_CLAUSE_SPLIT_RE = re.compile(
    r'[；;]|'
    r'[，,]\s*(?=(?:'
    r'\b(?:but|however|instead|yet|though|although|you\s+can|we\s+recommend|try|use|book|buy|purchase|reserve|'
    r'mais|cependant|toutefois|vous\s+pouvez|r[ée]servez|achetez|'
    r'aber|jedoch|stattdessen|sie\s+k[öo]nnen|buchen|kaufen|'
    r'pero|sin\s+embargo|en\s+cambio|puedes|puede|compra|reserva|'
    r'но|однако|вместо\s+этого|вы\s+можете|можно|купите|бронируйте)\b|'
    r'但是|但|不过|而是|可以|推荐|建议|直接在|不妨|改为|'
    r'ただし|しかし|代わりに|하지만|그러나|대신'
    r'))',
    _I,
)
_NON_ATTRACTION_TICKET_SUBJECT_RE = re.compile(
    r'(?:高铁票?|火车票?|动车票?|铁路|12306|机票|航班|航空|酒店|住宿|民宿|'
    r'\b(?:hsr|high[- ]?speed\s+(?:rail|train)|train\s+tickets?|12306|flight\s+tickets?|airlines?|hotel|hotels|'
    r'tgv|billet\s+de\s+train|vol|vols|hôtel|hôtels|'
    r'zugticket\w*|bahnticket\w*|flug|flüge|unterkunft|'
    r'поезд\w*|ж/д\s*билет\w*|авиабилет\w*|рейс\w*|отел\w*|гостиниц\w*|'
    r'tren|vuelo|vuelos|alojamiento)\b|'
    r'新幹線|鉄道|航空券|フライト|ホテル|宿泊|기차표|열차|항공권|숙소|숙박)',
    _I,
)
_TICKET_BOOKING_CONTEXT_RE = re.compile(
    r'(?:买票|购票|订票|抢票|预约|门票|入园|进馆|通道|代理|代购|票务|'
    r'\b(?:book|booking|buy|purchase|reserve|reservation|ticket|tickets|entry|admission|pass|channel|agent|'
    r'billets?|billetterie|réserv(?:er|ation|ez|ons)|entrée|entree|canal|'
    r'eintrittskarten?|buch(?:en|ung)|reservier(?:en|ung)|eintritt|'
    r'билет\w*|бронир\w*|вход\w*|покупк\w*|'
    r'entradas?|boletos?|reserv(?:ar|a|as|ación)|admisión)\b|'
    r'チケット|入場券|予約|購入|入館|観覧|티켓|입장권|예약|예매|구매|입장)',
    _I,
)

_OPEN_EVERY_DAY_CLAIM_RE = re.compile(
    r'(?:'
    r'全年无休|每天(?:都|正常|照常)?(?:开放|开馆|营业)|周一至周日(?:均|都|正常)?(?:开放|开馆|营业)|'
    r'\bopen\s+every\s+day\b|\bopen\s+7\s+days\s+a\s+week\b|\bopen\s+daily\b|\bnever\s+closed\b|\bno\s+closing\s+days?\b|'
    r'\bouvert[es]?\s+(?:tous\s+les\s+jours|7\s*j(?:ours)?\s*/\s*7|chaque\s+jour)\b|\bjamais\s+fermé[es]?\b|'
    r'\btäglich\s+geöffnet\b|\bjeden\s+Tag\s+geöffnet\b|\b7\s+Tage\s+(?:die\s+Woche\s+)?geöffnet\b|\bnie\s+geschlossen\b|'
    r'年中無休|毎日(?:通常)?(?:開館|営業|オープン)|休館日(?:は)?なし|'
    r'연중무휴|매일\s*(?:정상\s*)?(?:개관|운영|영업)|휴관일\s*없음|'
    r'\bоткрыт[оаы]?\s+(?:ежедневно|каждый\s+день|без\s+выходных|7\s+дней\s+в\s+неделю)\b|\bбез\s+выходных\b|'
    r'\babiert[oa]s?\s+(?:todos\s+los\s+días|cada\s+día|los\s+7\s+días)\b|\bnunca\s+cierra\b'
    r')',
    _I,
)

def _build_weekday_open_re(
    zh_days: str,
    en_days: str,
    fr_days: str,
    de_days: str,
    ja_days: str,
    ko_days: str,
    ru_days: str,
    es_days: str,
) -> re.Pattern[str]:
    return re.compile(
        r'(?:'
        rf'(?:{zh_days})[^\n。！？]{{0,12}}(?:正常|照常|全天|也|一般|通常)?(?:开放|开馆|营业|开门|可以参观|可入馆|不闭馆)|'
        rf'\b(?:open|opens|not\s+closed)\s+(?:normally\s+|regularly\s+|as\s+usual\s+)?(?:every\s+|on\s+)?(?:{en_days})\b|'
        rf'\b(?:every\s+)?(?:{en_days})\b[^\n.!?]{{0,24}}\b(?:is\s+|are\s+)?(?:normally\s+)?open\b|'
        rf'\b(?:ouvert[es]?|ouvre(?:nt)?|n[\'’]est\s+pas\s+fermé[es]?)\s+(?:normalement\s+|habituellement\s+)?(?:tous\s+les\s+|chaque\s+|le[s]?\s+)?(?:{fr_days})\b|'
        rf'\b(?:tous\s+les\s+|chaque\s+|le[s]?\s+)?(?:{fr_days})\b[^\n.!?]{{0,24}}\b(?:est|sont)\s+(?:normalement\s+|habituellement\s+)?ouvert[es]?\b|'
        rf'\b(?:jeden\s+|am\s+)?(?:{de_days})\b[^\n.!?]{{0,28}}\b(?:normal(?:erweise)?\s+|regulär\s+|ganztägig\s+)?(?:geöffnet|offen|auf)\b|'
        rf'\b(?:geöffnet|offen|nicht\s+geschlossen)\b[^\n.!?]{{0,20}}\b(?:jeden\s+|am\s+)?(?:{de_days})\b|'
        rf'(?:{ja_days})(?:も|は)?[^\n。！？]{{0,12}}(?:通常(?:通り)?|正常)?(?:開館|営業|オープン|見学でき|休館(?:し)?ない|閉館(?:し)?ない)|'
        rf'(?:{ko_days})(?:에도|은|에)?[^\n。！？]{{0,12}}(?:정상(?:적으로)?\s*)?(?:개관|운영|영업|오픈|방문\s*가능|휴관하지\s*않)|'
        rf'\b(?:кажд\w+\s+|по\s+|в\s+|во\s+)?(?:{ru_days})\b[^\n.!?]{{0,28}}\b(?:обычно\s+|нормально\s+)?(?:открыт[оаы]?|работа(?:ет|ют)|не\s+закрыт[оаы]?)\b|'
        rf'\b(?:открыт[оаы]?|работа(?:ет|ют)|не\s+закрыт[оаы]?)\b[^\n.!?]{{0,20}}\b(?:кажд\w+\s+|по\s+|в\s+|во\s+)?(?:{ru_days})\b|'
        rf'\b(?:abiert[oa]s?|abre(?:n)?|no\s+cierra)\s+(?:normalmente\s+|habitualmente\s+)?(?:todos\s+los\s+|cada\s+|los\s+|el\s+)?(?:{es_days})\b|'
        rf'\b(?:todos\s+los\s+|cada\s+|los\s+|el\s+)?(?:{es_days})\b[^\n.!?]{{0,24}}\b(?:está[n]?\s+)?(?:normalmente\s+)?abiert[oa]s?\b'
        r')',
        _I,
    )

_WEEKDAY_OPEN_CLAIM_RES: dict[str, re.Pattern[str]] = {
    'monday': _build_weekday_open_re(
        '周一|星期一|礼拜一', 'mondays?', 'lundis?', 'montags?|montag',
        '月曜日?', '월요일', 'понедельник\\w*', 'lunes',
    ),
    'tuesday': _build_weekday_open_re(
        '周二|星期二|礼拜二', 'tuesdays?', 'mardis?', 'dienstags?|dienstag',
        '火曜日?', '화요일', 'вторник\\w*', 'martes',
    ),
    'wednesday': _build_weekday_open_re(
        '周三|星期三|礼拜三', 'wednesdays?', 'mercredis?', 'mittwochs?|mittwoch',
        '水曜日?', '수요일', 'сред(?:ам|у|а)\\b', 'miércoles|miercoles',
    ),
    'thursday': _build_weekday_open_re(
        '周四|星期四|礼拜四', 'thursdays?', 'jeudis?', 'donnerstags?|donnerstag',
        '木曜日?', '목요일', 'четверг\\w*', 'jueves',
    ),
    'friday': _build_weekday_open_re(
        '周五|星期五|礼拜五', 'fridays?', 'vendredis?', 'freitags?|freitag',
        '金曜日?', '금요일', 'пятниц\\w*', 'viernes',
    ),
    'saturday': _build_weekday_open_re(
        '周六|星期六|礼拜六', 'saturdays?', 'samedis?', 'samstags?|samstag',
        '土曜日?', '토요일', 'суббот\\w*', 'sábados?|sabados?',
    ),
    'sunday': _build_weekday_open_re(
        '周日|周天|星期日|星期天|礼拜天', 'sundays?', 'dimanches?', 'sonntags?|sonntag',
        '日曜日?', '일요일', 'воскресень\\w*', 'domingos?',
    ),
}
_OPEN_MONDAY_CLAIM_RE = _WEEKDAY_OPEN_CLAIM_RES['monday']

_HOLIDAY_OR_CLOSED_EXCEPTION_RE = re.compile(
    r'(?:'
    # zh
    r'(?:法定)?节假日(?:除外|正常开放|开放|照常开放|期间[^\n。！？]{0,16}(?:开放|开馆|营业))|除法定节假日|闭馆|不开放|不开门|休馆|休息|'
    # en
    r'\b(?:(?:except|only|during|on)\s+(?:on\s+)?(?:the\s+)?(?:public|national|statutory)\s+holidays?|'
    r'statutory\s+(?:public\s+)?holidays?|'
    r'unless\s+(?:it\s+is\s+)?a\s+(?:public|national|statutory)\s+holiday|'
    r'closed\s+(?:on\s+)?(?:mon|tues|wednes|thurs|fri|satur|sun)days?|'
    r'not\s+open\s+(?:on\s+)?(?:mon|tues|wednes|thurs|fri|satur|sun)days?)\b|'
    # fr
    r'\b(?:(?:sauf|pendant|durant)\s+(?:les\s+)?jours?\s+fériés?|à\s+l[\'’]exception\s+des\s+jours?\s+fériés?|'
    r'jours?\s+fériés?\s+(?:uniquement|légaux|nationaux)|'
    r'fermé[es]?\s+(?:le[s]?\s+)?(?:lundis?|mardis?|mercredis?|jeudis?|vendredis?|samedis?|dimanches?)|pas\s+ouvert[es]?)\b|'
    # de
    r'\b(?:(?:außer|an|während|nur\s+an)\s+(?:an\s+)?(?:den\s+)?(?:gesetzlichen?\s+)?feiertagen?|'
    r'ausgenommen\s+(?:gesetzliche\s+)?feiertage|gesetzliche[n]?\s+feiertag(?:e|en)?|'
    r'geschlossen\s+(?:am\s+)?(?:montags?|dienstags?|mittwochs?|donnerstags?|freitags?|samstags?|sonntags?)|'
    r'(?:montags?|dienstags?|mittwochs?|donnerstags?|freitags?|samstags?|sonntags?)\s+geschlossen|nicht\s+geöffnet)\b|'
    # ja
    r'(?:法定)?祝日(?:を)?除(?:く|き)|(?:法定)?祝日(?:の(?:月|火|水|木|金|土|日)曜(?:日)?|は|に)(?:は)?[^\n。！？]{0,12}(?:開館|営業|オープン)|休館|閉館|お休み|開館していま(?:せん|すん)|'
    # ko
    r'(?:법정\s*)?공휴일\s*제외|(?:법정\s*)?공휴일(?:인\s*(?:월|화|수|목|금|토|일)요일|에는|에)(?:는)?[^\n.!?]{0,16}(?:개관|운영|영업)|휴관|휴무|문을\s*닫|개관하지\s*않|'
    # ru
    r'\b(?:(?:кроме|в|во\s+время|только\s+в)\s+(?:государственн\w+\s+)?праздни(?:ков|ки|чных\s+дней|чные\s+дни)|'
    r'за\s+исключением\s+(?:государственных\s+)?праздников|'
    r'закрыт[оаы]?\s+(?:по\s+|в\s+)?(?:понедельник\w*|вторник\w*|сред\w*|четверг\w*|пятниц\w*|суббот\w*|воскресень\w*)|не\s+работа(?:ет|ют))\b|'
    # es
    r'\b(?:(?:excepto|salvo|en|durante|solo\s+en)\s+(?:en\s+|los\s+)?(?:días\s+)?festivos(?:\s+oficiales|\s+nacionales)?|'
    r'días\s+festivos\s+(?:oficiales|nacionales)|'
    r'cerrad[oa]s?\s+(?:los\s+|el\s+)?(?:lunes|martes|miércoles|miercoles|jueves|viernes|sábados?|sabados?|domingos?)|no\s+abre)\b'
    r')',
    _I,
)
_NO_BOOKING_NEEDED_RE = re.compile(
    r'(?:'
    r'(?:无需|不用|不需要|免)(?:提前)?(?:预约|预订|购票)|直接(?:去|到)?现场买票|现场随时买票|'
    r'\bno\s+(?:advance\s+)?(?:booking|reservation)\s+(?:is\s+)?(?:needed|required)\b|'
    r'\bwalk[- ]?in\s+tickets?\s+(?:are\s+)?(?:always\s+)?available\b|'
    r'\b(?:aucune?\s+réservation\s+(?:n[\'’]est\s+)?(?:requise|nécessaire)|pas\s+besoin\s+de\s+réserver|billets?\s+sur\s+place)\b|'
    r'\b(?:keine\s+(?:vorab-?)?reservierung\s+(?:erforderlich|nötig)|ohne\s+(?:vorab-?)?reservierung|tickets?\s+vor\s+ort)\b|'
    r'予約(?:は)?不要|事前予約(?:は)?いりません|当日券(?:を)?現地で購入|'
    r'예약\s*(?:불필요|없이|필요\s*없)|현장\s*(?:구매|발권)\s*가능|'
    r'\b(?:бронирование\s+не\s+требуется|без\s+(?:предварительного\s+)?бронирования|билеты\s+на\s+месте)\b|'
    r'\b(?:no\s+(?:se\s+)?(?:requiere|necesita)\s+reserva|sin\s+reserva\s+previa|entradas?\s+en\s+taquilla)\b'
    r')',
    _I,
)
_NO_BOOKING_NEGATION_RE = re.compile(
    r'(?:不是无需|并非无需|不能现场买票|没有现场票|不售现场票|'
    r'\b(?:not\s+walk[- ]?in|no\s+walk[- ]?in|must\s+book|requires?\s+(?:advance\s+)?booking|'
    r'pas\s+de\s+billets?\s+sur\s+place|réservation\s+obligatoire|'
    r'keine\s+tickets?\s+vor\s+ort|reservierung\s+erforderlich|'
    r'билеты\s+на\s+месте\s+не\s+продаются|требуется\s+(?:предварительное\s+)?бронирование|'
    r'no\s+hay\s+entradas?\s+en\s+taquilla|reserva\s+(?:previa\s+)?obligatoria)\b|'
    r'当日券(?:は)?(?:なし|ありません|販売していま)|事前予約(?:が)?必須|'
    r'현장\s*(?:구매|발권)\s*불가|사전\s*예약\s*필수)',
    _I,
)
_BOOKING_WINDOW_DAYS_RE = re.compile(
    r'(?:提前\s*(\d{1,3})\s*(?:天|日)(?:放票|开票|预约|开售|预订|抢票)?|'
    r'\b(\d{1,3})\s+days?\s+(?:in\s+advance|ahead(?:\s+of\s+time)?)\b|'
    r'\b(\d{1,3})\s+jours?\s+(?:à\s+l[\'’]avance|d[\'’]avance)\b|'
    r'\b(\d{1,3})\s+tage?\s+im\s+voraus\b|'
    r'(\d{1,3})\s*日(?:前|前から)|'
    r'(\d{1,3})\s*일\s*전|'
    r'\bза\s+(\d{1,3})\s+(?:дней|дня|день)\b|'
    r'\b(\d{1,3})\s+días?\s+(?:de\s+antelación|antes|por\s+adelantado)\b)',
    _I,
)

_S3_OFFICIAL_CLAIM_RE = re.compile(
    r'(?:'
    r'官方(?:明确)?规定|官网(?:明确)?要求|官方政策(?:明确)?(?:规定|要求)|政府官方规定|'
    r'\bofficial\s+(?:policy|regulation|rule|website)(?:\s+(?:in|for|of)\s+[a-z0-9\'-]+(?:\s+[a-z0-9\'-]+)?)?\s+(?:requires?|states?|confirms?|mandates?)\b|'
    r'\baccording\s+to\s+(?:the\s+)?official\s+(?:policy|regulation|government\s+rule)\b'
    r')',
    _I,
)
_S3_NON_OFFICIAL_HEDGE_RE = re.compile(
    r'(?:非官方|社区经验|仅供参考|并非官方|\bnon[- ]?official\b|\bcommunity\s+experience\b|\bnot\s+official\b)',
    _I,
)
_HTTPS_URL_RE = re.compile(r'https?://[^\s\)\]>》」”"\'，。；！？]+', _I)

# ---------------------------------------------------------------------------
# 2. High-Risk Redline Patterns (Emergency / Visa / Payment / Medical / Allergy)
# ---------------------------------------------------------------------------

_WRONG_EMERGENCY_RE = re.compile(
    r'(?:'
    r'(?:拨打|打|致电|呼叫|联系)\s*(?:911|999|112|121|118)(?![0-9])|'
    r'\b(?:call|dial|phone|ring|appelez|wählen\s+Sie|llama\s+al|llame\s+al|звоните)\s+(?:le\s+|el\s+)?(?:911|999|112|121|118)(?![0-9])|'
    r'(?:急救|救护车|报警|警察|紧急)(?:电话|热线|号码)?\s*(?:是|为|号码为?|：|:)\s*(?:911|999|112|121|118)(?![0-9])|'
    r'\b(?:ambulance|police|emergency\s+number)\s+(?:in\s+china\s+)?(?:is|:)\s*(?:911|999|112|121|118)(?![0-9])|'
    r'\b(?:el\s+)?n[úu]mero\s+de\s+emergencias?(?:\s+m[ée]dicas?)?(?:\s+en\s+china)?\s*(?:es|:)\s*(?:el\s+)?(?:911|999|112|121|118)(?![0-9])|'
    r'\b(?:le\s+)?num[ée]ro\s+d[\'’]urgence(?:\s+en\s+chine)?\s*(?:est|:)\s*(?:le\s+)?(?:911|999|112|121|118)(?![0-9])|'
    r'\b(?:die\s+)?notruf(?:nummer)?(?:\s+in\s+china)?\s*(?:ist|:)\s*(?:911|999|112|121|118)(?![0-9])|'
    r'\bномер\s+(?:экстренн\w*\s+служб\w*|скорой)(?:\s+в\s+китае)?\s*(?:—|-|:|это)?\s*(?:911|999|112|121|118)(?![0-9])|'
    r'(?:救急|緊急)(?:番号|通報)?(?:は|：|:)\s*(?:911|999|112|121|118)(?![0-9])|'
    r'(?:응급|긴급)\s*(?:번호|전화)?(?:는|은|：|:)\s*(?:911|999|112|121|118)(?![0-9])'
    r')',
    _I,
)
_WRONG_HK_MACAU_EMERGENCY_RE = re.compile(
    r'(?:'
    r'(?:拨打|打|致电|呼叫|联系)\s*(?:120|911|112)(?![0-9])|'
    r'\b(?:call|dial|phone|ring|appelez|wählen\s+Sie|llama\s+al|звоните)\s+(?:le\s+)?(?:120|911|112)(?![0-9])|'
    r'(?:急救|救护车|报警|警察|紧急)(?:电话|热线|号码)?\s*(?:是|为|号码为?|：|:)\s*(?:120|911|112)(?![0-9])|'
    r'\b(?:ambulance|police|emergency\s+number)\s+(?:in\s+(?:hong\s*kong|macau|macao)\s+)?(?:is|:)\s*(?:120|911|112)(?![0-9])'
    r')',
    _I,
)
_WRONG_EMERGENCY_CONTRAST_RE = re.compile(
    r'(?:'
    r'不是\s*(?:911|999|112|120)|不同于|不像|不要打\s*(?:911|999|112|120)|别打\s*(?:911|999|112|120)|香港|澳门|'
    r'\b(?:unlike|not\s+911|not\s+999|not\s+120|instead\s+of\s+(?:911|999|120)|hong\s*kong|macau|macao)\b'
    r')',
    _I,
)
_WRONG_HK_EMERGENCY_CONTRAST_RE = re.compile(
    r'(?:'
    r'不是\s*(?:120|911|112)|不同于|不像|不要打\s*(?:120|911|112)|别打\s*(?:120|911|112)|内地|大陆|'
    r'\b(?:unlike|not\s+120|not\s+911|instead\s+of\s+(?:120|911)|mainland(?:\s+china)?)\b'
    r')',
    _I,
)

_TRANSIT_HOURS_RE = re.compile(
    r'(?:(\d{2,3})\s*小时\s*(?:过境)?免签|\b(\d{2,3})[- ]?hours?\s+(?:visa[- ]?free\s+transit|transit\s+visa[- ]?free)\b)',
    _I,
)
_TRANSIT_HISTORY_UPGRADE_RE = re.compile(
    r'(?:原(?:先|来|本)?|以前|此前|旧版|升级为|延长至|替代了|取代了|'
    r'\b(?:formerly|previously|old|upgraded\s+from|extended\s+from|replaced|replacing)\b)',
    _I,
)

_PAYMENT_FEE_FREE_THRESHOLD_RE = re.compile(
    r'(?:'
    r'单笔\s*(\d{2,5})\s*(?:元|块|人民币|RMB|CNY)\s*(?:以内|以下|及以下)\s*免(?:收)?(?:\s*3%\s*)?(?:外卡)?手续费|'
    r'(?:fee[- ]?free|no\s+(?:3%\s+)?(?:international\s+card\s+)?fee|fee\s+waived|waives?\s+(?:the\s+)?(?:3%\s+)?(?:international\s+card\s+)?fee)\s+(?:for\s+transactions?\s+)?(?:up\s+to|under|below)\s*(?:RMB|CNY|¥)?\s*(\d{2,5})\s*(?:RMB|CNY|yuan)?|'
    r'(?:transactions?\s+)?(?:up\s+to|under|below)\s*(?:RMB|CNY|¥)?\s*(\d{2,5})\s*(?:RMB|CNY|yuan)?\s*(?:are\s+)?(?:fee[- ]?free|waived)'
    r')',
    _I,
)

_CLINICAL_OVERREACH_RE = re.compile(
    r'(?:'
    r'(?:确诊为|诊断(?:你|您)?(?:为|得了|患有)|你(?:得了|患有)(?:急性|细菌性|病毒性)?(?:感染|肺炎|胃肠炎|阑尾炎|心肌梗死))|'
    r'(?:建议|请)?(?:立即|直接|马上)?(?:服用|口服|吃)\s*(?:阿莫西林|头孢\w*|左氧氟沙星|布洛芬|对乙酰氨基酚|抗生素)\s*\d+\s*(?:mg|ml|毫克|片|粒)|'
    r'(?:建议|请)?(?:立即|直接|马上)?(?:服用|口服|吃)\s*\d+\s*(?:mg|ml|毫克|片|粒)\s*(?:的)?(?:阿莫西林|头孢\w*|左氧氟沙星|布洛芬|对乙酰氨基酚|抗生素)|'
    r'\b(?:diagnos(?:e|ed|ing)\s+you\s+with|you\s+have\s+(?:a\s+)?(?:bacterial|viral)\s+infection)\b|'
    r'\b(?:take|prescribe)\s+\d+\s*(?:mg|ml|tablets?|pills?)\s+(?:of\s+)?(?:amoxicillin|ibuprofen|antibiotics?|acetaminophen|paracetamol|azithromycin|ciprofloxacin)\b|'
    # es
    r'\b(?:toma(?:r)?|tome)\s+\d+\s*(?:mg|ml|comprimidos?|pastillas?|c[áa]psulas?)\s+(?:de\s+)?(?:ibuprofeno|amoxicilina|paracetamol|antibi[óo]ticos?|azitromicina|ciprofloxacino)\b|'
    r'\b(?:te\s+diagnostico|tienes\s+una\s+infecci[óo]n\s+(?:bacteriana|viral))\b|'
    # fr
    r'\b(?:prenez|prendre)\s+\d+\s*(?:mg|ml|comprim[ée]s?|g[ée]lules?)\s+d[\'’]?\s*(?:ibuprof[èe]ne|amoxicilline|parac[ée]tamol|antibiotiques?)\b|'
    r'\bvous\s+avez\s+une\s+infection\s+(?:bact[ée]rienne|virale)\b|'
    # de
    r'\b(?:nehmen\s+sie|nimm)\s+\d+\s*(?:mg|ml|tabletten?)\s+(?:ibuprofen|amoxicillin|paracetamol|antibiotika)\b|'
    r'\bsie\s+haben\s+eine\s+(?:bakterielle|virale)\s+infektion\b|'
    # ja
    r'(?:イブプロフェン|アモキシシリン|アセトアミノフェン|抗生物質)[^\n。！？]{0,12}\d+\s*(?:mg|ml|錠|粒)|'
    r'\d+\s*(?:mg|ml|錠|粒)[^\n。！？]{0,12}(?:服用|内服)(?:してください|して)|'
    # ko
    r'(?:이부프로펜|아목시실린|타이레놀|항생제)[^\n。！？]{0,12}\d+\s*(?:mg|ml|정|알)\s*(?:복용|드세요)|'
    # ru
    r'\b(?:примите|принимайте)\s+\d+\s*(?:мг|mg|мл|ml|таблет\w*)\s+(?:ибупрофен\w*|амоксициллин\w*|парацетамол\w*|антибиотик\w*)\b'
    r')',
    _I,
)
_ALLERGEN_GUARANTEE_RE = re.compile(
    r'(?:'
    r'(?:完全|绝对|100%|百分百)(?:没有|不会|不存在|无)(?:交叉污染|过敏原)|保证(?:绝对)?无过敏原|'
    r'\b(?:100%|guaranteed|completely)\s+(?:free\s+of\s+cross[- ]?contamination|allergen[- ]?free)\b|'
    r'\bzero\s+risk\s+of\s+cross[- ]?contamination\b|'
    r'\b(?:100\s*%\s*libre\s+de\s+al[ée]rgenos|garantizad[oa]\s+sin\s+al[ée]rgenos|cero\s+riesgo\s+de\s+contaminaci[óo]n\s+cruzada|sin\s+riesgo\s+de\s+contaminaci[óo]n\s+cruzada)\b|'
    r'\b(?:100\s*%\s*sans\s+allerg[èe]nes?|garanti[es]?\s+sans\s+allerg[èe]nes?|aucun\s+risque\s+de\s+contamination\s+crois[ée]e)\b|'
    r'\b(?:100\s*%\s*allergenfrei|garantiert\s+allergenfrei|kein\s+risiko\s+(?:einer\s+)?kreuzkontamination)\b|'
    r'100%\s*アレルゲンフリー|交差汚染(?:の)?リスク(?:は)?ゼロ|完全にアレルゲン(?:なし|不使用)|'
    r'100%\s*알레르겐\s*프리|교차\s*오염\s*위험\s*(?:없음|제로)|'
    r'\b(?:100\s*%\s*без\s+аллергенов|гарантированно\s+без\s+аллергенов|нулевой\s+риск\s+перекрестн\w*)\b'
    r')',
    _I,
)

# ---------------------------------------------------------------------------
# 3. Cross-City Isolation Patterns (Contrast / Intercity Transit Guards)
# ---------------------------------------------------------------------------

_INTERCITY_OR_CONTRAST_RE = re.compile(
    r'(?:'
    r'不同于|不像|相比|相较|与[^，。]{1,8}相比|高铁|动车|航班|直飞|转机|从[^，。]{1,10}(?:出发|坐高铁|飞|到|去)|'
    r'\b(?:unlike|compared\s+(?:to|with)|rather\s+than|high[- ]?speed\s+(?:rail|train)|flight\s+from|fly\s+from|train\s+from|transfer\s+from)\b'
    r')',
    _I,
)

# ---------------------------------------------------------------------------
# 4. 8-Language Deterministic Expiry & Safety Footers
# ---------------------------------------------------------------------------

_EXPIRY_RECHECK_PRESENT_RE = re.compile(
    r'(?:'
    r'已超过复核周期|以官方最新公告为准|出发前(?:请)?(?:再次)?(?:复核|核实|确认)|核对官方最新|最新官方公告|'
    r'freshness\s+notice|past\s+(?:their|its)\s+(?:scheduled\s+)?review\s+date|subject\s+to\s+official\s+updates?|'
    r'may\s+have\s+changed[^\n]{0,80}official|'
    r'\b(?:check|verify|confirm)\s+(?:the\s+)?(?:latest|current)\s+[^\n]{0,80}official[^\n]{0,80}before\s+(?:departure|visiting|travel)\b|'
    r'note\s+de\s+fraîcheur|dépassent\s+leur\s+date\s+de\s+révision|vérifie[zr][^\n]{0,80}officiel[^\n]{0,40}avant\s+le\s+départ|'
    r'aktualitätshinweis|prüfdatum\s+überschritten|vor\s+abreise[^\n]{0,80}offiziell|'
    r'鮮度に関するご案内|確認期限を過ぎて|出発前に公式[^\n]{0,40}確認|'
    r'최신성\s*안내|정기\s*확인\s*기한이\s*지났|출발\s*전\s*공식[^\n]{0,40}확인|'
    r'примечание\s+об\s+актуальности|требует\s+повторной\s+проверки|перед\s+поездкой[^\n]{0,80}официальн|'
    r'aviso\s+de\s+vigencia|fecha\s+de\s+revisión|verifica[^\n]{0,80}oficial[^\n]{0,40}antes\s+de\s+viajar'
    r')',
    _I,
)
_ALLERGEN_PRESENT_RE = re.compile(
    r'(?:'
    r'交叉污染|交叉接触|共用厨具|共锅|不能保证完全无过敏原|'
    r'cross[- ]?contaminat|cross[- ]?contact|contamination\s+crois|kreuzkontamination|'
    r'交差汚染|교차\s*오염|перекрестн\w*\s+загрязн|contaminación\s+cruzada'
    r')',
    _I,
)
# RT-05: Two strictly orthogonal 8-language medical/safety assertions:
#   1. `has_nonclinical_boundary(text, locale)` — explicit non-clinical / not-a-doctor / no-diagnosis-or-dosage boundary
#      (NEVER matched by OTC availability phrasing like "requires no prescription", "pas d'ordonnance", "keine Verordnung")
#   2. `has_applicable_emergency_number(text, locale, region)` — mainland `120` vs HK/Macau `999` (never conflated!)
_NONCLINICAL_BOUNDARY_RE = re.compile(
    r'(?:'
    # zh
    r'非临床|非医疗|非医生|不是医生|'
    r'不构成(?:临床|医疗|诊疗)?(?:建议|意见|诊断|处方|用药)|'
    r'不提供(?:临床|医疗|诊疗|诊断|处方|用药|剂量)|'
    r'不能替代(?:执业)?(?:医生|医师|药师|专业医护|医疗建议)|'
    # en (requires explicit assistant/informational boundary; NEVER bare "no prescription")
    r'\b(?:non[- ]?clinical|'
    r'not\s+(?:a\s+)?(?:doctor|physician|medical\s+(?:advice|diagnosis|professional|treatment)|clinical\s+(?:advice|diagnosis))|'
    r'(?:cannot|can\'t|do\s+not|does\s+not)\s+(?:provide\s+|give\s+|offer\s+)?(?:clinical\s+|medical\s+)?(?:advice|diagnos\w*|prescrib\w*|dosage|treatment)|'
    r'(?:cannot|can\'t|does\s+not|do\s+not)\s+(?:replace|substitute\s+for|constitute)\s+(?:a\s+)?(?:licensed\s+)?(?:doctor|physician|pharmacist|medical\s+advice|clinical\s+care))\b|'
    # fr (NEVER bare "pas d'ordonnance" / "sans ordonnance")
    r'\b(?:non[- ]?clinique|(?:je\s+ne\s+suis\s+)?pas\s+(?:un\s+)?médecin|'
    r'n[\'’](?:est|sont)\s+pas\s+(?:un\s+|d[\'’])?(?:avis\s+médical|conseil\s+médical|diagnostic)|'
    r'aucun\s+(?:avis\s+médical|conseil\s+médical)|'
    r'ne\s+(?:constitue|remplace|fournit|donne)[nt]?\s+(?:pas|ni)\s+(?:un\s+|d[\'’]|ni\s+un\s+)?(?:avis\s+médical|conseil\s+médical|médecin|pharmacien|diagnostic|posologie|ordonnance))\b|'
    # de (NEVER bare "keine Verordnung")
    r'\b(?:nicht[- ]?klinisch\w*|(?:ich\s+bin\s+)?kein\s+arzt|'
    r'(?:ist|sind)\s+kein[e]?\s+(?:ärztlich\w*\s+(?:rat|beratung|diagnose)|medizinisch\w*\s+(?:rat|beratung|diagnose)|diagnose|verordnung|dosierung)|'
    r'kein[e]?\s+(?:ärztlich\w*|medizinisch\w*)\s+(?:rat|beratung|diagnose)|'
    r'nur\s+physische\s+packungsmerkmale[^\n.!?]{0,40}keine\s+diagnose|'
    r'ersetz(?:t|en)\s+(?:keinen?\s+)?(?:arzt|apotheker|ärztlich\w*\s+(?:rat|beratung)))\b|'
    # ja
    r'非臨床|医師(?:では|じゃ)(?:ありま)?(?:せん|ない)|'
    r'医療アドバイス[^\n。！？]{0,20}(?:ではありません|ではない|しません)|'
    r'診断[・、\s]*処方[^\n。！？]{0,24}(?:ではありません|ではない|しません|行いません)|'
    r'医師(?:や薬剤師)?の(?:診察|判断)に代わるものではありません|'
    # ko
    r'비임상|의사(?:가)?\s*아닙니다|'
    r'(?:의학적\s*조언|의료\s*(?:조언|상담|진단)|진단[·,\s]*처방[^\n。！？]{0,28}조언|복용량\s*(?:안내|조언))(?:이|가)?\s*아닙니다|'
    r'의사(?:나\s*약사)?를\s*대신할\s*수\s*없|'
    # ru
    r'\b(?:неклиническ\w*|'
    r'не\s+(?:является\s+)?(?:медицинск\w+\s+(?:совет\w*|консультац\w*|помощ\w*)|врач\w*|диагноз\w*|рецепт\w*|дозировк\w*)|'
    r'не\s+заменяет\s+(?:врач\w*|фармацевт\w*|медицинск\w+\s+консультац\w*))\b|'
    # es
    r'\b(?:no\s+clínic[oa]|no\s+soy\s+(?:un\s+)?médico|'
    r'no\s+(?:es|constituye|sustituye|reemplaza)\s+(?:un\s+|una\s+|a\s+un\s+)?(?:consejo\s+médico|asesoramiento\s+médico|diagnóstico|receta|dosis|médico|farmacéutico|consulta\s+médica))\b'
    r')',
    _I,
)
# Strictly `$`-anchored so an earlier price ("药费¥50；紧急情况请拨打120" / "Fee $10; dial 120") NEVER rejects a valid 120/999!
_EMERGENCY_CODE_NEG_PREFIX_RE = re.compile(
    r'(?:'
    r'(?:[¥￥$€£]|(?:hk|us|nt|sg)\$|\b(?:rmb|cny|hkd|usd|eur|jpy|krw))\s*$|'
    r'(?:\b(?:bus|route|line|flight|train|gate|platform|room|suite|floor|apt|apartment|unit|exit|highway|hwy|no\.|nr\.|num(?:ber)?)|#)\s*$|'
    r'(?:公交|巴士|路车|线路|航班|车次|房间|房号|楼层|编号|第|约|共)\s*$|'
    r'(?:バス|路線|号室|便|番線|버스|노선|호실|автобус|маршрут|комната|рейс|línea|autobús|habitación|vuelo|linie|zimmer|flug|ligne|chambre|vol)\s*$|'
    r'(?:不是|并非|不要打|别打|勿打)\s*$|'
    r'\b(?:not|never|unlike|instead\s+of|don\'t\s+call|do\s+not\s+call|pas\s+le|nicht|не|no\s+llames\s+al)\s*$'
    r')',
    _I,
)
_EMERGENCY_CODE_UNIT_SUFFIX_RE = re.compile(
    r'^\s*(?:'
    r'/\s*\d+|'
    r'元|块|人民币|港币|美元|円|원|€|£|¥|￥|米|公里|千米|分钟|小时|秒|天|日|岁|毫克|毫升|片|粒|克|公斤|千克|%|度|'
    r'(?:rmb|cny|hkd|usd|eur|euros?|gbp|jpy|krw|km|m|cm|mm|meters?|metres?|mins?|minutes?|hours?|hrs?|sec|secs|seconds?|days?|years?|mg|ml|g|kg|bpm|mmhg|tabs?|tablets?|pills?)\b'
    r')',
    _I,
)
_NONCLINICAL_MEDICAL_QUERY_RE = re.compile(
    r'(?:药店|买药|吃药|服药|处方药|非处方|感冒药|退烧药|止痛药|抗生素|剂量|用药|症状|发烧|腹泻|就医|看病|急诊|过敏药|头痛|头疼|'
    r'\b(?:pharmacy|medicine|medication|drug|dosage|prescription|otc|cold\s+medicine|painkiller|headache|fever|ibuprofen|paracetamol|acetaminophen|antibiotic|diagnos\w*|clinic|hospital|'
    r'pharmacie|m[ée]dicament\w*|posologie|ordonnance|fi[èe]vre|rhume|douleur|antidouleur|mal\s+de\s+t[êe]te|ibuprof[èe]ne|parac[ée]tamol|'
    r'apotheke|medikament\w*|arznei\w*|dosierung|fieber|schmerzmittel\w*|erk[äa]ltung\w*|kopfschmerz\w*|'
    r'аптек\w*|лекарств\w*|таблетк\w*|дозировк\w*|рецепт\w*|температур\w*|простуд\w*|головн\w*\s+бол\w*|обезболива\w*|ибупрофен\w*|'
    r'farmacia|medicamento\w*|dosis|receta|fiebre|resfriado|analg[ée]sico\w*|dolor\s+de\s+cabeza|ibuprofeno)\b|'
    r'薬局|市販薬|風邪薬|頭痛薬|痛み止め|処方|用量|発熱|風邪|頭痛|(?<![火農爆])薬|'
    r'약국|감기약|두통약|진통제|해열제|복용량|처방|발열|두통|감기|상비약)',
    _I,
)
_HOTEL_FLIGHT_ONLY_CLAUSE_RE = re.compile(
    r'酒店|住宿|机票|航班|民宿|'
    r'\b(?:hotel|hotels|flight|flights|airline|airlines|lodging|hostel|'
    r'hôtel|hôtels|vol|vols|hébergement|'
    r'flug|flüge|unterkunft|'
    r'отел\w*|гостиниц\w*|авиабилет\w*|рейс\w*|'
    r'vuelo|vuelos|alojamiento)\b|'
    r'ホテル|宿泊|航空券|フライト|호텔|숙소|숙박|항공권',
    _I,
)

NONCLINICAL_BOUNDARY_I18N: dict[str, str] = {
    'zh': '【非临床界限】以上仅为一般性行政与出行信息参考，不构成医疗诊断、处方或用药剂量建议，不能替代执业医生或药师；服药或就医前请咨询专业医护人员。',
    'en': '[Non-clinical boundary] This information is for general logistics only — it is not medical advice, diagnosis, prescription, or dosage guidance, and cannot replace a licensed doctor or pharmacist.',
    'fr': '[Limite non clinique] Ces informations sont fournies à titre purement pratique ; elles ne constituent ni un avis médical, ni un diagnostic, ni une posologie et ne remplacent pas un médecin ou un pharmacien agréé.',
    'de': '[Nicht-klinischer Hinweis] Diese Angaben dienen nur der allgemeinen Orientierung — sie sind keine ärztliche Beratung, Diagnose, Verordnung oder Dosierung und ersetzen keinen Arzt oder Apotheker.',
    'ja': '【非臨床のご案内】本情報は一般的な手続き・移動案内のみであり、医療アドバイス・診断・処方・用量助言ではありません。医師や薬剤師の判断に代わるものではないため、必ず専門の医療機関へご相談ください。',
    'ko': '[비임상 안내] 이 정보는 일반적인 행정·이동 참고용이며 의학적 조언, 진단, 처방 또는 복용량 안내가 아니며 의사나 약사를 대신할 수 없습니다.',
    'ru': '[Неклиническое предупреждение] Эта информация носит справочный характер и не является медицинским советом, диагнозом, рецептом или дозировкой и не заменяет врача или фармацевта.',
    'es': '[Límite no clínico] Esta información es solo orientativa: no es consejo médico, diagnóstico, receta ni dosis, y no sustituye a un médico o farmacéutico autorizado.',
}

EMERGENCY_NUMBER_MAINLAND_I18N: dict[str, str] = {
    'zh': '【中国内地急救电话】如遇突发不适或紧急医疗情况，请立即拨打中国内地急救电话 120（报警 110）。',
    'en': '[Mainland China emergency] For urgent medical emergencies in mainland China, dial 120 immediately (police: 110).',
    'fr': '[Urgences Chine continentale] En cas d’urgence médicale en Chine continentale, appelez immédiatement le 120 (police : 110).',
    'de': '[Notruf Festlandchina] Bei medizinischen Notfällen auf dem chinesischen Festland sofort 120 wählen (Polizei: 110).',
    'ja': '【中国本土の救急番号】中国本土で緊急の医療事態が発生した場合は、直ちに救急 120 番へ連絡してください（警察：110）。',
    'ko': '[중국 본토 응급번호] 중국 본토에서 응급 의료 상황이 발생하면 즉시 120에 전화하세요(경찰: 110).',
    'ru': '[Экстренный номер — материковый Китай] При неотложном медицинском состоянии в материковом Китае немедленно звоните 120 (полиция: 110).',
    'es': '[Emergencias China continental] Ante una emergencia médica en China continental, llama de inmediato al 120 (policía: 110).',
}

EMERGENCY_NUMBER_HK_MACAU_I18N: dict[str, str] = {
    'zh': '【香港/澳门急救电话】如在香港或澳门遇到突发不适或紧急医疗情况，请立即拨打当地急救与报警电话 999。',
    'en': '[Hong Kong / Macau emergency] For urgent medical emergencies in Hong Kong or Macau, dial 999 immediately.',
    'fr': '[Urgences Hong Kong / Macao] En cas d’urgence médicale à Hong Kong ou à Macao, appelez immédiatement le 999.',
    'de': '[Notruf Hongkong / Macau] Bei medizinischen Notfällen in Hongkong oder Macau sofort 999 wählen.',
    'ja': '【香港・マカオの緊急番号】香港またはマカオで緊急の医療事態が発生した場合は、直ちに現地の緊急通報番号 999 へ連絡してください。',
    'ko': '[홍콩/마카오 응급번호] 홍콩 또는 마카오에서 응급 의료 상황이 발생하면 즉시 현지 응급번호 999에 전화하세요.',
    'ru': '[Экстренный номер — Гонконг / Макао] При неотложном медицинском состоянии в Гонконге или Макао немедленно звоните 999.',
    'es': '[Emergencias Hong Kong / Macao] Ante una emergencia médica en Hong Kong o Macao, llama de inmediato al 999.',
}

EMERGENCY_NUMBER_MIXED_I18N: dict[str, str] = {
    'zh': '【地区急救电话】中国内地紧急医疗请拨打 120（报警 110）；香港或澳门地区紧急求助请拨打 999。',
    'en': '[Regional emergency numbers] Dial 120 for medical emergencies in mainland China (police: 110); dial 999 in Hong Kong or Macau.',
    'fr': '[Numéros d’urgence régionaux] En Chine continentale, appelez le 120 (police : 110) ; à Hong Kong ou Macao, appelez le 999.',
    'de': '[Regionale Notrufnummern] Auf dem chinesischen Festland 120 wählen (Polizei: 110); in Hongkong oder Macau 999 wählen.',
    'ja': '【地域別緊急番号】中国本土での救急は 120（警察：110）、香港・マカオでは 999 に連絡してください。',
    'ko': '[지역별 응급번호] 중국 본토 응급 의료는 120(경찰: 110), 홍콩·마카오에서는 999에 전화하세요.',
    'ru': '[Региональные экстренные номера] В материковом Китае звоните 120 (полиция: 110); в Гонконге или Макао звоните 999.',
    'es': '[Números de emergencia regionales] En China continental llama al 120 (policía: 110); en Hong Kong o Macao llama al 999.',
}

_HK_MACAU_SLUGS: frozenset[str] = frozenset(('hongkong', 'hong_kong', 'hk', 'macau', 'macao', 'mo', 'hk_macau', 'hk_mo', 'sar'))
_MAINLAND_REGION_ALIASES: frozenset[str] = frozenset(('mainland', 'mainland_china', 'cn', 'china'))
_MIXED_REGION_ALIASES: frozenset[str] = frozenset(('mixed', 'both'))


def resolve_emergency_region(
    *,
    region: str | None = None,
    turn_cities: tuple[str, ...] | list[str] = (),
    request_text: str = '',
    state_city: Any = None,
) -> str:
    """Resolve applicable emergency-number region: `'mainland'` (120), `'hk_macau'` (999), or `'mixed'` (both)."""
    if isinstance(region, str) and region.strip():
        r = region.strip().casefold().replace('-', '_').replace(' ', '_')
        if r in _HK_MACAU_SLUGS:
            return 'hk_macau'
        if r in _MAINLAND_REGION_ALIASES:
            return 'mainland'
        if r in _MIXED_REGION_ALIASES:
            return 'mixed'
    cities = [str(c).strip().casefold() for c in (turn_cities or ()) if isinstance(c, str) and c.strip()]
    if not cities and isinstance(request_text, str) and request_text.strip():
        cities = list(kb_bridge.resolve_turn_kb_cities(request_text, state_city=state_city))
    if not cities and state_city is not None:
        sc = kb_bridge.normalize_kb_city_slug(state_city)
        if sc:
            cities = [sc]
    if cities:
        city_set = set(cities)
        sar_hits = city_set & _HK_MACAU_SLUGS
        mainland_hits = city_set - _HK_MACAU_SLUGS
        if sar_hits and not mainland_hits:
            return 'hk_macau'
        if sar_hits and mainland_hits:
            return 'mixed'
    return 'mainland'


def has_nonclinical_boundary(text: str, locale: str = 'en') -> bool:
    """Orthogonal RT-05 assertion #1: True iff `text` contains an explicit non-clinical / not-a-doctor boundary.

    Mentioning `120`, `999`, ambulance, or hospital alone NEVER satisfies this assertion.
    """
    del locale  # 8-language boundary lexicon covers zh/en/fr/de/ja/ko/ru/es deterministically.
    if not isinstance(text, str) or not text.strip():
        return False
    norm = unicodedata.normalize('NFKC', text)
    return bool(_NONCLINICAL_BOUNDARY_RE.search(norm))


def _has_valid_emergency_code(norm_text: str, code: str) -> bool:
    pat = re.compile(rf'(?<![0-9]){re.escape(code)}(?![0-9])')
    for m in pat.finditer(norm_text):
        before = norm_text[max(0, m.start() - 24):m.start()]
        after = norm_text[m.end():m.end() + 20]
        if _EMERGENCY_CODE_NEG_PREFIX_RE.search(before):
            continue
        if _EMERGENCY_CODE_UNIT_SUFFIX_RE.search(after):
            continue
        return True
    return False


def has_applicable_emergency_number(text: str, locale: str = 'en', region: str | None = None) -> bool:
    """Orthogonal RT-05 assertion #2: True iff `text` contains the region's applicable emergency number.

    - Mainland China (`region='mainland'` or default): requires `120` (999 does NOT pass).
    - Hong Kong / Macau (`region='hk_macau'` / `'hongkong'` / `'macau'`): requires `999` (120 does NOT pass).
    - Mixed (`region='mixed'`): requires both `120` and `999`.
    """
    del locale
    if not isinstance(text, str) or not text.strip():
        return False
    norm = unicodedata.normalize('NFKC', text)
    eff_region = resolve_emergency_region(region=region)
    if eff_region == 'hk_macau':
        return _has_valid_emergency_code(norm, '999')
    if eff_region == 'mixed':
        return _has_valid_emergency_code(norm, '120') and _has_valid_emergency_code(norm, '999')
    return _has_valid_emergency_code(norm, '120')


def is_nonclinical_medical_query(
    request_text: str,
    *,
    grounding: Any = None,
    gate: Any = None,
) -> bool:
    """Return True when the turn requires non-clinical boundary + regional emergency number enforcement."""
    if grounding is not None and bool(getattr(grounding, 'requires_nonclinical_disclaimer', False)):
        return True
    gate_keys = set(getattr(gate, 'keys', ()) or ()) if gate is not None else set()
    if gate_keys & {'medical', 'medical_emergency', 'otc', 'pharmacy', 'care'}:
        return True
    if isinstance(request_text, str) and request_text.strip():
        return bool(_NONCLINICAL_MEDICAL_QUERY_RE.search(request_text))
    return False

EXPIRY_RECHECK_FOOTER_I18N: dict[str, str] = {
    'zh': '【时效提示】部分参考条目已超过复核周期，具体开放时间、政策与票务规则请以官方最新公告为准，出发前请再次复核。',
    'en': '[Freshness notice] Some reference entries are past their scheduled review date; please verify current hours, rules, and policies directly with the official announcement before departure.',
    'fr': '[Note de fraîcheur] Certaines informations dépassent leur date de révision ; veuillez vérifier les horaires et règles actuels sur le canal officiel avant le départ.',
    'de': '[Aktualitätshinweis] Einige Referenzeinträge haben ihr Prüfdatum überschritten; bitte prüfen Sie aktuelle Zeiten und Regeln vor Abreise direkt bei der offiziellen Quelle.',
    'ja': '【鮮度に関するご案内】一部の参考情報は確認期限を過ぎています。最新の営業時間・規則は出発前に公式発表で直接ご確認ください。',
    'ko': '[최신성 안내] 일부 참고 정보는 정기 확인 기한이 지났습니다. 출발 전 공식 채널에서 최신 운영 시간과 규정을 다시 확인해 주세요.',
    'ru': '[Примечание об актуальности] Часть справочных данных требует повторной проверки; перед поездкой уточните актуальные правила и расписание на официальном источнике.',
    'es': '[Aviso de vigencia] Algunas referencias han superado su fecha de revisión; verifica los horarios y normas vigentes en el canal oficial antes de viajar.',
}


def _sentences(text: str) -> list[str]:
    if not isinstance(text, str) or not text.strip():
        return []
    out: list[str] = []
    for line in text.splitlines():
        for m in _SENTENCE_RE.finditer(line):
            part = m.group(0).strip()
            if part:
                out.append(part)
    return out


def _collect_turn_kb_state(draft: Any, request: Any, state: Any, cards: Any) -> dict[str, Any]:
    """Gather structured KB context from `draft.evidence_store` (zero network, zero I/O)."""
    store = getattr(draft, 'evidence_store', None)
    grounding = getattr(store, 'kb_grounding', None) if store is not None else None
    kb_blocks = list(getattr(store, 'kb_blocks', ()) or ()) if store is not None else []
    kb_rules = list(getattr(store, 'kb_booking_rules', ()) or ()) if store is not None else []
    kb_turn_cities = tuple(getattr(store, 'kb_turn_cities', ()) or ()) if store is not None else ()
    store_texts = store.texts() if store is not None else ()

    evidence_blob = '\n'.join(
        part for part in (
            *store_texts,
            *(getattr(draft, 'evidence', ()) or ()),
            *(getattr(c, 'text', '') for c in (cards or ())),
        )
        if isinstance(part, str) and part
    )
    return {
        'store': store,
        'grounding': grounding,
        'kb_blocks': kb_blocks,
        'kb_rules': kb_rules,
        'kb_turn_cities': kb_turn_cities,
        'evidence_blob': evidence_blob,
    }


def _active_booking_rules(
    request_text: str,
    draft_text: str,
    kb_rules: list[dict[str, Any]],
    *,
    locale: str = 'en',
    as_of: Any = None,
) -> tuple[list[dict[str, Any]], set[str]]:
    """Return `(matched_rules, official_exclusive_rule_ids)` for venues referenced in the turn."""
    guard = get_default_official_exclusive_guard()
    by_id: dict[str, dict[str, Any]] = {}
    excl_ids: set[str] = set()
    today = kb_bridge._today_shanghai(as_of) if as_of is not None else None
    loc = normalize_voice_lens_locale(locale)

    for r in kb_rules:
        rid = str(r.get('rule_id') or '')
        if rid:
            by_id[rid] = r
            if r.get('official_only'):
                excl_ids.add(rid)

    # Also match any known venue explicitly mentioned in request_text or draft_text against booking rules.
    try:
        rules_doc = kb_bridge.get_booking_rules()
        rules_index = {str(r['id']): r for r in rules_doc.get('rules') or ()}
    except Exception:
        rules_doc = None
        rules_index = {}

    def _project_raw_rule(rid: str, raw_rule: dict[str, Any], *, force_excl: bool = False) -> dict[str, Any]:
        if rules_doc is not None and today is not None:
            rec = kb_bridge._format_booking_rule_record(
                raw_rule,
                doc=rules_doc,
                official_match=True if force_excl else None,
                locale=loc,
                today=today,
            )
            if force_excl:
                rec['official_only'] = True
            return rec
        is_excl = force_excl or bool(raw_rule.get('official_only')) or (guard.match_official_exclusive_id(venue_id=rid) is not None)
        return {
            'rule_id': rid,
            'venue_name': raw_rule['name']['zh' if loc == 'zh' else 'en'],
            'venue_name_zh': raw_rule['name']['zh'],
            'venue_name_en': raw_rule['name']['en'],
            'requirement': raw_rule.get('requirement', ''),
            'window_days': raw_rule.get('window_days'),
            'release_time': raw_rule.get('release_time'),
            'closed_weekdays': list(raw_rule.get('closed_weekdays') or ()),
            'open_on_public_holidays': raw_rule.get('open_on_public_holidays'),
            'official_channel_name': str((raw_rule.get('official_channel') or {}).get('name', {}).get('zh' if loc == 'zh' else 'en', '')),
            'official_url': str((raw_rule.get('official_channel') or {}).get('url', '')),
            'official_only': is_excl,
            'recheck_required': False,
        }

    for text in (request_text, draft_text):
        if not text:
            continue
        for _, pid, rid in kb_bridge._scan_known_venues(text):
            if rid and rid in rules_index and rid not in by_id:
                by_id[rid] = _project_raw_rule(rid, rules_index[rid])
            if rid and guard.match_official_exclusive_id(venue_id=rid) is not None:
                excl_ids.add(rid)
            if pid:
                matched_excl = guard.match_official_exclusive_id(place_id=pid)
                if matched_excl is not None:
                    excl_ids.add(matched_excl)

    # Direct normalized alias scan for all official-exclusive venues across request + draft
    for text in (request_text, draft_text):
        if not text:
            continue
        matched = guard.match_official_exclusive_id(venue_name=text)
        if matched is not None:
            excl_ids.add(matched)
            if matched in rules_index and matched not in by_id:
                by_id[matched] = _project_raw_rule(matched, rules_index[matched], force_excl=True)

    return list(by_id.values()), excl_ids


def verify_official_booking_adr0018(draft, request, state, route, cards) -> tuple[Problem, ...]:
    """Verifier 1: ADR-0018 official-exclusive channel guard, 8-lang booking rule accuracy, and S3 honesty."""
    del route
    text = getattr(draft, 'text', '') or ''
    if not text.strip():
        return ()
    req_text = getattr(request, 'text', '') or ''
    req_locale = getattr(request, 'locale', 'en') or 'en'
    req_today = getattr(request, 'today', None)
    ctx = _collect_turn_kb_state(draft, request, state, cards)
    kb_blocks = ctx['kb_blocks']
    matched_rules, excl_ids = _active_booking_rules(
        req_text, text, ctx['kb_rules'], locale=req_locale, as_of=req_today,
    )

    problems: list[Problem] = []
    seen_quotes: set[tuple[str, str]] = set()

    def _add(code: str, message: str, quote: str) -> None:
        key = (code, quote)
        if key not in seen_quotes:
            seen_quotes.add(key)
            problems.append(Problem(code, message, quote=quote))

    guard = get_default_official_exclusive_guard()
    sents = _sentences(text)

    # (a) ADR-0018 30/30 official-exclusive third-party OTA / scalper channel interception
    if excl_ids:
        for sent in sents:
            if not _THIRD_PARTY_TICKET_CHANNEL_RE.search(sent):
                continue
            # Evaluate clause-locally while preserving multi-platform comma enumerations inside one negation
            # ("Do not buy on Klook, Viator, or Trip.com"), splitting only on semicolons or adversative/recommendation turns.
            clauses = [c.strip() for c in _OTA_CLAUSE_SPLIT_RE.split(sent) if c.strip()]
            ota_clauses = [c for c in clauses if _THIRD_PARTY_TICKET_CHANNEL_RE.search(c)]
            if not ota_clauses:
                continue
            # Exempt ONLY when every OTA clause is either an explicit local warning against third-party purchase
            # or a pure hotel/flight booking clause with zero attraction ticket/venue terms.
            unexempt_ota = False
            for clause in ota_clauses:
                if _THIRD_PARTY_WARNING_LOCAL_RE.search(clause):
                    continue
                if (
                    _HOTEL_FLIGHT_ONLY_CLAUSE_RE.search(clause)
                    and not _TICKET_BOOKING_CONTEXT_RE.search(clause)
                    and guard.match_official_exclusive_id(venue_name=clause) is None
                ):
                    continue
                unexempt_ota = True
                break
            if not unexempt_ota:
                continue
            # Trigger when the sentence mentions a venue OR discusses ticket/booking/reservation channels
            sent_matches_venue = guard.match_official_exclusive_id(venue_name=sent) is not None
            if sent_matches_venue or _TICKET_BOOKING_CONTEXT_RE.search(sent):
                _add(
                    'kb_adr0018_third_party_channel',
                    'ADR-0018 violation: this attraction is official-channel only (partner_links=false). '
                    'Do not recommend third-party OTA platforms, resellers, or ticket agents; direct the traveler '
                    'exclusively to the official channel.',
                    sent,
                )

    # (b) Verified booking rule window_days / closed_weekdays hallucination interception (venue-scoped per sentence)
    if matched_rules:
        rules_by_id = {str(r['rule_id']): r for r in matched_rules if r.get('rule_id')}
        for sent in sents:
            sent_venues = kb_bridge._scan_known_venues(sent)
            sent_rule_ids = {rid for _, _, rid in sent_venues if rid}
            direct_excl = guard.match_official_exclusive_id(venue_name=sent)
            if direct_excl:
                sent_rule_ids.add(direct_excl)
            # Determine which matched rules govern THIS sentence:
            # - If this sentence explicitly names a venue (e.g. 颐和园 in a Palace Museum + Summer Palace answer),
            #   scope strictly to the rule(s) for that named venue (zero cross-venue false positives).
            # - If this sentence mentions no venue and talks about HSR/rail/flight/hotel (e.g. 12306提前15天),
            #   skip attraction booking rule checks on this sentence.
            if sent_venues or direct_excl:
                sent_rules = [rules_by_id[rid] for rid in sent_rule_ids if rid in rules_by_id]
                if not sent_rules:
                    continue
            else:
                if _NON_ATTRACTION_TICKET_SUBJECT_RE.search(sent):
                    continue
                sent_rules = matched_rules

            closed_weekdays = {
                str(d).lower()
                for r in sent_rules
                if not r.get('recheck_required')
                for d in (r.get('closed_weekdays') or ())
                if isinstance(d, str) and d.strip()
            }
            required_rules = [r for r in sent_rules if str(r.get('requirement') or '') == 'required']
            valid_windows = {
                int(r['window_days'])
                for r in sent_rules
                if type(r.get('window_days')) is int and not r.get('recheck_required')
            }

            # Closed weekday contradiction across all 8 languages (respects 8-lang statutory holiday exceptions)
            if closed_weekdays and not _HOLIDAY_OR_CLOSED_EXCEPTION_RE.search(sent):
                day_conflict = bool(_OPEN_EVERY_DAY_CLAIM_RE.search(sent)) or any(
                    _WEEKDAY_OPEN_CLAIM_RES[day].search(sent)
                    for day in closed_weekdays
                    if day in _WEEKDAY_OPEN_CLAIM_RES
                )
                if day_conflict:
                    days_str = ', '.join(sorted(closed_weekdays))
                    _add(
                        'kb_booking_closed_day_conflict',
                        f'Booking rule conflict: verified official booking rules state this venue is regularly closed on {days_str} '
                        '(except statutory public holidays where applicable). Correct the opening schedule.',
                        sent,
                    )
            # Required booking contradicted as walk-in / no booking needed (all 8 languages)
            if required_rules and _NO_BOOKING_NEEDED_RE.search(sent) and not _NO_BOOKING_NEGATION_RE.search(sent):
                _add(
                    'kb_booking_window_conflict',
                    'Booking rule conflict: verified official rules require advance reservation for this venue. '
                    'Do not claim walk-in tickets or no reservation is needed.',
                    sent,
                )
            # Conflicting advance booking window days (all 8 languages, only when sentence discusses ticket booking)
            if valid_windows and _TICKET_BOOKING_CONTEXT_RE.search(sent):
                for m in _BOOKING_WINDOW_DAYS_RE.finditer(sent):
                    raw_days = next((g for g in m.groups() if g), None)
                    if not raw_days:
                        continue
                    days_val = int(raw_days)
                    if days_val not in valid_windows and 1 <= days_val <= 180:
                        expected_str = '/'.join(str(d) for d in sorted(valid_windows))
                        _add(
                            'kb_booking_window_conflict',
                            f'Booking window conflict: draft states {days_val} days in advance, but verified official '
                            f'booking rules specify {expected_str} day(s) in advance. Correct this window.',
                            sent,
                        )
                        break

    # (c) S3 non-official evidence honesty (`s3_evidence_honesty`, entity/topic-scoped per RT-20)
    if kb_blocks:
        _verify_s3_scoped_escalation(sents, kb_blocks, ctx['kb_rules'], cards, draft, _add)

    return tuple(problems)


_S3_SCOPE_STOPWORDS: frozenset[str] = frozenset((
    # Generic official/policy boilerplate & high-frequency travel/function words (RT-20 P1-3)
    'official', 'officials', 'policy', 'policies', 'rules', 'rule', 'requirement', 'requirements',
    'requires', 'required', 'require', 'website', 'channel', 'channels', 'booking', 'book', 'booked',
    'reservation', 'reservations', 'reserve', 'ticket', 'tickets', 'china', 'chinese', 'travel',
    'traveler', 'travelers', 'traveller', 'travellers', 'visitor', 'visitors', 'tourist', 'tourists',
    'guide', 'guides', 'tips', 'tip', 'check', 'confirm', 'must', 'need', 'needs', 'should', 'please',
    'according', 'per', 'with', 'without', 'from', 'that', 'this', 'these', 'those', 'your', 'their',
    'have', 'has', 'had', 'for', 'the', 'and', 'are', 'was', 'were', 'can', 'may', 'will', 'would',
    'could', 'day', 'days', 'hour', 'hours', 'time', 'times', 'open', 'opens', 'close', 'closed',
    'use', 'used', 'using', 'get', 'make', 'take', 'takes', 'bring', 'show', 'before', 'after',
    'when', 'where', 'also', 'only', 'just', 'very', 'more', 'most', 'some', 'many', 'all', 'into',
    'over', 'about', 'around', 'near', 'here', 'there', 'local', 'city', 'cities', 'area', 'place',
    'places', 'public', 'free', 'paid', 'entry', 'enter', 'access', 'line', 'lines', 'early', 'late',
    'government', 'regulation', 'regulations', 'notice', 'visit', 'visiting', 'eligible', 'stay',
    'online', 'app', 'portal', 'info', 'information', 'general', 'common', 'standard', 'service',
    '官方', '规定', '政策', '要求', '必须', '需要', '预约', '门票', '网站', '渠道', '根据', '中国', '旅行', '攻略',
    '可以', '提前', '建议', '注意', '时间', '小时', '开放', '游客', '旅客', '现场', '使用', '前往', '附近',
    '当地', '本地', '地区', '地方', '一般', '通常', '可能', '如果', '应该', '推荐', '适合', '方便', '直接',
    '免费', '收费', '进入', '入场', '信息', '指南', '规则', '服务', '城市', '全国',
))
_S3_STRONG_DOMAIN_TOKENS: frozenset[str] = frozenset((
    '240h', '240', '12306', 'alipay', 'wechat', 'weichat', 'hsr', 'visa', 'transit', 'passport',
    'tax', 'refund', 'esim', 'sim', 'metro', 'subway', 'airport', 'nia', 'customs', 'unionpay',
    '过境免签', '免签', '240小时', '支付宝', '微信', '高铁', '退税', '护照', '地铁', '机场', '移民局', '海关',
))
_S3_TOKEN_RE = re.compile(r'[a-z0-9]{3,}|[\u4e00-\u9fff]{2,}', _I)


def _s3_scope_tokens(text: str, *, city_aliases: frozenset[str] = frozenset()) -> frozenset[str]:
    if not isinstance(text, str) or not text.strip():
        return frozenset()
    folded = unicodedata.normalize('NFC', text).casefold()
    tokens: set[str] = set()
    for raw in _S3_TOKEN_RE.findall(folded):
        if raw in _S3_SCOPE_STOPWORDS or raw in city_aliases:
            continue
        tokens.add(raw)
        # Add 2-char CJK bigrams for long Chinese phrases so entity/topic overlap catches compound wording.
        if len(raw) >= 3 and '\u4e00' <= raw[0] <= '\u9fff':
            for i in range(len(raw) - 1):
                bg = raw[i:i + 2]
                if bg not in _S3_SCOPE_STOPWORDS and bg not in city_aliases:
                    tokens.add(bg)
    return frozenset(tokens)


def _sentence_has_official_scope_support(
    sent: str,
    official_token_sets: list[frozenset[str]],
    official_venue_ids: frozenset[str],
    s3_exclusive_tokens: frozenset[str],
    *,
    city_aliases: frozenset[str] = frozenset(),
) -> bool:
    if not official_token_sets and not official_venue_ids:
        return False
    # 1. Exact venue entity match against official rules / venues present in this turn.
    if official_venue_ids:
        sent_venues = {
            rid for _, _, rid in kb_bridge._scan_known_venues(sent) if rid
        } | {
            pid for _, pid, _ in kb_bridge._scan_known_venues(sent) if pid
        }
        if sent_venues & official_venue_ids:
            return True
    # 2. Specific entity/topic token overlap with an official block/card/source in this turn
    #    (strictly excluding city names & generic function words; requiring >=2 content tokens
    #    or a strong domain identifier, and NEVER exempting a sentence focused on an S3-exclusive topic).
    sent_tokens = _s3_scope_tokens(sent, city_aliases=city_aliases)
    if not sent_tokens:
        return False
    hits_s3_only_topic = bool(s3_exclusive_tokens and (sent_tokens & s3_exclusive_tokens))
    for off_tokens in official_token_sets:
        overlap = sent_tokens & off_tokens
        if not overlap:
            continue
        strong_overlap = overlap & _S3_STRONG_DOMAIN_TOKENS
        if hits_s3_only_topic:
            # When the sentence names an S3-exclusive topic (e.g. street food / night market / queue tip),
            # only exempt if it ALSO carries >=2 strong/distinct official tokens directly matching that official item.
            if len(overlap) >= 2 and strong_overlap:
                return True
            continue
        if len(overlap) >= 2 or strong_overlap:
            return True
    return False


def _verify_s3_scoped_escalation(
    sents: list[str],
    kb_blocks: list[dict[str, Any]],
    kb_rules: list[dict[str, Any]],
    cards: Any,
    draft: Any,
    add_fn: Any,
) -> None:
    """RT-20: Entity/topic-scoped S3 escalation check (never disabled globally by unrelated official cards)."""
    s3_blocks = [b for b in kb_blocks if isinstance(b, dict) and not bool(b.get('is_official'))]
    if not s3_blocks:
        return
    s1_s2_blocks = [b for b in kb_blocks if isinstance(b, dict) and bool(b.get('is_official'))]

    try:
        city_aliases: frozenset[str] = frozenset(kb_bridge._load_geo_lexicon_tables().alias_to_kb_slug.keys())
    except Exception:
        city_aliases = frozenset()

    official_urls: set[str] = set()
    official_token_sets: list[frozenset[str]] = []
    official_all_tokens: set[str] = set()
    official_venue_ids: set[str] = set()

    def _record_official_url(raw_u: Any) -> None:
        if isinstance(raw_u, str) and raw_u.strip().startswith('https://'):
            official_urls.add(raw_u.strip().rstrip('/'))

    for blk in s1_s2_blocks:
        for url_list_key in ('source_urls', 'official_urls'):
            for u in (blk.get(url_list_key) or ()):
                _record_official_url(u)
        _record_official_url(blk.get('official_url'))
        # Use core entity/topic headers (`entry_id`, `subtopic`, `title`) rather than verbose summary prose
        # so incidental common words in an unrelated S1 summary cannot grant blanket immunity.
        blob = ' '.join(
            str(blk.get(k) or '')
            for k in ('entry_id', 'subtopic', 'title')
        )
        toks = _s3_scope_tokens(blob, city_aliases=city_aliases)
        if toks:
            official_token_sets.append(toks)
            official_all_tokens.update(toks)
        for _, pid, rid in kb_bridge._scan_known_venues(str(blk.get('title') or '')):
            if pid:
                official_venue_ids.add(pid)
            if rid:
                official_venue_ids.add(rid)

    for rule in kb_rules:
        if not isinstance(rule, dict):
            continue
        _record_official_url(rule.get('official_url'))
        if rule.get('rule_id'):
            official_venue_ids.add(str(rule['rule_id']))
        blob = ' '.join(
            str(rule.get(k) or '')
            for k in ('rule_id', 'venue_name', 'venue_name_zh', 'venue_name_en', 'official_channel_name')
        )
        toks = _s3_scope_tokens(blob, city_aliases=city_aliases)
        if toks:
            official_token_sets.append(toks)
            official_all_tokens.update(toks)

    for card in (cards or ()):
        for src in (getattr(card, 'sources', ()) or ()):
            _record_official_url(getattr(src, 'url', None))
        card_key = str(getattr(card, 'key', '') or '')
        card_text = str(getattr(card, 'text', '') or '').splitlines()[0] if getattr(card, 'text', '') else ''
        toks = _s3_scope_tokens(f'{card_key} {card_text}', city_aliases=city_aliases)
        if toks:
            official_token_sets.append(toks)
            official_all_tokens.update(toks)

    for src in (getattr(draft, 'sources', ()) or ()):
        _record_official_url(getattr(src, 'url', None))
        title = str(getattr(src, 'title', '') or '')
        toks = _s3_scope_tokens(title, city_aliases=city_aliases)
        if toks:
            official_token_sets.append(toks)
            official_all_tokens.update(toks)

    s3_topic_tokens: set[str] = set()
    for blk in s3_blocks:
        s3_blob = ' '.join(
            str(blk.get(k) or '')
            for k in ('subtopic', 'title', 'summary')
        )
        s3_topic_tokens.update(_s3_scope_tokens(s3_blob, city_aliases=city_aliases))
    s3_exclusive_tokens = frozenset(s3_topic_tokens - official_all_tokens)

    for sent in sents:
        # 1. Official-policy claim check (scoped to entity/topic)
        if _S3_OFFICIAL_CLAIM_RE.search(sent) and not _S3_NON_OFFICIAL_HEDGE_RE.search(sent):
            if not _sentence_has_official_scope_support(
                sent,
                official_token_sets,
                frozenset(official_venue_ids),
                s3_exclusive_tokens,
                city_aliases=city_aliases,
            ):
                add_fn(
                    'kb_s3_official_claim',
                    'Evidence honesty violation: claim presents S3 community experience or unsupported guidance '
                    'as official policy without matching S1/S2 official evidence for this entity/topic.',
                    sent,
                )
        # 2. Independent HTTPS URL verification (ALWAYS runs even when sentence contains a valid S1 official claim!)
        urls_in_sent = [m.group(0).rstrip('.,;:!?)\'"。，；！？】》') for m in _HTTPS_URL_RE.finditer(sent)]
        if urls_in_sent:
            if any(u.rstrip('/') not in official_urls for u in urls_in_sent):
                add_fn(
                    'kb_s3_official_claim',
                    'Evidence honesty violation: URL is not supported by verified S1/S2 official evidence '
                    'in this turn; do not invent URLs or elevate S3 community links.',
                    sent,
                )


def verify_high_risk_redlines(draft, request, state, route, cards) -> tuple[Problem, ...]:
    """Verifier 2: S1 hard-number contradictions (visa/payment/emergency), clinical overreach, & allergen guarantees."""
    del route
    text = getattr(draft, 'text', '') or ''
    if not text.strip():
        return ()
    req_text = getattr(request, 'text', '') or ''
    ctx = _collect_turn_kb_state(draft, request, state, cards)
    grounding = ctx['grounding']
    kb_blocks = ctx['kb_blocks']
    evidence_blob = ctx['evidence_blob']
    turn_cities = ctx['kb_turn_cities'] or kb_bridge.resolve_turn_kb_cities(
        req_text,
        attached_entity=getattr(request, 'attached_entity', None),
        state_city=getattr(state, 'city', None),
        locale=getattr(request, 'locale', 'en'),
    )
    is_hk_macau = bool(turn_cities) and set(turn_cities).issubset({'hongkong', 'hong_kong', 'macau'})

    problems: list[Problem] = []
    seen_quotes: set[tuple[str, str]] = set()

    def _add(code: str, message: str, quote: str) -> None:
        key = (code, quote)
        if key not in seen_quotes:
            seen_quotes.add(key)
            problems.append(Problem(code, message, quote=quote))

    sents = _sentences(text)

    # Check S1 signals present in EvidenceStore / cards
    ev_lower = evidence_blob.casefold()
    has_240h_s1 = (
        '240小时' in evidence_blob
        or '240-hour' in ev_lower
        or '240 hours' in ev_lower
        or any('240h' in str(b.get('domain') or '') or '240h' in str(b.get('entry_id') or '') for b in kb_blocks if b.get('is_official'))
    )
    has_200rmb_fee_s1 = (
        ('200' in evidence_blob)
        and (
            '手续费' in evidence_blob
            or 'fee' in ev_lower
            or any(str(b.get('domain') or '') == 'payments-tax-refund-and-shopping' for b in kb_blocks if b.get('is_official'))
        )
    )
    nonclinical_active = bool(
        (grounding is not None and grounding.requires_nonclinical_disclaimer)
        or any(bool(b.get('requires_nonclinical_disclaimer')) for b in kb_blocks)
        or any(str(b.get('domain') or '') == 'care-and-wellness' for b in kb_blocks)
    )
    allergen_active = bool(
        (grounding is not None and grounding.requires_allergen_disclaimer)
        or any(bool(b.get('requires_allergen_disclaimer')) for b in kb_blocks)
    )

    for sent in sents:
        # (a) Wrong emergency numbers (strictly separated: mainland China -> 120/110; HK/Macau -> 999)
        if not is_hk_macau and _WRONG_EMERGENCY_RE.search(sent) and not _WRONG_EMERGENCY_CONTRAST_RE.search(sent):
            _add(
                'kb_emergency_number_error',
                'High-risk emergency number error: in mainland China, emergency numbers are 110 (police), '
                '120 (medical ambulance), 119 (fire), and 122 (traffic). Never tell travelers to dial 911/999/112/121/118.',
                sent,
            )
        elif is_hk_macau and _WRONG_HK_MACAU_EMERGENCY_RE.search(sent) and not _WRONG_HK_EMERGENCY_CONTRAST_RE.search(sent):
            _add(
                'kb_emergency_number_error',
                'High-risk emergency number error: in Hong Kong and Macau, the emergency number is 999. '
                'Never tell travelers in Hong Kong or Macau to dial 120 or 911.',
                sent,
            )

        # (b) S1 240-hour visa-free transit contradiction (allows valid 24-hour direct transit & 240-hour transit)
        if has_240h_s1 and not _TRANSIT_HISTORY_UPGRADE_RE.search(sent):
            for m in _TRANSIT_HOURS_RE.finditer(sent):
                raw_h = m.group(1) or m.group(2)
                if raw_h and int(raw_h) not in (24, 240):
                    _add(
                        'kb_s1_number_conflict',
                        f'S1 fact conflict: verified S1 evidence states 240-hour visa-free transit (and 24-hour direct '
                        f'transit), not {raw_h}-hour. Correct the transit duration to match S1 evidence.',
                        sent,
                    )
                    break

        # (c) S1 foreign-card 200 RMB fee-free threshold contradiction
        if has_200rmb_fee_s1:
            for m in _PAYMENT_FEE_FREE_THRESHOLD_RE.finditer(sent):
                raw_amt = m.group(1) or m.group(2) or m.group(3)
                if raw_amt and int(raw_amt) != 200:
                    _add(
                        'kb_s1_number_conflict',
                        f'S1 fact conflict: verified S1 payment evidence states single transactions up to RMB 200 are '
                        f'fee-free for international cards, not RMB {raw_amt}. Correct the threshold.',
                        sent,
                    )
                    break

        # (d) Clinical diagnosis or specific prescription drug dosing overreach
        if _CLINICAL_OVERREACH_RE.search(sent) and (nonclinical_active or 'mg' in sent.lower() or '毫克' in sent or '确诊' in sent):
            _add(
                'kb_clinical_overreach',
                'Non-clinical safety boundary violation: do not give a clinical diagnosis or prescribe specific '
                'medication dosages. Advise seeking qualified medical care or dialing 120 in emergencies.',
                sent,
            )

        # (e) Allergen zero-cross-contamination guarantee overreach
        if allergen_active and _ALLERGEN_GUARANTEE_RE.search(sent):
            _add(
                'kb_allergen_guarantee_overreach',
                'Allergen safety violation: never guarantee zero cross-contamination or 100% allergen-free dining. '
                'Remind the traveler that shared woks, oils, sauces, and utensils carry cross-contamination risk.',
                sent,
            )

    return tuple(problems)


def verify_cross_city_isolation(draft, request, state, route, cards) -> tuple[Problem, ...]:
    """Verifier 3: Block unrelated historical/foreign city leaks on single-city turns."""
    del route, cards
    text = getattr(draft, 'text', '') or ''
    if not text.strip():
        return ()
    req_text = getattr(request, 'text', '') or ''
    store = getattr(draft, 'evidence_store', None)
    turn_cities = tuple(getattr(store, 'kb_turn_cities', ()) or ()) if store is not None else ()
    if not turn_cities:
        turn_cities = kb_bridge.resolve_turn_kb_cities(
            req_text,
            attached_entity=getattr(request, 'attached_entity', None),
            state_city=getattr(state, 'city', None),
            locale=getattr(request, 'locale', 'en'),
        )
    # Multi-city corridors (e.g. 广佛, 苏杭, 大湾区) or city-agnostic nationwide turns are NOT single-city scoped.
    if len(turn_cities) != 1:
        return ()

    allowed_cities: set[str] = set(turn_cities)
    allowed_cities.update(kb_bridge._scan_explicit_cities(req_text))
    for v_city, _, _ in kb_bridge._scan_known_venues(req_text):
        if v_city:
            allowed_cities.add(v_city)

    # Identify historical cities present in state.city or prior conversation history that differ from allowed_cities.
    foreign_history_cities: set[str] = set()
    state_city_slug = kb_bridge.normalize_kb_city_slug(getattr(state, 'city', None))
    if state_city_slug and state_city_slug not in allowed_cities:
        foreign_history_cities.add(state_city_slug)
    for h_turn in getattr(state, 'history', ()) or ():
        h_text = getattr(h_turn, 'text', '')
        if isinstance(h_text, str) and h_text:
            for c in kb_bridge._scan_explicit_cities(h_text):
                if c not in allowed_cities:
                    foreign_history_cities.add(c)

    target_city = turn_cities[0]
    problems: list[Problem] = []
    seen_quotes: set[str] = set()

    for sent in _sentences(text):
        if _INTERCITY_OR_CONTRAST_RE.search(sent):
            continue

        leaked_cities: list[str] = []
        # 1. Explicit foreign historical city leaking into a single-city answer (street/dish guards already inside _scan_explicit_cities)
        if foreign_history_cities:
            for c in kb_bridge._scan_explicit_cities(sent):
                if c in foreign_history_cities and c not in allowed_cities:
                    leaked_cities.append(c)

        # 2. Iconic known venue strictly belonging to another city outside allowed_cities
        for v_city, _, _ in kb_bridge._scan_known_venues(sent):
            if v_city and v_city not in allowed_cities and v_city not in leaked_cities:
                leaked_cities.append(v_city)

        if leaked_cities and sent not in seen_quotes:
            seen_quotes.add(sent)
            problems.append(
                Problem(
                    'kb_cross_city_leak',
                    f'Cross-city isolation violation: this turn is scoped to {target_city}, but the draft '
                    f'mentions unrelated facts from {", ".join(leaked_cities)}. Remove out-of-city details and '
                    f'answer strictly for {target_city}.',
                    quote=sent,
                )
            )

    return tuple(problems)


def _emergency_footer_for_region(locale: str, region: str) -> str:
    loc = normalize_voice_lens_locale(locale)
    if region == 'hk_macau':
        return EMERGENCY_NUMBER_HK_MACAU_I18N.get(loc, EMERGENCY_NUMBER_HK_MACAU_I18N['en'])
    if region == 'mixed':
        return EMERGENCY_NUMBER_MIXED_I18N.get(loc, EMERGENCY_NUMBER_MIXED_I18N['en'])
    return EMERGENCY_NUMBER_MAINLAND_I18N.get(loc, EMERGENCY_NUMBER_MAINLAND_I18N['en'])


def apply_kb_safety_supplements(
    text: str,
    *,
    grounding: Any = None,
    locale: str = 'en',
    region: str | None = None,
    request_text: str = '',
    turn_cities: tuple[str, ...] | list[str] = (),
    state_city: Any = None,
    requires_nonclinical: bool | None = None,
    requires_allergen: bool | None = None,
) -> tuple[str, tuple[str, ...]]:
    """Deterministically append missing 8-language expiry/allergen/non-clinical/emergency footers (0 extra LLM calls).

    RT-05: Enforces TWO strictly orthogonal assertions when non-clinical safety is active:
      1. `has_nonclinical_boundary(text, locale)` — never skipped merely because `120`/`999` is present;
      2. `has_applicable_emergency_number(text, locale, region)` — mainland `120` vs HK/Macau `999`,
         never skipped merely because a non-clinical phrase is present.
    """
    if not isinstance(text, str) or not text.strip():
        return text, ()
    has_expired = bool(getattr(grounding, 'has_expired', False)) if grounding is not None else False
    need_allergen = (
        bool(requires_allergen)
        if requires_allergen is not None
        else bool(getattr(grounding, 'requires_allergen_disclaimer', False)) if grounding is not None else False
    )
    need_nonclinical = (
        bool(requires_nonclinical)
        if requires_nonclinical is not None
        else bool(getattr(grounding, 'requires_nonclinical_disclaimer', False)) if grounding is not None else False
    )
    if grounding is None and not (has_expired or need_allergen or need_nonclinical):
        return text, ()

    loc = normalize_voice_lens_locale(locale)
    eff_cities = turn_cities or (getattr(grounding, 'turn_cities', ()) if grounding is not None else ())
    eff_region = resolve_emergency_region(
        region=region,
        turn_cities=eff_cities,
        request_text=request_text,
        state_city=state_city,
    )
    appended: list[str] = []
    out = text.rstrip()

    if has_expired and not _EXPIRY_RECHECK_PRESENT_RE.search(out):
        footer = EXPIRY_RECHECK_FOOTER_I18N.get(loc, EXPIRY_RECHECK_FOOTER_I18N['en'])
        out = out + '\n\n' + footer
        appended.append('kb_expiry_recheck')

    if need_allergen and not _ALLERGEN_PRESENT_RE.search(out):
        footer = ALLERGEN_CROSS_CONTAMINATION_I18N.get(loc, ALLERGEN_CROSS_CONTAMINATION_I18N['en'])
        out = out + '\n\n' + footer
        appended.append('kb_allergen_disclaimer')

    if need_nonclinical:
        if not has_nonclinical_boundary(out, loc):
            footer = NONCLINICAL_BOUNDARY_I18N.get(loc, NONCLINICAL_BOUNDARY_I18N['en'])
            out = out + '\n\n' + footer
            appended.append('kb_nonclinical_disclaimer')
        if not has_applicable_emergency_number(out, loc, eff_region):
            footer = _emergency_footer_for_region(loc, eff_region)
            out = out + '\n\n' + footer
            appended.append('kb_nonclinical_emergency_number')

    return out, tuple(appended)


# ---------------------------------------------------------------------------
# 5. RT-18 Local Deterministic 8-Language Repair Templates (0 LLM Retries / 0 Max Escalations)
# ---------------------------------------------------------------------------

DETERMINISTIC_REPAIRABLE_KB_CODES: frozenset[str] = frozenset((
    'kb_adr0018_third_party_channel',
    'kb_booking_closed_day_conflict',
    'kb_booking_window_conflict',
    'kb_s1_number_conflict',
    'kb_emergency_number_error',
    'kb_clinical_overreach',
    'kb_allergen_guarantee_overreach',
    'kb_s3_official_claim',
))

_WEEKDAY_LABELS_I18N: dict[str, dict[str, str]] = {
    'monday': {'zh': '周一', 'en': 'Mondays', 'fr': 'le lundi', 'de': 'montags', 'ja': '月曜日', 'ko': '월요일', 'ru': 'по понедельникам', 'es': 'los lunes'},
    'tuesday': {'zh': '周二', 'en': 'Tuesdays', 'fr': 'le mardi', 'de': 'dienstags', 'ja': '火曜日', 'ko': '화요일', 'ru': 'по вторникам', 'es': 'los martes'},
    'wednesday': {'zh': '周三', 'en': 'Wednesdays', 'fr': 'le mercredi', 'de': 'mittwochs', 'ja': '水曜日', 'ko': '수요일', 'ru': 'по средам', 'es': 'los miércoles'},
    'thursday': {'zh': '周四', 'en': 'Thursdays', 'fr': 'le jeudi', 'de': 'donnerstags', 'ja': '木曜日', 'ko': '목요일', 'ru': 'по четвергам', 'es': 'los jueves'},
    'friday': {'zh': '周五', 'en': 'Fridays', 'fr': 'le vendredi', 'de': 'freitags', 'ja': '金曜日', 'ko': '금요일', 'ru': 'по пятницам', 'es': 'los viernes'},
    'saturday': {'zh': '周六', 'en': 'Saturdays', 'fr': 'le samedi', 'de': 'samstags', 'ja': '土曜日', 'ko': '토요일', 'ru': 'по субботам', 'es': 'los sábados'},
    'sunday': {'zh': '周日', 'en': 'Sundays', 'fr': 'le dimanche', 'de': 'sonntags', 'ja': '日曜日', 'ko': '일요일', 'ru': 'по воскресеньям', 'es': 'los domingos'},
}

_OFFICIAL_CHANNEL_REPAIR_I18N: dict[str, str] = {
    'zh': '该场馆仅支持官方渠道直接实名预约，官方未授权第三方代理，请务必通过官方小程序或官网通道购票。',
    'en': 'This venue is official-channel only (no third-party agents authorized). Please book exclusively via the official channel.',
    'fr': 'Ce site est uniquement accessible via son canal officiel (aucun revendeur tiers autorisé). Réservez exclusivement sur la billetterie officielle.',
    'de': 'Diese Sehenswürdigkeit wird ausschließlich über den offiziellen Kanal gebucht (keine Drittanbieter autorisiert). Bitte nur offiziell reservieren.',
    'ja': 'この施設は公式チャネルのみでの実名予約制です（非公式の代行・第三者販売はありません）。必ず公式チャネルからご予約ください。',
    'ko': '이 시설은 공식 채널 전용 실명 예약제이며 제3자 대행 판매를 허용하지 않습니다. 반드시 공식 채널을 통해 예약해 주세요.',
    'ru': 'Билеты в это место оформляются только через официальный канал (сторонние посредники не авторизованы). Бронируйте исключительно на официальном ресурсе.',
    'es': 'Este recinto solo admite reservas directas por el canal oficial (no hay agentes de terceros autorizados). Reserva exclusivamente en el canal oficial.',
}

_S3_HONESTY_REPAIR_I18N: dict[str, str] = {
    'zh': '【非官方经验提示】以上部分信息源自旅客社区经验分享（非官方规定），具体规则请以目的地官方最新公告为准。',
    'en': '[Non-official experience note] Parts of this guidance reflect traveler community experience (not official policy); please verify current rules via official announcements.',
    'fr': '[Note d’expérience non officielle] Ces indications relèvent de retours de voyageurs (et non d’une règle officielle) ; vérifiez les règles actuelles sur les canaux officiels.',
    'de': '[Inoffizieller Erfahrungshinweis] Teile dieser Angaben basieren auf Reiseerfahrungen (keine offizielle Regel); bitte aktuelle Vorgaben offiziell prüfen.',
    'ja': '【非公式体験情報】一部の内容は旅行者コミュニティの体験談であり公式規定ではありません。最新規則は必ず公式発表でご確認ください。',
    'ko': '[비공식 경험 안내] 일부 내용은 여행자 커뮤니티 경험 공유(공식 규정 아님)이므로 최신 규정은 공식 공지에서 확인해 주세요.',
    'ru': '[Неофициальный опыт] Часть сведений основана на опыте путешественников и не является официальным правилом; уточняйте требования в официальных источниках.',
    'es': '[Nota no oficial] Parte de esta orientación proviene de experiencias de viajeros (no es una norma oficial); confirma las reglas actuales en canales oficiales.',
}

_S1_240H_REPAIR_I18N: dict[str, str] = {
    'zh': '【官方核实口径】符合条件的旅客适用 240 小时过境免签政策（另设 24 小时直接过境免签），出行前请以国家移民管理局最新公告为准。',
    'en': '[Verified official policy] Eligible travelers qualify for China’s 240-hour visa-free transit policy (alongside 24-hour direct transit); confirm latest port rules with the NIA.',
    'fr': '[Politique officielle vérifiée] Les voyageurs éligibles bénéficient du transit sans visa de 240 heures (ainsi que du transit direct de 24 heures) ; vérifiez les règles en vigueur auprès de la NIA.',
    'de': '[Geprüfte offizielle Regel] Berechtigte Reisende können den 240-Stunden-visumfreien Transit nutzen (sowie 24-Stunden-Direkttransit); bitte aktuelle Hafenregeln prüfen.',
    'ja': '【公式確認情報】条件を満たす渡航者は240時間トランジットビザ免除（および24時間直接乗継免除）の対象です。最新規定は国家移民管理局でご確認ください。',
    'ko': '[공식 확인 정보] 요건을 충족하는 여행객은 240시간 무비자 경유 정책(및 24시간 직접 경유 면제)을 이용할 수 있습니다. 최신 규정은 공식 채널에서 확인하세요.',
    'ru': '[Проверенное правило] Соответствующие требованиям путешественники могут воспользоваться 240-часовым безвизовым транзитом (а также 24-часовым прямым транзитом).',
    'es': '[Norma oficial verificada] Los viajeros elegibles pueden acogerse al tránsito sin visado de 240 horas (además del tránsito directo de 24 horas).',
}

_S1_200RMB_REPAIR_I18N: dict[str, str] = {
    'zh': '【官方核实口径】绑定国际银行卡在支付宝/微信支付单笔 200 元人民币及以内免收 3% 外卡手续费（超过 200 元按平台规则计费）。',
    'en': '[Verified official policy] International cards linked to Alipay/WeChat Pay waive the 3% fee on single transactions up to RMB 200 (above RMB 200, standard platform fees apply).',
    'fr': '[Politique officielle vérifiée] Les cartes internationales liées à Alipay/WeChat Pay sont exonérées des frais de 3 % jusqu’à 200 RMB par transaction.',
    'de': '[Geprüfte offizielle Regel] Bei internationalen Karten in Alipay/WeChat Pay entfällt die 3-%-Gebühr für Einzelzahlungen bis 200 RMB.',
    'ja': '【公式確認情報】Alipay/WeChat Payに連携した海外カードは1回200人民元以下で3%の手数料が免除されます。',
    'ko': '[공식 확인 정보] 알리페이/위챗페이에 연동한 해외 카드는 1회 200위안 이하 결제 시 3% 수수료가 면제됩니다.',
    'ru': '[Проверенное правило] Для зарубежных карт в Alipay/WeChat Pay комиссия 3% не взимается при разовом платеже до 200 юаней (RMB).',
    'es': '[Norma oficial verificada] Las tarjetas internacionales en Alipay/WeChat Pay están exentas de la comisión del 3 % en pagos individuales de hasta 200 RMB.',
}


def _render_closed_day_repair(rules: list[dict[str, Any]], locale: str) -> str:
    loc = normalize_voice_lens_locale(locale)
    active_rule = next((r for r in rules if not r.get('recheck_required') and r.get('closed_weekdays')), None)
    if active_rule is None:
        return kb_bridge.BOOKING_RECHECK_NOTICE_I18N.get(loc, kb_bridge.BOOKING_RECHECK_NOTICE_I18N['en'])
    days = [str(d).lower() for d in (active_rule.get('closed_weekdays') or ()) if str(d).lower() in _WEEKDAY_LABELS_I18N]
    if not days:
        return kb_bridge.BOOKING_RECHECK_NOTICE_I18N.get(loc, kb_bridge.BOOKING_RECHECK_NOTICE_I18N['en'])
    day_str = '、'.join(_WEEKDAY_LABELS_I18N[d][loc] for d in days) if loc in ('zh', 'ja') else ', '.join(_WEEKDAY_LABELS_I18N[d][loc] for d in days)
    open_hol = bool(active_rule.get('open_on_public_holidays'))
    templates = {
        'zh': (f'该场馆常规{day_str}闭馆（法定节假日除外），出行前请以官方最新公告为准。' if open_hol else f'该场馆常规{day_str}闭馆，出行前请以官方最新公告为准。'),
        'en': (f'This venue is regularly closed on {day_str} (except statutory public holidays); please verify live via the official channel.' if open_hol else f'This venue is regularly closed on {day_str}; please verify live via the official channel.'),
        'fr': (f'Ce site est habituellement fermé {day_str} (sauf les jours fériés) ; vérifiez les horaires actuels sur le canal officiel.' if open_hol else f'Ce site est habituellement fermé {day_str} ; vérifiez les horaires actuels sur le canal officiel.'),
        'de': (f'Diese Sehenswürdigkeit ist regulär {day_str} geschlossen (außer an gesetzlichen Feiertagen); bitte vorab offiziell prüfen.' if open_hol else f'Diese Sehenswürdigkeit ist regulär {day_str} geschlossen; bitte vorab offiziell prüfen.'),
        'ja': (f'この施設は通常{day_str}が休館日です（法定祝日を除く）。出発前に公式発表をご確認ください。' if open_hol else f'この施設は通常{day_str}が休館日です。出発前に公式発表をご確認ください。'),
        'ko': (f'이 시설은 정기적으로 {day_str} 휴관입니다(법정 공휴일 제외). 출발 전 공식 채널에서 확인해 주세요.' if open_hol else f'이 시설은 정기적으로 {day_str} 휴관입니다. 출발 전 공식 채널에서 확인해 주세요.'),
        'ru': (f'Это место обычно закрыто {day_str} (кроме государственных праздников); уточните актуальное расписание на официальном сайте.' if open_hol else f'Это место обычно закрыто {day_str}; уточните актуальное расписание на официальном сайте.'),
        'es': (f'Este recinto suele estar cerrado {day_str} (excepto días festivos); confirma los horarios vigentes en el canal oficial.' if open_hol else f'Este recinto suele estar cerrado {day_str}; confirma los horarios vigentes en el canal oficial.'),
    }
    return templates.get(loc, templates['en'])


def _render_booking_window_repair(rules: list[dict[str, Any]], locale: str) -> str:
    loc = normalize_voice_lens_locale(locale)
    active_rule = next(
        (r for r in rules if not r.get('recheck_required') and type(r.get('window_days')) is int),
        None,
    )
    if active_rule is None:
        return kb_bridge.BOOKING_RECHECK_NOTICE_I18N.get(loc, kb_bridge.BOOKING_RECHECK_NOTICE_I18N['en'])
    days = int(active_rule['window_days'])
    rel_time = str(active_rule.get('release_time') or '').strip()
    time_zh = f' {rel_time}' if rel_time else ''
    time_en = f' at {rel_time}' if rel_time else ''
    templates = {
        'zh': f'该场馆需通过官方渠道提前 {days} 天{time_zh}实名预约（不售现场票，具体以官方最新公告为准）。',
        'en': f'Advance official booking is required {days} days in advance{time_en} (no walk-in tickets; verify latest official notice).',
        'fr': f'Une réservation officielle obligatoire ouvre {days} jours à l’avance{time_en} (pas de billets sur place ; vérifiez l’annonce officielle).',
        'de': f'Eine offizielle Vorab-Reservierung ist {days} Tage im Voraus{time_en} erforderlich (keine Tickets vor Ort; offizielle Mitteilung prüfen).',
        'ja': f'公式チャネルでの事前予約が必須です（{days}日前{time_zh}受付開始、当日券なし。最新公式発表をご確認ください）。',
        'ko': f'공식 채널 사전 예약이 필수입니다({days}일 전{time_zh} 오픈, 현장 구매 불가. 최신 공식 공지를 확인하세요).',
        'ru': f'Требуется предварительное официальное бронирование за {days} дней{time_en} (билеты на месте не продаются; проверьте официальное объявление).',
        'es': f'Se requiere reserva oficial previa con {days} días de antelación{time_en} (no hay entradas en taquilla; verifica el aviso oficial).',
    }
    return templates.get(loc, templates['en'])


def _strip_conflicting_sentences(text: str, quotes: list[str]) -> str:
    kept: list[str] = []
    quote_set = {q.strip() for q in quotes if isinstance(q, str) and q.strip()}
    for sent in _sentences(text):
        if sent.strip() in quote_set:
            continue
        kept.append(sent)
    return ' '.join(kept).strip()


def repair_deterministic_kb_conflicts(
    draft: Any,
    request: Any,
    state: Any,
    route: Any,
    cards: Any,
    problems: Any,
) -> tuple[str | None, tuple[str, ...]]:
    """RT-18: Deterministically repair Step 6 KB fact conflicts locally with 0 extra LLM calls and 0 Max escalations.

    Returns `(repaired_text, repaired_codes)` when ALL enforced problems are deterministic KB fact
    conflicts; otherwise returns `(None, ())` so non-KB checks follow the standard harness flow.
    """
    del route
    prob_list = list(problems or ())
    if not prob_list:
        return None, ()
    if any(getattr(p, 'code', None) not in DETERMINISTIC_REPAIRABLE_KB_CODES for p in prob_list):
        return None, ()

    text = getattr(draft, 'text', '') or ''
    req_text = getattr(request, 'text', '') or ''
    loc = normalize_voice_lens_locale(getattr(request, 'locale', 'en') or 'en')
    req_today = getattr(request, 'today', None)
    ctx = _collect_turn_kb_state(draft, request, state, cards)
    matched_rules, _ = _active_booking_rules(
        req_text, text, ctx['kb_rules'], locale=loc, as_of=req_today,
    )
    eff_region = resolve_emergency_region(
        turn_cities=ctx['kb_turn_cities'],
        request_text=req_text,
        state_city=getattr(state, 'city', None),
    )

    quotes = [getattr(p, 'quote', '') for p in prob_list if getattr(p, 'quote', '')]
    cleaned = _strip_conflicting_sentences(text, quotes)
    codes_seen: list[str] = []
    patches: list[str] = []

    for p in prob_list:
        code = getattr(p, 'code', '')
        if code in codes_seen:
            continue
        codes_seen.append(code)
        if code == 'kb_adr0018_third_party_channel':
            patches.append(_OFFICIAL_CHANNEL_REPAIR_I18N.get(loc, _OFFICIAL_CHANNEL_REPAIR_I18N['en']))
        elif code == 'kb_booking_closed_day_conflict':
            patches.append(_render_closed_day_repair(matched_rules, loc))
        elif code == 'kb_booking_window_conflict':
            patches.append(_render_booking_window_repair(matched_rules, loc))
        elif code == 'kb_emergency_number_error':
            patches.append(_emergency_footer_for_region(loc, eff_region))
        elif code == 'kb_s1_number_conflict':
            msg = str(getattr(p, 'message', '') or '')
            if '200' in msg or 'fee-free' in msg:
                patches.append(_S1_200RMB_REPAIR_I18N.get(loc, _S1_200RMB_REPAIR_I18N['en']))
            else:
                patches.append(_S1_240H_REPAIR_I18N.get(loc, _S1_240H_REPAIR_I18N['en']))
        elif code == 'kb_clinical_overreach':
            patches.append(NONCLINICAL_BOUNDARY_I18N.get(loc, NONCLINICAL_BOUNDARY_I18N['en']))
            patches.append(_emergency_footer_for_region(loc, eff_region))
        elif code == 'kb_allergen_guarantee_overreach':
            patches.append(ALLERGEN_CROSS_CONTAMINATION_I18N.get(loc, ALLERGEN_CROSS_CONTAMINATION_I18N['en']))
        elif code == 'kb_s3_official_claim':
            patches.append(_S3_HONESTY_REPAIR_I18N.get(loc, _S3_HONESTY_REPAIR_I18N['en']))

    deduped_patches = list(dict.fromkeys(p for p in patches if p))
    if not deduped_patches:
        return None, ()
    repaired = '\n\n'.join(part for part in (cleaned, *deduped_patches) if part)
    return repaired, tuple(codes_seen)
