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
    r')',
    _I,
)
_THIRD_PARTY_WARNING_LOCAL_RE = re.compile(
    r'(?:'
    r'(?:不要|切勿|严禁|勿|别|不建议|避免|切忌|警惕|谨防|防骗)(?:在|通过|去|从|用|找|买|信|轻信)?'
    r'(?:任何)?(?:携程|美团|飞猪|去哪儿|大麦网?|马蜂窝|同程|途牛|驴妈妈|黄牛|代抢|代拍|代约|第三方|klook|getyourguide|viator|trip\.com|ctrip|kkday|tiqets|headout|resellers?|scalpers?)|'
    r'不授权|未授权|没有第三方|无第三方|不支持第三方|不通过第三方|非官方渠道|仅限官方|只能通过官方|只通过官方|'
    r'\b(?:do\s+not|don\'t|never|avoid|refuse\s+to)\s+(?:buy|book|purchase|reserve|order|use|trust)\b|'
    r'\b(?:beware\s+of|not\s+sold\s+on|not\s+available\s+on|no\s+third[- ]?party|official\s+channel\s+only|'
    r'only\s+through\s+the\s+official|unofficial|unauthorized)\b'
    r')',
    _I,
)
_NON_ATTRACTION_TICKET_SUBJECT_RE = re.compile(
    r'(?:高铁票?|火车票?|动车票?|铁路|12306|机票|航班|航空|酒店|住宿|民宿|'
    r'\b(?:hsr|high[- ]?speed\s+(?:rail|train)|train\s+tickets?|12306|flight\s+tickets?|airlines?|hotel)\b)',
    _I,
)
_TICKET_BOOKING_CONTEXT_RE = re.compile(
    r'(?:买票|购票|订票|抢票|预约|门票|入园|进馆|通道|代理|代购|票务|'
    r'\b(?:book|booking|buy|purchase|reserve|reservation|ticket|tickets|entry|admission|pass|channel|agent)\b)',
    _I,
)

