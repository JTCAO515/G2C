"""Complete 8-language localization tables for Voice Lens 2.0 (zh/en/fr/ja/ru/es/ko/de).

Strict parity invariants:
  - Every localized dictionary defines all 8 runtime locales including German ('de') so
    ``scripts/check_8lang_parity.py`` passes with zero gaps.
  - Pure Simplified Chinese ShowCards sent to local staff/pharmacists contain exact single
    thank-you (``谢谢`` count == 1) and never include non-Chinese prose on the primary face.
  - Hidden-charge explanations remain strictly objective & neutral (never accusing any venue
    of being a scam) and never invent missing printed prices.
  - OTC medication notices enforce ADR-0018 §2.4 (physical packaging marks only unless
    pharmacist-verified; zero diagnosis, dosage, or hardcoded drug translations).
"""
from __future__ import annotations

from types import MappingProxyType
from typing import Mapping

from .i18n_locales import SUPPORTED_LOCALES, normalize_locale

VOICE_LENS_LOCALES: tuple[str, ...] = SUPPORTED_LOCALES
_LOCALE_SET: frozenset[str] = frozenset(VOICE_LENS_LOCALES)


def normalize_voice_lens_locale(raw: str | None) -> str:
    """Normalize any locale tag to the closed 8-language runtime set (fallback 'en')."""
    if type(raw) is not str:
        return 'en'
    return normalize_locale(raw, enabled=VOICE_LENS_LOCALES)


# ---------------------------------------------------------------------------
# Track Labels & Fallback Notices
# ---------------------------------------------------------------------------

TRACK_LABELS_I18N: Mapping[str, Mapping[str, str]] = MappingProxyType({
    'track1_qwen': MappingProxyType({
        'zh': '实时同传 · 极速轨',
        'en': 'Live · Fast Track',
        'fr': 'Direct · Voie rapide',
        'ja': 'リアルタイム・高速',
        'ru': 'Прямой эфир · Быстрый канал',
        'es': 'En vivo · Vía rápida',
        'ko': '실시간 · 고속 트랙',
        'de': 'Live · Schnellkanal',
    }),
    'track2_gemini': MappingProxyType({
        'zh': '实时同传 · 全球备轨',
        'en': 'Live · Global Backup',
        'fr': 'Direct · Secours mondial',
        'ja': 'リアルタイム・海外予備',
        'ru': 'Прямой эфир · Глобальный резерв',
        'es': 'En vivo · Respaldo global',
        'ko': '실시간 · 글로벌 예비',
        'de': 'Live · Global-Backup',
    }),
    'track3_on_device': MappingProxyType({
        'zh': '本机离线同传 · ¥0',
        'en': 'On-Device Offline · $0',
        'fr': 'Hors ligne sur appareil · 0 $',
        'ja': '端末オフライン通訳・$0',
        'ru': 'Офлайн на устройстве · $0',
        'es': 'Sin conexión en dispositivo · $0',
        'ko': '기기 오프라인 통역 · $0',
        'de': 'Offline auf dem Gerät · 0 $',
    }),
})

