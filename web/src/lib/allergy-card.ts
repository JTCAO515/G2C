// Pure client-side logic for the Standalone Food Allergy & Halal / Dietary Chinese Card Builder.
// SAFETY REDLINE:
//   - Communication aid ONLY; NEVER a medical diagnosis or allergen-free / zero-cross-contamination guarantee.
//   - Always surfaces mainland China emergency medical number 120 (never 911/999/112).
//   - 100% browser-local; zero server upload and zero PII collection.

export type AllergyCardCategory = 'allergen' | 'halal_diet' | 'dining_pref';

export interface AllergyCardItem {
  id: string;
  category: AllergyCardCategory;
  zh: string;
  pinyin: string;
  hiddenSourcesEn: string;
}

export interface BuiltAllergyCard {
  hasItems: boolean;
  hasMedicalAllergen: boolean;
  hasHalalOrPork: boolean;
  emergencyNumber: '120';
  headerZh: string;
  mainZh: string;
  pinyinLine: string;
  crossContamZh: string;
  severeZh: string;
  selectedIds: string[];
}

// Anchored to Go2China's immutable M5 verified Simplified Chinese allergy staff wording.
export const IMMUTABLE_ALLERGY_TEMPLATE_ZH =
  '我们这桌有人对{}过敏。请不要放，包括调料、酱汁和高汤，也请不要共用锅和油。不确定请告诉我们。';
export const DIET_HEADER_ZH = '我有重要饮食禁忌，请帮我确认：';
export const DIET_CROSS_CONTAM_ZH =
  '请不要放相关配料、酱汁、高汤或猪油，也尽量不要共用锅和油。如果不确定，请直接告诉我，谢谢！';
export const SEVERE_EMERGENCY_ZH =
  '非常重要：我有严重过敏，误食可能危及生命，需要立即送医（急救电话 120）。如无法确认配料，我不会点这道菜。';
export const HALAL_VERIFY_ZH =
  '请问贵店是否有清真（Halal）食材与独立厨具？请务必告知是否含有猪肉、猪油或酒精，谢谢！';

export const ALLERGY_CARD_ITEMS: AllergyCardItem[] = [
  // 9 Closed Major Allergens (aligned with M5 lio_allergy_lexicon.v1.json)
  { id: 'peanut', category: 'allergen', zh: '花生', pinyin: 'huāshēng', hiddenSourcesEn: 'Peanut oil (common in Cantonese/Sichuan cooking), dan dan noodles, cold dishes, hotpot dipping sauces' },
  { id: 'treeNuts', category: 'allergen', zh: '坚果（核桃、腰果、杏仁等）', pinyin: 'jiānguǒ', hiddenSourcesEn: 'Kung Pao dishes, pastries, desserts, herbal teas, vegetarian stir-fries' },
  { id: 'shellfish', category: 'allergen', zh: '虾、蟹等贝壳类海鲜', pinyin: 'xiā xiè bèilèi', hiddenSourcesEn: 'Oyster sauce (蚝油), shrimp paste (虾酱), XO sauce, wonton/dumpling fillings, soups' },
  { id: 'fish', category: 'allergen', zh: '鱼类及鱼露', pinyin: 'yúlèi / yúlù', hiddenSourcesEn: 'Fish sauce (鱼露), fish-flavored broths, dried fish seasonings' },
  { id: 'egg', category: 'allergen', zh: '鸡蛋', pinyin: 'jīdàn', hiddenSourcesEn: 'Egg noodles, fried rice, crispy batters, custard buns, meatball binders' },
  { id: 'milk', category: 'allergen', zh: '牛奶和乳制品', pinyin: 'niúnǎi / rǔzhìpǐn', hiddenSourcesEn: 'Milk tea, bakery buns, buttered dishes, creamy soups, cheese teas' },
  { id: 'wheat', category: 'allergen', zh: '小麦和麸质（含普通酱油）', pinyin: 'xiǎomài / fūzhì / jiàngyóu', hiddenSourcesEn: 'Regular soy sauce (酱油), black vinegar, oyster sauce, noodles, dumplings, flour-thickened gravies' },
  { id: 'soy', category: 'allergen', zh: '大豆及豆制品（含酱油）', pinyin: 'dàdòu / jiàngyóu', hiddenSourcesEn: 'Soybean oil, soy sauce, tofu, fermented bean paste (豆瓣酱), vegetarian mock meats' },
  { id: 'sesame', category: 'allergen', zh: '芝麻和香油', pinyin: 'zhīma / xiāngyóu', hiddenSourcesEn: 'Sesame oil (香油) drizzled at finishing, sesame paste (芝麻酱), hotpot dips, flatbreads' },
  // Halal & Dietary Rules
  { id: 'halal', category: 'halal_diet', zh: '清真饮食（不吃猪肉、猪油、酒精及非清真肉类）', pinyin: 'Qīngzhēn (Halal)', hiddenSourcesEn: 'Lard (猪油) in fried vegetables/pastries, Shaoxing cooking wine (料酒), pork bone stock' },
  { id: 'noPork', category: 'halal_diet', zh: '猪肉和猪油', pinyin: 'zhūròu / zhūyóu', hiddenSourcesEn: 'Pork lard in stir-fried greens, minced pork in mapo tofu/eggplant, pork broth' },
  { id: 'vegetarian', category: 'halal_diet', zh: '所有肉类、海鲜、猪油和肉汤（素食）', pinyin: 'sùshí (bù chī ròu / hǎixiān)', hiddenSourcesEn: 'Oyster sauce, chicken bouillon (鸡精), pork/bone soup bases, lard' },
  { id: 'vegan', category: 'halal_diet', zh: '纯素（不吃肉、海鲜、蛋、奶、蜂蜜和动物油）', pinyin: 'chúnsù (vegan)', hiddenSourcesEn: 'Lard, egg noodles, oyster sauce, honey glazes, milk in bakery bread' },
  // Non-medical dining preferences (clearly separated from allergies)
  { id: 'noCilantro', category: 'dining_pref', zh: '不要香菜', pinyin: 'bú yào xiāngcài', hiddenSourcesEn: 'Often used as fresh garnish on soups, noodles and cold dishes' },
  { id: 'noSpicy', category: 'dining_pref', zh: '不要辣', pinyin: 'bú yào là', hiddenSourcesEn: 'Chili oil (辣椒油) and Sichuan peppercorn (花椒)' },
];

