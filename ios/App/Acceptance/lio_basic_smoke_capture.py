"""Ordinary Home capture primitives for C's two-phase basic smoke handoff.

Single continuous conversation + Settings read-only archive protocol (#3400/#3430):
no new-chat entry exists and past chats are read-only inside Settings.
No provider/SDK calls, native IDs or permissions are manufactured here. Every
action uses the separately installed App's native UI. A missing ACK is UNKNOWN.
"""
import hashlib
from pathlib import Path
import plistlib
import subprocess
import time

from lio_basic_ui_projection import EvidenceUnknown, project
from lio_history_projection import project_archive_detail, project_archive_index


def artifact(path):
    path = Path(path)
    return dict(path=str(path), sha256=hashlib.sha256(path.read_bytes()).hexdigest())


def verify_installation(simulator, manifest):
    """Compare the installed binary and Info values with the actual build record."""
    bundle = manifest['bundle_identifier']
    if bundle != 'space.go2china.app' or manifest['app']['protocol'] != 'LIO-message.2':
        raise EvidenceUnknown('This cohort requires the ordinary Beta v2 App')
    path = Path(subprocess.check_output(['xcrun', 'simctl', 'get_app_container', simulator, bundle, 'app'],
                                        text=True, stderr=subprocess.DEVNULL).strip())
    info = plistlib.loads((path / 'Info.plist').read_bytes())
    if (info['CFBundleIdentifier'] != bundle or str(info['CFBundleVersion']) != manifest['bundle_version']
            or info['CFBundleExecutable'] != manifest['executable_name']
            or hashlib.sha256((path / info['CFBundleExecutable']).read_bytes()).hexdigest()
                != manifest['executable_sha256']):
        raise EvidenceUnknown('Installed App differs from the qualified artifact')
    return artifact(path / info['CFBundleExecutable'])


