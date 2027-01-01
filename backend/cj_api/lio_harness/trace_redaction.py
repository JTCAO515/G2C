"""Trace redaction helpers for Lio harness turns (#3653 RT-13; #2646).

Pure structural redaction with zero regular expressions (enforced by test_lio_harness.py
`test_one_intake_and_one_keyword_table`): every section marked `private=True` (sections 3, 4,
5a, 5, 6, 7 — or any section other than non-private system/tools) has its plaintext `text`
stripped before trace persistence, retaining only non-sensitive structural metadata (`number`,
`name`, `chars`, `sha256`, `private`) or an explicit placeholder.
"""
import hashlib

REDACTED_PRIVATE_PLACEHOLDER = '[REDACTED_PRIVATE]'
_NON_PRIVATE_SECTION_NUMBERS = frozenset(('1', '2'))


def _section_digest(text):
    return hashlib.sha256(text.encode('utf-8', 'surrogatepass')).hexdigest()


def _is_private_section(section):
    if isinstance(section, dict):
        if 'private' in section:
            return bool(section['private'])
        return str(section.get('number', '')) not in _NON_PRIVATE_SECTION_NUMBERS
    return bool(getattr(section, 'private', True))


def redact_private_section(section, *, include_placeholder=False):
    """Return a JSON-safe trace dict for one section with `private=True` plaintext stripped.

    Accepts either a `context.Section` instance or an existing section trace dict.
    """
    if isinstance(section, dict):
        number = section.get('number', '')
        name = section.get('name', '')
        raw_text = section.get('text')
        private = _is_private_section(section)
        chars = section.get('chars')
        if type(chars) is not int:
            chars = len(raw_text) if isinstance(raw_text, str) else 0
        sha256 = section.get('sha256')
        if not isinstance(sha256, str) or not sha256:
            sha256 = _section_digest(raw_text) if isinstance(raw_text, str) else ''
    else:
        number = getattr(section, 'number', '')
        name = getattr(section, 'name', '')
        raw_text = getattr(section, 'text', '')
        private = _is_private_section(section)
        chars = len(raw_text) if isinstance(raw_text, str) else 0
        sha256 = _section_digest(raw_text) if isinstance(raw_text, str) else ''

    entry = dict(number=number, name=name, chars=chars, private=private, sha256=sha256)
    if private:
        if include_placeholder:
            entry['text'] = REDACTED_PRIVATE_PLACEHOLDER
    elif isinstance(raw_text, str):
        entry['text'] = raw_text
    return entry


def redact_private_sections(trace, *, include_placeholder=False):
    """Return a shallow copy of `trace` with plaintext removed from every `private=True` section."""
    if not isinstance(trace, dict):
        return trace
    out = dict(trace)
    sections = trace.get('sections')
    if isinstance(sections, (list, tuple)):
        out['sections'] = [
            redact_private_section(section, include_placeholder=include_placeholder)
            for section in sections
        ]
    return out


def _slim_call_list(calls, *, too_many_lookups, edit_trip, local_names, needs_city_fn, unavailable_fn):
    def undispatched(call):
        content, name = call['content'], call['name']
        return (
            call['ok'] is False
            and (
                content in (too_many_lookups, needs_city_fn(name), unavailable_fn(name))
                or content.startswith(name + ' was not run: ')
            )
        ) or call.get('sent', True) is False

    out, model_index, tool_index = [], -1, 0
    for call in calls:
        if call['kind'] == 'model':
            model_index, tool_index = model_index + 1, 0
            text = call.get('text')
            text_chars = call['text_chars'] if 'text_chars' in call else (len(text) if isinstance(text, str) else 0)
            entry = dict(
                kind='model',
                key='model.tool_turn.' + str(model_index),
                step=call['step'],
                effort=call['effort'],
                allow_tools=call['allow_tools'],
                finish=call['finish'],
                text_chars=text_chars,
                tool_calls=call['tool_calls'],
                prompt_tokens=call['prompt_tokens'],
                completion_tokens=call['completion_tokens'],
                cache_hit_tokens=call['cache_hit_tokens'],
                cache_miss_tokens=call['cache_miss_tokens'],
            )
            if 'thinking_mode' in call:
                entry['thinking_mode'] = call['thinking_mode']
            out.append(entry)
        else:
            key = None
            if (
                not call['withheld']
                and call['name'] != edit_trip
                and call['name'] not in local_names
                and not undispatched(call)
            ):
                key, tool_index = 'tool.' + str(model_index) + '.' + str(tool_index), tool_index + 1
            out.append(dict(
                kind='tool',
                key=key,
                step=call['step'],
                name=call['name'],
                arguments=call['arguments'],
                ok=call['ok'],
                withheld=call['withheld'],
                content=call['content'],
            ))
    return out


def slim_trace(trace, *, include_placeholder=False):
    """Slim a turn trace for storage: strip raw model messages/text AND all `private=True` section text."""
    from . import tools
    from .intents import EDIT_TRIP
    from .loop import TOO_MANY as TOO_MANY_LOOKUPS

    out = redact_private_sections(trace, include_placeholder=include_placeholder)
    if isinstance(trace, dict) and 'calls' in trace:
        out['calls'] = _slim_call_list(
            trace.get('calls', ()),
            too_many_lookups=TOO_MANY_LOOKUPS,
            edit_trip=EDIT_TRIP,
            local_names=tools.LOCAL_NAMES,
            needs_city_fn=tools.needs_city,
            unavailable_fn=tools.unavailable,
        )
    return out


def sanitize_turn_trace(trace, *, include_placeholder=False):
    """Pure redaction of `TurnResult.trace`: removes `private=True` section plaintext and raw model messages."""
    out = redact_private_sections(trace, include_placeholder=include_placeholder)
    if isinstance(out, dict) and isinstance(out.get('calls'), (list, tuple)):
        sanitized_calls = []
        for call in out['calls']:
            if isinstance(call, dict) and call.get('kind') == 'model':
                item = {k: v for k, v in call.items() if k not in ('messages', 'text')}
                if 'text_chars' not in item:
                    raw_text = call.get('text')
                    item['text_chars'] = len(raw_text) if isinstance(raw_text, str) else 0
                if 'messages' in call and 'message_count' not in item:
                    item['message_count'] = len(call['messages'])
                sanitized_calls.append(item)
            else:
                sanitized_calls.append(dict(call) if isinstance(call, dict) else call)
        out['calls'] = sanitized_calls
    return out
