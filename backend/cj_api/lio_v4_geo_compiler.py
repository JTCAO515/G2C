"""G2C Build 109 (WS-2) — Deterministic GB/T 2260 + 8-Language Unified Geo Dictionary Compiler.

Compiles the authoritative nationwide PRC GB/T 2260 administrative division dataset (all 34
provincial-level regions, all 333 prefecture-level divisions, 4 direct-controlled municipalities,
HK/MO/TW mappings, and 32 provincially-administered county-level divisions) together with:
- 8-language display names & standardized aliases (`zh`, `en`, `ja`, `ko`, `fr`, `es`, `ru`, `de`),
- Historical / postal / Wade-Giles exonyms (`Canton`, `Peking`, `Amoy`, `Tsingtao`, `Sian`,
  `Nanking`, `Chunking`, `Chungking`, `Soochow`, `Hangchow`, `Chengtu`, `Tientsin`, `Swatow`, etc.),
- Compound route abbreviations (`广佛`, `京津`, `成渝`, `苏杭`, `厦泉`, `京津冀`, `沪杭`, `深港`,
  `珠澳`, `广深`, `厦漳泉`, `大丽香`, `长株潭`, `郑汴洛`, `青烟威`, etc.),
- Broad regions & provinces requiring narrowing (`广东`, `大湾区`, `江浙沪`, `川渝`, `潮汕`, `中国西部`,
  plus all non-municipality provinces/autonomous regions),
- Districts, famous counties, and sub-destination anchors with parent ownership (`顺德` -> `佛山`,
  `慕田峪` -> `北京`, `鼓浪屿` -> `厦门`, `九寨沟` -> `阿坝`, `阳朔` -> `桂林`, `乌镇`/`西塘` -> `嘉兴`,
  `宏村`/`黄山风景区` -> `黄山`, `凤凰古城` -> `湘西`, `平遥古城` -> `晋中`, `香格里拉` -> `迪庆`,
  `南海区黄岐` -> `佛山`, etc.),
- Homonymous districts/landmarks (`西湖区`/`西湖`, `长安区`/`长安`, `朝阳区`, `鼓楼区`, etc.),
- Protected street, hotel-brand, and transit-route spans (`北京路步行街`, `南京路步行街`, `广佛线`,
  `Shangri-La Hotel`, etc.).

Zero network calls (`$0`). Byte-deterministic output verified by SHA-256 content version.

CLI usage:
    python -B backend/cj_api/lio_v4_geo_compiler.py
    python -B backend/cj_api/lio_v4_geo_compiler.py --check
"""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import sys
from typing import Any, Mapping, Sequence
import unicodedata

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_OUTPUT_PATH = Path(__file__).resolve().with_name('geo_data') / 'gbt2260_catalog.v1.json'
PLACES_DIR = REPO_ROOT / 'knowledge' / 'places'
CITY_BOXES_PATH = PLACES_DIR / 'city-boxes.amap.json'

SUPPORTED_LOCALES: tuple[str, ...] = ('zh', 'en', 'ja', 'ko', 'fr', 'es', 'ru', 'de')
MUNICIPALITY_PROVINCE_PREFIXES: frozenset[str] = frozenset({'11', '12', '31', '50', '81', '82'})

# ---------------------------------------------------------------------------
# 1. Authoritative PRC GB/T 2260 Provincial-Level Divisions (All 34)
# ---------------------------------------------------------------------------
# Tuple: (adcode, full_zh, short_zh, en, is_municipality_or_sar, narrow_choices_zh)
_PROVINCES: tuple[tuple[str, str, str, str, bool, tuple[str, ...]], ...] = (
    ('110000', '北京市', '北京', 'Beijing', True, ()),
    ('120000', '天津市', '天津', 'Tianjin', True, ()),
    ('130000', '河北省', '河北', 'Hebei', False, ('石家庄＋保定', '秦皇岛＋承德')),
    ('140000', '山西省', '山西', 'Shanxi', False, ('太原＋平遥', '大同＋太原')),
    ('150000', '内蒙古自治区', '内蒙古', 'Inner Mongolia', False, ('呼和浩特＋包头', '呼伦贝尔＋满洲里')),
    ('210000', '辽宁省', '辽宁', 'Liaoning', False, ('沈阳＋大连', '大连＋丹东')),
    ('220000', '吉林省', '吉林', 'Jilin', False, ('长春＋吉林', '长春＋延边')),
    ('230000', '黑龙江省', '黑龙江', 'Heilongjiang', False, ('哈尔滨＋牡丹江', '哈尔滨＋齐齐哈尔')),
    ('310000', '上海市', '上海', 'Shanghai', True, ()),
    ('320000', '江苏省', '江苏', 'Jiangsu', False, ('南京＋苏州', '苏州＋扬州')),
    ('330000', '浙江省', '浙江', 'Zhejiang', False, ('杭州＋嘉兴', '杭州＋宁波')),
    ('340000', '安徽省', '安徽', 'Anhui', False, ('黄山＋合肥', '黄山＋宣城')),
    ('350000', '福建省', '福建', 'Fujian', False, ('厦门＋泉州', '福州＋厦门')),
    ('360000', '江西省', '江西', 'Jiangxi', False, ('南昌＋景德镇', '景德镇＋上饶')),
    ('370000', '山东省', '山东', 'Shandong', False, ('青岛＋济南', '青岛＋烟台')),
    ('410000', '河南省', '河南', 'Henan', False, ('洛阳＋开封', '郑州＋洛阳')),
    ('420000', '湖北省', '湖北', 'Hubei', False, ('武汉＋宜昌', '武汉＋恩施')),
    ('430000', '湖南省', '湖南', 'Hunan', False, ('长沙＋张家界', '张家界＋湘西')),
    ('440000', '广东省', '广东', 'Guangdong', False, ('广州＋佛山', '广州＋深圳')),
    ('450000', '广西壮族自治区', '广西', 'Guangxi', False, ('桂林＋南宁', '桂林＋北海')),
    ('460000', '海南省', '海南', 'Hainan', False, ('三亚＋海口', '三亚＋万宁')),
    ('500000', '重庆市', '重庆', 'Chongqing', True, ()),
    ('510000', '四川省', '四川', 'Sichuan', False, ('成都＋乐山', '成都＋阿坝')),
    ('520000', '贵州省', '贵州', 'Guizhou', False, ('贵阳＋安顺', '贵阳＋黔东南')),
    ('530000', '云南省', '云南', 'Yunnan', False, ('昆明＋大理', '大理＋丽江')),
    ('540000', '西藏自治区', '西藏', 'Tibet', False, ('拉萨＋林芝', '拉萨＋日喀则')),
    ('610000', '陕西省', '陕西', 'Shaanxi', False, ('西安＋咸阳', '西安＋延安')),
    ('620000', '甘肃省', '甘肃', 'Gansu', False, ('兰州＋酒泉', '张掖＋酒泉')),
    ('630000', '青海省', '青海', 'Qinghai', False, ('西宁＋海北', '西宁＋海西')),
    ('640000', '宁夏回族自治区', '宁夏', 'Ningxia', False, ('银川＋中卫', '银川＋吴忠')),
    ('650000', '新疆维吾尔自治区', '新疆', 'Xinjiang', False, ('乌鲁木齐＋伊犁', '乌鲁木齐＋喀什')),
    ('710000', '台湾省', '台湾', 'Taiwan', False, ('台北＋高雄', '台北＋花莲')),
    ('810000', '香港特别行政区', '香港', 'Hong Kong', True, ()),
    ('820000', '澳门特别行政区', '澳门', 'Macau', True, ()),
)

