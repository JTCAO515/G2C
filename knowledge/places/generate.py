"""Generate the copies of the place library that ship with the server and the App (#1985, F-3).

`knowledge/places/<city>.v1.json` is the only source. From it:

* server copy: `backend/fact/cj_fact/places_<city>.v1.json`, byte-identical to the source;
* App copy: one slim file `ios/Modules/CJShell/Sources/CJLioUser/Resources/LioPlaces.v1.json` with what
  the App shows before it asks the server (names, aliases, GCJ-02 point, Amap id, a hotel's price band / star / accepts-foreigners flag, one-line
  intro, thumbnail).

Neither copy is edited by hand. `validate.py` checks them (byte for byte) and `validate.py --write`
rewrites them. A copy without a source (a city that was removed, or the App file when no city exists)
is stale too. The App copy is checked in the Python job because a PR that changes only knowledge/ does
not run the Swift job.
"""
from collections import namedtuple
import json
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import placeimages  # noqa: E402
import placelib  # noqa: E402

# LioHubPack accepts only these cities. One unsupported city would invalidate the whole pack.
APP_HUB_CITIES = frozenset(('beijing', 'shanghai', 'guangzhou', 'shenzhen', 'chengdu', 'chongqing'))
# LioPlaces.v1.json bundles only the 25 flagship cities so server-side 100-city expansion causes 0 App bundle bloat.
APP_BUNDLED_CITIES = frozenset(placelib.APP_BUNDLED_CITIES)

Layout = namedtuple('Layout', 'places_dir server_dir app_path images_path hubs_path required_hub_cities',
                    defaults=(None, None, frozenset()))
LAYOUT = Layout(
    placelib.PLACES_DIR,
    placelib.ROOT / 'backend/fact/cj_fact',
    placelib.ROOT / 'ios/Modules/CJShell/Sources/CJLioUser/Resources/LioPlaces.v1.json',
    placelib.PLACES_DIR / 'images/manifest.v1.json',
    placelib.ROOT / 'ios/Modules/CJShell/Sources/CJLioUser/Resources/LioTransportHubs.v1.json',
    APP_HUB_CITIES,
)
APP_KEYS = ('id', 'city', 'category', 'kind', 'tier', 'rank', 'name_zh', 'name_en', 'aliases_zh', 'aliases_en',
            'lat', 'lng', 'amap_id', 'price_band', 'star', 'accepts_foreigners', 'intro_short_zh', 'intro_short_en',
            'thumb')


# The App has typed consumers for these categories. Experience and service stay in the full server
# copy until the App supports those categories and their practical fields.
APP_CATEGORIES = ('attraction', 'food', 'shopping', 'hotel', 'hub')