FALLBACK_NOTICES_I18N: Mapping[str, Mapping[str, str]] = MappingProxyType({
    'user_daily_voice_quota_exceeded': MappingProxyType({
        'zh': '今日云端实时额度已用完，已自动切换本机离线同传。',
        'en': 'Daily cloud live voice quota reached — switched automatically to on-device offline interpreter.',
        'fr': 'Quota vocal cloud quotidien atteint — passage automatique en interprétation hors ligne.',
        'ja': '本日のクラウド音声枠に達しました。端末オフライン通訳へ自動切替しました。',
        'ru': 'Дневной лимит облачного перевода исчерпан — включён офлайн-перевод на устройстве.',
        'es': 'Se alcanzó el cupo diario en la nube: cambio automático al intérprete sin conexión.',
        'ko': '오늘의 클라우드 실시간 통역 한도에 도달해 기기 오프라인 통역으로 자동 전환했습니다.',
        'de': 'Tägliches Cloud-Sprachkontingent erreicht – automatisch auf Offline-Dolmetschen umgeschaltet.',
    }),
    'service_budget_paused': MappingProxyType({
        'zh': '云端同传通道暂时进入节能保护，已无缝切换本机免费离线模式。',
        'en': 'Cloud live channel is in budget protection — switched seamlessly to free on-device offline mode.',
        'fr': 'Canal cloud en protection budgétaire — bascule fluide en mode hors ligne gratuit.',
        'ja': 'クラウド回線が保護モードのため、無料の端末オフライン通訳へ自動切替しました。',
        'ru': 'Облачный канал в режиме защиты бюджета — переключено на бесплатный офлайн-режим.',
        'es': 'Canal en la nube en protección de presupuesto: cambio fluido al modo gratuito sin conexión.',
        'ko': '클라우드 채널 예산 보호 모드로 무료 기기 오프라인 통역으로 전환했습니다.',
        'de': 'Cloud-Kanal im Budgetschutz – nahtlos auf kostenloses Offline-Dolmetschen gewechselt.',
    }),
    'budget_warn_text_only': MappingProxyType({
        'zh': '当前进入节能播报模式：云端流式字幕 + 本机清晰语音朗读。',
        'en': 'Economy mode active: live cloud captions with crisp on-device speech playback.',
        'fr': 'Mode éco actif : sous-titres cloud en direct avec lecture vocale sur appareil.',
        'ja': '省コストモード稼働中：クラウド字幕＋端末音声読み上げ。',
        'ru': 'Экономный режим: облачные субтитры в реальном времени и озвучка устройством.',
        'es': 'Modo ahorro activo: subtítulos en vivo en la nube con voz del dispositivo.',
        'ko': '절전 모드 활성: 클라우드 실시간 자막 + 기기 음성 낭독.',
        'de': 'Sparmodus aktiv: Live-Cloud-Untertitel mit Sprachausgabe auf dem Gerät.',
    }),
    'cloud_capacity': MappingProxyType({
        'zh': '云端线路繁忙，已自动切换至本机离线同传保障不断线。',
        'en': 'Cloud routes are busy — switched automatically to on-device offline interpreter.',
        'fr': 'Lignes cloud occupées — bascule automatique vers l’interprète hors ligne.',
        'ja': 'クラウド回線が混雑しているため、端末オフライン通訳へ自動切替しました。',
        'ru': 'Облачные каналы заняты — включён офлайн-перевод на устройстве.',
        'es': 'Rutas en la nube ocupadas: cambio automático al intérprete sin conexión.',
        'ko': '클라우드 회선이 혼잡해 기기 오프라인 통역으로 자동 전환했습니다.',
        'de': 'Cloud-Routen ausgelastet – automatisch auf Offline-Dolmetschen umgeschaltet.',
    }),
    'session_budget_cap': MappingProxyType({
        'zh': '本次连续同传已达单次安全上限，已切换至本机免费离线模式继续对话。',
        'en': 'Single-session limit reached — continuing seamlessly in free on-device offline mode.',
        'fr': 'Limite de session atteinte — poursuite fluide en mode hors ligne gratuit.',
        'ja': '1回あたりの上限に達したため、無料の端末オフライン通訳で継続します。',
        'ru': 'Достигнут лимит сеанса — продолжение в бесплатном офлайн-режиме.',
        'es': 'Límite por sesión alcanzado: continuando sin cortes en modo gratuito sin conexión.',
        'ko': '단일 세션 한도에 도달해 무료 기기 오프라인 모드로 이어서 진행합니다.',
        'de': 'Sitzungslimit erreicht – nahtlose Fortsetzung im kostenlosen Offline-Modus.',
    }),
})

# ---------------------------------------------------------------------------
# Restaurant Hidden Charges (5 Objective Neutral Categories)
# ---------------------------------------------------------------------------

