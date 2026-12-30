// Pure door-to-door High-Speed Rail vs Flight planning estimator across 35 major China corridors
// (22 mainland cities + Hong Kong West Kowloon), aligned 1:1 with OPEN_BRIDGE_PAIRS.
//
// Factual honesty rule:
// - Time ranges are explicitly labelled TYPICAL PLANNING ESTIMATES (not live timetables).
// - Zero fabricated RMB/USD ticket fares are stored here; travellers check live fares on 12306 & airlines.

export type CorridorReasonKey =
  | 'rail_beats_airport_buffers'
  | 'rail_cabin_luggage_central'
  | 'rail_short_dominant'
  | 'rail_no_airport_overhead'
  | 'rail_no_local_airport'
  | 'rail_metro_direct'
  | 'rail_avoid_outer_airport'
  | 'rail_hk_colocation'
  | 'rail_scenic_direct'
  | 'rail_avoid_far_airport'
  | 'either_close_door_to_door'
  | 'flight_saves_mountain_time'
  | 'flight_saves_long_haul'
  | 'flight_best_short_itinerary'
  | 'rail_high_altitude_gateway';

export type CorridorTradeoffKey =
  | 'tradeoff_near_outer_airport'
  | 'tradeoff_rail_work_vs_airside'
  | 'tradeoff_weekend_sellout'
  | 'tradeoff_check_station_code'
  | 'tradeoff_hk_no_checked_bag'
  | 'tradeoff_peak_spine_sellout'
  | 'tradeoff_outer_station_transfer'
  | 'tradeoff_flight_weather_vs_scenery'
  | 'tradeoff_long_rail_vs_security'
  | 'tradeoff_high_altitude_shuttle'
  | 'tradeoff_seasonal_winter_delays'
  | 'tradeoff_limited_direct_trains';

export interface CorridorHubPair {
  id: string;
  cityA: string; // matches LioPlaces city slug or 'hong-kong'
  cityAName: string;
  cityB: string; // matches LioPlaces city slug or 'hong-kong'
  cityBName: string;
  railStationsA: string;
  railStationsB: string;
  airportsA: string;
  airportsB: string;
  crossBorderHk?: boolean;
  rail: {
    toStationMin: number;
    bufferMin: number;
    inTrainMinRange: [number, number];
    fromStationMin: number;
  };
  flight: {
    toAirportMin: number;
    bufferMin: number;
    inAirMinRange: [number, number];
    fromAirportMin: number;
  };
  defaultPick: 'rail' | 'flight' | 'either';
  reasonKeys: [CorridorReasonKey, CorridorReasonKey];
  tradeoffKey: CorridorTradeoffKey;
  reasons: [string, string];
  tradeoff: string;
}