# Server-only Batch-5, Batch-6 (Wave-2), Batch-7 (Wave-3 / Codex R7), and Batch-8 (Codex R17 / W4A) enrichment entries
# in App-bundled flagship cities kept out of LioPlaces.v1.json so the frozen 694-entry App bundle,
# 6 i18n sidecars, and App release footprint stay 0-diff (experience/service are already excluded by
# APP_CATEGORIES, and non-flagship cities by APP_BUNDLED_CITIES).
APP_EXCLUDED_IDS = frozenset((
    'pl_bj_wavec1_grand_hyatt_beijing',
    'pl_bj_wavec1_park_hyatt_beijing',
    'pl_bj_wavec1_siji_minfu_gugong',
    'pl_cd_wavec1_niccolo_chengdu',
    'pl_cd_wavec1_ritz_carlton_chengdu',
    'pl_cd_wavec1_wenshuyuan_xiangyuan_veg',
    'pl_cd_wavec1_wuhou_halal_huangcheng',
    'pl_cq_wavec1_abula_halal_cq',
    'pl_cq_wavec1_jw_marriott_cq',
    'pl_cq_wavec1_luohansi_veg',
    'pl_cq_wavec1_niccolo_chongqing',
    'pl_cq_wavec1_peijie_hotpot_jiefangbei',
    'pl_gz_wavec1_bing_sheng_zhujiang',
    'pl_gz_wavec1_four_seasons_gz',
    'pl_gz_wavec1_park_hyatt_gz',
    'pl_gz_wavec1_nurbostan_halal_huaisheng',
    'pl_gz_wavec1_yu_yue_he_fourseasons',
    'pl_hz_wavec1_conrad_hangzhou',
    'pl_hz_wavec1_courtyard_wulin',
    'pl_hz_wavec1_hubin28_hyatt',
    'pl_hz_wavec1_jw_marriott',
    'pl_hz_wavec1_waipojia_hubin',
    'pl_hz_wavec1_qingchun_pumen_veg',
    'pl_hz_wavec1_yijiaxian_halal',
    'pl_nj_wavec1_hilton_nanjing',
    'pl_nj_wavec1_jiangnanzao_shangri_la',
    'pl_nj_wavec1_jimin_si_veg',
    'pl_nj_wavec1_maxiangxing_halal',
    'pl_nj_wavec1_nanjing_dapaidang_deji',
    'pl_nj_wavec1_pullman_nanjing_lukou',
    'pl_nj_wavec1_westin_xuanwu',
    'pl_sh_wavec1_din_tai_fung_xintiandi',
    'pl_sh_wavec1_middle_house_shanghai',
    'pl_sh_wavec1_park_hyatt_shanghai',
    'pl_su_wavec1_deyelou_guanqian',
    'pl_su_wavec1_hyatt_regency_suzhou',
    'pl_su_wavec1_jin_hai_hua_su_mian',
    'pl_su_wavec1_marriott_suzhou',
    'pl_su_wavec1_niccolo_suzhou',
    'pl_su_wavec1_tongdexing_noodle',
    'pl_sz_wavec1_diandude_futian',
    'pl_sz_wavec1_pamir_halal',
    'pl_sz_wavec1_park_hyatt_shenzhen',
    'pl_sz_wavec1_qingchun_pumen_veg',
    'pl_sz_wavec1_runyuan_siji_coconut',
    'pl_sz_wavec1_shangri_la_nanshan',
    'pl_xa_wavec1_changan_dapaidang_saga',
    'pl_xa_wavec1_daxingshansi_veg',
    'pl_xa_wavec1_ritz_carlton_xian',
    'pl_xa_wavec1_w_xian',

    'pl_bj_beijing_beijing_gifts_fun',
    'pl_bj_beijing_w11f_hongbinlou',
    'pl_bj_beijing_w11f_kaorouji',
    'pl_bj_beijing_w11f_kaorouwan',
    'pl_bj_beijing_w11f_shaguoju',
    'pl_bj_beijing_w15s_nmc_east',
    'pl_bj_beijing_w15s_palace_jiaotai',
    'pl_bj_beijing_w33s_canal_post',
    'pl_bj_beijing_w33s_hongen_post',
    'pl_bj_beijing_w33s_season_post',
    'pl_bj_beijing_w37s_nikon_direct',
    'pl_bj_beijing_wangfujing_pek',
    'pl_cd_chengdu_florentia',
    'pl_cd_chengdu_parkson_chunxi',
    'pl_cd_chengdu_w15f_chen_zheng',
    'pl_cd_chengdu_w15f_liu_jingan',
    'pl_cd_chengdu_w15f_qin_tihua',
    'pl_cd_chengdu_w15f_tu_yerba',
    'pl_cd_chengdu_w15f_wu_potato',
    'pl_cd_chengdu_w15s_nikon_ifs',
    'pl_cd_chengdu_w15s_panda_post',
    'pl_cd_chengdu_w33f_minfeng',
    'pl_cd_chengdu_w7f_cafe_z',
    'pl_cd_chengdu_w7f_eight_hotpot',
    'pl_cd_chengdu_w7f_shang_palace',
    'pl_cd_chengdu_yanlord_duty_free',
    'pl_cq_chongqing_century_new_capital',
    'pl_cq_chongqing_department_store',
    'pl_cq_chongqing_florentia',
    'pl_cq_chongqing_north_paradise_walk',
    'pl_cq_chongqing_w15f_diaomei',
    'pl_cq_chongqing_w15f_lianfang',
    'pl_cq_chongqing_w15f_sifang',
    'pl_cq_chongqing_w15f_yu_shiqiaoping',
    'pl_cq_chongqing_w33f_jiaotong',
    'pl_cq_chongqing_w33f_qianyue',
    'pl_cq_chongqing_w33f_yangji',
    'pl_cq_chongqing_w33s_jiefangbei_post',
    'pl_cq_chongqing_w7f_yu_yue_xuan',
    'pl_dh_dunhuang_mogao_official_creative_yinju',
    'pl_dh_dunhuang_mogaoli_artisan_village',
    'pl_dh_dunhuang_p15_mesh',
    'pl_dh_dunhuang_shuju_bookstore_creative',
    'pl_dh_dunhuang_w25s_crescent_post',
    'pl_dh_dunhuang_w25s_feitian_post',
    'pl_dl_dali_aegean_mall',
    'pl_dl_dali_heqing_silver_town',
    'pl_dl_dali_w33s_oldtown_post',
    'pl_dl_dali_w86f_changjie',
    'pl_dl_dali_xiaguan_tuocha_museum',
    'pl_fs_foshan_florentia_village',
    'pl_fs_foshan_folk_art_society',
    'pl_fs_foshan_w87a_lingnan_market',
    'pl_fs_foshan_wangfujing_ziweigang',
    'pl_gl_guilin_w33s_xiangshan_post',
    'pl_gl_guilin_w7f_shang_palace',
    'pl_gz_guangzhou_grandbuy_beijing_road',
    'pl_gz_guangzhou_w15s_parc_watch',
    'pl_gz_guangzhou_w29s_nikon_jiecheng',
    'pl_gz_guangzhou_w37s_nikon_direct',
    'pl_gz_guangzhou_w7s_lv_tianhe',
    'pl_gz_guangzhou_wanguo_outlets',
    'pl_hrb_harbin_w11f_shang_palace',
    'pl_hrb_harbin_w15s_nikon_nanxun',
    'pl_hrb_harbin_w25f_kitchen',
    'pl_hrb_harbin_w25f_song',
    'pl_hs_huangshan_hukaiwen_ink_factory',
    'pl_hs_huangshan_instant_tax_refund_stores',
    'pl_hs_huangshan_liyang_in_lane',
    'pl_hs_huangshan_p15_baida_kicks',
    'pl_hs_huangshan_p15_yuping_xuan',
    'pl_hz_hangzhou_hgh_t4_duty_free',
    'pl_hz_hangzhou_westlake_66',
    'pl_jzg_jiuzhaigou_bianbian_ich_street',
    'pl_jzg_jiuzhaigou_huamei_meilihui_town',
    'pl_jzg_jiuzhaigou_p15_neighborhood_cafe',
    'pl_jzg_jiuzhaigou_xiangba_incense_embroidery_craft',
    'pl_km_kunming_w29s_longines_shuncheng',
    'pl_km_kunming_w37s_nikon_jiaweilong',
    'pl_km_kunming_w7f_yun_xiang',
    'pl_km_kunming_w7s_lv_spring_city',
    'pl_lj_lijiang_w25s_spruce_post',
    'pl_lj_lijiang_w7f_dian_xiang_guan',
    'pl_lj_lijiang_w7f_hi_fire',
    'pl_nj_nanjing_central_mall',
    'pl_nj_nanjing_golden_eagle_world',
    'pl_nj_nanjing_sasseur',
    'pl_nj_nanjing_w25s_ming_museum',
    'pl_nj_nanjing_w29s_apple_wonder',
    'pl_nj_nanjing_w33s_sun_post',
    'pl_nj_nanjing_w37s_nikon_guankang',
    'pl_qd_qingdao_w21s_rimowa_hisense',
    'pl_qd_qingdao_w29s_longines_direct',
    'pl_sh_shanghai_bicester',
    'pl_sh_shanghai_kerry_jingan',
    'pl_sh_shanghai_thousand_trees',
    'pl_sh_shanghai_w11f_nanxiang_old_town',
    'pl_sh_shanghai_w11f_xiandelai',
    'pl_sh_shanghai_w11f_xing_shen',
    'pl_sh_shanghai_w21f_kaisi',
    'pl_sh_shanghai_w21f_ruby',
    'pl_sh_shanghai_w21f_wangjiasha',
    'pl_sh_shanghai_w21f_yuelai',
    'pl_sh_shanghai_w21s_rimowa_kerry',
    'pl_sh_shanghai_w29f_aping',
    'pl_sh_shanghai_w29f_fengfeng',
    'pl_sh_shanghai_w29f_guangtou',
    'pl_sh_shanghai_w29f_guoji',
    'pl_sh_shanghai_w29f_jiemei',
    'pl_sh_shanghai_w29f_songyue',
    'pl_sh_shanghai_w29f_wuyuan',
    'pl_sh_shanghai_w29f_zhenniu',
    'pl_sh_shanghai_w33s_maritime_post',
    'pl_su_suzhou_matro_new_district',
    'pl_su_suzhou_w11f_caizhizhai',
    'pl_su_suzhou_w11f_huangtianyuan',
    'pl_su_suzhou_w11f_lugaojian',
    'pl_su_suzhou_w11f_yeshouhe',
    'pl_su_suzhou_w29s_apple_center',
    'pl_su_suzhou_yanlord_cangjie',
    'pl_sy_sanya_guomian',
    'pl_sy_sanya_htdf',
    'pl_sy_sanya_phoenix',
    'pl_sy_sanya_summer',
    'pl_sy_sanya_w33s_daxiaodongtian_post',
    'pl_sy_sanya_w7s_lv_haitang',
    'pl_sy_sanya_w88h_runyuan',
    'pl_sz_shenzhen_downtown_duty_free',
    'pl_sz_shenzhen_sun_plaza',
    'pl_sz_shenzhen_w15f_shang_garden',
    'pl_sz_shenzhen_w7s_apple_mixc',
    'pl_sz_shenzhen_w7s_lv_nanshan',
    'pl_tj_tianjin_florentia_village',
    'pl_tj_tianjin_riverside66',
    'pl_tj_tianjin_w11f_shang_palace',
    'pl_tj_tianjin_w11s_apple_riverside',
    'pl_tj_tianjin_w11s_yansha_airport',
    'pl_tj_tianjin_yangliuqing_studio',
    'pl_wh_wuhan_heartland_66',
    'pl_wh_wuhan_w15s_hubei_gallery',
    'pl_wh_wuhan_w21f_duoduo',
    'pl_wh_wuhan_w21f_gengshi',
    'pl_wh_wuhan_w25f_liji',
    'pl_wh_wuhan_w25f_shangpalace',
    'pl_wh_wuhan_w25f_xiaoqiu',
    'pl_wh_wuhan_w25f_yanji',
    'pl_wh_wuhan_w33f_chendayan',
    'pl_wh_wuhan_w33f_fangfang',
    'pl_wh_wuhan_w33f_xiong',
    'pl_wh_wuhan_w33f_zhao',
    'pl_wh_wuhan_wushang_dream_plaza',
    'pl_wh_wuhan_wushang_mall',
    'pl_xa_xian_mixc',
    'pl_xa_xian_qujiang_creative_valley',
    'pl_xa_xian_w15f_jiasan_beiyuanmen',
    'pl_xa_xian_w15f_jiasan_majia',
    'pl_xa_xian_w15f_qingyazhai_laodong',
    'pl_xa_xian_w25f_changan',
    'pl_xa_xian_w25f_maple',
    'pl_xa_xian_w29s_nikon_guokang',
    'pl_xa_xian_w33s_beilin_post',
    'pl_xa_xian_w33s_wall_post',
    'pl_xa_xian_w7f_tian_xiang_ge',
    'pl_xa_xian_w7f_yi_cafe',
    'pl_xm_xiamen_w21s_apple_sm',
    'pl_xm_xiamen_w7s_lv_hubin',
    'pl_zjj_zhangjiajie_brocade',
    'pl_zjj_zhangjiajie_hehuastore',
    'pl_zjj_zhangjiajie_lvdian',
    'pl_zjj_zhangjiajie_meini',
    'pl_zjj_zhangjiajie_royaldye',
    # Wave C-2 (Next-10 hot cities curated dining & hotels)
    'pl_gl_chongshan_rice_noodles',
    'pl_gl_chunji_roast_goose',
    'pl_gl_kali_mirch_yangshuo',
    'pl_gl_lijiang_waterfall_hotel',
    'pl_gl_yangshuo_mountain_retreat',
    'pl_hk_chi_lin_vegetarian',
    'pl_hk_cordis_hong_kong',
    'pl_hk_four_seasons_hk',
    'pl_hk_islamic_centre_canteen',
    'pl_hk_tim_ho_wan_fuk_wing',
    'pl_hrb_beilai_shun_halal',
    'pl_hrb_huamei_western',
    'pl_hrb_jw_marriott_harbin',
    'pl_hrb_laochujia_guobaorou',
    'pl_hrb_sofitel_harbin',
    'pl_lj_amayi_naxi',
    'pl_lj_hyatt_jinmao_lijiang',
    'pl_lj_pullman_lijiang',
    'pl_lj_yixiang_halal',
    'pl_lj_yunxueli_naxi',
    'pl_mo_albergue_1601',
    'pl_mo_loulan_halal',
    'pl_mo_mgm_cotai',
    'pl_mo_sofitel_macau',
    'pl_mo_wong_chi_kei_largo_senado',
    'pl_qd_chuange_fish_dumplings',
    'pl_qd_kaihai_seafood',
    'pl_qd_mgm_qingdao',
    'pl_qd_tsingtao_1903_bar',
    'pl_qd_westin_qingdao',
    'pl_sy_diadi_coconut_chicken',
    'pl_sy_edition_sanya',
    'pl_sy_huixin_halal',
    'pl_sy_mandarin_oriental_sanya',
    'pl_sy_qiongxiangge_hainan',
    'pl_wh_cai_lin_ji_hubuxiang',
    'pl_wh_guiyuan_vegetarian',
    'pl_wh_hujin_chu_cuisine',
    'pl_wh_shangri_la_wuhan',
    'pl_wh_westin_wuhan_wuchang',
    'pl_xm_linjia_minnan',
    'pl_xm_hualuxe_haicang',
    'pl_xm_nanputuo_vegetarian',
    'pl_xm_pan_pacific_xiamen',
    'pl_xm_yanyu_minnan',
    'pl_zjj_fu_zheng_yi_sanxiaguo',
    'pl_zjj_muslim_halal_wulingyuan',
    'pl_zjj_huatian_hotel',
    'pl_zjj_qinghe_jinjiang',
    'pl_zjj_tujia_suoxi_shanzhai',
    # RT-14 SSOT closure: 9 official-exclusive flagship-city places kept server-only so LioPlaces.v1.json stays 694 0-diff.
    'pl_bj_maozhuxi_jiniantang',
    'pl_bj_tiananmen',
    'pl_bj_tiananmen_guangchang',
    'pl_cd_sanxingdui_museum',
    'pl_hz_zhejiang_provincial_museum',
    'pl_nj_nanjing_massacre_memorial',
    'pl_nj_zhongshanling',
    'pl_sh_astronomy_museum',
    'pl_xm_xiamen_university',
))