# ---------------------------------------------------------------------------
# 2. Complete GB/T 2260 City / Prefecture / Autonomous Prefecture / League /
#    Municipality / SAR / Provincially-Administered County-Level List (372)
# ---------------------------------------------------------------------------
# Tuple: (adcode, official_zh, short_zh, level)
# level: 'municipality' | 'sar' | 'region_tw' | 'prefecture' | 'prov_county'
_GB2260_CITIES: tuple[tuple[str, str, str, str], ...] = (
    # 11 Beijing
    ('110000', '北京市', '北京', 'municipality'),
    # 12 Tianjin
    ('120000', '天津市', '天津', 'municipality'),
    # 13 Hebei (11)
    ('130100', '石家庄市', '石家庄', 'prefecture'),
    ('130200', '唐山市', '唐山', 'prefecture'),
    ('130300', '秦皇岛市', '秦皇岛', 'prefecture'),
    ('130400', '邯郸市', '邯郸', 'prefecture'),
    ('130500', '邢台市', '邢台', 'prefecture'),
    ('130600', '保定市', '保定', 'prefecture'),
    ('130700', '张家口市', '张家口', 'prefecture'),
    ('130800', '承德市', '承德', 'prefecture'),
    ('130900', '沧州市', '沧州', 'prefecture'),
    ('131000', '廊坊市', '廊坊', 'prefecture'),
    ('131100', '衡水市', '衡水', 'prefecture'),
    # 14 Shanxi (11)
    ('140100', '太原市', '太原', 'prefecture'),
    ('140200', '大同市', '大同', 'prefecture'),
    ('140300', '阳泉市', '阳泉', 'prefecture'),
    ('140400', '长治市', '长治', 'prefecture'),
    ('140500', '晋城市', '晋城', 'prefecture'),
    ('140600', '朔州市', '朔州', 'prefecture'),
    ('140700', '晋中市', '晋中', 'prefecture'),
    ('140800', '运城市', '运城', 'prefecture'),
    ('140900', '忻州市', '忻州', 'prefecture'),
    ('141000', '临汾市', '临汾', 'prefecture'),
    ('141100', '吕梁市', '吕梁', 'prefecture'),
    # 15 Inner Mongolia (12)
    ('150100', '呼和浩特市', '呼和浩特', 'prefecture'),
    ('150200', '包头市', '包头', 'prefecture'),
    ('150300', '乌海市', '乌海', 'prefecture'),
    ('150400', '赤峰市', '赤峰', 'prefecture'),
    ('150500', '通辽市', '通辽', 'prefecture'),
    ('150600', '鄂尔多斯市', '鄂尔多斯', 'prefecture'),
    ('150700', '呼伦贝尔市', '呼伦贝尔', 'prefecture'),
    ('150800', '巴彦淖尔市', '巴彦淖尔', 'prefecture'),
    ('150900', '乌兰察布市', '乌兰察布', 'prefecture'),
    ('152200', '兴安盟', '兴安盟', 'prefecture'),
    ('152500', '锡林郭勒盟', '锡林郭勒', 'prefecture'),
    ('152900', '阿拉善盟', '阿拉善', 'prefecture'),
    # 21 Liaoning (14)
    ('210100', '沈阳市', '沈阳', 'prefecture'),
    ('210200', '大连市', '大连', 'prefecture'),
    ('210300', '鞍山市', '鞍山', 'prefecture'),
    ('210400', '抚顺市', '抚顺', 'prefecture'),
    ('210500', '本溪市', '本溪', 'prefecture'),
    ('210600', '丹东市', '丹东', 'prefecture'),
    ('210700', '锦州市', '锦州', 'prefecture'),
    ('210800', '营口市', '营口', 'prefecture'),
    ('210900', '阜新市', '阜新', 'prefecture'),
    ('211000', '辽阳市', '辽阳', 'prefecture'),
    ('211100', '盘锦市', '盘锦', 'prefecture'),
    ('211200', '铁岭市', '铁岭', 'prefecture'),
    ('211300', '朝阳市', '朝阳', 'prefecture'),
    ('211400', '葫芦岛市', '葫芦岛', 'prefecture'),
    # 22 Jilin (9)
    ('220100', '长春市', '长春', 'prefecture'),
    ('220200', '吉林市', '吉林市', 'prefecture'),
    ('220300', '四平市', '四平', 'prefecture'),
    ('220400', '辽源市', '辽源', 'prefecture'),
    ('220500', '通化市', '通化', 'prefecture'),
    ('220600', '白山市', '白山', 'prefecture'),
    ('220700', '松原市', '松原', 'prefecture'),
    ('220800', '白城市', '白城', 'prefecture'),
    ('222400', '延边朝鲜族自治州', '延边', 'prefecture'),
    # 23 Heilongjiang (13)
    ('230100', '哈尔滨市', '哈尔滨', 'prefecture'),
    ('230200', '齐齐哈尔市', '齐齐哈尔', 'prefecture'),
    ('230300', '鸡西市', '鸡西', 'prefecture'),
    ('230400', '鹤岗市', '鹤岗', 'prefecture'),
    ('230500', '双鸭山市', '双鸭山', 'prefecture'),
    ('230600', '大庆市', '大庆', 'prefecture'),
    ('230700', '伊春市', '伊春', 'prefecture'),
    ('230800', '佳木斯市', '佳木斯', 'prefecture'),
    ('230900', '七台河市', '七台河', 'prefecture'),
    ('231000', '牡丹江市', '牡丹江', 'prefecture'),
    ('231100', '黑河市', '黑河', 'prefecture'),
    ('231200', '绥化市', '绥化', 'prefecture'),
    ('232700', '大兴安岭地区', '大兴安岭', 'prefecture'),
    # 31 Shanghai
    ('310000', '上海市', '上海', 'municipality'),
    # 32 Jiangsu (13)
    ('320100', '南京市', '南京', 'prefecture'),
    ('320200', '无锡市', '无锡', 'prefecture'),
    ('320300', '徐州市', '徐州', 'prefecture'),
    ('320400', '常州市', '常州', 'prefecture'),
    ('320500', '苏州市', '苏州', 'prefecture'),
    ('320600', '南通市', '南通', 'prefecture'),
    ('320700', '连云港市', '连云港', 'prefecture'),
    ('320800', '淮安市', '淮安', 'prefecture'),
    ('320900', '盐城市', '盐城', 'prefecture'),
    ('321000', '扬州市', '扬州', 'prefecture'),
    ('321100', '镇江市', '镇江', 'prefecture'),
    ('321200', '泰州市', '泰州', 'prefecture'),
    ('321300', '宿迁市', '宿迁', 'prefecture'),
    # 33 Zhejiang (11)
    ('330100', '杭州市', '杭州', 'prefecture'),
    ('330200', '宁波市', '宁波', 'prefecture'),
    ('330300', '温州市', '温州', 'prefecture'),
    ('330400', '嘉兴市', '嘉兴', 'prefecture'),
    ('330500', '湖州市', '湖州', 'prefecture'),
    ('330600', '绍兴市', '绍兴', 'prefecture'),
    ('330700', '金华市', '金华', 'prefecture'),
    ('330800', '衢州市', '衢州', 'prefecture'),
    ('330900', '舟山市', '舟山', 'prefecture'),
    ('331000', '台州市', '台州', 'prefecture'),
    ('331100', '丽水市', '丽水', 'prefecture'),
    # 34 Anhui (16)
    ('340100', '合肥市', '合肥', 'prefecture'),
    ('340200', '芜湖市', '芜湖', 'prefecture'),
    ('340300', '蚌埠市', '蚌埠', 'prefecture'),
    ('340400', '淮南市', '淮南', 'prefecture'),
    ('340500', '马鞍山市', '马鞍山', 'prefecture'),
    ('340600', '淮北市', '淮北', 'prefecture'),
    ('340700', '铜陵市', '铜陵', 'prefecture'),
    ('340800', '安庆市', '安庆', 'prefecture'),
    ('341000', '黄山市', '黄山', 'prefecture'),
    ('341100', '滁州市', '滁州', 'prefecture'),
    ('341200', '阜阳市', '阜阳', 'prefecture'),
    ('341300', '宿州市', '宿州', 'prefecture'),
    ('341500', '六安市', '六安', 'prefecture'),
    ('341600', '亳州市', '亳州', 'prefecture'),
    ('341700', '池州市', '池州', 'prefecture'),
    ('341800', '宣城市', '宣城', 'prefecture'),
    # 35 Fujian (9)
    ('350100', '福州市', '福州', 'prefecture'),
    ('350200', '厦门市', '厦门', 'prefecture'),
    ('350300', '莆田市', '莆田', 'prefecture'),
    ('350400', '三明市', '三明', 'prefecture'),
    ('350500', '泉州市', '泉州', 'prefecture'),
    ('350600', '漳州市', '漳州', 'prefecture'),
    ('350700', '南平市', '南平', 'prefecture'),
    ('350800', '龙岩市', '龙岩', 'prefecture'),
    ('350900', '宁德市', '宁德', 'prefecture'),
    # 36 Jiangxi (11)
    ('360100', '南昌市', '南昌', 'prefecture'),
    ('360200', '景德镇市', '景德镇', 'prefecture'),
    ('360300', '萍乡市', '萍乡', 'prefecture'),
    ('360400', '九江市', '九江', 'prefecture'),
    ('360500', '新余市', '新余', 'prefecture'),
    ('360600', '鹰潭市', '鹰潭', 'prefecture'),
    ('360700', '赣州市', '赣州', 'prefecture'),
    ('360800', '吉安市', '吉安', 'prefecture'),
    ('360900', '宜春市', '宜春', 'prefecture'),
    ('361000', '抚州市', '抚州', 'prefecture'),
    ('361100', '上饶市', '上饶', 'prefecture'),
    # 37 Shandong (16)
    ('370100', '济南市', '济南', 'prefecture'),
    ('370200', '青岛市', '青岛', 'prefecture'),
    ('370300', '淄博市', '淄博', 'prefecture'),
    ('370400', '枣庄市', '枣庄', 'prefecture'),
    ('370500', '东营市', '东营', 'prefecture'),
    ('370600', '烟台市', '烟台', 'prefecture'),
    ('370700', '潍坊市', '潍坊', 'prefecture'),
    ('370800', '济宁市', '济宁', 'prefecture'),
    ('370900', '泰安市', '泰安', 'prefecture'),
    ('371000', '威海市', '威海', 'prefecture'),
    ('371100', '日照市', '日照', 'prefecture'),
    ('371300', '临沂市', '临沂', 'prefecture'),
    ('371400', '德州市', '德州', 'prefecture'),
    ('371500', '聊城市', '聊城', 'prefecture'),
    ('371600', '滨州市', '滨州', 'prefecture'),
    ('371700', '菏泽市', '菏泽', 'prefecture'),
    # 41 Henan (17 + 1)
    ('410100', '郑州市', '郑州', 'prefecture'),
    ('410200', '开封市', '开封', 'prefecture'),
    ('410300', '洛阳市', '洛阳', 'prefecture'),
    ('410400', '平顶山市', '平顶山', 'prefecture'),
    ('410500', '安阳市', '安阳', 'prefecture'),
    ('410600', '鹤壁市', '鹤壁', 'prefecture'),
    ('410700', '新乡市', '新乡', 'prefecture'),
    ('410800', '焦作市', '焦作', 'prefecture'),
    ('410900', '濮阳市', '濮阳', 'prefecture'),
    ('411000', '许昌市', '许昌', 'prefecture'),
    ('411100', '漯河市', '漯河', 'prefecture'),
    ('411200', '三门峡市', '三门峡', 'prefecture'),
    ('411300', '南阳市', '南阳', 'prefecture'),
    ('411400', '商丘市', '商丘', 'prefecture'),
    ('411500', '信阳市', '信阳', 'prefecture'),
    ('411600', '周口市', '周口', 'prefecture'),
    ('411700', '驻马店市', '驻马店', 'prefecture'),
    ('419001', '济源市', '济源', 'prov_county'),
    # 42 Hubei (13 + 4)
    ('420100', '武汉市', '武汉', 'prefecture'),
    ('420200', '黄石市', '黄石', 'prefecture'),
    ('420300', '十堰市', '十堰', 'prefecture'),
    ('420500', '宜昌市', '宜昌', 'prefecture'),
    ('420600', '襄阳市', '襄阳', 'prefecture'),
    ('420700', '鄂州市', '鄂州', 'prefecture'),
    ('420800', '荆门市', '荆门', 'prefecture'),
    ('420900', '孝感市', '孝感', 'prefecture'),
    ('421000', '荆州市', '荆州', 'prefecture'),
    ('421100', '黄冈市', '黄冈', 'prefecture'),
    ('421200', '咸宁市', '咸宁', 'prefecture'),
    ('421300', '随州市', '随州', 'prefecture'),
    ('422800', '恩施土家族苗族自治州', '恩施', 'prefecture'),
    ('429004', '仙桃市', '仙桃', 'prov_county'),
    ('429005', '潜江市', '潜江', 'prov_county'),
    ('429006', '天门市', '天门', 'prov_county'),
    ('429021', '神农架林区', '神农架', 'prov_county'),
    # 43 Hunan (14)
    ('430100', '长沙市', '长沙', 'prefecture'),
    ('430200', '株洲市', '株洲', 'prefecture'),
    ('430300', '湘潭市', '湘潭', 'prefecture'),
    ('430400', '衡阳市', '衡阳', 'prefecture'),
    ('430500', '邵阳市', '邵阳', 'prefecture'),
    ('430600', '岳阳市', '岳阳', 'prefecture'),
    ('430700', '常德市', '常德', 'prefecture'),
    ('430800', '张家界市', '张家界', 'prefecture'),
    ('430900', '益阳市', '益阳', 'prefecture'),
    ('431000', '郴州市', '郴州', 'prefecture'),
    ('431100', '永州市', '永州', 'prefecture'),
    ('431200', '怀化市', '怀化', 'prefecture'),
    ('431300', '娄底市', '娄底', 'prefecture'),
    ('433100', '湘西土家族苗族自治州', '湘西', 'prefecture'),
    # 44 Guangdong (21)
    ('440100', '广州市', '广州', 'prefecture'),
    ('440200', '韶关市', '韶关', 'prefecture'),
    ('440300', '深圳市', '深圳', 'prefecture'),
    ('440400', '珠海市', '珠海', 'prefecture'),
    ('440500', '汕头市', '汕头', 'prefecture'),
    ('440600', '佛山市', '佛山', 'prefecture'),
    ('440700', '江门市', '江门', 'prefecture'),
    ('440800', '湛江市', '湛江', 'prefecture'),
    ('440900', '茂名市', '茂名', 'prefecture'),
    ('441200', '肇庆市', '肇庆', 'prefecture'),
    ('441300', '惠州市', '惠州', 'prefecture'),
    ('441400', '梅州市', '梅州', 'prefecture'),
    ('441500', '汕尾市', '汕尾', 'prefecture'),
    ('441600', '河源市', '河源', 'prefecture'),
    ('441700', '阳江市', '阳江', 'prefecture'),
    ('441800', '清远市', '清远', 'prefecture'),
    ('441900', '东莞市', '东莞', 'prefecture'),
    ('442000', '中山市', '中山', 'prefecture'),
    ('445100', '潮州市', '潮州', 'prefecture'),
    ('445200', '揭阳市', '揭阳', 'prefecture'),
    ('445300', '云浮市', '云浮', 'prefecture'),
    # 45 Guangxi (14)
    ('450100', '南宁市', '南宁', 'prefecture'),
    ('450200', '柳州市', '柳州', 'prefecture'),
    ('450300', '桂林市', '桂林', 'prefecture'),
    ('450400', '梧州市', '梧州', 'prefecture'),
    ('450500', '北海市', '北海', 'prefecture'),
    ('450600', '防城港市', '防城港', 'prefecture'),
    ('450700', '钦州市', '钦州', 'prefecture'),
    ('450800', '贵港市', '贵港', 'prefecture'),
    ('450900', '玉林市', '玉林', 'prefecture'),
    ('451000', '百色市', '百色', 'prefecture'),
    ('451100', '贺州市', '贺州', 'prefecture'),
    ('451200', '河池市', '河池', 'prefecture'),
    ('451300', '来宾市', '来宾', 'prefecture'),
    ('451400', '崇左市', '崇左', 'prefecture'),
    # 46 Hainan (4 + 15)
    ('460100', '海口市', '海口', 'prefecture'),
    ('460200', '三亚市', '三亚', 'prefecture'),
    ('460300', '三沙市', '三沙', 'prefecture'),
    ('460400', '儋州市', '儋州', 'prefecture'),
    ('469001', '五指山市', '五指山', 'prov_county'),
    ('469002', '琼海市', '琼海', 'prov_county'),
    ('469005', '文昌市', '文昌', 'prov_county'),
    ('469006', '万宁市', '万宁', 'prov_county'),
    ('469007', '东方市', '东方市', 'prov_county'),
    ('469021', '定安县', '定安', 'prov_county'),
    ('469022', '屯昌县', '屯昌', 'prov_county'),
    ('469023', '澄迈县', '澄迈', 'prov_county'),
    ('469024', '临高县', '临高', 'prov_county'),
    ('469025', '白沙黎族自治县', '白沙', 'prov_county'),
    ('469026', '昌江黎族自治县', '昌江', 'prov_county'),
    ('469027', '乐东黎族自治县', '乐东', 'prov_county'),
    ('469028', '陵水黎族自治县', '陵水', 'prov_county'),
    ('469029', '保亭黎族苗族自治县', '保亭', 'prov_county'),
    ('469030', '琼中黎族苗族自治县', '琼中', 'prov_county'),
    # 50 Chongqing
    ('500000', '重庆市', '重庆', 'municipality'),
    # 51 Sichuan (21)
    ('510100', '成都市', '成都', 'prefecture'),
    ('510300', '自贡市', '自贡', 'prefecture'),
    ('510400', '攀枝花市', '攀枝花', 'prefecture'),
    ('510500', '泸州市', '泸州', 'prefecture'),
    ('510600', '德阳市', '德阳', 'prefecture'),
    ('510700', '绵阳市', '绵阳', 'prefecture'),
    ('510800', '广元市', '广元', 'prefecture'),
    ('510900', '遂宁市', '遂宁', 'prefecture'),
    ('511000', '内江市', '内江', 'prefecture'),
    ('511100', '乐山市', '乐山', 'prefecture'),
    ('511300', '南充市', '南充', 'prefecture'),
    ('511400', '眉山市', '眉山', 'prefecture'),
    ('511500', '宜宾市', '宜宾', 'prefecture'),
    ('511600', '广安市', '广安', 'prefecture'),
    ('511700', '达州市', '达州', 'prefecture'),
    ('511800', '雅安市', '雅安', 'prefecture'),
    ('511900', '巴中市', '巴中', 'prefecture'),
    ('512000', '资阳市', '资阳', 'prefecture'),
    ('513200', '阿坝藏族羌族自治州', '阿坝', 'prefecture'),
    ('513300', '甘孜藏族自治州', '甘孜', 'prefecture'),
    ('513400', '凉山彝族自治州', '凉山', 'prefecture'),
    # 52 Guizhou (9)
    ('520100', '贵阳市', '贵阳', 'prefecture'),
    ('520200', '六盘水市', '六盘水', 'prefecture'),
    ('520300', '遵义市', '遵义', 'prefecture'),
    ('520400', '安顺市', '安顺', 'prefecture'),
    ('520500', '毕节市', '毕节', 'prefecture'),
    ('520600', '铜仁市', '铜仁', 'prefecture'),
    ('522300', '黔西南布依族苗族自治州', '黔西南', 'prefecture'),
    ('522600', '黔东南苗族侗族自治州', '黔东南', 'prefecture'),
    ('522700', '黔南布依族苗族自治州', '黔南', 'prefecture'),
    # 53 Yunnan (16)
    ('530100', '昆明市', '昆明', 'prefecture'),
    ('530300', '曲靖市', '曲靖', 'prefecture'),
    ('530400', '玉溪市', '玉溪', 'prefecture'),
    ('530500', '保山市', '保山', 'prefecture'),
    ('530600', '昭通市', '昭通', 'prefecture'),
    ('530700', '丽江市', '丽江', 'prefecture'),
    ('530800', '普洱市', '普洱', 'prefecture'),
    ('530900', '临沧市', '临沧', 'prefecture'),
    ('532300', '楚雄彝族自治州', '楚雄', 'prefecture'),
    ('532500', '红河哈尼族彝族自治州', '红河', 'prefecture'),
    ('532600', '文山壮族苗族自治州', '文山', 'prefecture'),
    ('532800', '西双版纳傣族自治州', '西双版纳', 'prefecture'),
    ('532900', '大理白族自治州', '大理', 'prefecture'),
    ('533100', '德宏傣族景颇族自治州', '德宏', 'prefecture'),
    ('533300', '怒江傈僳族自治州', '怒江', 'prefecture'),
    ('533400', '迪庆藏族自治州', '迪庆', 'prefecture'),
    # 54 Tibet (7)
    ('540100', '拉萨市', '拉萨', 'prefecture'),
    ('540200', '日喀则市', '日喀则', 'prefecture'),
    ('540300', '昌都市', '昌都', 'prefecture'),
    ('540400', '林芝市', '林芝', 'prefecture'),
    ('540500', '山南市', '山南', 'prefecture'),
    ('540600', '那曲市', '那曲', 'prefecture'),
    ('542500', '阿里地区', '阿里', 'prefecture'),
    # 61 Shaanxi (10)
    ('610100', '西安市', '西安', 'prefecture'),
    ('610200', '铜川市', '铜川', 'prefecture'),
    ('610300', '宝鸡市', '宝鸡', 'prefecture'),
    ('610400', '咸阳市', '咸阳', 'prefecture'),
    ('610500', '渭南市', '渭南', 'prefecture'),
    ('610600', '延安市', '延安', 'prefecture'),
    ('610700', '汉中市', '汉中', 'prefecture'),
    ('610800', '榆林市', '榆林', 'prefecture'),
    ('610900', '安康市', '安康', 'prefecture'),
    ('611000', '商洛市', '商洛', 'prefecture'),
    # 62 Gansu (14)
    ('620100', '兰州市', '兰州', 'prefecture'),
    ('620200', '嘉峪关市', '嘉峪关', 'prefecture'),
    ('620300', '金昌市', '金昌', 'prefecture'),
    ('620400', '白银市', '白银', 'prefecture'),
    ('620500', '天水市', '天水', 'prefecture'),
    ('620600', '武威市', '武威', 'prefecture'),
    ('620700', '张掖市', '张掖', 'prefecture'),
    ('620800', '平凉市', '平凉', 'prefecture'),
    ('620900', '酒泉市', '酒泉', 'prefecture'),
    ('621000', '庆阳市', '庆阳', 'prefecture'),
    ('621100', '定西市', '定西', 'prefecture'),
    ('621200', '陇南市', '陇南', 'prefecture'),
    ('622900', '临夏回族自治州', '临夏', 'prefecture'),
    ('623000', '甘南藏族自治州', '甘南', 'prefecture'),
    # 63 Qinghai (8)
    ('630100', '西宁市', '西宁', 'prefecture'),
    ('630200', '海东市', '海东', 'prefecture'),
    ('632200', '海北藏族自治州', '海北州', 'prefecture'),
    ('632300', '黄南藏族自治州', '黄南州', 'prefecture'),
    ('632500', '海南藏族自治州', '海南州', 'prefecture'),
    ('632600', '果洛藏族自治州', '果洛', 'prefecture'),
    ('632700', '玉树藏族自治州', '玉树', 'prefecture'),
    ('632800', '海西蒙古族藏族自治州', '海西州', 'prefecture'),
    # 64 Ningxia (5)
    ('640100', '银川市', '银川', 'prefecture'),
    ('640200', '石嘴山市', '石嘴山', 'prefecture'),
    ('640300', '吴忠市', '吴忠', 'prefecture'),
    ('640400', '固原市', '固原', 'prefecture'),
    ('640500', '中卫市', '中卫', 'prefecture'),
    # 65 Xinjiang (14 + 12)
    ('650100', '乌鲁木齐市', '乌鲁木齐', 'prefecture'),
    ('650200', '克拉玛依市', '克拉玛依', 'prefecture'),
    ('650400', '吐鲁番市', '吐鲁番', 'prefecture'),
    ('650500', '哈密市', '哈密', 'prefecture'),
    ('652300', '昌吉回族自治州', '昌吉', 'prefecture'),
    ('652700', '博尔塔拉蒙古自治州', '博尔塔拉', 'prefecture'),
    ('652800', '巴音郭楞蒙古自治州', '巴音郭楞', 'prefecture'),
    ('652900', '阿克苏地区', '阿克苏', 'prefecture'),
    ('653000', '克孜勒苏柯尔克孜自治州', '克孜勒苏', 'prefecture'),
    ('653100', '喀什地区', '喀什', 'prefecture'),
    ('653200', '和田地区', '和田', 'prefecture'),
    ('654000', '伊犁哈萨克自治州', '伊犁', 'prefecture'),
    ('654200', '塔城地区', '塔城', 'prefecture'),
    ('654300', '阿勒泰地区', '阿勒泰', 'prefecture'),
    ('659001', '石河子市', '石河子', 'prov_county'),
    ('659002', '阿拉尔市', '阿拉尔', 'prov_county'),
    ('659003', '图木舒克市', '图木舒克', 'prov_county'),
    ('659004', '五家渠市', '五家渠', 'prov_county'),
    ('659005', '北屯市', '北屯市', 'prov_county'),
    ('659006', '铁门关市', '铁门关', 'prov_county'),
    ('659007', '双河市', '双河市', 'prov_county'),
    ('659008', '可克达拉市', '可克达拉', 'prov_county'),
    ('659009', '昆玉市', '昆玉市', 'prov_county'),
    ('659010', '胡杨河市', '胡杨河', 'prov_county'),
    ('659011', '新星市', '新星市', 'prov_county'),
    ('659012', '白杨市', '白杨市', 'prov_county'),
    # 71 Taiwan / 81 Hong Kong / 82 Macau
    ('710000', '台湾省', '台湾', 'region_tw'),
    ('810000', '香港特别行政区', '香港', 'sar'),
    ('820000', '澳门特别行政区', '澳门', 'sar'),
)

