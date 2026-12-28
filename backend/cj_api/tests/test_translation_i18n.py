"""Unit tests for 7-language gating and TTS voice safety in cj_api.translation (I18N-P3-TRANSLATION-RELAY)."""
from base64 import b64encode
from http.client import HTTPResponse
from io import BytesIO
import json
import logging
import os
from struct import pack
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from uuid import uuid4
import wave
from zlib import compress, crc32

from cj_api import translation as mod
from cj_api.i18n_locales import SWITCH_7LANG, SWITCH_ENABLED_LOCALES
from cj_usage.translation_budget import IMAGE_MODEL, SPEECH_MODEL, TEXT_MODEL


def _wav_b64():
    raw = BytesIO()
    with wave.open(raw, 'wb') as audio:
        audio.setparams((1, 2, mod.SAMPLE_RATE, 0, 'NONE', 'not compressed'))
        audio.writeframes(b'\0\0' * mod.SAMPLE_RATE)
    return b64encode(raw.getvalue()).decode('ascii')


def _png_b64():
    def chunk(kind, data):
        return pack('>I', len(data)) + kind + data + pack('>I', crc32(kind + data))

    header = chunk(b'IHDR', pack('>IIBBBBB', 80, 50, 8, 0, 0, 0, 0))
    image = b'\x89PNG\r\n\x1a\n' + header + chunk(b'IDAT', compress(b'\0' * (81 * 50))) + chunk(b'IEND', b'')
    return b64encode(image).decode('ascii')


def _translate_payload(source, target, kind='text', *, layout=False):
    base = {
        'version': mod.IMAGE_LAYOUT_VERSION if layout else mod.VERSION,
        'request_id': str(uuid4()),
        'kind': kind,
        'source_lang': source,
        'target_lang': target,
    }
    if kind == 'text':
        base['text'] = 'hello'
    elif kind == 'speech':
        base['media'] = _wav_b64()
    else:
        base['media'] = _png_b64()
    return json.dumps(base)


def _tts_payload(language, text='hello'):
    return json.dumps({
        'version': mod.TTS_VERSION,
        'request_id': str(uuid4()),
        'language': language,
        'text': text,
    })


def _mock_connection(captured, reply_body):
    class Connection:
        response_class = HTTPResponse

        def __init__(self, host, timeout):
            captured['host'] = host
            self.sock = SimpleNamespace(settimeout=lambda _: None)

        def connect(self):
            pass

        def request(self, method, path, *, body=None, headers):
            captured['method'] = method
            captured['path'] = path
            captured['payload'] = json.loads(body)

        def getresponse(self):
            content = json.dumps(reply_body).encode('utf-8')
            frame = f'HTTP/1.1 200 OK\r\nContent-Length: {len(content)}\r\n\r\n'.encode() + content
            response = self.response_class(SimpleNamespace(makefile=lambda _: BytesIO(frame)))
            response.begin()
            return response

        def close(self):
            pass

    return Connection


class TranslationConstantsTest(unittest.TestCase):
    def test_languages_preserved_and_all_languages_complete(self):
        self.assertEqual(mod.LANGUAGES, {'zh': 'Chinese', 'en': 'English'})
        self.assertEqual(mod.ALL_LANGUAGES, {
            'zh': 'Chinese',
            'en': 'English',
            'fr': 'French',
            'ja': 'Japanese',
            'ru': 'Russian',
            'es': 'Spanish',
            'ko': 'Korean',
            'de': 'German',
        })
        self.assertEqual(mod.TTS_VERIFIED_LANGUAGES, frozenset({'zh', 'en'}))
        self.assertEqual(mod.TTS_VOICE_BY_LANGUAGE, {'zh': 'Cherry', 'en': 'Cherry'})


