package cn.go2china.android.chinasim

import cn.go2china.android.i18n.G2CCopy
import cn.go2china.android.i18n.G2CLocale

/** Complete 8-language (`en/zh/ja/ko/fr/es/ru/de`) copy table for Android China Sim. */
object ChinaSimCopy {
    fun title(l: G2CLocale): String = G2CCopy.pick(
        l,
        en = "China Sim",
        zh = "5分钟中国模拟",
        ja = "5分中国シミュレーター",
        ko = "5분 중국 시뮬레이터",
        fr = "China Sim",
        es = "China Sim",
        ru = "China Sim",
        de = "China Sim",
    )

    fun subtitle(l: G2CLocale): String = G2CCopy.pick(
        l,
        en = "5-min survival drill · Free",
        zh = "5关行前免费生存演练",
        ja = "5分間の無料事前練習",
        ko = "5분 무료 사전 리허설",
        fr = "Entraînement 5 min · Gratuit",
        es = "Ensayo de 5 min · Gratis",
        ru = "5-мин тренировка · Бесплатно",
        de = "5-Min.-Training · Kostenlos",
    )

    fun lede(l: G2CLocale): String = G2CCopy.pick(
        l,
        en = "Practice 5 real China moments offline: QR pay + ¥200 split, 12306 passport gate, Chinese menu allergens, ride tail-4 code & airport tax traps.",
        zh = "落地前零流量彩排 5 大高频场景：扫码付与超 ¥200 拆单、12306 刷护照过闸、中文桌码避坑、网约车核对尾号、机场即买即退与防假 NIA。",
        ja = "到着前に5つの場面をオフライン練習：QR決済と200元分割、12306パスポート改札、中国語メニュー、配車下4桁、空港免税と偽サイト回避。",
        ko = "출국 전 오프라인 5단계 리허설: QR 결제·200위안 분할, 12306 여권 개찰구, 중국어 메뉴, 차량 끝 4자리, 공항 즉시 환급·가짜 사이트 차단.",
        fr = "Entraînez-vous hors ligne sur 5 situations clés : QR + partage 200 ¥, portique 12306, menu chinois, code 4 chiffres VTC et détaxe aéroport.",
        es = "Practica 5 momentos reales sin conexión: pago QR + división ¥200, puerta 12306, menú chino, 4 dígitos VTC y reembolso fiscal.",
        ru = "Отрепетируйте 5 реальных ситуаций офлайн: QR-оплата и ¥200, турникет 12306 по паспорту, китайское меню, код такси и такс-фри.",
        de = "Übe 5 echte China-Momente offline: QR-Zahlung + ¥200-Split, 12306-Reisepass-Gate, Menü-Check, Ride-Endziffern & Flughafen-Steuer.",
    )

    fun disclaimer(l: G2CLocale): String = G2CCopy.pick(
        l,
        en = ChinaSimConstants.DISCLAIMER_EN,
        zh = "教学模拟演练 — 与支付宝、微信、高德、12306 无官方关联（Educational Simulation — Not affiliated with Alipay, WeChat, Amap, or 12306.）",
        ja = "教育用シミュレーション — Alipay、WeChat、Amap、12306とは無関係です。",
        ko = "교육용 시뮬레이션 — Alipay, WeChat, Amap, 12306과 제휴 관계가 아닙니다.",
        fr = "Simulation éducative — Non affiliée à Alipay, WeChat, Amap ou 12306.",
        es = "Simulación educativa — No afiliada a Alipay, WeChat, Amap ni 12306.",
        ru = "Учебная симуляция — Не связана с Alipay, WeChat, Amap или 12306.",
        de = "Lern-Simulation — Nicht verbunden mit Alipay, WeChat, Amap oder 12306.",
    )

    fun modeLabel(mode: ChinaSimMode, l: G2CLocale): String = when (mode) {
        ChinaSimMode.FULL_FIVE -> G2CCopy.pick(
            l, "Full 5 Levels", "完整 5 关", "全5ステージ", "전체 5단계", "5 niveaux", "5 niveles", "Все 5 уровней", "Alle 5 Level",
        )
        ChinaSimMode.QUICK_FOUR -> G2CCopy.pick(
            l, "Quick 4 Levels", "核心 4 关", "主要4ステージ", "핵심 4단계", "4 essentiels", "4 clave", "4 базовых", "4 Kern-Level",
        )
    }

    fun levelTitle(level: ChinaSimLevel, l: G2CLocale): String = when (level) {
        ChinaSimLevel.PAY_SCAN -> G2CCopy.pick(
            l, "1. QR Pay & ¥200 Split", "1. 早餐扫码与 ¥200 拆单", "1. 屋台QR決済＆200元分割", "1. QR 결제·200위안 분할",
            "1. Paiement QR & 200 ¥", "1. Pago QR y ¥200", "1. QR-оплата и ¥200", "1. QR-Zahlung & ¥200-Split",
        )
        ChinaSimLevel.HSR_GATE -> G2CCopy.pick(
            l, "2. 12306 Passport Gate", "2. 高铁 12306 护照过闸", "2. 12306パスポート改札", "2. 12306 여권 개찰구",
            "2. Portique TGV 12306", "2. Puerta 12306 pasaporte", "2. Турникет 12306", "2. 12306 Reisepass-Gate",
        )
        ChinaSimLevel.MENU_DECODE -> G2CCopy.pick(
            l, "3. Chinese Menu & Allergy", "3. 桌码避坑与忌口卡", "3. 中国語メニュー＆アレルギー", "3. 중국어 메뉴·알레르기",
            "3. Menu QR & Allergies", "3. Menú QR y alergias", "3. Китайское меню и аллергия", "3. Menü & Allergiekarte",
        )
        ChinaSimLevel.RIDE_CODE -> G2CCopy.pick(
            l, "4. Ride Tail-4 & Plate", "4. 网约车尾号与车牌", "4. 配車下4桁＆ナンバー", "4. 차량 끝 4자리·번호판",
            "4. Code VTC & plaque", "4. Código VTC y matrícula", "4. Код такси и номер", "4. Ride-Endziffern & Kennzeichen",
        )
        ChinaSimLevel.AIRPORT_NIA -> G2CCopy.pick(
            l, "5. Tax Refund & Fake NIA", "5. 机场退税与防假 NIA", "5. 空港免税＆偽NIA回避", "5. 공항 환급·가짜 NIA",
            "5. Détaxe & faux NIA", "5. Reembolso y NIA falso", "5. Такс-фри и фейк NIA", "5. Steuer & Fake-NIA",
        )
    }

