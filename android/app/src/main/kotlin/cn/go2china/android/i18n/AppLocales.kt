package cn.go2china.android.i18n

/**
 * Complete 8-language internationalization registry aligned with `web/chat/v4_i18n.js`
 * and iOS 7 App languages + website German (`en`, `zh`, `ja`, `ko`, `fr`, `es`, `ru`, `de`).
 * Every visible string is strictly free of control chars, BiDi overrides, raw URLs,
 * and prohibited connectivity terminology.
 */
enum class G2CLocale(
    val code: String,
    val bcp47: String,
    val nativeName: String,
    val isLegacyWireSupported: Boolean = true,
) {
    EN("en", "en", "English", true),
    ZH("zh", "zh-CN", "简体中文", true),
    JA("ja", "ja", "日本語", true),
    KO("ko", "ko", "한국어", true),
    FR("fr", "fr", "Français", true),
    ES("es", "es", "Español", true),
    RU("ru", "ru", "Русский", true),
    DE("de", "de", "Deutsch", false);

    /** Legacy LIO-message.4 wire accepts the 7 App languages; German falls back to `en` on legacy wire only. */
    fun toLegacyWireLocale(): String = if (isLegacyWireSupported) code else "en"

    /** Legacy bilingual HK endpoints (`en`/`zh` only): ZH -> "zh", all other 7 locales -> "en". */
    fun toLegacyBilingualWire(): String = if (this == ZH) "zh" else "en"

    companion object {
        val ALL_CODES: List<String> = entries.map { it.code }
        val LEGACY_WIRE_CODES: Set<String> = entries.filter { it.isLegacyWireSupported }.map { it.code }.toSet()

        fun parseSupportedOrNull(raw: String?): G2CLocale? {
            val trimmed = raw?.trim().orEmpty()
            if (trimmed.isEmpty()) return null
            val base = trimmed.lowercase().split('-', '_').firstOrNull().orEmpty()
            return entries.firstOrNull { it.code == base }
        }

        fun normalize(raw: String?): G2CLocale = parseSupportedOrNull(raw) ?: EN
    }
}

/** Localized static offline emergency numbers for mainland China (zero auth, zero network, zero LLM). */
data class EmergencyNumberEntry(
    val number: String,
    val title: String,
    val zhLabel: String,
    val note: String,
)

/** Runtime 8-language copy catalog used by both JVM unit tests and Jetpack Compose surfaces. */
object G2CCopy {
    val FORBIDDEN_COMPLIANCE_TERMS: List<String> = listOf(
        "翻墙",
        "vpn",
        "bypass gfw",
        "gfw",
        "科学上网",
        "梯子",
        "firewall bypass",
        "unblock",
    )

    fun pick(
        locale: G2CLocale,
        en: String,
        zh: String,
        ja: String,
        ko: String,
        fr: String,
        es: String,
        ru: String,
        de: String,
    ): String = when (locale) {
        G2CLocale.EN -> en
        G2CLocale.ZH -> zh
        G2CLocale.JA -> ja
        G2CLocale.KO -> ko
        G2CLocale.FR -> fr
        G2CLocale.ES -> es
        G2CLocale.RU -> ru
        G2CLocale.DE -> de
    }

    fun pick(
        languageCode: String,
        en: String,
        zh: String,
        ja: String,
        ko: String,
        fr: String,
        es: String,
        ru: String,
        de: String,
    ): String = pick(G2CLocale.normalize(languageCode), en, zh, ja, ko, fr, es, ru, de)

    fun tabTrips(l: G2CLocale): String = pick(
        l, en = "Trips", zh = "行程", ja = "旅程", ko = "여행",
        fr = "Voyages", es = "Viajes", ru = "Поездки", de = "Reisen",
    )

    fun tabToolkit(l: G2CLocale): String = pick(
        l, en = "Toolkit", zh = "工具箱", ja = "ツール", ko = "도구함",
        fr = "Outils", es = "Herramientas", ru = "Инструменты", de = "Werkzeuge",
    )

