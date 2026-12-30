// Comprehensive 9-language i18n dictionary for PR-W3 upgrades across all 10 existing micro-tools.
// Eliminates ALL hardcoded English strings, localizes 65-port/24-province route checks, 49-venue ADR-0018
// labels, multi-expense budget split simulator, 35-corridor rail-vs-flight copy, 100-city taxi search + PNG,
// 28-day instant tax refund deadline + counter card, regional cuisine allergen matrix, and China Sim app drawer.
import type { ToolLocale } from './guides-types';
import type { CorridorReasonKey, CorridorTradeoffKey } from '../lib/train-vs-flight';
import type { CuisineRiskTier } from '../lib/allergy-card';
import { TOOLS_W3_SHARED_I18N_EXTRA } from './tools-w3-shared-i18n-extra.ts';

export interface ToolSharedI18nBundle {
  common: {
    faqHeading: string;
    enVerifiedLinkLabel: string;
    enToolsLinkLabel: string;
    checkedLabel: string;
    officialOnlyBadge: string;
    officialPrimaryBadge: string;
    officialSourcesHeading: string;
    downloadIcsBtn: string;
    downloadPngBtn: string;
  };
  visa: {
    metaMax: string;
    metaFrom: string;
    metaUntil: string;
    metaChecked: string;
    daysUnit: string;
    otherPassportLabel: string;
    officialFallbackLabels: Record<string, string>;
    arrivalCardSourceLabel: string;
    summaryRows: {
      unilateralName: string;
      unilateralCount: string; // uses {total} {base}
      unilateralMax: string;
      unilateralUntil: string;
      unilateralCond: string;
      bruneiName: string;
      bruneiCount: string; // uses {count}
      bruneiMax: string;
      bruneiUntil: string;
      bruneiCond: string;
      transitName: string;
      transitCount: string; // uses {count}
      transitMax: string;
      transitUntil: string;
      transitCond: string;
    };
    routeValidator: {
      heading: string;
      desc: string;
      originLabel: string;
      destLabel: string;
      entryPortLabel: string;
      exitPortLabel: string;
      stopoverLabel: string;
      entryDateLabel: string;
      validateBtn: string;
      exportIcsBtn: string;
      icsHint: string;
      non240hOptGroupLabel: string;
      non240hPortNames: Record<string, string>;
      regionLabels: Record<string, string>;
      stopoverNoneOption: string;
      stopoverOkGroup: string;
      stopoverTrapGroup: string;
      stopoverExcludedGroup: string;
      clockStartLabel: string;
      deadlineLabel: string;
      hkThirdRegionNote: string;
      crossProvinceNote: string;
      verdicts: Record<string, { badge: string; title: string; body: string }>;
      portsTableHeading: string;
      portsTableHeaders: [string, string, string, string];
      scopeProvinceWide: string;
      scopeCityRestricted: string;
      excludedProvincesHeading: string;
      excludedProvincesNote: string;
    };
  };
  ticket: {
    cityFilterLabel: string;
    allCitiesOption: string;
    searchPlaceholder: string;
    showingCountTemplate: string; // {shown} / {total}
    commercialPolicyHeader: string;
    officialOnlyShort: string;
    officialPrimaryShort: string;
    emptyLimitsNote: string;
    emptyNotesNote: string;
    cityNames: Record<string, string>;
    countdownFmt: string; // {d} {h} {m}
  };
  fee: {
    alipayTableUnverified: string;
    splitOneBillFmt: string; // {amt}
    splitMultiBillFmt: string; // {count} {save}
    alipaySimRuleFmt: string; // {threshold} {rate}
    tenpaySourceLabel: string;
    govSourceLabel: string;
    budget: {
      heading: string;
      desc: string;
      itemCol: string;
      amountCol: string;
      countCol: string;
      addBtn: string;
      removeBtn: string;
      defaultRows: Array<{ label: string; amount: number; count: number }>;
      totalSpendLabel: string;
      unsplitFeeLabel: string;
      splitSavingsLabel: string;
      chargeableBillsFmt: string; // {chargeable} / {total}
      waivedTag: string;
    };
  };
  transit: {
    chipBadge: string;
    pickRailShort: string;
    pickFlightShort: string;
    pickEitherShort: string;
    cityNames: Record<string, string>;
    reasons: Record<CorridorReasonKey, string>;
    tradeoffs: Record<CorridorTradeoffKey, string>;
    baggageNote: string;
  };
  taxi: {
    chipBadge: string;
    citySearchHeading: string;
    citySearchDesc: string;
    citySearchLabel: string;
    citySearchPlaceholder: string;
    citySelectLabel: string;
    placeSelectLabel: string;
    usePlaceBtn: string;
    downloadPngBtn: string;
    pngHint: string;
    extraPhraseLabels: { highway: string; departures: string };
    categoryTags: { h: string; a: string; l: string };
  };
  taxRefund: {
    fxRateLabel: string;
    fxRateHint: string;
    homeCurrencyCodeLabel: string;
    homeEstimateLabel: string;
    purchaseDateLabel: string;
    deadlineResultLabel: string;
    exportDeadlineIcsBtn: string;
    deadlineIcsNote: string;
    cashBorderWarnTitle: string;
    cashBorderWarnBody: string;
    counterCardHeading: string;
    counterCardDesc: string;
    staSourceLabel: string;
    govSourceLabel: string;
  };
  esim: {
    govSourceLabel: string;
    lockedHideCheckoutNote: string;
    daysShortSuffix: string;
    vsLabel: string;
  };
  allergy: {
    cuisineHeading: string;
    cuisineDesc: string;
    cuisineSelectLabel: string;
    cuisineColHeaders: [string, string, string, string, string, string];
    riskLabels: Record<CuisineRiskTier, string>;
    cuisineNames: Record<string, string>;
    cuisineTrapTips: Record<string, string>;
  };
  sim: {
    appDrawerHeading: string;
    appDrawerDesc: string;
    progressFmt: string; // {done} / {total}
    headers: [string, string, string, string, string];
    rows: Array<{
      id: string;
      category: string;
      overseas: string;
      chinaApp: string;
      overseasPhone: string;
      foreignCard: string;
    }>;
  };
}

