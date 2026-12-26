"""Destination isolation and deterministic cross-city landmark conflict guard for Lio planning."""
from dataclasses import dataclass
import re
import unicodedata


@dataclass(frozen=True)
class CityProfile:
    code: str
    aliases: tuple[str, ...]
    zh_city_names: tuple[str, ...]
    en_city_names: tuple[str, ...]
    landmarks: tuple[re.Pattern, ...]


@dataclass(frozen=True)
class CrossCityConflict:
    target_code: str
    foreign_cities: tuple[str, ...]
    match_count: int
    matches: tuple[tuple[str, str], ...] = ()


def _rx(pattern: str) -> re.Pattern:
    return re.compile(pattern, re.I)


# Generic "长城" / "Great Wall" is valid not only in Beijing but also in Great Wall border cities.
# Specific Beijing sections (八达岭/慕田峪/司马台/居庸关) remain strictly Beijing.
_GREAT_WALL_GENERIC = _rx(
    r'(?<!汽车)(?<!葡萄酒)(?<!保险)(?<!宽带)(?<!证券)(?<!基金)长城(?!汽车|葡萄酒|保险|宽带|证券|基金|街|路|大厦|广场|酒店|宾馆)'
    r'|\bGreat\s+Wall(?:\s+of\s+China)?\b'
)
_GREAT_WALL_CITIES = frozenset({'beijing', 'tianjin', 'chengde', 'qinhuangdao', 'zhangjiakou', 'jiayuguan', 'datong'})