    fun prompt(level: ChinaSimLevel, subStep: Int, l: G2CLocale): String = when (level) {
        ChinaSimLevel.PAY_SCAN -> if (subStep == 0) {
            G2CCopy.pick(
                l,
                "Step 1/2: Pay ¥28 via QR scan at the steamed bun stall.",
                "第 1/2 步：在小笼包早餐摊扫码支付 ¥28。",
                "1/2：小籠包屋台で ¥28 をQR決済しましょう。",
                "1/2단계: 샤오롱바오 노점에서 ¥28를 QR로 결제하세요.",
                "Étape 1/2 : Payez 28 ¥ par QR code au stand.",
                "Paso 1/2: Paga ¥28 con QR en el puesto.",
                "Шаг 1/2: Оплатите ¥28 по QR-коду в лавке.",
                "Schritt 1/2: Zahle ¥28 per QR-Code am Stand.",
            )
        } else {
            G2CCopy.pick(
                l,
                "Step 2/2: Next purchase is ¥240 (> ¥200 adds 3% foreign-card fee). How do you save ¥7.20?",
                "第 2/2 步：下一笔 ¥240 触发外卡超 ¥200 3% 手续费，如何省下 ¥7.20？",
                "2/2：次の会計は ¥240（200元超で3%手数料）。¥7.20を節約するには？",
                "2/2단계: 다음 결제는 ¥240(200위안 초과 3% 수수료). ¥7.20을 절약하려면?",
                "Étape 2/2 : Achat de 240 ¥ (> 200 ¥ = 3 %). Comment économiser 7,20 ¥ ?",
                "Paso 2/2: Siguiente compra ¥240 (> ¥200 cobra 3 %). ¿Cómo ahorras ¥7.20?",
                "Шаг 2/2: Следующий чек ¥240 (> ¥200 комиссия 3%). Как сэкономить ¥7.20?",
                "Schritt 2/2: Nächster Kauf ¥240 (> ¥200 = 3 % Gebühr). Wie sparst du ¥7,20?",
            )
        }
        ChinaSimLevel.HSR_GATE -> if (subStep == 0) {
            G2CCopy.pick(
                l,
                "Step 1/2: 12 min before departure. Choose the gate lane for a foreign passport.",
                "第 1/2 步：距发车 12 分钟，手持外籍护照选择哪条检票通道？",
                "1/2：発車12分前。外国パスポート用の改札レーンを選んでください。",
                "1/2단계: 출발 12분 전. 외국인 여권용 개찰구 레인을 고르세요.",
                "Étape 1/2 : 12 min avant départ. Choisissez la file passeport étranger.",
                "Paso 1/2: Faltan 12 min. Elige el carril para pasaporte extranjero.",
                "Шаг 1/2: 12 мин до отправления. Выберите проход для иностранного паспорта.",
                "Schritt 1/2: 12 Min. bis Abfahrt. Wähle die Reisepass-Spur.",
            )
        } else {
            G2CCopy.pick(
                l,
                "Step 2/2: Ticket says Car 04 · Green Marker (绿色地标). Pick the platform color.",
                "第 2/2 步：车票显示 04 车厢 · 绿色地标，点选对应的站台颜色。",
                "2/2：04号車・緑マーカー（绿色地标）。一致するホーム色を選択。",
                "2/2단계: 04호차 · 초록 표시(绿色地标). 일치하는 승강장 색상을 누르세요.",
                "Étape 2/2 : Voiture 04 · Repère Vert (绿色地标). Touchez la bonne couleur.",
                "Paso 2/2: Coche 04 · Marcador Verde (绿色地标). Elige el color correcto.",
                "Шаг 2/2: Вагон 04 · Зелёная метка (绿色地标). Выберите цвет на платформе.",
                "Schritt 2/2: Wagen 04 · Grüne Markierung (绿色地标). Wähle die Farbe.",
            )
        }
        ChinaSimLevel.MENU_DECODE -> if (subStep == 0) {
            G2CCopy.pick(
                l,
                "Step 1/2: Activate Lio Lens, uncheck the default ¥8 tea/tissue fee, and avoid peanuts & lard.",
                "第 1/2 步：开启 Lio 镜头译码，取消默认 ¥8 茶位纸巾费，避开花生与猪油。",
                "1/2：Lioレンズをオンにし、¥8席料を外してピーナッツ・ラードを避けましょう。",
                "1/2단계: Lio 렌즈를 켜고 ¥8 비용을 해제한 뒤 땅콩·돼지기름을 피하세요.",
                "Étape 1/2 : Activez Lio Lens, retirez les 8 ¥ et évitez arachides et saindoux.",
                "Paso 1/2: Activa Lio Lens, quita los ¥8 y evita cacahuetes y manteca.",
                "Шаг 1/2: Включите Lio Lens, снимите ¥8 и избегайте арахиса и смальца.",
                "Schritt 1/2: Aktiviere Lio Lens, wähle ¥8 ab und meide Erdnüsse & Schmalz.",
            )
        } else {
            G2CCopy.pick(
                l,
                "Step 2/2: Present your pure Simplified Chinese BrightFace allergy card to staff.",
                "第 2/2 步：向服务员出示纯简体中文大字 BrightFace 忌口卡。",
                "2/2：簡体字中国語のみのBrightFaceアレルギーカードを店員に提示。",
                "2/2단계: 직원에게 순수 간체 중국어 BrightFace 알레르기 카드를 보여 주세요.",
                "Étape 2/2 : Montrez votre carte allergie BrightFace en chinois simplifié pur.",
                "Paso 2/2: Muestra tu tarjeta BrightFace en chino simplificado puro.",
                "Шаг 2/2: Покажите официанту карту BrightFace на чистом китайском.",
                "Schritt 2/2: Zeige dem Personal deine rein chinesische BrightFace-Karte.",
            )
        }
        ChinaSimLevel.RIDE_CODE -> if (subStep == 0) {
            G2CCopy.pick(
                l,
                "Step 1/2: Driver asks “尾号多少？” (Last 4 digits?). Virtual phone ends in 7392.",
                "第 1/2 步：司机问「尾号多少？」，点选虚拟训练手机号后 4 位（7392）。",
                "1/2：運転手が「尾号多少？」と質問。仮想番号の下4桁（7392）を選択。",
                "1/2단계: 기사님이 “尾号多少？” 질문. 가상 번호 끝 4자리(7392)를 누르세요.",
                "Étape 1/2 : Le chauffeur demande « 尾号多少？ ». Numéro virtuel : ***-7392.",
                "Paso 1/2: El conductor pregunta «尾号多少？». Tu número virtual termina en 7392.",
                "Шаг 1/2: Водитель спрашивает «尾号多少？». Учебный номер оканчивается на 7392.",
                "Schritt 1/2: Fahrer fragt „尾号多少？“. Übungsnummer endet auf 7392.",
            )
        } else {
            G2CCopy.pick(
                l,
                "Step 2/2: Confirm the exact license plate before boarding (Assigned: 沪A·D8829).",
                "第 2/2 步：上车前核对派单虚拟车牌（沪A·D8829）。",
                "2/2：乗車前に一致するナンバープレートを照合（配車：沪A·D8829）。",
                "2/2단계: 탑승 전 배정 번호판과 일치하는 차를 선택하세요 (沪A·D8829).",
                "Étape 2/2 : Confirmez la plaque exacte avant de monter (沪A·D8829).",
                "Paso 2/2: Confirma la matrícula exacta antes de subir (沪A·D8829).",
                "Шаг 2/2: Сверьте точный номер машины перед посадкой (沪A·D8829).",
                "Schritt 2/2: Bestätige das exakte Kennzeichen vor dem Einstieg (沪A·D8829).",
            )
        }
        ChinaSimLevel.AIRPORT_NIA -> if (subStep == 0) {
            G2CCopy.pick(
                l,
                "Step 1/2: Pick the genuine China Digital Arrival Card portal.",
                "第 1/2 步：选择正规免费的中国官方 NIA 电子入境卡渠道。",
                "1/2：正規の公式NIA電子入国カード窓口を選んでください。",
                "1/2단계: 공식 무료 NIA 전자 입국카드 경로를 선택하세요.",
                "Étape 1/2 : Choisissez le vrai portail de carte d’arrivée NIA.",
                "Paso 1/2: Elige el portal oficial de la tarjeta digital NIA.",
                "Шаг 1/2: Выберите официальный портал карты прибытия NIA.",
                "Schritt 1/2: Wähle das echte offizielle NIA-Einreiseportal.",
            )
        } else {
            G2CCopy.pick(
                l,
                "Step 2/2: For Instant Refund in Store (即买即退), what is mandatory at departure?",
                "第 2/2 步：市区办理「即买即退」后，离境前必须完成哪一步核销？",
                "2/2：即時免税（即買即退）利用後、出国前に必須の手続きは？",
                "2/2단계: 즉시 환급(即买即退) 이용 후 출국 전 필수 절차는?",
                "Étape 2/2 : Avec la détaxe instantanée (即买即退), quelle étape est obligatoire ?",
                "Paso 2/2: Con reembolso instantáneo (即买即退), ¿qué paso es obligatorio?",
                "Шаг 2/2: При мгновенном такс-фри (即买即退) что обязательно до вылета?",
                "Schritt 2/2: Bei Sofort-Steuererstattung (即买即退): Was ist vor Abflug Pflicht?",
            )
        }
    }

