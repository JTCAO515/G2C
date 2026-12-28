import Foundation

/// Complete 8-language (`zh-Hans/en/fr/ja/ru/es/ko/de`) copy catalog for China Sim.
/// Uses `language.pick(...)` exclusively (zero binary `.text(en, zh)` fallbacks) and strictly
/// avoids every banned technical token enforced by `LioCopyTests` and `LioI18nGatesTests`.
public enum LioChinaSimCopy {
    public static func title(_ language: LioLanguage) -> String {
        language.pick(
            en: "China Sim",
            zh: "5分钟中国模拟",
            fr: "China Sim",
            ja: "5分中国シミュレーター",
            ru: "China Sim",
            es: "China Sim",
            ko: "5분 중국 시뮬레이터",
            de: "China Sim"
        )
    }

    public static func subtitle(_ language: LioLanguage) -> String {
        language.pick(
            en: "5-min survival drill · Free",
            zh: "5关行前免费沙盒演练",
            fr: "Entraînement 5 min · Gratuit",
            ja: "5分間の無料事前練習",
            ru: "5-мин тренировка · Бесплатно",
            es: "Ensayo de 5 min · Gratis",
            ko: "5분 무료 사전 리허설",
            de: "5-Min.-Training · Kostenlos"
        )
    }

    public static func introLede(_ language: LioLanguage) -> String {
        language.pick(
            en: "Practice 5 everyday China moments offline before landing: QR pay + ¥200 split, 12306 passport gate, Chinese menu allergens, ride tail-4 digits, and airport tax traps.",
            zh: "落地前零流量彩排 5 大高频真实场景：扫码付与超 ¥200 拆单、12306 刷护照过闸、中文桌码避坑、网约车核对尾号、机场即买即退与防假入境卡。",
            fr: "Entraînez-vous hors ligne sur 5 situations clés : paiement QR + partage 200 ¥, portique passeport 12306, menu chinois, code 4 chiffres VTC et détaxe aéroport.",
            ja: "到着前に5つの場面をオフライン練習：QR決済と200元分割、12306パスポート改札、中国語メニュー対策、配車の下4桁確認、空港免税と偽サイト回避。",
            ru: "Отрепетируйте 5 реальных ситуаций офлайн до прилёта: QR-оплата и разделение ¥200, проход 12306 по паспорту, китайское меню, 4 цифры такси и такс-фри.",
            es: "Practica 5 momentos reales sin conexión: pago QR + división de ¥200, puerta 12306 con pasaporte, menú chino, 4 dígitos VTC y reembolso fiscal.",
            ko: "출국 전 오프라인 5단계 리허설: QR 결제·200위안 분할, 12306 여권 개찰구, 중국어 메뉴, 차량 끝 4자리, 공항 즉시 환급·가짜 사이트 주의.",
            de: "Übe 5 echte China-Momente offline vor dem Flug: QR-Zahlung + 200-RMB-Split, 12306-Reisepass-Gate, Menü-Check, Ride-Endziffern & Flughafen-Steuer."
        )
    }

    public static func disclaimer(_ language: LioLanguage) -> String {
        language.pick(
            en: LioChinaSimConstants.disclaimerEN,
            zh: "教学模拟演练 — 与支付宝、微信、高德、12306 无任何官方关联（Educational Simulation — Not affiliated with Alipay, WeChat, Amap, or 12306.）",
            fr: "Simulation éducative — Non affiliée à Alipay, WeChat, Amap ou 12306.",
            ja: "教育用シミュレーション — Alipay、WeChat、Amap、12306とは一切関係ありません。",
            ru: "Учебная симуляция — Не связана с Alipay, WeChat, Amap или 12306.",
            es: "Simulación educativa — No afiliada a Alipay, WeChat, Amap ni 12306.",
            ko: "교육용 시뮬레이션 — Alipay, WeChat, Amap, 12306과 제휴 관계가 아닙니다.",
            de: "Lern-Simulation — Nicht verbunden mit Alipay, WeChat, Amap oder 12306."
        )
    }

    public static func modeLabel(_ mode: LioChinaSimMode, _ language: LioLanguage) -> String {
        switch mode {
        case .fullFive:
            language.pick(
                en: "Full 5 Levels",
                zh: "完整 5 关",
                fr: "5 niveaux",
                ja: "全5ステージ",
                ru: "Все 5 уровней",
                es: "5 niveles",
                ko: "전체 5단계",
                de: "Alle 5 Level"
            )
        case .quickFour:
            language.pick(
                en: "Quick 4 Levels",
                zh: "核心 4 关",
                fr: "4 essentiels",
                ja: "主要4ステージ",
                ru: "4 базовых",
                es: "4 clave",
                ko: "핵심 4단계",
                de: "4 Kern-Level"
            )
        }
    }

    public static func soundToggle(_ enabled: Bool, _ language: LioLanguage) -> String {
        if enabled {
            return language.pick(
                en: "Audio: On",
                zh: "语音：开",
                fr: "Audio : Oui",
                ja: "音声：オン",
                ru: "Звук: Вкл",
                es: "Audio: Sí",
                ko: "음성: 켜짐",
                de: "Audio: An"
            )
        }
        return language.pick(
            en: "Audio: Muted",
            zh: "语音：关",
            fr: "Audio : Muet",
            ja: "音声：オフ",
            ru: "Звук: Выкл",
            es: "Audio: No",
            ko: "음성: 꺼짐",
            de: "Audio: Aus"
        )
    }

    public static func replayVoice(_ language: LioLanguage) -> String {
        language.pick(
            en: "Play Mandarin",
            zh: "播放中文语音",
            fr: "Écouter en mandarin",
            ja: "中国語音声を再生",
            ru: "Прослушать на китайском",
            es: "Escuchar en mandarín",
            ko: "중국어 음성 듣기",
            de: "Mandarin abspielen"
        )
    }

    public static func resetButton(_ language: LioLanguage) -> String {
        language.pick(
            en: "Restart",
            zh: "重来一局",
            fr: "Recommencer",
            ja: "やり直す",
            ru: "Заново",
            es: "Reiniciar",
            ko: "다시 시작",
            de: "Neu starten"
        )
    }

    public static func metricLevel(_ language: LioLanguage) -> String {
        language.pick(en: "Level", zh: "关卡", fr: "Niveau", ja: "段階", ru: "Этап", es: "Nivel", ko: "단계", de: "Level")
    }

    public static func metricTime(_ language: LioLanguage) -> String {
        language.pick(en: "Time", zh: "用时", fr: "Temps", ja: "時間", ru: "Время", es: "Tiempo", ko: "시간", de: "Zeit")
    }

    public static func metricScore(_ language: LioLanguage) -> String {
        language.pick(en: "Score", zh: "得分", fr: "Score", ja: "点数", ru: "Очки", es: "Puntos", ko: "점수", de: "Punkte")
    }

    public static func metricMistakes(_ language: LioLanguage) -> String {
        language.pick(en: "Mistakes", zh: "失误", fr: "Erreurs", ja: "ミス", ru: "Ошибки", es: "Errores", ko: "실수", de: "Fehler")
    }

