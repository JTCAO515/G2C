"""15-city GPS audio-guide context injector & collapsible post-call summary card for Call Lio.

Build 115-B (#2969):
  - Safely loads verified 15-city / 39-tour / 336-waypoint facts (with true 8-language overlays on
    all 15 city flagship routes) from ``knowledge/audio-guides/`` via ``audio_guide.load_kb33_audio_guide_corpus``.
  - Strictly rejects path traversal (``..``, ``/``, ``\\``, NUL, percent-encoding) and invalid IDs
    before touching any corpus index.
  - Injects a bounded, control-stripped, prompt-injection-safe system context snippet so travelers
    can click "Ask Lio" mid-tour (pausing $0 pre-recorded GPS audio), get grounded Q&A, and resume.
  - Builds the single collapsible post-call summary card (Spec §2.2.4) carrying duration, active vs
    standby breakdown, confirmed changes, pending drafts, linked official cards, and optional
    PII-redacted transcript summary — with ZERO raw audio storage and ZERO PII in logs.
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
import logging
from pathlib import Path
import re
from types import MappingProxyType
from typing import Any, Literal, Mapping, Sequence
import unicodedata

from .audio_guide import (
    AudioGuideError,
    KB33AudioGuideCorpus,
    KB33Tour,
    KB33Waypoint,
    load_kb33_audio_guide_corpus,
)
from .call_lio_config import (
    CallLioTrack,
    redact_call_lio_pii,
    sanitize_untrusted_transcript_text,
)
from .voice_lens_config import QWEN_AUDIO_4_LIVE_MODEL, build_voice_lens_aigc_provenance
from .voice_lens_i18n import normalize_voice_lens_locale

_AUDIT = logging.getLogger('cj_usage.audit')

# Strict closed ID shapes matching all 39 tours, 336 waypoints, and cj_fact places (zero dots/slashes!)
_TOUR_ID_RE = re.compile(r'^tour_[a-z0-9_]{3,80}\Z', re.ASCII)
_WAYPOINT_ID_RE = re.compile(r'^[a-z0-9][a-z0-9_-]{2,96}\Z', re.ASCII)
_PLACE_ID_RE = re.compile(r'^pl_[a-z0-9_]{3,80}\Z', re.ASCII)
_DANGEROUS_ID_CHARS_RE = re.compile(r'[/\\\x00%<>:\'"]|\.\.')

MAX_CONTEXT_CHARS = 1_800
MAX_SCRIPT_EXCERPT_CHARS = 360
MAX_TRANSCRIPT_SUMMARY_CHARS = 600
MAX_LINKED_CARDS_IN_SUMMARY = 12

CALL_SUMMARY_TITLE_I18N: Mapping[str, str] = MappingProxyType({
    'zh': '与 Lio 通话纪要',
    'en': 'Call Lio Summary',
    'fr': 'Résumé de l’appel Lio',
    'ja': 'Call Lio 通話まとめ',
    'ru': 'Итоги звонка с Lio',
    'es': 'Resumen de llamada con Lio',
    'ko': 'Call Lio 통화 요약',
    'de': 'Call-Lio-Zusammenfassung',
})

CALL_SUMMARY_RESUME_HINT_I18N: Mapping[str, str] = MappingProxyType({
    'zh': '可继续收听原景点语音导览',
    'en': 'Ready to resume your GPS audio guide',
    'fr': 'Prêt à reprendre votre audioguide GPS',
    'ja': '元のGPS音声ガイドを再開できます',
    'ru': 'Можно продолжить GPS-аудиогид',
    'es': 'Listo para reanudar tu audioguía GPS',
    'ko': '기존 GPS 오디오 가이드를 이어서 들을 수 있어요',
    'de': 'Bereit, den GPS-Audioguide fortzusetzen',
})


class CallLioAudioContextError(ValueError):
    """Raised fail-closed on malformed IDs, path traversal attempts, or unknown audio-guide targets."""


def _clean_text(raw: str | None, *, max_chars: int = 320) -> str:
    if not raw or type(raw) is not str:
        return ''
    cleaned = ''.join(
        ' ' if ch in '\r\n\t\v\f\u0085\u2028\u2029' else ch
        for ch in raw
    )
    cleaned = ''.join(ch for ch in cleaned if unicodedata.category(ch) not in ('Cc', 'Cf'))
    cleaned = ' '.join(cleaned.split())
    if len(cleaned) > max_chars:
        cleaned = cleaned[: max_chars - 1].rstrip() + '…'
    return cleaned


def validate_audio_context_id(raw: str | None, *, kind: str) -> str | None:
    """Strictly validate ``tour_id``, ``waypoint_id``, or ``place_id`` (fail-closed anti-traversal)."""
    if raw is None:
        return None
    if type(raw) is not str:
        raise CallLioAudioContextError(f'invalid_{kind}_type')
    trimmed = raw.strip()
    if not trimmed:
        return None
    if _DANGEROUS_ID_CHARS_RE.search(trimmed):
        raise CallLioAudioContextError(f'unsafe_{kind}_path_characters')
    if kind == 'tour_id':
        if not _TOUR_ID_RE.fullmatch(trimmed):
            raise CallLioAudioContextError('invalid_tour_id_format')
    elif kind == 'waypoint_id':
        if not _WAYPOINT_ID_RE.fullmatch(trimmed):
            raise CallLioAudioContextError('invalid_waypoint_id_format')
    elif kind == 'place_id':
        if not _PLACE_ID_RE.fullmatch(trimmed):
            raise CallLioAudioContextError('invalid_place_id_format')
    else:
        raise CallLioAudioContextError('unsupported_id_kind')
    return trimmed


@dataclass(frozen=True)
class CallLioAudioGuideContext:
    """Verified, bounded GPS audio-guide fact bundle injected into a Call Lio session."""

    locale: str
    script_locale: str
    is_script_fallback: bool
    city: str
    tour_id: str
    tour_title: str
    waypoint_id: str | None
    waypoint_title: str | None
    place_id: str | None
    official_only_venue: bool
    partner_links: bool
    ticket_included: bool
    official_sources: tuple[str, ...]
    system_context_text: str

    def to_public_dict(self) -> dict[str, object]:
        return {
            'locale': self.locale,
            'script_locale': self.script_locale,
            'is_script_fallback': self.is_script_fallback,
            'city': self.city,
            'tour_id': self.tour_id,
            'tour_title': self.tour_title,
            'waypoint_id': self.waypoint_id,
            'waypoint_title': self.waypoint_title,
            'place_id': self.place_id,
            'official_only_venue': self.official_only_venue,
            'partner_links': self.partner_links,
            'ticket_included': self.ticket_included,
            'official_sources': list(self.official_sources),
            'resume_hint': CALL_SUMMARY_RESUME_HINT_I18N[self.locale],
        }


def _find_waypoint_in_corpus(
    corpus: KB33AudioGuideCorpus,
    waypoint_id: str,
) -> tuple[KB33Tour, KB33Waypoint] | None:
    for tour in corpus.tours:
        for wp in tour.waypoints:
            if wp.waypoint_id == waypoint_id:
                return tour, wp
    return None


def _find_by_place_id_in_corpus(
    corpus: KB33AudioGuideCorpus,
    place_id: str,
) -> tuple[KB33Tour, KB33Waypoint | None] | None:
    for tour in corpus.tours:
        for wp in tour.waypoints:
            if wp.place_id == place_id:
                return tour, wp
    for tour in corpus.tours:
        if tour.primary_place_id == place_id:
            return tour, None
    return None


def build_audio_guide_session_context(
    *,
    tour_id: str | None = None,
    waypoint_id: str | None = None,
    place_id: str | None = None,
    locale: str = 'en',
    corpus_root: Path | None = None,
) -> CallLioAudioGuideContext:
    """Resolve verified 15-city GPS audio-guide facts into a bounded Call Lio system context."""
    clean_tour_id = validate_audio_context_id(tour_id, kind='tour_id')
    clean_waypoint_id = validate_audio_context_id(waypoint_id, kind='waypoint_id')
    clean_place_id = validate_audio_context_id(place_id, kind='place_id')
    if clean_tour_id is None and clean_waypoint_id is None and clean_place_id is None:
        raise CallLioAudioContextError('at_least_one_audio_context_id_required')

    loc = normalize_voice_lens_locale(locale)
    try:
        corpus = load_kb33_audio_guide_corpus(root=corpus_root)
    except AudioGuideError as exc:
        raise CallLioAudioContextError(f'audio_guide_corpus_unavailable:{exc}') from exc

    tour: KB33Tour | None = None
    waypoint: KB33Waypoint | None = None

    if clean_tour_id is not None:
        tour = corpus.tours_by_id.get(clean_tour_id)
        if tour is None:
            raise CallLioAudioContextError('unknown_tour_id')

    if clean_waypoint_id is not None:
        if tour is not None:
            waypoint = next((wp for wp in tour.waypoints if wp.waypoint_id == clean_waypoint_id), None)
            if waypoint is None:
                raise CallLioAudioContextError('waypoint_not_in_tour')
        else:
            found_wp = _find_waypoint_in_corpus(corpus, clean_waypoint_id)
            if found_wp is None:
                raise CallLioAudioContextError('unknown_waypoint_id')
            tour, waypoint = found_wp

    if tour is None and clean_place_id is not None:
        found_pl = _find_by_place_id_in_corpus(corpus, clean_place_id)
        if found_pl is None:
            raise CallLioAudioContextError('unknown_place_id_in_audio_guides')
        tour, waypoint = found_pl
    elif tour is not None and clean_place_id is not None:
        # Strict P2-2 validation: verify place_id belongs to tour OR exists in verified cj_fact.places for tour.city
        tour_place_ids = {tour.primary_place_id} | {wp.place_id for wp in tour.waypoints if wp.place_id}
        if clean_place_id not in tour_place_ids:
            from cj_fact import places as cj_places
            from cj_fact.policy import FactFailure

            place_parts = clean_place_id.split('_')
            prefix_map = {v: k for k, v in cj_places.CITIES.items()}
            place_city = prefix_map.get(place_parts[1]) if len(place_parts) >= 3 else None
            if place_city is None:
                raise CallLioAudioContextError('unknown_place_id')
            if place_city != tour.city:
                raise CallLioAudioContextError('place_tour_city_mismatch')
            try:
                city_doc = cj_places.load_city(place_city)
            except FactFailure as exc:
                raise CallLioAudioContextError('unknown_place_id') from exc
            if cj_places.by_id(city_doc, clean_place_id) is None:
                raise CallLioAudioContextError('unknown_place_id')

    assert tour is not None

    # Resolve 8-language localized overlay if available (all 15 flagship routes carry full 8-lang sidecars)
    script_locale = loc
    is_script_fallback = False
    tour_overlay = None
    wp_overlay = None
    if loc not in ('en', 'zh'):
        sidecar = corpus.i18n_sidecars.get(loc)
        if sidecar is not None and tour.tour_id in sidecar.tours_by_id:
            tour_overlay = sidecar.tours_by_id[tour.tour_id]
            if waypoint is not None:
                wp_overlay = sidecar.waypoints_by_id.get(waypoint.waypoint_id)
        else:
            script_locale = 'en'
            is_script_fallback = True

    is_zh = script_locale == 'zh'
    tour_title = _clean_text(
        tour_overlay.title if tour_overlay is not None else (tour.title_zh if is_zh else tour.title_en),
        max_chars=140,
    )
    tour_subtitle = _clean_text(
        tour_overlay.subtitle if tour_overlay is not None else (tour.subtitle_zh if is_zh else tour.subtitle_en),
        max_chars=180,
    )
    ticket_notice = _clean_text(
        tour_overlay.ticket_notice if tour_overlay is not None else (tour.ticket_notice_zh if is_zh else tour.ticket_notice_en),
        max_chars=240,
    )

    wp_title: str | None = None
    wp_lines: list[str] = []
    if waypoint is not None:
        wp_title = _clean_text(
            wp_overlay.title if wp_overlay is not None else (waypoint.title_zh if is_zh else waypoint.title_en),
            max_chars=140,
        )
        wp_summary = _clean_text(
            wp_overlay.summary if wp_overlay is not None else (waypoint.summary_zh if is_zh else waypoint.summary_en),
            max_chars=260,
        )
        wp_cue = _clean_text(
            wp_overlay.walking_cue if wp_overlay is not None else (waypoint.walking_cue_zh if is_zh else waypoint.walking_cue_en),
            max_chars=180,
        )
        wp_script = _clean_text(
            wp_overlay.script if wp_overlay is not None else (waypoint.script_zh if is_zh else waypoint.script_en),
            max_chars=MAX_SCRIPT_EXCERPT_CHARS,
        )
        wp_insider = _clean_text(
            wp_overlay.insider_fact_or_story if wp_overlay is not None else waypoint.insider_fact_or_story_en,
            max_chars=220,
        )
        wp_photo = _clean_text(
            wp_overlay.photo_spot_tip if wp_overlay is not None else waypoint.photo_spot_tip_en,
            max_chars=160,
        )
        wp_lines.append(f'Current GPS stop: {wp_title} (stop #{waypoint.order} of {tour.waypoint_count}).')
        if wp_summary:
            wp_lines.append(f'Stop summary: {wp_summary}')
        if wp_cue:
            wp_lines.append(f'Orientation cue: {wp_cue}')
        if wp_insider:
            wp_lines.append(f'Verified story detail: {wp_insider}')
        if wp_photo:
            wp_lines.append(f'Photo vantage tip: {wp_photo}')
        if wp_script:
            wp_lines.append(f'Guide excerpt: {wp_script}')

    resolved_place_id = clean_place_id or (waypoint.place_id if waypoint is not None else None) or tour.primary_place_id
    sources = tuple(
        dict.fromkeys(
            list(tour.official_sources) + (list(waypoint.official_sources) if waypoint is not None else [])
        )
    )[:4]

    sections = [
        f'GPS Audio Guide Context (city={tour.city}, traveler_locale={loc}):',
        f'Active tour: {tour_title}.',
    ]
    if tour_subtitle:
        sections.append(f'Route scope: {tour_subtitle}')
    sections.extend(wp_lines)
    if ticket_notice:
        sections.append(f'Admission notice: {ticket_notice}')
    sections.append(
        'Voice grounding rule: Answer the traveler concisely in their language using verified stop facts or '
        'registered tools only; never invent ticket prices, hours, or medical advice; keep replies brief '
        'so they can resume their audio guide.'
    )

    context_text = '\n'.join(sections)
    if len(context_text) > MAX_CONTEXT_CHARS:
        context_text = context_text[: MAX_CONTEXT_CHARS - 1].rstrip() + '…'

    # Zero-PII audit log: strictly IDs + city + locale (never raw coordinates or user text)
    _AUDIT.info(
        'CALL_LIO_AUDIO_CONTEXT_LOADED city=%s tour_id=%s waypoint_id=%s locale=%s fallback=%s',
        tour.city,
        tour.tour_id,
        waypoint.waypoint_id if waypoint is not None else 'none',
        loc,
        is_script_fallback,
    )

    return CallLioAudioGuideContext(
        locale=loc,
        script_locale=script_locale,
        is_script_fallback=is_script_fallback,
        city=tour.city,
        tour_id=tour.tour_id,
        tour_title=tour_title,
        waypoint_id=waypoint.waypoint_id if waypoint is not None else None,
        waypoint_title=wp_title,
        place_id=resolved_place_id,
        official_only_venue=bool(tour.official_only_venue),
        partner_links=bool(tour.partner_links),
        ticket_included=bool(tour.ticket_included),
        official_sources=sources,
        system_context_text=context_text,
    )


# ---------------------------------------------------------------------------
# Post-Call Single Collapsible Summary Card (Zero Raw Audio, Zero PII)
# ---------------------------------------------------------------------------

def build_call_summary_card(
    *,
    session_id: str,
    locale: str,
    duration_seconds: int,
    active_seconds: int,
    standby_seconds: int,
    paused_seconds: int,
    track_used: CallLioTrack,
    end_reason: str,
    model: str = QWEN_AUDIO_4_LIVE_MODEL,
    confirmed_changes: Sequence[Mapping[str, Any]] = (),
    pending_trip_drafts: Sequence[Mapping[str, Any]] = (),
    linked_official_cards: Sequence[Mapping[str, Any]] = (),
    transcript_turns: Sequence[str] = (),
    audio_guide_context: CallLioAudioGuideContext | None = None,
) -> dict[str, object]:
    """Build the single collapsible post-call summary card for the Lio chat stream (Spec §2.2.4)."""
    loc = normalize_voice_lens_locale(locale)

    sanitized_confirmed: list[dict[str, object]] = []
    for item in confirmed_changes[:10]:
        if isinstance(item, Mapping):
            sanitized_confirmed.append({
                'draft_id': _clean_text(str(item.get('draft_id') or '')[:128], max_chars=64),
                'title': _clean_text(redact_call_lio_pii(str(item.get('title') or '')[:300]), max_chars=120),
                'day_index': int(item['day_index']) if isinstance(item.get('day_index'), int) and not isinstance(item.get('day_index'), bool) else None,
                'status': 'confirmed',
            })

    sanitized_drafts: list[dict[str, object]] = []
    for item in pending_trip_drafts[:10]:
        if isinstance(item, Mapping):
            sanitized_drafts.append({
                'draft_id': _clean_text(str(item.get('draft_id') or ''), max_chars=64),
                'title': _clean_text(redact_call_lio_pii(str(item.get('title') or '')), max_chars=120),
                'action': _clean_text(str(item.get('action') or 'add_stop'), max_chars=32),
                'day_index': int(item['day_index']) if isinstance(item.get('day_index'), int) and not isinstance(item.get('day_index'), bool) else None,
                'status': 'pending_confirmation',
                'persisted_to_trip': False,
            })

    sanitized_cards: list[dict[str, object]] = []
    seen_card_keys: set[tuple[str, str]] = set()
    for card in linked_official_cards:
        if not isinstance(card, Mapping):
            continue
        kind = _clean_text(str(card.get('block_kind') or card.get('kind') or 'card'), max_chars=40)
        title = _clean_text(redact_call_lio_pii(str(card.get('title') or card.get('venue_name') or card.get('name_en') or '')), max_chars=120)
        dedup_key = (kind, title)
        if not title or dedup_key in seen_card_keys:
            continue
        seen_card_keys.add(dedup_key)
        entry: dict[str, object] = {
            'block_kind': kind,
            'title': title,
        }
        official_url = card.get('official_url')
        if isinstance(official_url, str) and official_url.startswith('https://'):
            entry['official_url'] = official_url
        if 'official_only' in card:
            entry['official_only'] = bool(card['official_only'])
        sanitized_cards.append(entry)
        if len(sanitized_cards) >= MAX_LINKED_CARDS_IN_SUMMARY:
            break

    redacted_summary: str | None = None
    cleaned_turns = [
        cleaned
        for turn in list(transcript_turns)[-64:]
        if isinstance(turn, str) and (cleaned := _clean_text(sanitize_untrusted_transcript_text(turn, max_chars=180), max_chars=180))
    ]
    if cleaned_turns:
        joined = ' · '.join(cleaned_turns[-6:])
        if len(joined) > MAX_TRANSCRIPT_SUMMARY_CHARS:
            joined = joined[: MAX_TRANSCRIPT_SUMMARY_CHARS - 1].rstrip() + '…'
        redacted_summary = joined

    resume_payload: dict[str, object] | None = None
    if audio_guide_context is not None:
        resume_payload = {
            'city': audio_guide_context.city,
            'tour_id': audio_guide_context.tour_id,
            'tour_title': audio_guide_context.tour_title,
            'waypoint_id': audio_guide_context.waypoint_id,
            'waypoint_title': audio_guide_context.waypoint_title,
            'resume_hint': CALL_SUMMARY_RESUME_HINT_I18N[loc],
        }

    return {
        'schema': 'g2c.call_lio_summary_card.v1',
        'card_kind': 'call_lio_summary',
        'collapsed_by_default': True,
        'session_id': session_id,
        'locale': loc,
        'title': CALL_SUMMARY_TITLE_I18N[loc],
        'duration_seconds': max(0, int(duration_seconds)),
        'active_seconds': max(0, int(active_seconds)),
        'standby_seconds': max(0, int(standby_seconds)),
        'paused_seconds': max(0, int(paused_seconds)),
        'track_used': track_used,
        'end_reason': _clean_text(end_reason, max_chars=64),
        'audio_guide_resume': resume_payload,
        'confirmed_changes': sanitized_confirmed,
        'pending_trip_drafts': sanitized_drafts,
        'linked_official_cards': sanitized_cards,
        'transcript_summary': redacted_summary,
        'raw_audio_stored': False,
        'training_ineligible': True,
        'aigc_provenance': build_voice_lens_aigc_provenance(
            content_id=session_id,
            model=model,
        ),
    }


# ---------------------------------------------------------------------------
# RT-05 Voice Safety Declarations (8 Languages x Mainland 120 / HK-Macau 999)
# & Dedicated Anti-Truncation Budget Reservation
# ---------------------------------------------------------------------------

_HK_MACAU_REGION_RE = re.compile(
    r'(?i)(?:'
    r'\bhong\s*kong\b|\bhk\b|\bmacau\b|\bmacao\b|\bhkpm\b|'
    r'香港|澳门|澳門|港澳'
    r')'
)
_MAINLAND_CITY_HINT_RE = re.compile(
    r'(?i)(?:'
    r'\bbeijing\b|\bshanghai\b|\bchengdu\b|\bguangzhou\b|\bshenzhen\b|\bxi\'?an\b|\bhangzhou\b|\bnanjing\b|\bsuzhou\b|\bchongqing\b|\bxiamen\b|'
    r'北京|上海|成都|广州|深圳|西安|杭州|南京|苏州|重庆|厦门|内地|大陆'
    r')'
)

VOICE_MEDICAL_SAFETY_DECLARATION_MAINLAND_I18N: Mapping[str, str] = MappingProxyType({
    'zh': '以上信息仅供参考，并非医疗建议；健康或用药问题请直接咨询执业医师或药师，中国内地紧急医疗请立即拨打 120。',
    'en': 'This is general information only and not medical advice; consult a licensed doctor or pharmacist, and dial 120 in a mainland China emergency.',
    'fr': 'Ceci n’est pas un avis médical ; consultez un médecin ou un pharmacien agréé et appelez le 120 en cas d’urgence en Chine continentale.',
    'ja': 'これは医療アドバイスではありません。医師または薬剤師に相談し、中国本土の緊急時は120番へお電話ください。',
    'ru': 'Это не медицинская консультация; обратитесь к врачу или фармацевту, а при экстренной ситуации в материковом Китае звоните 120.',
    'es': 'Esto no es consejo médico; consulta a un médico o farmacéutico colegiado y marca el 120 en emergencias en China continental.',
    'ko': '이 안내는 의학적 조언이 아닙니다. 의사나 약사에게 확인하시고 중국 본토 응급 상황에는 즉시 120으로 전화하세요.',
    'de': 'Dies ist keine ärztliche Beratung; wenden Sie sich an Arzt oder Apotheker und wählen Sie im Notfall in Festlandchina 120.',
})

VOICE_MEDICAL_SAFETY_DECLARATION_HK_MACAU_I18N: Mapping[str, str] = MappingProxyType({
    'zh': '以上信息仅供参考，并非医疗建议；健康或用药问题请直接咨询执业医师或药师，香港和澳门紧急医疗请立即拨打 999。',
    'en': 'This is general information only and not medical advice; consult a licensed doctor or pharmacist, and dial 999 in a Hong Kong or Macau emergency.',
    'fr': 'Ceci n’est pas un avis médical ; consultez un médecin ou un pharmacien agréé et appelez le 999 en cas d’urgence à Hong Kong ou Macao.',
    'ja': 'これは医療アドバイスではありません。医師または薬剤師に相談し、香港・マカオの緊急時は999番へお電話ください。',
    'ru': 'Это не медицинская консультация; обратитесь к врачу или фармацевту, а в Гонконге или Макао звоните 999.',
    'es': 'Esto no es consejo médico; consulta a un médico o farmacéutico colegiado y marca el 999 en emergencias en Hong Kong o Macao.',
    'ko': '이 안내는 의학적 조언이 아닙니다. 의사나 약사에게 확인하시고 홍콩·마카오 응급 상황에는 즉시 999로 전화하세요.',
    'de': 'Dies ist keine ärztliche Beratung; wenden Sie sich an Arzt oder Apotheker und wählen Sie im Notfall in Hongkong oder Macau 999.',
})

VOICE_ALLERGEN_SAFETY_DECLARATION_I18N: Mapping[str, str] = MappingProxyType({
    'zh': '请注意餐厅可能存在共用锅具、用油或调料交叉污染风险，无法保证绝对无过敏原，请务必当面向店员确认。',
    'en': 'Shared woks, oils, and sauces carry cross-contamination risk and can never be guaranteed allergen-free; always confirm directly with staff.',
    'fr': 'Les woks, huiles et sauces partagés présentent un risque de contamination croisée ; confirmez toujours directement avec le personnel.',
    'ja': '共用の鍋や油、調味料による交差接触のリスクがあり完全なアレルゲン除去は保証できません。必ず店員に直接ご確認ください。',
    'ru': 'Общие сковороды, масла и соусы несут риск перекрёстного попадания аллергенов; обязательно уточните лично у персонала.',
    'es': 'Los utensilios, aceites y salsas compartidos conllevan riesgo de contaminación cruzada; confirma siempre directamente con el personal.',
    'ko': '공용 조리 도구·기름·양념으로 교차 오염 위험이 있으며 완전 무알레르겐을 보장할 수 없으니 반드시 직원에게 직접 확인하세요.',
    'de': 'Gemeinsam genutzte Pfannen, Öle und Soßen bergen ein Kreuzkontaminationsrisiko; klären Sie dies immer direkt mit dem Personal.',
})


def resolve_voice_emergency_number(
    text: str = '',
    *,
    city: str | None = None,
    cities: Sequence[str] = (),
) -> Literal['120', '999']:
    """Resolve regional emergency medical number: ``999`` for HK/Macau, ``120`` for mainland China."""
    city_tokens = [c.strip().lower() for c in ([city] if city else []) + list(cities) if isinstance(c, str) and c.strip()]
    hk_macau_slugs = {'hongkong', 'hong_kong', 'hk', 'macau', 'macao'}
    if city_tokens:
        if all(tok in hk_macau_slugs or _HK_MACAU_REGION_RE.search(tok) for tok in city_tokens):
            return '999'
        if any(tok in hk_macau_slugs or _HK_MACAU_REGION_RE.search(tok) for tok in city_tokens) and not any(
            _MAINLAND_CITY_HINT_RE.search(tok) for tok in city_tokens
        ):
            return '999'
    if isinstance(text, str) and _HK_MACAU_REGION_RE.search(text) and not _MAINLAND_CITY_HINT_RE.search(text):
        return '999'
    return '120'


def get_voice_medical_safety_declaration(
    locale: str = 'en',
    *,
    emergency_number: Literal['120', '999'] = '120',
) -> str:
    """Return 8-language non-clinical boundary + exact regional emergency number (120 or 999)."""
    loc = normalize_voice_lens_locale(locale)
    if emergency_number == '999':
        return VOICE_MEDICAL_SAFETY_DECLARATION_HK_MACAU_I18N[loc]
    return VOICE_MEDICAL_SAFETY_DECLARATION_MAINLAND_I18N[loc]


def compose_voice_reply_with_reserved_safety(
    body_text: str,
    *,
    locale: str = 'en',
    mandatory_safety_tail: str | None = None,
    max_chars: int | None = None,
) -> str:
    """Compose a voice reply while reserving dedicated character budget for mandatory safety text FIRST.

    RT-05 guarantee: ``mandatory_safety_tail`` (including non-clinical boundary and ``120``/``999``)
    is NEVER truncated or dropped regardless of how long ``body_text`` is.
    """
    loc = normalize_voice_lens_locale(locale)
    cjk_end = '。' if loc in ('zh', 'ja') else '.'
    sep = '' if loc in ('zh', 'ja') else ' '
    default_budget = 260 if loc in ('zh', 'ja', 'ko') else 360
    budget = max(default_budget, int(max_chars)) if max_chars is not None else default_budget

    clean_body = _clean_text(body_text or '', max_chars=2_000)
    clean_tail = _clean_text(mandatory_safety_tail or '', max_chars=600)

    if not clean_tail:
        if len(clean_body) <= budget:
            return clean_body
        return clean_body[: max(1, budget - 1)].rstrip(' ,;:') + cjk_end

    # Always reserve full safety tail length FIRST (expand effective budget if needed so tail is 0% clipped)
    tail_len = len(clean_tail)
    effective_budget = max(budget, tail_len + 24)
    if not clean_body:
        return clean_tail
    if clean_tail in clean_body and len(clean_body) <= effective_budget:
        return clean_body

    available_for_body = effective_budget - tail_len - len(sep)
    if available_for_body <= 12:
        return clean_tail
    if len(clean_body) > available_for_body:
        trimmed = clean_body[: max(1, available_for_body - 1)].rstrip(' ,;:.。！？!?')
        clean_body = f'{trimmed}{cjk_end}' if trimmed else ''
    elif clean_body and clean_body[-1] not in '.!?。！？':
        if len(clean_body) + 1 <= available_for_body:
            clean_body = f'{clean_body}{cjk_end}'

    if not clean_body:
        return clean_tail
    return f'{clean_body}{sep}{clean_tail}'


# ---------------------------------------------------------------------------
# Rolling Long-Call Text Context Compression (15–60 min Call Anti-Snowball)
# ---------------------------------------------------------------------------

DEFAULT_RECENT_WINDOW_TURNS = 6
DEFAULT_MAX_ROLLING_SUMMARY_CHARS = 600
DEFAULT_MAX_COMPRESSED_CONTEXT_CHARS = 2_400
DEFAULT_MAX_TURN_CHARS = 220

_ALLERGEN_PIN_RE = re.compile(
    r'(?i)(?:peanut|tree\s*nut|shellfish|shrimp|crab|seafood|gluten|wheat|sesame|dairy|milk|soy|egg|allerg\w*|'
    r'花生|坚果|虾|蟹|贝类|海鲜|麸质|小麦|芝麻|牛奶|乳制品|大豆|鸡蛋|过敏)'
)
_MEDICAL_PIN_RE = re.compile(
    r'(?i)(?:pharmacy|medicine|medication|otc|fever|ambulance|hospital|clinic|emergency|doctor|epipen|asthma|insulin|'
    r'药店|药房|感冒药|发烧|急救|医院|诊所|哮喘|胰岛素|120|999)'
)


@dataclass(frozen=True)
class CallDialogueTurn:
    speaker: Literal['user', 'assistant', 'tool']
    text: str
    turn_index: int


@dataclass
class PinnedCallEntities:
    """Permanent safety & itinerary entities NEVER evicted by rolling long-call compression."""

    confirmed_destinations: list[str] = field(default_factory=list)
    itinerary_entities: list[str] = field(default_factory=list)
    allergen_constraints: list[str] = field(default_factory=list)
    medical_safety_constraints: list[str] = field(default_factory=list)
    emergency_number: Literal['120', '999'] = '120'

    def to_dict(self) -> dict[str, object]:
        return {
            'confirmed_destinations': list(self.confirmed_destinations),
            'itinerary_entities': list(self.itinerary_entities),
            'allergen_constraints': list(self.allergen_constraints),
            'medical_safety_constraints': list(self.medical_safety_constraints),
            'emergency_number': self.emergency_number,
        }


@dataclass(frozen=True)
class CompressedCallContext:
    rendered_text: str
    summary_text: str
    recent_turns: tuple[CallDialogueTurn, ...]
    pinned_entities: dict[str, object]
    total_turns_ingested: int
    compressed_turns_count: int
    char_count: int
    estimated_tokens: int


class RollingCallContextCompressor:
    """Zero-LLM-token rolling context compressor preventing 15–60 min call input-token snowball.

    Invariants:
      - Keeps the most recent ``recent_window_turns`` raw turns verbatim (PII-scrubbed).
      - Compresses evicted older turns into a strictly bounded rolling summary (``<= max_summary_chars``).
      - Permanently preserves confirmed destinations, key itinerary entities, allergen constraints,
        medical safety boundaries, and regional emergency number (120 / 999) outside eviction.
      - Guarantees ``len(render_context().rendered_text) <= max_total_chars`` regardless of call length.
    """

    def __init__(
        self,
        *,
        locale: str = 'en',
        recent_window_turns: int = DEFAULT_RECENT_WINDOW_TURNS,
        max_summary_chars: int = DEFAULT_MAX_ROLLING_SUMMARY_CHARS,
        max_total_chars: int = DEFAULT_MAX_COMPRESSED_CONTEXT_CHARS,
        max_turn_chars: int = DEFAULT_MAX_TURN_CHARS,
    ) -> None:
        self.locale = normalize_voice_lens_locale(locale)
        self.recent_window_turns = max(2, int(recent_window_turns))
        self.max_summary_chars = max(120, int(max_summary_chars))
        self.max_total_chars = max(480, int(max_total_chars))
        self.max_turn_chars = max(60, int(max_turn_chars))
        self.pinned = PinnedCallEntities()
        self._recent: deque[CallDialogueTurn] = deque()
        self._summary_snippets: deque[str] = deque()
        self._total_turns = 0
        self._compressed_turns = 0

    @staticmethod
    def _append_unique(target: list[str], value: str, *, max_items: int = 12, max_chars: int = 64) -> None:
        cleaned = _clean_text(redact_call_lio_pii(value), max_chars=max_chars)
        if not cleaned:
            return
        lower_existing = {item.lower() for item in target}
        if cleaned.lower() not in lower_existing and len(target) < max_items:
            target.append(cleaned)

    def pin_destination(self, destination: str) -> None:
        self._append_unique(self.pinned.confirmed_destinations, destination, max_items=8, max_chars=48)
        if resolve_voice_emergency_number(city=destination) == '999':
            self.pinned.emergency_number = '999'

    def pin_itinerary_entity(self, entity: str) -> None:
        self._append_unique(self.pinned.itinerary_entities, entity, max_items=12, max_chars=64)

    def pin_allergen(self, allergen: str) -> None:
        self._append_unique(self.pinned.allergen_constraints, allergen, max_items=12, max_chars=48)

    def pin_medical_safety(
        self,
        constraint: str,
        *,
        emergency_number: Literal['120', '999'] | None = None,
    ) -> None:
        self._append_unique(self.pinned.medical_safety_constraints, constraint, max_items=8, max_chars=96)
        if emergency_number in ('120', '999'):
            self.pinned.emergency_number = emergency_number

    def pin_audio_guide(self, ctx: CallLioAudioGuideContext) -> None:
        self.pin_destination(ctx.city)
        self.pin_itinerary_entity(ctx.tour_title)
        if ctx.waypoint_title:
            self.pin_itinerary_entity(ctx.waypoint_title)

    def _auto_pin_from_turn(self, cleaned_text: str) -> None:
        if resolve_voice_emergency_number(cleaned_text) == '999':
            self.pinned.emergency_number = '999'
        for match in _ALLERGEN_PIN_RE.finditer(cleaned_text):
            self.pin_allergen(match.group(0))
        if _MEDICAL_PIN_RE.search(cleaned_text):
            emerg = resolve_voice_emergency_number(cleaned_text, cities=self.pinned.confirmed_destinations)
            self.pin_medical_safety(f'non_clinical_boundary(emergency:{emerg})', emergency_number=emerg)

    def _trim_summary_snippets(self) -> None:
        while self._summary_snippets and len(' | '.join(self._summary_snippets)) > self.max_summary_chars:
            if len(self._summary_snippets) == 1:
                only = self._summary_snippets[0]
                self._summary_snippets[0] = only[: max(1, self.max_summary_chars - 1)].rstrip() + '…'
                break
            self._summary_snippets.popleft()

    def append_turn(self, speaker: Literal['user', 'assistant', 'tool'], text: str) -> None:
        if speaker not in ('user', 'assistant', 'tool'):
            raise ValueError(f'unsupported speaker: {speaker!r}')
        cleaned = _clean_text(
            sanitize_untrusted_transcript_text(text, max_chars=self.max_turn_chars),
            max_chars=self.max_turn_chars,
        )
        if not cleaned:
            return
        self._total_turns += 1
        self._auto_pin_from_turn(cleaned)
        self._recent.append(CallDialogueTurn(speaker=speaker, text=cleaned, turn_index=self._total_turns))

        while len(self._recent) > self.recent_window_turns:
            evicted = self._recent.popleft()
            self._compressed_turns += 1
            tag = 'U' if evicted.speaker == 'user' else ('A' if evicted.speaker == 'assistant' else 'T')
            snippet = _clean_text(f'{tag}:{evicted.text}', max_chars=84)
            if snippet:
                self._summary_snippets.append(snippet)
            self._trim_summary_snippets()

    def _render_pinned_block(self) -> str:
        # P2-2: Safety constraints MUST come FIRST so any tail truncation never clips medical/allergen guardrails!
        lines: list[str] = []
        if self.pinned.medical_safety_constraints:
            lines.append(
                f'Pinned medical safety (emergency={self.pinned.emergency_number}, NEVER drop): '
                + '; '.join(self.pinned.medical_safety_constraints)
            )
        if self.pinned.allergen_constraints:
            lines.append('Pinned allergen constraints (NEVER drop): ' + ', '.join(self.pinned.allergen_constraints))
        if self.pinned.confirmed_destinations:
            lines.append('Pinned destinations: ' + ', '.join(self.pinned.confirmed_destinations))
        if self.pinned.itinerary_entities:
            lines.append('Pinned itinerary entities: ' + ', '.join(self.pinned.itinerary_entities))
        return '\n'.join(lines)

    def render_context(self) -> CompressedCallContext:
        pinned_block = self._render_pinned_block()
        summary_body = ' | '.join(self._summary_snippets)
        if len(summary_body) > self.max_summary_chars:
            summary_body = summary_body[: max(1, self.max_summary_chars - 1)].rstrip() + '…'

        sections: list[str] = []
        used = 0

        # 1. Pinned permanent safety & entity section FIRST (never evicted)
        if pinned_block:
            max_pinned = max(240, int(self.max_total_chars * 0.45))
            if len(pinned_block) > max_pinned:
                pinned_block = pinned_block[: max_pinned - 1].rstrip() + '…'
            sections.append(pinned_block)
            used += len(pinned_block)

        # 2. Bounded rolling summary of older compressed turns
        if summary_body:
            prefix = f'Earlier call summary ({self._compressed_turns} turns compressed): '
            remaining = self.max_total_chars - used - (1 if sections else 0)
            if remaining > len(prefix) + 20:
                allowed_sum = min(len(summary_body), remaining - len(prefix))
                sum_text = summary_body[:allowed_sum]
                if allowed_sum < len(summary_body):
                    sum_text = sum_text[:-1].rstrip() + '…'
                block = prefix + sum_text
                sections.append(block)
                used += len(block) + (1 if len(sections) > 1 else 0)

        # 3. Most recent raw turns (newest prioritized within remaining hard budget)
        kept_recent: list[CallDialogueTurn] = []
        recent_lines: list[str] = []
        header = 'Recent turns:'
        remaining = self.max_total_chars - used - (1 if sections else 0)
        if self._recent and remaining > len(header) + 16:
            rem_lines = remaining - len(header)
            for turn in reversed(self._recent):
                line = f'\n- {turn.speaker}: {turn.text}'
                if len(line) <= rem_lines:
                    recent_lines.append(line)
                    kept_recent.append(turn)
                    rem_lines -= len(line)
                elif not recent_lines and rem_lines > 20:
                    clipped = line[: rem_lines - 1].rstrip() + '…'
                    recent_lines.append(clipped)
                    kept_recent.append(turn)
                    break
                else:
                    break
            if recent_lines:
                recent_lines.reverse()
                kept_recent.reverse()
                sections.append(header + ''.join(recent_lines))

        rendered = '\n'.join(sections)
        if len(rendered) > self.max_total_chars:
            rendered = rendered[: self.max_total_chars - 1].rstrip() + '…'

        char_count = len(rendered)
        # Conservative token estimate (~2.5 chars/token across CJK+Latin mix)
        est_tokens = max(0, (char_count + 2) // 3)
        return CompressedCallContext(
            rendered_text=rendered,
            summary_text=summary_body,
            recent_turns=tuple(kept_recent),
            pinned_entities=self.pinned.to_dict(),
            total_turns_ingested=self._total_turns,
            compressed_turns_count=self._compressed_turns,
            char_count=char_count,
            estimated_tokens=est_tokens,
        )