HIDDEN_CHARGE_COPY_I18N: Mapping[str, Mapping[str, object]] = MappingProxyType({
    'tea_cover_fee': MappingProxyType({
        'severity': 'info',
        'show_card_zh': '您好，请问茶位费或餐位费是每位多少钱？谢谢！',
        'title': MappingProxyType({
            'zh': '茶位费 / 餐位费',
            'en': 'Tea / Cover Charge',
            'fr': 'Frais de thé / couvert',
            'ja': '茶位費・席料',
            'ru': 'Сбор за чай / посадку',
            'es': 'Cargo de té / cubierto',
            'ko': '차자리비 / 테이블 이용료',
            'de': 'Tee- / Gedeckgebühr',
        }),
        'note': MappingProxyType({
            'zh': '粤菜、早茶及部分中餐馆常见按人头计费项目，结账前可向店员确认单价。',
            'en': 'Common per-person charge in Cantonese dim sum and Chinese restaurants; confirm the per-guest rate with staff.',
            'fr': 'Frais par personne courants dans les restaurants chinois et dim sum ; confirme le tarif par convive.',
            'ja': '飲茶や中華料理店で一般的な1名ごとの料金です。単価を店員にご確認ください。',
            'ru': 'Обычный сбор с человека в китайских ресторанах и димсамных; уточни тариф у персонала.',
            'es': 'Cargo habitual por persona en restaurantes chinos y dim sum; confirma el importe con el personal.',
            'ko': '광둥식 딤섬·중식당에서 흔한 1인당 요금입니다. 직원에게 단가를 확인하세요.',
            'de': 'Übliche Gebühr pro Person in chinesischen Restaurants; bitte den Preis pro Gast beim Personal klären.',
        }),
    }),
    'tableware_tissue_fee': MappingProxyType({
        'severity': 'info',
        'show_card_zh': '您好，请问塑封餐具和纸巾需要额外收费吗？未拆封可以退吗？谢谢！',
        'title': MappingProxyType({
            'zh': '消毒餐具 / 纸巾费',
            'en': 'Sealed Tableware / Tissue Fee',
            'fr': 'Vaisselle scellée / mouchoirs',
            'ja': '包装食器・ティッシュ代',
            'ru': 'Плата за запечатанную посуду / салфетки',
            'es': 'Cargo por vajilla sellada / pañuelos',
            'ko': '포장 식기 / 티슈 요금',
            'de': 'Gebühr für eingeschweißtes Geschirr / Tücher',
        }),
        'note': MappingProxyType({
            'zh': '塑封消毒餐具与盒装纸巾通常拆封后收费（常见 ¥1–¥5），未拆封一般可退回或换免费普通餐具。',
            'en': 'Shrink-wrapped tableware and table tissue boxes are typically billed once opened (often ¥1–¥5); unopened packs can usually be returned.',
            'fr': 'La vaisselle sous film et les mouchoirs sont souvent facturés s’ils sont ouverts (¥1–¥5) ; fermés, ils peuvent être rendus.',
            'ja': '包装食器やティッシュは開封すると課金（目安¥1〜¥5）されることが多く、未開封なら返却可能な場合があります。',
            'ru': 'Запечатанная посуда и салфетки обычно оплачиваются при вскрытии (¥1–¥5); нераспечатанные можно вернуть.',
            'es': 'La vajilla sellada y los pañuelos suelen cobrarse al abrirse (¥1–¥5); sin abrir normalmente pueden devolverse.',
            'ko': '비닐 포장 식기와 휴지는 개봉 시 요금(보통 ¥1~¥5)이 부과되며 미개봉 시 반납할 수 있습니다.',
            'de': 'Eingeschweißtes Geschirr und Tücher werden meist beim Öffnen berechnet (oft ¥1–¥5); ungeöffnet oft rückgabefähig.',
        }),
    }),
    'hotpot_base_sauce': MappingProxyType({
        'severity': 'info',
        'show_card_zh': '您好，请问锅底费和自助调料台分别是怎么计费的？谢谢！',
        'title': MappingProxyType({
            'zh': '锅底费 / 自助小料费',
            'en': 'Hotpot Broth & Sauce Bar Fee',
            'fr': 'Bouillon hotpot & bar à sauces',
            'ja': '火鍋スープ代・タレバー代',
            'ru': 'Плата за бульон и соус-бар',
            'es': 'Caldo de hotpot y barra de salsas',
            'ko': '훠궈 육수비 / 셀프 소스바 요금',
            'de': 'Hotpot-Brühe & Soßenbar-Gebühr',
        }),
        'note': MappingProxyType({
            'zh': '火锅店锅底与自助调料台/油碟通常与菜品分开计费，点单前可确认总价。',
            'en': 'Hotpot soup bases and self-serve sauce bars are normally billed separately from dishes; confirm totals before ordering.',
            'fr': 'Le bouillon et le bar à sauces du hotpot sont facturés séparément des plats ; vérifie les prix avant commande.',
            'ja': '火鍋のスープ代とセルフ調味料バーは具材と別料金が一般的です。注文前にご確認ください。',
            'ru': 'Бульон для хого и соус-бар обычно считаются отдельно от блюд; уточни стоимость перед заказом.',
            'es': 'El caldo del hotpot y la barra de salsas suelen cobrarse aparte de los platos; confirma antes de pedir.',
            'ko': '훠궈 육수와 셀프 소스바는 재료와 별도 과금되는 것이 일반적입니다. 주문 전 확인하세요.',
            'de': 'Hotpot-Brühe und Soßenbar werden meist getrennt von den Zutaten berechnet; vor Bestellung kurz klären.',
        }),
    }),
    'service_charge_min_spend': MappingProxyType({
        'severity': 'caution',
        'show_card_zh': '您好，请问这里有服务费、包间费或最低消费吗？谢谢！',
        'title': MappingProxyType({
            'zh': '服务费 / 最低消费 / 包间费',
            'en': 'Service Charge / Minimum Spend',
            'fr': 'Frais de service / minimum',
            'ja': 'サービス料・最低利用額',
            'ru': 'Сервисный сбор / минимальный чек',
            'es': 'Cargo de servicio / consumo mínimo',
            'ko': '봉사료 / 최소 주문 금액',
            'de': 'Servicegebühr / Mindestverzehr',
        }),
        'note': MappingProxyType({
            'zh': '菜单标注了服务费比例、包间费或最低消费要求，结账时请核对账单明细。',
            'en': 'The menu mentions a service percentage, private-room fee, or minimum spend; check your itemized bill at payment.',
            'fr': 'Le menu mentionne des frais de service, de salon privé ou un minimum ; vérifie la note détaillée.',
            'ja': 'メニューにサービス料・個室料・最低注文額の記載があります。会計時に明細をご確認ください。',
            'ru': 'В меню указан сервисный сбор, плата за комнату или минимальный заказ; сверь итоговый счёт.',
            'es': 'El menú indica porcentaje de servicio, cargo por sala o consumo mínimo; revisa la cuenta detallada.',
            'ko': '메뉴에 봉사료 비율, 룸 차지 또는 최소 주문 금액이 표기되어 있습니다. 결제 시 영수증을 확인하세요.',
            'de': 'Die Karte nennt Servicegebühr, Raumzuschlag oder Mindestverzehr; bitte die Rechnung prüfen.',
        }),
    }),
    'market_price_by_weight': MappingProxyType({
        'severity': 'high_caution',
        'show_card_zh': '您好，请问这道按时价或称重的菜是按斤（500克）还是按两（50克）计价？称重总价大概多少？谢谢！',
        'title': MappingProxyType({
            'zh': '时价 / 按斤或按两称重计价',
            'en': 'Market Price / Weight-Based Pricing',
            'fr': 'Prix du marché / au poids',
            'ja': '時価・量り売り（斤／両）',
            'ru': 'Рыночная цена / по весу (цзинь или лян)',
            'es': 'Precio de mercado / por peso',
            'ko': '시가 / 중량(근·량) 기준 가격',
            'de': 'Tagespreis / Gewichtspreis (Jin/Liang)',
        }),
        'note': MappingProxyType({
            'zh': '重要提醒：点单前请务必书面确认单价是按 500g（斤）还是 50g（两）计费及称重后总价。',
            'en': 'Important: before ordering, confirm in writing whether the rate is per 500g (斤) or per 50g (两) and confirm the weighed total.',
            'fr': 'Important : confirme par écrit si le tarif est par 500 g (斤) ou 50 g (两) et le total après pesée.',
            'ja': '重要：注文前に500g（斤）単位か50g（両）単位か、計量後の合計金額を書面でご確認ください。',
            'ru': 'Важно: до заказа письменно уточни цену за 500 г (斤) или за 50 г (两) и итоговую сумму после взвешивания.',
            'es': 'Importante: antes de pedir confirma por escrito si es por 500 g (斤) o 50 g (两) y el total tras pesar.',
            'ko': '중요: 주문 전 500g(근) 기준인지 50g(량) 기준인지, 계량 후 총액을 반드시 서면으로 확인하세요.',
            'de': 'Wichtig: Vor der Bestellung schriftlich klären, ob der Preis pro 500 g (斤) oder 50 g (两) gilt, plus Gesamtpreis.',
        }),
    }),
})

