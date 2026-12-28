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
    Position,
    _in_mainland_position,
)
from cj_api.translation import (
    AIGC_CONTENT_PRODUCER,
    AIGC_EU_AI_ACT_CODE,
    AIGC_STANDARD_LABEL,
    MAX_TTS_STAMPED_WAV,
    MAX_TTS_WAV,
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

    def test_max_sized_supplier_wav_stays_within_stamped_relay_headroom(self):
        # P2-1: An upstream WAV right at MAX_TTS_WAV (2,500,000 bytes) must stay <= MAX_TTS_STAMPED_WAV after stamping.
        pcm_samples = (MAX_TTS_WAV - 44) // 2
        raw = _sample_wav(samples=pcm_samples)
        self.assertEqual(len(raw), MAX_TTS_WAV)
        stamped = embed_wav_aigc_metadata(raw, content_id='max-boundary-wav')
        self.assertGreater(len(stamped), MAX_TTS_WAV)
        self.assertLessEqual(len(stamped), MAX_TTS_STAMPED_WAV)
        self.assertEqual(json.loads(read_wav_info_metadata(stamped)['AIGC'])['ProduceID'], 'max-boundary-wav')


class P0Fix6NearbyGeofenceUnitTests(unittest.TestCase):
    def test_coastal_mainland_cities_pass_while_sar_taiwan_and_overseas_fail(self):
        # P1-1: Coastal peninsulas, islands, and border ports inside mainland China must return True.
        mainland_cases = (
            ('Beijing Tiananmen', 39.9087, 116.3975),
            ('Shanghai Bund', 31.2397, 121.4906),
            ('Xiamen Gulangyu', 24.4475, 118.0670),
            ('Xiamen Gaoqi Airport', 24.5440, 118.1277),
            ('Sanya Yalong Bay', 18.2020, 109.6350),
            ('Sanya Haitang Bay', 18.3620, 109.7560),
            ('Zhuhai Xiangzhou', 22.2710, 113.5767),
            ('Zhuhai Gongbei', 22.2160, 113.5540),
            ('Zhuhai Hengqin', 22.1420, 113.5410),
            ('Shenzhen Futian', 22.5431, 114.0579),
            ('Shenzhen Luohu', 22.5329, 114.1176),
            ('Shenzhen Nanshan', 22.5405, 113.9430),
            ('Shenzhen Shekou', 22.4770, 113.9130),
            ('Shantou', 23.3541, 116.6819),
            ('Zhoushan Putuoshan', 30.0080, 122.3880),
        )
        for name, lat, lng in mainland_cases:
            with self.subTest(mainland=name):
                self.assertTrue(_in_mainland_position(Position(lat=lat, lng=lng, coordinate_system='WGS-84')))

        outside_cases = (
            ('Cupertino', 37.3346, -122.0090),
            ('Tokyo', 35.6762, 139.6503),
            ('New York', 40.7128, -74.0060),
            ('London', 51.5074, -0.1278),
            ('Singapore', 1.3521, 103.8198),
            ('Hong Kong Central', 22.2819, 114.1589),
            ('Hong Kong Kowloon', 22.2988, 114.1722),
            ('Hong Kong Airport', 22.3080, 113.9185),
            ('Macao Peninsula', 22.1976, 113.5408),
            ('Macao Taipa', 22.1566, 113.5588),
            ('Taipei', 25.0330, 121.5654),
            ('Kaohsiung', 22.6273, 120.3014),
            ('Kinmen', 24.4400, 118.3300),
        )
        for name, lat, lng in outside_cases:
            with self.subTest(outside=name):
                self.assertFalse(_in_mainland_position(Position(lat=lat, lng=lng, coordinate_system='WGS-84')))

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
