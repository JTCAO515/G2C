"""Codex P1 #4: lightweight ephemeral `ActiveDecisionState` + structured recommendation expression.

Sits between Journey and single-turn conversation context (section ⑥ / ⑦ only, never `prefix_key()`):
- Keeps unfinished decision context across menu/directions side-chats ("那家凌晨能进吗？") without creating a new Tab
  and without polluting long-term preference memory.
- Automatically invalidates on replan, abandon, target date change, or linked itinerary version drift.
- Enforces the structured recommendation shape:
  one `top_pick` + `key_rationale` + `tradeoff` + `switch_condition`, strictly separating
  `Lio's Picks` (recommendation rationale), `Lio Verified` (fresh venue-level facts), and execution status
  (a jump/handoff link is NEVER a completed booking).

Pure and regex-free (respects the `lio_harness` single-table rule).
"""
from dataclasses import dataclass, replace
from datetime import date

ACTIVE_STATUSES = ('active', 'invalidated')
INVALIDATION_TRIGGERS = ('replan', 'abandon', 'date_change', 'itinerary_version_change')
EXECUTION_STATUSES = ('not_attempted', 'link_only', 'proposed', 'confirmed_external')


def _clean_text(value, field_name, max_chars=160):
    if value is None:
        return None
    if type(value) is not str:
        raise ValueError(f'{field_name} must be a string or None')
    cleaned = ' '.join(value.split()).strip()
    if not cleaned:
        return None
    return cleaned[:max_chars]


def _clean_tuple(values, field_name, max_items=8, max_chars=120):
    if not isinstance(values, (list, tuple)):
        raise ValueError(f'{field_name} must be a tuple or list')
    out = []
    for item in values:
        text = _clean_text(item, field_name, max_chars)
        if text and text not in out:
            out.append(text)
        if len(out) >= max_items:
            break
    return tuple(out)


@dataclass(frozen=True)
class ActiveDecisionState:
    """Ephemeral unfinished-decision state; NEVER persisted to long-term preference memory."""
    goal: str
    candidate_entities: tuple = ()
    top_pick: str | None = None
    key_rationale: tuple = ()
    tradeoff: str | None = None
    switch_condition: str | None = None
    pending_verification_slots: tuple = ()
    linked_itinerary_version: str | None = None
    invalidation_triggers: tuple = INVALIDATION_TRIGGERS
    trip_date: date | None = None
    alt_pick: str | None = None
    baseline_trip_saves: int | None = None
    status: str = 'active'
    invalidated_reason: str | None = None

    def __post_init__(self):
        goal = _clean_text(self.goal, 'goal', 160)
        if not goal:
            raise ValueError('goal must be a non-empty string')
        object.__setattr__(self, 'goal', goal)
        object.__setattr__(self, 'candidate_entities', _clean_tuple(self.candidate_entities, 'candidate_entities', 12, 80))
        object.__setattr__(self, 'top_pick', _clean_text(self.top_pick, 'top_pick', 80))
        object.__setattr__(self, 'key_rationale', _clean_tuple(self.key_rationale, 'key_rationale', 2, 120))
        object.__setattr__(self, 'tradeoff', _clean_text(self.tradeoff, 'tradeoff', 120))
        object.__setattr__(self, 'switch_condition', _clean_text(self.switch_condition, 'switch_condition', 120))
        object.__setattr__(
            self,
            'pending_verification_slots',
            _clean_tuple(self.pending_verification_slots, 'pending_verification_slots', 8, 64),
        )
        object.__setattr__(
            self,
            'linked_itinerary_version',
            _clean_text(self.linked_itinerary_version, 'linked_itinerary_version', 64),
        )
        triggers = tuple(dict.fromkeys(t for t in self.invalidation_triggers if t in INVALIDATION_TRIGGERS))
        object.__setattr__(self, 'invalidation_triggers', triggers or INVALIDATION_TRIGGERS)
        if self.trip_date is not None and type(self.trip_date) is not date:
            if type(self.trip_date) is str:
                object.__setattr__(self, 'trip_date', date.fromisoformat(self.trip_date))
            else:
                raise ValueError('trip_date must be a date, ISO date string, or None')
        object.__setattr__(self, 'alt_pick', _clean_text(self.alt_pick, 'alt_pick', 80))
        if self.baseline_trip_saves is not None and (
            type(self.baseline_trip_saves) is not int or self.baseline_trip_saves < 0
        ):
            raise ValueError('baseline_trip_saves must be a non-negative int or None')
        if self.status not in ACTIVE_STATUSES:
            raise ValueError(f'invalid status: {self.status!r}')
        object.__setattr__(self, 'invalidated_reason', _clean_text(self.invalidated_reason, 'invalidated_reason', 64))

    def is_long_term_memory_eligible(self) -> bool:
        """Ephemeral session decision state is strictly ineligible for long-term memory persistence."""
        return False

    def invalidate(self, reason: str) -> 'ActiveDecisionState':
        return replace(self, status='invalidated', invalidated_reason=_clean_text(reason, 'reason', 64) or 'invalidated')

    def to_trace(self) -> dict:
        return {
            'goal': self.goal,
            'candidate_entities': list(self.candidate_entities),
            'top_pick': self.top_pick,
            'key_rationale': list(self.key_rationale),
            'tradeoff': self.tradeoff,
            'switch_condition': self.switch_condition,
            'pending_verification_slots': list(self.pending_verification_slots),
            'linked_itinerary_version': self.linked_itinerary_version,
            'baseline_trip_saves': self.baseline_trip_saves,
            'invalidation_triggers': list(self.invalidation_triggers),
            'status': self.status,
            'invalidated_reason': self.invalidated_reason,
            'persisted_to_memory': False,
        }


