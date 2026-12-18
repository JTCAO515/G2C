"""ME-AVATAR.1 (#3378): the strict body, the closed list and the off-by-default switch."""
import json
import os
import re
import unittest
from pathlib import Path
from unittest.mock import patch

from cj_api import me_profile as profile


def body(value='koi', **extra):
    return json.dumps(dict(version='ME-AVATAR.1', avatar_id=value, **extra)).encode()


class Request(unittest.TestCase):
    def test_each_preset_and_null_are_accepted(self):
        for value in ('panda', 'monkey', 'koi', 'crane', 'lantern', 'xiaolongbao', 'train', 'teapot',
                      'dragon', 'rabbit', 'cat', 'yak', 'tiger', 'deer', 'camel', 'swallow', None):
            with self.subTest(value=value):
                self.assertEqual(profile.parse_avatar_request(body(value)), value)

    def test_everything_else_is_refused(self):
        for raw in (b'', b'null', b'[]', b'{}', b'not json', b'\xff', body(''), body('Panda'), body(' koi'), body('phoenix'),
                    body('https://example.invalid/me.png'), body(3), body(['koi']), body(scope='local:someone'),
                    b'{"version":"ME-AVATAR.1"}', b'{"avatar_id":"koi"}',
                    b'{"version":"ME-AVATAR.1","avatar_id":"koi","avatar_id":"monkey"}',
                    body().replace(b'ME-AVATAR.1', b'ME-AVATAR.2')):
            with self.subTest(raw=raw[:80]), self.assertRaises(profile.Invalid):
                profile.parse_avatar_request(raw)

    def test_the_list_is_the_migrations_list(self):
        sql = (Path(__file__).resolve().parents[2] / 'migrations/0075_traveler_avatar.sql').read_text()
        listed = re.search(r"avatar_id IN \(([^)]*)\)", sql)[1]
        self.assertEqual(tuple(re.findall(r"'([a-z]+)'", listed)), profile.AVATARS)


class Switch(unittest.TestCase):
    def test_off_unless_exactly_on_and_off_registers_nothing(self):
        for value in (None, 'off', '', '1', 'ON', 'true'):
            env = {} if value is None else {profile.AVATAR_SWITCH: value}
            with self.subTest(value=value), patch.dict(os.environ, env, clear=True):
                self.assertFalse(profile.avatar_enabled())
                profile.register_me_avatar_routes(None, None, None)    # touches no app: nothing is registered
        with patch.dict(os.environ, {profile.AVATAR_SWITCH: 'on'}, clear=True):
            self.assertTrue(profile.avatar_enabled())

    def test_it_is_independent_of_the_profile_switch(self):
        with patch.dict(os.environ, {profile.SWITCH: 'on'}, clear=True):
            self.assertFalse(profile.avatar_enabled())
        with patch.dict(os.environ, {profile.AVATAR_SWITCH: 'on'}, clear=True):
            self.assertFalse(profile.profile_enabled())



class AvatarWriteBoundary(unittest.TestCase):
    """A response denial is not proof that a completed transaction was rolled back."""

    def test_identity_changes_before_and_after_commit(self):
        from contextlib import contextmanager
        from types import SimpleNamespace
        from unittest.mock import Mock
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        from cj_auth.admission import AdmissionChecker
        from cj_auth.interfaces import AdmissionDecision, AdmissionReason, AdmissionStatus, TrustedPrincipal
        from cj_message.auth_boundary import Boundary
        from cj_message.domain import CommitUnknown

        def decision(subject):
            if subject is None:
                return AdmissionDecision(AdmissionStatus.DENIED, AdmissionReason.NOT_INVITED)
            return AdmissionDecision(AdmissionStatus.ALLOWED, AdmissionReason.ACCEPTED,
                                     TrustedPrincipal('fixture', subject, 'fixture', 1, 1, 100))

        for chosen in ('yak', None):
            for at_commit, at_return, lost, status, committed in (
                    ('a', 'a', False, 200, True), (None, 'a', False, 403, False),
                    ('b', 'a', False, 403, False), ('a', None, False, 403, True),
                    ('a', 'b', False, 403, True), ('a', 'a', True, 503, True)):
                with self.subTest(chosen=chosen, commit=at_commit, after=at_return, lost=lost):
                    checker = Mock(spec=AdmissionChecker)
                    checker.check.side_effect = [decision('a'), decision('a'), decision(at_return)]
                    current = Mock(spec=AdmissionChecker)
                    current.check.return_value = decision(at_commit)
                    factory = Mock(return_value=current)
                    boundary = Boundary(checker, lambda p: SimpleNamespace(scope=p.subject), lambda: 'unused',
                                        checker_in_transaction=factory)
                    tx = Mock()
                    commits = []

                    @contextmanager
                    def transaction(scope):
                        yield tx
                        commits.append(scope)
                        if lost:
                            raise CommitUnknown()

                    app = FastAPI()
                    with patch.object(profile, 'avatar_enabled', return_value=True):
                        profile.register_me_avatar_routes(app, boundary, None)
                    with patch.object(profile.AvatarStore, '_transaction', side_effect=transaction):
                        response = TestClient(app).put('/v4/me/avatar', content=body(chosen), headers={
                            'Authorization': 'Bearer synthetic', 'Content-Type': 'application/octet-stream'})
                    self.assertEqual(response.status_code, status)
                    self.assertEqual(response.headers['cache-control'], 'no-store')
                    self.assertEqual(response.json(), json.loads(body(chosen)) if status == 200 else
                                     {'failure': 'unavailable'})
                    self.assertEqual(commits, ['a'] if committed else [])
                    factory.assert_called_once_with(tx, 'a')
                    current.check.assert_called_once_with('synthetic')
                    self.assertEqual(tx.cur.execute.call_count, 1 if chosen is None else 2)


if __name__ == '__main__':
    unittest.main()
