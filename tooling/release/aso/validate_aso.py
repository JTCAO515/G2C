#!/usr/bin/env python3
"""Offline CI validator for Go2China App Store 10-locale (+2 expansion) ASO metadata & 6 CPPs.

Strictly read-only & offline ($0 cost, zero App Store Connect / network calls).
Enforces:
  1. Apple App Store Connect hard char/UTF-8 byte limits & keyword hygiene (zero spaces around commas,
     zero full-width commas, zero duplicates, zero exact/sub-word overlap with App Name/Subtitle,
     100B multi-byte fallback integrity, and trademark-free fallback integrity).
  2. Complete coverage of the 10 mandatory locales (en-US, en-GB, en-AU, zh-Hans, ja, ko, fr-FR,
     de-DE, es-ES, ru) plus 2 spec cross-region expansion locales (es-MX, zh-Hant), strict rejection
     of unknown locale keys, UTF-8/NFC & Unicode Cc/Cf/Cs/Co hygiene, script sanity, anti-placeholder,
     and zero untranslated English copy.
  3. All 9 G2C/Apple compliance redlines scanned on BOTH raw and NFKC-stripped text recursively:
     - Apple 3.1.1 anti-steering (no external web pricing / checkout / /concierge / /start / /layover)
     - Zero VPN / GFW / network circumvention terminology
     - Zero clinical diagnosis / prescription / dosage / medication guidance / allergen-free guarantees
     - Zero counterfeit / fake goods market promotion
     - Zero "unlimited" / "不限次" false promises
     - Zero ADR-0018 / ADR-0010 prohibited commission, scalping, brokering, or unlicensed bundling
     - Zero http:// unencrypted URLs + strict canonical path & offline web/ route existence verification
     - Zero PII or secrets
     - Zero competitor trademark stuffing + independent non-affiliation disclosure per locale
  4. 6 organic-search CPP packs: exact 6 packs × 6 OCR screens (<=48 chars), zero cross-CPP keyword
     overlap, v1.0.0 feature scope discipline, valid locale referential integrity, explicit
     app_deep_link_state gate, and AASA-safe deep link / attribution hygiene.

Usage:
    python3 -B tooling/release/aso/validate_aso.py
    python3 -B tooling/release/aso/validate_aso.py --json
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
from pathlib import Path
import posixpath
import re
import sys
from typing import Any
import unicodedata
from urllib.parse import parse_qs, unquote, urlparse

ASO_DIR = Path(__file__).resolve().parent
REPO_ROOT = ASO_DIR.parents[2]
DEFAULT_METADATA_PATH = ASO_DIR / 'app_store_metadata_10lang.v1.json'
DEFAULT_CPP_PATH = ASO_DIR / 'custom_product_pages_6.v1.json'
APP_FLAGS_PATH = REPO_ROOT / 'tooling/release/app_flags.json'
DEFAULT_WEB_ROOT = REPO_ROOT / 'web'

REQUIRED_10_LOCALES: tuple[str, ...] = (
    'en-US',
    'en-GB',
    'en-AU',
    'zh-Hans',
    'ja',
    'ko',
    'fr-FR',
    'de-DE',
    'es-ES',
    'ru',
)
SPEC_EXPANSION_LOCALES: tuple[str, ...] = ('es-MX', 'zh-Hant')
EXPECTED_ALL_LOCALES: tuple[str, ...] = REQUIRED_10_LOCALES + SPEC_EXPANSION_LOCALES
EXPECTED_ALL_LOCALES_SET: frozenset[str] = frozenset(EXPECTED_ALL_LOCALES)
LATIN_LOCALES: frozenset[str] = frozenset({'en-US', 'en-GB', 'en-AU', 'de-DE', 'fr-FR', 'es-ES', 'es-MX'})
NON_EN_LOCALES: frozenset[str] = frozenset({'zh-Hans', 'zh-Hant', 'ja', 'ko', 'fr-FR', 'de-DE', 'es-ES', 'es-MX', 'ru'})

ASC_LIMITS: dict[str, int] = {
    'app_name': 30,
    'subtitle': 30,
    'keywords': 100,
    'promotional_text': 170,
    'description': 4000,
    'whats_new': 4000,
}
CPP_OCR_HEADLINE_MAX = 48
CPP_KEYWORDS_MAX = 100
CPP_PROMO_MAX = 170
EXPECTED_CPP_IDS: tuple[str, ...] = (
    'cpp-1-240h-visa-transit',
    'cpp-2-alipay-wechat-foreign-card',
    'cpp-3-high-speed-rail-12306',
    'cpp-4-attraction-ticket-drops',
    'cpp-5-canton-fair-yiwu-business',
    'cpp-6-offline-menu-translation',
)
REQUIRED_APP_DEEP_LINK_STATE = 'pending_ios_ul_and_web_311_isolation'

EXPECTED_EMERGENCY_HOTLINES: tuple[str, ...] = ('110', '120', '119', '122', '12308', '12367')
PUBLIC_HOTLINES: frozenset[str] = frozenset({
    '110', '119', '120', '122', '12301', '12306', '12308', '12315', '12345', '12356', '12367',
})
ALLOWED_EMAILS: frozenset[str] = frozenset({'admin@go2china.space'})
ALLOWED_URL_HOSTS: frozenset[str] = frozenset({
    'go2china.space',
    'apps.apple.com',
    'developer.apple.com',
    'www.nia.gov.cn',
    'nia.gov.cn',
    'posts.tenpay.com',
    'kyfw.12306.cn',
    'ticket.dpm.org.cn',
})

# Path segments forbidden ANYWHERE on go2china.space URLs inside ASO/CPP copy (Apple 3.1.1).
APPLE_311_FORBIDDEN_SEGMENTS: frozenset[str] = frozenset({'concierge', 'checkout', 'start'})
# Additional segments forbidden in CPP landing/deep-link URLs (AASA excluded or /start CTA surfaces).
CPP_EXCLUDED_SEGMENTS: frozenset[str] = APPLE_311_FORBIDDEN_SEGMENTS | frozenset({
    'layover',
    'api',
    'login',
    'chat',
    'privacy',
})
LOCALE_URL_PREFIXES: frozenset[str] = frozenset({'zh', 'en', 'ja', 'ko', 'fr', 'de', 'es', 'ru', 'ar'})
ALLOWED_AASA_DEEP_LINK_EXACT_ROOTS: frozenset[str] = frozenset({'/plan'})
ALLOWED_AASA_DEEP_LINK_DIR_PREFIXES: tuple[str, ...] = ('/plan/', '/t/', '/c/', '/r/', '/h/')

# Aligned with web/vercel.json ("trailingSlash": false) and built page <link rel="canonical">.
EXPECTED_MARKETING_URLS: dict[str, str] = {
    'en-US': 'https://go2china.space/',
    'en-GB': 'https://go2china.space/',
    'en-AU': 'https://go2china.space/',
    'zh-Hans': 'https://go2china.space/zh',
    'zh-Hant': 'https://go2china.space/zh',
    'ja': 'https://go2china.space/ja',
    'ko': 'https://go2china.space/ko',
    'fr-FR': 'https://go2china.space/fr',
    'de-DE': 'https://go2china.space/de',
    'es-ES': 'https://go2china.space/es',
    'es-MX': 'https://go2china.space/es',
    'ru': 'https://go2china.space/ru',
}

# Neutral function words ignored when checking multi-word keyword sub-word overlap with name/subtitle.
SUBWORD_OVERLAP_STOPWORDS: frozenset[str] = frozenset({
    'the', 'and', 'for', 'sin', 'con', 'por', 'para', 'del', 'las', 'los',
    'les', 'des', 'aux', 'sur', 'und', 'mit', 'für', 'von', 'der', 'die', 'das',
    'для', 'без', 'de', 'du', 'la', 'le', 'en', 'el', 'et', 'in', 'on', 'to',
    'of', 'or', 'no', 'so', 'by', 'im', 'am', 'zu',
})

# Localized boundary cues required in every locale description.
LOCALE_DESCRIPTION_CUES: dict[str, dict[str, tuple[str, ...]]] = {
    'en-US': {
        'ai_disclaimer': ('ai-generated', 'mistakes'),
        'non_medical': ('not medical', 'immigration advice', 'communication aids only'),
        'no_in_app_pay': ('no in-app payments',),
        'passport_stamp': ('passport',),
        'independent_app': ('independent app', 'not affiliated'),
    },
    'en-GB': {
        'ai_disclaimer': ('ai-generated', 'mistakes'),
        'non_medical': ('not medical', 'immigration advice', 'communication aids only'),
        'no_in_app_pay': ('no in-app payments',),
        'passport_stamp': ('passport',),
        'independent_app': ('independent app', 'not affiliated'),
    },
    'en-AU': {
        'ai_disclaimer': ('ai-generated', 'mistakes'),
        'non_medical': ('not medical', 'immigration advice', 'communication aid only'),
        'no_in_app_pay': ('no in-app payments',),
        'passport_stamp': ('passport',),
        'independent_app': ('independent app', 'not affiliated'),
    },
    'zh-Hans': {
        'ai_disclaimer': ('ai 生成', '误差'),
        'non_medical': ('非医疗', '出入境建议', '沟通辅助'),
        'no_in_app_pay': ('不在 app 内收取',),
        'passport_stamp': ('护照印章',),
        'independent_app': ('独立应用声明', '无隶属'),
    },
    'zh-Hant': {
        'ai_disclaimer': ('ai 回覆', '誤差'),
        'non_medical': ('非醫療', '出入境建議', '溝通輔助'),
        'no_in_app_pay': ('不在 app 內收費',),
        'passport_stamp': ('護照入境章',),
        'independent_app': ('獨立應用聲明', '無隸屬'),
    },
    'ja': {
        'ai_disclaimer': ('ai が生成', '誤り'),
        'non_medical': ('医療', '出入国判断', 'コミュニケーション補助'),
        'no_in_app_pay': ('アプリ内課金・直接予約なし',),
        'passport_stamp': ('パスポート',),
        'independent_app': ('独立アプリ表記', '提携・関連していません'),
    },
    'ko': {
        'ai_disclaimer': ('ai가 생성', '오류'),
        'non_medical': ('의료', '출입국 자문', '의사소통 보조'),
        'no_in_app_pay': ('앱 내 결제·예약 없음',),
        'passport_stamp': ('여권',),
        'independent_app': ('독립 앱 안내', '제휴·관련이 없습니다'),
    },
    'fr-FR': {
        'ai_disclaimer': ('générées par ia', 'erreurs'),
        'non_medical': ('pas un avis médical', 'migratoire', 'communication uniquement'),
        'no_in_app_pay': ('aucun paiement',),
        'passport_stamp': ('passeport',),
        'independent_app': ('application indépendante', 'non affiliée'),
    },
    'de-DE': {
        'ai_disclaimer': ('per ki erstellt', 'fehler'),
        'non_medical': ('keine medizinische', 'einwanderungsrechtliche', 'kommunikationshilfen'),
        'no_in_app_pay': ('keine in-app-zahlungen',),
        'passport_stamp': ('reisepass',),
        'independent_app': ('unabhängige app', 'nicht verbunden'),
    },
    'es-ES': {
        'ai_disclaimer': ('generadas por ia', 'errores'),
        'non_medical': ('no sustituye asesoramiento médico', 'migratorio', 'ayudas de comunicación'),
        'no_in_app_pay': ('sin pagos ni reservas',),
        'passport_stamp': ('pasaporte',),
        'independent_app': ('app independiente', 'no está afiliada'),
    },
    'es-MX': {
        'ai_disclaimer': ('generadas por ia', 'errores'),
        'non_medical': ('no es asesoría médica', 'migratoria', 'apoyo de comunicación'),
        'no_in_app_pay': ('sin pagos ni reservas',),
        'passport_stamp': ('pasaporte',),
        'independent_app': ('app independiente', 'no está afiliada'),
    },
    'ru': {
        'ai_disclaimer': ('создаются ии', 'ошибки'),
        'non_medical': ('не является медицинской', 'миграционной', 'только для общения'),
        'no_in_app_pay': ('без встроенных платежей',),
        'passport_stamp': ('паспорте',),
        'independent_app': ('независимое приложение', 'не связано'),
    },
}

# --- Regex Patterns ---

FORBIDDEN_PLACEHOLDER_RE = re.compile(
    r'(?<![A-Za-z])(?:TODO|FIXME|TBD|PLACEHOLDER|LOREM IPSUM|INSERT[_ ]HERE)(?![A-Za-z])'
    r'|待\s*#\d+|(?i:pending\s+#\d+)|\{\{[^}]+\}\}|\[TBD\]'
)
HTTP_PLAIN_RE = re.compile(r'http://', re.IGNORECASE)
URL_EXTRACT_RE = re.compile(r'https?://[^\s\])>,"\'`））」】》。、，；：·]+', re.IGNORECASE)
RAW_PATH_TRAVERSAL_RE = re.compile(r'(?:\.\.|//|\\|%2e|%2f|%5c|%00)', re.IGNORECASE)

HOTLINE_RE = re.compile(
    r'(?<!\d)(?:\+86-(?:10-)?)?(?:110|120|119|122|12301|12308|12315|12345|12356|12367)(?!\d)'
)
FOREIGN_EMERGENCY_RE = re.compile(r'(?<!\d)(?:911|999|112|000)(?!\d)')
FOREIGN_NEGATION_RE = re.compile(
    r'(?:not|no|non|pas|не|非|不是|ではなく|아니라)\s*$',
    re.IGNORECASE,
)

# English-only leak detector for fr/es/de prose (aligned with scripts/check_i18n_high_risk_parity.py).
ENGLISH_ONLY_WORDS_RE = re.compile(
    r"\b(?:the|you|your|yours|they|them|their|we|our|please|immediately|nearest|someone|anything|"
    r"cannot|can't|don't|doesn't|isn't|aren't|won't|should|could|would|must|before|after|because|"
    r"about|which|where|when|while|without|within|through|between|against|during|until|always|"
    r"never|only|also|keep|call|ask|tell|show|check|need|unsafe|receipts|stay|days|left|exit|"
    r"notice|wins|rules|stored|phone|device|kitchen|shared|seasonings|tasting|guarantee|overstay|"
    r"embassy|consulate|fire|theft|robbery|scam|passport|airport|driver|address|carrier|booking|"
    r"links|privacy|policy|account|settings|memory|location|feedback|helpful|generated|mistakes|"
    r"important|official|with|from|this|that|these|those|have|has|will|if|and|not)\b",
    re.IGNORECASE,
)

# 1. Apple 3.1.1 external purchase / pricing steering & bare checkout/concierge/start paths
APPLE_311_STEERING_RE = re.compile(
    r'(?:cheaper\s+on\s+(?:our\s+)?web(?:site)?'
    r'|save\s+\d+%\s+(?:on\s+(?:our\s+)?web|online|outside\s+the\s+app)'
    r'|buy\s+(?:directly\s+)?on\s+(?:our\s+)?web(?:site)?'
    r'|subscribe\s+on\s+(?:our\s+)?web(?:site)?'
    r'|(?:avoid|skip|bypass)\s+apple\s+(?:tax|fee|fees|commission|iap)'
    r'|(?:绕过|繞過|避开|避開)苹果(?:税|稅|抽成|手续费|手續費|内购|內購)'
    r'|(?:checkout|buy)\.stripe\.com|stripe\.com/pay'
    r'|(?:checkout\.)?airwallex\.com'
    r'|go2china\.space/(?:[a-z]{2}/)?(?:checkout|concierge|start)(?:\b|/|\?|#|$)'
    r'|(?<![A-Za-z0-9_.-])/(?:[a-z]{2}/)?(?:checkout|concierge|start)(?:\b|/|\?|#|$)'
    r'|官网更便宜|网页(?:端)?购买更(?:优惠|便宜)|去网页端付款)',
    re.IGNORECASE,
)

# 2. VPN / GFW / circumvention terms across all supported languages
VPN_GFW_RE = re.compile(
    r'(?:\bvpn\b|\bgfw\b|great\s+firewall|bypass\s+(?:the\s+)?(?:gfw|firewall|censorship|block)'
    r'|\bcircumvent\w*\b|shadowsocks|v2ray|trojan-go|\bclash\s+proxy\b'
    r'|翻墙|翻牆|梯子|科学上网|科學上網|防火长城|防火長城|绕过墙|繞過牆|穿墙|穿牆'
    r'|壁を越え|방화벽\s*우회|우회\s*접속'
    r'|contourner\s+le\s+pare-feu|firewall\s+umgehen|umgehen\s+der\s+firewall'
    r'|обойти\s+блокировк|обход\s+блокировок|saltar\s+el\s+(?:bloqueo|cortafuegos)'
    r'|data\s+routing\s+region)',
    re.IGNORECASE,
)

# 3. Clinical diagnosis / prescription / dosage / medication guidance / allergen-free guarantee promises
CLINICAL_RX_RE = re.compile(
    r'(?:\bprescrib(?:e|es|ed|ing)\b|\bprescription(?:s)?\b|\bclinical\s+diagnosis\b'
    r'|\bdiagnos(?:e|es|ing)\s+(?:your|any|disease|illness|symptoms|allerg)'
    r'|\bcures?\s+(?:disease|illness|allergy)|\bmedical\s+treatment\b'
    r'|\brecommended\s+dosage\b|\bdrug\s+dosage\b|\bmedication\s+guidance\b'
    r'|\bdosage\s*[:：]?\s*\d+\s*(?:mg|ml|mcg|g|iu|tablets?|pills?|capsules?)\b'
    r'|\btake\s+\d+\s*(?:mg|ml|mcg|tablets?|pills?|capsules?)\b'
    r'|\bguaranteed\s+(?:allergen|peanut|gluten|nut)-free\b|\b100%\s+allergen-free\b'
    r'|\bzero\s+cross-contamination\s+guarantee\b'
    r'|临床诊断|臨床診斷|开处方|開處方|处方药推荐|處方藥推薦|包治百病'
    r'|药品剂量|藥品劑量|用药指导|用藥指導|服用剂量|服用劑量|保证不过敏|保證不過敏|零过敏保证|零過敏保證'
    r'|処方箋|推奨用量|처방전|복용량\s*안내|verschreib(?:en|ung)|Dosierungsempfehlung'
    r'|ordonnance\s+médicale|posologie|receta\s+médica|dosis\s+recomendada|рецепт\s+врача|рекомендуемая\s+дозировка)',
    re.IGNORECASE,
)
AFFIRMATIVE_GUARANTEE_RE = re.compile(
    r'(?:\bguarantee[ds]?\b|\b100%\s+safe\b|\bguaranteed\s+entry\b|\bguaranteed\s+visa\b'
    r'|保证入境|保證入境|包过签|包過簽|保证有票|保證有票|100%不过敏|100%不過敏)',
    re.IGNORECASE,
)
NEGATED_CONTEXT_RE = re.compile(
    r'(?:not|no|never|zero|without|non|pas|keine|sin|не|非|不|無|无|零)\s*$',
    re.IGNORECASE,
)

# 4. Counterfeit / fake goods markets
FAKE_GOODS_RE = re.compile(
    r'(?:\bcounterfeit(?:s)?\b|\breplica\s+(?:watches|bags|shoes|luxury|designer|market|goods)\b'
    r'|\bknockoff(?:s)?\b|\bsuperfake(?:s)?\b|\bfake\s+(?:market|goods|bags|watches|luxury|designer)\b'
    r'|\bsilk\s+market\s+fakes?\b'
    r'|假货|假貨|高仿|A货|A貨|精仿|仿品|原单复刻|山寨货|山寨貨'
    r'|contrefaçon|Fälschung(?:en)?|falsificaci(?:ón|ones)|подделк[аи]|偽物|コピー品|짝퉁|가품)',
    re.IGNORECASE,
)

# 5. "Unlimited" / "不限次" false promises
UNLIMITED_RE = re.compile(
    r'(?:\bunlimited\b|\binfinite\s+(?:ai|chat|messages|queries|translations)\b'
    r'|\bno\s+usage\s+limits?\b|\bunrestricted\s+access\b'
    r'|无限次|無限次|不限次|不限量|无限使用|無限使用|无限提问|無限提問'
    r'|無制限|무제한|unbegrenzt\w*|unlimitiert\w*|illimité(?:e|s)?|ilimitad[oa]s?|безлимит\w*|неограничен\w*)',
    re.IGNORECASE,
)

# 6. ADR-0018 & ADR-0010 prohibited commission / scalping / brokering / unlicensed bundle claims
ADR0018_VIOLATION_RE = re.compile(
    r'(?:hospital\s+(?:kickback|referral\s+(?:fee|commission))|公立医院回扣|医院返佣|醫院返傭'
    r'|commission-ranked|paid\s+placement|sponsored\s+ranking|高佣优先|高傭優先|付费排名|付費排名|返佣推荐|返傭推薦'
    r'|代抢票|代搶票|代抢|代搶|黄牛票|黃牛票|加价代购|加價代購'
    r'|we\s+book\s+(?:forbidden\s+city|palace\s+museum)\s+for\s+you'
    r'|vip\s+skip-the-line\s+(?:forbidden\s+city|palace\s+museum)'
    r'|all-inclusive\s+(?:china\s+)?tour\s+package|bundled\s+flight\s*\+\s*hotel|打包跟团游|打包跟團遊'
    r'|代签贸易合同|代簽貿易合同|代收货款|代收貨款|guaranteed\s+factory\s+inspection)',
    re.IGNORECASE,
)
SCALPING_WORD_RE = re.compile(r'\b(?:scalping|scalper|ticket\s+markup(?:s)?|in-app\s+markup(?:s)?)\b', re.IGNORECASE)

# 6b. Active v1.0.0 CPP scope guard (forbids promising paid human concierge / remote phone support in v1.0.0 CPPs)
CPP_V1_SCOPE_RE = re.compile(
    r'(?:\bconcierge\b|\bbilingual\s+(?:remote\s+)?(?:chinese\s+)?phone\s+support\b|\bremote\s+bilingual\s+support\b)',
    re.IGNORECASE,
)

# 6c. Apple 2.3.1 v1.0 feature-flag lockstep guard: forbids eSIM in user-facing ASO/CPP titles,
# subtitles, promo & release notes when G2C_COMMERCE_ESIM_ENABLED is off in app_flags.json.
ESIM_TERM_RE = re.compile(r'(?:\be[\s-]*sim\b|이심)', re.IGNORECASE)
ESIM_PURCHASE_CLAIM_RE = re.compile(
    r'(?:\b(?:buy|purchase|order|activate|in-app)\s+(?:a\s+|an\s+|china\s+)?e[\s-]*sim\b'
    r'|\be[\s-]*sim\s+(?:checkout|store|plans?|packages?|data\s+plans?)\b'
    r'|(?:购买|購買|开通|開通|内置|內置)\s*e[\s-]*sim|e[\s-]*sim\s*(?:套餐|购卡|購卡))',
    re.IGNORECASE,
)

# 7. Competitor trademarks (never allowed anywhere in ASO / CPP).
COMPETITOR_TRADEMARK_RE = re.compile(
    r'(?:\bTripAdvisor\b|\bLonely\s+Planet\b|\bGoogle\s+Maps\b|\bGoogle\s+Translate\b'
    r'|\bDeepL\b|\bPapago\b|\bPleco\b|\bAiralo\b|\bHolafly\b|\bUbigi\b|\bNomad\s+eSIM\b'
    r'|\bSaily\b|\bYesim\b|\bMaya\s+Mobile\b|\bKlook\b|\bGetYourGuide\b|\bViator\b'
    r'|\bBooking\.com\b|\bExpedia\b|\bAgoda\b|\bAirbnb\b|\bSkyscanner\b|\bRome2Rio\b'
    r'|\bWanderlog\b|\bPolarsteps\b|\bTripIt\b|\bKayak\b|\bUber\b|\bGrab\b|\bLyft\b'
    r'|\bCtrip\b|携程|攜程|\bQunar\b|去哪儿|去哪兒|\bFliggy\b|飞猪|飛豬'
    r'|\bMeituan\b|美团|美團|\bDianping\b|大众点评|大眾點評'
    r'|\bXiaohongshu\b|小红书|小紅書|\bRedNote\b|\bBaidu\s+Maps\b|百度地图|百度地圖'
    r'|\bApple\s+Maps\b|\bChatGPT\b|\bOpenAI\b|\bClaude\b|\bAnthropic\b|\bPerplexity\b|\bGemini\b)',
    re.IGNORECASE,
)
# Handoff-only external brands forbidden in discovery/ranking slots (name/subtitle/keywords/promo/CPP headlines).
DISCOVERY_FORBIDDEN_PARTNER_RE = re.compile(
    r'(?:\bTrip\.com\b|\bAmap\b|高德地图|高德地圖|高徳地図)',
    re.IGNORECASE,
)
# Third-party commercial marks forbidden inside trademark-free fallback fields.
THIRD_PARTY_TRADEMARK_FALLBACK_RE = re.compile(
    r'(?:\bAlipay\b|\bWeChat\b|\bWeixin\b|\bDiDi\b|\bAmap\b|\bTrip\.com\b|\bTenpay\b'
    r'|支付宝|支付寶|微信|滴滴|高德|高徳|알리페이|위챗|디디)',
    re.IGNORECASE,
)

# 8. Secrets & PII patterns (aligned with scripts/check_app_store_compliance.py)
SECRET_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ('private_key', re.compile(r'-----BEGIN (?:RSA |EC |DSA |OPENSSH |ENCRYPTED )?PRIVATE KEY-----')),
    ('api_key', re.compile(r'\b(?:sk-[A-Za-z0-9_-]{12,}|sk_(?:live|test)_[A-Za-z0-9_-]{12,})\b')),
    ('github_token', re.compile(r'\b(?:gh[po]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,})\b')),
    ('google_api_key', re.compile(r'\bAIza[0-9A-Za-z_-]{35}\b')),
    ('aliyun_access_key', re.compile(r'\bLTAI[0-9A-Za-z]{12,}\b')),
    ('aws_access_key', re.compile(r'\bAKIA[0-9A-Z]{16}\b')),
    ('bare_jwt', re.compile(r'\beyJ[A-Za-z0-9_-]{8,}\.eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b')),
    ('bearer_token', re.compile(r'\bBearer\s+[A-Za-z0-9._-]{20,}\b')),
)
EMAIL_RE = re.compile(r'(?i)\b([A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,})\b')
CN_ID_RE = re.compile(
    r'(?<![0-9A-Fa-f])[1-9]\d{5}(?:19|20)\d{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])\d{3}[\dXx](?![0-9A-Fa-f])'
)
US_SSN_RE = re.compile(r'(?<!\d)\d{3}-\d{2}-\d{4}(?!\d)')
CN_MOBILE_RE = re.compile(r'(?<![0-9A-Fa-f])(?:\+?86[\s-]?)?1[3-9]\d[\s-]?\d{4}[\s-]?\d{4}(?![0-9A-Fa-f])')
CARD_RE = re.compile(
    r'(?<![0-9A-Fa-f])(?:\d{4}[ -]){2,3}\d{1,7}(?![0-9A-Fa-f])'
    r'|(?<![0-9A-Fa-f])\d{13,19}(?![0-9A-Fa-f])'
)
ROOM_NUMBER_RE = re.compile(r'\b(?:Room|Rm\.?)\s*#?\d{3,4}\b|房间号\s*[:：]?\s*\d{3,4}', re.IGNORECASE)
PASSPORT_NUMBER_RE = re.compile(r'(?:passport\s*(?:no\.?|number|#)\s*[:：]?\s*[A-Z0-9]{6,10}|护照号\s*[:：]?\s*[A-Z0-9]{6,10})', re.IGNORECASE)


@dataclass(frozen=True)
class Violation:
    check: str
    location: str
    message: str


def _passes_luhn(digits: str) -> bool:
    if not (13 <= len(digits) <= 19) or not digits.isdigit():
        return False
    total = 0
    double = False
    for ch in reversed(digits):
        d = ord(ch) - 48
        if double:
            d *= 2
            if d > 9:
                d -= 9
        total += d
        double = not double
    return total % 10 == 0


def load_json_strict(path: Path) -> dict[str, Any]:
    raw = path.read_bytes()
    if raw.startswith(b'\xef\xbb\xbf'):
        raise ValueError(f'{path}: UTF-8 BOM is forbidden')
    text = raw.decode('utf-8')

    def _no_dups(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        out: dict[str, Any] = {}
        for k, v in pairs:
            if k in out:
                raise ValueError(f'{path}: duplicate JSON key {k!r}')
            out[k] = v
        return out

    doc = json.loads(text, object_pairs_hook=_no_dups)
    if not isinstance(doc, dict):
        raise ValueError(f'{path}: top-level JSON must be an object')
    return doc


def _is_forbidden_unicode_char(ch: str, *, allow_newlines: bool) -> bool:
    if allow_newlines and ch == '\n':
        return False
    cp = ord(ch)
    if cp in (0x034F, 0x180E, 0xFFFD):
        return True
    if (0xFE00 <= cp <= 0xFE0F) or (0xE0100 <= cp <= 0xE01EF):
        return True
    return unicodedata.category(ch) in ('Cc', 'Cf', 'Cs', 'Co')


def _strip_invisible_and_nfkc(text: str) -> str:
    """Strip invisible/format/control/variation-selector codepoints and NFKC-normalize for redline scanning."""
    cleaned = ''.join(ch for ch in text if not _is_forbidden_unicode_char(ch, allow_newlines=True))
    return unicodedata.normalize('NFKC', cleaned)


def _has_han(text: str) -> bool:
    return any('\u4e00' <= ch <= '\u9fff' for ch in text)


def _has_kana(text: str) -> bool:
    return any('\u3040' <= ch <= '\u30ff' for ch in text)


def _has_kana_or_kanji(text: str) -> bool:
    return _has_kana(text) or _has_han(text)


def _has_cyrillic(text: str) -> bool:
    return any('\u0400' <= ch <= '\u052f' for ch in text)


def _has_hangul(text: str) -> bool:
    return any('\uac00' <= ch <= '\ud7af' for ch in text)


def _extract_hotlines(text: str) -> set[str]:
    return set(HOTLINE_RE.findall(text))


def _check_utf8_hygiene(text: str, loc: str, *, allow_newlines: bool) -> list[Violation]:
    violations: list[Violation] = []
    for ch in text:
        if _is_forbidden_unicode_char(ch, allow_newlines=allow_newlines):
            if ch in ('\n', '\r') and not allow_newlines:
                violations.append(Violation('utf8_hygiene', loc, 'unexpected newline/CR in single-line field'))
            elif ch == '\r':
                violations.append(Violation('utf8_hygiene', loc, 'contains CR (\\r) line ending'))
            else:
                violations.append(
                    Violation(
                        'utf8_hygiene',
                        loc,
                        f'contains forbidden Unicode char U+{ord(ch):04X} (category {unicodedata.category(ch)})',
                    )
                )
            break
    if unicodedata.normalize('NFC', text) != text:
        violations.append(Violation('utf8_hygiene', loc, 'text is not Unicode NFC normalized'))
    if not allow_newlines and text != text.strip():
        violations.append(Violation('utf8_hygiene', loc, 'contains leading or trailing whitespace'))
    return violations


def _canonicalize_url_path(raw_path: str, loc: str) -> tuple[str | None, list[Violation]]:
    """Decode percent-encoding to fixed point and normalize path; fail closed on traversal or obfuscation."""
    violations: list[Violation] = []
    path_nfkc = _strip_invisible_and_nfkc(raw_path or '/')
    if RAW_PATH_TRAVERSAL_RE.search(path_nfkc):
        violations.append(Violation('url_obfuscation', loc, f'forbidden traversal/encoded/double-slash sequence in {raw_path!r}'))
        return None, violations

    decoded = path_nfkc
    for _ in range(8):
        nxt = unquote(decoded)
        if nxt == decoded:
            break
        decoded = nxt
    else:
        violations.append(Violation('url_obfuscation', loc, f'URL path failed to stabilize after repeated unquote: {raw_path!r}'))
        return None, violations

    decoded = _strip_invisible_and_nfkc(decoded)
    if '..' in decoded or '//' in decoded or '\\' in decoded or '\x00' in decoded:
        violations.append(Violation('url_obfuscation', loc, f'decoded path contains traversal or invalid slash: {decoded!r}'))
        return None, violations

    norm = posixpath.normpath(decoded if decoded.startswith('/') else '/' + decoded)
    if not norm.startswith('/'):
        norm = '/' + norm
    return norm.lower(), violations


def _check_web_route_exists(norm_path: str, loc: str, web_root: Path) -> list[Violation]:
    if norm_path == '/':
        if (web_root / 'index.html').is_file():
            return []
        return [Violation('web_route_missing', loc, f'missing web root index.html for {norm_path!r}')]
    rel = norm_path.lstrip('/')
    if (web_root / rel / 'index.html').is_file() or (web_root / f'{rel}.html').is_file():
        return []
    return [Violation('web_route_missing', loc, f'go2china.space path {norm_path!r} has no built page under {web_root}')]


def _check_g2c_url(
    raw_url: str,
    loc: str,
    *,
    forbidden_segments: frozenset[str] = APPLE_311_FORBIDDEN_SEGMENTS,
    require_aasa_deep_link: bool = False,
    expected_cpp_id: str | None = None,
    forbid_non_root_trailing_slash: bool = True,
    web_root: Path | None = None,
) -> list[Violation]:
    violations: list[Violation] = []
    if not isinstance(raw_url, str) or not raw_url.strip():
        return [Violation('url_policy', loc, 'URL must be a non-empty string')]

    violations.extend(_check_utf8_hygiene(raw_url, loc, allow_newlines=False))
    url_norm = _strip_invisible_and_nfkc(raw_url).strip()
    parsed = urlparse(url_norm)

    if parsed.scheme.lower() != 'https':
        violations.append(Violation('https_only', loc, f'non-HTTPS URL {raw_url!r}'))
        return violations
    if parsed.username or parsed.password or parsed.port is not None:
        violations.append(Violation('url_obfuscation', loc, f'userinfo or explicit port forbidden in {raw_url!r}'))
        return violations
    if (parsed.hostname or '').lower() != 'go2china.space':
        violations.append(Violation('url_policy', loc, f'URL host must be go2china.space: {raw_url!r}'))
        return violations

    raw_path = parsed.path or '/'
    if forbid_non_root_trailing_slash and raw_path != '/' and raw_path.endswith('/'):
        violations.append(Violation('url_canonical', loc, f'non-root URL must omit trailing slash per vercel.json: {raw_url!r}'))

    norm_path, path_viols = _canonicalize_url_path(raw_path, loc)
    violations.extend(path_viols)
    if norm_path is None:
        return violations

    segments = [seg for seg in norm_path.split('/') if seg]
    checked_segments: list[str] = []
    if segments:
        checked_segments.append(segments[0])
        if len(segments) >= 2 and (segments[0] in LOCALE_URL_PREFIXES or re.fullmatch(r'[a-z]{2}', segments[0])):
            checked_segments.append(segments[1])
    for seg in set(checked_segments) | set(segments):
        if seg in forbidden_segments:
            check_name = 'apple_3_1_1' if seg in (APPLE_311_FORBIDDEN_SEGMENTS | {'layover'}) else 'url_policy'
            violations.append(Violation(check_name, loc, f'forbidden path segment {seg!r} in {raw_url!r} (normalized {norm_path!r})'))
            break

    if require_aasa_deep_link:
        is_allowed_aasa = (
            norm_path in ALLOWED_AASA_DEEP_LINK_EXACT_ROOTS
            or any(norm_path.startswith(prefix) for prefix in ALLOWED_AASA_DEEP_LINK_DIR_PREFIXES)
        )
        if not is_allowed_aasa:
            violations.append(
                Violation(
                    'deep_link',
                    loc,
                    f'normalized path {norm_path!r} not in exact AASA allowlist ({sorted(ALLOWED_AASA_DEEP_LINK_EXACT_ROOTS)} or {ALLOWED_AASA_DEEP_LINK_DIR_PREFIXES})',
                )
            )
        if expected_cpp_id is not None:
            qs = parse_qs(parsed.query, keep_blank_values=True)
            if qs.get('cpp') != [expected_cpp_id]:
                violations.append(
                    Violation('attribution', loc, f'query param cpp={qs.get("cpp")!r} must equal {[expected_cpp_id]!r}')
                )

    if web_root is not None and web_root.is_dir():
        violations.extend(_check_web_route_exists(norm_path, loc, web_root))

    return violations


def _scan_compliance_single(
    text: str,
    loc: str,
    *,
    is_discovery_slot: bool,
    allow_handoff_partners: bool,
    is_v1_cpp_active_copy: bool,
    web_root: Path | None,
) -> list[Violation]:
    violations: list[Violation] = []

    if FORBIDDEN_PLACEHOLDER_RE.search(text):
        violations.append(Violation('placeholder', loc, f'contains forbidden placeholder token in {text[:80]!r}'))

    if HTTP_PLAIN_RE.search(text):
        violations.append(Violation('https_only', loc, 'contains unencrypted http:// URL'))

    for url_m in URL_EXTRACT_RE.finditer(text):
        raw_url = url_m.group(0).rstrip('.,;:·。；，')
        parsed = urlparse(raw_url)
        host = (parsed.hostname or '').lower()
        if parsed.scheme.lower() != 'https':
            violations.append(Violation('https_only', loc, f'non-HTTPS URL {raw_url!r}'))
        elif host not in ALLOWED_URL_HOSTS:
            violations.append(Violation('url_allowlist', loc, f'unapproved URL host {host!r} in {raw_url!r}'))
        elif host == 'go2china.space':
            violations.extend(
                _check_g2c_url(
                    raw_url,
                    loc,
                    forbidden_segments=APPLE_311_FORBIDDEN_SEGMENTS,
                    forbid_non_root_trailing_slash=False,
                    web_root=web_root,
                )
            )

    if APPLE_311_STEERING_RE.search(text):
        violations.append(Violation('apple_3_1_1', loc, 'matches Apple 3.1.1 external web pricing/checkout steering'))

    vpn_m = VPN_GFW_RE.search(text)
    if vpn_m:
        violations.append(Violation('vpn_gfw', loc, f'contains forbidden VPN/GFW/circumvention term {vpn_m.group(0)!r}'))

    rx_m = CLINICAL_RX_RE.search(text)
    if rx_m:
        violations.append(Violation('clinical_rx', loc, f'contains forbidden clinical diagnosis/prescription/dosage term {rx_m.group(0)!r}'))

    for gm in AFFIRMATIVE_GUARANTEE_RE.finditer(text):
        prefix = text[max(0, gm.start() - 24):gm.start()]
        if not NEGATED_CONTEXT_RE.search(prefix):
            violations.append(Violation('false_guarantee', loc, f'unnegated guarantee claim {gm.group(0)!r}'))

    fake_m = FAKE_GOODS_RE.search(text)
    if fake_m:
        violations.append(Violation('fake_goods', loc, f'contains forbidden counterfeit/fake-goods term {fake_m.group(0)!r}'))

    unlim_m = UNLIMITED_RE.search(text)
    if unlim_m:
        violations.append(Violation('unlimited_promise', loc, f'contains forbidden unlimited promise {unlim_m.group(0)!r}'))

    adr_m = ADR0018_VIOLATION_RE.search(text)
    if adr_m:
        violations.append(Violation('adr_0018', loc, f'contains ADR-0018/ADR-0010 prohibited claim {adr_m.group(0)!r}'))

    for sm in SCALPING_WORD_RE.finditer(text):
        prefix = text[max(0, sm.start() - 48):sm.start()]
        if not re.search(r'(?:no|zero|never|without|anti-?)\b[^.!?\n]*$', prefix, re.IGNORECASE):
            violations.append(Violation('adr_0018', loc, f'affirmative scalping/markup claim {sm.group(0)!r}'))

    if is_v1_cpp_active_copy:
        scope_m = CPP_V1_SCOPE_RE.search(text)
        if scope_m:
            violations.append(Violation('v1_scope', loc, f'v1.0.0 CPP copy must not promise unshipped service {scope_m.group(0)!r}'))

    tm_m = COMPETITOR_TRADEMARK_RE.search(text)
    if tm_m:
        violations.append(Violation('competitor_trademark', loc, f'contains competitor trademark {tm_m.group(0)!r}'))

    if is_discovery_slot and not allow_handoff_partners:
        partner_m = DISCOVERY_FORBIDDEN_PARTNER_RE.search(text)
        if partner_m:
            violations.append(
                Violation('trademark_slot', loc, f'handoff-only partner {partner_m.group(0)!r} forbidden in discovery slot')
            )

    for m in FOREIGN_EMERGENCY_RE.finditer(text):
        before = text[:m.start()]
        if m.group(0) == '000' and re.search(r'(?:\d[,.\s\u00a0]|[A-Fa-f])$', before):
            continue
        prefix = text[max(0, m.start() - 24):m.start()]
        if not FOREIGN_NEGATION_RE.search(prefix):
            violations.append(Violation('foreign_emergency', loc, f'forbidden non-mainland emergency number {m.group(0)!r}'))

    for kind, pat in SECRET_PATTERNS:
        if pat.search(text):
            violations.append(Violation('secret_leak', loc, f'matched secret pattern {kind}'))

    for em in EMAIL_RE.finditer(text):
        addr = em.group(1).lower()
        if addr not in ALLOWED_EMAILS:
            violations.append(Violation('pii_leak', loc, f'unapproved email address {addr!r}'))

    if CN_ID_RE.search(text):
        violations.append(Violation('pii_leak', loc, 'matched possible Chinese resident ID number'))
    if US_SSN_RE.search(text):
        violations.append(Violation('pii_leak', loc, 'matched possible US SSN'))
    for mm in CN_MOBILE_RE.finditer(text):
        digits = re.sub(r'\D', '', mm.group(0))
        if digits not in PUBLIC_HOTLINES:
            violations.append(Violation('pii_leak', loc, 'matched possible personal mobile number'))
    for cm in CARD_RE.finditer(text):
        digits = re.sub(r'\D', '', cm.group(0))
        if _passes_luhn(digits):
            violations.append(Violation('pii_leak', loc, 'matched Luhn-valid payment card sequence'))
    if ROOM_NUMBER_RE.search(text):
        violations.append(Violation('pii_leak', loc, 'matched hotel room number PII'))
    if PASSPORT_NUMBER_RE.search(text):
        violations.append(Violation('pii_leak', loc, 'matched passport number PII'))

    return violations


def _check_compliance_text(
    text: str,
    loc: str,
    *,
    is_discovery_slot: bool = False,
    allow_handoff_partners: bool = False,
    is_v1_cpp_active_copy: bool = False,
    web_root: Path | None = None,
) -> list[Violation]:
    """Scan BOTH raw text and NFKC+invisible-stripped form so full-width/Cf obfuscation cannot bypass redlines."""
    violations = _scan_compliance_single(
        text,
        loc,
        is_discovery_slot=is_discovery_slot,
        allow_handoff_partners=allow_handoff_partners,
        is_v1_cpp_active_copy=is_v1_cpp_active_copy,
        web_root=web_root,
    )
    nfkc_clean = _strip_invisible_and_nfkc(text)
    if nfkc_clean != text:
        violations.extend(
            _scan_compliance_single(
                nfkc_clean,
                loc,
                is_discovery_slot=is_discovery_slot,
                allow_handoff_partners=allow_handoff_partners,
                is_v1_cpp_active_copy=is_v1_cpp_active_copy,
                web_root=web_root,
            )
        )
    return violations


def _check_keywords_hygiene(
    keywords: str,
    loc: str,
    *,
    max_chars: int,
    max_utf8_bytes: int | None,
    min_tokens: int,
    name_and_subtitle: str | None = None,
) -> tuple[list[str], list[Violation]]:
    violations: list[Violation] = []
    violations.extend(_check_utf8_hygiene(keywords, loc, allow_newlines=False))
    if not keywords.strip():
        violations.append(Violation('asc_limit', loc, 'keywords must be non-empty'))
        return [], violations

    if any(bad in keywords for bad in ('，', '、', ';', '；')):
        violations.append(Violation('keyword_hygiene', loc, 'forbidden non-ASCII comma or semicolon delimiter in keywords'))

    char_len = len(keywords)
    byte_len = len(keywords.encode('utf-8'))
    if char_len > max_chars:
        violations.append(Violation('asc_limit', loc, f'exceeds {max_chars} chars ({char_len} chars)'))
    if max_utf8_bytes is not None and byte_len > max_utf8_bytes:
        violations.append(Violation('asc_byte_limit', loc, f'exceeds {max_utf8_bytes} UTF-8 bytes ({byte_len} bytes)'))

    if re.search(r',\s|\s,', keywords):
        violations.append(Violation('keyword_hygiene', loc, 'wasteful space adjacent to comma'))
    if ',,' in keywords or keywords.startswith(',') or keywords.endswith(','):
        violations.append(Violation('keyword_hygiene', loc, 'empty keyword token around comma'))

    tokens = keywords.split(',')
    if len(tokens) < min_tokens:
        violations.append(Violation('keyword_hygiene', loc, f'too few keyword tokens ({len(tokens)} < {min_tokens})'))

    seen: set[str] = set()
    for tok in tokens:
        norm = unicodedata.normalize('NFC', tok).strip().lower()
        if not norm:
            violations.append(Violation('keyword_hygiene', loc, 'blank keyword token'))
            continue
        if norm in seen:
            violations.append(Violation('keyword_hygiene', loc, f'duplicate keyword token {tok!r}'))
        seen.add(norm)

    if name_and_subtitle is not None:
        ns_low = unicodedata.normalize('NFC', name_and_subtitle).lower()
        ns_words = set(re.findall(r"[a-z0-9\u00c0-\u024f\u0400-\u04ff\u3040-\u30ff\u4e00-\u9fff\uac00-\ud7af]+", ns_low))
        for tok in tokens:
            tl = unicodedata.normalize('NFC', tok).strip().lower()
            if not tl:
                continue
            if tl in ns_words or (len(tl) >= 2 and any(ch >= '\u3040' for ch in tl) and tl in ns_low):
                violations.append(
                    Violation('keyword_overlap', loc, f'keyword {tok!r} duplicates term already in app_name/subtitle')
                )
                continue
            # Multi-word or hyphenated phrase sub-word overlap check (e.g. "U-Bahn" vs "Bahn", "AI guide" vs "AI").
            subwords = [sw for sw in re.split(r'[\s\-·・/]+', tl) if sw]
            if len(subwords) >= 2:
                for sw in subwords:
                    if len(sw) >= 2 and sw not in SUBWORD_OVERLAP_STOPWORDS and sw in ns_words:
                        violations.append(
                            Violation(
                                'keyword_overlap',
                                loc,
                                f'keyword phrase {tok!r} repeats sub-word {sw!r} already in app_name/subtitle',
                            )
                        )
                        break

    return [unicodedata.normalize('NFC', t).strip().lower() for t in tokens if t.strip()], violations


def _check_locale_script(locale: str, field: str, text: str, loc: str) -> list[Violation]:
    violations: list[Violation] = []
    if locale in ('zh-Hans', 'zh-Hant'):
        if not _has_han(text):
            violations.append(Violation('script_sanity', loc, f'{locale} text lacks Hanzi'))
    elif locale == 'ja':
        if field in ('promotional_text', 'description', 'whats_new'):
            if not _has_kana(text):
                violations.append(Violation('script_sanity', loc, 'ja prose lacks Hiragana/Katakana'))
        elif not _has_kana_or_kanji(text):
            violations.append(Violation('script_sanity', loc, 'ja text lacks Japanese characters'))
    elif locale == 'ko':
        if not _has_hangul(text):
            violations.append(Violation('script_sanity', loc, 'ko text lacks Hangul'))
        if _has_han(text):
            violations.append(Violation('script_sanity', loc, 'unexpected Hanzi leaked into ko'))
    elif locale == 'ru':
        if not _has_cyrillic(text):
            violations.append(Violation('script_sanity', loc, 'ru text lacks Cyrillic'))
        if _has_han(text):
            violations.append(Violation('script_sanity', loc, 'unexpected Hanzi leaked into ru'))
    elif locale in ('fr-FR', 'es-ES', 'es-MX', 'de-DE'):
        if _has_han(text):
            violations.append(Violation('script_sanity', loc, f'unexpected Hanzi leaked into {locale}'))
        if field in ('promotional_text', 'description', 'whats_new'):
            cleaned = EMAIL_RE.sub(' ', URL_EXTRACT_RE.sub(' ', text))
            hits = {m.group(0).lower() for m in ENGLISH_ONLY_WORDS_RE.finditer(cleaned)}
            if locale == 'de-DE':
                hits -= {'not', 'in', 'an', 'links', 'scam'}
            if len(hits) >= 2:
                violations.append(Violation('english_leak', loc, f'possible untranslated English leak in {locale}: {sorted(hits)[:5]}'))
    return violations


def _walk_all_strings(obj: Any, prefix: str = '') -> list[tuple[str, str]]:
    found: list[tuple[str, str]] = []
    if isinstance(obj, str):
        found.append((prefix, obj))
    elif isinstance(obj, list):
        for idx, item in enumerate(obj):
            found.extend(_walk_all_strings(item, f'{prefix}[{idx}]'))
    elif isinstance(obj, dict):
        for k, v in obj.items():
            sub = f'{prefix}.{k}' if prefix else k
            found.extend(_walk_all_strings(v, sub))
    return found


def _esim_commerce_enabled(app_flags: dict[str, Any] | None) -> bool:
    """Return True only when app_flags.json explicitly enables G2C_COMMERCE_ESIM_ENABLED in appstore.on."""
    if not isinstance(app_flags, dict):
        return False
    appstore = app_flags.get('appstore')
    if not isinstance(appstore, dict):
        return False
    on_set = set(appstore.get('on', [])) if isinstance(appstore.get('on'), list) else set()
    forbidden_set = set(appstore.get('forbidden', [])) if isinstance(appstore.get('forbidden'), list) else set()
    return 'G2C_COMMERCE_ESIM_ENABLED' in on_set and 'G2C_COMMERCE_ESIM_ENABLED' not in forbidden_set


def _check_esim_flag_lockstep(text: str, loc: str, *, esim_enabled: bool, purchase_claim_only: bool = False) -> list[Violation]:
    if esim_enabled:
        return []
    violations: list[Violation] = []
    candidates = [text]
    nfkc_clean = _strip_invisible_and_nfkc(text)
    if nfkc_clean != text:
        candidates.append(nfkc_clean)
    pat = ESIM_PURCHASE_CLAIM_RE if purchase_claim_only else ESIM_TERM_RE
    for sample in candidates:
        for m in pat.finditer(sample):
            if purchase_claim_only:
                prefix = sample[max(0, m.start() - 32):m.start()]
                if re.search(r'(?:no|zero|never|without|not|不|无|無|零)\b[^.!?\n]*$', prefix, re.IGNORECASE):
                    continue
            violations.append(
                Violation(
                    'esim_disabled_v1',
                    loc,
                    f'Apple 2.3.1 violation: {m.group(0)!r} forbidden while G2C_COMMERCE_ESIM_ENABLED is off in app_flags.json',
                )
            )
            return violations
    return violations


def validate_aso_metadata(
    meta: dict[str, Any],
    *,
    app_flags: dict[str, Any] | None = None,
    web_root: Path | None = DEFAULT_WEB_ROOT,
) -> tuple[list[Violation], dict[str, Any]]:
    violations: list[Violation] = []
    metrics: dict[str, Any] = {}
    esim_enabled = _esim_commerce_enabled(app_flags)

    if meta.get('schema') != 'g2c-app-store-metadata-10lang.v1':
        violations.append(Violation('schema', 'metadata.schema', f'unexpected schema {meta.get("schema")!r}'))

    identity = meta.get('app_identity')
    if not isinstance(identity, dict):
        violations.append(Violation('schema', 'metadata.app_identity', 'missing app_identity object'))
        return _dedupe_violations(violations), metrics

    expected_identity = {
        'bundle_id': 'space.go2china.app',
        'bundle_display_name': 'Go2China',
        'marketing_version': '1.0.0',
        'storefront_policy': 'overseas_excluding_mainland_china',
        'privacy_policy_version': '2.0',
        'privacy_policy_url': 'https://go2china.space/privacy',
        'terms_url': 'https://go2china.space/terms',
        'support_url': 'https://go2china.space/support',
        'marketing_url': 'https://go2china.space/',
        'support_email': 'admin@go2china.space',
        'age_rating': '17+',
    }
    for k, expected in expected_identity.items():
        if identity.get(k) != expected:
            violations.append(Violation('app_identity', f'app_identity.{k}', f'expected {expected!r}, got {identity.get(k)!r}'))

    for url_key in ('privacy_policy_url', 'terms_url', 'support_url', 'marketing_url'):
        uval = identity.get(url_key)
        if isinstance(uval, str):
            violations.extend(
                _check_g2c_url(
                    uval,
                    f'app_identity.{url_key}',
                    forbidden_segments=APPLE_311_FORBIDDEN_SEGMENTS,
                    web_root=web_root,
                )
            )

    excluded = identity.get('excluded_storefronts', [])
    if not isinstance(excluded, list) or 'CHN' not in excluded:
        violations.append(Violation('storefront_policy', 'app_identity.excluded_storefronts', 'CHN must be excluded'))

    if app_flags is not None:
        appstore_flags = app_flags.get('appstore', {})
        if identity.get('marketing_version') != appstore_flags.get('marketing_version'):
            violations.append(Violation('app_flags_sync', 'app_identity.marketing_version', 'drifted from app_flags.json appstore.marketing_version'))
        if identity.get('storefront_policy') != appstore_flags.get('storefront_policy'):
            violations.append(Violation('app_flags_sync', 'app_identity.storefront_policy', 'drifted from app_flags.json appstore.storefront_policy'))
        if set(excluded) != set(appstore_flags.get('excluded_storefronts', [])):
            violations.append(Violation('app_flags_sync', 'app_identity.excluded_storefronts', 'drifted from app_flags.json appstore.excluded_storefronts'))

    # Cross-locale indexing strategy must never include CHN and must reference valid locales only.
    cross_strat = meta.get('cross_locale_indexing_strategy')
    if not isinstance(cross_strat, dict) or not cross_strat:
        violations.append(Violation('schema', 'metadata.cross_locale_indexing_strategy', 'missing cross_locale_indexing_strategy object'))
    else:
        for region_key, loc_list in cross_strat.items():
            if 'chn' in _strip_invisible_and_nfkc(str(region_key)).lower():
                violations.append(Violation('storefront_policy', f'cross_locale_indexing_strategy.{region_key}', 'CHN forbidden in cross_locale_indexing_strategy'))
            if not isinstance(loc_list, list) or not loc_list:
                violations.append(Violation('schema', f'cross_locale_indexing_strategy.{region_key}', 'must be non-empty list'))
                continue
            for item in loc_list:
                if not isinstance(item, str) or 'chn' in _strip_invisible_and_nfkc(item).lower():
                    violations.append(Violation('storefront_policy', f'cross_locale_indexing_strategy.{region_key}', f'CHN or invalid item {item!r} forbidden'))
                elif item not in EXPECTED_ALL_LOCALES_SET:
                    violations.append(Violation('unknown_locale', f'cross_locale_indexing_strategy.{region_key}', f'references unknown locale {item!r}'))

    # Validate v1.1 Trip Pass preview: if key is present, MUST be a dict with active_in_v1_0 === False.
    if 'v1_1_trip_pass_preview' in meta:
        preview = meta['v1_1_trip_pass_preview']
        if not isinstance(preview, dict):
            violations.append(Violation('schema', 'metadata.v1_1_trip_pass_preview', 'v1_1_trip_pass_preview must be an object when present'))
        else:
            if preview.get('active_in_v1_0') is not False:
                violations.append(Violation('v1_boundary', 'v1_1_trip_pass_preview.active_in_v1_0', 'must be false for v1.0.0'))
            disc = preview.get('en_US_disclosure', '')
            if not isinstance(disc, str) or not disc.strip():
                violations.append(Violation('schema', 'v1_1_trip_pass_preview.en_US_disclosure', 'missing en_US_disclosure'))
            else:
                violations.extend(_check_utf8_hygiene(disc, 'v1_1_trip_pass_preview.en_US_disclosure', allow_newlines=True))
                violations.extend(_check_compliance_text(disc, 'v1_1_trip_pass_preview.en_US_disclosure', web_root=web_root))

    locales = meta.get('locales')
    if not isinstance(locales, dict):
        violations.append(Violation('schema', 'metadata.locales', 'missing locales object'))
        return _dedupe_violations(violations), metrics

    for req_loc in REQUIRED_10_LOCALES:
        if req_loc not in locales:
            violations.append(Violation('locale_coverage', f'locales.{req_loc}', f'missing mandatory 10-locale entry {req_loc!r}'))
    for exp_loc in SPEC_EXPANSION_LOCALES:
        if exp_loc not in locales:
            violations.append(Violation('locale_coverage', f'locales.{exp_loc}', f'missing spec expansion locale {exp_loc!r}'))
    for extra_loc in sorted(set(locales.keys()) - EXPECTED_ALL_LOCALES_SET):
        violations.append(Violation('unknown_locale', f'locales.{extra_loc}', f'unexpected locale key {extra_loc!r} outside allowlist'))

    en_entry = locales.get('en-US', {}) if isinstance(locales.get('en-US'), dict) else {}
    zh_hans_entry = locales.get('zh-Hans', {}) if isinstance(locales.get('zh-Hans'), dict) else {}
    es_es_entry = locales.get('es-ES', {}) if isinstance(locales.get('es-ES'), dict) else {}

    locale_stats: dict[str, dict[str, int]] = {}
    for loc_code, entry in locales.items():
        base = f'locales.{loc_code}'
        if not isinstance(entry, dict):
            violations.append(Violation('schema', base, 'locale entry must be an object'))
            continue

        # Review metadata honesty & consistency
        status = entry.get('review_status')
        reviewed = entry.get('native_reviewed')
        signoff = entry.get('store_signoff')
        if status not in ('baseline_for_signoff', 'ai_draft', 'native_reviewed'):
            violations.append(Violation('review_meta', f'{base}.review_status', f'invalid review_status {status!r}'))
        if not isinstance(reviewed, bool) or not isinstance(signoff, bool):
            violations.append(Violation('review_meta', base, 'native_reviewed and store_signoff must be booleans'))
        elif (status in ('baseline_for_signoff', 'native_reviewed')) != reviewed:
            violations.append(Violation('review_meta', base, f'contradictory review_status={status!r} vs native_reviewed={reviewed!r}'))

        # Required URL fields, canonical check, web/ route existence & support_email
        if entry.get('support_url') != 'https://go2china.space/support':
            violations.append(Violation('url_policy', f'{base}.support_url', f'invalid support_url {entry.get("support_url")!r}'))
        if entry.get('privacy_policy_url') != 'https://go2china.space/privacy':
            violations.append(Violation('url_policy', f'{base}.privacy_policy_url', f'invalid privacy_policy_url {entry.get("privacy_policy_url")!r}'))
        if entry.get('terms_url') != 'https://go2china.space/terms':
            violations.append(Violation('url_policy', f'{base}.terms_url', f'invalid terms_url {entry.get("terms_url")!r}'))
        expected_mkt = EXPECTED_MARKETING_URLS.get(loc_code)
        if expected_mkt and entry.get('marketing_url') != expected_mkt:
            violations.append(Violation('url_policy', f'{base}.marketing_url', f'expected {expected_mkt!r}, got {entry.get("marketing_url")!r}'))
        for url_field in ('support_url', 'privacy_policy_url', 'terms_url', 'marketing_url'):
            uval = entry.get(url_field)
            if isinstance(uval, str):
                violations.extend(
                    _check_g2c_url(
                        uval,
                        f'{base}.{url_field}',
                        forbidden_segments=APPLE_311_FORBIDDEN_SEGMENTS,
                        web_root=web_root,
                    )
                )
        if entry.get('support_email') != 'admin@go2china.space':
            violations.append(Violation('url_policy', f'{base}.support_email', f'invalid support_email {entry.get("support_email")!r}'))

        # Core ASC text fields & limits
        for field_name, max_chars in ASC_LIMITS.items():
            floc = f'{base}.{field_name}'
            val = entry.get(field_name)
            if not isinstance(val, str) or not val.strip():
                violations.append(Violation('missing_field', floc, f'missing or empty {field_name}'))
                continue
            allow_nl = field_name == 'description'
            violations.extend(_check_utf8_hygiene(val, floc, allow_newlines=allow_nl))
            if len(val) > max_chars:
                violations.append(Violation('asc_limit', floc, f'exceeds Apple ASC limit ({len(val)} > {max_chars} chars)'))
            if field_name == 'app_name' and len(val) < 16:
                violations.append(Violation('aso_quality', floc, f'app_name underutilized ({len(val)} < 16 chars)'))

            is_discovery = field_name in ('app_name', 'subtitle', 'keywords', 'promotional_text')
            violations.extend(
                _check_compliance_text(
                    val,
                    floc,
                    is_discovery_slot=is_discovery,
                    allow_handoff_partners=(field_name == 'description'),
                    web_root=web_root,
                )
            )
            if field_name != 'keywords':
                violations.extend(_check_locale_script(loc_code, field_name, val, floc))

            if field_name in ('app_name', 'subtitle', 'promotional_text', 'whats_new'):
                violations.extend(_check_esim_flag_lockstep(val, floc, esim_enabled=esim_enabled))
            elif field_name == 'description':
                violations.extend(_check_esim_flag_lockstep(val, floc, esim_enabled=esim_enabled, purchase_claim_only=True))

            # Anti-copy-paste checks against en-US
            if loc_code in NON_EN_LOCALES:
                en_val = en_entry.get(field_name)
                if isinstance(en_val, str) and val.strip().lower() == en_val.strip().lower():
                    violations.append(Violation('untranslated_copy', floc, f'verbatim copy of en-US {field_name}'))

        # Regional differentiation checks
        if loc_code in ('en-GB', 'en-AU'):
            for diff_field in ('subtitle', 'keywords', 'promotional_text', 'description'):
                if entry.get(diff_field) == en_entry.get(diff_field):
                    violations.append(
                        Violation('regional_parity', f'{base}.{diff_field}', f'{loc_code} verbatim copy of en-US {diff_field}')
                    )
        if loc_code == 'es-MX':
            for diff_field in ('subtitle', 'keywords', 'promotional_text', 'description'):
                if entry.get(diff_field) == es_es_entry.get(diff_field):
                    violations.append(
                        Violation('regional_parity', f'{base}.{diff_field}', f'es-MX verbatim copy of es-ES {diff_field}')
                    )
        if loc_code == 'zh-Hant':
            for diff_field in ('app_name', 'subtitle', 'keywords', 'promotional_text', 'description'):
                if entry.get(diff_field) == zh_hans_entry.get(diff_field):
                    violations.append(
                        Violation('regional_parity', f'{base}.{diff_field}', f'zh-Hant verbatim copy of zh-Hans {diff_field}')
                    )

        # Keywords hygiene + ALWAYS validate keywords_100b_fallback whenever non-None
        kw = entry.get('keywords', '')
        name_sub = f"{entry.get('app_name', '')} {entry.get('subtitle', '')}"
        if isinstance(kw, str) and kw:
            _, kw_viols = _check_keywords_hygiene(
                kw,
                f'{base}.keywords',
                max_chars=100,
                max_utf8_bytes=100 if loc_code in LATIN_LOCALES else None,
                min_tokens=10,
                name_and_subtitle=name_sub,
            )
            violations.extend(kw_viols)
            kw_bytes = len(kw.encode('utf-8'))
            fb = entry.get('keywords_100b_fallback')
            if kw_bytes > 100 and (not isinstance(fb, str) or not fb.strip()):
                violations.append(
                    Violation('asc_byte_limit', f'{base}.keywords_100b_fallback', f'keywords is {kw_bytes}B (>100B); must provide <=100B fallback')
                )
            elif fb is not None:
                if not isinstance(fb, str) or not fb.strip():
                    violations.append(Violation('schema', f'{base}.keywords_100b_fallback', 'non-null fallback must be non-empty string'))
                else:
                    _, fb_viols = _check_keywords_hygiene(
                        fb,
                        f'{base}.keywords_100b_fallback',
                        max_chars=100,
                        max_utf8_bytes=100,
                        min_tokens=8,
                        name_and_subtitle=name_sub,
                    )
                    violations.extend(fb_viols)
                    violations.extend(
                        _check_compliance_text(fb, f'{base}.keywords_100b_fallback', is_discovery_slot=True, web_root=web_root)
                    )

        # Trademark-free fallback fields (P1-2: Apple 2.3.7 / 4.1 zero-friction backup)
        tm_sub = entry.get('subtitle_trademark_free_fallback')
        tm_kw = entry.get('keywords_trademark_free_fallback')
        if not isinstance(tm_sub, str) or not tm_sub.strip():
            violations.append(Violation('missing_field', f'{base}.subtitle_trademark_free_fallback', 'missing subtitle_trademark_free_fallback'))
        else:
            violations.extend(_check_utf8_hygiene(tm_sub, f'{base}.subtitle_trademark_free_fallback', allow_newlines=False))
            if len(tm_sub) > 30:
                violations.append(Violation('asc_limit', f'{base}.subtitle_trademark_free_fallback', f'exceeds 30 chars ({len(tm_sub)})'))
            violations.extend(_check_locale_script(loc_code, 'subtitle', tm_sub, f'{base}.subtitle_trademark_free_fallback'))
            violations.extend(
                _check_compliance_text(tm_sub, f'{base}.subtitle_trademark_free_fallback', is_discovery_slot=True, web_root=web_root)
            )
            if THIRD_PARTY_TRADEMARK_FALLBACK_RE.search(_strip_invisible_and_nfkc(tm_sub)):
                violations.append(
                    Violation('trademark_fallback', f'{base}.subtitle_trademark_free_fallback', 'trademark-free fallback must omit third-party marks')
                )
            violations.extend(
                _check_esim_flag_lockstep(tm_sub, f'{base}.subtitle_trademark_free_fallback', esim_enabled=esim_enabled)
            )

        if not isinstance(tm_kw, str) or not tm_kw.strip():
            violations.append(Violation('missing_field', f'{base}.keywords_trademark_free_fallback', 'missing keywords_trademark_free_fallback'))
        else:
            tm_name_sub = f"{entry.get('app_name', '')} {tm_sub or ''}"
            _, tmkw_viols = _check_keywords_hygiene(
                tm_kw,
                f'{base}.keywords_trademark_free_fallback',
                max_chars=100,
                max_utf8_bytes=100,
                min_tokens=8,
                name_and_subtitle=tm_name_sub,
            )
            violations.extend(tmkw_viols)
            violations.extend(
                _check_compliance_text(tm_kw, f'{base}.keywords_trademark_free_fallback', is_discovery_slot=True, web_root=web_root)
            )
            if THIRD_PARTY_TRADEMARK_FALLBACK_RE.search(_strip_invisible_and_nfkc(tm_kw)):
                violations.append(
                    Violation('trademark_fallback', f'{base}.keywords_trademark_free_fallback', 'trademark-free fallback must omit third-party marks')
                )

        # Description mandatory safety, privacy, hotline, non-affiliation & disclaimer anchors
        desc = entry.get('description', '')
        if isinstance(desc, str) and desc:
            for anchor in ('https://go2china.space/privacy', 'admin@go2china.space', '2.0', '240', '18'):
                if anchor not in desc:
                    violations.append(Violation('mandatory_anchor', f'{base}.description', f'missing anchor {anchor!r}'))
            found_nums = _extract_hotlines(desc)
            missing_nums = sorted(set(EXPECTED_EMERGENCY_HOTLINES) - found_nums)
            if missing_nums:
                violations.append(Violation('mandatory_hotlines', f'{base}.description', f'missing emergency hotlines {missing_nums}'))
            desc_low = desc.lower()
            for cue_group, tokens in LOCALE_DESCRIPTION_CUES.get(loc_code, {}).items():
                for tok in tokens:
                    if tok not in desc_low:
                        violations.append(
                            Violation('mandatory_disclaimer', f'{base}.description', f'missing {cue_group} cue {tok!r}')
                        )

        locale_stats[loc_code] = {
            'app_name_chars': len(str(entry.get('app_name', ''))),
            'subtitle_chars': len(str(entry.get('subtitle', ''))),
            'subtitle_tm_free_chars': len(str(entry.get('subtitle_trademark_free_fallback', ''))),
            'keywords_chars': len(str(entry.get('keywords', ''))),
            'keywords_bytes': len(str(entry.get('keywords', '')).encode('utf-8')),
            'keywords_100b_fallback_bytes': len(str(entry.get('keywords_100b_fallback') or '').encode('utf-8')),
            'keywords_tm_free_bytes': len(str(entry.get('keywords_trademark_free_fallback', '')).encode('utf-8')),
            'promotional_text_chars': len(str(entry.get('promotional_text', ''))),
            'description_chars': len(str(entry.get('description', ''))),
            'whats_new_chars': len(str(entry.get('whats_new', ''))),
        }

    # Recursive full UTF-8 + compliance + PII + secret sweep across ALL top-level and nested strings in JSON
    for path_key, text_val in _walk_all_strings(meta, 'metadata'):
        allow_nl = path_key.endswith('.description') or path_key.endswith('.en_US_disclosure')
        violations.extend(_check_utf8_hygiene(text_val, path_key, allow_newlines=allow_nl))
        violations.extend(
            _check_compliance_text(
                text_val,
                path_key,
                is_discovery_slot=False,
                allow_handoff_partners=True,
                web_root=web_root,
            )
        )

    metrics['locales_count'] = len(locales)
    metrics['required_10_present'] = sum(1 for loc in REQUIRED_10_LOCALES if loc in locales)
    metrics['spec_expansion_present'] = sum(1 for loc in SPEC_EXPANSION_LOCALES if loc in locales)
    metrics['locale_stats'] = locale_stats
    return _dedupe_violations(violations), metrics


def validate_cpp_config(
    cpp_doc: dict[str, Any],
    *,
    valid_locales: set[str] | None = None,
    app_flags: dict[str, Any] | None = None,
    web_root: Path | None = DEFAULT_WEB_ROOT,
) -> tuple[list[Violation], dict[str, Any]]:
    violations: list[Violation] = []
    metrics: dict[str, Any] = {}
    esim_enabled = _esim_commerce_enabled(app_flags)

    if cpp_doc.get('schema') != 'g2c-app-store-cpp-6.v1':
        violations.append(Violation('schema', 'cpp.schema', f'unexpected schema {cpp_doc.get("schema")!r}'))
    if cpp_doc.get('storefront_policy') != 'overseas_excluding_mainland_china':
        violations.append(Violation('storefront_policy', 'cpp.storefront_policy', 'must enforce overseas_excluding_mainland_china'))
    if 'CHN' not in set(cpp_doc.get('excluded_storefronts', [])):
        violations.append(Violation('storefront_policy', 'cpp.excluded_storefronts', 'CHN must be excluded'))

    attr_spec = cpp_doc.get('attribution_spec', {})
    if not isinstance(attr_spec, dict) or attr_spec.get('pii_allowed') is not False:
        violations.append(Violation('attribution', 'cpp.attribution_spec.pii_allowed', 'must be false'))
    store_tpl = str(attr_spec.get('store_url_template', ''))
    if not store_tpl.startswith('https://apps.apple.com/') or 'ppid=' not in store_tpl:
        violations.append(Violation('attribution', 'cpp.attribution_spec.store_url_template', 'must use https://apps.apple.com/... with ppid='))

    for idx, ref_url in enumerate(cpp_doc.get('official_references', [])):
        rloc = f'cpp.official_references[{idx}]'
        if not isinstance(ref_url, str) or not ref_url.startswith('https://'):
            violations.append(Violation('https_only', rloc, f'official reference must be HTTPS: {ref_url!r}'))
        else:
            host = (urlparse(_strip_invisible_and_nfkc(ref_url)).hostname or '').lower()
            if host not in ALLOWED_URL_HOSTS:
                violations.append(Violation('url_allowlist', rloc, f'unapproved official reference host {host!r}'))

    packs = cpp_doc.get('packs')
    if not isinstance(packs, list) or len(packs) != 6:
        violations.append(
            Violation(
                'cpp_count',
                'cpp.packs',
                f'expected exactly 6 CPP packs, got {len(packs) if isinstance(packs, list) else type(packs).__name__}',
            )
        )
        return _dedupe_violations(violations), metrics

    seen_ids: set[str] = set()
    seen_slugs: set[str] = set()
    global_keywords: dict[str, str] = {}
    pack_stats: dict[str, dict[str, int]] = {}

    for idx, pack in enumerate(packs):
        base = f'cpp.packs[{idx}]'
        if not isinstance(pack, dict):
            violations.append(Violation('schema', base, 'pack must be an object'))
            continue

        cid = str(pack.get('cpp_id', ''))
        slug = str(pack.get('slug', ''))
        if cid in seen_ids or not cid:
            violations.append(Violation('cpp_id', f'{base}.cpp_id', f'missing or duplicate cpp_id {cid!r}'))
        seen_ids.add(cid)
        if slug in seen_slugs or not slug:
            violations.append(Violation('cpp_slug', f'{base}.slug', f'missing or duplicate slug {slug!r}'))
        seen_slugs.add(slug)

        target_locales = pack.get('target_locales')
        if not isinstance(target_locales, list) or not target_locales:
            violations.append(Violation('cpp_locales', f'{base}.target_locales', 'must be non-empty list'))
        else:
            if len(target_locales) != len(set(target_locales)):
                violations.append(Violation('cpp_locales', f'{base}.target_locales', 'duplicate locales in target_locales'))
            if valid_locales is not None:
                unknown = sorted(set(target_locales) - valid_locales)
                if unknown:
                    violations.append(Violation('cpp_locales', f'{base}.target_locales', f'references unknown locales {unknown}'))

        # Target keywords: <=100 chars, <=100 UTF-8 bytes, zero cross-CPP overlap, v1.0.0 scope clean
        kws = pack.get('target_keywords', '')
        if not isinstance(kws, str) or not kws.strip():
            violations.append(Violation('missing_field', f'{base}.target_keywords', 'missing target_keywords'))
        else:
            toks, kw_viols = _check_keywords_hygiene(
                kws,
                f'{base}.target_keywords',
                max_chars=CPP_KEYWORDS_MAX,
                max_utf8_bytes=CPP_KEYWORDS_MAX,
                min_tokens=5,
            )
            violations.extend(kw_viols)
            violations.extend(
                _check_compliance_text(
                    kws,
                    f'{base}.target_keywords',
                    is_discovery_slot=True,
                    is_v1_cpp_active_copy=True,
                    web_root=web_root,
                )
            )
            violations.extend(_check_esim_flag_lockstep(kws, f'{base}.target_keywords', esim_enabled=esim_enabled))
            for tok in toks:
                if tok in global_keywords:
                    violations.append(
                        Violation(
                            'cpp_keyword_overlap',
                            f'{base}.target_keywords',
                            f'keyword {tok!r} overlaps with {global_keywords[tok]}',
                        )
                    )
                else:
                    global_keywords[tok] = cid

        # Promotional text <= 170 chars
        promo = pack.get('promotional_text', '')
        if not isinstance(promo, str) or not promo.strip():
            violations.append(Violation('missing_field', f'{base}.promotional_text', 'missing promotional_text'))
        else:
            violations.extend(_check_utf8_hygiene(promo, f'{base}.promotional_text', allow_newlines=False))
            if len(promo) > CPP_PROMO_MAX:
                violations.append(Violation('asc_limit', f'{base}.promotional_text', f'exceeds {CPP_PROMO_MAX} chars ({len(promo)})'))
            if len(promo) < 20:
                violations.append(Violation('aso_quality', f'{base}.promotional_text', 'promotional_text too short'))
            violations.extend(
                _check_compliance_text(
                    promo,
                    f'{base}.promotional_text',
                    is_discovery_slot=True,
                    is_v1_cpp_active_copy=True,
                    web_root=web_root,
                )
            )
            violations.extend(_check_esim_flag_lockstep(promo, f'{base}.promotional_text', esim_enabled=esim_enabled))

        # Web landing URLs (must be HTTPS go2china.space, canonical, existing web/ route, NEVER excluded/checkout/layover)
        web_urls: list[tuple[str, Any]] = [(f'{base}.web_landing_url', pack.get('web_landing_url'))]
        sec_urls = pack.get('secondary_web_landing_urls', [])
        if not isinstance(sec_urls, list):
            violations.append(Violation('schema', f'{base}.secondary_web_landing_urls', 'must be a list'))
        else:
            for s_idx, s_url in enumerate(sec_urls):
                web_urls.append((f'{base}.secondary_web_landing_urls[{s_idx}]', s_url))

        for uloc, uval in web_urls:
            violations.extend(
                _check_g2c_url(
                    uval,
                    uloc,
                    forbidden_segments=CPP_EXCLUDED_SEGMENTS,
                    require_aasa_deep_link=False,
                    web_root=web_root,
                )
            )

        # App deep link URL + mandatory pending activation gate
        if pack.get('app_deep_link_state') != REQUIRED_APP_DEEP_LINK_STATE:
            violations.append(
                Violation(
                    'deep_link_gate',
                    f'{base}.app_deep_link_state',
                    f'must be {REQUIRED_APP_DEEP_LINK_STATE!r}, got {pack.get("app_deep_link_state")!r}',
                )
            )
        violations.extend(
            _check_g2c_url(
                pack.get('app_deep_link_url'),
                f'{base}.app_deep_link_url',
                forbidden_segments=CPP_EXCLUDED_SEGMENTS,
                require_aasa_deep_link=True,
                expected_cpp_id=cid,
                web_root=web_root,
            )
        )

        # Attribution metadata
        attr = pack.get('attribution')
        if not isinstance(attr, dict):
            violations.append(Violation('attribution', f'{base}.attribution', 'missing attribution object'))
        else:
            if attr.get('pii_allowed') is not False:
                violations.append(Violation('attribution', f'{base}.attribution.pii_allowed', 'must be false'))
            if attr.get('utm_campaign') != cid:
                violations.append(Violation('attribution', f'{base}.attribution.utm_campaign', f'utm_campaign must equal {cid!r}'))
            for req_k in ('utm_source', 'utm_medium'):
                if not isinstance(attr.get(req_k), str) or not attr[req_k].strip():
                    violations.append(Violation('attribution', f'{base}.attribution.{req_k}', f'missing {req_k}'))

        # 6 screenshots storyboard + OCR headline limits (<=48 chars)
        screens = pack.get('screenshots')
        if not isinstance(screens, list) or len(screens) != 6:
            violations.append(Violation('cpp_screens', f'{base}.screenshots', 'must contain exactly 6 screens'))
        else:
            orders = [s.get('screen_order') for s in screens if isinstance(s, dict)]
            if orders != [1, 2, 3, 4, 5, 6]:
                violations.append(Violation('cpp_screens', f'{base}.screenshots', f'screen_order must be [1..6], got {orders}'))
            for s_idx, scr in enumerate(screens):
                sloc = f'{base}.screenshots[{s_idx}]'
                if not isinstance(scr, dict):
                    violations.append(Violation('schema', sloc, 'screen must be an object'))
                    continue
                head = scr.get('ocr_headline', '')
                if not isinstance(head, str) or not head.strip():
                    violations.append(Violation('missing_field', f'{sloc}.ocr_headline', 'missing ocr_headline'))
                else:
                    violations.extend(_check_utf8_hygiene(head, f'{sloc}.ocr_headline', allow_newlines=False))
                    if len(head) > CPP_OCR_HEADLINE_MAX:
                        violations.append(Violation('ocr_limit', f'{sloc}.ocr_headline', f'exceeds {CPP_OCR_HEADLINE_MAX} chars ({len(head)})'))
                    if len(head) < 10:
                        violations.append(Violation('aso_quality', f'{sloc}.ocr_headline', f'ocr_headline too short ({len(head)})'))
                    violations.extend(
                        _check_compliance_text(
                            head,
                            f'{sloc}.ocr_headline',
                            is_discovery_slot=True,
                            is_v1_cpp_active_copy=True,
                            web_root=web_root,
                        )
                    )
                    violations.extend(_check_esim_flag_lockstep(head, f'{sloc}.ocr_headline', esim_enabled=esim_enabled))
                for sfield in ('subtitle', 'ui_storyboard_zh', 'compliance_guard_zh'):
                    sval = scr.get(sfield, '')
                    if not isinstance(sval, str) or not sval.strip():
                        violations.append(Violation('missing_field', f'{sloc}.{sfield}', f'missing {sfield}'))
                    else:
                        violations.extend(_check_utf8_hygiene(sval, f'{sloc}.{sfield}', allow_newlines=False))
                        violations.extend(
                            _check_compliance_text(
                                sval,
                                f'{sloc}.{sfield}',
                                is_v1_cpp_active_copy=(sfield == 'subtitle'),
                                web_root=web_root,
                            )
                        )
                        if sfield == 'subtitle':
                            violations.extend(_check_esim_flag_lockstep(sval, f'{sloc}.subtitle', esim_enabled=esim_enabled))

        cnotes = pack.get('compliance_notes', '')
        if not isinstance(cnotes, str) or not cnotes.strip():
            violations.append(Violation('missing_field', f'{base}.compliance_notes', 'missing compliance_notes'))
        else:
            violations.extend(_check_utf8_hygiene(cnotes, f'{base}.compliance_notes', allow_newlines=False))
            violations.extend(_check_compliance_text(cnotes, f'{base}.compliance_notes', web_root=web_root))

        pack_stats[cid] = {
            'target_locales': len(target_locales) if isinstance(target_locales, list) else 0,
            'target_keywords_chars': len(str(kws)),
            'target_keywords_bytes': len(str(kws).encode('utf-8')),
            'promotional_text_chars': len(str(promo)),
            'screens': len(screens) if isinstance(screens, list) else 0,
            'max_ocr_headline_chars': max((len(str(s.get('ocr_headline', ''))) for s in screens), default=0) if isinstance(screens, list) else 0,
        }

    missing_cpps = [cid for cid in EXPECTED_CPP_IDS if cid not in seen_ids]
    if missing_cpps:
        violations.append(Violation('cpp_coverage', 'cpp.packs', f'missing expected CPP IDs {missing_cpps}'))

    # Recursive full UTF-8 + compliance + PII + secret sweep on ALL top-level and nested strings in CPP JSON
    for path_key, text_val in _walk_all_strings(cpp_doc, 'cpp'):
        violations.extend(_check_utf8_hygiene(text_val, path_key, allow_newlines=False))
        violations.extend(
            _check_compliance_text(
                text_val,
                path_key,
                is_discovery_slot=False,
                allow_handoff_partners=True,
                web_root=web_root,
            )
        )

    metrics['cpp_count'] = len(packs)
    metrics['unique_cpp_keywords'] = len(global_keywords)
    metrics['pack_stats'] = pack_stats
    return _dedupe_violations(violations), metrics


def _dedupe_violations(violations: list[Violation]) -> list[Violation]:
    seen: set[Violation] = set()
    out: list[Violation] = []
    for v in violations:
        if v not in seen:
            seen.add(v)
            out.append(v)
    return out


def run_validation(
    metadata_path: Path = DEFAULT_METADATA_PATH,
    cpp_path: Path = DEFAULT_CPP_PATH,
    app_flags_path: Path | None = APP_FLAGS_PATH,
    web_root: Path | None = DEFAULT_WEB_ROOT,
) -> dict[str, Any]:
    violations: list[Violation] = []
    meta_metrics: dict[str, Any] = {}
    cpp_metrics: dict[str, Any] = {}

    meta: dict[str, Any] | None = None
    cpp_doc: dict[str, Any] | None = None

    try:
        meta = load_json_strict(metadata_path)
    except Exception as exc:  # noqa: BLE001
        violations.append(Violation('json_parse', str(metadata_path), str(exc)))

    try:
        cpp_doc = load_json_strict(cpp_path)
    except Exception as exc:  # noqa: BLE001
        violations.append(Violation('json_parse', str(cpp_path), str(exc)))

    app_flags: dict[str, Any] | None = None
    if app_flags_path is not None:
        if not app_flags_path.is_file():
            violations.append(Violation('app_flags_missing', str(app_flags_path), f'missing required app_flags file {app_flags_path}'))
        else:
            try:
                app_flags = load_json_strict(app_flags_path)
            except Exception as exc:  # noqa: BLE001
                violations.append(Violation('app_flags_parse', str(app_flags_path), str(exc)))

    if web_root is not None and not web_root.is_dir():
        violations.append(Violation('web_root_missing', str(web_root), f'missing web root directory {web_root}'))

    if meta is not None:
        mv, meta_metrics = validate_aso_metadata(meta, app_flags=app_flags, web_root=web_root)
        violations.extend(mv)

    valid_locales: set[str] | None = None
    if meta is not None:
        valid_locales = set(meta['locales'].keys()) if isinstance(meta.get('locales'), dict) else set()

    if cpp_doc is not None:
        cv, cpp_metrics = validate_cpp_config(cpp_doc, valid_locales=valid_locales, app_flags=app_flags, web_root=web_root)
        violations.extend(cv)

    violations = _dedupe_violations(violations)
    return {
        'ok': not violations,
        'metadata_path': str(metadata_path),
        'cpp_path': str(cpp_path),
        'violation_count': len(violations),
        'violations': [
            {'check': v.check, 'location': v.location, 'message': v.message}
            for v in violations
        ],
        'metadata_metrics': meta_metrics,
        'cpp_metrics': cpp_metrics,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description='Validate Go2China App Store 10-locale (+2 expansion) ASO metadata & 6 CPP configs offline.'
    )
    parser.add_argument('--metadata', type=Path, default=DEFAULT_METADATA_PATH, help='Path to ASO metadata JSON.')
    parser.add_argument('--cpp', type=Path, default=DEFAULT_CPP_PATH, help='Path to 6 CPP config JSON.')
    parser.add_argument('--no-app-flags', action='store_true', help='Skip optional cross-check against app_flags.json.')
    parser.add_argument('--no-web-root', action='store_true', help='Skip offline web/ route existence verification.')
    parser.add_argument('--json', action='store_true', dest='as_json', help='Emit machine-readable JSON report.')
    args = parser.parse_args(argv)

    report = run_validation(
        metadata_path=args.metadata.resolve(),
        cpp_path=args.cpp.resolve(),
        app_flags_path=None if args.no_app_flags else APP_FLAGS_PATH,
        web_root=None if args.no_web_root else DEFAULT_WEB_ROOT,
    )

    if args.as_json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        if report['ok']:
            mm = report['metadata_metrics']
            cm = report['cpp_metrics']
            print(
                'PASS App Store ASO & CPP validator: '
                f"{mm.get('locales_count', 0)} locales "
                f"({mm.get('required_10_present', 0)}/10 required + {mm.get('spec_expansion_present', 0)}/2 spec expansion), "
                f"{cm.get('cpp_count', 0)} CPPs ({cm.get('unique_cpp_keywords', 0)} globally unique organic keywords, "
                f"{cm.get('cpp_count', 0) * 6} OCR screens), "
                'all Apple ASC limits, UTF-8/NFC/NFKC hygiene, web/ routes, script parity & 9 compliance redlines verified.'
            )
        else:
            print(f"FAIL App Store ASO & CPP validator ({report['violation_count']} violation(s)):", file=sys.stderr)
            for v in report['violations']:
                print(f"  - [{v['check']}] {v['location']}: {v['message']}", file=sys.stderr)

    return 0 if report['ok'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
