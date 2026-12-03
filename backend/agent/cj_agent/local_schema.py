"""Local strict JSON Schema check for suppliers without strict structured output.

DeepSeek (JT 2026-12-03, #2299 option B) accepts only `json_object` and cannot be
forced to a named function while thinking. Its output is therefore checked here
against the same frozen schema DashScope enforces with `strict: true`.

Only the keywords the frozen Lio schemas use are implemented, with JSON Schema
2020-12 meaning. Any other keyword makes the schema unsupported, never silently
accepted. Integers must be JSON integers (1.0 is rejected), which is stricter
than the standard and matches the downstream parsers. Errors carry fixed codes
only: never a model value.
"""
from datetime import date
from functools import lru_cache
import re

ANNOTATIONS = frozenset({'title', 'description', 'default', 'examples', '$comment'})
SUPPORTED = frozenset({
    'type', 'properties', 'required', 'additionalProperties', 'maxProperties', 'minProperties',
    'items', 'prefixItems', 'minItems', 'maxItems',
    'minLength', 'maxLength', 'pattern', 'format',
    'enum', 'const', 'minimum', 'maximum', 'exclusiveMinimum', 'exclusiveMaximum',
    'anyOf', 'oneOf', 'allOf', 'not', 'if', 'then', 'else',
    '$ref', '$defs'}) | ANNOTATIONS
FORMATS = frozenset({'date'})
_DATE = re.compile(r'[0-9]{4}-[0-9]{2}-[0-9]{2}\Z')
_MAX_DEPTH = 64


class SchemaUnsupported(ValueError):
    """The schema uses a keyword or form this checker does not implement."""


class SchemaMismatch(ValueError):
    """The value does not satisfy the schema. args[0] is a fixed keyword code."""


def keywords(schema):
    """Every keyword in a schema, for the static support check."""
    found = set()

    def walk(node):
        if type(node) is dict:
            for key, value in node.items():
                found.add(key)
                if key in ('properties', '$defs'):
                    if type(value) is not dict:
                        raise SchemaUnsupported(key)
                    for child in value.values():
                        walk(child)
                elif key in ('enum', 'const', 'required', 'default', 'examples', 'pattern', 'format',
                             'type') or key in ANNOTATIONS:
                    continue
                else:
                    walk(value)
        elif type(node) is list:
            for child in node:
                walk(child)
    walk(schema)
    return found


def require_supported(schema):
    unknown = keywords(schema) - SUPPORTED
    if unknown:
        raise SchemaUnsupported('unsupported_keyword')
    if 'format' in keywords(schema):
        def formats(node):
            if type(node) is dict:
                value = node.get('format')
                if value is not None and value not in FORMATS:
                    raise SchemaUnsupported('unsupported_format')
                for key, child in node.items():
                    if key not in ('enum', 'const', 'default', 'examples'):
                        formats(child)
            elif type(node) is list:
                for child in node:
                    formats(child)
        formats(schema)


@lru_cache(maxsize=512)
def _pattern(source):
    """ECMA-262 `$` matches only at the very end; Python's also before a final newline."""
    out = []
    escaped = in_class = False
    for char in source:
        if escaped:
            out.append(char)
            escaped = False
        elif char == '\\':
            out.append(char)
            escaped = True
        elif char == '[':
            in_class = True
            out.append(char)
        elif char == ']' and in_class:
            in_class = False
            out.append(char)
        elif char == '$' and not in_class:
            out.append(r'\Z')
        else:
            out.append(char)
    return re.compile(''.join(out))


def _type_ok(name, value):
    if name == 'null':
        return value is None
    if name == 'boolean':
        return type(value) is bool
    if name == 'integer':
        return type(value) is int
    if name == 'number':
        return type(value) in (int, float)
    if name == 'string':
        return type(value) is str
    if name == 'array':
        return type(value) is list
    if name == 'object':
        return type(value) is dict
    raise SchemaUnsupported('unsupported_type')


def _equal(left, right):
    # JSON equality: true is not 1, and object key order does not matter.
    if type(left) is bool or type(right) is bool:
        return type(left) is type(right) and left == right
    if type(left) in (int, float) and type(right) in (int, float):
        return left == right
    if type(left) is not type(right):
        return False
    if type(left) is list:
        return len(left) == len(right) and all(_equal(a, b) for a, b in zip(left, right))
    if type(left) is dict:
        return left.keys() == right.keys() and all(_equal(left[k], right[k]) for k in left)
    return left == right


