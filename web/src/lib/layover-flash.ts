// Transit Flash (#B01): 6-24h International Layover Dynamic Turnback & Micro-Route Engine.
// Pure deterministic TypeScript module (zero DOM, zero LLM, zero network, zero PII).
// Mirrors backend/feasibility/cj_feasibility/layover_flash.py 1:1.

export type LayoverHubCode = 'PVG' | 'PKX' | 'PEK' | 'CAN' | 'TFU' | 'HKG';
export type MicroRouteTier = 2.5 | 4.5 | 7.0;
export type LayoverDecision = 'enter_city_flash' | 'stay_airside_fail_closed';

export const DEFAULT_INTL_CHECKIN_SECURITY_BUFFER_MINS = 150;
export const DEFAULT_CONGESTION_MULTIPLIER = 1.35;
export const DEFAULT_LUGGAGE_PICKUP_MINS = 20;
export const MIN_NET_CITY_WINDOW_MINS = 210; // 3.5h hard fail-closed floor
export const TURNBACK_ALERT_LEAD_MINS = 30;
export const INBOUND_EXIT_CHECKED_THROUGH_MINS = 45;
export const INBOUND_EXIT_RECLAIM_BAGS_MINS = 75;

export const LAYOVER_DRIVER_GREETING_ZH = '师傅您好，请送我到：';
export const LAYOVER_DRIVER_NOTE_ZH = '我要赶国际航班，请走最快路线。';
export const LAYOVER_DRIVER_CLOSING_ZH = '谢谢！';

export interface LuggageStorageSpot {
  terminal: string;
  locationEn: string;
  locationZh: string;
  hours: string;
  priceAnchor: string;
  qrLockerSupported: boolean;
  qrNoteEn: string;
  qrNoteZh: string;
}

export interface MicroRoutePlan {
  tierHours: MicroRouteTier;
  minNetWindowMins: number;
  titleEn: string;
  titleZh: string;
  corridorEn: string;
  corridorZh: string;
  maxRadiusFromExpressMins: number;
  stopsEn: readonly string[];
  stopsZh: readonly string[];
  foodHighlightEn: string;
  foodHighlightZh: string;
}

export interface AirsideOption {
  category: 'lounge' | 'rest' | 'dining';
  nameEn: string;
  nameZh: string;
  location: string;
  detailEn: string;
  detailZh: string;
  priceAnchor: string;
  sellerName: string;
}

export interface UnbundledServiceItem {
  itemId: string;
  category: string;
  titleEn: string;
  titleZh: string;
  sellerName: string;
  priceAnchor: string;
  termsEn: string;
  termsZh: string;
  bundled: false;
}

export interface BrightFaceDriverCard {
  greetingZh: string;
  mainZh: string;
  addressZh: string;
  noteZh: string;
  closingZh: string;
}

export interface LayoverHubSpec {
  code: LayoverHubCode;
  cityKey: string;
  cityEn: string;
  cityZh: string;
  airportEn: string;
  airportZh: string;
  isMainlandCn: boolean;
  defaultTerminal: string;
  terminals: readonly string[];
  driverCardMainZh: Readonly<Record<string, string>>;
  driverCardAddressZh: Readonly<Record<string, string>>;
  expressNameEn: string;
  expressNameZh: string;
  defaultLiveTransferMins: number;
  lastExpressToAirport: string;
  expressFareAnchor: string;
  expressOperator: string;
  luggageSpots: readonly LuggageStorageSpot[];
  microRoutes: readonly MicroRoutePlan[];
  airsideOptions: readonly AirsideOption[];
}

