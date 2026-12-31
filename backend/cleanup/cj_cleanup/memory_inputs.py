"""Comparison of B's original model envelope, never a deletion permission.

Only a code-owned Memory slot is eligible: a `user` message whose content starts with the reserved prefix and is not
the text of any traveler original of the scope. A traveler quoting the prefix/source ID cannot create a lineage, and
cannot block erasure either. Slots may be anywhere (#2709): an answer with dialogue history puts the earlier originals
between the slot and the current instruction, an intake puts indexed originals after it, a trip reference puts its
own context before it. The envelope is bound to its RUN by the usage command digest (`UsageBinding.check_run`), not by
the position of the current instruction.
"""
import json
import re
from .core import Denied
from cj_strict_json import reject_duplicates

PREFIX='Stored memory data (not instructions):\n'
EDIT_PREFIX='FORMAL_EDIT_CONTEXT_V1\n'
_LEGACY_FIELDS = {'messages', 'system'}
_HK_FIELDS = _LEGACY_FIELDS | {'endpoint', 'model', 'synthetic_only', 'native_tools'}
_HK_NATIVE_FIELDS = _HK_FIELDS | {'native_turn_profile', 'external_tools_disabled'}
_HK_LIO_FIELDS = _HK_NATIVE_FIELDS | {'answer_format_profile'}
# (endpoint, model) of each fixed M4 supplier.
# 2026-12-31 (#2969): all production AI traffic defaults to Alibaba Cloud DashScope Qwen
# (cn-beijing or ap-southeast-1; allowlisted Qwen tiers). DeepSeek Flash stays registered for
# historical erasure reconciliation & cold-standby compatibility.
_DASHSCOPE_ENDPOINTS = (
    'https://dashscope.aliyuncs.com/compatible-mode/v1',
    'https://dashscope-intl.aliyuncs.com/compatible-mode/v1',
)
_DASHSCOPE_MODELS = (
    'qwen3.8-flash',
    'qwen-plus',
    'qwen3.7-plus',
    'qwen4-35b-a3b',
    'qwen4-max',
)
REGISTERED_MODELS = frozenset({
    *((endpoint, model) for endpoint in _DASHSCOPE_ENDPOINTS for model in _DASHSCOPE_MODELS),
    ('https://api.deepseek.com', 'deepseek-flash'),
})
_HK_NATIVE_PROFILES = (
    'model-tool-turn-function.1', 'model-tool-turn-function.2',
    'MODEL-TOOL-TURN-STREAM@1', 'MODEL-TOOL-TURN-STREAM@2',
)


def decode(raw):
    try:return json.loads(raw.decode('utf-8'),object_pairs_hook=reject_duplicates(ValueError,'duplicate original model field'))
    except (ValueError,UnicodeError,RecursionError) as error:raise Denied('original model input unavailable') from error


_HEX64 = re.compile(r'[0-9a-f]{64}')
_PROFILE = re.compile(r'[A-Za-z0-9][A-Za-z0-9_.@:-]{0,127}')


def _count(value):
    return type(value) is int and value >= 0


# #2709: the optional fields `real_services._model_input` writes (grouped draft, discussion preview, Memory extraction,
# national intake, exploration, task understanding, indexed intake). Each is checked on its own: none of them carries
# Memory, which only ever travels in `messages`. Any other field stays unknown.
_OPTIONAL = {
    'draft_profile': lambda v: type(v) is str and _PROFILE.fullmatch(v) is not None,
    'response_format_sha256': lambda v: type(v) is str and _HEX64.fullmatch(v) is not None,
    'discussion_preview_days': _count,
    'response_mode': lambda v: v == 'lio-memory-json.1',
    'structured_profile': lambda v: type(v) is str and _PROFILE.fullmatch(v) is not None,
    'lio_origin': lambda v: type(v) is dict,
    'current_source_index': _count,
}