    public static func levelTitle(_ level: LioChinaSimLevel, _ language: LioLanguage) -> String {
        switch level {
        case .breakfastScanPay:
            language.pick(
                en: "1. Street QR Pay & ¥200 Split",
                zh: "1. 街头早餐扫码与 ¥200 拆单",
                fr: "1. Paiement QR & partage 200 ¥",
                ja: "1. 屋台QR決済＆200元分割",
                ru: "1. QR-оплата и разделение ¥200",
                es: "1. Pago QR y división ¥200",
                ko: "1. 길거리 QR 결제·200위안 분할",
                de: "1. QR-Zahlung & 200-RMB-Split"
            )
        case .highSpeedRailGate:
            language.pick(
                en: "2. 12306 Passport Gate & Car Colors",
                zh: "2. 高铁 12306 刷护照过闸与五色地标",
                fr: "2. Portique passeport 12306 & quai",
                ja: "2. 12306パスポート改札＆5色目印",
                ru: "2. Турникет 12306 и цвета платформы",
                es: "2. Puerta 12306 pasaporte y andén",
                ko: "2. 12306 여권 개찰구·5색 승강장",
                de: "2. 12306 Reisepass-Gate & Farben"
            )
        case .tableMenuDecode:
            language.pick(
                en: "3. Chinese QR Menu & Allergy Card",
                zh: "3. 全中文桌码避坑与大字忌口卡",
                fr: "3. Menu QR chinois & carte allergie",
                ja: "3. 中国語QRメニュー＆アレルギーカード",
                ru: "3. Китайское QR-меню и аллергия",
                es: "3. Menú QR chino y alergias",
                ko: "3. 중국어 QR 메뉴·알레르기 카드",
                de: "3. Chinesisches QR-Menü & Allergie"
            )
        case .rideTailCode:
            language.pick(
                en: "4. Ride Tail-4 Code & Plate Check",
                zh: "4. 网约车核对尾号与虚拟车牌",
                fr: "4. Code 4 chiffres VTC & plaque",
                ja: "4. 配車の下4桁＆ナンバー確認",
                ru: "4. Код такси (4 цифры) и номер",
                es: "4. Código 4 dígitos VTC y matrícula",
                ko: "4. 차량 끝 4자리·번호판 대조",
                de: "4. Ride-Endziffern & Kennzeichen"
            )
        case .airportTaxAndNia:
            language.pick(
                en: "5. Airport Tax Refund & Fake NIA",
                zh: "5. 机场即买即退与防假 NIA 排雷",
                fr: "5. Détaxe aéroport & faux site NIA",
                ja: "5. 空港免税＆偽NIAサイト回避",
                ru: "5. Такс-фри и фейковые сайты NIA",
                es: "5. Reembolso fiscal y NIA falso",
                ko: "5. 공항 즉시 환급·가짜 NIA 차단",
                de: "5. Flughafen-Steuer & Fake-NIA"
            )
        }
    }

