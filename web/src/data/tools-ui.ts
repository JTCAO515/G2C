import type { ToolLocale } from './guides-types';
import { TOOLS_UI_EXTRA } from './tools-ui-extra';

export interface ToolsUiCopy {
  toolsLabel: string;
  guidesLabel: string;
  homeLabel: string;
  indexSeoTitle: string;
  indexSeoDesc: string;
  indexEyebrow: string;
  indexHeading: string;
  indexLede: string;
  openTool: string;
  roadmapHeading: string;
  roadmapNote: string;
  allergyCardLinkLabel: string;
  reviewNote: string;
  visa: {
    seoTitle: string;
    seoDesc: string;
    eyebrow: string;
    heading: string;
    answerFirst: string;
    lastVerifiedLabel: string;
    step1: string;
    step2: string;
    step3: string;
    countryPlaceholder: string;
    otherOption: string;
    daysLabel: string;
    onwardYes: string;
    onwardNo: string;
    onwardUnsure: string;
    checkBtn: string;
    resultHeading: string;
    disclaimerHeading: string;
    disclaimerBody: string;
    pitfallsHeading: string;
    pitfalls: string[];
    arrivalCardHeading: string;
    arrivalCardBody: string;
    summaryTableHeading: string;
    tableHeaders: string[];
    outcomes: Record<
      string,
      { badge: string; title: string; body: string; tone: 'ok' | 'warn' | 'info' }
    >;
    relatedGuideLabel: string;
    relatedGuideDesc: string;
    faqs: Array<{ q: string; a: string }>;
  };
  ticket: {
    seoTitle: string;
    seoDesc: string;
    eyebrow: string;
    heading: string;
    answerFirst: string;
    lastVerifiedLabel: string;
    attractionLabel: string;
    dateLabel: string;
    calcBtn: string;
    exportIcsBtn: string;
    icsNote: string;
    icsUnavailable: string;
    beijingTimeLabel: string;
    localTimeLabel: string;
    statusLabel: string;
    statusUpcoming: string;
    statusOpen: string;
    statusDateOnly: string;
    statusNoWindow: string;
    closedAlertTitle: string;
    closedHolidayNote: string;
    closedStrictNote: string;
    openDayBadge: string;
    passportAccepted: string;
    passportNotStated: string;
    officialChannelLabel: string;
    limitsHeading: string;
    notesHeading: string;
    disclaimerBody: string;
    tableHeading: string;
    tableHeaders: string[];
    daysBeforeSuffix: string;
    notPublished: string;
    noneListed: string;
    noRegularClosure: string;
    checkVenueNotice: string;
    weekdayNames: Record<string, string>;
    relatedGuideLabel: string;
    relatedGuideDesc: string;
    faqs: Array<{ q: string; a: string }>;
  };
}

