from datetime import date
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
import json
from cj_api.lio_weather import CITY_EFFECT, encode_query, decode_query
from cj_api.lio_city import CityReference
from cj_api.lio_dialogue_routes import _message
from cj_message.lio_context import LioCitation
from cj_message.lio_timeline import TimelineMessage
from cj_fact.live_source import weather_for_adcode
from cj_fact.policy import FactFailure
import unittest

class NationalLioWeatherCity(unittest.TestCase):

    def test_public_reference_uses_actual_city_not_beijing(self):
        for (adcode, name, weather_code) in [('310000', '上海市', '101020100'), ('510100', '成都市', '101270101'), ('610100', '西安市', '101110101'), ('450300', '桂林市', '101300501'), ('440100', '广州市', '101280101'), ('330100', '杭州市', '101210101')]:
            with self.subTest(adcode=adcode, name=name, weather_code=weather_code):
                effects = (LioCitation('tool0', 'Amap Weather', None, '2026-11-11T08:00:00Z').effect(), CITY_EFFECT + json.dumps(dict(adcode=adcode, name=name)))
                state = SimpleNamespace(status='completed', text='Forecast source received.', draft_outcome=None, effects=effects)
                result = _message(TimelineMessage('m', 'r', 1, 'Weather?', 'en'), state)
                assert result['sources'][1]['url'] == 'https://www.weather.com.cn/weather/' + weather_code + '.shtml'
                assert 'Beijing' not in result['sources'][1]['title']

    def test_unknown_public_reference_keeps_only_original_source_name(self):
        effects = (LioCitation('t', '高德天气', None, '2026-11-11T08:00:00Z').effect(), CITY_EFFECT + json.dumps(dict(adcode='330782', name='义乌市')))
        state = SimpleNamespace(status='completed', text='预报来源已收到。', draft_outcome=None, effects=effects)
        result = _message(TimelineMessage('m', 'r', 1, '天气', 'zh'), state)
        assert len(result['sources']) == 1 and result['sources'][0]['title'] == '高德天气'

    def test_forecast_validates_provider_adcode_and_preserves_actual_reporttime(self):
        city = CityReference('310000', '上海市', '上海市', None, 'province', 'Asia/Shanghai')
        query = decode_query(encode_query(city, '2026-11-12', '2026-11-12'))
        body = dict(status='1', infocode='10000', count='1', forecasts=[dict(adcode='310000', reporttime='2026-11-11 15:00:00', casts=[dict(date='2026-11-12', dayweather='晴')])])
        with patch('cj_fact.live_source._weather_exchange', new=AsyncMock(return_value=json.dumps(body).encode())) as send:
            result = weather_for_adcode(query, 'not-a-real-key', guard=lambda : True)
        assert send.call_args.kwargs['adcode'] == '310000'
        assert result['region_adcode'] == '310000' and result['provider_reporttime'] == '2026-11-11 15:00:00'
        body['forecasts'][0]['adcode'] = '110000'
        with patch('cj_fact.live_source._weather_exchange', new=AsyncMock(return_value=json.dumps(body).encode())), self.assertRaises(FactFailure):
            weather_for_adcode(query, 'not-a-real-key', guard=lambda : True)

    def test_d04_five_days_requested_three_returned_reports_per_day_coverage_and_missing_days(self):
        from datetime import datetime, timezone
        from cj_api import lio_harness_tools as host_tools
        from cj_api.lio_harness import tools
        from cj_api.lio_harness.data import ToolCall
        from cj_fact.live_source import _weather_result
        from test_lio_harness_host import SHANGHAI, Worker
        from test_lio_harness_tools import context

        city = CityReference(**SHANGHAI)
        query = decode_query(encode_query(city, '2026-12-28', '2027-01-01'))
        body = dict(
            status='1',
            infocode='10000',
            count='1',
            forecasts=[
                dict(
                    adcode='310000',
                    reporttime='2026-12-28 08:30:00',
                    casts=[
                        dict(date='2026-12-28', dayweather='晴'),
                        dict(date='2026-12-29', dayweather='多云'),
                        dict(date='2026-12-30', dayweather='小雨'),
                    ],
                )
            ],
        )
        fetched = datetime(2026, 12, 28, 1, 0, 0, tzinfo=timezone.utc)
        live = _weather_result(query, 'not-a-real-key', json.dumps(body).encode(), '310000', city, fetched_at=fetched)

        # Live producer never mislabels 3/5 days as full observed.
        self.assertEqual(live['status'], 'partial')
        self.assertEqual(live['reported_at'], '2026-12-28 08:30:00')
        self.assertEqual(live['fetched_at'], '2026-12-28T01:00:00+00:00')
        self.assertEqual(live['coverage']['requested_days'], 5)
        self.assertEqual(live['coverage']['observed_days'], 3)
        self.assertEqual(live['coverage']['missing_days'], 2)
        self.assertEqual(live['coverage']['missing_dates'], ['2026-12-31', '2027-01-01'])
        self.assertFalse(live['coverage']['complete'])
        self.assertEqual(
            live['day_coverage'],
            [
                {'date': '2026-12-28', 'status': 'observed'},
                {'date': '2026-12-29', 'status': 'observed'},
                {'date': '2026-12-30', 'status': 'observed'},
                {'date': '2026-12-31', 'status': 'missing'},
                {'date': '2027-01-01', 'status': 'missing'},
            ],
        )

        # Harness tool projection exposes per-day coverage, separated timestamps, and explicit missing-day note.
        args = dict(start_date='2026-12-28', end_date='2027-01-01')
        parsed = tools.parse(ToolCall('c1', 'weather', json.dumps(args)))
        for chinese, expected_note_piece in ((True, '缺失 2 天（2026-12-31、2027-01-01）'), (False, 'missing 2 days (2026-12-31, 2027-01-01)')):
            with self.subTest(chinese=chinese):
                worker = Worker(tools_table={'tool.weather': live})
                out = host_tools.call('weather', parsed, context(worker, city=city, chinese=chinese))
                self.assertTrue(out.ok)
                projected = json.loads(out.content)['results'][0]['result']
                self.assertEqual(projected['status'], 'partial')
                self.assertEqual(projected['reported_at'], '2026-12-28 08:30:00')
                self.assertEqual(projected['fetched_at'], '2026-12-28T01:00:00+00:00')
                self.assertEqual(projected['coverage']['missing_days'], 2)
                self.assertEqual(len(projected['day_coverage']), 5)
                self.assertIn(expected_note_piece, projected['note'])

        # DualFormResult also preserves full per-day coverage & missing-day details in both evidence & summary.
        worker_df = Worker(tools_table={'tool.weather': live})
        df = host_tools.call('weather', parsed, context(worker_df, city=city, chinese=True), dual_form=True)
        self.assertEqual(df.evidence['results'][0]['result']['status'], 'partial')
        summary_res = json.loads(df.model_summary)['results'][0]['result']
        self.assertEqual(summary_res['status'], 'partial')
        self.assertEqual(summary_res['coverage']['missing_dates'], ['2026-12-31', '2027-01-01'])
        self.assertEqual(summary_res['reported_at'], '2026-12-28 08:30:00')
        self.assertEqual(summary_res['fetched_at'], '2026-12-28T01:00:00+00:00')

        # P1-4: non-empty forecasts with zero overlap to requested dates MUST report status='unknown' & unavailable note.
        non_overlapping_live = dict(
            source_url='https://restapi.amap.com/v3/weather/weatherInfo',
            retrieved_at='2026-12-28T01:00:00+00:00',
            provider_reporttime='2026-12-28 08:30:00',
            forecasts=[dict(date='2026-12-28', dayweather='晴')],
        )
        far_args = tools.parse(ToolCall('c2', 'weather', json.dumps(dict(start_date='2027-01-10', end_date='2027-01-11'))))
        for chinese, expected_note in (
            (True, '目前没有所问日期的预报。'),
            (False, 'A forecast is not available for the requested dates.'),
        ):
            with self.subTest(non_overlapping_chinese=chinese):
                worker_zero = Worker(tools_table={'tool.weather': non_overlapping_live})
                out_zero = host_tools.call('weather', far_args, context(worker_zero, city=city, chinese=chinese))
                self.assertTrue(out_zero.ok)
                proj_zero = json.loads(out_zero.content)['results'][0]['result']
                self.assertEqual(proj_zero['status'], 'unknown')
                self.assertEqual(proj_zero['note'], expected_note)
                self.assertEqual(proj_zero['coverage']['missing_dates'], ['2027-01-10', '2027-01-11'])