    public static func prompt(for level: LioChinaSimLevel, subStep: Int, _ language: LioLanguage) -> String {
        switch (level, subStep) {
        case (.breakfastScanPay, 0):
            language.pick(
                en: "Step 1/2: Pay ¥28 for steamed buns via QR scan (stalls rarely hold change for ¥100 notes).",
                zh: "第 1/2 步：扫码支付 ¥28 小笼包早餐（街边小摊通常很难找开百元纸币）。",
                fr: "Étape 1/2 : Payez 28 ¥ par QR code (les petits stands ont rarement de la monnaie).",
                ja: "1/2：小籠包セット ¥28 をQR決済で支払います（屋台は高額紙幣のお釣りが不足しがちです）。",
                ru: "Шаг 1/2: Оплатите ¥28 по QR-коду (в лавках редко есть сдача со 100 юаней).",
                es: "Paso 1/2: Paga ¥28 con QR (los puestos pequeños casi nunca tienen cambio).",
                ko: "1/2단계: ¥28 아침 식사를 QR 스캔으로 결제하세요 (노점은 거스름돈이 부족합니다).",
                de: "Schritt 1/2: Bezahle ¥28 per QR-Code (Stände haben selten Wechselgeld für ¥100)."
            )
        case (.breakfastScanPay, _):
            language.pick(
                en: "Step 2/2: Next purchase is ¥240. Single foreign-card payments above ¥200 add a 3% fee (¥7.20). Choose wisely!",
                zh: "第 2/2 步：下一笔伴手礼 ¥240，外卡单笔超 ¥200 收取 3% 手续费（¥7.20）。怎么付最省钱？",
                fr: "Étape 2/2 : L’achat suivant coûte 240 ¥. Au-delà de 200 ¥, les frais de 3 % (7,20 ¥) s’appliquent.",
                ja: "2/2：次の会計は ¥240。1回200元超の海外カード決済は3%手数料（¥7.20）がかかります。",
                ru: "Шаг 2/2: Следующий чек — ¥240. С иностранной карты свыше ¥200 берётся комиссия 3% (¥7.20).",
                es: "Paso 2/2: La siguiente compra es ¥240. Superar ¥200 con tarjeta extranjera cobra 3 % (¥7.20).",
                ko: "2/2단계: 다음 결제는 ¥240입니다. 해외 카드 200위안 초과 시 3% 수수료(¥7.20)가 붙습니다.",
                de: "Schritt 2/2: Nächster Einkauf ¥240. Über ¥200 fallen 3 % Auslandsgebühr (¥7,20) an."
            )
        case (.highSpeedRailGate, 0):
            language.pick(
                en: "Step 1/2: 12 min to departure (gates lock 5 min prior). Pick the lane for a foreign passport.",
                zh: "第 1/2 步：距发车 12 分钟（发车前 5 分钟停检），手持外籍护照走哪条闸机通道？",
                fr: "Étape 1/2 : 12 min avant le départ (fermeture 5 min avant). Choisissez le couloir passeport.",
                ja: "1/2：発車12分前（5分前に改札締切）。外国パスポート対応のレーンを選んでください。",
                ru: "Шаг 1/2: 12 мин до отправления (закрытие за 5 мин). Выберите проход по паспорту.",
                es: "Paso 1/2: Faltan 12 min (cierran 5 min antes). Elige el carril para pasaporte extranjero.",
                ko: "1/2단계: 출발 12분 전 (5분 전 마감). 외국인 여권용 개찰구 레인을 고르세요.",
                de: "Schritt 1/2: 12 Min. bis Abfahrt (Schluss 5 Min. vorher). Wähle die Reisepass-Spur."
            )
        case (.highSpeedRailGate, _):
            language.pick(
                en: "Step 2/2: Ticket shows Car 04 · Green Marker (绿色地标). Pick the matching floor color.",
                zh: "第 2/2 步：车票标注 04 号车厢 · 绿色地标，选择站台地面对应颜色区域。",
                fr: "Étape 2/2 : Billet Voiture 04 · Repère Vert (绿色地标). Choisissez la couleur correspondante.",
                ja: "2/2：乗車票は04号車・緑マーカー（绿色地标）。一致するホーム色を選択してください。",
                ru: "Шаг 2/2: В билете вагон 04 · Зелёная метка (绿色地标). Выберите нужный цвет.",
                es: "Paso 2/2: Billete Coche 04 · Marcador Verde (绿色地标). Elige el color correcto.",
                ko: "2/2단계: 승차권은 04호차 · 초록색(绿色地标)입니다. 맞는 승강장 색상을 고르세요.",
                de: "Schritt 2/2: Ticket zeigt Wagen 04 · Grüne Markierung (绿色地标). Wähle die passende Farbe."
            )
        case (.tableMenuDecode, 0):
            language.pick(
                en: "Step 1/2: Severe peanut & lard allergy. Activate Lio Lens, uncheck the default ¥8 tea/tissue fee, then pick the safe dish.",
                zh: "第 1/2 步：对花生和猪油严重过敏。先开启 Lio 镜头译码，取消默认 ¥8 茶位纸巾费，再选安全菜品。",
                fr: "Étape 1/2 : Allergie arachide/saindoux. Activez Lio Lens, retirez les 8 ¥ optionnels et choisissez le plat sûr.",
                ja: "1/2：ピーナッツ・ラードアレルギー。Lioレンズをオンにし、¥8席料を外してから安全な料理を選択。",
                ru: "Шаг 1/2: Аллергия на арахис и смалец. Включите Lio Lens, уберите ¥8 и выберите безопасное блюдо.",
                es: "Paso 1/2: Alergia a cacahuete y manteca. Activa Lio Lens, quita los ¥8 y elige el plato seguro.",
                ko: "1/2단계: 땅콩·돼지기름 알레르기. Lio 렌즈를 켜고 ¥8 비용을 해제한 뒤 안전한 메뉴를 고르세요.",
                de: "Schritt 1/2: Erdnuss- & Schmalz-Allergie. Lio Lens einschalten, ¥8 abwählen und sicheres Gericht wählen."
            )
        case (.tableMenuDecode, _):
            language.pick(
                en: "Step 2/2: Flash your pure Simplified Chinese BrightFace allergy card to staff before cooking.",
                zh: "第 2/2 步：下单前向服务员出示纯净简体中文大字 BrightFace 忌口卡。",
                fr: "Étape 2/2 : Présentez votre carte allergie BrightFace en chinois simplifié pur au serveur.",
                ja: "2/2：調理前に簡体字中国語のみのBrightFaceアレルギーカードを店員に見せましょう。",
                ru: "Шаг 2/2: Покажите официанту карту BrightFace на чистом упрощённом китайском.",
                es: "Paso 2/2: Muestra al camarero tu tarjeta BrightFace en chino simplificado puro.",
                ko: "2/2단계: 조리 전 직원에게 순수 간체 중국어 BrightFace 알레르기 카드를 보여 주세요.",
                de: "Schritt 2/2: Zeige dem Personal deine rein chinesische BrightFace-Allergiekarte."
            )
        case (.rideTailCode, 0):
            language.pick(
                en: "Step 1/2: Driver asks “尾号多少？” (Last 4 phone digits?). Virtual phone: ***-****-7392.",
                zh: "第 1/2 步：司机问「尾号多少？」。虚拟训练手机号：***-****-7392，点选正确后 4 位。",
                fr: "Étape 1/2 : Le chauffeur demande « 尾号多少？ » (4 derniers chiffres ?). Numéro virtuel : ***-****-7392.",
                ja: "1/2：運転手が「尾号多少？」（下4桁は？）と質問。仮想番号：***-****-7392。",
                ru: "Шаг 1/2: Водитель спрашивает «尾号多少？» (4 последние цифры?). Учебный номер: ***-****-7392.",
                es: "Paso 1/2: El conductor pregunta «尾号多少？» (¿4 últimos dígitos?). Teléfono virtual: ***-****-7392.",
                ko: "1/2단계: 기사님이 “尾号多少？”(끝 4자리)를 물었습니다. 가상 번호: ***-****-7392.",
                de: "Schritt 1/2: Fahrer fragt „尾号多少？“ (letzte 4 Ziffern?). Übungsnummer: ***-****-7392."
            )
        case (.rideTailCode, _):
            language.pick(
                en: "Step 2/2: Confirm the exact license plate before opening the door (Assigned: 沪A·D8829).",
                zh: "第 2/2 步：拉车门前核对路边车辆的完整车牌（系统派单：沪A·D8829）。",
                fr: "Étape 2/2 : Confirmez la plaque exacte avant de monter (Assignée : 沪A·D8829).",
                ja: "2/2：乗車前に一致するナンバープレートを照合してください（配車：沪A·D8829）。",
                ru: "Шаг 2/2: Подтвердите точный номер авто перед посадкой (Назначен: 沪A·D8829).",
                es: "Paso 2/2: Confirma la matrícula exacta antes de subir (Asignada: 沪A·D8829).",
                ko: "2/2단계: 탑승 전 배정된 차량 번호판과 정확히 일치하는 차를 선택하세요 (沪A·D8829).",
                de: "Schritt 2/2: Bestätige vor dem Einsteigen das Kennzeichen (Zugewiesen: 沪A·D8829)."
            )
        case (.airportTaxAndNia, 0):
            language.pick(
                en: "Step 1/2: You want China’s Digital Arrival Card. Which entry option is genuine?",
                zh: "第 1/2 步：准备填写中国电子入境卡，以下哪项才是官方正规渠道？",
                fr: "Étape 1/2 : Pour la carte d’arrivée numérique en Chine, quelle option est officielle ?",
                ja: "1/2：中国の電子入国カードを作成します。正規の公式窓口はどれですか？",
                ru: "Шаг 1/2: Нужна цифровая карта прибытия Китая. Какой вариант официальный?",
                es: "Paso 1/2: Vas a completar la tarjeta digital de llegada. ¿Qué opción es oficial?",
                ko: "1/2단계: 중국 전자 입국카드를 작성합니다. 공식 무료 경로를 고르세요.",
                de: "Schritt 1/2: Du füllst Chinas digitale Einreisekarte aus. Welche Option ist offiziell?"
            )
        case (.airportTaxAndNia, _):
            language.pick(
                en: "Step 2/2: You used Instant Refund in Store (即买即退) with a card pre-auth. What is mandatory at departure?",
                zh: "第 2/2 步：你在市区办了「即买即退」并刷了信用卡预授权，离境前必须完成哪一步？",
                fr: "Étape 2/2 : Avec la détaxe instantanée (即买即退), quelle étape est obligatoire avant le vol ?",
                ja: "2/2：市内で即時免税（即買即退）を利用しました。出国前に必須の手続きは？",
                ru: "Шаг 2/2: Вы оформили мгновенный такс-фри (即买即退). Что обязательно сделать до вылета?",
                es: "Paso 2/2: Usaste reembolso instantáneo (即买即退). ¿Qué paso es obligatorio antes de volar?",
                ko: "2/2단계: 시내에서 즉시 환급(即买即退)을 받았습니다. 출국 전 필수 절차는?",
                de: "Schritt 2/2: Du hast Sofort-Steuererstattung (即买即退) genutzt. Was ist vor Abflug Pflicht?"
            )
        }
    }

    // MARK: - Action Button Labels (All 8 Languages)

    public static func l1Pay28(_ l: LioLanguage) -> String {
        l.pick(
            en: "Scan QR & Pay ¥28",
            zh: "扫码支付 ¥28",
            fr: "Scanner & payer 28 ¥",
            ja: "QRスキャンで ¥28 支払う",
            ru: "Оплатить ¥28 по QR",
            es: "Escanear QR y pagar ¥28",
            ko: "QR 스캔으로 ¥28 결제",
            de: "QR scannen & ¥28 zahlen"
        )
    }

    public static func l1Cash100(_ l: LioLanguage) -> String {
        l.pick(
            en: "Offer ¥100 Cash Note",
            zh: "递出 ¥100 现金大钞",
            fr: "Tendre un billet de 100 ¥",
            ja: "¥100 紙幣を差し出す",
            ru: "Дать купюру ¥100",
            es: "Dar billete de ¥100",
            ko: "¥100 현금 지폐 내기",
            de: "¥100-Bargeldschein reichen"
        )
    }

