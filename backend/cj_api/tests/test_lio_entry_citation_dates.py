"""Policy citations carry the checks of the selected pair, never a guessed page date (#2838)."""
from datetime import date
import unittest

from cj_api.lio_entry_rules import entry_turn
from cj_fact.arrival import load_rules, review_due


class EntryCitationDates(unittest.TestCase):
    def test_country_and_policy_stay_paired_when_transit_sorts_first(self):
        rules = load_rules()
        today = date.fromisoformat(rules['checked_at'])
        country = next(c for c in rules['countries'] if c['code'] == 'FR')
        policies = {p['id']: p for p in rules['policies'] if p['id'] in country['policies']}
        for locale, question in [('en', 'French passport, can I transit without a visa?'),
                                 ('zh', '我持法国护照，过境免签有什么要求？')]:
            with self.subTest(locale=locale):
                reply = entry_turn(question, [], locale, today, rules)
                self.assertTrue(reply.citations[0][0].startswith('entry-transit-'))
                for key, title, url in reply.citations:
                    name, index = key.removeprefix('entry-').split(':')
                    policy = policies[name]
                    page = policy['sources'][int(index)]
                    self.assertEqual(url, page['url'])
                    self.assertTrue(title.startswith(page['publisher'][locale]))
                    self.assertIn(country['checked_at'], title)
                    self.assertIn(policy['checked_at'], title)

    def test_no_date_from_publication_file_or_another_policy(self):
        rules = load_rules()
        today = date.fromisoformat(rules['checked_at'])
        question = "I'm German. Do I need a visa for a two-week trip?"
        transit = next(p for p in rules['policies'] if p['kind'] == 'transit')
        for bad in (None, '2026-02-30', '2099-01-01'):
            transit['checked_at'] = bad
            reply = entry_turn(question, [], 'en', today, rules)
            for key, title, url in reply.citations:
                if key.startswith('entry-' + transit['id'] + ':'):
                    self.assertEqual(title, transit['sources'][int(key.split(':')[1])]['publisher']['en'])
                else:
                    self.assertIn('checked', title)
        expired = entry_turn(question, [], 'en', review_due(rules), rules)
        self.assertTrue(expired.citations)
        for key, title, url in expired.citations:
            self.assertTrue(key.startswith('entry-official:'))
            self.assertNotIn('checked', title)

    def test_incomplete_citation_does_not_borrow_a_siblings_evidence(self):
        rules = load_rules()
        today = date.fromisoformat(rules['checked_at'])
        transit = next(p for p in rules['policies'] if p['kind'] == 'transit')
        transit['sources'][0]['url'] = ''
        reply = entry_turn("I'm German. Do I need a visa for a two-week trip?", [], 'en', today, rules)
        titles = {key: title for key, title, url in reply.citations}
        self.assertEqual(titles['entry-' + transit['id'] + ':0'], transit['sources'][0]['publisher']['en'])
        self.assertIn('checked', titles['entry-' + transit['id'] + ':1'])

    def test_conflicting_passports_do_not_inherit_a_country_check(self):
        rules = load_rules()
        today = date.fromisoformat(rules['checked_at'])
        for question, prior in (
                ('I have a US passport and I have a Japanese passport. Do I need a visa?', []),
                ('I don’t hold a Japanese passport. Do I need a visa?', ['I have a Japanese passport.'])):
            with self.subTest(question=question):
                self.assertEqual(entry_turn(question, prior, 'en', today, rules).citations, ())

    def test_country_check_is_not_replaced_by_a_policy_check(self):
        rules = load_rules()
        today = date.fromisoformat(rules['checked_at'])
        country = next(c for c in rules['countries'] if c['code'] == 'DE')
        country['checked_at'] = ''
        reply = entry_turn("I'm German. Do I need a visa for a two-week trip?", [], 'en', today, rules)
        self.assertTrue(reply.citations)
        for key, title, url in reply.citations:
            self.assertNotIn('checked', title)

    def test_policy_dates_reach_the_timeline_even_without_the_drafts_check_line(self):
        from cj_api.lio_harness import TurnRequest, handle_turn
        from cj_api.lio_harness.testing import ports
        from cj_message.lio_context import LioCitation
        from test_lio_rich_row import row

        rules = load_rules()
        today = date.fromisoformat(rules['checked_at'])
        policies = {p['id']: p for p in rules['policies']}
        for code, question in [('DE', "I'm German. Do I need a visa for a two-week trip?"),
                               ('FR', 'How long can I stay visa-free as a French citizen?')]:
            with self.subTest(code=code):
                country = next(c for c in rules['countries'] if c['code'] == code)
                draft = entry_turn(question, [], 'en', today, rules).text.rsplit('\n\n', 1)[0]
                request = TurnRequest('run', 'scope', 'msg', question, 'en', today)
                reply = handle_turn(request, ports([draft])).reply
                self.assertEqual((reply.text, reply.cards), (draft, ()))
                effects = [LioCitation(s.key, s.title, s.url, s.observed_at).effect() for s in reply.sources]
                visible = row('rich2', *effects, text=reply.text)['sources']
                self.assertEqual(len(visible), len(reply.sources))
                seen = set()
                for source, shown in zip(reply.sources, visible):
                    if not source.key.startswith('entry-'):
                        continue
                    seen.add(source.key)
                    name, index = source.key.removeprefix('entry-').split(':')
                    policy = policies[name]
                    self.assertEqual(shown['url'], policy['sources'][int(index)]['url'])
                    self.assertIsNone(shown['observed_at'])
                    self.assertIn(country['checked_at'], shown['title'])
                    self.assertIn(policy['checked_at'], shown['title'])
                self.assertEqual(seen, {f'entry-{name}:{index}' for name in country['policies']
                                        for index in range(len(policies[name]['sources']))})

    def test_malformed_page_reaches_both_existing_unavailable_paths(self):
        import json
        from unittest.mock import patch
        from cj_fact.arrival import RULES_PATH
        from test_lio_entry_rules import Dispatch
        from test_lio_harness_host import Worker, run

        question = "I'm German. Do I need a visa for a two-week trip?"
        for field, bad in [('url', 42), ('publisher', ['bad'])]:
            rules = load_rules()
            source = rules['policies'][0]['sources'][0]
            if field == 'url':
                source['url'] = bad
            else:
                source['publisher']['en'] = bad
            raw = json.dumps(rules).encode()
            with self.subTest(field=field), patch('cj_fact.arrival.Path') as path:
                path.return_value.read_bytes.return_value = raw
                with self.assertLogs('cj_usage.audit', 'INFO') as logs:
                    result, events, delegated = Dispatch().run_dispatch(question, switch='1', locale='en')
                    self.assertEqual((result, events, len(delegated)), ('delegated', [], 1))
                    worker = Worker(['Which passport do you hold?'])
                    run(question, worker)
                path.assert_called_with(RULES_PATH)
                self.assertTrue(any('LIO_ENTRY_RULES_UNAVAILABLE run_id=r1 code=invalid_arrival_source' in line
                                    for line in logs.output))
                self.assertTrue(any('LIO_HARNESS_FACTS_UNAVAILABLE code=entry_rules' in line for line in logs.output))
                self.assertFalse(any(value.startswith(('lio_source:', 'lio_show:')) for kind, value in worker.events
                                     if kind == 'effect_committed'))
