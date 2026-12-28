// 9-language UI copy for Build 110 micro-tools:
//   1) Large-Type Chinese Taxi Address Card Generator (/tools/chinese-taxi-address-card)
//   2) China 11% Departure Tax Refund Calculator (/tools/china-tax-refund-calculator)
//   3) China eSIM Lock / Mainland CH/A & Roaming Checker (/tools/china-esim-compatibility-checker)
//   4) Standalone Chinese Food Allergy & Halal Card Builder (/tools/chinese-allergy-halal-card)
import type { ToolLocale } from './guides-types';
import { TOOLS_B110_UI_EXTRA } from './tools-b110-ui-extra';

export interface TaxiToolUi {
  seoTitle: string;
  seoDesc: string;
  eyebrow: string;
  heading: string;
  answerFirst: string;
  presetLabel: string;
  customOption: string;
  destZhLabel: string;
  destZhPlaceholder: string;
  pinyinLabel: string;
  pinyinPlaceholder: string;
  addressZhLabel: string;
  addressZhPlaceholder: string;
  refEnLabel: string;
  refEnPlaceholder: string;
  phrasesLabel: string;
  phraseLabels: Record<string, string>;
  piiNoticeHeading: string;
  piiNoticeBody: string;
  piiDetectedWarn: string;
  showFullBtn: string;
  flipBtn: string;
  closeBtn: string;
  emptyPreview: string;
  tableHeading: string;
  tableHeaders: string[];
  relatedGuideLabel: string;
  relatedGuideDesc: string;
  faqs: Array<{ q: string; a: string }>;
}

export interface TaxRefundToolUi {
  seoTitle: string;
  seoDesc: string;
  eyebrow: string;
  heading: string;
  answerFirst: string;
  lastVerifiedLabel: string;
  amountLabel: string;
  rateLabel: string;
  rate11Label: string;
  rate8Label: string;
  agencyFeeLabel: string;
  agencyFeeHint: string;
  modeLabel: string;
  modeStandard: string;
  modeInstant: string;
  payoutLabel: string;
  payoutTransfer: string;
  payoutCash: string;
  calcBtn: string;
  eligibleBadge: string;
  belowMinBadge: string;
  grossLabel: string;
  agencyFeeResultLabel: string;
  netRefundLabel: string;
  effectiveRateLabel: string;
  payoutStatusCashOk: string;
  payoutStatusTransferOnly: string;
  inspectionMandatoryNote: string;
  inspectionRandomNote: string;
  instantWarningNote: string;
  belowMinHint: string;
  checklistHeading: string;
  checklistItems: string[];
  disclaimerHeading: string;
  disclaimerBody: string;
  tableHeading: string;
  tableHeaders: string[];
  relatedGuideLabel: string;
  relatedGuideDesc: string;
  faqs: Array<{ q: string; a: string }>;
}

export interface EsimToolUi {
  seoTitle: string;
  seoDesc: string;
  eyebrow: string;
  heading: string;
  answerFirst: string;
  deviceLabel: string;
  deviceOptions: Record<string, string>;
  lockLabel: string;
  lockOptions: Record<string, string>;
  smsLabel: string;
  smsNo: string;
  smsYes: string;
  tripDaysLabel: string;
  usageLabel: string;
  usageOptions: Record<string, string>;
  homeDailyLabel: string;
  esimPackLabel: string;
  pricingHonestyNote: string;
  checkBtn: string;
  recommendedDataLabel: string;
  roamingTotalLabel: string;
  esimEstimateLabel: string;
  savingsLabel: string;
  verdicts: Record<
    string,
    { badge: string; title: string; body: string; nextStep: string }
  >;
  plus86Heading: string;
  plus86Body: string;
  lockStepsHeading: string;
  lockSteps: string[];
  disclaimerHeading: string;
  disclaimerBody: string;
  tableHeading: string;
  tableHeaders: string[];
  tableRows: string[][];
  relatedGuideLabel: string;
  relatedGuideDesc: string;
  faqs: Array<{ q: string; a: string }>;
}

export interface AllergyHalalToolUi {
  seoTitle: string;
  seoDesc: string;
  eyebrow: string;
  heading: string;
  answerFirst: string;
  allergensGroupLabel: string;
  halalDietGroupLabel: string;
  prefsGroupLabel: string;
  itemLabels: Record<string, string>;
  severeToggle: string;
  showFullBtn: string;
  flipBtn: string;
  downloadPngBtn: string;
  clearBtn: string;
  closeBtn: string;
  emptyState: string;
  emergencyLineNote: string;
  safetyHeading: string;
  safetyBody: string;
  tableHeading: string;
  tableHeaders: string[];
  relatedGuideLabel: string;
  relatedGuideDesc: string;
  faqs: Array<{ q: string; a: string }>;
}

export interface ToolsB110Bundle {
  taxi: TaxiToolUi;
  taxRefund: TaxRefundToolUi;
  esim: EsimToolUi;
  allergyHalal: AllergyHalalToolUi;
}