    fun feedback(code: ChinaSimFeedbackCode, l: G2CLocale): String = when (code) {
        ChinaSimFeedbackCode.READY -> G2CCopy.pick(
            l, "Choose an action to start.", "点击选项开始第 1 关。", "ボタンを選んで開始。", "버튼을 눌러 시작하세요.",
            "Choisissez une action.", "Elige una opción.", "Выберите действие.", "Wähle eine Aktion.",
        )
        ChinaSimFeedbackCode.PAY_28_PAID -> G2CCopy.pick(
            l, "¥28 paid! Watch the ¥200 threshold next.", "¥28 支付成功！下一笔注意 ¥200 门槛。", "¥28決済完了！次は200元ルール。", "¥28 결제 완료! 다음 200위안 주의.",
            "28 ¥ payés ! Attention au seuil 200 ¥.", "¡¥28 pagados! Vigila los ¥200.", "¥28 оплачены! Впереди порог ¥200.", "¥28 bezahlt! Gleich ¥200-Grenze.",
        )
        ChinaSimFeedbackCode.PAY_CASH_NO_CHANGE -> G2CCopy.pick(
            l, "Small stalls lack change for ¥100. Try QR!", "小摊找不开百元现金，试试扫码！", "屋台は100元お釣り不足。QRで！", "노점은 ¥100 거스름돈 부족! QR 결제!",
            "Peu de monnaie sur 100 ¥ : utilisez QR !", "Sin cambio para ¥100. ¡Usa QR!", "Нет сдачи со 100 ¥. Выберите QR!", "Kein Wechselgeld für ¥100. QR nutzen!",
        )
        ChinaSimFeedbackCode.PAY_SPLIT_SAVED_FEE -> G2CCopy.pick(
            l, "Bonus! Split ¥120 + ¥120 saved ¥7.20 (0% fee).", "彩蛋解锁！拆单省下 ¥7.20 手续费！", "ボーナス！分割で¥7.20節約！", "보너스! 분할 결제로 ¥7.20 절약!",
            "Bonus ! 120 + 120 ¥ économise 7,20 ¥.", "¡Bono! Dividir ahorró ¥7.20.", "Бонус! Разделение сэкономило ¥7.20.", "Bonus! Teilen sparte ¥7,20 Gebühr.",
        )
        ChinaSimFeedbackCode.PAY_240_FEE_TRAP -> G2CCopy.pick(
            l, "Over ¥200 incurs 3% fee (¥7.20). Split it!", "超 ¥200 收 3%（¥7.20），拆成两笔付！", "200元超一括は3%（¥7.20）。分割を！", "200위안 초과 3%(¥7.20)! 분할하세요.",
            "> 200 ¥ = 3 % (7,20 ¥). Divisez !", "> ¥200 cobra 3 % (¥7.20). ¡Divide!", "> ¥200 комиссия 3% (¥7.20). Разбейте!", "> ¥200 kostet 3 % (¥7,20). Aufteilen!",
        )
        ChinaSimFeedbackCode.HSR_PASSPORT_GATE_OK -> G2CCopy.pick(
            l, "Passport lane cleared! Match Car 04 color.", "外籍护照过闸成功！找 04 车厢地标。", "改札通過！04号車の色を選びましょう。", "개찰구 통과! 04호차 색상을 찾으세요.",
            "Portique franchi ! Trouvez la couleur.", "¡Puerta superada! Busca el color.", "Турникет пройден! Найдите цвет вагона.", "Gate passiert! Finde die Wagenfarbe.",
        )
        ChinaSimFeedbackCode.HSR_MAINLAND_ID_BLOCKED -> G2CCopy.pick(
            l, "Blocked! Mainland ID gate rejects foreign passports.", "红叉拦截！身份证闸机刷不了外籍护照。", "不可！身分証ゲートは外国パスポート非対応。", "불가! 신분증 게이트는 외국인 여권 불가.",
            "Refusé ! Passez par le couloir passeport.", "¡Bloqueado! Usa el carril de pasaporte.", "Отказ! Используйте паспортный проход.", "Gesperrt! Nutze die Reisepass-Spur.",
        )
        ChinaSimFeedbackCode.HSR_CAR04_BOARDED -> G2CCopy.pick(
            l, "Boarded Car 04 at the Green marker!", "找准 04 车厢绿色地标，顺利登车！", "緑マーカーの04号車から乗車完了！", "초록 04호차 위치에서 안전 탑승!",
            "Embarqué Voiture 04 au repère Vert !", "¡Subiste al Coche 04 en Verde!", "Успешная посадка в вагон 04 (зелёный)!", "Wagen 04 an grüner Markierung erreicht!",
        )
        ChinaSimFeedbackCode.HSR_WRONG_COLOR_ZONE -> G2CCopy.pick(
            l, "Wrong color — Car 04 matches Green (绿色).", "颜色不对，04 车厢对应绿色地标。", "色違い！04号車は緑（绿色）です。", "색상 불일치 — 04호차는 초록(绿色)!",
            "Mauvaise couleur — Voiture 04 = Vert.", "Color incorrecto — Coche 04 es Verde.", "Не тот цвет — вагон 04 зелёный (绿色).", "Falsche Farbe — Wagen 04 ist Grün.",
        )
        ChinaSimFeedbackCode.MENU_LENS_REVEALED -> G2CCopy.pick(
            l, "Lio Lens revealed allergens & ¥8 tea fee.", "Lio 译码已标出致敏食材与 ¥8 杂费。", "Lioレンズでアレルゲンと¥8席料を検出。", "Lio 렌즈가 알레르기와 ¥8 요금을 표시.",
            "Lio Lens a révélé allergènes et 8 ¥.", "Lio Lens mostró alérgenos y cargo ¥8.", "Lio Lens показала аллергены и ¥8.", "Lio Lens zeigte Allergene & ¥8 Gebühr.",
        )
        ChinaSimFeedbackCode.MENU_TEA_FEE_REMOVED -> G2CCopy.pick(
            l, "Optional ¥8 tea/tissue fee unchecked!", "已取消 ¥8 茶位纸巾费，选择安全菜品！", "¥8席料を解除！安全な料理を選択。", "¥8 비용 해제! 안전한 메뉴를 고르세요.",
            "Frais 8 ¥ retirés ! Choisissez le plat sûr.", "Cargo de ¥8 quitado. ¡Elige el plato seguro!", "Доплата ¥8 снята! Выберите безопасное блюдо.", "¥8-Gebühr entfernt! Wähle sicheres Gericht.",
        )
        ChinaSimFeedbackCode.MENU_TEA_FEE_RESTORED -> G2CCopy.pick(
            l, "¥8 fee checked again — uncheck before ordering.", "¥8 杂费又勾上了，记得取消。", "¥8席料が再オン。外してください。", "¥8가 다시 체크됨 — 해제하세요.",
            "8 ¥ recochés — décochez avant de commander.", "¥8 marcado otra vez — desmárcalo.", "¥8 снова включены — снимите галочку.", "¥8 wieder aktiv — bitte abwählen.",
        )
        ChinaSimFeedbackCode.MENU_USE_LENS_FIRST -> G2CCopy.pick(
            l, "Turn on Lio Lens before guessing blind!", "先开启 Lio 镜头译码，不要盲选！", "まずLioレンズをオンにしましょう！", "먼저 Lio 렌즈를 켜서 확인하세요!",
            "Activez Lio Lens avant de choisir !", "¡Activa Lio Lens primero!", "Сначала включите Lio Lens!", "Aktiviere zuerst Lio Lens!",
        )
        ChinaSimFeedbackCode.MENU_PEANUT_TRAP -> G2CCopy.pick(
            l, "Allergy alert! Contains peanuts.", "过敏预警！该菜含花生与花生酱。", "アレルギー警告！ピーナッツ含有。", "알레르기 경고! 땅콩 포함.",
            "Alerte allergie ! Contient arachides.", "¡Alerta! Contiene cacahuetes.", "Аллергия! Содержит арахис.", "Allergie! Enthält Erdnüsse.",
        )
        ChinaSimFeedbackCode.MENU_LARD_TRAP -> G2CCopy.pick(
            l, "Allergy alert! Cooked with pork lard.", "过敏预警！该菜使用猪油。", "アレルギー警告！ラード使用。", "알레르기 경고! 돼지기름 포함.",
            "Alerte allergie ! Contient saindoux.", "¡Alerta! Contiene manteca de cerdo.", "Аллергия! Содержит свиной жир.", "Allergie! Enthält Schweineschmalz.",
        )
        ChinaSimFeedbackCode.MENU_TEA_FEE_STILL_CHECKED -> G2CCopy.pick(
            l, "Uncheck the optional ¥8 tea fee first!", "先取消默认勾选的 ¥8 茶位纸巾费！", "先に¥8席料を外しましょう！", "먼저 ¥8 선택 비용을 해제하세요!",
            "Décochez d’abord les 8 ¥ optionnels !", "¡Desmarca primero los ¥8 opcionales!", "Сначала снимите ¥8 за салфетки!", "Wähle zuerst die ¥8-Gebühr ab!",
        )
        ChinaSimFeedbackCode.MENU_SAFE_ORDER_READY -> G2CCopy.pick(
            l, "Safe dish picked! Show your Chinese card.", "选菜避坑成功！出示纯中文忌口卡。", "安全な料理を選択！中国語カードを提示。", "안전 메뉴 선택! 중국어 카드를 보여 주세요.",
            "Plat sûr choisi ! Montrez la carte chinoise.", "¡Plato seguro! Muestra la tarjeta china.", "Блюдо выбрано! Покажите китайскую карту.", "Sicheres Gericht! Zeige die chinesische Karte.",
        )
        ChinaSimFeedbackCode.MENU_BRIGHTFACE_SHOWN -> G2CCopy.pick(
            l, "Pure Chinese card clearly read by staff!", "服务员已清晰确认纯中文忌口卡！", "純中国語カードを店員が確認しました！", "직원이 순수 중국어 카드를 확인했습니다!",
            "Carte en chinois pur bien comprise !", "¡Tarjeta china leída con claridad!", "Персонал понял китайскую карту!", "Chinesische Karte klar verstanden!",
        )
        ChinaSimFeedbackCode.RIDE_TAIL4_MATCHED -> G2CCopy.pick(
            l, "Tail-4 7392 matched! Check plate next.", "尾号 7392 正确！接着核对车牌。", "下4桁7392一致！ナンバー照合へ。", "끝 4자리 7392 일치! 번호판 확인.",
            "Code 7392 validé ! Vérifiez la plaque.", "¡7392 correcto! Revisa la matrícula.", "Код 7392 верный! Сверьте номер.", "Code 7392 stimmt! Prüfe Kennzeichen.",
        )
        ChinaSimFeedbackCode.RIDE_TAIL4_MISMATCH -> G2CCopy.pick(
            l, "Mismatch — virtual phone ends in 7392.", "尾号不对，虚拟手机号后 4 位是 7392。", "不一致 — 仮想番号下4桁は 7392。", "불일치 — 가상 번호 끝 4자리는 7392.",
            "Incorrect — numéro virtuel : 7392.", "No coincide — termina en 7392.", "Неверно — учебный код 7392.", "Falsch — Übungsnummer endet auf 7392.",
        )
        ChinaSimFeedbackCode.RIDE_PLATE_VERIFIED -> G2CCopy.pick(
            l, "Plate 沪A·D8829 verified! Smooth pickup.", "车牌 沪A·D8829 无误，顺利上车！", "沪A·D8829 照合完了！乗車成功。", "沪A·D8829 확인 완료! 탑승 성공.",
            "Plaque 沪A·D8829 vérifiée !", "¡Matrícula 沪A·D8829 confirmada!", "Номер 沪A·D8829 подтверждён!", "Kennzeichen 沪A·D8829 bestätigt!",
        )
        ChinaSimFeedbackCode.RIDE_PLATE_MISMATCH -> G2CCopy.pick(
            l, "Wrong plate — assigned car is 沪A·D8829.", "车牌有误，派单车牌是 沪A·D8829。", "番号違い — 配車は 沪A·D8829 です。", "번호판 오류 — 배정 차량은 沪A·D8829.",
            "Mauvaise plaque — attendue : 沪A·D8829.", "Matrícula incorrecta — es 沪A·D8829.", "Не тот номер — нужен 沪A·D8829.", "Falsches Kennzeichen — 沪A·D8829.",
        )
        ChinaSimFeedbackCode.NIA_OFFICIAL_FREE_OK -> G2CCopy.pick(
            l, "Official NIA arrival card is always ¥0 free!", "官方 NIA 入境卡永远 100% 免费！", "公式NIA入国カードは常に無料です！", "공식 NIA 입국카드는 항상 무료입니다!",
            "Le portail officiel NIA est toujours gratuit !", "¡La tarjeta oficial NIA siempre es gratis!", "Официальная карта NIA всегда бесплатна!", "Die offizielle NIA-Karte ist immer gratis!",
        )
        ChinaSimFeedbackCode.NIA_FAKE_PAID_PHISHING -> G2CCopy.pick(
            l, "Phishing trap! Never pay $49 for NIA.", "钓鱼网站！切勿付 $49 办免费入境卡。", "フィッシング注意！$49偽サイトは危険。", "피싱 주의! 무료 양식에 $49 결제 금지.",
            "Phishing ! Ne payez jamais 49 $.", "¡Phishing! Nunca pagues $49 por NIA.", "Фишинг! Не платите $49 за NIA.", "Phishing! Zahle nie $49 für NIA.",
        )
        ChinaSimFeedbackCode.NIA_TERMINAL_TOUT -> G2CCopy.pick(
            l, "Avoid hallway touts — official portals are free.", "远离航站楼拉客，官方通道免费。", "非公式の客引きは避けましょう。", "비공식 호객꾼은 피하세요.",
            "Évitez les rabatteurs non officiels.", "Evita intermediarios no oficiales.", "Избегайте неофициальных зазывал.", "Meide inoffizielle Vermittler.",
        )
        ChinaSimFeedbackCode.TAX_CUSTOMS_VERIFIED -> G2CCopy.pick(
            l, "Customs cleared! Card pre-auth released.", "海关验核完成！信用卡预授权解除。", "税関確認完了！仮押さえ解除。", "세관 검수 완료! 카드 가승인 해제.",
            "Douane validée ! Empreinte libérée.", "¡Aduanas ok! Preautorización liberada.", "Таможня пройдена! Холд снят.", "Zoll geprüft! Vorautorisierung frei.",
        )
        ChinaSimFeedbackCode.TAX_CLAWBACK_TRAP -> G2CCopy.pick(
            l, "Skipping Customs causes full tax clawback!", "跳过海关会导致信用卡被扣回退税款！", "税関省略はカード再請求の原因に！", "세관 생략 시 환급액이 재청구됩니다!",
            "Sans douane, la détaxe est prélevée !", "¡Sin Aduanas te cobrarán el reembolso!", "Без таможни сумму спишут с карты!", "Ohne Zoll wird die Erstattung abgebucht!",
        )
        ChinaSimFeedbackCode.TAX_CHECKED_BAG_TRAP -> G2CCopy.pick(
            l, "Customs must inspect BEFORE bag drop!", "必须先过海关查验密封品，再托运！", "荷物を預ける前に税関確認が必須！", "수하물 위탁 전에 세관 검수가 필수!",
            "Contrôle douanier AVANT dépôt bagages !", "¡Inspección de Aduanas ANTES de facturar!", "Таможня осматривает ДО сдачи багажа!", "Zoll prüft VOR der Gepäckaufgabe!",
        )
    }