class TranslationSwitchGatingTest(unittest.TestCase):
    def test_default_off_accepts_only_zh_en(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(mod.accepted_languages(), {'zh': 'Chinese', 'en': 'English'})
            self.assertEqual(mod.accepted_tts_languages(), {'zh': 'Chinese', 'en': 'English'})
            for source, target in (('zh', 'en'), ('en', 'zh')):
                item = mod.TranslationInput.read(_translate_payload(source, target))
                self.assertEqual((item.source_lang, item.target_lang), (source, target))
            for lang in ('fr', 'ja', 'ru', 'es', 'ko', 'ar', 'de', 'pt'):
                for payload in (
                    _translate_payload('zh', lang),
                    _translate_payload(lang, 'zh'),
                    _translate_payload('zh', lang, 'speech'),
                    _translate_payload('zh', lang, 'image'),
                    _translate_payload('zh', lang, 'image', layout=True),
                ):
                    with self.subTest(lang=lang, payload=payload[:40]):
                        with self.assertRaises(mod.TranslationError) as ctx:
                            mod.TranslationInput.read(payload, layout='IMAGE-LAYOUT.1' in payload)
                        self.assertEqual((ctx.exception.status, ctx.exception.code), (400, 'invalid_request'))
                with self.subTest(tts_lang=lang):
                    with self.assertRaises(mod.TranslationError) as ctx:
                        mod.TtsInput.read(_tts_payload(lang))
                    self.assertEqual((ctx.exception.status, ctx.exception.code), (400, 'invalid_request'))

    def test_enabled_subset_and_explicit_environ_without_mutating_os_environ(self):
        subset_env = {SWITCH_7LANG: 'on', SWITCH_ENABLED_LOCALES: 'zh,en,ja,ko'}
        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(set(mod.accepted_languages(environ=subset_env)), {'zh', 'en', 'ja', 'ko'})
            for source, target in (('zh', 'ja'), ('ja', 'zh'), ('ko', 'ja'), ('en', 'ko')):
                for kind, layout in (('text', False), ('speech', False), ('image', False), ('image', True)):
                    with self.subTest(source=source, target=target, kind=kind, layout=layout):
                        item = mod.TranslationInput.read(
                            _translate_payload(source, target, kind, layout=layout),
                            layout=layout,
                            environ=subset_env,
                        )
                        self.assertEqual((item.source_lang, item.target_lang), (source, target))
            for same in ('zh', 'ja', 'ko'):
                with self.assertRaises(mod.TranslationError) as ctx:
                    mod.TranslationInput.read(_translate_payload(same, same), environ=subset_env)
                self.assertEqual((ctx.exception.status, ctx.exception.code), (400, 'invalid_request'))
            for blocked in ('fr', 'ru', 'es', 'ar', 'de', 'pt', 'zh-Hant', 'ja-JP'):
                with self.assertRaises(mod.TranslationError) as ctx:
                    mod.TranslationInput.read(_translate_payload('zh', blocked), environ=subset_env)
                self.assertEqual((ctx.exception.status, ctx.exception.code), (400, 'invalid_request'))
            # os.environ remained off: calling without environ still rejects ja.
            with self.assertRaises(mod.TranslationError) as ctx:
                mod.TranslationInput.read(_translate_payload('zh', 'ja'))
            self.assertEqual((ctx.exception.status, ctx.exception.code), (400, 'invalid_request'))

    def test_all_seven_enabled_accepts_every_distinct_pair_and_rejects_unknown(self):
        full_env = {SWITCH_7LANG: 'on', SWITCH_ENABLED_LOCALES: 'zh,en,fr,ja,ru,es,ko,de'}
        with patch.dict(os.environ, full_env, clear=True):
            self.assertEqual(mod.accepted_languages(), mod.ALL_LANGUAGES)
            codes = tuple(mod.ALL_LANGUAGES)
            for source in codes:
                for target in codes:
                    if source == target:
                        continue
                    item = mod.TranslationInput.read(_translate_payload(source, target))
                    self.assertEqual((item.source_lang, item.target_lang), (source, target))
            for bad in ('ar', 'it', 'pt', 'zh-Hant', 'fr-FR'):
                with self.assertRaises(mod.TranslationError) as ctx:
                    mod.TranslationInput.read(_translate_payload('en', bad))
                self.assertEqual((ctx.exception.status, ctx.exception.code), (400, 'invalid_request'))

    def test_invalid_switch_values_fail_closed_to_zh_en(self):
        for bad_env in (
            {SWITCH_7LANG: '1', SWITCH_ENABLED_LOCALES: 'zh,en,ja'},
            {SWITCH_7LANG: 'on', SWITCH_ENABLED_LOCALES: 'zh,en,ar'},
            {SWITCH_7LANG: 'on', SWITCH_ENABLED_LOCALES: '   '},
            {SWITCH_7LANG: 'off', SWITCH_ENABLED_LOCALES: 'zh,en,ja,ko'},
        ):
            with self.subTest(bad_env=bad_env):
                if bad_env[SWITCH_7LANG] != 'off':
                    with self.assertLogs('cj_usage.audit', level=logging.WARNING):
                        self.assertEqual(mod.accepted_languages(environ=bad_env), mod.LANGUAGES)
                else:
                    self.assertEqual(mod.accepted_languages(environ=bad_env), mod.LANGUAGES)
                with patch.dict(os.environ, bad_env, clear=True):
                    with self.assertRaises(mod.TranslationError) as ctx:
                        mod.TranslationInput.read(_translate_payload('zh', 'ja'))
                    self.assertEqual((ctx.exception.status, ctx.exception.code), (400, 'invalid_request'))


class TtsSafetyGateTest(unittest.TestCase):
    def test_tts_rejects_unverified_locales_even_when_7lang_enabled(self):
        full_env = {SWITCH_7LANG: 'on', SWITCH_ENABLED_LOCALES: 'zh,en,fr,ja,ru,es,ko'}
        with patch.dict(os.environ, full_env, clear=True):
            self.assertEqual(mod.accepted_tts_languages(), {'zh': 'Chinese', 'en': 'English'})
            for lang in ('zh', 'en'):
                item = mod.TtsInput.read(_tts_payload(lang))
                self.assertEqual(item.language, lang)
            for lang in ('fr', 'ja', 'ru', 'es', 'ko', 'ar', 'de', 'pt'):
                with self.subTest(lang=lang):
                    with self.assertRaises(mod.TranslationError) as ctx:
                        mod.TtsInput.read(_tts_payload(lang))
                    self.assertEqual((ctx.exception.status, ctx.exception.code), (400, 'invalid_request'))

    def test_provider_and_relay_block_unverified_tts_before_budget_or_network(self):
        called = []

        class NeverBudget:
            def operation(self, *args, **kwargs):
                called.append('budget')
                raise AssertionError('budget must not be touched for unverified TTS language')

        provider = mod.DashScopeTranslation('fixture-key', connection=_mock_connection({}, {}))
        relay = mod.TranslationRelay(SimpleNamespace(), NeverBudget(), provider, lambda i, s: s)
        unverified = mod.TtsInput(uuid4(), 'ja', 'こんにちは')
        with self.assertRaises(mod.TranslationError) as ctx:
            relay.synthesize('token', unverified, 'owner')
        self.assertEqual((ctx.exception.status, ctx.exception.code), (400, 'invalid_request'))
        with self.assertRaises(mod.TranslationError) as ctx:
            provider.synthesize(unverified, 10_000_000_000.0, lambda: None)
        self.assertEqual((ctx.exception.status, ctx.exception.code), (400, 'invalid_request'))
        self.assertEqual(called, [])

    def test_tts_accepts_locale_only_when_enabled_verified_and_mapped(self):
        env_with_ja = {SWITCH_7LANG: 'on', SWITCH_ENABLED_LOCALES: 'zh,en,ja'}
        with (
            patch.object(mod, 'TTS_VERIFIED_LANGUAGES', frozenset({'zh', 'en', 'ja'})),
            patch.object(mod, 'TTS_VOICE_BY_LANGUAGE', {'zh': 'Cherry', 'en': 'Cherry', 'ja': 'FixtureJaVoice'}),
        ):
            self.assertIn('ja', mod.accepted_tts_languages(environ=env_with_ja))
            self.assertNotIn('ja', mod.accepted_tts_languages(environ={}))
            item = mod.TtsInput.read(_tts_payload('ja', 'こんにちは'), environ=env_with_ja)
            captured = {}
            reply = {
                'status_code': 200,
                'request_id': str(uuid4()),
                'code': '',
                'output': {'finish_reason': 'stop', 'audio': {'url': f'https://{mod.TTS_RESULT_HOST}/a.wav?sig=1'}},
                'usage': {'characters': 5},
            }
            provider = mod.DashScopeTranslation('fixture-key', connection=_mock_connection(captured, reply))
            provider.synthesize(item, 10_000_000_000.0, lambda: None)
            self.assertEqual(captured['payload']['input'], {
                'text': 'こんにちは',
                'voice': 'FixtureJaVoice',
                'language_type': 'Japanese',
            })


class DashScopeWireLanguagesTest(unittest.TestCase):
    def test_mt_and_asr_use_all_languages_for_all_7_locales(self):
        for source, target in (('zh', 'fr'), ('ja', 'zh'), ('ru', 'es'), ('ko', 'zh'), ('de', 'zh'), ('zh', 'de')):
            captured = {}
            reply = {
                'model': TEXT_MODEL,
                'id': str(uuid4()),
                'choices': [{'message': {'content': 'translated'}, 'finish_reason': 'stop'}],
                'usage': {'prompt_tokens': 5, 'completion_tokens': 5},
            }
            provider = mod.DashScopeTranslation('fixture-key', connection=_mock_connection(captured, reply))
            provider.request(TEXT_MODEL, 'sample', source, target, 10_000_000_000.0, lambda: None)
            self.assertEqual(captured['payload']['translation_options'], {
                'source_lang': mod.ALL_LANGUAGES[source],
                'target_lang': mod.ALL_LANGUAGES[target],
            })

            captured_asr = {}
            reply_asr = {
                'model': SPEECH_MODEL,
                'id': str(uuid4()),
                'choices': [{'message': {'content': 'transcript'}, 'finish_reason': 'stop'}],
                'usage': {'seconds': 1},
            }
            provider_asr = mod.DashScopeTranslation('fixture-key', connection=_mock_connection(captured_asr, reply_asr))
            provider_asr.request(SPEECH_MODEL, 'data:audio/wav;base64,AA==', source, target, 10_000_000_000.0, lambda: None)
            self.assertEqual(captured_asr['payload']['asr_options'], {'language': source})

    def test_provider_rejects_unknown_language_codes(self):
        provider = mod.DashScopeTranslation('fixture-key', connection=_mock_connection({}, {}))
        for model, source, target in (
            (TEXT_MODEL, 'zh', 'it'),
            (TEXT_MODEL, 'ar', 'zh'),
            (TEXT_MODEL, 'ja', 'ja'),
            (SPEECH_MODEL, 'pt', 'zh'),
        ):
            with self.subTest(model=model, source=source, target=target):
                with self.assertRaises(mod.TranslationError) as ctx:
                    provider.request(model, 'sample', source, target, 10_000_000_000.0, lambda: None)
                self.assertEqual((ctx.exception.status, ctx.exception.code), (400, 'invalid_request'))

        # IMAGE_MODEL does not read source/target language options.
        captured = {}
        reply = {
            'request_id': str(uuid4()),
            'output': {'choices': [{'message': {'content': [{'text': '菜单'}]}}]},
            'usage': {'input_tokens': 10, 'output_tokens': 2},
        }
        provider_img = mod.DashScopeTranslation('fixture-key', connection=_mock_connection(captured, reply))
        _, _, text = provider_img.request(IMAGE_MODEL, 'data:image/png;base64,AA==', 'fr', 'zh', 10_000_000_000.0, lambda: None)
        self.assertEqual(text, '菜单')


if __name__ == '__main__':
    unittest.main()
