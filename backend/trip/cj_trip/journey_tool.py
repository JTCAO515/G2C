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

from .journey_ops import FACT_OPS, WISH_OPS
from .trip_ops import DOCUMENT_OPS

NAME = 'edit_trip'
LIO_OPS = tuple(sorted(DOCUMENT_OPS | WISH_OPS | FACT_OPS | {'create_trip'}))

_DESCRIPTION = (
    'Propose changes to the traveler\'s trip (itinerary, places they want to visit, trip facts). Name items '
    'and wishes only by the handles shown in the trip section (d<day>.<k>, w<k>); times are "HH:MM", days are '
    'day numbers from 1. One call is one atomic proposal of 1-50 operations. Nothing is saved: the result '
    '"proposed" means the traveler must confirm it in the app, so say it is a suggestion waiting for their '
    'confirmation and never that the trip was changed.')

EDIT_TRIP_TOOL = {
    'type': 'function',
    'function': {
        'name': NAME,
        'description': _DESCRIPTION,
        'parameters': {
            'type': 'object',
            'properties': {
                'ops': {
                    'type': 'array', 'minItems': 1, 'maxItems': 50,
                    'description': 'Operations in order. Fields per op as in JOURNEY-ops.1; item, after_item, '
                                   'items[] and wish take handles.',
                    'items': {
                        'type': 'object',
                        'properties': {'op': {'type': 'string', 'enum': list(LIO_OPS)}},
                        'required': ['op'],
                    },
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
    if state == 'not_saved':
        value['reason'] = _REASONS.get(result.reason, '没有生成修改建议。')
        detail = getattr(result, 'detail', None) or {}
        if type(detail.get('index')) is int:
            value['op'] = detail['index']
    return json.dumps(value, ensure_ascii=False, sort_keys=True)
