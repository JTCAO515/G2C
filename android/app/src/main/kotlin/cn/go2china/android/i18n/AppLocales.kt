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

    fun officialZeroCommissionNote(l: G2CLocale): String = pick(
        l,
        en = "Official-only venue (ADR-0018): zero commission, no reseller markup. Book exclusively through the official channel.",
        zh = "官方独家预约场馆（ADR-0018）：零返佣、无代购加价，仅展示官方直连预约渠道。",
        ja = "公式専売施設（ADR-0018）：手数料ゼロ・転売なし。必ず公式窓口からご予約ください。",
        ko = "공식 전용 예약 시설(ADR-0018): 수수료 없음, 대행 마진 없음. 공식 채널에서만 예약하세요.",
        fr = "Site officiel exclusif (ADR-0018) : sans commission ni intermédiaire. Réservez uniquement via le canal officiel.",
        es = "Recinto oficial exclusivo (ADR-0018): sin comisión ni recargo de intermediarios. Reserva solo en el canal oficial.",
        ru = "Только официальная площадка (ADR-0018): без комиссии и наценок посредников. Бронируйте напрямую.",
        de = "Offizieller Exklusiv-Standort (ADR-0018): provisionsfrei, ohne Vermittleraufschlag. Nur über den offiziellen Kanal buchen.",
    )

    fun officialOpenChannelButton(l: G2CLocale): String = pick(
        l,
        en = "Open official channel",
        zh = "前往官方预约渠道",
        ja = "公式予約ページを開く",
        ko = "공식 예약 채널 열기",
        fr = "Ouvrir le canal officiel",
        es = "Abrir canal oficial",
        ru = "Открыть официальный канал",
        de = "Offiziellen Kanal öffnen",
    )

    fun reviewSourceButton(l: G2CLocale): String = pick(
        l,
        en = "Review verified source",
        zh = "查看核验来源",
        ja = "確認済みソースを見る",
        ko = "검증된 출처 확인",
        fr = "Consulter la source vérifiée",
        es = "Ver fuente verificada",
        ru = "Проверить источник",
        de = "Geprüfte Quelle ansehen",
    )

    fun reviewPartnerButton(l: G2CLocale): String = pick(
        l,
        en = "Review partner offer",
        zh = "查看合作方详情",
        ja = "提携プランを確認",
        ko = "제휴 상품 확인",
        fr = "Voir l'offre partenaire",
        es = "Ver oferta de socio",
        ru = "Посмотреть предложение",
        de = "Partnerangebot prüfen",
    )

    fun tripScheduleTitle(dayCount: Int, l: G2CLocale): String = when (l) {
        G2CLocale.EN -> "$dayCount-day itinerary draft"
        G2CLocale.ZH -> "${dayCount} 天行程日程草案"
        G2CLocale.JA -> "${dayCount}日間の旅程ドラフト"
        G2CLocale.KO -> "${dayCount}일 일정 초안"
        G2CLocale.FR -> "Ébauche d'itinéraire ($dayCount j)"
        G2CLocale.ES -> "Borrador de itinerario ($dayCount días)"
        G2CLocale.RU -> "Черновик маршрута ($dayCount дн.)"
        G2CLocale.DE -> "Reiseplan-Entwurf ($dayCount Tage)"
    }

    fun tripScheduleDayLabel(day: Int, l: G2CLocale): String = when (l) {
        G2CLocale.EN -> "Day $day"
        G2CLocale.ZH -> "第 $day 天"
        G2CLocale.JA -> "${day}日目"
        G2CLocale.KO -> "${day}일차"
        G2CLocale.FR -> "Jour $day"
        G2CLocale.ES -> "Día $day"
        G2CLocale.RU -> "День $day"
        G2CLocale.DE -> "Tag $day"
    }

    fun tripSegmentPurpose(purposeWire: String, l: G2CLocale): String = when (purposeWire) {
        "visit" -> pick(l, "Sightseeing", "游览", "観光", "관광", "Visite", "Visita", "Осмотр", "Besichtigung")
        "transfer" -> pick(l, "Transfer", "跨城交通", "移動", "이동", "Transfert", "Traslado", "Переезд", "Transfer")
        "rest" -> pick(l, "Rest", "休整", "休憩", "휴식", "Repos", "Descanso", "Отдых", "Erholung")
        "arrival" -> pick(l, "Arrival", "抵达", "到着", "도착", "Arrivée", "Llegada", "Прибытие", "Ankunft")
        "departure" -> pick(l, "Departure", "离境/返程", "出発", "출발", "Départ", "Salida", "Вылет", "Abreise")
        else -> purposeWire
    }

    fun tripStopsCount(count: Int, l: G2CLocale): String = when (l) {
        G2CLocale.EN -> if (count == 1) "1 stop" else "$count stops"
        G2CLocale.ZH -> "$count 个行程点"
        G2CLocale.JA -> "${count}件のスポット"
        G2CLocale.KO -> "${count}곳 일정"
        G2CLocale.FR -> if (count == 1) "1 étape" else "$count étapes"
        G2CLocale.ES -> if (count == 1) "1 parada" else "$count paradas"
        G2CLocale.RU -> "$count точек"
        G2CLocale.DE -> if (count == 1) "1 Station" else "$count Stationen"
    }

    fun tripDiffChangesSummary(count: Int, l: G2CLocale): String = when (l) {
        G2CLocale.EN -> if (count == 1) "1 proposed itinerary change" else "$count proposed itinerary changes"
        G2CLocale.ZH -> "共 $count 项行程改动建议"
        G2CLocale.JA -> "旅程の変更案（${count}件）"
        G2CLocale.KO -> "일정 변경 제안 ${count}건"
        G2CLocale.FR -> if (count == 1) "1 modification d'itinéraire proposée" else "$count modifications d'itinéraire proposées"
        G2CLocale.ES -> if (count == 1) "1 cambio de itinerario propuesto" else "$count cambios de itinerario propuestos"
        G2CLocale.RU -> "Предложено изменений маршрута: $count"
        G2CLocale.DE -> if (count == 1) "1 vorgeschlagene Reiseplan-Änderung" else "$count vorgeschlagene Reiseplan-Änderungen"
    }

    fun tripDiffReviewAction(l: G2CLocale): String = pick(
        l,
        en = "Review changes",
        zh = "核对行程改动",
        ja = "変更を確認",
        ko = "변경 사항 확인",
        fr = "Examiner les modifications",
        es = "Revisar cambios",
        ru = "Проверить изменения",
        de = "Änderungen prüfen",
    )

    fun placeActionLabel(actionWire: String, l: G2CLocale): String = when (actionWire) {
        "propose_stop" -> pick(l, "Add to plan", "加入行程草案", "旅程に追加", "일정에 추가", "Ajouter au plan", "Añadir al plan", "Добавить в план", "Zum Plan hinzufügen")
        "propose_wish" -> pick(l, "Save wish", "加入想去清单", "行きたいに追加", "위시리스트 저장", "Enregistrer", "Guardar deseo", "В избранное", "Merken")
        "show_driver" -> pick(l, "Show driver", "出示给司机", "運転手に見せる", "기사님께 보여주기", "Montrer au chauffeur", "Mostrar al conductor", "Показать водителю", "Fahrer zeigen")
        "navigate" -> pick(l, "Navigate", "地图导航", "ナビ", "길찾기", "Itinéraire", "Navegar", "Маршрут", "Navigation")
        "focus" -> pick(l, "Focus", "聚焦此地", "注目", "포커스", "Cibler", "Enfocar", "Выбрать", "Fokus")
        else -> actionWire.replace('_', ' ')
    }

    fun widgetTitle(widgetWire: String, l: G2CLocale): String = when (widgetWire) {
        "weather" -> pick(l, "Weather snapshot", "天气实况", "天気情報", "날씨 정보", "Météo", "Clima", "Погода", "Wetter")
        "fx" -> pick(l, "Reference exchange rate", "参考汇率", "参考為替レート", "참고 환율", "Taux de change", "Tipo de cambio", "Курс валют", "Wechselkurs")
        "route" -> pick(l, "Route estimate", "路线参考", "ルート目安", "경로 안내", "Itinéraire", "Ruta estimada", "Маршрут", "Route")
        "reminder" -> pick(l, "Trip reminder", "行程提醒", "リマインダー", "일정 알림", "Rappel", "Recordatorio", "Напоминание", "Erinnerung")
        else -> widgetWire.uppercase()
    }

    fun observedCaption(timestamp: String, l: G2CLocale): String = when (l) {
        G2CLocale.EN -> "Observed: $timestamp"
        G2CLocale.ZH -> "核对时间：$timestamp"
        G2CLocale.JA -> "確認時刻：$timestamp"
        G2CLocale.KO -> "확인 시각: $timestamp"
        G2CLocale.FR -> "Relevé : $timestamp"
        G2CLocale.ES -> "Verificado: $timestamp"
        G2CLocale.RU -> "Проверено: $timestamp"
        G2CLocale.DE -> "Stand: $timestamp"
    }

    fun brightFaceFullscreenButton(l: G2CLocale): String = pick(
        l,
        en = "Show pure Chinese card",
        zh = "全屏纯中文出示",
        ja = "中国語カード全画面表示",
        ko = "중국어 전용 카드 전체 화면",
        fr = "Afficher la carte en chinois",
        es = "Mostrar tarjeta en chino",
        ru = "Показать карточку на китайском",
        de = "Reine Chinesisch-Karte zeigen",
    )

    fun brightFacePureChineseHint(l: G2CLocale): String = pick(
        l,
        en = "Pure Simplified Chinese bright face for local staff — single polite closing, zero personal info.",
        zh = "纯简体中文高对比度出示面，仅保留单一致谢，零外文干扰与个人隐私。",
        ja = "現地の方向けの簡体字中国語専用画面です。個人情報や外国語は表示しません。",
        ko = "현지 직원·기사님용 간체 중국어 전용 화면입니다. 개인정보와 외국어는 표시되지 않습니다.",
        fr = "Écran clair en chinois simplifié uniquement — sans texte étranger ni données privées.",
        es = "Pantalla clara solo en chino simplificado — sin texto extranjero ni datos personales.",
        ru = "Чистый экран только на упрощённом китайском — без личных данных и иностранного текста.",
        de = "Reine Anzeige auf vereinfachtem Chinesisch — ohne Fremdtext und ohne persönliche Daten.",
    )

    fun emergencyTitle(l: G2CLocale): String = pick(
        l,
        en = "China Emergency Card (Offline)",
        zh = "中国离线紧急求助卡",
        ja = "中国オフライン緊急カード",
        ko = "중국 오프라인 긴급 카드",
        fr = "Carte d'urgence Chine (Hors ligne)",
        es = "Tarjeta de emergencia China (Sin conexión)",
        ru = "Экстренная карточка Китая (Офлайн)",
        de = "China-Notfallkarte (Offline)",
    )

    fun emergencyOfflineBadge(l: G2CLocale): String = pick(
        l,
        en = "Works offline · Instant access",
        zh = "断网可用 · 零等待秒开",
        ja = "オフライン対応 · 即時表示",
        ko = "오프라인 사용 가능 · 즉시 열림",
        fr = "Disponible hors ligne · Instantané",
        es = "Funciona sin conexión · Al instante",
        ru = "Работает офлайн · Мгновенно",
        de = "Offline verfügbar · Sofort bereit",
    )

    fun emergencyDisclaimer(l: G2CLocale): String = pick(
        l,
        en = "Official mainland China emergency numbers only. Does not diagnose symptoms or recommend clinics.",
        zh = "仅提供中国大陆官方紧急电话，不作医学诊断，不推荐药物或商业医院。",
        ja = "中国本土の公式緊急番号のみ掲載しています。診断や民間病院の推奨は行いません。",
        ko = "중국 본토 공식 긴급 번호만 안내하며 의학적 진단이나 민간 병원을 추천하지 않습니다.",
        fr = "Numéros officiels en Chine continentale uniquement. Aucun diagnostic ni recommandation de clinique.",
        es = "Solo números oficiales de China continental. No diagnostica ni recomienda clínicas comerciales.",
        ru = "Только официальные экстренные номера Китая. Не ставит диагнозы и не рекомендует клиники.",
        de = "Nur offizielle Notrufnummern für Festlandchina. Keine Diagnose und keine Klinikempfehlung.",
    )

    fun emergency12367NonEmergencyNote(l: G2CLocale): String = pick(
        l,
        en = "12367 handles visa & entry inquiries only — for medical or safety emergencies dial 120 or 110.",
        zh = "12367 仅受理出入境及签证政策咨询；如遇医疗急救或人身险情请直接拨打 120 或 110。",
        ja = "12367はビザ・出入国相談専用です。医療・緊急時は120または110へ通報してください。",
        ko = "12367은 비자·입출국 문의 전용입니다. 응급 의료나 위급 상황에는 120 또는 110으로 전화하세요.",
        fr = "Le 12367 traite uniquement les visas et l'entrée — pour toute urgence médicale ou policière, composez le 120 ou le 110.",
        es = "El 12367 solo atiende consultas de visado y entrada; para emergencias médicas o policiales llama al 120 o 110.",
        ru = "12367 — только вопросы виз и въезда; для медицинской помощи или полиции звоните 120 или 110.",
        de = "12367 gilt nur für Visa- und Einreisefragen — bei medizinischen Notfällen oder Gefahr 120 oder 110 wählen.",
    )

    fun allergyCrossContaminationTitle(l: G2CLocale): String = pick(
        l,
        en = "Allergy & cross-contact warning",
        zh = "过敏与交叉污染警示",
        ja = "アレルギー・交差接触の注意",
        ko = "알레르기 및 교차 오염 주의",
        fr = "Alerte allergie et contamination croisée",
        es = "Aviso de alergia y contaminación cruzada",
        ru = "Предупреждение об аллергенах и перекрёстном контакте",
        de = "Allergie- & Kreuzkontaminationshinweis",
    )

    fun allergyCrossContaminationBanner(l: G2CLocale): String = pick(
        l,
        en = "Menus may omit ingredients. Cross-contact via sauces, seasonings, stock, shared woks, or shared oil cannot be ruled out. Confirm directly with kitchen staff; this card cannot guarantee food safety.",
        zh = "菜单可能遗漏配料，无法排除酱料、调料、高汤、共用锅具或共用烹调油带来的交叉接触风险。请直接与后厨或店员确认，本提示不构成食品安全保证。",
        ja = "メニューに記載がない食材や、調味料・出汁・共用鍋や油による交差接触の可能性は排除できません。必ず店員へ直接ご確認ください。本表示は安全を保証するものではありません。",
        ko = "메뉴에 표기되지 않은 재료나 소스·육수·공용 조리기구 및 기름을 통한 교차 접촉 가능성을 배제할 수 없습니다. 반드시 직원에게 직접 확인하세요.",
        fr = "Les menus peuvent omettre des ingrédients. Une contamination croisée (sauces, bouillons, ustensiles ou huiles partagés) reste possible. Vérifiez directement auprès du personnel.",
        es = "Los menús pueden omitir ingredientes. No se descarta la contaminación cruzada por salsas, caldos, sartenes o aceite compartido. Confirma directamente con el personal.",
        ru = "В меню могут быть указаны не все ингредиенты. Не исключён перекрёстный контакт через соусы, бульоны, общую посуду или масло. Уточняйте напрямую у персонала.",
        de = "Speisekarten können Zutaten auslassen. Kreuzkontamination über Soßen, Brühen, geteilte Pfannen oder Öle ist nicht ausgeschlossen. Bitte direkt beim Personal nachfragen.",
    )

    fun nonClinicalDisclaimerTitle(l: G2CLocale): String = pick(
        l,
        en = "Non-clinical information notice",
        zh = "非临床医疗免责声明",
        ja = "非医療・免責事項",
        ko = "비의료 안내 및 면책 고지",
        fr = "Avis non médical",
        es = "Aviso no clínico",
        ru = "Не является медицинской консультацией",
        de = "Kein medizinischer Rat",
    )

    fun nonClinicalDisclaimerBanner(l: G2CLocale): String = pick(
        l,
        en = "For travel communication and reference only — not medical advice or diagnosis, and does not recommend drugs or commercial clinics. For severe reactions or emergencies, call 120 immediately.",
        zh = "仅作旅行沟通与信息参考，不构成医疗建议或临床诊断，不推荐药物或商业诊所。如遇严重过敏或急症请立即拨打 120。",
        ja = "旅行中の意思疎通と参考情報のみを目的としており、医療診断や薬剤・民間医院の推奨は行いません。緊急時は直ちに120へ通報してください。",
        ko = "여행 중 의사소통 및 참고용이며 의학적 진단이나 약물·민간 병원 추천이 아닙니다. 심한 알레르기나 응급 상황 시 즉시 120에 연락하세요.",
        fr = "Uniquement à titre d'aide à la communication — ne constitue ni un diagnostic ni une recommandation de médicaments ou cliniques. En cas d'urgence grave, appelez le 120.",
        es = "Solo para comunicación y referencia de viaje; no constituye diagnóstico médico ni recomienda fármacos o clínicas. Ante una emergencia grave, llama de inmediato al 120.",
        ru = "Только для общения в поездке — не является диагнозом и не рекомендует лекарства или клиники. При тяжёлом состоянии немедленно звоните 120.",
        de = "Nur als Kommunikationshilfe auf Reisen — keine medizinische Diagnose und keine Empfehlung von Medikamenten oder Kliniken. Bei akuten Notfällen sofort 120 rufen.",
    )

    fun tripPassTitle(l: G2CLocale): String = pick(
        l,
        en = "Trip Pass & Membership",
        zh = "Trip Pass 权益说明",
        ja = "Trip Pass・会員特典",
        ko = "Trip Pass 및 멤버십 안내",
        fr = "Trip Pass et avantages",
        es = "Trip Pass y membresía",
        ru = "Trip Pass и права доступа",
        de = "Trip Pass & Mitgliedschaft",
    )

    fun tripPassSyncOnlyBadge(l: G2CLocale): String = pick(
        l,
        en = "Cross-device sync · No in-app digital checkout in Android MVP",
        zh = "跨端权益同步 · Android MVP 暂不提供站内数字付费",
        ja = "アカウント同期対応 · Android MVPではアプリ内課金なし",
        ko = "계정 혜택 동기화 · Android MVP 앱 내 디지털 결제 미제공",
        fr = "Synchronisation du compte · Aucun achat numérique intégré en MVP Android",
        es = "Sincronización de cuenta · Sin compra digital en la app en MVP Android",
        ru = "Синхронизация аккаунта · Без цифровых покупок в Android MVP",
        de = "Konto-Synchronisierung · Kein In-App-Digitalkauf im Android-MVP",
    )

    fun tripPassPolicyNotice(l: G2CLocale): String = pick(
        l,
        en = "Free access permanently includes emergency 110/120/12367 cards, offline roadbooks, and official zero-commission booking rules. High-limit (fair use) Trip Pass entitlements sync with your account; no external digital web checkout is used inside Android.",
        zh = "免费版永久包含 110/120/12367 急救卡、离线路书与 10 大官方零返佣预约规则；已购 Trip Pass 的高额度（合理使用）权益随账号跨端同步，Android 端严格遵守 Google Play 政策，不提供外部网页数字结账。",
        ja = "無料版には緊急カード（110/120/12367）、オフライン旅のしおり、公式手数料なし予約案内が恒久含まれます。Trip Passの高上限（適正利用）特典はアカウント連携で同期されます。",
        ko = "무료 버전에는 긴급 카드(110/120/12367), 오프라인 로드북, 공식 무수수료 예약 안내가 영구 포함됩니다. Trip Pass 높은 한도(공정 이용) 혜택은 계정으로 동기화됩니다.",
        fr = "L'accès gratuit inclut en permanence les cartes d'urgence 110/120/12367, le carnet hors ligne et les règles officielles sans commission. Les droits Trip Pass (usage équitable) se synchronisent via votre compte.",
        es = "El acceso gratuito incluye siempre tarjetas de emergencia 110/120/12367, guía sin conexión y reglas oficiales sin comisión. Los derechos Trip Pass (uso razonable) se sincronizan con tu cuenta.",
        ru = "Бесплатный доступ всегда включает экстренную карточку 110/120/12367, офлайн-путеводитель и официальные правила без комиссии. Права Trip Pass (разумное использование) синхронизируются с аккаунтом.",
        de = "Die kostenlose Version enthält dauerhaft Notfallkarten (110/120/12367), Offline-Roadbooks und offizielle provisionsfreie Regeln. Trip-Pass-Rechte (Fair Use) werden über Ihr Konto synchronisiert.",
    )

    fun esimRealWorldExemptionNote(l: G2CLocale): String = pick(
        l,
        en = "Travel SIM/eSIM connectivity is a real-world telecom service, separate from digital Trip Pass membership. Compatibility checks and airport physical SIM guides are free offline.",
        zh = "旅行 eSIM / 实体卡属于现实世界通信服务，与数字 Trip Pass 权益严格隔离；本机兼容自检与机场实体卡指引永久免费离线可用。",
        ja = "旅行用eSIM・物理SIMは実世界の通信サービスであり、デジタルTrip Passとは分離されています。互換チェックと空港SIM案内は無料・オフラインで利用可能です。",
        ko = "여행용 eSIM·물리 SIM은 실물 통신 서비스로 디지털 Trip Pass와 분리됩니다. 호환성 자가 점검과 공항 유심 안내는 무료 오프라인으로 제공됩니다.",
        fr = "La connectivité eSIM/SIM est un service télécom réel, distinct du Trip Pass numérique. Le contrôle de compatibilité et le guide SIM aéroport sont gratuits hors ligne.",
        es = "La conectividad eSIM/SIM es un servicio real de telecomunicaciones, separado del Trip Pass digital. La verificación de compatibilidad y la guía de SIM en aeropuerto son gratuitas sin conexión.",
        ru = "eSIM и физические SIM — это реальные телеком-услуги, отделённые от цифрового Trip Pass. Проверка совместимости и гид по SIM в аэропортах доступны бесплатно офлайн.",
        de = "Reise-eSIM/SIM ist ein realer Mobilfunkdienst, getrennt vom digitalen Trip Pass. Kompatibilitätsprüfung und Flughafen-SIM-Leitfaden sind kostenlos offline verfügbar.",
    )

    fun okButton(l: G2CLocale): String = pick(
        l, en = "OK", zh = "确定", ja = "OK", ko = "확인",
        fr = "OK", es = "Aceptar", ru = "ОК", de = "OK",
    )

    fun closeButton(l: G2CLocale): String = pick(
        l, en = "Close", zh = "关闭", ja = "閉じる", ko = "닫기",
        fr = "Fermer", es = "Cerrar", ru = "Закрыть", de = "Schließen",
    )

    fun brightFaceNonChineseNotice(l: G2CLocale): String = pick(
        l,
        en = "Pure Simplified Chinese destination text is required for the full-screen BrightFace card.",
        zh = "全屏纯中文出示卡仅支持纯简体中文地名与地址，请先确认中文名称后再出示。",
        ja = "全画面中国語カードには簡体字中国語の目的地名が必要です。",
        ko = "전체 화면 중국어 카드는 간체 중국어 목적지명만 지원합니다.",
        fr = "La carte plein écran nécessite un nom de lieu en chinois simplifié uniquement.",
        es = "La tarjeta a pantalla completa requiere un nombre de destino solo en chino simplificado.",
        ru = "Для полноэкранной карточки требуется название места только на упрощённом китайском.",
        de = "Für die Vollbild-Zeigekarte ist ein Zielname ausschließlich auf vereinfachtem Chinesisch erforderlich.",
    )

    fun focusModeLabel(modeWire: String, l: G2CLocale): String = when (modeWire) {
        "preview" -> pick(l, "Preview", "预览", "プレビュー", "미리보기", "Aperçu", "Vista previa", "Предпросмотр", "Vorschau")
        "append" -> pick(l, "Add to trip", "追加行程", "旅程に追加", "일정에 추가", "Ajouter au voyage", "Añadir al viaje", "Добавить в поездку", "Zur Reise hinzufügen")
        "replace" -> pick(l, "Replace plan", "替换行程", "旅程を置換", "일정 교체", "Remplacer le plan", "Reemplazar plan", "Заменить план", "Plan ersetzen")
        "inspect" -> pick(l, "Inspect place", "查看地点", "場所を確認", "장소 살펴보기", "Examiner le lieu", "Revisar lugar", "Обзор места", "Ort prüfen")
        "compare" -> pick(l, "Compare", "对比方案", "比較", "비교", "Comparer", "Comparar", "Сравнение", "Vergleichen")
        "edit" -> pick(l, "Edit trip", "修改行程", "旅程を編集", "일정 편집", "Modifier le voyage", "Editar viaje", "Изменить поездку", "Reise bearbeiten")
        "clarify" -> pick(l, "Clarify", "进一步确认", "確認", "확인", "Préciser", "Aclarar", "Уточнение", "Klären")
        "help" -> pick(l, "Local help", "当地求助", "現地サポート", "현지 도움", "Aide locale", "Ayuda local", "Местная помощь", "Hilfe vor Ort")
        else -> focusNeutral(l)
    }

    fun preferenceCategoryLabel(catWire: String, l: G2CLocale): String = when (catWire) {
        "pace" -> pick(l, "Travel pace", "旅行节奏", "旅のペース", "여행 속도", "Rythme de voyage", "Ritmo de viaje", "Темп поездки", "Reisetempo")
        "diningStyle" -> pick(l, "Dining style", "餐饮偏好", "食事スタイル", "식사 스타일", "Style culinaire", "Estilo gastronómico", "Предпочтения в еде", "Essgewohnheiten")
        "mobilitySupport" -> pick(l, "Mobility comfort", "无障碍出行", "移動サポート", "이동 편의", "Accessibilité", "Accesibilidad", "Доступность", "Barrierefreiheit")
        "allergenCheckNeeded" -> pick(l, "Allergen check", "过敏原核对", "アレルゲン確認", "알레르겐 확인", "Contrôle allergènes", "Control de alérgenos", "Проверка аллергенов", "Allergenprüfung")
        "familyFriendly" -> pick(l, "Family-friendly", "亲子友好", "家族向け", "가족 친화", "Adapté aux familles", "Para familias", "Для всей семьи", "Familienfreundlich")
        "budgetTier" -> pick(l, "Budget level", "预算档位", "予算帯", "예산 수준", "Niveau de budget", "Nivel de presupuesto", "Уровень бюджета", "Budgetstufe")
        else -> pick(l, "Saved preference", "已存偏好", "保存済み設定", "저장된 선호", "Préférence enregistrée", "Preferencia guardada", "Сохранённое предпочтение", "Gespeicherte Präferenz")
    }

    fun commerceCategoryLabel(catWire: String, l: G2CLocale): String = when (catWire) {
        "hotel" -> pick(l, "Hotel", "酒店住宿", "ホテル", "호텔", "Hôtel", "Hotel", "Отель", "Hotel")
        "flight" -> pick(l, "Flight", "机票航班", "航空券", "항공편", "Vol", "Vuelo", "Авиабилет", "Flug")
        "pickup" -> pick(l, "Airport transfer", "接送机", "空港送迎", "공항 픽업", "Transfert aéroport", "Traslado al aeropuerto", "Трансфер", "Flughafentransfer")
        "connectivity" -> pick(l, "Connectivity", "上网通信", "通信・SIM", "통신·eSIM", "Connexion", "Conectividad", "Связь", "Mobilfunk")
        "local_service" -> pick(l, "Local service", "当地服务", "現地サービス", "현지 서비스", "Service local", "Servicio local", "Местный сервис", "Service vor Ort")
        else -> partnerDisclosureBadge(l)
    }

    fun merchantOfRecordCaption(mor: String, suitabilityWire: String, l: G2CLocale): String {
        val status = when (suitabilityWire) {
            "verified" -> pick(l, "Verified", "已核对", "確認済み", "검증됨", "Vérifié", "Verificado", "Проверено", "Geprüft")
            else -> pick(l, "Unverified", "待核实", "未確認", "미확인", "À vérifier", "Sin verificar", "Не проверено", "Ungeprüft")
        }
        val providerLabel = pick(
            l,
            en = "Merchant",
            zh = "收款与履约方",
            ja = "販売・決済事業者",
            ko = "결제·제공사",
            fr = "Marchand",
            es = "Comercio responsable",
            ru = "Поставщик расчётов",
            de = "Vertragspartner",
        )
        return "$providerLabel: $mor · $status"
    }

    fun toolLabel(toolWire: String, l: G2CLocale): String = when (toolWire) {
        "show-cards" -> pick(l, "Show cards", "出示卡", "提示カード", "제시 카드", "Cartes à montrer", "Tarjetas para mostrar", "Карточки показа", "Zeigekarten")
        "translation" -> pick(l, "Translation", "翻译", "翻訳", "번역", "Traduction", "Traducción", "Перевод", "Übersetzung")
        "face-to-face" -> pick(l, "Face-to-face", "面对面沟通", "対面会話", "대면 소통", "Face à face", "Cara a cara", "Лицом к лицу", "Direktgespräch")
        "taxi" -> pick(l, "Taxi", "打车", "タクシー", "택시", "Taxi", "Taxi", "Такси", "Taxi")
        "metro-guide" -> pick(l, "Metro guide", "地铁指南", "地下鉄ガイド", "지하철 안내", "Guide du métro", "Guía de metro", "Схема метро", "U-Bahn-Guide")
        "transport" -> pick(l, "Trains & flights", "火车与航班", "鉄道・航空", "기차·항공", "Trains et vols", "Trenes y vuelos", "Поезда и рейсы", "Züge & Flüge")
        "hotels" -> pick(l, "Hotels", "酒店", "ホテル", "호텔", "Hôtels", "Hoteles", "Отели", "Hotels")
        "eat-play" -> pick(l, "Eat & explore", "吃喝玩乐", "グルメ・観光", "맛집·명소", "Sorties et repas", "Comer y explorar", "Еда и досуг", "Essen & Entdecken")
        "convenience" -> pick(l, "Essentials", "便民设施", "周辺施設", "편의시설", "Services pratiques", "Servicios útiles", "Удобства рядом", "Alltagshelfer")
        "money" -> pick(l, "Money", "支付与现金", "決済・お金", "결제·환전", "Paiement", "Dinero y pagos", "Оплата", "Bezahlen")
        "nearby" -> pick(l, "Nearby", "附近", "周辺", "주변", "À proximité", "Cerca", "Рядом", "In der Nähe")
        "attraction-booking" -> pick(l, "Official tickets", "官方预约", "公式予約", "공식 예약", "Billets officiels", "Entradas oficiales", "Официальные билеты", "Offizielle Tickets")
        "menu-order" -> pick(l, "Menu helper", "点菜助手", "メニュー補助", "메뉴 도우미", "Aide au menu", "Ayuda de menú", "Помощь с меню", "Speisekarten-Hilfe")
        "payment-guide" -> pick(l, "Payment guide", "支付指南", "決済ガイド", "결제 가이드", "Guide paiement", "Guía de pago", "Гид по оплате", "Zahlungs-Guide")
        "currency" -> pick(l, "Currency", "汇率换算", "為替換算", "환율 계산", "Devises", "Divisas", "Валюта", "Währung")
        "return-hotel" -> pick(l, "Return to hotel", "返回酒店", "ホテルへ戻る", "호텔로 돌아가기", "Retour à l'hôtel", "Volver al hotel", "Вернуться в отель", "Zurück zum Hotel")
        "arrival" -> pick(l, "Arrival checklist", "抵达清单", "到着チェック", "도착 체크리스트", "Liste d'arrivée", "Lista de llegada", "Чек-лист прибытия", "Ankunfts-Checkliste")
        "reminders" -> pick(l, "Reminders", "行程提醒", "リマインダー", "알림", "Rappels", "Recordatorios", "Напоминания", "Erinnerungen")
        "roadbook" -> pick(l, "Roadbook", "离线路书", "旅のしおり", "로드북", "Carnet de route", "Guía de viaje", "Путеводитель", "Roadbook")
        "local-support" -> pick(l, "Local help", "当地求助", "現地サポート", "현지 지원", "Aide locale", "Ayuda local", "Помощь на месте", "Hilfe vor Ort")
        "scan" -> pick(l, "Scan", "扫一扫", "スキャン", "스캔", "Scanner", "Escanear", "Сканер", "Scannen")
        "picks" -> pick(l, "Picks", "精选地点", "おすすめ", "추천 장소", "Sélection", "Recomendados", "Подборка", "Empfehlungen")
        else -> tabToolkit(l)
    }

    fun blocks1ActionLabel(actionWire: String, l: G2CLocale): String = when (actionWire) {
        "preview_itinerary" -> pick(l, "Preview itinerary", "预览行程", "旅程をプレビュー", "일정 미리보기", "Aperçu de l'itinéraire", "Ver itinerario", "Обзор маршрута", "Reiseplan ansehen")
        "compare_alternative" -> pick(l, "Compare alternative", "对比备选", "代替案を比較", "대안 비교", "Comparer l'alternative", "Comparar alternativa", "Сравнить вариант", "Alternative vergleichen")
        "save_to_cards" -> pick(l, "Save to My Cards", "保存到我的卡包", "マイカードに保存", "내 카드에 저장", "Enregistrer dans Mes cartes", "Guardar en Mis tarjetas", "Сохранить в карточки", "In Meine Karten speichern")
        "open_place" -> pick(l, "View place", "查看地点", "場所を見る", "장소 보기", "Voir le lieu", "Ver lugar", "Открыть место", "Ort ansehen")
        "get_a_ride" -> pick(l, "Get a ride", "去打车", "配車・タクシー", "택시 부르기", "Prendre un taxi", "Pedir un taxi", "Вызвать такси", "Fahrt planen")
        "face_to_face" -> pick(l, "Face-to-face", "面对面沟通", "対面会話", "대면 소통", "Face à face", "Cara a cara", "Лицом к лицу", "Direktgespräch")
        "play_audio" -> pick(l, "Play Chinese audio", "朗读中文", "中国語を再生", "중국어 음성 재생", "Lire l'audio chinois", "Reproducir audio", "Озвучить по-китайски", "Chinesisch vorlesen")
        "compare_prices" -> pick(l, "Compare prices", "核对参考价", "価格を比較", "가격 비교", "Comparer les prix", "Comparar precios", "Сравнить цены", "Preise vergleichen")
        "ask_seller" -> pick(l, "Ask seller", "向店员询问", "店員に尋ねる", "직원에게 묻기", "Demander au vendeur", "Preguntar al vendedor", "Спросить продавца", "Verkäufer fragen")
        "see_similar" -> pick(l, "See similar", "看同类参考", "類似品を見る", "유사 항목 보기", "Voir similaires", "Ver similares", "Похожие варианты", "Ähnliche ansehen")
        "copy_chinese_name" -> pick(l, "Copy Chinese name", "复制中文名", "中国語名をコピー", "중국어 이름 복사", "Copier le nom chinois", "Copiar nombre en chino", "Копировать название", "Chinesischen Namen kopieren")
        "scan_tag" -> pick(l, "Scan label", "扫商品标签", "タグをスキャン", "라벨 스캔", "Scanner l'étiquette", "Escanear etiqueta", "Сканировать этикетку", "Etikett scannen")
        "confirm_change" -> pick(l, "Confirm change", "确认修改", "変更を確定", "변경 확정", "Confirmer", "Confirmar cambio", "Подтвердить", "Änderung bestätigen")
        "discard_change" -> pick(l, "Discard", "放弃改动", "破棄", "취소", "Ignorer", "Descartar", "Отменить", "Verwerfen")
        "undo" -> pick(l, "Undo", "撤销", "元に戻す", "실행 취소", "Annuler", "Deshacer", "Отменить", "Rückgängig")
        "dismiss" -> pick(l, "Dismiss", "知道了", "閉じる", "닫기", "Fermer", "Cerrar", "Скрыть", "Schließen")
        else -> okButton(l)
    }

    fun specCheckKeyLabel(keyWire: String, l: G2CLocale): String = when (keyWire) {
        "brand" -> pick(l, "Brand", "品牌", "ブランド", "브랜드", "Marque", "Marca", "Бренд", "Marke")
        "model" -> pick(l, "Model", "型号", "型番", "모델", "Modèle", "Modelo", "Модель", "Modell")
        "variant" -> pick(l, "Variant", "规格", "仕様", "옵션", "Variante", "Variante", "Вариант", "Variante")
        "qty" -> pick(l, "Quantity", "数量", "数量", "수량", "Quantité", "Cantidad", "Количество", "Menge")
        "warranty" -> pick(l, "Warranty", "保修", "保証", "보증", "Garantie", "Garantía", "Гарантия", "Garantie")
        else -> keyWire
    }

    fun specCheckStatusLabel(statusWire: String, l: G2CLocale): String = when (statusWire) {
        "match" -> pick(l, "Match", "一致", "一致", "일치", "Conforme", "Coincide", "Совпадает", "Übereinstimmend")
        "mismatch" -> pick(l, "Mismatch", "有差异", "相違あり", "불일치", "Différent", "No coincide", "Отличается", "Abweichend")
        else -> pick(l, "Unknown", "待确认", "未確認", "미확인", "À vérifier", "Sin confirmar", "Неизвестно", "Unbekannt")
    }

    fun tripDiffOpLabel(opWire: String, l: G2CLocale): String = when (opWire) {
        "add" -> pick(l, "Add", "新增", "追加", "추가", "Ajouter", "Añadir", "Добавить", "Hinzufügen")
        "remove" -> pick(l, "Remove", "移除", "削除", "제거", "Retirer", "Eliminar", "Удалить", "Entfernen")
        "move" -> pick(l, "Move", "调整顺序", "移動", "이동", "Déplacer", "Mover", "Перенести", "Verschieben")
        "replace" -> pick(l, "Replace", "替换", "置換", "교체", "Remplacer", "Reemplazar", "Заменить", "Ersetzen")
        else -> opWire
    }

    fun supportShowLocal(l: G2CLocale): String = pick(
        l,
        en = "Show a local (Pure Chinese card)",
        zh = "给当地人看（纯中文全屏卡）",
        ja = "現地の方に見せる（中国語専用カード）",
        ko = "현지인에게 보여주기 (중국어 전용 카드)",
        fr = "Montrer à un habitant (Carte en chinois)",
        es = "Mostrar a un local (Tarjeta en chino)",
        ru = "Показать местным (Карточка на китайском)",
        de = "Einheimischen zeigen (Reine Chinesisch-Karte)",
    )

    fun supportEmbassies(l: G2CLocale): String = pick(
        l, en = "Embassies", zh = "驻华大使馆", ja = "駐中国大使館", ko = "주중 대사관",
        fr = "Ambassades", es = "Embajadas", ru = "Посольства", de = "Botschaften",
    )

    fun supportConsulates(l: G2CLocale): String = pick(
        l, en = "Consulates General", zh = "总领馆", ja = "総領事館", ko = "총영사관",
        fr = "Consulats généraux", es = "Consulados generales", ru = "Генеральные консульства", de = "Generalkonsulate",
    )

    fun supportAdditionalLinesTitle(l: G2CLocale): String = pick(
        l,
        en = "Additional public lines",
        zh = "其他公共服务热线",
        ja = "その他の公共相談窓口",
        ko = "기타 공공 상담 번호",
        fr = "Autres lignes publiques",
        es = "Otras líneas públicas",
        ru = "Другие общественные линии",
        de = "Weitere öffentliche Hotlines",
    )

    fun supportCityServicesLine(l: G2CLocale): String = pick(
        l,
        en = "City services / Tourism complaints",
        zh = "政务服务 / 旅游投诉",
        ja = "市政窓口・観光相談",
        ko = "시정 서비스 · 관광 민원",
        fr = "Services municipaux / Tourisme",
        es = "Servicios locales / Quejas turísticas",
        ru = "Городские службы / Жалобы туристов",
        de = "Bürgerservice / Tourismusbeschwerden",
    )

    fun supportConsumerComplaintsLine(l: G2CLocale): String = pick(
        l,
        en = "Consumer complaints",
        zh = "消费者投诉",
        ja = "消費者相談",
        ko = "소비자 민원",
        fr = "Plaintes consommateurs",
        es = "Quejas de consumidores",
        ru = "Защита прав потребителей",
        de = "Verbraucherbeschwerden",
    )

    fun supportBackAll(l: G2CLocale): String = pick(
        l,
        en = "← All support",
        zh = "← 全部求助方式",
        ja = "← サポート一覧へ",
        ko = "← 전체 지원 보기",
        fr = "← Toute l'aide",
        es = "← Toda la ayuda",
        ru = "← Вся помощь",
        de = "← Alle Hilfen",
    )

    fun supportSearchPlaceholder(l: G2CLocale): String = pick(
        l,
        en = "Search by name or city",
        zh = "按名称或城市查找",
        ja = "名称または都市名で検索",
        ko = "이름 또는 도시로 검색",
        fr = "Rechercher par nom ou ville",
        es = "Buscar por nombre o ciudad",
        ru = "Поиск по названию или городу",
        de = "Nach Name oder Stadt suchen",
    )

    fun supportDirectoryError(l: G2CLocale): String = pick(
        l,
        en = "Couldn’t read the bundled directory.",
        zh = "无法读取随包目录。",
        ja = "収録ディレクトリを読み込めませんでした。",
        ko = "내장 디렉터리를 읽을 수 없습니다.",
        fr = "Impossible de lire l'annuaire intégré.",
        es = "No se pudo leer el directorio integrado.",
        ru = "Не удалось прочитать встроенный справочник.",
        de = "Integriertes Verzeichnis konnte nicht gelesen werden.",
    )

    fun supportNoMatches(l: G2CLocale): String = pick(
        l,
        en = "No matches",
        zh = "未找到结果",
        ja = "該当なし",
        ko = "일치하는 결과 없음",
        fr = "Aucun résultat",
        es = "Sin coincidencias",
        ru = "Ничего не найдено",
        de = "Keine Treffer",
    )

    fun supportOpenDialer(l: G2CLocale): String = pick(
        l,
        en = "Open dialer",
        zh = "打开拨号盘",
        ja = "電話アプリを開く",
        ko = "전화 앱 열기",
        fr = "Ouvrir le téléphone",
        es = "Abrir marcador",
        ru = "Открыть набор номера",
        de = "Telefon öffnen",
    )

    fun supportNoDialer(l: G2CLocale): String = pick(
        l,
        en = "No dialer is available on this device.",
        zh = "这台设备没有可用的拨号盘。",
        ja = "この端末では通話アプリを利用できません。",
        ko = "이 기기에서는 전화 앱을 사용할 수 없습니다.",
        fr = "Aucun composeur téléphonique n'est disponible sur cet appareil.",
        es = "No hay marcador telefónico disponible en este dispositivo.",
        ru = "На этом устройстве недоступно приложение для звонков.",
        de = "Auf diesem Gerät ist keine Telefon-App verfügbar.",
    )

    // --- Phase 2: Global 8-language Chrome, Settings, Privacy/Deletion, eSIM, Me & Lio copy ---

    fun settingsTitle(l: G2CLocale): String = pick(
        l, en = "Settings", zh = "设置", ja = "設定", ko = "설정",
        fr = "Paramètres", es = "Ajustes", ru = "Настройки", de = "Einstellungen",
    )

    fun backButton(l: G2CLocale): String = pick(
        l, en = "Back", zh = "返回", ja = "戻る", ko = "뒤로",
        fr = "Retour", es = "Atrás", ru = "Назад", de = "Zurück",
    )

    fun localSupportTitle(l: G2CLocale): String = pick(
        l, en = "Local support", zh = "本地协助", ja = "現地サポート", ko = "현지 지원",
        fr = "Aide locale", es = "Ayuda local", ru = "Местная помощь", de = "Hilfe vor Ort",
    )

    fun accountTitle(l: G2CLocale): String = pick(
        l, en = "Account", zh = "账号", ja = "アカウント", ko = "계정",
        fr = "Compte", es = "Cuenta", ru = "Аккаунт", de = "Konto",
    )

    fun switchScenesTitle(l: G2CLocale): String = pick(
        l, en = "Switch scenes", zh = "切换情境", ja = "シーン切替", ko = "시나리오 전환",
        fr = "Changer de scène", es = "Cambiar escena", ru = "Сменить сценарий", de = "Szene wechseln",
    )

    fun skipButton(l: G2CLocale): String = pick(
        l, en = "Skip", zh = "跳过", ja = "スキップ", ko = "건너뛰기",
        fr = "Passer", es = "Omitir", ru = "Пропустить", de = "Überspringen",
    )

    fun doneButton(l: G2CLocale): String = pick(
        l, en = "Done", zh = "完成", ja = "完了", ko = "완료",
        fr = "Terminé", es = "Listo", ru = "Готово", de = "Fertig",
    )

    fun cancelButton(l: G2CLocale): String = pick(
        l, en = "Cancel", zh = "取消", ja = "キャンセル", ko = "취소",
        fr = "Annuler", es = "Cancelar", ru = "Отмена", de = "Abbrechen",
    )

    fun retryButton(l: G2CLocale): String = pick(
        l, en = "Retry", zh = "重试", ja = "再試行", ko = "다시 시도",
        fr = "Réessayer", es = "Reintentar", ru = "Повторить", de = "Erneut versuchen",
    )

    fun refreshButton(l: G2CLocale): String = pick(
        l, en = "Refresh", zh = "刷新", ja = "更新", ko = "새로고침",
        fr = "Actualiser", es = "Actualizar", ru = "Обновить", de = "Aktualisieren",
    )

    fun selectLanguageTitle(l: G2CLocale): String = pick(
        l,
        en = "Select language (8 languages)",
        zh = "选择语言（8 语）",
        ja = "言語を選択（8言語）",
        ko = "언어 선택 (8개 언어)",
        fr = "Choisir la langue (8 langues)",
        es = "Seleccionar idioma (8 idiomas)",
        ru = "Выберите язык (8 языков)",
        de = "Sprache wählen (8 Sprachen)",
    )

    fun settingsLanguageLabel(l: G2CLocale): String = pick(
        l, en = "Language", zh = "语言", ja = "言語", ko = "언어",
        fr = "Langue", es = "Idioma", ru = "Язык", de = "Sprache",
    )

    fun settingsMyProfile(l: G2CLocale): String = pick(
        l, en = "My profile", zh = "我的资料", ja = "プロフィール", ko = "내 프로필",
        fr = "Mon profil", es = "Mi perfil", ru = "Мой профиль", de = "Mein Profil",
    )

    fun settingsManageAccount(l: G2CLocale): String = pick(
        l, en = "Manage account", zh = "管理账号", ja = "アカウント管理", ko = "계정 관리",
        fr = "Gérer le compte", es = "Gestionar cuenta", ru = "Управление аккаунтом", de = "Konto verwalten",
    )

    fun settingsSwitchDemoAccount(l: G2CLocale): String = pick(
        l, en = "Switch demo account or trip", zh = "切换演示账号与行程", ja = "デモアカウント・旅程の切替", ko = "데모 계정·여행 전환",
        fr = "Changer de compte démo", es = "Cambiar cuenta demo", ru = "Сменить демо-аккаунт", de = "Demo-Konto wechseln",
    )

    fun settingsDeleteAccountEntry(l: G2CLocale): String = pick(
        l, en = "Delete account & data", zh = "注销账号与删除数据", ja = "アカウントとデータの削除", ko = "계정 및 데이터 삭제",
        fr = "Supprimer le compte et les données", es = "Eliminar cuenta y datos", ru = "Удалить аккаунт и данные", de = "Konto & Daten löschen",
    )

    fun settingsAppearanceLabel(l: G2CLocale): String = pick(
        l, en = "Appearance", zh = "外观", ja = "外観", ko = "화면 테마",
        fr = "Apparence", es = "Apariencia", ru = "Оформление", de = "Erscheinungsbild",
    )

    fun appearanceSystem(l: G2CLocale): String = pick(
        l, en = "System", zh = "系统", ja = "システム", ko = "시스템",
        fr = "Système", es = "Sistema", ru = "Система", de = "System",
    )

    fun appearanceLight(l: G2CLocale): String = pick(
        l, en = "Light", zh = "浅色", ja = "ライト", ko = "라이트",
        fr = "Clair", es = "Claro", ru = "Светлая", de = "Hell",
    )

    fun appearanceDark(l: G2CLocale): String = pick(
        l, en = "Dark", zh = "深色", ja = "ダーク", ko = "다크",
        fr = "Sombre", es = "Oscuro", ru = "Тёмная", de = "Dunkel",
    )

    fun settingsPrivacyPermissions(l: G2CLocale): String = pick(
        l, en = "Privacy and permissions", zh = "隐私与授权", ja = "プライバシーと権限", ko = "개인정보 및 권한",
        fr = "Confidentialité et autorisations", es = "Privacidad y permisos", ru = "Конфиденциальность и разрешения", de = "Datenschutz & Berechtigungen",
    )

    fun settingsAiProcessing(l: G2CLocale): String = pick(
        l, en = "AI processing", zh = "AI 处理", ja = "AI 処理", ko = "AI 처리",
        fr = "Traitement IA", es = "Procesamiento IA", ru = "Обработка ИИ", de = "KI-Verarbeitung",
    )

    fun settingsSampleReplies(l: G2CLocale): String = pick(
        l, en = "Sample replies", zh = "模拟问答", ja = "サンプル応答", ko = "샘플 답변",
        fr = "Réponses d'exemple", es = "Respuestas de ejemplo", ru = "Примеры ответов", de = "Beispielantworten",
    )

    fun settingsTurnOn(l: G2CLocale): String = pick(
        l, en = "Turn on", zh = "开启", ja = "オンにする", ko = "켜기",
        fr = "Activer", es = "Activar", ru = "Включить", de = "Aktivieren",
    )

    fun settingsTurnOff(l: G2CLocale): String = pick(
        l, en = "Turn off", zh = "关闭", ja = "オフにする", ko = "끄기",
        fr = "Désactiver", es = "Desactivar", ru = "Выключить", de = "Deaktivieren",
    )

    fun settingsSaveError(l: G2CLocale): String = pick(
        l,
        en = "Couldn’t save this choice. Try again.",
        zh = "本机未能保存选择，请重试。",
        ja = "設定を保存できませんでした。もう一度お試しください。",
        ko = "선택을 저장하지 못했습니다. 다시 시도해 주세요.",
        fr = "Impossible d'enregistrer ce choix. Réessayez.",
        es = "No se pudo guardar esta opción. Inténtalo de nuevo.",
        ru = "Не удалось сохранить выбор. Попробуйте ещё раз.",
        de = "Auswahl konnte nicht gespeichert werden. Bitte erneut versuchen.",
    )

    fun settingsMyWishlist(l: G2CLocale): String = pick(
        l, en = "My wishlist", zh = "我的想去清单", ja = "行きたいリスト", ko = "위시리스트",
        fr = "Mes envies", es = "Mi lista de deseos", ru = "Список желаний", de = "Meine Wunschliste",
    )

    fun settingsOfflineRoadbook(l: G2CLocale): String = pick(
        l, en = "Offline roadbook", zh = "离线路书", ja = "オフライン旅のしおり", ko = "오프라인 로드북",
        fr = "Carnet hors ligne", es = "Guía sin conexión", ru = "Офлайн-путеводитель", de = "Offline-Roadbook",
    )

    fun settingsTripReminders(l: G2CLocale): String = pick(
        l, en = "Trip reminders", zh = "行程提醒", ja = "旅程リマインダー", ko = "여행 알림",
        fr = "Rappels de voyage", es = "Recordatorios de viaje", ru = "Напоминания о поездке", de = "Reise-Erinnerungen",
    )

    fun settingsAbout(l: G2CLocale): String = pick(
        l, en = "About Go2China", zh = "关于 Go2China", ja = "Go2China について", ko = "Go2China 정보",
        fr = "À propos de Go2China", es = "Acerca de Go2China", ru = "О Go2China", de = "Über Go2China",
    )

    fun accountDeletionSummary(l: G2CLocale): String = pick(
        l,
        en = "Withdraw consent in Me → Privacy & memory, or initiate irreversible account & data deletion (CLEANUP-API@1) via go2china.space/account-deletion. Signing out also wipes local encrypted credentials and offline artifacts for this account.",
        zh = "你可以在「我的 → 隐私与记忆」撤回授权，或通过官方页面 go2china.space/account-deletion 发起不可逆的账号与关联数据清除（CLEANUP-API@1）。在本机退出登录也会立即清理当前账号的加密凭据与离线副本。",
        ja = "「マイページ → プライバシーと記憶」で同意を撤回するか、公式ページ go2china.space/account-deletion からアカウントとデータの完全削除（CLEANUP-API@1）を申請できます。サインアウト時も本端末の暗号化資格情報とオフラインデータを消去します。",
        ko = "「내 정보 → 개인정보 및 기억」에서 동의를 철회하거나 공식 페이지 go2china.space/account-deletion에서 영구 계정 및 데이터 삭제(CLEANUP-API@1)를 요청할 수 있습니다. 로그아웃 시 이 기기의 암호화 자격 증명과 오프라인 데이터도 즉시 삭제됩니다.",
        fr = "Retirez votre consentement dans Moi → Confidentialité et mémoire, ou lancez la suppression irréversible du compte et des données (CLEANUP-API@1) via go2china.space/account-deletion. La déconnexion efface aussi les identifiants chiffrés locaux.",
        es = "Retira el consentimiento en Yo → Privacidad y memoria, o solicita la eliminación irreversible de cuenta y datos (CLEANUP-API@1) en go2china.space/account-deletion. Cerrar sesión también borra las credenciales cifradas locales.",
        ru = "Отзовите согласие в разделе Профиль → Конфиденциальность или оформите необратимое удаление аккаунта и данных (CLEANUP-API@1) на go2china.space/account-deletion. Выход также очищает локальные зашифрованные данные.",
        de = "Widerrufen Sie Einwilligungen unter Profil → Datenschutz oder starten Sie die unwiderrufliche Konto- und Datenlöschung (CLEANUP-API@1) unter go2china.space/account-deletion. Beim Abmelden werden lokale verschlüsselte Daten gelöscht.",
    )

    fun accountDeletionOpenWeb(l: G2CLocale): String = pick(
        l,
        en = "Open account deletion page",
        zh = "打开官方账号注销页",
        ja = "公式削除ページを開く",
        ko = "공식 계정 삭제 페이지 열기",
        fr = "Ouvrir la page de suppression",
        es = "Abrir página de eliminación",
        ru = "Открыть страницу удаления",
        de = "Konto-Löschseite öffnen",
    )

    fun accountDeletionOpenPrivacy(l: G2CLocale): String = pick(
        l,
        en = "Open Privacy & memory",
        zh = "前往隐私与记忆",
        ja = "プライバシーと記憶を開く",
        ko = "개인정보 및 기억 열기",
        fr = "Ouvrir Confidentialité",
        es = "Abrir Privacidad y memoria",
        ru = "Открыть конфиденциальность",
        de = "Datenschutz öffnen",
    )

    fun privacyPermanentDeletionNote(l: G2CLocale): String = pick(
        l,
        en = "You can pause or withdraw memory consent here at any time, or request permanent account & data deletion via Settings → Delete account & data (go2china.space/account-deletion).",
        zh = "你可以随时在此暂停或撤回记忆授权，也可前往「设置 → 注销账号与删除数据」（go2china.space/account-deletion）发起永久账号与数据清除。",
        ja = "ここでいつでも記憶の同意を一時停止・撤回でき、「設定 → アカウントとデータの削除」（go2china.space/account-deletion）から完全削除を申請できます。",
        ko = "여기에서 언제든 기억 동의를 중지·철회할 수 있으며, 「설정 → 계정 및 데이터 삭제」(go2china.space/account-deletion)에서 영구 삭제를 요청할 수 있습니다.",
        fr = "Vous pouvez suspendre ou retirer votre consentement ici, ou demander la suppression définitive via Paramètres → Supprimer le compte (go2china.space/account-deletion).",
        es = "Puedes pausar o retirar tu consentimiento aquí, o solicitar la eliminación permanente en Ajustes → Eliminar cuenta (go2china.space/account-deletion).",
        ru = "Здесь можно приостановить или отозвать согласие, а также запросить полное удаление в Настройках → Удалить аккаунт (go2china.space/account-deletion).",
        de = "Sie können Einwilligungen hier pausieren oder widerrufen oder die endgültige Löschung unter Einstellungen → Konto löschen (go2china.space/account-deletion) anfordern.",
    )

    fun esimInfoModeBadge(l: G2CLocale): String = pick(
        l,
        en = "Info guide · In-app checkout not enabled",
        zh = "信息指引 · 站内购买未开启",
        ja = "情報ガイド · アプリ内決済は無効",
        ko = "안내 모드 · 앱 내 결제 비활성화",
        fr = "Guide d'information · Paiement intégré désactivé",
        es = "Guía informativa · Pago en la app desactivado",
        ru = "Справка · Оплата в приложении отключена",
        de = "Infoguide · In-App-Kauf deaktiviert",
    )

    fun esimHardwareSupported(l: G2CLocale): String = pick(
        l,
        en = "eSIM (eUICC) hardware detected and ready",
        zh = "已检测到本机支持 eSIM（eUICC）硬件",
        ja = "eSIM（eUICC）ハードウェア対応を確認しました",
        ko = "eSIM(eUICC) 하드웨어 지원이 확인되었습니다",
        fr = "Matériel eSIM (eUICC) détecté et actif",
        es = "Hardware eSIM (eUICC) detectado y listo",
        ru = "Аппаратная поддержка eSIM (eUICC) обнаружена",
        de = "eSIM-Hardware (eUICC) erkannt und aktiv",
    )

    fun esimAirportSimHeading(l: G2CLocale): String = pick(
        l,
        en = "Airport Physical SIM Counters",
        zh = "机场实体 SIM 卡办理柜台",
        ja = "空港の物理SIMカウンター",
        ko = "공항 물리 SIM 개통 카운터",
        fr = "Comptoirs SIM physique à l'aéroport",
        es = "Mostradores de SIM física en aeropuertos",
        ru = "Стойки физических SIM в аэропортах",
        de = "SIM-Kartenschalter am Flughafen",
    )

    fun esimPlus86Heading(l: G2CLocale): String = pick(
        l,
        en = "Compliant +86 Companion Number Guide",
        zh = "合规 +86 副号与验证码指引",
        ja = "公式+86番号とSMS認証ガイド",
        ko = "정식 +86 번호 및 인증 안내",
        fr = "Guide du numéro local +86",
        es = "Guía de número local +86",
        ru = "Руководство по местному номеру +86",
        de = "Leitfaden für lokale +86-Nummer",
    )

    fun esimPreflightHeading(l: G2CLocale): String = pick(
        l,
        en = "Pre-purchase compatibility checks (3 required)",
        zh = "购前必查（3 项确认）",
        ja = "購入前の互換チェック（3項目必須）",
        ko = "구매 전 호환성 확인 (3가지 필수)",
        fr = "Vérifications avant achat (3 requises)",
        es = "Comprobaciones previas (3 obligatorias)",
        ru = "Проверка совместимости (3 пункта)",
        de = "Kompatibilitätsprüfung vor dem Kauf (3 Punkte)",
    )

    fun esimCheckHardware(l: G2CLocale): String = pick(
        l,
        en = "Android hardware supports eSIM (eUICC detected)",
        zh = "设备硬件支持 eSIM（eUICC 已检测）",
        ja = "端末ハードウェアが eSIM（eUICC）に対応",
        ko = "Android 기기가 eSIM(eUICC) 하드웨어 지원",
        fr = "L'appareil Android prend en charge l'eSIM (eUICC)",
        es = "El dispositivo Android admite eSIM (eUICC)",
        ru = "Устройство Android поддерживает eSIM (eUICC)",
        de = "Android-Gerät unterstützt eSIM (eUICC)",
    )

    fun esimCheckNotMainlandDualSim(l: G2CLocale): String = pick(
        l,
        en = "Not a mainland China dual physical-SIM-only model",
        zh = "非中国大陆双实体卡无 eSIM 机型",
        ja = "中国本土向けデュアル物理SIM専用モデルではない",
        ko = "중국 본토 듀얼 물리 SIM 전용 모델이 아님",
        fr = "Pas un modèle Chine continentale double SIM physique uniquement",
        es = "No es un modelo de China continental solo con doble SIM física",
        ru = "Не модель для материкового Китая только с 2 физическими SIM",
        de = "Kein Modell für Festlandchina mit reiner Dual-SIM ohne eSIM",
    )

    fun esimCheckCarrierUnlocked(l: G2CLocale): String = pick(
        l,
        en = "Device is carrier-unlocked",
        zh = "手机未锁定运营商（Carrier Unlocked）",
        ja = "SIMロック解除済み端末である",
        ko = "통신사 잠금이 해제된 기기(언락폰)",
        fr = "Appareil désimlocké (sans verrou opérateur)",
        es = "Dispositivo libre de operador",
        ru = "Устройство не привязано к оператору",
        de = "Gerät ist ohne SIM-Lock (entsperrt)",
    )

    fun esimCarrierLockedPrompt(l: G2CLocale): String = pick(
        l,
        en = "Carrier-locked phone? View Airport Physical SIM & +86 Guide",
        zh = "我的手机有运营商锁？查看机场实体卡与 +86 方案",
        ja = "SIMロック端末ですか？空港物理SIMと+86案内を見る",
        ko = "통신사 잠금 기기인가요? 공항 물리 SIM 및 +86 안내 보기",
        fr = "Téléphone bloqué opérateur ? Voir le guide SIM aéroport et +86",
        es = "¿Teléfono bloqueado por operador? Ver guía de SIM de aeropuerto y +86",
        ru = "Телефон заблокирован оператором? Гид по SIM в аэропорту и +86",
        de = "Gerät mit SIM-Lock? Flughafen-SIM- & +86-Leitfaden ansehen",
    )

    fun esimRecheckButton(l: G2CLocale): String = pick(
        l,
        en = "Back & re-check eSIM compatibility",
        zh = "返回重新检测 eSIM 兼容性",
        ja = "戻って eSIM 互換性を再確認",
        ko = "돌아가서 eSIM 호환성 다시 확인",
        fr = "Retour et revérifier la compatibilité eSIM",
        es = "Volver y comprobar compatibilidad eSIM",
        ru = "Назад и проверить совместимость eSIM",
        de = "Zurück & eSIM-Kompatibilität erneut prüfen",
    )

    fun esimLpaHeading(l: G2CLocale): String = pick(
        l,
        en = "Already own an eSIM? Parse LPA parameters offline",
        zh = "已有 eSIM？手工解析 LPA 参数（离线可用）",
        ja = "すでに eSIM をお持ちですか？LPA パラメータをオフライン解析",
        ko = "이미 eSIM이 있나요? 오프라인 LPA 파라미터 분석",
        fr = "Vous avez déjà une eSIM ? Analyser le code LPA hors ligne",
        es = "¿Ya tienes una eSIM? Analizar parámetros LPA sin conexión",
        ru = "Уже есть eSIM? Проверить параметры LPA офлайн",
        de = "Bereits eine eSIM? LPA-Parameter offline prüfen",
    )

    fun esimLpaInvalid(l: G2CLocale): String = pick(
        l,
        en = "Invalid LPA format. Expected LPA:1\$SM-DP+\$ActivationCode.",
        zh = "LPA 格式无效，请核对 LPA:1\$SM-DP+\$激活码。",
        ja = "LPA 形式が無効です。LPA:1\$SM-DP+\$ActivationCode をご確認ください。",
        ko = "LPA 형식이 올바르지 않습니다. LPA:1\$SM-DP+\$활성화 코드를 확인하세요.",
        fr = "Format LPA invalide. Attendu : LPA:1\$SM-DP+\$CodeActivation.",
        es = "Formato LPA no válido. Se esperaba LPA:1\$SM-DP+\$CódigoActivación.",
        ru = "Неверный формат LPA. Ожидается LPA:1\$SM-DP+\$КодАктивации.",
        de = "Ungültiges LPA-Format. Erwartet: LPA:1\$SM-DP+\$Aktivierungscode.",
    )

    fun lioAskPlaceholder(l: G2CLocale): String = pick(
        l, en = "Ask Lio…", zh = "问 Lio…", ja = "Lio に聞く…", ko = "Lio에게 물어보기…",
        fr = "Demander à Lio…", es = "Pregunta a Lio…", ru = "Спросите Lio…", de = "Frag Lio…",
    )

    fun lioSendButton(l: G2CLocale): String = pick(
        l, en = "Send", zh = "发送", ja = "送信", ko = "보내기",
        fr = "Envoyer", es = "Enviar", ru = "Отправить", de = "Senden",
    )

    fun lioChatHistory(l: G2CLocale): String = pick(
        l, en = "Chat history", zh = "历史消息", ja = "チャット履歴", ko = "대화 기록",
        fr = "Historique du chat", es = "Historial del chat", ru = "История чата", de = "Chat-Verlauf",
    )

    fun lioOpenChat(l: G2CLocale): String = pick(
        l, en = "Open chat", zh = "打开对话", ja = "チャットを開く", ko = "대화 열기",
        fr = "Ouvrir le chat", es = "Abrir chat", ru = "Открыть чат", de = "Chat öffnen",
    )

    fun lioCheckButton(l: G2CLocale): String = pick(
        l, en = "Check", zh = "核对", ja = "確認", ko = "확인",
        fr = "Vérifier", es = "Verificar", ru = "Проверить", de = "Prüfen",
    )

    fun lioEarlierMessages(l: G2CLocale): String = pick(
        l, en = "Earlier messages", zh = "更早的消息", ja = "以前のメッセージ", ko = "이전 메시지",
        fr = "Messages précédents", es = "Mensajes anteriores", ru = "Ранние сообщения", de = "Ältere Nachrichten",
    )

    fun lioLatestButton(l: G2CLocale): String = pick(
        l, en = "Latest", zh = "回到最新", ja = "最新へ", ko = "최신으로",
        fr = "Derniers", es = "Últimos", ru = "К последним", de = "Neueste",
    )

    fun lioOfflineNotice(l: G2CLocale): String = pick(
        l,
        en = "Couldn’t load the conversation. Check again later — offline emergency cards and roadbooks remain available.",
        zh = "当前无法连接网络，请稍后核对；离线紧急求助卡与离线路书仍可正常使用。",
        ja = "会話を読み込めませんでした。後ほどご確認ください。オフライン緊急カードとしおりは利用できます。",
        ko = "대화를 불러올 수 없습니다. 나중에 다시 확인하세요. 오프라인 긴급 카드와 로드북은 계속 사용할 수 있습니다.",
        fr = "Impossible de charger la conversation. Réessayez plus tard — les cartes d'urgence et carnets hors ligne restent disponibles.",
        es = "No se pudo cargar la conversación. Inténtalo más tarde; las tarjetas de emergencia y guías sin conexión siguen disponibles.",
        ru = "Не удалось загрузить диалог. Проверьте позже — офлайн-карточки помощи и путеводитель доступны.",
        de = "Unterhaltung konnte nicht geladen werden. Offline-Notfallkarten und Roadbooks bleiben verfügbar.",
    )

    fun lioAnswerCards(l: G2CLocale): String = pick(
        l, en = "Answer cards", zh = "回答卡片", ja = "回答カード", ko = "답변 카드",
        fr = "Cartes de réponse", es = "Tarjetas de respuesta", ru = "Карточки ответа", de = "Antwortkarten",
    )

    fun lioReplyStatus(l: G2CLocale): String = pick(
        l, en = "Reply status", zh = "回答状态", ja = "回答ステータス", ko = "답변 상태",
        fr = "Statut de la réponse", es = "Estado de respuesta", ru = "Статус ответа", de = "Antwortstatus",
    )

    fun lioAiOffSettings(l: G2CLocale): String = pick(
        l,
        en = "AI processing is off · Settings",
        zh = "AI 处理已关闭 · 前往设置",
        ja = "AI 処理はオフです · 設定へ",
        ko = "AI 처리가 꺼져 있습니다 · 설정",
        fr = "Traitement IA désactivé · Paramètres",
        es = "Procesamiento IA desactivado · Ajustes",
        ru = "Обработка ИИ отключена · Настройки",
        de = "KI-Verarbeitung aus · Einstellungen",
    )

    fun lioTravelTools(l: G2CLocale): String = pick(
        l, en = "Travel tools", zh = "旅行工具", ja = "旅行ツール", ko = "여행 도구",
        fr = "Outils de voyage", es = "Herramientas de viaje", ru = "Инструменты поездки", de = "Reise-Werkzeuge",
    )

    fun lioWaiting(l: G2CLocale): String = pick(
        l, en = "Waiting for Lio", zh = "等待回复", ja = "Lio の返答を待機中", ko = "Lio 답변 대기 중",
        fr = "En attente de Lio", es = "Esperando a Lio", ru = "Ожидание ответа Lio", de = "Warten auf Lio",
    )

    fun lioProgressButton(l: G2CLocale): String = pick(
        l, en = "Progress", zh = "查看进度", ja = "進捗を確認", ko = "진행 확인",
        fr = "Progression", es = "Progreso", ru = "Прогресс", de = "Fortschritt",
    )

    fun lioGiveFeedback(l: G2CLocale): String = pick(
        l, en = "Give feedback on this reply", zh = "反馈这条回答", ja = "この回答にフィードバック", ko = "이 답변에 피드백 보내기",
        fr = "Commenter cette réponse", es = "Enviar comentarios", ru = "Оставить отзыв", de = "Feedback zu dieser Antwort",
    )

    fun meMyCards(l: G2CLocale): String = pick(
        l, en = "My Cards", zh = "我的卡片", ja = "マイカード", ko = "내 카드",
        fr = "Mes cartes", es = "Mis tarjetas", ru = "Мои карточки", de = "Meine Karten",
    )

    fun meInvitation(l: G2CLocale): String = pick(
        l, en = "Invitation", zh = "邀请", ja = "招待", ko = "초대",
        fr = "Invitation", es = "Invitación", ru = "Приглашение", de = "Einladung",
    )

    fun mePrivacyMemory(l: G2CLocale): String = pick(
        l, en = "Privacy & memory", zh = "隐私与记忆", ja = "プライバシーと記憶", ko = "개인정보 및 기억",
        fr = "Confidentialité et mémoire", es = "Privacidad y memoria", ru = "Конфиденциальность и память", de = "Datenschutz & Erinnerung",
    )

    fun meFeedback(l: G2CLocale): String = pick(
        l, en = "Feedback", zh = "反馈", ja = "フィードバック", ko = "피드백",
        fr = "Commentaires", es = "Comentarios", ru = "Обратная связь", de = "Feedback",
    )

    fun meCheckUsage(l: G2CLocale): String = pick(
        l, en = "Check usage", zh = "查询用量", ja = "利用状況を確認", ko = "사용량 확인",
        fr = "Voir l'utilisation", es = "Ver uso", ru = "Проверить использование", de = "Nutzung prüfen",
    )

    fun meSignOut(l: G2CLocale): String = pick(
        l, en = "Sign out on this device", zh = "退出本机登录", ja = "この端末からサインアウト", ko = "이 기기에서 로그아웃",
        fr = "Se déconnecter sur cet appareil", es = "Cerrar sesión en este dispositivo", ru = "Выйти на этом устройстве", de = "Auf diesem Gerät abmelden",
    )

    fun meReadMore(l: G2CLocale): String = pick(
        l, en = "Read more", zh = "阅读全文", ja = "もっと見る", ko = "더 보기",
        fr = "Lire la suite", es = "Leer más", ru = "Подробнее", de = "Mehr lesen",
    )

    fun appLinkPlanPrompt(cityKey: String, l: G2CLocale): String {
        val city = cityLabel(cityKey, l)
        return when (l) {
            G2CLocale.EN -> "Help me plan my trip to $city."
            G2CLocale.ZH -> "帮我规划去${city}的旅行。"
            G2CLocale.JA -> "${city}への旅行を計画するのを手伝ってください。"
            G2CLocale.KO -> "${city} 여행 일정을 함께 계획해 주세요."
            G2CLocale.FR -> "Aide-moi à planifier mon voyage à $city."
            G2CLocale.ES -> "Ayúdame a planificar mi viaje a $city."
            G2CLocale.RU -> "Помоги спланировать поездку в $city."
            G2CLocale.DE -> "Hilf mir bei der Reiseplanung für $city."
        }
    }

    fun sharedTripBanner(shareSlug: String, l: G2CLocale): String = when (l) {
        G2CLocale.EN -> "Shared trip link opened ($shareSlug) · Read-only reference"
        G2CLocale.ZH -> "已打开分享行程链接（$shareSlug）· 只读参考"
        G2CLocale.JA -> "共有旅程リンクを開きました（$shareSlug）· 閲覧専用"
        G2CLocale.KO -> "공유 일정 링크가 열렸습니다 ($shareSlug) · 읽기 전용"
        G2CLocale.FR -> "Lien de voyage partagé ouvert ($shareSlug) · Lecture seule"
        G2CLocale.ES -> "Enlace de viaje compartido abierto ($shareSlug) · Solo lectura"
        G2CLocale.RU -> "Открыта ссылка на маршрут ($shareSlug) · Только чтение"
        G2CLocale.DE -> "Geteilter Reise-Link geöffnet ($shareSlug) · Schreibgeschützt"
    }
}
