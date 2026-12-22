"""#2667: which messages the chat actions take, the four result states, candidate disambiguation, corroboration counting,
and notice-bar follow-ups. The real PG writes are covered by lio_memory_commands_pg."""
import json
import os
from types import SimpleNamespace as N
import unittest
from unittest import mock

from cj_api import lio_memory_chat_actions as actions
from cj_api import lio_memory_command_run as command_run
from cj_memory.domain import CommitUnknown, Conflict, Receipt
from cj_memory.given import item_digest
from cj_message.domain import CommitUnknown as MessageCommitUnknown
from cj_message.lio_context import display_answer
from cj_message.lio_memory_commands import classify


class FakeCursor:
    def __init__(self, *, manifest_exists=True, cleaning_rows=(), digest_rows=(), undo_row=None):
        self.manifest_exists = manifest_exists
        self.cleaning_rows = list(cleaning_rows)
        self.digest_rows = list(digest_rows)
        self.undo_row = undo_row
        self._result = []

    def execute(self, sql, params=()):
        if 'to_regclass' in sql:
            self._result = [(self.manifest_exists,)]
        elif 'cj_memory_management_action a' in sql:
            self._result = [self.undo_row] if self.undo_row is not None else []
        elif 'cj_memory_erasure_manifest' in sql and 'SELECT 1' in sql:
            item_id = params[1]
            self._result = [(1,)] if any(r[5] == item_id for r in self.cleaning_rows) else []
        elif 'cj_memory_erasure_manifest' in sql:
            slots = set(params[1])
            self._result = [r for r in self.cleaning_rows if r[7] in slots]
        elif "FROM cj_memory_item i" in sql:
            statuses = set(params[1])
            self._result = [r for r in self.digest_rows if r[2] in statuses]
        else:
            self._result = []

    def fetchone(self):
        return self._result[0] if self._result else None

    def fetchall(self):
        return list(self._result)


class FakeDatabase:
    def __init__(self, event_rows=(), latest_row=None):
        self.event_rows = list(event_rows)
        self.latest_row = latest_row

    def connect(self, scope):
        parent = self

        class Conn:
            def __enter__(self_):
                return self_

            def __exit__(self_, *exc):
                return False

            def execute(self_, sql, params=()):
                if 'JOIN cj_run_event' in sql:
                    return N(fetchone=lambda: parent.latest_row)
                return N(fetchall=lambda: list(parent.event_rows))

        return Conn()


def _make_item(item_id, slot, text, *, visible=True, version=1, status='active', source_version=1):
    return N(version=version, status=status,
             command=N(item_id=item_id, slot=slot, text=text, extent='long_term',
                       source_version=source_version, visible=visible))


def _row_from_item(item):
    cmd = item.command
    return (b'{}', item.version, item.status, None, 'legacy', cmd.item_id, 'self', cmd.slot,
            cmd.extent, '', 'src-' + cmd.item_id, cmd.source_version)


def _worker_and_tx(items, *, cur=None, db=None, existing_receipt=None, detail_map=None, apply_side_effect=None,
                   guard_side_effect=None, commit_error=None):
    applied = []
    recaptured = []
    item_by_id = {it.command.item_id: it for it in items}
    if detail_map is not None:
        item_by_id.update(detail_map)

    class Tx:
        scope = 's'

        def __init__(self_):
            self_.cur = cur

        def __enter__(self_):
            return self_

        def __exit__(self_, *exc):
            if exc[0] is None and commit_error is not None:
                raise commit_error
            return False

        def lock_scope(self_):
            return 1

        def effective(self_, subject, context_id):
            return [it for it in items if it.status == 'active']

        def detail(self_, item_id):
            return item_by_id.get(item_id)

        def _columns(self_, prefix=''):
            return ','.join(prefix + c for c in (
                'original_input', 'version', 'status', 'recorded_at',
                'context_kind', 'item_id', 'subject', 'slot', 'extent', 'context_id', 'source_id', 'source_version'))

        def _item(self_, row):
            return item_by_id[row[5]]

    def guard(stage):
        if guard_side_effect is not None:
            guard_side_effect(stage)

    repository = N(scope='s', transaction=Tx)
    host = N(
        database=db,
        credential=lambda: 'token',
        _owned=lambda token, work: work(None),
        candidates=N(collection=N(
            _binding=lambda context, token: (repository, None, guard),
            resolve_collection=lambda principal: (None, 'policy', None),
        )),
    )

    def capture(binding):
        recaptured.append(binding.run_id)
        return 'recaptured'

    worker = N(lio_memory=host, memory=N(capture=capture), memory_history=False, memory_run='before')

    def _fake_apply(memory, action, policy, before_change=None):
        if apply_side_effect is not None:
            apply_side_effect(memory, action, policy)
        applied.append((action.operation, action.item_id, getattr(action, 'text', None)))

    return worker, applied, recaptured, _fake_apply


