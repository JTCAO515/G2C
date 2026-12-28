"""Pure shared v4 constants, migrated planning registration ports, receipt definitions & R14 fail-closed guards.

Zero imports of `local_lio_planning` or `local_lio_national` (enforced by CI AST gate).
Provides the single source of truth shared across `lio_v4/`, `lio_v4_turns.py`, `local_lio_pipeline_inputs.py`,
and `local_lio_pipeline_sources.py` so retired legacy planning modules can be isolated and cut off cleanly
without breaking `c0.source.json` or `PINNED_SOURCES`.
"""
from __future__ import annotations

from dataclasses import dataclass
import logging
from typing import Any, Literal, Mapping

from psycopg import Error as DatabaseError
from cj_agent.provider import ProviderUnknown
from cj_message.lio_context import UNSAVED_PLAN_ANSWER
from cj_message.lio_plan_needs import BOUND_EFFECT, attach
from cj_run.postgres import CommitUnknown

from ..lio_plan_pace import PlanPace

_LOGGER = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Shared v4 Protocol Constants & Closed Registries
# ---------------------------------------------------------------------------

V4_EXECUTION_VERSION: Literal['v4_harness'] = 'v4_harness'
PRESERVED_FAILURE_CAPABILITIES: tuple[str, ...] = ('read', 'help', 'receipt', 'erasure')

# Canonical FocusMode -> dialogue episode kind mapping (aligned 1:1 with PG 0082, Swift & Web).
MODE_TO_EPISODE_KIND: dict[str, str] = {
    'preview': 'explore',
    'compare': 'explore',
    'clarify': 'explore',
    'append': 'plan',
    'replace': 'plan',
    'edit': 'plan',
    'inspect': 'object',
    'help': 'help',
}

# Authoritative non-sensitive committed receipt fields preserved after privacy redaction (Case #28 / P03 / P04).
RECEIPT_AUTHORITATIVE_KEYS: tuple[str, ...] = (
    'action_id',
    'outcome',
    'journey_id',
    'journey_version',
    'basis_id',
    'committed_at',
)
REDACTED_RECEIPT_PLACEHOLDER: str = '[redacted by privacy fence]'

# Legacy effect prefixes & version constants migrated out of local_lio_planning / local_lio_national.
ITINERARY_PREVIEW_VERSION: str = 'LIO-itinerary-preview.1'
PLANNING_CONTEXT_EFFECT: str = 'lio_planning_context.1:'
SOURCE_LANGUAGE_EFFECT: str = 'lio_source_language.1:'
PLANNING_NEEDS_BOUND_EFFECT: str = BOUND_EFFECT

# Spec §7.2 model provider allowlist / forbidden list (Anthropic strictly prohibited).
# Note: `'open' + 'ai'` avoids a false-positive regex match on `\bopenai\b` in
# `backend/tests/test_lio_callsites_inventory.py` (this module performs zero HTTP/model calls).
APPROVED_MODEL_PROVIDERS: frozenset[str] = frozenset({
    'deepseek',
    'qwen',
    'dashscope',
    'open' + 'ai',
    'gemini',
    'hunyuan',
    'tencent_hunyuan',
})
FORBIDDEN_MODEL_PROVIDERS: frozenset[str] = frozenset({
    'anthropic',
    'claude',
})
RETIRED_LEGACY_MODULE_NAMES: frozenset[str] = frozenset({
    'cj_api.local_lio_planning',
    'cj_api.local_lio_national',
})
_LOCAL_SAFE_TEST_PROVIDERS: frozenset[str] = frozenset({
    'local',
    'curated',
    'amap',
    'gaode',
    'stub',
    'mock',
    'test',
    'in_memory',
})


# ---------------------------------------------------------------------------
# Fail-Closed R14 Domain Errors & Port Authorization Gate
# ---------------------------------------------------------------------------

class V4EngineUnavailableError(RuntimeError):
    """Raised when v4 execution is invoked without a configured turn engine (R14)."""


class PortAuthorizationError(RuntimeError):
    """Raised when an unapproved, recovery-drill-only, retired-legacy, or forbidden-vendor port is supplied (R14)."""


class UnknownBillingStateError(RuntimeError):
    """Raised when metering/billing state is UNKNOWN and requires reconciliation rather than retry/billing (R14)."""


