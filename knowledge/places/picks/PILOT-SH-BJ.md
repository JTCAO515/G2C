# Lio's Picks Pilot Content Pack — Shanghai & Beijing (`#3541`, Refs `#2392`)

- **Generated on**: `2026-12-23`
- **Base catalog**: `LioPlaces.v1.json` (`g2c-places-app.1`, **frozen** at 474 places, SHA-256 `fa2156717e3da37b63a5967efd3d7dbb3ace44a747c604e6e520d275ffa8eabe`) — kept byte-identical so the 5-language i18n sidecars and existing count/hash guards remain intact.
- **Hot-update schema**: `g2c-picks-overlay.1` payloads packaged inside Ed25519-signed `g2c.content.picks.1` per-city envelopes (`min_build: 105`, Build 103 key rejected).
- **Honesty policy**: Zero fabricated `verified_on` / `review_due_on` / `source_url` dates, zero `Verified by Lio` badges, zero fabricated hotel stars, and zero static price bands presented as live room rates. Every fact slot in v1 is explicitly `status: "unknown"`.

## 1. First-Edition Pilot Overlay Summary

| City | Overlay file | Core entries | `Lio Recommended` | Non-featured | Fact slots (`unknown`) | `Verified by Lio` | Bytes |
|---|---|---:|---:|---:|---:|---:|---:|
| `shanghai` | `knowledge/places/picks/shanghai.overlay.v1.json` | 32 | 13 | 19 | 36 | 0 | 8674 |
| `beijing` | `knowledge/places/picks/beijing.overlay.v1.json` | 49 | 21 | 28 | 68 | 0 | 14282 |

### Accepted `LioPlaces.v1.json` Breakdown (Current Baseline)

| City | Hotels | Food | Attractions | Core Total | Manifest AI Illustrations | Missing Images |
|---|---:|---:|---:|---:|---:|---:|
| `shanghai` | 2 | 1 | 29 | 32 | 4 | 28 |
| `beijing` | 3 | 8 | 38 | 49 | 13 | 36 |

## 2. Priority Candidate Backfill List for `#2392` Independent Review

None of the candidates below are promoted into `LioPlaces.v1.json` in this PR because all pending rows still have `amap_status: "not-run"`, `location: null`, and `address_source: null` on street-numbered addresses. Structured data lives in `knowledge/places/picks/pilot-sh-bj-candidates.v1.json`.

### Shanghai — Top 10 Priority Hotels

| ID | Chinese Name | English Name | Reference `price_band` | Sources | Door # | Key Blockers |
|---|---|---|---|---:|---|---|
| `pl_sh_aidixun` | 上海艾迪逊酒店 | The Shanghai EDITION | `>2000` | 4 | Yes | `missing_address_source, missing_amap_location, missing_images, missing_independent_review, missing_live_fact_verification` |
| `pl_sh_waitanhuaerdaofu` | 上海外滩华尔道夫酒店 | Waldorf Astoria Shanghai on the Bund | `>2000` | 4 | Yes | `missing_address_source, missing_amap_location, missing_images, missing_independent_review, missing_live_fact_verification` |
| `pl_sh_pudonglisi` | 上海浦东丽思卡尔顿酒店 | The Ritz-Carlton Shanghai, Pudong | `>2000` | 5 | Yes | `missing_address_source, missing_amap_location, missing_images, missing_independent_review, missing_live_fact_verification` |
| `pl_sh_waitanweisiting` | 上海外滩中心威斯汀大饭店 | The Westin Bund Center, Shanghai | `1000-2000` | 4 | Yes | `missing_address_source, missing_amap_location, missing_images, missing_independent_review, missing_live_fact_verification` |
| `pl_sh_mingtianwanhao` | 上海明天广场JW万豪酒店 | JW Marriott Hotel Shanghai at Tomorrow Square | `1000-2000` | 4 | Yes | `missing_address_source, missing_amap_location, missing_images, missing_independent_review, missing_live_fact_verification` |
| `pl_sh_yuyuanwanli` | 上海豫园万丽酒店 | Renaissance Shanghai Yu Garden Hotel | `1000-2000` | 4 | Yes | `missing_address_source, missing_amap_location, missing_images, missing_independent_review, missing_live_fact_verification` |
| `pl_sh_zhongshangongyuanwanli` | 上海龙之梦万丽酒店 | Renaissance Shanghai Zhongshan Park Hotel | `500-1000` | 4 | Yes | `missing_address_source, missing_amap_location, missing_images, missing_independent_review, missing_live_fact_verification` |
| `pl_sh_hongqiaojichangxierdun` | 上海虹桥国际机场希尔顿酒店 | Hilton Shanghai Hongqiao International Airport | `500-1000` | 7 | Yes | `missing_address_source, missing_amap_location, missing_images, missing_independent_review, missing_live_fact_verification` |
| `pl_sh_xuhuiwanfeng` | 上海徐家汇万豪万枫酒店 | Fairfield by Marriott Shanghai Xuhui Center | `500-1000` | 4 | Yes | `missing_address_source, missing_amap_location, missing_images, missing_independent_review, missing_live_fact_verification` |
| `pl_sh_jinganwanfeng` | 上海静安万枫酒店 | Fairfield by Marriott Shanghai Jingan | `<500` | 4 | Yes | `missing_address_source, missing_amap_location, missing_images, missing_independent_review, missing_live_fact_verification` |