class Parse(unittest.TestCase):
    def test_stop(self):
        for text, slots in (('别再用我的节奏偏好了', ('travel.pace',)), ('停用我的住宿偏好', ('lodging.style',)),
                            ('不要再用我的口味偏好', ('diet.taste', 'diet.spicy')),
                            ('别再用我的游览偏好了', ('travel.pace', 'travel.interests', 'quiet.entrance')),
                            ('别再用我的其他偏好了', ('other',)),
                            ('stop using my pace preference', ('travel.pace',)),
                            ('Please stop using my hotel preference.', ('lodging.style',)),
                            ("don't use my budget preference", ('travel.budget',)),
                            ('stop using my travel preferences',
                             ('travel.pace', 'travel.budget', 'travel.interests', 'lodging.style', 'quiet.entrance'))):
            with self.subTest(text=text):
                self.assertEqual(actions.parse('forget', text), ('pause', slots, None))

    def test_delete_words_and_unnamed_targets_are_never_taken(self):
        for text in ('删除我的节奏偏好', '忘掉我的节奏偏好', '清除我的记忆', '清空我的偏好', '别再用我的记忆了', '停用我的记忆',
                     'delete my pace preference', 'forget my pace preference', 'erase my hotel preference',
                     'remove my budget preference', 'stop using my memories', 'forget everything about me',
                     '别再用我的节奏偏好，删掉它', 'stop using my pace preference and delete it'):
            with self.subTest(text=text):
                self.assertIsNone(actions.parse('forget', text))

    def test_change(self):
        for text, slot, new in (('把我的节奏偏好改成我喜欢快节奏的旅行', 'travel.pace', '我喜欢快节奏的旅行'),
                                ('把我的住宿偏好改为我喜欢精品酒店。', 'lodging.style', '我喜欢精品酒店'),
                                ('把我的其他偏好改成偏好早班车', 'other', '偏好早班车'),
                                ('change my hotel preference to I prefer boutique hotels', 'lodging.style', 'I prefer boutique hotels'),
                                ('change my other preference to prefer morning trains', 'other', 'prefer morning trains')):
            with self.subTest(text=text):
                self.assertEqual(actions.parse('change', text), ('edit', (slot,), new))

    def test_a_new_value_the_pilot_rule_would_not_store_is_not_taken(self):
        for text in ('把我的节奏偏好改成随便', '把我的节奏偏好改成我喜欢精品酒店', '把我的口味偏好改成我吃素',
                     '把我的其他偏好改成我对花生过敏',
                     '把我的节奏偏好改成我喜欢快节奏的旅行，再订个酒店', '改一下我的记忆',
                     'change my pace preference to whatever', 'change my food preference to halal food',
                     'update my preferences'):
            with self.subTest(text=text):
                self.assertIsNone(actions.parse('change', text))

    def test_other_kinds_are_not_taken(self):
        for kind in ('list', 'remember', 'pause', 'resume'):
            self.assertIsNone(actions.parse(kind, '别再用我的节奏偏好了'))

    def test_follow_up_parsing(self):
        for text, expected in (('选第1条', ('pick', 1)), ('第 2 项', ('pick', 2)), ('选第三条', ('pick', 3)),
                               ('pick 2', ('pick', 2)), ('option 1', ('pick', 1)),
                               ('撤销', ('undo', None)), ('undo', ('undo', None)),
                               ('以后都这样', ('keep_long_term', None)), ('keep always', ('keep_long_term', None)),
                               ('改', ('prompt_edit', None)), ('edit', ('prompt_edit', None))):
            with self.subTest(text=text):
                self.assertEqual(actions.parse_follow_up(text), expected)
        for text in ('北京有什么好玩的', '第1天去故宫', '选第1个景点', '帮我修改行程', '撤销订单', '选第1条，我被抢了'):
            with self.subTest(text=text):
                self.assertIsNone(actions.parse_follow_up(text))

    def test_the_messages_reach_this_module_as_the_right_command(self):
        for text, kind in (('别再用我的节奏偏好了', 'forget'), ('stop using my pace preference', 'forget'),
                           ('把我的节奏偏好改成我喜欢快节奏的旅行', 'change'),
                           ('把我的其他偏好改成偏好早班车', 'change'),
                           ('change my hotel preference to I prefer boutique hotels', 'change')):
            with self.subTest(text=text):
                self.assertEqual(classify(text).kind, kind)


class Switch(unittest.TestCase):
    def test_only_on_is_on(self):
        with mock.patch.dict(os.environ):
            os.environ.pop(actions.SWITCH, None)
            self.assertFalse(actions.enabled())
        for value, expected in (('on', True), ('off', False), ('1', False), ('', False)):
            with self.subTest(value=value), mock.patch.dict(os.environ, {actions.SWITCH: value}):
                self.assertIs(actions.enabled(), expected)

    def test_off_nothing_is_read_or_written(self):
        class Untouchable:
            def __getattr__(self, name):
                raise AssertionError('touched ' + name)
        with mock.patch.dict(os.environ, {actions.SWITCH: 'off'}):
            self.assertIsNone(actions.handle(Untouchable(), Untouchable(), N(kind='forget', locale='zh'), '别再用我的节奏偏好了'))
            self.assertIsNone(actions.follow_up(Untouchable(), Untouchable(), '选第1条', 'zh', ()))