    public static func l1Split240(_ l: LioLanguage) -> String {
        l.pick(
            en: "Split ¥120 + ¥120 (Save ¥7.20 · 0% Fee)",
            zh: "拆成 ¥120 + ¥120（省 ¥7.20 · 0% 手续费）",
            fr: "Diviser 120 ¥ + 120 ¥ (Économie 7,20 ¥)",
            ja: "¥120＋¥120に分割（¥7.20節約）",
            ru: "Разбить ¥120 + ¥120 (Экономия ¥7.20)",
            es: "Dividir ¥120 + ¥120 (Ahorra ¥7.20)",
            ko: "¥120 + ¥120 분할 (¥7.20 절약)",
            de: "¥120 + ¥120 teilen (¥7,20 sparen)"
        )
    }

    public static func l1Single240(_ l: LioLanguage) -> String {
        l.pick(
            en: "Pay ¥240 at Once (¥7.20 Fee)",
            zh: "单笔直接付 ¥240（承担 ¥7.20 手续费）",
            fr: "Payer 240 ¥ en une fois (7,20 ¥ frais)",
            ja: "¥240を一括決済（手数料¥7.20）",
            ru: "Оплатить ¥240 сразу (Комиссия ¥7.20)",
            es: "Pagar ¥240 de una vez (¥7.20 comisión)",
            ko: "¥240 한 번에 결제 (¥7.20 수수료)",
            de: "¥240 auf einmal zahlen (¥7,20 Gebühr)"
        )
    }

    public static func l2MainlandIDLane(_ l: LioLanguage) -> String {
        l.pick(
            en: "Mainland ID Auto-Lane (Blocked)",
            zh: "二代身份证自助通道（禁入）",
            fr: "Couloir ID chinois (Refusé)",
            ja: "中国身分証ゲート（不可）",
            ru: "Автотурникет ID КНР (Не пустит)",
            es: "Carril DNI chino (Bloqueado)",
            ko: "중국 신분증 자동 레인 (불가)",
            de: "Festland-Ausweis-Spur (Gesperrt)"
        )
    }

    public static func l2PassportLane(_ l: LioLanguage) -> String {
        l.pick(
            en: "Manual / Foreign Passport Lane",
            zh: "人工 / 外籍护照通道",
            fr: "Couloir manuel / passeport",
            ja: "有人 / 外国パスポートレーン",
            ru: "Ручной / паспортный проход",
            es: "Carril manual / pasaporte",
            ko: "유인 / 외국인 여권 레인",
            de: "Personal- / Reisepass-Spur"
        )
    }

    public static func platformColorLabel(_ color: LioChinaSimPlatformColor, _ l: LioLanguage) -> String {
        switch color {
        case .blue: l.pick(en: "Blue (蓝色)", zh: "蓝色地标", fr: "Bleu (蓝色)", ja: "青 (蓝色)", ru: "Синий (蓝色)", es: "Azul (蓝色)", ko: "파랑 (蓝色)", de: "Blau (蓝色)")
        case .yellow: l.pick(en: "Yellow (黄色)", zh: "黄色地标", fr: "Jaune (黄色)", ja: "黄 (黄色)", ru: "Жёлтый (黄色)", es: "Amarillo (黄色)", ko: "노랑 (黄色)", de: "Gelb (黄色)")
        case .green: l.pick(en: "Green (绿色)", zh: "绿色地标", fr: "Vert (绿色)", ja: "緑 (绿色)", ru: "Зелёный (绿色)", es: "Verde (绿色)", ko: "초록 (绿色)", de: "Grün (绿色)")
        case .purple: l.pick(en: "Purple (紫色)", zh: "紫色地标", fr: "Violet (紫色)", ja: "紫 (紫色)", ru: "Фиолетовый (紫色)", es: "Morado (紫色)", ko: "보라 (紫色)", de: "Lila (紫色)")
        case .orange: l.pick(en: "Orange (橙色)", zh: "橙色地标", fr: "Orange (橙色)", ja: "橙 (橙色)", ru: "Оранжевый (橙色)", es: "Naranja (橙色)", ko: "주황 (橙色)", de: "Orange (橙色)")
        }
    }

    public static func l3ActivateLens(_ active: Bool, _ l: LioLanguage) -> String {
        if active {
            return l.pick(
                en: "Lio Lens Active — Allergens & Fees Highlighted",
                zh: "Lio 译码已开 — 致敏食材与杂费已高亮",
                fr: "Lio Lens actif — Allergènes signalés",
                ja: "Lioレンズ稼働中 — 注意項目を表示",
                ru: "Lio Lens активна — аллергены выделены",
                es: "Lio Lens activo — Alérgenos visibles",
                ko: "Lio 렌즈 켜짐 — 알레르기·요금 표시됨",
                de: "Lio Lens aktiv — Allergene markiert"
            )
        }
        return l.pick(
            en: "Activate Lio Lens Decode",
            zh: "开启 Lio 镜头译码",
            fr: "Activer Lio Lens",
            ja: "Lioレンズでメニュー解読",
            ru: "Включить Lio Lens",
            es: "Activar Lio Lens",
            ko: "Lio 렌즈 번역 켜기",
            de: "Lio Lens aktivieren"
        )
    }

    public static func l3TeaFeeToggle(_ l: LioLanguage) -> String {
        l.pick(
            en: "Pre-checked: 茶位纸巾费 ¥8 (Uncheck optional tea/tissue fee)",
            zh: "默认勾选：茶位纸巾费 ¥8（取消勾选省下 ¥8）",
            fr: "Pré-coché : 茶位纸巾费 8 ¥ (Décochez les frais optionnels)",
            ja: "初期選択：茶位纸巾费 ¥8（任意料金を外して節約）",
            ru: "Выбрано: 茶位纸巾费 ¥8 (Снимите необязательную доплату)",
            es: "Preseleccionado: 茶位纸巾费 ¥8 (Desmarca cargo opcional)",
            ko: "기본 선택됨: 茶位纸巾费 ¥8 (선택 비용 해제)",
            de: "Vorausgewählt: 茶位纸巾费 ¥8 (Optionale Gebühr abwählen)"
        )
    }

    public static func l3DishDecoded(_ dish: Int, _ l: LioLanguage) -> String {
        switch dish {
        case 0:
            l.pick(
                en: "Dan Dan Noodles — Contains Peanuts",
                zh: "担担面 — 含花生碎与花生酱（避开）",
                fr: "Nouilles Dan Dan — Contient arachides",
                ja: "担々麺 — ピーナッツ含有（危険）",
                ru: "Лапша Даньдань — Содержит арахис",
                es: "Fideos Dan Dan — Contiene cacahuetes",
                ko: "단단면 — 땅콩 포함 (위험)",
                de: "Dan-Dan-Nudeln — Enthält Erdnüsse"
            )
        case 1:
            l.pick(
                en: "Lard Soy Rice — Contains Pork Lard",
                zh: "猪油拌饭 — 含猪油（避开）",
                fr: "Riz au saindoux — Contient saindoux",
                ja: "ラードご飯 — 猪油含有（危険）",
                ru: "Рис со смальцем — Содержит свиной жир",
                es: "Arroz con manteca — Contiene manteca",
                ko: "라드 밥 — 돼지기름 포함 (위험)",
                de: "Schmalz-Reis — Enthält Schweineschmalz"
            )
        default:
            l.pick(
                en: "Greens & Tofu Pot — Rapeseed Oil (Safe)",
                zh: "清炒时蔬豆腐煲 — 菜籽油（安全可选）",
                fr: "Légumes & tofu — Huile de colza (Sûr)",
                ja: "青菜と豆腐鍋 — 菜種油（安全）",
                ru: "Овощи с тофу — Рапсовое масло (Безопасно)",
                es: "Verduras y tofu — Aceite de colza (Seguro)",
                ko: "채소 두부 뚝배기 — 카놀라유 (안전)",
                de: "Gemüse-Tofu-Topf — Rapsöl (Sicher)"
            )
        }
    }