export const TOOLS_W3_SHARED_I18N: Record<ToolLocale, ToolSharedI18nBundle> = {
  en: {
    common: {
      faqHeading: 'FAQ',
      enVerifiedLinkLabel: 'English verified version',
      enToolsLinkLabel: 'English tools',
      checkedLabel: 'Checked',
      officialOnlyBadge: 'Official Only · Zero Commission (ADR-0018)',
      officialPrimaryBadge: 'Official primary channel',
      officialSourcesHeading: 'Official sources',
      downloadIcsBtn: 'Download .ics reminder',
      downloadPngBtn: 'Download PNG card (1080×1350)',
    },
    visa: {
      metaMax: 'Max stay',
      metaFrom: 'Effective from',
      metaUntil: 'Valid until',
      metaChecked: 'Checked',
      daysUnit: 'days',
      otherPassportLabel: 'Other passport',
      officialFallbackLabels: {
        'https://en.nia.gov.cn/': 'National Immigration Administration (NIA) English Portal',
        'https://www.nia.gov.cn/': 'National Immigration Administration (NIA)',
        'https://www.mfa.gov.cn/': 'Ministry of Foreign Affairs of China (MFA)',
        'https://cs.mfa.gov.cn/': 'China Consular Service Network',
      },
      arrivalCardSourceLabel: 'NIA Official Online Foreigner Arrival Card (Free)',
      summaryRows: {
        unilateralName: 'Unilateral visa-free (extended)',
        unilateralCount: '{total} countries ({base} + UK/Canada)',
        unilateralMax: '30 days',
        unilateralUntil: '2028-12-31',
        unilateralCond: 'Ordinary passport; tourism, business, family, exchange, transit',
        bruneiName: 'Unilateral visa-free (Brunei)',
        bruneiCount: '{count} country',
        bruneiMax: '30 days',
        bruneiUntil: 'No end date published',
        bruneiCond: 'Check official NIA notice before travel',
        transitName: '240-hour visa-free transit',
        transitCount: '{count} countries',
        transitMax: '10 days (240h)',
        transitUntil: 'No end date published',
        transitCond: '65 open ports in 24 provinces + confirmed ticket to a third country/region',
      },
      routeValidator: {
        heading: '65-Port & 24-Province Cross-Province Route Validator (A → CN → B)',
        desc: 'Verify your exact third-region itinerary, entry/exit ports among all 65 official NIA ports (including 5 Guangdong ports added Nov 5, 2025), and stopover city boundaries across 18 province-wide and 6 city-restricted provinces.',
        originLabel: 'Immediate origin before mainland China (A)',
        destLabel: 'Immediate destination after mainland China (B)',
        entryPortLabel: 'Mainland entry port (65 official ports)',
        exitPortLabel: 'Mainland exit port (65 official ports)',
        stopoverLabel: 'Planned stopover city / scenic area check',
        entryDateLabel: 'Arrival date in mainland China (optional for 240h .ics)',
        validateBtn: 'Validate 240h route',
        exportIcsBtn: 'Export 240h exit deadline (.ics)',
        icsHint: '240h clock starts at 00:00 Beijing time (UTC+8) on the day after entry.',
        non240hOptGroupLabel: 'Common NON-240h ports (NOT eligible for 240h entry)',
        non240hPortNames: {
          'non-240h-luohu': 'Shenzhen Luohu Port (NOT 240h eligible)',
          'non-240h-futian': 'Shenzhen Futian Port (NOT 240h eligible)',
          'non-240h-shenzhenbay': 'Shenzhen Bay Port (NOT 240h eligible)',
          'non-240h-huanggang': 'Shenzhen Huanggang Port (NOT 240h eligible)',
          'non-240h-gongbei': 'Zhuhai Gongbei Port (NOT 240h eligible)',
          'non-240h-qingmao': 'Zhuhai Qingmao Port (Foreign passports banned)',
          'non-240h-mohan-hwy': 'Mohan Highway Port (Use Mohan Railway instead)',
        },
        regionLabels: {
          US: 'United States',
          GB: 'United Kingdom',
          CA: 'Canada',
          EU: 'Europe / Schengen',
          JP: 'Japan',
          KR: 'South Korea',
          SG: 'Singapore',
          AU: 'Australia / New Zealand',
          HK: 'Hong Kong SAR (counts as 3rd region)',
          MO: 'Macao SAR (counts as 3rd region)',
          TW: 'Taiwan (counts as 3rd region)',
          TH: 'Thailand / Southeast Asia',
        },
        stopoverNoneOption: 'Staying inside entry/exit port province only',
        stopoverOkGroup: 'Permitted zones (18 full provinces & listed restricted cities)',
        stopoverTrapGroup: 'OUTSIDE city-restricted lists (NOT allowed on 240h!)',
        stopoverExcludedGroup: '7 excluded provinces/regions (NOT in 24-province policy)',
        clockStartLabel: '240h clock starts (CST)',
        deadlineLabel: 'Latest legal exit (CST)',
        hkThirdRegionNote: 'Hong Kong, Macao and Taiwan each count as a distinct third region for A → Mainland China → B transit.',
        crossProvinceNote: 'Cross-province open-jaw routing is permitted across all 24 authorized provinces (within listed cities for the 6 restricted provinces).',
        verdicts: {
          ok: {
            badge: 'Route passes 240h rules',
            title: 'A → Mainland China → B routing, ports & zone match NIA 65-port rules',
            body: 'Your immediate origin and destination differ, both ports are among the 65 official 240h ports, and your checked stopover falls within permitted areas. Always carry a printed confirmed onward ticket with fixed date & seat.',
          },
          blocked_roundtrip_same_region: {
            badge: 'Blocked · A → CN → A trap',
            title: 'Same immediate origin and destination (A → CN → A) is NOT eligible for 240h transit',
            body: 'Airlines deny boarding when your flight/train into mainland China and out of mainland China come from and return to the same country/region (including US→HK→Shanghai→HK→US). Change either A or B to a different third country/region (HK, Macao or Taiwan count).',
          },
          blocked_entry_port_ineligible: {
            badge: 'Blocked · Entry port not on 65-port list',
            title: 'Selected entry port does NOT support 240-hour visa-free transit',
            body: 'Traditional Shenzhen/Zhuhai land ports (Luohu, Futian, Shenzhen Bay, Huanggang, Gongbei, Qingmao) and Mohan Highway are excluded. Enter via one of the 65 designated ports such as West Kowloon HSR, Hengqin, HZMB, Pazhou Ferry, Shekou, or an authorized international airport.',
          },
          blocked_exit_port_ineligible: {
            badge: 'Blocked · Exit port not listed',
            title: 'Verify your exit port on the official 65-port / open-port roster',
            body: 'Select one of the 65 official 240h ports (or confirm Guangdong exit rules with NIA 12367) before booking your onward ticket.',
          },
          blocked_stopover_outside_restricted: {
            badge: 'Zone violation · Restricted province',
            title: 'Selected stopover lies OUTSIDE the permitted cities of a city-restricted province',
            body: 'Six of the 24 provinces allow ONLY designated cities: Shanxi (Taiyuan/Datong only — excludes Pingyao), Heilongjiang (Harbin only — excludes Snow Town), Jiangxi (Nanchang/Jingdezhen), Sichuan (11 cities — excludes Jiuzhaigou/Aba/Ganzi), Yunnan (9 cities/prefectures — excludes Shangri-La/Diqing), and Guangxi (12 cities — excludes Detian/Chongzuo). Use a Chinese visa or 30-day unilateral visa-free entry instead.',
          },
          blocked_stopover_excluded_province: {
            badge: 'Zone violation · Excluded province',
            title: 'Selected destination is in one of the 7 provinces/regions excluded from 240h transit',
            body: 'Inner Mongolia, Jilin, Gansu, Qinghai, Ningxia, Xinjiang and Tibet are NOT included in the 24-province 240h transit zone. Obtain a Chinese visa (or qualify for 30-day unilateral/mutual visa-free entry; Tibet also requires a separate travel permit).',
          },
        },
        portsTableHeading: 'All 24 provinces & 65 official 240-hour transit ports (NIA S1)',
        portsTableHeaders: ['Province / Region', 'Permitted stay zone', 'Official 240h ports (65 total)', 'Count'],
        scopeProvinceWide: 'Province-wide (all cities)',
        scopeCityRestricted: 'City-restricted only',
        excludedProvincesHeading: '7 provinces/regions excluded from 240-hour transit',
        excludedProvincesNote: 'Inner Mongolia, Jilin, Gansu (Dunhuang), Qinghai, Ningxia, Xinjiang, Tibet — require a visa or 30-day unilateral/mutual visa-free eligibility.',
      },
    },
    ticket: {
      cityFilterLabel: 'Filter by city',
      allCitiesOption: 'All cities (49 venues)',
      searchPlaceholder: 'Search museum, park, or city…',
      showingCountTemplate: 'Showing {shown} of {total} verified venues',
      commercialPolicyHeader: 'Channel policy',
      officialOnlyShort: 'Official only (0% fee)',
      officialPrimaryShort: 'Official primary',
      emptyLimitsNote: 'No additional numerical purchase limit published in the official rulebook — check the portal above.',
      emptyNotesNote: 'Confirm live hours and admission notices directly on the official portal.',
      cityNames: {
        Beijing: 'Beijing',
        "Xi'an": "Xi'an",
        Chengdu: 'Chengdu',
        Shanghai: 'Shanghai',
        Suzhou: 'Suzhou',
        'Deyang (Guanghan / near Chengdu)': 'Deyang (near Chengdu)',
        Nanjing: 'Nanjing',
        Xiamen: 'Xiamen',
        Hangzhou: 'Hangzhou',
        Wuhan: 'Wuhan',
        Zhangjiajie: 'Zhangjiajie',
        Changsha: 'Changsha',
        'Jiuzhaigou (Aba, Sichuan)': 'Jiuzhaigou (Aba, Sichuan)',
        Dunhuang: 'Dunhuang',
        Lhasa: 'Lhasa',
        Harbin: 'Harbin',
        Guangzhou: 'Guangzhou',
        Zhengzhou: 'Zhengzhou',
        Huangshan: 'Huangshan',
        Lijiang: 'Lijiang',
        Guilin: 'Guilin',
        Qingdao: 'Qingdao',
        Chongqing: 'Chongqing',
        'Chongqing (Dazu)': 'Chongqing (Dazu)',
        'Chengdu (Dujiangyan)': 'Chengdu (Dujiangyan)',
      },
      countdownFmt: '{d}d {h}h {m}m',
    },
    fee: {
      alipayTableUnverified: 'Unverified here — check Alipay checkout',
      splitOneBillFmt: '1 × ¥{amt} (¥0.00 app fee)',
      splitMultiBillFmt: '{count} bills ≤ ¥200 → est. ¥{save} app fee saved',
      alipaySimRuleFmt: '(≤ ¥{threshold} waived, else {rate}%)',
      tenpaySourceLabel: 'Tenpay official international card fee rule (Weixin Pay)',
      govSourceLabel: 'China gov.cn: Payment options for foreign visitors',
      budget: {
        heading: 'Multi-expense trip budget split simulator',
        desc: 'Estimate your total 3% Weixin Pay foreign-card fee exposure across dining, shopping, hotels and attraction bills over an entire trip.',
        itemCol: 'Expense category',
        amountCol: 'Amount per bill (¥)',
        countCol: 'Bills',
        addBtn: '+ Add expense',
        removeBtn: 'Remove',
        defaultRows: [
          { label: 'Street food & coffee', amount: 85, count: 14 },
          { label: 'Sit-down dinners', amount: 280, count: 6 },
          { label: 'Shopping & souvenirs', amount: 650, count: 3 },
          { label: 'Hotel / high-ticket bills', amount: 1200, count: 2 },
        ],
        totalSpendLabel: 'Total trip spend',
        unsplitFeeLabel: 'Est. Weixin 3% fee (unsplit)',
        splitSavingsLabel: 'Max fee avoided if ≤ ¥200',
        chargeableBillsFmt: '{chargeable} of {total} bills exceed ¥200',
        waivedTag: 'Waived',
      },
    },
    transit: {
      chipBadge: '35 corridors · 22 cities + HK',
      pickRailShort: 'High-speed rail',
      pickFlightShort: 'Flight',
      pickEitherShort: 'Either',
      cityNames: {
        shanghai: 'Shanghai',
        beijing: 'Beijing',
        xian: "Xi'an",
        hangzhou: 'Hangzhou',
        suzhou: 'Suzhou',
        nanjing: 'Nanjing',
        chengdu: 'Chengdu',
        chongqing: 'Chongqing',
        guangzhou: 'Guangzhou',
        shenzhen: 'Shenzhen',
        'hong-kong': 'Hong Kong (West Kowloon)',
        guilin: 'Guilin',
        xiamen: 'Xiamen',
        qingdao: 'Qingdao',
        kunming: 'Kunming',
        zhangjiajie: 'Zhangjiajie',
        jiuzhaigou: 'Jiuzhaigou',
        datong: 'Datong',
        pingyao: 'Pingyao',
        huangshan: 'Huangshan',
        wuhan: 'Wuhan',
        harbin: 'Harbin',
        yiwu: 'Yiwu',
      },
      reasons: {
        rail_beats_airport_buffers: 'Door-to-door rail times match or beat flights once outer-airport transfers and 90-min check-in buffers are counted.',
        rail_cabin_luggage_central: 'Central stations keep cabin luggage simple (20 kg / 130 cm HSR free carry-on) with fewer weather delays.',
        rail_short_dominant: 'High-speed rail cuts door-to-door travel sharply on this short-to-medium corridor.',
        rail_no_airport_overhead: 'Avoids airport security queues, remote terminals and baggage drop entirely.',
        rail_no_local_airport: 'Destination lacks a dedicated major commercial passenger airport, making direct rail the clear choice.',
        rail_metro_direct: 'Direct urban metro connections link the main high-speed stations straight into downtown districts.',
        rail_avoid_outer_airport: 'Skips long commutes to distant outer airports (such as Tianfu, Lukou, Xianyang or Daxing).',
        rail_hk_colocation: 'Both mainland China and Hong Kong immigration happen together at HK West Kowloon Station (co-location).',
        rail_scenic_direct: 'Frequent scenic rail departures deliver smoothly toward tourist hubs without airport transfer friction.',
        rail_avoid_far_airport: 'Destination airport sits far outside downtown, eroding any in-air time savings.',
        either_close_door_to_door: 'Fastest G-trains and flights overlap closely door-to-door — choose by hotel location and schedule.',
        flight_saves_mountain_time: 'Flying cuts ~2–3 hours door-to-door across mountainous terrain.',
        flight_saves_long_haul: 'Flying saves 2.5–6+ hours door-to-door on this long cross-country trunk corridor.',
        flight_best_short_itinerary: 'Ideal when maximizing sightseeing time on a tight multi-city itinerary.',
        rail_high_altitude_gateway: 'High-speed rail avoids frequent weather cancellations at high-altitude mountain airports.',
      },
      tradeoffs: {
        tradeoff_near_outer_airport: 'If staying beside an outer airport (e.g. Pudong, Daxing or Tianfu) with an ideal flight slot, flying can edge ahead.',
        tradeoff_rail_work_vs_airside: 'Pick rail for punctual city-center arrival and working onboard; pick flight if already connecting airside.',
        tradeoff_weekend_sellout: 'Popular weekend and holiday G-trains sell out fast — book promptly when 12306 opens 15 days ahead.',
        tradeoff_check_station_code: 'Verify your exact station (e.g. North/South/East/West) before booking hotels or calling a DiDi.',
        tradeoff_hk_no_checked_bag: 'Cross-border HK West Kowloon trains have NO checked baggage service and cap carry-on at 20 kg / 130 cm (RMB 20/kg overweight).',
        tradeoff_peak_spine_sellout: 'Peak holidays sell out quickly along China’s busy north–south rail spine.',
        tradeoff_outer_station_transfer: 'Confirm whether your train uses a suburban rail hub that needs an extra bus/taxi link to scenic gates.',
        tradeoff_flight_weather_vs_scenery: 'Watch mountain fog or summer storm delays; rail offers dependable timing and scenery if you have extra hours.',
        tradeoff_long_rail_vs_security: 'Daytime trains avoid liquid rules and airport queues if you prefer a relaxed ride over shorter air transit.',
        tradeoff_high_altitude_shuttle: 'Both rail station and mountain airport still require a ~1.5–2 h shuttle to the valley entrance — reserve transfers ahead.',
        tradeoff_seasonal_winter_delays: 'During winter ice-festival peak, trains sell out early and flights can face snow de-icing delays.',
        tradeoff_limited_direct_trains: 'Direct trains are less frequent than major trunk routes — check transfer options on 12306 if sold out.',
      },
      baggageNote: 'Mainland HSR free carry-on limit: 20 kg per adult (10 kg child), max 130 cm combined L+W+H.',
    },
    taxi: {
      chipBadge: '100 cities · Offline · Zero PII',
      citySearchHeading: 'Search 100 Chinese cities (hubs & landmarks)',
      citySearchDesc: 'Browse official Simplified Chinese names and street addresses synced from Go2China’s 100-city directory — 100% browser-local.',
      citySearchLabel: 'Search city or landmark (English or Chinese)',
      citySearchPlaceholder: 'Type Beijing, Chengdu, Guilin, PVG, 西湖…',
      citySelectLabel: 'Select city (100 cities)',
      placeSelectLabel: 'Official hub / landmark in selected city',
      usePlaceBtn: 'Load onto driver card',
      downloadPngBtn: 'Download PNG card (1080×1350)',
      pngHint: 'Saved offline directly in your browser (LTR Simplified Chinese, zero server upload).',
      extraPhraseLabels: {
        highway: 'Expressway / toll road is fine (I’ll pay tolls)',
        departures: 'Drop me at Departures level',
      },
      categoryTags: { h: 'Hub', a: 'Landmark', l: 'Hotel' },
    },
    taxRefund: {
      fxRateLabel: 'Custom exchange rate (1 RMB → your currency, optional)',
      fxRateHint: 'E.g. 0.14 for USD, 0.13 for EUR, 21 for JPY. Leave blank for RMB only.',
      homeCurrencyCodeLabel: 'Currency code',
      homeEstimateLabel: 'Est. net in your currency',
      purchaseDateLabel: 'Purchase date (for 28-day Instant Refund .ics countdown)',
      deadlineResultLabel: 'Departure deadline',
      exportDeadlineIcsBtn: 'Export departure deadline (.ics)',
      deadlineIcsNote: 'Sets an offline calendar reminder 2 days before your refund departure cutoff.',
      cashBorderWarnTitle: 'Cash refund & RMB 20,000 outbound carry cap',
      cashBorderWarnBody: 'Cash tax refunds cap at RMB 20,000, AND China Customs restricts carrying more than RMB 20,000 cash per traveler across the border. Choose bank card / Alipay payout if you also carry RMB cash.',
      counterCardHeading: 'Chinese store counter show-card (ask for tax-refund form)',
      counterCardDesc: 'Show this high-contrast Simplified Chinese card at the store cashier immediately after paying:',
      staSourceLabel: 'State Taxation Administration: Departure tax refund notices',
      govSourceLabel: 'China gov.cn: Guide for foreign visitors',
    },
    esim: {
      govSourceLabel: 'China gov.cn: Applying for a SIM with your passport & mobile data tips',
      lockedHideCheckoutNote: 'Web eSIM Starter Pack checkout is intentionally hidden for this device/lock state to prevent non-refundable purchases on incompatible phones.',
      daysShortSuffix: 'd',
      vsLabel: 'vs',
    },
    allergy: {
      cuisineHeading: 'Check hidden allergen traps by Chinese regional cuisine',
      cuisineDesc: 'Backed by Go2China’s verified regional cuisine allergen matrix — highlight common hidden oils, sauces, stocks and lard before ordering.',
      cuisineSelectLabel: 'Choose regional cuisine',
      cuisineColHeaders: ['Cuisine', 'Peanut / oil', 'Sesame', 'Soy / wheat', 'Shellfish / oyster', 'Lard / tallow'],
      riskLabels: {
        very_high: 'Very high',
        high: 'High',
        moderate: 'Moderate',
        low: 'Lower',
      },
      cuisineNames: {
        cantonese: 'Cantonese (Guangdong / HK)',
        sichuan: 'Sichuan & Chongqing',
        beijing: 'Beijing & Northern',
        'shanghainese-benbang': 'Shanghainese (Benbang)',
        hunan: 'Hunan (Xiang)',
        fujian: 'Fujian (Min)',
        chaoshan: 'Chaoshan (Teochew)',
        northwest: 'Northwest (Xi’an / Lanzhou)',
        yunnan: 'Yunnan (Dian)',
        shandong: 'Shandong (Lu)',
        anhui: 'Anhui (Hui)',
        dongbei: 'Northeastern (Dongbei)',
      },
      cuisineTrapTips: {
        cantonese: 'Traditional wok hei relies heavily on aromatic peanut oil; blanched greens are routinely glazed in oyster sauce (molluscs), and dim sum often mixes shrimp or lard.',
        sichuan: 'Chili oils and hotpot dipping bars frequently contain sesame, crushed peanuts, fermented wheat-based doubanjiang and beef tallow or pork bone broth.',
        beijing: 'Heavy use of sesame paste (often blended with peanut butter) in hotpot dips, cold noodles and snacks; Peking duck sweet bean paste contains wheat and soy.',
        'shanghainese-benbang': 'Rich red-braised glazes rely on wheat-containing soy sauce and Shaoxing wine; stir-fried greens and flaky pastries frequently use pork lard.',
        hunan: 'Heavy chili stir-fries frequently cook with lard and dark wheat-based soy sauce; fermented black beans (soy) appear widely.',
        fujian: 'Coastal broths and soups heavily feature dried shrimp, fish sauce, oyster sauce and peanut dipping sauces.',
        chaoshan: 'Signature shacha sauce contains dried shrimp, flatfish and peanuts; beef hotpot dipping bars rely on satay/peanut-sesame blends.',
        northwest: 'Halal-friendly Lanzhou/Xi’an spots avoid pork lard, but hand-pulled wheat noodles, sesame oil and mutton tallow are pervasive.',
        yunnan: 'Dai-style dishes use peanuts and fish/shrimp pastes; Dali & Lijiang specialties often include local goat/cow milk cheese (rushan).',
        shandong: 'Northern coastal braises use generous peanut oil, wheat soy sauce and oyster/seafood stocks.',
        anhui: 'Mountain greens are commonly braised with cured pork ham and lard; stinky mandarin fish and fermented tofu carry fish and soy hazards.',
        dongbei: 'Hearty stews rely heavily on wheat soy sauce, fermented bean paste and pork lard; watch sesame dips in cold salads.',
      },
    },
    sim: {
      appDrawerHeading: 'Pre-trip essential China app alternatives checklist',
      appDrawerDesc: 'Check off what you have installed before boarding — verified overseas-phone registration and foreign-card support (zero tracking).',
      progressFmt: '{done} / {total} installed',
      headers: ['Category', 'Overseas habit', 'China equivalent', 'Overseas phone?', 'Foreign card?'],
      rows: [
        { id: 'maps', category: 'Maps & transit', overseas: 'Google Maps', chinaApp: 'Amap (Gaode) EN / Apple Maps', overseasPhone: 'No account needed', foreignCard: 'N/A' },
        { id: 'pay', category: 'QR Payments', overseas: 'Apple Pay / Tap', chinaApp: 'Alipay & WeChat (Weixin Pay)', overseasPhone: 'Yes (verify pre-flight)', foreignCard: 'Yes (Visa/MC/JCB/Amex)' },
        { id: 'ride', category: 'Ride-hailing', overseas: 'Uber / Grab', chinaApp: 'DiDi (in Alipay mini-program)', overseasPhone: 'Yes (via Alipay)', foreignCard: 'Yes (via Alipay)' },
        { id: 'rail', category: 'High-speed rail', overseas: 'Eurail / Trainline', chinaApp: 'Railway 12306 (EN) / Trip.com', overseasPhone: 'Yes (email + passport)', foreignCard: 'Yes' },
        { id: 'translate', category: 'Menu & camera', overseas: 'Google Translate', chinaApp: 'WeChat Scan / Apple Translate (offline ZH)', overseasPhone: 'Yes', foreignCard: 'N/A' },
        { id: 'food', category: 'Food & delivery', overseas: 'Yelp / Uber Eats', chinaApp: 'Dianping / Meituan (or Alipay mini)', overseasPhone: 'Browse free; delivery often needs +86', foreignCard: 'Via Alipay/WeChat' },
      ],
    },
  },
  zh: {
    common: {
      faqHeading: '常见问题',
      enVerifiedLinkLabel: '英文核验版',
      enToolsLinkLabel: '英文工具页',
      checkedLabel: '核验日期',
      officialOnlyBadge: '官方独家渠道 · 零返佣（ADR-0018）',
      officialPrimaryBadge: '官方首选渠道',
      officialSourcesHeading: '官方来源',
      downloadIcsBtn: '导出 .ics 日历提醒',
      downloadPngBtn: '导出高清 PNG 卡片（1080×1350）',
    },
    visa: {
      metaMax: '最长停留',
      metaFrom: '生效日期',
      metaUntil: '有效期至',
      metaChecked: '核验日期',
      daysUnit: '天',
      otherPassportLabel: '其他护照',
      officialFallbackLabels: {
        'https://en.nia.gov.cn/': '国家移民管理局（NIA）英文官网',
        'https://www.nia.gov.cn/': '国家移民管理局（NIA）官网',
        'https://www.mfa.gov.cn/': '中国外交部官网（MFA）',
        'https://cs.mfa.gov.cn/': '中国领事服务网',
      },
      arrivalCardSourceLabel: '国家移民管理局官方免费网上入境卡填报入口',
      summaryRows: {
        unilateralName: '单方面免签（延期至 2028）',
        unilateralCount: '{total} 国（{base} 国 + 英国/加拿大）',
        unilateralMax: '30 天',
        unilateralUntil: '2028-12-31',
        unilateralCond: '普通护照；旅游、经商、探亲、交流访问、过境',
        bruneiName: '单方面免签（文莱）',
        bruneiCount: '{count} 国',
        bruneiMax: '30 天',
        bruneiUntil: '未公布截止日',
        bruneiCond: '出行前核对国家移民管理局最新公告',
        transitName: '240 小时过境免签',
        transitCount: '{count} 国',
        transitMax: '10 天（240 小时）',
        transitUntil: '未公布截止日',
        transitCond: '24 省 65 个对外开放口岸 + 联程前往第三国（地区）确定客票',
      },
      routeValidator: {
        heading: '65 个口岸与 24 省跨省路线校验器（A → 中国内地 → B）',
        desc: '一站核验第三国/地区航线方向、65 个官方适用口岸（含 2025-11-05 新增广东 5 口岸）及 18 个全域开放省 + 6 个市级限区省的停留边界。',
        originLabel: '进入中国内地前的直接出发地（A）',
        destLabel: '离开中国内地后的直接目的地（B）',
        entryPortLabel: '入境口岸（65 个官方适用口岸）',
        exitPortLabel: '出境口岸（65 个官方适用口岸）',
        stopoverLabel: '途经停留城市 / 热门景区边界校验',
        entryDateLabel: '入境中国内地日期（选填，用于导出 240h 离境提醒）',
        validateBtn: '校验 240h 路线与限区',
        exportIcsBtn: '导出 240h 离境红线提醒（.ics）',
        icsHint: '240 小时从入境次日 00:00（北京时间 UTC+8）起算。',
        non240hOptGroupLabel: '常见非 240h 适用口岸（不可凭 240h 免签入境）',
        non240hPortNames: {
          'non-240h-luohu': '深圳罗湖口岸（不在 240h 入境名单）',
          'non-240h-futian': '深圳福田口岸（不在 240h 入境名单）',
          'non-240h-shenzhenbay': '深圳湾口岸（不在 240h 入境名单）',
          'non-240h-huanggang': '深圳皇岗口岸（不在 240h 入境名单）',
          'non-240h-gongbei': '珠海拱北口岸（不在 240h 入境名单）',
          'non-240h-qingmao': '珠海青茂口岸（不支持外籍护照通行）',
          'non-240h-mohan-hwy': '磨憨公路口岸（请改乘中老铁路经磨憨铁路口岸）',
        },
        regionLabels: {
          US: '美国',
          GB: '英国',
          CA: '加拿大',
          EU: '欧洲 / 申根区',
          JP: '日本',
          KR: '韩国',
          SG: '新加坡',
          AU: '澳大利亚 / 新西兰',
          HK: '中国香港（计独立第三地区）',
          MO: '中国澳门（计独立第三地区）',
          TW: '中国台湾（计独立第三地区）',
          TH: '泰国 / 东南亚',
        },
        stopoverNoneOption: '仅在入出境口岸所在省内活动',
        stopoverOkGroup: '允许停留区域（18 全域省及 6 限区省名单内城市）',
        stopoverTrapGroup: '限区省外高频越界雷区（240h 严禁前往！）',
        stopoverExcludedGroup: '7 个未开放省区（不在 24 省 240h 政策内）',
        clockStartLabel: '240h 起算时刻（北京时间）',
        deadlineLabel: '最晚合法离境日（北京时间）',
        hkThirdRegionNote: '中国香港、澳门、台湾在 240h 过境规则中均计为独立的第三地区。',
        crossProvinceNote: '支持在 24 省允许区域内跨省域旅行与异地口岸入出境。',
        verdicts: {
          ok: {
            badge: '路线符合 240h 规则',
            title: 'A → 中国内地 → B 方向、口岸与停留区域均在官方允许范围内',
            body: '直接出发地与目的地不同，入出境口岸均在 65 个适用口岸清单内，且核验途经地未越界。登机/入境时务必随身携带已定妥日期和座位的联程客票凭证。',
          },
          blocked_roundtrip_same_region: {
            badge: '拦截 · A → CN → A 往返陷阱',
            title: '直接出发地与目的地相同（A → 中国内地 → A）不符合 240h 过境免签',
            body: '包括「美国→香港→上海→香港→美国」在内，只要紧邻中国内地的进出地区同为香港或同一国家，航司值机即会拒载。请将 A 或 B 改为不同第三国/地区（港澳台可互为第三地区）。',
          },
          blocked_entry_port_ineligible: {
            badge: '拦截 · 非 65 口岸名单',
            title: '所选入境口岸不支持 240 小时过境免签入境',
            body: '深圳罗湖/福田/深圳湾/皇岗、珠海拱北/青茂及磨憨公路口岸均不在 240h 入境口岸之列。请改经西九龙高铁、横琴、港珠澳大桥、琶洲港、蛇口港或名单内国际机场入境。',
          },
          blocked_exit_port_ineligible: {
            badge: '拦截 · 请核对出境口岸',
            title: '所选出境口岸未命中 65 个官方适用口岸清单',
            body: '请改选 65 个官方适用口岸之一，或致电国家移民管理局 12367 核实最新离境规定。',
          },
          blocked_stopover_outside_restricted: {
            badge: '越界告警 · 超出 6 省市级限区',
            title: '所选目的地超出该省 240h 过境免签指定城市名单',
            body: '6 个限区省仅限指定地市：山西限太原/大同（不含平遥）、黑龙江限哈尔滨（不含雪乡）、江西限南昌/景德镇、四川限成都等 11 市（不含九寨沟/阿坝/甘孜）、云南限昆明/大理/丽江等 9 市州（不含香格里拉/迪庆）、广西限 12 市（不含德天瀑布/崇左）。请提前办签证或确认符合 30 天单方面免签。',
          },
          blocked_stopover_excluded_province: {
            badge: '越界告警 · 非 24 省开放区',
            title: '所选目的地属于未纳入 24 省过境免签的 7 个省区',
            body: '内蒙古、吉林、甘肃、青海、宁夏、新疆、西藏均不在 240h 过境免签允许范围内，须提前办理签证或符合 30 天单方面/互免条件（进藏另须按规定办理入藏函）。',
          },
        },
        portsTableHeading: '全部 24 省（区、市）与 65 个官方 240 小时过境口岸总表（NIA S1）',
        portsTableHeaders: ['省 / 自治区 / 直辖市', '允许停留区域', '官方 240h 适用口岸（共 65 个）', '口岸数'],
        scopeProvinceWide: '全省/全市全域',
        scopeCityRestricted: '仅限指定城市',
        excludedProvincesHeading: '未纳入 240h 过境免签的 7 个省区',
        excludedProvincesNote: '内蒙古、吉林、甘肃（敦煌）、青海、宁夏、新疆、西藏——须办签证或符合 30 天免签条件。',
      },
    },
    ticket: {
      cityFilterLabel: '按城市筛选',
      allCitiesOption: '全部城市（49 处场馆）',
      searchPlaceholder: '搜索场馆名或城市（如 故宫、三星堆、九寨沟）…',
      showingCountTemplate: '当前显示 {shown} / {total} 处已核验场馆',
      commercialPolicyHeader: '渠道政策',
      officialOnlyShort: '官方独家（零返佣）',
      officialPrimaryShort: '官方优先',
      emptyLimitsNote: '官方规则未单列额外限购条数，请以预约页面实时提示为准。',
      emptyNotesNote: '请直接在上方官方预约渠道确认最新开放时间与公告。',
      cityNames: {
        Beijing: '北京',
        "Xi'an": '西安',
        Chengdu: '成都',
        Shanghai: '上海',
        Suzhou: '苏州',
        'Deyang (Guanghan / near Chengdu)': '德阳（广汉/成都周边）',
        Nanjing: '南京',
        Xiamen: '厦门',
        Hangzhou: '杭州',
        Wuhan: '武汉',
        Zhangjiajie: '张家界',
        Changsha: '长沙',
        'Jiuzhaigou (Aba, Sichuan)': '九寨沟（阿坝州）',
        Dunhuang: '敦煌',
        Lhasa: '拉萨',
        Harbin: '哈尔滨',
        Guangzhou: '广州',
        Zhengzhou: '郑州',
        Huangshan: '黄山',
        Lijiang: '丽江',
        Guilin: '桂林',
        Qingdao: '青岛',
        Chongqing: '重庆',
        'Chongqing (Dazu)': '重庆（大足区）',
        'Chengdu (Dujiangyan)': '成都（都江堰市）',
      },
      countdownFmt: '{d} 天 {h} 小时 {m} 分',
    },
    fee: {
      alipayTableUnverified: '本库未核验实时费率，请以支付宝收银台为准',
      splitOneBillFmt: '1 笔 ¥{amt}（¥0.00 平台手续费）',
      splitMultiBillFmt: '拆分为 {count} 笔 ≤ ¥200 → 约省 ¥{save} 平台手续费',
      alipaySimRuleFmt: '（≤ ¥{threshold} 免收，超出收 {rate}%）',
      tenpaySourceLabel: '财付通官方：微信支付外卡国际卡手续费说明',
      govSourceLabel: '中国政府网：外籍来华人员移动支付指南',
      budget: {
        heading: '多笔行程预算拆单模拟器',
        desc: '按整趟行程的餐饮、购物、酒店多笔账单，汇总测算微信支付 3% 外卡手续费敞口与合法拆单可省金额。',
        itemCol: '消费场景',
        amountCol: '单笔金额（¥）',
        countCol: '笔数',
        addBtn: '+ 新增消费项',
        removeBtn: '删除',
        defaultRows: [
          { label: '小吃咖啡与日用', amount: 85, count: 14 },
          { label: '正餐聚餐', amount: 280, count: 6 },
          { label: '购物与伴手礼', amount: 650, count: 3 },
          { label: '酒店 / 大额门票', amount: 1200, count: 2 },
        ],
        totalSpendLabel: '整趟预估总消费',
        unsplitFeeLabel: '未拆单微信 3% 手续费',
        splitSavingsLabel: '单笔 ≤ ¥200 最多可省',
        chargeableBillsFmt: '共 {total} 笔中有 {chargeable} 笔超过 ¥200',
        waivedTag: '免手续费',
      },
    },
    transit: {
      chipBadge: '35 条走廊 · 22 城 + 香港',
      pickRailShort: '高铁优先',
      pickFlightShort: '航班优先',
      pickEitherShort: '两者相近',
      cityNames: {
        shanghai: '上海',
        beijing: '北京',
        xian: '西安',
        hangzhou: '杭州',
        suzhou: '苏州',
        nanjing: '南京',
        chengdu: '成都',
        chongqing: '重庆',
        guangzhou: '广州',
        shenzhen: '深圳',
        'hong-kong': '香港（西九龙）',
        guilin: '桂林',
        xiamen: '厦门',
        qingdao: '青岛',
        kunming: '昆明',
        zhangjiajie: '张家界',
        jiuzhaigou: '九寨沟',
        datong: '大同',
        pingyao: '平遥',
        huangshan: '黄山',
        wuhan: '武汉',
        harbin: '哈尔滨',
        yiwu: '义乌',
      },
      reasons: {
        rail_beats_airport_buffers: '计入郊区机场接驳与 90 分钟值机安检后，高铁门到门总耗时持平甚至更快。',
        rail_cabin_luggage_central: '高铁站多近市区且随身免费行李限额 20kg / 130cm，受天气延误影响更小。',
        rail_short_dominant: '中短途主干走廊，高铁门到门耗时优势显著。',
        rail_no_airport_overhead: '彻底省去提前候机、托运排队与远郊机场往返时间。',
        rail_no_local_airport: '目的地无大型直飞民用机场，高铁直达是最省心方案。',
        rail_metro_direct: '高铁站直连城市地铁网，出站即可无缝进城。',
        rail_avoid_outer_airport: '有效避开天府、禄口、咸阳、大兴等远郊机场的漫长进城路程。',
        rail_hk_colocation: '香港西九龙站实行「一地两检」，一次完成内地与香港两地通关。',
        rail_scenic_direct: '班次密集且直抵热门景区门户车站，沿途风景稳定省心。',
        rail_avoid_far_airport: '目的地机场远离市区，航程省下的时间容易被地面交通抵消。',
        either_close_door_to_door: '最快标杆高铁与航班门到门时间非常接近，按酒店方位与出发时段挑选即可。',
        flight_saves_mountain_time: '跨越山地长距走廊，直飞门到门通常可节省约 2–3 小时。',
        flight_saves_long_haul: '跨省超长距主干线，直飞门到门可节省 2.5–6 小时以上。',
        flight_best_short_itinerary: '行程紧凑、多城连游时，直飞更能保留白天游览时间。',
        rail_high_altitude_gateway: '高铁直抵黄龙九寨站，避开高海拔支线机场易受天气影响的延误/取消风险。',
      },
      tradeoffs: {
        tradeoff_near_outer_airport: '若酒店就在浦东/大兴/天府等机场旁且航班时刻理想，直飞可略快。',
        tradeoff_rail_work_vs_airside: '看重准点与车上办公选高铁；已在机场同场中转选航班更顺。',
        tradeoff_weekend_sellout: '周末与节假日热门车次售罄快，建议提前 15 天放票时在 12306 购票。',
        tradeoff_check_station_code: '同城多座火车站分布差异大，订酒店与叫网约车前务必核对具体站名。',
        tradeoff_hk_no_checked_bag: '香港西九龙跨境高铁不办理托运，随身行李严限 20kg / 130cm（超重 ¥20/kg）。',
        tradeoff_peak_spine_sellout: '京沪/沿海主干线节假日票源紧俏，务必提前锁定候补。',
        tradeoff_outer_station_transfer: '部分景区高铁站位于城郊，需预留接驳大巴或打车前往核心景区的时间。',
        tradeoff_flight_weather_vs_scenery: '航班易受山区雾气或雷雨影响；时间充裕且想看风景可选高铁。',
        tradeoff_long_rail_vs_security: '不愿受航空液体/托运限制且喜欢车厢宽松体验时，白天高铁也是稳妥备选。',
        tradeoff_high_altitude_shuttle: '黄龙九寨站与九黄机场到九寨沟沟口均需约 1.5–2 小时山地接驳，请提前预约大巴或包车。',
        tradeoff_seasonal_winter_delays: '冰雪季高峰高铁一票难求，航班亦可能遇除冰延误，请留足余量。',
        tradeoff_limited_direct_trains: '直达车次相对较少，若售罄可在 12306 查枢纽中转换乘方案。',
      },
      baggageNote: '中国内地高铁成人免费随身行李限额：20 千克（儿童 10 千克），长宽高之和不超过 130 厘米。',
    },
    taxi: {
      chipBadge: '100 城搜索 · 离线 · 零 PII',
      citySearchHeading: '搜索全国 100 城交通枢纽与地标',
      citySearchDesc: '直接从 Go2China 100 城已核验地点库一键带出简体中文地名与官方地址，100% 本地运行不上传。',
      citySearchLabel: '按中英文搜索城市或地标',
      citySearchPlaceholder: '输入 成都、桂林、PVG、西湖、Zhangjiajie…',
      citySelectLabel: '选择城市（全国 100 城）',
      placeSelectLabel: '该城市热门枢纽 / 地标',
      usePlaceBtn: '一键填入司机卡',
      downloadPngBtn: '导出高清 PNG 卡片（1080×1350）',
      pngHint: '100% 浏览器本地 Canvas 生成离线存图（强锁 LTR 中文大字，零上传）。',
      extraPhraseLabels: {
        highway: '可以走高速/快速路，过路费我付',
        departures: '请送我去出发层',
      },
      categoryTags: { h: '枢纽', a: '景点', l: '酒店' },
    },
    taxRefund: {
      fxRateLabel: '自定义本币汇率（1 元人民币兑换外币，选填）',
      fxRateHint: '如美元填 0.14、欧元填 0.13、日元填 21；留空则仅显示人民币。',
      homeCurrencyCodeLabel: '币种代码',
      homeEstimateLabel: '折合本币净到手约',
      purchaseDateLabel: '购物日期（用于「即买即退」28 天红线 .ics 提醒）',
      deadlineResultLabel: '最晚离境截止日',
      exportDeadlineIcsBtn: '导出离境截止提醒（.ics）',
      deadlineIcsNote: '自动在离境红线前 2 天生成本地日历提醒，避免信用卡预授权被追回。',
      cashBorderWarnTitle: '现金退税与 ¥20,000 随身现金出境红线提醒',
      cashBorderWarnBody: '离境退税现金上限为 ¥20,000，且中国海关规定旅客单次携运人民币现钞出境限额同样为 ¥20,000。若同时携带其他现金，建议改选银行卡或支付宝退税。',
      counterCardHeading: '门店柜台中文大字出示卡（请开退税单）',
      counterCardDesc: '在挂有「退税商店 TAX FREE」标识门店结账后，直接亮屏出示给收银员：',
      staSourceLabel: '国家税务总局：境外旅客购物离境退税政策公告',
      govSourceLabel: '中国政府网：外籍来华人员旅行指南',
    },
    esim: {
      govSourceLabel: '中国政府网：外籍旅客护照办理手机卡与移动通信指引',
      lockedHideCheckoutNote: '当前设备/锁网状态不适合直接购买 eSIM，网页端已自动隐藏 eSIM 结账按钮，防止误购无法退款。',
      daysShortSuffix: '天',
      vsLabel: '对比',
    },
    allergy: {
      cuisineHeading: '按中国地方菜系速查隐形过敏原与饮食雷区',
      cuisineDesc: '数据同步自 Go2China 已核验菜系过敏原矩阵，点餐前快速识别高发花生油、蚝油、香油、麦麸酱油与猪油风险。',
      cuisineSelectLabel: '选择中国地方菜系',
      cuisineColHeaders: ['菜系', '花生/花生油', '芝麻/香油', '大豆/小麦酱油', '贝类/蚝油', '猪油/牛油'],
      riskLabels: {
        very_high: '极高风险',
        high: '高风险',
        moderate: '中等风险',
        low: '相对较低',
      },
      cuisineNames: {
        cantonese: '粤菜（广东/港式）',
        sichuan: '川渝菜与火锅',
        beijing: '京菜与北方菜',
        'shanghainese-benbang': '上海本帮菜',
        hunan: '湘菜（湖南）',
        fujian: '闽菜（福建）',
        chaoshan: '潮汕菜',
        northwest: '西北菜（西安/兰州）',
        yunnan: '滇菜（云南）',
        shandong: '鲁菜（山东）',
        anhui: '徽菜（安徽）',
        dongbei: '东北菜',
      },
      cuisineTrapTips: {
        cantonese: '传统镬气高频使用花生油，白灼青菜普遍淋蚝油（贝类），广式点心常混虾仁或用猪油起酥。',
        sichuan: '红油与火锅蘸料常见芝麻、花生碎、含麦麸豆瓣酱，传统火锅锅底多用牛油或猪骨高汤。',
        beijing: '铜锅涮肉麻酱蘸料常混花生酱，炸酱面/烤鸭甜面酱含小麦与大豆，传统点心常含猪油坚果。',
        'shanghainese-benbang': '浓油赤酱高度依赖含小麦酱油与黄酒，炒青菜及酥皮点心常见猪油。',
        hunan: '爆炒小炒高频使用猪油与老抽生抽，豆豉菜肴含大豆成分。',
        fujian: '汤品与海鲜菜高频使用虾皮、鱼露、蚝油及花生蘸料。',
        chaoshan: '招牌沙茶酱含干虾、扁鱼与花生；牛肉火锅蘸料高度依赖沙茶花生芝麻酱。',
        northwest: '清真馆可规避猪肉猪油，但手拉面/泡馍小麦麸质、香油与牛羊油极为常见。',
        yunnan: '傣味常含花生碎与鱼露虾酱，大理丽江乳扇/烤奶酪含乳制品。',
        shandong: '传统爆炒与红烧重花生油、小麦酱油及海鲜蚝油提鲜。',
        anhui: '山珍青菜常用火腿与猪油焖制，臭鳜鱼与毛豆腐分别含鱼类与发酵大豆。',
        dongbei: '炖菜酱料多含小麦大豆酱，凉拌大拉皮常淋芝麻酱与香油。',
      },
    },
    sim: {
      appDrawerHeading: '行前必备中国 App 替代对照勾选清单',
      appDrawerDesc: '出发前对照勾选安装，清楚区分海外手机号注册与外卡绑卡支持度（100% 本地勾选不上传）。',
      progressFmt: '已装 {done} / {total}',
      headers: ['出行场景', '海外常用', '中国替代 App', '海外手机号注册？', '外卡支持？'],
      rows: [
        { id: 'maps', category: '地图导航', overseas: 'Google Maps', chinaApp: '高德地图英文版 / Apple 地图', overseasPhone: '无需注册即可导航', foreignCard: '不涉及' },
        { id: 'pay', category: '扫码支付', overseas: 'Apple Pay / 刷卡', chinaApp: '支付宝 & 微信支付', overseasPhone: '支持（强烈建议行前实名）', foreignCard: '支持（Visa/MC/JCB 等）' },
        { id: 'ride', category: '打车网约车', overseas: 'Uber / Grab', chinaApp: '滴滴（支付宝内置英文小程序）', overseasPhone: '支持（随支付宝免另注册）', foreignCard: '支持（支付宝直扣）' },
        { id: 'rail', category: '高铁购票', overseas: 'Eurail / Trainline', chinaApp: '铁路 12306 英文版 / Trip.com', overseasPhone: '支持（邮箱 + 护照核验）', foreignCard: '支持' },
        { id: 'translate', category: '菜单拍照翻译', overseas: 'Google Translate', chinaApp: '微信扫一扫翻译 / Apple 离线翻译', overseasPhone: '支持', foreignCard: '不涉及' },
        { id: 'food', category: '探店与外卖', overseas: 'Yelp / Uber Eats', chinaApp: '大众点评 / 美团（或支付宝小程序）', overseasPhone: '浏览免登录；外卖多需 +86', foreignCard: '支持支付宝/微信结算' },
      ],
    },
  },
  ja: {
    common: {
      faqHeading: 'よくある質問',
      enVerifiedLinkLabel: '英語の公式検証版を見る',
      enToolsLinkLabel: '英語ツール一覧',
      checkedLabel: '確認日',
      officialOnlyBadge: '公式専用窓口 · 手数料ゼロ（ADR-0018）',
      officialPrimaryBadge: '公式推奨窓口',
      officialSourcesHeading: '公式情報源',
      downloadIcsBtn: '.ics リマインダーを保存',
      downloadPngBtn: 'PNG カードを保存（1080×1350）',
    },
    visa: {
      metaMax: '最大滞在',
      metaFrom: '適用開始',
      metaUntil: '有効期限',
      metaChecked: '確認日',
      daysUnit: '日間',
      otherPassportLabel: 'その他のパスポート',
      officialFallbackLabels: {
        'https://en.nia.gov.cn/': '中国国家移民管理局（NIA）英語公式サイト',
        'https://www.nia.gov.cn/': '中国国家移民管理局（NIA）公式サイト',
        'https://www.mfa.gov.cn/': '中華人民共和国外交部（MFA）',
        'https://cs.mfa.gov.cn/': '中国領事サービス網',
      },
      arrivalCardSourceLabel: 'NIA 公式オンライン外国人入境カード（無料）',
      summaryRows: {
        unilateralName: '一方的ビザ免除（2028年まで延長）',
        unilateralCount: '{total}か国（{base}か国 + 英国・カナダ）',
        unilateralMax: '30日間',
        unilateralUntil: '2028-12-31',
        unilateralCond: '一般旅券；観光・商用・親族訪問・交流・通過',
        bruneiName: '一方的ビザ免除（ブルネイ）',
        bruneiCount: '{count}か国',
        bruneiMax: '30日間',
        bruneiUntil: '終了日未公表',
        bruneiCond: '渡航前に最新NIA通知を確認',
        transitName: '240時間トランジット免除',
        transitCount: '{count}か国',
        transitMax: '10日間（240時間）',
        transitUntil: '終了日未公表',
        transitCond: '24省65開放口岸＋第三国・地域行き確定チケット',
      },
      routeValidator: {
        heading: '65口岸＆24省 越境ルート検証ツール（A → 中国本土 → B）',
        desc: '第三国・地域ルート判定、65公式口岸（2025年11月5日追加の広東5口岸含む）、18全域省＋6都市限定省の滞在境界をまとめて検証します。',
        originLabel: '中国本土入国前の直前出発地（A）',
        destLabel: '中国本土出国後の直後目的地（B）',
        entryPortLabel: '入国口岸（公式65口岸）',
        exitPortLabel: '出国口岸（公式65口岸）',
        stopoverLabel: '経由都市・人気観光地の範囲チェック',
        entryDateLabel: '中国本土入国日（240h .ics 出力用・任意）',
        validateBtn: '240hルートを検証',
        exportIcsBtn: '240h出国期限 (.ics) を保存',
        icsHint: '240時間は入国翌日の北京時間 00:00（UTC+8）から起算します。',
        non240hOptGroupLabel: '240h非対象口岸（入国不可の例）',
        non240hPortNames: {
          'non-240h-luohu': '深セン羅湖口岸（240h対象外）',
          'non-240h-futian': '深セン福田口岸（240h対象外）',
          'non-240h-shenzhenbay': '深セン湾口岸（240h対象外）',
          'non-240h-huanggang': '深セン皇崗口岸（240h対象外）',
          'non-240h-gongbei': '珠海拱北口岸（240h対象外）',
          'non-240h-qingmao': '珠海青茂口岸（外国パスポート通行不可）',
          'non-240h-mohan-hwy': '磨憨道路口岸（磨憨鉄道口岸を利用）',
        },
        regionLabels: {
          US: 'アメリカ',
          GB: 'イギリス',
          CA: 'カナダ',
          EU: '欧州・シェンゲン圏',
          JP: '日本',
          KR: '韓国',
          SG: 'シンガポール',
          AU: '豪州・ニュージーランド',
          HK: '香港（独立した第三地域扱い）',
          MO: 'マカオ（独立した第三地域扱い）',
          TW: '台湾（独立した第三地域扱い）',
          TH: 'タイ・東南アジア',
        },
        stopoverNoneOption: '入出国口岸の省内のみ滞在',
        stopoverOkGroup: '許可区域（18全域省および限定6省の許可都市）',
        stopoverTrapGroup: '都市限定省の範囲外（240hでは立入不可！）',
        stopoverExcludedGroup: '対象外7省区（24省リストに含まれません）',
        clockStartLabel: '240h起算（北京時間）',
        deadlineLabel: '最終出国期限（北京時間）',
        hkThirdRegionNote: '香港・マカオ・台湾はそれぞれ中国本土トランジットにおける独立した第三地域として扱われます。',
        crossProvinceNote: '24省の許可区域内であれば省をまたぐ移動と異口岸入出国が認められます。',
        verdicts: {
          ok: {
            badge: '240hルート適合',
            title: 'A → 中国本土 → B の方向・口岸・滞在区域が公式65口岸規定に適合',
            body: '直前出発地と直後目的地が異なり、入出国口岸ともに65対象口岸内です。日付・座席確定済みの乗継チケット控えを必ず印刷して携行してください。',
          },
          blocked_roundtrip_same_region: {
            badge: '対象外 · A → CN → A 往復NG',
            title: '直前出発地と直後目的地が同一（A → 中国本土 → A）のため対象外',
            body: '米国→香港→上海→香港→米国のように本土前後が同じ地域（香港等）の場合、搭乗拒否されます。AかBを別の国・地域へ変更してください。',
          },
          blocked_entry_port_ineligible: {
            badge: '対象外 · 非65口岸',
            title: '選択した入国口岸は240時間トランジット免除に非対応です',
            body: '羅湖・福田・深セン湾・皇崗・拱北・青茂や磨憨道路口岸は対象外です。西九龍高速鉄道・横琴・港珠澳大橋・琶洲港・蛇口港または対象空港をご利用ください。',
          },
          blocked_exit_port_ineligible: {
            badge: '対象外 · 出国口岸要確認',
            title: '出国口岸が65対象口岸リストに一致しません',
            body: '65対象口岸から選ぶか、NIA 12367で最新ルールをご確認ください。',
          },
          blocked_stopover_outside_restricted: {
            badge: '区域外警告 · 都市限定省',
            title: '選択した目的地は都市限定6省の許可市外です',
            body: '山西（太原・大同のみ／平遥不可）、黒竜江（ハルビンのみ／雪郷不可）、江西（南昌・景徳鎮のみ）、四川（11市のみ／九寨溝・アバ不可）、雲南（9市州のみ／シャングリラ不可）、広西（12市のみ／徳天瀑布不可）。事前ビザまたは30日一方的免除が必要です。',
          },
          blocked_stopover_excluded_province: {
            badge: '区域外警告 · 対象外7省区',
            title: '選択した地域は24省リスト外の7省区に該当します',
            body: '内モンゴル・吉林・甘粛（敦煌）・青海・寧夏・新疆・チベットは240h対象外です。事前ビザまたは30日免除条件を確認してください（チベットは別途入蔵許可が必要）。',
          },
        },
        portsTableHeading: '全24省（区・市）および公式65口岸一覧（NIA S1）',
        portsTableHeaders: ['省・直轄市・自治区', '滞在許可範囲', '公式240h対象口岸（計65）', '口岸数'],
        scopeProvinceWide: '全省・全市全域',
        scopeCityRestricted: '指定都市のみ',
        excludedProvincesHeading: '240時間トランジット対象外の7省区',
        excludedProvincesNote: '内モンゴル・吉林・甘粛（敦煌）・青海・寧夏・新疆・チベット — 事前ビザまたは30日免除が必要です。',
      },
    },
    ticket: {
      cityFilterLabel: '都市で絞り込む',
      allCitiesOption: 'すべての都市（49施設）',
      searchPlaceholder: '施設名または都市名を検索…',
      showingCountTemplate: '表示中：{shown} / {total} 施設',
      commercialPolicyHeader: '予約チャネル方針',
      officialOnlyShort: '公式専用（手数料0%）',
      officialPrimaryShort: '公式優先',
      emptyLimitsNote: '公式ルールブックに追加の購入枚数制限は明記されていません。公式窓口をご確認ください。',
      emptyNotesNote: '最新の開館時間と案内は公式窓口で直接ご確認ください。',
      cityNames: {
        Beijing: '北京',
        "Xi'an": '西安',
        Chengdu: '成都',
        Shanghai: '上海',
        Suzhou: '蘇州',
        'Deyang (Guanghan / near Chengdu)': '徳陽（成都近郊・広漢）',
        Nanjing: '南京',
        Xiamen: 'アモイ（厦門）',
        Hangzhou: '杭州',
        Wuhan: '武漢',
        Zhangjiajie: '張家界',
        Changsha: '長沙',
        'Jiuzhaigou (Aba, Sichuan)': '九寨溝（四川アバ）',
        Dunhuang: '敦煌',
        Lhasa: 'ラサ',
        Harbin: 'ハルビン',
        Guangzhou: '広州',
        Zhengzhou: '鄭州',
        Huangshan: '黄山',
        Lijiang: '麗江',
        Guilin: '桂林',
        Qingdao: '青島',
        Chongqing: '重慶',
        'Chongqing (Dazu)': '重慶（大足）',
        'Chengdu (Dujiangyan)': '成都（都江堰）',
      },
      countdownFmt: '{d}日 {h}時間 {m}分',
    },
    fee: {
      alipayTableUnverified: '本データ未検証 — Alipay決済画面で確認',
      splitOneBillFmt: '1回 ¥{amt}（アプリ手数料 ¥0.00）',
      splitMultiBillFmt: '200元以下 × {count}回に分割 → 手数料差額目安 ¥{save}',
      alipaySimRuleFmt: '（¥{threshold}以下免除、超は {rate}%）',
      tenpaySourceLabel: 'Tenpay公式：Weixin Pay 海外カード手数料規定',
      govSourceLabel: '中国政府網：外国人旅行者向け決済ガイド',
      budget: {
        heading: '旅行全体の複数会計・分割シミュレーター',
        desc: '食事・買い物・ホテルなど旅行中の複数決済をまとめて入力し、Weixin Pay 3%手数料の総額と200元以下決済での節約目安を試算します。',
        itemCol: '支出カテゴリ',
        amountCol: '1回あたり金額（¥）',
        countCol: '回数',
        addBtn: '+ 項目を追加',
        removeBtn: '削除',
        defaultRows: [
          { label: '軽食・カフェ', amount: 85, count: 14 },
          { label: 'レストラン食事', amount: 280, count: 6 },
          { label: '買い物・お土産', amount: 650, count: 3 },
          { label: 'ホテル・高額決済', amount: 1200, count: 2 },
        ],
        totalSpendLabel: '旅行合計支出',
        unsplitFeeLabel: '未分割時 Weixin 3%手数料',
        splitSavingsLabel: '200元以下時の最大差額',
        chargeableBillsFmt: '全{total}回中 {chargeable}回が200元超',
        waivedTag: '免除',
      },
    },
    transit: {
      chipBadge: '35区間 · 22都市＋香港',
      pickRailShort: '高速鉄道',
      pickFlightShort: '飛行機',
      pickEitherShort: 'どちらも近い',
      cityNames: {
        shanghai: '上海',
        beijing: '北京',
        xian: '西安',
        hangzhou: '杭州',
        suzhou: '蘇州',
        nanjing: '南京',
        chengdu: '成都',
        chongqing: '重慶',
        guangzhou: '広州',
        shenzhen: '深セン',
        'hong-kong': '香港（西九龍）',
        guilin: '桂林',
        xiamen: 'アモイ',
        qingdao: '青島',
        kunming: '昆明',
        zhangjiajie: '張家界',
        jiuzhaigou: '九寨溝',
        datong: '大同',
        pingyao: '平遥',
        huangshan: '黄山',
        wuhan: '武漢',
        harbin: 'ハルビン',
        yiwu: '義烏',
      },
      reasons: {
        rail_beats_airport_buffers: '空港までの移動と90分前チェックインを含めると、高速鉄道のドアツードア時間が同等以上です。',
        rail_cabin_luggage_central: '市街地に近い駅発着で、20kg/130cmの無料手荷物規定も扱いやすく遅延リスクが低めです。',
        rail_short_dominant: '短中距離の主要区間では高速鉄道が圧倒的に速く快適です。',
        rail_no_airport_overhead: '空港保安検査の行列や郊外ターミナル移動を完全に省けます。',
        rail_no_local_airport: '目的地に大型民間空港がないため、直通高速鉄道が最も実用的です。',
        rail_metro_direct: '主要高速鉄道駅から地下鉄で中心部へ直結しています。',
        rail_avoid_outer_airport: '天府・禄口・咸陽・大興などの遠郊空港アクセス時間を省けます。',
        rail_hk_colocation: '香港西九龍駅の一地両検で、本土と香港の出入境手続きを一度に完了できます。',
        rail_scenic_direct: '本数が多く観光地ゲート駅までスムーズに到着できます。',
        rail_avoid_far_airport: '郊外空港が中心部から遠く、フライト時間の短さが相殺されます。',
        either_close_door_to_door: '最速G列車と飛行機のドアツードア時間は近接しているため、ホテル立地で選ぶのが最適です。',
        flight_saves_mountain_time: '山岳地帯を越える長距離区間では、飛行機が2〜3時間ほど短縮します。',
        flight_saves_long_haul: '長距離幹線では直行便がドアツードアで2.5〜6時間以上速くなります。',
        flight_best_short_itinerary: '限られた日数の周遊旅行で観光時間を確保するのに向いています。',
        rail_high_altitude_gateway: '高地空港の天候欠航リスクを避け、黄龍九寨駅へ安定してアクセスできます。',
      },
      tradeoffs: {
        tradeoff_near_outer_airport: '浦東・大興・天府など空港至近のホテル滞在時は、好都合な便なら飛行機がやや速くなります。',
        tradeoff_rail_work_vs_airside: '定時性と車内作業重視なら鉄道、空港内乗り継ぎがある場合は飛行機が便利です。',
        tradeoff_weekend_sellout: '週末・連休の人気便は早期完売するため、12306の15日前発売時に手配してください。',
        tradeoff_check_station_code: '同一都市に複数の高速鉄道駅があるため、ホテルや配車前に駅名を必ず確認してください。',
        tradeoff_hk_no_checked_bag: '香港西九龍の越境列車は預け荷物不可で、持込は20kg/130cm厳守（超過20元/kg）です。',
        tradeoff_peak_spine_sellout: '大型連休中は主要幹線がすぐ満席になります。',
        tradeoff_outer_station_transfer: '郊外駅発着の場合は観光エリアまでのバス・タクシー乗換時間を見込んでください。',
        tradeoff_flight_weather_vs_scenery: '山間部の霧や雷雨による航空遅延に注意。時間に余裕があれば鉄道が安定します。',
        tradeoff_long_rail_vs_security: '液体制限や空港検査を避けたい場合は、所要時間が長くても昼間の鉄道が安心です。',
        tradeoff_high_altitude_shuttle: '黄龍九寨駅・空港とも九寨溝入口まで約1.5〜2時間の山道シャトルが必要です。',
        tradeoff_seasonal_winter_delays: '冬の氷雪祭シーズンは鉄道が早期満席、飛行機は除氷遅延の可能性があります。',
        tradeoff_limited_direct_trains: '直通本数が限られるため、満席時は12306で主要ハブ乗換も検索してください。',
      },
      baggageNote: '中国本土の高速鉄道無料持込手荷物上限：大人20kg（子供10kg）、3辺合計130cm以内。',
    },
    taxi: {
      chipBadge: '100都市検索 · オフライン · 個人情報ゼロ',
      citySearchHeading: '中国100都市の交通ハブ・名所を検索',
      citySearchDesc: 'Go2Chinaの100都市検証済みデータから簡体字中国語名と公式住所をワンクリック入力（サーバー送信なし）。',
      citySearchLabel: '都市名またはランドマークを検索（英語・中国語）',
      citySearchPlaceholder: '例：Chengdu、Guilin、PVG、西湖…',
      citySelectLabel: '都市を選択（100都市）',
      placeSelectLabel: '選択都市の公式ハブ・名所',
      usePlaceBtn: 'ドライバーカードに反映',
      downloadPngBtn: 'PNG カードを保存（1080×1350）',
      pngHint: 'ブラウザ内のローカル Canvas でオフライン保存（簡体字 LTR 固定・外部送信ゼロ）。',
      extraPhraseLabels: {
        highway: '高速道路を使ってOK（通行料は払います）',
        departures: '出発階（Departures）へお願いします',
      },
      categoryTags: { h: 'ハブ', a: '名所', l: 'ホテル' },
    },
    taxRefund: {
      fxRateLabel: '任意の為替レート（1人民元 → 自国通貨・任意）',
      fxRateHint: '例：日本円なら 21、米ドルなら 0.14。空欄なら人民元のみ表示。',
      homeCurrencyCodeLabel: '通貨コード',
      homeEstimateLabel: '自国通貨での受取目安',
      purchaseDateLabel: '購入日（即買即退28日期限 .ics 用）',
      deadlineResultLabel: '出国期限日',
      exportDeadlineIcsBtn: '出国期限リマインダー (.ics)',
      deadlineIcsNote: '期限2日前にローカルのカレンダー通知を設定し、カード事前承認の請求を防止します。',
      cashBorderWarnTitle: '現金還付＆20,000元現金持出上限の注意',
      cashBorderWarnBody: '現金還付上限は20,000元ですが、中国税関の人民元現金持出上限も1人20,000元です。他に現金を持つ場合はカードまたはAlipay受取を推奨します。',
      counterCardHeading: '店舗レジ提示用 中国語大文字カード（退税申請書）',
      counterCardDesc: 'TAX FREE対象店で会計直後にレジスタッフへ画面をそのまま見せてください：',
      staSourceLabel: '中国国家税務総局：離境退税公式公告',
      govSourceLabel: '中国政府網：外国人旅行者ガイド',
    },
    esim: {
      govSourceLabel: '中国政府網：パスポートでのSIM購入・モバイル通信案内',
      lockedHideCheckoutNote: '非対応端末での誤購入を防ぐため、この端末・ロック判定では Web eSIM 購入ボタンを自動的に非表示にしています。',
      daysShortSuffix: '日',
      vsLabel: '対',
    },
    allergy: {
      cuisineHeading: '中国地方料理別の隠れアレルゲン・リスク確認',
      cuisineDesc: 'Go2Chinaの検証済み地方料理マトリクスに基づき、ピーナッツ油・オイスターソース・ごま油・醤油（小麦）・ラードの傾向を事前確認できます。',
      cuisineSelectLabel: '地方料理を選択',
      cuisineColHeaders: ['料理系統', 'ピーナッツ油', 'ごま・香油', '大豆・小麦醤油', '貝類・蚝油', 'ラード・牛脂'],
      riskLabels: { very_high: '極めて高', high: '高', moderate: '中', low: '低め' },
      cuisineNames: {
        cantonese: '広東料理（広州・香港）',
        sichuan: '四川・重慶料理＆火鍋',
        beijing: '北京・北方料理',
        'shanghainese-benbang': '上海料理（本帮菜）',
        hunan: '湖南料理（湘菜）',
        fujian: '福建料理（閩菜）',
        chaoshan: '潮汕料理',
        northwest: '西北料理（西安・蘭州）',
        yunnan: '雲南料理（滇菜）',
        shandong: '山東料理（魯菜）',
        anhui: '安徽料理（徽菜）',
        dongbei: '東北料理',
      },
      cuisineTrapTips: {
        cantonese: '伝統的な炒め物にピーナッツ油を多用。青菜炒めにはオイスターソース（貝類）、点心にはエビやラードが頻繁に使われます。',
        sichuan: 'ラー油や火鍋ダレにピーナッツ・ごま・豆板醤（小麦）、鍋底に牛脂や豚骨スープが使われます。',
        beijing: 'しゃぶしゃぶのゴマダレにピーナッツペーストを混ぜることが多く、甜麺醤は小麦・大豆を含みます。',
        'shanghainese-benbang': '醤油（小麦含む）と紹興酒の煮込みが多く、青菜やパイ菓子にラードが使われがちです。',
        hunan: '強火炒めにラードと醤油を多用し、豆豉（大豆発酵調味料）も頻出します。',
        fujian: 'スープ類に干しエビ・魚醤・オイスターソース、タレにピーナッツがよく使われます。',
        chaoshan: '名物の沙茶醤に干しエビ・カレイ・ピーナッツが含まれます。',
        northwest: 'ハラール店は豚肉を避けますが、小麦麺・ごま油・羊脂の使用が非常に多いです。',
        yunnan: 'タイ族系料理にピーナッツや魚醤、大理・麗江名物に乳製品（乳扇チーズ）が使われます。',
        shandong: 'ピーナッツ油・小麦醤油・海鮮系だしを多用する傾向があります。',
        anhui: '山菜炒めに中華ハムやラード、臭鱖魚・毛豆腐に魚介・大豆リスクがあります。',
        dongbei: '煮込み料理に小麦醤油・味噌・ラードが多く、冷菜にごまダレが多用されます。',
      },
    },
    sim: {
      appDrawerHeading: '渡航前・中国必須アプリ代替チェックリスト',
      appDrawerDesc: '搭乗前にインストール済みアプリをチェック（海外電話番号・海外カード対応可否を整理、外部送信ゼロ）。',
      progressFmt: '{done} / {total} 準備完了',
      headers: ['用途', '普段のアプリ', '中国での代替アプリ', '海外電話番号で登録？', '海外カード？'],
      rows: [
        { id: 'maps', category: '地図・乗換', overseas: 'Google Maps', chinaApp: '高徳地図（英語対応）/ Apple Maps', overseasPhone: '登録不要で利用可', foreignCard: '不要' },
        { id: 'pay', category: 'QR決済', overseas: 'Apple Pay / タッチ', chinaApp: 'Alipay & WeChat（Weixin Pay）', overseasPhone: '可（出発前認証必須）', foreignCard: '可（Visa/MC/JCB等）' },
        { id: 'ride', category: '配車', overseas: 'Uber / GO', chinaApp: 'DiDi（Alipay 内英語ミニアプリ）', overseasPhone: '可（Alipay連携）', foreignCard: '可（Alipay経由）' },
        { id: 'rail', category: '高速鉄道', overseas: 'えきねっと等', chinaApp: 'Railway 12306（英語版）/ Trip.com', overseasPhone: '可（メール＋パスポート）', foreignCard: '可' },
        { id: 'translate', category: 'メニュー翻訳', overseas: 'Google 翻訳', chinaApp: 'WeChat スキャン / Apple オフライン翻訳', overseasPhone: '可', foreignCard: '不要' },
        { id: 'food', category: 'グルメ・デリバリー', overseas: '食べログ / Uber Eats', chinaApp: '大衆点評 / 美団（Alipayミニ等）', overseasPhone: '閲覧は不要・配達は+86要が多い', foreignCard: 'Alipay/WeChat経由' },
      ],
    },
  },
  ko: {
    common: {
      faqHeading: '자주 묻는 질문',
      enVerifiedLinkLabel: '영어 공식 검증판 보기',
      enToolsLinkLabel: '영어 도구 허브',
      checkedLabel: '확인일',
      officialOnlyBadge: '공식 전용 예약 · 수수료 0% (ADR-0018)',
      officialPrimaryBadge: '공식 우선 채널',
      officialSourcesHeading: '공식 출처',
      downloadIcsBtn: '.ics 캘린더 알림 저장',
      downloadPngBtn: 'PNG 카드 저장 (1080×1350)',
    },
    visa: {
      metaMax: '최대 체류',
      metaFrom: '적용 시작',
      metaUntil: '유효 기한',
      metaChecked: '확인일',
      daysUnit: '일',
      otherPassportLabel: '기타 여권',
      officialFallbackLabels: {
        'https://en.nia.gov.cn/': '중국 국가이민관리국(NIA) 영문 포털',
        'https://www.nia.gov.cn/': '중국 국가이민관리국(NIA) 공식 사이트',
        'https://www.mfa.gov.cn/': '중국 외교부(MFA)',
        'https://cs.mfa.gov.cn/': '중국 영사서비스망',
      },
      arrivalCardSourceLabel: 'NIA 공식 무료 온라인 입국카드 작성 포털',
      summaryRows: {
        unilateralName: '일방 무비자 (2028년 연장)',
        unilateralCount: '{total}개국 ({base}개국 + 영국·캐나다)',
        unilateralMax: '30일',
        unilateralUntil: '2028-12-31',
        unilateralCond: '일반 여권; 관광·상용·친지 방문·교류·경유',
        bruneiName: '일방 무비자 (브루나이)',
        bruneiCount: '{count}개국',
        bruneiMax: '30일',
        bruneiUntil: '종료일 미공개',
        bruneiCond: '출발 전 최신 NIA 공지 확인',
        transitName: '240시간 경유 무비자',
        transitCount: '{count}개국',
        transitMax: '10일 (240시간)',
        transitUntil: '종료일 미공개',
        transitCond: '24개 성 65개 개방 항만 + 제3국·지역행 확정 티켓',
      },
      routeValidator: {
        heading: '65개 항만 · 24개 성 성간 이동 경로 검증기 (A → 중국 본토 → B)',
        desc: '제3지역 경로(A→CN→B), 65개 공식 개방 항만(2025-11-05 추가 광둥 5개 항만 포함), 18개 전역 성 + 6개 도시 제한 성 경계를 한 번에 검증합니다.',
        originLabel: '중국 본토 입국 직전 출발지 (A)',
        destLabel: '중국 본토 출국 직후 목적지 (B)',
        entryPortLabel: '입국 항만 (공식 65개 항만)',
        exitPortLabel: '출국 항만 (공식 65개 항만)',
        stopoverLabel: '경유 도시 / 주요 관광지 구역 검증',
        entryDateLabel: '본토 입국일 (240h .ics 저장용, 선택)',
        validateBtn: '240h 경로 검증',
        exportIcsBtn: '240h 출국 마감 (.ics) 저장',
        icsHint: '240시간은 입국 다음 날 베이징 시간 00:00(UTC+8)부터 계산됩니다.',
        non240hOptGroupLabel: '240h 비대상 항만 (입국 불가 예시)',
        non240hPortNames: {
          'non-240h-luohu': '선전 뤄후 항만 (240h 불가)',
          'non-240h-futian': '선전 푸톈 항만 (240h 불가)',
          'non-240h-shenzhenbay': '선전만 항만 (240h 불가)',
          'non-240h-huanggang': '선전 황강 항만 (240h 불가)',
          'non-240h-gongbei': '주하이 궁베이 항만 (240h 불가)',
          'non-240h-qingmao': '주하이 칭마오 항만 (외국 여권 통행 불가)',
          'non-240h-mohan-hwy': '모한 도로 항만 (모한 철도 항만 이용)',
        },
        regionLabels: {
          US: '미국',
          GB: '영국',
          CA: '캐나다',
          EU: '유럽 / 솅겐',
          JP: '일본',
          KR: '한국',
          SG: '싱가포르',
          AU: '호주 / 뉴질랜드',
          HK: '홍콩 (별도 제3지역 인정)',
          MO: '마카오 (별도 제3지역 인정)',
          TW: '대만 (별도 제3지역 인정)',
          TH: '태국 / 동남아',
        },
        stopoverNoneOption: '입출국 항만 소속 성 내에서만 체류',
        stopoverOkGroup: '허용 구역 (18개 전역 성 및 6개 제한 성 허용 도시)',
        stopoverTrapGroup: '도시 제한 성 구역 외 (240h 이동 불가!)',
        stopoverExcludedGroup: '미포함 7개 성·자치구 (24개 성 정책 외)',
        clockStartLabel: '240h 시작 시각 (베이징)',
        deadlineLabel: '최종 합법 출국일 (베이징)',
        hkThirdRegionNote: '홍콩·마카오·대만은 각각 중국 본토 경유 규정상 독립된 제3지역으로 인정됩니다.',
        crossProvinceNote: '24개 성 허용 구역 내에서는 성간 이동 및 서로 다른 항만 입출국이 허용됩니다.',
        verdicts: {
          ok: {
            badge: '240h 경로 적합',
            title: 'A → 중국 본토 → B 방향, 65개 항만 및 체류 구역이 공식 규정에 부합합니다',
            body: '직전 출발지와 직후 목적지가 다르고 입출국 항만 모두 65개 공식 목록에 포함됩니다. 날짜·좌석이 확정된 연결 티켓 출력본을 반드시 지참하세요.',
          },
          blocked_roundtrip_same_region: {
            badge: '차단 · A → CN → A 왕복 불가',
            title: '직전 출발지와 직후 목적지가 동일(A → 중국 본토 → A)하여 240h 불가',
            body: '미국→홍콩→상하이→홍콩→미국처럼 본토 앞뒤 지역이 같으면 탑승이 거절됩니다. A 또는 B를 다른 국가·지역(홍콩·마카오·대만 포함)으로 변경하세요.',
          },
          blocked_entry_port_ineligible: {
            badge: '차단 · 65개 항만 미수록',
            title: '선택한 입국 항만은 240시간 경유 무비자를 지원하지 않습니다',
            body: '뤄후·푸톈·선전만·황강·궁베이·칭마오·모한 도로는 제외됩니다. 서구룡 고속철·헝친·강주아오 대교·파저우 페리·서커우 또는 지정 국제공항을 이용하세요.',
          },
          blocked_exit_port_ineligible: {
            badge: '차단 · 출국 항만 확인 필요',
            title: '선택한 출국 항만이 공식 65개 목록과 일치하지 않습니다',
            body: '65개 공식 항만 중 하나를 선택하거나 NIA 12367에 문의하세요.',
          },
          blocked_stopover_outside_restricted: {
            badge: '구역 이탈 경고 · 도시 제한 성',
            title: '선택한 목적지가 제한 성의 허용 도시 목록 밖입니다',
            body: '산시(타이위안·다퉁만 허용, 핑야오 제외), 헤이룽장(하얼빈만 허용, 설향 제외), 장시(난창·징더전), 쓰촨(청두 등 11개 시, 주자이거우·아바 제외), 윈난(쿤밍·다리·리장 등 9개 시·주, 샹그릴라 제외), 광시(12개 시, 더톈폭포 제외). 사전 비자나 30일 무비자가 필요합니다.',
          },
          blocked_stopover_excluded_province: {
            badge: '구역 이탈 경고 · 제외 7개 성구',
            title: '선택한 지역은 24개 성 240h 정책에서 제외된 7개 성구입니다',
            body: '네이멍구·지린·간쑤(둔황)·칭하이·닝샤·신장·티베트는 240h 대상 외입니다. 사전 비자 또는 30일 무비자 자격을 확인하세요.',
          },
        },
        portsTableHeading: '전체 24개 성(구·시) 및 공식 65개 240시간 경유 항만 (NIA S1)',
        portsTableHeaders: ['성 / 직할시 / 자치구', '허용 체류 구역', '공식 240h 개방 항만 (총 65곳)', '개수'],
        scopeProvinceWide: '성/시 전역',
        scopeCityRestricted: '지정 도시만 허용',
        excludedProvincesHeading: '240시간 경유 무비자 제외 7개 성구',
        excludedProvincesNote: '네이멍구, 지린, 간쑤(둔황), 칭하이, 닝샤, 신장, 티베트 — 비자 또는 30일 무비자 자격 필요.',
      },
    },
    ticket: {
      cityFilterLabel: '도시별 필터',
      allCitiesOption: '전체 도시 (49곳)',
      searchPlaceholder: '관광지 또는 도시 검색…',
      showingCountTemplate: '총 {total}곳 중 {shown}곳 표시',
      commercialPolicyHeader: '예약 채널 정책',
      officialOnlyShort: '공식 전용 (수수료 0%)',
      officialPrimaryShort: '공식 우선',
      emptyLimitsNote: '공식 규정집에 별도 수량 제한 문구가 없습니다. 위 공식 포털에서 확인하세요.',
      emptyNotesNote: '실시간 운영 시간과 공지는 공식 포털에서 직접 확인하세요.',
      cityNames: {
        Beijing: '베이징',
        "Xi'an": '시안',
        Chengdu: '청두',
        Shanghai: '상하이',
        Suzhou: '쑤저우',
        'Deyang (Guanghan / near Chengdu)': '더양 (청두 인근)',
        Nanjing: '난징',
        Xiamen: '샤먼',
        Hangzhou: '항저우',
        Wuhan: '우한',
        Zhangjiajie: '장자제',
        Changsha: '창사',
        'Jiuzhaigou (Aba, Sichuan)': '주자이거우 (쓰촨 아바)',
        Dunhuang: '둔황',
        Lhasa: '라싸',
        Harbin: '하얼빈',
        Guangzhou: '광저우',
        Zhengzhou: '정저우',
        Huangshan: '황산',
        Lijiang: '리장',
        Guilin: '구이린',
        Qingdao: '칭다오',
        Chongqing: '충칭',
        'Chongqing (Dazu)': '충칭 (다쭈)',
        'Chengdu (Dujiangyan)': '청두 (두장옌)',
      },
      countdownFmt: '{d}일 {h}시간 {m}분',
    },
    fee: {
      alipayTableUnverified: '본 데이터 미검증 — 알리페이 결제 화면 확인',
      splitOneBillFmt: '1건 ¥{amt} (앱 수수료 ¥0.00)',
      splitMultiBillFmt: '200위안 이하 {count}건 분할 → 약 ¥{save} 앱 수수료 절약',
      alipaySimRuleFmt: '(¥{threshold} 이하 면제, 초과 시 {rate}%)',
      tenpaySourceLabel: 'Tenpay 공식: 위챗페이 해외카드 수수료 규정',
      govSourceLabel: '중국 정부 포털: 외국인 방문객 결제 안내',
      budget: {
        heading: '전체 여행 예산 다건 분할 시뮬레이터',
        desc: '식사·쇼핑·호텔 등 여행 전체의 여러 결제를 입력해 위챗페이 3% 해외카드 수수료 노출과 200위안 이하 분할 시 절약 가능액을 계산하세요.',
        itemCol: '지출 항목',
        amountCol: '1회 금액 (¥)',
        countCol: '횟수',
        addBtn: '+ 항목 추가',
        removeBtn: '삭제',
        defaultRows: [
          { label: '간식·카페', amount: 85, count: 14 },
          { label: '식당 식사', amount: 280, count: 6 },
          { label: '쇼핑·기념품', amount: 650, count: 3 },
          { label: '호텔·고액 결제', amount: 1200, count: 2 },
        ],
        totalSpendLabel: '총 예상 지출',
        unsplitFeeLabel: '미분할 시 위챗 3% 수수료',
        splitSavingsLabel: '200위안 이하 시 최대 절감',
        chargeableBillsFmt: '총 {total}건 중 {chargeable}건이 200위안 초과',
        waivedTag: '면제',
      },
    },
    transit: {
      chipBadge: '35개 구간 · 22개 도시 + 홍콩',
      pickRailShort: '고속철도',
      pickFlightShort: '항공편',
      pickEitherShort: '비슷함',
      cityNames: {
        shanghai: '상하이',
        beijing: '베이징',
        xian: '시안',
        hangzhou: '항저우',
        suzhou: '쑤저우',
        nanjing: '난징',
        chengdu: '청두',
        chongqing: '충칭',
        guangzhou: '광저우',
        shenzhen: '선전',
        'hong-kong': '홍콩 (서구룡)',
        guilin: '구이린',
        xiamen: '샤먼',
        qingdao: '칭다오',
        kunming: '쿤밍',
        zhangjiajie: '장자제',
        jiuzhaigou: '주자이거우',
        datong: '다퉁',
        pingyao: '핑야오',
        huangshan: '황산',
        wuhan: '우한',
        harbin: '하얼빈',
        yiwu: '이우',
      },
      reasons: {
        rail_beats_airport_buffers: '외곽 공항 이동과 90분 체크인 대기를 합치면 고속철도 도어투도어 시간이 같거나 더 빠릅니다.',
        rail_cabin_luggage_central: '도심 인근 역 발착이며 기내 반입 20kg/130cm 규정이 간편하고 기상 지연이 적습니다.',
        rail_short_dominant: '단·중거리 핵심 구간에서는 고속철도가 압도적으로 빠릅니다.',
        rail_no_airport_overhead: '공항 보안검색 대기줄과 외곽 터미널 이동을 완전히 피할 수 있습니다.',
        rail_no_local_airport: '목적지에 대형 민간 공항이 없어 직통 고속철도가 가장 실용적입니다.',
        rail_metro_direct: '주요 고속철도역이 도심 지하철과 바로 연결됩니다.',
        rail_avoid_outer_airport: '톈푸·루커우·셴양·다싱 등 원거리 외곽 공항 이동을 생략할 수 있습니다.',
        rail_hk_colocation: '홍콩 서구룡역에서 본토·홍콩 출입경 심사를 한 번에 마칩니다(일지양검).',
        rail_scenic_direct: '운행 빈도가 높고 관광 거점역으로 바로 연결됩니다.',
        rail_avoid_far_airport: '공항이 도심에서 멀어 비행 시간 단축 효과가 상쇄됩니다.',
        either_close_door_to_door: '최속 G열차와 항공편의 도어투도어 시간이 비슷하므로 숙소 위치에 따라 선택하세요.',
        flight_saves_mountain_time: '산악 지형을 넘는 구간에서 항공편이 2~3시간가량 단축합니다.',
        flight_saves_long_haul: '장거리 간선에서는 직항이 도어투도어 기준 2.5~6시간 이상 빠릅니다.',
        flight_best_short_itinerary: '짧은 다도시 일정에서 관광 시간을 최대화하기 좋습니다.',
        rail_high_altitude_gateway: '고지대 공항의 기상 결항 위험을 피해 황룽주자이역으로 안정적으로 이동합니다.',
      },
      tradeoffs: {
        tradeoff_near_outer_airport: '푸둥·다싱·톈푸 등 공항 바로 옆 숙소라면 시간대가 맞는 항공편이 약간 빠를 수 있습니다.',
        tradeoff_rail_work_vs_airside: '정시성과 차내 업무를 원하면 철도, 공항 내 환승 연계라면 항공편이 유리합니다.',
        tradeoff_weekend_sellout: '주말·연휴 인기 열차는 매진이 빠르므로 12306 15일 전 오픈 시 예매하세요.',
        tradeoff_check_station_code: '한 도시에 고속철도역이 여러 곳 있으므로 숙소·디디 호출 전 역 이름을 확인하세요.',
        tradeoff_hk_no_checked_bag: '홍콩 서구룡 노선은 위탁수하물이 불가하며 기내 반입 20kg/130cm가 엄격 적용됩니다.',
        tradeoff_peak_spine_sellout: '성수기에는 주요 남북 간선 좌석이 빠르게 매진됩니다.',
        tradeoff_outer_station_transfer: '교외 고속철도역 이용 시 관광지 입구까지 버스·택시 환승 시간을 포함하세요.',
        tradeoff_flight_weather_vs_scenery: '산악 안개·여름 뇌우로 항공 지연이 생길 수 있으며, 여유가 있다면 철도가 안정적입니다.',
        tradeoff_long_rail_vs_security: '액체 제한과 공항 검사를 피하고 싶다면 주간 열차도 편안한 대안입니다.',
        tradeoff_high_altitude_shuttle: '황룽주자이역과 공항 모두 주자이거우 입구까지 약 1.5~2시간 셔틀 이동이 필요합니다.',
        tradeoff_seasonal_winter_delays: '겨울 빙등제 성수기에는 열차 매진이 빠르고 항공편 제빙 지연이 생길 수 있습니다.',
        tradeoff_limited_direct_trains: '직통 편수가 적을 수 있으므로 매진 시 12306에서 환승 경로도 확인하세요.',
      },
      baggageNote: '중국 본토 고속철도 무료 휴대 수하물 한도: 성인 20kg(어린이 10kg), 세 변 합계 130cm 이하.',
    },
    taxi: {
      chipBadge: '100개 도시 검색 · 오프라인 · 개인정보 0',
      citySearchHeading: '중국 100개 도시 교통 허브·명소 검색',
      citySearchDesc: 'Go2China 100개 도시 검증 디렉터리에서 간체 중국어 명칭과 공식 주소를 원클릭으로 불러옵니다(100% 브라우저 로컬).',
      citySearchLabel: '도시 또는 명소 검색 (영어·중국어)',
      citySearchPlaceholder: '예: Chengdu, Guilin, PVG, 西湖…',
      citySelectLabel: '도시 선택 (100개 도시)',
      placeSelectLabel: '선택 도시의 공식 허브 / 명소',
      usePlaceBtn: '기사님 카드에 적용',
      downloadPngBtn: 'PNG 카드 저장 (1080×1350)',
      pngHint: '브라우저 로컬 Canvas로 오프라인 저장 (간체 LTR 고정, 서버 전송 없음).',
      extraPhraseLabels: {
        highway: '고속도로 이용 괜찮습니다 (통행료 부담)',
        departures: '출발층(Departures)으로 가 주세요',
      },
      categoryTags: { h: '허브', a: '명소', l: '호텔' },
    },
    taxRefund: {
      fxRateLabel: '사용자 환율 (1위안 → 자국 통화, 선택)',
      fxRateHint: '예: 원화는 195, 달러는 0.14. 비워두면 위안화만 표시됩니다.',
      homeCurrencyCodeLabel: '통화 코드',
      homeEstimateLabel: '자국 통화 순수령 추정',
      purchaseDateLabel: '구매일 (즉시 환급 28일 마감 .ics 용)',
      deadlineResultLabel: '출국 마감일',
      exportDeadlineIcsBtn: '출국 마감 알림 (.ics) 저장',
      deadlineIcsNote: '마감 2일 전 로컬 캘린더 알림을 생성해 신용카드 가승인 청구를 예방합니다.',
      cashBorderWarnTitle: '현금 환급 및 20,000위안 현금 반출 한도 경고',
      cashBorderWarnBody: '현금 세금 환급 상한은 20,000위안이며, 중국 세관의 1인당 위안화 현금 반출 한도 역시 20,000위안입니다. 다른 현금을 소지했다면 카드·알리페이 수령을 권장합니다.',
      counterCardHeading: '매장 계산대 제시용 중국어 큰 글씨 카드',
      counterCardDesc: 'TAX FREE 매장에서 결제 직후 계산원에게 그대로 보여주세요:',
      staSourceLabel: '중국 국가세무총국: 출국 세금 환급 공식 공지',
      govSourceLabel: '중국 정부 포털: 외국인 방문객 안내',
    },
    esim: {
      govSourceLabel: '중국 정부 포털: 여권으로 SIM 구매 및 모바일 데이터 안내',
      lockedHideCheckoutNote: '미지원 단말의 오구매를 방지하기 위해 이 기기/락 상태에서는 웹 eSIM 결제 버튼이 자동으로 숨겨집니다.',
      daysShortSuffix: '일',
      vsLabel: '대비',
    },
    allergy: {
      cuisineHeading: '중국 지방 요리별 숨은 알레르기 위험 확인',
      cuisineDesc: 'Go2China 검증 지방 요리 매트릭스를 바탕으로 땅콩기름·굴소스·참기름·밀 간장·라드 위험도를 주문 전에 확인하세요.',
      cuisineSelectLabel: '지방 요리 선택',
      cuisineColHeaders: ['요리 계열', '땅콩/기름', '참깨/참기름', '대두/밀 간장', '갑각·굴소스', '라드/우지'],
      riskLabels: { very_high: '매우 높음', high: '높음', moderate: '보통', low: '낮음' },
      cuisineNames: {
        cantonese: '광둥 요리 (광저우·홍콩)',
        sichuan: '쓰촨·충칭 요리 및 훠궈',
        beijing: '베이징·북방 요리',
        'shanghainese-benbang': '상하이 요리 (번방차이)',
        hunan: '후난 요리 (샹차이)',
        fujian: '푸젠 요리 (민차이)',
        chaoshan: '차오산 요리',
        northwest: '서북 요리 (시안·란저우)',
        yunnan: '윈난 요리 (뎬차이)',
        shandong: '산둥 요리 (루차이)',
        anhui: '안후이 요리 (후이차이)',
        dongbei: '동북 요리',
      },
      cuisineTrapTips: {
        cantonese: '전통 볶음에 땅콩기름을 많이 쓰며, 청경채 볶음에는 굴소스(조개류), 딤섬에는 새우·라드가 자주 들어갑니다.',
        sichuan: '고추기름과 훠궈 소스바에 땅콩·참깨·밀 함유 두반장이 흔하고, 전통 홍탕은 우지·돼지뼈 육수를 씁니다.',
        beijing: '샤브샤브 참깨소스에 땅콩버터를 섞는 경우가 많고, 북경오리 춘장·전병에 밀과 대두가 들어갑니다.',
        'shanghainese-benbang': '진한 간장 조림에 밀 함유 간장과 요리주가 쓰이며 채소·페이스트리에 라드가 자주 사용됩니다.',
        hunan: '강불 볶음에 라드와 진간장, 발효 검은콩(더우츠)이 널리 쓰입니다.',
        fujian: '해산물 국물에 건새우·어간장·굴소스, 찍어 먹는 소스에 땅콩이 자주 쓰입니다.',
        chaoshan: '대표 사차소스에 건새우·가자미·땅콩이 들어갑니다.',
        northwest: '할랄 식당은 돼지고기를 피하지만 수타 밀면·참기름·양지(기름) 사용이 매우 많습니다.',
        yunnan: '다이족 요리에 땅콩과 어간장/새우페이스트, 다리·리장 명물에 유제품 치즈(루산)가 쓰입니다.',
        shandong: '땅콩기름·밀 간장·해산물 굴소스 사용 비중이 높습니다.',
        anhui: '산나물 볶음에 햄과 라드가 자주 들어가며, 발효 생선·두부 요리가 대표적입니다.',
        dongbei: '조림에 밀 간장과 된장·라드가 많고 냉채에 참깨소스를 자주 씁니다.',
      },
    },
    sim: {
      appDrawerHeading: '출발 전 중국 필수 앱 대체 체크리스트',
      appDrawerDesc: '탑승 전 설치 여부를 체크하세요. 해외 번호 가입 및 해외카드 연동 가능 여부를 정리했습니다(서버 전송 0).',
      progressFmt: '{done} / {total} 준비 완료',
      headers: ['분류', '평소 사용 앱', '중국 대체 앱', '해외 번호 가입?', '해외카드?'],
      rows: [
        { id: 'maps', category: '지도·길찾기', overseas: 'Google Maps', chinaApp: '고덕지도(영문) / Apple 지도', overseasPhone: '로그인 없이 사용 가능', foreignCard: '해당 없음' },
        { id: 'pay', category: 'QR 결제', overseas: 'Apple Pay / 카드', chinaApp: '알리페이 & 위챗페이', overseasPhone: '가능 (출국 전 인증 필수)', foreignCard: '가능 (Visa/MC/JCB 등)' },
        { id: 'ride', category: '택시·호출', overseas: 'Uber / 카카오T', chinaApp: '디디 (알리페이 영문 미니앱)', overseasPhone: '가능 (알리페이 연동)', foreignCard: '가능 (알리페이 결제)' },
        { id: 'rail', category: '고속철도', overseas: '코레일 등', chinaApp: '12306 (영문판) / Trip.com', overseasPhone: '가능 (이메일+여권 인증)', foreignCard: '가능' },
        { id: 'translate', category: '메뉴 번역', overseas: '파파고 / 구글 번역', chinaApp: '위챗 스캔 / Apple 오프라인 번역', overseasPhone: '가능', foreignCard: '해당 없음' },
        { id: 'food', category: '맛집·배달', overseas: '네이버지도 / 배민', chinaApp: '따중뎬핑 / 메이퇀 (알리페이 미니)', overseasPhone: '검색 무료·배달은 +86 필요한 경우 많음', foreignCard: '알리페이/위챗 경유' },
      ],
    },
  },
  ...TOOLS_W3_SHARED_I18N_EXTRA,
};