class Counting(unittest.TestCase):
    """What is acted on and what is shown, with the store faked: the guard and the consent record decide."""

    def run_cmd(self, items, kind, text, *, locale='zh', consent=True, cur=None, db=None, existing_receipt=None,
                apply_side_effect=None, guard_side_effect=None, commit_error=None):
        worker, applied, recaptured, fake_apply = _worker_and_tx(
            items, cur=cur, db=db, existing_receipt=existing_receipt,
            apply_side_effect=apply_side_effect, guard_side_effect=guard_side_effect, commit_error=commit_error,
        )
        with mock.patch.dict(os.environ, {actions.SWITCH: 'on'}), \
                mock.patch('cj_memory_management.service.query_in_transaction', return_value=existing_receipt), \
                mock.patch('cj_memory_management.service.apply_in_transaction', side_effect=fake_apply), \
                mock.patch('cj_message.lio_plan_memory.kept_item', side_effect=lambda command: getattr(command, 'visible', True)), \
                mock.patch('cj_message.lio_plan_memory._consent_state', return_value=consent):
            res = actions.execute(worker, N(run_id='run', scope='s', message_sequence=2), N(kind=kind, locale=locale), text)
        return res, applied, recaptured

    def test_two_visible_are_numbered_listed_and_neither_is_touched(self):
        items = [_make_item('b', 'diet.taste', '我喜欢川菜'), _make_item('a', 'diet.spicy', '我喜欢吃辣')]
        res, applied, _ = self.run_cmd(items, 'forget', '别再用我的口味偏好')
        self.assertEqual(res.outcome, 'several')
        self.assertEqual(res.status, actions.STATUS_COMPLETED)
        self.assertTrue(res.listed)
        self.assertEqual(applied, [])
        self.assertEqual(res.sentence, actions.REPLIES['several']['zh'] + '\n1. 我喜欢吃辣\n2. 我喜欢川菜')
        parsed = actions.parse_effect(res.effect)
        self.assertEqual(parsed['candidates'], [item_digest('a'), item_digest('b')])
        self.assertEqual(parsed['pending_op'], 'pause')
        self.assertNotIn('我喜欢', res.effect)
        self.assertNotIn('"a"', res.effect)

    def test_with_memory_off_or_unreadable_none_of_their_words_or_digests_are_shown(self):
        items = [_make_item('a', 'diet.spicy', '我喜欢吃辣'), _make_item('b', 'diet.taste', '我喜欢川菜')]
        for consent in (False, None):
            with self.subTest(consent=consent):
                res, applied, _ = self.run_cmd(items, 'forget', '别再用我的口味偏好', consent=consent)
                self.assertEqual(res.sentence, actions.REPLIES['several_hidden']['zh'])
                self.assertFalse(res.listed)
                self.assertEqual(applied, [])
                parsed = actions.parse_effect(res.effect)
                self.assertEqual(parsed['candidates'], [])
                self.assertIsNone(parsed['pending_op'])

    def test_a_guarded_item_is_not_counted_and_not_touched(self):
        items = [_make_item('a', 'diet.spicy', '我喜欢吃辣'), _make_item('b', 'diet.taste', 'guarded', visible=False)]
        res, applied, _ = self.run_cmd(items, 'forget', '别再用我的口味偏好')
        self.assertEqual(res.sentence, actions.REPLIES['stopped']['zh'])
        self.assertFalse(res.listed)
        self.assertEqual(applied, [('pause', 'a', None)])
        self.assertEqual(res.notice, ('undo',))

    def test_only_guarded_items_read_as_none(self):
        items = [_make_item('b', 'diet.taste', 'guarded', visible=False)]
        res, applied, _ = self.run_cmd(items, 'forget', '别再用我的口味偏好')
        self.assertEqual(res.sentence, actions.REPLIES['none']['zh'])
        self.assertFalse(res.listed)
        self.assertEqual(applied, [])

    def test_other_free_text_is_never_auto_replaced(self):
        items = [_make_item('o1', 'other', '偏好早班车')]
        res, applied, _ = self.run_cmd(items, 'change', '把我的其他偏好改成不想太早起')
        self.assertEqual(res.outcome, 'several_free_text')
        self.assertEqual(res.status, actions.STATUS_COMPLETED)
        self.assertTrue(res.listed)
        self.assertEqual(applied, [])
        self.assertEqual(res.sentence, actions.REPLIES['several_free_text']['zh'] + '\n1. 偏好早班车')

    def test_multi_value_interest_appends_and_stops_at_grammar_limit(self):
        items = [_make_item('i1', 'travel.interests', '我喜欢自然风景')]
        res, applied, _ = self.run_cmd(items, 'change', '把我的兴趣偏好改成我喜欢博物馆')
        self.assertEqual(res.outcome, 'appended')
        self.assertEqual(res.status, actions.STATUS_COMPLETED)
        self.assertEqual(applied, [('edit', 'i1', '我喜欢自然风景和博物馆')])
        self.assertEqual(res.notice, ('edit', 'undo', 'keep_long_term'))

        full = [_make_item('i1', 'travel.interests', '我喜欢自然风景和博物馆')]
        res_full, applied_full, _ = self.run_cmd(full, 'change', '把我的兴趣偏好改成我喜欢建筑')
        self.assertEqual(res_full.outcome, 'multi_full')
        self.assertEqual(applied_full, [])
        self.assertIn('我喜欢自然风景和博物馆', res_full.sentence)

    def test_a_remember_prefix_is_not_stored(self):
        self.assertEqual(actions.parse('change', '把我的住宿偏好改成记住我喜欢精品酒店'),
                         ('edit', ('lodging.style',), '我喜欢精品酒店'))