# ---------------------------------------------------------------------------
# 3. Curated 8-Locale Display Names, Exonyms, Aliases, Centers & Slugs
# ---------------------------------------------------------------------------
_CURATED_CITY_OVERRIDES: Mapping[str, Mapping[str, Any]] = {
    '110000': {
        'slug': 'beijing',
        'names': {'zh': '北京', 'en': 'Beijing', 'ja': '北京', 'ko': '베이징', 'fr': 'Pékin', 'es': 'Pekín', 'ru': 'Пекин', 'de': 'Peking'},
        'aliases': ('北京', '北京市', 'Beijing', 'Peking', 'Pékin', 'Pekín', 'ペキン', '베이징', '북경', 'Пекин', 'Пекина', 'Пекине', 'Пекину'),
        'center': (39.9042, 116.4074),
        'bbox': (39.40, 41.10, 115.40, 117.60),
        'core_bbox': (39.80, 40.02, 116.25, 116.52),
    },
    '120000': {
        'slug': 'tianjin',
        'names': {'zh': '天津', 'en': 'Tianjin', 'ja': '天津', 'ko': '톈진', 'fr': 'Tianjin', 'es': 'Tianjin', 'ru': 'Тяньцзинь', 'de': 'Tianjin'},
        'aliases': ('天津', '天津市', 'Tianjin', 'Tientsin', '톈진', '천진', 'Тяньцзинь'),
        'center': (39.0842, 117.2009),
    },
    '130100': {
        'slug': 'shijiazhuang',
        'names': {'zh': '石家庄', 'en': 'Shijiazhuang', 'ja': '石家荘', 'ko': '스자좡', 'fr': 'Shijiazhuang', 'es': 'Shijiazhuang', 'ru': 'Шицзячжуан', 'de': 'Shijiazhuang'},
        'aliases': ('石家庄', '石家庄市', '石家莊', '石家荘', 'Shijiazhuang', '스자좡', 'Шицзячжуан'),
        'center': (38.0428, 114.5149),
    },
    '140100': {
        'slug': 'taiyuan',
        'names': {'zh': '太原', 'en': 'Taiyuan', 'ja': '太原', 'ko': '타이위안', 'fr': 'Taiyuan', 'es': 'Taiyuan', 'ru': 'Тайюань', 'de': 'Taiyuan'},
        'aliases': ('太原', '太原市', 'Taiyuan', '타이위안', 'Тайюань'),
        'center': (37.8706, 112.5489),
    },
    '140700': {
        'slug': 'jinzhong',
        'names': {'zh': '晋中', 'en': 'Jinzhong', 'ja': '晋中', 'ko': '진중', 'fr': 'Jinzhong', 'es': 'Jinzhong', 'ru': 'Цзиньчжун', 'de': 'Jinzhong'},
        'aliases': ('晋中', '晋中市', '晉中', 'Jinzhong', '진중', 'Цзиньчжун'),
        'center': (37.6870, 112.7527),
    },
    '150100': {
        'slug': 'hohhot',
        'names': {'zh': '呼和浩特', 'en': 'Hohhot', 'ja': 'フフホト', 'ko': '후허하오터', 'fr': 'Hohhot', 'es': 'Hohhot', 'ru': 'Хух-Хото', 'de': 'Hohhot'},
        'aliases': ('呼和浩特', '呼和浩特市', 'Hohhot', 'Huhehaote', 'フフホト', '후허하오터', 'Хух-Хото'),
        'center': (40.8426, 111.7492),
    },
    '210100': {
        'slug': 'shenyang',
        'names': {'zh': '沈阳', 'en': 'Shenyang', 'ja': '瀋陽', 'ko': '선양', 'fr': 'Shenyang', 'es': 'Shenyang', 'ru': 'Шэньян', 'de': 'Shenyang'},
        'aliases': ('沈阳', '沈阳市', '瀋陽', 'Shenyang', 'Mukden', '선양', '심양', 'Шэньян'),
        'center': (41.8057, 123.4315),
    },
    '210200': {
        'slug': 'dalian',
        'names': {'zh': '大连', 'en': 'Dalian', 'ja': '大連', 'ko': '다롄', 'fr': 'Dalian', 'es': 'Dalian', 'ru': 'Далянь', 'de': 'Dalian'},
        'aliases': ('大连', '大连市', '大連', 'Dalian', 'Dairen', '다롄', '대련', 'Далянь'),
        'center': (38.9140, 121.6147),
    },
    '220100': {
        'slug': 'changchun',
        'names': {'zh': '长春', 'en': 'Changchun', 'ja': '長春', 'ko': '창춘', 'fr': 'Changchun', 'es': 'Changchun', 'ru': 'Чанчунь', 'de': 'Changchun'},
        'aliases': ('长春', '长春市', '長春', 'Changchun', '창춘', 'Чанчунь'),
        'center': (43.8171, 125.3235),
    },
    '230100': {
        'slug': 'harbin',
        'names': {'zh': '哈尔滨', 'en': 'Harbin', 'ja': 'ハルビン', 'ko': '하얼빈', 'fr': 'Harbin', 'es': 'Harbin', 'ru': 'Харбин', 'de': 'Harbin'},
        'aliases': ('哈尔滨', '哈尔滨市', '哈爾濱', 'Harbin', 'Haerbin', 'ハルビン', '하얼빈', 'Харбин', 'Харбине'),
        'center': (45.8038, 126.5349),
        'bbox': (44.05, 46.70, 125.70, 130.20),
        'core_bbox': (45.70, 45.82, 126.56, 126.72),
    },
    '230200': {
        'slug': 'qiqihar',
        'names': {'zh': '齐齐哈尔', 'en': 'Qiqihar', 'ja': 'チチハル', 'ko': '치치하얼', 'fr': 'Qiqihar', 'es': 'Qiqihar', 'ru': 'Цицикар', 'de': 'Qiqihar'},
        'aliases': ('齐齐哈尔', '齐齐哈尔市', 'Qiqihar', 'Tsitsihar'),
        'center': (47.3543, 123.9182),
    },
    '310000': {
        'slug': 'shanghai',
        'names': {'zh': '上海', 'en': 'Shanghai', 'ja': '上海', 'ko': '상하이', 'fr': 'Shanghai', 'es': 'Shanghái', 'ru': 'Шанхай', 'de': 'Shanghai'},
        'aliases': ('上海', '上海市', 'Shanghai', 'Shanghái', 'Shanghaï', 'Schanghai', 'シャンハイ', '상하이', '상해', 'Шанхай', 'Шанхае'),
        'center': (31.2304, 121.4737),
        'bbox': (30.65, 31.90, 120.85, 122.05),
        'core_bbox': (31.14, 31.32, 121.38, 121.58),
    },
    '320100': {
        'slug': 'nanjing',
        'names': {'zh': '南京', 'en': 'Nanjing', 'ja': '南京', 'ko': '난징', 'fr': 'Nankin', 'es': 'Nankín', 'ru': 'Нанкин', 'de': 'Nanjing'},
        'aliases': ('南京', '南京市', 'Nanjing', 'Nanking', 'Nankin', 'Nankín', '난징', '남경', 'Нанкин', 'Нанкине'),
        'center': (32.0603, 118.7969),
        'core_bbox': (32.00, 32.10, 118.74, 118.86),
    },
    '320200': {
        'slug': 'wuxi',
        'names': {'zh': '无锡', 'en': 'Wuxi', 'ja': '無錫', 'ko': '우시', 'fr': 'Wuxi', 'es': 'Wuxi', 'ru': 'Уси', 'de': 'Wuxi'},
        'aliases': ('无锡', '无锡市', '無錫', 'Wuxi', 'Wusih', '우시', 'Уси'),
        'center': (31.4912, 120.3119),
    },
    '320500': {
        'slug': 'suzhou',
        'names': {'zh': '苏州', 'en': 'Suzhou', 'ja': '蘇州', 'ko': '쑤저우', 'fr': 'Suzhou', 'es': 'Suzhou', 'ru': 'Сучжоу', 'de': 'Suzhou'},
        'aliases': ('苏州', '苏州市', '蘇州', 'Suzhou', 'Soochow', '쑤저우', 'Сучжоу'),
        'center': (31.2989, 120.5853),
        'core_bbox': (31.26, 31.36, 120.56, 120.68),
    },
    '330100': {
        'slug': 'hangzhou',
        'names': {'zh': '杭州', 'en': 'Hangzhou', 'ja': '杭州', 'ko': '항저우', 'fr': 'Hangzhou', 'es': 'Hangzhou', 'ru': 'Ханчжоу', 'de': 'Hangzhou'},
        'aliases': ('杭州', '杭州市', 'Hangzhou', 'Hangchow', '항저우', '항주', 'Ханчжоу'),
        'center': (30.2741, 120.1551),
        'core_bbox': (30.20, 30.33, 120.10, 120.24),
    },
    '330200': {
        'slug': 'ningbo',
        'names': {'zh': '宁波', 'en': 'Ningbo', 'ja': '寧波', 'ko': '닝보', 'fr': 'Ningbo', 'es': 'Ningbo', 'ru': 'Нинбо', 'de': 'Ningbo'},
        'aliases': ('宁波', '宁波市', '寧波', 'Ningbo', 'Ningpo', '닝보', 'Нинбо'),
        'center': (29.8683, 121.5440),
    },
    '330400': {
        'slug': 'jiaxing',
        'names': {'zh': '嘉兴', 'en': 'Jiaxing', 'ja': '嘉興', 'ko': '자싱', 'fr': 'Jiaxing', 'es': 'Jiaxing', 'ru': 'Цзясин', 'de': 'Jiaxing'},
        'aliases': ('嘉兴', '嘉兴市', '嘉興', 'Jiaxing', '자싱', 'Цзясин'),
        'center': (30.7461, 120.7555),
    },
    '340100': {
        'slug': 'hefei',
        'names': {'zh': '合肥', 'en': 'Hefei', 'ja': '合肥', 'ko': '허페이', 'fr': 'Hefei', 'es': 'Hefei', 'ru': 'Хэфэй', 'de': 'Hefei'},
        'aliases': ('合肥', '合肥市', 'Hefei', '허페이', 'Хэфэй'),
        'center': (31.8206, 117.2272),
    },
    '341000': {
        'slug': 'huangshan',
        'names': {'zh': '黄山', 'en': 'Huangshan', 'ja': '黄山', 'ko': '황산', 'fr': 'Huangshan', 'es': 'Huangshan', 'ru': 'Хуаншань', 'de': 'Huangshan'},
        'aliases': ('黄山', '黄山市', '黃山', 'Huangshan', '황산', 'Хуаншань'),
        'center': (29.7147, 118.3375),
    },
    '341300': {
        'slug': 'suzhou_ah',
        'names': {'zh': '宿州', 'en': 'Suzhou (Anhui)', 'ja': '宿州', 'ko': '쑤저우(안후이)', 'fr': 'Suzhou (Anhui)', 'es': 'Suzhou (Anhui)', 'ru': 'Сучжоу (Аньхой)', 'de': 'Suzhou (Anhui)'},
        'aliases': ('宿州', '宿州市'),
        'center': (33.6461, 116.9642),
    },
    '341500': {
        'slug': 'luan',
        'names': {'zh': '六安', 'en': "Lu'an", 'ja': '六安', 'ko': '루안', 'fr': "Lu'an", 'es': "Lu'an", 'ru': 'Луань', 'de': "Lu'an"},
        'aliases': ('六安', '六安市', "Lu'an", 'Luan'),
        'center': (31.7337, 116.5197),
    },
    '350100': {
        'slug': 'fuzhou',
        'names': {'zh': '福州', 'en': 'Fuzhou', 'ja': '福州', 'ko': '푸저우', 'fr': 'Fuzhou', 'es': 'Fuzhou', 'ru': 'Фучжоу', 'de': 'Fuzhou'},
        'aliases': ('福州', '福州市', 'Fuzhou', 'Foochow', '푸저우', 'Фучжоу'),
        'center': (26.0745, 119.2965),
    },
    '350200': {
        'slug': 'xiamen',
        'names': {'zh': '厦门', 'en': 'Xiamen', 'ja': 'アモイ', 'ko': '샤먼', 'fr': 'Xiamen', 'es': 'Xiamen', 'ru': 'Сямэнь', 'de': 'Xiamen'},
        'aliases': ('厦门', '厦门市', '廈門', 'Xiamen', 'Amoy', 'アモイ', '샤먼', 'Сямэнь'),
        'center': (24.4798, 118.0894),
        'core_bbox': (24.43, 24.53, 118.06, 118.17),
    },
    '350500': {
        'slug': 'quanzhou',
        'names': {'zh': '泉州', 'en': 'Quanzhou', 'ja': '泉州', 'ko': '취안저우', 'fr': 'Quanzhou', 'es': 'Quanzhou', 'ru': 'Цюаньчжоу', 'de': 'Quanzhou'},
        'aliases': ('泉州', '泉州市', 'Quanzhou', 'Zaytun', '취안저우', 'Цюаньчжоу'),
        'center': (24.8741, 118.6757),
    },
    '350600': {
        'slug': 'zhangzhou',
        'names': {'zh': '漳州', 'en': 'Zhangzhou', 'ja': '漳州', 'ko': '장저우', 'fr': 'Zhangzhou', 'es': 'Zhangzhou', 'ru': 'Чжанчжоу', 'de': 'Zhangzhou'},
        'aliases': ('漳州', '漳州市', 'Zhangzhou', '장저우', 'Чжанчжоу'),
        'center': (24.5130, 117.6471),
    },
    '360100': {
        'slug': 'nanchang',
        'names': {'zh': '南昌', 'en': 'Nanchang', 'ja': '南昌', 'ko': '난창', 'fr': 'Nanchang', 'es': 'Nanchang', 'ru': 'Наньчан', 'de': 'Nanchang'},
        'aliases': ('南昌', '南昌市', 'Nanchang', '난창', 'Наньчан'),
        'center': (28.6820, 115.8579),
    },
    '361000': {
        'slug': 'fuzhou_jx',
        'names': {'zh': '抚州', 'en': 'Fuzhou (Jiangxi)', 'ja': '撫州', 'ko': '푸저우(장시)', 'fr': 'Fuzhou (Jiangxi)', 'es': 'Fuzhou (Jiangxi)', 'ru': 'Фучжоу (Цзянси)', 'de': 'Fuzhou (Jiangxi)'},
        'aliases': ('抚州', '抚州市', '撫州'),
        'center': (27.9492, 116.3584),
    },
    '370100': {
        'slug': 'jinan',
        'names': {'zh': '济南', 'en': 'Jinan', 'ja': '済南', 'ko': '지난', 'fr': 'Jinan', 'es': 'Jinan', 'ru': 'Цзинань', 'de': 'Jinan'},
        # Avoid bare Korean '지난' ("last/past", e.g. "지난 주 베이징") hijacking normal Korean sentences.
        'aliases': ('济南', '济南市', '濟南', '済南', 'Jinan', 'Tsinan', '지난시', '제남', 'Цзинань'),
        'center': (36.6512, 117.1201),
    },
    '370200': {
        'slug': 'qingdao',
        'names': {'zh': '青岛', 'en': 'Qingdao', 'ja': '青島', 'ko': '칭다오', 'fr': 'Qingdao', 'es': 'Qingdao', 'ru': 'Циндао', 'de': 'Qingdao'},
        'aliases': ('青岛', '青岛市', '青島', 'Qingdao', 'Tsingtao', '칭다오', '청도', 'Циндао'),
        'center': (36.0671, 120.3826),
        'core_bbox': (36.04, 36.13, 120.30, 120.43),
    },
    '410100': {
        'slug': 'zhengzhou',
        'names': {'zh': '郑州', 'en': 'Zhengzhou', 'ja': '鄭州', 'ko': '정저우', 'fr': 'Zhengzhou', 'es': 'Zhengzhou', 'ru': 'Чжэнчжоу', 'de': 'Zhengzhou'},
        'aliases': ('郑州', '郑州市', '鄭州', 'Zhengzhou', '정저우', 'Чжэнчжоу'),
        'center': (34.7466, 113.6254),
    },
    '410200': {
        'slug': 'kaifeng',
        'names': {'zh': '开封', 'en': 'Kaifeng', 'ja': '開封', 'ko': '카이펑', 'fr': 'Kaifeng', 'es': 'Kaifeng', 'ru': 'Кайфэн', 'de': 'Kaifeng'},
        'aliases': ('开封', '开封市', '開封', 'Kaifeng', '카이펑', 'Кайфэн'),
        'center': (34.7972, 114.3076),
    },
    '410300': {
        'slug': 'luoyang',
        'names': {'zh': '洛阳', 'en': 'Luoyang', 'ja': '洛陽', 'ko': '뤄양', 'fr': 'Luoyang', 'es': 'Luoyang', 'ru': 'Лоян', 'de': 'Luoyang'},
        'aliases': ('洛阳', '洛阳市', '洛陽', 'Luoyang', 'Loyang', '뤄양', '낙양', 'Лоян'),
        'center': (34.6197, 112.4540),
    },
    '420100': {
        'slug': 'wuhan',
        'names': {'zh': '武汉', 'en': 'Wuhan', 'ja': '武漢', 'ko': '우한', 'fr': 'Wuhan', 'es': 'Wuhan', 'ru': 'Ухань', 'de': 'Wuhan'},
        'aliases': ('武汉', '武汉市', '武漢', 'Wuhan', 'Hankow', 'Hankou', '우한', 'Ухань'),
        'center': (30.5928, 114.3055),
    },
    '430100': {
        'slug': 'changsha',
        'names': {'zh': '长沙', 'en': 'Changsha', 'ja': '長沙', 'ko': '창사', 'fr': 'Changsha', 'es': 'Changsha', 'ru': 'Чанша', 'de': 'Changsha'},
        'aliases': ('长沙', '长沙市', '長沙', 'Changsha', '창사', 'Чанша'),
        'center': (28.2282, 112.9388),
    },
    '430800': {
        'slug': 'zhangjiajie',
        'names': {'zh': '张家界', 'en': 'Zhangjiajie', 'ja': '張家界', 'ko': '장자제', 'fr': 'Zhangjiajie', 'es': 'Zhangjiajie', 'ru': 'Чжанцзяцзе', 'de': 'Zhangjiajie'},
        'aliases': ('张家界', '张家界市', '張家界', 'Zhangjiajie', '장자제', '장가계', 'Чжанцзяцзе'),
        'center': (29.1171, 110.4792),
        'bbox': (28.85, 29.85, 109.65, 111.35),
        'core_bbox': (29.04, 29.18, 110.42, 110.55),
    },
    '433100': {
        'slug': 'xiangxi',
        'names': {'zh': '湘西', 'en': 'Xiangxi', 'ja': '湘西', 'ko': '샹시', 'fr': 'Xiangxi', 'es': 'Xiangxi', 'ru': 'Сянси', 'de': 'Xiangxi'},
        'aliases': ('湘西', '湘西州', '湘西土家族苗族自治州', 'Xiangxi', '샹시', 'Сянси'),
        'center': (28.3117, 109.7389),
    },
    '440100': {
        'slug': 'guangzhou',
        'names': {'zh': '广州', 'en': 'Guangzhou', 'ja': '広州', 'ko': '광저우', 'fr': 'Canton', 'es': 'Cantón', 'ru': 'Гуанчжоу', 'de': 'Guangzhou'},
        'aliases': ('广州', '广州市', '廣州', '広州', 'Guangzhou', 'Canton', 'Cantón', 'Kanton', '광저우', '광주', 'Гуанчжоу', 'Кантон'),
        'center': (23.1291, 113.2644),
        'bbox': (22.55, 23.95, 112.90, 114.10),
        'core_bbox': (23.07, 23.20, 113.21, 113.38),
    },
    '440300': {
        'slug': 'shenzhen',
        'names': {'zh': '深圳', 'en': 'Shenzhen', 'ja': '深圳', 'ko': '선전', 'fr': 'Shenzhen', 'es': 'Shenzhen', 'ru': 'Шэньчжэнь', 'de': 'Shenzhen'},
        'aliases': ('深圳', '深圳市', 'Shenzhen', 'シンセン', '선전', '심천', 'Шэньчжэнь'),
        'center': (22.5431, 114.0579),
        'bbox': (22.40, 22.90, 113.70, 114.65),
        'core_bbox': (22.49, 22.60, 113.90, 114.15),
    },
    '440400': {
        'slug': 'zhuhai',
        'names': {'zh': '珠海', 'en': 'Zhuhai', 'ja': '珠海', 'ko': '주하이', 'fr': 'Zhuhai', 'es': 'Zhuhai', 'ru': 'Чжухай', 'de': 'Zhuhai'},
        'aliases': ('珠海', '珠海市', 'Zhuhai', '주하이', 'Чжухай'),
        'center': (22.2707, 113.5767),
    },
    '440500': {
        'slug': 'shantou',
        'names': {'zh': '汕头', 'en': 'Shantou', 'ja': '汕頭', 'ko': '산터우', 'fr': 'Shantou', 'es': 'Shantou', 'ru': 'Шаньтоу', 'de': 'Shantou'},
        'aliases': ('汕头', '汕头市', '汕頭', 'Shantou', 'Swatow', '산터우', 'Шаньтоу'),
        'center': (23.3541, 116.6819),
    },
    '440600': {
        'slug': 'foshan',
        'names': {'zh': '佛山', 'en': 'Foshan', 'ja': '仏山', 'ko': '포산', 'fr': 'Foshan', 'es': 'Foshan', 'ru': 'Фошань', 'de': 'Foshan'},
        'aliases': ('佛山', '佛山市', '仏山', 'Foshan', 'Fatshan', '포산', '불산', 'Фошань'),
        'center': (23.0215, 113.1214),
    },
    '445100': {
        'slug': 'chaozhou',
        'names': {'zh': '潮州', 'en': 'Chaozhou', 'ja': '潮州', 'ko': '차오저우', 'fr': 'Chaozhou', 'es': 'Chaozhou', 'ru': 'Чаочжоу', 'de': 'Chaozhou'},
        'aliases': ('潮州', '潮州市', 'Chaozhou', 'Teochew', '차오저우', 'Чаочжоу'),
        'center': (23.6570, 116.6226),
    },
    '445200': {
        'slug': 'jieyang',
        'names': {'zh': '揭阳', 'en': 'Jieyang', 'ja': '掲陽', 'ko': '제양', 'fr': 'Jieyang', 'es': 'Jieyang', 'ru': 'Цзеян', 'de': 'Jieyang'},
        'aliases': ('揭阳', '揭阳市', '揭陽', '掲陽', 'Jieyang', '제양', 'Цзеян'),
        'center': (23.5499, 116.3728),
    },
    '450100': {
        'slug': 'nanning',
        'names': {'zh': '南宁', 'en': 'Nanning', 'ja': '南寧', 'ko': '난닝', 'fr': 'Nanning', 'es': 'Nanning', 'ru': 'Наньнин', 'de': 'Nanning'},
        'aliases': ('南宁', '南宁市', '南寧', 'Nanning', '난닝', 'Наньнин'),
        'center': (22.8170, 108.3665),
    },
    '450300': {
        'slug': 'guilin',
        'names': {'zh': '桂林', 'en': 'Guilin', 'ja': '桂林', 'ko': '구이린', 'fr': 'Guilin', 'es': 'Guilin', 'ru': 'Гуйлинь', 'de': 'Guilin'},
        'aliases': ('桂林', '桂林市', 'Guilin', 'Kweilin', '구이린', '계림', 'Гуйлинь'),
        'center': (25.2736, 110.2900),
        'core_bbox': (25.23, 25.32, 110.25, 110.34),
    },
    '460100': {
        'slug': 'haikou',
        'names': {'zh': '海口', 'en': 'Haikou', 'ja': '海口', 'ko': '하이커우', 'fr': 'Haikou', 'es': 'Haikou', 'ru': 'Хайкоу', 'de': 'Haikou'},
        'aliases': ('海口', '海口市', 'Haikou', 'Hoihow', '하이커우', 'Хайкоу'),
        'center': (20.0440, 110.1999),
    },
    '460200': {
        'slug': 'sanya',
        'names': {'zh': '三亚', 'en': 'Sanya', 'ja': '三亜', 'ko': '싼야', 'fr': 'Sanya', 'es': 'Sanya', 'ru': 'Санья', 'de': 'Sanya'},
        'aliases': ('三亚', '三亚市', '三亞', '三亜', 'Sanya', '싼야', 'Санья'),
        'center': (18.2528, 109.5119),
        'bbox': (18.10, 18.65, 108.90, 109.85),
        'core_bbox': (18.21, 18.30, 109.47, 109.58),
    },
    '500000': {
        'slug': 'chongqing',
        'names': {'zh': '重庆', 'en': 'Chongqing', 'ja': '重慶', 'ko': '충칭', 'fr': 'Chongqing', 'es': 'Chongqing', 'ru': 'Чунцин', 'de': 'Chongqing'},
        'aliases': ('重庆', '重庆市', '重慶', 'Chongqing', 'Chungking', 'Chunking', '충칭', '중경', 'Чунцин'),
        'center': (29.5630, 106.5516),
        'bbox': (28.15, 32.25, 105.25, 110.20),
        'core_bbox': (29.50, 29.62, 106.48, 106.62),
    },
    '510100': {
        'slug': 'chengdu',
        'names': {'zh': '成都', 'en': 'Chengdu', 'ja': '成都', 'ko': '청두', 'fr': 'Chengdu', 'es': 'Chengdu', 'ru': 'Чэнду', 'de': 'Chengdu'},
        'aliases': ('成都', '成都市', 'Chengdu', 'Chengtu', '청두', '성도', 'Чэнду'),
        'center': (30.5728, 104.0668),
        'bbox': (30.05, 31.45, 102.90, 104.90),
        'core_bbox': (30.58, 30.73, 103.98, 104.16),
    },
    '511100': {
        'slug': 'leshan',
        'names': {'zh': '乐山', 'en': 'Leshan', 'ja': '楽山', 'ko': '러산', 'fr': 'Leshan', 'es': 'Leshan', 'ru': 'Лэшань', 'de': 'Leshan'},
        'aliases': ('乐山', '乐山市', '樂山', '楽山', 'Leshan', '러산', 'Лэшань'),
        'center': (29.5521, 103.7656),
    },
    '513200': {
        'slug': 'aba',
        'names': {'zh': '阿坝', 'en': 'Aba', 'ja': 'アバ', 'ko': '아바', 'fr': 'Aba', 'es': 'Aba', 'ru': 'Аба', 'de': 'Aba'},
        'aliases': ('阿坝', '阿坝州', '阿坝藏族羌族自治州', '阿壩', 'Aba', 'Ngawa'),
        'center': (31.8994, 102.2247),
    },
    '520100': {
        'slug': 'guiyang',
        'names': {'zh': '贵阳', 'en': 'Guiyang', 'ja': '貴陽', 'ko': '구이양', 'fr': 'Guiyang', 'es': 'Guiyang', 'ru': 'Гуйян', 'de': 'Guiyang'},
        'aliases': ('贵阳', '贵阳市', '貴陽', 'Guiyang', 'Kweiyang', '구이양', 'Гуйян'),
        'center': (26.6470, 106.6302),
    },
    '530100': {
        'slug': 'kunming',
        'names': {'zh': '昆明', 'en': 'Kunming', 'ja': '昆明', 'ko': '쿤밍', 'fr': 'Kunming', 'es': 'Kunming', 'ru': 'Куньмин', 'de': 'Kunming'},
        'aliases': ('昆明', '昆明市', 'Kunming', '쿤밍', '곤명', 'Куньмин'),
        'center': (25.0389, 102.7183),
        'core_bbox': (25.00, 25.09, 102.67, 102.77),
    },
    '530700': {
        'slug': 'lijiang',
        'names': {'zh': '丽江', 'en': 'Lijiang', 'ja': '麗江', 'ko': '리장', 'fr': 'Lijiang', 'es': 'Lijiang', 'ru': 'Лицзян', 'de': 'Lijiang'},
        'aliases': ('丽江', '丽江市', '麗江', 'Lijiang', '리장', '여강', 'Лицзян'),
        'center': (26.8550, 100.2278),
        'bbox': (26.35, 27.95, 99.35, 101.55),
        'core_bbox': (26.84, 26.92, 100.19, 100.28),
    },
    '532900': {
        'slug': 'dali',
        'names': {'zh': '大理', 'en': 'Dali', 'ja': '大理', 'ko': '다리', 'fr': 'Dali', 'es': 'Dali', 'ru': 'Дали', 'de': 'Dali'},
        # Avoid bare Russian 'Дали' ("they gave", e.g. "Мне дали визу в Пекин") & bare Korean '다리' ("leg/bridge").
        'aliases': ('大理', '大理市', '大理州', '大理白族自治州', 'Dali', 'Tali', '다리시', '다리고성', 'город Дали', 'Дали Юньнань'),
        'center': (25.6065, 100.2676),
        'bbox': (24.90, 26.75, 98.85, 101.20),
        'core_bbox': (25.58, 25.73, 100.14, 100.28),
    },
    '533400': {
        'slug': 'diqing',
        'names': {'zh': '迪庆', 'en': 'Diqing', 'ja': 'デチェン', 'ko': '디칭', 'fr': 'Diqing', 'es': 'Diqing', 'ru': 'Дицин', 'de': 'Diqing'},
        'aliases': ('迪庆', '迪庆州', '迪庆藏族自治州', '迪慶', 'Diqing', 'Deqen'),
        'center': (27.8269, 99.7065),
    },
    '540100': {
        'slug': 'lhasa',
        'names': {'zh': '拉萨', 'en': 'Lhasa', 'ja': 'ラサ', 'ko': '라싸', 'fr': 'Lhassa', 'es': 'Lhasa', 'ru': 'Лхаса', 'de': 'Lhasa'},
        'aliases': ('拉萨', '拉萨市', '拉薩', 'Lhasa', 'Lhassa', 'Lasa', 'ラサ', '라싸', 'Лхаса', 'Лхасу', 'Лхасе'),
        'center': (29.6500, 91.1000),
        'bbox': (29.20, 31.10, 89.70, 92.65),
        'core_bbox': (29.62, 29.69, 91.08, 91.18),
    },
    '610100': {
        'slug': 'xian',
        'names': {'zh': '西安', 'en': "Xi'an", 'ja': '西安', 'ko': '시안', 'fr': "Xi'an", 'es': "Xi'an", 'ru': 'Сиань', 'de': "Xi'an"},
        'aliases': ('西安', '西安市', "Xi'an", 'Xian', 'Sian', 'Hsian', '시안', '서안', 'Сиань', 'Сиане', 'Сианя'),
        'center': (34.3416, 108.9398),
        'core_bbox': (34.21, 34.31, 108.90, 109.00),
    },
    '620100': {
        'slug': 'lanzhou',
        'names': {'zh': '兰州', 'en': 'Lanzhou', 'ja': '蘭州', 'ko': '란저우', 'fr': 'Lanzhou', 'es': 'Lanzhou', 'ru': 'Ланьчжоу', 'de': 'Lanzhou'},
        'aliases': ('兰州', '兰州市', '蘭州', 'Lanzhou', 'Lanchow', '란저우', 'Ланьчжоу'),
        'center': (36.0611, 103.8343),
    },
    '630100': {
        'slug': 'xining',
        'names': {'zh': '西宁', 'en': 'Xining', 'ja': '西寧', 'ko': '시닝', 'fr': 'Xining', 'es': 'Xining', 'ru': 'Синин', 'de': 'Xining'},
        'aliases': ('西宁', '西宁市', '西寧', 'Xining', 'Sining', '시닝', 'Синин'),
        'center': (36.6171, 101.7782),
    },
    '640100': {
        'slug': 'yinchuan',
        'names': {'zh': '银川', 'en': 'Yinchuan', 'ja': '銀川', 'ko': '인촨', 'fr': 'Yinchuan', 'es': 'Yinchuan', 'ru': 'Иньчуань', 'de': 'Yinchuan'},
        'aliases': ('银川', '银川市', '銀川', 'Yinchuan', '인촨', 'Иньчуань'),
        'center': (38.4872, 106.2309),
    },
    '650100': {
        'slug': 'urumqi',
        'names': {'zh': '乌鲁木齐', 'en': 'Urumqi', 'ja': 'ウルムチ', 'ko': '우루무치', 'fr': 'Ürümqi', 'es': 'Urumqi', 'ru': 'Урумчи', 'de': 'Ürümqi'},
        'aliases': ('乌鲁木齐', '乌鲁木齐市', '烏魯木齊', 'Urumqi', 'Ürümqi', 'Urumchi', 'Wulumuqi', 'ウルムチ', '우루무치', 'Урумчи'),
        'center': (43.8256, 87.6168),
    },
    '653100': {
        'slug': 'kashgar',
        'names': {'zh': '喀什', 'en': 'Kashgar', 'ja': 'カシュガル', 'ko': '카슈가르', 'fr': 'Kachgar', 'es': 'Kasgar', 'ru': 'Кашгар', 'de': 'Kaschgar'},
        'aliases': ('喀什', '喀什市', '喀什地区', 'Kashgar', 'Kashi', 'Kachgar', 'Кашгар'),
        'center': (39.4677, 75.9898),
    },
    '710000': {
        'slug': 'taiwan',
        'names': {'zh': '台湾', 'en': 'Taiwan', 'ja': '台湾', 'ko': '대만', 'fr': 'Taïwan', 'es': 'Taiwán', 'ru': 'Тайвань', 'de': 'Taiwan'},
        'aliases': ('台湾', '台湾省', '臺灣', 'Taiwan', 'Taïwan', 'Taiwán', '대만', 'Тайвань'),
        'center': (25.0330, 121.5654),
    },
    '810000': {
        'slug': 'hongkong',
        'names': {'zh': '香港', 'en': 'Hong Kong', 'ja': '香港', 'ko': '홍콩', 'fr': 'Hong Kong', 'es': 'Hong Kong', 'ru': 'Гонконг', 'de': 'Hongkong'},
        'aliases': ('香港', '香港特别行政区', '香港特別行政區', 'Hong Kong', 'HongKong', 'Hongkong', 'HK', 'ホンコン', '홍콩', 'Гонконг', 'Гонконге'),
        'center': (22.3193, 114.1694),
    },
    '820000': {
        'slug': 'macau',
        'names': {'zh': '澳门', 'en': 'Macau', 'ja': 'マカオ', 'ko': '마카오', 'fr': 'Macao', 'es': 'Macao', 'ru': 'Макао', 'de': 'Macau'},
        'aliases': ('澳门', '澳门特别行政区', '澳門', '澳門特別行政區', 'Macau', 'Macao', 'マカオ', '마카오', 'Макао'),
        'center': (22.1987, 113.5439),
    },
}