export function buildAllergyHalalCard(input: {
  selectedIds: string[];
  severeMode?: boolean;
}): BuiltAllergyCard {
  const idSet = new Set(input.selectedIds || []);
  const selected = ALLERGY_CARD_ITEMS.filter((item) => idSet.has(item.id));
  if (!selected.length) {
    return {
      hasItems: false,
      hasMedicalAllergen: false,
      hasHalalOrPork: false,
      emergencyNumber: '120',
      headerZh: DIET_HEADER_ZH,
      mainZh: '',
      pinyinLine: '',
      crossContamZh: DIET_CROSS_CONTAM_ZH,
      severeZh: '',
      selectedIds: [],
    };
  }

  const allergens = selected.filter((i) => i.category === 'allergen');
  const diets = selected.filter((i) => i.category === 'halal_diet');
  const prefs = selected.filter((i) => i.category === 'dining_pref');

  const lines: string[] = [];
  if (allergens.length) {
    lines.push(IMMUTABLE_ALLERGY_TEMPLATE_ZH.replace('{}', allergens.map((a) => a.zh).join('、')));
  }
  if (diets.length) {
    lines.push(`饮食要求（不能吃）：${diets.map((d) => d.zh).join('；')}。`);
  }
  if (prefs.length) {
    lines.push(`口味偏好：${prefs.map((p) => p.zh).join('、')}。`);
  }

  const hasHalalOrPork = diets.some((d) => d.id === 'halal' || d.id === 'noPork');
  const crossContamParts = [DIET_CROSS_CONTAM_ZH];
  if (hasHalalOrPork) crossContamParts.push(HALAL_VERIFY_ZH);

  return {
    hasItems: true,
    hasMedicalAllergen: allergens.length > 0,
    hasHalalOrPork,
    emergencyNumber: '120',
    headerZh: DIET_HEADER_ZH,
    mainZh: lines.join('\n'),
    pinyinLine: selected.map((s) => `${s.zh} (${s.pinyin})`).join(' · '),
    crossContamZh: crossContamParts.join('\n'),
    severeZh: input.severeMode ? SEVERE_EMERGENCY_ZH : '',
    selectedIds: selected.map((s) => s.id),
  };
}