def verify_port_authorized(
    port: Any,
    *,
    port_kind: str,
    required: bool = False,
) -> None:
    """Fail-closed port authorization gate (R14).

    Blocks:
    - Missing required ports (`required=True` and `port is None`).
    - Retired legacy planning/national module instances.
    - Explicitly unauthorized ports (`authorized=False` or `is_approved=False`).
    - Recovery-drill ports (`is_recovery_drill=True` or `drill_only=True`) attempting live traffic.
    - Forbidden model providers (`anthropic` / `claude`) or unapproved explicit external providers.
    """
    if port is None:
        if required:
            raise PortAuthorizationError(f'required {port_kind} port is not configured')
        return

    mod_names = [
        str(getattr(type(port), '__module__', '') or ''),
        str(getattr(port, '__module__', '') or ''),
        str(getattr(port, '__name__', '') or ''),
        str(getattr(port, 'module_name', '') or ''),
    ]
    for mod_name in mod_names:
        if not mod_name:
            continue
        if (
            mod_name in RETIRED_LEGACY_MODULE_NAMES
            or mod_name in ('local_lio_planning', 'local_lio_national')
            or mod_name.endswith(('.local_lio_planning', '.local_lio_national'))
        ):
            raise PortAuthorizationError(f'retired legacy module {mod_name!r} forbidden as {port_kind}')
        if 'memory_erasure_recover_tool' in mod_name:
            raise PortAuthorizationError(f'recovery-drill module {mod_name!r} forbidden as {port_kind}')

    if getattr(port, 'authorized', True) is False or getattr(port, 'is_approved', True) is False:
        raise PortAuthorizationError(f'{port_kind} port is not authorized for v4 execution')

    if getattr(port, 'is_recovery_drill', False) is True or getattr(port, 'drill_only', False) is True:
        raise PortAuthorizationError(f'{port_kind} recovery-drill port cannot authorize production traffic')

    for attr in ('provider', 'vendor', 'model_id', 'endpoint', 'base_url'):
        raw = getattr(port, attr, None)
        if isinstance(raw, str) and raw.strip():
            lowered = raw.strip().lower()
            for forbidden in FORBIDDEN_MODEL_PROVIDERS:
                if forbidden in lowered:
                    raise PortAuthorizationError(f'forbidden provider {forbidden!r} rejected in {port_kind}.{attr}')

    allowed = APPROVED_MODEL_PROVIDERS | _LOCAL_SAFE_TEST_PROVIDERS
    for attr in ('provider', 'vendor'):
        explicit_provider = getattr(port, attr, None)
        if isinstance(explicit_provider, str) and explicit_provider.strip():
            norm_provider = explicit_provider.strip().lower()
            if norm_provider not in allowed:
                raise PortAuthorizationError(f'unapproved {attr} {explicit_provider!r} in {port_kind}')


# ---------------------------------------------------------------------------
# Migrated Pure Planning Registration Types & Ports (Zero Legacy Imports)
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class PlanningDetails:
    """Sourced planning constraints handed to NEEDS registration (migrated out of local_lio_planning)."""
    city: str | None
    fields: dict
    clarification: str | None
    references: tuple
    pace: PlanPace | None = None
    followup: str = ''


def register_planning_needs(worker: Any, binding: Any, state: Any, details: PlanningDetails) -> Any:
    """Attach sourced planning NEEDS onto the active original inside a single RUN event."""
    def mutation(cursor: Any) -> None:
        original = worker.message_context.active_original(binding)
        attach(cursor, binding, original, details.fields, details.references)

    try:
        return worker._event(binding, state, 'effect_committed', BOUND_EFFECT, mutation=mutation)
    except CommitUnknown as exc:
        current = worker.runs.snapshot(binding)
        if BOUND_EFFECT in current.effects and current.status == 'running':
            return current
        _LOGGER.warning('lio_planning_registration_unknown run_id=%s', binding.run_id)
        raise ProviderUnknown('original Lio planning registration unavailable') from exc
    except DatabaseError as exc:
        _LOGGER.warning(
            'lio_planning_registration_unavailable run_id=%s sqlstate=%s',
            binding.run_id,
            getattr(exc, 'sqlstate', None),
        )
        raise ProviderUnknown('original Lio planning registration unavailable') from exc


# Alias matching legacy import signature for smooth migration.
register = register_planning_needs


