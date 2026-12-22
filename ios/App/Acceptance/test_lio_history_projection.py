import unittest

from lio_history_projection import HistoryProjection, project_archive_detail, project_archive_index


def row(index, count, *, answer='A', failure=None, complete=True, earlier=False):
    nodes = [dict(identifier='lio.question', depth=1, label='', value='Repeated question', enabled=True,
                  progress_indicator=False),
             dict(identifier=f'lio.position.{index}.loaded.{count}.earlier.{int(earlier)}', depth=1,
                  label='Lio', value='', enabled=True, progress_indicator=False)]
    if failure is not None:
        nodes += [dict(identifier='lio.failure', depth=1, label=failure, value='', enabled=True,
                       progress_indicator=False)]
    else:
        nodes += [dict(identifier='lio.answer', depth=1, label=answer,
                       value='Reply complete' if complete else 'Replying…', enabled=True, progress_indicator=False)]
    return nodes


class CompleteHistoryProjectionTests(unittest.TestCase):
    def test_repeated_text_stays_in_actual_ui_ordinal_order_across_views(self):
        projection = HistoryProjection()
        self.assertFalse(projection.ingest(row(1, 2))['body_complete'])
        view = projection.ingest(row(0, 2))
        self.assertTrue(view['body_complete'])
        self.assertEqual(view['transcript'], [dict(question='Repeated question', answer='A', visible_failure=False)] * 2)

    def test_historical_failure_has_no_invented_body_and_is_not_a_new_load_error(self):
        projection = HistoryProjection()
        projection.ingest(row(0, 2))
        view = projection.ingest(row(1, 2, failure='I couldn’t complete this request.'))
        self.assertTrue(view['body_complete'])
        self.assertEqual(view['errors'], [])
        self.assertIsNone(view['transcript'][1]['answer'])
        self.assertIs(view['transcript'][1]['visible_failure'], True)

    def test_more_pages_and_incomplete_body_never_complete_the_census(self):
        self.assertFalse(HistoryProjection().ingest(row(0, 1, earlier=True))['body_complete'])
        self.assertFalse(HistoryProjection().ingest(row(0, 1, complete=False))['body_complete'])

    def test_page_prepend_resets_old_ordinals_instead_of_mixing_different_positions(self):
        projection = HistoryProjection()
        projection.ingest(row(0, 1, earlier=True))
        view = projection.ingest(row(1, 2))
        self.assertFalse(view['body_complete'])
        self.assertEqual(view['observed_indices'], [1])

    def test_read_retry_remains_a_global_failure(self):
        nodes = row(0, 1) + [dict(identifier='lio.read.retry', depth=0, label='Try reading again', value='',
                                 enabled=True, progress_indicator=False)]
        view = HistoryProjection().ingest(nodes)
        self.assertFalse(view['body_complete'])
        self.assertEqual(view['errors'], ['Try reading again'])

    def test_clipped_question_and_multiple_bylines_are_not_guessed_from_repeated_text(self):
        projection = HistoryProjection()
        self.assertFalse(projection.ingest(row(0, 1)[1:])['body_complete'])
        ambiguous = row(0, 2) + row(1, 2)[1:]
        self.assertEqual(projection.ingest(ambiguous)['observed_indices'], [])

    def test_loading_marker_and_changed_completed_row_are_not_silently_accepted(self):
        nodes = row(0, 1)
        nodes[1]['identifier'] = 'lio.position.0.loaded.1.earlier.2'
        self.assertFalse(HistoryProjection().ingest(nodes)['body_complete'])
        projection = HistoryProjection()
        projection.ingest(row(0, 1))
        from lio_basic_ui_projection import EvidenceUnknown
        with self.assertRaises(EvidenceUnknown): projection.ingest(row(0, 1, answer='Changed'))

    def test_same_count_pending_answer_cannot_reuse_a_previous_completed_row(self):
        from lio_basic_ui_projection import EvidenceUnknown
        projection = HistoryProjection()
        self.assertTrue(projection.ingest(row(0, 1))['body_complete'])
        changed = row(0, 1, answer='Partial', complete=False)
        changed[0]['value'] = 'Different current question'
        with self.assertRaises(EvidenceUnknown): projection.ingest(changed)

    def test_pending_rendering_of_the_same_question_invalidates_cached_completion(self):
        projection = HistoryProjection()
        projection.ingest(row(0, 1))
        view = projection.ingest(row(0, 1, answer='Partial', complete=False))
        self.assertFalse(view['body_complete'])
        self.assertEqual(view['observed_indices'], [])

    def test_opening_is_not_positive_proof_of_an_empty_conversation(self):
        opening = dict(identifier='lio.opening', label='Hello', value='', depth=0, enabled=True, progress_indicator=False)
        example = dict(opening, identifier='lio.example.0', label='Weather')
        legacy = [node for node in row(0, 1) if not node['identifier'].startswith('lio.position.')]
        for nodes in ([opening], [opening] + legacy, [example] + legacy):
            with self.subTest(identifiers=[node['identifier'] for node in nodes]):
                self.assertFalse(HistoryProjection().ingest(nodes)['body_complete'])
        self.assertTrue(HistoryProjection().ingest([example])['body_complete'])
        # #3432: with the shortcut row hidden, the chat home container itself is the positive proof.
        chat_home = dict(opening, identifier='lio.chat-home', label='')
        read_failure = dict(opening, identifier='lio.read.failure', label='Couldn’t read this chat')
        self.assertTrue(HistoryProjection().ingest([chat_home])['body_complete'])
        self.assertFalse(HistoryProjection().ingest([chat_home] + legacy)['body_complete'])
        self.assertFalse(HistoryProjection().ingest([chat_home, read_failure])['body_complete'])


