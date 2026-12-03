"""The local strict check DeepSeek replies go through (#2299 option B)."""
import itertools

import jsonschema
import pytest

from cj_agent import provider
from cj_agent.local_schema import SchemaMismatch, SchemaUnsupported, require_supported, validate


def production_schemas():
    """Every frozen schema an M4 call may send as json_schema or as a named function."""
    from cj_api.real_services import NATIONAL_TOOLS, TOOLS
    from cj_agent import (lio_intake_current_schema, lio_intake_facts_schema, lio_intake_flat_schema,
                          lio_intake_flow_schema, lio_intake_modes_schema, lio_intake_optional_schema,
                          lio_intake_start_schema)
    from cj_agent.lio_intake_schema import RESPONSE_FORMAT
    from cj_draft.grouped_plan import GENERATION_PROFILES, response_format as grouped
    from cj_draft.rich_schema import GENERATION_PROFILES as RICH, response_format as rich
    from cj_message.lio_context import DISCUSSION_MAX_PREVIEW_DAYS, discussion_preview_format
    from cj_message.lio_exploration_schema import PROFILES, response_format as exploration
    from cj_message.lio_pipeline_schema import SKELETON, WORDING, response_format as pipeline
    formats = [provider._m4_native_answer_format(), RESPONSE_FORMAT]
    for module in (lio_intake_current_schema, lio_intake_facts_schema, lio_intake_flat_schema, lio_intake_flow_schema,
                   lio_intake_modes_schema, lio_intake_optional_schema, lio_intake_start_schema):
        formats += [module.response_format(index) for index in (0, 3)]
    formats += [exploration(profile) for profile in PROFILES]
    formats += [grouped(profile) for profile in GENERATION_PROFILES]
    formats += [rich(profile) for profile in RICH]
    formats += [pipeline(profile) for profile in (SKELETON, WORDING)]
    formats += [discussion_preview_format(days) for days in range(1, DISCUSSION_MAX_PREVIEW_DAYS + 1)]
    schemas = [fmt['json_schema']['schema'] for fmt in formats]
    for tools, final in itertools.product((TOOLS, NATIONAL_TOOLS), (False, True)):
        schemas.append(provider._m4_turn_function(tools, final)['function']['parameters'])
        schemas.append(provider._m4_compact_turn_function(tools, final)['function']['parameters'])
    return schemas


def test_every_production_schema_is_locally_checkable():
    schemas = production_schemas()
    assert len(schemas) > 40
    for schema in schemas:
        require_supported(schema)
        jsonschema.Draft202012Validator.check_schema(schema)


def test_unknown_keyword_or_format_is_unsupported_not_ignored():
    for schema in ({'type': 'string', 'contentEncoding': 'base64'}, {'type': 'string', 'format': 'email'},
                   {'$ref': 'https://example.invalid/schema'}):
        with pytest.raises(SchemaUnsupported):
            validate(schema, 'x')


SCHEMA = {
    'type': 'object', 'additionalProperties': False, 'required': ['kind', 'answer', 'calls', 'date'],
    '$defs': {'text': {'type': 'string', 'minLength': 1, 'maxLength': 5, 'pattern': r'\S'}},
    'properties': {
        'kind': {'type': 'string', 'enum': ['tool', 'answer']},
        'answer': {'anyOf': [{'type': 'null'}, {'type': 'object', 'additionalProperties': False,
                                                 'required': ['zh'], 'properties': {'zh': {'$ref': '#/$defs/text'}}}]},
        'calls': {'type': 'array', 'maxItems': 2, 'items': {'type': 'integer', 'minimum': 0, 'maximum': 9}},
        'date': {'type': ['string', 'null'], 'format': 'date', 'pattern': '^[0-9]{4}-[0-9]{2}-[0-9]{2}$'},
        'pair': {'type': 'array', 'prefixItems': [{'const': 'a'}, {'type': 'boolean'}], 'items': False},
        'code': {'type': 'string', 'pattern': '^[A-Z]{3}$'},
        'one': {'oneOf': [{'type': 'integer'}, {'type': 'integer', 'minimum': 5}]},
        'cond': {'type': 'object', 'if': {'required': ['a']}, 'then': {'required': ['b']},
                 'else': {'not': {'required': ['b']}}, 'maxProperties': 2},
    },
}
VALID = {'kind': 'tool', 'answer': None, 'calls': [1], 'date': '2026-12-03'}
CASES = [
    VALID,
    dict(VALID, answer={'zh': '你好'}),
    dict(VALID, answer={'zh': ''}),
    dict(VALID, answer={'zh': '   '}),
    dict(VALID, answer={'zh': '太长了太长了'}),
    dict(VALID, answer={'zh': 'x', 'en': 'y'}),
    dict(VALID, kind='other'),
    dict(VALID, calls=[1, 2, 3]),
    dict(VALID, calls=[10]),
    dict(VALID, calls=[True]),
    dict(VALID, date=None),
    dict(VALID, date='2026-02-30'),
    dict(VALID, date='2026-1-3'),
    dict(VALID, pair=['a', True]),
    dict(VALID, pair=['a', 1]),
    dict(VALID, pair=['a', True, 'extra']),
    dict(VALID, code='ABC'),
    dict(VALID, code='ABCD'),
    dict(VALID, one=3),
    dict(VALID, one=7),
    dict(VALID, cond={'a': 1, 'b': 2}),
    dict(VALID, cond={'a': 1}),
    dict(VALID, cond={'b': 2}),
    dict(VALID, cond={'c': 1, 'd': 2, 'e': 3}),
    {k: v for k, v in VALID.items() if k != 'date'},
    dict(VALID, extra=1),
    [],
    None,
]


@pytest.mark.parametrize('value', CASES)
def test_agrees_with_jsonschema(value):
    expected = jsonschema.Draft202012Validator(
        SCHEMA, format_checker=jsonschema.Draft202012Validator.FORMAT_CHECKER).is_valid(value)
    try:
        validate(SCHEMA, value)
    except SchemaMismatch:
        assert not expected
    else:
        assert expected


def test_stricter_than_jsonschema_only_where_downstream_is():
    # ECMA-262 `$` does not match before a final newline (Python's does).
    with pytest.raises(SchemaMismatch):
        validate(SCHEMA, dict(VALID, code='ABC\n'))
    # 1.0 is a JSON Schema integer, but the frozen parsers want an int.
    with pytest.raises(SchemaMismatch):
        validate(SCHEMA, dict(VALID, calls=[1.0]))


def test_mismatch_codes_never_carry_model_values():
    with pytest.raises(SchemaMismatch) as error:
        validate(SCHEMA, dict(VALID, kind='secret-model-text'))
    assert error.value.args == ('enum',)