# Polyphone / special pinyin overrides for non-curated prefectures.
_PINYIN_OVERRIDES: Mapping[str, str] = {
    '蚌埠': 'Bengbu',
    '亳州': 'Bozhou',
    '儋州': 'Danzhou',
    '漯河': 'Luohe',
    '衢州': 'Quzhou',
    '丽水': 'Lishui',
    '台州': 'Taizhou',
    '乐山': 'Leshan',
    '长治': 'Changzhi',
    '朝阳': 'Chaoyang',
    '咸阳': 'Xianyang',
    '咸宁': 'Xianning',
    '阿勒泰': 'Altay',
    '巴音郭楞': 'Bayingolin',
    '博尔塔拉': 'Bortala',
    '克孜勒苏': 'Kizilsu',
    '伊犁': 'Ili',
    '西双版纳': 'Xishuangbanna',
    '日喀则': 'Shigatse',
    '林芝': 'Nyingchi',
    '那曲': 'Nagqu',
    '阿里': 'Ngari',
    '果洛': 'Golog',
    '玉树': 'Yushu',
    '鄂尔多斯': 'Ordos',
    '呼伦贝尔': 'Hulunbuir',
    '巴彦淖尔': 'Bayannur',
    '乌兰察布': 'Ulanqab',
    '锡林郭勒': 'Xilingol',
    '阿拉善': 'Alxa',
    '延边': 'Yanbian',
    '恩施': 'Enshi',
    '神农架': 'Shennongjia',
    '甘孜': 'Garze',
    '凉山': 'Liangshan',
    '红河': 'Honghe',
    '德宏': 'Dehong',
    '怒江': 'Nujiang',
    '楚雄': 'Chuxiong',
    '临夏': 'Linxia',
    '甘南': 'Gannan',
}

