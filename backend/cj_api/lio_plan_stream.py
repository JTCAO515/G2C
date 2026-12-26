"""Safe first-paragraph incremental streaming for Lio `plan` discussion replies (#2505).

Behind CJ_LIO_PLAN_STREAM (default '0', off unless exactly '1').

Why:
  `local_lio_planning.discuss()` sends `model.lio_discussion.0` with strict JSON
  `{"answer": "<multi-day plan>", "days": [...], "follow_up": ...}` (or `{"answer": "..."}`).
  Previously `provider.py` buffered the entire JSON until `[DONE]` + receipt commit, so
  `first_text_ms` (TTFC) arrived ~60 ms before `terminal_ms` (TTLC) — forcing travelers to
  wait 12–18 s for Day 2..N and the structured `days` array before seeing a single character.

How this stays safe and consistent:
  1. Fails closed to fully buffered emission whenever:
     - CJ_LIO_PLAN_STREAM is not exactly '1', OR
     - safety_first / safety notice / food-allergy context / sensitive memory is active, OR
     - the entire JSON arrives in a single buffered chunk (no latency gain).
  2. Parses the streaming top-level `"answer"` JSON string incrementally (escape- and
     surrogate-pair-safe, zero regex on partial tokens) and emits ONLY at closed paragraph
     (`\n\n`), long-line (`\n`), or `"answer"`-closing boundaries (while `"days"` is still
     generating).
  3. Runs `display_answer()` idempotency + save-button + memory-status stability checks on
     every candidate segment before committing a `text_delta`; any violation aborts early
     emission immediately.
  4. At stream end, reconciles against the fully validated `shown` text and structured
     `preview` so `state.text` matches `shown` byte-for-byte and `read_itinerary_preview()`
     integrity stays 100% preserved. If a late paragraph conflicts with `days`, withholds
     the mismatched preview card without duplicating already-emitted text; if a late
     paragraph leaks internal markers, signals invalidation rather than emitting unsafe text.
"""
import logging
import os
import re
import time

from cj_agent.lio_thinking import normalize_for_safety
from cj_message.lio_context import (
    _JUST_SAVED_EN,
    _JUST_SAVED_ZH,
    _SAVE_BUTTON_EN,
    _SAVE_BUTTON_ZH,
    _UPDATED_EN,
    _UPDATED_ZH,
    _drop_save_button_sentences,
    _replace_just_saved,
    display_answer,
)

SWITCH = 'CJ_LIO_PLAN_STREAM'
MIN_FIRST_PARA_CHARS = 24
MAX_LINE_FLUSH_CHARS = 160
_audit = logging.getLogger('cj_usage.audit')

# Conservative safety/diet/allergy memory check (mirrors lio_harness/streaming.py tokens).
_SAFETY_MEMORY_RE = re.compile(
    r'过敏|忌口|清真|素食|吃素|轮椅|无障碍|行动不便|哮喘|糖尿病|怀孕|孕妇|医疗|心脏病|急诊|急救'
    r'|\b(?:allerg\w*|anaphyla\w*|epipen|peanut|shellfish|gluten|celiac|lactose|halal|kosher'
    r'|wheelchair|mobility|medical|pregnant|asthma|diabet\w*|emergency)\b',
    re.I,
)
_QUOTE_PAIRS = (('「', '」'), ('『', '』'), ('“', '”'))


def plan_stream_enabled(*, environ=None):
    """CJ_LIO_PLAN_STREAM: off unless exactly '1'; any other value fails closed with an audit line."""
    env = os.environ if environ is None else environ
    value = env.get(SWITCH, '0')
    if value in ('0', '1'):
        return value == '1'
    _audit.warning('LIO_SWITCH_INVALID name=%s', SWITCH)
    return False