CITY_PROFILES: tuple[CityProfile, ...] = (
    CityProfile(
        code='beijing',
        aliases=('北京', '北京市', 'beijing', 'peking'),
        zh_city_names=('北京',),
        en_city_names=('Beijing', 'Peking'),
        landmarks=(
            _rx(r'(?<!台北)(?<!沈阳)(?<!香港)(?<!岭南)(?<!江南)(?<!小)故宫博物院'),
            _rx(r'(?<!台北)(?<!沈阳)(?<!香港)(?<!岭南)(?<!江南)(?<!小)故宫(?!路|街|站|餐厅|酒店)'),
            _rx(r'紫禁城'),
            _rx(r'天安门广场|天安门(?!路|街|站)'),
            _rx(r'八达岭长城|八达岭'),
            _rx(r'慕田峪长城|慕田峪'),
            _rx(r'司马台长城|居庸关长城'),
            _rx(r'颐和园|圆明园'),
            _rx(r'天坛公园|(?<![大])天坛(?!大佛|路|街|站)'),
            _rx(r'王府井步行街|王府井(?!百货|奥莱|购物中心)'),
            _rx(r'景山公园|(?<![夜风全观风海山])景山(?!路|街|大道|区|镇|村|酒店)'),
            _rx(r'南锣鼓巷|什刹海|雍和宫|前门大街|恭王府|北海公园|北京奥林匹克公园|水立方'),
            _rx(r'\bForbidden\s+City\b'),
            _rx(r'(?<!Taipei\s)(?<!Hong\sKong\s)(?<!Shenyang\s)\b(?:The\s+)?Palace\s+Museum\b'),
            _rx(r'\bTiananmen(?:\s+Square)?\b'),
            _rx(r'\b(?:Badaling|Mutianyu|Simatai|Juyongguan)(?:\s+Great\s+Wall)?\b'),
            _rx(r'\b(?:Old\s+)?Summer\s+Palace\b|\bYuanmingyuan\b'),
            _rx(r'\bTemple\s+of\s+Heaven\b'),
            _rx(r'\bWangfujing\b|\bJingshan\s+Park\b|\bNanluoguxiang\b|\bShichahai\b'),
            _rx(r'\bLama\s+Temple\b|\bYonghe\s+Temple\b|\bQianmen\s+Street\b|\bBeihai\s+Park\b'),
            _rx(r"\bPrince\s+Gong'?s\s+Mansion\b|\bBeijing\s+Olympic\s+Park\b"),
        ),
    ),
    CityProfile(
        code='shanghai',
        aliases=('上海', '上海市', 'shanghai'),
        zh_city_names=('上海',),
        en_city_names=('Shanghai',),
        landmarks=(
            _rx(r'(?<![小老新])外滩(?!路|街|餐厅|酒店|菜)'),
            _rx(r'东方明珠(?:广播电视塔)?'),
            _rx(r'豫园(?!路|街|站|餐厅)'),
            _rx(r'上海城隍庙|上海新天地|陆家嘴|南京路步行街|田子坊|武康路|武康大楼|静安寺|朱家角|上海迪士尼|上海中心大厦|金茂大厦'),
            _rx(r'\bThe\s+Bund\b|\bOriental\s+Pearl(?:\s+Tower)?\b'),
            _rx(r'\bYu(?:yuan)?\s+Garden\b|\bLujiazui\b|\bTianzifang\b|\bWukang\s+(?:Road|Mansion)\b'),
            _rx(r"\bJing'?an\s+Temple\b|\bZhujiajiao\b|\bShanghai\s+(?:Disneyland|Tower)\b"),
            _rx(r'\bNanjing\s+Road\s+Pedestrian\b'),
        ),
    ),
    CityProfile(
        code='guangzhou',
        aliases=('广州', '广州市', 'guangzhou', 'canton'),
        zh_city_names=('广州',),
        en_city_names=('Guangzhou', 'Canton'),
        landmarks=(
            _rx(r'广州塔|小蛮腰'),
            _rx(r'陈家祠|沙面岛|(?<![长白金])沙面(?!包|条|馆|粉)'),
            _rx(r'永庆坊|上下九步行街|上下九|北京路步行街'),
            _rx(r'珠江夜游|珠江新城|白云山|广州长隆|长隆野生动物世界|越秀公园|南越王博物院|南越王墓|石室圣心大教堂|东山口|花城广场|广东省博物馆'),
            _rx(r'\bCanton\s+Tower\b|\bChen\s+Clan\s+Ancestral\s+Hall\b'),
            _rx(r'\bShamian(?:\s+Island)?\b|\bYongqing\s*Fang\b|\bShangxiajiu\b'),
            _rx(r'\bPearl\s+River\s+Night\s+Cruise\b|\bZhujiang\s+New\s+Town\b|\bBaiyun\s+Mountain\b'),
            _rx(r'\bChimelong\s+Safari\s+Park\b|\bYuexiu\s+Park\b|\bNanyue\s+King\b|\bHuacheng\s+Square\b'),
        ),
    ),
    CityProfile(
        code='xian',
        aliases=('西安', '西安市', "xi'an", 'xian'),
        zh_city_names=('西安',),
        en_city_names=("Xi'an", 'Xian'),
        landmarks=(
            _rx(r'兵马俑|秦始皇帝陵博物院|秦始皇兵马俑'),
            _rx(r'大雁塔|小雁塔|大唐不夜城|大唐芙蓉园|回民街|西安城墙|华清宫|华清池|陕西历史博物馆|碑林博物馆|西安钟楼|西安鼓楼'),
            _rx(r'\bTerracotta\s+(?:Army|Warriors)\b'),
            _rx(r'\b(?:Giant|Big|Small)\s+Wild\s+Goose\s+Pagoda\b'),
            _rx(r'\bGrand\s+Tang\s+Mall\b|\bDatang\s+Everbright\s+City\b|\bTang\s+Paradise\b'),
            _rx(r"\bXi'?an\s+City\s+Wall\b|\bHuaqing\s+Palace\b|\bShaanxi\s+History\s+Museum\b|\bBeilin\s+Museum\b"),
        ),
    ),
    CityProfile(
        code='chengdu',
        aliases=('成都', '成都市', 'chengdu'),
        zh_city_names=('成都',),
        en_city_names=('Chengdu',),
        landmarks=(
            _rx(r'宽窄巷子'),
            _rx(r'(?:成都)?大熊猫繁育研究基地|(?:成都)?大?熊猫基地'),
            _rx(r'武侯祠|锦里古街|锦里(?!路|街|酒店)|杜甫草堂|春熙路|成都太古里|远洋太古里|青羊宫|文殊院|鹤鸣茶社|都江堰|青城山'),
            _rx(r'\bKuanzhai\s+Alley\b|\bWide\s+and\s+Narrow\s+Alley\b'),
            _rx(r'\b(?:Chengdu\s+)?(?:Research\s+Base\s+of\s+Giant\s+Panda\s+Breeding|Giant\s+Panda\s+Base|Panda\s+Base)\b'),
            _rx(r'\bWuhou\s+(?:Shrine|Temple)\b|\bJinli\s+(?:Ancient\s+)?Street\b|\bDu\s+Fu\s+Thatched\s+Cottage\b'),
            _rx(r'\bChunxi\s+Road\b|\bQingyang\s+Palace\b|\bWenshu\s+Monastery\b|\bDujiangyan\b|\bMount\s+Qingcheng\b'),
        ),
    ),
    CityProfile(
        code='chongqing',
        aliases=('重庆', '重庆市', 'chongqing'),
        zh_city_names=('重庆',),
        en_city_names=('Chongqing',),
        landmarks=(
            _rx(r'洪崖洞|李子坝(?:轻轨)?|解放碑|磁器口(?:古镇)?|长江索道|朝天门|重庆来福士|鹅岭二厂|山城步道|十八梯|南山一棵树|大足石刻'),
            _rx(r'\bHongya(?:dong|\s+Cave)\b|\bLiziba\b|\bJiefangbei\b|\bCiqikou\b'),
            _rx(r'\bYangtze\s+River\s+Cableway\b|\bChaotianmen\b|\bShibati\b|\bDazu\s+Rock\s+Carvings\b'),
        ),
    ),
    CityProfile(
        code='hangzhou',
        aliases=('杭州', '杭州市', 'hangzhou'),
        zh_city_names=('杭州',),
        en_city_names=('Hangzhou',),
        landmarks=(
            _rx(r'(?<![瘦小])(?<!惠州)(?<!福州)(?<!颍州)(?<!许昌)西湖(?!路|街|区|醋鱼|龙井|牛肉羹)'),
            _rx(r'灵隐寺|雷峰塔|断桥残雪|苏堤|白堤|三潭印月|西溪(?:国家)?湿地(?:公园)?|河坊街|清河坊|龙井村|飞来峰|九溪烟树|钱塘江'),
            _rx(r'(?<!Slender\s)(?<!Huizhou\s)(?<!Fuzhou\s)\bWest\s+Lake\b'),
            _rx(r'\bLingyin\s+Temple\b|\bLeifeng\s+Pagoda\b|\bSu\s+Causeway\b|\bXixi\s+Wetland\b'),
            _rx(r'\bHefang\s+Street\b|\bLongjing\s+Village\b|\bFeilai\s+Feng\b'),
        ),
    ),
    CityProfile(
        code='shenzhen',
        aliases=('深圳', '深圳市', 'shenzhen'),
        zh_city_names=('深圳',),
        en_city_names=('Shenzhen',),
        landmarks=(
            _rx(r'世界之窗|深圳湾公园|大梅沙|小梅沙|莲花山公园|华侨城创意文化园|东部华侨城|平安金融中心|锦绣中华'),
            _rx(r'\bWindow\s+of\s+the\s+World\b|\bShenzhen\s+Bay\s+Park\b|\bDameisha\b|\bLianhuashan\s+Park\b'),
            _rx(r'\bOCT\s+Loft\b|\bPing\s+An\s+Finance\s+Cent(?:re|er)\b|\bSplendid\s+China\b'),
        ),
    ),
    CityProfile(
        code='suzhou',
        aliases=('苏州', '苏州市', 'suzhou'),
        zh_city_names=('苏州',),
        en_city_names=('Suzhou',),
        landmarks=(
            _rx(r'拙政园|留园|狮子林|虎丘|寒山寺|平江路|山塘街|七里山塘|金鸡湖|苏州博物馆|周庄|同里古镇'),
            _rx(r"\bHumble\s+Administrator'?s\s+Garden\b|\bLingering\s+Garden\b|\bLion\s+Grove\s+Garden\b"),
            _rx(r'\bTiger\s+Hill\b|\bHanshan\s+Temple\b|\bPingjiang\s+Road\b|\bShantang\s+Street\b'),
            _rx(r'\bJinji\s+Lake\b|\bSuzhou\s+Museum\b|\bZhouzhuang\b'),
        ),
    ),
    CityProfile(
        code='nanjing',
        aliases=('南京', '南京市', 'nanjing'),
        zh_city_names=('南京',),
        en_city_names=('Nanjing',),
        landmarks=(
            _rx(r'中山陵|夫子庙|秦淮河|明孝陵|南京总统府|玄武湖|鸡鸣寺|紫金山|南京博物院|老门东'),
            _rx(r'\bSun\s+Yat-sen\s+Mausoleum\b|\bFuzimiao\b|\bQinhuai\s+River\b|\bMing\s+Xiaoling\b'),
            _rx(r'\bXuanwu\s+Lake\b|\bJiming\s+Temple\b|\bNanjing\s+Museum\b|\bLaomendong\b'),
        ),
    ),
    CityProfile(
        code='guilin',
        aliases=('桂林', '桂林市', '阳朔', '阳朔县', 'guilin', 'yangshuo'),
        zh_city_names=('桂林', '阳朔'),
        en_city_names=('Guilin', 'Yangshuo'),
        landmarks=(
            _rx(r'漓江|象鼻山|遇龙河|龙脊梯田|阳朔西街|十里画廊|兴坪古镇'),
            _rx(r'\bLi\s+River\b|\bElephant\s+Trunk\s+Hill\b|\bYulong\s+River\b|\bLongji\s+Rice\s+Terraces\b'),
            _rx(r'\bYangshuo\s+West\s+Street\b|\bXingping\b'),
        ),
    ),
    CityProfile(
        code='hongkong',
        aliases=('香港', '香港特别行政区', 'hong kong', 'hongkong'),
        zh_city_names=('香港',),
        en_city_names=('Hong Kong',),
        landmarks=(
            _rx(r'维多利亚港|维港|太平山顶|尖沙咀|铜锣湾|旺角|香港迪士尼|香港海洋公园|兰桂坊|大屿山|天坛大佛'),
            _rx(r'\bVictoria\s+Harbou?r\b|\bVictoria\s+Peak\b|\bTsim\s+Sha\s+Tsui\b|\bCauseway\s+Bay\b'),
            _rx(r'\bMong\s+Kok\b|\bHong\s+Kong\s+Disneyland\b|\bLan\s+Kwai\s+Fong\b|\bLantau\s+Island\b|\bTian\s+Tan\s+Buddha\b'),
        ),
    ),
    CityProfile(
        code='macau',
        aliases=('澳门', '澳门特别行政区', 'macau', 'macao'),
        zh_city_names=('澳门',),
        en_city_names=('Macau', 'Macao'),
        landmarks=(
            _rx(r'大三巴(?:牌坊)?|澳门威尼斯人|官也街|妈阁庙|议事亭前地'),
            _rx(r"\bRuins\s+of\s+St\.?\s*Paul'?s\b|\bSenado\s+Square\b|\bA-Ma\s+Temple\b|\bTaipa\s+Village\b|\bRua\s+do\s+Cunha\b"),
        ),
    ),
    CityProfile(
        code='xiamen',
        aliases=('厦门', '厦门市', 'xiamen'),
        zh_city_names=('厦门',),
        en_city_names=('Xiamen',),
        landmarks=(
            _rx(r'鼓浪屿|曾厝垵|沙坡尾|厦门大学|环岛路|南普陀寺'),
            _rx(r"\bGulangyu\b|\bZengcuo'?an\b|\bShapowei\b|\bXiamen\s+University\b|\bNanputuo\s+Temple\b"),
        ),
    ),
    CityProfile(
        code='wuhan',
        aliases=('武汉', '武汉市', 'wuhan'),
        zh_city_names=('武汉',),
        en_city_names=('Wuhan',),
        landmarks=(
            _rx(r'黄鹤楼|户部巷|湖北省博物馆|武汉长江大桥|东湖绿道|昙华林|江汉路步行街'),
            _rx(r'\bYellow\s+Crane\s+Tower\b|\bHubu\s+Alley\b|\bHubei\s+Provincial\s+Museum\b|\bTanhualin\b'),
        ),
    ),
    CityProfile(
        code='changsha',
        aliases=('长沙', '长沙市', 'changsha'),
        zh_city_names=('长沙',),
        en_city_names=('Changsha',),
        landmarks=(
            _rx(r'橘子洲(?:头)?|岳麓山|岳麓书院|太平老街|坡子街|湖南博物院|长沙五一广场'),
            _rx(r'\bOrange\s+Isle\b|\bYuelu\s+(?:Mountain|Academy)\b|\bPozi\s+Street\b|\bHunan\s+Museum\b'),
        ),
    ),
    CityProfile(
        code='qingdao',
        aliases=('青岛', '青岛市', 'qingdao'),
        zh_city_names=('青岛',),
        en_city_names=('Qingdao',),
        landmarks=(
            _rx(r'青岛栈桥|八大关|崂山|五四广场|信号山|青岛啤酒博物馆'),
            _rx(r'\bZhanqiao\s+Pier\b|\bBadaguan\b|\bMount\s+Lao\b|\bMay\s+Fourth\s+Square\b|\bTsingtao\s+Beer\s+Museum\b'),
        ),
    ),
    CityProfile(
        code='harbin',
        aliases=('哈尔滨', '哈尔滨市', 'harbin'),
        zh_city_names=('哈尔滨',),
        en_city_names=('Harbin',),
        landmarks=(
            _rx(r'冰雪大世界|哈尔滨中央大街|圣索菲亚教堂|索菲亚教堂|太阳岛'),
            _rx(r'\bHarbin\s+Ice\s+and\s+Snow\s+World\b|\bZhongyang\s+Street\b|\bSaint\s+Sophia\s+Cathedral\b'),
        ),
    ),
    CityProfile(
        code='sanya',
        aliases=('三亚', '三亚市', 'sanya'),
        zh_city_names=('三亚',),
        en_city_names=('Sanya',),
        landmarks=(
            _rx(r'亚龙湾|天涯海角|蜈支洲岛|南山文化旅游区|大东海'),
            _rx(r'\bYalong\s+Bay\b|\bWuzhizhou\s+Island\b|\bTianya\s+Haijiao\b'),
        ),
    ),
    CityProfile(
        code='lijiang',
        aliases=('丽江', '丽江市', 'lijiang'),
        zh_city_names=('丽江',),
        en_city_names=('Lijiang',),
        landmarks=(
            _rx(r'丽江古城|玉龙雪山|束河古镇|蓝月谷'),
            _rx(r'\bLijiang\s+Old\s+Town\b|\bJade\s+Dragon\s+Snow\s+Mountain\b|\bShuhe\s+Ancient\s+Town\b'),
        ),
    ),
    CityProfile(
        code='dali',
        aliases=('大理', '大理市', '大理白族自治州', 'dali'),
        zh_city_names=('大理',),
        en_city_names=('Dali',),
        landmarks=(
            _rx(r'洱海|大理古城|苍山|崇圣寺三塔|喜洲古镇'),
            _rx(r'\bErhai\s+Lake\b|\bDali\s+Ancient\s+City\b|\bCangshan\b'),
        ),
    ),
    CityProfile(
        code='lhasa',
        aliases=('拉萨', '拉萨市', 'lhasa'),
        zh_city_names=('拉萨',),
        en_city_names=('Lhasa',),
        landmarks=(
            _rx(r'布达拉宫|大昭寺|八廓街|罗布林卡'),
            _rx(r'\bPotala\s+Palace\b|\bJokhang\s+Temple\b|\bBarkhor\s+Street\b'),
        ),
    ),
    CityProfile(
        code='zhangjiajie',
        aliases=('张家界', '张家界市', 'zhangjiajie'),
        zh_city_names=('张家界',),
        en_city_names=('Zhangjiajie',),
        landmarks=(
            _rx(r'天门山|武陵源|张家界国家森林公园|百龙天梯'),
            _rx(r'\bTianmen\s+Mountain\b|\bWulingyuan\b'),
        ),
    ),
    CityProfile(
        code='tianjin',
        aliases=('天津', '天津市', 'tianjin'),
        zh_city_names=('天津',),
        en_city_names=('Tianjin',),
        landmarks=(
            _rx(r'天津之眼|意式风情区|瓷房子|天津五大道'),
            _rx(r'\bTianjin\s+Eye\b|\bFive\s+Great\s+Avenues\b'),
        ),
    ),
    CityProfile(
        code='kunming',
        aliases=('昆明', '昆明市', 'kunming'),
        zh_city_names=('昆明',),
        en_city_names=('Kunming',),
        landmarks=(
            _rx(r'昆明石林|滇池|翠湖公园'),
            _rx(r'\bStone\s+Forest\b|\bDianchi\s+Lake\b'),
        ),
    ),
)