    fun tabMe(l: G2CLocale): String = pick(
        l, en = "Me", zh = "我的", ja = "マイページ", ko = "내 정보",
        fr = "Moi", es = "Yo", ru = "Профиль", de = "Profil",
    )

    fun tripPlanENow(l: G2CLocale): String = pick(
        l, en = "Now", zh = "此刻", ja = "いま", ko = "지금",
        fr = "Maintenant", es = "Ahora", ru = "Сейчас", de = "Jetzt",
    )

    fun tripPlanEFullPlan(l: G2CLocale): String = pick(
        l, en = "Full Plan", zh = "全程", ja = "全日程", ko = "전체 일정",
        fr = "Tout le plan", es = "Plan completo", ru = "Весь план", de = "Gesamtplan",
    )

    fun tripMapButton(l: G2CLocale): String = pick(
        l, en = "Map", zh = "地图", ja = "地図", ko = "지도",
        fr = "Carte", es = "Mapa", ru = "Карта", de = "Karte",
    )

    fun tripHistoryReadOnlyBadge(l: G2CLocale): String = pick(
        l,
        en = "Read-only past trip",
        zh = "过往行程 · 只读回看",
        ja = "閲覧専用の過去の旅",
        ko = "읽기 전용 지난 여행",
        fr = "Voyage passé · Lecture seule",
        es = "Viaje anterior · Solo lectura",
        ru = "Прошлая поездка · Только чтение",
        de = "Frühere Reise · Schreibgeschützt",
    )

    fun focusPrefix(l: G2CLocale): String = pick(
        l,
        en = "Next message applies to",
        zh = "下一句将作用于",
        ja = "次のメッセージの対象",
        ko = "다음 메시지 적용 대상",
        fr = "Le prochain message s'applique à",
        es = "El próximo mensaje se aplica a",
        ru = "Следующее сообщение относится к",
        de = "Nächste Nachricht gilt für",
    )

    fun focusNeutral(l: G2CLocale): String = pick(
        l,
        en = "New topic · Preview only",
        zh = "新话题 · 仅预览",
        ja = "新しい話題 · プレビューのみ",
        ko = "새 주제 · 미리보기 전용",
        fr = "Nouveau sujet · Aperçu seul",
        es = "Tema nuevo · Solo vista previa",
        ru = "Новая тема · Только предпросмотр",
        de = "Neues Thema · Nur Vorschau",
    )

    fun focusBasisButton(l: G2CLocale): String = pick(
        l, en = "Basis", zh = "依据", ja = "根拠", ko = "근거",
        fr = "Base", es = "Base", ru = "Основа", de = "Grundlage",
    )

    fun focusStrip(l: G2CLocale): String = pick(
        l, en = "Clear focus", zh = "移除焦点", ja = "対象を解除", ko = "대상 해제",
        fr = "Retirer la cible", es = "Quitar enfoque", ru = "Снять фокус", de = "Fokus entfernen",
    )

    fun expiredCommerceNotice(l: G2CLocale): String = pick(
        l,
        en = "This partner quote has expired. Outdated prices are hidden; request a fresh quote.",
        zh = "该合作报价已过期，暂不展示旧价格，请重新获取最新报价。",
        ja = "この提携見積りは期限切れです。古い料金は非表示です。最新見積りを再取得してください。",
        ko = "제휴 견적이 만료되었습니다. 지난 가격은 표시되지 않으며 최신 견적을 다시 요청해 주세요.",
        fr = "Ce tarif partenaire a expiré. Les anciens prix sont masqués ; demandez une nouvelle offre.",
        es = "Esta cotización de socio ha caducado. Los precios antiguos se ocultan; solicita una cotización nueva.",
        ru = "Предложение партнёра истекло. Устаревшие цены скрыты; запросите актуальную цену.",
        de = "Dieses Partnerangebot ist abgelaufen. Veraltete Preise werden ausgeblendet; bitte neues Angebot anfordern.",
    )