    fun completedHeading(l: G2CLocale): String = G2CCopy.pick(
        l,
        en = "China Ready Clearance Unlocked!",
        zh = "恭喜通关 5 分钟中国生存演练！",
        ja = "China Ready 認定クリア！",
        ko = "China Ready 패스 달성!",
        fr = "Passeport China Ready débloqué !",
        es = "¡Sello China Ready desbloqueado!",
        ru = "Штамп China Ready открыт!",
        de = "China Ready freigeschaltet!",
    )

    fun shareButton(l: G2CLocale): String = G2CCopy.pick(
        l,
        en = "Share China Ready Challenge",
        zh = "分享 China Ready 通关成绩",
        ja = "China Ready 認定を共有",
        ko = "China Ready 결과 공유",
        fr = "Partager le défi China Ready",
        es = "Compartir reto China Ready",
        ru = "Поделиться результатом China Ready",
        de = "China-Ready-Ergebnis teilen",
    )

    fun audioToggle(enabled: Boolean, l: G2CLocale): String = if (enabled) {
        G2CCopy.pick(l, "Audio: On", "语音：开", "音声：オン", "음성: 켜짐", "Audio : Oui", "Audio: Sí", "Звук: Вкл", "Audio: An")
    } else {
        G2CCopy.pick(l, "Muted", "语音：关", "ミュート", "음소거", "Muet", "Silencio", "Без звука", "Stumm")
    }

