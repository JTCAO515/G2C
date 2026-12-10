"""A timeline row for a poll that declared LIO-answer-rich.2 (#2836, contracts/message/LIO-ANSWER-RICH-V2.md): the
new chain's catalogue cards in `rich.show`, read from the `lio_show:` effect and checked again at every read. Every
other declaration reads the row exactly as before (V2-1)."""
import json
import os
import unittest
from unittest import mock

from cj_api import lio_dialogue_routes as routes
from cj_api.lio_dialogue_routes import RICH_2_VERSION, RICH_VERSION, _message, _rich
from cj_api.lio_harness import cards
from cj_api.lio_harness.data import ShowCard
from cj_message import lio_cards, lio_entities as ent
from cj_message.lio_followups import VERSION as FOLLOWUPS_VERSION
from test_lio_rich_row import ANSWER, CHIPS, SPLIT, client, item, state

ASK = {'kind': 'ask', 'zh': '您好！我有一个问题想请教，能请您帮帮我吗？', 'gloss': 'Show this card to staff or someone nearby.',
       'original': 'Where is exit A?'}
STEPS = {'kind': 'steps', 'steps': ['坐地铁2号线到南京东路站', '从7号口出站'], 'destination_zh': '外滩'}


def show(*rows, version='cards.1'):
    return cards.PREFIX + json.dumps({'cards': list(rows), 'version': version}, ensure_ascii=False, separators=(',', ':'),
                                     sort_keys=True)


def row(declared, *effects, text=ANSWER, **options):
    return _message(item(), state(text, *effects, **{k: v for k, v in options.items() if k == 'status'}), declared=declared,
                    **{k: v for k, v in options.items() if k != 'status'})


