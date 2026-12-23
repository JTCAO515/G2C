// Pure door-to-door High-Speed Rail vs Flight planning estimator across Go2China's 14 core cities
// plus Guangzhou <-> Hong Kong (West Kowloon).
//
// Factual honesty rule:
// - Time ranges are explicitly labelled TYPICAL PLANNING ESTIMATES (not live timetables).
// - Zero fabricated RMB/USD ticket fares are stored here; travellers check live fares on 12306 & airlines.

export interface CorridorHubPair {
  id: string;
  cityA: string; // matches LioPlaces city slug
  cityAName: string;
  cityB: string; // matches LioPlaces city slug, or 'hong-kong'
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
  reasons: [string, string];
  tradeoff: string;
}

export const INTERCITY_CORRIDORS: CorridorHubPair[] = [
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
    airportsB: 'Uses Shanghai / Wuxi airports',
    rail: { toStationMin: 30, bufferMin: 30, inTrainMinRange: [25, 45], fromStationMin: 20 },
    flight: { toAirportMin: 50, bufferMin: 90, inAirMinRange: [45, 60], fromAirportMin: 60 },
    defaultPick: 'rail',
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
    reasons: [
      'Frequent coastal trains keep door-to-door time predictable alongside or ahead of flights.',
      'No early airport drop-off needed when traveling light with carry-on bags.',
    ],
    tradeoff: 'Xiamen North lies outside Xiamen Island; allow extra transfer time if staying near Kulangsu.',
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
    reasons: [
      'Across the Qinling mountains, flights typically beat high-speed rail by ~2–2.5 h door-to-door.',
      'Best for short multi-city trips linking Terracotta Warriors and Chongqing.',
    ],
    tradeoff: 'Rail avoids baggage weight surprises and airport security queues if you enjoy longer scenic rides.',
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

export function estimateDoorToDoor(
  corridorId: string,
  options?: { reversed?: boolean; relaxedBuffer?: boolean },
): CorridorEstimate | null {
  const corridor = INTERCITY_CORRIDORS.find((c) => c.id === corridorId);
  if (!corridor) return null;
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
