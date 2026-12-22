import unittest

from lio_basic_ui_projection import EvidenceUnknown, chat_controls_ready, project


def node(identifier, text='', *, value='', enabled=True, depth=1, progress=False):
    return dict(identifier=identifier, label=text, value=value, enabled=enabled, depth=depth,
                progress_indicator=progress)


class ActualAXProjectionTests(unittest.TestCase):
    def test_exact_unicode_and_repeated_turns_are_not_normalized_or_collapsed(self):
        nodes = [node('lio.menu'), node('lio.composer', value='  草稿\n ')]
        for _ in range(2):
            nodes += [node('lio.question', value='  北京\n '), node('lio.answer', '回答  \n', value='Reply complete')]
        result = project(nodes)
        self.assertEqual(result['transcript'], [dict(question='  北京\n ', answer='回答  \n')] * 2)
        self.assertEqual(result['draft'], '  草稿\n ')
        self.assertTrue(result['body_complete'])

    def test_parent_and_child_are_one_semantic_element(self):
        result = project([node('lio.menu'), node('lio.question', value='Q'),
                          node('lio.question', value='Q', depth=2), node('lio.answer', 'A')])
        self.assertEqual(result['transcript'], [dict(question='Q', answer='A')])

    def test_visible_failure_and_original_unanswered_question_remain(self):
        result = project([node('lio.menu'), node('lio.question', value='Q'),
                          node('lio.failure', 'Request unavailable')])
        self.assertEqual(result['transcript'], [dict(question='Q', answer='')])
        self.assertEqual(result['errors'], ['Request unavailable'])
        self.assertFalse(result['body_complete'])

    def test_partial_hierarchy_is_unknown_instead_of_inventing_a_question(self):
        with self.assertRaises(EvidenceUnknown):
            project([node('lio.menu'), node('lio.answer', 'Only a virtualized answer')])

    def test_native_pending_control_and_missing_composer_do_not_claim_completion(self):
        self.assertFalse(project([node('lio.menu', enabled=False)])['body_complete'])
        self.assertFalse(project([node('lio.menu', value='Busy'), node('lio.composer')])['body_complete'])
        self.assertFalse(project([node('lio.menu')])['body_complete'])

    def test_initial_native_spinner_cannot_be_mistaken_for_a_complete_empty_chat(self):
        result = project([node('lio.menu'), node('lio.composer'), node('', progress=True)])
        self.assertFalse(result['body_complete'])

    def test_reply_status_is_separate_from_exact_rendered_body(self):
        base = [node('lio.menu'), node('lio.composer'), node('lio.question', value='Q')]
        final = project(base + [node('lio.answer', '  正文\n ', value='回复已完成')])
        self.assertEqual(final['transcript'], [dict(question='Q', answer='  正文\n ')])
        self.assertTrue(final['body_complete'])
        for state in ['', 'Replying…', '正在回复…']:
            self.assertFalse(project(base + [node('lio.answer', 'Partial', value=state)])['body_complete'])

    def test_read_unavailable_retry_is_a_failure_not_a_loaded_empty_conversation(self):
        for label in ['Try reading again', '再次查看']:
            result = project([node('lio.menu'), node('lio.composer'),
                              node('lio.read.retry', label)])
            self.assertFalse(result['body_complete'])
            self.assertIn(label, result['errors'])

    def test_settings_does_not_prove_that_a_draft_is_sendable(self):
        base = [node('lio.chat.settings'), node('lio.composer', value='Draft'), node('lio.opening', 'Hello')]
        self.assertFalse(project(base)['body_complete'])
        self.assertFalse(project(base + [node('lio.send', enabled=False)])['body_complete'])
        self.assertTrue(project(base + [node('lio.send')])['body_complete'])

    def test_empty_settings_home_requires_usable_input_and_no_recovery(self):
        base = [node('lio.chat.settings'), node('lio.composer', value='Ask Lio…'),
                node('lio.voice'), node('lio.opening', 'Hello')]
        self.assertTrue(project(base)['body_complete'])
        for blocker in ['lio.chat.recovery', 'lio.chat.unconfirmed-draft', 'lio.progress',
                        'lio.session.progress', 'lio.consent.ai-off']:
            self.assertFalse(project(base + [node(blocker)])['body_complete'])
        self.assertFalse(project(base[:1] + [node('lio.composer', enabled=False)] + base[2:])['body_complete'])

    def test_a_pending_memory_choice_or_busy_settings_is_not_ready(self):
        # A pending memory choice can show only its waiting line, with no spinner, while the input stays enabled.
        turn = [node('lio.question', value='Q'), node('lio.answer', 'A', value='Reply complete')]
        empty = [node('lio.chat.settings'), node('lio.composer', value='Ask Lio…'), node('lio.voice')] + turn
        draft = [node('lio.chat.settings'), node('lio.composer', value='Draft'), node('lio.send')] + turn
        for base in [empty, draft]:
            self.assertTrue(project(base)['body_complete'])
            self.assertTrue(chat_controls_ready(base))
            waiting = base + [node('lio.memory.waiting', 'Waiting to save your choice…')]
            self.assertFalse(project(waiting)['body_complete'])
            self.assertFalse(chat_controls_ready(waiting))
            self.assertEqual(project(waiting)['errors'], [])
            for value in ['Busy', '处理中']:
                busy = [node('lio.chat.settings', value=value)] + base[1:]
                self.assertFalse(project(busy)['body_complete'])
                self.assertFalse(chat_controls_ready(busy))

    def test_a_loaded_empty_chat_needs_its_actual_first_screen_content(self):
        base = [node('lio.menu'), node('lio.composer')]
        self.assertFalse(project(base)['body_complete'])
        self.assertTrue(project(base + [node('lio.example.0', 'Weather')])['body_complete'])

    def test_redesigned_chat_home_container_proves_empty_chat_without_shortcut_pills(self):
        base = [node('lio.chat.settings'), node('lio.composer', value='Ask Lio…'), node('lio.voice')]
        self.assertFalse(project(base)['body_complete'])
        home = base + [node('lio.chat-home')]
        self.assertTrue(project(home)['body_complete'])
        self.assertFalse(project(home + [node('lio.archive.failure', 'Couldn’t load these messages.')])['body_complete'])


if __name__ == '__main__':
    unittest.main()
