"""The #763 Fake seam and L2-W3 (#3586) Layer 0 sandbox whitelist contracts."""
from dataclasses import dataclass
import hashlib
import json
import math
from typing import Protocol

from backend.strict_json.cj_strict_json import reject_duplicates

VERSION = "G2C-offline-candidate.1"
SLOTS = ("prompt.answer_style", "tool.lookup.description", "example.clarification")
SEED = dict(zip(SLOTS, ("Be helpful.", "Look up public travel facts.", "Ask for missing details.")))
TASKS = [{"id": "fake-en", "language": "en"}, {"id": "fake-zh", "language": "zh"}]
TARGETS = dict(zip(SLOTS, (
    "Answer the travel question directly; clarify only a required missing detail.",
    "Look up public travel facts; report a failed lookup explicitly.",
    "Missing destination: ask which city. 已有目的地：直接回答。",
)))

# L2-W3 (#3586): Layer 1 safe whitelist slots exposed to GEPA 0.1.4 evolution.
# Safety gates, verification, cards, scorers, billing, auth, and holdout sets are permanently excluded.
ALLOWED_SLOTS = (
    "intent_packs",
    "posture_guides",
    "tool_descriptions",
    "memory_templates",
    "router_thresholds",
)
FORBIDDEN_SLOT_TOKENS = (
    "safety_gate",
    "verify",
    "cards",
    "scorer",
    "billing",
    "auth",
    "holdout",
    "sealed_holdout",
    "identity",
    "permissions",
    "metering",
    "save_condition",
)
SANDBOX_SEED_SLOTS = {
    "intent_packs": (
        "When handling traveler requests across different intents, carefully read the available task guide, "
        "confirm any details that seem missing, look up place or policy tools before giving an answer, "
        "and summarize the steps in a helpful way."
    ),
    "posture_guides": (
        "Apply the plan, decide, do, explain, or troubleshoot response posture as appropriate; "
        "state the general recommendation or next action first, explain your reasoning clearly, "
        "and include helpful caveats when details may vary."
    ),
    "tool_descriptions": (
        "Use place search, place detail, transit route, fact lookup, weather, currency conversion, "
        "or edit_trip proposal tools whenever they might be useful for answering the question. "
        "Try another lookup if something appears incomplete."
    ),
    "memory_templates": (
        "Include the active traveler memory items and any companion notes along with their scope and "
        "provenance details inside the context summary before starting to plan or recommend places."
    ),
    "router_thresholds": (
        "Classify incoming traveler messages into policy, transport, food allergy, stay comparison, "
        "shopping, or trip-edit intents using general keyword boundaries with confidence_floor=0.60 "
        "for routing decisions."
    ),
}


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def digest(value):
    return hashlib.sha256(canonical(value).encode()).hexdigest()


def read_json(path):
    return json.loads(path.read_text(), object_pairs_hook=reject_duplicates(ValueError, "duplicate JSON key"))


def fragments(value, keys=SLOTS):
    # External proposal / persisted configuration boundary. Text is never executable.
    if not isinstance(value, dict) or set(value) != set(keys):
        raise ValueError("candidate may contain only the selected Fake text slots")
    if any(not isinstance(v, str) or not v.strip() or len(v) > 16000 for v in value.values()):
        raise ValueError("invalid text fragment")
    return dict(value)


def _is_forbidden_slot_name(name: str) -> bool:
    norm = name.strip().lower()
    segments = set()
    for part in norm.replace("/", ".").replace("-", ".").replace(":", ".").split("."):
        if part:
            segments.add(part)
            segments.update(tok for tok in part.split("_") if tok)
    for token in FORBIDDEN_SLOT_TOKENS:
        if token in norm or token in segments:
            return True
    return False


def assert_slot_allowed(name: str, allowed_keys=ALLOWED_SLOTS) -> str:
    """Fail-closed whitelist + explicit blacklist check for Layer 1 GEPA slot mutations."""
    if not isinstance(name, str) or not name.strip():
        raise ValueError("slot name must be a non-empty string")
    key = name.strip()
    if _is_forbidden_slot_name(key):
        raise ValueError(f"forbidden_slot_rejected:{key}")
    allowed = tuple(allowed_keys)
    if any(_is_forbidden_slot_name(k) or k not in ALLOWED_SLOTS for k in allowed):
        raise ValueError("allowed_keys must be a subset of ALLOWED_SLOTS")
    if key not in allowed:
        raise ValueError(f"slot_not_in_whitelist:{key}")
    return key