def server_copy(layout, city):
    return layout.server_dir / f'places_{city}.v1.json'


def app_place(entry, thumb):
    location = entry['location']
    gcj02 = location.get('gcj02') if isinstance(location, dict) else None
    point = gcj02 if isinstance(gcj02, dict) else {'lat': None, 'lng': None}
    return {
        'id': entry['id'], 'city': entry['city'], 'category': entry['category'],
        'kind': entry['hub_type'] if entry['category'] == 'hub' else entry['subcategory'],
        'tier': entry['tier'], 'rank': entry['rank'],
        'name_zh': entry['name_zh'], 'name_en': entry['name_en'],
        'aliases_zh': entry['aliases_zh'], 'aliases_en': entry['aliases_en'],
        'lat': point['lat'], 'lng': point['lng'],
        'amap_id': location.get('amap_id') if isinstance(location, dict) else None,
        # Hotels only (null for every other category): "Stay" filters on these and intersects with Amap results.
        'price_band': entry.get('price_band'), 'star': entry.get('star'),
        'accepts_foreigners': entry.get('accepts_foreigners'),
        'intro_short_zh': entry.get('intro_short_zh'), 'intro_short_en': entry.get('intro_short_en'),
        'thumb': thumb,
    }


def render_app(docs, thumbs=None):
    """The App copy for bundled flagship cities; places are ordered city, category, rank (unranked last), id."""
    thumbs = thumbs or {}
    cities = list(placelib.APP_BUNDLED_CITIES)
    places = [
        app_place(entry, thumbs.get(entry['id']))
        for doc in docs if doc['city'] in APP_BUNDLED_CITIES
        for entry in doc['places']
        if entry['category'] in APP_CATEGORIES and entry['id'] not in APP_EXCLUDED_IDS
    ]
    places.sort(key=lambda p: (cities.index(p['city']), APP_CATEGORIES.index(p['category']), p['rank'] is None, p['rank'] or 0, p['id']))
    return json.dumps({'version': placelib.APP_VERSION, 'places': places}, ensure_ascii=False, separators=(',', ':')) + '\n'