    public static func l3ShowBrightFace(_ l: LioLanguage) -> String {
        l.pick(
            en: "Show Pure Chinese Allergy Card",
            zh: "出示大字纯中文忌口卡",
            fr: "Afficher la carte allergie chinoise",
            ja: "大きな中国語アレルギーカードを表示",
            ru: "Показать китайскую карту аллергии",
            es: "Mostrar tarjeta de alergia en chino",
            ko: "큰 글씨 중국어 알레르기 카드 보기",
            de: "Chinesische Allergiekarte zeigen"
        )
    }

    public static func l3BrightFaceConfirm(_ l: LioLanguage) -> String {
        l.pick(
            en: "Staff Confirmed — Continue",
            zh: "服务员已看清 — 下一关",
            fr: "Confirmé — Continuer",
            ja: "確認完了 — 次へ",
            ru: "Подтверждено — Далее",
            es: "Confirmado — Continuar",
            ko: "직원 확인 — 계속",
            de: "Bestätigt — Weiter"
        )
    }

    public static func l5OfficialFree(_ l: LioLanguage) -> String {
        l.pick(
            en: "Official NIA Digital Arrival Card (¥0 Free)",
            zh: "官方 NIA 免费电子入境卡（¥0 免费）",
            fr: "Portail officiel NIA gratuit (0 ¥)",
            ja: "公式NIA電子入国カード（¥0 無料）",
            ru: "Официальный портал NIA (¥0 бесплатно)",
            es: "Portal oficial gratuito NIA (¥0)",
            ko: "공식 NIA 무료 전자 입국카드 (¥0)",
            de: "Offizielle kostenlose NIA-Karte (¥0)"
        )
    }

    public static func l5FakePaid(_ l: LioLanguage) -> String {
        l.pick(
            en: "china-nia-arrival-fee.org ($49 Express)",
            zh: "china-nia-arrival-fee.org（收费 $49 加急）",
            fr: "china-nia-arrival-fee.org (49 $ express)",
            ja: "china-nia-arrival-fee.org（$49 代行）",
            ru: "china-nia-arrival-fee.org ($49 сбор)",
            es: "china-nia-arrival-fee.org ($49 exprés)",
            ko: "china-nia-arrival-fee.org ($49 유료)",
            de: "china-nia-arrival-fee.org ($49 Express)"
        )
    }

    public static func l5TerminalTout(_ l: LioLanguage) -> String {
        l.pick(
            en: "Pay $30 cash to hallway helper",
            zh: "付 $30 现金给航站楼陌生带路人",
            fr: "Payer 30 $ à un rabatteur",
            ja: "非公式案内人に$30支払う",
            ru: "Заплатить $30 зазывале в терминале",
            es: "Pagar $30 a un intermediario en pasillo",
            ko: "비공식 호객꾼에게 $30 지불",
            de: "$30 bar an inoffiziellen Helfer zahlen"
        )
    }

    public static func l5CustomsVerify(_ l: LioLanguage) -> String {
        l.pick(
            en: "Verify sealed goods at Airport Customs BEFORE bag drop",
            zh: "托运前带未拆封商品及退税单经机场海关验核盖章",
            fr: "Faire contrôler en douane AVANT d’enregistrer les bagages",
            ja: "手荷物預け入れ前に未開封品を空港税関で確認",
            ru: "Показать товары таможне ДО сдачи багажа",
            es: "Verificar artículos en Aduanas ANTES de facturar",
            ko: "수하물 위탁 전 공항 세관에서 미개봉 물품 검수",
            de: "Versiegelte Waren VOR Gepäckaufgabe beim Zoll prüfen"
        )
    }

    public static func l5SkipCustoms(_ l: LioLanguage) -> String {
        l.pick(
            en: "Skip Customs and head straight to gate",
            zh: "跳过海关直接过安检登机",
            fr: "Ignorer la douane et embarquer",
            ja: "税関に寄らず搭乗ゲートへ進む",
            ru: "Пройти мимо таможни к выходу",
            es: "Saltar Aduanas e ir a la puerta",
            ko: "세관 생략하고 바로 탑승구 이동",
            de: "Zoll überspringen und direkt zum Gate"
        )
    }

    public static func l5PackChecked(_ l: LioLanguage) -> String {
        l.pick(
            en: "Check bags first, then ask Customs to stamp",
            zh: "先办行李托运，再拿单据找海关补章",
            fr: "Enregistrer la valise puis voir la douane",
            ja: "先に荷物を預けてから税関で押印を頼む",
            ru: "Сдать чемодан, затем просить штамп",
            es: "Facturar la maleta y luego pedir sello",
            ko: "수하물 먼저 부친 뒤 세관 도장 요청",
            de: "Koffer erst aufgeben, dann zum Zoll"
        )
    }

    // MARK: - Feedback Messages (All 8 Languages)