    fun playVoice(l: G2CLocale): String = G2CCopy.pick(
        l, "Play", "播放", "再生", "재생", "Écouter", "Escuchar", "Слушать", "Abspielen",
    )

    fun playAgain(l: G2CLocale): String = G2CCopy.pick(
        l, "Play again", "再玩一局", "もう一度挑戦", "다시 도전", "Rejouer", "Jugar de nuevo", "Пройти ещё раз", "Nochmals spielen",
    )

    fun metricLevel(l: G2CLocale): String = G2CCopy.pick(
        l, "Level", "关卡", "段階", "단계", "Niveau", "Nivel", "Этап", "Level",
    )

    fun metricTime(l: G2CLocale): String = G2CCopy.pick(
        l, "Time", "用时", "時間", "시간", "Temps", "Tiempo", "Время", "Zeit",
    )

    fun metricScore(l: G2CLocale): String = G2CCopy.pick(
        l, "Score", "得分", "点数", "점수", "Score", "Puntos", "Очки", "Punkte",
    )

    fun metricMistakes(l: G2CLocale): String = G2CCopy.pick(
        l, "Mistakes", "失误", "ミス", "실수", "Erreurs", "Errores", "Ошибки", "Fehler",
    )

    fun l1Pay28(l: G2CLocale): String = G2CCopy.pick(
        l, "Scan QR & Pay ¥28.00", "扫码支付 ¥28.00", "QRスキャンで ¥28.00 支払う", "QR 스캔으로 ¥28.00 결제",
        "Scanner & payer 28,00 ¥", "Escanear QR y pagar ¥28.00", "Оплатить ¥28.00 по QR", "QR scannen & ¥28,00 zahlen",
    )