# Extra city-name aliases that allow Great Wall mentions without being Beijing.
_EXTRA_CITY_ALIASES: dict[str, str] = {
    '承德': 'chengde', '承德市': 'chengde', 'chengde': 'chengde',
    '秦皇岛': 'qinhuangdao', '秦皇岛市': 'qinhuangdao', 'qinhuangdao': 'qinhuangdao',
    '张家口': 'zhangjiakou', '张家口市': 'zhangjiakou', 'zhangjiakou': 'zhangjiakou',
    '嘉峪关': 'jiayuguan', '嘉峪关市': 'jiayuguan', 'jiayuguan': 'jiayuguan',
    '大同': 'datong', '大同市': 'datong', 'datong': 'datong',
}

_PROFILES_BY_CODE: dict[str, CityProfile] = {p.code: p for p in CITY_PROFILES}
_ALIAS_TO_CODE: dict[str, str] = {}


def _norm_key(text: str) -> str:
    return ''.join(ch for ch in unicodedata.normalize('NFKC', text).casefold() if ch.isalnum())


for _profile in CITY_PROFILES:
    for _alias in _profile.aliases:
        _ALIAS_TO_CODE[_norm_key(_alias)] = _profile.code
for _alias, _code in _EXTRA_CITY_ALIASES.items():
    _ALIAS_TO_CODE[_norm_key(_alias)] = _code