HUBS_VERSION = 'g2c-transport-hubs.1'
HUBS_MAXIMUM_BYTES = 512 * 1024      # the App refuses a bigger pack whole
HUB_AIRPORT_CODE = re.compile(r'[A-Z]{3}')
HUB_KEYS = ('id', 'city', 'hub_type', 'name_zh', 'name_en', 'code', 'terminals', 'to_city_zh', 'to_city_en',
            'foreigner_tips_zh', 'foreigner_tips_en', 'official_url', 'checked_on')


def hub_place(entry):
    """One approved library hub as the 大交通 page reads it (snake_case, the library's own values)."""
    if entry['hub_type'] == 'airport':     # the App rejects the whole pack for an airport without an IATA code
        placelib._require(HUB_AIRPORT_CODE.fullmatch(entry['code'] or '') is not None, f'{entry["id"]}: an airport needs a 3-letter upper-case code for the App')
    terminals = entry['terminals']
    if terminals is not None:
        terminals = [{'name': t['name'], 'note_zh': t['note_zh'], 'note_en': t.get('note_en')} for t in terminals]
    values = {**entry, 'terminals': terminals}
    return {key: values[key] for key in HUB_KEYS}


def render_hubs(docs, required_cities=frozenset()):
    """The approved hubs copy once every required city has an approved hub."""
    cities, kinds = list(placelib.CITIES), ('airport', 'rail')
    hubs = [entry for doc in docs if doc['city'] in APP_HUB_CITIES for entry in doc['places']
            if entry['category'] == 'hub' and entry['review']['status'] == 'approved']
    if not hubs or required_cities - {hub['city'] for hub in hubs}:
        return None
    hubs.sort(key=lambda e: (cities.index(e['city']), kinds.index(e['hub_type']), e['rank'] is None, e['rank'] or 0, e['id']))
    text = json.dumps({'version': HUBS_VERSION, 'status': 'approved', 'places': [hub_place(e) for e in hubs]},
                      ensure_ascii=False, indent=1) + '\n'
    placelib._require(len(text.encode('utf-8')) <= HUBS_MAXIMUM_BYTES, f'the hubs copy is over {HUBS_MAXIMUM_BYTES} bytes; the App would refuse it')
    return text


