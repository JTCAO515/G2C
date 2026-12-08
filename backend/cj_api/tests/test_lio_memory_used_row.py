"""`rich.memory.used` on the timeline row (#2001, M-3): ids at write, titles read now, nothing for what was taken back."""
import json
import os
from types import SimpleNamespace
import unittest
from unittest import mock

from cj_api.lio_dialogue_routes import RICH_VERSION, _message, _used_titles
from cj_api.lio_memory_routes import LioMemoryCards
from cj_api.local_lio_memory import lio_candidates
from cj_message.lio_context import LioLayout

SPLIT = LioLayout('split').effect()


def effect(ids, total=None):
    return 'lio_memory_used:' + json.dumps(dict(item_ids=ids, total=len(ids) if total is None else total), separators=(',', ':'))


def item():
    return SimpleNamespace(message_id='m1', text='推荐几家酒店', locale='zh')


def state(*effects):
    return SimpleNamespace(status='completed', text='好的。\n\n推荐这几家。', effects=tuple(effects), draft_outcome=None, budget_exhausted_stage='none')


class Row(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.dict(os.environ, {'CJ_LIO_ANSWER_RICH': 'on'})
        patcher.start()
        self.addCleanup(patcher.stop)

    def row(self, titles, *effects, declared='rich'):
        calls = []

        def lookup(ids):
            calls.append(list(ids))
            return titles
        row = _message(item(), state(SPLIT, *effects), declared=declared, used_titles=lookup)
        row['_calls'] = calls
        return row

    def test_the_titles_come_from_the_lookup_in_the_stored_order(self):
        row = self.row({'a': '节奏慢', 'b': 'Quiet hotels'}, effect(['a', 'b']))
        self.assertEqual(row['rich'], dict(version=RICH_VERSION, memory=dict(used=[dict(item_id='a', title='节奏慢'), dict(item_id='b', title='Quiet hotels')], used_total=2)))
        self.assertEqual(row['_calls'], [['a', 'b']])

    def test_what_was_taken_back_is_not_shown_and_the_count_never_claims_more(self):
        row = self.row({'a': '节奏慢'}, effect(['a', 'b', 'c'], total=5))
        self.assertEqual(row['rich']['memory'], dict(used=[dict(item_id='a', title='节奏慢')], used_total=1))
        self.assertNotIn('rich', self.row({}, effect(['a', 'b'])))                  # all gone: no `used`
        full = self.row({'a': 'x1', 'b': 'x2', 'c': 'x3'}, effect(['a', 'b', 'c'], total=7))
        self.assertEqual(full['rich']['memory']['used_total'], 7)                    # the account really had seven in play

    def test_never_for_a_poll_that_did_not_declare_rich_and_the_lookup_is_not_asked(self):
        for declared in (False, True):
            row = self.row({'a': 'x1'}, effect(['a']), declared=declared)
            self.assertNotIn('rich', row)
            self.assertEqual(row['_calls'], [])
        with mock.patch.dict(os.environ, {'CJ_LIO_ANSWER_RICH': 'off'}):
            self.assertEqual(self.row({'a': 'x1'}, effect(['a']))['_calls'], [])

    def test_a_damaged_record_gives_no_used_and_no_lookup(self):
        for bad in ('lio_memory_used:', 'lio_memory_used:x', 'lio_memory_used:{}', effect(['a b']), effect([])):
            row = self.row({'a': 'x1'}, bad)
            self.assertNotIn('rich', row, bad)

    def test_a_failing_lookup_is_no_titles(self):
        def broken(*args):
            raise RuntimeError('memory unavailable')
        cards = SimpleNamespace(used_titles=broken, used_allowed=lambda scope: True)
        self.assertEqual(_used_titles(cards, SimpleNamespace(scope='s'))(['a']), {})
        self.assertEqual(_used_titles(SimpleNamespace(), SimpleNamespace(scope='s'))(['a']), {})

    def test_a_title_that_breaks_the_contract_never_reaches_the_row(self):
        # the lookup is the memory module's; the row still holds the line on shape and length
        row = self.row({'a': 'x' * 41}, effect(['a']))
        self.assertNotIn('rich', row)


class Consent(unittest.TestCase):
    def cards(self, granted, reader):
        class Store:
            def granted(self, scope):
                return granted
        return LioMemoryCards(SimpleNamespace(titles=reader), None, Store())

    def test_with_the_consent_switch_on_an_account_that_is_not_granted_gets_nothing(self):
        calls = []
        reader = lambda scope, ids: calls.append(ids) or {'a': 'x1'}
        with mock.patch.dict(os.environ, {'CJ_LIO_MEMORY_CONSENT_REQUIRED': '1'}):
            self.assertEqual(self.cards(False, reader).used_titles('s', ['a']), {})
            self.assertEqual(calls, [])
            self.assertEqual(self.cards(True, reader).used_titles('s', ['a']), {'a': 'x1'})
        with mock.patch.dict(os.environ, {'CJ_LIO_MEMORY_CONSENT_REQUIRED': '0'}):
            self.assertEqual(self.cards(False, reader).used_titles('s', ['a']), {'a': 'x1'})

    def test_the_consent_state_is_read_once_per_page(self):
        reads = []

        class Store:
            def granted(self, scope):
                reads.append(scope)
                return True
        cards = LioMemoryCards(SimpleNamespace(titles=lambda scope, ids: {i: 'x1' for i in ids}), None, Store())
        with mock.patch.dict(os.environ, {'CJ_LIO_MEMORY_CONSENT_REQUIRED': '1'}):
            lookup = _used_titles(cards, SimpleNamespace(scope='s'))
            self.assertEqual(lookup(['a']), {'a': 'x1'})
            self.assertEqual(lookup(['b']), {'b': 'x1'})
            self.assertEqual(lookup(['c']), {'c': 'x1'})
        self.assertEqual(reads, ['s'])

    def test_no_reader_mounted_is_no_titles(self):
        self.assertEqual(LioMemoryCards(SimpleNamespace(), None, None).used_titles('s', ['a']), {})


class PlanRow(unittest.TestCase):
    """#2100: a v3 calendar row of a poll that declared LIO-answer-rich.1 carries `rich.memory.used` and nothing else."""

    def setUp(self):
        patcher = mock.patch.dict(os.environ, {'CJ_LIO_ANSWER_RICH': 'on'})
        patcher.start()
        self.addCleanup(patcher.stop)

    def row(self, *effects, declared='plan-memory', titles=None, status='completed'):
        shown = {'a': '节奏慢', 'b': 'Quiet hotels'} if titles is None else titles
        record = state(*effects)
        record.status = status
        return _message(item(), record, declared=declared, used_titles=lambda ids: shown)

    def test_the_row_has_only_the_memory_used_part_and_none_of_the_v2_extras(self):
        row = self.row(SPLIT, effect(['a', 'b']))
        self.assertEqual(row['rich'], dict(version=RICH_VERSION, memory=dict(used=[dict(item_id='a', title='节奏慢'), dict(item_id='b', title='Quiet hotels')], used_total=2)))
        for key in ('layout', 'followups'):
            self.assertNotIn(key, row)                                       # a v3 row never grew these
        undeclared = _message(item(), state(SPLIT, effect(['a', 'b'])), declared=False)
        self.assertEqual({k: v for k, v in row.items() if k != 'rich'}, undeclared)

    def test_no_rich_when_nothing_was_used_or_the_switch_is_off_or_the_row_is_not_finished(self):
        self.assertNotIn('rich', self.row(SPLIT))
        self.assertNotIn('rich', self.row(SPLIT, effect(['a']), titles={}))
        self.assertNotIn('rich', self.row(SPLIT, effect(['a']), status='running'))
        with mock.patch.dict(os.environ, {'CJ_LIO_ANSWER_RICH': 'off'}):
            self.assertNotIn('rich', self.row(SPLIT, effect(['a'])))
            self.assertEqual(self.row(SPLIT, effect(['a'])), _message(item(), state(SPLIT, effect(['a'])), declared=False))

    def test_a_row_without_the_declaration_is_unchanged(self):
        self.assertEqual(self.row(SPLIT, effect(['a']), declared=False), _message(item(), state(SPLIT, effect(['a'])), declared=False))

    def test_a_row_with_a_used_effect_goes_through_the_v3_route_with_rich_and_without_it(self):
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        from cj_api.lio_dialogue_routes import register_lio_dialogue_routes
        row_item = SimpleNamespace(message_id='m1', text='推荐几家酒店', locale='zh', run_id='r1', sequence=1, protocol='LIO-message.4')
        page = SimpleNamespace(messages=(row_item,), conversation_id='lio-c', generation='g1', next_before=None, requires_new_lio=False)
        context = SimpleNamespace(scope='scope', lio_timeline=lambda *args, **kwargs: page,
                                  with_lio_timeline_projection=lambda fn: fn())
        boundary = SimpleNamespace(with_history_context=lambda token, project: project(context))
        runs = SimpleNamespace(lio_timeline=lambda bindings: [(state(SPLIT, effect(['a', 'b'])), False)])
        memory = SimpleNamespace(project=lambda *args, **kwargs: None, used_allowed=lambda scope: True,
                                 used_titles=lambda scope, ids, checked=False: {'a': '节奏慢', 'b': 'Quiet hotels'})
        app = FastAPI()
        register_lio_dialogue_routes(app, boundary, lambda scope: runs, None, prepare_scope=None, memory_cards=memory,
                                     calendar_cards=object(), calendar_boundary=boundary)
        http, headers = TestClient(app), {'Authorization': 'Bearer t'}
        plain = http.get('/v3/lio/timeline', headers=headers).json()['messages'][0]
        declared = http.get('/v3/lio/timeline?accepts=' + RICH_VERSION, headers=headers).json()['messages'][0]
        self.assertNotIn('rich', plain)
        self.assertEqual({k: v for k, v in declared.items() if k != 'rich'}, plain)           # only `rich` is added
        self.assertEqual([used['title'] for used in declared['rich']['memory']['used']], ['节奏慢', 'Quiet hotels'])
        with mock.patch.dict(os.environ, {'CJ_LIO_ANSWER_RICH': 'off'}):
            self.assertEqual(http.get('/v3/lio/timeline?accepts=' + RICH_VERSION, headers=headers).json()['messages'][0], plain)

    def test_the_route_takes_rich_on_v3_and_refuses_every_other_declaration_there(self):
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        from cj_api.lio_dialogue_routes import register_lio_dialogue_routes
        from cj_message.lio_followups import VERSION as FOLLOWUPS_VERSION
        page = SimpleNamespace(messages=(), conversation_id='lio-c', next_before=None, requires_new_lio=False)
        context = SimpleNamespace(scope='scope', lio_timeline=lambda *args, **kwargs: page)
        boundary = SimpleNamespace(with_history_context=lambda token, project: project(context))
        app = FastAPI()
        register_lio_dialogue_routes(app, boundary, None, None, prepare_scope=None, calendar_cards=object(), calendar_boundary=boundary)
        http, headers = TestClient(app), {'Authorization': 'Bearer t'}
        base = http.get('/v3/lio/timeline', headers=headers)
        ok = http.get('/v3/lio/timeline?accepts=' + RICH_VERSION, headers=headers)
        self.assertEqual((ok.status_code, ok.json()), (200, base.json()))
        for query in ('accepts=' + FOLLOWUPS_VERSION, 'accepts=', 'accepts=LIO-answer-rich.2', 'accepts=' + RICH_VERSION + '&accepts=' + RICH_VERSION,
                      'accepts=' + FOLLOWUPS_VERSION + ',' + RICH_VERSION):
            self.assertEqual(http.get('/v3/lio/timeline?' + query, headers=headers).status_code, 400, query)
        self.assertEqual(http.get('/v1/lio/timeline?accepts=' + RICH_VERSION, headers=headers).status_code, 400)


class Reader(unittest.TestCase):
    """The titles reader `lio_candidates` mounts is bound to the one scope the roster admitted (#2077)."""

    def build(self, scope, scopes=None):
        database = SimpleNamespace(connect=lambda read_scope: SimpleNamespace(read_scope=read_scope))
        return lio_candidates(database, SimpleNamespace(), frozenset({'subject-a'}), SimpleNamespace(), scope=scope,
                              scopes=scopes).collection.titles

    def test_it_reads_only_the_scope_it_was_built_for(self):
        reads = []
        with mock.patch('cj_memory.titles.memory_titles', lambda repository, ids: reads.append(ids) or {'a': '节奏慢'}):
            titles = self.build('scope-a')
            self.assertEqual(titles('scope-a', ['a']), {'a': '节奏慢'})
            self.assertEqual(titles('scope-b', ['a']), {})                    # another account: refused, nothing read
            self.assertEqual(reads, [['a']])

    def test_a_reader_built_without_a_scope_reads_nothing(self):
        with mock.patch('cj_memory.titles.memory_titles', side_effect=AssertionError('read')):
            self.assertEqual(self.build(None)('scope-a', ['a']), {})

    def test_the_api_reader_reads_only_a_scope_its_roster_admitted(self):
        # #2519: the API mounts one reader for every timeline; it reads the request's own scope only when that scope is in
        # the admitted set, through a repository bound to that scope.
        reads = []
        def titles(repository, ids):
            reads.append((repository.scope, ids))
            return {'a': '节奏慢'}
        with mock.patch('cj_memory.titles.memory_titles', titles):
            api = self.build(None, frozenset({'scope-a', 'scope-c'}))
            self.assertEqual(api('scope-a', ['a']), {'a': '节奏慢'})
            self.assertEqual(api('scope-c', ['a']), {'a': '节奏慢'})
            self.assertEqual(api('scope-b', ['a']), {})                       # not admitted: refused, nothing read
            self.assertEqual(api('', ['a']), {})
            self.assertEqual(api(None, ['a']), {})
            self.assertEqual(reads, [('scope-a', ['a']), ('scope-c', ['a'])])

    def test_no_reader_reads_with_an_empty_set_or_with_both_bindings(self):
        with mock.patch('cj_memory.titles.memory_titles', side_effect=AssertionError('read')):
            self.assertEqual(self.build(None, frozenset())('scope-a', ['a']), {})
            self.assertEqual(self.build('scope-a', frozenset({'scope-a'}))('scope-a', ['a']), {})   # ambiguous: refused


if __name__ == '__main__':
    unittest.main()