    fun l1TryCash(l: G2CLocale): String = G2CCopy.pick(
        l, "Hand ¥100 Cash Note", "递出 ¥100 现金大钞", "¥100 紙幣を差し出す", "¥100 지폐로 결제 시도",
        "Tendre un billet de 100 ¥", "Dar billete de ¥100", "Дать купюру ¥100", "¥100-Bargeldschein reichen",
    )

    fun l1Split240(l: G2CLocale): String = G2CCopy.pick(
        l, "Split ¥120 + ¥120 (Save ¥7.20 · 0%)", "拆成 ¥120 + ¥120（省 ¥7.20 · 0%）",
        "¥120＋¥120に分割（¥7.20節約・0%）", "¥120 + ¥120 분할 (¥7.20 절약 · 0%)",
        "Diviser 120 + 120 ¥ (Économie 7,20 ¥)", "Dividir ¥120 + ¥120 (Ahorra ¥7.20)",
        "Разбить ¥120 + ¥120 (Экономия ¥7.20)", "¥120 + ¥120 teilen (¥7,20 sparen)",
    )

    fun l1Single240(l: G2CLocale): String = G2CCopy.pick(
        l, "Pay ¥240 at once (¥7.20 fee)", "单笔付 ¥240（承担 ¥7.20 手续费）",
        "¥240を一括決済（手数料¥7.20）", "¥240 한 번에 결제 (¥7.20 수수료)",
        "Payer 240 ¥ en une fois (7,20 ¥ frais)", "Pagar ¥240 de una vez (¥7.20 comisión)",
        "Оплатить ¥240 сразу (Комиссия ¥7.20)", "¥240 auf einmal zahlen (¥7,20 Gebühr)",
    )

