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


if __name__ == '__main__':
    unittest.main()
