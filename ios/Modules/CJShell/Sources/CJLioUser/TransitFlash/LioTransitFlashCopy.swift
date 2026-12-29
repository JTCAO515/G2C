import Foundation

/// Complete 8-language copy (`en`, `zh-Hans`, `fr-FR`, `ja-JP`, `ru-RU`, `es`, `ko-KR`, `de-DE`)
/// for `#B01 Transit Flash`. Zero binary `.text()`, zero banned backend terms, zero VPN/GFW phrases.
public nonisolated enum LioTransitFlashCopy {
    public static func title(_ language: LioLanguage) -> String {
        language.pick(
            en: "Transit Flash",
            zh: "中转闪电游",
            fr: "Transit Flash",
            ja: "乗継フラッシュ",
            ru: "Транзит-флеш",
            es: "Escala Flash",
            ko: "환승 플래시",
            de: "Transit Flash"
        )
    }

    public static func toolSubtitle(_ language: LioLanguage) -> String {
        language.pick(
            en: "6–24h turnback redline",
            zh: "6–24h 返程红线与微路线",
            fr: "Ligne rouge escale 6–24h",
            ja: "6〜24時間帰路リミット",
            ru: "Лимит возврата 6–24 ч",
            es: "Límite de regreso 6–24h",
            ko: "6–24시간 복귀 마지노선",
            de: "6–24h Rückkehr-Limit"
        )
    }

    public static func introLede(_ language: LioLanguage) -> String {
        language.pick(
            en: "Enter your hub, landing time, and next flight for a safe return redline, luggage lockers, express routes, and a pure-Chinese terminal driver card.",
            zh: "输入中转机场、落地与下程起飞时刻，秒算最晚返程红线、行李寄存点、快线15分钟微路线与纯中文航站楼司机卡。",
            fr: "Indiquez votre hub, votre arrivée et votre prochain vol pour obtenir l’heure limite de retour, les consignes, les micro-circuits et la carte chauffeur.",
            ja: "乗継空港・到着・次便出発を入力して、最遅帰路時刻・手荷物預かり・空港特急15分圏ルート・中国語運転手カードを即計算します。",
            ru: "Укажите хаб, прилёт и следующий вылет — получите лимит возврата, камеры хранения, маршруты у экспресса и карточку водителю.",
            es: "Indica tu aeropuerto, llegada y próximo vuelo para calcular tu hora límite, consignas, microrrutas y tarjeta china para el conductor.",
            ko: "환승 공항, 도착·다음 출발 시각만 입력하면 공항 복귀 마지노선, 수하물 보관, 15분 반경 코스와 중국어 기사 카드를 바로 계산합니다.",
            de: "Gib Drehkreuz, Landung und Weiterflug ein für dein Rückkehr-Limit, Gepäckfächer, Express-Kurztrips und die chinesische Fahrerkarte."
        )
    }

    public static func borderDisclaimer(_ language: LioLanguage) -> String {
        language.pick(
            en: "Temporary entry is decided on site by airport immigration officers. This countdown is a planning estimate, not a flight-punctuality guarantee.",
            zh: "临时入境许可由机场边检现场最终裁量；本倒计时仅为辅助估算，非航班准点或值机放行担保。",
            fr: "L’entrée temporaire dépend de la décision sur place de l’immigration. Ce décompte est une estimation et non une garantie de ponctualité.",
            ja: "一時入国の可否は空港入国審査官の現場判断が最終決定となります。本カウントダウンは目安であり定時運航の保証ではありません。",
            ru: "Решение о временном въезде принимает пограничная служба на месте. Таймер является оценкой и не гарантирует посадку или пунктуальность.",
            es: "La entrada temporal depende de la decisión presencial de inmigración. Esta cuenta atrás es orientativa y no garantiza puntualidad.",
            ko: "임시 입국 허가는 공항 출입국 심사관의 현장 최종 재량입니다. 본 카운트다운은 참고용 추정치이며 정시 탑승을 보장하지 않습니다.",
            de: "Die Einreise entscheiden die Grenzbeamten vor Ort. Dieser Countdown ist eine Planungshilfe und keine Pünktlichkeitsgarantie."
        )
    }

    public static func adrUnbundledNotice(_ language: LioLanguage) -> String {
        language.pick(
            en: "Separate sellers only (ADR-0018): rail, luggage counters, eSIMs, transfers, and lounges are priced independently and never bundled together.",
            zh: "合规拆单说明（ADR-0018）：机场快线、行李寄存、eSIM、接送机与贵宾厅均由各独立服务方单独计价与退改，绝不打包合成总价。",
            fr: "Prestataires séparés uniquement (ADR-0018) : rail, consigne, eSIM, transfert et salon sont tarifés séparément, jamais groupés.",
            ja: "個別表示（ADR-0018）：空港線・手荷物預かり・eSIM・送迎・ラウンジは各事業者が個別に料金設定しており、一括販売は行いません。",
            ru: "Только раздельные услуги (ADR-0018): экспресс, хранение, eSIM, трансфер и залы оплачиваются поставщикам отдельно, без пакетов.",
            es: "Proveedores independientes (ADR-0018): tren, consigna, eSIM, traslado y sala VIP se cotizan por separado, nunca en paquete.",
            ko: "개별 표시 원칙(ADR-0018): 공항철도, 수하물 보관, eSIM, 픽업, 라운지는 각 독립 판매처가 분리 책정하며 묶음 판매하지 않습니다.",
            de: "Nur getrennte Anbieter (ADR-0018): Bahn, Gepäck, eSIM, Transfer und Lounge werden einzeln bepreist und niemals gebündelt."
        )
    }

    public static func hubCityName(_ hub: LioTransitFlashHub, _ language: LioLanguage) -> String {
        switch hub {
        case .pvg:
            return language.pick(en: "Shanghai", zh: "上海", fr: "Shanghai", ja: "上海", ru: "Шанхай", es: "Shanghái", ko: "상하이", de: "Shanghai")
        case .pkx:
            return language.pick(en: "Beijing Daxing", zh: "北京大兴", fr: "Pékin Daxing", ja: "北京大興", ru: "Пекин Дасин", es: "Pekín Daxing", ko: "베이징 다싱", de: "Peking Daxing")
        case .pek:
            return language.pick(en: "Beijing Capital", zh: "北京首都", fr: "Pékin Capital", ja: "北京首都", ru: "Пекин Шоуду", es: "Pekín Capital", ko: "베이징 서우두", de: "Peking Capital")
        case .can:
            return language.pick(en: "Guangzhou", zh: "广州", fr: "Guangzhou", ja: "広州", ru: "Гуанчжоу", es: "Cantón", ko: "광저우", de: "Guangzhou")
        case .tfu:
            return language.pick(en: "Chengdu", zh: "成都", fr: "Chengdu", ja: "成都", ru: "Чэнду", es: "Chengdu", ko: "청두", de: "Chengdu")
        case .hkg:
            return language.pick(en: "Hong Kong", zh: "香港", fr: "Hong Kong", ja: "香港", ru: "Гонконг", es: "Hong Kong", ko: "홍콩", de: "Hongkong")
        }
    }

    public static func inputsHeading(_ language: LioLanguage) -> String {
        language.pick(
            en: "1. Layover setup",
            zh: "1. 中转极简输入",
            fr: "1. Paramètres d’escale",
            ja: "1. 乗継スケジュール入力",
            ru: "1. Параметры стыковки",
            es: "1. Datos de escala",
            ko: "1. 환승 일정 입력",
            de: "1. Zwischenstopp-Daten"
        )
    }

    public static func terminalLabel(_ language: LioLanguage) -> String {
        language.pick(
            en: "Departure terminal",
            zh: "出发航站楼",
            fr: "Terminal de départ",
            ja: "出発ターミナル",
            ru: "Терминал вылета",
            es: "Terminal de salida",
            ko: "출발 터미널",
            de: "Abflugterminal"
        )
    }

    public static func arrivalClockLabel(_ language: LioLanguage) -> String {
        language.pick(
            en: "Landing time",
            zh: "实际落地时间",
            fr: "Heure d’atterrissage",
            ja: "到着時刻",
            ru: "Время прилёта",
            es: "Hora de llegada",
            ko: "도착 시각",
            de: "Landung"
        )
    }

    public static func departureClockLabel(_ language: LioLanguage) -> String {
        language.pick(
            en: "Next departure",
            zh: "下程国际起飞",
            fr: "Prochain départ",
            ja: "次便出発",
            ru: "Следующий вылет",
            es: "Próximo despegue",
            ko: "다음 출발",
            de: "Weiterflug"
        )
    }

    public static func delayStepperLabel(_ minutes: Int, _ language: LioLanguage) -> String {
        language.pick(
            en: "Arrival delay: +\(minutes)m",
            zh: "前序到达延误：+\(minutes) 分钟",
            fr: "Retard arrivée : +\(minutes) min",
            ja: "到着遅延：+\(minutes)分",
            ru: "Задержка прилёта: +\(minutes) мин",
            es: "Retraso de llegada: +\(minutes) min",
            ko: "도착 지연: +\(minutes)분",
            de: "Ankunftsverspätung: +\(minutes) Min."
        )
    }

    public static func transferStepperLabel(_ minutes: Int, _ language: LioLanguage) -> String {
        language.pick(
            en: "Live airport transfer: \(minutes)m",
            zh: "实况单程进城耗时：\(minutes) 分钟",
            fr: "Trajet aéroport : \(minutes) min",
            ja: "空港↔市内片道：\(minutes)分",
            ru: "Дорога в одну сторону: \(minutes) мин",
            es: "Traslado al centro: \(minutes) min",
            ko: "편도 이동 시간: \(minutes)분",
            de: "Fahrtzeit einfach: \(minutes) Min."
        )
    }

    public static func bagsCheckedThroughToggle(_ language: LioLanguage) -> String {
        language.pick(
            en: "Checked bags tagged through to final destination",
            zh: "行李已直挂至最终目的地",
            fr: "Bagages enregistrés jusqu’à destination",
            ja: "受託手荷物は最終目的地までスルー済み",
            ru: "Багаж зарегистрирован до конечной точки",
            es: "Equipaje facturado hasta destino final",
            ko: "위탁 수하물 최종 목적지까지 연결",
            de: "Gepäck bis zum Endziel durchgecheckt"
        )
    }

    public static func luggageStorageToggle(_ language: LioLanguage) -> String {
        language.pick(
            en: "Using airport luggage storage (+20m pickup)",
            zh: "使用机场行李寄存（预留 20 分钟取件）",
            fr: "Consigne bagages aéroport (+20 min)",
            ja: "空港手荷物預かりを利用（受取+20分）",
            ru: "Камера хранения (+20 мин на выдачу)",
            es: "Consigna en aeropuerto (+20 min)",
            ko: "공항 수하물 보관 이용 (+20분)",
            de: "Gepäckaufbewahrung nutzen (+20 Min.)"
        )
    }

    public static func roundtripToggle(_ language: LioLanguage) -> String {
        language.pick(
            en: "Same-country roundtrip (A → China → A)",
            zh: "同国往返航程（A → 中国 → A，不适用 240h）",
            fr: "Aller-retour même pays (A → Chine → A)",
            ja: "同一国往復ルート（A → 中国 → A）",
            ru: "Туда-обратно в ту же страну (A → Китай → A)",
            es: "Ida y vuelta mismo país (A → China → A)",
            ko: "동일 국가 왕복 (A → 중국 → A)",
            de: "Hin- & Rückflug gleiches Land (A → China → A)"
        )
    }

    public static func statusGoTitle(_ language: LioLanguage) -> String {
        language.pick(
            en: "Safe for a city Transit Flash",
            zh: "可安心进城开启闪电微旅行",
            fr: "Escapade urbaine envisageable",
            ja: "市内ショートトリップ可能",
            ru: "Выход в город безопасен",
            es: "Escapada urbana viable",
            ko: "시내 번개 투어 가능",
            de: "Sicher für kurzen Stadt-Trip"
        )
    }

    public static func statusStayTitle(_ language: LioLanguage) -> String {
        language.pick(
            en: "Stay airside — do not leave airport",
            zh: "强制劝阻进城：请留在航站楼内",
            fr: "Restez en zone aéroportuaire",
            ja: "空港内待機を強く推奨",
            ru: "Оставайтесь в терминале",
            es: "Permanece en el aeropuerto",
            ko: "공항 내 대기를 권장합니다",
            de: "Bitte im Flughafen bleiben"
        )
    }

    public static func statusDetail(for eval: LioTransitFlashEvaluation, _ language: LioLanguage) -> String {
        if eval.canEnterCity {
            return language.pick(
                en: "Net window clears the 3.5h (210m) safety floor. Stay within 15m of airport rail and depart before the redline.",
                zh: "净进城窗口超过 3.5 小时（210 分钟）红线。请锁定机场快线 15 分钟半径内活动并在红线前返程。",
                fr: "Votre créneau dépasse le seuil de 3h30 (210 min). Restez à 15 min du train express et repartez avant l’heure limite.",
                ja: "正味滞在時間が3.5時間（210分）以上です。空港特急15分圏内で行動し最遅時刻前に戻ってください。",
                ru: "Чистое время превышает порог 3,5 ч (210 мин). Держитесь в 15 мин от экспресса и выезжайте до красной линии.",
                es: "Tu margen supera las 3,5 h (210 min). Mantente a 15 min del tren exprés y vuelve antes de la hora límite.",
                ko: "순수 시내 시간이 3.5시간(210분) 이상입니다. 공항철도 15분 반경에서 움직이고 마지노선 전에 출발하세요.",
                de: "Dein Netto-Zeitfenster liegt über 3,5h (210 Min.). Bleibe im 15-Min.-Radius der Expressbahn."
            )
        }
        if eval.blockReasons.contains(.roundtripACnA) {
            return language.pick(
                en: "A → China → A tickets do not qualify for 240h third-country transit. Use terminal lounges, rest pods, or airside dining.",
                zh: "A → 中国 → A 同国往返不符合 240 小时第三国过境免签，建议改用航站楼贵宾厅、休息舱与候机美食。",
                fr: "Un trajet A → Chine → A n’est pas éligible au transit 240h. Utilisez les salons et restaurants du terminal.",
                ja: "A → 中国 → A の往復は240時間第三国トランジット対象外です。ターミナル内のラウンジや飲食をご利用ください。",
                ru: "Маршрут A → Китай → A не подходит для транзита 240 ч. Используйте залы ожидания и кафе в терминале.",
                es: "Un billete A → China → A no aplica al tránsito de 240h. Usa las salas VIP y restaurantes de la terminal.",
                ko: "A → 중국 → A 왕복은 240시간 제3국 환승 대상이 아닙니다. 터미널 라운지와 식당을 이용하세요.",
                de: "A → China → A erfüllt nicht die 240h-Drittland-Regel. Nutze Lounges, Ruhekabinen und Gastronomie im Terminal."
            )
        }
        return language.pick(
            en: "Net city window is under 3.5h (210m). Leaving risks missing your onward flight — use the terminal lounge & dining options below.",
            zh: "净进城窗口不足 3.5 小时（210 分钟），进城误机风险高，已切换为航站楼贵宾厅、休息与美食方案。",
            fr: "Temps net inférieur à 3h30 (210 min) : risque élevé de vol manqué. Profitez des salons et restaurants du terminal.",
            ja: "正味市内滞在が3.5時間（210分）未満です。乗り遅れ防止のためターミナル内ラウンジ・飲食をご案内します。",
            ru: "Чистое окно меньше 3,5 ч (210 мин) — высок риск опоздать на рейс. Используйте бизнес-залы и кафе терминала.",
            es: "Margen neto menor de 3,5 h (210 min). Salir arriesga tu vuelo: usa las salas VIP y restaurantes de la terminal.",
            ko: "순수 시내 시간이 3.5시간(210분) 미만입니다. 연결편 놓침 위험이 커 터미널 내 라운지와 식당을 추천합니다.",
            de: "Netto-Zeit unter 3,5h (210 Min.) – zu hohes Risiko für den Weiterflug. Nutze Lounges und Restaurants im Terminal."
        )
    }

    public static func turnbackRedlineLabel(_ language: LioLanguage) -> String {
        language.pick(
            en: "Leave city by",
            zh: "最晚返程红线",
            fr: "Quitter la ville à",
            ja: "市内出発リミット",
            ru: "Выезд из города",
            es: "Salir de la ciudad",
            ko: "시내 출발 마지노선",
            de: "Späteste Rückfahrt"
        )
    }

    public static func turnbackAlertLabel(_ language: LioLanguage) -> String {
        language.pick(
            en: "T-30m alert",
            zh: "提前30分提醒",
            fr: "Alerte T-30m",
            ja: "30分前アラート",
            ru: "Сигнал за 30м",
            es: "Alerta T-30m",
            ko: "30분 전 알림",
            de: "T-30m-Alarm"
        )
    }

    public static func earliestCityLabel(_ language: LioLanguage) -> String {
        language.pick(
            en: "In city by",
            zh: "最早到市区",
            fr: "Arrivée ville",
            ja: "市内到着目安",
            ru: "В городе к",
            es: "Llegada centro",
            ko: "시내 도착",
            de: "In der Stadt ab"
        )
    }

    public static func netWindowLabel(_ language: LioLanguage) -> String {
        language.pick(
            en: "Net city window",
            zh: "净进城窗口",
            fr: "Temps net ville",
            ja: "正味滞在時間",
            ru: "Чистое окно",
            es: "Margen neto",
            ko: "순수 시내 시간",
            de: "Netto-Zeit"
        )
    }

    public static func driverCardButton(_ language: LioLanguage) -> String {
        language.pick(
            en: "Show Chinese terminal driver card",
            zh: "一键出示航站楼纯中文司机卡",
            fr: "Carte chauffeur terminal (chinois)",
            ja: "中国語ターミナル運転手カード",
            ru: "Карта терминала на китайском",
            es: "Tarjeta de terminal en chino",
            ko: "터미널 중국어 기사님 카드",
            de: "Chinesische Terminal-Fahrerkarte"
        )
    }

    public static func driverCardTitle(_ language: LioLanguage) -> String {
        language.pick(
            en: "Terminal driver card",
            zh: "航站楼司机卡",
            fr: "Carte terminal",
            ja: "空港運転手カード",
            ru: "Карта в терминал",
            es: "Tarjeta de terminal",
            ko: "터미널 기사 카드",
            de: "Terminal-Fahrerkarte"
        )
    }

    public static func driverCardTravelerGloss(
        hub: LioTransitFlashHub,
        terminal: String,
        language: LioLanguage
    ) -> String {
        let city = hubCityName(hub, language)
        return language.pick(
            en: "Please take me to \(city) Airport (\(hub.rawValue) \(terminal), International Departures) by the fastest expressway.",
            zh: "请走最快高架送我到\(city)机场（\(hub.rawValue) \(terminal) 国际出发），我要赶国际航班。",
            fr: "Merci de m’emmener à l’aéroport de \(city) (\(hub.rawValue) \(terminal), Départs internationaux) au plus vite.",
            ja: "\(city)空港（\(hub.rawValue) \(terminal)・国際線出発）まで最短ルートでお願いします。",
            ru: "Пожалуйста, отвезите меня в аэропорт \(city) (\(hub.rawValue) \(terminal), международные вылеты) быстрее.",
            es: "Llévame al aeropuerto de \(city) (\(hub.rawValue) \(terminal), Salidas internacionales) por la vía más rápida.",
            ko: "\(city) 공항(\(hub.rawValue) \(terminal) 국제선 출발)으로 가장 빠른 길로 가주세요.",
            de: "Bitte bring mich schnellstmöglich zum Flughafen \(city) (\(hub.rawValue) \(terminal), Internationale Abflüge)."
        )
    }

    public static func pushLiveActivityButton(_ language: LioLanguage) -> String {
        language.pick(
            en: "Pin turnback clock to Lock Screen",
            zh: "将返程红线推上锁屏灵动岛",
            fr: "Épingler sur l’écran verrouillé",
            ja: "ロック画面・Dynamic Islandへ固定",
            ru: "Закрепить таймер на экране",
            es: "Fijar cuenta atrás en pantalla",
            ko: "잠금화면 실시간 타이머 고정",
            de: "Auf Sperrbildschirm anheften"
        )
    }

    public static func liveActivityPinnedNotice(_ language: LioLanguage) -> String {
        language.pick(
            en: "Zero-PII turnback countdown synced (terminal code & clock only).",
            zh: "已推送零 PII 返程红线（仅含航站楼代码与倒计时）。",
            fr: "Décompte sans données personnelles synchronisé (terminal et heure uniquement).",
            ja: "個人情報ゼロの帰路タイマーを同期しました（ターミナルと時刻のみ）。",
            ru: "Таймер без личных данных обновлён (только терминал и время).",
            es: "Cuenta atrás sin datos personales sincronizada (solo terminal y hora).",
            ko: "개인정보 없는 복귀 타이머가 동기화되었습니다 (터미널·시각만 표시).",
            de: "Datensparsamer Countdown synchronisiert (nur Terminal und Zeit)."
        )
    }

    public static func liveActivityUnavailableNotice(_ language: LioLanguage) -> String {
        language.pick(
            en: "Lock Screen Live Activities are turned off or preview-only in this build. Turnback redline remains active here.",
            zh: "当前版本未启用锁屏实时活动或系统已关闭，返程红线仍在此页实时显示。",
            fr: "Les activités en direct sont désactivées dans cette version. L’heure limite reste affichée ici.",
            ja: "このビルドまたは端末設定ではライブアクティビティが無効です。帰路時刻はこちらで確認できます。",
            ru: "Эфир активности выключен на устройстве или в сборке. Лимит возврата доступен на этом экране.",
            es: "Las actividades en directo están desactivadas aquí. Tu hora límite sigue visible en esta pantalla.",
            ko: "이 기기 또는 빌드에서는 실시간 현황이 꺼져 있어요. 복귀 마지노선은 이 화면에서 확인하세요.",
            de: "Live-Aktivitäten sind hier deaktiviert. Dein Rückkehr-Limit bleibt auf dieser Seite sichtbar."
        )
    }

    public static func luggageHeading(_ language: LioLanguage) -> String {
        language.pick(
            en: "2. Airport luggage storage & lockers",
            zh: "2. 机场行李寄存点位与扫码柜",
            fr: "2. Consignes bagages & casiers",
            ja: "2. 空港手荷物預かり＆ロッカー",
            ru: "2. Камеры хранения багажа",
            es: "2. Consignas de equipaje",
            ko: "2. 공항 수하물 보관소 & 락커",
            de: "2. Gepäckaufbewahrung & Fächer"
        )
    }

    public static func qrLockerBadge(_ language: LioLanguage) -> String {
        language.pick(
            en: "QR Locker",
            zh: "扫码智能柜",
            fr: "Casier QR",
            ja: "QRロッカー",
            ru: "QR-ячейка",
            es: "Taquilla QR",
            ko: "QR 락커",
            de: "QR-Fach"
        )
    }

    public static func routesHeading(_ language: LioLanguage) -> String {
        language.pick(
            en: "3. Express-rail 15m-radius micro-routes",
            zh: "3. 机场快线 15 分钟半径微路线",
            fr: "3. Micro-circuits à 15 min du rail",
            ja: "3. 空港特急15分圏ミニルート",
            ru: "3. Маршруты в 15 мин от экспресса",
            es: "3. Microrrutas a 15 min del exprés",
            ko: "3. 공항철도 15분 반경 미니 루트",
            de: "3. Express-Kurztrips (15-Min.-Radius)"
        )
    }

    public static func recommendedBadge(_ language: LioLanguage) -> String {
        language.pick(
            en: "Best fit",
            zh: "最匹配",
            fr: "Idéal",
            ja: "最適",
            ru: "Оптимально",
            es: "Ideal",
            ko: "최적",
            de: "Optimal"
        )
    }

    public static func airsideHeading(_ language: LioLanguage) -> String {
        language.pick(
            en: "Airside lounges, rest & dining",
            zh: "航站楼贵宾厅、休息舱与美食",
            fr: "Salons, repos et repas au terminal",
            ja: "ターミナル内ラウンジ・休憩・飲食",
            ru: "Залы, отдых и кафе в терминале",
            es: "Salas VIP, descanso y comida",
            ko: "터미널 라운지·휴식·식당",
            de: "Lounges, Ruhe & Essen im Terminal"
        )
    }

    public static func unbundledHeading(_ language: LioLanguage) -> String {
        language.pick(
            en: "4. Independent seller estimates (Unbundled)",
            zh: "4. 独立服务方参考价（严格拆单）",
            fr: "4. Tarifs indépendants par prestataire",
            ja: "4. 事業者別の個別料金目安",
            ru: "4. Отдельные цены поставщиков",
            es: "4. Costes por proveedor independiente",
            ko: "4. 독립 판매처별 참고 비용",
            de: "4. Einzelpreise je Anbieter"
        )
    }

    public static func unbundledItemTitle(_ id: String, _ language: LioLanguage) -> String {
        switch id {
        case "layover_pass_digital":
            return language.pick(
                en: "24h Layover Pass (Digital Guide)",
                zh: "24小时中转数字通行证",
                fr: "Pass escale 24h (guide numérique)",
                ja: "24時間乗継デジタルパス",
                ru: "Пропуск на стыковку 24ч",
                es: "Pase de escala 24h (digital)",
                ko: "24시간 환승 디지털 패스",
                de: "24h-Layover-Pass (Digital)"
            )
        case "esim_24h_short":
            return language.pick(
                en: "24h Transit Short eSIM (1–3 GB)",
                zh: "24小时过境短包 eSIM（1–3GB）",
                fr: "eSIM transit 24h (1–3 Go)",
                ja: "24時間乗継短期 eSIM（1〜3GB）",
                ru: "Краткий eSIM на 24ч (1–3 ГБ)",
                es: "eSIM corta de tránsito 24h (1–3 GB)",
                ko: "24시간 환승 단기 eSIM (1–3GB)",
                de: "24h-Transit-eSIM (1–3 GB)"
            )
        case "airport_express_public":
            return language.pick(
                en: "Public Airport Express Rail",
                zh: "官方机场快线 / 地铁",
                fr: "Train express aéroport public",
                ja: "空港特急・地下鉄（公式）",
                ru: "Аэроэкспресс / метро",
                es: "Tren exprés del aeropuerto",
                ko: "공항철도 / 지하철",
                de: "Flughafen-Expressbahn"
            )
        case "airport_luggage_storage":
            return language.pick(
                en: "Airport Baggage Counter / Locker",
                zh: "机场官方行李寄存 / 智能柜",
                fr: "Consigne bagages officielle",
                ja: "空港公式手荷物預かり・ロッカー",
                ru: "Официальная камера хранения",
                es: "Consigna oficial del aeropuerto",
                ko: "공항 공식 수하물 보관소",
                de: "Offizielle Gepäckaufbewahrung"
            )
        case "private_transfer_optional":
            return language.pick(
                en: "Optional Private Airport Transfer",
                zh: "可选第三方接送机专车",
                fr: "Transfert privé optionnel",
                ja: "任意の空港専用車送迎",
                ru: "Опциональный частный трансфер",
                es: "Traslado privado opcional",
                ko: "선택 사항: 전용 차량 픽업",
                de: "Optionaler Privattransfer"
            )
        case "airside_lounge_optional":
            return language.pick(
                en: "Airside Lounge Entry",
                zh: "航站楼贵宾休息室",
                fr: "Accès salon aéroport",
                ja: "制限区域内ラウンジ",
                ru: "Бизнес-зал в терминале",
                es: "Acceso a sala VIP",
                ko: "터미널 라운지 이용",
                de: "Terminal-Lounge-Zugang"
            )
        default:
            return language.pick(
                en: "Airside Hourly Rest Pod",
                zh: "航站楼钟点休息舱",
                fr: "Capsule de repos horaire",
                ja: "時間制仮眠・休憩ルーム",
                ru: "Почасовая капсула отдыха",
                es: "Cabina de descanso por horas",
                ko: "시간제 수면·휴식 공간",
                de: "Stunden-Ruhekabine"
            )
        }
    }

    public static func lastTrainLabel(_ language: LioLanguage) -> String {
        language.pick(
            en: "Last express to airport",
            zh: "返机场末班快线",
            fr: "Dernier train aéroport",
            ja: "空港行き終電目安",
            ru: "Последний экспресс",
            es: "Último tren al aeropuerto",
            ko: "공항행 막차 참고",
            de: "Letzter Zug zum Flughafen"
        )
    }
}