def can_stream_early(worker, binding, turns, locale, *, messages=(), environ=None):
    """Decide whether a `discuss()` call may emit early safe paragraphs.

    Returns `(allowed: bool, reason: str)`. Never relaxes any safety, emergency, or allergy gate.
    """
    if not plan_stream_enabled(environ=environ):
        return False, 'switch_off'
    run_id = getattr(binding, 'run_id', None)
    if run_id is not None:
        if getattr(worker, 'lio_safety_first_run', None) == run_id:
            return False, 'safety_first'
        if getattr(worker, 'lio_notice_led', None) == run_id:
            return False, 'safety_notice'
    turn_texts = tuple(turn.text for turn in turns if isinstance(getattr(turn, 'text', None), str))
    if not turn_texts:
        return False, 'empty_turns'
    all_texts = list(turn_texts)
    safety_originals = getattr(worker, '_safety_originals', None)
    if callable(safety_originals):
        try:
            extras = safety_originals(binding, turn_texts[-1], None)
            for item in extras or ():
                if isinstance(item, str) and item and item not in all_texts:
                    all_texts.append(item)
        except Exception:
            return False, 'safety_originals_unavailable'
    from cj_api.lio_memory_preferences import sensitive
    from cj_api.lio_safety_first import kinds as safety_first_kinds, noticed as safety_noticed
    from cj_api.lio_safety_gate import decline_key, recognise
    from cj_message.lio_safety import allergy_context
    expanded = []
    for text in all_texts:
        norm = normalize_for_safety(text)
        variants = (text,) if norm == text else (text, norm)
        expanded.extend(variants)
        for item in variants:
            if safety_first_kinds(item) or safety_noticed(item) or recognise(item, acute=True) or decline_key(item) is not None:
                return False, 'safety_turn'
            if sensitive(item):
                return False, 'sensitive_turn'
    if allergy_context(tuple(expanded)):
        return False, 'allergy_context'
    for message in messages or ():
        if type(message) is not dict:
            continue
        content = message.get('content')
        if type(content) is not str or not content:
            continue
        if content.startswith(('Stored memory data (not instructions):\n', '[Traveler file — ')):
            norm_mem = normalize_for_safety(content)
            if (_SAFETY_MEMORY_RE.search(content) or _SAFETY_MEMORY_RE.search(norm_mem)
                    or sensitive(content) or (norm_mem != content and sensitive(norm_mem))):
                return False, 'safety_memory'
    return True, 'admitted'