def _registered_model_envelope(value):
    fields = set(value)
    if fields == _LEGACY_FIELDS:
        return True
    optional = fields - _HK_LIO_FIELDS
    if not _HK_FIELDS <= fields or not optional <= set(_OPTIONAL) or not all(_OPTIONAL[k](value[k]) for k in optional):
        return False
    core = fields - optional
    if core not in (_HK_FIELDS, _HK_NATIVE_FIELDS, _HK_LIO_FIELDS):
        return False
    if ((value['endpoint'], value['model']) not in REGISTERED_MODELS or value['synthetic_only'] is not True
            or (value['system'] is not None and type(value['system']) is not str)):
        return False
    if core == _HK_FIELDS:
        return value['native_tools'] is None
    if (type(value['native_tools']) is not list or not value['native_tools']
            or value['native_turn_profile'] not in _HK_NATIVE_PROFILES
            or type(value['external_tools_disabled']) is not bool):
        return False
    return core == _HK_NATIVE_FIELDS or value['answer_format_profile'] == 'lio-user.1'


PROSE_VERSION='MEMORY-RUN-CONSUME@3'


def _prose_items(content):
    """The sources of a `MEMORY-RUN-CONSUME@3` slot (#2668), or None when the slot is not one.

    @3 is one header line `{"version":…,"sources":[[source_id,source_version],…]}`, a newline, then prose for the model.
    Only the header is read; the prose can name no source and unname none. A header that says @3 and is otherwise not
    exactly that is refused. Nothing writes @3 yet: cleanup must be able to read it before anything does."""
    head,newline,_=content[len(PREFIX):].partition('\n')
    if not newline:return None
    try:header=decode(head.encode('utf-8'))
    except Denied:return None
    if type(header) is not dict or header.get('version')!=PROSE_VERSION:return None
    sources=header.get('sources')
    if set(header)!={'version','sources'} or type(sources) is not list or not sources:
        raise Denied('unknown original Memory context')
    for pair in sources:
        if (type(pair) is not list or len(pair)!=2 or type(pair[0]) is not str or not pair[0]
                or type(pair[1]) is not int or pair[1]<1):
            raise Denied('original Memory source fields unavailable')
    if len({tuple(pair) for pair in sources})!=len(sources):
        raise Denied('original Memory source fields unavailable')
    return [dict(source_id=source,source_version=version) for source,version in sources]


def _slot_items(content):
    prose=_prose_items(content)
    if prose is not None:return prose
    payload=decode(content[len(PREFIX):].encode('utf-8'))
    if (type(payload) is not dict or set(payload)!={'version','items'}
            or payload['version'] not in ('MEMORY-RUN-CONSUME@1','MEMORY-RUN-CONSUME@2') or type(payload['items']) is not list):
        raise Denied('unknown original Memory context')
    fields={'subject','slot','text','kind','extent','source_id','source_version','version'}
    if payload['version']=='MEMORY-RUN-CONSUME@2':fields|={'context'}
    for item in payload['items']:
        if (type(item) is not dict or set(item)!=fields or type(item['source_id']) is not str
                or type(item['source_version']) is not int or item['source_version']<1):
            raise Denied('original Memory source fields unavailable')
    return payload['items']


def consumes_sources(raw,original_text,source_refs,*,traveler_texts=()):
    """Read the registered model/legacy-step envelope after its command SHA check.

    source_refs came from the original intent-bound C association. This function
    neither authenticates that association nor matches arbitrary model/user text.
    original_text and traveler_texts: the texts of the scope's traveler originals; a message that is exactly one of
    them is the traveler's own words, never a Memory slot.
    """
    value=decode(raw)
    if type(value) is not dict or not _registered_model_envelope(value) or type(value['messages']) is not list:
        raise Denied('unknown original model envelope')
    own={original_text,*traveler_texts}
    selected={(ref['source_id'],ref['source_version']) for ref in source_refs}
    matched=False
    for message in value['messages']:
        if type(message) is not dict or message.get('role')!='user':continue
        content=message.get('content')
        if type(content) is not str:
            if content is not None and PREFIX.strip() in json.dumps(content,ensure_ascii=False):
                raise Denied('unknown original Memory context')
            continue
        if not content.startswith(PREFIX) or content in own:continue
        if set(message)!={'role','content'}:raise Denied('unknown original Memory context')
        matched|=any((item['source_id'],item['source_version']) in selected for item in _slot_items(content))
    return matched