export const TOOLS_UI: Record<ToolLocale, ToolsUiCopy> = {
  en: {
    toolsLabel: 'Free tools',
    guidesLabel: 'Guides',
    homeLabel: 'Go2China',
    indexSeoTitle: 'Free China Travel Calculators & Chinese Cards (8 Tools) — Go2China',
    indexSeoDesc:
      'Eight free, zero-tracking China travel tools in 9 languages: 240h visa checker, attraction ticket countdown, Weixin Pay fee calculator, train vs flight, Chinese taxi card, 11% tax refund calculator, eSIM lock checker and allergy/Halal card.',
    indexEyebrow: 'Free planning tools (9 languages)',
    indexHeading: 'Practical China trip checkers & Chinese cards',
    indexLede:
      'No login, no third-party trackers, instant browser calculation backed by Go2China’s verified official datasets.',
    openTool: 'Open tool',
    roadmapHeading: 'Need a bilingual Chinese phone call or restaurant booking?',
    roadmapNote:
      'Explore our 100 city guides, 49 official ticket rules, or submit a request on our bilingual remote Concierge page.',
    allergyCardLinkLabel: 'Food allergy & Halal card builder',
    reviewNote: '',
    visa: {
      seoTitle: 'China Visa-Free & 240-Hour Transit Checker (2026) — Go2China',
      seoDesc:
        'Check China 30-day unilateral visa-free and 240-hour visa-free transit eligibility by passport, stay length and onward routing. Sourced from official NIA & MFA notices.',
      eyebrow: 'Free eligibility checker',
      heading: 'China visa-free & 240-hour transit checker',
      answerFirst:
        'As of our latest official check, 50 countries qualify for China’s 30-day unilateral visa-free policy (49 extended to 31 December 2028; Brunei has no published end date), and 57 countries qualify for 240-hour (10-day) visa-free transit across 65 open ports in 24 provinces when holding a confirmed onward ticket to a third country or region.',
      lastVerifiedLabel: 'Rules last verified',
      step1: '1. Passport issuing country or territory',
      step2: '2. Planned stay in mainland China (days)',
      step3: '3. Confirmed onward ticket to a third country or region within 240h?',
      countryPlaceholder: 'Choose a passport country…',
      otherOption: 'Other passport (not listed in our verified set)',
      daysLabel: 'Days',
      onwardYes: 'Yes — flying/continuing to a third country or region',
      onwardNo: 'No — round-trip back to where I came from',
      onwardUnsure: 'Not sure / haven’t booked yet',
      checkBtn: 'Check eligibility',
      resultHeading: 'Self-check result',
      disclaimerHeading: 'Non-legal-advice disclaimer',
      disclaimerBody:
        'This tool summarizes official public notices for trip planning only and is NOT legal or immigration advice. Final admissibility, ports, permitted stay areas and document checks are decided solely by Chinese border inspection officers, embassies, consulates and the National Immigration Administration (NIA hotline 12367).',
      pitfallsHeading: 'Key official pitfalls to double-check',
      pitfalls: [
        'Round-trip flights back to your departure country/region do NOT qualify for 240-hour visa-free transit.',
        'Hong Kong, Macao and Taiwan count as a third country or region for mainland transit purposes — verify your exact single/separate ticket routing with your airline and NIA.',
        '240-hour transit restricts you to designated provinces/areas: in Shanxi, Heilongjiang, Jiangxi, Guangxi, Sichuan and Yunnan, only specific listed cities are permitted.',
        'Stay clocks start the day after entry: 30-day unilateral stays count from the next day; 240-hour transit counts from 00:00 the day after entry. Do not add the two policies together yourself.',
        'Work, study, journalism and other activities needing prior approval still require a visa.',
      ],
      arrivalCardHeading: 'Arrival card warning (official service is FREE)',
      arrivalCardBody:
        'You can fill in China’s arrival card online before flying for free via the official NIA web page, the NIA 12367 app, or official WeChat/Alipay mini-programs. Avoid fake websites that charge a fee. Paper cards and kiosks remain available at ports of entry.',
      summaryTableHeading: 'Verified policy snapshot',
      tableHeaders: ['Policy', 'Countries in dataset', 'Max stay', 'End date', 'Key condition'],
      outcomes: {
        invalid_input: {
          badge: 'Input needed',
          title: 'Enter a valid passport and whole number of days (1 or more).',
          body: 'Select your passport country and enter planned stay length in days.',
          tone: 'info',
        },
        visa_free_30d: {
          badge: 'May qualify · 30 days',
          title: '30-day unilateral visa-free policy applies to ordinary passports',
          body: 'Eligible for business, tourism, visiting family/friends, exchanges or transit up to 30 days (counted from the day after entry). Always verify purpose, passport validity and latest NIA notices before departure.',
          tone: 'ok',
        },
        visa_free_30d_plus_transit: {
          badge: 'May qualify · 30 days (both listed)',
          title: 'Listed for both 30-day visa-free and 240-hour transit',
          body: 'For stays up to 30 days under ordinary passport conditions, the unilateral 30-day policy covers you with no regional restriction stated in the notice. Do NOT add 30 days + 240 hours together.',
          tone: 'ok',
        },
        transit_240h: {
          badge: 'Transit option · up to 240 hours',
          title: 'May qualify for 240-hour (10-day) visa-free transit',
          body: 'Requires your ordinary passport, entry via one of 65 open ports in 24 provinces, a confirmed onward ticket to a third country/region departing within 240 hours (counted from 00:00 the day after entry), and staying inside permitted areas.',
          tone: 'ok',
        },
        transit_conditional: {
          badge: 'Conditional · onward ticket required',
          title: 'Eligible for 240-hour transit ONLY with a confirmed third-region ticket',
          body: 'This passport is in the 57-country transit list, not the 30-day unilateral list. If you book a direct round-trip back to your departure country/region, you will need a visa beforehand.',
          tone: 'warn',
        },
        transit_conditional_check_official: {
          badge: 'Transit listed · verify round-trip rules',
          title: '240-hour transit applies with a third-region ticket; verify direct entries officially',
          body: 'This passport is on the 57-country 240-hour transit list. Our dataset marks non-transit entry as "check official" because bilateral mutual visa-free agreements may apply — confirm with the Chinese embassy/consulate or NIA 12367 before assuming you need a visa.',
          tone: 'info',
        },
        transit_roundtrip_check_official: {
          badge: 'Check bilateral / official rules',
          title: 'Direct round-trips do not use 240-hour transit — verify bilateral visa-free status',
          body: '240-hour transit requires continuing to a third country or region. However, our dataset marks this passport’s non-transit entry as "check official" (for example, some passports such as Singapore, UAE, Qatar, Serbia, Belarus or Bosnia & Herzegovina hold bilateral agreements outside these two notices). Confirm directly with the Chinese embassy/consulate or NIA 12367.',
          tone: 'info',
        },
        visa_required_roundtrip: {
          badge: 'Visa likely required',
          title: 'Direct round-trips do not qualify for 240-hour transit',
          body: 'Because this passport is only covered under the 240-hour transit policy in our dataset, returning directly to where you started requires obtaining a Chinese visa before travel (unless another official bilateral rule applies).',
          tone: 'warn',
        },
        visa_required_long_stay: {
          badge: 'Exceeds policy cap',
          title: 'Planned stay exceeds the maximum visa-free or transit duration',
          body: 'Apply for the appropriate Chinese visa before travelling, or contact local exit-entry authorities (12367) if eligible for a stay permit. Do not stack two visa-free policies yourself.',
          tone: 'warn',
        },
        check_official: {
          badge: 'Check official embassy / NIA',
          title: 'Not covered by the unilateral or 240-hour transit dataset',
          body: 'Some passports hold bilateral mutual visa-free agreements outside these two notices, while others require a visa before departure. Confirm directly with the Chinese embassy/consulate or NIA 12367.',
          tone: 'info',
        },
      },
      relatedGuideLabel: 'Read the full 240-hour transit & visa-free guide',
      relatedGuideDesc: 'Complete official rules, stay-clock math, overstay risks and FAQ.',
      faqs: [
        {
          q: 'Do Hong Kong, Macao or Taiwan count as a third country or region for 240-hour transit?',
          a: 'Yes, for mainland China transit rules, Hong Kong, Macao and Taiwan count as separate regions from the mainland. You must still hold a confirmed onward ticket departing within 240 hours and enter/leave via eligible ports.',
        },
        {
          q: 'Can I fly US → Shanghai → US under the 240-hour visa-free transit policy?',
          a: 'No. A direct round-trip returning to the same country or region you departed from does not qualify as transit to a third country or region.',
        },
        {
          q: 'Do I have to pay a fee to submit China’s online arrival card?',
          a: 'No. The official arrival card service provided by NIA (website, 12367 app, and official WeChat/Alipay mini-programs) is completely free. Avoid unofficial sites asking for payment.',
        },
      ],
    },
    ticket: {
      seoTitle: 'China Attraction Ticket Release Calculator & .ics Alert — Go2China',
      seoDesc:
        'Calculate exact Beijing-time ticket release dates and your local timezone countdown for Forbidden City, National Museum, Great Wall, Terracotta Warriors, Panda Base and more, with free .ics export.',
      eyebrow: 'Free booking calculator',
      heading: 'China attraction ticket release countdown',
      answerFirst:
        'Pick one of 49 verified attractions from Go2China’s official rulebook and your visit date. The calculator computes the exact Beijing release date and time (CST, UTC+8), converts it to your browser’s local timezone, warns about regular Monday/Tuesday closures, and exports a free .ics calendar reminder with no account needed.',
      lastVerifiedLabel: 'Latest attraction check',
      attractionLabel: 'Attraction',
      dateLabel: 'Planned visit date',
      calcBtn: 'Calculate release time',
      exportIcsBtn: 'Download .ics calendar reminder',
      icsNote: 'Generated 100% in your browser (RFC 5545 .ics, 30-minute alert, zero server upload).',
      icsUnavailable: 'No published exact release hour for this venue — check the official channel directly instead of setting a guessed alarm.',
      beijingTimeLabel: 'Release time (Beijing, UTC+8)',
      localTimeLabel: 'Your local time',
      statusLabel: 'Booking status',
      statusUpcoming: 'Countdown to release',
      statusOpen: 'Tickets are already released (subject to sell-out)',
      statusDateOnly: 'Release date known — exact release hour not published officially',
      statusNoWindow: 'No fixed advance release window published — check official channel',
      closedAlertTitle: 'Closure warning: normally closed on this weekday',
      closedHolidayNote: 'Exception: official rule notes it opens on Chinese statutory public holidays. Confirm the venue’s holiday notice before travelling.',
      closedStrictNote: 'Check the venue’s official calendar before booking travel around this date.',
      openDayBadge: 'No regular weekly closure flagged for this day',
      passportAccepted: 'Foreign passport accepted',
      passportNotStated: 'Passport wording not stated in official notice — confirm before paying',
      officialChannelLabel: 'Official booking channel',
      limitsHeading: 'Verified booking limits',
      notesHeading: 'Practical notes',
      disclaimerBody:
        'Ticket release windows, hours and holiday exceptions can change without notice. Always confirm on the attraction’s official channel linked above before buying flights or hotels. Note: sites not listed here (such as Yu Garden in Shanghai) are omitted because they have no fixed published release time in our verified rulebook.',
      tableHeading: 'All 49 verified attraction release rules',
      tableHeaders: ['Attraction', 'City', 'Advance window', 'Release time (Beijing)', 'Closed', 'Passport'],
      daysBeforeSuffix: 'days before',
      notPublished: 'Not published',
      noneListed: 'None listed',
      noRegularClosure: 'No regular weekly closure',
      checkVenueNotice: 'Check official notice',
      weekdayNames: {
        sunday: 'Sunday',
        monday: 'Monday',
        tuesday: 'Tuesday',
        wednesday: 'Wednesday',
        thursday: 'Thursday',
        friday: 'Friday',
        saturday: 'Saturday',
      },
      relatedGuideLabel: 'Read the full passport attraction booking guide',
      relatedGuideDesc: 'Step-by-step advice for Palace Museum, National Museum, Terracotta Warriors and Panda Base.',
      faqs: [
        {
          q: 'When do Forbidden City (Palace Museum) tickets go on sale?',
          a: 'Tickets open 7 days ahead at 20:00 Beijing time (CST, UTC+8). There are no same-day tickets, the museum closes on Mondays (except statutory public holidays), and individual tickets are only sold via ticket.dpm.org.cn.',
        },
        {
          q: 'Does China observe Daylight Saving Time when calculating release times?',
          a: 'No. Mainland China uses China Standard Time (UTC+8) year-round without DST. Your local timezone conversion automatically accounts for your region’s DST on the release date.',
        },
        {
          q: 'Why does the .ics export disable for venues like Terracotta Warriors or Chengdu Panda Base?',
          a: 'Because we only generate exact alarms when an official source publishes both the advance day count and release hour. Guessing an hour risks making you miss the drop.',
        },
      ],
    },
  },
  ja: {
    toolsLabel: '無料ツール',
    guidesLabel: 'ガイド',
    homeLabel: 'Go2China',
    indexSeoTitle: '中国旅行 無料計算ツール・中国語カード（全8種）— Go2China',
    indexSeoDesc:
      'トラッキング無し・ログイン不要で使える9言語対応の中国旅行ツール8種：ビザ免除＆240h判定、景区チケット発売計算、Weixin Pay手数料、高速鉄道vs飛行機、大文字タクシーカード、11%離境退税計算、eSIMロック確認、アレルギー・ハラールカード。',
    indexEyebrow: '無料プランニングツール（9言語）',
    indexHeading: '中国旅行の実用チェッカー＆中国語提示カード',
    indexLede:
      'ログイン不要・外部送信ゼロ。Go2China が公式情報から整備した検証済みデータをもとにブラウザ内で即座に計算します。',
    openTool: 'ツールを開く',
    roadmapHeading: '中国語での電話確認や人気レストラン予約が必要ですか？',
    roadmapNote:
      '8種の無料ツールに加え、100都市ガイド・49施設の公式チケット規則や、バイリンガル遠隔コンシェルジュもご利用いただけます。',
    allergyCardLinkLabel: '中国語アレルギー・食事制限カード',
    reviewNote:
      '本ページの日本語表記はネイティブ担当者による最終校閲前です。出入国やチケット予約などの重要事項は、英語版および各公式機関の最新発表を優先してご確認ください。',
    visa: {
      seoTitle: '中国ビザ免除＆240時間トランジット判定ツール（2026）— Go2China',
      seoDesc:
        'パスポート発行国・滞在日数・第三国への乗継チケット有無から、30日間一方的免除および240時間トランジット免除の対象可否を確認。NIA・MFA公式発表ベース。',
      eyebrow: '無料資格セルフチェック',
      heading: '中国ビザ免除・240時間トランジット判定ツール',
      answerFirst:
        '最新の公式確認時点で、50か国の一般旅券が中国の30日間一方的ビザ免除対象（うち49か国は2028年12月31日まで延長、ブルネイは終了日未設定）、57か国が24省65開放口岸での240時間（10日間）トランジット免除対象となっています。',
      lastVerifiedLabel: 'ルール最終確認日',
      step1: '1. パスポート発行国・地域',
      step2: '2. 中国本土での滞在予定日数',
      step3: '3. 240時間以内に第三国・地域へ向かう確定チケットがありますか？',
      countryPlaceholder: '国・地域を選択…',
      otherOption: 'その他のパスポート（データ未収録）',
      daysLabel: '日',
      onwardYes: 'はい（第三国・地域へ向かう確定便あり）',
      onwardNo: 'いいえ（出発国への単純往復）',
      onwardUnsure: '未定・まだ予約していない',
      checkBtn: '対象かどうか判定する',
      resultHeading: 'セルフチェック結果',
      disclaimerHeading: '免責事項（法的助言ではありません）',
      disclaimerBody:
        '本ツールは公開公式通知を整理した旅行計画向けの参考情報であり、法的・出入国上の助言ではありません。実際の入国可否・対象口岸・滞在可能区域は、中国出入境辺防検査機関・在外公館・国家移民管理局（12367）の判断が最終となります。',
      pitfallsHeading: '見落としやすい公式ルールと注意点',
      pitfalls: [
        '出発国へ戻るだけの単純往復は、240時間トランジット免除の対象外です。',
        '香港・マカオ・台湾は本土トランジット上「第三地域」として扱われますが、発券形態や口岸の組み合わせは必ず航空会社・NIAへ確認してください。',
        '240時間トランジットでは指定区域のみ滞在可能です（山西・黒竜江・江西・広西・四川・雲南は公式表の指定都市のみ）。',
        '30日免除は入国翌日から、240時間トランジットは入国翌日0:00から起算します。両者を自己判断で合算しないでください。',
        '就労・留学・取材など事前承認が必要な目的ではビザが必要です。',
      ],
      arrivalCardHeading: '入境カードの注意（公式サービスは無料）',
      arrivalCardBody:
        '中国の外国人入境カードは渡航前にオンラインで無料申告できます。料金を請求する偽サイトに注意し、NIA公式サイト・「移民局12367」アプリ・公式WeChat/Alipayミニプログラムのみを利用してください。',
      summaryTableHeading: '確認済みポリシー概要',
      tableHeaders: ['ポリシー', '収録国数', '最大滞在', '適用期限', '主な条件'],
      outcomes: {
        invalid_input: {
          badge: '入力確認',
          title: 'パスポートと1日以上の整数日数を入力してください。',
          body: '国・地域と滞在予定日数を選択してもう一度お試しください。',
          tone: 'info',
        },
        visa_free_30d: {
          badge: '対象の可能性 · 最大30日',
          title: '30日間一方的ビザ免除の対象国（一般旅券）',
          body: '商用・観光・親族訪問・交流・通過が最大30日（入国翌日基準）対象となります。渡航前に最新NIA通知と旅券残存期間を必ず確認してください。',
          tone: 'ok',
        },
        visa_free_30d_plus_transit: {
          badge: '対象の可能性 · 最大30日（両方対象）',
          title: '30日免除と240時間トランジットの両リストに収録',
          body: '一般旅券で30日以内の場合、滞在区域制限の記載がない30日免除が適用されます。2つの日数を合算することはできません。',
          tone: 'ok',
        },
        transit_240h: {
          badge: 'トランジット対象 · 最大240時間',
          title: '240時間（10日間）トランジット免除の対象可能性あり',
          body: '24省65開放口岸での入出境、240時間以内の第三国・地域行き確定チケット、指定滞在区域内での行動が条件です。',
          tone: 'ok',
        },
        transit_conditional: {
          badge: '条件付き · 第三国行きチケット必須',
          title: '確定した第三国・地域行きチケットがある場合のみ対象',
          body: 'このパスポートは30日免除ではなく240時間トランジット対象です。単純往復の場合は原則として事前ビザが必要です。',
          tone: 'warn',
        },
        transit_conditional_check_official: {
          badge: 'トランジット対象 · 単純往復は公式確認',
          title: '第三国行きチケットがあれば240時間免除対象（単純往復は二国間協定を要確認）',
          body: '本データではこのパスポートは240時間トランジットリストに収録されており、非トランジット入国は「公式確認（check official）」扱いです。二国間の相互ビザ免除協定が適用される場合があるため、中国大使館・領事館または12367でご確認ください。',
          tone: 'info',
        },
        transit_roundtrip_check_official: {
          badge: '二国間協定・公式確認が必要',
          title: '単純往復は240時間免除対象外 — 相互免除協定の有無を公式確認してください',
          body: '240時間トランジット免除は第三国・地域へ向かう旅程が条件です。一方で本データでは、このパスポートの通常入国を「公式確認」としています（例：シンガポール・UAE・カタール・セルビア等は本2通知以外に二国間協定がある場合があります）。中国大使館・領事館またはNIA 12367でご確認ください。',
          tone: 'info',
        },
        visa_required_roundtrip: {
          badge: '原則ビザが必要',
          title: '単純往復は240時間トランジット免除の対象外です',
          body: '本データ上、このパスポートはトランジット免除のみ対象です。出発国へ直行で戻る日程では渡航前にビザ取得が必要です。',
          tone: 'warn',
        },
        visa_required_long_stay: {
          badge: '上限超過',
          title: '滞在日数が免除・トランジット上限を超えています',
          body: '渡航前に適切なビザを取得するか、12367 / 出入境管理局に確認してください。複数制度を合算できません。',
          tone: 'warn',
        },
        check_official: {
          badge: '大使館・NIAへ確認',
          title: '本データの一方的免除・240時間リストに未収録',
          body: '二国間の相互免除協定など別制度がある場合や事前ビザ必須の場合があります。中国大使館・領事館または12367へご確認ください。',
          tone: 'info',
        },
      },
      relatedGuideLabel: '240時間トランジット・ビザ免除ガイドを読む',
      relatedGuideDesc: '滞在日数の数え方・オーバーステイ注意点・よくある質問を詳しく解説。',
      faqs: [
        {
          q: '香港・マカオ・台湾は240時間トランジットの「第三地域」になりますか？',
          a: 'はい、中国本土のトランジット規則では第三国・地域に該当します。240時間以内の確定便と対象口岸の条件は引き続き満たす必要があります。',
        },
        {
          q: '日本国籍でも30日間ビザ免除は使えますか？',
          a: '収録データ上、日本は2028年12月31日まで延長された一方的30日間免除対象に含まれています（一般旅券・対象目的）。渡航前に最新公式通知をご確認ください。',
        },
        {
          q: 'オンライン入境カードの申請にお金はかかりますか？',
          a: 'いいえ。NIA公式サイト・12367アプリ・公式WeChat/Alipayミニプログラムでの手続きは無料です。有料の偽サイトにご注意ください。',
        },
      ],
    },
    ticket: {
      seoTitle: '中国人気景区チケット発売カウントダウン＆.ics登録 — Go2China',
      seoDesc:
        '故宮・国家博物館・万里の長城・兵馬俑・成都パンダ基地など49施設の発売日時（北京時間）と日本時間など現地時刻を自動計算し、.icsカレンダーリマインダーを無料出力。',
      eyebrow: '無料予約カウントダウン',
      heading: '中国人気景区 チケット発売時刻計算ツール',
      answerFirst:
        '検証済み49施設と訪問予定日を選ぶと、正確な発売日時（北京時間 UTC+8）とお使いのブラウザ現地時間（日本時間等）を自動換算します。月曜休館などの警告表示と、ブラウザ内で完結する .ics カレンダー書き出しに対応しています。',
      lastVerifiedLabel: '景区データ最新確認日',
      attractionLabel: '施設を選択',
      dateLabel: '訪問予定日',
      calcBtn: '発売時刻を計算する',
      exportIcsBtn: '.ics カレンダーリマインダーを保存',
      icsNote: 'サーバー送信なし・ブラウザ内で生成（RFC 5545準拠、30分前通知）。',
      icsUnavailable: 'この施設は公式に発売時刻（何時）が公表されていないため、推測でのアラーム作成を無効にしています。公式窓口をご確認ください。',
      beijingTimeLabel: '発売時刻（北京時間 UTC+8）',
      localTimeLabel: 'あなたの現地時刻',
      statusLabel: 'ステータス',
      statusUpcoming: '発売開始まで',
      statusOpen: '発売開始済み（完売の場合あり）',
      statusDateOnly: '発売日は計算可能ですが、具体的な時刻は公式未公表です',
      statusNoWindow: '固定の事前発売開始日は未公表です。公式サイトを確認してください',
      closedAlertTitle: '休館日警告：通常の定休日です',
      closedHolidayNote: '例外：公式ルール上、中国の法定祝日は開館します。訪問前に各館の祝日案内をご確認ください。',
      closedStrictNote: 'この曜日は通常休館のため、公式カレンダーで必ず確認してください。',
      openDayBadge: 'この曜日に通常の定休日設定はありません',
      passportAccepted: '外国パスポート利用可',
      passportNotStated: '公式案内にパスポート明記なし（決済前に確認推奨）',
      officialChannelLabel: '公式予約窓口',
      limitsHeading: '確認済みの予約上限・制限',
      notesHeading: '実務メモ',
      disclaimerBody:
        '発売枠や休館例外は予告なく変更されることがあります。航空券やホテル確定前に必ず公式予約窓口でご確認ください。豫園など固定発売時刻が公式未掲載の施設は本ツールに含めていません。',
      tableHeading: '検証済み49施設の発売ルール一覧',
      tableHeaders: ['施設', '都市', '事前日数', '発売時刻（北京）', '休館日', 'パスポート'],
      daysBeforeSuffix: '日前',
      notPublished: '未公表',
      noneListed: '記載なし',
      noRegularClosure: '定期休館なし',
      checkVenueNotice: '公式案内を確認',
      weekdayNames: {
        sunday: '日曜日',
        monday: '月曜日',
        tuesday: '火曜日',
        wednesday: '水曜日',
        thursday: '木曜日',
        friday: '金曜日',
        saturday: '土曜日',
      },
      relatedGuideLabel: 'パスポートでの中国景区予約ガイドを読む',
      relatedGuideDesc: '故宮・国家博物館・兵馬俑・パンダ基地の予約ポイントと注意点。',
      faqs: [
        {
          q: '故宮博物院のチケットはいつ発売されますか？',
          a: '訪問日の7日前、北京時間20:00（日本時間21:00）に発売されます。当日券はなく、原則月曜休館（法定祝日除く）です。',
        },
        {
          q: '中国にサマータイム（夏時間）はありますか？',
          a: 'ありません。中国本土は通年UTC+8（北京時間）です。現地時刻への換算では、お住まいの地域の夏時間を自動反映します。',
        },
        {
          q: '一部の施設で .ics 書き出しが無効なのはなぜですか？',
          a: '公式情報に「何日前＋何時」の両方が明記されていない場合、誤った時刻で通知を作らないためです。',
        },
      ],
    },
  },
  ko: {
    toolsLabel: '무료 도구',
    guidesLabel: '가이드',
    homeLabel: 'Go2China',
    indexSeoTitle: '중국 여행 무료 계산기·중국어 카드 (8종) — Go2China',
    indexSeoDesc:
      '로그인·추적 없는 9개 언어 중국 여행 무료 도구 8종: 무비자·240h 진단, 티켓 오픈 카운트다운, 위챗페이 수수료, 고속철도 vs 항공편, 큰 글씨 택시 카드, 11% 세금 환급 계산기, eSIM 락 확인, 알레르기·할랄 카드.',
    indexEyebrow: '무료 여행 도구 (9개 언어)',
    indexHeading: '실용적인 중국 여행 체커 및 중국어 제시 카드',
    indexLede:
      '로그인과 외부 추적 없이 Go2China가 공식 출처로 검증한 데이터를 바탕으로 브라우저에서 바로 계산합니다.',
    openTool: '도구 열기',
    roadmapHeading: '중국어 전화 확인이나 인기 식당 예약이 필요하신가요?',
    roadmapNote:
      '8종의 무료 도구 외에도 100개 도시 가이드, 49곳 공식 티켓 규정 및 이중언어 원격 컨시어지 페이지를 이용할 수 있습니다.',
    allergyCardLinkLabel: '중국어 알레르기·식단 카드',
    reviewNote:
      '본 한국어 페이지는 원어민 담당자의 최종 검수 전입니다. 출입국 및 티켓 예약 등 중요 규정은 영문판과 각 공식 기관의 최신 공지를 기준으로 확인하세요.',
    visa: {
      seoTitle: '중국 무비자·240시간 경유 무비자 자가진단기 (2026) — Go2China',
      seoDesc:
        '여권 발급국, 체류 일수, 제3국·지역 연결 항공권 여부로 30일 일방 무비자 및 240시간 경유 무비자 대상 여부를 확인하세요. NIA·MFA 공식 공지 기반.',
      eyebrow: '무료 자격 자가진단',
      heading: '중국 무비자 · 240시간 경유 무비자 자가진단기',
      answerFirst:
        '최신 공식 확인 기준 50개국 일반 여권이 30일 일방 무비자 대상(49개국은 2028년 12월 31일까지 연장, 브루나이는 종료일 미정)이며, 57개국은 제3국·지역행 확정 티켓 소지 시 24개 성 65개 개방 항만에서 240시간(10일) 경유 무비자 대상입니다.',
      lastVerifiedLabel: '규정 최종 확인일',
      step1: '1. 여권 발급 국가·지역',
      step2: '2. 중국 본토 체류 예정 일수',
      step3: '3. 240시간 이내 제3국·지역으로 출국하는 확정 티켓이 있나요?',
      countryPlaceholder: '국가·지역 선택…',
      otherOption: '기타 여권 (현재 검증 데이터 미수록)',
      daysLabel: '일',
      onwardYes: '예 — 제3국·지역으로 이동하는 확정 티켓 있음',
      onwardNo: '아니요 — 출발지로 돌아오는 왕복 일정',
      onwardUnsure: '미정 / 아직 예매 전',
      checkBtn: '대상 여부 확인',
      resultHeading: '자가진단 결과',
      disclaimerHeading: '면책 안내 (법률 자문 아님)',
      disclaimerBody:
        '본 도구는 공개된 공식 공지를 요약한 여행 참고용이며 법률·출입국 자문이 아닙니다. 실제 입국 허용 여부, 가능 항만 및 체류 구역은 중국 출입경변방검사기관, 재외공관, 국가이민관리국(12367)의 결정이 우선합니다.',
      pitfallsHeading: '자주 놓치는 공식 주의사항',
      pitfalls: [
        '출발 국가로 바로 돌아오는 왕복 항공편은 240시간 경유 무비자 대상이 아닙니다.',
        '홍콩·마카오·대만은 본토 경유 규정상 제3지역에 해당하지만, 실제 티켓 구성과 항만 조합은 항공사·NIA에 꼭 확인하세요.',
        '240시간 경유 무비자는 지정 구역 내에서만 체류 가능합니다(산시·헤이룽장·장시·광시·쓰촨·윈난은 공식 목록의 지정 도시만 허용).',
        '30일 무비자는 입국 다음 날부터, 240시간 경유 무비자는 입국 다음 날 00:00부터 계산합니다. 두 기간을 임의로 합산하지 마세요.',
        '취업·유학·취재 등 사전 승인이 필요한 목적은 비자가 필요합니다.',
      ],
      arrivalCardHeading: '입국카드 주의 (공식 서비스는 무료)',
      arrivalCardBody:
        '중국 외국인 입국카드는 출국 전 온라인으로 무료 작성할 수 있습니다. 수수료를 요구하는 가짜 사이트를 피하고 NIA 공식 웹, 「移民局12367」 앱, 공식 위챗/알리페이 미니프로그램만 이용하세요.',
      summaryTableHeading: '검증된 정책 요약',
      tableHeaders: ['정책', '수록 국가 수', '최대 체류', '종료일', '핵심 조건'],
      outcomes: {
        invalid_input: {
          badge: '입력 필요',
          title: '여권 국가와 1일 이상의 정수를 입력해 주세요.',
          body: '국가와 체류 예정 일수를 선택한 뒤 다시 확인하세요.',
          tone: 'info',
        },
        visa_free_30d: {
          badge: '대상 가능성 · 최대 30일',
          title: '30일 일방 무비자 대상 국가 (일반 여권)',
          body: '상용·관광·친지 방문·교류·경유 목적으로 최대 30일(입국 다음 날 기준) 체류할 수 있습니다. 출발 전 최신 NIA 공지와 여권 유효기간을 확인하세요.',
          tone: 'ok',
        },
        visa_free_30d_plus_transit: {
          badge: '대상 가능성 · 최대 30일 (복수 수록)',
          title: '30일 무비자와 240시간 경유 목록에 모두 포함',
          body: '30일 이내 일반 여행은 지역 제한 문구가 없는 30일 일방 무비자가 적용됩니다. 두 기간을 합산해서는 안 됩니다.',
          tone: 'ok',
        },
        transit_240h: {
          badge: '경유 대상 가능 · 최대 240시간',
          title: '240시간(10일) 경유 무비자 대상 가능',
          body: '24개 성 65개 개방 항만 입출국, 240시간 이내 제3국·지역행 확정 티켓 소지 및 지정 구역 내 체류 조건을 충족해야 합니다.',
          tone: 'ok',
        },
        transit_conditional: {
          badge: '조건부 · 제3지역 티켓 필수',
          title: '제3국·지역행 확정 티켓이 있을 때만 경유 무비자 가능',
          body: '이 여권은 30일 일방 무비자 목록이 아닌 240시간 경유 목록에 포함되어 있습니다. 단순 왕복은 사전 비자가 필요합니다.',
          tone: 'warn',
        },
        transit_conditional_check_official: {
          badge: '경유 대상 수록 · 왕복 규정은 공식 확인',
          title: '제3지역 티켓 시 240시간 경유 가능(단순 왕복은 양자 협정 확인 필요)',
          body: '이 여권은 240시간 경유 목록에 포함되어 있으며, 비경유 입국은 데이터상 「공식 확인(check official)」으로 표시됩니다. 양국 간 상호 무비자 협정이 별도로 있을 수 있으므로 중국 대사관·영사관 또는 12367에 확인하세요.',
          tone: 'info',
        },
        transit_roundtrip_check_official: {
          badge: '양자 협정·공식 확인 필요',
          title: '단순 왕복은 240시간 경유 대상 아님 — 상호 무비자 여부를 공식 확인하세요',
          body: '240시간 경유 무비자는 제3국·지역으로 이동하는 일정에만 적용됩니다. 다만 본 데이터는 이 여권의 비경유 입국을 「공식 확인」으로 분류합니다(예: 싱가포르·UAE·카타르·세르비아 등 별도 양자 협정 가능). 주재 중국 대사관·영사관 또는 NIA 12367에 확인하세요.',
          tone: 'info',
        },
        visa_required_roundtrip: {
          badge: '비자 필요 가능성 높음',
          title: '단순 왕복 일정은 240시간 경유 무비자 대상이 아닙니다',
          body: '현재 데이터상 이 여권은 경유 무비자만 적용되므로 출발지로 바로 돌아오는 일정은 출국 전 중국 비자를 발급받아야 합니다.',
          tone: 'warn',
        },
        visa_required_long_stay: {
          badge: '기간 초과',
          title: '계획한 체류 일수가 정책 상한을 초과합니다',
          body: '사전에 적절한 비자를 발급받거나 12367 및 현지 출입경관리기관에 문의하세요. 두 정책을 임의로 합산할 수 없습니다.',
          tone: 'warn',
        },
        check_official: {
          badge: '대사관·NIA 확인 필요',
          title: '일방 무비자·240시간 목록에 미수록',
          body: '양국 간 상호 무비자 협정 등 별도 규정이 있거나 사전 비자가 필요할 수 있습니다. 주재 중국 대사관·영사관 또는 12367에 확인하세요.',
          tone: 'info',
        },
      },
      relatedGuideLabel: '240시간 경유·무비자 전체 가이드 보기',
      relatedGuideDesc: '체류 기간 계산법, 불법체류 주의, FAQ까지 한눈에 확인하세요.',
      faqs: [
        {
          q: '홍콩·마카오·대만도 제3지역으로 인정되나요?',
          a: '예, 중국 본토 경유 규정상 별도 지역으로 인정됩니다. 다만 240시간 이내 확정 티켓과 지정 개방 항만 조건을 충족해야 합니다.',
        },
        {
          q: '한국 일반 여권도 30일 무비자 대상인가요?',
          a: '현재 공식 데이터상 한국은 2028년 12월 31일까지 연장된 30일 일방 무비자 대상 국가에 포함되어 있습니다. 출국 전 최신 공지를 재확인하세요.',
        },
        {
          q: '온라인 입국카드 작성은 유료인가요?',
          a: '아니요. NIA 공식 홈페이지, 12367 앱, 공식 위챗/알리페이 미니프로그램은 무료입니다. 결제 요구 가짜 사이트를 주의하세요.',
        },
      ],
    },
    ticket: {
      seoTitle: '중국 인기 관광지 티켓 오픈 카운트다운 & .ics 저장 — Go2China',
      seoDesc:
        '자금성·국가박물관·만리장성·병마용·청두 판다기지 등 49곳의 공식 티켓 오픈 시간(베이징 기준)과 한국 시간 등 현지 시각을 자동 변환하고 .ics 캘린더 알림을 무료 다운로드하세요.',
      eyebrow: '무료 예매 카운트다운',
      heading: '중국 인기 관광지 티켓 오픈 계산기',
      answerFirst:
        '검증된 49곳 중 방문할 관광지와 날짜를 고르면 베이징 기준 정확한 오픈 시각(UTC+8)과 사용자 브라우저 현지 시각(한국 시간 등)을 자동 변환하고, 월요일 휴관 경고 및 무료 .ics 캘린더 알림 파일을 생성합니다.',
      lastVerifiedLabel: '최신 관광지 확인일',
      attractionLabel: '관광지 선택',
      dateLabel: '방문 예정일',
      calcBtn: '오픈 시각 계산하기',
      exportIcsBtn: '.ics 캘린더 알림 다운로드',
      icsNote: '서버 전송 없이 브라우저에서 생성(RFC 5545, 30분 전 알림).',
      icsUnavailable: '공식 오픈 시각(몇 시)이 공개되지 않은 곳은 추측 알림 생성을 비활성화했습니다. 공식 채널을 확인하세요.',
      beijingTimeLabel: '오픈 시각 (베이징 UTC+8)',
      localTimeLabel: '내 현지 시각',
      statusLabel: '상태',
      statusUpcoming: '오픈까지 남은 시간',
      statusOpen: '이미 오픈됨 (매진 여부 확인)',
      statusDateOnly: '오픈일은 계산되지만 정확한 오픈 시각은 공식 미공개입니다',
      statusNoWindow: '고정된 사전 오픈 일정이 미공개입니다. 공식 채널을 확인하세요',
      closedAlertTitle: '휴관 경고: 정기 휴관 요일입니다',
      closedHolidayNote: '예외: 공식 규정상 중국 법정 공휴일에는 개관합니다. 방문 전 공지를 확인하세요.',
      closedStrictNote: '정기 휴관 요일이므로 공식 일정을 반드시 확인하세요.',
      openDayBadge: '이 요일에는 정기 휴관 표시가 없습니다',
      passportAccepted: '외국인 여권 예매 가능',
      passportNotStated: '공식 안내에 여권 문구 미기재 (결제 전 확인 권장)',
      officialChannelLabel: '공식 예매 채널',
      limitsHeading: '검증된 예매 제한',
      notesHeading: '실무 참고 사항',
      disclaimerBody:
        '티켓 오픈 규정과 휴관 예외는 예고 없이 바뀔 수 있습니다. 항공권·숙소 확정 전 공식 예매 채널에서 꼭 확인하세요. 예원처럼 고정 오픈 시각이 검증 데이터에 없는 곳은 포함하지 않았습니다.',
      tableHeading: '검증된 49개 관광지 오픈 규정 한눈에 보기',
      tableHeaders: ['관광지', '도시', '사전 일수', '오픈 시각(베이징)', '휴관일', '여권'],
      daysBeforeSuffix: '일 전',
      notPublished: '미공개',
      noneListed: '기재 없음',
      noRegularClosure: '정기 휴관 없음',
      checkVenueNotice: '공식 공지 확인',
      weekdayNames: {
        sunday: '일요일',
        monday: '월요일',
        tuesday: '화요일',
        wednesday: '수요일',
        thursday: '목요일',
        friday: '금요일',
        saturday: '토요일',
      },
      relatedGuideLabel: '외국인 여권 관광지 예약 가이드 보기',
      relatedGuideDesc: '자금성·국가박물관·병마용·판다기지 예매 팁과 주의사항.',
      faqs: [
        {
          q: '자금성(고궁박물원) 티켓은 언제 열리나요?',
          a: '방문 7일 전 베이징 시간 20:00(한국 시간 21:00)에 오픈됩니다. 당일권이 없으며 월요일은 정기 휴관(법정 공휴일 제외)입니다.',
        },
        {
          q: '중국에도 서머타임이 있나요?',
          a: '아니요. 중국 본토는 연중 UTC+8(베이징 시간)을 사용하며, 현지 시각 변환 시 사용자 지역의 서머타임이 자동 반영됩니다.',
        },
        {
          q: '일부 관광지는 왜 .ics 버튼이 비활성화되어 있나요?',
          a: '공식 자료에 사전 일수와 오픈 시각이 모두 공개되지 않은 경우 부정확한 알림을 만들지 않기 위함입니다.',
        },
      ],
    },
  },
  ...TOOLS_UI_EXTRA,
};