class FourStatuses(unittest.TestCase):
    def _run(self, items, *, cur=None, existing_receipt=None, apply_side_effect=None, guard_side_effect=None,
             commit_error=None):
        return Counting().run_cmd(
            items, 'forget', '别再用我的住宿偏好', cur=cur, existing_receipt=existing_receipt,
            apply_side_effect=apply_side_effect, guard_side_effect=guard_side_effect, commit_error=commit_error,
        )

    def test_completed_failed_unknown_cleaning_are_distinct(self):
        item = _make_item('h1', 'lodging.style', '我喜欢豪华酒店')
        res_ok, _, rec_ok = self._run([item])
        self.assertEqual((res_ok.outcome, res_ok.status), ('stopped', actions.STATUS_COMPLETED))
        self.assertEqual(rec_ok, ['run'])

        def fail_before(*_):
            raise Conflict('version changed')

        res_fail, _, rec_fail = self._run([item], apply_side_effect=fail_before)
        self.assertEqual((res_fail.outcome, res_fail.status), ('failed', actions.STATUS_FAILED))
        self.assertEqual(res_fail.notice, ())
        self.assertEqual(rec_fail, [])

        def unknown_before(*_):
            raise CommitUnknown('connection lost')

        res_unk1, _, rec_unk1 = self._run([item], apply_side_effect=unknown_before)
        self.assertEqual((res_unk1.outcome, res_unk1.status), ('unknown', actions.STATUS_UNKNOWN))
        self.assertEqual(res_unk1.notice, ())
        self.assertEqual(rec_unk1, ['run'])

        res_unk2, _, rec_unk2 = self._run([item], commit_error=RuntimeError('ack lost'))
        self.assertEqual((res_unk2.outcome, res_unk2.status), ('unknown', actions.STATUS_UNKNOWN))
        self.assertEqual(rec_unk2, ['run'])

        cleaning = _make_item('h1', 'lodging.style', '我喜欢豪华酒店', status='withdrawn')
        res_clean, applied, rec_clean = self._run([cleaning], cur=FakeCursor(cleaning_rows=[_row_from_item(cleaning)]))
        self.assertEqual((res_clean.outcome, res_clean.status), ('cleaning', actions.STATUS_CLEANING))
        self.assertEqual(res_clean.sentence, actions.REPLIES['cleaning']['zh'])
        self.assertEqual(res_clean.notice, ())
        self.assertEqual(applied, [])
        self.assertEqual(rec_clean, ['run'])

    def test_guarded_cleaning_item_and_non_manifest_withdrawn_stay_hidden(self):
        guarded = _make_item('h1', 'lodging.style', 'guarded', status='withdrawn', visible=False)
        res_guarded, _, _ = self._run([guarded], cur=FakeCursor(cleaning_rows=[_row_from_item(guarded)]))
        self.assertEqual((res_guarded.outcome, res_guarded.status), ('none', actions.STATUS_COMPLETED))

        plain_withdrawn = _make_item('h2', 'lodging.style', '我喜欢豪华酒店', status='withdrawn')
        res_plain, _, _ = self._run([plain_withdrawn], cur=FakeCursor(cleaning_rows=[]))
        self.assertEqual((res_plain.outcome, res_plain.status), ('none', actions.STATUS_COMPLETED))

    def test_replay_withdrawn_receipt_reports_cleaning_when_manifest_exists(self):
        withdrawn = _make_item('h1', 'lodging.style', '我喜欢豪华酒店', status='withdrawn')
        receipt = Receipt('lio-chat:x', 'h1', 2, 'withdrawn', '0' * 64)
        res, applied, _ = self._run([withdrawn], cur=FakeCursor(cleaning_rows=[_row_from_item(withdrawn)]),
                                    existing_receipt=receipt)
        self.assertEqual((res.outcome, res.status), ('cleaning', actions.STATUS_CLEANING))
        self.assertEqual(applied, [])

        # Real PG shape: pause receipt stores status='disabled', while item is now withdrawn + in manifest.
        disabled_receipt = Receipt('lio-chat:x', 'h1', 2, 'disabled', '0' * 64)
        res_pg, applied_pg, _ = self._run([withdrawn], cur=FakeCursor(cleaning_rows=[_row_from_item(withdrawn)]),
                                          existing_receipt=disabled_receipt)
        self.assertEqual((res_pg.outcome, res_pg.status), ('cleaning', actions.STATUS_CLEANING))
        self.assertEqual(applied_pg, [])

    def test_replay_guarded_withdrawn_never_leaks_cleaning_or_digest(self):
        guarded = _make_item('h1', 'lodging.style', 'guarded', status='withdrawn', visible=False)
        for status in ('withdrawn', 'disabled'):
            with self.subTest(receipt_status=status):
                receipt = Receipt('lio-chat:x', 'h1', 2, status, '0' * 64)
                res, applied, _ = self._run([guarded], cur=FakeCursor(cleaning_rows=[_row_from_item(guarded)]),
                                            existing_receipt=receipt)
                self.assertEqual((res.outcome, res.status), ('none', actions.STATUS_COMPLETED))
                self.assertIsNone(actions.parse_effect(res.effect)['item_sha256'])
                self.assertEqual(applied, [])

    def test_replay_missing_item_with_withdrawn_receipt_returns_none(self):
        withdrawn = _make_item('h1', 'lodging.style', '我喜欢豪华酒店', status='withdrawn')
        receipt = Receipt('lio-chat:x', 'h1', 2, 'withdrawn', '0' * 64)
        res, applied, _ = self._run([], cur=FakeCursor(cleaning_rows=[_row_from_item(withdrawn)]),
                                    existing_receipt=receipt)
        self.assertEqual((res.outcome, res.status), ('none', actions.STATUS_COMPLETED))
        self.assertIsNone(actions.parse_effect(res.effect)['item_sha256'])
        self.assertEqual(applied, [])

    def test_replay_multi_value_edit_reports_appended(self):
        interest = _make_item('i1', 'travel.interests', '我喜欢自然风景和博物馆', version=2)
        receipt = Receipt('lio-chat:x', 'i1', 2, 'active', '0' * 64)
        res, applied, _ = Counting().run_cmd(
            [interest], 'change', '把我的兴趣偏好改成我喜欢博物馆', existing_receipt=receipt)
        self.assertEqual((res.outcome, res.status), ('appended', actions.STATUS_COMPLETED))
        self.assertEqual(applied, [])

    def test_message_commit_unknown_maps_to_unknown_not_failed(self):
        item = _make_item('h1', 'lodging.style', '我喜欢豪华酒店')
        worker, applied, recaptured, fake_apply = _worker_and_tx([item])

        def boom(_token, _work):
            raise MessageCommitUnknown('message boundary commit lost')

        worker.lio_memory._owned = boom
        with mock.patch.dict(os.environ, {actions.SWITCH: 'on'}), \
                mock.patch('cj_memory_management.service.query_in_transaction', return_value=None), \
                mock.patch('cj_memory_management.service.apply_in_transaction', side_effect=fake_apply), \
                mock.patch('cj_message.lio_plan_memory.kept_item', return_value=True), \
                mock.patch('cj_message.lio_plan_memory._consent_state', return_value=True):
            res = actions.execute(worker, N(run_id='run', scope='s', message_sequence=2),
                                  N(kind='forget', locale='zh'), '别再用我的住宿偏好')
        self.assertEqual((res.outcome, res.status), ('unknown', actions.STATUS_UNKNOWN))
        self.assertEqual(res.notice, ())
        self.assertEqual(applied, [])
        self.assertEqual(recaptured, ['run'])