    fun expiredWidgetNotice(l: G2CLocale): String = pick(
        l,
        en = "This live card has expired. Refresh to view current information.",
        zh = "该实时卡片数据已过期，请刷新获取最新信息。",
        ja = "このライブカードは期限切れです。更新して最新情報を確認してください。",
        ko = "실시간 카드 데이터가 만료되었습니다. 새로고침해 최신 정보를 확인하세요.",
        fr = "Cette carte en direct a expiré. Actualisez pour voir les informations à jour.",
        es = "Esta tarjeta en vivo ha caducado. Actualiza para ver la información vigente.",
        ru = "Эта карточка устарела. Обновите данные для получения актуальной информации.",
        de = "Diese Live-Karte ist abgelaufen. Aktualisieren Sie für aktuelle Daten.",
    )

    fun expiredTripDiffNotice(l: G2CLocale): String = pick(
        l,
        en = "This trip change proposal has expired. Ask Lio again to refresh the plan diff.",
        zh = "该行程修改建议已过期，请重新向 Lio 获取最新改动方案。",
        ja = "この旅程変更案は期限切れです。Lio に最新の変更案を再取得してください。",
        ko = "이 일정 변경 제안은 만료되었습니다. Lio에게 최신 변경안을 다시 요청해 주세요.",
        fr = "Cette proposition de modification d'itinéraire a expiré. Demandez à Lio une version à jour.",
        es = "Esta propuesta de cambio de viaje ha caducado. Pide a Lio una versión actualizada.",
        ru = "Это предложение изменений маршрута устарело. Запросите у Lio обновлённый вариант.",
        de = "Dieser Reiseänderungs-Vorschlag ist abgelaufen. Bitten Sie Lio um eine Aktualisierung.",
    )

    fun expiredOfficialLinkNotice(l: G2CLocale): String = pick(
        l,
        en = "This official channel link has expired. Refresh to view the latest zero-commission official guide.",
        zh = "该官方独家渠道链接已过期，请刷新获取最新零返佣官方预约指引。",
        ja = "この公式窓口リンクは期限切れです。更新して手数料なしの最新公式案内を確認してください。",
        ko = "이 공식 전용 채널 링크가 만료되었습니다. 새로고침하여 수수료 없는 최신 공식 안내를 확인하세요.",
        fr = "Ce lien de canal officiel a expiré. Actualisez pour consulter le guide officiel sans commission.",
        es = "Este enlace del canal oficial ha caducado. Actualiza para ver la guía oficial sin comisión.",
        ru = "Ссылка официального канала устарела. Обновите страницу для актуального официального руководства без комиссии.",
        de = "Dieser Link zum offiziellen Kanal ist abgelaufen. Aktualisieren Sie für den provisionsfreien offiziellen Hinweis.",
    )

    fun expiredSourceLinkNotice(l: G2CLocale): String = pick(
        l,
        en = "This verified source link has expired. Refresh to view the current reference.",
        zh = "该核验来源链接已过期，请刷新获取最新参考信息。",
        ja = "この確認済みソースリンクは期限切れです。更新して最新情報を確認してください。",
        ko = "이 확인된 출처 링크가 만료되었습니다. 새로고침해 최신 정보를 확인하세요.",
        fr = "Ce lien source vérifié a expiré. Actualisez pour voir la référence actuelle.",
        es = "Este enlace verificado ha caducado. Actualiza para consultar la referencia actual.",
        ru = "Проверенная ссылка устарела. Обновите данные для актуального источника.",
        de = "Dieser geprüfte Quellenlink ist abgelaufen. Aktualisieren Sie für aktuelle Angaben.",
    )

    fun hotelPrivateLeakWarning(l: G2CLocale): String = pick(
        l,
        en = "Remove personal details (room number, phone, booking code, passport, or notes) before saving a driver card.",
        zh = "检测到房号、电话、订单号、护照或隐私备注，请先移除个人隐私信息后再保存出示卡。",
        ja = "部屋番号・電話番号・予約番号・パスポート等の個人情報を削除してから保存してください。",
        ko = "객실 번호, 전화번호, 예약 번호, 여권 등 개인정보를 제거한 뒤 저장해 주세요.",
        fr = "Supprimez les données personnelles (chambre, téléphone, réservation, passeport) avant d'enregistrer.",
        es = "Elimina datos personales (habitación, teléfono, reserva, pasaporte) antes de guardar.",
        ru = "Удалите личные данные (номер комнаты, телефон, код брони, паспорт) перед сохранением.",
        de = "Bitte entfernen Sie persönliche Daten (Zimmernummer, Telefon, Buchungscode, Pass) vor dem Speichern.",
    )