# ---------------------------------------------------------------------------
# Allergen Anti-Guarantee & OTC ADR-0018 §2.4 Copy
# ---------------------------------------------------------------------------

ALLERGEN_CROSS_CONTAMINATION_I18N: Mapping[str, str] = MappingProxyType({
    'zh': '仅为风险提醒，绝不保证“不含过敏原/绝对安全”；餐厅可能存在共用锅具、油锅或复合调料交叉污染，请务必向店员核实。',
    'en': 'Risk hint only — never a guarantee of allergen-free safety. Shared woks, oils, and sauces may cause cross-contamination; always verify with staff.',
    'fr': 'Indication de risque uniquement, sans garantie d’absence d’allergène. Vérifie toujours auprès du personnel.',
    'ja': 'リスクの目安であり、アレルゲン不使用や安全性の保証ではありません。必ず店員にご確認ください。',
    'ru': 'Только предупреждение о риске, без гарантии отсутствия аллергенов. Всегда уточняй у персонала.',
    'es': 'Solo aviso de riesgo; nunca garantiza ausencia de alérgenos. Confirma siempre con el personal.',
    'ko': '위험 안내일 뿐 알레르겐 미함유나 안전을 보장하지 않습니다. 반드시 직원에게 확인하세요.',
    'de': 'Nur Risikohinweis, keine Garantie für Allergenfreiheit. Bitte immer beim Personal nachfragen.',
})