class Corroboration(unittest.TestCase):
    def test_same_value_on_change_counts_without_writing(self):
        item = _make_item('h1', 'lodging.style', '我喜欢精品酒店')
        prior = actions._encode_effect(
            action_id='lio-chat:' + '1' * 64, operation='corroborate', outcome='corroborated',
            status=actions.STATUS_COMPLETED, item_sha256=item_digest('h1'), corroborations=1,
        )
        db = FakeDatabase(event_rows=[('prev-run', prior)])
        res, applied, rec = Counting().run_cmd([item], 'change', '把我的住宿偏好改成我偏好精品酒店', db=db)
        self.assertEqual((res.outcome, res.status, res.corroborations), ('corroborated', actions.STATUS_COMPLETED, 2))
        self.assertEqual(applied, [])
        self.assertEqual(rec, [])
        self.assertIn('共印证了 2 次', res.sentence)
        self.assertEqual(res.notice, ('edit', 'undo', 'keep_long_term'))

    def test_same_value_en_normalizes_hotels_plural_and_wrapper(self):
        item = _make_item('h1', 'lodging.style', 'I prefer to stay in boutique hotels.')
        res, applied, _ = Counting().run_cmd(
            [item], 'change', 'change my hotel preference to I like boutique hotel', locale='en')
        self.assertEqual((res.outcome, res.corroborations), ('corroborated', 1))
        self.assertEqual(applied, [])
        self.assertEqual(res.sentence, actions.REPLIES['corroborated']['en'])

    def test_same_value_on_remember_corroborates_without_falling_through(self):
        item = _make_item('h1', 'lodging.style', '我喜欢精品酒店')
        res, applied, _ = Counting().run_cmd([item], 'remember', '记住我喜欢精品酒店')
        self.assertIsNotNone(res)
        self.assertEqual((res.outcome, res.corroborations), ('corroborated', 1))
        self.assertEqual(applied, [])

        other = _make_item('h1', 'lodging.style', '我喜欢豪华酒店')
        res_diff, _, _ = Counting().run_cmd([other], 'remember', '记住我喜欢精品酒店')
        self.assertIsNone(res_diff)


