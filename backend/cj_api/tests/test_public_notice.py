"""L0 tests for the unauthenticated read-only public notice route (GET /v1/notice; Refs #3021)."""
from datetime import datetime, timezone
import json
import os

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from cj_api.local_notice import (
    MAX_NOTICE_BYTES,
    NOTICE_ENV,
    NOTICE_FILE_ENV,
    register_public_notice_routes,
)


FIXED_NOW = datetime(2027, 1, 20, 12, 0, 0, tzinfo=timezone.utc)
VALID_NOTICE = {
    'id': 'beta-cleanup-2027-01',
    'title_en': 'Account cleanup notice',
    'title_zh': '账号清理公告',
    'body_en': 'Beta accounts will be deleted after 2027-02-01.',
    'body_zh': '内测账号将于 2027-02-01 后删除。',
    'starts_at': '2027-01-20T00:00:00Z',
    'ends_at': '2027-02-01T00:00:00Z',
    'severity': 'warning',
}


def make_client(now=FIXED_NOW):
    app = FastAPI()
    register_public_notice_routes(app, clock=lambda: now)
    return TestClient(app)


@pytest.fixture(autouse=True)
def clear_notice_env(monkeypatch):
    monkeypatch.delenv(NOTICE_ENV, raising=False)
    monkeypatch.delenv(NOTICE_FILE_ENV, raising=False)


def test_unconfigured_or_blank_returns_empty_notice(monkeypatch):
    with make_client() as client:
        response = client.get('/v1/notice')
        assert response.status_code == 200
        assert response.json() == {'notice': None}
        assert response.headers['cache-control'] == 'no-store'

        monkeypatch.setenv(NOTICE_ENV, '   ')
        monkeypatch.setenv(NOTICE_FILE_ENV, '  ')
        response = client.get('/v1/notice')
        assert response.status_code == 200
        assert response.json() == {'notice': None}


def test_active_notice_from_env_json_and_no_auth_required(monkeypatch):
    monkeypatch.setenv(NOTICE_ENV, json.dumps(VALID_NOTICE))
    with make_client() as client:
        # Works without Authorization header, with invalid token, and with extra query params.
        for headers, path in (
            ({}, '/v1/notice'),
            ({'Authorization': 'Bearer invalid-or-deactivated-token'}, '/v1/notice'),
            ({}, '/v1/notice?ignored=1'),
        ):
            response = client.get(path, headers=headers)
            assert response.status_code == 200
            assert response.headers['cache-control'] == 'no-store'
            assert response.json() == {'notice': VALID_NOTICE}


def test_defaults_and_timezone_normalization(monkeypatch):
    payload = {
        'id': 'notice-default-info',
        'title_en': 'Maintenance window',
        'title_zh': '维护通知',
        'body_en': 'Short maintenance tonight.',
        'body_zh': '今晚短时维护。',
        'starts_at': '2027-01-20T08:00:00+08:00',
        'ends_at': '2027-01-21T08:00:00+08:00',
    }
    monkeypatch.setenv(NOTICE_ENV, json.dumps(payload))
    with make_client() as client:
        response = client.get('/v1/notice')
        assert response.status_code == 200
        assert response.json() == {
            'notice': {
                **payload,
                'starts_at': '2027-01-20T00:00:00Z',
                'ends_at': '2027-01-21T00:00:00Z',
                'severity': 'info',
            }
        }


def test_unbounded_window_is_active(monkeypatch):
    payload = {
        'id': 'open-ended',
        'title_en': 'Notice',
        'title_zh': '公告',
        'body_en': 'Always visible until cleared.',
        'body_zh': '清除前持续可见。',
    }
    monkeypatch.setenv(NOTICE_ENV, json.dumps(payload))
    with make_client() as client:
        response = client.get('/v1/notice')
        assert response.status_code == 200
        assert response.json() == {
            'notice': {
                **payload,
                'starts_at': None,
                'ends_at': None,
                'severity': 'info',
            }
        }


@pytest.mark.parametrize('now, active', [
    (datetime(2027, 1, 19, 23, 59, 59, tzinfo=timezone.utc), False),
    (datetime(2027, 1, 20, 0, 0, 0, tzinfo=timezone.utc), True),
    (datetime(2027, 1, 31, 23, 59, 59, tzinfo=timezone.utc), True),
    (datetime(2027, 2, 1, 0, 0, 0, tzinfo=timezone.utc), False),
    (datetime(2027, 2, 2, 0, 0, 0, tzinfo=timezone.utc), False),
])
def test_notice_time_window_boundaries(monkeypatch, now, active):
    monkeypatch.setenv(NOTICE_ENV, json.dumps(VALID_NOTICE))
    with make_client(now=now) as client:
        response = client.get('/v1/notice')
        assert response.status_code == 200
        expected = VALID_NOTICE if active else None
        assert response.json() == {'notice': expected}