class Show(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.dict(os.environ, {'CJ_LIO_ANSWER_RICH': 'on'})
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_a_rich_two_poll_gets_the_cards_and_its_version(self):
        rich = row('rich2', SPLIT, show(ASK, STEPS), CHIPS)['rich']
        self.assertEqual(rich, {'version': RICH_2_VERSION, 'show': {'version': 'cards.1', 'cards': [ASK, STEPS]}})

    def test_every_other_declaration_reads_the_row_byte_for_byte_as_before(self):
        effect = show(ASK)
        for declared in (False, True, 'rich', 'plan-memory'):
            with self.subTest(declared):
                self.assertEqual(row(declared, SPLIT, effect, CHIPS), row(declared, SPLIT, CHIPS))
        self.assertNotIn('rich', row('rich', SPLIT, effect, CHIPS))   # rich.1: never `show`

    def test_a_rich_two_row_without_cards_is_the_rich_one_row_with_its_version(self):
        metro = lio_cards.effect(lio_cards.build('北京地铁', 'zh', library_city='beijing'), 1)
        one, two = row('rich', SPLIT, metro, CHIPS), row('rich2', SPLIT, metro, CHIPS)
        self.assertEqual(two['rich'], {**one['rich'], 'version': RICH_2_VERSION})
        self.assertEqual({k: v for k, v in two.items() if k != 'rich'}, {k: v for k, v in one.items() if k != 'rich'})
        self.assertEqual(row('rich2', SPLIT, CHIPS), row('rich', SPLIT, CHIPS))   # nothing rich: no `rich` at all

    def test_show_only_on_a_completed_row_with_an_answer_and_no_trip(self):
        effect = show(ASK)
        self.assertNotIn('rich', row('rich2', SPLIT, effect, status='failed'))
        self.assertNotIn('rich', row('rich2', SPLIT, effect, status='running'))
        self.assertNotIn('rich', row('rich2', SPLIT, effect, text=''))
        self.assertNotIn('rich', row('rich2', SPLIT, effect, trip={'trip_id': 'trip:a'}))

    def test_every_card_is_checked_again_and_dropped_alone(self):
        bad = {**STEPS, 'steps': ['只有一步']}   # a steps card needs two steps
        self.assertFalse(cards.keep([cards._Stored('steps', {k: v for k, v in bad.items() if k != 'kind'})])[0])
        rich = row('rich2', SPLIT, show(bad, ASK, {**ASK, 'zh': '第二张'}), CHIPS)['rich']
        self.assertEqual(rich['show']['cards'], [ASK])   # the bad card and a second ask card go; the rest stays

    def test_a_record_that_cannot_be_read_leaves_show_out_and_the_row_intact(self):
        base = row('rich2', SPLIT, CHIPS)
        for effect in (cards.PREFIX + '{', cards.PREFIX + '[]', show(ASK, version='cards.2'), show(),
                       show({**ASK, 'original': 'card 4111111111111111'})):
            with self.subTest(effect[:40]):
                self.assertEqual(row('rich2', SPLIT, effect, CHIPS), base)

    def test_the_last_show_effect_counts(self):
        rich = row('rich2', SPLIT, show(STEPS), show(ASK), CHIPS)['rich']
        self.assertEqual(rich['show']['cards'], [ASK])

    def test_with_the_rich_switch_off_a_rich_two_poll_reads_like_followups(self):
        effect = show(ASK)
        with mock.patch.dict(os.environ, {'CJ_LIO_ANSWER_RICH': 'off'}):
            self.assertEqual(row('rich2', SPLIT, effect, CHIPS), row(True, SPLIT, CHIPS))

    def test_the_drop_order_is_entities_cards_then_show_never_the_receipt(self):
        huge = [{'id': str(n), 'name': '故宫' * 200} for n in range(20)]
        with mock.patch.object(ent, 'wire', return_value=huge), mock.patch.object(lio_cards, 'wire', return_value=huge):
            value = _rich(ANSWER, 'e', 'c', show=show(ASK), version=RICH_2_VERSION)
        self.assertEqual(value, {'version': RICH_2_VERSION, 'show': {'version': 'cards.1', 'cards': [ASK]}})

    def test_past_the_limit_show_goes_before_the_receipt(self):
        """#3035 review P3-1: `show` is dropped when it alone keeps `rich` too big; the save receipt never is."""
        receipt = {'version': 'x', 'trip_id': 'trip:a'}
        with mock.patch.object(routes.lio_rich_receipt, 'wire', return_value=receipt), \
                mock.patch.object(routes, 'MAX_RICH_BYTES', len(json.dumps({'version': RICH_2_VERSION, 'trip_receipt': receipt},
                                                                          ensure_ascii=False, separators=(',', ':')).encode('utf-8'))):
            value = _rich(ANSWER, None, None, 'stored', show=show(ASK), version=RICH_2_VERSION)
        self.assertEqual(value, {'version': RICH_2_VERSION, 'trip_receipt': receipt})

    def test_the_largest_effect_the_host_writes_still_fits_in_rich(self):
        rows = [ShowCard('ask', '您' * 60, 'g' * 60, 'x' * 9000)]
        effect = cards.effect(rows)
        self.assertLessEqual(len(effect.encode('utf-8')), cards.MAX_EFFECT_BYTES)
        value = _rich(ANSWER, None, show=effect, version=RICH_2_VERSION)
        self.assertLessEqual(len(json.dumps(value, ensure_ascii=False, separators=(',', ':')).encode('utf-8')),
                             routes.MAX_RICH_BYTES)
        self.assertIn('show', value)


class TimelineReads(unittest.TestCase):
    """#3035 review P2-1: the page hands a rich.2 row everything a rich.1 row gets (the save receipt, the memory prompt
    and the used titles), read once per row as for rich.1; only `show` and the version differ."""

    def handed(self, declared):
        from cj_message.lio_timeline import TimelineMessage, TimelinePage
        item = TimelineMessage('m1', 'run-1', 1, '北京怎么玩', 'zh')
        page = TimelinePage('conversation', 'generation', (item,), None)
        done = state(ANSWER)
        context = mock.Mock(scope='owner', lio_timeline=lambda *args, **kwargs: page,
                            with_lio_timeline_projection=lambda operation: operation())
        boundary = mock.Mock(with_history_context=lambda token, operation: operation(context))
        repository = mock.Mock(lio_timeline=lambda bindings: [(done, False)])
        seen = []
        with mock.patch.object(routes, '_message', side_effect=lambda *args, **kwargs: seen.append(kwargs) or {}), \
                mock.patch.object(routes, '_receipt', return_value='receipt'), \
                mock.patch.object(routes, '_prompt_open', return_value='prompt'), \
                mock.patch.object(routes, '_used_titles', return_value='titles'):
            response = routes._timeline(boundary, lambda _: repository, None, None, 'token', 'conversation', None, True,
                                        declared=declared)
        self.assertEqual(response.status_code, 200)
        return seen

    def test_a_rich_two_row_gets_the_receipt_the_prompt_and_the_used_titles(self):
        one, two = self.handed('rich'), self.handed('rich2')
        self.assertEqual([(k['receipt'], k['prompt_open'], k['used_titles']) for k in one], [('receipt', 'prompt', 'titles')])
        self.assertEqual([{**k, 'declared': None} for k in two], [{**k, 'declared': None} for k in one])
        self.assertEqual([k['declared'] for k in two], ['rich2'])
        plain = self.handed(True)
        self.assertEqual([(k['receipt'], k['prompt_open'], k['used_titles']) for k in plain], [(None, None, None)])


class Accepts(unittest.TestCase):
    def test_rich_two_is_known_on_the_conversation_timeline(self):
        http, headers = client(), {'Authorization': 'Bearer t'}
        base = http.get('/v2/lio/timeline', headers=headers)
        ok = http.get('/v2/lio/timeline?accepts=' + RICH_2_VERSION, headers=headers)
        self.assertEqual((ok.status_code, ok.json()), (200, base.json()))
        for query in ('accepts=LIO-answer-rich.2%20', 'accepts=lio-answer-rich.2', 'accepts=LIO-answer-rich.3',
                      'accepts=' + RICH_2_VERSION + '&accepts=' + RICH_VERSION,
                      'accepts=' + RICH_2_VERSION + ',' + FOLLOWUPS_VERSION):
            self.assertEqual(http.get('/v2/lio/timeline?' + query, headers=headers).status_code, 400, query)
        self.assertIn(http.get('/v1/lio/timeline?accepts=' + RICH_2_VERSION, headers=headers).status_code, (400, 404))


if __name__ == '__main__':
    unittest.main()