def done_trip_save_count(state) -> int:
    """Count completed `trip_save` writes on `state.writes` (used as an explicit baseline, never a global kill switch)."""
    return sum(
        1 for write in (getattr(state, 'writes', ()) or ())
        if getattr(write, 'kind', None) == 'trip_save' and getattr(write, 'state', None) == 'done'
    )


def resolve_active_decision(state, request, *, event: str | None = None, target_date: date | None = None):
    """Resolve whether `state.active_decision` remains active or automatically invalidates.

    Returns `(active_decision_or_None, invalidated_reason_or_None)`.
    """
    decision = getattr(state, 'active_decision', None)
    if decision is None:
        return None, None
    if not isinstance(decision, ActiveDecisionState):
        raise TypeError('active_decision must be an ActiveDecisionState or None')
    if decision.status == 'invalidated':
        return None, decision.invalidated_reason or 'invalidated'
    if event in ('replan', 'abandon', 'date_change') and event in decision.invalidation_triggers:
        return None, event
    if event == 'trip_save' and 'replan' in decision.invalidation_triggers:
        return None, 'replan'
    trip = getattr(state, 'trip', None)
    current_version = getattr(trip, 'version', None)
    if (
        'itinerary_version_change' in decision.invalidation_triggers
        and decision.linked_itinerary_version is not None
        and current_version is not None
        and current_version != decision.linked_itinerary_version
    ):
        return None, 'itinerary_version_change'
    effective_date = target_date if target_date is not None else getattr(request, 'today', None)
    if (
        'date_change' in decision.invalidation_triggers
        and decision.trip_date is not None
        and effective_date is not None
        and effective_date != decision.trip_date
    ):
        return None, 'date_change'
    # Only invalidate on trip_save writes that landed AFTER the decision's recorded baseline count.
    if (
        decision.baseline_trip_saves is not None
        and 'replan' in decision.invalidation_triggers
        and done_trip_save_count(state) > decision.baseline_trip_saves
    ):
        return None, 'replan'
    return decision, None