    public static func feedback(_ code: LioChinaSimFeedbackCode, _ l: LioLanguage) -> String {
        switch code {
        case .ready:
            l.pick(en: "Pick your first move to start.", zh: "点击选项开启第 1 关演练。", fr: "Choisissez une action pour commencer.", ja: "ボタンを選んで開始しましょう。", ru: "Выберите действие для старта.", es: "Elige una opción para empezar.", ko: "버튼을 눌러 1단계를 시작하세요.", de: "Wähle eine Aktion zum Starten.")
        case .pay28Paid:
            l.pick(en: "Paid ¥28! Watch the ¥200 foreign-card threshold next.", zh: "¥28 支付成功！下一笔注意 ¥200 外卡手续费门槛。", fr: "28 ¥ réglés ! Attention au seuil de 200 ¥ ensuite.", ja: "¥28決済完了！次は200元ルールに注意。", ru: "¥28 оплачены! Впереди порог ¥200.", es: "¡¥28 pagados! Vigila el límite de ¥200.", ko: "¥28 결제 완료! 다음 200위안 기준을 보세요.", de: "¥28 bezahlt! Achte gleich auf die ¥200-Grenze.")
        case .payCashNoChange:
            l.pick(en: "Stalls rarely hold change for ¥100 notes. Try QR pay!", zh: "街边小摊通常找不开百元现金，试试扫码付吧！", fr: "Peu de monnaie sur 100 ¥ : essayez le QR !", ja: "屋台は100元のお釣りが不足しがち。QR決済で！", ru: "В лавке нет сдачи со 100 ¥. Выберите QR!", es: "Casi nunca hay cambio para ¥100. ¡Usa QR!", ko: "노점은 ¥100 거스름돈이 없어요. QR 결제로!", de: "Kaum Wechselgeld für ¥100. Probiere QR-Pay!")
        case .paySplitSavedFee:
            l.pick(en: "Bonus! Splitting ¥120 + ¥120 saved ¥7.20 (0% fee).", zh: "彩蛋解锁！拆成 ¥120 + ¥120 省下 ¥7.20 手续费！", fr: "Bonus ! 120 ¥ + 120 ¥ économise 7,20 ¥ (0 %).", ja: "ボーナス！¥120×2分割で¥7.20節約しました。", ru: "Бонус! Разделение ¥120+¥120 сэкономило ¥7.20.", es: "¡Bono! Dividir ¥120+¥120 ahorró ¥7.20 (0 %).", ko: "보너스! ¥120×2 분할로 ¥7.20 절약 성공!", de: "Bonus! ¥120 + ¥120 sparte ¥7,20 Gebühr.")
        case .pay240FeeTrap:
            l.pick(en: "Over ¥200 adds a 3% fee (¥7.20). Split into two payments!", zh: "单笔超 ¥200 收 3%（¥7.20），试试拆成两笔付！", fr: "Au-delà de 200 ¥ : 3 % (7,20 ¥). Divisez en deux !", ja: "200元超一括は3%（¥7.20）発生。2回に分割！", ru: "Свыше ¥200 комиссия 3% (¥7.20). Разбейте чек!", es: "Más de ¥200 cobra 3 % (¥7.20). ¡Divide el pago!", ko: "200위안 초과 일괄 결제는 3%(¥7.20) 수수료! 분할하세요.", de: "Über ¥200 fallen 3 % (¥7,20) an. Teile in zwei Zahlungen!")
        case .hsrPassportGateOK:
            l.pick(en: "Gate cleared! Now find your platform color zone.", zh: "过闸成功！下一步按车票颜色找站台车厢地标。", fr: "Portique franchi ! Trouvez la couleur de quai.", ja: "改札通過！次はホームの車両カラーを選びましょう。", ru: "Турникет пройден! Выберите цвет на платформе.", es: "¡Puerta superada! Busca el color de tu coche.", ko: "개찰구 통과! 승강장 바닥 색상을 찾으세요.", de: "Gate passiert! Finde nun deine Bahnsteigfarbe.")
        case .hsrMainlandIDBlocked:
            l.pick(en: "Blocked! Mainland ID scanners reject foreign passports.", zh: "红叉拦截！二代身份证闸机刷不了外籍护照，改走人工/护照通道。", fr: "Refusé ! Les bornes ID chinoises ne lisent pas les passeports étrangers.", ja: "不可！中国身分証ゲートは外国パスポート非対応です。", ru: "Отказ! Автоматы ID КНР не читают иностранные паспорта.", es: "¡Bloqueado! Ese carril no lee pasaportes extranjeros.", ko: "불가! 중국 신분증 게이트는 외국인 여권을 못 읽어요.", de: "Gesperrt! Festland-ID-Scanner lesen keine fremden Pässe.")
        case .hsrCar04Boarded:
            l.pick(en: "Boarded Car 04 at the Green marker before cutoff!", zh: "精准找到 04 车厢绿色地标，顺利登车！", fr: "Embarqué Voiture 04 au repère Vert à temps !", ja: "緑マーカーの04号車から時間内に乗車完了！", ru: "Успешная посадка в вагон 04 у зелёной метки!", es: "¡Subiste al Coche 04 en el marcador Verde a tiempo!", ko: "마감 전 초록 04호차 위치에서 안전 탑승!", de: "Rechtzeitig an der grünen Markierung Wagen 04 eingestiegen!")
        case .hsrWrongColorZone:
            l.pick(en: "Wrong color! Ticket Car 04 matches Green (绿色).", zh: "颜色不对！04 号车厢对应站台绿色地标。", fr: "Mauvaise couleur ! Voiture 04 = Vert (绿色).", ja: "色が違います！04号車は緑（绿色）です。", ru: "Не тот цвет! Вагон 04 — зелёная (绿色) метка.", es: "Color incorrecto. Coche 04 es Verde (绿色).", ko: "색상이 달라요! 04호차는 초록(绿色)입니다.", de: "Falsche Farbe! Wagen 04 ist Grün (绿色).")
        case .menuLensRevealed:
            l.pick(en: "Lio Lens spotted peanuts, lard, and the ¥8 tea fee.", zh: "Lio 译码已标出花生、猪油和默认 ¥8 茶位纸巾费。", fr: "Lio Lens a repéré arachides, saindoux et frais 8 ¥.", ja: "Lioレンズがアレルゲンと¥8席料を検出しました。", ru: "Lio Lens нашла арахис, смалец и доплату ¥8.", es: "Lio Lens detectó cacahuete, manteca y cargo ¥8.", ko: "Lio 렌즈가 알레르기 성분과 ¥8 요금을 찾았습니다.", de: "Lio Lens erkannte Erdnüsse, Schmalz und ¥8 Gebühr.")
        case .menuTeaFeeRemoved:
            l.pick(en: "Optional ¥8 tea/tissue fee removed! Pick the safe dish.", zh: "已取消 ¥8 茶位纸巾费，现在选安全菜品吧！", fr: "Frais 8 ¥ retirés ! Choisissez le plat sûr.", ja: "¥8席料を解除！安全な料理を選んでください。", ru: "Доплата ¥8 снята! Выберите безопасное блюдо.", es: "Cargo de ¥8 eliminado. ¡Elige el plato seguro!", ko: "¥8 선택 비용 해제 완료! 안전한 메뉴를 고르세요.", de: "¥8-Gebühr entfernt! Wähle jetzt das sichere Gericht.")
        case .menuTeaFeeRestored:
            l.pick(en: "¥8 fee checked again — uncheck it before ordering.", zh: "¥8 杂费又被勾上了，记得取消后再下单。", fr: "8 ¥ recochés — décochez avant de commander.", ja: "¥8席料が再びオンです。外してください。", ru: "¥8 снова выбраны — снимите галочку.", es: "¥8 marcado otra vez — desmárcalo antes de pedir.", ko: "¥8가 다시 선택되었어요 — 해제해 주세요.", de: "¥8 wieder aktiv — bitte wieder abwählen.")
        case .menuUseLensFirst:
            l.pick(en: "Turn on Lio Lens first — never guess blind on allergies!", zh: "先开启 Lio 镜头译码，千万别盲选全中文菜单！", fr: "Activez d’abord Lio Lens pour vérifier les allergènes !", ja: "まずLioレンズをオンにして内容を確認しましょう！", ru: "Сначала включите Lio Lens — не выбирайте вслепую!", es: "¡Activa Lio Lens primero para no elegir a ciegas!", ko: "먼저 Lio 렌즈를 켜서 메뉴를 확인하세요!", de: "Aktiviere zuerst Lio Lens — nie blind bei Allergien tippen!")
        case .menuPeanutTrap:
            l.pick(en: "Allergy alert! Dan Dan Noodles contain peanuts.", zh: "过敏预警！担担面含花生碎与花生酱。", fr: "Alerte allergie ! Les nouilles contiennent des arachides.", ja: "アレルギー警告！担々麺にはピーナッツ入り。", ru: "Аллергия! В лапше Даньдань есть арахис.", es: "¡Alerta! Los fideos Dan Dan llevan cacahuetes.", ko: "알레르기 경고! 단단면에는 땅콩이 들어 있어요.", de: "Allergie-Warnung! Dan-Dan-Nudeln enthalten Erdnüsse.")
        case .menuLardTrap:
            l.pick(en: "Allergy alert! That dish uses pork lard (猪油).", zh: "过敏预警！这道拌饭使用了猪油。", fr: "Alerte allergie ! Ce riz contient du saindoux.", ja: "アレルギー警告！このご飯はラード（猪油）使用。", ru: "Аллергия! Это блюдо содержит свиной жир.", es: "¡Alerta! Ese plato lleva manteca de cerdo.", ko: "알레르기 경고! 돼지기름(猪油)이 들어 있어요.", de: "Allergie-Warnung! Dieses Gericht enthält Schweineschmalz.")
        case .menuTeaFeeStillChecked:
            l.pick(en: "Uncheck the optional ¥8 tea & tissue fee first!", zh: "先取消默认勾选的 ¥8 茶位纸巾费再选菜！", fr: "Décochez d’abord les 8 ¥ optionnels !", ja: "先に初期選択の¥8席料を外しましょう！", ru: "Сначала снимите галочку с ¥8 за салфетки!", es: "¡Desmarca primero los ¥8 opcionales!", ko: "먼저 기본 선택된 ¥8 비용을 해제하세요!", de: "Wähle zuerst die ¥8-Gebühr ab!")
        case .menuSafeOrderReady:
            l.pick(en: "Safe dish chosen! Now show your pure Chinese BrightFace card.", zh: "避坑成功！最后出示纯简体中文 BrightFace 忌口卡。", fr: "Plat sûr choisi ! Montrez votre carte chinoise BrightFace.", ja: "安全な料理を選択！純中国語カードを提示しましょう。", ru: "Безопасное блюдо выбрано! Покажите карту BrightFace.", es: "¡Plato seguro! Muestra tu tarjeta china BrightFace.", ko: "안전 메뉴 선택! 이제 순수 중국어 카드를 보여 주세요.", de: "Sicheres Gericht! Zeige jetzt deine chinesische Karte.")
        case .menuBrightFaceShown:
            l.pick(en: "Kitchen staff clearly read your pure Chinese allergy card!", zh: "纯中文大字忌口卡已清晰确认，后厨零误解！", fr: "Le personnel a clairement lu votre carte en chinois pur !", ja: "店員が純中国語カードを明確に確認しました！", ru: "Персонал чётко прочитал вашу карту на китайском!", es: "¡El camarero leyó claramente tu tarjeta en chino!", ko: "직원이 순수 중국어 카드를 정확히 확인했습니다!", de: "Das Personal hat deine chinesische Karte klar verstanden!")
        case .rideTail4Matched:
            l.pick(en: "Tail-4 code 7392 matched! Now verify the license plate.", zh: "尾号 7392 对上了！上车前再核对一下车牌。", fr: "Code 7392 validé ! Vérifiez la plaque maintenant.", ja: "下4桁 7392 が一致！ナンバーも照合しましょう。", ru: "Код 7392 совпал! Теперь сверьте номер машины.", es: "¡Código 7392 correcto! Ahora verifica la matrícula.", ko: "끝 4자리 7392 일치! 번호판도 확인하세요.", de: "Code 7392 stimmt! Prüfe jetzt das Kennzeichen.")
        case .rideTail4Mismatch:
            l.pick(en: "Not quite — your virtual phone ends in 7392.", zh: "尾号不对，虚拟训练手机号后 4 位是 7392。", fr: "Incorrect — votre numéro virtuel finit par 7392.", ja: "違います — 仮想番号の下4桁は 7392 です。", ru: "Неверно — учебный номер заканчивается на 7392.", es: "No coincide — tu número virtual acaba en 7392.", ko: "다릅니다 — 가상 번호 끝 4자리는 7392입니다.", de: "Nicht ganz — deine Übungsnummer endet auf 7392.")
        case .ridePlateVerified:
            l.pick(en: "Plate 沪A·D8829 verified! Smooth pickup.", zh: "车牌 沪A·D8829 核对无误，从容上车！", fr: "Plaque 沪A·D8829 vérifiée ! Embarquement fluide.", ja: "沪A·D8829 照合完了！スムーズに乗車。", ru: "Номер 沪A·D8829 подтверждён! Спокойная посадка.", es: "¡Matrícula 沪A·D8829 verificada! Subida sin estrés.", ko: "沪A·D8829 확인 완료! 매끄럽게 탑승.", de: "Kennzeichen 沪A·D8829 bestätigt! Entspannt eingestiegen.")
        case .ridePlateMismatch:
            l.pick(en: "Check every character — assigned plate is 沪A·D8829.", zh: "车牌有误，派单车牌是 沪A·D8829。", fr: "Vérifiez bien : la plaque attendue est 沪A·D8829.", ja: "文字を確認してください：配車ナンバーは 沪A·D8829 です。", ru: "Проверьте символы: нужный номер — 沪A·D8829.", es: "Revisa bien: la matrícula asignada es 沪A·D8829.", ko: "다시 확인하세요: 배정 번호판은 沪A·D8829입니다.", de: "Genau prüfen: Das Kennzeichen lautet 沪A·D8829.")
        case .niaOfficialFreeOK:
            l.pick(en: "Smart dodge! Official NIA arrival card is always ¥0 free.", zh: "火眼金睛！官方 NIA 电子入境卡永远 100% 免费。", fr: "Bien vu ! La carte officielle NIA est toujours gratuite.", ja: "正解！公式NIA電子入国カードは常に無料です。", ru: "Верно! Официальная карта NIA всегда бесплатна.", es: "¡Bien! La tarjeta oficial NIA siempre es gratis.", ko: "정답! 공식 NIA 입국카드는 항상 무료입니다.", de: "Stark! Die offizielle NIA-Karte ist immer gratis.")
        case .niaFakePaidPhishing:
            l.pick(en: "Phishing trap! Never pay $49 for a free official NIA form.", zh: "钓鱼警报！切勿向收费 $49 的假冒网站交钱或填护照！", fr: "Phishing ! Ne payez jamais 49 $ pour un formulaire gratuit.", ja: "フィッシング注意！$49を請求する偽サイトは危険です。", ru: "Фишинг! Никогда не платите $49 за бесплатную форму NIA.", es: "¡Phishing! Nunca pagues $49 por un formulario gratuito.", ko: "피싱 주의! 무료 공식 양식에 $49를 요구하는 가짜 사이트입니다.", de: "Phishing! Zahle nie $49 für das kostenlose NIA-Formular.")
        case .niaTerminalTout:
            l.pick(en: "Avoid unlicensed hallway helpers — official portals are free.", zh: "远离航站楼非正规收费拉客人员，官方通道免费。", fr: "Évitez les rabatteurs : le portail officiel est gratuit.", ja: "非公式の客引きは避け、公式窓口を利用しましょう。", ru: "Избегайте посредников — официальный портал бесплатен.", es: "Evita intermediarios — el portal oficial es gratis.", ko: "비공식 호객꾼은 피하세요 — 공식 경로는 무료입니다.", de: "Meide inoffizielle Helfer — das offizielle Portal ist gratis.")
        case .taxCustomsVerified:
            l.pick(en: "Cleared! Airport Customs verified items & released card pre-auth.", zh: "通关！离境海关验核放行，信用卡预授权自动解除。", fr: "Validé ! La douane a libéré votre empreinte bancaire.", ja: "完了！税関確認が済みカード仮押さえが解除されます。", ru: "Готово! Таможня проверила товары, блокировка будет снята.", es: "¡Listo! Aduanas verificó los artículos y liberó la tarjeta.", ko: "완료! 세관 검수 후 카드 가승인이 해제됩니다.", de: "Erledigt! Zoll geprüft und Karten-Vorautorisierung frei.")
        case .taxClawbackTrap:
            l.pick(en: "Warning! Skipping Customs triggers a full tax clawback charge.", zh: "危险！跳过海关核销会导致信用卡被全额扣回退税款！", fr: "Danger ! Sans douane, la détaxe est prélevée sur votre carte.", ja: "危険！税関確認を省くと免税額がカードに請求されます。", ru: "Риск! Без таможни возврат спишут обратно с карты.", es: "¡Peligro! Sin Aduanas te cobrarán el reembolso en tu tarjeta.", ko: "주의! 세관 생략 시 환급액이 카드로 재청구됩니다.", de: "Vorsicht! Ohne Zoll wird die Erstattung deiner Karte belastet.")
        case .taxCheckedBagTrap:
            l.pick(en: "Customs must inspect sealed items BEFORE you check bags in!", zh: "顺序反了！必须先过海关查验密封商品，再办理托运！", fr: "La douane doit inspecter AVANT l’enregistrement des bagages !", ja: "逆です！手荷物を預ける前に税関で確認が必要です。", ru: "Таможня осматривает товары ДО сдачи багажа!", es: "¡Aduanas debe inspeccionar ANTES de facturar la maleta!", ko: "순서가 반대! 위탁 전에 세관 검수를 받아야 합니다.", de: "Der Zoll muss VOR der Gepäckaufgabe prüfen!")
        }
    }