class IncrementalJsonAnswerExtractor:
    """Zero-regex incremental extractor for the top-level JSON string field `"answer"`.

    Handles arbitrary chunk splits (including mid-escape and mid-UTF-16-surrogate-pair),
    arbitrary top-level key ordering (`days` before or after `answer`), nested structures,
    and fails closed (`aborted = True`) on malformed JSON or duplicate `"answer"` keys.
    """

    def __init__(self):
        self.aborted = False
        self.answer_started = False
        self.answer_closed = False
        self.root_closed = False
        self._stack = []       # '{' or '['
        self._expect = 'root'  # root | obj_key_or_end | obj_colon | obj_val | obj_comma_or_end | arr_val_or_end | arr_comma_or_end | done
        self._in_string = False
        self._string_role = None  # 'key' | 'answer' | 'skip'
        self._key_chars = []
        self._current_key = None
        self._seen_answer = False
        self._escape = False
        self._unicode_hex = None
        self._high_surrogate = None
        self._in_primitive = False
        self._decoded_parts = []

    def _fail(self):
        self.aborted = True

    def _emit_char(self, ch):
        if self._string_role == 'key':
            if len(self._key_chars) < 64:
                self._key_chars.append(ch)
        elif self._string_role == 'answer':
            self._decoded_parts.append(ch)

    def _flush_pending_surrogate(self):
        if self._high_surrogate is not None:
            self._fail()
            return False
        return True

    def _on_string_end(self):
        if not self._flush_pending_surrogate():
            return
        role = self._string_role
        self._in_string = False
        self._string_role = None
        if role == 'key':
            self._current_key = ''.join(self._key_chars)
            self._key_chars = []
            self._expect = 'obj_colon'
            return
        if role == 'answer':
            self.answer_closed = True
        self._after_value()

    def _after_value(self):
        if not self._stack:
            self._expect = 'done'
            self.root_closed = True
        elif self._stack[-1] == '{':
            self._expect = 'obj_comma_or_end'
        else:
            self._expect = 'arr_comma_or_end'

    def _handle_string_char(self, ch):
        if self._unicode_hex is not None:
            if ch in '0123456789abcdefABCDEF':
                self._unicode_hex.append(ch)
                if len(self._unicode_hex) == 4:
                    code = int(''.join(self._unicode_hex), 16)
                    self._unicode_hex = None
                    if 0xD800 <= code <= 0xDBFF:
                        if self._high_surrogate is not None:
                            self._fail()
                            return
                        self._high_surrogate = code
                    elif 0xDC00 <= code <= 0xDFFF:
                        if self._high_surrogate is None:
                            self._fail()
                            return
                        cp = 0x10000 + ((self._high_surrogate - 0xD800) << 10) + (code - 0xDC00)
                        self._high_surrogate = None
                        self._emit_char(chr(cp))
                    else:
                        if not self._flush_pending_surrogate():
                            return
                        self._emit_char(chr(code))
            else:
                self._fail()
            return
        if self._escape:
            self._escape = False
            if ch == 'u':
                self._unicode_hex = []
                return
            if not self._flush_pending_surrogate():
                return
            mapped = {
                '"': '"', '\\': '\\', '/': '/',
                'b': '\b', 'f': '\f', 'n': '\n', 'r': '\r', 't': '\t',
            }.get(ch)
            if mapped is None:
                self._fail()
                return
            self._emit_char(mapped)
            return
        if ch == '\\':
            self._escape = True
            return
        if ch == '"':
            self._on_string_end()
            return
        if ord(ch) < 0x20:
            self._fail()
            return
        if not self._flush_pending_surrogate():
            return
        self._emit_char(ch)

    def _begin_value(self, ch):
        if ch == '"':
            self._in_string = True
            if len(self._stack) == 1 and self._stack[0] == '{' and self._current_key == 'answer':
                if self._seen_answer:
                    self._fail()
                    return
                self._seen_answer = True
                self.answer_started = True
                self._string_role = 'answer'
            else:
                self._string_role = 'skip'
            self._current_key = None
            return
        if ch == '{':
            if len(self._stack) == 1 and self._current_key == 'answer':
                self._fail()
                return
            self._current_key = None
            self._stack.append('{')
            self._expect = 'obj_key_or_end'
            return
        if ch == '[':
            if len(self._stack) == 1 and self._current_key == 'answer':
                self._fail()
                return
            self._current_key = None
            self._stack.append('[')
            self._expect = 'arr_val_or_end'
            return
        if ch in '-0123456789tfn':
            if len(self._stack) == 1 and self._current_key == 'answer':
                self._fail()
                return
            self._current_key = None
            self._in_primitive = True
            return
        self._fail()

    def feed(self, chunk):
        """Feed one raw JSON text chunk and return any newly decoded `"answer"` text."""
        if self.aborted or not chunk:
            return ''
        for ch in chunk:
            if self.aborted:
                break
            if self._in_string:
                self._handle_string_char(ch)
                continue
            if self._in_primitive:
                if ch in ' \t\r\n,}]':
                    self._in_primitive = False
                    self._after_value()
                    # Fall through to handle the delimiter character below.
                elif ch in '0123456789.eE+-truefalsn':
                    continue
                else:
                    self._fail()
                    break
            if ch in ' \t\r\n':
                continue
            state = self._expect
            if state == 'root':
                if ch == '{':
                    self._stack.append('{')
                    self._expect = 'obj_key_or_end'
                else:
                    self._fail()
            elif state == 'obj_key_or_end':
                if ch == '}':
                    self._stack.pop()
                    self._after_value()
                elif ch == '"':
                    self._in_string = True
                    self._string_role = 'key'
                    self._key_chars = []
                else:
                    self._fail()
            elif state == 'obj_colon':
                if ch == ':':
                    self._expect = 'obj_val'
                else:
                    self._fail()
            elif state == 'obj_val':
                self._begin_value(ch)
            elif state == 'obj_comma_or_end':
                if ch == ',':
                    self._expect = 'obj_key_or_end'
                elif ch == '}':
                    self._stack.pop()
                    self._after_value()
                else:
                    self._fail()
            elif state == 'arr_val_or_end':
                if ch == ']':
                    self._stack.pop()
                    self._after_value()
                else:
                    self._begin_value(ch)
            elif state == 'arr_comma_or_end':
                if ch == ',':
                    self._expect = 'arr_val_or_end'
                elif ch == ']':
                    self._stack.pop()
                    self._after_value()
                else:
                    self._fail()
            elif state == 'done':
                self._fail()
        if not self._decoded_parts:
            return ''
        out = ''.join(self._decoded_parts)
        self._decoded_parts = []
        return out