### Shanghai — Top 10 Priority Food

| ID | Chinese Name | English Name | Sources | Door # | Key Blockers |
|---|---|---|---:|---|---|
| `pl_sh_sh_classical_fuyou_extra` | 上海老饭店（福佑路） | Shanghai Classical Restaurant | 2 | Yes | `missing_address_source, missing_amap_location, missing_images, missing_independent_review, missing_live_fact_verification` |
| `pl_sh_lvbolang_yuyuan_extra` | 绿波廊（豫园店） | Lu Bo Lang (Yu Garden) | 2 | No | `missing_amap_location, missing_images, missing_independent_review, missing_live_fact_verification` |
| `pl_sh_dahuchun_shanxi` | 大壶春（山西南路店） | Da Hu Chun (South Shanxi Road) | 2 | No | `missing_amap_location, missing_images, missing_independent_review, missing_live_fact_verification` |
| `pl_sh_hongchangxing_shanxi` | 洪长兴（山西南路店） | Hong Chang Xing (South Shanxi Road) | 3 | No | `missing_amap_location, missing_images, missing_independent_review, missing_live_fact_verification` |
| `pl_sh_longhua_susu` | 龙华素斋馆（龙华路） | Longhua Vegetarian Restaurant | 3 | Yes | `missing_address_source, missing_amap_location, missing_images, missing_independent_review, missing_live_fact_verification` |
| `pl_sh_yufosi_sushi` | 玉佛禅寺素食点 | Jade Buddha Temple Vegetarian Food | 3 | Yes | `missing_address_source, missing_amap_location, missing_images, missing_independent_review, missing_live_fact_verification` |
| `pl_sh_tapatapa_xian` | Tapa Tapa（西岸梦中心店） | Tapa Tapa (West Bund) | 2 | Yes | `missing_address_source, missing_amap_location, missing_images, missing_independent_review, missing_live_fact_verification` |
| `pl_sh_yixinzhai_yangpu` | 一心斋清真饭店 | Yi Xin Zhai Halal Restaurant | 4 | Yes | `missing_address_source, missing_amap_location, missing_images, missing_independent_review, missing_live_fact_verification` |
| `pl_sh_yelixiali_zhengda` | 耶里夏丽（正大广场店） | Yershari (Super Brand Mall) | 3 | No | `missing_amap_location, missing_images, missing_independent_review, missing_live_fact_verification` |
| `pl_sh_richard_guangyuan_extra` | 新利查西菜馆（广元路店） | Richard Restaurant (Guangyuan Road) | 2 | No | `missing_amap_location, missing_images, missing_independent_review, missing_live_fact_verification` |

### Beijing — Top 10 Priority Hotels

