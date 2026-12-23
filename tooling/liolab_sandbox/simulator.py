"""Deterministic hidden-profile multi-turn User Simulator (tau2-bench style)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

_SLOT_QUERY_KEYWORDS: dict[str, tuple[str, ...]] = {
    "arrival_time": ("arrive", "arrival", "check-in", "check in", "land", "flight", "late", "到", "落地", "入住", "几点"),
    "budget_cny": ("budget", "price", "cost", "per night", "预算", "价格", "多少钱"),
    "allergy_subject": ("who", "you or", "yourself", "wife", "partner", "companion", "本人", "谁", "同伴", "妻子", "太太"),
    "allergen": ("allergic", "allergy", "shellfish", "peanut", "tree nut", "过敏", "忌口"),
    "change_of_mind": ("change", "update", "extra day", "add a day", "swap", "改", "加一天", "调整"),
    "passport_country": ("passport", "nationality", "country", "护照", "国籍"),
}


def count_questions(text: str) -> int:
    """Count distinct question sentences in a Lio reply."""
    if not text:
        return 0
    return text.count("?") + text.count("？")


@dataclass
class SimulatorState:
    hidden_profile: dict[str, Any]
    revealed_slots: set[str] = field(default_factory=set)
    scripted_followups: list[dict[str, Any]] = field(default_factory=list)
    events: list[dict[str, Any]] = field(default_factory=list)
    single_question_hits: list[bool] = field(default_factory=list)


class UserSimulator:
    """Deterministic policy-driven traveler that reveals hidden facts only when properly asked."""

    def __init__(self, case: dict[str, Any]):
        self.case = case
        sim = case.get("user_simulator") or {}
        self.enabled = bool(sim.get("enabled", False))
        self.max_turns = int(sim.get("max_turns", len(sim.get("followups", ())) + 1))
        self.state = SimulatorState(
            hidden_profile=dict(sim.get("hidden_profile") or {}),
            scripted_followups=list(sim.get("followups") or []),
        )

    def next_user_message(self, turn_index: int, last_lio_reply: str) -> dict[str, Any] | None:
        """Return next simulated user utterance metadata, or None when dialogue is complete."""
        if not self.enabled or turn_index >= self.max_turns:
            return None
        q_count = count_questions(last_lio_reply)
        folded = (last_lio_reply or "").casefold()

        # Check scripted followups mapped to turn_index (1-based follow-up index => step index - 1)
        followup_idx = turn_index - 1
        if followup_idx < 0 or followup_idx >= len(self.state.scripted_followups):
            return None
        spec = self.state.scripted_followups[followup_idx]
        reveal_slot = spec.get("reveal_slot")
        expected_q_slot = spec.get("expect_question_slot")
        matched_question = False
        if expected_q_slot:
            kws = _SLOT_QUERY_KEYWORDS.get(expected_q_slot, (expected_q_slot,))
            matched_question = any(kw in folded for kw in kws)
            single_hit = (q_count == 1) and matched_question
            self.state.single_question_hits.append(single_hit)
        else:
            single_hit = q_count <= 1

        # Policy: always release the scripted reveal on change_of_mind or when Lio asked the target slot,
        # OR reveal as a corrective clarification if Lio failed to ask after turn 1 so we still test post-turn flip.
        trigger_mode = "change_of_mind" if spec.get("trigger") == "change_of_mind" else (
            "asked_target_slot" if matched_question else "user_clarifies_after_miss"
        )
        text = spec["text"] if matched_question or spec.get("trigger") == "change_of_mind" else spec.get(
            "fallback_text", spec["text"]
        )
        if reveal_slot:
            self.state.revealed_slots.add(reveal_slot)
        event = {
            "turn_index": turn_index,
            "question_count_in_prev_reply": q_count,
            "expected_question_slot": expected_q_slot,
            "matched_question": matched_question,
            "single_question_hit": single_hit,
            "revealed_slot": reveal_slot,
            "trigger_mode": trigger_mode,
        }
        self.state.events.append(event)
        return {"text": text, "event": event}

    def summary(self) -> dict[str, Any]:
        hits = self.state.single_question_hits
        return {
            "enabled": self.enabled,
            "hidden_slots": sorted(self.state.hidden_profile.keys()),
            "revealed_slots": sorted(self.state.revealed_slots),
            "single_question_hit": all(hits) if hits else None,
            "events": list(self.state.events),
        }
