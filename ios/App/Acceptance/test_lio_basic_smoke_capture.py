import unittest
from types import SimpleNamespace

from lio_basic_smoke_capture import Capture
from lio_basic_ui_projection import EvidenceUnknown


def node(identifier='', label='', *, value='', elem_type=48, enabled=True, progress=False):
    return dict(
        identifier=identifier,
        label=label,
        value=value,
        type=elem_type,
        enabled=enabled,
        depth=1,
        progress_indicator=progress,
    )


class FakeNative:
    def __init__(self, snapshots):
        self.commands = []
        self.snapshots = iter(snapshots)
        self.sequence = 0

    def command(self, kind, **fields):
        self.commands.append((kind, fields))
        if kind == 'snapshot':
            self.sequence += 1
            return next(self.snapshots)
        return dict(ok=True, kind=kind)


class SingleConversationAndArchiveCaptureTests(unittest.TestCase):
    def make_capture(self, snapshots):
        native = FakeNative(snapshots)
        capture = Capture(native, run_id='synthetic-run', locale='zh')
        # Avoid touching disk artifacts in pure unit tests.
        capture.raw = lambda: native.command('snapshot')
        return capture, native

    def empty_home_snapshot(self):
        return dict(nodes=[
            node('lio.chat.settings', elem_type=9),
            node('lio.composer', value='问 Lio…'),
            node('lio.voice', elem_type=9),
            node('lio.chat-home'),
        ])

    def test_verify_empty_chat_accepts_redesigned_home_and_rejects_turns(self):
        capture, _ = self.make_capture([self.empty_home_snapshot()])
        _, view = capture.verify_empty_chat()
        self.assertTrue(view['body_complete'])
        self.assertEqual(view['transcript'], [])

        non_empty = dict(nodes=[
            node('lio.chat.settings', elem_type=9),
            node('lio.composer', value=''),
            node('lio.voice', elem_type=9),
            node('lio.question', value='你好'),
            node('lio.answer', '你好！', value='回复已完成'),
        ])
        capture2, _ = self.make_capture([non_empty])
        with self.assertRaises(EvidenceUnknown):
            capture2.verify_empty_chat()

        opening_only = dict(nodes=[
            node('lio.chat.settings', elem_type=9),
            node('lio.composer', value='问 Lio…'),
            node('lio.voice', elem_type=9),
            node('lio.opening', 'Hello'),
        ])
        capture3, _ = self.make_capture([opening_only])
        with self.assertRaises(EvidenceUnknown):
            capture3.verify_empty_chat()

    def test_empty_archive_opens_settings_archive_and_returns_to_active_chat(self):
        archive_empty = dict(nodes=[
            node(label='旧对话'),
            node('lio.archive.empty', '本机没有找到其他对话。'),
        ])
        capture, native = self.make_capture([archive_empty, self.empty_home_snapshot()])
        result = capture.archive(0)
        self.assertEqual(result['mode'], 'settings_archive_read_only')
        self.assertTrue(result['empty'])
        self.assertEqual(result['rows'], [])
        self.assertEqual(
            native.commands,
            [
                ('tap', dict(identifier='lio.chat.settings')),
                ('tap', dict(identifier='lio.archive')),
                ('snapshot', {}),
                ('nav_back', {}),
                ('nav_back', {}),
                ('snapshot', {}),
            ],
        )

    def test_nonempty_archive_opens_rows_paginates_earlier_and_never_uses_legacy_menu(self):
        index_snap = dict(nodes=[
            node(label='Past A', elem_type=9),
            node('lio.archive.notice', 'Only chats available...'),
        ])
        detail_page1 = dict(nodes=[
            node(label='Read only · Text messages only'),
            node(label='Earlier messages', elem_type=9),
            node(label='You'),
            node(label='Q2'),
            node(label='Lio'),
            node(label='A2'),
        ])
        detail_page2 = dict(nodes=[
            node(label='Read only · Text messages only'),
            node(label='You'),
            node(label='Q1'),
            node(label='Lio'),
            node(label='A1'),
            node(label='You'),
            node(label='Q2'),
            node(label='Lio'),
            node(label='A2'),
        ])
        active_chat = dict(nodes=[
            node('lio.chat.settings', elem_type=9),
            node('lio.composer', value=''),
            node('lio.voice', elem_type=9),
            node('lio.question', value='Active Q'),
            node('lio.answer', 'Active A', value='Reply complete'),
        ])
        capture, native = self.make_capture([index_snap, detail_page1, detail_page2, active_chat])
        result = capture.archive(1)
        self.assertEqual(len(result['opened']), 1)
        self.assertEqual(result['opened'][0]['transcript'], [
            dict(question='Q1', answer='A1', visible_failure=False),
            dict(question='Q2', answer='A2', visible_failure=False),
        ])
        self.assertEqual(
            [cmd[0] for cmd in native.commands],
            ['tap', 'tap', 'snapshot', 'tap_archive_row', 'snapshot', 'tap_archive_earlier', 'snapshot', 'nav_back', 'nav_back', 'nav_back', 'snapshot'],
        )
        for _, fields in native.commands:
            self.assertNotIn(fields.get('identifier'), ('lio.menu', 'lio.chat.new', 'lio.chat.history', 'lio.chat.history.row'))

    def test_archive_rejects_writable_composer_or_row_order_change(self):
        writable_index = dict(nodes=[
            node('lio.archive.notice', 'Notice'),
            node('lio.composer', value=''),
        ])
        capture, _ = self.make_capture([writable_index])
        with self.assertRaises(EvidenceUnknown):
            capture.open_archive()

        index1 = dict(nodes=[
            node(label='Row 1', elem_type=9),
            node(label='Row 2', elem_type=9),
            node('lio.archive.notice', 'Notice'),
        ])
        detail1 = dict(nodes=[
            node(label='Read only · Text messages only'),
            node(label='No messages in this chat.'),
        ])
        index2_changed = dict(nodes=[
            node(label='Row 2', elem_type=9),
            node(label='Row 1', elem_type=9),
            node('lio.archive.notice', 'Notice'),
        ])
        capture2, _ = self.make_capture([index1, detail1, index2_changed])
        with self.assertRaises(EvidenceUnknown):
            capture2.archive(2)

        # Transient spinner after nav_back polls until index settles, then opens row 2.
        index_loading = dict(nodes=[node(progress=True)])
        detail2 = dict(nodes=[
            node(label='Read only · Text messages only'),
            node(label='You'),
            node(label='Q'),
            node(label='Lio'),
            node(label='A'),
        ])
        capture3, _ = self.make_capture([index1, detail1, index_loading, index1, detail2, self.empty_home_snapshot()])
        polled = capture3.archive(2)
        self.assertEqual(len(polled['opened']), 2)
        self.assertEqual(polled['opened'][1]['transcript'], [dict(question='Q', answer='A', visible_failure=False)])

        # Writable control appearing after nav_back reports the writable-control reason, not order change.
        index2_writable = dict(nodes=[
            node(label='Row 1', elem_type=9),
            node(label='Row 2', elem_type=9),
            node('lio.archive.notice', 'Notice'),
            node('lio.composer', value=''),
        ])
        capture4, _ = self.make_capture([index1, detail1, index2_writable])
        with self.assertRaisesRegex(EvidenceUnknown, 'writable chat controls'):
            capture4.archive(2)

    def test_verify_active_transcript_fails_closed_without_switching(self):
        active = dict(nodes=[
            node('lio.chat.settings', elem_type=9),
            node('lio.composer', value=''),
            node('lio.voice', elem_type=9),
            node('lio.question', value='Q'),
            node('lio.answer', 'A', value='Reply complete'),
        ])
        capture, native = self.make_capture([active, active])
        _, view = capture.verify_active_transcript([dict(question='Q', answer='A')])
        self.assertTrue(view['body_complete'])
        with self.assertRaises(EvidenceUnknown):
            capture.verify_active_transcript([dict(question='Other', answer='A')])
        self.assertEqual([cmd[0] for cmd in native.commands], ['snapshot', 'snapshot'])


if __name__ == '__main__':
    unittest.main()