export const TOOLS_B110_UI: Record<ToolLocale, ToolsB110Bundle> = {
  en: {
    taxi: {
      seoTitle: 'Free Large-Type Chinese Taxi Address Card Generator — Go2China',
      seoDesc:
        'Generate full-screen Simplified Chinese + Pinyin taxi address cards to show drivers in China. Works offline, 100% browser-local, with built-in zero-PII privacy reminders.',
      eyebrow: 'Free street communication tool',
      heading: 'Large-type Chinese taxi address card generator',
      answerFirst:
        'Pick a major landmark or enter your hotel’s public Chinese name and street address to render a high-contrast Simplified Chinese + Pinyin driver card you can flip full-screen in any taxi. Everything stays 100% in your browser — never enter room numbers, passport numbers, or personal phone numbers.',
      presetLabel: 'Quick destination preset (optional)',
      customOption: 'Custom destination (enter below)',
      destZhLabel: 'Destination name in Chinese (Simplified)',
      destZhPlaceholder: 'e.g. 上海外滩（中山东一路）or your hotel Chinese name',
      pinyinLabel: 'Pinyin pronunciation (optional)',
      pinyinPlaceholder: 'e.g. Shànghǎi Wàitān',
      addressZhLabel: 'Chinese street address / nearest cross-street',
      addressZhPlaceholder: 'e.g. 上海市黄浦区中山东一路',
      refEnLabel: 'English reference (for yourself)',
      refEnPlaceholder: 'e.g. The Bund, Shanghai',
      phrasesLabel: 'Add polite Chinese driver phrases',
      phraseLabels: {
        meter: 'Please use the meter (请打表)',
        receipt: 'Receipt please (需要发票)',
        'drop-ahead': 'Drop me just ahead (前面路口停)',
        trunk: 'Open trunk for luggage (开后备箱)',
        ac: 'Turn on A/C (开空调)',
      },
      piiNoticeHeading: 'Zero-PII privacy reminder',
      piiNoticeBody:
        'Only enter public place or hotel street addresses. NEVER type your room number, passport number, booking confirmation code, or personal phone number onto a card shown to strangers.',
      piiDetectedWarn:
        'Privacy check: your text appears to contain a room number, phone number, email or ID code. Remove personal details before showing this card.',
      showFullBtn: 'Show full-screen to driver',
      flipBtn: 'Flip 180°',
      closeBtn: 'Close',
      emptyPreview: 'Select a preset or type a Chinese destination above to preview your driver card.',
      tableHeading: 'Popular mainland China taxi destinations (Chinese + Pinyin)',
      tableHeaders: ['City', 'Destination (EN)', 'Chinese (Show Driver)', 'Pinyin', 'Address'],
      relatedGuideLabel: 'Read the full DiDi, Taxi & Metro guide',
      relatedGuideDesc: 'Airport taxi queues, meter etiquette, DiDi English mini-program and metro tips.',
      faqs: [
        {
          q: 'Why do Chinese taxi drivers prefer large Simplified Chinese text over English addresses?',
          a: 'Most mainland taxi navigation systems search in Simplified Chinese characters, and English hotel names often differ from the registered Chinese building name.',
        },
        {
          q: 'Does Go2China save or upload the hotel address I type here?',
          a: 'No. The card renders 100% locally in your browser with zero server transmission. Still, avoid entering room numbers, phone numbers, or passport details.',
        },
        {
          q: 'Can I ask a driver to use the meter in China?',
          a: 'Yes. Licensed taxis in mainland China are required to use the meter; ticking "Please use the meter (请打表)" adds a polite request to your card.',
        },
      ],
    },
    taxRefund: {
      seoTitle: 'China 11% Departure Tax Refund Calculator (2025–2026 Rules) — Go2China',
      seoDesc:
        'Calculate your net China departure tax refund under the RMB 200 threshold, 11% / 8% VAT refund rates, 2% agency handling fee, RMB 20,000 cash cap and Customs inspection rules.',
      eyebrow: 'Free tax-free calculator',
      heading: 'China 11% departure tax refund calculator',
      answerFirst:
        'Under China’s updated departure tax refund rules (verified 2026-12-26), overseas visitors staying ≤ 183 consecutive days can claim tax refunds starting from RMB 200 spent on the same day at a registered tax-refund shop. Most general retail goods qualify for an 11% gross refund minus a typical 2% agency handling fee (about 9% net), with cash payouts capped at RMB 20,000.',
      lastVerifiedLabel: 'Rules verified',
      amountLabel: 'Same-day purchase amount at one tax-refund shop (RMB ¥)',
      rateLabel: 'Applicable VAT refund rate',
      rate11Label: '11% standard (most retail goods taxed at 13% VAT)',
      rate8Label: '8% reduced (goods taxed at 9% VAT)',
      agencyFeeLabel: 'Tax refund agency handling fee (%)',
      agencyFeeHint: 'Typically 2% of the tax-inclusive invoice amount; adjust if your port agency quotes differently.',
      modeLabel: 'Refund channel',
      modeStandard: 'Standard airport / port refund (depart within 90 days)',
      modeInstant: 'Refund-upon-purchase / 即买即退 in-store (depart within 28 days)',
      payoutLabel: 'Preferred payout format',
      payoutTransfer: 'Bank transfer / Card / Alipay (no RMB 20,000 cap)',
      payoutCash: 'RMB cash (allowed up to RMB 20,000 net refund)',
      calcBtn: 'Calculate net refund',
      eligibleBadge: 'Eligible for departure tax refund',
      belowMinBadge: 'Below RMB 200 minimum threshold',
      grossLabel: 'Gross VAT refund',
      agencyFeeResultLabel: 'Est. agency handling fee',
      netRefundLabel: 'Estimated net refund to you',
      effectiveRateLabel: 'Effective net rate',
      payoutStatusCashOk: 'Cash or bank transfer / Alipay both allowed (net refund ≤ RMB 20,000).',
      payoutStatusTransferOnly: 'Net refund exceeds RMB 20,000 cash cap — must be paid via bank transfer / card / Alipay.',
      inspectionMandatoryNote: 'Customs inspection rule (from 1 July 2026): purchase ≥ RMB 10,000 requires mandatory Customs physical inspection BEFORE checking luggage.',
      inspectionRandomNote: 'Customs inspection rule (from 1 July 2026): purchases under RMB 10,000 are subject to random inspection — still keep goods unused and handy BEFORE checking bags.',
      instantWarningNote: 'Instant Refund (即买即退) warning: requires a credit-card pre-authorization hold and departure via the agreed port within 28 days. Do NOT mail/ship tax-refund items separately before Customs stamps your form, or the pre-auth hold will be charged.',
      belowMinHint: 'Spend at least RMB 200 in the same registered shop on the same day to qualify.',
      checklistHeading: 'Airport Customs & tax refund step-by-step checklist',
      checklistItems: [
        'Ask for the official Tax Refund Application Form (离境退税申请单) and VAT invoice (发票) at a shop displaying the "Tax Free" sign.',
        'Keep all items unopened and unused; present goods + passport + forms to Airport Customs BEFORE checking in luggage.',
        'For "Refund-upon-purchase" (即买即退), never ship the goods via courier beforehand — Customs must verify them at your departure port within 28 days.',
        'After Customs stamps your form, pass security and collect your refund (cash ≤ RMB 20,000 or card/Alipay/bank transfer) at the airside refund counter.',
      ],
      disclaimerHeading: 'Official tax policy disclaimer',
      disclaimerBody:
        'Planning estimate only — not tax or legal advice. Eligibility, participating stores, handling fees and Customs inspection rules are determined solely by the State Taxation Administration, China Customs and licensed refund agencies.',
      tableHeading: 'China 11% tax refund examples (2% typical agency fee → 9% net)',
      tableHeaders: ['Purchase (RMB)', '11% Gross Refund', '2% Agency Fee', 'Est. Net Refund (9%)', 'Payout Rule'],
      relatedGuideLabel: 'Read the Alipay, Cash & Tax Refund guide',
      relatedGuideDesc: 'Official State Taxation Administration notices, payment rules and cash tips.',
      faqs: [
        {
          q: 'Why do I usually receive ~9% instead of 11% on China departure tax refunds?',
          a: 'Although the standard gross refund rate for 13%-VAT retail goods is 11%, licensed refund agencies typically deduct a 2% handling fee on the tax-inclusive purchase price, leaving about 9% net.',
        },
        {
          q: 'Can I use SF Express or mail my purchases home and still get a tax refund?',
          a: 'No. Tax-refund goods must be carried with you (or in accompanied checked luggage verified by Customs before drop-off) when you personally depart mainland China.',
        },
        {
          q: 'What is the maximum cash tax refund in China?',
          a: 'Since 26 April 2025, the cash refund cap is RMB 20,000. Any refund above RMB 20,000 must be paid via bank transfer, card or supported digital wallet.',
        },
      ],
    },
    esim: {
      seoTitle: 'China eSIM Lock, Mainland CH/A & Roaming Cost Checker — Go2China',
      seoDesc:
        'Check if your iPhone or Android supports China travel eSIM before paying — catches carrier locks and Mainland CH/A dual-SIM phones with airport physical SIM, pocket Wi-Fi and +86 SMS guidance.',
      eyebrow: 'Free connectivity pre-check',
      heading: 'China eSIM compatibility, lock check & roaming estimator',
      answerFirst:
        'The #1 reason travel eSIMs fail in China is buying before checking two hardware traps: carrier installment locks (common on US phones) and Mainland China (CH/A) or Hong Kong/Macao dual-physical-SIM iPhones. Run this 10-second check first, see your exact fallback (airport physical SIM, pocket Wi-Fi or +86 number), and compare your home carrier’s roaming pass against an eSIM estimate.',
      deviceLabel: '1. Phone model & region where bought',
      deviceOptions: {
        iphone_intl_esim: 'iPhone bought in US / Europe / UK / AU / JP / KR (XS or newer)',
        iphone_cn_mainland: 'iPhone bought in Mainland China (Model ends in CH/A)',
        iphone_hk_macao: 'iPhone bought in Hong Kong / Macao (Model ends in ZA/A)',
        android_esim: 'Unlocked Android with eSIM / EID (Pixel, Galaxy S20+/Z, global models)',
        other_no_esim: 'Older phone / Android without eSIM (no EID shown)',
      },
      lockLabel: '2. Carrier lock status',
      lockOptions: {
        unlocked: 'Unlocked (“No SIM restrictions” in Settings)',
        locked: 'Carrier-locked (active installment / contract lock)',
        unsure: 'Not sure yet',
      },
      smsLabel: '3. Do you also need a +86 mainland Chinese SMS number?',
      smsNo: 'No — data only (WeChat & Alipay work with overseas phone numbers)',
      smsYes: 'Yes — I need +86 SMS for local delivery, queues or mainland apps',
      tripDaysLabel: 'Trip length in mainland China (days)',
      usageLabel: 'Estimated daily mobile data use',
      usageOptions: {
        light: 'Light (0.5 GB/day — maps, chat, cards)',
        standard: 'Standard (1.0 GB/day — maps, translation, browsing)',
        heavy: 'Heavy (2.0 GB/day — hotspot, video calls, social uploads)',
      },
      homeDailyLabel: 'Your home carrier roaming pass (USD / day — editable)',
      esimPackLabel: 'Quoted travel eSIM / SIM pack total (USD — editable)',
      pricingHonestyNote:
        'User-editable planning comparison only. Go2China does not publish unverified third-party carrier prices — enter your own carrier’s daily pass and eSIM quote.',
      checkBtn: 'Check compatibility & compare',
      recommendedDataLabel: 'Recommended data pack (trip + 1 buffer day)',
      roamingTotalLabel: 'Est. home-carrier roaming',
      esimEstimateLabel: 'Your eSIM / SIM pack input',
      savingsLabel: 'Estimated difference',
      verdicts: {
        esim_ready: {
          badge: 'eSIM Ready',
          title: 'Your unlocked phone should support a China travel eSIM',
          body: 'Confirm an EID appears in Settings before buying, install over Wi-Fi prior to departure, and toggle Data Roaming ON for the travel eSIM after landing.',
          nextStep: 'Tip: keep your home SIM active for bank 2FA SMS (with home data roaming OFF) while using the travel eSIM for data.',
        },
        esim_verify_lock_first: {
          badge: 'Verify Lock Before Paying',
          title: 'Do NOT buy an eSIM until you confirm “No SIM restrictions”',
          body: 'An installment-locked phone will reject both travel eSIM QR codes and mainland airport SIM cards. Follow the 10-second check below before spending money.',
          nextStep: 'If Settings shows “SIM locked”, contact your home carrier for an unlock or plan on pocket Wi-Fi / home roaming.',
        },
        blocked_carrier_locked: {
          badge: 'Carrier-Locked · Do Not Buy eSIM',
          title: 'A carrier-locked phone cannot install a travel eSIM OR local SIM',
          body: 'Skip buying third-party eSIMs or mainland physical SIMs while locked — they will fail activation on arrival.',
          nextStep: 'Fallback options: (1) ask your carrier to unlock before flying; (2) rent an airport pocket Wi-Fi router; or (3) use your home carrier’s international roaming pass.',
        },
        blocked_mainland_cn_no_esim: {
          badge: 'Mainland CH/A · Use Physical SIM',
          title: 'Mainland China (CH/A) iPhones use dual physical Nano-SIMs (no standard eSIM)',
          body: 'Do not buy an eSIM QR code for a CH/A handset unless Settings → Cellular explicitly shows “Add eSIM”. Instead, use your second physical SIM tray.',
          nextStep: 'Best fallback: pick up an official tourist physical SIM (includes +86 number + data) at China Telecom / China Mobile / China Unicom airport counters with your original passport, or rent airport pocket Wi-Fi.',
        },
        blocked_hk_dual_sim_check: {
          badge: 'HK/Macao ZA/A · Check Settings First',
          title: 'Most Hong Kong / Macao iPhones are dual physical SIM without eSIM',
          body: 'Check Settings → Cellular for “Add eSIM” (supported only on select models such as XS, 12 mini, 13 mini or SE). Otherwise use your second physical SIM slot.',
          nextStep: 'Fallback: official airport physical tourist SIM (with passport) or licensed HK–Mainland physical dual-number SIM.',
        },
        blocked_no_esim_hardware: {
          badge: 'No eSIM Hardware · Physical SIM / Wi-Fi',
          title: 'Use an official airport physical tourist SIM or pocket Wi-Fi',
          body: 'Without eSIM (EID) hardware, install a physical SIM card once you land if your phone is unlocked.',
          nextStep: 'Bring your original passport to official China Telecom / China Mobile / China Unicom airport counters for a tourist SIM with data and a +86 number.',
        },
      },
      plus86Heading: 'Need a +86 Chinese SMS number?',
      plus86Body:
        'Most travel eSIMs are data-only. Remember: WeChat/Weixin Pay and Alipay work with overseas phone numbers. If you specifically need +86 SMS (for local delivery or mainland-only mini-programs), get a real-name registered tourist physical SIM with your passport at China Telecom, China Mobile or China Unicom airport offices, or use a licensed HK–Mainland carrier dual-number service (complete official real-name ID strictly with the licensed carrier).',
      lockStepsHeading: '10-second compatibility check on your phone',
      lockSteps: [
        'iPhone: open Settings → General → About → Carrier Lock. It must read “No SIM restrictions”.',
        'iPhone: check Settings → Cellular (Mobile Service) for an “Add eSIM” button and verify an EID number appears in About.',
        'Android: dial *#06# to see if an EID barcode/number appears, and confirm SIM unlock status with your carrier.',
      ],
      disclaimerHeading: 'Honest connectivity boundaries',
      disclaimerBody:
        'Hardware support and carrier policies vary by exact SKU and OS release. Always confirm compatibility with your handset maker and plan terms directly with your chosen carrier or official mainland telecom counter. Go2China does not guarantee access to specific third-party websites.',
      tableHeading: 'Mainland China connectivity options compared',
      tableHeaders: ['Option', 'Works if locked?', 'Mainland +86 SMS?', 'Requires passport office?', 'Best fit'],
      tableRows: [
        ['Travel eSIM (pre-trip)', 'No (must be unlocked + EID)', 'Usually data-only', 'No (check provider terms)', 'Unlocked intl iPhone / Pixel wanting instant data'],
        ['Official airport physical tourist SIM', 'No (must be unlocked)', 'Yes (+86 calls & SMS)', 'Yes — original passport at carrier desk', 'CH/A dual-SIM phones or travelers needing +86 SMS'],
        ['Airport pocket Wi-Fi router', 'Yes (connects over Wi-Fi)', 'No', 'No (deposit / counter pickup)', 'Carrier-locked phones or families sharing 1 connection'],
        ['Home-carrier roaming pass', 'Yes', 'No (keeps home number)', 'No', 'Short 2–4 day business trips or locked phones'],
      ],
      relatedGuideLabel: 'Read the China SIM, eSIM & Mobile Data guide',
      relatedGuideDesc: 'Official gov.cn guidance for passport SIM registration and managing limited mobile data.',
      faqs: [
        {
          q: 'Why can’t my Mainland China iPhone (CH/A) install a travel eSIM?',
          a: 'Mainland China iPhones are manufactured with dual physical Nano-SIM slots rather than standard eSIM hardware. Use an official airport physical tourist SIM or pocket Wi-Fi instead.',
        },
        {
          q: 'Do I need a +86 phone number to use Alipay or WeChat Pay?',
          a: 'No. Both Alipay and WeChat/Weixin Pay support registration with overseas phone numbers and linking foreign Visa/Mastercard/Amex/JCB cards.',
        },
        {
          q: 'How do I know if my US iPhone is carrier-locked?',
          a: 'Open Settings → General → About → Carrier Lock. Only “No SIM restrictions” means unlocked; otherwise request an unlock from your carrier before flying.',
        },
      ],
    },
    allergyHalal: {
      seoTitle: 'Free Chinese Food Allergy, Halal & Vegetarian Card Builder — Go2China',
      seoDesc:
        'Build a free large-type Simplified Chinese + Pinyin food allergy, Halal, pork-free or vegetarian card to show restaurant staff in China. Offline-ready, zero upload, with China 120 emergency notice.',
      eyebrow: 'Free dietary communication card',
      heading: 'Chinese food allergy, Halal & dietary card builder',
      answerFirst:
        'Select from the 9 major allergens, Halal/no-pork rules, or vegetarian/vegan preferences to generate a large-type Simplified Chinese + Pinyin card for restaurant staff — plus full-screen flip and local PNG download. Communication aid ONLY: never a medical diagnosis or zero-cross-contamination guarantee. Mainland China emergency ambulance is 120.',
      allergensGroupLabel: '1. Nine major food allergens (high-caution)',
      halalDietGroupLabel: '2. Halal, pork-free & vegetarian / vegan rules',
      prefsGroupLabel: '3. Non-medical taste preferences (optional)',
      itemLabels: {
        peanut: 'Peanuts',
        treeNuts: 'Tree nuts',
        shellfish: 'Shellfish (shrimp/crab)',
        fish: 'Fish & fish sauce',
        egg: 'Eggs',
        milk: 'Dairy / milk',
        wheat: 'Wheat / gluten & soy sauce',
        soy: 'Soy & soy products',
        sesame: 'Sesame & sesame oil',
        halal: 'Strict Halal (清真)',
        noPork: 'No pork / no lard',
        vegetarian: 'Vegetarian (no meat/broth)',
        vegan: 'Vegan (no animal products)',
        noCilantro: 'No cilantro / coriander',
        noSpicy: 'No spicy / chili',
      },
      severeToggle: 'Add severe allergy / anaphylaxis emergency warning (China ambulance 120)',
      showFullBtn: 'Show full-screen to staff',
      flipBtn: 'Flip 180°',
      downloadPngBtn: 'Save PNG card (offline)',
      clearBtn: 'Clear selection',
      closeBtn: 'Close',
      emptyState: 'Select one or more allergens or dietary rules above to generate your Chinese card.',
      emergencyLineNote: 'Mainland China emergency medical ambulance: 120 (Police: 110).',
      safetyHeading: 'Mandatory safety redline — communication aid only',
      safetyBody:
        'This card is ONLY a language communication aid and is NEVER medical advice or a guarantee that a dish is allergen-free, Halal-certified, or free from cross-contamination. Shared woks, frying oil, soy sauce, oyster sauce, chicken/pork stock, and lard are extremely common in Chinese kitchens. If staff look uncertain or cannot confirm ingredients and cookware, do NOT eat the dish. For severe reactions in mainland China, call 120 immediately.',
      tableHeading: 'Hidden ingredients & Chinese kitchen terms to watch out for',
      tableHeaders: ['Item', 'Simplified Chinese', 'Pinyin', 'Common hidden sources in China'],
      relatedGuideLabel: 'Read the full Food Allergy & Diet Cards guide',
      relatedGuideDesc: 'Deep-dive on Chinese sauces, Halal signage (清真) and dining safety.',
      faqs: [
        {
          q: 'Does showing a Chinese allergy card guarantee my meal has zero cross-contamination?',
          a: 'No. Shared woks, oil, soy sauce, oyster sauce and meat broths make cross-contamination common. Treat the card as a conversation starter — if staff cannot confirm, choose another dish or restaurant.',
        },
        {
          q: 'How can Muslim travelers spot Halal restaurants in China?',
          a: 'Look for official green or white signage displaying the characters 清真 (Qīngzhēn), commonly found at Lanzhou beef noodle shops, Xinjiang and Ningxia restaurants. Always confirm directly with staff.',
        },
        {
          q: 'What is the emergency ambulance number in mainland China?',
          a: 'Call 120 for emergency medical ambulance anywhere in mainland China (and 110 for police). Do not dial 911 or 999.',
        },
      ],
    },
  },
  zh: {
    taxi: {
      seoTitle: '免费大字中文打车卡生成器（中文+拼音+防隐私泄露）— Go2China',
      seoDesc:
        '一键生成全屏高对比度简体中文与拼音打车出示卡，覆盖全国热门机场、高铁站与景区，100% 浏览器本地运行并内置零 PII 隐私提醒。',
      eyebrow: '免费街头沟通工具',
      heading: '大字中文打车地址卡生成器',
      answerFirst:
        '选择热门地标或输入酒店公开中文名称与街道地址，即可生成清晰醒目的简体中文 + 拼音全屏打车卡，支持 180° 翻转给司机阅读。全程在浏览器本地完成，请绝不要输入房号、护照号或个人手机号。',
      presetLabel: '快捷目的地预设（选填）',
      customOption: '自定义目的地（在下方输入）',
      destZhLabel: '目的地简体中文名称',
      destZhPlaceholder: '例如：上海外滩（中山东一路）或酒店公开中文名',
      pinyinLabel: '拼音读音（选填）',
      pinyinPlaceholder: '例如：Shànghǎi Wàitān',
      addressZhLabel: '中文街道地址 / 附近标志路口',
      addressZhPlaceholder: '例如：上海市黄浦区中山东一路',
      refEnLabel: '英文备注（供自己核对）',
      refEnPlaceholder: '例如：The Bund, Shanghai',
      phrasesLabel: '附加常用礼貌乘车短语',
      phraseLabels: {
        meter: '请打表，谢谢',
        receipt: '下车需要发票',
        'drop-ahead': '前面方便处停车即可',
        trunk: '请开后备箱放行李',
        ac: '请开空调',
      },
      piiNoticeHeading: '零 PII 隐私红线提示',
      piiNoticeBody:
        '仅填写公开景点名或酒店街道地址。严禁在出示卡中填写房间号、护照号、订单确认码或个人手机号，避免向陌生人泄露隐私。',
      piiDetectedWarn:
        '隐私检测提醒：您输入的内容疑似包含房号、手机号、邮箱或证件号，建议删除个人敏感信息后再向司机展示。',
      showFullBtn: '全屏出示给司机',
      flipBtn: '翻转 180°',
      closeBtn: '关闭',
      emptyPreview: '请选择上方预设或输入中文目的地，实时预览大字打车卡。',
      tableHeading: '中国大陆热门打车地标速查（中文 + 拼音）',
      tableHeaders: ['城市', '英文名', '中文（出示给司机）', '拼音', '公开地址'],
      relatedGuideLabel: '阅读滴滴、出租车与地铁完整指南',
      relatedGuideDesc: '机场打车排队、打表规则、滴滴英文版与多城地铁指引。',
      faqs: [
        { q: '为什么给中国出租车司机看大字简体中文最省心？', a: '国内车载导航均以简体中文检索，许多酒店的英文译名与中文注册楼名不一致，直接看中文地址最准确。' },
        { q: '输入的酒店地址会上传到服务器吗？', a: '不会，本工具 100% 在浏览器本地渲染，无任何服务器上传；同时请不要填写房号或手机号。' },
        { q: '可以礼貌要求司机打表吗？', a: '可以，正规出租车须按表计费，勾选“请打表”即可在出示卡中附带礼貌中文提示。' },
      ],
    },
    taxRefund: {
      seoTitle: '中国 11% 离境退税计算器（¥200 起退 · 即买即退规则）— Go2China',
      seoDesc:
        '按中国 2025–2026 离境退税政策精准测算 11%/8% 退税额、2% 代理手续费净到手金额、¥20,000 现金上限、28 天即买即退及海关验核规则。',
      eyebrow: '免费退税净额测算',
      heading: '中国 11% 离境退税计算器',
      answerFirst:
        '依据国家税务总局最新公开规则（2026-12-26 核验），在华连续居住不超过 183 天的境外旅客同日同店消费满 ¥200 即可办理离境退税：一般 13% 税率商品退税率为 11%，扣除常规 2% 代理手续费后净到手约 9%，现金退税上限 ¥20,000。',
      lastVerifiedLabel: '政策核验日期',
      amountLabel: '同日同一退税商店消费金额（RMB ¥）',
      rateLabel: '适用退税率',
      rate11Label: '11% 标准档（绝大多数适用 13% 增值税的零售商品）',
      rate8Label: '8% 低税率档（适用 9% 增值税商品）',
      agencyFeeLabel: '退税代理机构手续费（%）',
      agencyFeeHint: '通常为含税发票金额的 2%，可按口岸代理实际费率调整。',
      modeLabel: '退税办理方式',
      modeStandard: '机场/口岸常规退税（购后 90 天内离境）',
      modeInstant: '商场“即买即退”（购后 28 天内自约定口岸离境）',
      payoutLabel: '期望退税领取方式',
      payoutTransfer: '银行转账 / 银行卡 / 支付宝（无 ¥20,000 现金上限）',
      payoutCash: '人民币现金（净退税额 ≤ ¥20,000 可选）',
      calcBtn: '测算净退税额',
      eligibleBadge: '达到离境退税门槛',
      belowMinBadge: '未达 ¥200 起退门槛',
      grossLabel: '应退增值税额',
      agencyFeeResultLabel: '代理手续费预估',
      netRefundLabel: '预计净到手退税额',
      effectiveRateLabel: '实际净退税率',
      payoutStatusCashOk: '净退税额 ≤ ¥20,000，可选现金或银行转账/支付宝。',
      payoutStatusTransferOnly: '净退税额超过 ¥20,000 现金上限，须通过银行转账/卡/支付宝领取。',
      inspectionMandatoryNote: '海关验核提示（2026 年 7 月 1 日起）：单笔满 ¥10,000 必检，托运行李前务必先到海关柜台验货盖章。',
      inspectionRandomNote: '海关验核提示（2026 年 7 月 1 日起）：¥10,000 以下抽检，但仍须在托运行李前保持商品未拆封并备检。',
      instantWarningNote: '“即买即退”防坑提示：须信用卡预授权并在 28 天内经约定口岸离境。严禁在海关盖章前将退税商品通过快递寄走，否则预授权将被扣款。',
      belowMinHint: '同日同一退税商店消费满 ¥200 即可申请离境退税。',
      checklistHeading: '机场海关与退税防坑步骤清单',
      checklistItems: [
        '在贴有“Tax Free”标识的退税商店索取《离境退税申请单》与增值税发票。',
        '商品保持未启用、未消费状态，托运行李前先到机场海关柜台验货盖章。',
        '办理“即买即退”切勿提前顺丰邮寄回国，须本人随身或随行托运经约定口岸海关核验。',
        '过安检后凭海关盖章单据到禁区内退税柜台领取现金（≤ ¥20,000）或入账银行卡/支付宝。',
      ],
      disclaimerHeading: '税务政策免责声明',
      disclaimerBody: '本测算仅供行前参考，不构成税务或法律意见；具体适用商品、手续费率及口岸核验均以国家税务总局、中国海关及退税代理机构现场审核为准。',
      tableHeading: '中国 11% 离境退税常见金额速查（按 2% 手续费 → 约 9% 净到手）',
      tableHeaders: ['消费金额（RMB）', '11% 退税额', '2% 手续费', '净到手（约 9%）', '领取方式规则'],
      relatedGuideLabel: '阅读支付宝、现金与离境退税指南',
      relatedGuideDesc: '官方税务公告、外卡消费与退税要点汇总。',
      faqs: [
        { q: '为什么标称 11% 退税，实际到手大约是 9%？', a: '退税代理机构通常按含税消费额收取 2% 手续费（11% - 2% = 9% 净到手）。' },
        { q: '买完退税商品可以先寄回国再去机场退税吗？', a: '不行。退税商品须在离境时随身携带或经海关托运前核验，提前邮寄将无法通过海关验核，即买即退还会扣回预授权。' },
        { q: '现金退税最高能领多少？', a: '自 2025 年 4 月 26 日起，现金退税限额由 ¥10,000 提高至 ¥20,000，超出部分须转账领取。' },
      ],
    },
    esim: {
      seoTitle: '中国 eSIM 锁网/国行机检测与漫游比价器 — Go2China',
      seoDesc:
        '付款前 10 秒检测美版合约锁网机、国行 CH/A 与港澳双卡机是否支持中国 eSIM，自动提供机场实体 SIM 卡、随身 Wi-Fi 与合规 +86 副号方案及漫游比价。',
      eyebrow: '免费入华联网防踩坑检测',
      heading: 'eSIM 锁网/国行机检测与国际漫游比价器',
      answerFirst:
        '来华买 eSIM 失败的头号原因，是未提前排查“运营商合约锁网（常见于美版机）”和“中国大陆国行 CH/A 双实体卡无 eSIM”。10 秒完成设备自检，锁网/国行机直接获取机场实体卡、随身 Wi-Fi 与 +86 短信替代方案，并按您自己的资费报价对比漫游成本。',
      deviceLabel: '1. 手机型号与购买地区',
      deviceOptions: {
        iphone_intl_esim: '海外无锁版 iPhone（美/欧/英/澳/日/韩等 XS 及更新机型）',
        iphone_cn_mainland: '中国大陆国行 iPhone（型号结尾 CH/A）',
        iphone_hk_macao: '香港/澳门版 iPhone（型号结尾 ZA/A）',
        android_esim: '支持 eSIM / 有 EID 的无锁安卓（Pixel / 三星 S20+ 等国际版）',
        other_no_esim: '旧款手机 / 无 EID 的非 eSIM 机型',
      },
      lockLabel: '2. 运营商锁网状态',
      lockOptions: {
        unlocked: '已解锁（设置中显示“无 SIM 卡限制”）',
        locked: '有运营商合约锁 / 分期锁（Carrier Locked）',
        unsure: '暂不确定',
      },
      smsLabel: '3. 是否需要接收中国大陆 +86 短信验证码？',
      smsNo: '不需要 — 纯流量即可（微信/支付宝均支持境外手机号注册）',
      smsYes: '需要 — 我要收 +86 短信用于外卖、餐厅排号或本地小程序',
      tripDaysLabel: '在华行程天数',
      usageLabel: '预估每日流量消耗',
      usageOptions: {
        light: '轻度（0.5 GB/天 — 地图、聊天、出示卡）',
        standard: '常规（1.0 GB/天 — 地图、翻译、网页）',
        heavy: '重度（2.0 GB/天 — 热点、视频通话、发社媒）',
      },
      homeDailyLabel: '原运营商日漫游包报价（美元/天 · 可自定义）',
      esimPackLabel: '您查到的 eSIM / 实体卡套餐总价（美元 · 可自定义）',
      pricingHonestyNote: '仅为用户自定义比价参考，Go2China 不发布未核验的第三方实时资费，请填入您自己的运营商报价对比。',
      checkBtn: '检测兼容性并比价',
      recommendedDataLabel: '建议流量档位（行程天数 + 1 天缓冲）',
      roamingTotalLabel: '原运营商漫游预估总额',
      esimEstimateLabel: '您输入的 eSIM / 卡套餐价',
      savingsLabel: '预计差额',
      verdicts: {
        esim_ready: {
          badge: '支持中国旅行 eSIM',
          title: '您的无锁手机可直接安装中国旅行 eSIM',
          body: '购买前先在设置中确认可见 EID，起飞前在 Wi-Fi 下安装，落地后开启该 eSIM 的“数据漫游”即可联网。',
          nextStep: '实用技巧：可保留原主卡接收银行验证码短信（关闭原卡数据漫游），仅用旅行 eSIM 走流量。',
        },
        esim_verify_lock_first: {
          badge: '先核验锁网状态再下单',
          title: '确认“无 SIM 卡限制”之前切勿付款买 eSIM',
          body: '合约锁网机会同时拒绝旅行 eSIM 与中国机场实体卡，请先按下方 3 步检查手机设置。',
          nextStep: '若显示已锁网，请先联系原运营商解锁，或直接改用机场随身 Wi-Fi / 原运营商漫游包。',
        },
        blocked_carrier_locked: {
          badge: '合约锁网机 · 切勿买 eSIM',
          title: '运营商锁网机无法安装旅行 eSIM，也无法插本地实体卡',
          body: '未解锁前切勿购买第三方 eSIM 或机场实体 SIM 卡，落地后将无法激活联网。',
          nextStep: '稳妥替代方案：① 行前联系原运营商解锁；② 机场租用随身 Wi-Fi 路由器；③ 开通原运营商国际漫游日包。',
        },
        blocked_mainland_cn_no_esim: {
          badge: '国行 CH/A · 改用机场实体卡',
          title: '中国大陆国行（CH/A）iPhone 为双实体 SIM 卡槽，不支持常规 eSIM',
          body: '除非“设置 → 蜂窝网络”明确显示“添加 eSIM”，否则切勿购买 eSIM 二维码，应直接使用空余实体卡槽。',
          nextStep: '推荐替代方案：落地后持护照原件在机场中国电信/移动/联通官方柜台办理旅游实体 SIM 卡（自带 +86 号码与流量），或租用随身 Wi-Fi。',
        },
        blocked_hk_dual_sim_check: {
          badge: '港澳 ZA/A · 请先查设置',
          title: '多数港澳版 iPhone 为双实体卡槽，不含 eSIM',
          body: '请先检查“设置 → 蜂窝网络”是否有“添加 eSIM”（仅 XS / 12 mini / 13 mini / SE 等部分机型支持）。',
          nextStep: '无 eSIM 时可直接使用第二卡槽插入机场官方旅游实体卡，或合规港澳内地一卡双号实体卡。',
        },
        blocked_no_esim_hardware: {
          badge: '无 eSIM 硬件 · 选实体卡或 Wi-Fi',
          title: '建议使用机场官方旅游实体 SIM 卡或随身 Wi-Fi',
          body: '无 EID 硬件的手机在确认无锁后可直接插实体 SIM 卡联网。',
          nextStep: '持护照原件前往机场电信/移动/联通营业厅柜台办理实体旅游卡（含流量及 +86 短信）。',
        },
      },
      plus86Heading: '需要接收中国大陆 +86 短信验证码？',
      plus86Body:
        '绝大多数旅行 eSIM 仅为纯流量卡。请注意：微信支付与支付宝均支持境外手机号注册。若您确需 +86 短信，请持护照原件在机场电信/移动/联通官方营业厅办理实名实体旅游卡，或通过持牌港澳/内地一卡双号运营商服务（实名认证全程在持牌运营商官方渠道完成）。',
      lockStepsHeading: '10 秒手机自检步骤',
      lockSteps: [
        'iPhone：打开「设置 → 通用 → 关于本机 → 运营商锁定」，必须显示“无 SIM 卡限制”。',
        'iPhone：查看「设置 → 蜂窝网络」是否存在“添加 eSIM”，并确认“关于本机”中有 EID 编号。',
        '安卓：拨号盘输入 *#06# 查看是否显示 EID，并向运营商确认未锁网。',
      ],
      disclaimerHeading: '通信规则透明说明',
      disclaimerBody: '硬件支持与资费以设备厂商及运营商实时条款为准；Go2China 不保证特定第三方网站访问，请遵守当地法律法规。',
      tableHeading: '来华四大联网方案对比',
      tableHeaders: ['方案', '锁网机可用？', '含 +86 短信？', '需护照柜台办理？', '适用人群'],
      tableRows: [
        ['行前旅行 eSIM', '否（须无锁+有 EID）', '通常仅纯流量', '否（以服务商条款为准）', '海外无锁 iPhone / Pixel 追求落地即连'],
        ['机场官方实体旅游 SIM', '否（须无锁）', '是（含 +86 短信通话）', '是 — 机场运营商柜台持护照原件', '国行 CH/A 双卡机或需 +86 短信旅客'],
        ['机场租借随身 Wi-Fi', '是（Wi-Fi 连接）', '否', '否（柜台取还）', '合约锁网机或多人共享流量'],
        ['原运营商国际漫游', '是', '否（保留原号）', '否', '2–4 天短途商旅或锁网机'],
      ],
      relatedGuideLabel: '阅读中国 SIM 卡、eSIM 与流量完整指南',
      relatedGuideDesc: '官方护照办卡流程与节省流量贴士。',
      faqs: [
        { q: '为什么国行 iPhone（CH/A）不能直接买海外旅行 eSIM？', a: '中国大陆版 iPhone 采用双实体 Nano-SIM 硬件设计，无常规 eSIM 模块，建议改用机场官方实体旅游 SIM 卡或随身 Wi-Fi。' },
        { q: '用支付宝或微信支付必须有 +86 手机号吗？', a: '不需要，支付宝和微信均支持境外手机号注册并绑定国际信用卡。' },
        { q: '怎么确认美版 iPhone 有没有锁网？', a: '打开「设置 → 通用 → 关于本机 → 运营商锁定」，仅显示“无 SIM 卡限制”才表示已解锁。' },
      ],
    },
    allergyHalal: {
      seoTitle: '免费中文食物过敏、清真与素食大字提示卡生成器 — Go2China',
      seoDesc:
        '自由勾选 9 大常见食物过敏原、清真（Halal）、不吃猪肉或素食需求，生成大字简体中文+拼音餐厅出示卡，支持全屏翻转与本地 PNG 保存（含中国 120 急救提示）。',
      eyebrow: '免费饮食沟通提示卡',
      heading: '食物过敏、清真与素食中文大字提示卡生成器',
      answerFirst:
        '勾选 9 大常见食物过敏原、清真/忌猪肉或素食要求，即刻生成大字简体中文与拼音餐厅出示卡，支持全屏翻转和本地导出 PNG 图片。严正声明：本卡仅为语言沟通辅助，绝不构成医学建议或零交叉污染担保；中国大陆医疗急救请拨打 120。',
      allergensGroupLabel: '1. 九大常见食物过敏原（高谨慎级别）',
      halalDietGroupLabel: '2. 清真（Halal）、忌猪肉与素食规则',
      prefsGroupLabel: '3. 非医疗口味偏好（选填）',
      itemLabels: {
        peanut: '花生',
        treeNuts: '坚果（核桃/腰果/杏仁等）',
        shellfish: '虾蟹等贝壳类海鲜',
        fish: '鱼类及鱼露',
        egg: '鸡蛋',
        milk: '牛奶和乳制品',
        wheat: '小麦/麸质及普通酱油',
        soy: '大豆及豆制品',
        sesame: '芝麻和香油',
        halal: '严格清真（Halal）',
        noPork: '不吃猪肉/猪油',
        vegetarian: '素食（不吃肉/海鲜/肉汤）',
        vegan: '纯素（不含任何动物成分）',
        noCilantro: '不要香菜',
        noSpicy: '不要辣',
      },
      severeToggle: '附加严重过敏急救警示语（中国急救电话 120）',
      showFullBtn: '全屏出示给店员',
      flipBtn: '翻转 180°',
      downloadPngBtn: '保存高清 PNG 卡片（离线）',
      clearBtn: '清空重选',
      closeBtn: '关闭',
      emptyState: '请在上方勾选至少一项过敏原或饮食禁忌，实时生成大字中文提示卡。',
      emergencyLineNote: '中国大陆医疗急救电话：120（报警电话：110）。',
      safetyHeading: '不可逾越的安全红线 — 仅作语言沟通辅助',
      safetyBody:
        '本卡片仅为语言沟通辅助工具，绝不构成医疗诊断、清真认证或“零过敏原/零交叉污染”担保。中餐厨房普遍存在共用锅具、共用油锅、酱油、蚝油、猪油及肉汤调味，交叉污染风险极高。如店员无法明确确认全部配料与厨具，请切勿食用该菜品。中国大陆突发严重过敏请立即拨打 120 急救。',
      tableHeading: '中餐常见隐藏过敏原与厨房用语对照表',
      tableHeaders: ['项目', '简体中文', '拼音', '中餐常见隐藏来源'],
      relatedGuideLabel: '阅读食物过敏与清真饮食完整指南',
      relatedGuideDesc: '中餐酱料排雷、清真标识辨认与外出就餐安全须知。',
      faqs: [
        { q: '向餐厅出示过敏卡就能确保绝对没有交叉污染吗？', a: '不能。中餐共享炒锅、调味酱与高汤十分常见，卡片仅辅助沟通；如店员有任何犹豫或不确定，请立即更换菜品或餐厅。' },
        { q: '在中国大陆如何识别清真餐厅？', a: '留意店招带有官方“清真”字样的餐厅（如兰州牛肉面、新疆/宁夏菜馆等），进店仍须与店员直接确认。' },
        { q: '中国大陆的医疗急救电话是多少？', a: '全国统一医疗急救电话为 120（报警 110），切勿拨打 911 或 999。' },
      ],
    },
  },
  ja: {
    taxi: {
      seoTitle: '無料・大文字中国語タクシー提示カード作成ツール — Go2China',
      seoDesc:
        '中国で運転手にそのまま見せられる簡体字＋ピンインの大文字タクシーカードをブラウザ内で無料作成。個人情報入力防止チェック付き・オフライン対応。',
      eyebrow: '無料・現地コミュニケーション',
      heading: '大文字中国語タクシー提示カード作成ツール',
      answerFirst:
        '主要ランドマークを選ぶか、ホテルの公開中国語名と住所を入力するだけで、運転手に全画面で見せられる簡体字＋ピンインカードを作成できます。すべてブラウザ内で完結します（部屋番号・パスポート番号・電話番号は入力しないでください）。',
      presetLabel: '定番の目的地から選ぶ（任意）',
      customOption: 'カスタム入力（下に入力）',
      destZhLabel: '目的地の中国語名（簡体字）',
      destZhPlaceholder: '例：上海外滩（中山东一路）またはホテルの中国語名',
      pinyinLabel: 'ピンイン（任意）',
      pinyinPlaceholder: '例：Shànghǎi Wàitān',
      addressZhLabel: '中国語住所・最寄り交差点',
      addressZhPlaceholder: '例：上海市黄浦区中山东一路',
      refEnLabel: '自分の確認用メモ（英語・日本語）',
      refEnPlaceholder: '例：上海 外灘',
      phrasesLabel: '運転手への丁寧なフレーズを追加',
      phraseLabels: {
        meter: 'メーターを使ってください（请打表）',
        receipt: '領収書をください（需要发票）',
        'drop-ahead': '前の角で大丈夫です（前面路口停）',
        trunk: 'トランクを開けてください（开后备箱）',
        ac: 'エアコンをつけてください（开空调）',
      },
      piiNoticeHeading: '個人情報（PII）保護の注意',
      piiNoticeBody:
        '公開されている施設名・通り住所のみ入力してください。部屋番号・パスポート番号・予約番号・個人の電話番号は絶対に入力しないでください。',
      piiDetectedWarn:
        'プライバシー警告：部屋番号・電話番号・メール・ID番号のような表記を検出しました。提示前に削除してください。',
      showFullBtn: '運転手に全画面で見せる',
      flipBtn: '180° 反転',
      closeBtn: '閉じる',
      emptyPreview: '上で定番スポットを選ぶか中国語の目的地を入力するとプレビューが表示されます。',
      tableHeading: '中国主要タクシー目的地一覧（中国語＋ピンイン）',
      tableHeaders: ['都市', '名称（英語）', '中国語（提示用）', 'ピンイン', '住所'],
      relatedGuideLabel: 'DiDi・タクシー・地下鉄ガイドを読む',
      relatedGuideDesc: '空港タクシー乗り場、メーター確認、DiDi利用法まとめ。',
      faqs: [
        { q: 'なぜ英語ではなく簡体字の大きな文字を見せる方が良いのですか？', a: '中国の車載ナビは簡体字検索が前提であり、英語ホテル名と中国語登録名が一致しないことが多いためです。' },
        { q: '入力した住所はサーバーに送信されますか？', a: 'いいえ。100% ブラウザ内だけで処理され、外部送信はありません。' },
        { q: 'メーター利用をお願いしても大丈夫ですか？', a: 'はい。正規タクシーはメーター制ですので「请打表」を添えて丁寧にお願いできます。' },
      ],
    },
    taxRefund: {
      seoTitle: '中国 11% 離境退税（タックスリファンド）計算機 — Go2China',
      seoDesc:
        '200元からの免税下限、11%・8%還付率、手数料2%差引後の実受取額（約9%）、現金上限20,000元、即買即退（28日）と税関検査ルールを瞬時に試算。',
      eyebrow: '無料・免税還付計算ツール',
      heading: '中国 11% 離境退税（タックスリファンド）計算機',
      answerFirst:
        '最新の公式規定（2026-12-26確認）では、連続滞在183日以下の訪中旅行者が対象店舗で同日200元以上購入すると離境退税の対象となります。一般商品（11%）から代理店手数料（標準2%）を差し引いた正味還付率は約9%、現金受取上限は20,000元です。',
      lastVerifiedLabel: '規定確認日',
      amountLabel: '同日・同一対象店舗での購入額（RMB ¥）',
      rateLabel: '適用還付率',
      rate11Label: '11% 標準（一般的な13%増値税対象商品）',
      rate8Label: '8% 軽減（9%増値税対象商品）',
      agencyFeeLabel: '還付代理店手数料（%）',
      agencyFeeHint: '通常は税込金額の2%です。空港・代理店の表示に合わせて変更できます。',
      modeLabel: '手続き方式',
      modeStandard: '空港・口岸での通常還付（購入から90日以内に出国）',
      modeInstant: '店頭「即買即退」（28日以内に指定口岸から出国）',
      payoutLabel: '希望受取方法',
      payoutTransfer: '銀行振込・カード・Alipay（20,000元上限なし）',
      payoutCash: '人民元現金（正味還付額 20,000元まで）',
      calcBtn: '受取額を計算する',
      eligibleBadge: '離境退税の対象額です',
      belowMinBadge: '200元の最低購入額未満です',
      grossLabel: '総還付額',
      agencyFeeResultLabel: '代理店手数料目安',
      netRefundLabel: '正味受取額の目安',
      effectiveRateLabel: '実質還付率',
      payoutStatusCashOk: '20,000元以下のため現金・振込/Alipayいずれも選択可能です。',
      payoutStatusTransferOnly: '現金上限（20,000元）を超えるため、銀行振込・カード・Alipay受取となります。',
      inspectionMandatoryNote: '税関検査ルール（2026年7月1日〜）：10,000元以上は全件検査対象です。預け入れ荷物を預ける前に必ず税関確認を受けてください。',
      inspectionRandomNote: '税関検査ルール（2026年7月1日〜）：10,000元未満は抽出検査ですが、未使用状態で手荷物預け前に提示できるよう準備してください。',
      instantWarningNote: '即買即退の注意：クレジットカードの事前与信枠が必要で、28日以内に指定口岸から出国する必要があります。税関確認前に宅配便で海外へ発送すると与信枠から引き落とされます。',
      belowMinHint: '同日・同一対象店舗で200元以上購入すると申請できます。',
      checklistHeading: '空港での免税手続きチェックリスト',
      checklistItems: [
        '「Tax Free」表示店で離境退税申請書と発票（インボイス）を受け取る。',
        '商品は未開封・未使用のまま、受託手荷物を預ける前に空港税関で検印を受ける。',
        '即買即退を利用した商品は絶対に事前郵送せず、28日以内に指定口岸で税関確認を受ける。',
        '保安検査後、制限エリア内の還付カウンターで現金（20,000元まで）またはカード/Alipay受取を完了する。',
      ],
      disclaimerHeading: '免責事項',
      disclaimerBody: '本試算は旅行計画用の参考値です。最終的な適用可否・手数料・税関判断は国家税務総局、中国税関および認可代理店の規定に従います。',
      tableHeading: '11% 離境退税の金額別目安（手数料2% → 正味約9%）',
      tableHeaders: ['購入額（RMB）', '11% 総還付額', '2% 手数料', '正味目安（9%）', '受取方法'],
      relatedGuideLabel: 'Alipay・現金・離境退税ガイドを読む',
      relatedGuideDesc: '公式税務通知と中国決済の実務まとめ。',
      faqs: [
        { q: 'なぜ11%ではなく約9%が手元に残るのですか？', a: '還付代理店が税込購入額の2%を手数料として差し引くケースが一般的なためです（11% − 2% = 約9%）。' },
        { q: '購入した免税品を先に国際宅配便で送っても還付できますか？', a: 'できません。本人が出国する際に税関で現物確認を受ける必要があります。' },
        { q: '現金で受け取れる上限はいくらですか？', a: '2025年4月26日の改定により20,000元まで引き上げられました。それを超える分は振込受取です。' },
      ],
    },
    esim: {
      seoTitle: '中国 eSIM 対応・SIMロック＆ローミング比較チェッカー — Go2China',
      seoDesc:
        '購入前にSIMロック・中国本土版(CH/A)デュアルSIM端末の罠を確認。非対応端末には空港物理SIM・ポケットWi-Fi・+86番号の代替策とローミング費用比較を提示。',
      eyebrow: '無料・通信事前チェック',
      heading: '中国 eSIM 対応・SIMロック確認＆ローミング比較',
      answerFirst:
        '中国向けeSIMが使えない最大の原因は「キャリアのSIMロック」と「中国本土版(CH/A)・香港版デュアル物理SIM端末」の見落としです。購入前に10秒で端末をチェックし、非対応なら空港物理SIMやポケットWi-Fiへ迷わず切り替えられます。',
      deviceLabel: '1. スマホの機種・購入地域',
      deviceOptions: {
        iphone_intl_esim: '日本・欧米・豪・韓など海外購入 iPhone（XS以降）',
        iphone_cn_mainland: '中国本土購入 iPhone（型番末尾 CH/A）',
        iphone_hk_macao: '香港・マカオ購入 iPhone（型番末尾 ZA/A）',
        android_esim: 'eSIM/EID対応 SIMフリー Android（Pixel / Galaxy S20+等）',
        other_no_esim: '旧機種・eSIM非対応（EID表示なし）',
      },
      lockLabel: '2. SIMロック状態',
      lockOptions: {
        unlocked: 'SIMフリー（設定で「SIMロックなし」）',
        locked: 'キャリアによるSIMロックあり',
        unsure: 'まだ確認していない',
      },
      smsLabel: '3. 中国の +86 SMS番号が必要ですか？',
      smsNo: '不要 — データ通信のみ（WeChat・Alipayは日本の番号で登録可）',
      smsYes: '必要 — 現地アプリ・デリバリー・順番待ちで +86 SMSを使う',
      tripDaysLabel: '中国滞在日数',
      usageLabel: '1日あたりのデータ利用量目安',
      usageOptions: {
        light: 'ライト（0.5 GB/日 — 地図・連絡・カード表示）',
        standard: '標準（1.0 GB/日 — 地図・翻訳・検索）',
        heavy: 'ヘビー（2.0 GB/日 — テザリング・動画・SNS）',
      },
      homeDailyLabel: 'ご契約キャリアの海外ローミング日額（USD・任意入力）',
      esimPackLabel: '検討中の eSIM / SIM パック総額（USD・任意入力）',
      pricingHonestyNote: 'ユーザー入力による試算です。未検証の事業者価格は掲載せず、ご自身の見積もり額で比較できます。',
      checkBtn: '対応確認と比較を実行',
      recommendedDataLabel: '推奨データ容量（滞在日数＋1日予備）',
      roamingTotalLabel: 'キャリアローミング試算合計',
      esimEstimateLabel: '入力した eSIM / SIM 価格',
      savingsLabel: '差額目安',
      verdicts: {
        esim_ready: {
          badge: 'eSIM 利用可能',
          title: 'SIMフリー端末のため中国向け旅行eSIMが使えます',
          body: '設定画面でEIDを確認し、出発前にWi-Fi下でインストールして到着後に旅行eSIMのデータローミングをONにしてください。',
          nextStep: 'ヒント：日本のSIMはデータローミングOFFのままSMS受信（カード認証用）に残せます。',
        },
        esim_verify_lock_first: {
          badge: '購入前にSIMロック確認',
          title: '「SIMロックなし」を確認するまでeSIMを買わないでください',
          body: 'ロックされた端末は旅行eSIMも現地物理SIMも認識しません。まず下の10秒手順を確認してください。',
          nextStep: 'ロック中の場合はキャリアで解除するか、ポケットWi-Fi／キャリアローミングをご利用ください。',
        },
        blocked_carrier_locked: {
          badge: 'SIMロック中 · eSIM不可',
          title: 'SIMロック端末では旅行eSIMも現地SIMも利用できません',
          body: '解除せずにeSIMや物理SIMを購入すると到着後にアクティベートできません。',
          nextStep: '代替案：①出発前にキャリアで解除 ②空港ポケットWi-Fiレンタル ③契約キャリアの海外ローミング。',
        },
        blocked_mainland_cn_no_esim: {
          badge: '中国版 CH/A · 空港物理SIM推奨',
          title: '中国本土版（CH/A）iPhoneは物理デュアルSIM仕様で標準eSIM非対応です',
          body: '設定に「eSIMを追加」が表示されない限りeSIMは購入せず、空き物理SIMスロットを活用してください。',
          nextStep: '代替案：空港の中国電信・中国移動・中国聯通の公式窓口でパスポート原本を提示して旅行用物理SIM（+86番号付）を購入、またはポケットWi-Fi。',
        },
        blocked_hk_dual_sim_check: {
          badge: '香港版 ZA/A · 設定確認が必要',
          title: '香港・マカオ版iPhoneの大半は物理デュアルSIMでeSIM非対応です',
          body: '設定→モバイル通信に「eSIMを追加」がある機種か確認してください。ない場合は物理SIMスロットを使います。',
          nextStep: '代替案：空港の公式物理SIMまたは正規デュアルナンバー物理SIM。',
        },
        blocked_no_esim_hardware: {
          badge: 'eSIM非対応端末 · 物理SIM/Wi-Fi',
          title: '空港の公式物理SIMまたはポケットWi-Fiをご利用ください',
          body: 'EID非搭載機種でもSIMフリーであれば現地物理SIMが利用できます。',
          nextStep: '空港の公式キャリア窓口でパスポート原本を提示して物理SIMを契約できます。',
        },
      },
      plus86Heading: '+86 SMS番号が必要な場合',
      plus86Body:
        '旅行eSIMの大半はデータ専用です。WeChat・Alipayは海外番号で登録可能ですが、+86 SMSが必要な場合は空港の中国電信・移動・聯通の公式カウンター（パスポート原本必要）または正規ライセンスの香港・本土デュアルナンバー事業者をご利用ください。',
      lockStepsHeading: '10秒でできる端末チェック手順',
      lockSteps: [
        'iPhone：「設定 → 一般 → 情報 → SIMロック」が「SIMロックなし」であることを確認。',
        'iPhone：「設定 → モバイル通信」に「eSIMを追加」があり、「情報」にEIDが表示されることを確認。',
        'Android：電話アプリで *#06# を入力してEIDが表示されるか確認。',
      ],
      disclaimerHeading: '通信に関する注意',
      disclaimerBody: '対応可否と料金条件は各端末メーカー・通信事業者の最新規約をご確認ください。特定サイトへの接続を保証するものではありません。',
      tableHeading: '中国での4つの通信手段比較',
      tableHeaders: ['手段', 'SIMロック端末OK?', '+86 SMS?', 'パスポート窓口必要?', '向いている方'],
      tableRows: [
        ['旅行eSIM（事前購入）', '不可（SIMフリー+EID必須）', '通常データ専用', '不要（各社規約確認）', 'SIMフリー機で到着直後に接続したい方'],
        ['空港公式物理SIM', '不可（SIMフリー必須）', 'あり（+86番号付）', '必要（パスポート原本）', 'CH/A端末や+86 SMSが必要な方'],
        ['空港ポケットWi-Fi', '可能（Wi-Fi接続）', 'なし', '不要（カウンター受取）', 'SIMロック端末・グループ旅行'],
        ['国内キャリアローミング', '可能', 'なし（元の番号維持）', '不要', '2〜4日の短期出張やロック端末'],
      ],
      relatedGuideLabel: '中国SIM・eSIM・データ通信ガイドを読む',
      relatedGuideDesc: '公式パスポート契約手順とデータ節約のコツ。',
      faqs: [
        { q: 'WeChatやAlipayに+86番号は必須ですか？', a: 'いいえ。日本の携帯番号でも登録でき、海外クレジットカードを連携できます。' },
        { q: '中国本土版(CH/A)のiPhoneで旅行eSIMは使えますか？', a: '標準の物理デュアルSIM仕様のため通常は非対応です。空港の公式物理SIMまたはポケットWi-Fiをご利用ください。' },
        { q: 'SIMロックの確認方法は？', a: 'iPhoneは「設定→一般→情報→SIMロック」で「SIMロックなし」と表示されれば解除済みです。' },
      ],
    },
    allergyHalal: {
      seoTitle: '中国語 食物アレルギー・ハラール・ベジタリアン提示カード作成 — Go2China',
      seoDesc:
        '9大アレルゲン・ハラール・豚肉NG・ベジタリアンに対応した大文字簡体字＋ピンインの飲食店提示カードを無料作成。オフライン・PNG保存・中国救急120案内付き。',
      eyebrow: '無料・食事コミュニケーションカード',
      heading: '中国語 食物アレルギー・ハラール・食事制限カード作成',
      answerFirst:
        '9大アレルゲンやハラール・豚肉NG・ベジタリアン項目を選ぶと、飲食店で提示できる大文字簡体字＋ピンインカードを作成できます（全画面反転・ローカルPNG保存対応）。会話補助専用であり、医療判断や混入ゼロを保証するものではありません。中国本土の救急は120番です。',
      allergensGroupLabel: '1. 9大アレルゲン（高い注意が必要）',
      halalDietGroupLabel: '2. ハラール・豚肉NG・ベジタリアン／ヴィーガン',
      prefsGroupLabel: '3. 医療以外の味の好み（任意）',
      itemLabels: {
        peanut: 'ピーナッツ（落花生）',
        treeNuts: 'ナッツ類',
        shellfish: '甲殻類（エビ・カニ等）',
        fish: '魚・魚醤',
        egg: '卵',
        milk: '乳製品・牛乳',
        wheat: '小麦・グルテン・醤油',
        soy: '大豆・大豆製品',
        sesame: 'ごま・ごま油',
        halal: '厳格なハラール（清真）',
        noPork: '豚肉・ラードNG',
        vegetarian: 'ベジタリアン（肉・出汁NG）',
        vegan: 'ヴィーガン（動物性全般NG）',
        noCilantro: 'パクチー抜き',
        noSpicy: '辛さ抜き',
      },
      severeToggle: '重度アレルギー緊急警告（中国救急 120）を追加する',
      showFullBtn: '店員に全画面で見せる',
      flipBtn: '180° 反転',
      downloadPngBtn: 'PNG画像を保存（オフライン用）',
      clearBtn: '選択をクリア',
      closeBtn: '閉じる',
      emptyState: '上で1つ以上選択すると大文字の中国語カードが生成されます。',
      emergencyLineNote: '中国本土の救急車番号：120（警察：110）。',
      safetyHeading: '安全上の厳守事項 — 会話補助専用です',
      safetyBody:
        '本カードは言語コミュニケーション補助のみを目的としており、医療助言・ハラール認証・アレルゲン除去や交差汚染ゼロの保証ではありません。中華料理の厨房では共用鍋・油・醤油・オイスターソース・ラード・肉出汁による混入が非常に一般的です。店員が確実に確認できない場合は食べないでください。重度症状時は直ちに中国の救急120番へ通報してください。',
      tableHeading: '中華料理で注意すべき隠れ食材と中国語表記',
      tableHeaders: ['項目', '簡体字中国語', 'ピンイン', '主な隠れ食材・注意点'],
      relatedGuideLabel: '中国語アレルギー・食事制限ガイドを読む',
      relatedGuideDesc: '中華調味料の注意点と清真（ハラール）表示の見分け方。',
      faqs: [
        { q: 'カードを見せれば交差汚染は確実に防げますか？', a: 'いいえ。共用鍋や調味料による微量混入は起こり得るため、店員が確認できない場合は別の料理・店舗を選んでください。' },
        { q: '中国本土の救急車は何番ですか？', a: '中国本土の救急は 120（警察は 110）です。119 は消防専用です。' },
        { q: 'ハラール店舗はどう見分けますか？', a: '店頭に「清真」と掲示された蘭州ラーメンや新疆・寧夏料理店を目印にし、必ず店員に直接確認してください。' },
      ],
    },
  },
  ko: {
    taxi: {
      seoTitle: '무료 큰 글씨 중국어 택시 주소 카드 생성기 — Go2China',
      seoDesc:
        '중국 택시 기사님께 바로 보여줄 수 있는 간체 중국어+병음 큰 글씨 카드를 브라우저에서 무료로 생성하세요. 서버 전송·개인정보(PII) 제로.',
      eyebrow: '무료 현지 소통 도구',
      heading: '큰 글씨 중국어 택시 주소 카드 생성기',
      answerFirst:
        '주요 명소를 선택하거나 호텔의 공개 중국어 이름과 주소를 입력하면 택시 기사님께 전체 화면으로 보여줄 수 있는 간체 중국어+병음 카드를 즉시 만들 수 있습니다. 방 번호·여권 번호·개인 전화번호는 절대 입력하지 마세요.',
      presetLabel: '주요 목적지 빠른 선택 (선택)',
      customOption: '직접 입력 (아래에 입력)',
      destZhLabel: '목적지 중국어 이름 (간체)',
      destZhPlaceholder: '예: 上海外滩（中山东一路）또는 호텔 중국어명',
      pinyinLabel: '병음 발음 (선택)',
      pinyinPlaceholder: '예: Shànghǎi Wàitān',
      addressZhLabel: '중국어 도로명 주소 / 인근 교차로',
      addressZhPlaceholder: '예: 上海市黄浦区中山东一路',
      refEnLabel: '본인 확인용 메모 (영문/한글)',
      refEnPlaceholder: '예: 상하이 와이탄',
      phrasesLabel: '기사님께 정중한 요청 문구 추가',
      phraseLabels: {
        meter: '미터기 켜 주세요 (请打表)',
        receipt: '영수증 주세요 (需要发票)',
        'drop-ahead': '앞쪽 편한 곳에 내려 주세요 (前面路口停)',
        trunk: '트렁크 열어 주세요 (开后备箱)',
        ac: '에어컨 켜 주세요 (开空调)',
      },
      piiNoticeHeading: '개인정보(PII) 미입력 안내',
      piiNoticeBody:
        '공개된 장소명과 도로 주소만 입력하세요. 객실 번호, 여권 번호, 예약 코드, 개인 전화번호는 절대 입력하지 마세요.',
      piiDetectedWarn:
        '개인정보 주의: 객실 번호, 전화번호, 이메일 또는 신분증 번호와 유사한 내용이 감지되었습니다. 보여주기 전에 삭제하세요.',
      showFullBtn: '기사님께 전체 화면으로 보여주기',
      flipBtn: '180° 뒤집기',
      closeBtn: '닫기',
      emptyPreview: '위에서 명소를 고르거나 중국어 목적지를 입력하면 카드 미리보기가 표시됩니다.',
      tableHeading: '중국 주요 택시 목적지 모음 (중국어 + 병음)',
      tableHeaders: ['도시', '영문명', '중국어 (기사님 제시용)', '병음', '주소'],
      relatedGuideLabel: '디디·택시·지하철 전체 가이드 보기',
      relatedGuideDesc: '공항 택시 탑승, 미터기 에티켓, 디디 영문 이용 팁.',
      faqs: [
        { q: '왜 영어 대신 큰 간체 중국어를 보여주는 것이 좋나요?', a: '중국 차량 내비게이션은 간체 중국어 검색 기준이며, 영문 호텔명과 중국어 등록 건물명이 다른 경우가 많기 때문입니다.' },
        { q: '입력한 주소가 서버에 저장되나요?', a: '아니요. 100% 브라우저 안에서만 생성되며 외부로 전송되지 않습니다.' },
        { q: '택시 미터기 사용을 요청해도 되나요?', a: '네, 정규 택시는 미터기 요금이 원칙이므로 "请打表" 문구를 추가해 정중히 요청할 수 있습니다.' },
      ],
    },
    taxRefund: {
      seoTitle: '중국 11% 출국 세금 환급(택스리펀) 계산기 — Go2China',
      seoDesc:
        '200위안 최소 기준, 11%/8% 환급률, 대행 수수료 2% 공제 실수령액(약 9%), 현금 한도 20,000위안, 즉시환급(28일) 및 세관 검사 규정을 바로 계산하세요.',
      eyebrow: '무료 택스리펀 계산기',
      heading: '중국 11% 출국 세금 환급 계산기',
      answerFirst:
        '최신 공식 규정(2026-12-26 확인) 기준, 183일 이하 체류 외국인 여행자가 지정 매장에서 당일 200위안 이상 구매하면 출국 세금 환급 대상입니다. 일반 상품(11%)에서 대행 수수료(보통 2%)를 빼면 실수령 약 9%이며 현금 한도는 20,000위안입니다.',
      lastVerifiedLabel: '규정 확인일',
      amountLabel: '당일 동일 지정 매장 구매액 (RMB ¥)',
      rateLabel: '적용 환급률',
      rate11Label: '11% 표준 (일반 13% 부가세 품목)',
      rate8Label: '8% 저세율 (9% 부가세 품목)',
      agencyFeeLabel: '환급 대행 수수료 (%)',
      agencyFeeHint: '보통 세금 포함 구매액의 2%이며, 공항·대행사에 따라 조정 가능합니다.',
      modeLabel: '환급 방식',
      modeStandard: '공항·항만 일반 환급 (구매 후 90일 이내 출국)',
      modeInstant: '매장 즉시 환급 / 即买即退 (28일 이내 지정 출국항 출국)',
      payoutLabel: '희망 수령 방식',
      payoutTransfer: '계좌이체 / 카드 / 알리페이 (20,000위안 한도 없음)',
      payoutCash: '위안화 현금 (순 환급액 20,000위안 이하 가능)',
      calcBtn: '실수령액 계산',
      eligibleBadge: '출국 세금 환급 대상 금액입니다',
      belowMinBadge: '200위안 최소 기준 미만',
      grossLabel: '총 세금 환급액',
      agencyFeeResultLabel: '예상 대행 수수료',
      netRefundLabel: '예상 순 수령액',
      effectiveRateLabel: '실질 환급률',
      payoutStatusCashOk: '20,000위안 이하로 현금 또는 계좌/알리페이 모두 가능합니다.',
      payoutStatusTransferOnly: '현금 한도(20,000위안) 초과로 계좌이체·카드·알리페이로만 수령 가능합니다.',
      inspectionMandatoryNote: '세관 검사 규정(2026-07-01~): 10,000위안 이상은 전수 실물 검사 대상입니다. 수하물 위탁 전 반드시 세관 확인을 받으세요.',
      inspectionRandomNote: '세관 검사 규정(2026-07-01~): 10,000위안 미만은 무작위 검사 대상이나, 미개봉 상태로 수하물 위탁 전 확인 준비가 필요합니다.',
      instantWarningNote: '즉시 환급(即买即退) 주의: 신용카드 사전 승인이 필요하며 28일 이내 지정 항만으로 출국해야 합니다. 세관 도장 전 택배로 먼저 부치면 승인 금액이 청구됩니다.',
      belowMinHint: '당일 동일 지정 매장에서 200위안 이상 구매해야 환급 신청이 가능합니다.',
      checklistHeading: '공항 세관·세금 환급 절차 체크리스트',
      checklistItems: [
        '"Tax Free" 표지 매장에서 출국 세금 환급 신청서와 영수증(发票)을 발급받습니다.',
        '미개봉·미사용 상태로 수하물을 부치기 전에 공항 세관 데스크에서 확인 도장을 받습니다.',
        '즉시 환급 상품은 절대 택배로 먼저 보내지 말고 28일 이내 지정 출국항에서 세관 확인을 받습니다.',
        '보안검색 통과 후 면세 구역 환급 창구에서 현금(20,000위안 이하) 또는 카드/알리페이로 수령합니다.',
      ],
      disclaimerHeading: '세무 규정 면책 안내',
      disclaimerBody: '본 계산은 참고용이며 최종 환급 여부·수수료·세관 검사는 중국 국가세무총국, 세관 및 공인 대행사 규정에 따릅니다.',
      tableHeading: '11% 출국 세금 환급 금액별 예시 (수수료 2% → 순 약 9%)',
      tableHeaders: ['구매액(RMB)', '11% 총 환급', '2% 수수료', '순 수령(약 9%)', '수령 규정'],
      relatedGuideLabel: '알리페이·현금·세금 환급 가이드 보기',
      relatedGuideDesc: '공식 세무 공지와 결제·환급 핵심 정리.',
      faqs: [
        { q: '왜 11%가 아니라 약 9%를 받게 되나요?', a: '공인 환급 대행사가 세금 포함 구매액의 약 2%를 수수료로 공제하기 때문입니다.' },
        { q: '구매한 물건을 택배로 한국에 먼저 보내고 환급받을 수 있나요?', a: '아니요. 본인이 출국할 때 세관 실물 확인을 거쳐 직접 반출해야 합니다.' },
        { q: '현금 환급 최대 한도는 얼마인가요?', a: '2025년 4월 26일부터 20,000위안으로 상향되었으며 초과 시 계좌이체/카드 수령입니다.' },
      ],
    },
    esim: {
      seoTitle: '중국 eSIM 락·중국판(CH/A) 호환 및 로밍 비교 체커 — Go2China',
      seoDesc:
        '결제 전 통신사 락·중국판(CH/A) 듀얼 물리심 기기 여부를 10초 만에 확인하고, 비호환 시 공항 물리 유심·포켓 와이파이·+86 번호 대안과 로밍 비용을 비교하세요.',
      eyebrow: '무료 통신 사전 점검',
      heading: '중국 eSIM 호환·통신사 락 확인 및 로밍 비교기',
      answerFirst:
        '중국 eSIM 실패의 가장 큰 원인은 통신사 컨트리락과 중국판(CH/A)·홍콩판 듀얼 물리심 아이폰입니다. 구매 전 10초 점검으로 공항 물리 유심·포켓 Wi-Fi·+86 대안을 미리 확인하고 내 통신사 로밍 요금과 비교해 보세요.',
      deviceLabel: '1. 휴대폰 기종 및 구매 지역',
      deviceOptions: {
        iphone_intl_esim: '한국·미국·유럽·호주·일본 등 해외 구매 iPhone (XS 이후)',
        iphone_cn_mainland: '중국 본토 구매 iPhone (모델명 끝 CH/A)',
        iphone_hk_macao: '홍콩·마카오 구매 iPhone (모델명 끝 ZA/A)',
        android_esim: 'eSIM/EID 지원 자급제 Android (갤럭시 S23+/플립·폴드, 픽셀 등)',
        other_no_esim: '구형 폰 / eSIM 미지원 기기 (EID 없음)',
      },
      lockLabel: '2. 통신사 락(Carrier Lock) 여부',
      lockOptions: {
        unlocked: '언락됨 (설정에 "SIM 제한 없음")',
        locked: '통신사 락 걸림 (약정/할부 락)',
        unsure: '아직 확인 안 함',
      },
      smsLabel: '3. 중국 +86 문자 인증 번호가 필요하신가요?',
      smsNo: '불필요 — 데이터만 사용 (위챗·알리페이는 한국 번호로 가입 가능)',
      smsYes: '필요 — 현지 배달·대기·일부 미니프로그램용 +86 SMS 필요',
      tripDaysLabel: '중국 체류 일수',
      usageLabel: '하루 예상 데이터 사용량',
      usageOptions: {
        light: '절약 (0.5 GB/일 — 지도, 메신저, 카드)',
        standard: '보통 (1.0 GB/일 — 지도, 번역, 검색)',
        heavy: '다량 (2.0 GB/일 — 테더링, 영상통화, SNS)',
      },
      homeDailyLabel: '내 통신사 로밍 1일 요금 (USD · 직접 입력)',
      esimPackLabel: '확인한 eSIM / 유심 패키지 총액 (USD · 직접 입력)',
      pricingHonestyNote: '사용자 입력 기반 비교입니다. 미검증 업체 가격을 임의로 표기하지 않으며 직접 견적을 입력해 비교합니다.',
      checkBtn: '호환성 확인 및 비교',
      recommendedDataLabel: '권장 데이터 용량 (일수 + 1일 여유)',
      roamingTotalLabel: '통신사 로밍 예상 총액',
      esimEstimateLabel: '입력한 eSIM / 유심 가격',
      savingsLabel: '예상 차이',
      verdicts: {
        esim_ready: {
          badge: 'eSIM 사용 가능',
          title: '언락된 단말기로 중국 여행 eSIM을 사용할 수 있습니다',
          body: '설정에 EID가 있는지 확인한 뒤 출발 전 Wi-Fi에서 설치하고, 도착 후 여행 eSIM의 데이터 로밍만 켜세요.',
          nextStep: '팁: 한국 유심은 데이터 로밍을 끈 채 카드 인증 SMS 수신용으로 유지할 수 있습니다.',
        },
        esim_verify_lock_first: {
          badge: '결제 전 락 상태 확인',
          title: '"SIM 제한 없음" 확인 전에는 eSIM을 구매하지 마세요',
          body: '통신사 락이 있으면 여행 eSIM과 공항 물리 유심 모두 작동하지 않습니다.',
          nextStep: '락이 확인되면 통신사에 해제 요청하거나 포켓 Wi-Fi·로밍을 이용하세요.',
        },
        blocked_carrier_locked: {
          badge: '통신사 락 · eSIM 구매 금지',
          title: '락이 걸린 폰은 여행 eSIM과 현지 물리 유심 모두 불가합니다',
          body: '해제 전 제3자 eSIM이나 공항 유심을 사도 개통되지 않습니다.',
          nextStep: '대안: ①출발 전 통신사 언락 요청 ②공항 포켓 Wi-Fi 대여 ③국내 통신사 로밍 패스.',
        },
        blocked_mainland_cn_no_esim: {
          badge: '중국판 CH/A · 공항 물리 유심 권장',
          title: '중국 본토판(CH/A) iPhone은 듀얼 물리심 구조로 표준 eSIM이 없습니다',
          body: '설정에 "eSIM 추가"가 없다면 eSIM을 사지 말고 여분 물리심 슬롯을 사용하세요.',
          nextStep: '대안: 공항 차이나텔레콤·차이나모바일·차이나유니콤 공식 창구에서 여권 원본으로 여행자 물리 유심(+86 번호 포함) 구매 또는 포켓 Wi-Fi.',
        },
        blocked_hk_dual_sim_check: {
          badge: '홍콩판 ZA/A · 설정 확인 필요',
          title: '대부분의 홍콩·마카오판 iPhone은 듀얼 물리심으로 eSIM이 없습니다',
          body: '설정→셀룰러에서 "eSIM 추가" 유무를 먼저 확인하고 없으면 물리심 슬롯을 활용하세요.',
          nextStep: '대안: 공항 공식 여행자 물리 유심 또는 정식 듀얼넘버 물리 유심.',
        },
        blocked_no_esim_hardware: {
          badge: 'eSIM 미지원 · 물리 유심 / Wi-Fi',
          title: '공항 공식 여행자 물리 유심 또는 포켓 Wi-Fi를 이용하세요',
          body: '언락된 단말기라면 공항에서 물리 유심을 장착해 바로 사용할 수 있습니다.',
          nextStep: '여권 원본을 지참해 공항 공식 통신사 카운터에서 데이터++86 포함 유심을 발급받으세요.',
        },
      },
      plus86Heading: '+86 중국 SMS 번호가 필요하신가요?',
      plus86Body:
        '대부분의 여행 eSIM은 데이터 전용입니다. 위챗·알리페이는 해외 번호로 가입 가능하며, +86 SMS가 꼭 필요하면 공항 공식 3사 창구(여권 원본 실명 등록)나 정식 홍콩·본토 듀얼넘버 통신사 서비스를 이용하세요.',
      lockStepsHeading: '10초 단말기 자가 점검',
      lockSteps: [
        'iPhone: 설정 → 일반 → 정보 → 이동통신사 잠금이 "SIM 제한 없음"인지 확인.',
        'iPhone: 설정 → 셀룰러에 "eSIM 추가"가 있고 정보에 EID 번호가 표시되는지 확인.',
        'Android: 전화 키패드에서 *#06# 입력 후 EID 표시 여부 확인.',
      ],
      disclaimerHeading: '통신 안내 경계',
      disclaimerBody: '단말 지원 및 요금은 제조사·통신사 최신 약관을 확인하세요. 특정 웹사이트 접속을 보장하지 않습니다.',
      tableHeading: '중국 4가지 통신 방식 비교',
      tableHeaders: ['방식', '락 기기 가능?', '+86 SMS?', '여권 창구 방문?', '추천 대상'],
      tableRows: [
        ['사전 여행 eSIM', '불가 (언락+EID 필수)', '보통 데이터 전용', '불필요 (업체 약관 확인)', '언락 아이폰/갤럭시 즉시 개통'],
        ['공항 공식 물리 유심', '불가 (언락 필수)', '가능 (+86 포함)', '필요 (여권 원본)', 'CH/A 기기 또는 +86 SMS 필요'],
        ['공항 포켓 Wi-Fi', '가능 (Wi-Fi 연결)', '없음', '불필요 (수령/반납)', '락 기기 또는 가족·그룹 동행'],
        ['국내 통신사 로밍', '가능', '없음 (기존 번호 유지)', '불필요', '2~4일 단기 출장·락 기기'],
      ],
      relatedGuideLabel: '중국 유심·eSIM·데이터 전체 가이드 보기',
      relatedGuideDesc: '여권 유심 개통과 데이터 절약 팁 정리.',
      faqs: [
        { q: '알리페이·위챗페이에 +86 번호가 꼭 필요한가요?', a: '아니요. 한국 휴대폰 번호로 가입하고 해외 카드를 연결할 수 있습니다.' },
        { q: '중국판(CH/A) 아이폰에서 여행 eSIM을 쓸 수 있나요?', a: '표준 eSIM 하드웨어가 없어 불가합니다. 공항 공식 물리 유심이나 포켓 Wi-Fi를 이용하세요.' },
        { q: '내 아이폰에 통신사 락이 걸렸는지 어떻게 확인하나요?', a: '설정 → 일반 → 정보 → 이동통신사 잠금 항목이 "SIM 제한 없음"이어야 언락 상태입니다.' },
      ],
    },
    allergyHalal: {
      seoTitle: '중국어 음식 알레르기·할랄·채식 큰 글씨 카드 생성기 — Go2China',
      seoDesc:
        '9대 알레르기, 할랄(清真), 돼지고기 제외, 채식 항목을 선택해 중국 식당용 큰 글씨 간체 중국어+병음 카드를 무료로 만들고 PNG로 저장하세요(중국 응급 120 안내 포함).',
      eyebrow: '무료 식이 소통 카드',
      heading: '중국어 음식 알레르기 · 할랄 · 식단 카드 생성기',
      answerFirst:
        '9대 식품 알레르기, 할랄·돼지고기 제외 또는 채식 옵션을 선택하면 식당 직원에게 보여줄 큰 글씨 간체 중국어+병음 카드가 생성됩니다(전체 화면 뒤집기·로컬 PNG 저장 지원). 의사소통 보조 도구일 뿐 의학적 보장이나 교차오염 제로 보증이 아닙니다. 중국 본토 구급차는 120입니다.',
      allergensGroupLabel: '1. 9대 주요 식품 알레르기 (높은 주의 필요)',
      halalDietGroupLabel: '2. 할랄(清真)·돼지고기 제외·채식/비건 규칙',
      prefsGroupLabel: '3. 비의료 식성 요청 (선택)',
      itemLabels: {
        peanut: '땅콩',
        treeNuts: '견과류',
        shellfish: '갑각류 (새우·게 등)',
        fish: '생선 및 액젓',
        egg: '달걀',
        milk: '우유·유제품',
        wheat: '밀·글루텐 및 일반 간장',
        soy: '대두·콩류',
        sesame: '참깨·참기름',
        halal: '엄격한 할랄 (清真)',
        noPork: '돼지고기·라드 제외',
        vegetarian: '채식 (고기·해산물·육수 제외)',
        vegan: '비건 (모든 동물성 제외)',
        noCilantro: '고수 빼 주세요',
        noSpicy: '맵지 않게 해 주세요',
      },
      severeToggle: '중증 알레르기 응급 경고 문구(중국 120) 추가',
      showFullBtn: '직원에게 전체 화면 보여주기',
      flipBtn: '180° 뒤집기',
      downloadPngBtn: 'PNG 이미지 저장 (오프라인)',
      clearBtn: '선택 초기화',
      closeBtn: '닫기',
      emptyState: '위에서 항목을 하나 이상 선택하면 중국어 카드가 생성됩니다.',
      emergencyLineNote: '중국 본토 응급 구급차: 120 (경찰: 110).',
      safetyHeading: '필수 안전 경계 — 의사소통 보조 전용',
      safetyBody:
        '이 카드는 언어 소통 보조 도구일 뿐 의학적 조언, 할랄 인증 또는 알레르기 원료·교차오염 제로 보장이 아닙니다. 중국 주방은 공용 웍·기름·간장·굴소스·라드·고기 육수 사용이 매우 흔하므로 직원이 확실히 확인해 주지 못하면 해당 음식을 드시지 마세요. 중증 알레르기 반응 시 즉시 중국 응급번호 120으로 연락하세요.',
      tableHeading: '중국 요리에서 주의할 숨은 재료 및 중국어 표현',
      tableHeaders: ['항목', '간체 중국어', '병음', '중국 요리 내 주요 숨은 출처'],
      relatedGuideLabel: '중국어 음식 알레르기·식단 전체 가이드 보기',
      relatedGuideDesc: '중국 소스 주의사항과 할랄(清真) 간판 확인 팁.',
      faqs: [
        { q: '카드를 보여주면 교차오염이 100% 차단되나요?', a: '아니요. 공용 조리도구와 소스 혼입 가능성이 있으므로 직원이 확신하지 못하면 다른 메뉴나 식당을 선택하세요.' },
        { q: '중국 본토 응급 구급차 번호는 무엇인가요?', a: '중국 본토 의료 응급 번호는 120(경찰 110)입니다. 119는 화재 전용입니다.' },
        { q: '할랄 식당은 어떻게 찾나요?', a: '간판에 "清真"이 표기된 란저우 우육면·신장 요리점 등을 찾고 매장에서 직접 확인하세요.' },
      ],
    },
  },
  ...TOOLS_B110_UI_EXTRA,
};