export const LAYOVER_HUBS: Readonly<Record<LayoverHubCode, LayoverHubSpec>> = {
  PVG: {
    code: 'PVG',
    cityKey: 'CN_310000',
    cityEn: 'Shanghai',
    cityZh: '上海',
    airportEn: 'Shanghai Pudong International Airport',
    airportZh: '上海浦东国际机场',
    isMainlandCn: true,
    defaultTerminal: 'T2',
    terminals: ['T1', 'T2'],
    driverCardMainZh: {
      T1: '上海浦东国际机场1号航站楼（国际出发）',
      T2: '上海浦东国际机场2号航站楼（国际出发）',
    },
    driverCardAddressZh: {
      T1: '上海市浦东新区迎宾高速6000号（1号航站楼出发层）',
      T2: '上海市浦东新区迎宾高速6000号（2号航站楼出发层）',
    },
    expressNameEn: 'Shanghai Maglev + Metro Line 2',
    expressNameZh: '上海磁悬浮 + 地铁2号线',
    defaultLiveTransferMins: 38,
    lastExpressToAirport: '21:40 (Maglev Longyang Rd -> PVG) / 22:00 (Line 2)',
    expressFareAnchor: 'RMB 50 Maglev (RMB 40 with ticket) + RMB 4–6 Metro',
    expressOperator: 'Shanghai Maglev Transportation & Shanghai Metro',
    luggageSpots: [
      {
        terminal: 'T1',
        locationEn: 'T1 3F Departures Doors 4–5 & 1F Arrivals Doors 6–7',
        locationZh: '1号航站楼三层出发4-5号门 / 一层到达6-7号门',
        hours: '06:00–23:00',
        priceAnchor: 'RMB 15–50 / bag / day',
        qrLockerSupported: true,
        qrNoteEn: 'Scan locker QR with Alipay or WeChat Pay; passport required at staffed counter.',
        qrNoteZh: '支持支付宝/微信扫码开柜；人工寄存柜台需出示护照登记。',
      },
      {
        terminal: 'T2',
        locationEn: 'T2 3F Departures Island A (24h) & 2F Arrivals Gate 10',
        locationZh: '2号航站楼三层出发A岛（24小时）/ 二层到达10号口',
        hours: '24h (T2 3F Island A)',
        priceAnchor: 'RMB 15–50 / bag / day',
        qrLockerSupported: true,
        qrNoteEn: '24-hour counter at T2 3F Island A plus Alipay/WeChat Pay smart lockers.',
        qrNoteZh: '2号航站楼三层A岛24小时人工寄存，旁设支付宝/微信扫码智能柜。',
      },
    ],
    microRoutes: [
      {
        tierHours: 2.5,
        minNetWindowMins: 210,
        titleEn: 'Lujiazui Skyline Sprint (Maglev + Line 2)',
        titleZh: '陆家嘴天际线闪电线（磁悬浮+2号线）',
        corridorEn: 'PVG Maglev -> Longyang Rd -> Lujiazui Station (Line 2)',
        corridorZh: '浦东磁悬浮 -> 龙阳路 -> 地铁2号线陆家嘴站',
        maxRadiusFromExpressMins: 12,
        stopsEn: ['Lujiazui Riverside Promenade', 'Shanghai Tower Exterior Plaza', 'Quick Shengjianbao stop'],
        stopsZh: ['陆家嘴滨江步道', '上海中心大厦广场', '快捷生煎包茶歇'],
        foodHighlightEn: 'Pan-fried Shengjianbao & iced osmanthus oolong near Lujiazui Exit 6',
        foodHighlightZh: '陆家嘴6号口附近鲜肉生煎与桂花乌龙',
      },
      {
        tierHours: 4.5,
        minNetWindowMins: 270,
        titleEn: 'The Bund & Yu Garden Classics (Maglev Axis)',
        titleZh: '外滩与城隍庙经典线（磁悬浮直达轴线）',
        corridorEn: 'PVG Maglev -> Longyang Rd -> East Nanjing Rd / Yuyuan (Line 2/10)',
        corridorZh: '浦东磁悬浮 -> 龙阳路 -> 南京东路/豫园（2/10号线）',
        maxRadiusFromExpressMins: 15,
        stopsEn: ['The Bund Waterfront', 'Yuyuan Old Street & Nine-Zigzag Bridge', 'Nanxiang Xiaolongbao'],
        stopsZh: ['外滩万国建筑博览群', '豫园老街与九曲桥', '南翔小笼包'],
        foodHighlightEn: 'Nanxiang steamed soup dumplings (Xiaolongbao) at Yuyuan Bazaar',
        foodHighlightZh: '城隍庙南翔小笼包配蟹粉汤包',
      },
      {
        tierHours: 7.0,
        minNetWindowMins: 420,
        titleEn: 'Bund + Yu Garden + Xintiandi Grand Layover',
        titleZh: '外滩 + 豫园 + 新天地深度微旅行',
        corridorEn: 'PVG Maglev -> Longyang Rd -> Line 2/10 Loop (Bund -> Yuyuan -> Xintiandi)',
        corridorZh: '浦东磁悬浮 -> 龙阳路 -> 2/10号线外滩-豫园-新天地环线',
        maxRadiusFromExpressMins: 15,
        stopsEn: ['The Bund & Waibaidu Bridge', 'Yu Garden Classical Courtyard', 'Xintiandi Shikumen & Coffee'],
        stopsZh: ['外滩与外白渡桥', '豫园古典园林', '新天地石库门街区与咖啡'],
        foodHighlightEn: 'Xiaolongbao lunch at Yuyuan + specialty coffee in Xintiandi',
        foodHighlightZh: '豫园小笼包午餐 + 新天地精品咖啡与本帮点心',
      },
    ],
    airsideOptions: [
      {
        category: 'lounge',
        nameEn: 'PVG T2 International First/Business Lounge (D69 / D73)',
        nameZh: '浦东T2国际出发贵宾厅（D69/D73附近）',
        location: 'T2 Intl Airside Gates D69 / D73',
        detailEn: 'Hot shower suites, freshly cooked noodles, Wi-Fi and quiet recliners.',
        detailZh: '提供淋浴间、现煮面档、安静休息座椅与无线网络。',
        priceAnchor: 'RMB 220–360 / 3h (or Priority Pass / DragonPass)',
        sellerName: 'Airport Lounge Operator / DragonPass',
      },
      {
        category: 'rest',
        nameEn: 'PVG Hourly Transit Rest Pods & Dazhong Airport Hotel',
        nameZh: '浦东机场中转钟点休息舱 / 大众空港宾馆',
        location: 'T1–T2 Walkway & T2 Airside',
        detailEn: 'Private nap pods or 4-hour rooms without leaving the airport complex.',
        detailZh: '短时睡眠舱或连廊钟点房，适合红眼与短中转补觉。',
        priceAnchor: 'RMB 180–450 / 3–4h',
        sellerName: 'Independent Airport Hotel / Rest Pod Operator',
      },
      {
        category: 'dining',
        nameEn: 'T2 Airside Shanghainese Xiaolongbao & Yunnan Noodles',
        nameZh: '浦东T2候机区本帮小笼与云南米线餐区',
        location: 'T2 Intl Departures Central Food Court',
        detailEn: 'Accepts Alipay/WeChat Pay and international cards; zero misconnection risk.',
        detailZh: '支持支付宝/微信及国际卡付款，零误机风险。',
        priceAnchor: 'RMB 55–120 / meal',
        sellerName: 'Airport Terminal Restaurants',
      },
    ],
  },
  PKX: {
    code: 'PKX',
    cityKey: 'CN_110000',
    cityEn: 'Beijing',
    cityZh: '北京',
    airportEn: 'Beijing Daxing International Airport',
    airportZh: '北京大兴国际机场',
    isMainlandCn: true,
    defaultTerminal: 'Main',
    terminals: ['Main'],
    driverCardMainZh: {
      Main: '北京大兴国际机场（国际出发）',
    },
    driverCardAddressZh: {
      Main: '北京市大兴区榆垡镇苑景路北京大兴国际机场（4层国际出发）',
    },
    expressNameEn: 'Daxing Airport Express -> Caoqiao Station',
    expressNameZh: '大兴机场线 -> 草桥站',
    defaultLiveTransferMins: 42,
    lastExpressToAirport: '22:30 (Caoqiao -> PKX)',
    expressFareAnchor: 'RMB 35 Daxing Express + RMB 4–5 Metro',
    expressOperator: 'Beijing MTR / Beijing Subway',
    luggageSpots: [
      {
        terminal: 'Main',
        locationEn: '2F Arrivals East/West, 4F Departures Islands B/E & B1/2F Smart Lockers',
        locationZh: '二层到达厅东/西侧、四层出发B/E岛及B1/二层扫码智能柜',
        hours: '05:30–23:30 (Smart Lockers 24h)',
        priceAnchor: 'RMB 20–50 / bag / day',
        qrLockerSupported: true,
        qrNoteEn: '24h Alipay/WeChat Pay smart lockers directly beside express rail entrance.',
        qrNoteZh: 'B1与二层快线入口旁配备24小时支付宝/微信扫码智能寄存柜。',
      },
    ],
    microRoutes: [
      {
        tierHours: 2.5,
        minNetWindowMins: 210,
        titleEn: 'South Axis Tea & Niujie Snacks Sprint',
        titleZh: '草桥南中轴与牛街小吃闪电线',
        corridorEn: 'PKX Daxing Express -> Caoqiao (19 min) -> Line 19',
        corridorZh: '大兴机场线 -> 草桥站（19分钟）-> 19号线',
        maxRadiusFromExpressMins: 12,
        stopsEn: ['Caoqiao South Axis Park', 'Niujie Traditional Halal Snacks (2 stops)'],
        stopsZh: ['草桥公园南中轴漫步', '牛街传统清真小吃（19号线两站）'],
        foodHighlightEn: 'Freshly grilled Niujie lamb skewers & sweet Beijing sesame pastries',
        foodHighlightZh: '牛街现烤羊肉串与老北京糖火烧、豌豆黄',
      },
      {
        tierHours: 4.5,
        minNetWindowMins: 270,
        titleEn: 'Temple of Heaven & Qianmen Copper Hotpot',
        titleZh: '天坛与前门涮肉经典线（大兴快线轴线）',
        corridorEn: 'PKX Daxing Express -> Caoqiao -> Temple of Heaven & Qianmen',
        corridorZh: '大兴机场线 -> 草桥 -> 天坛南门 + 前门大街',
        maxRadiusFromExpressMins: 15,
        stopsEn: ['Temple of Heaven Hall of Prayer', 'Qianmen Historic Street', 'Copper-Pot Lamb Hotpot'],
        stopsZh: ['天坛祈年殿', '前门大街老字号', '老北京铜锅涮肉'],
        foodHighlightEn: 'Hand-sliced lamb copper-pot hotpot near Qianmen Gate',
        foodHighlightZh: '前门手切鲜羊肉铜锅涮肉配麻酱小料',
      },
      {
        tierHours: 7.0,
        minNetWindowMins: 420,
        titleEn: 'Temple of Heaven + Dashilar Hutongs + Peking Duck',
        titleZh: '天坛 + 大栅栏胡同 + 北京烤鸭深度线',
        corridorEn: 'PKX Daxing Express -> Caoqiao -> Temple of Heaven -> Dashilar',
        corridorZh: '大兴机场线 -> 草桥 -> 天坛 -> 前门大栅栏胡同',
        maxRadiusFromExpressMins: 15,
        stopsEn: ['Temple of Heaven Park', 'Yangmeizhu Xiejie Hutong', 'Traditional Roast Duck Lunch'],
        stopsZh: ['天坛公园全景', '杨梅竹斜街文创胡同', '老字号挂炉烤鸭'],
        foodHighlightEn: 'Wood-fired Peking Roast Duck & Zhajiangmian on Qianmen / Dashilar',
        foodHighlightZh: '挂炉北京烤鸭配老北京炸酱面',
      },
    ],
    airsideOptions: [
      {
        category: 'rest',
        nameEn: 'Aerotel Beijing (Inside PKX Terminal)',
        nameZh: '北京大兴机场遨途酒店（航站楼内钟点房）',
        location: 'PKX Northeast Pier 2F',
        detailEn: 'Bookable in 3h/6h blocks with private bed and rain shower inside the terminal.',
        detailZh: '航站楼内3/6小时灵活钟点房，含独立床铺与淋浴。',
        priceAnchor: 'RMB 380–680 / 3–6h',
        sellerName: 'Aerotel / Plaza Premium Group',
      },
      {
        category: 'lounge',
        nameEn: 'PKX International Airside Lounge & Showers',
        nameZh: '大兴机场国际出发贵宾休息室',
        location: 'PKX Intl Departures 3F–4F',
        detailEn: 'Quiet seating, Beijing hot dishes, showers and live flight boards.',
        detailZh: '提供热食、淋浴间与实时航班屏显。',
        priceAnchor: 'RMB 240–380 / 3h (or DragonPass / Priority Pass)',
        sellerName: 'Airport Lounge Operator / DragonPass',
      },
      {
        category: 'dining',
        nameEn: '5F Chinese Garden Courtyard & Terminal Roast Duck Dining',
        nameZh: '五层中国园空中庭院与航站楼京味餐饮',
        location: 'PKX Intl Pier 5F Courtyard & 3F Food Court',
        detailEn: 'Free open-air classical courtyard garden plus terminal-priced Peking duck sets.',
        detailZh: '免费打卡航站楼中国园庭院，同层享明码标价京味简餐。',
        priceAnchor: 'RMB 60–150 / meal',
        sellerName: 'PKX Terminal Restaurants',
      },
    ],
  },
  PEK: {
    code: 'PEK',
    cityKey: 'CN_110000',
    cityEn: 'Beijing',
    cityZh: '北京',
    airportEn: 'Beijing Capital International Airport',
    airportZh: '北京首都国际机场',
    isMainlandCn: true,
    defaultTerminal: 'T3',
    terminals: ['T2', 'T3'],
    driverCardMainZh: {
      T2: '北京首都国际机场2号航站楼（国际出发）',
      T3: '北京首都国际机场3号航站楼（国际出发）',
    },
    driverCardAddressZh: {
      T2: '北京市顺义区首都机场2号航站楼（二层国际出发）',
      T3: '北京市顺义区首都机场3号航站楼（四层国际出发）',
    },
    expressNameEn: 'Capital Airport Express -> Dongzhimen / Beixinqiao',
    expressNameZh: '首都机场线 -> 东直门 / 北新桥',
    defaultLiveTransferMins: 42,
    lastExpressToAirport: '22:30 (Beixinqiao -> PEK T3/T2)',
    expressFareAnchor: 'RMB 25 Capital Airport Express + RMB 3–5 Metro',
    expressOperator: 'Beijing Subway',
    luggageSpots: [
      {
        terminal: 'T3',
        locationEn: 'T3-C 2F Arrivals East & West Baggage Counters (24h)',
        locationZh: '3号航站楼T3-C二层到达东西两侧24小时行李寄存',
        hours: '24h',
        priceAnchor: 'RMB 20–50 / bag / day',
        qrLockerSupported: true,
        qrNoteEn: '24h staffed counters in T3-C arrivals; Alipay and WeChat Pay accepted.',
        qrNoteZh: 'T3-C二层到达东西两侧均设24小时人工寄存，支持支付宝/微信支付。',
      },
      {
        terminal: 'T2',
        locationEn: 'T2 1F Arrivals Gate 9 & 2F Departures Counter',
        locationZh: '2号航站楼一层到达9号门 / 二层出发寄存处',
        hours: '06:00–23:00',
        priceAnchor: 'RMB 20–50 / bag / day',
        qrLockerSupported: true,
        qrNoteEn: 'Passport required at staffed counter; Alipay and WeChat Pay accepted.',
        qrNoteZh: '人工柜台需凭护照登记，支持支付宝/微信扫码结算。',
      },
    ],
    microRoutes: [
      {
        tierHours: 2.5,
        minNetWindowMins: 210,
        titleEn: 'Guijie Food Street & Hutong Dash (Beixinqiao Exit)',
        titleZh: '北新桥簋街京味速览线',
        corridorEn: 'PEK Airport Express -> Beixinqiao Terminus',
        corridorZh: '首都机场线 -> 北新桥站（终点直达）',
        maxRadiusFromExpressMins: 10,
        stopsEn: ['Beixinqiao Historic Crossroads', 'Guijie Lantern Street Tasting'],
        stopsZh: ['北新桥老街区', '簋街特色京味美食'],
        foodHighlightEn: 'Hand-pulled noodles, lamb skewers or spicy crayfish steps from Beixinqiao',
        foodHighlightZh: '北新桥出口步行即达老北京卤煮、烤串或小龙虾',
      },
      {
        tierHours: 4.5,
        minNetWindowMins: 270,
        titleEn: 'Lama Temple & Wudaoying Hutong (Express Terminus)',
        titleZh: '雍和宫与五道营胡同经典线',
        corridorEn: 'PEK Airport Express -> Beixinqiao -> Yonghegong (1 stop)',
        corridorZh: '首都机场线 -> 北新桥 -> 雍和宫 + 五道营胡同',
        maxRadiusFromExpressMins: 12,
        stopsEn: ['Yonghegong Lama Temple', 'Guozijian Red-Wall Street', 'Wudaoying Hutong Cafes'],
        stopsZh: ['雍和宫古刹', '国子监孔庙红墙街', '五道营胡同咖啡馆'],
        foodHighlightEn: 'Hutong rooftop tea & dumplings along Wudaoying Alley',
        foodHighlightZh: '五道营胡同京味饺子与屋顶手冲茶歇',
      },
      {
        tierHours: 7.0,
        minNetWindowMins: 420,
        titleEn: 'Lama Temple + Drum Tower + Shichahai Lakes',
        titleZh: '雍和宫 + 鼓楼什刹海深度微旅行',
        corridorEn: 'PEK Airport Express -> Beixinqiao -> Yonghegong -> Gulou / Shichahai',
        corridorZh: '首都机场线 -> 北新桥 -> 雍和宫 -> 鼓楼与什刹海',
        maxRadiusFromExpressMins: 15,
        stopsEn: ['Yonghegong Lama Temple', 'Bell & Drum Towers', 'Shichahai Lakes & Roast Duck'],
        stopsZh: ['雍和宫', '钟鼓楼广场', '什刹海湖畔胡同与烤鸭'],
        foodHighlightEn: 'Roast duck lunch near Shichahai + traditional ceramic-jar yogurt',
        foodHighlightZh: '什刹海烤鸭午餐 + 鼓楼老北京瓷瓶酸奶',
      },
    ],
    airsideOptions: [
      {
        category: 'lounge',
        nameEn: 'PEK T3-E International BGS / Air China Lounge',
        nameZh: '首都机场T3-E国际出发贵宾休息室',
        location: 'T3-E Intl Airside Mezzanine',
        detailEn: 'Shower rooms, Chinese hot buffet, quiet nap zones and espresso bar.',
        detailZh: '含淋浴间、中式热餐自助、安静休息区。',
        priceAnchor: 'RMB 220–360 / 3h (or Priority Pass / DragonPass)',
        sellerName: 'BGS / Airport Lounge Operator',
      },
      {
        category: 'rest',
        nameEn: 'PEK T3-E Hourly Transit Lounge & Sleeping Cabins',
        nameZh: '首都机场T3-E隔离区内钟点计时休息室',
        location: 'T3-E Airside Gate E10 Area',
        detailEn: 'Airside private cabins with showers; zero immigration formalities.',
        detailZh: '国际隔离区内独立单/双人计时房，免入境直接休息。',
        priceAnchor: 'RMB 200–480 / 3–4h',
        sellerName: 'PEK Airside Hourly Lounge Operator',
      },
      {
        category: 'dining',
        nameEn: 'T3-E Airside Beijing Noodles & Tea Pavilion',
        nameZh: 'T3-E候机区京味炸酱面与茶饮区',
        location: 'T3-E Central Concourse',
        detailEn: '24h quick hot meals and coffee right next to international gates.',
        detailZh: '国际登机口旁24小时热食简餐与茶饮。',
        priceAnchor: 'RMB 50–120 / meal',
        sellerName: 'PEK Terminal Restaurants',
      },
    ],
  },
  CAN: {
    code: 'CAN',
    cityKey: 'CN_440100',
    cityEn: 'Guangzhou',
    cityZh: '广州',
    airportEn: 'Guangzhou Baiyun International Airport',
    airportZh: '广州白云国际机场',
    isMainlandCn: true,
    defaultTerminal: 'T2',
    terminals: ['T1', 'T2'],
    driverCardMainZh: {
      T1: '广州白云国际机场1号航站楼（国际出发）',
      T2: '广州白云国际机场2号航站楼（国际出发）',
    },
    driverCardAddressZh: {
      T1: '广东省广州市白云区机场大道白云国际机场1号航站楼（三层国际出发）',
      T2: '广东省广州市白云区机场大道白云国际机场2号航站楼（三层国际出发）',
    },
    expressNameEn: 'Guangzhou Metro Line 3 North Extension -> Zhujiang New Town',
    expressNameZh: '广州地铁3号线北延段 -> 珠江新城',
    defaultLiveTransferMins: 45,
    lastExpressToAirport: '23:00 (Zhujiang New Town -> Airport North T2 / South T1)',
    expressFareAnchor: 'RMB 7–8 (Metro Line 3 direct)',
    expressOperator: 'Guangzhou Metro',
    luggageSpots: [
      {
        terminal: 'T2',
        locationEn: 'T2 3F Cloud Market (云集市) & 1F Arrivals Hall Storage',
        locationZh: '2号航站楼三层云集市及一层到达厅行李寄存处',
        hours: '05:30–23:30',
        priceAnchor: 'RMB 15–45 / bag / day',
        qrLockerSupported: true,
        qrNoteEn: 'Alipay/WeChat Pay smart lockers plus staffed storage at T2 3F Cloud Market.',
        qrNoteZh: '三层云集市与一层到达厅支持支付宝/微信扫码开柜及人工寄存。',
      },
      {
        terminal: 'T1',
        locationEn: 'T1 3F Departures Gates 4 & 12 / 1F Arrivals Gate 20',
        locationZh: '1号航站楼三层出发4号门、12号门 / 一层到达20号门',
        hours: '05:30–23:30',
        priceAnchor: 'RMB 15–45 / bag / day',
        qrLockerSupported: true,
        qrNoteEn: 'Staffed counter and QR lockers accept Alipay and WeChat Pay.',
        qrNoteZh: '人工柜台与扫码柜均支持支付宝/微信支付。',
      },
    ],
    microRoutes: [
      {
        tierHours: 2.5,
        minNetWindowMins: 210,
        titleEn: 'Zhujiang New Town Express Dim Sum Sprint',
        titleZh: '珠江新城极速早茶闪电线',
        corridorEn: 'CAN Airport North/South -> Metro Line 3 Direct -> Zhujiang New Town',
        corridorZh: '白云机场 -> 地铁3号线直达 -> 珠江新城站',
        maxRadiusFromExpressMins: 10,
        stopsEn: ['Flower City Square CBD', 'Cantonese Dim Sum Tea House (Exit B/D)'],
        stopsZh: ['花城广场中轴线', '珠江新城老字号粤式茶楼'],
        foodHighlightEn: 'Shrimp Har Gow, Red Rice Rolls & Pu-erh tea right off Line 3',
        foodHighlightZh: '3号线出站即享鲜虾饺、金莎红米肠与普洱早茶',
      },
      {
        tierHours: 4.5,
        minNetWindowMins: 270,
        titleEn: 'Dian Dou De Dim Sum + Canton Tower Riverfront',
        titleZh: '珠江新城 + 点都德早茶 + 广州塔滨江线',
        corridorEn: 'CAN -> Metro Line 3 Direct -> Zhujiang New Town -> Canton Tower',
        corridorZh: '白云机场 -> 地铁3号线直达 -> 珠江新城 + 广州塔',
        maxRadiusFromExpressMins: 15,
        stopsEn: ['Dian Dou De Cantonese Dim Sum', 'Flower City Square & Opera House', 'Canton Tower Riverfront'],
        stopsZh: ['点都德粤式早茶', '花城广场与广州大剧院', '广州塔珠江滨江步道'],
        foodHighlightEn: 'Dian Dou De signature Dim Sum feast + Cantonese milk tea',
        foodHighlightZh: '点都德经典点心拼盘与广式丝袜奶茶',
      },
      {
        tierHours: 7.0,
        minNetWindowMins: 420,
        titleEn: 'CBD Dim Sum + Canton Tower + Shamian / Yongqingfang',
        titleZh: '早茶 + 广州塔 + 沙面/永庆坊深度微旅行',
        corridorEn: 'CAN -> Line 3 Zhujiang New Town -> Line 1 Shamian / Huangsha',
        corridorZh: '白云机场 -> 3号线珠江新城 -> 1号线沙面/永庆坊',
        maxRadiusFromExpressMins: 15,
        stopsEn: ['Zhujiang New Town Dim Sum', 'Canton Tower Riverfront', 'Shamian Island & Roast Goose'],
        stopsZh: ['珠江新城早茶', '广州塔滨江', '沙面欧陆建筑群与广式烧鹅'],
        foodHighlightEn: 'Morning Dim Sum + crispy roast goose & Shunde double-skin milk pudding',
        foodHighlightZh: '早茶点心 + 脆皮烧鹅与顺德双皮奶',
      },
    ],
    airsideOptions: [
      {
        category: 'lounge',
        nameEn: 'CAN T2 International Premium Lounge (Showers & Dim Sum)',
        nameZh: '白云机场T2国际出发贵宾厅（含淋浴与粤点）',
        location: 'T2 Intl Airside East/West Concourse',
        detailEn: 'Freshly steamed Cantonese dim sum, hot showers and quiet lounge seating.',
        detailZh: '提供现蒸广式茶点、独立淋浴间与舒适休息区。',
        priceAnchor: 'RMB 200–350 / 3h (or DragonPass / Priority Pass)',
        sellerName: 'Airport Lounge Operator / DragonPass',
      },
      {
        category: 'rest',
        nameEn: 'CAN T2 Airport Sleep Pods & Hourly Transit Rooms',
        nameZh: '白云T2航站楼睡眠舱与钟点休息室',
        location: 'T2 GTC & Airside Rest Zone',
        detailEn: 'Private nap pods billed hourly for 3–6 hour overnight or tight connections.',
        detailZh: '按小时计费独立睡眠舱，适合3-6小时短中转休息。',
        priceAnchor: 'RMB 120–320 / 3h',
        sellerName: 'CAN Airport Rest Pod Operator',
      },
      {
        category: 'dining',
        nameEn: 'T2 Airside Cantonese Roast Goose & Wonton Noodle Court',
        nameZh: '白云T2候机区广式烧腊与云吞面食街',
        location: 'T2 Intl Departures Central Atrium',
        detailEn: 'Authentic Cantonese roast meats, rice noodle rolls and milk tea airside.',
        detailZh: '隔离区内即可品尝正宗广式烧鹅饭、肠粉与鲜虾云吞面。',
        priceAnchor: 'RMB 48–110 / meal',
        sellerName: 'CAN Terminal Restaurants',
      },
    ],
  },
  TFU: {
    code: 'TFU',
    cityKey: 'CN_510100',
    cityEn: 'Chengdu',
    cityZh: '成都',
    airportEn: 'Chengdu Tianfu International Airport',
    airportZh: '成都天府国际机场',
    isMainlandCn: true,
    defaultTerminal: 'T1',
    terminals: ['T1', 'T2'],
    driverCardMainZh: {
      T1: '成都天府国际机场1号航站楼（国际出发）',
      T2: '成都天府国际机场2号航站楼（国际出发）',
    },
    driverCardAddressZh: {
      T1: '四川省成都市简阳市空港大道天府国际机场1号航站楼（四层国际出发）',
      T2: '四川省成都市简阳市空港大道天府国际机场2号航站楼（四层国际出发）',
    },
    expressNameEn: 'Chengdu Metro Line 18 Express -> South Railway Station',
    expressNameZh: '成都地铁18号线直达快车 -> 火车南站',
    defaultLiveTransferMins: 48,
    lastExpressToAirport: '23:00 (South Railway Station -> TFU Line 18 Express)',
    expressFareAnchor: 'RMB 11–13 (Metro Line 18 Express)',
    expressOperator: 'Chengdu Metro',
    luggageSpots: [
      {
        terminal: 'T1',
        locationEn: 'T1 L4 Departures Island B, L2 Arrivals Hall & GTC Smart Lockers',
        locationZh: '1号航站楼四层出发B岛、二层到达厅及GTC换乘中心智能柜',
        hours: '05:00–24:00 (Smart Lockers 24h)',
        priceAnchor: 'RMB 15–40 / bag / day',
        qrLockerSupported: true,
        qrNoteEn: 'Scan Alipay/WeChat Pay at GTC smart lockers directly above Line 18 Metro entrance.',
        qrNoteZh: '18号线地铁入口上方GTC换乘中心设有24小时支付宝/微信扫码寄存柜。',
      },
      {
        terminal: 'T2',
        locationEn: 'T2 L4 Departures Island H & GTC Transport Center',
        locationZh: '2号航站楼四层出发H岛及GTC交通中心寄存处',
        hours: '05:00–24:00',
        priceAnchor: 'RMB 15–40 / bag / day',
        qrLockerSupported: true,
        qrNoteEn: 'QR lockers and staffed counters both accept Alipay and WeChat Pay.',
        qrNoteZh: '人工柜台与智能柜均支持支付宝/微信扫码付款。',
      },
    ],
    microRoutes: [
      {
        tierHours: 2.5,
        minNetWindowMins: 210,
        titleEn: 'South Axis Bamboo Tower & Sichuan Snack Sprint',
        titleZh: '火车南站/SKP生机之塔与川味小吃闪电线',
        corridorEn: 'TFU -> Line 18 Express (33 min) -> Jincheng Plaza East / South Station',
        corridorZh: '天府机场 -> 18号线直达快车（33分钟）-> 锦城广场东/火车南站',
        maxRadiusFromExpressMins: 10,
        stopsEn: ['Chengdu SKP Bamboo Fountain Park', 'Authentic Dan Dan & Sweet Water Noodles'],
        stopsZh: ['成都SKP生机之塔水幕公园', '地道担担面与甜水面体验'],
        foodHighlightEn: 'Zhong dumplings, Dan Dan noodles & bamboo-leaf jasmine tea off Line 18',
        foodHighlightZh: '18号线沿线钟水饺、担担面配竹叶青茉莉花茶',
      },
      {
        tierHours: 4.5,
        minNetWindowMins: 270,
        titleEn: 'Taikoo Li + Daci Temple Gaiwan Tea (Line 18 -> Line 1/2)',
        titleZh: '春熙路太古里 + 大慈寺盖碗茶经典线',
        corridorEn: 'TFU -> Line 18 Express -> Line 1/2 -> Chunxi Rd / Taikoo Li',
        corridorZh: '天府机场 -> 18号线快车 -> 1/2号线 -> 春熙路太古里',
        maxRadiusFromExpressMins: 15,
        stopsEn: ['Chunxi Rd Climbing Panda', 'Taikoo Li Courtyard', 'Daci Temple Gaiwan Tea'],
        stopsZh: ['春熙路爬墙熊猫地标', '成都太古里古今街区', '大慈寺禅茶盖碗茶'],
        foodHighlightEn: 'Gaiwan jasmine tea at Daci Temple + mild or mala Sichuan snack platter',
        foodHighlightZh: '大慈寺竹椅盖碗茶 + 红糖糍粑与担担面拼盘',
      },
      {
        tierHours: 7.0,
        minNetWindowMins: 420,
        titleEn: "Taikoo Li + People's Park Teahouse + Kuanzhai Alley",
        titleZh: '太古里 + 人民公园鹤鸣茶社 + 宽窄巷子深度线',
        corridorEn: "TFU -> Line 18 Express -> Chunxi Rd -> People's Park -> Kuanzhai Alley",
        corridorZh: '天府机场 -> 18号线快车 -> 太古里 -> 人民公园 -> 宽窄巷子',
        maxRadiusFromExpressMins: 15,
        stopsEn: ['Taikoo Li & Daci Temple', "People's Park Heming Teahouse", 'Kuanzhai Alley Heritage Lanes'],
        stopsZh: ['太古里与大慈寺', '人民公园百年鹤鸣茶社', '宽窄巷子青砖院落'],
        foodHighlightEn: 'Heming Teahouse Gaiwan tea + Sichuan hotpot or mild Kung Pao Chicken',
        foodHighlightZh: '鹤鸣茶社盖碗茶 + 成都特色川菜或微辣火锅',
      },
    ],
    airsideOptions: [
      {
        category: 'lounge',
        nameEn: 'TFU T1 International Premium Lounge (Showers & Sichuan Noodles)',
        nameZh: '天府机场T1国际出发贵宾厅（淋浴+担担面）',
        location: 'T1 Intl Airside 3F',
        detailEn: 'Freshly prepared Sichuan noodles, hot showers and quiet lounge seating.',
        detailZh: '提供现煮川味担担面、独立淋浴间与静音休息区。',
        priceAnchor: 'RMB 200–320 / 3h (or DragonPass / Priority Pass)',
        sellerName: 'TFU Airport Lounge Operator / DragonPass',
      },
      {
        category: 'rest',
        nameEn: 'TFU GTC Airport Transit Hotel (Hourly Rooms)',
        nameZh: '天府机场GTC航站楼中转钟点酒店',
        location: 'GTC Central Hub (5 min walk from T1/T2)',
        detailEn: 'Day-use quiet hotel rooms directly linked to T1 and T2 via indoor walkway.',
        detailZh: '室内连廊直连T1/T2，提供4小时日间钟点房。',
        priceAnchor: 'RMB 280–520 / 4h',
        sellerName: 'TFU Airport Hotel Operator',
      },
      {
        category: 'dining',
        nameEn: 'TFU T1 Airside Sichuan Snacks & Panda Courtyard',
        nameZh: '天府T1候机区川味小吃与熊猫主题庭院',
        location: 'T1 Intl Central Concourse',
        detailEn: 'Enjoy Sichuan dumplings, tea and panda photo garden right inside the terminal.',
        detailZh: '隔离区内打卡熊猫庭院与地道钟水饺、冰粉、盖碗茶。',
        priceAnchor: 'RMB 45–100 / meal',
        sellerName: 'TFU Terminal Restaurants',
      },
    ],
  },
  HKG: {
    code: 'HKG',
    cityKey: 'CN_810000',
    cityEn: 'Hong Kong',
    cityZh: '香港',
    airportEn: 'Hong Kong International Airport',
    airportZh: '香港国际机场',
    isMainlandCn: false,
    defaultTerminal: 'T1',
    terminals: ['T1'],
    driverCardMainZh: {
      T1: '香港国际机场一号客运大楼（离境大堂）',
    },
    driverCardAddressZh: {
      T1: '香港大屿山赤鱲角香港国际机场一号客运大楼（七层离境大堂）',
    },
    expressNameEn: 'Hong Kong Airport Express -> Kowloon / Hong Kong Station',
    expressNameZh: '香港机场快线 -> 九龙站 / 香港站',
    defaultLiveTransferMins: 28,
    lastExpressToAirport: '00:48 (Hong Kong Station -> HKG Airport Express)',
    expressFareAnchor: 'HK$110 same-day return / single (Octopus / contactless card)',
    expressOperator: 'MTR Corporation (Airport Express)',
    luggageSpots: [
      {
        terminal: 'T1',
        locationEn: 'T1 L5 Arrivals Hall A Left Baggage Counter',
        locationZh: '一号客运大楼五层接机大堂A区行李寄存处',
        hours: '05:30–01:30',
        priceAnchor: 'HK$14 / hour or HK$165 / day per bag',
        qrLockerSupported: false,
        qrNoteEn: 'Staffed counter at T1 L5 Hall A accepts Octopus, credit cards, AlipayHK and cash.',
        qrNoteZh: '一号客运大楼五层A区人工柜台支持八达通、信用卡、支付宝及港币现金。',
      },
    ],
    microRoutes: [
      {
        tierHours: 2.5,
        minNetWindowMins: 210,
        titleEn: 'West Kowloon Harbour & Dim Sum Sprint (22 min Rail)',
        titleZh: '西九龙维港海滨与港式点心闪电线',
        corridorEn: 'HKG Airport Express -> Kowloon Station (22 min direct)',
        corridorZh: '香港机场快线 -> 九龙站（22分钟直达）',
        maxRadiusFromExpressMins: 10,
        stopsEn: ['West Kowloon Waterfront Promenade', 'Victoria Harbour Viewing Deck', 'Elements Mall Dim Sum'],
        stopsZh: ['西九文化区海滨长廊', '维多利亚港观景台', '圆方商场港式点心'],
        foodHighlightEn: 'Char Siu Bao, Wonton Noodles & iced lemon tea at Kowloon Station',
        foodHighlightZh: '九龙站直连叉烧包、竹升云吞面与冻柠茶',
      },
      {
        tierHours: 4.5,
        minNetWindowMins: 270,
        titleEn: 'Central + Star Ferry + Victoria Harbour Classic',
        titleZh: '中环 + 天星小轮 + 尖沙咀维港经典线',
        corridorEn: 'HKG Airport Express -> Hong Kong Station (24 min) -> Central Pier',
        corridorZh: '香港机场快线 -> 香港站（24分钟）-> 中环码头与天星小轮',
        maxRadiusFromExpressMins: 15,
        stopsEn: ['Central IFC & Harbour Pier', 'Star Ferry Across Victoria Harbour', 'Tsim Sha Tsui Avenue of Stars'],
        stopsZh: ['中环海滨与天星码头', '百年天星小轮横渡维港', '尖沙咀星光大道'],
        foodHighlightEn: 'Famous Central roast goose or dim sum steps from Hong Kong Station',
        foodHighlightZh: '中环烧鹅饭或香港站旁人气港式点心',
      },
      {
        tierHours: 7.0,
        minNetWindowMins: 420,
        titleEn: 'Central + Victoria Peak + Star Ferry Grand Layover',
        titleZh: '中环 + 太平山顶 + 天星小轮深度线',
        corridorEn: 'HKG Airport Express -> Hong Kong Station -> Peak Tram -> Star Ferry',
        corridorZh: '香港机场快线 -> 香港站 -> 山顶缆车 -> 天星小轮',
        maxRadiusFromExpressMins: 15,
        stopsEn: ['Central Mid-Levels & Egg Tarts', 'Victoria Peak Panorama', 'Star Ferry Harbour Sunset'],
        stopsZh: ['中环半山扶梯与蛋挞', '太平山顶俯瞰维港全景', '天星小轮维港日落'],
        foodHighlightEn: 'Flaky egg tarts, charcoal roast goose & classic HK milk tea',
        foodHighlightZh: '中环酥皮蛋挞、炭火烧鹅与丝袜奶茶',
      },
    ],
    airsideOptions: [
      {
        category: 'lounge',
        nameEn: 'Plaza Premium Lounge & Plaza Premium First (T1 Gates 1 / 35 / 60)',
        nameZh: '香港机场环亚贵宾室（一号客运大楼1/35/60号闸口）',
        location: 'T1 Airside Near Gates 1, 35 & 60',
        detailEn: '24h access near Gate 1 with signature fish-ball noodles and hot shower suites.',
        detailZh: '1号闸口24小时营业，含招牌鱼蛋粉与独立淋浴间。',
        priceAnchor: 'HK$640 / 3h (or Priority Pass / DragonPass)',
        sellerName: 'Plaza Premium Lounge',
      },
      {
        category: 'rest',
        nameEn: 'Refreshhh by Aerotel (HKG T1 Airside Rest & Showers)',
        nameZh: '香港机场遨途Refreshhh隔离区休息与淋浴',
        location: 'T1 Level 6 Near Gate 35',
        detailEn: 'Private hourly shower suites and quiet nap rooms right inside transit airside.',
        detailZh: '隔离区内独立钟点休息房与淋浴间，无需入境。',
        priceAnchor: 'HK$250–680 / 1–3h',
        sellerName: 'Aerotel / Plaza Premium Group',
      },
      {
        category: 'dining',
        nameEn: 'HKG T1 Airside Roast Goose & Dim Sum Food Court',
        nameZh: '一号客运大楼候机区港式烧鹅与点心食街',
        location: 'T1 Level 7 East Hall Food Court',
        detailEn: 'Roast goose, wonton noodles, milk tea and contactless Visa/Mastercard/Octopus.',
        detailZh: '支持国际信用卡与八达通，现切烧鹅与云吞面随到随吃。',
        priceAnchor: 'HK$85–180 / meal',
        sellerName: 'HKG Terminal Restaurants',
      },
    ],
  },
};