_CITY_SUFFIXES = ('特别行政区', '白族自治州', '自治州', '地区', '市')

# Mask street / venue / food names named after another city (e.g. Guangzhou's 北京路步行街,
# Shanghai's 南京路, 北京烤鸭, 重庆火锅, 杭州小笼包) when scanning for city-name mentions.
_ALL_ZH_CITIES = '|'.join(
    re.escape(name)
    for name in sorted({n for p in CITY_PROFILES for n in p.zh_city_names}, key=len, reverse=True)
)
_ALL_EN_CITIES = '|'.join(
    re.escape(name)
    for name in sorted({n for p in CITY_PROFILES for n in p.en_city_names}, key=len, reverse=True)
)
_STREET_OR_DISH_ZH = re.compile(
    rf'(?:{_ALL_ZH_CITIES})(?:[东西南北中])?(?:路步行街|步行街|大街|大道|路|街|巷|胡同|桥|广场|饭店|餐厅|菜馆|菜|烤鸭|火锅|小笼包|早茶|拉面|米粉|小吃|啤酒)'
)
_STREET_OR_DISH_EN = re.compile(
    rf'\b(?:{_ALL_EN_CITIES})\s+(?:Road|Rd|Street|St|Avenue|Ave|Square|Duck|Hotpot|Cuisine|Food|Style|Beer|Noodles?)\b',
    re.I,
)
_ORIGIN_ZH = re.compile(
    rf'(?:(?:从|由)\s*(?:{_ALL_ZH_CITIES})(?:市)?(?:\s*(?:出发|飞|直飞|坐|乘|过来|过去|到|去|启程))?'
    rf'|(?:{_ALL_ZH_CITIES})(?:市)?\s*(?:出发|直飞|飞往|飞到|飞来|高铁到|高铁去|动车到|启程))'
)
_ORIGIN_EN = re.compile(
    rf'\b(?:from|departing(?:\s+from)?|flying\s+from|leaving)\s+(?:{_ALL_EN_CITIES})\b',
    re.I,
)
_NEGATED_CITY_ZH = re.compile(
    rf'(?:不要|别(?:再)?|不用|不是|不去|不想去|换掉|先?不管|先?别管|除了|别给我(?:推荐|安排|规划)?)\s*(?:去|在|到)?\s*(?:{_ALL_ZH_CITIES})(?:市)?'
)
_NEGATED_CITY_EN = re.compile(
    rf"\b(?:not|no|don'?t|do\s+not|instead\s+of|rather\s+than|skip|forget|cancel)\s+(?:to\s+|in\s+|for\s+|visiting\s+)?(?:{_ALL_EN_CITIES})\b",
    re.I,
)

