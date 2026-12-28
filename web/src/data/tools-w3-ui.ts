import type { ToolLocale } from './guides-types';
import { TOOLS_W3_UI_EXTRA } from './tools-w3-ui-extra';

export interface FeeToolUi {
  seoTitle: string;
  seoDesc: string;
  eyebrow: string;
  heading: string;
  answerFirst: string;
  lastVerifiedLabel: string;
  amountLabel: string;
  bankFxLabel: string;
  bankFxHint: string;
  simToggleLabel: string;
  simThresholdLabel: string;
  simRateLabel: string;
  simHonestyNote: string;
  calcBtn: string;
  weixinHeading: string;
  weixinWaivedLabel: string;
  weixinChargedLabel: string;
  weixinSplitHeading: string;
  weixinSplitBody: string;
  weixinSplitWarn: string;
  alipayHeading: string;
  alipayUnverifiedText: string;
  alipaySimLabel: string;
  bankFxResultLabel: string;
  totalEstimateLabel: string;
  disclaimerHeading: string;
  disclaimerBody: string;
  checklistHeading: string;
  checklistDesc: string;
  checklistProgressSuffix: string;
  checklistItems: string[];
  tableHeading: string;
  tableHeaders: string[];
  tableNote: string;
  relatedGuideLabel: string;
  relatedGuideDesc: string;
  faqs: Array<{ q: string; a: string }>;
}

export interface TransitToolUi {
  seoTitle: string;
  seoDesc: string;
  eyebrow: string;
  heading: string;
  answerFirst: string;
  corridorLabel: string;
  directionLabel: string;
  swapBtn: string;
  bufferLabel: string;
  bufferStandard: string;
  bufferRelaxed: string;
  pickRailBadge: string;
  pickFlightBadge: string;
  pickEitherBadge: string;
  railLabel: string;
  flightLabel: string;
  breakdownToHub: string;
  breakdownBuffer: string;
  breakdownInTransit: string;
  breakdownFromHub: string;
  faresNote: string;
  hkNote: string;
  reasonsLabel: string;
  tradeoffLabel: string;
  tableHeading: string;
  tableHeaders: string[];
  disclaimerBody: string;
  relatedGuideLabel: string;
  relatedGuideDesc: string;
  cityGuideLinkPrefix: string;
  faqs: Array<{ q: string; a: string }>;
}

