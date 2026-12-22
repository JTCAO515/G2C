"""MODEL-TOOL-TURN@1: untrusted model data, never owner/budget authority."""
from cj_strict_json import compact
from dataclasses import dataclass
import json
from cj_strict_json import reject_duplicates


@dataclass(frozen=True)
class ToolCall:
    name: str
    arguments: bytes


@dataclass(frozen=True)
class ToolTurn:
    answer_zh: str | None
    answer_en: str | None
    calls: tuple[ToolCall,...]
    answers: tuple[tuple[str, str], ...] | None = None

    def answer_for(self, locale: str) -> str | None:
        """Return the answer text for `locale`, falling back safely to 'en' (never 'zh')."""
        if self.answers is not None:
            table = dict(self.answers)
            if locale in table:
                return table[locale]
            return table.get('en')
        return self.answer_zh if locale == 'zh' else self.answer_en


def _parse_i18n_answer(answer, calls, locale):
    from cj_api.i18n_locales import _candidate_locale, enabled_locales, normalize_locale
    active = set(enabled_locales())
    if calls != [] or type(answer) is not dict or not answer or not set(answer) <= active:
        raise ValueError('invalid_bilingual_answer')
    keys = set(answer)
    if locale is None:
        # Existing callers do not pass locale= yet and read .answer_zh / .answer_en directly.
        if keys != {'zh', 'en'}:
            raise ValueError('invalid_bilingual_answer')
    else:
        candidate = _candidate_locale(locale)
        if candidate is None or candidate not in active:
            raise ValueError('invalid_bilingual_answer')
        canonical = normalize_locale(locale, enabled=active)
        if keys != {canonical} and keys != {'zh', 'en'}:
            raise ValueError('invalid_bilingual_answer')
    for text in answer.values():
        if type(text) is not str or not text.strip():
            raise ValueError('invalid_bilingual_answer')
        text.encode('utf8')
    return ToolTurn(answer.get('zh'), answer.get('en'), (), answers=tuple(sorted(answer.items())))


def parse_turn(raw:bytes,allowed_tools,*,locale:str|None=None):
    def constant(value):raise ValueError('non_json_number')
    if type(raw) is not bytes or len(raw)>65536:raise ValueError('bounded_tool_turn_required')
    try:value=json.loads(raw.decode('utf8'),object_pairs_hook=reject_duplicates(ValueError, 'duplicate_tool_turn_field'),parse_constant=constant)
    except (ValueError,UnicodeError,RecursionError):raise ValueError('invalid_tool_turn') from None
    if (type(value) is not dict or set(value)!={'version','kind','answer','calls'}
            or value['version']!='MODEL-tool-turn.1'):
        raise ValueError('unsupported_tool_turn')
    if value['kind']=='answer':
        answer=value['answer']
        from cj_api.i18n_locales import i18n_7lang_enabled
        if i18n_7lang_enabled():
            return _parse_i18n_answer(answer, value['calls'], locale)
        if (type(answer) is not dict or set(answer)!={'zh','en'} or value['calls']!=[]
                or any(type(answer[k]) is not str or not answer[k].strip() for k in ('zh','en'))):
            raise ValueError('invalid_bilingual_answer')
        answer['zh'].encode('utf8');answer['en'].encode('utf8')
        return ToolTurn(answer['zh'],answer['en'],())
    if value['kind']!='tool' or value['answer'] is not None or type(value['calls']) is not list or not 1<=len(value['calls'])<=16:
        raise ValueError('invalid_tool_calls')
    calls=[]
    for call in value['calls']:
        if (type(call) is not dict or set(call)!={'name','arguments'}
                or type(call['name']) is not str or call['name'] not in allowed_tools
                or type(call['arguments']) is not dict):
            raise ValueError('unregistered_tool')
        original=compact(call['arguments'])
        calls.append(ToolCall(call['name'],original))
    return ToolTurn(None,None,tuple(calls))