# Prefixes/names that collide with common Chinese words or non-city landmarks when bare (require suffix 市/州/县/林区)
_REQUIRE_SUFFIX_ADCODES: frozenset[str] = frozenset({
    '211300',  # 朝阳市 (avoid colliding with 北京朝阳区 / ordinary word 朝阳)
    '220200',  # 吉林市 (avoid colliding with 吉林省)
    '429006',  # 天门市 (avoid colliding with 张家界天门山 / 天门)
    '442000',  # 中山市 (protected separately: 中山陵/中山路/中山公园 still never match)
    '469007',  # 东方市 (avoid colliding with 东方明珠 / 文华东方)
    '620400',  # 白银市 (avoid colliding with common noun 白银)
    '630200',  # 海东市
    '632200',  # 海北藏族自治州
    '632300',  # 黄南藏族自治州
    '632500',  # 海南藏族自治州 (avoid colliding with 海南省)
    '632800',  # 海西蒙古族藏族自治州
    '659005',  # 北屯市
    '659007',  # 双河市
    '659009',  # 昆玉市
    '659011',  # 新星市
    '659012',  # 白杨市
    '469021',  # 定安县
    '469025',  # 白沙
    '540500',  # 山南市 (avoid colliding with 山南 in 泰山南天门 / 天山南麓)
    '542500',  # 阿里地区 (avoid colliding with Alibaba 阿里)
    '653200',  # 和田地区 (avoid colliding with ordinary 和田玉 unless explicit 和田市/和田地区)
})

# Explicit allowlist for short (<=3 char) ASCII aliases so common European words (`de`, `he`, `e`, `bin`, `da`, `chi`)
# can never enter `alias_index`.
_SHORT_ASCII_ALIAS_ALLOWLIST: frozenset[str] = frozenset({'hk', 'aba', 'ili'})

# Pinyin collisions where the primary tourism city wins bare Latin spelling
_SECONDARY_PINYIN_ADCODES: frozenset[str] = frozenset({
    '341300',  # 宿州 (Suzhou -> 苏州 CN_320500)
    '361000',  # 抚州 (Fuzhou -> 福州 CN_350100)
    '321200',  # 泰州 (Taizhou -> 台州 or disambiguate)
    '230700',  # 伊春 (Yichun -> 宜春)
    '450900',  # 玉林 (Yulin -> 榆林)
})

# ---------------------------------------------------------------------------
# 4. Compound Route Abbreviations (`order="suggested"` unless overridden)
# ---------------------------------------------------------------------------
# Each entry: (alias, ordered_city_keys, optional_anchors)
_ROUTE_ALIASES: tuple[dict[str, Any], ...] = (
    {'alias': '广佛', 'city_keys': ['CN_440100', 'CN_440600'], 'anchors': []},
    {'alias': '廣佛', 'city_keys': ['CN_440100', 'CN_440600'], 'anchors': []},
    {'alias': '佛广', 'city_keys': ['CN_440600', 'CN_440100'], 'anchors': []},
    {'alias': '广深', 'city_keys': ['CN_440100', 'CN_440300'], 'anchors': []},
    {'alias': '广深港', 'city_keys': ['CN_440100', 'CN_440300', 'CN_810000'], 'anchors': []},
    {'alias': '深港', 'city_keys': ['CN_440300', 'CN_810000'], 'anchors': []},
    {'alias': '珠澳', 'city_keys': ['CN_440400', 'CN_820000'], 'anchors': []},
    {'alias': '港澳', 'city_keys': ['CN_810000', 'CN_820000'], 'anchors': []},
    {'alias': '京津', 'city_keys': ['CN_110000', 'CN_120000'], 'anchors': []},
    {'alias': '京津冀', 'city_keys': ['CN_110000', 'CN_120000', 'CN_130100'], 'anchors': []},
    {'alias': '成渝', 'city_keys': ['CN_510100', 'CN_500000'], 'anchors': []},
    {'alias': '苏杭', 'city_keys': ['CN_320500', 'CN_330100'], 'anchors': []},
    {'alias': '蘇杭', 'city_keys': ['CN_320500', 'CN_330100'], 'anchors': []},
    {'alias': '沪杭', 'city_keys': ['CN_310000', 'CN_330100'], 'anchors': []},
    {'alias': '沪苏', 'city_keys': ['CN_310000', 'CN_320500'], 'anchors': []},
    {'alias': '沪宁', 'city_keys': ['CN_310000', 'CN_320100'], 'anchors': []},
    {'alias': '沪苏杭', 'city_keys': ['CN_310000', 'CN_320500', 'CN_330100'], 'anchors': []},
    {'alias': '宁杭', 'city_keys': ['CN_320100', 'CN_330100'], 'anchors': []},
    {'alias': '杭甬', 'city_keys': ['CN_330100', 'CN_330200'], 'anchors': []},
    {'alias': '厦泉', 'city_keys': ['CN_350200', 'CN_350500'], 'anchors': []},
    {'alias': '厦漳泉', 'city_keys': ['CN_350200', 'CN_350600', 'CN_350500'], 'anchors': []},
    {'alias': '福厦', 'city_keys': ['CN_350100', 'CN_350200'], 'anchors': []},
    {'alias': '大丽香', 'city_keys': ['CN_532900', 'CN_530700', 'CN_533400'], 'anchors': ['香格里拉']},
    {'alias': '大麗香', 'city_keys': ['CN_532900', 'CN_530700', 'CN_533400'], 'anchors': ['香格里拉']},
    {'alias': '昆大丽', 'city_keys': ['CN_530100', 'CN_532900', 'CN_530700'], 'anchors': []},
    {'alias': '昆大丽香', 'city_keys': ['CN_530100', 'CN_532900', 'CN_530700', 'CN_533400'], 'anchors': ['香格里拉']},
    {'alias': '长株潭', 'city_keys': ['CN_430100', 'CN_430200', 'CN_430300'], 'anchors': []},
    {'alias': '郑汴洛', 'city_keys': ['CN_410100', 'CN_410200', 'CN_410300'], 'anchors': []},
    {'alias': '青烟威', 'city_keys': ['CN_370200', 'CN_370600', 'CN_371000'], 'anchors': []},
    {'alias': '沈大', 'city_keys': ['CN_210100', 'CN_210200'], 'anchors': []},
)

# ---------------------------------------------------------------------------
# 5. Broad Macro-Regions (always trigger `narrow_region` when no specific city)
# ---------------------------------------------------------------------------
_MACRO_REGIONS: tuple[dict[str, Any], ...] = (
    {'aliases': ['大湾区', '粤港澳大湾区', '粵港澳大灣區', 'Greater Bay Area', 'GBA'], 'choices_zh': ['广州＋佛山', '深圳＋香港']},
    {'aliases': ['江浙沪', '長三角', '长三角', 'Yangtze River Delta'], 'choices_zh': ['上海＋苏州', '杭州＋上海']},
    {'aliases': ['川渝', '川渝地区'], 'choices_zh': ['成都＋重庆', '乐山＋重庆']},
    {'aliases': ['潮汕', '潮汕地区', 'Chaoshan'], 'choices_zh': ['潮州＋汕头', '汕头＋揭阳']},
    {'aliases': ['中国西部', '大西北', '西北地区', '西部地区', 'Western China'], 'choices_zh': ['西安＋成都', '成都＋重庆']},
    {'aliases': ['江南', '江南水乡', 'Jiangnan'], 'choices_zh': ['苏州＋杭州', '上海＋嘉兴']},
    {'aliases': ['华东', '华东地区', 'East China'], 'choices_zh': ['上海＋杭州', '南京＋苏州']},
    {'aliases': ['华南', '华南地区', 'South China'], 'choices_zh': ['广州＋佛山', '深圳＋香港']},
    {'aliases': ['西南', '西南地区', 'Southwest China'], 'choices_zh': ['成都＋重庆', '大理＋丽江']},
    {'aliases': ['东北', '东北地区', 'Northeast China'], 'choices_zh': ['哈尔滨＋长春', '沈阳＋大连']},
    {'aliases': ['珠三角', '珠江三角洲', 'Pearl River Delta'], 'choices_zh': ['广州＋佛山', '深圳＋珠海']},
)

