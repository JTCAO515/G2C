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

from dataclasses import dataclass
import logging
from pathlib import Path
import re
from types import MappingProxyType
from typing import Any, Mapping, Sequence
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