OTC_NON_CLINICAL_WARNING_I18N: Mapping[str, str] = MappingProxyType({
    'zh': '仅提取外包装物理标识，不构成医疗诊断、处方或剂量建议；服药前请务必出示药盒咨询中国执业药师或医生（急救电话 120）。',
    'en': 'Physical packaging marks only — not medical advice, diagnosis, prescription, or dosage guidance. Always consult a licensed pharmacist or doctor (China emergency: 120).',
    'fr': 'Marquages physiques uniquement — aucun avis médical, diagnostic ni posologie. Consulte un pharmacien ou médecin agréé (urgences Chine : 120).',
    'ja': '外箱の物理表示のみを抽出しています。診断・処方・用量助言ではありません。必ず薬剤師または医師にご相談ください（中国救急：120）。',
    'ru': 'Только физические отметки упаковки — не диагноз, не рецепт и не дозировка. Обратись к фармацевту или врачу (скорая в Китае: 120).',
    'es': 'Solo marcas físicas del envase; no es diagnóstico, receta ni dosis. Consulta siempre a un farmacéutico o médico (emergencias China: 120).',
    'ko': '포장 물리 표기만 추출하며 진단·처방·복용량 조언이 아닙니다. 반드시 약사 또는 의사에게 확인하세요(중국 응급: 120).',
    'de': 'Nur physische Packungsmerkmale – keine Diagnose, Verordnung oder Dosierung. Bitte immer Apotheker oder Arzt fragen (Notruf China: 120).',
})

OTC_PHARMACIST_SHOW_CARD_ZH = '您好，请帮我核对这盒药的通用名、主要成分、适用人群与注意事项，不要给我自行推荐处方药。谢谢！'