    fun l2MainlandIdLane(l: G2CLocale): String = G2CCopy.pick(
        l, "Mainland ID Auto-Lane (Blocked)", "二代身份证自助通道（禁入）",
        "中国身分証自動ゲート（不可）", "중국 신분증 자동 레인 (불가)",
        "Couloir ID chinois (Refusé)", "Carril DNI chino (Bloqueado)",
        "Автотурникет ID КНР (Не пустит)", "Festland-Ausweis-Spur (Gesperrt)",
    )

    fun l2PassportLane(l: G2CLocale): String = G2CCopy.pick(
        l, "Manual / Foreign Passport Lane", "人工 / 外籍护照识别通道",
        "有人 / 外国パスポートレーン", "유인 / 외국인 여권 레인",
        "Couloir manuel / passeport", "Carril manual / pasaporte",
        "Ручной / паспортный проход", "Personal- / Reisepass-Spur",
    )

    fun platformColorLabel(color: PlatformColor, l: G2CLocale): String = when (color) {
        PlatformColor.BLUE -> G2CCopy.pick(l, "Blue (蓝色)", "蓝色地标", "青 (蓝色)", "파랑 (蓝色)", "Bleu (蓝色)", "Azul (蓝色)", "Синий (蓝色)", "Blau (蓝色)")
        PlatformColor.YELLOW -> G2CCopy.pick(l, "Yellow (黄色)", "黄色地标", "黄 (黄色)", "노랑 (黄色)", "Jaune (黄色)", "Amarillo (黄色)", "Жёлтый (黄色)", "Gelb (黄色)")
        PlatformColor.GREEN -> G2CCopy.pick(l, "Green (绿色)", "绿色地标", "緑 (绿色)", "초록 (绿色)", "Vert (绿色)", "Verde (绿色)", "Зелёный (绿色)", "Grün (绿色)")
        PlatformColor.PURPLE -> G2CCopy.pick(l, "Purple (紫色)", "紫色地标", "紫 (紫色)", "보라 (紫色)", "Violet (紫色)", "Morado (紫色)", "Фиолетовый (紫色)", "Lila (紫色)")
        PlatformColor.ORANGE -> G2CCopy.pick(l, "Orange (橙色)", "橙色地标", "橙 (橙色)", "주황 (橙色)", "Orange (橙色)", "Naranja (橙色)", "Оранжевый (橙色)", "Orange (橙色)")
    }

    fun l3LensButton(active: Boolean, l: G2CLocale): String = if (active) {
        G2CCopy.pick(
            l, "Lio Lens Active — Allergens & Fees Highlighted", "Lio 译码已开 — 致敏食材与杂费已高亮",
            "Lioレンズ稼働中 — 注意項目を表示", "Lio 렌즈 켜짐 — 알레르기·요금 표시됨",
            "Lio Lens actif — Allergènes signalés", "Lio Lens activo — Alérgenos visibles",
            "Lio Lens активна — аллергены выделены", "Lio Lens aktiv — Allergene markiert",
        )
    } else {
        G2CCopy.pick(
            l, "Activate Lio Lens Decode", "开启 Lio 镜头译码", "Lioレンズでメニュー解読", "Lio 렌즈 번역 켜기",
            "Activer Lio Lens", "Activar Lio Lens", "Включить Lio Lens", "Lio Lens aktivieren",
        )
    }

    fun l3TeaFeeToggle(l: G2CLocale): String = G2CCopy.pick(
        l, "Pre-checked: 茶位纸巾费 ¥8 (Uncheck optional fee)", "默认勾选：茶位纸巾费 ¥8（取消勾选省 ¥8）",
        "初期選択：茶位纸巾费 ¥8（任意料金を解除）", "기본 선택됨: 茶位纸巾费 ¥8 (선택 비용 해제)",
        "Pré-coché : 茶位纸巾费 8 ¥ (Décochez)", "Preseleccionado: 茶位纸巾费 ¥8 (Desmarca)",
        "Выбрано: 茶位纸巾费 ¥8 (Снимите галочку)", "Vorausgewählt: 茶位纸巾费 ¥8 (Abwählen)",
    )

    fun l3DishDecoded(dishIndex: Int, l: G2CLocale): String = when (dishIndex) {
        0 -> G2CCopy.pick(
            l, "担担面 — Contains Peanuts", "担担面 — 含花生碎/花生酱（避开）",
            "担担面 — ピーナッツ含有（危険）", "担担面 — 땅콩 포함 (위험)",
            "担担面 — Contient arachides", "担担面 — Contiene cacahuetes",
            "担担面 — Содержит арахис", "担担面 — Enthält Erdnüsse",
        )
        1 -> G2CCopy.pick(
            l, "猪油拌饭 — Contains Pork Lard", "猪油拌饭 — 含猪油（避开）",
            "猪油拌饭 — ラード含有（危険）", "猪油拌饭 — 돼지기름 포함 (위험)",
            "猪油拌饭 — Contient saindoux", "猪油拌饭 — Contiene manteca",
            "猪油拌饭 — Содержит свиной жир", "猪油拌饭 — Enthält Schweineschmalz",
        )
        else -> G2CCopy.pick(
            l, "清炒时蔬豆腐煲 — Rapeseed Oil · Safe", "清炒时蔬豆腐煲 — 菜籽油（安全可选）",
            "清炒时蔬豆腐煲 — 菜種油（安全）", "清炒时蔬豆腐煲 — 카놀라유 (안전)",
            "清炒时蔬豆腐煲 — Huile de colza (Sûr)", "清炒时蔬豆腐煲 — Aceite de colza (Seguro)",
            "清炒时蔬豆腐煲 — Рапсовое масло (Безопасно)", "清炒时蔬豆腐煲 — Rapsöl (Sicher)",
        )
    }