def context_line(decision: ActiveDecisionState) -> str:
    """Render concise single-block context text for section ⑥ (never section ①–⑤a or `prefix_key()`)."""
    parts = [f'goal={decision.goal}']
    if decision.candidate_entities:
        parts.append('candidates=' + ', '.join(decision.candidate_entities))
    if decision.top_pick:
        parts.append(f'top_pick={decision.top_pick}')
    if decision.key_rationale:
        parts.append('rationale=' + '; '.join(decision.key_rationale))
    if decision.tradeoff:
        parts.append(f'tradeoff={decision.tradeoff}')
    if decision.switch_condition:
        parts.append(f'switch_when={decision.switch_condition}')
    if decision.pending_verification_slots:
        parts.append('pending_verify=' + ', '.join(decision.pending_verification_slots))
    if decision.linked_itinerary_version:
        parts.append(f'itinerary_version={decision.linked_itinerary_version}')
    return (
        'Active decision state (ephemeral, not saved to memory; anchor follow-ups on top_pick/candidates): '
        + '; '.join(parts) + '.'
    )


def epistemic_separation_rule() -> str:
    """Section ⑦ rule enforcing unique top pick + switch condition and 3-way epistemic separation."""
    return (
        'Recommendation contract: lead with one top pick, 1–2 concrete reasons, 1 main tradeoff, and the exact '
        'condition to switch to an alternative. Clearly separate: '
        "(1) Lio's Picks (recommendation rationale), "
        '(2) Lio Verified (verified venue-specific fields and their validity window only — never invent unverified status), '
        'and (3) execution status (opening an external link or preview is NOT a booking; Lio cannot book or reserve).'
    )


def from_decision_outcome(
    goal: str,
    outcome,
    *,
    candidate_entities=(),
    linked_itinerary_version=None,
    trip_date=None,
    baseline_trip_saves: int | None = None,
):
    """Build an ephemeral `ActiveDecisionState` from a `decision.DecisionOutcome`."""
    pending = []
    if getattr(outcome, 'discriminating_question', None):
        pending.append(outcome.discriminating_question)
    for key in getattr(outcome, 'stale_keys', ()) or ():
        if key not in pending:
            pending.append(key)
    for row in (getattr(outcome, 'matrix', None) or {}).values():
        for k, status in row.items():
            if status == 'unknown' and k not in pending:
                pending.append(k)
    candidates = tuple(candidate_entities) or tuple((getattr(outcome, 'matrix', None) or {}).keys())
    return ActiveDecisionState(
        goal=goal,
        candidate_entities=candidates,
        top_pick=getattr(outcome, 'primary_id', None),
        key_rationale=getattr(outcome, 'primary_reason_keys', ()) or (),
        tradeoff=getattr(outcome, 'tradeoff', None),
        switch_condition=getattr(outcome, 'alt_when', None),
        pending_verification_slots=tuple(pending),
        linked_itinerary_version=linked_itinerary_version,
        trip_date=trip_date,
        alt_pick=getattr(outcome, 'alt_id', None),
        baseline_trip_saves=baseline_trip_saves,
    )