def _is_generated_hubs(path):
    """True only for a pack this script made (it parses and says `approved`); a draft, a hand edit that does not parse
    or anything else at that path is the transport line's and is never reported as stale or removed."""
    try:
        return json.loads(path.read_text(encoding='utf-8')).get('status') == 'approved'
    except (OSError, ValueError, AttributeError):
        return False


def expected(layout=LAYOUT, thumbs=None):
    """{path: bytes} of every generated file, validating each source on the way (raises placelib.Invalid)."""
    if thumbs is None:  # thumbnail file names come from the image manifest, when there is one
        thumbs = placeimages.thumbs(layout.images_path) if layout.images_path and layout.images_path.is_file() else {}
    out, docs = {}, []
    for path in placelib.city_files(layout.places_dir):
        raw = path.read_bytes()
        doc = placelib.load_city(path, raw)
        _require_canonical(path, raw, doc)
        docs.append(doc)
        out[server_copy(layout, doc['city'])] = raw
    if any(
        entry['category'] in APP_CATEGORIES and entry['id'] not in APP_EXCLUDED_IDS
        for doc in docs if doc['city'] in APP_BUNDLED_CITIES
        for entry in doc['places']
    ):
        out[layout.app_path] = render_app(docs, thumbs).encode('utf-8')
    hubs = render_hubs(docs, layout.required_hub_cities) if layout.hubs_path else None
    if hubs is not None:
        out[layout.hubs_path] = hubs.encode('utf-8')
    return out


