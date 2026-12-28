// Pure client-side prompt router for the zero-login Hero Ask Lio demo deck.
// Order invariant:
//   1. Dining / food allergy / Halal prompts and Taxi / driver address prompts are matched
//      BEFORE payment prompts so localized words for "card" (card / 카드 / carte / tarjeta /
//      карт / بطاق) inside menu or taxi prompts NEVER misroute into the Alipay payment card.
//   2. Payment regex matches payment-specific terms (Alipay, WeChat, Visa, credit/foreign card,
//      fees) rather than bare generic "card" words.

export type HeroPromptCardId = 'itinerary' | 'alipay' | 'menu' | 'taxi';

const MENU_PROMPT_RE =
  /menu|allerg|peanut|cilantro|coriander|halal|pork|veg|gluten|diet|food|eat|dish|菜单|过敏|花生|香菜|点单|清真|素食|알레르기|고수|메뉴|땅콩|식당|할랄|アレルギー|パクチー|ピーナッツ|注文|ハラール|coriandre|arachide|cacahuete|alergia|restaurante|restaurant|арахис|кинз|меню|аллерг|халяль|حساسية|كزبرة|سوداني|مطعم|حلال/i;

const TAXI_PROMPT_RE =
  /taxi|driver|cab|didi|bund|address|ride|airport|打车|司机|外滩|地址|滴滴|택시|기사|와이탄|주소|タクシー|運転|外灘|住所|chauffeur|taxista|dirección|adresse|такси|вайтань|водител|адрес|تاكسي|سائق|بوند|عنوان/i;

const PAYMENT_PROMPT_RE =
  /alipay|wechat|weixin|visa|mastercard|amex|jcb|credit\s*card|debit\s*card|bank\s*card|foreign\s*card|\bpay(?:ment|ing|s)?\b|\bfee(?:s)?\b|支付宝|微信|绑卡|外卡|手续|支付|결제|알리페이|위챗|해외\s*카드|신용카드|登録|決済|クレジットカード|paiement|payer|frais|comisi|pago|pagar|оплат|комисс|привяз|банковск|دفع|رسوم|ربط|ائتمان/i;

const ITINERARY_PROMPT_RE =
  /48|shanghai|suzhou|hsr|train|rail|12306|itinerary|plan|day|hangzhou|高铁|上海|苏州|行程|火车|기차|상하이|쑤저우|고속철|일정|高速鉄道|新幹線|蘇州|プラン|tgv|tren|поезд|шанхай|сучжоу|قطار|شنغهاي|سوتشو/i;

export function matchHeroPromptToCard(raw: string): { id: HeroPromptCardId; fallback: boolean } {
  const q = (raw || '').toLowerCase().trim();
  if (!q) return { id: 'itinerary', fallback: true };
  if (MENU_PROMPT_RE.test(q)) {
    return { id: 'menu', fallback: false };
  }
  if (TAXI_PROMPT_RE.test(q)) {
    return { id: 'taxi', fallback: false };
  }
  if (PAYMENT_PROMPT_RE.test(q)) {
    return { id: 'alipay', fallback: false };
  }
  if (ITINERARY_PROMPT_RE.test(q)) {
    return { id: 'itinerary', fallback: false };
  }
  return { id: 'itinerary', fallback: true };
}
