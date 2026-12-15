"""Offline OpenAPI checks for the two STOP-REPLACEMENT-V1 preparation operations."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import unittest

from jsonschema import Draft202012Validator, FormatChecker, ValidationError

from cj_trip.domain import Denied, Trip, packed
from cj_trip.stop_replacement import manual_change, pending_review, preparation
from contracts.trip import check_stop_replacement_v1 as stop

HERE = Path(__file__).resolve().parent
SPEC = stop.API
PATH = '/v1/trip-stop-replacements'
REF = '#/components/schemas/StopV1'


def swift_shape(node):
    """Express frozen constraints without losing typed fields in Swift OpenAPI Generator 1.14.2."""
    if isinstance(node, list):
        return [swift_shape(item) for item in node]
    if not isinstance(node, dict):
        return node
    node = {key: swift_shape(value) for key, value in node.items()}
    if 'not' in node:
        # Equivalent JSON Schema assertion: if the forbidden case matches, fail.
        node['if'] = node.pop('not')
        node['then'] = False
    if 'allOf' in node:
        # A single conditional alongside object properties becomes an untyped container under allOf.
        condition, = node.pop('allOf')
        node.update(condition)
    if isinstance(node.get('const'), str):
        node['enum'] = [node.pop('const')]
    if 'enum' in node and all(isinstance(item, str) for item in node['enum']):
        node['type'] = 'string'
    if node.get('const') is False:
        node['type'] = 'boolean'
    return node


def preparation_schemas():
    """Rebase only reachable frozen definitions. The BASE checker has no external URI resolver."""
    source = stop.SCHEMA['$defs']
    history = stop.history.SCHEMA['$defs']
    v4 = stop.rich.SCHEMA
    v3 = json.loads((HERE.parent / 'trip/structured-schema.3.json').read_bytes())
    models = {}

    def local(value, prefix):
        if isinstance(value, list):
            return [local(item, prefix) for item in value]
        if not isinstance(value, dict):
            return value
        result = {k: local(v, prefix) for k, v in value.items() if k != '$ref'}
        if '$ref' in value:
            ref = value['$ref']
            if ref.startswith('#/$defs/'):
                result['$ref'] = REF + prefix + ref.removeprefix('#/$defs/')
            else:
                result['$ref'] = {
                    '../api/openapi.json#/components/schemas/RequestId': '#/components/schemas/RequestId',
                    '../message/lio-trip-history-schema.4.json#/$defs/Version': REF + 'Version',
                    '../message/lio-trip-history-schema.4.json#/$defs/Undo4/properties/conversation_id': REF + 'ConversationId',
                    'structured-schema.4.json': REF + 'Content',
                    'structured-schema.4.json#/$defs/ProviderId': REF + 'ContentProviderId',
                    'structured-schema.4.json#/$defs/RichSourceRef': REF + 'ContentRichSourceRef',
                }[ref]
        return result

    for name in ('Id', 'Hash', 'Version'):
        models[name] = history[name]
    models['ConversationId'] = history['Undo4']['properties']['conversation_id']
    for name in ('Name', 'Selection', 'Prepare', 'Review', 'PreparationQueryResponse', 'PreparationResponse'):
        models[name] = local(source[name], '')
    models['Content'] = local({k: v for k, v in v4.items() if k not in ('$schema', '$id', '$defs')}, 'Content')
    for name, value in v4['$defs'].items():
        if '$ref' in value:
            if value != {'$ref': v3['$id'] + '#/$defs/' + name}:
                raise ValueError('unexpected structured.3 alias')
            value = v3['$defs'][name]
        models['Content' + name] = local(value, 'Content')
    # Some generators ignore constraints next to a $ref. Materialize both intersections.
    post = models['PreparationResponse']
    if post != {'$ref': REF + 'PreparationQueryResponse', 'properties': {'review': {'type': 'object'}}}:
        raise ValueError('unexpected POST response constraint')
    models['PreparationResponse'] = deepcopy(models['PreparationQueryResponse'])
    models['PreparationResponse']['properties']['review'] = {'$ref': REF + 'Review'}
    selected = models['Selection']['properties']['source']
    if selected['$ref'] != REF + 'ContentRichSourceRef':
        raise ValueError('unexpected selection source')
    place = deepcopy(models['ContentRichSourceRef'])
    for field, constraint in selected['properties'].items():
        if constraint['const'] not in place['properties'][field]['enum']:
            raise ValueError('invalid selection source constraint')
        place['properties'][field] = constraint
    models['Selection']['properties']['source'] = place
    result = {'StopV1' + key: swift_shape(value) for key, value in models.items()}
    # Keep the calendar conditional and give the generator the two disjoint day shapes.
    content = result['StopV1Content']
    content['properties']['days']['items'] = {
        'oneOf': [content[branch]['properties']['days']['items'] for branch in ('then', 'else')]
    }
    return result


def validator(schema):
    return Draft202012Validator(dict(schema, components=SPEC['components']), format_checker=FormatChecker())


class StopPreparationAPI(unittest.TestCase):
    """Run from the repository root with python -B -m contracts.api.check_stop_preparation_v1."""

    @classmethod
    def setUpClass(cls):
        cls.operations = SPEC['paths'][PATH]
        cls.post = cls.operations['post']
        cls.get = cls.operations['get']
        cls.binary = cls.post['requestBody']['content']['application/octet-stream']['schema']
        cls.trace = '00000000-0000-4000-8000-000000000001'
        # Same public synthetic case as the iOS stop-preview fixture. No network, signer or writes.
        cls.request = dict(stop.REQUEST, replacement=dict(state='unconfirmed', text='演示地点2'))
        original = Trip(cls.request['trip_id'], cls.request['expected_version'], packed(stop.ORIGINAL))
        document, _ = manual_change(preparation(packed(cls.request)), original, frozenset())
        cls.review = pending_review(stop.OWNER, cls.request, packed(document), ['user'], '2' * 64, b'{}',
                                    1800000300).review
        cls.body = dict(request_id=cls.trace, review=json.loads(cls.review))

    def test_only_preparation_and_lookup_use_the_frozen_shapes(self):
        self.assertEqual(set(self.operations), {'post', 'get'})
        self.assertNotIn('/v1/trip-stop-decisions', SPEC['paths'])
        self.assertEqual(self.post['operationId'], 'prepareTripStopReplacement')
        self.assertEqual(self.get['operationId'], 'queryTripStopReplacement')
        registered = {k: v for k, v in SPEC['components']['schemas'].items() if k.startswith('StopV1')}
        self.assertEqual(registered, preparation_schemas())
        for op in self.operations.values():
            self.assertEqual(op['security'], [{'CJBearer': []}])
            self.assertEqual(set(op['responses']), {'200', 'default'})
            for response in op['responses'].values():
                self.assertEqual(set(response['content']), {'application/json'})
                headers = response['headers']
                for key in ('X-Request-ID', 'Cache-Control'):
                    self.assertIs(headers[key]['required'], True)
                self.assertEqual(headers['X-Request-ID']['schema'], {'$ref': '#/components/schemas/RequestId'})
                cache = validator(headers['Cache-Control']['schema'])
                cache.validate('private, no-store')
                self.assertFalse(cache.is_valid('public, max-age=600'))

    def test_post_binary_contains_only_the_original_prepare(self):
        self.assertNotIn('parameters', self.post)
        self.assertIs(self.post['requestBody']['required'], True)
        self.assertEqual(set(self.post['requestBody']['content']), {'application/octet-stream'})
        self.assertEqual((self.binary['type'], self.binary['format'], self.binary['contentMediaType']),
                         ('string', 'binary', 'application/json'))
        self.assertEqual((self.binary['minLength'], self.binary['maxLength']), (1, 1_000_000))
        # contentSchema is an annotation. Check the decoded data and canonical bytes separately.
        example = self.post['requestBody']['content']['application/octet-stream']['examples']['manual']['value']
        self.assertEqual(example.encode('utf-8'), packed(self.request))
        check = validator(self.binary['contentSchema'])
        check.validate(self.request)
        check.validate(stop.REQUEST)
        selection = stop.REQUEST['replacement']
        for change in (dict(provider='wikidata'), dict(kind='route')):
            forged = dict(selection, source=dict(selection['source'], **change))
            self.assertFalse(check.is_valid(dict(stop.REQUEST, replacement=forged)))
        with self.assertRaises(Denied):
            preparation(packed(stop.REQUEST))  # matched shape alone grants no provider authority
        for invalid in (dict(self.request, owner='other'), dict(self.request, confirmed=True),
                        dict(self.request, expected_version=0), dict(self.request, original_hash='wrong'),
                        dict(self.request, replacement=dict(self.request['replacement'], address='stale')),
                        stop.EXAMPLE['accept']):
            self.assertFalse(check.is_valid(invalid))
        for raw in (b' ' + packed(self.request), b'{"request_id":"other",' + packed(self.request)[1:],
                    packed(dict(self.request, expected_version=3.0))):
            with self.assertRaises(ValueError):
                preparation(raw)

    def test_id_and_zone_restrictions_survive_swift_projection(self):
        # Generated Swift decoders enforce shape, not JSON Schema string predicates.
        schemas = SPEC['components']['schemas']
        for name, frozen, good, bad in (
            ('StopV1Id', stop.history.SCHEMA['$defs']['Id'], ('prep-9', 'a.b:c_1', 'x' * 128),
             ('', '1\n', 'x\x00', 'x\u2028', 'a b', '/invalid', 'x' * 129)),
            ('StopV1ContentZone', stop.rich.SCHEMA['$defs']['Zone'],
             (dict(state='known', value='Asia/Shanghai'), dict(state='unknown')),
             (dict(state='known'), dict(state='known', value='localtime'), dict(state='known', value='Factory'))),
        ):
            projected = validator(schemas[name])
            original = Draft202012Validator(frozen, registry=stop.REGISTRY)
            for value in good + bad:
                with self.subTest(component=name, value=value):
                    self.assertEqual(original.is_valid(value), value in good)
                    self.assertEqual(projected.is_valid(value), value in good)

    def test_content_conditions_still_apply(self):
        content = validator(SPEC['components']['schemas']['StopV1Content'])
        for case in stop.rich.FIXTURES['cases'].values():
            content.validate(case['content'])
        original = stop.ORIGINAL
        for key, patch in (('days', dict(date='2030-01-01')), ('legs', dict(state='unconfirmed')),
                           ('items', dict(place=dict(original['items'][0]['place'], state='unconfirmed')))):
            bad = deepcopy(original)
            bad[key][0].update(patch)
            self.assertFalse(content.is_valid(bad))

    def test_get_takes_one_business_id(self):
        self.assertNotIn('requestBody', self.get)
        parameter, = self.get['parameters']
        self.assertEqual((parameter['name'], parameter['in'], parameter['required']), ('request_id', 'query', True))
        check = validator(parameter['schema'])
        self.assertEqual(parameter['example'], self.request['request_id'])
        check.validate(self.request['request_id'])
        for invalid in (None, '', 'x&y', 'a' * 129, ['prep-9', 'prep-9']):
            self.assertFalse(check.is_valid(invalid))

    def test_original_review_bytes_trace_and_null(self):
        self.assertEqual(sha256(self.review).hexdigest(),
                         '7890a3b5dae998b0ac294748301538ca64c0f2af7e2432aba0345223fafbebdf')
        missing = stop.EXAMPLE['preparation_not_observed']
        media = self.get['responses']['200']['content']['application/json']
        self.assertEqual(media['examples']['notObserved']['value'], missing)
        for method, trace in (('post', self.trace), ('get', missing['request_id'])):
            response = self.operations[method]['responses']['200']
            check = validator(response['content']['application/json']['schema'])
            body = dict(self.body, request_id=trace)
            check.validate(body)
            # The frozen wire also supports a held provider selection. A schema check grants no access.
            check.validate(dict(body, review=stop.preview(stop.REQUEST)[0]))
            self.assertEqual(stop.read_preparation(method.upper(), 200, [trace], packed(body)), self.review)
            self.assertEqual(check.is_valid(missing), method == 'get')
            for invalid in (None, body['review'], dict(request_id=trace), dict(body, extra=True),
                            dict(body, request_id='prep-9'), dict(body, review=dict(body['review'], status='new'))):
                self.assertFalse(check.is_valid(invalid))
            with self.assertRaises(ValueError):
                stop.read_preparation(method.upper(), 200, ['wrong'], packed(body))
        self.assertIsNone(stop.read_preparation('GET', 200, [missing['request_id']], packed(missing)))

    def test_errors_remain_base_errors_on_both_methods(self):
        for op in self.operations.values():
            schema = op['responses']['default']['content']['application/json']['schema']
            self.assertEqual(schema, {'$ref': '#/components/schemas/ErrorResponse'})
            check = validator(schema)
            for name in ('failure', 'conflict', 'unknown'):
                body = json.loads((HERE / 'examples' / (name + '.json')).read_bytes())
                check.validate(body)
                for key in ('outcome', 'recovery'):
                    self.assertFalse(check.is_valid(dict(body, error=dict(body['error'], **{key: 'invalid'}))))
            self.assertFalse(check.is_valid(stop.EXAMPLE['preparation_not_observed']))


def check_swift(products):
    """Optional macOS check: --swift-products <SwiftBuild debug directory from ios/Package.resolved>."""
    import subprocess
    import tempfile
    from ios.scripts.generate_api import concrete_null_constructors, generator_input

    ios = HERE.parents[1] / 'ios'
    with tempfile.TemporaryDirectory(prefix='stop-openapi-') as folder:
        root = Path(folder)
        source, generated = root / 'openapi.json', root / 'swift'
        source.write_text(json.dumps(generator_input(SPEC)[0], indent=2) + '\n')
        subprocess.run([products / 'swift-openapi-generator', 'generate', source, '--config',
                        ios / 'scripts/swift-generator.yaml', '--output-directory', generated], check=True)
        files = sorted(generated.glob('*.swift'))
        for file in files:
            text, count = concrete_null_constructors(file.read_text())
            if count:
                file.write_text(text)
        StopPreparationAPI.setUpClass()
        body = StopPreparationAPI.body
        request = StopPreparationAPI.request
        inputs = dict(request=request, prepared=body, empty=stop.EXAMPLE['preparation_not_observed'],
                      missing=dict(request_id=body['request_id']), noItem={k: v for k, v in request.items() if k != 'item_id'},
                      zone=dict(state='known', value='Asia/Shanghai'), noZoneValue=dict(state='known'))
        inputs['contents'] = [case['content'] for case in stop.rich.FIXTURES['cases'].values()]
        for name, obj in inputs.items():
            (root / (name + '.json')).write_bytes(packed(obj))
        main = root / 'main.swift'
        main.write_text(r'''
import Foundation
import OpenAPIRuntime

typealias S = Components.Schemas
func bytes(_ name: String) throws -> Data {
    try Data(contentsOf: URL(fileURLWithPath: name + ".json"))
}
func reject<T: Decodable>(_ type: T.Type, _ name: String) throws {
    do {
        _ = try JSONDecoder().decode(type, from: bytes(name))
    } catch is DecodingError { return }
    fatalError("Unexpectedly accepted \\(name)")
}

let decoder = JSONDecoder()
_ = try decoder.decode([S.StopV1Content].self, from: bytes("contents"))
let request = try decoder.decode(S.StopV1Prepare.self, from: bytes("request"))
let get = Operations.queryTripStopReplacement.Input(query: .init(request_id: request.request_id))
precondition(get.query.request_id == "prep-9")
_ = try Operations.prepareTripStopReplacement.Input(body: .binary(HTTPBody(bytes("request"))))
let post = try decoder.decode(S.StopV1PreparationResponse.self, from: bytes("prepared"))
precondition(post.review.request == request && !post.review.proposal_id.isEmpty)
precondition(!post.review.content.items.isEmpty && !post.review.content.legs.isEmpty)
_ = try decoder.decode(S.StopV1PreparationQueryResponse.self, from: bytes("prepared"))
_ = try decoder.decode(S.StopV1PreparationQueryResponse.self, from: bytes("empty"))
_ = try decoder.decode(S.StopV1ContentZone.self, from: bytes("zone"))
try reject(S.StopV1PreparationResponse.self, "empty")
try reject(S.StopV1PreparationResponse.self, "missing")
try reject(S.StopV1PreparationQueryResponse.self, "missing")
try reject(S.StopV1Prepare.self, "noItem")
try reject(S.StopV1ContentZone.self, "noZoneValue")
print("PASS generated GET and POST inputs, review, zone, explicit null and missing fields")
''')
        subprocess.run(['swiftc', '-swift-version', '6', '-module-name', 'CJAPI', '-I', products,
                        '-module-cache-path', root / 'modules', ios / 'Sources/CJAPI/ExplicitJSONNull.swift',
                        *files, main, products / 'OpenAPIRuntime.o', products / 'HTTPTypes.o',
                        '-o', root / 'check'], cwd=root, check=True)
        subprocess.run([root / 'check'], cwd=root, check=True)


if __name__ == '__main__':
    import sys
    if sys.argv[1:2] == ['--swift-products']:
        if len(sys.argv) != 3:
            raise SystemExit('expected --swift-products <SwiftBuild debug directory>')
        check_swift(Path(sys.argv[2]).resolve())
    else:
        unittest.main(verbosity=2)