    // MARK: - Completion & 9:16 Passport Stamp

    public static func completedHeading(_ l: LioLanguage) -> String {
        l.pick(
            en: "China Ready Clearance Unlocked!",
            zh: "恭喜通关 5 分钟中国生存演练！",
            fr: "Passeport China Ready débloqué !",
            ja: "China Ready 認定クリア！",
            ru: "Штамп China Ready открыт!",
            es: "¡Sello China Ready desbloqueado!",
            ko: "China Ready 패스 달성!",
            de: "China Ready freigeschaltet!"
        )
    }

    public static func rankHeadline(_ rank: LioChinaSimRank, _ l: LioLanguage) -> String {
        switch rank {
        case .s:
            l.pick(en: "Master Traveler · Ready for Day 1", zh: "中国生存大师 · 落地即上手", fr: "Voyageur Expert · Prêt dès le jour 1", ja: "中国旅マスター · 初日から完璧", ru: "Мастер Китая · Готов с 1-го дня", es: "Viajero Experto · Listo desde el día 1", ko: "중국 여행 마스터 · 첫날 완벽 대응", de: "China-Profi · Bereit ab Tag 1")
        case .a:
            l.pick(en: "Street Smart · Ready to Land", zh: "实战老手 · 轻松玩转中国", fr: "Débrouillard · Prêt à atterrir", ja: "現地対応OK · 安心して出発", ru: "Уверенный турист · К посадке готов", es: "Listo para aterrizar · Sin estrés", ko: "실전 준비 완료 · 여유로운 입국", de: "Praxisfest · Sicher landen")
        case .b:
            l.pick(en: "Certified Explorer · Pitfalls Spotted", zh: "认证旅人 · 核心避坑已掌握", fr: "Explorateur Certifié · Pièges évités", ja: "認定トラベラー · 注意点を把握", ru: "Сертифицированный путешественник", es: "Explorador Certificado · Trampas superadas", ko: "인증 여행자 · 핵심 함정 파악", de: "Zertifizierter Entdecker · Fallen erkannt")
        }
    }