    fun officialChannelBadge(l: G2CLocale): String = pick(
        l,
        en = "Official channel · Zero commission",
        zh = "官方独家渠道 · 零返佣中立指引",
        ja = "公式窓口 · 手数料なし中立案内",
        ko = "공식 전용 채널 · 수수료 없는 중립 안내",
        fr = "Canal officiel · Sans commission",
        es = "Canal oficial · Sin comisión",
        ru = "Официальный канал · Без комиссии",
        de = "Offizieller Kanal · Provisionsfrei",
    )

    fun partnerDisclosureBadge(l: G2CLocale): String = pick(
        l,
        en = "Partner offer",
        zh = "合作方服务",
        ja = "提携パートナー提供",
        ko = "제휴 파트너 제공",
        fr = "Offre partenaire",
        es = "Oferta de socio",
        ru = "Предложение партнёра",
        de = "Partnerangebot",
    )

    fun showCardCleanHint(l: G2CLocale): String = pick(
        l,
        en = "Clean display card — no chat history, focus tags, or private notes.",
        zh = "纯净出示面 — 零历史记录、零焦点条、零个人隐私原话、零后台通知。",
        ja = "安全な提示画面 — 履歴・対象バー・個人メモ・通知は一切表示しません。",
        ko = "안전 제시 화면 — 대화 기록, 대상 바, 개인 메모, 알림이 표시되지 않습니다.",
        fr = "Affichage épuré — sans historique, barre de cible ni notes privées.",
        es = "Tarjeta limpia — sin historial, barra de enfoque ni datos privados.",
        ru = "Чистый экран показа — без истории чата, панели фокуса и личных заметок.",
        de = "Reine Anzeigekarte — kein Verlauf, keine Fokusleiste, keine privaten Notizen.",
    )

    fun showCardUnavailable(l: G2CLocale): String = pick(
        l,
        en = "Safe driver card unavailable for this item because personal details were detected.",
        zh = "检测到敏感隐私信息，已拦截生成对外出示卡，请确认纯公开地名后再出示。",
        ja = "個人情報が検出されたため提示カードの作成を中止しました。公開地名を確認してください。",
        ko = "개인정보가 감지되어 제시 카드 생성을 차단했습니다. 공개 장소명만 확인해 주세요.",
        fr = "Carte indisponible : des données personnelles ont été détectées et bloquées.",
        es = "Tarjeta no disponible: se detectaron datos personales y fueron bloqueados.",
        ru = "Карточка недоступна: обнаружены личные данные, показ заблокирован.",
        de = "Zeigekarte blockiert: Persönliche Daten wurden erkannt und geschützt.",
    )

    fun esimTitle(l: G2CLocale): String = pick(
        l, en = "China eSIM & Connectivity", zh = "中国 eSIM 与上网方案", ja = "中国 eSIM・通信案内",
        ko = "중국 eSIM 및 통신 안내", fr = "eSIM et connexion Chine", es = "eSIM y conexión en China",
        ru = "eSIM и связь в Китае", de = "China eSIM & Mobilfunk",
    )

    fun esimEuiccUnsupportedBanner(l: G2CLocale): String = pick(
        l,
        en = "This Android device does not support eSIM (eUICC). Use an Airport Physical SIM + compliant +86 companion number instead.",
        zh = "当前 Android 机型不支持 eSIM（eUICC）。已为您自动切换至机场实体 SIM 卡与合规 +86 副号方案，避免误购损失。",
        ja = "このAndroid端末はeSIM（eUICC）非対応です。空港での物理SIMと+86番号案内へ自動切替しました。",
        ko = "이 Android 기기는 eSIM(eUICC)을 지원하지 않습니다. 공항 유심(물리 SIM) 및 +86 보조 번호 안내로 자동 전환되었습니다.",
        fr = "Cet appareil Android ne prend pas en charge l'eSIM (eUICC). Utilisez une carte SIM physique à l'aéroport avec numéro +86.",
        es = "Este dispositivo Android no admite eSIM (eUICC). Usa una SIM física de aeropuerto y un número auxiliar +86.",
        ru = "Это устройство Android не поддерживает eSIM (eUICC). Переключено на физическую SIM в аэропорту и номер +86.",
        de = "Dieses Android-Gerät unterstützt keine eSIM (eUICC). Automatisch auf Flughafen-SIM-Karte & +86-Nummer umgestellt.",
    )