export const LAYOVER_HUB_ORDER: readonly LayoverHubCode[] = ['PVG', 'PKX', 'PEK', 'CAN', 'TFU', 'HKG'];

export interface LayoverEvalInput {
  hubCode: LayoverHubCode;
  terminal?: string;
  /** HH:MM 24-hour local airport clock (e.g. "08:00") */
  arrivalClock: string;
  /** HH:MM 24-hour local airport clock (e.g. "18:00"); <= arrivalClock rolls to next day (+1440m). */
  nextDepartureClock: string;
  /** Optional inbound arrival delay in minutes (automatically compresses net city window). */
  arrivalDelayMins?: number;
  /** Live airport-to-city express/taxi minutes; defaults to hub express baseline. */
  liveTransferMins?: number;
  bagsCheckedThrough: boolean;
  usesLuggageStorage: boolean;
  /** True when itinerary is A -> CN -> A roundtrip (ineligible for 240h transit). */
  isRoundtripACnA: boolean;
}

export interface LayoverEvalResult {
  hub: LayoverHubSpec;
  terminal: string;
  arrivalMins: number;
  effectiveArrivalMins: number;
  nextDepartureMins: number;
  arrivalDelayMins: number;
  totalLayoverMins: number;
  intlCheckinSecurityBufferMins: number;
  liveTransferMins: number;
  congestionMultiplier: number;
  bufferedReturnTransferMins: number;
  luggagePickupMins: number;
  totalReturnDeductionMins: number;
  inboundExitMins: number;
  earliestCityArrivalMins: number;
  latestTurnbackMins: number;
  turnbackAlertMins: number;
  earliestCityArrivalClock: string;
  latestTurnbackClock: string;
  turnbackAlertClock: string;
  netCityWindowMins: number;
  minRequiredCityWindowMins: number;
  canEnterCity: boolean;
  decision: LayoverDecision;
  blockReasons: ('roundtrip_a_cn_a_ineligible_for_transit' | 'net_city_window_below_3_5h')[];
  recommendedRoute: MicroRoutePlan | null;
  driverCard: BrightFaceDriverCard;
  unbundledItems: UnbundledServiceItem[];
  separateSellersOnly: true;
  combinedPackagePriceProhibited: true;
}