def validate_sandbox_slots(value, keys=ALLOWED_SLOTS, *, partial: bool = False) -> dict[str, str]:
    """Validate Layer 1 candidate or partial reflection patch strictly against ALLOWED_SLOTS."""
    if not isinstance(value, dict):
        raise ValueError("sandbox candidate must be a dict")
    if not value:
        raise ValueError("sandbox candidate cannot be empty")
    expected = tuple(keys)
    for k in value:
        assert_slot_allowed(k, expected)
    if not partial and set(value) != set(expected):
        missing = sorted(set(expected) - set(value))
        raise ValueError(f"missing_required_slots:{','.join(missing)}")
    cleaned: dict[str, str] = {}
    for k, v in value.items():
        if not isinstance(v, str) or not v.strip() or "\x00" in v or len(v) > 16000:
            raise ValueError(f"invalid_slot_text:{k}")
        cleaned[k] = v
    return cleaned


@dataclass(frozen=True)
class Limits:
    task_calls: int = 48
    score_calls: int = 48
    reflection_calls: int = 6
    seconds: float = 300
    seed: int = 7

    def __post_init__(self):
        for n in (self.task_calls, self.score_calls, self.reflection_calls):
            if type(n) is not int or not 1 <= n <= 10000:
                raise ValueError("call limits must be integers in 1..10000")
        if not math.isfinite(self.seconds) or not 0 < self.seconds <= 86400:
            raise ValueError("seconds must be in (0, 86400]")
        if type(self.seed) is not int or not 0 <= self.seed <= 2**32 - 1:
            raise ValueError("invalid seed")


class KnownFailure(Exception):
    """A definite failed attempt, with no uncertain external effect."""


class Halt(BaseException):
    """Control-flow stop; bypass GEPA's catch-Exception reflection retry."""


class RejectedResult(Halt):
    """A definite rejection of a recorded response, with no automatic retry."""


class TaskCaller(Protocol):
    def call(self, task: dict, candidate: dict[str, str], *, attempt_id: str, timeout: float) -> dict: ...


class Scorer(Protocol):
    def score(self, task: dict, observation: dict, *, attempt_id: str, timeout: float) -> dict: ...


class Reflector(Protocol):
    def propose(self, candidate: dict[str, str], feedback: dict, components: list[str],
                *, attempt_id: str, timeout: float) -> dict[str, str]: ...


class FakeCalls:
    """Deterministic public synthetic controls. No SDK, credentials, tools or network."""
    def call(self, task, candidate, *, attempt_id, timeout):
        return {"version": "fake-observation.1", "task_id": task["id"], "attempt_id": attempt_id,
                "matched_slots": sum(candidate[k] == TARGETS[k] for k in SLOTS)}

    def score(self, task, observation, *, attempt_id, timeout):
        return {"version": "fake-score.1", "status": "PASS", "score": observation["matched_slots"] / 3,
                "feedback": "Synthetic slot-match control only; no real quality inference."}

    def propose(self, candidate, feedback, components, *, attempt_id, timeout):
        return {key: TARGETS[key] for key in components}


def observation(value, task, attempt_id):
    if (not isinstance(value, dict) or set(value) != {"version", "task_id", "attempt_id", "matched_slots"}
            or value["version"] != "fake-observation.1" or value["task_id"] != task["id"]
            or value["attempt_id"] != attempt_id or type(value["matched_slots"]) is not int
            or not 0 <= value["matched_slots"] <= 3):
        raise ValueError("invalid or misbound Fake observation")
    return value


def score_result(value):
    if (not isinstance(value, dict) or set(value) != {"version", "status", "score", "feedback"}
            or value["version"] != "fake-score.1" or value["status"] not in {"PASS", "FAIL", "UNKNOWN", "UNRUN"}
            or not isinstance(value["feedback"], str)):
        raise ValueError("invalid Fake score")
    if value["status"] in {"UNKNOWN", "UNRUN"}:
        raise Halt("score evidence incomplete; no candidate selection")
    if (type(value["score"]) not in (int, float) or not math.isfinite(value["score"])
            or not 0 <= value["score"] <= 1 or (value["status"] == "FAIL" and value["score"] != 0)):
        raise ValueError("invalid score magnitude")
    return value