    fun aiDisclaimer(l: G2CLocale): String = pick(
        l,
        en = "AI-generated and may be wrong. Double-check important travel rules and bookings.",
        zh = "由 AI 生成，可能有误，重要出行规则与预订请以官方渠道核实为准。",
        ja = "AIによる生成内容のため誤りがある場合があります。重要な規則や予約は公式でご確認ください。",
        ko = "AI가 생성한 답변으로 오류가 있을 수 있습니다. 중요한 여행 규정과 예약은 공식 채널에서 확인하세요.",
        fr = "Généré par IA et susceptible d'erreurs. Vérifiez les règles et réservations importantes.",
        es = "Generado por IA y puede contener errores. Verifica normas y reservas importantes.",
        ru = "Сгенерировано ИИ и может содержать ошибки. Проверяйте важные правила и бронирования.",
        de = "KI-generiert und möglicherweise fehlerhaft. Wichtige Regeln und Buchungen bitte amtlich prüfen.",
    )

    fun reportAiReply(l: G2CLocale): String = pick(
        l,
        en = "Report AI reply",
        zh = "举报 / 反馈 AI 内容",
        ja = "AI回答を報告",
        ko = "AI 답변 신고",
        fr = "Signaler la réponse IA",
        es = "Informar respuesta de IA",
        ru = "Пожаловаться на ответ ИИ",
        de = "KI-Antwort melden",
    )