export function parseClockToMinutes(clock: string): number {
  const m = /^\s*(\d{1,2}):(\d{2})\s*$/.exec(clock || '');
  if (!m) return 8 * 60;
  const h = Math.min(23, Math.max(0, Number(m[1])));
  const min = Math.min(59, Math.max(0, Number(m[2])));
  return h * 60 + min;
}

export function formatMinutesAsClock(totalMins: number): string {
  const normalized = ((Math.floor(totalMins) % 1440) + 1440) % 1440;
  const h = Math.floor(normalized / 60);
  const m = normalized % 60;
  const dayOffset = Math.floor(totalMins / 1440);
  const base = `${String(h).padStart(2, '0')}:${String(m).padStart(2, '0')}`;
  return dayOffset > 0 ? `${base} (+${dayOffset}d)` : base;
}

export function formatDurationHM(mins: number): string {
  const safe = Math.max(0, Math.floor(mins));
  const h = Math.floor(safe / 60);
  const m = safe % 60;
  if (h === 0) return `${m}m`;
  if (m === 0) return `${h}h`;
  return `${h}h ${m}m`;
}

export function buildBrightFaceDriverCard(hubCode: LayoverHubCode, terminal?: string): BrightFaceDriverCard {
  const hub = LAYOVER_HUBS[hubCode] || LAYOVER_HUBS.PVG;
  const resolvedTerminal = terminal && hub.terminals.includes(terminal) ? terminal : hub.defaultTerminal;
  return {
    greetingZh: LAYOVER_DRIVER_GREETING_ZH,
    mainZh: hub.driverCardMainZh[resolvedTerminal] || hub.driverCardMainZh[hub.defaultTerminal],
    addressZh: hub.driverCardAddressZh[resolvedTerminal] || hub.driverCardAddressZh[hub.defaultTerminal],
    noteZh: LAYOVER_DRIVER_NOTE_ZH,
    closingZh: LAYOVER_DRIVER_CLOSING_ZH,
  };
}