# ---------------------------------------------------------------------------
# 6. Districts, Famous Counties & Sub-Destination Anchors with Parent Ownership
# ---------------------------------------------------------------------------
# Each entry maps unambiguous sub-destinations / districts / famous scenic spots / hubs to parent city_key.
_SUB_ANCHORS: tuple[dict[str, Any], ...] = (
    # Foshan districts & towns
    {'anchor': '顺德', 'city_key': 'CN_440600', 'adcode': '440606', 'aliases': ['顺德区', '顺德', '順德區', '順德', 'Shunde'], 'kind': 'district'},
    {'anchor': '黄岐', 'city_key': 'CN_440600', 'adcode': '440605', 'aliases': ['南海区黄岐', '佛山南海区黄岐', '黄岐', '黃岐'], 'kind': 'sub_district'},
    {'anchor': '南海区', 'city_key': 'CN_440600', 'adcode': '440605', 'aliases': ['佛山南海区', '南海区', '佛山南海'], 'kind': 'district'},
    {'anchor': '禅城区', 'city_key': 'CN_440600', 'adcode': '440604', 'aliases': ['禅城区', '禅城', '禪城區'], 'kind': 'district'},
    {'anchor': '三水区', 'city_key': 'CN_440600', 'adcode': '440607', 'aliases': ['佛山三水区', '三水区'], 'kind': 'district'},
    {'anchor': '高明区', 'city_key': 'CN_440600', 'adcode': '440608', 'aliases': ['佛山高明区', '高明区'], 'kind': 'district'},
    # Guilin -> Yangshuo
    {'anchor': '阳朔', 'city_key': 'CN_450300', 'adcode': '450321', 'aliases': ['阳朔县', '阳朔', '陽朔縣', '陽朔', 'Yangshuo'], 'kind': 'county'},
    # Jiaxing -> Wuzhen & Xitang (separate visits under CN_330400)
    {'anchor': '乌镇', 'city_key': 'CN_330400', 'adcode': '330483', 'aliases': ['乌镇古镇', '乌镇', '烏鎮', 'Wuzhen'], 'kind': 'scenic_town'},
    {'anchor': '西塘', 'city_key': 'CN_330400', 'adcode': '330421', 'aliases': ['西塘古镇', '西塘', 'Xitang'], 'kind': 'scenic_town'},
    # Xiamen -> Gulangyu
    {'anchor': '鼓浪屿', 'city_key': 'CN_350200', 'adcode': '350203', 'aliases': ['鼓浪屿', '鼓浪嶼', 'Gulangyu', 'Kulangsu'], 'kind': 'scenic_spot'},
    # Huangshan -> Hongcun & Huangshan Scenic Area
    {'anchor': '宏村', 'city_key': 'CN_341000', 'adcode': '341023', 'aliases': ['宏村', 'Hongcun'], 'kind': 'scenic_town'},
    {'anchor': '黄山风景区', 'city_key': 'CN_341000', 'adcode': '341003', 'aliases': ['黄山风景区', '黃山風景區', 'Mount Huangshan', 'Huangshan Scenic Area'], 'kind': 'scenic_spot'},
    # Aba -> Jiuzhaigou
    {'anchor': '九寨沟县', 'city_key': 'CN_513200', 'adcode': '513225', 'aliases': ['九寨沟县', '九寨溝縣'], 'kind': 'county'},
    {'anchor': '九寨沟', 'city_key': 'CN_513200', 'adcode': '513225', 'aliases': ['九寨沟风景区', '九寨沟', '九寨溝', 'Jiuzhaigou'], 'kind': 'scenic_spot'},
    # Xiangxi -> Fenghuang
    {'anchor': '凤凰古城', 'city_key': 'CN_433100', 'adcode': '433123', 'aliases': ['凤凰古城', '鳳凰古城', '凤凰县', 'Fenghuang Ancient Town', 'Fenghuang', '봉황고성'], 'kind': 'scenic_town'},
    # Leshan -> Mount Emei & Giant Buddha (NEVER misroute 峨眉山 to 眉山 CN_511400!)
    {'anchor': '峨眉山', 'city_key': 'CN_511100', 'adcode': '511181', 'aliases': ['峨眉山风景区', '峨眉山風景區', '峨眉山市', '峨眉山', '峨嵋山', 'Mount Emei', 'Mt Emei', 'Mt. Emei', 'Emeishan'], 'kind': 'scenic_spot'},
    {'anchor': '乐山大佛', 'city_key': 'CN_511100', 'adcode': '511102', 'aliases': ['乐山大佛', '樂山大佛', 'Leshan Giant Buddha'], 'kind': 'scenic_spot'},
    # Tai'an -> Mount Tai & Nantianmen (NEVER misroute 泰山南天门 to Tibet Shannan CN_540500!)
    {'anchor': '泰山南天门', 'city_key': 'CN_370900', 'adcode': '370902', 'aliases': ['泰山南天门', '泰山南天門', 'Taishan Nantianmen'], 'kind': 'scenic_spot'},
    {'anchor': '泰山', 'city_key': 'CN_370900', 'adcode': '370902', 'aliases': ['泰山风景区', '泰山風景區', '泰山', 'Mount Tai', 'Mt Tai', 'Mt. Tai', 'Taishan'], 'kind': 'scenic_spot'},
    # Jinzhong -> Pingyao
    {'anchor': '平遥古城', 'city_key': 'CN_140700', 'adcode': '140728', 'aliases': ['平遥古城', '平遙古城', '平遥县', '平遥', 'Pingyao Ancient City', 'Pingyao'], 'kind': 'scenic_town'},
    # Diqing -> Shangri-La (only when NOT part of a protected hotel brand span!)
    {'anchor': '香格里拉', 'city_key': 'CN_533400', 'adcode': '533401', 'aliases': ['香格里拉市', '香格里拉', 'Shangri-La', 'Shangri La', 'Shangrila', '샹그릴라', 'シャングリラ', 'Шангри-Ла'], 'kind': 'county'},
    # Beijing -> Mutianyu, Badaling, Forbidden City, Beijing South Station
    {'anchor': '慕田峪', 'city_key': 'CN_110000', 'adcode': '110116', 'aliases': ['慕田峪长城', '慕田峪', 'Mutianyu Great Wall', 'Mutianyu'], 'kind': 'scenic_spot'},
    {'anchor': '八达岭', 'city_key': 'CN_110000', 'adcode': '110119', 'aliases': ['八达岭长城', '八达岭', 'Badaling Great Wall', 'Badaling'], 'kind': 'scenic_spot'},
    {'anchor': '故宫', 'city_key': 'CN_110000', 'adcode': '110101', 'aliases': ['故宫博物院', '紫禁城', 'Forbidden City', 'Palace Museum'], 'kind': 'scenic_spot'},
    {'anchor': '北京南站', 'city_key': 'CN_110000', 'adcode': '110106', 'aliases': ['北京南站', 'Beijing South Railway Station', 'Beijing South Station'], 'kind': 'hub'},
    {'anchor': '北京西站', 'city_key': 'CN_110000', 'adcode': '110106', 'aliases': ['北京西站', 'Beijing West Railway Station'], 'kind': 'hub'},
    # Shanghai -> Hongqiao, Pudong
    {'anchor': '上海虹桥', 'city_key': 'CN_310000', 'adcode': '310112', 'aliases': ['上海虹桥站', '上海虹桥机场', '上海虹桥', 'Shanghai Hongqiao'], 'kind': 'hub'},
    {'anchor': '上海浦东', 'city_key': 'CN_310000', 'adcode': '310115', 'aliases': ['上海浦东机场', '浦东机场', 'Shanghai Pudong'], 'kind': 'hub'},
    # Chongqing -> Jiefangbei, Hongyadong
    {'anchor': '解放碑', 'city_key': 'CN_500000', 'adcode': '500103', 'aliases': ['解放碑步行街', '解放碑', 'Jiefangbei'], 'kind': 'landmark'},
    {'anchor': '洪崖洞', 'city_key': 'CN_500000', 'adcode': '500103', 'aliases': ['洪崖洞', 'Hongyadong'], 'kind': 'landmark'},
    # Chengdu -> Chunxi Road, Dujiangyan
    {'anchor': '春熙路', 'city_key': 'CN_510100', 'adcode': '510104', 'aliases': ['春熙路步行街', '春熙路', 'Chunxi Road'], 'kind': 'landmark'},
    {'anchor': '都江堰', 'city_key': 'CN_510100', 'adcode': '510181', 'aliases': ['都江堰市', '都江堰', 'Dujiangyan'], 'kind': 'county'},
    # Guangzhou -> Chen Clan, Canton Tower, Guangzhou South
    {'anchor': '陈家祠', 'city_key': 'CN_440100', 'adcode': '440103', 'aliases': ['陈家祠', '陳家祠', 'Chen Clan Ancestral Hall'], 'kind': 'landmark'},
    {'anchor': '广州塔', 'city_key': 'CN_440100', 'adcode': '440105', 'aliases': ['广州塔', 'Canton Tower'], 'kind': 'landmark'},
    {'anchor': '广州南站', 'city_key': 'CN_440100', 'adcode': '440113', 'aliases': ['广州南站', 'Guangzhou South Station'], 'kind': 'hub'},
    {'anchor': '佛山西站', 'city_key': 'CN_440600', 'adcode': '440605', 'aliases': ['佛山西站', 'Foshan West Station'], 'kind': 'hub'},
    # Jiuquan -> Dunhuang
    {'anchor': '敦煌', 'city_key': 'CN_620900', 'adcode': '620982', 'aliases': ['敦煌市', '敦煌', 'Dunhuang'], 'kind': 'county'},
    # Taiwan cities -> CN_710000
    {'anchor': '台北', 'city_key': 'CN_710000', 'adcode': '710000', 'aliases': ['台北市', '台北', '臺北', 'Taipei'], 'kind': 'sub_city'},
    {'anchor': '高雄', 'city_key': 'CN_710000', 'adcode': '710000', 'aliases': ['高雄市', '高雄', 'Kaohsiung'], 'kind': 'sub_city'},
)

# ---------------------------------------------------------------------------
# 7. Genuine Homonymous Mentions (trigger `disambiguate_homonym` when unqualified)
# ---------------------------------------------------------------------------
_HOMONYMS: tuple[dict[str, Any], ...] = (
    {
        'mention': '西湖区',
        'aliases': ['西湖区', '西湖區'],
        'candidates': [
            {'city_key': 'CN_330100', 'adcode': '330106', 'label_zh': '杭州·西湖区', 'label_en': 'Hangzhou · Xihu District'},
            {'city_key': 'CN_360100', 'adcode': '360103', 'label_zh': '南昌·西湖区', 'label_en': 'Nanchang · Xihu District'},
        ],
    },
    {
        'mention': '西湖',
        'aliases': ['西湖'],
        'candidates': [
            {'city_key': 'CN_330100', 'adcode': '330106', 'label_zh': '杭州·西湖景区', 'label_en': 'Hangzhou · West Lake Scenic Area'},
            {'city_key': 'CN_360100', 'adcode': '360103', 'label_zh': '南昌·西湖区', 'label_en': 'Nanchang · Xihu District'},
        ],
    },
    {
        'mention': '长安区',
        'aliases': ['长安区', '長安區'],
        'candidates': [
            {'city_key': 'CN_610100', 'adcode': '610116', 'label_zh': '西安·长安区', 'label_en': "Xi'an · Chang'an District"},
            {'city_key': 'CN_130100', 'adcode': '130102', 'label_zh': '石家庄·长安区', 'label_en': "Shijiazhuang · Chang'an District"},
        ],
    },
    {
        'mention': '长安',
        'aliases': ['长安', '長安'],
        'candidates': [
            {'city_key': 'CN_610100', 'adcode': '610116', 'label_zh': '西安·长安区', 'label_en': "Xi'an · Chang'an District"},
            {'city_key': 'CN_130100', 'adcode': '130102', 'label_zh': '石家庄·长安区', 'label_en': "Shijiazhuang · Chang'an District"},
        ],
    },
    {
        'mention': '朝阳区',
        'aliases': ['朝阳区', '朝陽區'],
        'candidates': [
            {'city_key': 'CN_110000', 'adcode': '110105', 'label_zh': '北京·朝阳区', 'label_en': 'Beijing · Chaoyang District'},
            {'city_key': 'CN_220100', 'adcode': '220104', 'label_zh': '长春·朝阳区', 'label_en': 'Changchun · Chaoyang District'},
        ],
    },
    {
        'mention': '鼓楼区',
        'aliases': ['鼓楼区', '鼓樓區'],
        'candidates': [
            {'city_key': 'CN_320100', 'adcode': '320106', 'label_zh': '南京·鼓楼区', 'label_en': 'Nanjing · Gulou District'},
            {'city_key': 'CN_350100', 'adcode': '350102', 'label_zh': '福州·鼓楼区', 'label_en': 'Fuzhou · Gulou District'},
        ],
    },
)

