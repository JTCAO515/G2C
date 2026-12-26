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


@dataclass(frozen=True)
class _HomonymousAnchor:
    foreign_city: str
    anchor_cities: frozenset[str]
    qualified: re.Pattern
    short_match: re.Pattern


def _rx(pattern: str) -> re.Pattern:
    return re.compile(pattern, re.I)


# Generic "长城" / "Great Wall" is valid not only in Beijing but also in Great Wall border cities
# and in named non-Beijing Great Wall sections (e.g., 敦煌汉长城, 丹东虎山长城, 嘉峪关长城).
# Specific Beijing sections (八达岭/慕田峪/司马台/居庸关) remain strictly Beijing.
_GREAT_WALL_GENERIC = _rx(
    r'(?<!汽车)(?<!葡萄酒)(?<!保险)(?<!宽带)(?<!证券)(?<!基金)'
    r'(?<!汉)(?<!虎山)(?<!敦煌)(?<!丹东)(?<!嘉峪关)(?<!山海关)(?<!老龙头)(?<!九门口)'
    r'(?<!玉门关)(?<!阳关)(?<!悬壁)(?<!齐)(?<!楚)(?<!雁门关)(?<!镇北台)'
    r'长城(?!汽车|葡萄酒|保险|宽带|证券|基金|街|路|大厦|广场|酒店|宾馆)'
    r'|(?<!Han\s)(?<!Hushan\s)(?<!Dunhuang\s)(?<!Dandong\s)(?<!Jiayuguan\s)(?<!Shanhaiguan\s)(?<!Qi\s)'
    r'\bGreat\s+Wall(?:\s+of\s+China)?\b'
)
_GREAT_WALL_CITIES = frozenset({
    'beijing', 'tianjin', 'chengde', 'qinhuangdao', 'zhangjiakou', 'jiayuguan', 'datong',
    'dunhuang', 'dandong', 'jiuquan', 'zhangye', 'wuwei', 'yinchuan', 'yulin', 'xinzhou',
    'huludao', 'tangshan', 'baoding', 'jinan', 'zibo',
})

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
            _rx(
                r'(?<!Taipei\s)(?<!National\s)(?<!Hong\sKong\s)(?<!Shenyang\s)'
                r'\b(?:The\s+)?Palace\s+Museum\b(?!\s+(?:in|of)\s+(?:Taipei|Hong\s+Kong|Shenyang)\b)'
            ),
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
            _rx(r'(?<!洛阳)(?<!嵩县)(?<!河南)(?<!佳县)(?<!丽水)(?<!屏南)白云山'),
            _rx(r'珠江夜游|珠江新城|广州长隆|长隆野生动物世界|越秀公园|南越王博物院|南越王墓|石室圣心大教堂|东山口|花城广场|广东省博物馆'),
            _rx(r'\bCanton\s+Tower\b|\bChen\s+Clan\s+Ancestral\s+Hall\b'),
            _rx(r'\bShamian(?:\s+Island)?\b|\bYongqing\s*Fang\b|\bShangxiajiu\b'),
            _rx(r'\bPearl\s+River\s+Night\s+Cruise\b|\bZhujiang\s+New\s+Town\b|(?<!Luoyang\s)(?<!Henan\s)\bBaiyun\s+Mountain\b'),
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
            _rx(r'(?<![瘦小])(?<!惠州)(?<!福州)(?<!颍州)(?<!许昌)(?<!潮州)西湖(?!路|街|区|醋鱼|龙井|牛肉羹)'),
            _rx(r'灵隐寺|雷峰塔|断桥残雪|苏堤|白堤|三潭印月|西溪(?:国家)?湿地(?:公园)?|河坊街|清河坊|龙井村|飞来峰|九溪烟树'),
            _rx(r'(?<!海宁)(?<!盐官)(?<!嘉兴)(?<!绍兴)钱塘江'),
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
            _rx(r'(?<!长沙)世界之窗'),
            _rx(r'深圳湾公园|大梅沙|小梅沙|莲花山公园|华侨城创意文化园|东部华侨城|平安金融中心|锦绣中华'),
            _rx(r'(?<!Changsha\s)\bWindow\s+of\s+the\s+World\b|\bShenzhen\s+Bay\s+Park\b|\bDameisha\b|\bLianhuashan\s+Park\b'),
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