export const INTERCITY_CORRIDORS: CorridorHubPair[] = [
  // --- Original 15 core corridors ---
  {
    id: 'shanghai-beijing',
    cityA: 'shanghai',
    cityAName: 'Shanghai',
    cityB: 'beijing',
    cityBName: 'Beijing',
    railStationsA: 'Shanghai Hongqiao',
    railStationsB: 'Beijing South',
    airportsA: 'Hongqiao / Pudong',
    airportsB: 'Capital / Daxing',
    rail: { toStationMin: 35, bufferMin: 40, inTrainMinRange: [260, 350], fromStationMin: 35 },
    flight: { toAirportMin: 50, bufferMin: 90, inAirMinRange: [130, 155], fromAirportMin: 55 },
    defaultPick: 'rail',
    reasonKeys: ['rail_beats_airport_buffers', 'rail_cabin_luggage_central'],
    tradeoffKey: 'tradeoff_near_outer_airport',
    reasons: [
      'Door-to-door totals are very close once airport transfers and 90-min check-in buffers are counted.',
      'Trains deliver central station access with luggage rules handled directly in the cabin (20 kg / 130 cm).',
    ],
    tradeoff: 'If your hotel sits right beside Pudong or Daxing Airport and you find a well-timed flight, flying saves ~30–60 min on the shortest schedules.',
  },
  {
    id: 'beijing-xian',
    cityA: 'beijing',
    cityAName: 'Beijing',
    cityB: 'xian',
    cityBName: "Xi'an",
    railStationsA: 'Beijing West',
    railStationsB: "Xi'an North",
    airportsA: 'Capital / Daxing',
    airportsB: "Xi'an Xianyang",
    rail: { toStationMin: 35, bufferMin: 40, inTrainMinRange: [260, 340], fromStationMin: 40 },
    flight: { toAirportMin: 55, bufferMin: 90, inAirMinRange: [120, 145], fromAirportMin: 50 },
    defaultPick: 'either',
    reasonKeys: ['either_close_door_to_door', 'rail_avoid_outer_airport'],
    tradeoffKey: 'tradeoff_rail_work_vs_airside',
    reasons: [
      'Fastest high-speed trains land around 6–7 h door-to-door, overlapping with the slower end of flights.',
      'Flights save time in the air (~2–2.5 h) but add long outer-airport commutes on both ends.',
    ],
    tradeoff: 'Pick rail if you prefer steady arrival times and working onboard; pick flight if you already connect airside at Capital or Daxing.',
  },
  {
    id: 'shanghai-hangzhou',
    cityA: 'shanghai',
    cityAName: 'Shanghai',
    cityB: 'hangzhou',
    cityBName: 'Hangzhou',
    railStationsA: 'Shanghai Hongqiao',
    railStationsB: 'Hangzhou East',
    airportsA: 'Hongqiao / Pudong',
    airportsB: 'Hangzhou Xiaoshan',
    rail: { toStationMin: 35, bufferMin: 35, inTrainMinRange: [45, 75], fromStationMin: 30 },
    flight: { toAirportMin: 50, bufferMin: 90, inAirMinRange: [50, 65], fromAirportMin: 45 },
    defaultPick: 'rail',
    reasonKeys: ['rail_short_dominant', 'rail_no_airport_overhead'],
    tradeoffKey: 'tradeoff_weekend_sellout',
    reasons: [
      'Shortest door-to-door trip by a wide margin — often under 2.5 h total.',
      'Avoids airport check-in queues and outer-city transfers completely.',
    ],
    tradeoff: 'Popular weekend departures can sell out early, so book ahead on 12306 once your dates are fixed.',
  },
  {
    id: 'shanghai-suzhou',
    cityA: 'shanghai',
    cityAName: 'Shanghai',
    cityB: 'suzhou',
    cityBName: 'Suzhou',
    railStationsA: 'Shanghai / Hongqiao',
    railStationsB: 'Suzhou / Suzhou North',
    airportsA: 'Hongqiao / Pudong',
    airportsB: 'Shanghai / Wuxi',
    rail: { toStationMin: 30, bufferMin: 30, inTrainMinRange: [25, 45], fromStationMin: 20 },
    flight: { toAirportMin: 50, bufferMin: 90, inAirMinRange: [45, 60], fromAirportMin: 60 },
    defaultPick: 'rail',
    reasonKeys: ['rail_short_dominant', 'rail_no_local_airport'],
    tradeoffKey: 'tradeoff_check_station_code',
    reasons: [
      'High-speed rail is the only practical choice — roughly 25–45 min wheel-to-wheel.',
      'Suzhou has no dedicated major commercial passenger airport in Go2China’s city hub list.',
    ],
    tradeoff: 'Confirm whether your train arrives at central Suzhou Railway Station (closer to classic gardens) or Suzhou North.',
  },
  {
    id: 'shanghai-nanjing',
    cityA: 'shanghai',
    cityAName: 'Shanghai',
    cityB: 'nanjing',
    cityBName: 'Nanjing',
    railStationsA: 'Shanghai / Hongqiao',
    railStationsB: 'Nanjing South / Nanjing',
    airportsA: 'Hongqiao / Pudong',
    airportsB: 'Nanjing Lukou',
    rail: { toStationMin: 35, bufferMin: 35, inTrainMinRange: [60, 110], fromStationMin: 30 },
    flight: { toAirportMin: 50, bufferMin: 90, inAirMinRange: [60, 75], fromAirportMin: 50 },
    defaultPick: 'rail',
    reasonKeys: ['rail_short_dominant', 'rail_metro_direct'],
    tradeoffKey: 'tradeoff_check_station_code',
    reasons: [
      'Rail saves well over an hour door-to-door even before accounting for potential flight delays.',
      'Direct metro lines link both Nanjing South and Nanjing Railway Station to central districts.',
    ],
    tradeoff: 'Nanjing has two main rail stations — verify your station code before hailing a taxi.',
  },
  {
    id: 'chengdu-chongqing',
    cityA: 'chengdu',
    cityAName: 'Chengdu',
    cityB: 'chongqing',
    cityBName: 'Chongqing',
    railStationsA: 'Chengdu East',
    railStationsB: 'Chongqing North / West',
    airportsA: 'Shuangliu / Tianfu',
    airportsB: 'Chongqing Jiangbei',
    rail: { toStationMin: 30, bufferMin: 35, inTrainMinRange: [60, 100], fromStationMin: 30 },
    flight: { toAirportMin: 55, bufferMin: 90, inAirMinRange: [55, 70], fromAirportMin: 45 },
    defaultPick: 'rail',
    reasonKeys: ['rail_short_dominant', 'rail_avoid_outer_airport'],
    tradeoffKey: 'tradeoff_check_station_code',
    reasons: [
      'Frequent G-trains cut door-to-door travel roughly in half compared to flying.',
      'Avoids Chengdu Tianfu’s long distance to downtown when starting inside the city.',
    ],
    tradeoff: 'Check which Chongqing station your ticket uses (North, West, Shapingba or East) so your DiDi pickup matches.',
  },
  {
    id: 'guangzhou-shenzhen',
    cityA: 'guangzhou',
    cityAName: 'Guangzhou',
    cityB: 'shenzhen',
    cityBName: 'Shenzhen',
    railStationsA: 'Guangzhou South / East',
    railStationsB: 'Shenzhen North / Futian / Shenzhen',
    airportsA: 'Guangzhou Baiyun',
    airportsB: "Shenzhen Bao'an",
    rail: { toStationMin: 30, bufferMin: 30, inTrainMinRange: [30, 80], fromStationMin: 25 },
    flight: { toAirportMin: 50, bufferMin: 90, inAirMinRange: [45, 60], fromAirportMin: 45 },
    defaultPick: 'rail',
    reasonKeys: ['rail_short_dominant', 'rail_metro_direct'],
    tradeoffKey: 'tradeoff_check_station_code',
    reasons: [
      'Intercity and G-trains run straight into downtown hubs like Futian and Guangzhou East.',
      'No commercial passenger airport hop saves significant time on this short corridor.',
    ],
    tradeoff: 'Choose Guangzhou East ↔ Shenzhen Railway Station for downtown cores if your schedule allows slightly slower trains.',
  },
  {
    id: 'guangzhou-hong-kong',
    cityA: 'guangzhou',
    cityAName: 'Guangzhou',
    cityB: 'hong-kong',
    cityBName: 'Hong Kong (West Kowloon)',
    railStationsA: 'Guangzhou South / East',
    railStationsB: 'HK West Kowloon',
    airportsA: 'Guangzhou Baiyun',
    airportsB: 'HKIA (Chek Lap Kok)',
    crossBorderHk: true,
    rail: { toStationMin: 35, bufferMin: 45, inTrainMinRange: [48, 105], fromStationMin: 45 },
    flight: { toAirportMin: 50, bufferMin: 120, inAirMinRange: [55, 70], fromAirportMin: 45 },
    defaultPick: 'rail',
    reasonKeys: ['rail_hk_colocation', 'rail_metro_direct'],
    tradeoffKey: 'tradeoff_hk_no_checked_bag',
    reasons: [
      'Both mainland and Hong Kong immigration happen together at HK West Kowloon (co-location).',
      'Delivers straight into Kowloon without a long outer-airport transfer.',
    ],
    tradeoff: 'Cross-border trains have NO checked baggage service and cap carry-on at 20 kg / 130 cm (RMB 20/kg overweight).',
  },
  {
    id: 'beijing-nanjing',
    cityA: 'beijing',
    cityAName: 'Beijing',
    cityB: 'nanjing',
    cityBName: 'Nanjing',
    railStationsA: 'Beijing South',
    railStationsB: 'Nanjing South',
    airportsA: 'Capital / Daxing',
    airportsB: 'Nanjing Lukou',
    rail: { toStationMin: 35, bufferMin: 40, inTrainMinRange: [200, 260], fromStationMin: 30 },
    flight: { toAirportMin: 55, bufferMin: 90, inAirMinRange: [110, 130], fromAirportMin: 50 },
    defaultPick: 'rail',
    reasonKeys: ['rail_beats_airport_buffers', 'rail_avoid_outer_airport'],
    tradeoffKey: 'tradeoff_peak_spine_sellout',
    reasons: [
      'Fast G-trains reach Nanjing South in ~3.5–4.3 h, edging out flights on realistic door-to-door time.',
      'Direct city-to-city schedules avoid Lukou Airport’s southern commute.',
    ],
    tradeoff: 'Peak holidays fill up fast along the Beijing–Shanghai high-speed spine.',
  },
  {
    id: 'guangzhou-guilin',
    cityA: 'guangzhou',
    cityAName: 'Guangzhou',
    cityB: 'guilin',
    cityBName: 'Guilin',
    railStationsA: 'Guangzhou South',
    railStationsB: 'Guilin North / West / Yangshuo',
    airportsA: 'Guangzhou Baiyun',
    airportsB: 'Guilin Liangjiang',
    rail: { toStationMin: 35, bufferMin: 35, inTrainMinRange: [150, 200], fromStationMin: 30 },
    flight: { toAirportMin: 50, bufferMin: 90, inAirMinRange: [70, 90], fromAirportMin: 40 },
    defaultPick: 'rail',
    reasonKeys: ['rail_beats_airport_buffers', 'rail_scenic_direct'],
    tradeoffKey: 'tradeoff_check_station_code',
    reasons: [
      'Rail saves roughly an hour door-to-door and can even drop you directly at Yangshuo Railway Station.',
      'Smooth karst scenery view on the approach without airport check-in friction.',
    ],
    tradeoff: 'Double-check whether your hotel is in central Guilin or Yangshuo before picking your arrival station.',
  },
  {
    id: 'xiamen-shenzhen',
    cityA: 'xiamen',
    cityAName: 'Xiamen',
    cityB: 'shenzhen',
    cityBName: 'Shenzhen',
    railStationsA: 'Xiamen North / Xiamen',
    railStationsB: 'Shenzhen North',
    airportsA: 'Xiamen Gaoqi',
    airportsB: "Shenzhen Bao'an",
    rail: { toStationMin: 35, bufferMin: 35, inTrainMinRange: [165, 220], fromStationMin: 30 },
    flight: { toAirportMin: 30, bufferMin: 90, inAirMinRange: [75, 95], fromAirportMin: 45 },
    defaultPick: 'rail',
    reasonKeys: ['rail_beats_airport_buffers', 'rail_cabin_luggage_central'],
    tradeoffKey: 'tradeoff_outer_station_transfer',
    reasons: [
      'Frequent coastal trains keep door-to-door time predictable alongside or ahead of flights.',
      'No early airport drop-off needed when traveling light with carry-on bags.',
    ],
    tradeoff: 'Xiamen North lies outside Xiamen Island; allow extra transfer time if staying near Gulangyu.',
  },
  {
    id: 'beijing-qingdao',
    cityA: 'beijing',
    cityAName: 'Beijing',
    cityB: 'qingdao',
    cityBName: 'Qingdao',
    railStationsA: 'Beijing South',
    railStationsB: 'Qingdao / Qingdao North',
    airportsA: 'Capital / Daxing',
    airportsB: 'Qingdao Jiaodong',
    rail: { toStationMin: 35, bufferMin: 40, inTrainMinRange: [185, 260], fromStationMin: 25 },
    flight: { toAirportMin: 55, bufferMin: 90, inAirMinRange: [90, 105], fromAirportMin: 60 },
    defaultPick: 'rail',
    reasonKeys: ['rail_avoid_far_airport', 'rail_metro_direct'],
    tradeoffKey: 'tradeoff_check_station_code',
    reasons: [
      'Qingdao Jiaodong Airport sits far outside downtown, adding significant transfer time for flights.',
      'Trains into Qingdao Railway Station drop you close to coastal heritage districts.',
    ],
    tradeoff: 'Slower D-series trains take longer, so check G-train duration carefully on 12306.',
  },
  {
    id: 'chengdu-kunming',
    cityA: 'chengdu',
    cityAName: 'Chengdu',
    cityB: 'kunming',
    cityBName: 'Kunming',
    railStationsA: 'Chengdu South / East',
    railStationsB: 'Kunming / Kunming South',
    airportsA: 'Shuangliu / Tianfu',
    airportsB: 'Kunming Changshui',
    rail: { toStationMin: 35, bufferMin: 40, inTrainMinRange: [300, 390], fromStationMin: 35 },
    flight: { toAirportMin: 55, bufferMin: 90, inAirMinRange: [85, 100], fromAirportMin: 45 },
    defaultPick: 'flight',
    reasonKeys: ['flight_saves_mountain_time', 'flight_best_short_itinerary'],
    tradeoffKey: 'tradeoff_flight_weather_vs_scenery',
    reasons: [
      'Flying cuts ~2–3 h off realistic door-to-door totals across the mountainous southwest corridor.',
      'Helpful when you only have 3–5 days split between Sichuan and Yunnan.',
    ],
    tradeoff: 'Factor in Tianfu’s long transfer and weather/air-traffic variability; rail wins on scenery if you have a spare afternoon.',
  },
  {
    id: 'hangzhou-nanjing',
    cityA: 'hangzhou',
    cityAName: 'Hangzhou',
    cityB: 'nanjing',
    cityBName: 'Nanjing',
    railStationsA: 'Hangzhou East / West',
    railStationsB: 'Nanjing South',
    airportsA: 'Hangzhou Xiaoshan',
    airportsB: 'Nanjing Lukou',
    rail: { toStationMin: 30, bufferMin: 35, inTrainMinRange: [65, 105], fromStationMin: 30 },
    flight: { toAirportMin: 45, bufferMin: 90, inAirMinRange: [55, 70], fromAirportMin: 50 },
    defaultPick: 'rail',
    reasonKeys: ['rail_short_dominant', 'rail_no_airport_overhead'],
    tradeoffKey: 'tradeoff_check_station_code',
    reasons: [
      'Direct high-speed line connects West Lake and Nanjing South in roughly 1–1.5 h of riding time.',
      'Easily beats flying by more than an hour door-to-door.',
    ],
    tradeoff: 'Verify whether your train uses Hangzhou East or Hangzhou West before leaving your hotel.',
  },
  {
    id: 'chongqing-xian',
    cityA: 'chongqing',
    cityAName: 'Chongqing',
    cityB: 'xian',
    cityBName: "Xi'an",
    railStationsA: 'Chongqing North / West',
    railStationsB: "Xi'an North",
    airportsA: 'Chongqing Jiangbei',
    airportsB: "Xi'an Xianyang",
    rail: { toStationMin: 35, bufferMin: 40, inTrainMinRange: [300, 380], fromStationMin: 40 },
    flight: { toAirportMin: 45, bufferMin: 90, inAirMinRange: [85, 105], fromAirportMin: 50 },
    defaultPick: 'flight',
    reasonKeys: ['flight_saves_mountain_time', 'flight_best_short_itinerary'],
    tradeoffKey: 'tradeoff_long_rail_vs_security',
    reasons: [
      'Across the Qinling mountains, flights typically beat high-speed rail by ~2–2.5 h door-to-door.',
      'Best for short multi-city trips linking Terracotta Warriors and Chongqing.',
    ],
    tradeoff: 'Rail avoids baggage weight surprises and airport security queues if you enjoy longer scenic rides.',
  },
  // --- PR-W3 Expanded 20 corridors (total 35, aligned with OPEN_BRIDGE_PAIRS) ---
  {
    id: 'shanghai-zhangjiajie',
    cityA: 'shanghai',
    cityAName: 'Shanghai',
    cityB: 'zhangjiajie',
    cityBName: 'Zhangjiajie',
    railStationsA: 'Shanghai Hongqiao',
    railStationsB: 'Zhangjiajie West',
    airportsA: 'Hongqiao / Pudong',
    airportsB: 'Zhangjiajie Hehua',
    rail: { toStationMin: 35, bufferMin: 40, inTrainMinRange: [440, 540], fromStationMin: 30 },
    flight: { toAirportMin: 50, bufferMin: 90, inAirMinRange: [135, 165], fromAirportMin: 25 },
    defaultPick: 'flight',
    reasonKeys: ['flight_saves_long_haul', 'flight_best_short_itinerary'],
    tradeoffKey: 'tradeoff_flight_weather_vs_scenery',
    reasons: [
      'Direct flights save 3–4+ hours door-to-door compared with 7–9 h cross-province rail rides.',
      'Zhangjiajie Hehua Airport sits close to downtown and Tianmen Mountain cableway.',
    ],
    tradeoff: 'Seasonal mountain fog can delay flights; direct G-trains offer predictable arrival when booked early.',
  },
  {
    id: 'chengdu-jiuzhaigou',
    cityA: 'chengdu',
    cityAName: 'Chengdu',
    cityB: 'jiuzhaigou',
    cityBName: 'Jiuzhaigou',
    railStationsA: 'Chengdu East',
    railStationsB: 'Huanglongjiuzhai Station',
    airportsA: 'Shuangliu / Tianfu',
    airportsB: 'Jiuzhai Huanglong (JZH)',
    rail: { toStationMin: 30, bufferMin: 35, inTrainMinRange: [100, 130], fromStationMin: 110 },
    flight: { toAirportMin: 55, bufferMin: 90, inAirMinRange: [55, 70], fromAirportMin: 100 },
    defaultPick: 'rail',
    reasonKeys: ['rail_high_altitude_gateway', 'rail_beats_airport_buffers'],
    tradeoffKey: 'tradeoff_high_altitude_shuttle',
    reasons: [
      'High-speed rail to Huanglongjiuzhai Station avoids high-altitude airport cancellations at JZH (3,448 m).',
      'Door-to-door totals rival flying once airport transfers and high-elevation weather risks are counted.',
    ],
    tradeoff: 'Both Huanglongjiuzhai Station and JZH Airport require a ~1.5–2 h mountain shuttle to Jiuzhaigou valley entrance — pre-book transfers.',
  },
  {
    id: 'beijing-datong',
    cityA: 'beijing',
    cityAName: 'Beijing',
    cityB: 'datong',
    cityBName: 'Datong',
    railStationsA: 'Beijing North / Qinghe',
    railStationsB: 'Datong South',
    airportsA: 'Capital / Daxing',
    airportsB: 'Datong Yungang',
    rail: { toStationMin: 30, bufferMin: 35, inTrainMinRange: [105, 135], fromStationMin: 25 },
    flight: { toAirportMin: 55, bufferMin: 90, inAirMinRange: [65, 80], fromAirportMin: 35 },
    defaultPick: 'rail',
    reasonKeys: ['rail_short_dominant', 'rail_no_airport_overhead'],
    tradeoffKey: 'tradeoff_weekend_sellout',
    reasons: [
      'Direct high-speed trains take under 2 hours on tracks, making Yungang Grottoes an easy overnight or day trip.',
      'Beats flying cleanly with zero outer-airport overhead.',
    ],
    tradeoff: 'Weekend Beijing North / Qinghe departures to Datong sell out quickly — book when 12306 opens 15 days ahead.',
  },
  {
    id: 'beijing-pingyao',
    cityA: 'beijing',
    cityAName: 'Beijing',
    cityB: 'pingyao',
    cityBName: 'Pingyao',
    railStationsA: 'Beijing West / Fengtai',
    railStationsB: 'Pingyao Ancient City',
    airportsA: 'Capital / Daxing',
    airportsB: 'Taiyuan Wusu (+ transfer)',
    rail: { toStationMin: 35, bufferMin: 35, inTrainMinRange: [215, 270], fromStationMin: 20 },
    flight: { toAirportMin: 55, bufferMin: 90, inAirMinRange: [75, 95], fromAirportMin: 95 },
    defaultPick: 'rail',
    reasonKeys: ['rail_no_local_airport', 'rail_beats_airport_buffers'],
    tradeoffKey: 'tradeoff_limited_direct_trains',
    reasons: [
      'Pingyao has no commercial airport; flying via Taiyuan adds a 1.5 h road/rail leg.',
      'Direct trains drop you ~15–20 min from Pingyao Ancient City gates.',
    ],
    tradeoff: 'Direct Beijing–Pingyao trains are fewer than Taiyuan trains; remember Pingyao is outside Shanxi’s 240h TWOV city list.',
  },
  {
    id: 'hangzhou-huangshan',
    cityA: 'hangzhou',
    cityAName: 'Hangzhou',
    cityB: 'huangshan',
    cityBName: 'Huangshan',
    railStationsA: 'Hangzhou East / West',
    railStationsB: 'Huangshan North',
    airportsA: 'Hangzhou Xiaoshan',
    airportsB: 'Huangshan Tunxi',
    rail: { toStationMin: 30, bufferMin: 35, inTrainMinRange: [85, 115], fromStationMin: 55 },
    flight: { toAirportMin: 45, bufferMin: 90, inAirMinRange: [50, 65], fromAirportMin: 65 },
    defaultPick: 'rail',
    reasonKeys: ['rail_short_dominant', 'rail_scenic_direct'],
    tradeoffKey: 'tradeoff_outer_station_transfer',
    reasons: [
      'Scenic Hang–Huang high-speed rail reaches Huangshan North in ~1.5 h with frequent daily trains.',
      'Avoids scarce short-haul flights and airport check-in buffers.',
    ],
    tradeoff: 'Huangshan North still requires a ~50–60 min bus/taxi to Tangkou (Mount Huangshan South Gate).',
  },
  {
    id: 'guangzhou-xiamen',
    cityA: 'guangzhou',
    cityAName: 'Guangzhou',
    cityB: 'xiamen',
    cityBName: 'Xiamen',
    railStationsA: 'Guangzhou East / South',
    railStationsB: 'Xiamen North / Xiamen',
    airportsA: 'Guangzhou Baiyun',
    airportsB: 'Xiamen Gaoqi',
    rail: { toStationMin: 35, bufferMin: 35, inTrainMinRange: [215, 275], fromStationMin: 30 },
    flight: { toAirportMin: 50, bufferMin: 90, inAirMinRange: [85, 100], fromAirportMin: 30 },
    defaultPick: 'either',
    reasonKeys: ['either_close_door_to_door', 'rail_cabin_luggage_central'],
    tradeoffKey: 'tradeoff_outer_station_transfer',
    reasons: [
      'Fastest direct G-trains take ~3.5–4.5 h and overlap closely with flights once Baiyun transfers are added.',
      'Rail carries 20 kg cabin bags with zero liquid limits and steady coastal schedules.',
    ],
    tradeoff: 'Check whether your train serves Xiamen Island Station or mainland Xiamen North (extra transfer to Gulangyu ferry).',
  },
  {
    id: 'shenzhen-guilin',
    cityA: 'shenzhen',
    cityAName: 'Shenzhen',
    cityB: 'guilin',
    cityBName: 'Guilin',
    railStationsA: 'Shenzhen North',
    railStationsB: 'Guilin North / West / Yangshuo',
    airportsA: "Shenzhen Bao'an",
    airportsB: 'Guilin Liangjiang',
    rail: { toStationMin: 30, bufferMin: 35, inTrainMinRange: [180, 225], fromStationMin: 30 },
    flight: { toAirportMin: 45, bufferMin: 90, inAirMinRange: [75, 90], fromAirportMin: 40 },
    defaultPick: 'rail',
    reasonKeys: ['rail_beats_airport_buffers', 'rail_scenic_direct'],
    tradeoffKey: 'tradeoff_limited_direct_trains',
    reasons: [
      'Direct G-trains from Shenzhen North deliver predictable door-to-door times with optional Yangshuo stops.',
      'Avoids Bao’an and Liangjiang airport check-in overhead.',
    ],
    tradeoff: 'Direct trains from Shenzhen North are less frequent than Guangzhou South — if sold out, transfer smoothly via Guangzhou South.',
  },
  {
    id: 'shanghai-wuhan',
    cityA: 'shanghai',
    cityAName: 'Shanghai',
    cityB: 'wuhan',
    cityBName: 'Wuhan',
    railStationsA: 'Shanghai Hongqiao',
    railStationsB: 'Wuhan / Hankou',
    airportsA: 'Hongqiao / Pudong',
    airportsB: 'Wuhan Tianhe',
    rail: { toStationMin: 35, bufferMin: 35, inTrainMinRange: [230, 300], fromStationMin: 35 },
    flight: { toAirportMin: 50, bufferMin: 90, inAirMinRange: [105, 125], fromAirportMin: 45 },
    defaultPick: 'rail',
    reasonKeys: ['rail_beats_airport_buffers', 'rail_metro_direct'],
    tradeoffKey: 'tradeoff_check_station_code',
    reasons: [
      'Fast Yangtze-corridor G-trains reach Wuhan in ~3.8–5 h with high frequency and direct metro connections.',
      'Door-to-door time matches flying with fewer weather delays.',
    ],
    tradeoff: 'Wuhan has three major stations (Wuhan, Hankou, Wuchang) across the Yangtze — confirm your station before booking a hotel.',
  },
  {
    id: 'xian-chengdu',
    cityA: 'xian',
    cityAName: "Xi'an",
    cityB: 'chengdu',
    cityBName: 'Chengdu',
    railStationsA: "Xi'an North",
    railStationsB: 'Chengdu East',
    airportsA: "Xi'an Xianyang",
    airportsB: 'Shuangliu / Tianfu',
    rail: { toStationMin: 35, bufferMin: 35, inTrainMinRange: [200, 260], fromStationMin: 30 },
    flight: { toAirportMin: 50, bufferMin: 90, inAirMinRange: [90, 110], fromAirportMin: 55 },
    defaultPick: 'rail',
    reasonKeys: ['rail_beats_airport_buffers', 'rail_avoid_outer_airport'],
    tradeoffKey: 'tradeoff_weekend_sellout',
    reasons: [
      'The Xi–Cheng high-speed line tunnels through the Qinling mountains in ~3.3–4.3 h, tying or beating flights door-to-door.',
      'Skips Xianyang and Tianfu outer-airport commutes completely.',
    ],
    tradeoff: 'One of China’s busiest tourist rail links — reserve seats promptly on 12306.',
  },
  {
    id: 'beijing-harbin',
    cityA: 'beijing',
    cityAName: 'Beijing',
    cityB: 'harbin',
    cityBName: 'Harbin',
    railStationsA: 'Beijing Chaoyang',
    railStationsB: 'Harbin West / Harbin',
    airportsA: 'Capital / Daxing',
    airportsB: 'Harbin Taiping',
    rail: { toStationMin: 35, bufferMin: 40, inTrainMinRange: [275, 345], fromStationMin: 30 },
    flight: { toAirportMin: 55, bufferMin: 90, inAirMinRange: [120, 140], fromAirportMin: 50 },
    defaultPick: 'either',
    reasonKeys: ['either_close_door_to_door', 'rail_cabin_luggage_central'],
    tradeoffKey: 'tradeoff_seasonal_winter_delays',
    reasons: [
      'Fastest trains from Beijing Chaoyang run ~4.5–5.5 h and hold up better during heavy winter snow.',
      'Flights save ~1 h on clear days if schedules align with your hotel side of Beijing.',
    ],
    tradeoff: 'During Harbin Ice & Snow World winter peak, trains sell out early and flights face de-icing delays.',
  },
  {
    id: 'shanghai-yiwu',
    cityA: 'shanghai',
    cityAName: 'Shanghai',
    cityB: 'yiwu',
    cityBName: 'Yiwu',
    railStationsA: 'Shanghai Hongqiao',
    railStationsB: 'Yiwu Station',
    airportsA: 'Hongqiao / Pudong',
    airportsB: 'Yiwu Airport (limited)',
    rail: { toStationMin: 35, bufferMin: 35, inTrainMinRange: [95, 130], fromStationMin: 25 },
    flight: { toAirportMin: 50, bufferMin: 90, inAirMinRange: [60, 75], fromAirportMin: 30 },
    defaultPick: 'rail',
    reasonKeys: ['rail_short_dominant', 'rail_no_airport_overhead'],
    tradeoffKey: 'tradeoff_weekend_sellout',
    reasons: [
      'Frequent G-trains connect Hongqiao directly to Yiwu in ~1.5–2 h, ideal for Yiwu Market sourcing trips.',
      'Beats flying cleanly with abundant daily departure slots.',
    ],
    tradeoff: 'Trade-fair weeks around Canton Fair seasons spike demand on Hongqiao–Yiwu trains.',
  },
  {
    id: 'hong-kong-shenzhen',
    cityA: 'hong-kong',
    cityAName: 'Hong Kong (West Kowloon)',
    cityB: 'shenzhen',
    cityBName: 'Shenzhen',
    railStationsA: 'HK West Kowloon',
    railStationsB: 'Futian / Shenzhen North',
    airportsA: 'HKIA (Chek Lap Kok)',
    airportsB: "Shenzhen Bao'an",
    crossBorderHk: true,
    rail: { toStationMin: 25, bufferMin: 45, inTrainMinRange: [14, 24], fromStationMin: 20 },
    flight: { toAirportMin: 45, bufferMin: 120, inAirMinRange: [45, 60], fromAirportMin: 45 },
    defaultPick: 'rail',
    reasonKeys: ['rail_hk_colocation', 'rail_short_dominant'],
    tradeoffKey: 'tradeoff_hk_no_checked_bag',
    reasons: [
      '14 minutes to Futian or ~18 minutes to Shenzhen North with one-stop co-location immigration at West Kowloon.',
      'No commercial passenger flight operates usefully on this ultra-short cross-border hop.',
    ],
    tradeoff: 'Arrive ≥45 min early at HK West Kowloon for dual immigration; carry-on capped at 20 kg / 130 cm.',
  },
  {
    id: 'hong-kong-xiamen',
    cityA: 'hong-kong',
    cityAName: 'Hong Kong (West Kowloon)',
    cityB: 'xiamen',
    cityBName: 'Xiamen',
    railStationsA: 'HK West Kowloon',
    railStationsB: 'Xiamen / Xiamen North',
    airportsA: 'HKIA (Chek Lap Kok)',
    airportsB: 'Xiamen Gaoqi',
    crossBorderHk: true,
    rail: { toStationMin: 30, bufferMin: 45, inTrainMinRange: [230, 270], fromStationMin: 30 },
    flight: { toAirportMin: 45, bufferMin: 120, inAirMinRange: [80, 95], fromAirportMin: 30 },
    defaultPick: 'either',
    reasonKeys: ['rail_hk_colocation', 'either_close_door_to_door'],
    tradeoffKey: 'tradeoff_hk_no_checked_bag',
    reasons: [
      'Direct cross-border G-trains clear both borders at West Kowloon and run ~3.8–4.5 h into Xiamen.',
      'Flights save ~1 h door-to-door when HKIA connections or heavy checked suitcases matter.',
    ],
    tradeoff: 'Cross-border rail prohibits checked luggage and enforces strict 20 kg / 130 cm carry-on limits.',
  },
  {
    id: 'hong-kong-shanghai',
    cityA: 'hong-kong',
    cityAName: 'Hong Kong (West Kowloon)',
    cityB: 'shanghai',
    cityBName: 'Shanghai',
    railStationsA: 'HK West Kowloon',
    railStationsB: 'Shanghai Hongqiao',
    airportsA: 'HKIA (Chek Lap Kok)',
    airportsB: 'Hongqiao / Pudong',
    crossBorderHk: true,
    rail: { toStationMin: 30, bufferMin: 45, inTrainMinRange: [470, 515], fromStationMin: 35 },
    flight: { toAirportMin: 45, bufferMin: 120, inAirMinRange: [145, 170], fromAirportMin: 50 },
    defaultPick: 'flight',
    reasonKeys: ['flight_saves_long_haul', 'flight_best_short_itinerary'],
    tradeoffKey: 'tradeoff_hk_no_checked_bag',
    reasons: [
      'Frequent HKG–SHA/PVG flights save 3–4 hours door-to-door over the ~8 h daytime train.',
      'Overnight high-speed sleeper trains exist on selected days if you prefer sleeping in transit.',
    ],
    tradeoff: 'Cross-border West Kowloon trains carry no checked baggage; pick flights for multi-suitcase trips.',
  },
  {
    id: 'beijing-chengdu',
    cityA: 'beijing',
    cityAName: 'Beijing',
    cityB: 'chengdu',
    cityBName: 'Chengdu',
    railStationsA: 'Beijing West',
    railStationsB: 'Chengdu East',
    airportsA: 'Capital / Daxing',
    airportsB: 'Shuangliu / Tianfu',
    rail: { toStationMin: 35, bufferMin: 40, inTrainMinRange: [450, 510], fromStationMin: 30 },
    flight: { toAirportMin: 55, bufferMin: 90, inAirMinRange: [170, 195], fromAirportMin: 55 },
    defaultPick: 'flight',
    reasonKeys: ['flight_saves_long_haul', 'flight_best_short_itinerary'],
    tradeoffKey: 'tradeoff_long_rail_vs_security',
    reasons: [
      'At ~1,800+ km, flying beats the ~7.5–8.5 h daytime G-train by roughly 2.5–3.5 h door-to-door.',
      'High flight frequency into both Shuangliu (closer to downtown) and Tianfu.',
    ],
    tradeoff: 'If booking Tianfu Airport, add extra downtown transfer time; daytime rail suits travellers avoiding flight delays.',
  },
  {
    id: 'shanghai-chengdu',
    cityA: 'shanghai',
    cityAName: 'Shanghai',
    cityB: 'chengdu',
    cityBName: 'Chengdu',
    railStationsA: 'Shanghai Hongqiao',
    railStationsB: 'Chengdu East',
    airportsA: 'Hongqiao / Pudong',
    airportsB: 'Shuangliu / Tianfu',
    rail: { toStationMin: 35, bufferMin: 40, inTrainMinRange: [640, 740], fromStationMin: 30 },
    flight: { toAirportMin: 50, bufferMin: 90, inAirMinRange: [185, 215], fromAirportMin: 55 },
    defaultPick: 'flight',
    reasonKeys: ['flight_saves_long_haul', 'flight_best_short_itinerary'],
    tradeoffKey: 'tradeoff_near_outer_airport',
    reasons: [
      'Flying saves 5–6+ hours door-to-door compared with an 11–12 h cross-country train ride.',
      'Hongqiao ↔ Shuangliu flights keep both city-center transfers short.',
    ],
    tradeoff: 'Check airport pairs carefully — Hongqiao/Shuangliu is much closer to city centers than Pudong/Tianfu.',
  },
  {
    id: 'shanghai-xian',
    cityA: 'shanghai',
    cityAName: 'Shanghai',
    cityB: 'xian',
    cityBName: "Xi'an",
    railStationsA: 'Shanghai Hongqiao',
    railStationsB: "Xi'an North",
    airportsA: 'Hongqiao / Pudong',
    airportsB: "Xi'an Xianyang",
    rail: { toStationMin: 35, bufferMin: 40, inTrainMinRange: [370, 440], fromStationMin: 40 },
    flight: { toAirportMin: 50, bufferMin: 90, inAirMinRange: [150, 175], fromAirportMin: 50 },
    defaultPick: 'flight',
    reasonKeys: ['flight_saves_long_haul', 'flight_best_short_itinerary'],
    tradeoffKey: 'tradeoff_long_rail_vs_security',
    reasons: [
      'Flights save ~2–2.5 hours door-to-door over the 6–7.5 h high-speed rail journey.',
      'Strong daily flight coverage from both Hongqiao and Pudong into Xi’an Xianyang.',
    ],
    tradeoff: 'Daytime G-trains remain a relaxed backup if summer thunderstorm delays hit eastern airspace.',
  },
  {
    id: 'beijing-hangzhou',
    cityA: 'beijing',
    cityAName: 'Beijing',
    cityB: 'hangzhou',
    cityBName: 'Hangzhou',
    railStationsA: 'Beijing South',
    railStationsB: 'Hangzhou East / West',
    airportsA: 'Capital / Daxing',
    airportsB: 'Hangzhou Xiaoshan',
    rail: { toStationMin: 35, bufferMin: 40, inTrainMinRange: [275, 345], fromStationMin: 30 },
    flight: { toAirportMin: 55, bufferMin: 90, inAirMinRange: [130, 155], fromAirportMin: 45 },
    defaultPick: 'either',
    reasonKeys: ['either_close_door_to_door', 'rail_cabin_luggage_central'],
    tradeoffKey: 'tradeoff_rail_work_vs_airside',
    reasons: [
      'Fastest trains (~4.5–5.5 h) tie flights closely door-to-door once outer-airport transfers are counted.',
      'Trains drop directly at Hangzhou East/West with metro access to West Lake.',
    ],
    tradeoff: 'Pick rail for punctual city-center arrival; pick flight if already departing near Capital/Daxing.',
  },
  {
    id: 'shanghai-guangzhou',
    cityA: 'shanghai',
    cityAName: 'Shanghai',
    cityB: 'guangzhou',
    cityBName: 'Guangzhou',
    railStationsA: 'Shanghai Hongqiao',
    railStationsB: 'Guangzhou South / East',
    airportsA: 'Hongqiao / Pudong',
    airportsB: 'Guangzhou Baiyun',
    rail: { toStationMin: 35, bufferMin: 40, inTrainMinRange: [410, 490], fromStationMin: 35 },
    flight: { toAirportMin: 50, bufferMin: 90, inAirMinRange: [145, 170], fromAirportMin: 50 },
    defaultPick: 'flight',
    reasonKeys: ['flight_saves_long_haul', 'flight_best_short_itinerary'],
    tradeoffKey: 'tradeoff_near_outer_airport',
    reasons: [
      'Flights save ~2.5–3 hours door-to-door across the ~1,500 km north–south trunk route.',
      'High-frequency shuttle flights operate all day from Hongqiao and Pudong to Baiyun.',
    ],
    tradeoff: 'During Canton Fair peak weeks, book early and consider rail if typhoon alerts disrupt southern airspace.',
  },
  {
    id: 'beijing-guangzhou',
    cityA: 'beijing',
    cityAName: 'Beijing',
    cityB: 'guangzhou',
    cityBName: 'Guangzhou',
    railStationsA: 'Beijing West',
    railStationsB: 'Guangzhou South',
    airportsA: 'Capital / Daxing',
    airportsB: 'Guangzhou Baiyun',
    rail: { toStationMin: 35, bufferMin: 40, inTrainMinRange: [455, 540], fromStationMin: 35 },
    flight: { toAirportMin: 55, bufferMin: 90, inAirMinRange: [190, 215], fromAirportMin: 50 },
    defaultPick: 'flight',
    reasonKeys: ['flight_saves_long_haul', 'flight_best_short_itinerary'],
    tradeoffKey: 'tradeoff_long_rail_vs_security',
    reasons: [
      'Spanning ~2,100 km, flying cuts 3–4 hours off realistic door-to-door travel versus an ~8 h daytime train.',
      'Frequent widebody flights run between PEK/PKX and Guangzhou Baiyun.',
    ],
    tradeoff: 'Overnight high-speed sleeper trains run on select evenings if you prefer skipping a hotel night.',
  },
];

