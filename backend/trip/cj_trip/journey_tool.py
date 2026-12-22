"""Lio's ``edit_trip`` tool for the new chain (#2644 P4-f; JOURNEY@1 section 3 with model handles).

The model sees one tool: a list of operations that name items and wishes by the handles of the prompt's
section 4 (``d<day>.<k>``, ``w<k>``), never by ids. The call becomes :meth:`JourneyOps.propose`: a pending
proposal the traveler confirms in the App; nothing is saved by the tool. :func:`tool_result` is the only text
the model gets back: the state, the code-written change lines and what it may say about them. No proposal
reference, action id or item id reaches the model.

Wiring (ToolPort, WritePort, the trip_plan intent) belongs to the new chain (#2687, #2690); this module only
holds the definition and the result wording so both stay in one place with the engine.
"""
import json

from .journey_ops import FACT_FIELDS, LIO_OPS as _LIO_OPS, WISH_ARGS
from .structured_v4 import KINDS
from .trip_ops import _ARGS, _CREATE_ITEM, CREATE_FIELDS, MAX_OPS

NAME = 'edit_trip'
# The ops Lio may use (journey_ops.LIO_OPS, also enforced by propose): no NEEDS fixed items until they have handles.
LIO_OPS = tuple(sorted(_LIO_OPS))

_DESCRIPTION = (
    'Propose changes to the traveler\'s trip (itinerary, places they want to visit, trip facts). Name items '
    'and wishes only by the handles shown in the trip section (d<day>.<k>, w<k>); times are "HH:MM", days are '
    'day numbers from 1. A place found with place_search is given by its provider id; otherwise leave place out '
    'and the name stays unconfirmed. One call is one atomic proposal of 1-50 operations. Nothing is saved: the '
    'result "proposed" means the traveler must confirm it in the app, so say it is a suggestion waiting for their '
    'confirmation and never that the trip was changed. When the traveler explicitly asks to replace or replan the '
    'whole trip including stops they already confirmed, set ask_to_replace_confirmed to true to create a pending '
    'proposal listing every confirmed stop to be replaced for one-time app confirmation.')

_TEXT = {'type': 'string', 'minLength': 1, 'maxLength': 500}
_NULLABLE = lambda schema: {'anyOf': [schema, {'type': 'null'}]}
_ITEM = {'type': 'string', 'pattern': r'^d[1-9][0-9]*\.[1-9][0-9]*$', 'description': 'item handle, e.g. d2.1'}
_CLOCK = {'type': 'string', 'pattern': r'^([01][0-9]|2[0-3]):[0-5][0-9]$', 'description': 'HH:MM'}
_DATE = {'type': 'string', 'pattern': r'^[0-9]{4}-[0-9]{2}-[0-9]{2}$', 'description': 'YYYY-MM-DD'}
_DAY = {'type': 'integer', 'minimum': 1}
_UNCONFIRMED = {
    'type': 'object', 'additionalProperties': False,
    'required': ['state', 'amap_id', 'name_zh', 'name_en', 'name_en_source', 'coordinate', 'coordinate_role',
                 'address', 'source'],
    'properties': {'state': {'const': 'unconfirmed'}, 'name_zh': _TEXT, 'name_en': _TEXT,
                   **{k: {'type': 'null'} for k in ('amap_id', 'name_en_source', 'coordinate', 'coordinate_role',
                                                     'address', 'source')}},
}
# A provider id is replaced by the place the run observed (journey_places.resolve_places, #2825) before the engine
# sees the op; an id the run did not observe is refused as ``place``.
_PLACE = {'anyOf': [{'type': 'string', 'minLength': 1, 'maxLength': 200,
                     'description': 'provider id of a place place_search returned in this conversation'},
                    _UNCONFIRMED]}
_FIELDS = {
    'item': _ITEM, 'after_item': _NULLABLE(_ITEM), 'to_day': _DAY, 'day': _DAY,
    'after_day': {'type': 'integer', 'minimum': 0, 'description': '0 inserts before day 1'},
    'text': _TEXT, 'title': _TEXT, 'theme': _TEXT, 'area': _TEXT, 'note': _NULLABLE(_TEXT),
    'kind': {'type': 'string', 'enum': list(KINDS)}, 'place': _NULLABLE(_PLACE), 'start': _NULLABLE(_CLOCK), 'end': _NULLABLE(_CLOCK),
    'items': {'type': 'array', 'minItems': 1, 'uniqueItems': True, 'items': _ITEM,
              'description': 'every item of the day in the new order'},
    'start_date': _DATE,
    'wish': {'type': 'string', 'pattern': r'^w[1-9][0-9]*$', 'description': 'wish handle, e.g. w1'},
}
_FIELDS['days'] = {'type': 'array', 'minItems': 1, 'items': {
    'type': 'object', 'additionalProperties': False, 'required': ['theme', 'area'],
    'properties': {'theme': _TEXT, 'area': _TEXT}}}
_FIELDS['lodging'] = {'type': 'object', 'additionalProperties': False, 'required': ['area', 'recommendations'],
                      'properties': {'area': _TEXT, 'recommendations': {
                          'type': 'array', 'minItems': 2, 'maxItems': 3, 'items': {
                              'type': 'object', 'additionalProperties': False, 'required': ['place'],
                              'properties': {'place': _PLACE, 'note': _NULLABLE(_TEXT)}}}}}


def _branch(op, need, extra, fields=_FIELDS):
    names = sorted((need | extra) - {'op'})
    return {'type': 'object', 'additionalProperties': False, 'required': ['op'] + sorted(need - {'op'}),
            'properties': {'op': {'const': op}, **{name: fields[name] for name in names}}}