# Known cities beyond CITY_PROFILES (Great Wall cities, homonymous-landmark cities, and major destinations)
# so canonical_city resolves them cleanly without falling into the unresolved-region bucket.
_EXTRA_CITY_ALIASES: dict[str, str] = {
    # Great Wall border cities
    '承德': 'chengde', '承德市': 'chengde', 'chengde': 'chengde',
    '秦皇岛': 'qinhuangdao', '秦皇岛市': 'qinhuangdao', 'qinhuangdao': 'qinhuangdao',
    '张家口': 'zhangjiakou', '张家口市': 'zhangjiakou', 'zhangjiakou': 'zhangjiakou',
    '嘉峪关': 'jiayuguan', '嘉峪关市': 'jiayuguan', 'jiayuguan': 'jiayuguan',
    '大同': 'datong', '大同市': 'datong', 'datong': 'datong',
    '敦煌': 'dunhuang', '敦煌市': 'dunhuang', 'dunhuang': 'dunhuang',
    '丹东': 'dandong', '丹东市': 'dandong', 'dandong': 'dandong',
    '酒泉': 'jiuquan', '酒泉市': 'jiuquan', 'jiuquan': 'jiuquan',
    '张掖': 'zhangye', '张掖市': 'zhangye', 'zhangye': 'zhangye',
    '武威': 'wuwei', '武威市': 'wuwei', 'wuwei': 'wuwei',
    '银川': 'yinchuan', '银川市': 'yinchuan', 'yinchuan': 'yinchuan',
    '榆林': 'yulin', '榆林市': 'yulin', 'yulin': 'yulin',
    '忻州': 'xinzhou', '忻州市': 'xinzhou', 'xinzhou': 'xinzhou',
    '葫芦岛': 'huludao', '葫芦岛市': 'huludao', 'huludao': 'huludao',
    '唐山': 'tangshan', '唐山市': 'tangshan', 'tangshan': 'tangshan',
    '保定': 'baoding', '保定市': 'baoding', 'baoding': 'baoding',
    '济南': 'jinan', '济南市': 'jinan', 'jinan': 'jinan',
    '淄博': 'zibo', '淄博市': 'zibo', 'zibo': 'zibo',
    # Homonymous-landmark cities (故宫/西湖/白云山/钱塘江)
    '沈阳': 'shenyang', '沈阳市': 'shenyang', 'shenyang': 'shenyang',
    '台北': 'taipei', '台北市': 'taipei', 'taipei': 'taipei',
    '惠州': 'huizhou', '惠州市': 'huizhou', 'huizhou': 'huizhou',
    '福州': 'fuzhou', '福州市': 'fuzhou', 'fuzhou': 'fuzhou',
    '扬州': 'yangzhou', '扬州市': 'yangzhou', 'yangzhou': 'yangzhou',
    '洛阳': 'luoyang', '洛阳市': 'luoyang', 'luoyang': 'luoyang',
    '海宁': 'haining', '海宁市': 'haining', 'haining': 'haining',
    '嘉兴': 'jiaxing', '嘉兴市': 'jiaxing', 'jiaxing': 'jiaxing',
    '绍兴': 'shaoxing', '绍兴市': 'shaoxing', 'shaoxing': 'shaoxing',
    '潮州': 'chaozhou', '潮州市': 'chaozhou', 'chaozhou': 'chaozhou',
    '丽水': 'lishui', '丽水市': 'lishui', 'lishui': 'lishui',
    '阜阳': 'fuyang', '阜阳市': 'fuyang', 'fuyang': 'fuyang',
    '许昌': 'xuchang', '许昌市': 'xuchang', 'xuchang': 'xuchang',
    '南昌': 'nanchang', '南昌市': 'nanchang', 'nanchang': 'nanchang',
    # Other major cities
    '佛山': 'foshan', '佛山市': 'foshan', 'foshan': 'foshan',
    '珠海': 'zhuhai', '珠海市': 'zhuhai', 'zhuhai': 'zhuhai',
    '东莞': 'dongguan', '东莞市': 'dongguan', 'dongguan': 'dongguan',
    '中山': 'zhongshan', '中山市': 'zhongshan', 'zhongshan': 'zhongshan',
    '汕头': 'shantou', '汕头市': 'shantou', 'shantou': 'shantou',
    '宁波': 'ningbo', '宁波市': 'ningbo', 'ningbo': 'ningbo',
    '温州': 'wenzhou', '温州市': 'wenzhou', 'wenzhou': 'wenzhou',
    '无锡': 'wuxi', '无锡市': 'wuxi', 'wuxi': 'wuxi',
    '常州': 'changzhou', '常州市': 'changzhou', 'changzhou': 'changzhou',
    '泉州': 'quanzhou', '泉州市': 'quanzhou', 'quanzhou': 'quanzhou',
    '郑州': 'zhengzhou', '郑州市': 'zhengzhou', 'zhengzhou': 'zhengzhou',
    '开封': 'kaifeng', '开封市': 'kaifeng', 'kaifeng': 'kaifeng',
    '大连': 'dalian', '大连市': 'dalian', 'dalian': 'dalian',
    '长春': 'changchun', '长春市': 'changchun', 'changchun': 'changchun',
    '合肥': 'hefei', '合肥市': 'hefei', 'hefei': 'hefei',
    '黄山': 'huangshan', '黄山市': 'huangshan', 'huangshan': 'huangshan',
    '太原': 'taiyuan', '太原市': 'taiyuan', 'taiyuan': 'taiyuan',
    '平遥': 'pingyao', '平遥县': 'pingyao', 'pingyao': 'pingyao',
    '石家庄': 'shijiazhuang', '石家庄市': 'shijiazhuang', 'shijiazhuang': 'shijiazhuang',
    '呼和浩特': 'hohhot', '呼和浩特市': 'hohhot', 'hohhot': 'hohhot',
    '乌鲁木齐': 'urumqi', '乌鲁木齐市': 'urumqi', 'urumqi': 'urumqi',
    '喀什': 'kashgar', '喀什市': 'kashgar', 'kashgar': 'kashgar',
    '西宁': 'xining', '西宁市': 'xining', 'xining': 'xining',
    '兰州': 'lanzhou', '兰州市': 'lanzhou', 'lanzhou': 'lanzhou',
    '贵阳': 'guiyang', '贵阳市': 'guiyang', 'guiyang': 'guiyang',
    '南宁': 'nanning', '南宁市': 'nanning', 'nanning': 'nanning',
    '北海': 'beihai', '北海市': 'beihai', 'beihai': 'beihai',
    '海口': 'haikou', '海口市': 'haikou', 'haikou': 'haikou',
    '乐山': 'leshan', '乐山市': 'leshan', 'leshan': 'leshan',
    '九寨沟': 'jiuzhaigou', '九寨沟县': 'jiuzhaigou', 'jiuzhaigou': 'jiuzhaigou',
    '西双版纳': 'xishuangbanna', 'xishuangbanna': 'xishuangbanna',
    '香格里拉': 'shangrila', '香格里拉市': 'shangrila', 'shangrila': 'shangrila', 'shangri-la': 'shangrila',
    '腾冲': 'tengchong', '腾冲市': 'tengchong', 'tengchong': 'tengchong',
    '景德镇': 'jingdezhen', '景德镇市': 'jingdezhen', 'jingdezhen': 'jingdezhen',
    '烟台': 'yantai', '烟台市': 'yantai', 'yantai': 'yantai',
    '威海': 'weihai', '威海市': 'weihai', 'weihai': 'weihai',
    '高雄': 'kaohsiung', '高雄市': 'kaohsiung', 'kaohsiung': 'kaohsiung',
    '台中': 'taichung', '台中市': 'taichung', 'taichung': 'taichung',
    '台南': 'tainan', '台南市': 'tainan', 'tainan': 'tainan',
    '花莲': 'hualien', '花莲县': 'hualien', 'hualien': 'hualien',
}

