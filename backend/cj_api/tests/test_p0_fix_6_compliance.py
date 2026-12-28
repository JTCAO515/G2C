"""Binary RIFF/WAVE AI metadata & Cupertino geofence unit tests (P0-FIX-6, Refs #3649).

Discovered by `scripts/test.py` (`cj_api unit` unittest discover).
"""
from __future__ import annotations

from io import BytesIO
import json
import struct
import unittest
from uuid import uuid4
import wave

from cj_api.nearby_tools import (
    NearbyLocationRequest,
    NearbySearchRequest,
    NearbyService,
    OUTSIDE_MAINLAND_CODE,
)
from cj_api.translation import (
    AIGC_CONTENT_PRODUCER,
    AIGC_EU_AI_ACT_CODE,
    AIGC_STANDARD_LABEL,
    TTS_MODEL,
    embed_wav_aigc_metadata,
    read_wav_info_metadata,
)


def _sample_wav(samples: int = 240) -> bytes:
    buf = BytesIO()
    with wave.open(buf, 'wb') as out:
        out.setparams((1, 2, 24_000, samples, 'NONE', 'not compressed'))
        out.writeframes(struct.pack(f'<{samples}h', *((i % 32) * 100 for i in range(samples))))
    return buf.getvalue()


def _parse_riff_chunks_strict(blob: bytes) -> list[tuple[bytes, bytes]]:
    assert blob[:4] == b'RIFF' and blob[8:12] == b'WAVE'
    riff_size = struct.unpack_from('<I', blob, 4)[0]
    assert riff_size == len(blob) - 8
    chunks: list[tuple[bytes, bytes]] = []
    pos = 12
    while pos < len(blob):
        fourcc = blob[pos:pos + 4]
        size = struct.unpack_from('<I', blob, pos + 4)[0]
        data = blob[pos + 8:pos + 8 + size]
        assert len(data) == size
        chunks.append((fourcc, data))
        pos += 8 + size + (size & 1)
    assert pos == len(blob)
    return chunks


class P0Fix6WavAigcMetadataTests(unittest.TestCase):
    def test_embed_writes_valid_riff_list_info_chunk_and_preserves_pcm(self):
        raw = _sample_wav(samples=320)
        stamped = embed_wav_aigc_metadata(raw, content_id='req-aigc-001', model=TTS_MODEL)

        chunks = _parse_riff_chunks_strict(stamped)
        fourccs = [c[0] for c in chunks]
        self.assertIn(b'fmt ', fourccs)
        self.assertIn(b'data', fourccs)
        self.assertIn(b'LIST', fourccs)

        info = read_wav_info_metadata(stamped)
        self.assertIn('ISFT', info)
        self.assertIn('IART', info)
        self.assertIn('ICMT', info)
        self.assertIn('AIGC', info)
        self.assertIn(TTS_MODEL, info['ISFT'])
        self.assertIn('Guangzhou Chuangjing Technology Co., Ltd.', info['IART'])

        payload = json.loads(info['AIGC'])
        self.assertEqual(payload['Label'], AIGC_STANDARD_LABEL)
        self.assertEqual(payload['ContentProducer'], AIGC_CONTENT_PRODUCER)
        self.assertEqual(payload['ProduceID'], 'req-aigc-001')
        self.assertEqual(payload['ContentPropagator'], AIGC_CONTENT_PRODUCER)
        self.assertEqual(payload['PropagateID'], 'req-aigc-001')
        self.assertEqual(payload['ReservedCode1'], AIGC_EU_AI_ACT_CODE)
        self.assertTrue(payload['ai_generated'])
        self.assertEqual(payload['model'], TTS_MODEL)
        self.assertEqual(json.loads(info['ICMT']), payload)

        with wave.open(BytesIO(raw), 'rb') as orig, wave.open(BytesIO(stamped), 'rb') as out:
            self.assertEqual(orig.getparams()[:4], out.getparams()[:4])
            self.assertEqual(orig.readframes(orig.getnframes()), out.readframes(out.getnframes()))

    def test_embed_is_idempotent_and_replaces_prior_go2china_info_chunk(self):
        raw = _sample_wav(samples=120)
        first = embed_wav_aigc_metadata(raw)
        second = embed_wav_aigc_metadata(first, content_id='req-final-002')
        chunks = _parse_riff_chunks_strict(second)
        list_chunks = [c for c in chunks if c[0] == b'LIST']
        self.assertEqual(len(list_chunks), 1)
        payload = json.loads(read_wav_info_metadata(second)['AIGC'])
        self.assertEqual(payload['ProduceID'], 'req-final-002')


class P0Fix6NearbyGeofenceUnitTests(unittest.TestCase):
    def test_cupertino_search_and_reverse_return_outside_mainland_without_calling_provider(self):
        class FailSupplier:
            def query(self, *args, **kwargs):
                raise AssertionError('Gaode supplier must not be called for coordinates outside mainland China')

        service = NearbyService(FailSupplier(), budget=object())
        cupertino = {'lat': 37.3346, 'lng': -122.0090, 'coordinate_system': 'WGS-84'}

        search_req = NearbySearchRequest.model_validate({
            'version': 'NEARBY.1',
            'request_id': str(uuid4()),
            'center': cupertino,
            'categories': ['food'],
            'radius_m': 1000,
            'sort': 'distance',
        })
        search_reply = service.search('scope-cupertino', search_req, lambda: None)
        self.assertEqual(search_reply['status'], OUTSIDE_MAINLAND_CODE)
        self.assertEqual(search_reply['error'], OUTSIDE_MAINLAND_CODE)
        self.assertEqual(search_reply['items'], [])
        self.assertEqual([c['id'] for c in search_reply['suggested_cities']], ['beijing', 'shanghai'])

        reverse_req = NearbyLocationRequest.model_validate({
            'version': 'NEARBY.1',
            'request_id': str(uuid4()),
            'center': cupertino,
        })
        reverse_reply = service.reverse('scope-cupertino', reverse_req, lambda: None)
        self.assertEqual(reverse_reply['status'], OUTSIDE_MAINLAND_CODE)
        self.assertEqual(reverse_reply['error'], OUTSIDE_MAINLAND_CODE)
        self.assertIsNone(reverse_reply['address_zh'])
        self.assertEqual([c['id'] for c in reverse_reply['suggested_cities']], ['beijing', 'shanghai'])


if __name__ == '__main__':
    unittest.main()