export const TOOLS_W3_UI: Record<ToolLocale, { fee: FeeToolUi; transit: TransitToolUi }> = {
  en: {
    fee: {
      seoTitle: 'Alipay & Weixin Pay Foreign Card Fee Calculator (2026) — Go2China',
      seoDesc:
        'Calculate Tenpay’s verified Weixin Pay foreign-card fee (waived ≤ RMB 200, 3% of full bill above RMB 200), optionally simulate an unverified Alipay rate, and run a pre-trip payment checklist.',
      eyebrow: 'Free fee calculator',
      heading: 'Alipay & Weixin Pay foreign-card fee calculator',
      answerFirst:
        'Under Tenpay’s verified rule for Weixin Pay (checked 2026-12-26), linked overseas bank cards pay zero international card fee on single purchases of RMB 200 or less, and 3% of the FULL purchase amount above RMB 200. Go2China has not verified a live public Alipay overseas-card fee page in its current source set, so Alipay fees stay unverified unless you enter a custom what-if simulation rate below.',
      lastVerifiedLabel: 'Weixin Pay rule verified',
      amountLabel: 'Single purchase amount (RMB ¥)',
      bankFxLabel: 'Your card issuer’s foreign-transaction fee (%) — optional',
      bankFxHint: 'Many travel cards charge 0%, others 1%–3%. Leave 0 if unsure.',
      simToggleLabel: 'Run an optional Alipay what-if simulation (user-entered, NOT official)',
      simThresholdLabel: 'Simulated waiver threshold (RMB ¥)',
      simRateLabel: 'Simulated fee rate (%)',
      simHonestyNote: 'User-entered simulation only. Go2China does NOT claim this is Alipay’s current official rate — check Alipay checkout before paying.',
      calcBtn: 'Calculate fee',
      weixinHeading: 'Weixin Pay (Tenpay verified rule)',
      weixinWaivedLabel: 'Waived (≤ RMB 200)',
      weixinChargedLabel: '3% standard fee on full bill',
      weixinSplitHeading: 'Split-bill threshold estimate',
      weixinSplitBody: 'Separate transactions of RMB 200 or less:',
      weixinSplitWarn: 'Only split when buying genuinely separate items and the merchant agrees; never violate checkout rules or trigger bank fraud blocks.',
      alipayHeading: 'Alipay (live official rate unverified here)',
      alipayUnverifiedText: 'Live overseas-card fee schedule is not verified in Go2China’s dataset. Check the fee line inside Alipay before confirming payment, or enable the optional custom simulation above.',
      alipaySimLabel: 'Custom simulation (NOT official)',
      bankFxResultLabel: 'Est. bank FX fee',
      totalEstimateLabel: 'Estimated total',
      disclaimerHeading: 'Factual honesty & fee disclaimer',
      disclaimerBody:
        'Only Tenpay’s Weixin Pay international card rule page is verified in Go2China’s current source set. Discounts, issuer FX markups, dynamic currency conversion and app policy updates can change the final charge at checkout. Always read the live checkout screen before confirming.',
      checklistHeading: 'Pre-trip China payment readiness checklist',
      checklistDesc: 'Runs 100% locally in your browser with zero tracking or server uploads.',
      checklistProgressSuffix: 'completed',
      checklistItems: [
        'Register WeChat and Alipay with your home or +86 phone number and link an overseas card (Visa, Mastercard, UnionPay, Amex, JCB, Diners or Discover).',
        'Complete card-issuer verification before flying so you do not fail SMS/app 2FA at arrival.',
        'Pack at least one physical bank card for merchants displaying card logos and ATM withdrawals.',
        'Bring or exchange a modest amount of RMB cash (small notes) at banks, airports or licensed counters.',
        'Check your bank’s overseas transaction fee and daily spending cap (note RMB 200 is a fee threshold, not a spending limit).',
        'Check city-specific metro rules before landing (e.g. Beijing gate tap vs Shanghai/Shenzhen service centers).',
      ],
      tableHeading: 'Verified Weixin Pay fee examples vs Alipay verification status',
      tableHeaders: ['Purchase (RMB)', 'Weixin Pay app fee (Tenpay)', 'Effective %', 'Alipay live fee'],
      tableNote: 'Note: Departure tax refunds apply from RMB 200 spent at a registered tax-refund shop on the same day (since 26 April 2025).',
      relatedGuideLabel: 'Read the full Alipay & Weixin Pay guide',
      relatedGuideDesc: 'Official sources, card logos, ATM exchange and RMB 200 departure tax refund thresholds.',
      faqs: [
        {
          q: 'Is the 3% Weixin Pay fee charged on the whole bill or only the part above RMB 200?',
          a: 'Per Tenpay’s verified rule, above RMB 200 the standard fee is 3% of the FULL purchase amount — not just the excess above RMB 200. For example, RMB 201 incurs RMB 6.03.',
        },
        {
          q: 'Why does Go2China not pre-fill a 3% fee for Alipay?',
          a: 'During our 2026-12-26 review, Go2China did not locate a live public Alipay rule page explicitly publishing mainland overseas-card consumer fees and limits. Instead of stating an unverified rate as fact, we let you enter your own simulation rate.',
        },
        {
          q: 'Is RMB 200 the maximum payment limit on Weixin Pay?',
          a: 'No. RMB 200 is only the Tenpay fee-waiver threshold. Actual payment limits depend on the app prompts and your issuing bank.',
        },
      ],
    },
    transit: {
      seoTitle: 'China High-Speed Train vs Flight Door-to-Door Calculator (14 Cities) — Go2China',
      seoDesc:
        'Compare realistic door-to-door travel times between high-speed rail and flights across China’s 14 core cities plus Hong Kong West Kowloon, including airport/station buffers.',
      eyebrow: 'Free route decision tool',
      heading: 'China high-speed train vs flight door-to-door estimator',
      answerFirst:
        'Looking only at flight duration hides 2.5–3.5 hours of outer-airport transfers, check-in and security queues. Pick one of 15 major corridors connecting Go2China’s 14 core cities (plus Guangzhou ↔ Hong Kong West Kowloon) to compare typical door-to-door ranges and see Lio’s default recommendation — with zero fabricated ticket prices.',
      corridorLabel: 'Intercity corridor',
      directionLabel: 'Travel direction',
      swapBtn: 'Reverse direction',
      bufferLabel: 'Arrival buffer at station / airport',
      bufferStandard: 'Standard (normal carry-on)',
      bufferRelaxed: 'Relaxed (+20 min extra cushion)',
      pickRailBadge: 'Lio default pick: High-speed rail',
      pickFlightBadge: 'Lio default pick: Flight',
      pickEitherBadge: 'Lio pick: Either (close call)',
      railLabel: 'High-speed rail (door-to-door)',
      flightLabel: 'Domestic / cross-border flight (door-to-door)',
      breakdownToHub: 'City → hub',
      breakdownBuffer: 'Security / check-in buffer',
      breakdownInTransit: 'Scheduled ride / flight',
      breakdownFromHub: 'Hub → city',
      faresNote: 'Fares are NOT estimated here — always confirm live fares and schedules on 12306 English and airlines before booking.',
      hkNote: 'Cross-border HK West Kowloon rule: both mainland and Hong Kong immigration happen at West Kowloon Station (co-location). Carry-on cap is 20 kg / 130 cm with no checked baggage (RMB 20/kg overweight).',
      reasonsLabel: 'Why this default pick',
      tradeoffLabel: 'Trade-off to watch',
      tableHeading: 'All 15 corridors: typical door-to-door planning ranges',
      tableHeaders: ['Corridor', 'Rail door-to-door', 'Flight door-to-door', 'Default pick', 'Key hubs'],
      disclaimerBody:
        'All durations above are typical planning ranges — NOT live timetables. Real travel times vary by hotel neighborhood, rush-hour traffic, station choice (e.g. Hongqiao vs Pudong, Shuangliu vs Tianfu), weather and holiday crowds.',
      relatedGuideLabel: 'Read the 12306 high-speed train & luggage guide',
      relatedGuideDesc: 'Passport verification, 20 kg / 130 cm luggage rules, refunds and West Kowloon immigration.',
      cityGuideLinkPrefix: 'City guide:',
      faqs: [
        {
          q: 'Why does high-speed rail often beat flying on 1–4 hour routes in China?',
          a: 'Train stations usually sit closer to downtown metro lines with shorter boarding buffers (roughly 30–45 minutes), whereas airports sit further out and typically require 90 minutes before departure plus baggage/exit transfers.',
        },
        {
          q: 'How do I book China high-speed trains with a foreign passport?',
          a: 'Verify your passport and book directly through the 12306 English website or app. Always bring the original passport you booked with and use manual inspection lanes at station gates if needed.',
        },
        {
          q: 'Does this tool show ticket prices?',
          a: 'No. Because rail and flight fares fluctuate dynamically, Go2China avoids hard-coding stale or estimated prices — check live fares on 12306 and airlines before committing.',
        },
      ],
    },
  },
  ja: {
    fee: {
      seoTitle: 'Alipay・Weixin Pay 海外カード手数料計算機（2026）— Go2China',
      seoDesc:
        'Weixin Pay（Tenpay公式）の200元以下免除・200元超は総額3%ルールを正確に計算。Alipayは未検証として任意シミュレーションに対応し、渡航前チェックリストも備えます。',
      eyebrow: '無料手数料計算ツール',
      heading: 'Alipay・Weixin Pay 海外カード手数料計算機',
      answerFirst:
        'Tenpay公式規定（2026-12-26確認）では、Weixin Payに連携した海外カードは1回200元以下なら手数料免除、200元を超えると決済総額の3%がかかります。Alipayの現行公式手数料は本データセットで未検証のため、下では任意のカスタム試算としてのみ表示します。',
      lastVerifiedLabel: 'Weixin Pay規定確認日',
      amountLabel: '1回の決済金額（人民元 ¥）',
      bankFxLabel: 'カード会社の海外事務手数料（%・任意）',
      bankFxHint: '不明な場合は 0 のままにしてください。',
      simToggleLabel: 'Alipay の任意シミュレーションを使う（ユーザー入力・公式規定ではありません）',
      simThresholdLabel: '試算用 免除しきい値（RMB ¥）',
      simRateLabel: '試算用 手数料率（%）',
      simHonestyNote: 'ユーザー入力の試算であり、Alipay公式の現行手数料を保証するものではありません。決済画面を必ず確認してください。',
      calcBtn: '手数料を計算する',
      weixinHeading: 'Weixin Pay（Tenpay公式確認済み）',
      weixinWaivedLabel: '手数料免除（200元以下）',
      weixinChargedLabel: '総額に対し 3% の標準手数料',
      weixinSplitHeading: '200元しきい値・分割決済の目安',
      weixinSplitBody: '200元以下の別会計に分ける場合：',
      weixinSplitWarn: '実際に別の商品・会計であり店舗が同意する場合のみ検討してください。規約違反やカード会社の不正検知には注意してください。',
      alipayHeading: 'Alipay（現行公式規定は本データ未検証）',
      alipayUnverifiedText: '現行の海外カード手数料規定は本データで未検証です。必ず決済画面の表示を確認するか、上の任意試算を有効にしてください。',
      alipaySimLabel: '任意シミュレーション（非公式）',
      bankFxResultLabel: 'カード会社為替手数料目安',
      totalEstimateLabel: '合計支払目安',
      disclaimerHeading: '情報の正確性・免責事項',
      disclaimerBody:
        '本データセットで公式確認済みのはTenpay（Weixin Pay）の規定のみです。実際の請求額はプロモーション割引・カード会社為替レート・アプリ改定により異なる場合があります。',
      checklistHeading: '渡航前の中国決済チェックリスト',
      checklistDesc: '外部送信・追跡ゼロでブラウザ内だけで完結します。',
      checklistProgressSuffix: '完了',
      checklistItems: [
        'WeChat・Alipayを海外または中国の番号で登録し、対応海外カードを連携する。',
        '渡航前にカード会社の本人認証テストを済ませておく。',
        'カード対応店やATMに備え、物理カードを1枚以上携行する。',
        '銀行・空港・正規両替所で少額の人民元現金（小額紙幣）を準備する。',
        'カード会社の海外事務手数料と利用上限を確認する（200元は決済上限ではなく手数料基準）。',
        '到着都市ごとの地下鉄支払い方式を確認する（北京のタッチ乗車 vs 上海・深圳の窓口等）。',
      ],
      tableHeading: 'Weixin Pay確認済み手数料例 vs Alipay確認状況',
      tableHeaders: ['決済額（RMB）', 'Weixin Pay 手数料（Tenpay）', '実質料率', 'Alipay 現行規定'],
      tableNote: '参考：離境退税（出国時税金還付）は同日・同一店舗200元以上から申請可能です（2025年4月26日改定）。',
      relatedGuideLabel: 'Alipay・Weixin Pay完全ガイドを読む',
      relatedGuideDesc: '対応カードブランド、現金両替、200元からの離境退税まとめ。',
      faqs: [
        {
          q: 'Weixin Payの3%手数料は200元を超えた分だけですか？',
          a: 'いいえ。Tenpay公式規定では200元を超えると決済総額に3%がかかります（例：201元なら6.03元）。',
        },
        {
          q: 'なぜAlipayの料率を最初から3%で入れていないのですか？',
          a: '2026-12-26の確認時点で現行の公式公開ページを確認できていないため、未検証の数字を公式事実のように表示しない方針です。',
        },
        {
          q: '200元は1回あたりの決済上限ですか？',
          a: 'いいえ、手数料免除のしきい値です。実際の上限はアプリおよびカード発行会社の規定に従います。',
        },
      ],
    },
    transit: {
      seoTitle: '中国14都市 高速鉄道 vs 飛行機 ドアツードア比較ツール — Go2China',
      seoDesc:
        '空港・駅への移動と保安検査バッファを含めた現実的なドアツードア所要時間を比較。主要15区間（広州↔香港西九龍含む）で Lio の推奨手段を提示。',
      eyebrow: '無料移動比較ツール',
      heading: '中国「高速鉄道 vs 飛行機」ドアツードア比較',
      answerFirst:
        '飛行時間だけで比べると空港移動・保安検査の2.5〜3.5時間を見落とします。主要14都市＋広州↔香港西九龍の15区間で、典型的なドアツードア所要時間レンジと Lio の基本おすすめを比較できます（運賃の推測値は載せません）。',
      corridorLabel: '移動区間',
      directionLabel: '出発・到着方向',
      swapBtn: '逆方向に入れ替え',
      bufferLabel: '出発前の余裕時間（バッファ）',
      bufferStandard: '標準（通常の機内持込荷物）',
      bufferRelaxed: 'ゆったり（+20分）',
      pickRailBadge: 'Lioの基本推奨：高速鉄道',
      pickFlightBadge: 'Lioの基本推奨：飛行機',
      pickEitherBadge: 'Lioの判断：どちらも近い',
      railLabel: '高速鉄道（ドアツードア）',
      flightLabel: '飛行機（ドアツードア）',
      breakdownToHub: '市街地 → 駅/空港',
      breakdownBuffer: '保安検査・搭乗余裕',
      breakdownInTransit: '乗車・飛行時間',
      breakdownFromHub: '駅/空港 → 市街地',
      faresNote: '運賃は変動するため本ツールでは記載していません。12306英語版および各航空会社で最新運賃をご確認ください。',
      hkNote: '香港西九龍ルール：広深港高速鉄道の出入境手続きは西九龍駅でまとめて実施（一地両検）。無料手荷物は20kg / 130cmまで、預け荷物サービスなし（超過20元/kg）。',
      reasonsLabel: 'この選択の理由',
      tradeoffLabel: '注意点・トレードオフ',
      tableHeading: '全15区間のドアツードア目安一覧',
      tableHeaders: ['区間', '高速鉄道（目安）', '飛行機（目安）', '基本推奨', '主な駅・空港'],
      disclaimerBody:
        'すべての時間は計画用の典型レンジであり、リアルタイム時刻表ではありません。宿泊地・渋滞・天候・連休混雑により変わります。',
      relatedGuideLabel: '12306新幹線・荷物ルールガイドを読む',
      relatedGuideDesc: 'パスポート認証、20kg/130cm規定、西九龍駅の手続き解説。',
      cityGuideLinkPrefix: '都市ガイド：',
      faqs: [
        {
          q: '中国ではなぜ1〜4時間区間なら高速鉄道が速くなりやすいのですか？',
          a: '鉄道駅は市街地寄りで地下鉄直結が多く搭乗前の余裕も短め（30〜45分目安）な一方、空港は郊外にあり90分前到着や移動時間が重なるためです。',
        },
        {
          q: '外国パスポートで高速鉄道を予約する方法は？',
          a: '12306の公式サイト/アプリ（英語版）でパスポート認証・予約を行い、乗車時は予約に使ったパスポート原本を携帯してください。',
        },
        {
          q: '料金の比較はできないのですか？',
          a: '価格が日々変動するため、不正確な目安を載せない方針です。12306および各航空会社の公式検索をご利用ください。',
        },
      ],
    },
  },
  ko: {
    fee: {
      seoTitle: '알리페이·위챗페이 해외카드 수수료 계산기 (2026) — Go2China',
      seoDesc:
        '위챗페이(Tenpay 공식) 200위안 이하 면제·초과 시 전액 3% 규정을 정확히 계산하고, 알리페이는 미검증 항목으로 사용자 시뮬레이션을 제공합니다.',
      eyebrow: '무료 수수료 계산기',
      heading: '알리페이 · 위챗페이 해외카드 수수료 계산기',
      answerFirst:
        'Tenpay 공식 규정(2026-12-26 확인) 기준 위챗페이에 등록한 해외카드는 1회 200위안 이하 수수료 면제, 200위안 초과 시 결제 전액의 3%가 부과됩니다. 알리페이의 최신 해외카드 수수료 페이지는 현재 검증 데이터셋에 없으므로 아래에서 사용자 입력 시뮬레이션으로만 비교합니다.',
      lastVerifiedLabel: '위챗페이 규정 확인일',
      amountLabel: '1회 결제 금액 (위안 RMB ¥)',
      bankFxLabel: '카드사 해외결제 수수료 (%) — 선택',
      bankFxHint: '잘 모르면 0으로 두세요.',
      simToggleLabel: '알리페이 가상 시뮬레이션 켜기 (사용자 입력·공식 규정 아님)',
      simThresholdLabel: '가상 면제 기준 (RMB ¥)',
      simRateLabel: '가상 수수료율 (%)',
      simHonestyNote: '사용자 입력 시뮬레이션일 뿐 알리페이 공식 최신 수수료가 아닙니다. 결제 화면을 꼭 확인하세요.',
      calcBtn: '수수료 계산하기',
      weixinHeading: '위챗페이 (Tenpay 공식 검증)',
      weixinWaivedLabel: '수수료 면제 (200위안 이하)',
      weixinChargedLabel: '전액에 대해 3% 표준 수수료',
      weixinSplitHeading: '200위안 기준 분할 결제 추정',
      weixinSplitBody: '200위안 이하 개별 결제 시:',
      weixinSplitWarn: '실제로 별도 품목이고 가맹점이 동의할 때만 분할하세요. 결제 규정 위반 및 카드 부정사용 차단에 유의하세요.',
      alipayHeading: '알리페이 (현행 공식 요율 미검증)',
      alipayUnverifiedText: '현재 검증 데이터에 알리페이 실시간 해외카드 수수료 페이지가 없습니다. 결제 전 앱 화면의 수수료 표시를 확인하거나 위 가상 시뮬레이션을 켜세요.',
      alipaySimLabel: '가상 시뮬레이션 (비공식)',
      bankFxResultLabel: '카드사 수수료 추정',
      totalEstimateLabel: '예상 총 결제액',
      disclaimerHeading: '사실 투명성 및 수수료 안내',
      disclaimerBody:
        '현재 Go2China가 공식 검증한 수수료 규정은 Tenpay(위챗페이)뿐입니다. 할인, 카드사 환전 수수료 및 정책 변경에 따라 실제 청구액은 달라질 수 있습니다.',
      checklistHeading: '출국 전 중국 결제 준비 체크리스트',
      checklistDesc: '서버 전송이나 추적 없이 브라우저에서만 작동합니다.',
      checklistProgressSuffix: '완료',
      checklistItems: [
        '위챗·알리페이를 해외 또는 중국 번호로 가입하고 해외카드를 등록한다.',
        '출국 전 카드사 본인인증 테스트를 완료한다.',
        '카드 가맹점 및 ATM 인출에 대비해 실물 카드를 챙긴다.',
        '은행·공항·공인 환전소에서 소액 위안화 현금을 준비한다.',
        '카드사의 해외결제 수수료와 일일 한도를 확인한다(200위안은 결제 한도가 아닌 수수료 기준).',
        '도착 도시별 지하철 결제 방식을 확인한다(베이징 개찰구 탭 vs 상하이·선전 고객센터 등).',
      ],
      tableHeading: '위챗페이 검증 예시 vs 알리페이 검증 상태',
      tableHeaders: ['결제액(RMB)', '위챗페이 앱 수수료(Tenpay)', '실질 비율', '알리페이 현행 요율'],
      tableNote: '참고: 출국 세금 환급(리징퇴세)은 당일 동일 매장 200위안 이상 구매 시 가능합니다(2025년 4월 26일부터).',
      relatedGuideLabel: '알리페이·위챗페이 전체 가이드 보기',
      relatedGuideDesc: '지원 카드 브랜드, 현금 환전, 200위안 세금 환급 기준 정리.',
      faqs: [
        {
          q: '위챗페이 3% 수수료는 200위안 초과분만 부과되나요?',
          a: '아니요. Tenpay 공식 규정상 200위안 초과 시 결제 전액에 3%가 부과됩니다(예: 201위안 → 6.03위안).',
        },
        {
          q: '왜 알리페이 기본값으로 3%를 넣지 않나요?',
          a: '2026-12-26 검토 시점에 최신 공식 공개 수수료 페이지를 확인하지 못해, 미검증 수치를 사실처럼 제시하지 않기 위함입니다.',
        },
        {
          q: '200위안이 1회 결제 한도인가요?',
          a: '아니요. 수수료 면제 기준선일 뿐 실제 한도는 앱과 카드 발급사 규정에 따릅니다.',
        },
      ],
    },
    transit: {
      seoTitle: '중국 14개 도시 고속철도 vs 항공편 도어투도어 비교기 — Go2China',
      seoDesc:
        '공항·역 이동과 보안검색 대기시간까지 포함한 현실적 도어투도어 소요 시간을 주요 15개 구간(광저우↔홍콩 서구룡 포함)에서 비교합니다.',
      eyebrow: '무료 이동 비교 도구',
      heading: '중국 고속철도 vs 항공편 도어투도어 비교',
      answerFirst:
        '비행 시간만 보면 공항 이동과 체크인 2.5~3.5시간이 빠집니다. 14개 핵심 도시와 광저우↔홍콩 서구룡 15개 구간에서 대표적인 도어투도어 소요 시간과 Lio의 기본 추천을 비교해 보세요(추정 요금 미포함).',
      corridorLabel: '이동 구간',
      directionLabel: '방향',
      swapBtn: '방향 바꾸기',
      bufferLabel: '출발 전 여유 버퍼',
      bufferStandard: '표준 (일반 수하물)',
      bufferRelaxed: '여유 (+20분)',
      pickRailBadge: 'Lio 기본 추천: 고속철도',
      pickFlightBadge: 'Lio 기본 추천: 항공편',
      pickEitherBadge: 'Lio 판단: 비슷함',
      railLabel: '고속철도 (도어투도어)',
      flightLabel: '항공편 (도어투도어)',
      breakdownToHub: '도심 → 역/공항',
      breakdownBuffer: '보안·체크인 대기',
      breakdownInTransit: '이동·비행 시간',
      breakdownFromHub: '역/공항 → 도심',
      faresNote: '요금은 변동되므로 이곳에 추정 가격을 적지 않습니다. 12306 영문판과 항공사에서 실시간 요금을 확인하세요.',
      hkNote: '홍콩 서구룡 규칙: 본토·홍콩 출입경 심사를 모두 서구룡역에서 진행(일지양검). 기내 반입 20kg / 130cm 한도이며 위탁수하물 불가(초과 20위안/kg).',
      reasonsLabel: '추천 이유',
      tradeoffLabel: '주의할 점',
      tableHeading: '전체 15개 구간 도어투도어 계획 범위',
      tableHeaders: ['구간', '고속철도(범위)', '항공편(범위)', '기본 추천', '주요 허브'],
      disclaimerBody:
        '모든 시간은 계획용 대표 범위이며 실시간 시간표가 아닙니다. 숙소 위치, 교통 체증, 기상 및 성수기 혼잡에 따라 달라집니다.',
      relatedGuideLabel: '12306 고속철도·수하물 가이드 보기',
      relatedGuideDesc: '여권 인증, 20kg/130cm 한도, 환불 및 서구룡 출입경 안내.',
      cityGuideLinkPrefix: '도시 가이드:',
      faqs: [
        {
          q: '중국에서 1~4시간 거리는 왜 고속철도가 유리한 경우가 많나요?',
          a: '기차역은 도심 지하철 접근성이 높고 대기시간이 짧은 반면, 공항은 외곽에 위치해 체크인·이동 시간이 길기 때문입니다.',
        },
        {
          q: '외국인 여권으로 중국 고속철도를 어떻게 예매하나요?',
          a: '12306 영문 웹사이트 또는 앱에서 여권 인증 후 예매하고, 탑승 시 원본 여권을 반드시 지참하세요.',
        },
        {
          q: '요금도 비교할 수 있나요?',
          a: '실시간 변동이 커서 오래된 추정 가격을 표시하지 않습니다. 12306과 항공사 공식 채널에서 직접 확인하세요.',
        },
      ],
    },
  },
  ...TOOLS_W3_UI_EXTRA,
};