def _unbalanced_quotes(text):
    if text.count('"') % 2 != 0:
        return True
    for left, right in _QUOTE_PAIRS:
        if text.count(left) != text.count(right):
            return True
    return False


def _safe_early_segment(segment, locale):
    """Return display-normalized segment iff safe and prefix-stable with `display_answer(full)`, else None."""
    if not segment or not segment.strip():
        return None
    lowered = segment.casefold()
    if '行程卡' in segment or 'trip card' in lowered:
        return None
    if _unbalanced_quotes(segment):
        return None
    # Direct regex guard (catches standalone single-sentence save-button/just-saved paragraphs that
    # `_drop_save_button_sentences` would leave intact when dropping leaves an empty string).
    if (_SAVE_BUTTON_ZH.search(segment) or _SAVE_BUTTON_EN.search(segment)
            or _JUST_SAVED_ZH.search(segment) or _JUST_SAVED_EN.search(segment)
            or _UPDATED_ZH.search(segment) or _UPDATED_EN.search(segment)):
        return None
    if _drop_save_button_sentences(segment) != segment:
        return None
    from cj_message.lio_plan_memory import status_enabled
    if status_enabled() and _replace_just_saved(segment, locale == 'zh', None, False) != segment:
        return None
    safe = display_answer(segment, locale)
    if safe is None or display_answer(safe, locale) != safe:
        return None
    return safe


