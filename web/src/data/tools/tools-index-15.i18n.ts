// 9-language i18n copy for the upgraded 15-Tool Categorized Hub (ToolsIndex.astro).
// Covers all 9 locales (en, zh, ja, ko, fr, es, ru, de, ar) with zero English leakage.
import type { ToolLocale } from '../guides-types';

export type ToolCategoryId =
  | 'entry_visa'
  | 'payments_tax'
  | 'rail_tickets_calendar'
  | 'connectivity_security'
  | 'street_cards_survival';

export interface ToolsIndex15Copy {
  seoTitle: string;
  seoDesc: string;
  eyebrow: string;
  heading: string;
  lede: string;
  newBadge: string;
  datasetCta: string;
  categories: Record<ToolCategoryId, { title: string; subtitle: string }>;
}

export const TOOLS_INDEX_15_I18N: Record<ToolLocale, ToolsIndex15Copy> = {
  en: {
    seoTitle: '15 Free China Travel Micro-Tools & Show-Cards (9 Languages) — Go2China',
    seoDesc:
      'Fifteen free, zero-tracking China travel calculators & Chinese show-cards in 9 languages: 30-day & 240h visa checkers, CAAC 3C power bank checker, 12306 release calendar, 49 attractions, holidays, 24h registration, payments & offline cards.',
    eyebrow: '15 free planning tools · 9 languages · zero trackers',
    heading: '15 free China travel calculators & Chinese show-cards',
    lede: '100% browser-local calculation backed by Go2China’s verified official datasets — no login, no paid APIs, and no third-party trackers.',
    newBadge: 'New',
    datasetCta: 'Open Datasets (CC-BY-4.0)',
    categories: {
      entry_visa: {
        title: 'Entry, Visas & 24-Hour Stay Compliance',
        subtitle: 'Check 50-country 30-day unilateral entry, 57-country 240h 65-port transit, and mandatory 24-hour accommodation registration.',
      },
      payments_tax: {
        title: 'Foreign Cards & Departure Tax Refund',
        subtitle: 'Simulate Weixin Pay / Alipay RMB 200 fee splits and calculate 11%/8% VAT refunds & 28-day instant refund deadlines.',
      },
      rail_tickets_calendar: {
        title: 'Rail 12306, Top 49 Attractions & Crowd Calendar',
        subtitle: 'Plan 12306 15-day train drops & refund tiers, 49 official attraction drops, 2026–2027 public holidays, train vs flight, and 6–24h layovers.',
      },
      connectivity_security: {
        title: 'Aviation 3C Security & China eSIM Readiness',
        subtitle: 'Verify CAAC 3C (CCC) power bank & rail security rules and screen carrier locks or Mainland CH/A phones before buying an eSIM.',
      },
      street_cards_survival: {
        title: 'Chinese BrightFace Show-Cards, Survival Sandbox & Care',
        subtitle: 'Generate offline Simplified Chinese taxi and allergy/Halal cards, rehearse cashless China in 5 minutes, and access hospital admin cards.',
      },
    },
  },
  zh: {
    seoTitle: '15 款免费入境中国旅行微工具与中文出示卡（9 语种）— Go2China',
    seoDesc:
      '15 款零追踪、全本地计算的免费入境中国实用工具（9 语种）：30 天与 240h 免签、民航 3C 充电宝安检、12306 放票退改、Top 49 景区放票、2026–2027 官假热力图、24h 住宿登记、外卡手续费、离境退税与中文亮屏出示卡。',
    eyebrow: '15 款免费微工具 · 9 语种 · 零第三方追踪',
    heading: '15 款免费入境中国微工具与中文出示卡',
    lede: '100% 浏览器端本地运算，底层由 Go2China 官方核验开放数据集驱动——免登录、零付费接口、零隐私上传。',
    newBadge: '新增',
    datasetCta: '开源核验数据集（CC-BY-4.0）',
    categories: {
      entry_visa: {
        title: '入境免签与 24 小时住宿合规',
        subtitle: '速查 50 国 30 天单方面免签、57 国 240 小时 65 口岸过境路线，以及法定 24 小时境外人员住宿登记。',
      },
      payments_tax: {
        title: '外卡移动支付与离境退税',
        subtitle: '精算微信/支付宝 200 元外卡手续费拆单省钱额，估算 11%/8% 离境退税与 28 天即买即退截止红线。',
      },
      rail_tickets_calendar: {
        title: '12306 高铁、Top 49 景区放票与官假日历',
        subtitle: '反推 12306 提前 15 天放票日与退改费率、49 座热门景区放票倒计时、2026–2027 节假日拥挤热力图、高铁 vs 飞机及 6–24h 过境微旅行。',
      },
      connectivity_security: {
        title: '民航 3C 充电宝安检与 eSIM 兼容检测',
        subtitle: '自检中国民航 3C 标识与 Wh 能量红线（飞机 vs 高铁差异），行前排查合约锁网机与国行 CH/A 双卡限制。',
      },
      street_cards_survival: {
        title: '街面中文亮屏出示卡、通关沙盒与就医沟通',
        subtitle: '零上传生成 100 城中文打车卡与食物过敏/清真大字卡，5 分钟实战演练无现金中国，以及医院行政分诊沟通卡。',
      },
    },
  },
  ja: {
    seoTitle: '無料中国旅行ミニツール15選＆中国語提示カード（9言語）— Go2China',
    seoDesc:
      'トラッキングなし・完全ローカル計算の無料中国旅行ツール15選（9言語）：30日・240時間ビザ免除、3Cモバイルバッテリー検査、12306発売カレンダー、主要49施設、2026–2027祝日、24時間宿泊登録、外貨カード手数料など。',
    eyebrow: '無料ツール15選 · 9言語 · 追跡ゼロ',
    heading: '中国旅行に役立つ無料ツール15選＆中国語提示カード',
    lede: 'Go2Chinaの公式検証データセットに基づき、ログイン不要・完全ブラウザ内計算で即座に確認できます。',
    newBadge: '新着',
    datasetCta: 'オープンデータセット（CC-BY-4.0）',
    categories: {
      entry_visa: {
        title: '入国ビザ免除＆24時間宿泊登録',
        subtitle: '50か国30日ビザ免除、57か国240時間トランジット（65口岸）、外国人24時間宿泊登録をまとめて確認。',
      },
      payments_tax: {
        title: '海外カード決済＆出国免税還付',
        subtitle: 'WeChat Pay・Alipayの200元超3%手数料計算と、11%/8%出国免税・28日即時還付の試算。',
      },
      rail_tickets_calendar: {
        title: '12306鉄道・主要49施設・祝日混雑カレンダー',
        subtitle: '12306の15日前発売・払戻手数料、主要49施設の発売時刻、2026–2027祝日混雑、高速鉄道vs航空、6–24時間トランジット計画。',
      },
      connectivity_security: {
        title: '3Cモバイルバッテリー保安検査＆eSIM診断',
        subtitle: '中国国内線の3C（CCC）マーク義務・Wh制限と高速鉄道との違い、SIMロック・中国本土版CH/A端末を事前確認。',
      },
      street_cards_survival: {
        title: '中国語提示カード・サバイバル演習・受診サポート',
        subtitle: '100都市対応タクシーカード、アレルギー・ハラル提示カード、5分キャッシュレス演習、病院受付用カード。',
      },
    },
  },
  ko: {
    seoTitle: '중국 여행 무료 마이크로 도구 15종 & 중국어 제시 카드 (9개 언어) — Go2China',
    seoDesc:
      '추적 없음·브라우저 로컬 계산 무료 중국 여행 도구 15종(9개 언어): 30일·240시간 무비자, 3C 보조배터리 보안검사, 12306 예매 달력, 49개 명소, 2026–2027 공휴일, 24시간 숙박등록, 결제 수수료 및 오프라인 카드.',
    eyebrow: '무료 여행 도구 15종 · 9개 언어 · 추적 없음',
    heading: '중국 여행 필수 무료 도구 15종 & 중국어 제시 카드',
    lede: 'Go2China 공식 검증 데이터셋 기반으로 로그인·유료 API·외부 추적기 없이 브라우저에서 즉시 계산합니다.',
    newBadge: '신규',
    datasetCta: '오픈 데이터셋 (CC-BY-4.0)',
    categories: {
      entry_visa: {
        title: '입국 무비자 & 24시간 숙박 등록',
        subtitle: '50개국 30일 무비자, 57개국 240시간 65개 출입국항 환승, 외국인 24시간 숙박 등록 규정을 확인하세요.',
      },
      payments_tax: {
        title: '해외카드 결제 수수료 & 출국 택스리펀',
        subtitle: '위챗페이·알리페이 200위안 수수료 분할 절약액과 11%/8% 택스리펀 및 28일 즉시환급 기한을 계산하세요.',
      },
      rail_tickets_calendar: {
        title: '12306 고속열차 · 49개 명소 · 공휴일 혼잡 달력',
        subtitle: '12306 15일 전 예매·환불 수수료, 49개 명소 티켓 오픈, 2026–2027 공휴일·대체근무일, 고속철 vs 항공, 6–24시간 경유 일정.',
      },
      connectivity_security: {
        title: '민항 3C 보조배터리 보안 & 중국 eSIM 점검',
        subtitle: '중국 국내선 3C(CCC) 인증·Wh 규정과 고속철 차이를 확인하고, 통신사 락·중국 내수(CH/A) 기기를 사전 판별합니다.',
      },
      street_cards_survival: {
        title: '중국어 큰글씨 제시 카드 · 생존 시뮬레이터 · 병원 안내',
        subtitle: '100개 도시 택시 주소 카드, 알레르기·할랄 카드, 5분 무현금 중국 시뮬레이터 및 병원 접수 안내 카드.',
      },
    },
  },
  fr: {
    seoTitle: '15 outils gratuits pour voyager en Chine et cartes chinoises (9 langues) — Go2China',
    seoDesc:
      'Quinze outils gratuits sans traceur en 9 langues : visa 30 jours et transit 240 h, batterie 3C CAAC, calendrier 12306, 49 sites majeurs, jours fériés 2026–2027, enregistrement 24 h, frais bancaires, détaxe et cartes en chinois.',
    eyebrow: '15 outils gratuits · 9 langues · zéro traceur',
    heading: '15 calculateurs gratuits et cartes chinoises pour la Chine',
    lede: 'Calcul 100 % local dans le navigateur à partir des jeux de données officiels vérifiés Go2China — sans compte ni traceur tiers.',
    newBadge: 'Nouveau',
    datasetCta: 'Jeux de données ouverts (CC-BY-4.0)',
    categories: {
      entry_visa: {
        title: 'Entrée, visas et enregistrement sous 24 h',
        subtitle: 'Vérifiez l’exemption 30 jours (50 pays), le transit 240 h sur 65 ports (57 pays) et l’enregistrement d’hébergement sous 24 h.',
      },
      payments_tax: {
        title: 'Cartes étrangères et détaxe au départ',
        subtitle: 'Simulez les frais Weixin Pay / Alipay au-delà de 200 RMB et estimez votre détaxe 11 %/8 % et le délai de 28 jours.',
      },
      rail_tickets_calendar: {
        title: 'Trains 12306, 49 attractions et jours fériés',
        subtitle: 'Ouverture 12306 à J-15 et frais d’annulation, billetterie de 49 sites majeurs, affluence 2026–2027, TGV vs avion et escales 6–24 h.',
      },
      connectivity_security: {
        title: 'Batteries 3C CAAC et compatibilité eSIM Chine',
        subtitle: 'Contrôlez la norme 3C (CCC) et les limites Wh en vol intérieur/TGV, ainsi que le verrouillage opérateur ou iPhone CH/A.',
      },
      street_cards_survival: {
        title: 'Cartes plein écran en chinois, simulateur et soins',
        subtitle: 'Créez des cartes taxi (100 villes) et allergie/halal hors ligne, testez la Chine sans espèces en 5 min et préparez l’accueil hospitalier.',
      },
    },
  },
  es: {
    seoTitle: '15 herramientas gratuitas para viajar a China y tarjetas en chino (9 idiomas) — Go2China',
    seoDesc:
      'Quince calculadoras gratuitas sin rastreadores en 9 idiomas: exención de visa 30 días y tránsito 240 h, batería 3C CAAC, calendario 12306, 49 atracciones, festivos 2026–2027, registro 24 h, comisiones y tarjetas en chino.',
    eyebrow: '15 herramientas gratuitas · 9 idiomas · cero rastreadores',
    heading: '15 herramientas gratuitas y tarjetas en chino para tu viaje',
    lede: 'Cálculo 100 % local en tu navegador con datos oficiales verificados por Go2China — sin registro ni rastreadores de terceros.',
    newBadge: 'Nuevo',
    datasetCta: 'Datasets abiertos (CC-BY-4.0)',
    categories: {
      entry_visa: {
        title: 'Entrada, visados y registro de alojamiento 24 h',
        subtitle: 'Comprueba la exención de 30 días (50 países), el tránsito 240 h en 65 puertos y el registro policial obligatorio en 24 horas.',
      },
      payments_tax: {
        title: 'Tarjetas extranjeras y devolución de impuestos',
        subtitle: 'Calcula el 3 % sobre 200 RMB en Weixin Pay / Alipay y estima tu devolución de IVA del 11 %/8 % y el plazo de 28 días.',
      },
      rail_tickets_calendar: {
        title: 'Tren 12306, 49 atracciones y festivos 2026–2027',
        subtitle: 'Fechas de salida 12306 a 15 días, horarios de 49 monumentos, mapa de aglomeraciones, tren vs avión y escalas de 6–24 h.',
      },
      connectivity_security: {
        title: 'Seguridad 3C para baterías y compatibilidad eSIM',
        subtitle: 'Verifica la marca 3C (CCC) obligatoria en vuelos nacionales, límites Wh en tren/avión y bloqueos de operador o modelos CH/A.',
      },
      street_cards_survival: {
        title: 'Tarjetas en chino, simulador y apoyo hospitalario',
        subtitle: 'Genera tarjetas de taxi (100 ciudades) y alergias/halal sin conexión, practica en China Sim y lleva tarjetas administrativas médicas.',
      },
    },
  },
  ru: {
    seoTitle: '15 бесплатных инструментов для поездки в Китай и карточки на китайском (9 языков) — Go2China',
    seoDesc:
      'Пятнадцать бесплатных инструментов без трекеров на 9 языках: безвиз 30 дней и транзит 240 ч, проверка 3C-пауэрбанков CAAC, календарь 12306, 49 объектов, праздники 2026–2027, регистрация за 24 ч, комиссии и карточки.',
    eyebrow: '15 бесплатных инструментов · 9 языков · без трекеров',
    heading: '15 бесплатных калькуляторов и карточек для поездки в Китай',
    lede: 'Все расчёты выполняются локально в браузере на основе официальных проверенных наборов данных Go2China — без входа и сторонних трекеров.',
    newBadge: 'Новое',
    datasetCta: 'Открытые датасеты (CC-BY-4.0)',
    categories: {
      entry_visa: {
        title: 'Въезд, безвиз и регистрация за 24 часа',
        subtitle: 'Проверка 30-дневного безвиза (50 стран), транзита 240 ч через 65 портов и обязательной регистрации проживания за 24 часа.',
      },
      payments_tax: {
        title: 'Иностранные карты и возврат НДС (Tax Refund)',
        subtitle: 'Расчёт комиссии 3% свыше 200 юаней в Weixin Pay / Alipay, калькулятор возврата 11%/8% и срок 28 дней.',
      },
      rail_tickets_calendar: {
        title: 'Поезда 12306, 49 объектов и календарь праздников',
        subtitle: 'Старт продаж 12306 за 15 дней и штрафы возврата, расписание 49 достопримечательностей, праздники 2026–2027, поезд vs самолёт и пересадки 6–24 ч.',
      },
      connectivity_security: {
        title: 'Проверка 3C пауэрбанков CAAC и совместимость eSIM',
        subtitle: 'Проверка обязательной маркировки 3C (CCC) и лимитов Вт·ч для перелётов и ВСМ, а также блокировки оператора и моделей CH/A.',
      },
      street_cards_survival: {
        title: 'Карточки на китайском, симулятор и помощь в клинике',
        subtitle: 'Офлайн-карточки для такси (100 городов) и аллергии/халяль, 5-минутный тренажёр China Sim и административные карточки для больниц.',
      },
    },
  },
  de: {
    seoTitle: '15 kostenlose China-Reisetools & chinesische Zeigekarten (9 Sprachen) — Go2China',
    seoDesc:
      'Fünfzehn kostenlose China-Tools ohne Tracker in 9 Sprachen: 30-Tage- & 240-Stunden-Visafreiheit, CAAC-3C-Powerbank-Check, 12306-Kalender, 49 Attraktionen, Feiertage 2026–2027, 24h-Meldepflicht, Gebühren & Karten.',
    eyebrow: '15 kostenlose Tools · 9 Sprachen · ohne Tracker',
    heading: '15 kostenlose China-Reiserechner & chinesische Zeigekarten',
    lede: '100 % lokale Berechnung im Browser auf Basis geprüfter offizieller Go2China-Datensätze — ohne Login und ohne Drittanbieter-Tracker.',
    newBadge: 'Neu',
    datasetCta: 'Offene Datensätze (CC-BY-4.0)',
    categories: {
      entry_visa: {
        title: 'Einreise, Visafreiheit & 24-Stunden-Meldepflicht',
        subtitle: 'Prüfen Sie 30 Tage visafrei (50 Länder), 240h-Transit über 65 Häfen (57 Länder) und die polizeiliche 24h-Registrierung.',
      },
      payments_tax: {
        title: 'Auslandskarten & 11-%-Steuererstattung',
        subtitle: 'Berechnen Sie die 3-%-Gebühr über 200 RMB bei Weixin Pay / Alipay sowie Tax-Refund (11 %/8 %) und die 28-Tage-Frist.',
      },
      rail_tickets_calendar: {
        title: '12306-Bahn, 49 Attraktionen & Feiertagskalender',
        subtitle: '12306-Verkaufsstart 15 Tage vorher & Stornostaffeln, 49 Ticket-Drops, Feiertage 2026–2027, Zug vs. Flug und 6–24h-Layover.',
      },
      connectivity_security: {
        title: 'CAAC-3C-Powerbank-Prüfung & China-eSIM-Check',
        subtitle: 'Prüfen Sie die 3C-Pflicht (CCC) auf chinesischen Inlandsflügen, Wh-Grenzen im Zug sowie SIM-Lock und CH/A-Geräte.',
      },
      street_cards_survival: {
        title: 'Chinesische Zeigekarten, Simulator & Klinik-Hilfe',
        subtitle: 'Offline-Taxikarten (100 Städte), Allergie-/Halal-Karten, 5-Minuten-China-Sim und administrative Krankenhauskarten.',
      },
    },
  },
  ar: {
    seoTitle: '15 أداة مجانية للسفر إلى الصين وبطاقات عرض صينية (9 لغات) — Go2China',
    seoDesc:
      'خمس عشرة أداة مجانية للسفر إلى الصين دون تتبع بـ 9 لغات: الإعفاء 30 يوماً وعبور 240 ساعة، فحص شواحن 3C، تقويم قطارات 12306، 49 معلماً، عطلات 2026–2027، تسجيل السكن خلال 24 ساعة، الرسوم وبطاقات العرض الصينية.',
    eyebrow: '15 أداة مجانية · 9 لغات · دون أي تتبع',
    heading: '15 أداة مجانية للتخطيط للسفر إلى الصين وبطاقات عرض صينية',
    lede: 'حساب محلي بالكامل داخل المتصفح بالاعتماد على مجموعات بيانات Go2China الرسمية الموثّقة — دون تسجيل دخول ودون أي متتبّعات.',
    newBadge: 'جديد',
    datasetCta: 'مجموعات البيانات المفتوحة (CC-BY-4.0)',
    categories: {
      entry_visa: {
        title: 'الدخول والتأشيرات وتسجيل السكن خلال 24 ساعة',
        subtitle: 'تحقّق من الإعفاء لمدة 30 يوماً (50 دولة)، وعبور 240 ساعة عبر 65 منفذاً، وقانون تسجيل السكن الإلزامي خلال 24 ساعة.',
      },
      payments_tax: {
        title: 'البطاقات الأجنبية واسترداد ضريبة المغادرة',
        subtitle: 'احسب رسوم 3% فوق 200 يوان في Weixin Pay وAlipay وقدّر استرداد 11%/8% وموعد الاسترداد الفوري خلال 28 يوماً.',
      },
      rail_tickets_calendar: {
        title: 'قطارات 12306 وأهم 49 معلماً وتقويم العطلات والازدحام',
        subtitle: 'مواعيد طرح تذاكر 12306 قبل 15 يوماً ورسوم الإلغاء، وحجز 49 معلماً، وعطلات 2026–2027، والقطار مقابل الطيران، والتوقف 6–24 ساعة.',
      },
      connectivity_security: {
        title: 'فحص شواحن 3C الأمنية وجاهزية شريحة eSIM في الصين',
        subtitle: 'افحص إلزامية شعار 3C وحدود واط-ساعة على الرحلات الداخلية والقطارات، وتحقق من قفل الشبكة أو أجهزة CH/A قبل الشراء.',
      },
      street_cards_survival: {
        title: 'بطاقات العرض الصينية ومحاكي النجاة وجسر الرعاية الصحية',
        subtitle: 'أنشئ بطاقات التاكسي لـ 100 مدينة وبطاقات الحساسية والطعام الحلال دون إنترنت، وتدرّب في China Sim واستخدم بطاقات المستشفيات.',
      },
    },
  },
};