| ID | Chinese Name | English Name | Reference `price_band` | Sources | Door # | Key Blockers |
|---|---|---|---|---:|---|---|
| `pl_bj_wangfujingwenhuadongfang` | 北京王府井文华东方酒店 | Mandarin Oriental Wangfujing, Beijing | `>2000` | 5 | Yes | `missing_address_source, missing_amap_location, missing_images, missing_independent_review, missing_live_fact_verification` |
| `pl_bj_qianmenwenhuadongfang` | 北京前门文华东方酒店 | Mandarin Oriental Qianmen, Beijing | `>2000` | 4 | Yes | `missing_address_source, missing_amap_location, missing_images, missing_independent_review, missing_live_fact_verification` |
| `pl_bj_sanlitunzhouji` | 北京三里屯通盈中心洲际酒店 | InterContinental Beijing Sanlitun | `>2000` | 4 | Yes | `missing_address_source, missing_amap_location, missing_images, missing_independent_review, missing_live_fact_verification` |
| `pl_bj_ruiji` | 北京瑞吉酒店 | The St. Regis Beijing | `1000-2000` | 4 | Yes | `missing_address_source, missing_amap_location, missing_images, missing_independent_review, missing_live_fact_verification` |
| `pl_bj_wangfujingwanli` | 北京金茂万丽酒店 | Renaissance Beijing Wangfujing Hotel | `1000-2000` | 4 | Yes | `missing_address_source, missing_amap_location, missing_images, missing_independent_review, missing_live_fact_verification` |
| `pl_bj_fuliwanli` | 北京富力万丽酒店 | Renaissance Beijing Capital Hotel | `500-1000` | 5 | Yes | `missing_address_source, missing_amap_location, missing_images, missing_independent_review, missing_live_fact_verification` |
| `pl_bj_sanlitunfupeng` | 北京三里屯工体福朋喜来登酒店 | Four Points by Sheraton Beijing Sanlitun Workers Stadium | `500-1000` | 4 | Yes | `missing_address_source, missing_amap_location, missing_images, missing_independent_review, missing_live_fact_verification` |
| `pl_bj_shoudujichangxierdun` | 北京首都机场希尔顿酒店 | Hilton Beijing Capital Airport | `500-1000` | 5 | Yes | `missing_address_source, missing_amap_location, missing_images, missing_independent_review, missing_live_fact_verification` |
| `pl_bj_tiantandongmenxierdun` | 北京天坛东门站希尔顿花园酒店 | Hilton Garden Inn Beijing Temple of Heaven East Gate Station | `<500` | 4 | Yes | `missing_address_source, missing_amap_location, missing_images, missing_independent_review, missing_live_fact_verification` |
| `pl_bj_aotiwanfeng` | 北京奥体中心万枫酒店 | Fairfield by Marriott Beijing Olympic Sports Center | `<500` | 4 | Yes | `missing_address_source, missing_amap_location, missing_images, missing_independent_review, missing_live_fact_verification` |

### Beijing — Top 10 Priority Food