    fun emergencyNumbers(l: G2CLocale): List<EmergencyNumberEntry> = listOf(
        EmergencyNumberEntry(
            number = "110",
            title = pick(l, "Police", "公安报警", "警察", "경찰", "Police", "Policía", "Полиция", "Polizei"),
            zhLabel = "公安报警",
            note = pick(
                l,
                "Crime, theft, assault, lost passport report",
                "人身安全、盗窃、护照遗失报案",
                "犯罪・盗難・パスポート紛失の届出",
                "범죄, 도난, 여권 분실 신고",
                "Vol, agression, perte de passeport",
                "Robo, agresión, pérdida de pasaporte",
                "Кража, нападение, утеря паспорта",
                "Diebstahl, Übergriff, Passverlust",
            ),
        ),
        EmergencyNumberEntry(
            number = "120",
            title = pick(l, "Ambulance / Medical", "医疗急救", "救急車", "응급 의료", "Urgence médicale", "Ambulancia", "Скорая помощь", "Notarzt"),
            zhLabel = "医疗急救",
            note = pick(
                l,
                "Medical emergencies and severe reactions",
                "突发急病、严重过敏或外伤呼救",
                "急病・重いアレルギー・けが",
                "응급 질환, 심한 알레르기, 부상",
                "Urgences médicales et réactions graves",
                "Emergencias médicas y reacciones graves",
                "Неотложная медицинская помощь",
                "Medizinische Notfälle",
            ),
        ),
        EmergencyNumberEntry(
            number = "119",
            title = pick(l, "Fire Rescue", "火警救援", "消防・火災", "화재·구조", "Pompiers", "Bomberos", "Пожарная служба", "Feuerwehr"),
            zhLabel = "火警救援",
            note = pick(
                l,
                "Fire and urgent rescue",
                "火灾及紧急消防救援",
                "火災および緊急救助",
                "화재 및 긴급 구조",
                "Incendie et secours d'urgence",
                "Incendios y rescate urgente",
                "Пожар и экстренное спасение",
                "Brand und Rettung",
            ),
        ),
        EmergencyNumberEntry(
            number = "122",
            title = pick(l, "Traffic Accidents", "交通事故", "交通事故", "교통사고", "Accidents de la route", "Accidentes de tráfico", "ДТП", "Verkehrsunfall"),
            zhLabel = "交通事故",
            note = pick(
                l,
                "Road collisions and traffic emergencies",
                "道路交通事故报警",
                "道路上の交通事故通報",
                "도로 교통사고 신고",
                "Urgences routières",
                "Emergencias viales",
                "Дорожно-транспортные происшествия",
                "Unfälle im Straßenverkehr",
            ),
        ),
        EmergencyNumberEntry(
            number = "12308",
            title = pick(l, "Consular Protection", "外交部领事保护", "領事保護ホットライン", "영사 보호 핫라인", "Protection consulaire", "Protección consular", "Консульская защита", "Konsularischer Schutz"),
            zhLabel = "领事保护热线",
            note = pick(
                l,
                "24/7 MFA consular assistance (+86-10-12308)",
                "24小时领保应急热线（+86-10-12308）",
                "24時間領事支援（+86-10-12308）",
                "24시간 영사 지원 (+86-10-12308)",
                "Assistance consulaire 24h/24 (+86-10-12308)",
                "Asistencia consular 24/7 (+86-10-12308)",
                "Круглосуточная линия МИД (+86-10-12308)",
                "24/7-Notfallhotline (+86-10-12308)",
            ),
        ),
        EmergencyNumberEntry(
            number = "12367",
            title = pick(l, "NIA Immigration Hotline", "国家移民管理局", "国家移民管理局", "국가이민관리국(NIA)", "Ligne immigration NIA", "Línea NIA de inmigración", "Миграционная линия NIA", "NIA-Einreisehotline"),
            zhLabel = "出入境服务热线",
            note = pick(
                l,
                "24/7 visa & entry rules only (NOT police/ambulance)",
                "24小时出入境政策咨询（非报警/急救）",
                "24時間出入国案内（警察・救急不可）",
                "24시간 비자·입출국 안내 (경찰/구급 불가)",
                "Visas et entrée 24h/24 (PAS police/ambulance)",
                "Visados y entrada 24/7 (NO policía/ambulancia)",
                "Вопросы виз и въезда 24/7 (НЕ полиция/скорая)",
                "24/7 Visa & Einreise (NICHT Polizei/Notarzt)",
            ),
        ),
    )