# ---------------------------------------------------------------------------
# 8. Protected Spans (Streets, Transit Lines, Hotel Brands)
# ---------------------------------------------------------------------------
_PROTECTED_STREETS: tuple[dict[str, Any], ...] = (
    {'span': '北京路步行街', 'forbid_city_keys': ['CN_110000'], 'likely_city_keys': ['CN_440100']},
    {'span': 'Beijing Road Pedestrian Street', 'forbid_city_keys': ['CN_110000'], 'likely_city_keys': ['CN_440100']},
    {'span': 'Beijing Road', 'forbid_city_keys': ['CN_110000'], 'likely_city_keys': ['CN_440100']},
    {'span': '北京东路', 'forbid_city_keys': ['CN_110000'], 'likely_city_keys': []},
    {'span': '北京西路', 'forbid_city_keys': ['CN_110000'], 'likely_city_keys': []},
    {'span': '北京中路', 'forbid_city_keys': ['CN_110000'], 'likely_city_keys': []},
    {'span': '北京南路', 'forbid_city_keys': ['CN_110000'], 'likely_city_keys': []},
    {'span': '北京北路', 'forbid_city_keys': ['CN_110000'], 'likely_city_keys': []},
    {'span': '北京路', 'forbid_city_keys': ['CN_110000'], 'likely_city_keys': ['CN_440100', 'CN_530100']},
    {'span': '南京路步行街', 'forbid_city_keys': ['CN_320100'], 'likely_city_keys': ['CN_310000']},
    {'span': 'Nanjing Road Pedestrian Street', 'forbid_city_keys': ['CN_320100'], 'likely_city_keys': ['CN_310000']},
    {'span': 'Nanjing East Road', 'forbid_city_keys': ['CN_320100'], 'likely_city_keys': ['CN_310000']},
    {'span': 'Nanjing West Road', 'forbid_city_keys': ['CN_320100'], 'likely_city_keys': ['CN_310000']},
    {'span': 'Nanjing Road', 'forbid_city_keys': ['CN_320100'], 'likely_city_keys': ['CN_310000']},
    {'span': '南京东路', 'forbid_city_keys': ['CN_320100'], 'likely_city_keys': ['CN_310000']},
    {'span': '南京西路', 'forbid_city_keys': ['CN_320100'], 'likely_city_keys': ['CN_310000']},
    {'span': '南京南路', 'forbid_city_keys': ['CN_320100'], 'likely_city_keys': []},
    {'span': '南京北路', 'forbid_city_keys': ['CN_320100'], 'likely_city_keys': []},
    {'span': '南京路', 'forbid_city_keys': ['CN_320100'], 'likely_city_keys': ['CN_310000']},
    {'span': '广州大道', 'forbid_city_keys': ['CN_440100'], 'likely_city_keys': []},
    {'span': '广州路', 'forbid_city_keys': ['CN_440100'], 'likely_city_keys': ['CN_320100']},
    {'span': '广州街', 'forbid_city_keys': ['CN_440100'], 'likely_city_keys': ['CN_320100']},
    {'span': 'Guangzhou Road', 'forbid_city_keys': ['CN_440100'], 'likely_city_keys': ['CN_320100']},
    {'span': '上海路', 'forbid_city_keys': ['CN_310000'], 'likely_city_keys': ['CN_320100']},
    {'span': 'Shanghai Road', 'forbid_city_keys': ['CN_310000'], 'likely_city_keys': ['CN_320100']},
    {'span': '重庆南路', 'forbid_city_keys': ['CN_500000'], 'likely_city_keys': ['CN_310000']},
    {'span': '重庆中路', 'forbid_city_keys': ['CN_500000'], 'likely_city_keys': []},
    {'span': '重庆北路', 'forbid_city_keys': ['CN_500000'], 'likely_city_keys': []},
    {'span': '重庆路', 'forbid_city_keys': ['CN_500000'], 'likely_city_keys': []},
    {'span': 'Chongqing Road', 'forbid_city_keys': ['CN_500000'], 'likely_city_keys': []},
    {'span': '成都北路', 'forbid_city_keys': ['CN_510100'], 'likely_city_keys': ['CN_310000']},
    {'span': '成都南路', 'forbid_city_keys': ['CN_510100'], 'likely_city_keys': ['CN_310000']},
    {'span': '成都路', 'forbid_city_keys': ['CN_510100'], 'likely_city_keys': []},
    {'span': 'Chengdu Road', 'forbid_city_keys': ['CN_510100'], 'likely_city_keys': []},
    {'span': '西安路', 'forbid_city_keys': ['CN_610100'], 'likely_city_keys': []},
    {'span': '杭州路', 'forbid_city_keys': ['CN_330100'], 'likely_city_keys': []},
    {'span': '天津路', 'forbid_city_keys': ['CN_120000'], 'likely_city_keys': []},
    {'span': '香港中路', 'forbid_city_keys': ['CN_810000'], 'likely_city_keys': ['CN_370200']},
    {'span': '香港东路', 'forbid_city_keys': ['CN_810000'], 'likely_city_keys': ['CN_370200']},
    {'span': '香港西路', 'forbid_city_keys': ['CN_810000'], 'likely_city_keys': ['CN_370200']},
    {'span': 'Hong Kong Middle Road', 'forbid_city_keys': ['CN_810000'], 'likely_city_keys': ['CN_370200']},
    {'span': 'Hong Kong Road', 'forbid_city_keys': ['CN_810000'], 'likely_city_keys': []},
    {'span': '香港路', 'forbid_city_keys': ['CN_810000'], 'likely_city_keys': []},
    {'span': '澳门路', 'forbid_city_keys': ['CN_820000'], 'likely_city_keys': []},
    {'span': '延安东路', 'forbid_city_keys': ['CN_610600'], 'likely_city_keys': ['CN_310000']},
    {'span': '延安西路', 'forbid_city_keys': ['CN_610600'], 'likely_city_keys': ['CN_310000']},
    {'span': '延安中路', 'forbid_city_keys': ['CN_610600'], 'likely_city_keys': ['CN_310000']},
    {'span': '延安路', 'forbid_city_keys': ['CN_610600'], 'likely_city_keys': ['CN_330100']},
    {'span': '西藏中路', 'forbid_city_keys': ['CN_540000'], 'likely_city_keys': ['CN_310000']},
    {'span': '西藏南路', 'forbid_city_keys': ['CN_540000'], 'likely_city_keys': ['CN_310000']},
    {'span': '西藏北路', 'forbid_city_keys': ['CN_540000'], 'likely_city_keys': ['CN_310000']},
    {'span': '福州路', 'forbid_city_keys': ['CN_350100'], 'likely_city_keys': ['CN_310000']},
    {'span': '九江路', 'forbid_city_keys': ['CN_360400'], 'likely_city_keys': ['CN_310000']},
    {'span': '四川北路', 'forbid_city_keys': ['CN_510000'], 'likely_city_keys': ['CN_310000']},
    {'span': '四川中路', 'forbid_city_keys': ['CN_510000'], 'likely_city_keys': ['CN_310000']},
    {'span': '桂林路', 'forbid_city_keys': ['CN_450300'], 'likely_city_keys': []},
    {'span': '厦门路', 'forbid_city_keys': ['CN_350200'], 'likely_city_keys': []},
    {'span': '青岛路', 'forbid_city_keys': ['CN_370200'], 'likely_city_keys': []},
    {'span': '中山陵', 'forbid_city_keys': ['CN_442000'], 'likely_city_keys': ['CN_320100']},
    {'span': '中山大道', 'forbid_city_keys': ['CN_442000'], 'likely_city_keys': []},
    {'span': '中山北路', 'forbid_city_keys': ['CN_442000'], 'likely_city_keys': []},
    {'span': '中山南路', 'forbid_city_keys': ['CN_442000'], 'likely_city_keys': []},
    {'span': '中山路', 'forbid_city_keys': ['CN_442000'], 'likely_city_keys': []},
    {'span': 'Zhongshan Road', 'forbid_city_keys': ['CN_442000'], 'likely_city_keys': []},
    {'span': '中山公园', 'forbid_city_keys': ['CN_442000'], 'likely_city_keys': []},
    {'span': '东方明珠', 'forbid_city_keys': ['CN_469007'], 'likely_city_keys': ['CN_310000']},
    {'span': '天门山', 'forbid_city_keys': ['CN_429006'], 'likely_city_keys': ['CN_430800']},
    {'span': '日照金山', 'forbid_city_keys': ['CN_371100'], 'likely_city_keys': ['CN_530700', 'CN_533400']},
    {'span': '白城沙滩', 'forbid_city_keys': ['CN_220800'], 'likely_city_keys': ['CN_350200']},
    {'span': '北海公园', 'forbid_city_keys': ['CN_450500'], 'likely_city_keys': ['CN_110000']},
    {'span': 'Beihai Park', 'forbid_city_keys': ['CN_450500'], 'likely_city_keys': ['CN_110000']},
    {'span': '苏州河', 'forbid_city_keys': ['CN_320500'], 'likely_city_keys': ['CN_310000']},
    {'span': 'Suzhou Creek', 'forbid_city_keys': ['CN_320500'], 'likely_city_keys': ['CN_310000']},
    {'span': 'Suzhou River', 'forbid_city_keys': ['CN_320500'], 'likely_city_keys': ['CN_310000']},
)

_PROTECTED_TRANSIT_ROUTES: tuple[str, ...] = (
    '广佛线', '廣佛線', '广佛地铁', '广深线', '广深城际', '京津城际', '京沪高铁',
    '沪杭高铁', '成渝高铁', '广珠城际', '深港高铁', '厦深铁路', '宁杭高铁',
)

_PROTECTED_HOTEL_BRANDS: tuple[dict[str, Any], ...] = (
    {'brand': 'Shangri-La Hotel', 'forbid_city_keys': ['CN_533400']},
    {'brand': 'Shangri-La Hotels', 'forbid_city_keys': ['CN_533400']},
    {'brand': 'Shangri-La Resort', 'forbid_city_keys': ['CN_533400']},
    {'brand': '香格里拉大酒店', 'forbid_city_keys': ['CN_533400']},
    {'brand': '香格里拉酒店', 'forbid_city_keys': ['CN_533400']},
    {'brand': '香格里拉饭店', 'forbid_city_keys': ['CN_533400']},
    {'brand': 'シャングリラホテル', 'forbid_city_keys': ['CN_533400']},
    {'brand': 'シャングリラ ホテル', 'forbid_city_keys': ['CN_533400']},
    {'brand': 'シャングリラ・ホテル', 'forbid_city_keys': ['CN_533400']},
    {'brand': '샹그릴라 호텔', 'forbid_city_keys': ['CN_533400']},
    {'brand': '샹그릴라호텔', 'forbid_city_keys': ['CN_533400']},
    {'brand': '文华东方酒店', 'forbid_city_keys': ['CN_469007']},
    {'brand': '文华东方', 'forbid_city_keys': ['CN_469007']},
)

# Famous Chinese & multilingual dish names containing PRC city/region names that MUST NEVER trigger
# cross-city switches (e.g. "上海吃北京烤鸭和桂林米粉" stays strictly Shanghai CN_310000).
_PROTECTED_FOOD_DISHES: tuple[dict[str, Any], ...] = (
    {'dish': '北京烤鸭', 'forbid_city_keys': ['CN_110000']},
    {'dish': '北京果木烤鸭', 'forbid_city_keys': ['CN_110000']},
    {'dish': '北京炸酱面', 'forbid_city_keys': ['CN_110000']},
    {'dish': '老北京炸酱面', 'forbid_city_keys': ['CN_110000']},
    {'dish': '老北京铜锅涮肉', 'forbid_city_keys': ['CN_110000']},
    {'dish': '老北京涮肉', 'forbid_city_keys': ['CN_110000']},
    {'dish': 'Peking duck', 'forbid_city_keys': ['CN_110000']},
    {'dish': 'Beijing roast duck', 'forbid_city_keys': ['CN_110000']},
    {'dish': 'Beijing duck', 'forbid_city_keys': ['CN_110000']},
    {'dish': '北京ダック', 'forbid_city_keys': ['CN_110000']},
    {'dish': '베이징덕', 'forbid_city_keys': ['CN_110000']},
    {'dish': '베이징 덕', 'forbid_city_keys': ['CN_110000']},
    {'dish': 'canard laqué de Pékin', 'forbid_city_keys': ['CN_110000']},
    {'dish': 'canard de Pékin', 'forbid_city_keys': ['CN_110000']},
    {'dish': 'pato laqueado de Pekín', 'forbid_city_keys': ['CN_110000']},
    {'dish': 'pato Pekín', 'forbid_city_keys': ['CN_110000']},
    {'dish': 'Pekingente', 'forbid_city_keys': ['CN_110000']},
    {'dish': '桂林米粉', 'forbid_city_keys': ['CN_450300']},
    {'dish': 'Guilin rice noodles', 'forbid_city_keys': ['CN_450300']},
    {'dish': 'Guilin mifen', 'forbid_city_keys': ['CN_450300']},
    {'dish': '兰州拉面', 'forbid_city_keys': ['CN_620100']},
    {'dish': '兰州牛肉拉面', 'forbid_city_keys': ['CN_620100']},
    {'dish': '兰州牛肉面', 'forbid_city_keys': ['CN_620100']},
    {'dish': 'Lanzhou beef noodles', 'forbid_city_keys': ['CN_620100']},
    {'dish': 'Lanzhou ramen', 'forbid_city_keys': ['CN_620100']},
    {'dish': 'Lanzhou lamian', 'forbid_city_keys': ['CN_620100']},
    {'dish': '重庆火锅', 'forbid_city_keys': ['CN_500000']},
    {'dish': '重庆老火锅', 'forbid_city_keys': ['CN_500000']},
    {'dish': '重庆小面', 'forbid_city_keys': ['CN_500000']},
    {'dish': '重庆烤鱼', 'forbid_city_keys': ['CN_500000']},
    {'dish': '重庆鸡公煲', 'forbid_city_keys': ['CN_500000']},
    {'dish': '重庆酸辣粉', 'forbid_city_keys': ['CN_500000']},
    {'dish': 'Chongqing hotpot', 'forbid_city_keys': ['CN_500000']},
    {'dish': 'Chongqing hot pot', 'forbid_city_keys': ['CN_500000']},
    {'dish': 'Chongqing noodles', 'forbid_city_keys': ['CN_500000']},
    {'dish': '成都火锅', 'forbid_city_keys': ['CN_510100']},
    {'dish': '成都串串', 'forbid_city_keys': ['CN_510100']},
    {'dish': '成都冒菜', 'forbid_city_keys': ['CN_510100']},
    {'dish': 'Chengdu hotpot', 'forbid_city_keys': ['CN_510100']},
    {'dish': 'Chengdu hot pot', 'forbid_city_keys': ['CN_510100']},
    {'dish': '扬州炒饭', 'forbid_city_keys': ['CN_321000']},
    {'dish': 'Yangzhou fried rice', 'forbid_city_keys': ['CN_321000']},
    {'dish': '武汉热干面', 'forbid_city_keys': ['CN_420100']},
    {'dish': 'Wuhan hot dry noodles', 'forbid_city_keys': ['CN_420100']},
    {'dish': '南京盐水鸭', 'forbid_city_keys': ['CN_320100']},
    {'dish': '南京烤鸭', 'forbid_city_keys': ['CN_320100']},
    {'dish': '南京鸭血粉丝汤', 'forbid_city_keys': ['CN_320100']},
    {'dish': '南京大牌档', 'forbid_city_keys': ['CN_320100']},
    {'dish': 'Nanjing salted duck', 'forbid_city_keys': ['CN_320100']},
    {'dish': '柳州螺蛳粉', 'forbid_city_keys': ['CN_450200']},
    {'dish': 'Liuzhou luosifen', 'forbid_city_keys': ['CN_450200']},
    {'dish': '德州扒鸡', 'forbid_city_keys': ['CN_371400']},
    {'dish': 'Dezhou braised chicken', 'forbid_city_keys': ['CN_371400']},
    {'dish': '潮汕牛肉火锅', 'forbid_city_keys': ['CN_445100', 'CN_440500']},
    {'dish': '潮汕砂锅粥', 'forbid_city_keys': ['CN_445100', 'CN_440500']},
    {'dish': '潮汕生腌', 'forbid_city_keys': ['CN_445100', 'CN_440500']},
    {'dish': 'Chaoshan beef hotpot', 'forbid_city_keys': ['CN_445100', 'CN_440500']},
    {'dish': '天津狗不理', 'forbid_city_keys': ['CN_120000']},
    {'dish': '天津麻花', 'forbid_city_keys': ['CN_120000']},
    {'dish': '天津煎饼果子', 'forbid_city_keys': ['CN_120000']},
    {'dish': '西安肉夹馍', 'forbid_city_keys': ['CN_610100']},
    {'dish': '西安凉皮', 'forbid_city_keys': ['CN_610100']},
    {'dish': '西安羊肉泡馍', 'forbid_city_keys': ['CN_610100']},
    {'dish': "Xi'an roujiamo", 'forbid_city_keys': ['CN_610100']},
    {'dish': 'Xian roujiamo', 'forbid_city_keys': ['CN_610100']},
    {'dish': '哈尔滨红肠', 'forbid_city_keys': ['CN_230100']},
    {'dish': 'Harbin red sausage', 'forbid_city_keys': ['CN_230100']},
    {'dish': '青岛啤酒', 'forbid_city_keys': ['CN_370200']},
    {'dish': 'Tsingtao beer', 'forbid_city_keys': ['CN_370200']},
    {'dish': 'Qingdao beer', 'forbid_city_keys': ['CN_370200']},
    {'dish': '杭州小笼包', 'forbid_city_keys': ['CN_330100']},
    {'dish': '杭州东坡肉', 'forbid_city_keys': ['CN_330100']},
    {'dish': '上海生煎', 'forbid_city_keys': ['CN_310000']},
    {'dish': '上海小笼包', 'forbid_city_keys': ['CN_310000']},
    {'dish': '上海本帮菜', 'forbid_city_keys': ['CN_310000']},
    {'dish': 'Shanghai xiaolongbao', 'forbid_city_keys': ['CN_310000']},
    {'dish': 'Shanghai soup dumplings', 'forbid_city_keys': ['CN_310000']},
    {'dish': '广州早茶', 'forbid_city_keys': ['CN_440100']},
    {'dish': '长沙臭豆腐', 'forbid_city_keys': ['CN_430100']},
    {'dish': '长沙小龙虾', 'forbid_city_keys': ['CN_430100']},
    {'dish': '厦门沙茶面', 'forbid_city_keys': ['CN_350200']},
    {'dish': '泉州面线糊', 'forbid_city_keys': ['CN_350500']},
    {'dish': '福州鱼丸', 'forbid_city_keys': ['CN_350100']},
    {'dish': '福州佛跳墙', 'forbid_city_keys': ['CN_350100']},
    {'dish': '温州瘦肉丸', 'forbid_city_keys': ['CN_330300']},
    {'dish': '宁波汤圆', 'forbid_city_keys': ['CN_330200']},
    {'dish': '嘉兴粽子', 'forbid_city_keys': ['CN_330400']},
    {'dish': '绍兴黄酒', 'forbid_city_keys': ['CN_330600']},
    {'dish': '金华火腿', 'forbid_city_keys': ['CN_330700']},
    {'dish': '乐山钵钵鸡', 'forbid_city_keys': ['CN_511100']},
    {'dish': '乐山跷脚牛肉', 'forbid_city_keys': ['CN_511100']},
    {'dish': '乐山甜皮鸭', 'forbid_city_keys': ['CN_511100']},
    {'dish': '延吉冷面', 'forbid_city_keys': ['CN_222400']},
    {'dish': '延边冷面', 'forbid_city_keys': ['CN_222400']},
    {'dish': '新疆大盘鸡', 'forbid_city_keys': ['CN_650000']},
    {'dish': '新疆羊肉串', 'forbid_city_keys': ['CN_650000']},
    {'dish': '东北锅包肉', 'forbid_city_keys': []},
    {'dish': '东北铁锅炖', 'forbid_city_keys': []},
    {'dish': '云南过桥米线', 'forbid_city_keys': ['CN_530000']},
    {'dish': '四川火锅', 'forbid_city_keys': ['CN_510000']},
    {'dish': '台湾牛肉面', 'forbid_city_keys': ['CN_710000']},
    {'dish': '台湾卤肉饭', 'forbid_city_keys': ['CN_710000']},
    {'dish': '香港奶茶', 'forbid_city_keys': ['CN_810000']},
    {'dish': '澳门蛋挞', 'forbid_city_keys': ['CN_820000']},
    {'dish': '澳门猪扒包', 'forbid_city_keys': ['CN_820000']},
    {'dish': '郑州烩面', 'forbid_city_keys': ['CN_410100']},
    {'dish': '开封灌汤包', 'forbid_city_keys': ['CN_410200']},
    {'dish': '淮南牛肉汤', 'forbid_city_keys': ['CN_340400']},
    {'dish': '淄博烧烤', 'forbid_city_keys': ['CN_370300']},
    {'dish': '保定驴肉火烧', 'forbid_city_keys': ['CN_130600']},
    {'dish': '沧州火锅鸡', 'forbid_city_keys': ['CN_130900']},
    {'dish': '沈阳鸡架', 'forbid_city_keys': ['CN_210100']},
    {'dish': '锦州烧烤', 'forbid_city_keys': ['CN_210700']},
    {'dish': '绵阳米粉', 'forbid_city_keys': ['CN_510700']},
    {'dish': '南昌拌粉', 'forbid_city_keys': ['CN_360100']},
    {'dish': '襄阳牛肉面', 'forbid_city_keys': ['CN_420600']},
    {'dish': '遵义羊肉粉', 'forbid_city_keys': ['CN_520300']},
    {'dish': '衡阳鱼粉', 'forbid_city_keys': ['CN_430400']},
    {'dish': '常德牛肉粉', 'forbid_city_keys': ['CN_430700']},
    {'dish': '普洱茶', 'forbid_city_keys': ['CN_530800']},
    {'dish': "Pu'er tea", 'forbid_city_keys': ['CN_530800']},
    {'dish': 'Puer tea', 'forbid_city_keys': ['CN_530800']},
    {'dish': 'Pu-erh tea', 'forbid_city_keys': ['CN_530800']},
)