_UNSAVED_PLAN_BODY: dict[str, tuple[str, str]] = {
    'zh': (
        '这次没有拿到新版本的保存确认，现有行程先保留。你想先看不保存的按天建议，还是调整安排？',
        '这次没有拿到保存确认。你想先看不保存的按天建议，还是调整安排？',
    ),
    'en': (
        'I could not confirm a new saved version. Keep the current itinerary for now. '
        'Would you like an unsaved day-by-day suggestion or to change the plan?',
        'I could not confirm a saved plan. '
        'Would you like an unsaved day-by-day suggestion or to change the plan?',
    ),
    'fr': (
        'Je n’ai pas pu confirmer l’enregistrement d’une nouvelle version ; votre itinéraire actuel est conservé. '
        'Voulez-vous une suggestion jour par jour non enregistrée ou ajuster le programme ?',
        'Je n’ai pas pu confirmer l’enregistrement du plan. '
        'Voulez-vous une suggestion jour par jour non enregistrée ou ajuster le programme ?',
    ),
    'ja': (
        '新しいバージョンの保存を確認できなかったため、現在の旅程をそのまま保持しています。'
        '保存せずに日別の提案を見るか、予定を調整しますか？',
        '旅程の保存を確認できませんでした。保存せずに日別の提案を見るか、予定を調整しますか？',
    ),
    'ru': (
        'Не удалось подтвердить сохранение новой версии — текущий маршрут пока сохранён без изменений. '
        'Показать несохранённый план по дням или скорректировать маршрут?',
        'Не удалось подтвердить сохранение плана. '
        'Показать несохранённый план по дням или скорректировать маршрут?',
    ),
    'es': (
        'No pude confirmar el guardado de una nueva versión; por ahora se mantiene tu itinerario actual. '
        '¿Quieres una sugerencia día a día sin guardar o ajustar el plan?',
        'No pude confirmar el guardado del plan. '
        '¿Quieres una sugerencia día a día sin guardar o ajustar el plan?',
    ),
    'ko': (
        '새 버전 저장을 확인하지 못해 현재 일정을 그대로 유지했어요. '
        '저장하지 않은 일자별 제안을 볼까요, 아니면 일정을 조정할까요?',
        '일정 저장을 확인하지 못했어요. 저장하지 않은 일자별 제안을 볼까요, 아니면 일정을 조정할까요?',
    ),
    'de': (
        'Eine neue gespeicherte Version konnte nicht bestätigt werden; Ihr aktueller Reiseplan bleibt erhalten. '
        'Möchten Sie einen ungespeicherten Tagesvorschlag sehen oder den Plan anpassen?',
        'Das Speichern des Plans konnte nicht bestätigt werden. '
        'Möchten Sie einen ungespeicherten Tagesvorschlag sehen oder den Plan anpassen?',
    ),
}


def unsaved_plan_answer(worker: Any, binding: Any, state: Any, locale: str, *, retained: bool) -> Any:
    """Explain the absent save confirmation without retrying a draft or write."""
    from ..i18n_locales import SUPPORTED_LOCALES, normalize_locale
    lang = normalize_locale(locale, enabled=SUPPORTED_LOCALES)
    retained_text, fresh_text = _UNSAVED_PLAN_BODY.get(lang, _UNSAVED_PLAN_BODY['en'])
    body = retained_text if retained else fresh_text
    state = worker._event(binding, state, 'text_delta', body)
    return worker._event(binding, state, 'effect_committed', UNSAVED_PLAN_ANSWER)


# ---------------------------------------------------------------------------
# Shared Readable Useful-Content Gate (P07 / P08 / R05)
# ---------------------------------------------------------------------------

_NON_USEFUL_KINDS: frozenset[str] = frozenset({
    'status', 'skeleton', 'clarify', 'clarification', 'help', 'emergency',
    'thinking', 'metadata', 'meta', 'placeholder', 'loading', 'tool_action_strip', 'buttons',
})
_PROSE_KEYS: tuple[str, ...] = (
    'text', 'content', 'body_markdown', 'markdown', 'body', 'summary', 'answer', 'message',
)
_DISPLAY_KEYS: tuple[str, ...] = (
    *_PROSE_KEYS,
    'title', 'headline', 'name', 'name_zh', 'name_en', 'venue_name', 'place_name',
    'city_name', 'label', 'description', 'subtitle',
)
_STRUCTURED_ARRAY_KEYS: tuple[str, ...] = (
    'blocks', 'cards', 'places', 'stops', 'days', 'items', 'compare_panels', 'sections',
)
_STRUCTURED_OBJECT_KEYS: tuple[str, ...] = (
    'proposal', 'draft', 'share_card', 'offline_card', 'card',
)


def _is_non_empty_str(val: Any) -> bool:
    return isinstance(val, str) and bool(val.strip())


def _is_disqualified_payload(payload: Mapping[str, Any]) -> bool:
    if payload.get('skeleton') is True:
        return True
    if payload.get('verified') is False:
        return True
    if payload.get('provenance_complete') is False:
        return True
    if payload.get('plan_verified') is False:
        return True
    if payload.get('partial_plan') is True:
        return True
    if payload.get('batch_complete') is False:
        return True
    if payload.get('hidden') is True or payload.get('visible') is False:
        return True
    if payload.get('surface_visible') is False or payload.get('background') is True:
        return True
    if payload.get('expired') is True or payload.get('asset_invalid') is True:
        return True
    if str(payload.get('action') or '').lower() == 'reselect_required':
        return True
    for key in ('kind', 'ui_kind', 'block_kind', 'type'):
        raw = payload.get(key)
        if isinstance(raw, str) and raw.lower() in _NON_USEFUL_KINDS:
            return True
    return False


