"""B114 / KB-Stock-3 (#2969): 15-city GPS audio guide matrix, all-15 flagship true 8-lang i18n,
PR #3768 P2 vacuous-truth fix, JSON Schema validation, traveler sanitization & Docker packaging tests."""
from __future__ import annotations

import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

import jsonschema

from cj_api import audio_guide as ag

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from deploy.build import exported, source_context  # noqa: E402


class TestAudioGuide15Cities8Lang(unittest.TestCase):
    def test_15_city_corpus_counts_adcodes_schema_and_zero_shift_hk_macau(self):
        corpus = ag.load_kb33_audio_guide_corpus()
        self.assertEqual(len(corpus.city_packs), 20)
        self.assertEqual(len(corpus.tours), 44)
        self.assertEqual(len(corpus.waypoints_by_id), 372)
        self.assertEqual(len(corpus.geofence_stops), 186)

        expected = {
            'beijing': ('110000', 5, 40, 18),
            'shanghai': ('310000', 3, 25, 13),
            'xian': ('610100', 3, 25, 10),
            'chengdu': ('510100', 3, 25, 7),
            'guangzhou': ('440100', 3, 25, 14),
            'hangzhou': ('330100', 3, 25, 14),
            'suzhou': ('320500', 2, 18, 7),
            'chongqing': ('500000', 2, 20, 11),
            'guilin': ('450300', 2, 18, 5),
            'hongkong': ('810000', 3, 25, 23),
            'macau': ('820000', 2, 18, 17),
            'nanjing': ('320100', 2, 18, 8),
            'zhangjiajie': ('430800', 2, 18, 6),
            'lijiang': ('530700', 2, 18, 5),
            'harbin': ('230100', 2, 18, 7),
            'shenzhen': ('440300', 1, 7, 4),
            'xiamen': ('350200', 1, 7, 1),
            'wuhan': ('420100', 1, 7, 7),
            'qingdao': ('370200', 1, 8, 3),
            'sanya': ('460200', 1, 7, 6),
        }
        schema_doc = json.loads((ROOT / 'knowledge/audio-guides/schema.json').read_text(encoding='utf-8'))
        validator = jsonschema.Draft202012Validator(schema_doc)

        for city, (adcode, tours_n, wps_n, geo_n) in expected.items():
            # Validate every city pack strictly against JSON Schema Draft 2020-12
            pack_doc = json.loads((ROOT / f'knowledge/audio-guides/{city}-audio-guide.v1.json').read_text(encoding='utf-8'))
            schema_errors = list(validator.iter_errors(pack_doc))
            self.assertEqual(schema_errors, [], f'schema.json errors for {city}: {schema_errors[:3]}')

            pack = corpus.city_packs[city]
            self.assertEqual(pack.city_adcode, adcode)
            self.assertEqual(len(pack.tours), tours_n)
            self.assertEqual(len(pack.waypoints), wps_n)
            self.assertEqual(len(ag.get_kb33_geofence_stops(city=city)), geo_n)
            offline = ag.build_audio_guide_offline_pack(city, locale='es', is_unlocked=True)
            self.assertEqual(offline['city_adcode'], adcode)
            self.assertEqual(offline['summary']['tour_count'], tours_n)
            self.assertEqual(offline['summary']['flagship_8lang_tour_count'], 1)
            self.assertEqual(offline['summary']['waypoint_count'], wps_n)
            self.assertEqual(offline['summary']['kb33_geofence_waypoint_count'], geo_n)
            self.assertEqual(offline['i18n_sha256'], corpus.i18n_sha256)

        # Hong Kong & Macau WGS-84 coordinates MUST remain unshifted (zero GCJ-02 offset)
        for sar_city in ('hongkong', 'macau'):
            for wp in corpus.city_packs[sar_city].waypoints:
                if wp.coordinates is not None:
                    self.assertEqual(wp.coordinates.gcj02_lat, wp.coordinates.lat)
                    self.assertEqual(wp.coordinates.gcj02_lng, wp.coordinates.lng)

        # Geofence trigger inside Hong Kong (Victoria Peak / Central Market) using raw WGS-84 fix
        hk_stops = ag.get_kb33_geofence_stops(city='hongkong')
        first_hk = hk_stops[0]
        state = ag.GeofenceSessionState()
        hk_res = ag.evaluate_geofence_trigger(
            first_hk.latitude,
            first_hk.longitude,
            stops=hk_stops,
            state=state,
            now_seconds=100.0,
            is_unlocked=False,
            input_crs='wgs84',
        )
        self.assertEqual(hk_res.status, 'triggered')
        self.assertEqual(hk_res.triggered_stop_id, first_hk.stop_id)
        self.assertIsNotNone(hk_res.distance_meters)
        assert hk_res.distance_meters is not None
        self.assertLess(hk_res.distance_meters, 1.0)

        # Wave 4 Nanjing Ming Xiaoling WGS-84 fix projects to GCJ-02 and triggers accurately
        nj_stops = ag.get_kb33_geofence_stops(city='nanjing')
        self.assertEqual(len(nj_stops), 8)
        nj_wp01 = corpus.waypoints_by_id['wp_nj_zjs_01']
        assert nj_wp01.coordinates is not None
        state.reset()
        nj_res = ag.evaluate_geofence_trigger(
            nj_wp01.coordinates.lat,
            nj_wp01.coordinates.lng,
            stops=nj_stops,
            state=state,
            now_seconds=200.0,
            is_unlocked=False,
            input_crs='wgs84',
        )
        self.assertEqual(nj_res.status, 'triggered')
        self.assertEqual(nj_res.triggered_stop_id, 'wp_nj_zjs_01')

    def test_all_15_cities_flagship_true_8_language_and_secondary_safe_fallback(self):
        corpus = ag.load_kb33_audio_guide_corpus()
        self.assertEqual(set(corpus.i18n_sidecars.keys()), set(ag.FLAGSHIP_I18N_SIDECAR_LOCALES))
        self.assertEqual(len(ag.FLAGSHIP_8LANG_TOUR_IDS), 20)
        for loc in ag.FLAGSHIP_I18N_SIDECAR_LOCALES:
            sidecar = corpus.i18n_sidecars[loc]
            self.assertEqual(len(sidecar.tours_by_id), 20)
            self.assertEqual(len(sidecar.waypoints_by_id), 174)
            self.assertEqual(len(sidecar.file_digests), 6)

        # Every single one of the 15 cities has its flagship tour localized natively in all 8 languages!
        flagship_cities = {corpus.tours_by_id[tid].city for tid in ag.FLAGSHIP_8LANG_TOUR_IDS}
        self.assertEqual(flagship_cities, set(ag.AUDIO_GUIDE_CITIES))

        for tid in sorted(ag.FLAGSHIP_8LANG_TOUR_IDS):
            en_tour = ag.get_kb33_audio_tour(tid, locale='en', is_unlocked=True)
            self.assertEqual(en_tour['available_script_locales'], list(ag.SUPPORTED_AUDIO_GUIDE_LOCALES))
            for loc in ag.SUPPORTED_AUDIO_GUIDE_LOCALES:
                localized = ag.get_kb33_audio_tour(tid, locale=loc, is_unlocked=True)
                self.assertEqual(localized['ui_locale'], loc)
                self.assertEqual(localized['script_locale'], loc)
                self.assertEqual(localized['tts_locale'], ag.TTS_LOCALE_BY_LANGUAGE[loc])
                self.assertFalse(localized['is_script_fallback'])
                self.assertIsNone(localized['script_fallback_notice'])
                if loc != 'en':
                    self.assertNotEqual(localized['title'], en_tour['title'])
                    self.assertNotEqual(localized['subtitle'], en_tour['subtitle'])
                    self.assertNotEqual(localized['ticket_notice'], en_tour['ticket_notice'])
                    self.assertNotEqual(localized['commercial_disclosure'], en_tour['commercial_disclosure'])
                for en_wp, loc_wp in zip(en_tour['waypoints'], localized['waypoints']):
                    self.assertEqual(loc_wp['script_locale'], loc)
                    self.assertEqual(loc_wp['tts_locale'], ag.TTS_LOCALE_BY_LANGUAGE[loc])
                    self.assertFalse(loc_wp['is_script_fallback'])
                    self.assertEqual(loc_wp['available_script_locales'], list(ag.SUPPORTED_AUDIO_GUIDE_LOCALES))
                    if loc != 'en':
                        self.assertNotEqual(loc_wp['title'], en_wp['title'])
                        self.assertNotEqual(loc_wp['summary'], en_wp['summary'])
                        self.assertNotEqual(loc_wp['walking_cue'], en_wp['walking_cue'])
                        self.assertNotEqual(loc_wp['script'], en_wp['script'])
                        if loc != 'zh':
                            self.assertNotEqual(loc_wp['insider_fact_or_story'], en_wp['insider_fact_or_story'])
                            self.assertNotEqual(loc_wp['family_kid_hook'], en_wp['family_kid_hook'])
                            self.assertNotEqual(loc_wp['photo_spot_tip'], en_wp['photo_spot_tip'])

        # Secondary (non-flagship) tours across all 4 waves support en & zh natively, and fall back safely to en
        secondary_samples = (
            'tour_bj_temple_of_heaven',
            'tour_cd_wuhou_jinli',
            'tour_gz_chen_clan_hall',
            'tour_hz_lingyin_feilaifeng',
            'tour_su_pingjiang_suzhou_museum',
            'tour_cq_liziba_eling',
            'tour_gl_yangshuo_yulong',
            'tour_hk_harbour_tst',
            'tour_mo_taipa_coloane',
            'tour_nj_fuzimiao_qinhuai_keju',
            'tour_zjj_tianmen_skyway_999',
            'tour_lj_shuhe_tea_horse_road',
            'tour_hrb_songhua_ice_world',
        )
        for tid in secondary_samples:
            self.assertNotIn(tid, ag.FLAGSHIP_8LANG_TOUR_IDS)
            for loc in ag.FLAGSHIP_I18N_SIDECAR_LOCALES:
                t = ag.get_kb33_audio_tour(tid, locale=loc, is_unlocked=True)
                self.assertEqual(t['ui_locale'], loc)
                self.assertEqual(t['script_locale'], 'en')
                self.assertEqual(t['tts_locale'], 'en-US')
                self.assertTrue(t['is_script_fallback'])
                self.assertEqual(t['script_fallback_notice'], ag.KB33_SCRIPT_FALLBACK_NOTICE_I18N[loc])
                self.assertEqual(t['available_script_locales'], ['en', 'zh'])
            zh_t = ag.get_kb33_audio_tour(tid, locale='zh', is_unlocked=True)
            self.assertEqual(zh_t['script_locale'], 'zh')
            self.assertEqual(zh_t['tts_locale'], 'zh-CN')
            self.assertFalse(zh_t['is_script_fallback'])

        # Wave 4 Tianmen Mountain uses new walking_plus_cableway mobility mode with full 8-language labels
        for loc in ag.SUPPORTED_AUDIO_GUIDE_LOCALES:
            tm = ag.get_kb33_audio_tour('tour_zjj_tianmen_skyway_999', locale=loc, is_unlocked=True)
            self.assertEqual(tm['mobility_mode'], 'walking_plus_cableway')
            self.assertEqual(tm['mobility_label'], ag.KB33_MOBILITY_MODE_LABELS_I18N['walking_plus_cableway'][loc])

    def test_pr3768_p2_available_locales_no_vacuous_truth_on_empty_or_partial_sidecars(self):
        corpus = ag.load_kb33_audio_guide_corpus()
        tour = corpus.tours_by_id['tour_bj_forbidden_city']
        city_pack = corpus.city_packs['beijing']
        wp = tour.waypoints[0]

        # Empty dict MUST return ['en', 'zh'], NEVER vacuous-truth 8 locales!
        empty_tour = ag._serialize_kb33_tour(
            tour, city_pack, 'de', is_unlocked=True, include_waypoints=True, i18n_sidecars={}
        )
        self.assertEqual(empty_tour['available_script_locales'], ['en', 'zh'])
        self.assertEqual(empty_tour['waypoints'][0]['available_script_locales'], ['en', 'zh'])
        empty_wp = ag._serialize_kb33_waypoint(wp, 'de', is_unlocked=True, i18n_sidecars={})
        self.assertEqual(empty_wp['available_script_locales'], ['en', 'zh'])

        # Partial sidecar mapping (only 'de' present, missing es/fr/ja/ko/ru) MUST ALSO return ['en', 'zh']!
        partial = {'de': corpus.i18n_sidecars['de']}
        partial_tour = ag._serialize_kb33_tour(
            tour, city_pack, 'de', is_unlocked=True, include_waypoints=True, i18n_sidecars=partial
        )
        self.assertEqual(partial_tour['available_script_locales'], ['en', 'zh'])
        self.assertEqual(partial_tour['waypoints'][0]['available_script_locales'], ['en', 'zh'])

        # Full 6-sidecar mapping returns all 8 locales
        full_tour = ag._serialize_kb33_tour(
            tour, city_pack, 'de', is_unlocked=True, include_waypoints=True, i18n_sidecars=corpus.i18n_sidecars
        )
        self.assertEqual(full_tour['available_script_locales'], list(ag.SUPPORTED_AUDIO_GUIDE_LOCALES))
        self.assertEqual(full_tour['waypoints'][0]['available_script_locales'], list(ag.SUPPORTED_AUDIO_GUIDE_LOCALES))

    def test_traveler_copy_sanitization_and_sidecar_fail_closed_security(self):
        # Run full knowledge/audio-guides/validate_audio_guides.py in an isolated subprocess
        val_path = ROOT / 'knowledge/audio-guides/validate_audio_guides.py'
        completed = subprocess.run(
            [sys.executable, '-B', str(val_path)],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(completed.returncode, 0, msg=f'validator failed:\n{completed.stdout}\n{completed.stderr}')
        val_summary = json.loads(completed.stdout)
        self.assertEqual(val_summary['status'], 'PASS')
        self.assertEqual(val_summary['error_count'], 0)
        self.assertEqual(val_summary['packs_checked'], 20)
        self.assertEqual(val_summary['i18n_sidecars_checked'], 36)
        self.assertEqual(val_summary['flagship_8lang_tours'], 20)
        self.assertEqual(val_summary['total_tours'], 44)
        self.assertEqual(val_summary['total_waypoints'], 372)
        self.assertEqual(val_summary['total_localized_flagship_waypoints'], 1044)
        self.assertEqual(val_summary['total_wikidata_cc0_coords'], 186)

        # Verify ZERO internal codes, ZERO http://, ZERO OTA/commission links across all 8 locales × 39 tours
        internal_re = re.compile(
            r'(?:ADR-\d+|B11[0-9](?:-?[A-Z])?|\bKB\d+(?:-W\d)?\b|PR\s*#\d+|\bS[123]\b(?![0-9])|合规红线|医疗红线|\(G2C\)|\bCodex\b|主库|本卡|置信度|置\s*null|待复核)',
            re.IGNORECASE,
        )
        for loc in ag.SUPPORTED_AUDIO_GUIDE_LOCALES:
            tours = ag.list_kb33_audio_tours(locale=loc, is_unlocked=True, include_waypoints=True)
            self.assertEqual(len(tours), 44)
            for tour in tours:
                for fld in ('title', 'subtitle', 'ticket_notice', 'commercial_disclosure', 'start_point', 'end_point'):
                    self.assertIsNone(internal_re.search(tour[fld]), f'Leak in {tour["tour_id"]}.{fld} ({loc})')
                    self.assertNotIn('http://', tour[fld].lower())
                for wp in tour['waypoints']:
                    for fld in ('title', 'summary', 'walking_cue', 'script', 'insider_fact_or_story', 'family_kid_hook', 'photo_spot_tip'):
                        self.assertIsNone(internal_re.search(wp[fld]), f'Leak in {wp["waypoint_id"]}.{fld} ({loc})')
                        self.assertNotIn('http://', wp[fld].lower())

        # Symlinked sidecar, tampered i18n_sha256, and leaked internal code in Wave-4 sidecar ALL fail closed!
        src_root = ROOT / 'knowledge/audio-guides'
        with tempfile.TemporaryDirectory() as tmp:
            tmp_root = Path(tmp)

            # 1. Symlinked Wave-4 sidecar rejected via O_NOFOLLOW
            c_sym = tmp_root / 'sym_sidecar'
            shutil.copytree(src_root, c_sym)
            outside = tmp_root / 'outside_tier2_de.json'
            shutil.copy2(c_sym / 'audio-tier2-flagship.de.v1.json', outside)
            (c_sym / 'audio-tier2-flagship.de.v1.json').unlink()
            (c_sym / 'audio-tier2-flagship.de.v1.json').symlink_to(outside)
            with self.assertRaises(ag.AudioGuideError):
                ag.load_kb33_audio_guide_corpus(root=c_sym)

            # 2. Tampered i18n_sha256 in index.v1.json fails closed
            c_idx = tmp_root / 'bad_i18n_sha'
            shutil.copytree(src_root, c_idx)
            idx_p = c_idx / 'index.v1.json'
            idx_doc = json.loads(idx_p.read_text(encoding='utf-8'))
            idx_doc['i18n_sha256'] = '0' * 64
            idx_p.write_text(json.dumps(idx_doc), encoding='utf-8')
            with self.assertRaises(ag.AudioGuideError):
                ag.load_kb33_audio_guide_corpus(root=c_idx)

            # 3. Internal code injected into Wave-2 sidecar traveler copy fails closed
            c_leak = tmp_root / 'leak_sidecar'
            shutil.copytree(src_root, c_leak)
            (c_leak / 'index.v1.json').unlink()
            de_p = c_leak / 'audio-cdgzhz-flagship.de.v1.json'
            de_doc = json.loads(de_p.read_text(encoding='utf-8'))
            de_doc['tours'][0]['ticket_notice'] += ' (ADR-0018 KB47)'
            de_p.write_text(json.dumps(de_doc, ensure_ascii=False), encoding='utf-8')
            with self.assertRaises(ag.AudioGuideComplianceError):
                ag.load_kb33_audio_guide_corpus(root=c_leak, require_index=False)

    def test_deploy_dockerfile_and_build_py_package_all_40_v1_json_audio_guides(self):
        # 1. deploy/Dockerfile explicitly copies knowledge/audio-guides/*.v1.json before final uv sync
        dockerfile_lines = [line.strip() for line in (ROOT / 'deploy/Dockerfile').read_text(encoding='utf-8').splitlines()]
        copy_line = 'COPY knowledge/audio-guides/*.v1.json ./knowledge/audio-guides/'
        self.assertIn(copy_line, dockerfile_lines)
        self.assertLess(
            dockerfile_lines.index(copy_line),
            dockerfile_lines.index('RUN uv sync --locked --no-dev'),
        )

        # 2. deploy/build.py exported() allows only top-level *.v1.json inside knowledge/audio-guides
        self.assertTrue(exported('knowledge/audio-guides/index.v1.json'))
        self.assertTrue(exported('knowledge/audio-guides/nanjing-audio-guide.v1.json'))
        self.assertTrue(exported('knowledge/audio-guides/zhangjiajie-audio-guide.v1.json'))
        self.assertTrue(exported('knowledge/audio-guides/lijiang-audio-guide.v1.json'))
        self.assertTrue(exported('knowledge/audio-guides/harbin-audio-guide.v1.json'))
        self.assertTrue(exported('knowledge/audio-guides/audio-cdgzhz-flagship.de.v1.json'))
        self.assertTrue(exported('knowledge/audio-guides/audio-hkmacqgl-flagship.ja.v1.json'))
        self.assertTrue(exported('knowledge/audio-guides/audio-tier2-flagship.ru.v1.json'))
        self.assertFalse(exported('knowledge/audio-guides/README.md'))
        self.assertFalse(exported('knowledge/audio-guides/schema.json'))
        self.assertFalse(exported('knowledge/audio-guides/validate_audio_guides.py'))
        self.assertFalse(exported('knowledge/audio-guides/nested/foo.v1.json'))

        # 3. Simulated git repo with audio-guides committed exports ONLY all 40 *.v1.json via source_context()
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / 'repo'
            dest = Path(tmp) / 'context'
            repo.mkdir()
            dest.mkdir()
            subprocess.run(['git', 'init', '-q', str(repo)], check=True)
            audio_dir = repo / 'knowledge/audio-guides'
            audio_dir.mkdir(parents=True)
            expected_v1 = [
                'index.v1.json',
                *(f'{city}-audio-guide.v1.json' for city in ag.AUDIO_GUIDE_CITIES),
                *(
                    f'{prefix}.{lang}.v1.json'
                    for prefix, _ in ag.FLAGSHIP_I18N_SIDECAR_GROUPS
                    for lang in ag.FLAGSHIP_I18N_SIDECAR_LOCALES
                ),
            ]
            self.assertEqual(len(expected_v1), 57)
            for fname in expected_v1:
                shutil.copy2(ROOT / 'knowledge/audio-guides' / fname, audio_dir / fname)
            (audio_dir / 'README.md').write_text('non-runtime readme', encoding='utf-8')
            (audio_dir / 'validate_audio_guides.py').write_text('# non-runtime validator', encoding='utf-8')
            subprocess.run(['git', 'add', '.'], cwd=repo, check=True)
            subprocess.run(
                ['git', '-c', 'user.name=Test', '-c', 'user.email=test@example.invalid', 'commit', '-qm', 'audio'],
                cwd=repo,
                check=True,
            )

            source_context(repo, dest)
            exported_files = sorted(p.relative_to(dest).as_posix() for p in dest.rglob('*') if p.is_file())
            self.assertEqual(
                exported_files,
                sorted(f'knowledge/audio-guides/{fname}' for fname in expected_v1),
            )
            # Load full 20-city + 36-sidecar corpus directly from the exported production build context!
            exported_corpus = ag.load_kb33_audio_guide_corpus(root=dest / 'knowledge/audio-guides')
            self.assertEqual(len(exported_corpus.city_packs), 20)
            self.assertEqual(len(exported_corpus.tours), 44)
            self.assertEqual(len(exported_corpus.waypoints_by_id), 372)
            self.assertEqual(len(exported_corpus.geofence_stops), 186)
            self.assertEqual(len(exported_corpus.i18n_sidecars), 6)
            self.assertEqual(len(exported_corpus.i18n_sidecars['de'].waypoints_by_id), 174)

    def test_waved1_sz_xm_wh_true_8lang_no_fake_translation_and_cc0_alignment(self):
        corpus = ag.load_kb33_audio_guide_corpus()
        waved1_tours = (
            'tour_sz_futian_civic_bay',
            'tour_xm_kulangsu_harbour_heritage',
            'tour_wh_yellow_crane_chu_hankou',
        )
        cjk_re = re.compile(r'[\u4e00-\u9fff]')
        hangul_re = re.compile(r'[\uac00-\ud7af]')
        kana_re = re.compile(r'[\u3040-\u30ff]')
        cyrillic_re = re.compile(r'[\u0400-\u04ff]')

        for tid in waved1_tours:
            en_tour = ag.get_kb33_audio_tour(tid, locale='en', is_unlocked=True)
            self.assertEqual(len(en_tour['waypoints']), 7)
            for loc in ('de', 'es', 'fr', 'ja', 'ko', 'ru'):
                loc_tour = ag.get_kb33_audio_tour(tid, locale=loc, is_unlocked=True)
                self.assertFalse(loc_tour['is_script_fallback'])
                for en_wp, loc_wp in zip(en_tour['waypoints'], loc_tour['waypoints']):
                    script = loc_wp['script']
                    self.assertNotEqual(script, en_wp['script'])
                    self.assertGreaterEqual(len(script), 120)
                    if loc in ('de', 'es', 'fr', 'ko', 'ru'):
                        self.assertIsNone(cjk_re.search(script), f'CJK leak in {loc} {loc_wp["waypoint_id"]}')
                    if loc == 'ja':
                        self.assertIsNotNone(kana_re.search(script), f'Missing kana in ja {loc_wp["waypoint_id"]}')
                    if loc == 'ko':
                        self.assertIsNotNone(hangul_re.search(script), f'Missing hangul in ko {loc_wp["waypoint_id"]}')
                    if loc == 'ru':
                        self.assertIsNotNone(cyrillic_re.search(script), f'Missing cyrillic in ru {loc_wp["waypoint_id"]}')

        # Verify all non-null CC0 coordinates in Shenzhen/Xiamen/Wuhan match knowledge/places/*.v1.json
        for city in ('shenzhen', 'xiamen', 'wuhan'):
            places_doc = json.loads((ROOT / f'knowledge/places/{city}.v1.json').read_text(encoding='utf-8'))
            places_list = places_doc.get('places', places_doc.get('entries', []))
            by_id = {p['id']: p for p in places_list}
            for wp in corpus.city_packs[city].waypoints:
                self.assertIn(wp.place_id, by_id)
                if wp.coordinates is not None:
                    pl_loc = by_id[wp.place_id]['location']
                    self.assertAlmostEqual(wp.coordinates.lat, pl_loc['wgs84']['lat'], places=5)
                    self.assertAlmostEqual(wp.coordinates.lng, pl_loc['wgs84']['lng'], places=5)
                    self.assertEqual(wp.coordinates.source, f"wikidata:{pl_loc['wikidata_qid']}")

    def test_waved2_qingdao_sanya_true_8lang_and_cc0_coords(self):
        """Wave D-2: verify Qingdao & Sanya true 8-lang anti-template-translation and CC0 WGS-84 alignment."""
        corpus = ag.load_kb33_audio_guide_corpus()
        cjk_re = re.compile(r'[\u4e00-\u9fff]')

        for city, tour_id, expected_geo in (
            ('qingdao', 'tour_qd_old_town_coast', 3),
            ('sanya', 'tour_sy_tropical_coast_culture', 6),
        ):
            places_doc = json.loads((ROOT / f'knowledge/places/{city}.v1.json').read_text(encoding='utf-8'))
            places_by_id = {p['id']: p for p in places_doc['places']}

            pack = corpus.city_packs[city]
            geo_wps = [wp for wp in pack.waypoints if wp.coordinates is not None]
            self.assertEqual(len(geo_wps), expected_geo)
            for wp in geo_wps:
                assert wp.place_id is not None and wp.coordinates is not None
                place = places_by_id[wp.place_id]
                wgs = place['location']['wgs84']
                self.assertAlmostEqual(wp.coordinates.lat, wgs['lat'], places=6)
                self.assertAlmostEqual(wp.coordinates.lng, wgs['lng'], places=6)
                self.assertEqual(wp.coordinates.license, 'CC0-1.0')
                self.assertEqual(wp.coordinates.source, f"wikidata:{place['location']['wikidata_qid']}")

            en_tour = ag.get_kb33_audio_tour(tour_id, locale='en', is_unlocked=True)
            for loc in ag.FLAGSHIP_I18N_SIDECAR_LOCALES:
                loc_tour = ag.get_kb33_audio_tour(tour_id, locale=loc, is_unlocked=True)
                self.assertFalse(loc_tour['is_script_fallback'])
                for en_wp, loc_wp in zip(en_tour['waypoints'], loc_tour['waypoints']):
                    self.assertNotEqual(loc_wp['script'], en_wp['script'])
                    self.assertGreaterEqual(len(loc_wp['script']), 220)
                    if loc != 'ja':
                        self.assertIsNone(cjk_re.search(loc_wp['script']), f'CJK leak in {loc} {loc_wp["waypoint_id"]}')


if __name__ == '__main__':
    unittest.main()