    fun l3ShowBrightFace(l: G2CLocale): String = G2CCopy.pick(
        l, "Show Pure Chinese Allergy Card", "一键全屏出示纯中文忌口卡",
        "大きな中国語アレルギーカードを表示", "큰 글씨 중국어 알레르기 카드 보기",
        "Afficher la carte allergie chinoise", "Mostrar tarjeta de alergia en chino",
        "Показать китайскую карту аллергии", "Chinesische Allergiekarte zeigen",
    )

    fun l3BrightFaceConfirm(l: G2CLocale): String = G2CCopy.pick(
        l, "Staff Confirmed — Continue", "服务员已确认 — 下一关", "確認完了 — 次へ", "직원 확인 완료 — 계속",
        "Confirmé — Continuer", "Confirmado — Continuar", "Подтверждено — Далее", "Bestätigt — Weiter",
    )

    fun l5FakePaid(l: G2CLocale): String = G2CCopy.pick(
        l, "china-nia-arrival-fee.org ($49 Fee)", "china-nia-arrival-fee.org（收费 $49）",
        "china-nia-arrival-fee.org（$49 代行）", "china-nia-arrival-fee.org ($49 유료)",
        "china-nia-arrival-fee.org (49 $)", "china-nia-arrival-fee.org ($49)",
        "china-nia-arrival-fee.org ($49 сбор)", "china-nia-arrival-fee.org ($49 Gebühr)",
    )

    fun l5OfficialFree(l: G2CLocale): String = G2CCopy.pick(
        l, "Official NIA Digital Arrival Card (¥0 Free)", "官方 NIA 免费电子入境卡（¥0 免费）",
        "公式NIA電子入国カード（¥0 無料）", "공식 NIA 무료 전자 입국카드 (¥0)",
        "Portail officiel NIA gratuit (0 ¥)", "Portal oficial gratuito NIA (¥0)",
        "Официальный портал NIA (¥0 бесплатно)", "Offizielle kostenlose NIA-Karte (¥0)",
    )

    fun l5TerminalTout(l: G2CLocale): String = G2CCopy.pick(
        l, "Pay $30 cash to hallway helper", "付 $30 现金给航站楼陌生带路人",
        "非公式案内人に$30支払う", "비공식 호객꾼에게 $30 지불",
        "Payer 30 $ à un rabatteur", "Pagar $30 a un intermediario",
        "Заплатить $30 зазывале в терминале", "$30 bar an inoffiziellen Helfer zahlen",
    )

    fun l5CustomsVerify(l: G2CLocale): String = G2CCopy.pick(
        l, "Verify sealed goods at Customs BEFORE bag drop", "托运前带未拆封商品过海关验核盖章",
        "手荷物預け入れ前に未開封品を税関で確認", "수하물 위탁 전 공항 세관에서 미개봉 물품 검수",
        "Faire contrôler en douane AVANT bagages", "Verificar en Aduanas ANTES de facturar",
        "Показать товары таможне ДО сдачи багажа", "Versiegelte Waren VOR Gepäckaufgabe prüfen",
    )

    fun l5PackChecked(l: G2CLocale): String = G2CCopy.pick(
        l, "Check bags first, then ask Customs", "先托运行李再找海关补盖章",
        "先に荷物を預けてから税関で押印依頼", "수하물 먼저 부친 뒤 세관 도장 요청",
        "Enregistrer la valise puis voir la douane", "Facturar la maleta y luego pedir sello",
        "Сдать чемодан, затем просить штамп", "Koffer erst aufgeben, dann zum Zoll",
    )

    fun l5SkipCustoms(l: G2CLocale): String = G2CCopy.pick(
        l, "Skip Customs and board directly", "跳过海关查验直接登机",
        "税関に寄らず搭乗ゲートへ進む", "세관 생략하고 바로 탑승구 이동",
        "Ignorer la douane et embarquer", "Saltar Aduanas e ir a la puerta",
        "Пройти мимо таможни к выходу", "Zoll überspringen und direkt zum Gate",
    )

    fun nicknameLabel(l: G2CLocale): String = G2CCopy.pick(
        l, "Virtual nickname (optional, zero PII)", "虚拟昵称（可选，严禁填真实隐私）",
        "ニックネーム（任意・個人情報不可）", "가상 닉네임 (선택, 개인정보 금지)",
        "Pseudo virtuel (optionnel, zéro PII)", "Apodo virtual (opcional, cero PII)",
        "Виртуальный ник (опц., без PII)", "Virtueller Spitzname (opt., null PII)",
    )

    fun cityLabel(l: G2CLocale): String = G2CCopy.pick(
        l, "Departure or target city", "出发城市或中国首站", "出発都市または目的地", "출발 도시 또는 목적지",
        "Ville de départ ou d’arrivée", "Ciudad de origen o destino", "Город вылета или назначения", "Abflug- oder Zielstadt",
    )

    fun piiBlockedNotice(l: G2CLocale): String = G2CCopy.pick(
        l, "Personal details detected and stripped automatically.", "检测到疑似个人隐私，已自动过滤。",
        "個人情報を検出し自動除外しました。", "개인정보가 감지되어 자동 차단되었습니다.",
        "Données personnelles filtrées automatiquement.", "Datos personales filtrados automáticamente.",
        "Личные данные обнаружены и автоматически скрыты.", "Persönliche Daten erkannt und automatisch entfernt.",
    )
}