# Homonymous landmarks that can legitimately be shortened on second mention once anchored
# (e.g., "沈阳故宫 ... 故宫周边", "惠州西湖 ... 西湖边", "Taipei National Palace Museum ... the Palace Museum").
_HOMONYMOUS_ANCHORS: tuple[_HomonymousAnchor, ...] = (
    _HomonymousAnchor(
        foreign_city='beijing',
        anchor_cities=frozenset({'shenyang', 'taipei', 'hongkong'}),
        qualified=_rx(
            r'(?:沈阳|台北|香港)故宫(?:博物院|文化博物馆)?'
            r'|\b(?:Taipei\s+National|National|Hong\s+Kong|Shenyang)\s+Palace\s+Museum\b'
        ),
        short_match=_rx(r'^(?:故宫博物院|故宫|(?:The\s+)?Palace\s+Museum)$'),
    ),
    _HomonymousAnchor(
        foreign_city='hangzhou',
        anchor_cities=frozenset({'huizhou', 'fuzhou', 'yangzhou', 'fuyang', 'xuchang', 'chaozhou', 'nanchang', 'guilin'}),
        qualified=_rx(
            r'(?:惠州|福州|颍州|许昌|潮州|瘦|小)西湖'
            r'|\b(?:Huizhou|Fuzhou|Slender)\s+West\s+Lake\b'
        ),
        short_match=_rx(r'^(?:西湖|West\s+Lake)$'),
    ),
    _HomonymousAnchor(
        foreign_city='shenzhen',
        anchor_cities=frozenset({'changsha'}),
        qualified=_rx(r'长沙世界之窗|\bChangsha\s+Window\s+of\s+the\s+World\b'),
        short_match=_rx(r'^(?:世界之窗|Window\s+of\s+the\s+World)$'),
    ),
    _HomonymousAnchor(
        foreign_city='guangzhou',
        anchor_cities=frozenset({'luoyang', 'lishui', 'yulin'}),
        qualified=_rx(r'(?:洛阳|嵩县|河南|佳县|丽水|屏南)白云山|\b(?:Luoyang|Henan)\s+Baiyun\s+Mountain\b'),
        short_match=_rx(r'^(?:白云山|Baiyun\s+Mountain)$'),
    ),
    _HomonymousAnchor(
        foreign_city='hangzhou',
        anchor_cities=frozenset({'haining', 'jiaxing', 'shaoxing'}),
        qualified=_rx(r'(?:海宁|盐官|嘉兴|绍兴)钱塘江|\b(?:Haining|Yanguan|Jiaxing|Shaoxing)\s+Qiantang\b'),
        short_match=_rx(r'^钱塘江$'),
    ),
    _HomonymousAnchor(
        foreign_city='beijing',
        anchor_cities=_GREAT_WALL_CITIES,
        qualified=_rx(
            r'(?:敦煌|汉|虎山|丹东|嘉峪关|山海关|老龙头|九门口|玉门关|阳关|悬壁|齐|楚|雁门关|镇北台)长城'
            r'|\b(?:Han|Hushan|Dunhuang|Dandong|Jiayuguan|Shanhaiguan|Qi)\s+Great\s+Wall\b'
        ),
        short_match=_rx(r'^(?:长城|Great\s+Wall(?:\s+of\s+China)?)$'),
    ),
)

_PROFILES_BY_CODE: dict[str, CityProfile] = {p.code: p for p in CITY_PROFILES}
_ALIAS_TO_CODE: dict[str, str] = {}


def _norm_key(text: str) -> str:
    return ''.join(ch for ch in unicodedata.normalize('NFKC', text).casefold() if ch.isalnum())


for _profile in CITY_PROFILES:
    for _alias in _profile.aliases:
        _ALIAS_TO_CODE[_norm_key(_alias)] = _profile.code
for _alias, _code in _EXTRA_CITY_ALIASES.items():
    _ALIAS_TO_CODE[_norm_key(_alias)] = _code

_ALL_KNOWN_CODES: frozenset[str] = frozenset(_ALIAS_TO_CODE.values())