# Clauses that reference another city's landmark solely for comparison, contrast, metaphor, or past travel.
_COMPARATIVE_CLAUSE = re.compile(
    r'相比|对比|比起|不同于|不像|类似(?:于)?|犹如|堪比|媲美|相当于|素有|被誉为|被称为|号称|'
    r'如果(?:你)?(?:之前|以前|已经)?去过|刚从|之前去过|曾经去过|而非|而不是|不是去|'
    r'\b(?:unlike|compared\s+(?:to|with)|similar\s+to|like\s+the|rather\s+than|instead\s+of|'
    r'after\s+visiting|coming\s+from|if\s+you(?:\'ve|\s+have)\s+(?:already\s+)?visited|not\s+the)\b',
    re.I,
)
_CLAUSE_SPLIT = re.compile(r'[\n。！？!?；;]+|(?<=\.)\s+')

# Per-city compiled city-name patterns (Chinese & English word boundaries).
_CITY_NAME_PATTERNS: dict[str, tuple[re.Pattern, ...]] = {
    p.code: tuple(
        [re.compile(re.escape(n)) for n in p.zh_city_names]
        + [re.compile(rf'\b{re.escape(n)}\b', re.I) for n in p.en_city_names]
    )
    for p in CITY_PROFILES
}


def canonical_city(name: str | None, *, hints: tuple[str | None, ...] = ()) -> str | None:
    """Resolve a destination name (or its administrative parent hints) to a canonical city code."""
    for candidate in (name, *hints):
        if type(candidate) is not str or not candidate.strip():
            continue
        cleaned = candidate.strip()
        key = _norm_key(cleaned)
        if key in _ALIAS_TO_CODE:
            return _ALIAS_TO_CODE[key]
        for suffix in _CITY_SUFFIXES:
            if cleaned.endswith(suffix) and len(cleaned) > len(suffix):
                subkey = _norm_key(cleaned[:-len(suffix)])
                if subkey in _ALIAS_TO_CODE:
                    return _ALIAS_TO_CODE[subkey]
    return None