export function buildUnbundledItems(hub: LayoverHubSpec, canEnterCity: boolean): UnbundledServiceItem[] {
  const items: UnbundledServiceItem[] = [
    {
      itemId: 'layover_pass_digital',
      category: 'digital_tool',
      titleEn: 'Layover Pass (24h Turnback Clock & Micro-Route Guide)',
      titleZh: '24小时闪电中转通行证（返程红线与微路线导览）',
      sellerName: 'Go2China (Digital Guide)',
      priceAnchor: 'USD 4.99 iOS / USD 3.99 Web (optional)',
      termsEn: 'Standalone 24h non-renewing digital guide; separate from transport or tickets.',
      termsZh: '独立24小时不续费数字导览，不含交通、景点门票或餐饮代订。',
      bundled: false,
    },
  ];
  if (canEnterCity) {
    items.push(
      {
        itemId: 'esim_24h_short',
        category: 'connectivity',
        titleEn: '24h Transit Short-Pack eSIM (1–3 GB Data)',
        titleZh: '24小时过境短包 eSIM（1–3GB 数据流量）',
        sellerName: 'Licensed eSIM Carrier Partner (HK Entity)',
        priceAnchor: 'USD 2.99–4.99 (est.)',
        termsEn: 'Sold separately under carrier terms; verify unlocked non-CH/A eSIM hardware first.',
        termsZh: '由持牌通信伙伴独立售卖；购买前请确认手机无锁且非国行无eSIM机型。',
        bundled: false,
      },
      {
        itemId: 'airport_express_public',
        category: 'public_transit',
        titleEn: hub.expressNameEn,
        titleZh: hub.expressNameZh,
        sellerName: hub.expressOperator,
        priceAnchor: hub.expressFareAnchor,
        termsEn: 'Paid directly to the public rail/metro operator at station gates or official transit QR.',
        termsZh: '直接在轨道交通站点或官方乘车码向运营商独立购票。',
        bundled: false,
      },
      {
        itemId: 'airport_luggage_storage',
        category: 'luggage_storage',
        titleEn: `${hub.code} Airport Left-Luggage Counter / Locker`,
        titleZh: `${hub.code} 机场官方行李寄存柜台 / 智能柜`,
        sellerName: `${hub.airportEn} Baggage Service`,
        priceAnchor: hub.luggageSpots[0].priceAnchor,
        termsEn: 'Paid directly at airport baggage counter or smart locker per posted airport tariff.',
        termsZh: '于机场寄存点现场独立计费，以航站楼当日公示收费与营业时间为准。',
        bundled: false,
      },
      {
        itemId: 'private_transfer_optional',
        category: 'private_transfer',
        titleEn: 'Optional Private Airport Transfer / 4–6h Chauffeur',
        titleZh: '可选独立接送机 / 4-6小时专车直连',
        sellerName: 'Independent Transfer Partner (Mozio / Klook / Trip.com)',
        priceAnchor: 'USD 75–160 (est., 2–4 travelers)',
        termsEn: 'Contracted, fulfilled, and refunded solely under external supplier terms.',
        termsZh: '由第三方持牌接送机供应商独立履约、收款与退改。',
        bundled: false,
      },
    );
  } else {
    items.push(
      {
        itemId: 'airside_lounge_optional',
        category: 'airside_lounge',
        titleEn: hub.airsideOptions[0].nameEn,
        titleZh: hub.airsideOptions[0].nameZh,
        sellerName: hub.airsideOptions[0].sellerName,
        priceAnchor: hub.airsideOptions[0].priceAnchor,
        termsEn: 'Direct walk-in or lounge membership entry under lounge operator terms.',
        termsZh: '按贵宾厅运营商或龙腾/PP权益规则现场独立使用。',
        bundled: false,
      },
      {
        itemId: 'airside_rest_optional',
        category: 'airside_rest',
        titleEn: hub.airsideOptions[1].nameEn,
        titleZh: hub.airsideOptions[1].nameZh,
        sellerName: hub.airsideOptions[1].sellerName,
        priceAnchor: hub.airsideOptions[1].priceAnchor,
        termsEn: 'Billed directly by airport sleep-pod or transit-hotel operator.',
        termsZh: '由机场睡眠舱或中转酒店独立计价与退改。',
        bundled: false,
      },
    );
  }
  return items;
}