export interface CorridorEstimate {
  corridor: CorridorHubPair;
  reversed: boolean;
  originName: string;
  destName: string;
  extraBufferMin: number;
  railTotalMin: [number, number];
  flightTotalMin: [number, number];
  railBreakdown: { toHub: number; buffer: number; transit: [number, number]; fromHub: number };
  flightBreakdown: { toHub: number; buffer: number; transit: [number, number]; fromHub: number };
}

export function estimateCorridorDoorToDoor(
  corridor: CorridorHubPair,
  options?: { reversed?: boolean; relaxedBuffer?: boolean },
): CorridorEstimate {
  const reversed = Boolean(options?.reversed);
  const extraBufferMin = options?.relaxedBuffer ? 20 : 0;

  const railTo = reversed ? corridor.rail.fromStationMin : corridor.rail.toStationMin;
  const railFrom = reversed ? corridor.rail.toStationMin : corridor.rail.fromStationMin;
  const railBuffer = corridor.rail.bufferMin + extraBufferMin;
  const railFixed = railTo + railBuffer + railFrom;

  const flightTo = reversed ? corridor.flight.fromAirportMin : corridor.flight.toAirportMin;
  const flightFrom = reversed ? corridor.flight.toAirportMin : corridor.flight.fromAirportMin;
  const flightBuffer = corridor.flight.bufferMin + extraBufferMin;
  const flightFixed = flightTo + flightBuffer + flightFrom;

  return {
    corridor,
    reversed,
    originName: reversed ? corridor.cityBName : corridor.cityAName,
    destName: reversed ? corridor.cityAName : corridor.cityBName,
    extraBufferMin,
    railTotalMin: [
      railFixed + corridor.rail.inTrainMinRange[0],
      railFixed + corridor.rail.inTrainMinRange[1],
    ],
    flightTotalMin: [
      flightFixed + corridor.flight.inAirMinRange[0],
      flightFixed + corridor.flight.inAirMinRange[1],
    ],
    railBreakdown: { toHub: railTo, buffer: railBuffer, transit: corridor.rail.inTrainMinRange, fromHub: railFrom },
    flightBreakdown: { toHub: flightTo, buffer: flightBuffer, transit: corridor.flight.inAirMinRange, fromHub: flightFrom },
  };
}

export function estimateDoorToDoor(
  corridorId: string,
  options?: { reversed?: boolean; relaxedBuffer?: boolean },
): CorridorEstimate | null {
  const corridor = INTERCITY_CORRIDORS.find((c) => c.id === corridorId);
  if (!corridor) return null;
  return estimateCorridorDoorToDoor(corridor, options);
}

export function formatMinutesRange(range: [number, number]): string {
  const fmt = (m: number) => {
    const h = Math.floor(m / 60);
    const rem = m % 60;
    if (h === 0) return `${rem}m`;
    if (rem === 0) return `${h}h`;
    return `${h}h ${rem}m`;
  };
  return `${fmt(range[0])}–${fmt(range[1])}`;
}