class Capture:
    def __init__(self, native, *, run_id, locale):
        self.native, self.run_id, self.locale = native, run_id, locale
        self.originals = []
        self.owned_drafts = {''}

    def action(self, kind, **fields):
        return self.native.command(kind, **fields)

    def raw(self):
        stem = f'{self.native.sequence:05d}'
        result = self.native.command('snapshot')
        self.originals += [artifact(self.native.commands / (stem + '.response.json')),
                           artifact(self.native.commands / result['screenshot'])]
        return result

    def ready(self, *, timeout=90):
        deadline = time.monotonic() + timeout
        while True:
            raw = self.raw()
            view = project(raw['nodes'])
            if view['errors'] or view['body_complete']:
                return raw, view
            if time.monotonic() >= deadline:
                view['spinner_past_deadline'] = True
                return raw, view
            time.sleep(.2)

    def draft(self, expected):
        raw, view = self.ready()
        if view['errors'] or not view['body_complete']:
            raise EvidenceUnknown('The actual conversation is not ready for preparation')
        if view['draft'] == expected:
            return raw, view
        if view['draft'] not in self.owned_drafts:
            raise EvidenceUnknown('Preserve the unrelated existing draft; do not replace it')
        if view['draft']:
            self.action('select_all')
        self.action('type', identifier='lio.composer', text=expected)
        self.owned_drafts.add(expected)
        raw, view = self.ready()
        if view['draft'] != expected:
            raise EvidenceUnknown('The exact prepared draft was not observed')
        return raw, view

    def verify_empty_chat(self):
        raw, view = self.ready()
        has_empty_proof = any(
            node['identifier'] == 'lio.chat-home' or node['identifier'].startswith('lio.example.')
            for node in raw.get('nodes', [])
        )
        if view['transcript'] or view['errors'] or not view['body_complete'] or not has_empty_proof:
            raise EvidenceUnknown('Single continuous conversation is not empty')
        return raw, view

    def _wait_archive_index(self, *, timeout=20):
        deadline = time.monotonic() + timeout
        while True:
            raw = self.raw()
            view = project_archive_index(raw['nodes'])
            if not view['read_only']:
                raise EvidenceUnknown('Settings archive exposed writable chat controls')
            if view['errors']:
                raise EvidenceUnknown('The Settings read-only archive list is unavailable')
            if view['body_complete']:
                return raw, view
            if time.monotonic() >= deadline:
                raise EvidenceUnknown('The complete Settings read-only archive list is unavailable')
            time.sleep(.2)

    def open_archive(self, *, timeout=20):
        self.action('tap', identifier='lio.chat.settings')
        self.action('tap', identifier='lio.archive')
        return self._wait_archive_index(timeout=timeout)

    def read_archive_detail(self, *, timeout=20):
        deadline = time.monotonic() + timeout
        while True:
            raw = self.raw()
            view = project_archive_detail(raw['nodes'])
            if not view['read_only']:
                raise EvidenceUnknown('Read-only archive detail exposed writable chat controls')
            if view['errors']:
                return raw, view
            if view['earlier_available']:
                if time.monotonic() >= deadline:
                    raise EvidenceUnknown('Timed out loading earlier messages in read-only archive')
                self.action('tap_archive_earlier')
                continue
            if view['body_complete']:
                return raw, view
            if time.monotonic() >= deadline:
                raise EvidenceUnknown('Timed out reading read-only archive detail')
            time.sleep(.2)

    def leave_archive(self, *, depth=2):
        for _ in range(depth):
            self.action('nav_back')
        return self.ready()

    def archive(self, expected_count=None):
        _, index_view = self.open_archive()
        rows = index_view['rows']
        if expected_count is not None and len(rows) != expected_count:
            raise EvidenceUnknown('The complete Settings read-only archive census was not observed')
        opened = []
        for index, row in enumerate(rows):
            if index:
                _, current = self._wait_archive_index()
                if current['rows'] != rows:
                    raise EvidenceUnknown('Actual archive order changed between selections')
            self.action('tap_archive_row', index=index, label=row['label'])
            _, detail = self.read_archive_detail()
            opened.append(dict(
                row_key=row['row_key'],
                label=row['label'],
                read_only=detail['read_only'],
                transcript=detail['transcript'],
                errors=detail['errors'],
                body_complete=detail['body_complete'],
            ))
            self.action('nav_back')
            if detail['errors'] or not detail['body_complete']:
                break
        self.leave_archive(depth=2)
        return dict(mode='settings_archive_read_only', empty=index_view['empty'], rows=rows, opened=opened, read_only=True)

    def history(self, expected_count=None):
        return self.archive(expected_count)

    def verify_active_transcript(self, target):
        raw, view = self.ready()
        if view['transcript'] == target and view['body_complete'] and not view['errors']:
            return raw, view
        raise EvidenceUnknown('Single continuous conversation does not match target; read-only archive cannot switch active chats')

    def send_once(self, expected, *, timeout=90):
        _, before = self.ready()
        if before['draft'] != expected or before['errors'] or not before['body_complete']:
            raise EvidenceUnknown('Prepared input changed before its single send')
        tap = self.action('tap', identifier='lio.send')
        start = tap['started_uptime']
        first_body = None
        deadline = time.monotonic() + timeout
        while True:
            raw = self.raw()
            try:
                view = project(raw['nodes'])
            except EvidenceUnknown:
                # A transient/virtualized partial snapshot is not a completed reply.
                if time.monotonic() >= deadline:
                    raise
                time.sleep(.2)
                continue
            new_turn = (len(view['transcript']) == len(before['transcript']) + 1
                        and view['transcript'][-1]['question'] == expected)
            if new_turn and view['transcript'][-1]['answer']:
                if first_body is None:
                    first_body = (raw['finished_uptime'] - start) * 1000
            if view['errors'] or (new_turn and view['body_complete']):
                timing = dict(clock='actual_App_monotonic', first_progress_ms=None,
                              progress_status='NOT_OBSERVED', native_progress_ref=None,
                              first_body_ms=first_body, complete_ms=(raw['finished_uptime'] - start) * 1000)
                return raw, view, timing
            if time.monotonic() >= deadline:
                view['spinner_past_deadline'] = True
                return raw, view, None
            time.sleep(.2)