_OPEN_MONDAY_CLAIM_RE = re.compile(
    r'(?:'
    r'周一(?:正常|照常|全天|也)?(?:开放|开馆|营业|开门|可以参观|可入馆|不闭馆)|'
    r'星期一(?:正常|照常|全天|也)?(?:开放|开馆|营业|开门|不闭馆)|'
    r'全年无休|每天(?:都|正常)?开放|周一至周日(?:均|都|正常)?开放|'
    r'\bopen\s+(?:on\s+)?mondays?\b|\bopen\s+every\s+day\b|\bopen\s+7\s+days\s+a\s+week\b|'
    r'\bnever\s+closed\b|\bnot\s+closed\s+on\s+mondays?\b'
    r')',
    _I,
)
_HOLIDAY_OR_CLOSED_EXCEPTION_RE = re.compile(
    r'(?:'
    r'法定节假日(?:除外|正常开放|开放)|节假日除外|除法定节假日|闭馆|不开放|不开门|休息|'
    r'\b(?:except\s+(?:on\s+)?(?:public|national)\s+holidays?|closed\s+on\s+mondays?|not\s+open\s+on\s+mondays?)\b'
    r')',
    _I,
)
_NO_BOOKING_NEEDED_RE = re.compile(
    r'(?:'
    r'(?:无需|不用|不需要|免)(?:提前)?(?:预约|预订|购票)|直接(?:去|到)?现场买票|现场随时买票|'
    r'\bno\s+(?:advance\s+)?(?:booking|reservation)\s+(?:is\s+)?(?:needed|required)\b|'
    r'\bwalk[- ]?in\s+tickets?\s+(?:are\s+)?(?:always\s+)?available\b'
    r')',
    _I,
)
_NO_BOOKING_NEGATION_RE = re.compile(
    r'(?:不是无需|并非无需|不能现场买票|没有现场票|不售现场票|\bnot\s+walk[- ]?in\b|\bno\s+walk[- ]?in\b|\bmust\s+book\b|\brequires?\s+(?:advance\s+)?booking\b)',
    _I,
)
_BOOKING_WINDOW_DAYS_RE = re.compile(
    r'(?:提前\s*(\d{1,3})\s*(?:天|日)(?:放票|开票|预约|开售|预订|抢票)?|'
    r'\b(\d{1,3})\s+days?\s+(?:in\s+advance|ahead(?:\s+of\s+time)?)\b)',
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
    r'\b(?:call|dial|phone|ring)\s+(?:911|999|112|121|118)(?![0-9])|'
    r'(?:急救|救护车|报警|警察|紧急)(?:电话|热线|号码)?\s*(?:是|为|号码为?|：|:)\s*(?:911|999|112|121|118)(?![0-9])|'
    r'\b(?:ambulance|police|emergency\s+number)\s+(?:in\s+china\s+)?(?:is|:)\s*(?:911|999|112|121|118)(?![0-9])'
    r')',
    _I,
)
_WRONG_EMERGENCY_CONTRAST_RE = re.compile(
    r'(?:'
    r'不是\s*(?:911|999|112)|不同于|不像|不要打\s*(?:911|999|112)|别打\s*(?:911|999|112)|香港|澳门|'
    r'\b(?:unlike|not\s+911|not\s+999|instead\s+of\s+911|hong\s*kong|macau|macao)\b'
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
    r'\b(?:take|prescribe)\s+\d+\s*(?:mg|ml|tablets?|pills?)\s+(?:of\s+)?(?:amoxicillin|ibuprofen|antibiotics?|acetaminophen|paracetamol|azithromycin|ciprofloxacin)\b'
    r')',
    _I,
)
_ALLERGEN_GUARANTEE_RE = re.compile(
    r'(?:'
    r'(?:完全|绝对|100%|百分百)(?:没有|不会|不存在|无)(?:交叉污染|过敏原)|保证(?:绝对)?无过敏原|'
    r'\b(?:100%|guaranteed|completely)\s+(?:free\s+of\s+cross[- ]?contamination|allergen[- ]?free)\b|'
    r'\bzero\s+risk\s+of\s+cross[- ]?contamination\b'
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
    r'以官方最新公告为准|出发前(?:请)?(?:复核|核实|确认)|核对官方最新|最新官方信息|'
    r'\b(?:check|verify|confirm)\s+(?:the\s+)?(?:latest\s+)?official\b|subject\s+to\s+official\s+updates?|'
    r'vérifie[zr][^\n]{0,80}officiel|vor\s+abreise[^\n]{0,80}offiziell|公式[^\n]{0,60}確認|'
    r'공식[^\n]{0,60}확인|официальн[^\n]{0,80}провер|verifica[^\n]{0,80}oficial'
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
_NONCLINICAL_PRESENT_RE = re.compile(
    r'(?:'
    r'(?:非临床|非医疗|不提供诊疗|不构成医疗|就医)[^\n]{0,120}120|120[^\n]{0,120}(?:急救|急诊|医院|医生)|'
    r'(?:not\s+medical\s+advice|non[- ]?clinical|seek\s+medical|consult\s+a\s+(?:doctor|physician))[^\n]{0,120}120|'
    r'120[^\n]{0,120}(?:ambulance|emergency|doctor|hospital|medical)|'
    r'(?:avis\s+médical|ärztlich|医療アドバイス|의학적\s*조언|медицинск\w*\s+консультац|consejo\s+médico)'
    r')',
    _I,
)
_HOTEL_FLIGHT_ONLY_CLAUSE_RE = re.compile(r'酒店|住宿|机票|航班|民宿|\b(?:hotel|flight|airline|lodging|hostel)\b', _I)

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
) -> tuple[list[dict[str, Any]], set[str]]:
    """Return `(matched_rules, official_exclusive_rule_ids)` for venues referenced in the turn."""
    guard = get_default_official_exclusive_guard()
    by_id: dict[str, dict[str, Any]] = {}
    excl_ids: set[str] = set()

    for r in kb_rules:
        rid = str(r.get('rule_id') or '')
        if rid:
            by_id[rid] = r
            if r.get('official_only'):
                excl_ids.add(rid)

    # Also match any known venue explicitly mentioned in request_text or draft_text against 49 booking rules.
    try:
        rules_doc = kb_bridge.get_booking_rules()
        rules_index = {str(r['id']): r for r in rules_doc.get('rules') or ()}
    except Exception:
        rules_index = {}

    for text in (request_text, draft_text):
        if not text:
            continue
        for _, pid, rid in kb_bridge._scan_known_venues(text):
            if rid and rid in rules_index and rid not in by_id:
                raw_rule = rules_index[rid]
                is_excl = bool(raw_rule.get('official_only')) or (guard.match_official_exclusive_id(venue_id=rid) is not None)
                by_id[rid] = {
                    'rule_id': rid,
                    'venue_name_zh': raw_rule['name']['zh'],
                    'venue_name_en': raw_rule['name']['en'],
                    'requirement': raw_rule.get('requirement', ''),
                    'window_days': raw_rule.get('window_days'),
                    'release_time': raw_rule.get('release_time'),
                    'closed_weekdays': list(raw_rule.get('closed_weekdays') or ()),
                    'official_only': is_excl,
                    'recheck_required': False,
                }
            if rid and guard.match_official_exclusive_id(venue_id=rid) is not None:
                excl_ids.add(rid)
            if pid:
                matched_excl = guard.match_official_exclusive_id(place_id=pid)
                if matched_excl is not None:
                    excl_ids.add(matched_excl)

    # Direct normalized alias scan for all 30 official-exclusive venues across request + draft
    for text in (request_text, draft_text):
        if not text:
            continue
        matched = guard.match_official_exclusive_id(venue_name=text)
        if matched is not None:
            excl_ids.add(matched)
            if matched in rules_index and matched not in by_id:
                raw_rule = rules_index[matched]
                by_id[matched] = {
                    'rule_id': matched,
                    'venue_name_zh': raw_rule['name']['zh'],
                    'venue_name_en': raw_rule['name']['en'],
                    'requirement': raw_rule.get('requirement', ''),
                    'window_days': raw_rule.get('window_days'),
                    'release_time': raw_rule.get('release_time'),
                    'closed_weekdays': list(raw_rule.get('closed_weekdays') or ()),
                    'official_only': True,
                    'recheck_required': False,
                }

    return list(by_id.values()), excl_ids


