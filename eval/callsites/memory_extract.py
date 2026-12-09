"""Call point `memory.lio_extract.1` (memory candidate extraction, after Lio answers).

The request is built the way production builds it: cj_memory_jobs.model_v2.SYSTEM and a MEMORY-EXTRACT-DATA@2
payload with opaque message references (model_v2.reference), the Lio preference slots and the same policy limits
(local_lio_memory: subjects {'self'}, 4 entries, 500 bytes). The output goes through production's own
model_v2.parse_output; anything it rejects is a format failure. A case is correct when the set of extracted slots
equals the labelled set (an empty set for messages that hold no lasting preference).
"""
from hashlib import sha256
import json
from pathlib import Path
from types import SimpleNamespace

from cj_api.lio_memory_preferences import PREFERENCE_SLOTS
from cj_memory_jobs import model_v2
from cj_memory_jobs.extraction import CollectionPolicy, CollectionUnavailable, InvalidExtraction
from cj_strict_json import compact

from .core import Score

CASES = Path(__file__).with_name('memory_extract_cases.v1.json')
SCOPE = 'eval:callsites:memory-extract'
MAX_ENTRIES, MAX_TEXT_BYTES = 4, 500          # local_lio_memory.LioMemory: CollectionPolicy(..., 4, 500, ...)
MAX_TOKENS = 1024


def policy():
    return CollectionPolicy(frozenset({'self'}), frozenset(PREFERENCE_SLOTS), MAX_ENTRIES, MAX_TEXT_BYTES,
                            lambda entry: True, lambda entry, rows: False)


def messages(case):
    rows = []
    for index, text in enumerate(case['messages']):
        message_id = sha256(f"{case['id']}:{index}".encode()).hexdigest()[:32]
        receipt = SimpleNamespace(conversation_id='eval-conversation', generation=1, sequence=index + 1,
                                  message_id=message_id, input_sha256=sha256(text.encode()).hexdigest())
        rows.append(SimpleNamespace(receipt=receipt, text=text))
    return tuple(rows)


class MemoryExtract:
    name = 'memory.lio_extract.1'

    def cases(self, path=CASES):
        data = json.loads(Path(path).read_text(encoding='utf-8'))
        for case in data['cases']:
            unknown = set(case['slots']) - PREFERENCE_SLOTS
            if unknown:
                raise ValueError(f"{case['id']}: unknown slots {sorted(unknown)}")
        return data['cases']

    def request(self, case):
        rows = messages(case)
        value = dict(version=model_v2.DATA_VERSION, purpose='incremental', subjects=['self'],
                     slots=sorted(PREFERENCE_SLOTS), max_entries=MAX_ENTRIES, max_text_bytes=MAX_TEXT_BYTES,
                     source_fingerprint=sha256(case['id'].encode()).hexdigest(), end_ref=None, omitted_count=0,
                     messages=[dict(ref=model_v2.reference(SCOPE, row), text=row.text) for row in rows])
        raw = compact(value, sort_keys=True, allow_nan=True).decode('utf-8')
        return dict(system=model_v2.SYSTEM, messages=[dict(role='user', content=raw)], max_tokens=MAX_TOKENS)

    def score(self, case, text):
        try:
            parsed = model_v2.parse_output(text.encode('utf-8'), messages(case), policy(), SCOPE)
        except (InvalidExtraction, CollectionUnavailable) as error:
            return Score(False, False, f'rejected: {error}')
        got = {item.entry.slot for item in parsed}
        want = set(case['slots'])
        return Score(True, got == want, '' if got == want else f'got {sorted(got)} want {sorted(want)}')