class SettingsArchiveProjectionTests(unittest.TestCase):
    def btn(self, label, *, identifier=''):
        return dict(identifier=identifier, label=label, value='', type=9, enabled=True, progress_indicator=False)

    def txt(self, label, *, identifier=''):
        return dict(identifier=identifier, label=label, value='', type=48, enabled=True, progress_indicator=False)

    def test_empty_archive_requires_positive_empty_marker_and_read_only_controls(self):
        empty = [self.txt('Past chats'), self.txt('No past chats found on this device.', identifier='lio.archive.empty')]
        view = project_archive_index(empty)
        self.assertTrue(view['body_complete'])
        self.assertTrue(view['empty'])
        self.assertTrue(view['read_only'])
        self.assertEqual(view['rows'], [])

        # Missing positive marker or exposing composer fails closed.
        self.assertFalse(project_archive_index([self.txt('Past chats')])['body_complete'])
        self.assertFalse(project_archive_index(empty + [self.txt('', identifier='lio.composer')])['body_complete'])

    def test_nonempty_archive_collects_identifierless_rows_and_ignores_chrome_and_drafts(self):
        nodes = [
            self.btn('Settings'),
            self.txt('Unsent drafts on this device'),
            self.txt('Unsent draft text'),
            self.btn('Check the original chat'),
            self.btn('A past question'),
            self.txt('Only chats available to this account on this device are listed.', identifier='lio.archive.notice'),
        ]
        view = project_archive_index(nodes)
        self.assertTrue(view['body_complete'])
        self.assertFalse(view['empty'])
        self.assertTrue(view['read_only'])
        self.assertEqual([r['label'] for r in view['rows']], ['Check the original chat', 'A past question'])

        # Drafts-only archive still shows lio.archive.notice with zero entry rows.
        drafts_only = [self.txt('Unsent draft text'), self.txt('Notice', identifier='lio.archive.notice')]
        self.assertTrue(project_archive_index(drafts_only)['body_complete'])
        self.assertEqual(project_archive_index(drafts_only)['rows'], [])

        # List error fails closed.
        err = nodes + [self.txt('暂时打不开旧对话列表。')]
        self.assertFalse(project_archive_index(err)['body_complete'])
        self.assertEqual(project_archive_index(err)['errors'], ['暂时打不开旧对话列表。'])

    def test_archive_detail_projects_bilingual_read_only_turns_states_and_pagination(self):
        banner = self.txt('只读 · 仅显示文字消息')
        nodes = [
            banner,
            self.txt('你'),
            self.txt('第一问'),
            self.txt('Lio'),
            self.txt('第一答'),
            self.txt('你'),
            self.txt('第二问'),
            self.txt('Lio'),
            self.txt('没有文字回复。'),
            self.txt('你'),
            self.txt('第三问'),
            self.txt('Lio'),
            self.txt('这段文字无法显示。'),
            self.txt('未能取得回复。'),
        ]
        view = project_archive_detail(nodes)
        self.assertTrue(view['body_complete'])
        self.assertTrue(view['read_only'])
        self.assertEqual(view['transcript'], [
            dict(question='第一问', answer='第一答', visible_failure=False),
            dict(question='第二问', answer='', visible_failure=False),
            dict(question='第三问', answer=None, visible_failure=True, failure_label='未能取得回复。'),
        ])

        # Earlier messages button without identifier keeps body_complete False.
        paged = project_archive_detail(nodes + [self.btn('Earlier messages')])
        self.assertTrue(paged['earlier_available'])
        self.assertFalse(paged['body_complete'])

        # Incomplete reply or lio.composer or failure blocks completion.
        incomplete = [banner, self.txt('You'), self.txt('Q'), self.txt('Lio'), self.txt('Partial'), self.txt('Reply incomplete.')]
        self.assertFalse(project_archive_detail(incomplete)['body_complete'])
        self.assertFalse(project_archive_detail(nodes + [self.txt('', identifier='lio.composer')])['body_complete'])
        failed = project_archive_detail([banner, self.txt('Couldn’t load these messages.', identifier='lio.archive.failure')])
        self.assertFalse(failed['body_complete'])
        self.assertEqual(failed['errors'], ['Couldn’t load these messages.'])

        # Empty detail.
        empty = project_archive_detail([self.txt('Read only · Text messages only'), self.txt('No messages in this chat.')])
        self.assertTrue(empty['body_complete'])
        self.assertEqual(empty['transcript'], [])

    def test_archive_rejects_disallowed_controls_and_empty_row_conflicts(self):
        empty_index = [self.txt('Past chats'), self.txt('No past chats found on this device.', identifier='lio.archive.empty')]
        conflict = empty_index + [self.btn('Unexpected row')]
        conflict_view = project_archive_index(conflict)
        self.assertFalse(conflict_view['empty'])
        self.assertFalse(conflict_view['body_complete'])

        valid_index = [self.btn('Past A'), self.txt('Notice', identifier='lio.archive.notice')]
        valid_detail = [self.txt('Read only · Text messages only'), self.txt('You'), self.txt('Q'), self.txt('Lio'), self.txt('A')]
        for control in ('lio.composer', 'lio.send', 'lio.resend', 'lio.voice', 'lio.chat.new', 'lio.chat.resume', 'lio.earlier'):
            with self.subTest(control=control):
                idx_view = project_archive_index(valid_index + [self.btn('X', identifier=control)])
                self.assertFalse(idx_view['read_only'])
                self.assertFalse(idx_view['body_complete'])
                det_view = project_archive_detail(valid_detail + [self.btn('X', identifier=control)])
                self.assertFalse(det_view['read_only'])
                self.assertFalse(det_view['body_complete'])

    def test_archive_detail_fails_closed_on_multinode_status_withheld_and_unparsed_text(self):
        banner = self.txt('Read only · Text messages only')
        zh_banner = self.txt('只读 · 仅显示文字消息')
        cases = [
            ('multi_node_reply', [banner, self.txt('You'), self.txt('Q'), self.txt('Lio'), self.txt('Part 1'), self.txt('Part 2')]),
            ('status_with_extra_en', [banner, self.txt('You'), self.txt('Q'), self.txt('Lio'), self.txt('No text reply.'), self.txt('extra')]),
            ('status_with_extra_zh', [zh_banner, self.txt('你'), self.txt('问'), self.txt('Lio'), self.txt('没有文字回复。'), self.txt('额外')]),
            ('unavailable_with_extra', [banner, self.txt('You'), self.txt('Q'), self.txt('Lio'), self.txt('Reply unavailable.'), self.txt('extra')]),
            ('withheld_answer_en', [banner, self.txt('You'), self.txt('Q'), self.txt('Lio'), self.txt('Text unavailable.')]),
            ('withheld_answer_zh', [zh_banner, self.txt('你'), self.txt('问'), self.txt('Lio'), self.txt('这段文字无法显示。')]),
            ('withheld_question_en', [banner, self.txt('You'), self.txt('Text unavailable.'), self.txt('Lio'), self.txt('A')]),
            ('withheld_question_unavailable', [zh_banner, self.txt('你'), self.txt('这段文字无法显示。'), self.txt('Lio'), self.txt('未能取得回复。')]),
            ('stray_prefix_text', [banner, self.txt('Unexpected status'), self.txt('You'), self.txt('Q'), self.txt('Lio'), self.txt('A')]),
        ]
        for name, nodes in cases:
            with self.subTest(name=name):
                view = project_archive_detail(nodes)
                self.assertFalse(view['body_complete'])

        # Partial answer + Reply unavailable. remains a valid visible failure.
        partial_fail = project_archive_detail([
            banner, self.txt('You'), self.txt('Q'), self.txt('Lio'), self.txt('Partial'), self.txt('Reply unavailable.'),
        ])
        self.assertTrue(partial_fail['body_complete'])
        self.assertEqual(partial_fail['transcript'], [
            dict(question='Q', answer=None, visible_failure=True, failure_label='Reply unavailable.'),
        ])

        # Nodes missing 'type' do not default into staticText or button simultaneously.
        typeless = [
            banner,
            dict(identifier='', label='Earlier messages', value='', enabled=True, progress_indicator=False),
            self.txt('You'), self.txt('Q'), self.txt('Lio'),
            dict(identifier='', label='Typeless', value='', enabled=True, progress_indicator=False),
        ]
        typeless_view = project_archive_detail(typeless)
        self.assertFalse(typeless_view['earlier_available'])
        self.assertFalse(typeless_view['body_complete'])


if __name__ == '__main__': unittest.main()