# Province / tourism-region scopes so regional destinations (e.g., 广东, 云南, 四川, 大湾区, 江浙沪)
# allow all constituent cities while still blocking out-of-region bleed (e.g., Beijing into Guangdong).
_RAW_REGION_SCOPES: tuple[tuple[tuple[str, ...], frozenset[str]], ...] = (
    (('广东', '广东省', 'guangdong'),
     frozenset({'guangzhou', 'shenzhen', 'huizhou', 'foshan', 'zhuhai', 'dongguan', 'zhongshan', 'shantou', 'chaozhou'})),
    (('粤港澳大湾区', '大湾区', '粤港澳', '珠三角', '珠江三角洲', 'greater bay area', 'gba', 'pearl river delta'),
     frozenset({'guangzhou', 'shenzhen', 'hongkong', 'macau', 'huizhou', 'foshan', 'zhuhai', 'dongguan', 'zhongshan'})),
    (('云南', '云南省', 'yunnan'),
     frozenset({'kunming', 'dali', 'lijiang', 'xishuangbanna', 'shangrila', 'tengchong'})),
    (('四川', '四川省', 'sichuan'),
     frozenset({'chengdu', 'leshan', 'jiuzhaigou'})),
    (('川渝', 'sichuan-chongqing'),
     frozenset({'chengdu', 'chongqing', 'leshan', 'jiuzhaigou'})),
    (('浙江', '浙江省', 'zhejiang'),
     frozenset({'hangzhou', 'haining', 'jiaxing', 'shaoxing', 'ningbo', 'wenzhou', 'lishui'})),
    (('江苏', '江苏省', 'jiangsu'),
     frozenset({'nanjing', 'suzhou', 'yangzhou', 'wuxi', 'changzhou'})),
    (('江浙沪', '长三角', '江南', 'yangtze river delta', 'jiangnan'),
     frozenset({'shanghai', 'hangzhou', 'suzhou', 'nanjing', 'yangzhou', 'wuxi', 'changzhou',
                'haining', 'jiaxing', 'shaoxing', 'ningbo', 'wenzhou'})),
    (('湖南', '湖南省', 'hunan'),
     frozenset({'changsha', 'zhangjiajie'})),
    (('广西', '广西壮族自治区', 'guangxi'),
     frozenset({'guilin', 'nanning', 'beihai'})),
    (('福建', '福建省', 'fujian'),
     frozenset({'xiamen', 'fuzhou', 'quanzhou'})),
    (('湖北', '湖北省', 'hubei'),
     frozenset({'wuhan'})),
    (('陕西', '陕西省', 'shaanxi'),
     frozenset({'xian', 'yulin'})),
    (('山东', '山东省', 'shandong'),
     frozenset({'qingdao', 'jinan', 'zibo', 'yantai', 'weihai'})),
    (('黑龙江', '黑龙江省', 'heilongjiang'),
     frozenset({'harbin'})),
    (('辽宁', '辽宁省', 'liaoning'),
     frozenset({'shenyang', 'dalian', 'dandong', 'huludao'})),
    (('吉林', '吉林省', 'jilin'),
     frozenset({'changchun'})),
    (('东北', '东三省', 'northeast china'),
     frozenset({'harbin', 'shenyang', 'dalian', 'dandong', 'changchun', 'huludao'})),
    (('海南', '海南省', 'hainan'),
     frozenset({'sanya', 'haikou'})),
    (('西藏', '西藏自治区', 'tibet', 'xizang'),
     frozenset({'lhasa'})),
    (('河北', '河北省', 'hebei'),
     frozenset({'chengde', 'qinhuangdao', 'zhangjiakou', 'tangshan', 'baoding', 'shijiazhuang'})),
    (('京津冀', 'jingjinji'),
     frozenset({'beijing', 'tianjin', 'chengde', 'qinhuangdao', 'zhangjiakou', 'tangshan', 'baoding', 'shijiazhuang'})),
    (('甘肃', '甘肃省', 'gansu', '河西走廊'),
     frozenset({'lanzhou', 'jiayuguan', 'dunhuang', 'jiuquan', 'zhangye', 'wuwei'})),
    (('山西', '山西省', 'shanxi'),
     frozenset({'taiyuan', 'datong', 'pingyao', 'xinzhou'})),
    (('河南', '河南省', 'henan'),
     frozenset({'zhengzhou', 'luoyang', 'kaifeng', 'xuchang'})),
    (('安徽', '安徽省', 'anhui'),
     frozenset({'hefei', 'huangshan', 'fuyang'})),
    (('江西', '江西省', 'jiangxi'),
     frozenset({'nanchang', 'jingdezhen'})),
    (('台湾', '台湾省', 'taiwan'),
     frozenset({'taipei', 'kaohsiung', 'taichung', 'tainan', 'hualien'})),
    (('贵州', '贵州省', 'guizhou'),
     frozenset({'guiyang'})),
    (('内蒙古', '内蒙古自治区', 'inner mongolia'),
     frozenset({'hohhot'})),
    (('新疆', '新疆维吾尔自治区', 'xinjiang'),
     frozenset({'urumqi', 'kashgar'})),
    (('宁夏', '宁夏回族自治区', 'ningxia'),
     frozenset({'yinchuan'})),
    (('青海', '青海省', 'qinghai'),
     frozenset({'xining'})),
    (('华南', 'south china'),
     frozenset({'guangzhou', 'shenzhen', 'hongkong', 'macau', 'huizhou', 'foshan', 'zhuhai',
                'dongguan', 'zhongshan', 'shantou', 'chaozhou', 'guilin', 'nanning', 'beihai', 'sanya', 'haikou'})),
    (('西南', 'southwest china'),
     frozenset({'chengdu', 'chongqing', 'kunming', 'dali', 'lijiang', 'lhasa', 'guiyang',
                'leshan', 'jiuzhaigou', 'xishuangbanna', 'shangrila', 'tengchong'})),
    (('华东', 'east china'),
     frozenset({'shanghai', 'hangzhou', 'suzhou', 'nanjing', 'xiamen', 'qingdao', 'fuzhou', 'yangzhou',
                'haining', 'jiaxing', 'shaoxing', 'ningbo', 'wenzhou', 'wuxi', 'changzhou', 'quanzhou',
                'jinan', 'zibo', 'yantai', 'weihai', 'hefei', 'huangshan', 'nanchang', 'jingdezhen', 'taipei'})),
    (('西北', 'northwest china'),
     frozenset({'xian', 'lanzhou', 'jiayuguan', 'dunhuang', 'jiuquan', 'zhangye', 'wuwei',
                'yinchuan', 'xining', 'urumqi', 'kashgar', 'yulin'})),
    (('华北', 'north china'),
     frozenset({'beijing', 'tianjin', 'chengde', 'qinhuangdao', 'zhangjiakou', 'tangshan', 'baoding',
                'shijiazhuang', 'taiyuan', 'datong', 'pingyao', 'xinzhou', 'hohhot'})),
    (('华中', 'central china'),
     frozenset({'wuhan', 'changsha', 'zhangjiajie', 'zhengzhou', 'luoyang', 'kaifeng', 'xuchang'})),
    (('中国', '全国', '国内', 'china'),
     _ALL_KNOWN_CODES),
)