def destination_constraint_prompt(destination: str, *, resolved_name: str | None = None) -> str:
    """Strong destination lock injected at the very top of planning/discussion system prompts."""
    clean = ' '.join(destination.split())
    label = clean
    if resolved_name:
        resolved_clean = ' '.join(resolved_name.split())
        dest_code = canonical_city(clean)
        resolved_code = canonical_city(resolved_clean)
        compatible = dest_code is None or resolved_code is None or dest_code == resolved_code
        if (compatible and resolved_clean and resolved_clean.casefold() != clean.casefold()
                and clean not in resolved_clean):
            label = f'{clean} ({resolved_clean})'
    return (
        f'Confirmed destination: {label}. '
        f'Plan and discuss ONLY for {label}. '
        f'Every attraction, landmark, neighborhood, museum, park, restaurant, transit suggestion, and day-by-day stop '
        f'MUST belong to {label} (or its immediate surrounding area when explicitly requested by the traveler). '
        'Strictly forbid mixing attractions, landmarks, or itineraries from any other city. '
        'Ignore any earlier conversation turns, saved preferences, or previous discussions about other cities; '
        f'ground every suggested stop exclusively in {label}.\n\n'
    )


def _strip_non_destination_city_mentions(text: str, *, strip_negated: bool = False) -> str:
    """Blank out street/dish names and origin/departure phrases so they are not mistaken for target cities."""
    cleaned = _STREET_OR_DISH_ZH.sub(' ', text)
    cleaned = _STREET_OR_DISH_EN.sub(' ', cleaned)
    cleaned = _ORIGIN_ZH.sub(' ', cleaned)
    cleaned = _ORIGIN_EN.sub(' ', cleaned)
    if strip_negated:
        cleaned = _NEGATED_CITY_ZH.sub(' ', cleaned)
        cleaned = _NEGATED_CITY_EN.sub(' ', cleaned)
    return cleaned