def test_active_notice_from_file_reloads_without_restart(monkeypatch, tmp_path):
    notice_file = tmp_path / 'notice.json'
    notice_file.write_text(json.dumps(VALID_NOTICE), encoding='utf-8')
    monkeypatch.setenv(NOTICE_FILE_ENV, str(notice_file))
    with make_client() as client:
        assert client.get('/v1/notice').json() == {'notice': VALID_NOTICE}
        updated = {**VALID_NOTICE, 'id': 'notice-v2', 'severity': 'info'}
        notice_file.write_text(json.dumps(updated), encoding='utf-8')
        assert client.get('/v1/notice').json() == {'notice': updated}
        notice_file.unlink()
        response = client.get('/v1/notice')
        assert response.status_code == 200
        assert response.json() == {'notice': None}


def test_env_json_takes_precedence_and_fails_closed_over_file(monkeypatch, tmp_path):
    notice_file = tmp_path / 'notice.json'
    notice_file.write_text(json.dumps(VALID_NOTICE), encoding='utf-8')
    monkeypatch.setenv(NOTICE_FILE_ENV, str(notice_file))
    monkeypatch.setenv(NOTICE_ENV, '{broken-json')
    with make_client() as client:
        response = client.get('/v1/notice')
        assert response.status_code == 200
        assert response.json() == {'notice': None}

    inline = {**VALID_NOTICE, 'id': 'inline-wins'}
    monkeypatch.setenv(NOTICE_ENV, json.dumps(inline))
    with make_client() as client:
        assert client.get('/v1/notice').json() == {'notice': inline}


@pytest.mark.parametrize('raw_value', [
    '{not-json',
    '[]',
    '"hello"',
    '{"id":"x","id":"y","title_en":"a","title_zh":"b","body_en":"c","body_zh":"d"}',
    json.dumps({**VALID_NOTICE, 'id': '   '}),
    json.dumps({**VALID_NOTICE, 'title_en': ''}),
    json.dumps({**VALID_NOTICE, 'title_zh': ''}),
    json.dumps({**VALID_NOTICE, 'body_en': ''}),
    json.dumps({**VALID_NOTICE, 'body_zh': ''}),
    json.dumps({**VALID_NOTICE, 'severity': 'critical'}),
    json.dumps({**VALID_NOTICE, 'extra_field': 'secret'}),
    json.dumps({**VALID_NOTICE, 'starts_at': '2027-01-20T00:00:00'}),  # naive timestamp
    json.dumps({**VALID_NOTICE, 'ends_at': 'not-a-date'}),
    json.dumps({**VALID_NOTICE, 'starts_at': '2027-02-02T00:00:00Z'}),  # starts_at > ends_at
    json.dumps({**VALID_NOTICE, 'body_en': 'a' * (MAX_NOTICE_BYTES + 10)}),
])
def test_malformed_or_invalid_notice_returns_null_200(monkeypatch, raw_value):
    monkeypatch.setenv(NOTICE_ENV, raw_value)
    with make_client() as client:
        response = client.get('/v1/notice')
        assert response.status_code == 200
        assert response.json() == {'notice': None}


def test_unreadable_directory_symlink_and_oversized_file_fail_closed(monkeypatch, tmp_path):
    with make_client() as client:
        # Directory path
        monkeypatch.setenv(NOTICE_FILE_ENV, str(tmp_path))
        assert client.get('/v1/notice').json() == {'notice': None}

        # Missing file
        monkeypatch.setenv(NOTICE_FILE_ENV, str(tmp_path / 'missing.json'))
        assert client.get('/v1/notice').json() == {'notice': None}

        # Symlink rejected (O_NOFOLLOW)
        target = tmp_path / 'real.json'
        target.write_text(json.dumps(VALID_NOTICE), encoding='utf-8')
        link = tmp_path / 'link.json'
        os.symlink(target, link)
        monkeypatch.setenv(NOTICE_FILE_ENV, str(link))
        assert client.get('/v1/notice').json() == {'notice': None}

        # Oversized file rejected
        big = tmp_path / 'big.json'
        big.write_text(' ' * (MAX_NOTICE_BYTES + 1) + json.dumps(VALID_NOTICE), encoding='utf-8')
        monkeypatch.setenv(NOTICE_FILE_ENV, str(big))
        assert client.get('/v1/notice').json() == {'notice': None}

        # Non-UTF8 bytes rejected
        bad_utf8 = tmp_path / 'bad.json'
        bad_utf8.write_bytes(b'\xff\xfe')
        monkeypatch.setenv(NOTICE_FILE_ENV, str(bad_utf8))
        assert client.get('/v1/notice').json() == {'notice': None}


def test_read_exception_never_breaks_endpoint(monkeypatch):
    def boom():
        raise RuntimeError('disk unavailable')

    monkeypatch.setattr('cj_api.local_notice._read_notice_bytes', boom)
    with make_client() as client:
        response = client.get('/v1/notice')
        assert response.status_code == 200
        assert response.json() == {'notice': None}


def test_local_app_registers_public_notice_route():
    from pathlib import Path
    source = (Path(__file__).resolve().parents[1] / 'local_app.py').read_text(encoding='utf-8')
    assert 'from .local_notice import register_public_notice_routes' in source
    assert 'register_public_notice_routes(app)' in source