def _require_canonical(path, raw, doc):
    if raw != placelib.dumps(doc).encode('utf-8'):
        raise placelib.Invalid(f'{path.name} is not in canonical form; run knowledge/places/validate.py --write')


def stale(layout=LAYOUT, thumbs=None):
    """Generated files that are missing, different, or left over with no source."""
    want = expected(layout, thumbs)
    bad = [path for path, data in want.items() if not path.is_file() or path.read_bytes() != data]
    leftovers = [server_copy(layout, city) for city in placelib.CITIES
                 if server_copy(layout, city).is_file() and server_copy(layout, city) not in want]
    if layout.app_path.is_file() and layout.app_path not in want:
        leftovers.append(layout.app_path)
    if layout.hubs_path and layout.hubs_path.is_file() and layout.hubs_path not in want and _is_generated_hubs(layout.hubs_path):
        leftovers.append(layout.hubs_path)      # a generated pack without the required approved coverage
    return bad + leftovers


def write(layout=LAYOUT, thumbs=None):
    """Rewrite the canonical sources and every copy; remove copies that no longer have a source."""
    for path in placelib.city_files(layout.places_dir):
        doc = placelib.load_city(path)
        path.write_bytes(placelib.dumps(doc).encode('utf-8'))
    want = expected(layout, thumbs)
    for path, data in want.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    for path in stale(layout, thumbs):
        if path.is_file():
            path.unlink()
    return sorted(want)


if __name__ == '__main__':
    try:
        for written in write():
            print(f'wrote {written}')
    except placelib.Invalid as error:
        print(f'FAIL: {error}', file=sys.stderr)
        sys.exit(1)