def _mentioned_cities_in_text(text: str, *, include_landmarks: bool = True, strip_negated: bool = False) -> set[str]:
    cities: set[str] = set()
    cleaned = _strip_non_destination_city_mentions(text, strip_negated=strip_negated)
    for code, patterns in _CITY_NAME_PATTERNS.items():
        if any(p.search(cleaned) for p in patterns):
            cities.add(code)
    if include_landmarks:
        for profile in CITY_PROFILES:
            if any(p.search(text) for p in profile.landmarks):
                cities.add(profile.code)
        if _GREAT_WALL_GENERIC.search(text):
            cities.add('beijing')
    return cities


def _mentions_target(text: str, target_code: str | None, raw_terms: tuple[str, ...]) -> bool:
    if target_code is not None:
        if target_code in _mentioned_cities_in_text(text, include_landmarks=True):
            return True
    folded = unicodedata.normalize('NFKC', text).casefold()
    for term in raw_terms:
        if term and term in folded:
            return True
    return False


def _raw_target_terms(destination: str, target_hints: tuple[str | None, ...]) -> tuple[str, ...]:
    terms: list[str] = []
    for raw in (destination, *target_hints):
        if type(raw) is not str or not raw.strip():
            continue
        cleaned = unicodedata.normalize('NFKC', raw.strip()).casefold()
        terms.append(cleaned)
        for suffix in _CITY_SUFFIXES:
            if cleaned.endswith(suffix) and len(cleaned) > len(suffix):
                terms.append(cleaned[:-len(suffix)])
    return tuple(dict.fromkeys(terms))


def isolate_destination_turns(
    turns: tuple,
    references: tuple,
    destination: str | None,
    *,
    target_hints: tuple[str | None, ...] = (),
    min_start_index: int = 0,
) -> tuple[tuple, tuple]:
    """Prune prior-city turns when switching destinations while preserving same-city follow-up history.

    Always retains `turns[-1]` (the current traveler message). When `references` aligns with
    `turns[:-1]`, slices `references` with the exact same start index so provenance stays aligned.
    """
    if not turns:
        return turns, references
    start = max(0, min(min_start_index, len(turns) - 1))
    if destination and destination.strip():
        target_code = canonical_city(destination, hints=target_hints)
        raw_terms = _raw_target_terms(destination, target_hints)
        last_foreign: int | None = None
        for idx in range(start, len(turns) - 1):
            text = turns[idx].text
            if _mentions_target(text, target_code, raw_terms):
                continue
            mentioned = _mentioned_cities_in_text(text, include_landmarks=True, strip_negated=False)
            foreign = {c for c in mentioned if c != target_code}
            if foreign:
                last_foreign = idx
        if last_foreign is not None:
            # Start from the first turn after the last foreign-city turn that introduces the target
            # destination (or right after `last_foreign` if none explicitly names it).
            next_target = next(
                (k for k in range(last_foreign + 1, len(turns))
                 if _mentions_target(turns[k].text, target_code, raw_terms)),
                None,
            )
            start = max(start, next_target if next_target is not None else last_foreign + 1)
    kept_turns = turns[start:]
    kept_refs = references[start:] if len(references) == len(turns) - 1 else references
    return kept_turns, kept_refs