@dataclass(frozen=True)
class RecommendationSummary:
    """Structured recommendation separating `Lio's Picks`, `Lio Verified`, and execution status."""
    top_pick: str
    key_rationale: tuple
    tradeoff: str
    switch_condition: str | None
    alt_pick: str | None
    lio_picks_label: str
    lio_verified_status: str  # 'verified' | 'stale' | 'unknown'
    verified_fields: tuple
    execution_status: str  # 'not_attempted' | 'link_only' | 'proposed' | 'confirmed_external'
    booking_completed: bool = False

    def __post_init__(self):
        if self.execution_status not in EXECUTION_STATUSES:
            raise ValueError(f'invalid execution_status: {self.execution_status!r}')
        # Hard invariant: a jump link or proposal is NEVER a completed booking.
        if self.execution_status in ('not_attempted', 'link_only', 'proposed') and self.booking_completed:
            raise ValueError('booking_completed cannot be True when execution_status is not confirmed_external')

    def render_text(self, *, locale: str = 'en') -> str:
        zh = str(locale or '').casefold().startswith('zh')
        reasons = '；'.join(self.key_rationale) if zh else '; '.join(self.key_rationale)
        verified_note = (
            f'已核实字段：{", ".join(self.verified_fields)}' if zh and self.verified_fields
            else ('暂未核实具体字段，出发前请以官方/门店为准' if zh and self.lio_verified_status != 'verified'
                  else ('已核实当前记录有效' if zh
                        else (f'Verified fields: {", ".join(self.verified_fields)}' if self.verified_fields
                              else ('Not yet verified — confirm live details directly' if self.lio_verified_status != 'verified'
                                    else 'Verified on current record'))))
        )
        exec_note = {
            'not_attempted': '尚未执行预订' if zh else 'No booking attempted',
            'link_only': '仅提供参考链接，不代表已预订成功' if zh else 'Link only — not a completed booking',
            'proposed': '仅生成草案，确认前未生效且未预订' if zh else 'Draft proposal only — not saved or booked',
            'confirmed_external': '已在外部平台确认' if zh else 'Confirmed externally',
        }[self.execution_status]
        switch_line = (
            f'换选条件：{self.switch_condition}' + (f'（可改选 {self.alt_pick}）' if self.alt_pick else '')
            if zh and self.switch_condition
            else (f'Switch when: {self.switch_condition}' + (f' (alt: {self.alt_pick})' if self.alt_pick else '')
                  if self.switch_condition
                  else ('暂无备选换选条件' if zh else 'No alternative switch condition specified'))
        )
        if zh:
            return (
                f"[{self.lio_picks_label}] 首选：{self.top_pick}\n"
                f"理由：{reasons}\n"
                f"代价：{self.tradeoff}\n"
                f"{switch_line}\n"
                f"[Lio Verified] {verified_note}\n"
                f"执行状态：{exec_note}"
            )
        return (
            f"[{self.lio_picks_label}] Top pick: {self.top_pick}\n"
            f"Why: {reasons}\n"
            f"Tradeoff: {self.tradeoff}\n"
            f"{switch_line}\n"
            f"[Lio Verified] {verified_note}\n"
            f"Execution status: {exec_note}"
        )


def format_recommendation(
    outcome,
    *,
    verified_fields=(),
    execution_status: str = 'link_only',
    lio_picks_label: str = "Lio's Picks",
) -> RecommendationSummary | None:
    """Build a `RecommendationSummary` from a decided `DecisionOutcome` (returns `None` when not decided)."""
    if outcome is None or getattr(outcome, 'status', None) != 'decided' or not getattr(outcome, 'primary_id', None):
        return None
    status = getattr(outcome, 'verified_status', 'unknown')
    if status not in ('verified', 'stale', 'unknown'):
        status = 'unknown'
    return RecommendationSummary(
        top_pick=outcome.primary_id,
        key_rationale=tuple(outcome.primary_reason_keys or ('matched_candidate',)),
        tradeoff=outcome.tradeoff or 'Confirm live details before heading out.',
        switch_condition=outcome.alt_when,
        alt_pick=outcome.alt_id,
        lio_picks_label=lio_picks_label,
        lio_verified_status=status,
        verified_fields=tuple(verified_fields),
        execution_status=execution_status,
        booking_completed=False,
    )


# --- v3 Tombstone-Preserving Entity Reference Snapshot ----------------------------------------------------------
# Erasing or removing `ref_1` (e.g. a hotel the traveler wants forgotten) MUST leave a tombstone at index 1 and
# NEVER compact or renumber `ref_2` ("the 2nd restaurant") onto `ref_3`. Pure and regex-free.