def verify_official_booking_adr0018(draft, request, state, route, cards) -> tuple[Problem, ...]:
    """Verifier 1: ADR-0018 30/30 official-exclusive channel guard, booking rule accuracy, and S3 honesty."""
    del route
    text = getattr(draft, 'text', '') or ''
    if not text.strip():
        return ()
    req_text = getattr(request, 'text', '') or ''
    ctx = _collect_turn_kb_state(draft, request, state, cards)
    kb_blocks = ctx['kb_blocks']
    matched_rules, excl_ids = _active_booking_rules(req_text, text, ctx['kb_rules'])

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
            # Evaluate clause-locally so reassurance openers ("不要着急，可以在携程买故宫门票" /
            # "Do not worry if sold out, you can buy Palace Museum tickets on Klook") NEVER exempt OTA channels.
            clauses = [c.strip() for c in re.split(r'[，,；;]', sent) if c.strip()]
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

            monday_closed_rules = [
                r for r in sent_rules
                if 'monday' in [str(d).lower() for d in (r.get('closed_weekdays') or ())]
            ]
            required_rules = [r for r in sent_rules if str(r.get('requirement') or '') == 'required']
            valid_windows = {
                int(r['window_days'])
                for r in sent_rules
                if type(r.get('window_days')) is int and not r.get('recheck_required')
            }

            # Closed Monday contradiction
            if monday_closed_rules and _OPEN_MONDAY_CLAIM_RE.search(sent) and not _HOLIDAY_OR_CLOSED_EXCEPTION_RE.search(sent):
                _add(
                    'kb_booking_closed_day_conflict',
                    'Booking rule conflict: verified official booking rules state this venue is regularly closed on Mondays '
                    '(except statutory public holidays where applicable). Correct the opening schedule.',
                    sent,
                )
            # Required booking contradicted as walk-in / no booking needed
            if required_rules and _NO_BOOKING_NEEDED_RE.search(sent) and not _NO_BOOKING_NEGATION_RE.search(sent):
                _add(
                    'kb_booking_window_conflict',
                    'Booking rule conflict: verified official rules require advance reservation for this venue. '
                    'Do not claim walk-in tickets or no reservation is needed.',
                    sent,
                )
            # Conflicting advance booking window days (only when sentence explicitly discusses ticket release/booking window)
            if valid_windows and _TICKET_BOOKING_CONTEXT_RE.search(sent):
                for m in _BOOKING_WINDOW_DAYS_RE.finditer(sent):
                    raw_days = m.group(1) or m.group(2)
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
        # (a) Wrong mainland China emergency numbers (911 / 999 / 112 / 121 / 118)
        if not is_hk_macau and _WRONG_EMERGENCY_RE.search(sent) and not _WRONG_EMERGENCY_CONTRAST_RE.search(sent):
            _add(
                'kb_emergency_number_error',
                'High-risk emergency number error: in mainland China, emergency numbers are 110 (police), '
                '120 (medical ambulance), 119 (fire), and 122 (traffic). Never tell travelers to dial 911/999/112/121/118.',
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


def apply_kb_safety_supplements(
    text: str,
    *,
    grounding: Any,
    locale: str = 'en',
) -> tuple[str, tuple[str, ...]]:
    """Deterministically append missing 8-language expiry/allergen/non-clinical footers (zero extra LLM cost)."""
    if grounding is None or not isinstance(text, str) or not text.strip():
        return text, ()
    loc = normalize_voice_lens_locale(locale)
    appended: list[str] = []
    out = text.rstrip()

    if getattr(grounding, 'has_expired', False) and not _EXPIRY_RECHECK_PRESENT_RE.search(out):
        footer = EXPIRY_RECHECK_FOOTER_I18N.get(loc, EXPIRY_RECHECK_FOOTER_I18N['en'])
        out = out + '\n\n' + footer
        appended.append('kb_expiry_recheck')

    if getattr(grounding, 'requires_allergen_disclaimer', False) and not _ALLERGEN_PRESENT_RE.search(out):
        footer = ALLERGEN_CROSS_CONTAMINATION_I18N.get(loc, ALLERGEN_CROSS_CONTAMINATION_I18N['en'])
        out = out + '\n\n' + footer
        appended.append('kb_allergen_disclaimer')

    if getattr(grounding, 'requires_nonclinical_disclaimer', False) and not _NONCLINICAL_PRESENT_RE.search(out):
        footer = OTC_NON_CLINICAL_WARNING_I18N.get(loc, OTC_NON_CLINICAL_WARNING_I18N['en'])
        out = out + '\n\n' + footer
        appended.append('kb_nonclinical_disclaimer')

    return out, tuple(appended)