_REGION_TO_CITIES: dict[str, tuple[str, frozenset[str]]] = {}
for _region_aliases, _region_cities in _RAW_REGION_SCOPES:
    _region_id = 'region:' + _region_aliases[0]
    for _region_alias in _region_aliases:
        _REGION_TO_CITIES[_norm_key(_region_alias)] = (_region_id, _region_cities)

_CITY_SUFFIXES = ('特别行政区', '白族自治州', '壮族自治区', '维吾尔自治区', '回族自治区', '自治区', '自治州', '地区', '市', '省')

# Mask street / venue / food names named after another city (e.g. Guangzhou's 北京路步行街,
# Shanghai's 南京路, 北京烤鸭, 重庆小面, 重庆火锅, 杭州小笼包) when scanning for city-name mentions.
_ALL_ZH_CITIES = '|'.join(
    re.escape(name)
    for name in sorted({n for p in CITY_PROFILES for n in p.zh_city_names}, key=len, reverse=True)
)
_ALL_EN_CITIES = '|'.join(
    re.escape(name)
    for name in sorted({n for p in CITY_PROFILES for n in p.en_city_names}, key=len, reverse=True)
)
_STREET_OR_DISH_ZH = re.compile(
    rf'(?:{_ALL_ZH_CITIES})(?:[东西南北中])?'
    r'(?:路步行街|步行街|大街|大道|路|街|巷|胡同|桥|广场|饭店|餐厅|菜馆|菜|烤鸭|火锅|老火锅|'
    r'小面|牛肉面|刀削面|热干面|炸酱面|担担面|沙茶面|肠旺面|葱油拌面|拉面|米线|过桥米线|米粉|螺蛳粉|酸辣粉|'
    r'小笼包|小笼|生煎|早茶|点心|茶餐厅|煲仔饭|肠粉|烧鹅|白切鸡|小吃|啤酒|肉夹馍|凉皮|烤鱼|串串|冒菜|钵钵鸡|'
    r'臭豆腐|红肠|锅包肉|风味|特色菜|私房菜|烤肉|烧烤)'
)
_FOOD_VERB_CITY_ZH = re.compile(
    rf'(?:不想吃|不吃|别吃|爱吃|喜欢吃|想吃|忌口)\s*(?:{_ALL_ZH_CITIES})[^\n，,。！？!?;；]{{0,6}}'
)
_STREET_OR_DISH_EN = re.compile(
    rf'\b(?:{_ALL_EN_CITIES})\s+(?:Road|Rd|Street|St|Avenue|Ave|Square|Duck|Roast\s+Duck|Hotpot|'
    r'Cuisine|Food|Style|Beer|Noodles?|Dim\s+Sum|Snacks?|Dishes?|Dumplings?|BBQ)\b',
    re.I,
)
_ORIGIN_ZH = re.compile(
    rf'(?:(?:从|由)\s*(?:{_ALL_ZH_CITIES})(?:市)?(?:\s*(?:出发|飞|直飞|坐|乘|过来|过去|到|去|启程|回来|返回|回程))?'
    rf'|(?:{_ALL_ZH_CITIES})(?:市)?\s*(?:出发|直飞|飞往|飞到|飞来|高铁到|高铁去|动车到|启程|回来|返回|回程))'
)
_ORIGIN_EN = re.compile(
    rf'\b(?:from|departing(?:\s+from)?|flying\s+from|leaving|returning\s+to|back\s+to)\s+(?:{_ALL_EN_CITIES})\b',
    re.I,
)
_TRANSIT_ZH = re.compile(
    rf'(?:(?:在|经|经由|从)?\s*(?:{_ALL_ZH_CITIES})(?:市)?'
    r'(?:[^\n，,。！？!?;；]{0,12})?(?:国际机场|机场|火车站|高铁站|动车站|站|口岸|码头)'
    r'(?:\s*(?:中转|转机|转车|换乘|经停|过境|候机|停留\d+小时))?'
    rf'|(?:在|经|经由)\s*(?:{_ALL_ZH_CITIES})(?:市)?\s*(?:中转|转机|转车|换乘|经停|过境)'
    rf'|(?:中转|转机|转车|换乘|经停|过境)\s*(?:在|经)?\s*(?:{_ALL_ZH_CITIES})(?:市)?(?:[^\n，,。！？!?;；]{{0,10}})?(?:机场|站)?)'
)
_TRANSIT_EN = re.compile(
    rf'\b(?:(?:layover|transit(?:ing)?|transfer(?:ring)?|connecting|stopover)\s+(?:in|at|via|through)\s+'
    rf'(?:{_ALL_EN_CITIES})(?:\s+[A-Za-z]+\s+(?:International\s+)?(?:Airport|Station))?'
    rf'|(?:via|through|at)\s+(?:{_ALL_EN_CITIES})\s+(?:[A-Za-z]+\s+)?(?:International\s+)?(?:Airport|Station))\b',
    re.I,
)
_BACKGROUND_IDENTITY_ZH = re.compile(
    rf'(?:我|我们|本人|家里|家人|同伴|朋友)?\s*'
    rf'(?:是|老家(?:在|是)?|来自|住在|定居(?:在)?|常住(?:在)?|工作在|生活在|出生在|长在|平时在|人在)\s*'
    rf'(?:{_ALL_ZH_CITIES})(?:市)?(?:人|本地人|居民)?'
)
_BACKGROUND_IDENTITY_EN = re.compile(
    rf"\b(?:(?:i(?:'m|\s+am)|we(?:'re|\s+are))\s+(?:from|in|based\s+in|living\s+in|a\s+local\s+(?:of|in))|"
    rf"(?:live|living|based|born|raised|reside|residing)\s+in|originally\s+from)\s+(?:{_ALL_EN_CITIES})\b",
    re.I,
)
_PAST_TRAVEL_ZH = re.compile(
    r'(?:(?:我|我们)?(?:(?:之前|以前|上次|去年|前年|曾经|已经|早就|前阵子|上个月|今年初|刚刚|刚)(?:已经|也|都)?)?'
    r'(?<!没)(?<!没有)(?<!从没)(?<!未)(?:去过|玩过|游过|到过|待过|住过|逛过|爬过|看过|打卡过|去玩过|旅游过)'
    r'|(?:我|我们)?刚从)'
    r'(?:(?!(?:这次|这回|现在|想规划|打算|准备|计划|规划|帮我|给我|改去|换成|还是|不过|但是|但))[^\n，,。！？!?;；]){1,24}'
)
_PAST_TRAVEL_EN = re.compile(
    r"\b(?:(?:i(?:'ve|'d)?|we(?:'ve|'d)?)\s+)?(?:previously|already|just|recently|before|last\s+(?:year|month|week|time))\s+"
    r"(?:visited|been\s+to|went\s+to|toured|came\s+back\s+from|returned\s+from|got\s+back\s+from)\s+[^.!?;,\n]{1,45}"
    rf"|\b(?:just\s+(?:got|came)\s+back\s+from|coming\s+from|been\s+to|already\s+visited)\s+(?:{_ALL_EN_CITIES})\b",
    re.I,
)
_COMPARATIVE_CITY_ZH = re.compile(
    r'(?:不要|别|不想|不用|不希望|避免)?(?:像|不像|相比|比起|对比|不同于)\s*'
    r'(?:(?!(?:这次|这回|规划|安排|帮我|给我))[^\n，,。！？!?;；]){1,20}'
)
_COMPARATIVE_CITY_EN = re.compile(
    r'\b(?:not\s+like|unlike|compared\s+(?:to|with)|rather\s+than|instead\s+of)\s+[^.!?;,\n]{1,35}',
    re.I,
)
_NEGATED_CITY_ZH = re.compile(
    rf'(?:不要|别(?:再)?|不用|不是|不去|不想去|不想吃|不吃|换掉|先?不管|先?别管|除了|别给我(?:推荐|安排|规划)?)\s*'
    rf'(?:去|在|到|吃|安排|推荐|规划)?\s*(?:{_ALL_ZH_CITIES})(?:市)?'
)
_NEGATED_CITY_EN = re.compile(
    rf"\b(?:not|no|don'?t|do\s+not|instead\s+of|rather\s+than|skip|forget|cancel)\s+"
    rf"(?:to\s+|in\s+|for\s+|visiting\s+|going\s+to\s+)?(?:{_ALL_EN_CITIES})\b",
    re.I,
)