export function evaluateLayoverFlash(input: LayoverEvalInput): LayoverEvalResult {
  const hub = LAYOVER_HUBS[input.hubCode] || LAYOVER_HUBS.PVG;
  const terminal = input.terminal && hub.terminals.includes(input.terminal) ? input.terminal : hub.defaultTerminal;

  const arrivalMins = parseClockToMinutes(input.arrivalClock);
  let nextDepartureMins = parseClockToMinutes(input.nextDepartureClock);
  if (nextDepartureMins <= arrivalMins) {
    nextDepartureMins += 1440; // Overnight layover crossing midnight
  }

  const arrivalDelayMins = Math.max(0, Math.min(720, Math.round(Number(input.arrivalDelayMins || 0))));
  const effectiveArrivalMins = arrivalMins + arrivalDelayMins;
  const totalLayoverMins = Math.max(0, nextDepartureMins - effectiveArrivalMins);

  const liveTransferMins = Math.max(
    10,
    Math.min(180, Math.round(Number(input.liveTransferMins ?? hub.defaultLiveTransferMins))),
  );
  const intlCheckinSecurityBufferMins = DEFAULT_INTL_CHECKIN_SECURITY_BUFFER_MINS;
  const congestionMultiplier = DEFAULT_CONGESTION_MULTIPLIER;
  const bufferedReturnTransferMins = Math.ceil(liveTransferMins * congestionMultiplier);
  const luggagePickupMins =
    input.usesLuggageStorage || !input.bagsCheckedThrough ? DEFAULT_LUGGAGE_PICKUP_MINS : 0;
  const totalReturnDeductionMins =
    intlCheckinSecurityBufferMins + bufferedReturnTransferMins + luggagePickupMins;

  const latestTurnbackMins = nextDepartureMins - totalReturnDeductionMins;
  const turnbackAlertMins = latestTurnbackMins - TURNBACK_ALERT_LEAD_MINS;

  const inboundExitMins = input.bagsCheckedThrough
    ? INBOUND_EXIT_CHECKED_THROUGH_MINS
    : INBOUND_EXIT_RECLAIM_BAGS_MINS;
  const earliestCityArrivalMins = effectiveArrivalMins + inboundExitMins + liveTransferMins;
  const netCityWindowMins = Math.max(0, latestTurnbackMins - earliestCityArrivalMins);

  const blockReasons: ('roundtrip_a_cn_a_ineligible_for_transit' | 'net_city_window_below_3_5h')[] = [];
  if (input.isRoundtripACnA) {
    blockReasons.push('roundtrip_a_cn_a_ineligible_for_transit');
  }
  if (netCityWindowMins < MIN_NET_CITY_WINDOW_MINS) {
    blockReasons.push('net_city_window_below_3_5h');
  }

  const canEnterCity = blockReasons.length === 0;
  let recommendedRoute: MicroRoutePlan | null = null;
  if (canEnterCity) {
    for (const r of hub.microRoutes) {
      if (netCityWindowMins >= r.minNetWindowMins) {
        recommendedRoute = r;
      }
    }
    if (!recommendedRoute) recommendedRoute = hub.microRoutes[0];
  }

  return {
    hub,
    terminal,
    arrivalMins,
    effectiveArrivalMins,
    nextDepartureMins,
    arrivalDelayMins,
    totalLayoverMins,
    intlCheckinSecurityBufferMins,
    liveTransferMins,
    congestionMultiplier,
    bufferedReturnTransferMins,
    luggagePickupMins,
    totalReturnDeductionMins,
    inboundExitMins,
    earliestCityArrivalMins,
    latestTurnbackMins,
    turnbackAlertMins,
    earliestCityArrivalClock: formatMinutesAsClock(earliestCityArrivalMins),
    latestTurnbackClock: formatMinutesAsClock(latestTurnbackMins),
    turnbackAlertClock: formatMinutesAsClock(turnbackAlertMins),
    netCityWindowMins,
    minRequiredCityWindowMins: MIN_NET_CITY_WINDOW_MINS,
    canEnterCity,
    decision: canEnterCity ? 'enter_city_flash' : 'stay_airside_fail_closed',
    blockReasons,
    recommendedRoute,
    driverCard: buildBrightFaceDriverCard(hub.code, terminal),
    unbundledItems: buildUnbundledItems(hub, canEnterCity),
    separateSellersOnly: true,
    combinedPackagePriceProhibited: true,
  };
}