def _resolve(root, reference):
    if type(reference) is not str or not reference.startswith('#/'):
        raise SchemaUnsupported('unsupported_ref')
    node = root
    for part in reference[2:].split('/'):
        part = part.replace('~1', '/').replace('~0', '~')
        if type(node) is not dict or part not in node:
            raise SchemaUnsupported('unresolved_ref')
        node = node[part]
    return node


def _check(root, schema, value, depth):
    if depth > _MAX_DEPTH:
        raise SchemaMismatch('depth')
    if schema is True:
        return
    if schema is False:
        raise SchemaMismatch('false')
    if type(schema) is not dict:
        raise SchemaUnsupported('schema_shape')
    if '$ref' in schema:
        _check(root, _resolve(root, schema['$ref']), value, depth + 1)
    expected = schema.get('type')
    if expected is not None:
        names = expected if type(expected) is list else [expected]
        if not any(_type_ok(name, value) for name in names):
            raise SchemaMismatch('type')
    if 'const' in schema and not _equal(schema['const'], value):
        raise SchemaMismatch('const')
    if 'enum' in schema and not any(_equal(option, value) for option in schema['enum']):
        raise SchemaMismatch('enum')
    if type(value) is str:
        if 'minLength' in schema and len(value) < schema['minLength']:
            raise SchemaMismatch('minLength')
        if 'maxLength' in schema and len(value) > schema['maxLength']:
            raise SchemaMismatch('maxLength')
        if 'pattern' in schema and _pattern(schema['pattern']).search(value) is None:
            raise SchemaMismatch('pattern')
        if schema.get('format') == 'date':
            try:
                if _DATE.match(value) is None:
                    raise ValueError
                date.fromisoformat(value)
            except ValueError:
                raise SchemaMismatch('format') from None
        elif 'format' in schema and schema['format'] not in FORMATS:
            raise SchemaUnsupported('unsupported_format')
    if type(value) in (int, float) and type(value) is not bool:
        if 'minimum' in schema and value < schema['minimum']:
            raise SchemaMismatch('minimum')
        if 'maximum' in schema and value > schema['maximum']:
            raise SchemaMismatch('maximum')
        if 'exclusiveMinimum' in schema and value <= schema['exclusiveMinimum']:
            raise SchemaMismatch('exclusiveMinimum')
        if 'exclusiveMaximum' in schema and value >= schema['exclusiveMaximum']:
            raise SchemaMismatch('exclusiveMaximum')
    if type(value) is list:
        if 'minItems' in schema and len(value) < schema['minItems']:
            raise SchemaMismatch('minItems')
        if 'maxItems' in schema and len(value) > schema['maxItems']:
            raise SchemaMismatch('maxItems')
        prefix = schema.get('prefixItems', [])
        for item, item_schema in zip(value, prefix):
            _check(root, item_schema, item, depth + 1)
        if 'items' in schema:
            for item in value[len(prefix):]:
                _check(root, schema['items'], item, depth + 1)
    if type(value) is dict:
        if 'maxProperties' in schema and len(value) > schema['maxProperties']:
            raise SchemaMismatch('maxProperties')
        if 'minProperties' in schema and len(value) < schema['minProperties']:
            raise SchemaMismatch('minProperties')
        for name in schema.get('required', []):
            if name not in value:
                raise SchemaMismatch('required')
        properties = schema.get('properties', {})
        for name, item in value.items():
            if name in properties:
                _check(root, properties[name], item, depth + 1)
            elif 'additionalProperties' in schema:
                _check(root, schema['additionalProperties'], item, depth + 1)
    for part in schema.get('allOf', []):
        _check(root, part, value, depth + 1)
    if 'anyOf' in schema and not any(_passes(root, part, value, depth + 1) for part in schema['anyOf']):
        raise SchemaMismatch('anyOf')
    if 'oneOf' in schema and sum(_passes(root, part, value, depth + 1) for part in schema['oneOf']) != 1:
        raise SchemaMismatch('oneOf')
    if 'not' in schema and _passes(root, schema['not'], value, depth + 1):
        raise SchemaMismatch('not')
    if 'if' in schema:
        branch = 'then' if _passes(root, schema['if'], value, depth + 1) else 'else'
        if branch in schema:
            _check(root, schema[branch], value, depth + 1)


def _passes(root, schema, value, depth):
    try:
        _check(root, schema, value, depth)
    except SchemaMismatch:
        return False
    return True


def validate(schema, value):
    """Raise SchemaMismatch (fixed code) or SchemaUnsupported; return None when valid."""
    require_supported(schema)
    _check(schema, schema, value, 0)