| ID | Chinese Name | English Name | Sources | Door # | Key Blockers |
|---|---|---|---:|---|---|
| `pl_bj_sijiminfu_gugong` | 四季民福烤鸭店（故宫店） | Siji Minfu (Forbidden City Branch) | 3 | Yes | `missing_address_source, missing_amap_location, missing_images, missing_independent_review, missing_live_fact_verification` |
| `pl_bj_donglaishun_apm` | 东来顺饭庄（北京APM总店） | Donglaishun Restaurant (Beijing APM) | 3 | Yes | `missing_address_source, missing_amap_location, missing_images, missing_independent_review, missing_live_fact_verification` |
| `pl_bj_manhengji_pinganli` | 满恒记（平安里西大街店） | Man Heng Ji (Ping'anli) | 3 | Yes | `missing_address_source, missing_amap_location, missing_images, missing_independent_review, missing_live_fact_verification` |
| `pl_bj_tianxingju_xianyukou` | 天兴居（鲜鱼口街店） | Tianxingju (Xianyukou) | 3 | Yes | `missing_address_source, missing_amap_location, missing_images, missing_independent_review, missing_live_fact_verification` |
| `pl_bj_lanzhai_gongti` | 兰斋 | Lamdre | 3 | Yes | `missing_address_source, missing_amap_location, missing_images, missing_independent_review, missing_live_fact_verification` |
| `pl_bj_huajiayiyuan_siheyuan` | 花家怡园（四合院旗舰店） | Hua's Restaurant (Siheyuan Flagship Store) | 2 | No | `missing_amap_location, missing_images, missing_independent_review, missing_live_fact_verification` |
| `pl_bj_jubaoyuan_niujie_extra` | 聚宝源（牛街店） | Jubaoyuan (Niujie) | 2 | Yes | `missing_address_source, missing_amap_location, missing_images, missing_independent_review, missing_live_fact_verification` |
| `pl_bj_kaorouji_houhai_extra` | 烤肉季饭庄（后海店） | Kaorouji (Houhai) | 2 | Yes | `missing_address_source, missing_amap_location, missing_images, missing_independent_review, missing_live_fact_verification` |
| `pl_bj_gongdelin_qianmen_extra` | 功德林素菜饭庄（前门店） | Gongdelin Vegetarian Restaurant (Qianmen) | 2 | No | `missing_amap_location, missing_images, missing_independent_review, missing_live_fact_verification` |
| `pl_bj_jing_peninsula_extra` | 王府半岛 JING 餐厅 | JING (The Peninsula Beijing) | 2 | No | `missing_amap_location, missing_images, missing_independent_review, missing_live_fact_verification` |

## 3. Image Asset Gap Checklist (for JT)

- `knowledge/places/images/manifest.v1.json` registers **199 AI-generated attraction illustrations** (`1600x1200` full + `512x512` `_thumb.png`), stored outside git per `knowledge/places/README.md`.
- Currently **0** `*_thumb.png` files are bundled under `ios/Modules/CJShell/Sources/CJLioUser/Resources/`.
- **Hotels**: **0** images across all accepted & candidate Shanghai/Beijing hotels.
- **Food**: **0** images across all accepted & candidate Shanghai/Beijing restaurants.

### Shanghai Image Status

- Manifest-registered attractions (4): `pl_sh_legaoleyuan`, `pl_sh_shangbo_dongguan`, `pl_sh_shangbo_renmin`, `pl_sh_yuyuan`
- Accepted hotels missing images (2): `pl_sh_putuomoxy`, `pl_sh_puxiwanyi`
- Accepted food missing images (1): `pl_sh_lanxin_jinxian`
- Accepted attractions missing images (25): `pl_sh_boli_bowuguan`, `pl_sh_changfeng_gongyuan`, `pl_sh_chengshi_guihua`, `pl_sh_chenshan`, `pl_sh_dangdai_yishu`, `pl_sh_dianying_bowuguan`, `pl_sh_dongfang_mingzhu`, `pl_sh_dongwuyuan`, `pl_sh_fengjing`, `pl_sh_gongqing_senlin`, `pl_sh_haiyang_shuizuguan`, `pl_sh_hanghai_bowuguan`, `pl_sh_long_meishuguan`, `pl_sh_luxun_gongyuan`, `pl_sh_moganshan_chuangyi`, `pl_sh_pudong_meishuguan`, `pl_sh_qibao`, `pl_sh_shanghai_guanfu`, `pl_sh_shanghai_keji`, `pl_sh_shanghai_lishi`, `pl_sh_shanghai_qiche`, `pl_sh_sheshan_tianwen`, `pl_sh_tianzifang`, `pl_sh_waitan`, `pl_sh_youzheng_bowuguan`

### Beijing Image Status

- Manifest-registered attractions (13): `pl_bj_badaling`, `pl_bj_cstm`, `pl_bj_ditan`, `pl_bj_dongwuyuan`, `pl_bj_gongwangfu`, `pl_bj_gugong`, `pl_bj_guojia_bowuguan`, `pl_bj_jingshan`, `pl_bj_laoshe_chaguan`, `pl_bj_mutianyu`, `pl_bj_shoudu_bowuguan`, `pl_bj_tianwenguan`, `pl_bj_xiangshan`
- Accepted hotels missing images (3): `pl_bj_haidianyalexuan`, `pl_bj_huaerdaofu`, `pl_bj_shoudujichangwanfeng`
- Accepted food missing images (8): `pl_bj_baikuilaohao_jiaodaokou`, `pl_bj_bianyifang_xianyukou`, `pl_bj_duyichu_qianmen`, `pl_bj_honglupisa_citywalk`, `pl_bj_huguosi_huguosijie`, `pl_bj_jingzhaoyin_yonghegong`, `pl_bj_kuqiao_citywalk`, `pl_bj_quanjude_qianmen`
- Accepted attractions missing images (25): `pl_bj_aolinpike`, `pl_bj_badachu`, `pl_bj_beihai`, `pl_bj_beijing_qiche`, `pl_bj_chaoyang_gongyuan`, `pl_bj_dajuesi`, `pl_bj_haiyangguan`, `pl_bj_huanghuacheng`, `pl_bj_kongmiao_guozijian`, `pl_bj_longtan`, `pl_bj_mingchengqiang`, `pl_bj_nanhai_elu`, `pl_bj_qianmen`, `pl_bj_simatai`, `pl_bj_taoranting`, `pl_bj_tiantan`, `pl_bj_yiheyuan`, `pl_bj_yuanboyuan`, `pl_bj_yuanlin_bowuguan`, `pl_bj_yuanmingyuan`, `pl_bj_yuyuantan`, `pl_bj_zhongshan_gongyuan`, `pl_bj_zhongyang_dianshita`, `pl_bj_zhoukoudian`, `pl_bj_zizhuyuan`

## 4. Packaging & Ed25519 Verification Commands

```bash
# Validate canonical pilot overlays + fact honesty + banned-copy hygiene
python3 -B scripts/picks_pilot_pack.py validate

# Cross-check candidate priority manifest against LioPlaces.v1.json, candidates, and image manifest
python3 -B scripts/picks_pilot_pack.py check-candidates

# Offline Ed25519 sign (private key seed MUST come from a 0600 FD 3, never argv/env or git)
python3 -B scripts/picks_pilot_pack.py pack --city shanghai --revision 1 \
  --issued-at <unix> --expires-at <unix> --out /path/to/shanghai.json --key-fd 3 3</path/to/b105.seed

# Verify signed envelope
python3 -B scripts/picks_pilot_pack.py verify --city shanghai \
  --envelope /path/to/shanghai.json --public-key-b64 <b64> --now <unix> --min-revision 1
```