class NoticeAndFollowUp(unittest.TestCase):
    def _follow(self, text, event, *, last_seq=1, seq=2, items=(), cur=None, earlier=(), consent=True, locale='zh'):
        worker, applied, recaptured, fake_apply = _worker_and_tx(items, cur=cur, db=FakeDatabase(latest_row=(last_seq, event)))
        with mock.patch.dict(os.environ, {actions.SWITCH: 'on'}), \
                mock.patch('cj_memory_management.service.query_in_transaction', return_value=None), \
                mock.patch('cj_memory_management.service.apply_in_transaction', side_effect=fake_apply), \
                mock.patch('cj_message.lio_plan_memory.kept_item', side_effect=lambda command: getattr(command, 'visible', True)), \
                mock.patch('cj_message.lio_plan_memory._consent_state', return_value=consent):
            res = actions.follow_up(
                worker, N(run_id='run-fu', scope='s', conversation_id='c', generation='g', message_sequence=seq),
                text, locale, earlier,
            )
        return res, applied, recaptured

    def test_pick_pause_executes_only_chosen_digest(self):
        a = _make_item('a', 'diet.spicy', '我喜欢吃辣')
        b = _make_item('b', 'diet.taste', '我喜欢川菜')
        event = actions._encode_effect(
            action_id='lio-chat:' + '0' * 64, operation='pause', outcome='several',
            status=actions.STATUS_COMPLETED, candidates=(item_digest('a'), item_digest('b')), pending_op='pause',
        )
        cur = FakeCursor(digest_rows=[_row_from_item(a), _row_from_item(b)])
        res, applied, _ = self._follow('选第2条', event, items=[a, b], cur=cur)
        self.assertEqual((res.outcome, res.status), ('stopped', actions.STATUS_COMPLETED))
        self.assertEqual(applied, [('pause', 'b', None)])

        res_bad, applied_bad, _ = self._follow('选第9条', event, items=[a, b], cur=cur)
        self.assertEqual((res_bad.outcome, res_bad.status), ('bad_pick', actions.STATUS_COMPLETED))
        self.assertEqual(applied_bad, [])

        # Non-adjacent pick is ignored so later unrelated replies are never hijacked.
        res_late, applied_late, _ = self._follow('选第1条', event, last_seq=1, seq=5, items=[a, b], cur=cur)
        self.assertIsNone(res_late)
        self.assertEqual(applied_late, [])

    def test_undo_edit_reverts_and_refuses_stale_version(self):
        item = _make_item('h1', 'lodging.style', '我喜欢精品酒店', version=2)
        prev_bytes = json.dumps(dict(
            version='MEMORY-command.2', operation_id='op0', item_id='h1', subject='self', slot='lodging.style',
            kind='preference', text='我喜欢豪华酒店', extent='long_term', context_kind='legacy', context_id=None,
            context_version=None, source_id='s0', source_version=1, occurred_at='date unknown',
        )).encode('utf-8')
        event = actions._encode_effect(
            action_id='lio-chat:' + '1' * 64, operation='edit', outcome='changed', status=actions.STATUS_COMPLETED,
            item_sha256=item_digest('h1'), notice=('edit', 'undo', 'keep_long_term'), ref_action_id='lio-chat:' + '1' * 64,
        )
        res, applied, _ = self._follow(
            '撤销', event, items=[item], cur=FakeCursor(undo_row=('h1', 'edit', 2, 'active', prev_bytes)),
        )
        self.assertEqual((res.outcome, res.status), ('undone', actions.STATUS_COMPLETED))
        self.assertEqual(applied, [('edit', 'h1', '我喜欢豪华酒店')])

        moved = _make_item('h1', 'lodging.style', '我喜欢安静的酒店', version=3)
        res_stale, applied_stale, _ = self._follow(
            '撤销', event, items=[moved], cur=FakeCursor(undo_row=('h1', 'edit', 2, 'active', prev_bytes)),
        )
        self.assertEqual((res_stale.outcome, res_stale.status), ('stale', actions.STATUS_FAILED))
        self.assertEqual(applied_stale, [])

    def test_undo_pause_resumes_and_undo_corroboration_writes_nothing(self):
        paused = _make_item('h1', 'lodging.style', '我喜欢精品酒店', version=3, status='disabled')
        ev_pause = actions._encode_effect(
            action_id='lio-chat:' + '2' * 64, operation='pause', outcome='stopped', status=actions.STATUS_COMPLETED,
            item_sha256=item_digest('h1'), notice=('undo',), ref_action_id='lio-chat:' + '2' * 64,
        )
        res, applied, _ = self._follow(
            '撤销', ev_pause, items=[paused], cur=FakeCursor(undo_row=('h1', 'pause', 3, 'disabled', None)),
        )
        self.assertEqual((res.outcome, res.status), ('undone', actions.STATUS_COMPLETED))
        self.assertEqual(applied, [('resume', 'h1', None)])

        ev_corr = actions._encode_effect(
            action_id='lio-chat:' + '3' * 64, operation='corroborate', outcome='corroborated',
            status=actions.STATUS_COMPLETED, item_sha256=item_digest('h1'), notice=('edit', 'undo', 'keep_long_term'),
            corroborations=1,
        )
        res_corr, applied_corr, _ = self._follow('撤销', ev_corr, items=[paused])
        self.assertEqual((res_corr.outcome, res_corr.status), ('undone_corroboration', actions.STATUS_COMPLETED))
        self.assertEqual(applied_corr, [])

    def test_keep_long_term_and_prompt_edit_preserve_undo_without_writing(self):
        item = _make_item('h1', 'lodging.style', '我喜欢精品酒店')
        event = actions._encode_effect(
            action_id='lio-chat:' + '4' * 64, operation='edit', outcome='changed', status=actions.STATUS_COMPLETED,
            item_sha256=item_digest('h1'), notice=('edit', 'undo', 'keep_long_term'), ref_action_id='lio-chat:' + '4' * 64,
        )
        res_keep, applied_keep, _ = self._follow(
            '以后都这样', event, items=[item], cur=FakeCursor(digest_rows=[_row_from_item(item)]),
        )
        self.assertEqual((res_keep.outcome, res_keep.status), ('kept_long_term', actions.STATUS_COMPLETED))
        self.assertEqual(applied_keep, [])
        self.assertIn('undo', res_keep.notice)
        self.assertNotIn('keep_long_term', res_keep.notice)

        res_edit, applied_edit, _ = self._follow('改', event, items=[item])
        self.assertEqual((res_edit.outcome, res_edit.status), ('prompt_edit', actions.STATUS_COMPLETED))
        self.assertEqual(applied_edit, [])
        self.assertIn('undo', res_edit.notice)
        parsed_edit = actions.parse_effect(res_edit.effect)
        self.assertEqual(parsed_edit['ref_action_id'], 'lio-chat:' + '4' * 64)
        self.assertEqual(parsed_edit['ref_outcome'], 'changed')

    def test_non_adjacent_notice_actions_and_missing_seq_never_hijack_chat(self):
        item = _make_item('h1', 'lodging.style', '我喜欢精品酒店', version=2)
        prev_bytes = json.dumps(dict(
            version='MEMORY-command.2', operation_id='op0', item_id='h1', subject='self', slot='lodging.style',
            kind='preference', text='我喜欢豪华酒店', extent='long_term', context_kind='legacy', context_id=None,
            context_version=None, source_id='s0', source_version=1, occurred_at='date unknown',
        )).encode('utf-8')
        event = actions._encode_effect(
            action_id='lio-chat:' + '1' * 64, operation='edit', outcome='changed', status=actions.STATUS_COMPLETED,
            item_sha256=item_digest('h1'), notice=('edit', 'undo', 'keep_long_term'), ref_action_id='lio-chat:' + '1' * 64,
        )
        cur = FakeCursor(digest_rows=[_row_from_item(item)], undo_row=('h1', 'edit', 2, 'active', prev_bytes))
        for text, last_seq, seq in (
                ('撤销', 2, 51), ('修改', 2, 52), ('以后都这样', 2, 53),
                ('undo', 2, 4), ('edit', 2, 4), ('keep always', 2, 4),
                ('撤销', 2, None), ('修改', 2, None), ('以后都这样', 2, None)):
            with self.subTest(text=text, last_seq=last_seq, seq=seq):
                res, applied, recaptured = self._follow(text, event, last_seq=last_seq, seq=seq, items=[item], cur=cur)
                self.assertIsNone(res)
                self.assertEqual(applied, [])
                self.assertEqual(recaptured, [])

    def test_keep_long_term_and_prompt_edit_refuse_without_consent(self):
        item = _make_item('h1', 'lodging.style', '我喜欢精品酒店')
        event = actions._encode_effect(
            action_id='lio-chat:' + '4' * 64, operation='edit', outcome='changed', status=actions.STATUS_COMPLETED,
            item_sha256=item_digest('h1'), notice=('edit', 'undo', 'keep_long_term'), ref_action_id='lio-chat:' + '4' * 64,
        )
        for consent in (False, None):
            for text in ('以后都这样', 'keep always', '改', 'edit'):
                with self.subTest(consent=consent, text=text):
                    worker, applied, recaptured, fake_apply = _worker_and_tx(
                        [item], cur=FakeCursor(digest_rows=[_row_from_item(item)]),
                        db=FakeDatabase(latest_row=(1, event)),
                    )

                    def forbid_owned(*_args):
                        raise AssertionError('memory store must not be read without consent')

                    worker.lio_memory._owned = forbid_owned
                    with mock.patch.dict(os.environ, {actions.SWITCH: 'on'}), \
                            mock.patch('cj_memory_management.service.query_in_transaction', return_value=None), \
                            mock.patch('cj_memory_management.service.apply_in_transaction', side_effect=fake_apply), \
                            mock.patch('cj_message.lio_plan_memory.kept_item', return_value=True), \
                            mock.patch('cj_message.lio_plan_memory._consent_state', return_value=consent):
                        res = actions.follow_up(
                            worker,
                            N(run_id='run-fu', scope='s', conversation_id='c', generation='g', message_sequence=2),
                            text, 'en' if text.isascii() else 'zh', (),
                        )
                    self.assertIsNone(res)
                    self.assertEqual(applied, [])
                    self.assertEqual(recaptured, [])

    def test_corroborated_through_keep_and_prompt_edit_keeps_undo_corroboration(self):
        item = _make_item('h1', 'lodging.style', '我喜欢精品酒店')
        # Also covers legacy corroborated event without ref_outcome key.
        legacy_corr = actions.ACTION_EFFECT + json.dumps(dict(
            version=1, action_id='lio-chat:' + '5' * 64, operation='corroborate', outcome='corroborated',
            status=actions.STATUS_COMPLETED, item_sha256=item_digest('h1'), candidates=[], pending_op=None,
            corroborations=1, notice=['edit', 'undo', 'keep_long_term'], ref_action_id=None,
        ), separators=(',', ':'), sort_keys=True)
        cur = FakeCursor(digest_rows=[_row_from_item(item)])

        res_keep, applied_keep, _ = self._follow('以后都这样', legacy_corr, last_seq=1, seq=2, items=[item], cur=cur)
        self.assertEqual((res_keep.outcome, res_keep.status), ('kept_long_term', actions.STATUS_COMPLETED))
        self.assertEqual(actions.parse_effect(res_keep.effect)['ref_outcome'], 'corroborated')
        self.assertEqual(applied_keep, [])

        res_undo1, applied_undo1, _ = self._follow('撤销', res_keep.effect, last_seq=2, seq=3, items=[item], cur=cur)
        self.assertEqual((res_undo1.outcome, res_undo1.status), ('undone_corroboration', actions.STATUS_COMPLETED))
        self.assertEqual(applied_undo1, [])

        res_edit, applied_edit, _ = self._follow('改', res_keep.effect, last_seq=2, seq=3, items=[item], cur=cur)
        self.assertEqual((res_edit.outcome, res_edit.status), ('prompt_edit', actions.STATUS_COMPLETED))
        self.assertEqual(actions.parse_effect(res_edit.effect)['ref_outcome'], 'corroborated')
        self.assertEqual(applied_edit, [])

        res_undo2, applied_undo2, _ = self._follow('撤销', res_edit.effect, last_seq=3, seq=4, items=[item], cur=cur)
        self.assertEqual((res_undo2.outcome, res_undo2.status), ('undone_corroboration', actions.STATUS_COMPLETED))
        self.assertEqual(applied_undo2, [])