    val CITY_NAMES: Map<String, Map<G2CLocale, String>> = mapOf(
        "CN_110000" to mapOf(
            G2CLocale.EN to "Beijing", G2CLocale.ZH to "北京", G2CLocale.JA to "北京", G2CLocale.KO to "베이징",
            G2CLocale.FR to "Pékin", G2CLocale.ES to "Pekín", G2CLocale.RU to "Пекин", G2CLocale.DE to "Peking",
        ),
        "CN_310000" to mapOf(
            G2CLocale.EN to "Shanghai", G2CLocale.ZH to "上海", G2CLocale.JA to "上海", G2CLocale.KO to "상하이",
            G2CLocale.FR to "Shanghai", G2CLocale.ES to "Shanghái", G2CLocale.RU to "Шанхай", G2CLocale.DE to "Shanghai",
        ),
        "CN_440100" to mapOf(
            G2CLocale.EN to "Guangzhou", G2CLocale.ZH to "广州", G2CLocale.JA to "広州", G2CLocale.KO to "광저우",
            G2CLocale.FR to "Canton", G2CLocale.ES to "Cantón", G2CLocale.RU to "Гуанчжоу", G2CLocale.DE to "Guangzhou",
        ),
        "CN_440300" to mapOf(
            G2CLocale.EN to "Shenzhen", G2CLocale.ZH to "深圳", G2CLocale.JA to "深圳", G2CLocale.KO to "선전",
            G2CLocale.FR to "Shenzhen", G2CLocale.ES to "Shenzhen", G2CLocale.RU to "Шэньчжэнь", G2CLocale.DE to "Shenzhen",
        ),
        "CN_510100" to mapOf(
            G2CLocale.EN to "Chengdu", G2CLocale.ZH to "成都", G2CLocale.JA to "成都", G2CLocale.KO to "청두",
            G2CLocale.FR to "Chengdu", G2CLocale.ES to "Chengdu", G2CLocale.RU to "Чэнду", G2CLocale.DE to "Chengdu",
        ),
        "CN_500000" to mapOf(
            G2CLocale.EN to "Chongqing", G2CLocale.ZH to "重庆", G2CLocale.JA to "重慶", G2CLocale.KO to "충칭",
            G2CLocale.FR to "Chongqing", G2CLocale.ES to "Chongqing", G2CLocale.RU to "Чунцин", G2CLocale.DE to "Chongqing",
        ),
        "CN_330100" to mapOf(
            G2CLocale.EN to "Hangzhou", G2CLocale.ZH to "杭州", G2CLocale.JA to "杭州", G2CLocale.KO to "항저우",
            G2CLocale.FR to "Hangzhou", G2CLocale.ES to "Hangzhou", G2CLocale.RU to "Ханчжоу", G2CLocale.DE to "Hangzhou",
        ),
        "CN_320100" to mapOf(
            G2CLocale.EN to "Nanjing", G2CLocale.ZH to "南京", G2CLocale.JA to "南京", G2CLocale.KO to "난징",
            G2CLocale.FR to "Nankin", G2CLocale.ES to "Nankín", G2CLocale.RU to "Нанкин", G2CLocale.DE to "Nanjing",
        ),
        "CN_320500" to mapOf(
            G2CLocale.EN to "Suzhou", G2CLocale.ZH to "苏州", G2CLocale.JA to "蘇州", G2CLocale.KO to "쑤저우",
            G2CLocale.FR to "Suzhou", G2CLocale.ES to "Suzhou", G2CLocale.RU to "Сучжоу", G2CLocale.DE to "Suzhou",
        ),
        "CN_350200" to mapOf(
            G2CLocale.EN to "Xiamen", G2CLocale.ZH to "厦门", G2CLocale.JA to "アモイ", G2CLocale.KO to "샤먼",
            G2CLocale.FR to "Xiamen", G2CLocale.ES to "Xiamen", G2CLocale.RU to "Сямэнь", G2CLocale.DE to "Xiamen",
        ),
        "CN_370200" to mapOf(
            G2CLocale.EN to "Qingdao", G2CLocale.ZH to "青岛", G2CLocale.JA to "青島", G2CLocale.KO to "칭다오",
            G2CLocale.FR to "Qingdao", G2CLocale.ES to "Qingdao", G2CLocale.RU to "Циндао", G2CLocale.DE to "Qingdao",
        ),
        "CN_450300" to mapOf(
            G2CLocale.EN to "Guilin", G2CLocale.ZH to "桂林", G2CLocale.JA to "桂林", G2CLocale.KO to "구이린",
            G2CLocale.FR to "Guilin", G2CLocale.ES to "Guilin", G2CLocale.RU to "Гуйлинь", G2CLocale.DE to "Guilin",
        ),
        "CN_530100" to mapOf(
            G2CLocale.EN to "Kunming", G2CLocale.ZH to "昆明", G2CLocale.JA to "昆明", G2CLocale.KO to "쿤밍",
            G2CLocale.FR to "Kunming", G2CLocale.ES to "Kunming", G2CLocale.RU to "Куньмин", G2CLocale.DE to "Kunming",
        ),
        "CN_610100" to mapOf(
            G2CLocale.EN to "Xi'an", G2CLocale.ZH to "西安", G2CLocale.JA to "西安", G2CLocale.KO to "시안",
            G2CLocale.FR to "Xi'an", G2CLocale.ES to "Xi'an", G2CLocale.RU to "Сиань", G2CLocale.DE to "Xi'an",
        ),
    )

    fun cityLabel(cityKey: String, locale: G2CLocale): String =
        CITY_NAMES[cityKey]?.get(locale) ?: CITY_NAMES[cityKey]?.get(G2CLocale.EN) ?: cityKey
}