    public static func nicknameField(_ l: LioLanguage) -> String {
        l.pick(en: "Virtual nickname (optional)", zh: "虚拟昵称（可选，禁填真实隐私）", fr: "Pseudo virtuel (optionnel)", ja: "ニックネーム（任意）", ru: "Виртуальный ник (опц.)", es: "Apodo virtual (opcional)", ko: "가상 닉네임 (선택)", de: "Virtueller Spitzname (opt.)")
    }

    public static func cityField(_ l: LioLanguage) -> String {
        l.pick(en: "Departure or arrival city", zh: "出发城市或中国首站", fr: "Ville de départ ou d’arrivée", ja: "出発都市または目的地", ru: "Город вылета или прилёта", es: "Ciudad de origen o destino", ko: "출발 도시 또는 목적지", de: "Abflug- oder Zielstadt")
    }

    public static func piiFilteredNote(_ l: LioLanguage) -> String {
        l.pick(
            en: "Personal details were automatically removed to keep your stamp strictly zero-PII.",
            zh: "检测到疑似个人隐私信息，已自动拦截替换，确保分享图严格零 PII。",
            fr: "Données personnelles filtrées automatiquement (zéro PII garanti).",
            ja: "個人情報を自動除外し、ゼロPII状態を維持しました。",
            ru: "Личные данные автоматически скрыты для защиты ноль-PII.",
            es: "Datos personales filtrados automáticamente para mantener cero PII.",
            ko: "개인정보를 자동 차단하여 제로 PII를 유지했습니다.",
            de: "Persönliche Angaben wurden automatisch entfernt (null PII)."
        )
    }

    public static func shareStampButton(_ l: LioLanguage) -> String {
        l.pick(
            en: "Share 9:16 Passport Stamp",
            zh: "分享 9:16 通关护照章",
            fr: "Partager le tampon 9:16",
            ja: "9:16パスポートスタンプを共有",
            ru: "Поделиться штампом 9:16",
            es: "Compartir sello 9:16",
            ko: "9:16 여권 스탬프 공유",
            de: "9:16-Stempel teilen"
        )
    }

    public static func stampClearedLabel(_ l: LioLanguage) -> String {
        l.pick(en: "CLEARED", zh: "通关进度", fr: "VALIDÉS", ja: "達成", ru: "ПРОЙДЕНО", es: "SUPERADOS", ko: "완료", de: "GESCHAFFT")
    }

    public static func stampTimeLabel(_ l: LioLanguage) -> String {
        l.pick(en: "TIME", zh: "通关用时", fr: "TEMPS", ja: "タイム", ru: "ВРЕМЯ", es: "TIEMPO", ko: "소요 시간", de: "ZEIT")
    }

    public static func stampSavedLabel(_ l: LioLanguage) -> String {
        l.pick(en: "FEE SAVED", zh: "拆单省费", fr: "ÉCONOMISÉ", ja: "節約額", ru: "СЭКОНОМЛЕНО", es: "AHORRADO", ko: "절약 수수료", de: "GESPART")
    }

    public static func stampScanCta(_ l: LioLanguage) -> String {
        l.pick(
            en: "Scan to beat my score · go2china.space/sim",
            zh: "扫码来破我的纪录 · go2china.space/sim",
            fr: "Scannez pour battre mon score · go2china.space/sim",
            ja: "スキャンして記録に挑戦 · go2china.space/sim",
            ru: "Сканируй и побей результат · go2china.space/sim",
            es: "Escanea para superar mi marca · go2china.space/sim",
            ko: "스캔해서 내 기록에 도전 · go2china.space/sim",
            de: "Scannen & meine Zeit schlagen · go2china.space/sim"
        )
    }
}