class DisplayAndCommandRun(unittest.TestCase):
    def test_every_reply_passes_display_answer_unchanged(self):
        samples = [(locale, text) for texts in actions.REPLIES.values() for locale, text in texts.items()]
        samples += [(locale, actions._corroborated_sentence(locale, 2)) for locale in ('zh', 'en')]
        for status in ('off', 'on'):
            with mock.patch.dict(os.environ, {'CJ_LIO_MEMORY_STATUS': status}):
                for locale, text in samples:
                    with self.subTest(status=status, locale=locale, text=text[:24]):
                        self.assertEqual(display_answer(text, locale), text)

    def test_command_run_emits_effect_and_completes_follow_up(self):
        events = []
        item = _make_item('h1', 'lodging.style', '我喜欢豪华酒店')
        worker, applied, _, fake_apply = _worker_and_tx([item])
        worker._event = lambda binding, state, kind, value='': events.append((kind, value)) or state
        binding = N(run_id='run-cmd', scope='s', message_sequence=2)
        with mock.patch.dict(os.environ, {actions.SWITCH: 'on', 'CJ_LIO_MEMORY_GUARD': 'on',
                                          'CJ_LIO_MEMORY_COMMANDS': 'on'}), \
                mock.patch('cj_memory_management.service.query_in_transaction', return_value=None), \
                mock.patch('cj_memory_management.service.apply_in_transaction', side_effect=fake_apply), \
                mock.patch('cj_message.lio_plan_memory.kept_item', side_effect=lambda command: getattr(command, 'visible', True)), \
                mock.patch('cj_message.lio_plan_memory._consent_state', return_value=True), \
                mock.patch.object(command_run, '_records', lambda w, b, s, listed: events.append(('records', listed)) or s):
            command_run.respond(worker, binding, 'state', '把我的住宿偏好改成我喜欢精品酒店', 'zh')
        self.assertEqual(applied, [('edit', 'h1', '我喜欢精品酒店')])
        self.assertEqual([k for k, _ in events], ['text_delta', 'effect_committed', 'records', 'completed'])
        parsed = actions.parse_effect(events[1][1])
        self.assertEqual((parsed['outcome'], parsed['status']), ('changed', actions.STATUS_COMPLETED))
        self.assertEqual(parsed['notice'], ['edit', 'undo', 'keep_long_term'])
        self.assertEqual(events[2], ('records', False))


if __name__ == '__main__':
    unittest.main()