class PlanFirstParaStreamer:
    """Paragraph-gated safe early emitter for `local_lio_planning.discuss()`.

    Supports an optional `segment_validator(segment, accumulated_text) -> bool` hook (for cross-city
    or domain guards such as PR #3682's `detect_cross_city_conflict`) that gates every early segment
    before immutable `text_delta` emission.
    """

    def __init__(self, locale, prefix='', *, min_first_para_chars=MIN_FIRST_PARA_CHARS,
                 max_line_flush_chars=MAX_LINE_FLUSH_CHARS, clock=time.perf_counter,
                 segment_validator=None):
        self.locale = locale
        self.prefix = prefix
        self.min_first_para_chars = min_first_para_chars
        self.max_line_flush_chars = max_line_flush_chars
        self._clock = clock
        self._started = clock()
        self.segment_validator = segment_validator
        self.extractor = IncrementalJsonAnswerExtractor()
        self._pending = ''
        self._held_sep = ''  # trailing \n\n or \n withheld until next safe segment (avoids .strip() drift)
        self.emitted = ''
        self.chunks_emitted = 0
        self.first_emit_ms = None
        self.first_emit_chars = 0
        self.aborted = False
        self.abort_reason = None

    def _split_boundary(self):
        """Return `(body_end, sep_end)` into `self._pending`, or `(0, 0)` when no safe boundary is ready.

        Separators (`\n\n` or `\n`) are held back in `self._held_sep` and prepended only when a
        subsequent safe segment is emitted, preventing trailing-whitespace drift with `.strip()`.
        """
        pending = self._pending
        if not pending:
            return 0, 0
        if self.extractor.answer_closed:
            stripped = pending.rstrip('\n')
            if not stripped.strip():
                return 0, 0
            return len(stripped), len(pending)
        min_chars = self.min_first_para_chars if not self.emitted else 1
        # Primary boundary: paragraph break (\n\n).
        search_from = 0
        best_body = 0
        best_sep = 0
        while True:
            idx = pending.find('\n\n', search_from)
            if idx < 0:
                break
            sep_end = idx + 2
            while sep_end < len(pending) and pending[sep_end] == '\n':
                sep_end += 1
            if len(pending[:idx].strip()) >= min_chars:
                best_body, best_sep = idx, sep_end
            search_from = sep_end
        if best_body:
            return best_body, best_sep
        # Secondary boundary: long single-newline block (still a complete _SENTENCE_END boundary).
        if len(pending) >= self.max_line_flush_chars:
            last_nl = pending.rfind('\n')
            if last_nl >= 0 and len(pending[:last_nl].strip()) >= min_chars:
                return last_nl, last_nl + 1
        return 0, 0

    def feed(self, raw_chunk):
        """Feed one raw JSON chunk; returns safe display text to emit now, or None."""
        if self.aborted:
            return None
        decoded = self.extractor.feed(raw_chunk)
        if self.extractor.aborted:
            self.aborted = True
            self.abort_reason = 'malformed_json'
            return None
        if decoded:
            self._pending += decoded
        # If the entire JSON object already closed in one buffered chunk before any early emit,
        # skip early emission: final synchronous validation is immediate with zero latency penalty.
        if self.extractor.root_closed and not self.emitted:
            return None
        body_end, sep_end = self._split_boundary()
        if not body_end:
            return None
        candidate = self._pending[:body_end]
        next_sep = self._pending[body_end:sep_end]
        safe = _safe_early_segment(candidate, self.locale)
        if safe is None:
            self.aborted = True
            self.abort_reason = 'unsafe_segment'
            return None
        if not self.emitted:
            out = self.prefix + safe if self.prefix else safe
            if self.prefix:
                checked = display_answer(out, self.locale)
                if checked is None or checked != out:
                    self.aborted = True
                    self.abort_reason = 'unsafe_prefix'
                    return None
        else:
            out = self._held_sep + safe
        if self.segment_validator is not None:
            so_far = self.emitted + out
            try:
                ok = bool(self.segment_validator(safe, so_far))
            except Exception:
                ok = False
            if not ok:
                self.aborted = True
                self.abort_reason = 'segment_validator_rejected'
                return None
        self._pending = self._pending[sep_end:]
        self._held_sep = '' if self.extractor.answer_closed else next_sep
        if not self.emitted:
            self.first_emit_ms = int((self._clock() - self._started) * 1000)
            self.first_emit_chars = len(out)
        self.emitted += out
        self.chunks_emitted += 1
        return out

    def reconcile(self, shown, *, reply, preview, present, run_id):
        """Reconcile already-emitted prefix with final validated `(shown, preview)`.

        Always enforces `display_answer()` sanitization on the final text (even when `preview is None`)
        so late internal markers (e.g. `run_id`) can never leak into `tail`.
        Returns `(tail, keep_preview, final_text)` or `None` if final text fails safety checks
        after an early prefix was already emitted.
        """
        if not self.emitted:
            return shown, preview is not None, shown
        safe_reply = display_answer(reply, self.locale)
        safe_reply_ok = (safe_reply is not None and display_answer(safe_reply, self.locale) == safe_reply)
        if preview is not None:
            shown_safe = display_answer(shown, self.locale)
            if shown_safe == shown and shown.startswith(self.emitted):
                return shown[len(self.emitted):], True, shown
            if safe_reply_ok:
                presented = present(safe_reply)
                if display_answer(presented, self.locale) == presented and presented.startswith(self.emitted):
                    _audit.warning(
                        'LIO_DISCUSSION_PREVIEW_WITHHELD run_id=%s reason=streamed_detail_mismatch',
                        run_id,
                    )
                    return presented[len(self.emitted):], False, presented
            return None
        # `preview is None`: must still run `display_answer()` before emitting any tail.
        if not safe_reply_ok:
            return None
        presented = present(safe_reply)
        if display_answer(presented, self.locale) == presented and presented.startswith(self.emitted):
            return presented[len(self.emitted):], False, presented
        return None

    def log_summary(self, binding, *, total_chars, reason='-'):
        """Content-free observability line (retained sanitized in /lio-log)."""
        final_reason = self.abort_reason or reason
        _audit.info(
            'LIO_PLAN_STREAM run_id=%s streamed=%s chunks=%d first_para_ms=%s first_para_chars=%d total_chars=%d reason=%s',
            getattr(binding, 'run_id', '-'),
            'yes' if self.chunks_emitted > 0 else 'no',
            self.chunks_emitted,
            '-' if self.first_emit_ms is None else str(self.first_emit_ms),
            self.first_emit_chars,
            total_chars,
            final_reason,
        )