# Explicit multi-city / side-trip / excursion cues in traveler turns (only these allow secondary cities).
_EXCURSION_PREFIX_ZH = re.compile(
    r'(?:顺便|顺道|顺路|加上|加一天|加半天|抽一天|抽半天|安排一天|安排半天|留一天|留半天|'
    r'再去|也去|还去|也想去|还想去|一起去|第[一二三四五六七八九十\d]+天(?:去|到|安排|游|逛|玩|乘?高铁去|坐?车去)?|'
    r'周边游|联游|连游|串联)\s*(?:去|到|游|玩|逛|看|打卡)?\s*([^\n，,。！？!?;；]{1,24})'
)
_EXCURSION_SUFFIX_ZH = re.compile(
    rf'((?:{_ALL_ZH_CITIES})(?:市)?)\s*(?:一日游|半日游|两日游|联游|连游|也想去|也要去|一起玩)'
)
_COMBO_CONNECTOR_ZH = re.compile(
    rf'((?:{_ALL_ZH_CITIES})(?:市)?)\s*(?:\+|＋|&|和|与|及|跟|、|/|—|->|→)\s*((?:{_ALL_ZH_CITIES})(?:市)?)'
)
_EXCURSION_PREFIX_EN = re.compile(
    r'\b(?:side\s+trip\s+to|day\s+trip\s+to|excursion\s+to|also\s+visit(?:ing)?|stop\s+(?:by|in)|'
    r'add(?:ing)?|include|combine(?:d)?\s+with|plus|and\s+(?:also\s+)?(?:visit|go\s+to|head\s+to)|'
    r'day\s+\d+[^.!?;,\n]{0,20}\b(?:to|in|visit))\s+([^.!?;,\n]{1,36})',
    re.I,
)
_COMBO_CONNECTOR_EN = re.compile(
    rf'\b({_ALL_EN_CITIES})\s*(?:\+|&|/|\band\b|\bplus\b|\bwith\b)\s*({_ALL_EN_CITIES})\b',
    re.I,
)