def _strip_diacritics(text: str) -> str:
    """Strip combining diacritics (Mn) while keeping Korean Hangul syllables and Japanese Kana intact."""
    out: list[str] = []
    for ch in text:
        code = ord(ch)
        if (0xAC00 <= code <= 0xD7A3) or (0x3040 <= code <= 0x30FF):
            out.append(ch)
        else:
            decomposed = unicodedata.normalize('NFKD', ch)
            out.extend(c for c in decomposed if unicodedata.category(c) != 'Mn')
    return ''.join(out)


def normalize_alias_key(text: str) -> str:
    """Canonical casefold + NFKC + diacritic-folded lookup key."""
    nfkc = unicodedata.normalize('NFKC', text).strip()
    folded = _strip_diacritics(nfkc).casefold()
    folded = re.sub(r"['’`·•]", '', folded)
    folded = re.sub(r'[\s\-_]+', ' ', folded).strip()
    return folded


def _pinyin_title(zh_name: str) -> str:
    if zh_name in _PINYIN_OVERRIDES:
        return _PINYIN_OVERRIDES[zh_name]
    base = zh_name
    for suffix in ('藏族羌族自治州', '土家族苗族自治州', '布依族苗族自治州', '苗族侗族自治州',
                   '哈尼族彝族自治州', '壮族苗族自治州', '傣族景颇族自治州', '傈僳族自治州',
                   '朝鲜族自治州', '回族自治州', '蒙古族藏族自治州', '柯尔克孜自治州',
                   '哈萨克自治州', '蒙古自治州', '白族自治州', '傣族自治州', '彝族自治州',
                   '藏族自治州', '自治州', '特别行政区', '地区', '林区', '盟', '市', '县', '州'):
        if base.endswith(suffix) and len(base) > len(suffix):
            # Never strip a single-char suffix like '州' from 2-character city names (e.g. 扬州/德州/贺州/鄂州)!
            if len(suffix) == 1 and len(base) <= 2:
                continue
            base = base[:-len(suffix)]
            break
    if base in _PINYIN_OVERRIDES:
        return _PINYIN_OVERRIDES[base]
    from pypinyin import Style, lazy_pinyin

    syls = lazy_pinyin(base, style=Style.NORMAL)
    joined = ''.join(s for s in syls if s.isalpha())
    return joined.capitalize() if joined else zh_name


def _make_slug(en_name: str, adcode: str, used_slugs: set[str]) -> str:
    raw = re.sub(r'[^a-z0-9]+', '_', _strip_diacritics(en_name).casefold()).strip('_')
    if not raw:
        raw = f'cn_{adcode}'
    if raw not in used_slugs:
        used_slugs.add(raw)
        return raw
    candidate = f'{raw}_{adcode[:4]}'
    used_slugs.add(candidate)
    return candidate


def _derive_parent_chain_for_city(adcode: str) -> list[str]:
    prov = adcode[:2]
    prov_code = f'{prov}0000'
    if prov in MUNICIPALITY_PROVINCE_PREFIXES or prov == '71':
        return ['CN', f'CN_{prov_code}']
    return ['CN', f'CN_{prov_code}', f'CN_{adcode}']


def compile_geo_catalog(
    *,
    places_dir: Path = PLACES_DIR,
    city_boxes_path: Path = CITY_BOXES_PATH,
) -> dict[str, Any]:
    """Deterministically compile the full GB/T 2260 + 8-language geo catalog JSON structure."""
    # Verify uniqueness of GB/T 2260 city adcodes
    seen_adcodes: set[str] = set()
    for adcode, _, _, _ in _GB2260_CITIES:
        if not re.fullmatch(r'[0-9]{6}', adcode):
            raise ValueError(f'Invalid 6-digit GB/T 2260 adcode: {adcode!r}')
        if adcode in seen_adcodes:
            raise ValueError(f'Duplicate GB/T 2260 city adcode: {adcode!r}')
        seen_adcodes.add(adcode)

    # Load optional city bboxes from knowledge/places/city-boxes.amap.json for curated cities
    amap_boxes: dict[str, list[float]] = {}
    if city_boxes_path.is_file():
        raw_boxes = json.loads(city_boxes_path.read_text(encoding='utf-8'))
        for slug, coords in raw_boxes.items():
            if isinstance(coords, list) and len(coords) == 4:
                amap_boxes[str(slug).lower()] = [float(x) for x in coords]

    provinces_table: dict[str, dict[str, Any]] = {}
    for adcode, full_zh, short_zh, en_name, is_muni, narrow_choices in _PROVINCES:
        provinces_table[adcode] = {
            'adcode': adcode,
            'province_key': f'CN_{adcode}',
            'official_zh': full_zh,
            'short_zh': short_zh,
            'en': en_name,
            'is_municipality_or_sar': is_muni,
            'narrow_choices_zh': list(narrow_choices),
        }

    used_slugs: set[str] = set()
    # Reserve curated slugs first for 100% backward compatibility
    for ov in _CURATED_CITY_OVERRIDES.values():
        if 'slug' in ov:
            used_slugs.add(str(ov['slug']))

    admin_cities: dict[str, dict[str, Any]] = {}
    alias_index: dict[str, list[dict[str, Any]]] = {}

    def _add_alias(raw_alias: str, city_key: str, *, priority: int = 10, require_word_boundary: bool = False) -> None:
        key = normalize_alias_key(raw_alias)
        if not key:
            return
        if key.isascii() and len(key) <= 3 and key not in _SHORT_ASCII_ALIAS_ALLOWLIST:
            return
        bucket = alias_index.setdefault(key, [])
        for existing in bucket:
            if existing['city_key'] == city_key:
                existing['priority'] = min(existing['priority'], priority)
                return
        bucket.append({
            'city_key': city_key,
            'surface': raw_alias,
            'priority': priority,
            'ascii': key.isascii(),
            'require_word_boundary': require_word_boundary or key.isascii(),
        })

    for adcode, official_zh, short_zh, level in _GB2260_CITIES:
        city_key = f'CN_{adcode}'
        prov_code = f'{adcode[:2]}0000'
        ov = _CURATED_CITY_OVERRIDES.get(adcode, {})

        en_name = str(ov.get('names', {}).get('en') or _pinyin_title(short_zh))
        slug = str(ov.get('slug') or _make_slug(en_name, adcode, used_slugs))

        if 'names' in ov:
            names = {loc: str(ov['names'].get(loc, en_name)) for loc in SUPPORTED_LOCALES}
        else:
            names = {
                'zh': short_zh,
                'en': en_name,
                'ja': short_zh,
                'ko': en_name,
                'fr': en_name,
                'es': en_name,
                'ru': en_name,
                'de': en_name,
            }

        bbox = list(ov['bbox']) if 'bbox' in ov else amap_boxes.get(slug)
        core_bbox = list(ov['core_bbox']) if 'core_bbox' in ov else None
        center = list(ov['center']) if 'center' in ov else None
        if center is None and bbox is not None:
            center = [round((bbox[0] + bbox[1]) / 2.0, 4), round((bbox[2] + bbox[3]) / 2.0, 4)]

        admin_cities[city_key] = {
            'city_key': city_key,
            'adcode': adcode,
            'province_adcode': prov_code,
            'slug': slug,
            'official_zh': official_zh,
            'short_zh': short_zh,
            'level': level,
            'admin_parent_chain': _derive_parent_chain_for_city(adcode),
            'names': names,
            'center': center,
            'bbox': bbox,
            'core_bbox': core_bbox,
            'require_suffix': adcode in _REQUIRE_SUFFIX_ADCODES,
        }

        # Populate aliases cleanly (avoid common-noun bare collisions)
        base_prio = 1 if adcode in _CURATED_CITY_OVERRIDES else 20
        _add_alias(official_zh, city_key, priority=base_prio)
        if adcode not in _REQUIRE_SUFFIX_ADCODES and level != 'region_tw':
            _add_alias(short_zh, city_key, priority=base_prio)
        elif level == 'region_tw':
            # Taiwan is matched as province narrow_region unless explicit Taipei/Kaohsiung anchor
            pass

        for raw_a in ov.get('aliases', ()):
            if level == 'region_tw':
                continue
            if adcode in _REQUIRE_SUFFIX_ADCODES and raw_a == short_zh:
                continue
            _add_alias(str(raw_a), city_key, priority=base_prio)

        if adcode not in _SECONDARY_PINYIN_ADCODES and level != 'region_tw':
            if adcode not in _REQUIRE_SUFFIX_ADCODES:
                _add_alias(en_name, city_key, priority=base_prio + 2, require_word_boundary=True)

    # Sort alias index deterministically
    sorted_alias_index: dict[str, list[dict[str, Any]]] = {}
    for k in sorted(alias_index.keys()):
        sorted_alias_index[k] = sorted(alias_index[k], key=lambda item: (item['priority'], item['city_key']))

    # Sort sub-anchors, route aliases, macro regions, homonyms, protected spans
    payload_body: dict[str, Any] = {
        'schema_version': 'g2c-gbt2260-geo-catalog.v1',
        'supported_locales': list(SUPPORTED_LOCALES),
        'stats': {
            'province_count': len(provinces_table),
            'city_count': len(admin_cities),
            'alias_key_count': len(sorted_alias_index),
            'route_alias_count': len(_ROUTE_ALIASES),
            'sub_anchor_count': len(_SUB_ANCHORS),
            'homonym_count': len(_HOMONYMS),
        },
        'provinces': provinces_table,
        'cities': admin_cities,
        'alias_index': sorted_alias_index,
        'route_aliases': list(_ROUTE_ALIASES),
        'macro_regions': list(_MACRO_REGIONS),
        'sub_anchors': list(_SUB_ANCHORS),
        'homonyms': list(_HOMONYMS),
        'protected_streets': list(_PROTECTED_STREETS),
        'protected_transit_routes': list(_PROTECTED_TRANSIT_ROUTES),
        'protected_hotel_brands': list(_PROTECTED_HOTEL_BRANDS),
        'protected_food_dishes': list(_PROTECTED_FOOD_DISHES),
    }

    digest = sha256(
        json.dumps(payload_body, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode('utf-8')
    ).hexdigest()[:16]
    return {
        'catalog_version': f'gbt2260.v1+{digest}',
        **payload_body,
    }


def serialize_catalog(catalog: Mapping[str, Any]) -> str:
    return json.dumps(catalog, ensure_ascii=False, sort_keys=True, indent=2) + '\n'


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description='Compile G2C GB/T 2260 + 8-language geo catalog artifact.')
    parser.add_argument('--output', type=Path, default=DEFAULT_OUTPUT_PATH, help='Output JSON artifact path.')
    parser.add_argument('--check', action='store_true', help='Verify committed artifact matches compiler output.')
    args = parser.parse_args(argv)

    compiled = compile_geo_catalog()
    rendered = serialize_catalog(compiled)

    if args.check:
        if not args.output.is_file():
            print(f'FAIL: compiled geo catalog missing at {args.output}', file=sys.stderr)
            return 1
        existing = args.output.read_text(encoding='utf-8')
        if existing != rendered:
            print(
                f'FAIL: committed geo catalog {args.output} is out of date with compiler output; '
                're-run lio_v4_geo_compiler.py',
                file=sys.stderr,
            )
            return 1
        print(
            f'OK: {args.output.name} matches compiler byte-for-byte '
            f'({compiled["catalog_version"]}, {compiled["stats"]})'
        )
        return 0

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(rendered, encoding='utf-8')
    print(
        f'WROTE {args.output} ({compiled["catalog_version"]}, '
        f'provinces={compiled["stats"]["province_count"]}, '
        f'cities={compiled["stats"]["city_count"]}, '
        f'aliases={compiled["stats"]["alias_key_count"]})'
    )
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