OTC_MARK_LABELS_I18N: Mapping[str, Mapping[str, str]] = MappingProxyType({
    'otc_red': MappingProxyType({
        'zh': '甲类非处方药（红标 OTC · 需在药师指导下购买）',
        'en': 'Class A OTC (Red OTC badge · pharmacy counter / pharmacist guidance)',
        'fr': 'OTC Classe A (badge rouge · conseil pharmacien)',
        'ja': '甲類OTC医薬品（赤色OTC表示・薬剤師相談）',
        'ru': 'OTC класс A (красный знак · консультация фармацевта)',
        'es': 'OTC Clase A (distintivo rojo · orientación farmacéutica)',
        'ko': '갑류 일반의약품 (적색 OTC · 약사 상담 필요)',
        'de': 'OTC Klasse A (rotes Zeichen · Apothekenberatung)',
    }),
    'otc_green': MappingProxyType({
        'zh': '乙类非处方药（绿标 OTC · 物理包装标识）',
        'en': 'Class B OTC (Green OTC physical badge)',
        'fr': 'OTC Classe B (badge OTC vert)',
        'ja': '乙類OTC医薬品（緑色OTC物理表示）',
        'ru': 'OTC класс B (зелёный знак OTC)',
        'es': 'OTC Clase B (distintivo físico verde)',
        'ko': '을류 일반의약품 (녹색 OTC 물리 표시)',
        'de': 'OTC Klasse B (grünes OTC-Zeichen)',
    }),
    'rx_reference_only': MappingProxyType({
        'zh': '处方药标识（Rx · 仅限执业医师处方）',
        'en': 'Prescription-only mark (Rx · requires licensed physician prescription)',
        'fr': 'Médicament sur ordonnance (Rx · médecin requis)',
        'ja': '処方薬表示（Rx・医師の処方が必要）',
        'ru': 'Рецептурный препарат (Rx · требуется рецепт врача)',
        'es': 'Medicamento con receta (Rx · requiere médico)',
        'ko': '전문의약품 표시 (Rx · 의사 처방 필수)',
        'de': 'Verschreibungspflichtig (Rx · ärztliches Rezept erforderlich)',
    }),
    'external_only': MappingProxyType({
        'zh': '外用物理包装标识（请向药师确认用法）',
        'en': 'External-use physical mark (confirm with pharmacist)',
        'fr': 'Usage externe (marquage physique · confirme avec le pharmacien)',
        'ja': '外用物理表示（詳細は薬剤師へ確認）',
        'ru': 'Наружное применение (отметка упаковки · уточни у фармацевта)',
        'es': 'Uso externo (marca física · confirma con el farmacéutico)',
        'ko': '외용 포장 표시 (약사에게 확인)',
        'de': 'Äußerliche Anwendung (Packungsmerkmal · in der Apotheke klären)',
    }),
    'do_not_swallow': MappingProxyType({
        'zh': '严禁口服警示（外用安全否定标识，切勿吞服！）',
        'en': 'DO NOT SWALLOW warning (external safety negation mark — never ingest!)',
        'fr': 'NE PAS AVALER (avertissement de sécurité externe — ne pas ingérer !)',
        'ja': '内服・飲用厳禁（外用安全警告表示 — 絶対に飲み込まないでください）',
        'ru': 'НЕ ГЛОТАТЬ (предупреждение наружного средства — не принимать внутрь!)',
        'es': 'NO INGERIR (advertencia de seguridad externa — ¡no tragar!)',
        'ko': '복용 금지 경고 (외용 안전 부정 표기 — 절대 삼키지 마세요!)',
        'de': 'NICHT EINNEHMEN (Sicherheitswarnung für äußerliche Mittel – niemals schlucken!)',
    }),
    'oral_mark': MappingProxyType({
        'zh': '口服物理标识（仅作外箱字样识别，详情请询药师）',
        'en': 'Oral physical box mark (packaging text only — confirm with pharmacist)',
        'fr': 'Voie orale (marquage physique uniquement — confirme avec le pharmacien)',
        'ja': '経口物理表示（外箱表記のみ — 詳細は薬剤師へ確認）',
        'ru': 'Отметка «внутрь» на упаковке (уточни у фармацевта)',
        'es': 'Marca física oral en el envase (confirma con el farmacéutico)',
        'ko': '경구 포장 표기 (상세 내용은 약사에게 확인)',
        'de': 'Orale Packungskennzeichnung (bitte in der Apotheke klären)',
    }),
})

PRIVACY_BLOCK_MESSAGES_I18N: Mapping[str, Mapping[str, str]] = MappingProxyType({
    'sensitive_document_or_plate': MappingProxyType({
        'zh': '检测到人脸、车牌、护照、身份证或银行卡，为保护隐私已拦截云端上传；如需翻译请改用纯端侧离线模式。',
        'en': 'Detected a face, license plate, passport, ID, or bank card — cloud upload blocked for privacy. Use on-device offline mode instead.',
        'fr': 'Visage, plaque, passeport, pièce d’identité ou carte bancaire détecté — envoi cloud bloqué pour ta vie privée.',
        'ja': '顔・ナンバープレート・パスポート・身分証・銀行カードを検出したためクラウド送信を遮断しました。',
        'ru': 'Обнаружены лицо, номер авто, паспорт, ID или банковская карта — отправка в облако заблокирована.',
        'es': 'Se detectó rostro, matrícula, pasaporte, DNI o tarjeta bancaria: subida bloqueada por privacidad.',
        'ko': '얼굴·차량번호판·여권·신분증·은행카드가 감지되어 개인정보 보호를 위해 클라우드 업로드를 차단했습니다.',
        'de': 'Gesicht, Kennzeichen, Reisepass, Ausweis oder Bankkarte erkannt – Cloud-Upload zum Schutz der Privatsphäre blockiert.',
    }),
})