def _create_trip():
    need, extra = _CREATE_ITEM
    item = _branch('create_trip', need, extra)
    del item['properties']['op']
    item['required'].remove('op')
    branch = _branch('create_trip', *CREATE_FIELDS, fields=dict(_FIELDS, items={'type': 'array', 'items': item}))
    return branch


def _observation(value):
    return {'oneOf': [
        {'type': 'object', 'additionalProperties': False, 'required': ['state', 'value'],
         'properties': {'state': {'const': 'known'}, 'value': value}},
        {'type': 'object', 'additionalProperties': False, 'required': ['state'],
         'properties': {'state': {'enum': ['missing', 'unknown']}}},
        {'type': 'object', 'additionalProperties': False, 'required': ['state', 'note'],
         'properties': {'state': {'const': 'uncertain'}, 'note': _TEXT}}]}


_EVENT = {'type': 'object', 'additionalProperties': False, 'required': ['date', 'time', 'timezone', 'place'],
          'properties': {'date': _observation(_DATE), 'time': _observation(_CLOCK),
                         'timezone': _observation({'type': 'string', 'description': 'IANA zone, e.g. Asia/Shanghai'}),
                         'place': _observation(_TEXT)}}
_FACT_VALUES = {'party_size': _observation({'type': 'integer', 'minimum': 1, 'maximum': 100000}),
                'pace': _observation(_TEXT), 'arrival': _EVENT, 'departure': _EVENT}
assert set(_FACT_VALUES) == FACT_FIELDS


def _set_fact():
    return [{'type': 'object', 'additionalProperties': False, 'required': ['op', 'field', 'value'],
             'properties': {'op': {'const': 'set_fact'}, 'field': {'const': name}, 'value': _FACT_VALUES[name]}}
            for name in sorted(FACT_FIELDS)]


def op_branches():
    """One JSON schema branch per op form, generated from the engine's own field tables."""
    branches = [_branch(op, *_ARGS[op]) for op in sorted(_ARGS)]
    wish_fields = dict(_FIELDS, text={'type': 'string', 'minLength': 1, 'maxLength': 200})   # the engine's bound
    branches += [_branch(op, *WISH_ARGS[op], fields=wish_fields) for op in sorted(WISH_ARGS)]
    return branches + [_create_trip()] + _set_fact()


EDIT_TRIP_TOOL = {
    'type': 'function',
    'function': {
        'name': NAME,
        'description': _DESCRIPTION,
        'parameters': {
            'type': 'object',
            'properties': {
                'ops': {'type': 'array', 'minItems': 1, 'maxItems': MAX_OPS,
                        'description': 'Operations in order; applied together or not at all.',
                        'items': {'oneOf': op_branches()}},
                'ask_to_replace_confirmed': {
                    'type': 'boolean',
                    'description': (
                        'Set to true only when the traveler explicitly asked to replace or replan the whole trip '
                        '(including stops they already confirmed). It never changes the trip directly: it creates a '
                        'pending proposal listing every confirmed stop that would be replaced, for the traveler to '
                        'confirm once in the app.'
                    ),
                },
            },
            'required': ['ops'],
            'additionalProperties': False,
        },
    },
}

# What the model may say for each outcome (zh; the answer language is the model's job).
_STATE_TEXT = {
    'proposed': '已生成修改建议，等旅客在 App 里确认；还没有改行程，不能说已经改好。',
    'not_saved': '没有生成修改建议，行程没有变。',
    'unknown': '提交结果未知，不要重发，也不要说已经改好。',
}
_REASONS = {
    'out_of_scope': '修订超出冲突范围，请只调整出错的地点或路段，保留其他安排。',
    'stale': '你看到的行程已经变了（句柄对不上当前行程），请按最新的行程重新提。',
    'invalid': '操作的写法不对，或者结果不合法（例如删掉最后一个点）。',
    'protected': '动到了固定的点（固定点不能动）。',
    'overlap': '时间和别的点重叠。',
    'order': '时间和先后顺序矛盾。',
    'too_large': '一次加得太多（最多 30 个点或 7 天），请分几次。',
    'place': '声明了来源的地点核对不过，请改成未确认的地点。',
    'journey': '这位旅客现在没有进行中的出行。',
    'id_reused': '这一次写入已经用别的内容提交过。',
}


def parse_arguments(raw):
    """The model's raw JSON arguments -> the ops list; ValueError when it is not ``{"ops": [...]}``."""
    value = json.loads(raw) if type(raw) is str else raw
    if type(value) is not dict or set(value) != {'ops'} or type(value['ops']) is not list:
        raise ValueError('edit_trip takes exactly {"ops": [...]}')
    return value['ops']


def tool_result(result):
    """The tool's answer to the model for a :class:`WriteResult`: JSON text with ``state``, ``summary`` (what
    to say), ``diff_lines`` (code-written) and, when not saved, ``reason`` in words. No reference or id."""
    state = result.state if result.state in _STATE_TEXT else 'unknown'
    value = dict(state=state, summary=_STATE_TEXT[state], diff_lines=list(result.summary))
    if state == 'proposed' and result.feasibility is not None:
        check = result.feasibility
        value['feasibility'] = dict(state=check['state'])
        if check['state'] == 'checked':
            value['feasibility']['lines'] = check['model_lines']
    if state == 'not_saved':
        value['reason'] = _REASONS.get(result.reason, '没有生成修改建议。')
        detail = getattr(result, 'detail', None) or {}
        if type(detail.get('index')) is int:
            value['op'] = detail['index']
    return json.dumps(value, ensure_ascii=False, sort_keys=True)