def _scan_landmarks(text: str, allowed_cities: set[str]) -> list[tuple[str, str]]:
    hits: list[tuple[str, str]] = []
    if not text:
        return hits
    for profile in CITY_PROFILES:
        if profile.code in allowed_cities:
            continue
        for pattern in profile.landmarks:
            for match in pattern.finditer(text):
                hits.append((profile.code, match[0]))
    if not (allowed_cities & _GREAT_WALL_CITIES):
        for match in _GREAT_WALL_GENERIC.finditer(text):
            hits.append(('beijing', match[0]))
    return hits


def detect_cross_city_conflict(
    destination: str | None,
    *,
    answer_text: str = '',
    days: list | None = None,
    traveler_texts: tuple[str, ...] = (),
    target_hints: tuple[str | None, ...] = (),
) -> CrossCityConflict | None:
    """Deterministically detect exclusive landmarks from another city in a planned itinerary.

    Checks both structured `days[].activities[].place_name` (strict: scheduled stops never exempt
    comparative phrasing) and non-comparative clauses of `answer_text` (exempting legitimate
    comparisons, metaphors, or departure mentions).
    """
    if not destination or not destination.strip():
        return None
    target_code = canonical_city(destination, hints=target_hints)
    allowed: set[str] = set()
    if target_code is not None:
        allowed.add(target_code)
    # Allow secondary cities explicitly requested as excursions in the traveler's own isolated turns
    # (excluding departure origins and negated cities).
    for traveler_text in traveler_texts:
        if type(traveler_text) is str and traveler_text.strip():
            allowed.update(_mentioned_cities_in_text(traveler_text, include_landmarks=True, strip_negated=True))

    hits: list[tuple[str, str]] = []
    if isinstance(days, list):
        for day in days:
            if not isinstance(day, dict):
                continue
            activities = day.get('activities')
            if not isinstance(activities, list):
                continue
            for activity in activities:
                if not isinstance(activity, dict):
                    continue
                place = activity.get('place_name')
                if type(place) is str and place.strip():
                    hits.extend(_scan_landmarks(place, allowed))

    if type(answer_text) is str and answer_text.strip():
        for clause in _CLAUSE_SPLIT.split(answer_text):
            piece = clause.strip()
            if not piece:
                continue
            if _COMPARATIVE_CLAUSE.search(piece):
                continue
            hits.extend(_scan_landmarks(piece, allowed))

    if not hits:
        return None
    foreign_cities = tuple(sorted({city for city, _ in hits}))
    return CrossCityConflict(
        target_code=target_code or 'other',
        foreign_cities=foreign_cities,
        match_count=len(hits),
        matches=tuple(hits),
    )


def city_conflict_correction_prompt(destination: str, conflict: CrossCityConflict, locale: str) -> str:
    """Corrective instruction prepended on the single retry after a cross-city landmark block."""
    clean = ' '.join(destination.split())
    return (
        f'CORRECTION REQUIRED: Your previous draft mistakenly included attractions from another city outside {clean}. '
        f'Discard that draft completely. Generate a brand-new, complete itinerary ONLY for {clean}, '
        f'using real, well-known attractions located strictly in {clean}. '
        'Do NOT include any attraction, landmark, street, museum, or park from any other city.\n\n'
    )


def city_conflict_fallback_reply(destination: str, locale: str) -> str:
    """Safe, honest fallback when even the corrective retry violates the confirmed destination."""
    clean = ' '.join(destination.split())
    if locale == 'zh':
        return (
            f'抱歉，刚才生成{clean}行程建议时出现了目的地偏差，我已拦截该草稿。'
            f'请告诉我你在{clean}最想优先体验的方向（例如历史文化、地道美食或城市漫步），我立刻为你重新规划。'
        )
    return (
        f'Sorry — my draft itinerary mixed in places outside {clean}, so I held it back. '
        f'Tell me what you would most like to focus on in {clean} '
        '(such as local food, historic neighborhoods, or landmarks), and I will build a fresh plan for you.'
    )