# Explicit city-switch phrasing used only when already inside a target-city conversation segment.
_EXPLICIT_SWITCH_ZH = re.compile(
    r'(?:改去|改成|改为|换成|换去|换个城市|改规划|重新规划|算了|不去了|先不看|'
    r'(?:帮我|给我)?(?:规划|安排|做)(?:一个|一份)?[^\n，,。！？!?;；]{0,12}(?:游|行程|路线|攻略))'
)
_EXPLICIT_SWITCH_EN = re.compile(
    r'\b(?:switch\s+to|change\s+(?:destination\s+)?to|instead\s+plan|forget\s+that|plan\s+(?:a\s+)?(?:\d+-day\s+)?trip\s+to)\b',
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


def _resolve_region(name: str | None, *, hints: tuple[str | None, ...] = ()) -> tuple[str, frozenset[str]] | None:
    for candidate in (name, *hints):
        if type(candidate) is not str or not candidate.strip():
            continue
        cleaned = candidate.strip()
        key = _norm_key(cleaned)
        if key in _REGION_TO_CITIES:
            return _REGION_TO_CITIES[key]
        for suffix in _CITY_SUFFIXES:
            if cleaned.endswith(suffix) and len(cleaned) > len(suffix):
                subkey = _norm_key(cleaned[:-len(suffix)])
                if subkey in _REGION_TO_CITIES:
                    return _REGION_TO_CITIES[subkey]
    return None


def _resolve_destination_scope(
    destination: str | None,
    *,
    hints: tuple[str | None, ...] = (),
) -> tuple[str | None, set[str] | None]:
    """Return `(scope_id, allowed_city_codes)` for a city or provincial/regional destination.

    Returns `(None, None)` when neither the destination nor its hints can be resolved to a known
    city or known province/region, so unresolved administrative areas never trigger blanket blocks.
    """
    city_code = canonical_city(destination, hints=hints)
    if city_code is not None:
        return city_code, {city_code}
    region = _resolve_region(destination, hints=hints)
    if region is not None:
        region_id, region_cities = region
        return region_id, set(region_cities)
    return None, None


def destination_constraint_prompt(destination: str, *, resolved_name: str | None = None) -> str:
    """Strong destination lock injected at the very top of planning/discussion system prompts."""
    clean = ' '.join(destination.split())
    label = clean
    if resolved_name:
        resolved_clean = ' '.join(resolved_name.split())
        dest_code = canonical_city(clean)
        resolved_code = canonical_city(resolved_clean)
        resolved_is_region = _resolve_region(resolved_clean) is not None and resolved_code is None
        compatible = dest_code is None or resolved_code == dest_code
        if (compatible and not (dest_code is not None and resolved_is_region)
                and resolved_clean and resolved_clean.casefold() != clean.casefold()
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


def _strip_non_destination_city_mentions(
    text: str,
    *,
    strip_negated: bool = False,
    strip_background: bool = False,
) -> str:
    """Blank out street/dish names, origins, transit hubs, and optional background/negation phrases."""
    cleaned = _STREET_OR_DISH_ZH.sub(' ', text)
    cleaned = _FOOD_VERB_CITY_ZH.sub(' ', cleaned)
    cleaned = _STREET_OR_DISH_EN.sub(' ', cleaned)
    cleaned = _ORIGIN_ZH.sub(' ', cleaned)
    cleaned = _ORIGIN_EN.sub(' ', cleaned)
    cleaned = _TRANSIT_ZH.sub(' ', cleaned)
    cleaned = _TRANSIT_EN.sub(' ', cleaned)
    if strip_background:
        cleaned = _PAST_TRAVEL_ZH.sub(' ', cleaned)
        cleaned = _PAST_TRAVEL_EN.sub(' ', cleaned)
        cleaned = _BACKGROUND_IDENTITY_ZH.sub(' ', cleaned)
        cleaned = _BACKGROUND_IDENTITY_EN.sub(' ', cleaned)
        cleaned = _COMPARATIVE_CITY_ZH.sub(' ', cleaned)
        cleaned = _COMPARATIVE_CITY_EN.sub(' ', cleaned)
    if strip_negated:
        cleaned = _NEGATED_CITY_ZH.sub(' ', cleaned)
        cleaned = _NEGATED_CITY_EN.sub(' ', cleaned)
    return cleaned


def _cities_in_cleaned_text(cleaned: str, *, include_landmarks: bool = True) -> set[str]:
    cities: set[str] = set()
    for code, patterns in _CITY_NAME_PATTERNS.items():
        if any(p.search(cleaned) for p in patterns):
            cities.add(code)
    if include_landmarks:
        for profile in CITY_PROFILES:
            if any(p.search(cleaned) for p in profile.landmarks):
                cities.add(profile.code)
        if _GREAT_WALL_GENERIC.search(cleaned):
            cities.add('beijing')
    return cities


def _active_foreign_cities(text: str, allowed_target_cities: set[str] | None) -> set[str]:
    cleaned = _strip_non_destination_city_mentions(text, strip_negated=True, strip_background=True)
    mentioned = _cities_in_cleaned_text(cleaned, include_landmarks=True)
    if not allowed_target_cities:
        return mentioned
    return mentioned - allowed_target_cities


def _is_explicit_city_switch(text: str) -> bool:
    return bool(_EXPLICIT_SWITCH_ZH.search(text) or _EXPLICIT_SWITCH_EN.search(text))


def _requested_secondary_cities(text: str, base_allowed: set[str]) -> set[str]:
    """Extract secondary cities ONLY when the traveler explicitly requests a side trip or multi-city combo."""
    cleaned = _strip_non_destination_city_mentions(text, strip_negated=True, strip_background=True)
    added: set[str] = set()
    for pattern in (_EXCURSION_PREFIX_ZH, _EXCURSION_PREFIX_EN):
        for match in pattern.finditer(cleaned):
            added.update(_cities_in_cleaned_text(match[1], include_landmarks=True))
    for match in _EXCURSION_SUFFIX_ZH.finditer(cleaned):
        code = canonical_city(match[1])
        if code is not None:
            added.add(code)
    # Multi-city combos ("广州+深圳", "Shanghai and Suzhou") only propagate from already-allowed cities.
    known = set(base_allowed) | added
    pairs: list[tuple[str, str]] = []
    for pattern in (_COMBO_CONNECTOR_ZH, _COMBO_CONNECTOR_EN):
        for match in pattern.finditer(cleaned):
            left = canonical_city(match[1])
            right = canonical_city(match[2])
            if left and right and left != right:
                pairs.append((left, right))
    changed = True
    while changed:
        changed = False
        for left, right in pairs:
            if left in known and right not in known:
                known.add(right)
                added.add(right)
                changed = True
            elif right in known and left not in known:
                known.add(left)
                added.add(left)
                changed = True
    return added


def _mentions_target(text: str, target_cities: set[str] | None, raw_terms: tuple[str, ...]) -> bool:
    if target_cities:
        cleaned = _strip_non_destination_city_mentions(text, strip_negated=False, strip_background=False)
        for code in target_cities:
            patterns = _CITY_NAME_PATTERNS.get(code)
            if patterns and any(p.search(cleaned) for p in patterns):
                return True
            profile = _PROFILES_BY_CODE.get(code)
            if profile and any(p.search(text) for p in profile.landmarks):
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

    Once the conversation has entered the target-city segment, incidental mentions of other cities
    (comparisons, negations, past travel, hometowns, transit airports, regional dishes) never prune
    earlier target-city turns (preserving allergies, budget, and mobility constraints).
    Always retains `turns[-1]` (the current traveler message). When `references` aligns with
    `turns[:-1]`, slices `references` with the exact same start index so provenance stays aligned.
    """
    if not turns:
        return turns, references
    start = max(0, min(min_start_index, len(turns) - 1))
    if destination and destination.strip():
        _, target_cities = _resolve_destination_scope(destination, hints=target_hints)
        raw_terms = _raw_target_terms(destination, target_hints)
        first_target = next(
            (i for i in range(start, len(turns)) if _mentions_target(turns[i].text, target_cities, raw_terms)),
            None,
        )
        last_foreign: int | None = None
        for idx in range(start, len(turns) - 1):
            text = turns[idx].text
            if _mentions_target(text, target_cities, raw_terms):
                continue
            foreign = _active_foreign_cities(text, target_cities)
            if not foreign:
                continue
            if first_target is not None and idx > first_target:
                # Inside the confirmed target-city segment: do not discard earlier target turns unless
                # this turn explicitly switches to another city AND a later turn re-enters the target.
                has_later_target = any(
                    _mentions_target(turns[k].text, target_cities, raw_terms)
                    for k in range(idx + 1, len(turns))
                )
                if not (has_later_target and _is_explicit_city_switch(text)):
                    continue
            last_foreign = idx
        if last_foreign is not None:
            start = max(start, last_foreign + 1)
    kept_turns = turns[start:]
    kept_refs = references[start:] if len(references) == len(turns) - 1 else references
    return kept_turns, kept_refs


def _active_homonymous_anchors(
    allowed_cities: set[str],
    non_comparative_texts: list[str],
) -> tuple[_HomonymousAnchor, ...]:
    active: list[_HomonymousAnchor] = []
    combined = '\n'.join(non_comparative_texts)
    for anchor in _HOMONYMOUS_ANCHORS:
        if (allowed_cities & anchor.anchor_cities) or (combined and anchor.qualified.search(combined)):
            active.append(anchor)
    return tuple(active)


def _scan_landmarks(
    text: str,
    allowed_cities: set[str],
    active_anchors: tuple[_HomonymousAnchor, ...] = (),
) -> list[tuple[str, str]]:
    hits: list[tuple[str, str]] = []
    if not text:
        return hits

    def _exempted(city_code: str, matched: str) -> bool:
        return any(
            anchor.foreign_city == city_code and anchor.short_match.fullmatch(matched) is not None
            for anchor in active_anchors
        )

    for profile in CITY_PROFILES:
        if profile.code in allowed_cities:
            continue
        for pattern in profile.landmarks:
            for match in pattern.finditer(text):
                if not _exempted(profile.code, match[0]):
                    hits.append((profile.code, match[0]))
    if not (allowed_cities & _GREAT_WALL_CITIES):
        for match in _GREAT_WALL_GENERIC.finditer(text):
            if not _exempted('beijing', match[0]):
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
    scope_id, allowed = _resolve_destination_scope(destination, hints=target_hints)
    if scope_id is None or allowed is None:
        # Unresolved administrative/regional destination: never blanket-block with an empty allow set.
        return None
    # Allow secondary cities ONLY when explicitly requested as side trips / multi-city combos in
    # the traveler's isolated turns (background mentions such as "之前去过北京" are stripped).
    for traveler_text in traveler_texts:
        if type(traveler_text) is str and traveler_text.strip():
            allowed.update(_requested_secondary_cities(traveler_text, allowed))

    place_names: list[str] = []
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
                    place_names.append(place)

    non_comparative_clauses: list[str] = []
    if type(answer_text) is str and answer_text.strip():
        for clause in _CLAUSE_SPLIT.split(answer_text):
            piece = clause.strip()
            if not piece:
                continue
            if _COMPARATIVE_CLAUSE.search(piece):
                continue
            non_comparative_clauses.append(piece)

    active_anchors = _active_homonymous_anchors(allowed, [*place_names, *non_comparative_clauses])

    hits: list[tuple[str, str]] = []
    for place in place_names:
        hits.extend(_scan_landmarks(place, allowed, active_anchors))
    for piece in non_comparative_clauses:
        hits.extend(_scan_landmarks(piece, allowed, active_anchors))

    if not hits:
        return None
    foreign_cities = tuple(sorted({city for city, _ in hits}))
    return CrossCityConflict(
        target_code=scope_id,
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