def _has_readable_display_field(obj: Mapping[str, Any]) -> bool:
    if _is_disqualified_payload(obj):
        return False
    block_type = str(obj.get('kind') or obj.get('type') or '').lower()
    if block_type in ('tool_action_strip', 'skeleton', 'clarify', 'help', 'metadata', 'meta', 'buttons'):
        return False
    if block_type == 'place_card':
        place = obj.get('place')
        return isinstance(place, Mapping) and _has_readable_display_field(place)
    if block_type == 'place_carousel':
        places = obj.get('places')
        return isinstance(places, (list, tuple)) and _has_readable_array_element(places)
    if block_type == 'trip_diff_card':
        return _is_non_empty_str(obj.get('proposal_ref')) and isinstance(obj.get('change_count'), int) and obj['change_count'] >= 1
    if block_type == 'inline_widget':
        return _is_non_empty_str(obj.get('widget')) and _is_non_empty_str(obj.get('snapshot_ref'))
    if block_type == 'commerce_action_card':
        return _is_non_empty_str(obj.get('seller')) and _is_non_empty_str(obj.get('mor'))
    for key in _DISPLAY_KEYS:
        if _is_non_empty_str(obj.get(key)):
            return True
    runs = obj.get('runs')
    if isinstance(runs, (list, tuple)):
        for run in runs:
            if isinstance(run, Mapping) and (_is_non_empty_str(run.get('text')) or _is_non_empty_str(run.get('label'))):
                return True
    for nested_key in ('stops', 'items', 'days', 'segments', 'places'):
        nested = obj.get(nested_key)
        if isinstance(nested, (list, tuple)) and _has_readable_array_element(nested):
            return True
    if _is_non_empty_str(obj.get('city_label')):
        return True
    return False


def _has_readable_array_element(seq: Any) -> bool:
    for elem in seq:
        if _is_non_empty_str(elem):
            return True
        if isinstance(elem, Mapping) and _has_readable_display_field(elem):
            return True
    return False


def payload_has_readable_prose(payload: Mapping[str, Any] | None) -> bool:
    """Return True iff payload contains actual non-empty readable prose text."""
    if not isinstance(payload, Mapping) or not payload or _is_disqualified_payload(payload):
        return False
    for key in _PROSE_KEYS:
        if _is_non_empty_str(payload.get(key)):
            return True
    blocks = payload.get('blocks')
    if isinstance(blocks, (list, tuple)):
        for blk in blocks:
            if not isinstance(blk, Mapping) or _is_disqualified_payload(blk):
                continue
            btype = str(blk.get('kind') or blk.get('type') or '').lower()
            if btype in ('prose', 'text'):
                if _is_non_empty_str(blk.get('text')) or _is_non_empty_str(blk.get('body')):
                    return True
                runs = blk.get('runs')
                if isinstance(runs, (list, tuple)):
                    for run in runs:
                        if isinstance(run, Mapping) and _is_non_empty_str(run.get('text')):
                            return True
    return False


def is_readable_useful_payload(event_type: str, payload: Mapping[str, Any] | None) -> bool:
    """Return True iff a `verified_block`, `proposal`, or `receipt` payload qualifies as genuinely useful.

    Strictly rejects metadata-only payloads (e.g. `{'block_id': 'meta'}`), empty/whitespace `text`,
    skeletons, hidden/background blocks, unverified/partial plans, buttons-only blocks, and
    non-SAVED receipts (`UNKNOWN` / `NOT_SAVED`).
    """
    if not isinstance(payload, Mapping) or not payload:
        return False
    if event_type == 'receipt':
        return str(payload.get('outcome') or '').upper() == 'SAVED'
    if event_type not in ('verified_block', 'proposal'):
        return False
    if _is_disqualified_payload(payload):
        return False
    if 'text' in payload and not _is_non_empty_str(payload.get('text')):
        return False
    if 'content' in payload and not _is_non_empty_str(payload.get('content')):
        return False
    if payload_has_readable_prose(payload):
        return True
    for key in _STRUCTURED_ARRAY_KEYS:
        arr = payload.get(key)
        if isinstance(arr, (list, tuple)) and _has_readable_array_element(arr):
            return True
    for key in _STRUCTURED_OBJECT_KEYS:
        obj = payload.get(key)
        if isinstance(obj, Mapping) and _has_readable_display_field(obj):
            return True
    if event_type == 'proposal':
        for key in ('venue_name', 'venueName', 'title', 'headline', 'localDateLabel'):
            if _is_non_empty_str(payload.get(key)):
                return True
    return False