@dataclass(frozen=True)
class EntityRef:
    ref_id: str
    index: int
    kind: str
    label: str | None = None
    entity_id: str | None = None
    tombstoned: bool = False
    tombstoned_reason: str | None = None

    def __post_init__(self):
        if type(self.index) is not int or self.index < 1:
            raise ValueError('EntityRef.index must be an int >= 1')
        if not isinstance(self.ref_id, str) or not self.ref_id.strip():
            raise ValueError('EntityRef.ref_id must be a non-empty string')
        if not isinstance(self.kind, str) or not self.kind.strip():
            raise ValueError('EntityRef.kind must be a non-empty string')
        if self.tombstoned:
            # Zero-echo invariant: a tombstoned slot holds neither label nor entity_id.
            object.__setattr__(self, 'label', None)
            object.__setattr__(self, 'entity_id', None)
        else:
            cleaned = _clean_text(self.label, 'label', 120)
            if not cleaned:
                raise ValueError('active EntityRef requires a non-empty label')
            object.__setattr__(self, 'label', cleaned)
            object.__setattr__(self, 'entity_id', _clean_text(self.entity_id, 'entity_id', 80))


@dataclass(frozen=True)
class EntityRefSnapshot:
    """Stable ordinal reference map (`ref_1`, `ref_2`, ...) with non-shifting tombstones for erasure turns."""
    refs: tuple = ()
    next_index: int = 1
    scope_epoch: int | None = None

    def __post_init__(self):
        refs = tuple(self.refs)
        seen_ids = set()
        seen_indices = set()
        max_idx = 0
        for item in refs:
            if not isinstance(item, EntityRef):
                raise TypeError('EntityRefSnapshot.refs must contain EntityRef instances')
            if item.ref_id in seen_ids or item.index in seen_indices:
                raise ValueError('duplicate ref_id or index in EntityRefSnapshot')
            seen_ids.add(item.ref_id)
            seen_indices.add(item.index)
            if item.index > max_idx:
                max_idx = item.index
        if self.next_index <= max_idx:
            object.__setattr__(self, 'next_index', max_idx + 1)

    @classmethod
    def from_entities(cls, entities, *, default_kind='place', scope_epoch=None) -> 'EntityRefSnapshot':
        """Create a snapshot from labels or `(label, kind[, entity_id])` tuples."""
        refs = []
        idx = 1
        for entry in entities:
            if isinstance(entry, EntityRef):
                refs.append(entry)
                idx = max(idx, entry.index + 1)
                continue
            if isinstance(entry, dict):
                label = entry.get('label')
                kind = entry.get('kind', default_kind)
                eid = entry.get('entity_id')
            elif isinstance(entry, tuple):
                label = entry[0]
                kind = entry[1] if len(entry) > 1 else default_kind
                eid = entry[2] if len(entry) > 2 else None
            else:
                label, kind, eid = str(entry), default_kind, None
            refs.append(EntityRef(ref_id=f'ref_{idx}', index=idx, kind=kind, label=label, entity_id=eid))
            idx += 1
        return cls(refs=tuple(refs), next_index=idx, scope_epoch=scope_epoch)

    def append(self, label: str, *, kind: str = 'place', entity_id: str | None = None) -> 'EntityRefSnapshot':
        idx = self.next_index
        new_ref = EntityRef(ref_id=f'ref_{idx}', index=idx, kind=kind, label=label, entity_id=entity_id)
        return EntityRefSnapshot(refs=(*self.refs, new_ref), next_index=idx + 1, scope_epoch=self.scope_epoch)

    def tombstone(
        self,
        ref_id_or_index,
        *,
        reason: str = 'erased',
        new_scope_epoch: int | None = None,
    ) -> 'EntityRefSnapshot':
        """Mark a reference slot as tombstoned in place without renumbering any other reference."""
        updated = []
        for item in self.refs:
            matched = (
                (type(ref_id_or_index) is int and item.index == ref_id_or_index)
                or (type(ref_id_or_index) is str and item.ref_id == ref_id_or_index)
            )
            if matched:
                updated.append(
                    EntityRef(
                        ref_id=item.ref_id,
                        index=item.index,
                        kind=item.kind,
                        label=None,
                        entity_id=None,
                        tombstoned=True,
                        tombstoned_reason=_clean_text(reason, 'reason', 64) or 'erased',
                    )
                )
            else:
                updated.append(item)
        epoch = self.scope_epoch if new_scope_epoch is None else new_scope_epoch
        return EntityRefSnapshot(refs=tuple(updated), next_index=self.next_index, scope_epoch=epoch)

    @staticmethod
    def _term_matches(short: str, long: str) -> bool:
        """Pure regex-free boundary-aware match: prevents short labels like 'Bar' or 'W' from matching
        inside unrelated words like 'Barcelona' or 'Rosewood Hotel', while preserving CJK & phrase hits."""
        if not short or not long:
            return False
        if short == long:
            return True
        if len(short) < 2:
            return False
        if short.isascii():
            start = 0
            slen = len(short)
            llen = len(long)
            while True:
                idx = long.find(short, start)
                if idx < 0:
                    return False
                before_ok = idx == 0 or not (long[idx - 1].isascii() and long[idx - 1].isalnum())
                after_pos = idx + slen
                after_ok = after_pos == llen or not (long[after_pos].isascii() and long[after_pos].isalnum())
                if before_ok and after_ok:
                    return True
                start = idx + 1
        return short in long

    def tombstone_matching(
        self,
        terms,
        *,
        reason: str = 'erased',
        new_scope_epoch: int | None = None,
    ) -> 'EntityRefSnapshot':
        """Tombstone every active ref whose label or entity_id matches any erased target phrase (case-insensitive)."""
        needles = tuple(
            cleaned.casefold()
            for term in terms
            if isinstance(term, str) and (cleaned := ' '.join(term.split()).strip())
        )
        if not needles:
            return self
        updated = []
        changed = False
        for item in self.refs:
            if item.tombstoned:
                updated.append(item)
                continue
            hay_label = (item.label or '').casefold()
            hay_id = (item.entity_id or '').casefold()
            hit = any(
                self._term_matches(needle, hay_label)
                or self._term_matches(hay_label, needle)
                or (hay_id and self._term_matches(needle, hay_id))
                for needle in needles
            )
            if hit:
                changed = True
                updated.append(
                    EntityRef(
                        ref_id=item.ref_id,
                        index=item.index,
                        kind=item.kind,
                        label=None,
                        entity_id=None,
                        tombstoned=True,
                        tombstoned_reason=_clean_text(reason, 'reason', 64) or 'erased',
                    )
                )
            else:
                updated.append(item)
        if not changed and new_scope_epoch is None:
            return self
        epoch = self.scope_epoch if new_scope_epoch is None else new_scope_epoch
        return EntityRefSnapshot(refs=tuple(updated), next_index=self.next_index, scope_epoch=epoch)

    def get_ordinal(self, ordinal: int) -> EntityRef | None:
        """Return the slot (active or tombstoned) at its original 1-based ordinal without shifting."""
        for item in self.refs:
            if item.index == ordinal:
                return item
        return None

    def resolve_ordinal(self, ordinal: int) -> EntityRef | None:
        """Return the active `EntityRef` at its original 1-based ordinal, or `None` if tombstoned/absent."""
        item = self.get_ordinal(ordinal)
        if item is None or item.tombstoned:
            return None
        return item

    def context_summary(self) -> str:
        """Section-⑥ summary preserving original ordinals and hiding erased labels."""
        if not self.refs:
            return ''
        parts = []
        for item in self.refs:
            if item.tombstoned:
                parts.append(f'{item.ref_id} ({item.kind}): [removed]')
            else:
                parts.append(f'{item.ref_id} ({item.kind}): {item.label}')
        return 'Session entity refs (stable ordinals; do not renumber removed slots): ' + '; '.join(parts) + '.'
