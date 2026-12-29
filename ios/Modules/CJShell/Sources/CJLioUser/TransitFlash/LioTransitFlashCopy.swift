import Foundation

/// Complete 8-language copy (`en`, `zh-Hans`, `fr-FR`, `ja-JP`, `ru-RU`, `es`, `ko-KR`, `de-DE`)
/// for `#B01 Transit Flash`. Zero binary `.text()`, zero English fallback for non-ZH/EN languages,
/// zero banned technical terms, zero VPN/GFW phrases, free L0 positioning (zero fictitious digital SKUs).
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
            en: "Free planning tool: enter your hub, passport, landing time, and next flight for a safe return redline, luggage lockers, express routes, and a pure-Chinese terminal driver card.",
            zh: "免费工具：输入中转机场、护照、落地与下程起飞时刻，秒算最晚返程红线、行李寄存点、快线15分钟微路线与纯中文航站楼司机卡。",
            fr: "Outil gratuit : indiquez votre hub, passeport, arrivée et prochain vol pour l’heure limite de retour, les consignes, les micro-circuits et la carte chauffeur.",
            ja: "無料ツール：乗継空港・パスポート・到着・次便出発から、最遅帰路時刻・手荷物預かり・空港特急15分圏ルート・中国語運転手カードを即計算します。",
            ru: "Бесплатный инструмент: укажите хаб, паспорт, прилёт и следующий вылет — получите лимит возврата, камеры хранения, маршруты у экспресса и карточку водителю.",
            es: "Herramienta gratuita: indica aeropuerto, pasaporte, llegada y próximo vuelo para calcular tu hora límite, consignas, microrrutas y tarjeta china para el conductor.",
            ko: "무료 도구: 환승 공항·여권·도착·다음 출발 시각만 입력하면 공항 복귀 마지노선, 수하물 보관, 15분 반경 코스와 중국어 기사 카드를 바로 계산합니다.",
            de: "Kostenloses Tool: Gib Drehkreuz, Reisepass, Landung und Weiterflug ein für Rückkehr-Limit, Gepäckfächer, Express-Kurztrips und die chinesische Fahrerkarte."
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

    public static func hkgDisclaimer(_ language: LioLanguage) -> String {
        language.pick(
            en: "Hong Kong (HKG) applies independent HKSAR immigration rules, separate from China Mainland 240h transit. Confirm HKSAR entry eligibility for your passport; this countdown is a planning estimate only.",
            zh: "香港国际机场（HKG）适用香港特区独立出入境政策，与内地 240 小时过境免签规则分离；请先确认所持护照的赴港入境资格。倒计时仅为辅助估算，非航班准点担保。",
            fr: "Hong Kong (HKG) applique les règles d’immigration indépendantes de la RAS de Hong Kong, distinctes du transit 240h de Chine continentale. Vérifiez votre éligibilité avant de sortir ; décompte estimatif uniquement.",
            ja: "香港国際空港（HKG）は中国本土の240時間トランジットとは別の香港特別行政区独自の入国規則が適用されます。ご自身の旅券の香港入国条件をご確認ください。本タイマーは目安です。",
            ru: "В Гонконге (HKG) действуют самостоятельные иммиграционные правила САР Гонконг, отличные от 240-часового транзита материкового Китая. Уточните правила въезда для вашего паспорта; таймер носит ориентировочный характер.",
            es: "Hong Kong (HKG) aplica reglas migratorias independientes de la RAE de Hong Kong, separadas del tránsito de 240h de China continental. Confirma tu elegibilidad; esta cuenta atrás es orientativa.",
            ko: "홍콩 국제공항(HKG)은 중국 본토 240시간 환승과 별개인 홍콩 특별행정구 독자 출입국 규정이 적용됩니다. 여권별 홍콩 입국 자격을 먼저 확인하세요. 본 카운트다운은 참고용 추정치입니다.",
            de: "In Hongkong (HKG) gelten eigenständige Einreiseregeln der SVR Hongkong, getrennt vom 240h-Transit des chinesischen Festlands. Prüfe deine Einreiseberechtigung; der Countdown ist nur ein Richtwert."
        )
    }

    public static func adrUnbundledNotice(_ language: LioLanguage) -> String {
        language.pick(
            en: "Free tool · separate sellers only (ADR-0018): rail, luggage counters, transfers, and lounges are priced independently by each provider and never bundled.",
            zh: "免费工具 · 合规拆单说明（ADR-0018）：机场快线、行李寄存、接送机与贵宾厅均由各独立服务方单独计价与退改，绝不打包合成总价。",
            fr: "Outil gratuit · prestataires séparés uniquement (ADR-0018) : rail, consigne, transfert et salon sont tarifés séparément, jamais groupés.",
            ja: "無料ツール・個別表示（ADR-0018）：空港線・手荷物預かり・送迎・ラウンジは各事業者が個別に料金設定しており、一括販売は行いません。",
            ru: "Бесплатный инструмент · раздельные услуги (ADR-0018): экспресс, хранение, трансфер и залы оплачиваются поставщикам отдельно, без пакетов.",
            es: "Herramienta gratuita · proveedores independientes (ADR-0018): tren, consigna, traslado y sala VIP se cotizan por separado, nunca en paquete.",
            ko: "무료 도구 · 개별 표시(ADR-0018): 공항철도, 수하물 보관, 픽업, 라운지는 각 독립 판매처가 분리 책정하며 묶음 판매하지 않습니다.",
            de: "Kostenloses Tool · getrennte Anbieter (ADR-0018): Bahn, Gepäck, Transfer und Lounge werden einzeln bepreist und niemals gebündelt."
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

    public static func terminalTransitNote(
        hub: LioTransitFlashHub,
        terminal: String,
        language: LioLanguage
    ) -> String? {
        guard hub == .can else { return nil }
        if terminal == "T3" {
            return language.pick(
                en: "CAN T3 connects via its GTC to intercity station Baiyun Airport East (白云机场东) or the Gaozeng shuttle bus to Metro Line 3. Old T1 is closed.",
                zh: "白云 T3 通过综合交通中心接驳城际「白云机场东」站，或乘高增接驳公交转地铁 3 号线；旧 T1 已关闭改造。",
                fr: "CAN T3 relie via son pôle GTC la gare interurbaine Baiyun Airport East (白云机场东) ou la navette Gaozeng vers la ligne 3. L’ancien T1 est fermé.",
                ja: "広州白雲 T3 は総合交通センター（GTC）から城際鉄道「白雲機場東」駅、または高増シャトルバスで地下鉄3号線へ接続します（旧T1は閉鎖）。",
                ru: "Терминал T3 соединён через GTC со станцией пригородного поезда Baiyun Airport East (白云机场东) или шаттлом до Гаоцзэн (Л3). Старый T1 закрыт.",
                es: "CAN T3 conecta desde su centro GTC con la estación interurbana Baiyun Airport East (白云机场东) o el bus lanzadera a Gaozeng (L3). La antigua T1 está cerrada.",
                ko: "바이윈 T3는 종합교통센터(GTC)를 통해 광역철도 바이윈공항동역(白云机场东) 또는 가오쩡 셔틀버스로 3호선과 연결됩니다(구 T1 폐쇄).",
                de: "CAN T3 verbindet über das GTC den Regionalbahnhof Baiyun Airport East (白云机场东) oder den Gaozeng-Shuttlebus zur U-Bahn L3. Das alte T1 ist geschlossen."
            )
        }
        return language.pick(
            en: "CAN T2 connects directly to Metro Line 3 (Airport North station) straight to Zhujiang New Town. Old T1 is closed.",
            zh: "白云 T2 直连地铁 3 号线「机场北」站，可直达珠江新城；旧 T1 已关闭改造。",
            fr: "CAN T2 est directement relié à la ligne 3 du métro (station Airport North) vers Zhujiang New Town. L’ancien T1 est fermé.",
            ja: "広州白雲 T2 は地下鉄3号線「機場北」駅に直結し、珠江新城まで直通です（旧T1は閉鎖）。",
            ru: "Терминал T2 напрямую связан с линией 3 метро (ст. Airport North) до Чжуцзян Нью-Таун. Старый T1 закрыт.",
            es: "CAN T2 conecta directamente con la Línea 3 de metro (estación Airport North) hasta Zhujiang New Town. La antigua T1 está cerrada.",
            ko: "바이윈 T2는 지하철 3호선 공항북(Airport North)역과 직결되어 주장신성까지 바로 이동합니다(구 T1 폐쇄).",
            de: "CAN T2 liegt direkt an der U-Bahn-Linie 3 (Station Airport North) mit Direktfahrt nach Zhujiang New Town. Das alte T1 ist geschlossen."
        )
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

    public static func nationalityLabel(_ language: LioLanguage) -> String {
        language.pick(
            en: "Passport nationality",
            zh: "护照国籍",
            fr: "Nationalité du passeport",
            ja: "パスポート国籍",
            ru: "Гражданство по паспорту",
            es: "Nacionalidad del pasaporte",
            ko: "여권 국적",
            de: "Reisepass-Staatsangehörigkeit"
        )
    }

    public static func nationalityOtherLabel(_ language: LioLanguage) -> String {
        language.pick(
            en: "Other / not listed",
            zh: "其他 / 未在列表内",
            fr: "Autre / non listé",
            ja: "その他・一覧外",
            ru: "Другая / нет в списке",
            es: "Otra / no listada",
            ko: "기타 / 목록 외",
            de: "Andere / nicht gelistet"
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
            if eval.usesHKGSARRules {
                return language.pick(
                    en: "Net window clears the 3.5h (210m) floor. Confirm HKSAR entry eligibility for your passport, stay within 15m of Airport Express, and depart before the redline.",
                    zh: "净进城窗口超过 3.5 小时（210 分钟）。请确认所持护照赴港入境资格，锁定机场快线 15 分钟半径并在红线前返程。",
                    fr: "Créneau supérieur à 3h30 (210 min). Confirmez votre éligibilité RAS de Hong Kong, restez à 15 min de l’Airport Express et repartez avant la limite.",
                    ja: "正味滞在時間が3.5時間（210分）以上です。香港特別行政区の入国資格をご確認のうえ、エアポート・エクスプレス15分圏内で行動してください。",
                    ru: "Чистое окно больше 3,5 ч (210 мин). Подтвердите право въезда в САР Гонконг, держитесь в 15 мин от Airport Express и выезжайте до красной линии.",
                    es: "Tu margen supera las 3,5 h (210 min). Confirma tu elegibilidad para la RAE de Hong Kong, mantente a 15 min del Airport Express y vuelve antes de la hora límite.",
                    ko: "순수 시내 시간이 3.5시간(210분) 이상입니다. 홍콩 특별행정구 입국 자격을 확인하고 공항철도 15분 반경에서 움직이세요.",
                    de: "Netto-Zeit liegt über 3,5h (210 Min.). Prüfe deine Einreiseberechtigung für Hongkong, bleib im 15-Min.-Radius des Airport Express und fahr vor dem Limit zurück."
                )
            }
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
        if eval.blockReasons.contains(.layoverExceeds24h) {
            return language.pick(
                en: "This layover exceeds the 24h Transit Flash window. Use standard multi-day trip planning and confirm visa/240h transit rules directly.",
                zh: "本次中转已超过 24 小时闪电游上限，请改用标准多日行程规划并按官方政策确认入境条件。",
                fr: "Cette escale dépasse 24h (limite Transit Flash). Utilisez la planification multi-jours et vérifiez les règles de visa ou transit 240h.",
                ja: "24時間を超える乗継は本ツールの対象外です。通常の複数日プランと公式ビザ・240時間トランジット規則をご確認ください。",
                ru: "Стыковка превышает 24 часа. Для таких поездок используйте стандартный многодневный план и официальные правила транзита.",
                es: "Esta escala supera las 24h de Escala Flash. Usa la planificación estándar de varios días y confirma las normas oficiales.",
                ko: "24시간을 초과하는 환승은 본 도구 대상이 아닙니다. 일반 다일정 계획과 공식 비자·240시간 환승 규정을 확인하세요.",
                de: "Dieser Zwischenstopp überschreitet 24 Stunden. Nutze die normale Mehrtages-Planung und prüfe die offiziellen Einreiseregeln."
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
        if eval.blockReasons.contains(.nationalityNotVerified) || eval.blockReasons.contains(.visaNotEligible) {
            return language.pick(
                en: "Your passport is not confirmed for Mainland visa-free or 240h transit entry without a pre-issued visa. Stay airside unless you hold a valid Chinese visa.",
                zh: "所持护照未确认符合内地免签或 240 小时过境免签条件；如无有效来华签证，请留在航站楼隔离区休息。",
                fr: "Votre passeport n’est pas confirmé pour l’exemption ou le transit 240h en Chine continentale. Restez en zone internationale sans visa valide.",
                ja: "お選びのパスポートは中国本土のビザ免除・240時間トランジット対象が確認できません。有効な中国ビザがない場合は制限区域内でお過ごしください。",
                ru: "Для выбранного паспорта не подтверждён безвизовый въезд или транзит 240 ч в материковом Китае. Без действующей визы оставайтесь в терминале.",
                es: "Tu pasaporte no figura confirmado para entrada sin visado o tránsito de 240h en China continental. Permanece en zona de tránsito sin visado válido.",
                ko: "선택한 여권은 중국 본토 무비자 또는 240시간 환승 자격이 확인되지 않습니다. 유효한 중국 비자가 없다면 환승 구역에 머무세요.",
                de: "Dein Reisepass ist nicht für visumfreie Einreise oder 240h-Transit auf dem Festland bestätigt. Bleibe ohne gültiges Visum im Transitbereich."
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

    public static func turnbackInfeasibleLabel(_ language: LioLanguage) -> String {
        language.pick(
            en: "Not feasible",
            zh: "不可行（停留过短）",
            fr: "Impossible",
            ja: "不可（時間不足）",
            ru: "Невозможно",
            es: "No viable",
            ko: "불가 (시간 부족)",
            de: "Nicht möglich"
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

    public static func liveActivityBlockedAirsideNotice(_ language: LioLanguage) -> String {
        language.pick(
            en: "City exit is not recommended for this layover — Lock Screen turnback countdown is disabled so you stay safely airside.",
            zh: "当前方案已强制劝阻进城，已禁用锁屏进城返程倒计时，请留在航站楼内候机。",
            fr: "La sortie en ville n’est pas recommandée : le décompte sur écran verrouillé reste désactivé pour votre sécurité.",
            ja: "この乗継では市内への外出を推奨しないため、ロック画面の帰路タイマーは無効化されています。",
            ru: "Выход в город для этой стыковки не рекомендован — таймер возврата на экране блокировки отключён.",
            es: "No se recomienda salir a la ciudad en esta escala; el temporizador de regreso queda desactivado por seguridad.",
            ko: "이번 환승은 시내 외출이 권장되지 않아 안전을 위해 잠금화면 복귀 타이머가 비활성화됩니다.",
            de: "Ein Stadtbesuch wird für diesen Stopp nicht empfohlen — der Rückkehr-Countdown bleibt aus Sicherheitsgründen deaktiviert."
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

    // MARK: - Full 8-Language Localized Luggage Spots (Zero EN/ZH Fallback)

    public static func luggageLocation(id: String, language: LioLanguage) -> String {
        switch id {
        case "pvg-t1":
            return language.pick(
                en: "T1 3F Departures Doors 4–5 & 1F Arrivals Doors 6–7",
                zh: "1号航站楼三层出发4-5号门 / 一层到达6-7号门",
                fr: "T1 3e ét. Départs portes 4–5 et 1er ét. Arrivées portes 6–7",
                ja: "T1 3階出発4〜5番出口・1階到着6〜7番出口",
                ru: "T1 3-й эт. Вылеты (входы 4–5) и 1-й эт. Прилёты (входы 6–7)",
                es: "T1 3.ª pl. Salidas puertas 4–5 y 1.ª pl. Llegadas puertas 6–7",
                ko: "T1 3층 출발 4–5번 게이트 및 1층 도착 6–7번 게이트",
                de: "T1 3. OG Abflug Türen 4–5 & 1. OG Ankunft Türen 6–7"
            )
        case "pvg-t2":
            return language.pick(
                en: "T2 3F Departures Island A (24h) & 2F Arrivals Gate 10",
                zh: "2号航站楼三层出发A岛（24小时）/ 二层到达10号口",
                fr: "T2 3e ét. Départs îlot A (24h/24) et 2e ét. Arrivées porte 10",
                ja: "T2 3階出発A島（24時間）・2階到着10番口",
                ru: "T2 3-й эт. Вылеты остров A (24ч) и 2-й эт. Прилёты выход 10",
                es: "T2 3.ª pl. Salidas isla A (24h) y 2.ª pl. Llegadas puerta 10",
                ko: "T2 3층 출발 A아일랜드(24시간) 및 2층 도착 10번 출구",
                de: "T2 3. OG Abflug Insel A (24h) & 2. OG Ankunft Tor 10"
            )
        case "pkx-main":
            return language.pick(
                en: "2F Arrivals East/West, 4F Departures Islands B/E & B1/2F Smart Lockers",
                zh: "二层到达厅东/西侧、四层出发B/E岛及B1/二层扫码智能柜",
                fr: "2e ét. Arrivées Est/Ouest, 4e ét. Départs îlots B/E et casiers B1/2e ét.",
                ja: "2階到着ロビー東・西側、4階出発B/E島、B1・2階スマートロッカー",
                ru: "2-й эт. Прилёты (Восток/Запад), 4-й эт. Вылеты B/E и смарт-ячейки B1/2-й эт.",
                es: "2.ª pl. Llegadas Este/Oeste, 4.ª pl. Salidas islas B/E y taquillas B1/2.ª pl.",
                ko: "2층 도착홀 동·서측, 4층 출발 B/E 아일랜드 및 B1/2층 스마트 락커",
                de: "2. OG Ankunft Ost/West, 4. OG Abflug Inseln B/E & B1/2. OG Smart-Fächer"
            )
        case "pek-t3":
            return language.pick(
                en: "T3-C 2F Arrivals East & West Baggage Counters (24h)",
                zh: "3号航站楼T3-C二层到达东西两侧24小时行李寄存",
                fr: "T3-C 2e ét. Arrivées Est et Ouest, consignes bagages (24h/24)",
                ja: "T3-C 2階到着ロビー東西両側24時間手荷物預かり所",
                ru: "T3-C 2-й эт. Прилёты (Восток и Запад), круглосуточное хранение",
                es: "T3-C 2.ª pl. Llegadas Este y Oeste, consignas 24h",
                ko: "T3-C 2층 도착 동·서측 24시간 수하물 보관소",
                de: "T3-C 2. OG Ankunft Ost & West Gepäckschalter (24h)"
            )
        case "pek-t2":
            return language.pick(
                en: "T2 1F Arrivals Gate 9 & 2F Departures Counter",
                zh: "2号航站楼一层到达9号门 / 二层出发寄存处",
                fr: "T2 1er ét. Arrivées porte 9 et comptoir Départs 2e ét.",
                ja: "T2 1階到着9番口・2階出発手荷物預かり所",
                ru: "T2 1-й эт. Прилёты выход 9 и стойка на 2-м эт. Вылеты",
                es: "T2 1.ª pl. Llegadas puerta 9 y mostrador de Salidas 2.ª pl.",
                ko: "T2 1층 도착 9번 게이트 및 2층 출발 보관소",
                de: "T2 1. OG Ankunft Tor 9 & 2. OG Abflugschalter"
            )
        case "can-t2":
            return language.pick(
                en: "T2 3F Cloud Market & 1F Arrivals Hall Storage (Metro Line 3 Airport North)",
                zh: "2号航站楼三层云集市及一层到达厅行李寄存处（直连地铁3号线机场北站）",
                fr: "T2 3e ét. Cloud Market et hall Arrivées 1er ét. (métro ligne 3 Airport North)",
                ja: "T2 3階雲集市・1階到着ロビー預かり所（地下鉄3号線機場北駅直結）",
                ru: "T2 3-й эт. Cloud Market и зал прилёта 1-й эт. (метро Л3 Airport North)",
                es: "T2 3.ª pl. Cloud Market y hall Llegadas 1.ª pl. (Metro L3 Airport North)",
                ko: "T2 3층 클라우드 마켓 및 1층 도착홀 보관소 (지하철 3호선 공항북역)",
                de: "T2 3. OG Cloud Market & 1. OG Ankunftshalle (U-Bahn L3 Airport North)"
            )
        case "can-t3":
            return language.pick(
                en: "T3 Departures & GTC Storage Counters (Intercity Baiyun Airport East / Gaozeng Shuttle)",
                zh: "3号航站楼出发层及综合交通中心行李寄存与智能柜（接城际白云机场东站 / 高增接驳）",
                fr: "T3 Départs et pôle GTC, consignes et casiers (gare Baiyun Airport East / navette Gaozeng)",
                ja: "T3 出発階・GTC総合交通センター預かり所＆ロッカー（城際鉄道白雲機場東駅／高増シャトル）",
                ru: "T3 Вылеты и центр GTC, камеры и ячейки (ст. Baiyun Airport East / шаттл Гаоцзэн)",
                es: "T3 Salidas y centro GTC, consignas y taquillas (est. Baiyun Airport East / bus Gaozeng)",
                ko: "T3 출발층 및 GTC 종합교통센터 보관소·락커 (바이윈공항동역 / 가오쩡 셔틀)",
                de: "T3 Abflug & GTC Gepäckschalter/Fächer (Regionalbahn Baiyun Airport East / Gaozeng-Shuttle)"
            )
        case "tfu-t1":
            return language.pick(
                en: "T1 L4 Departures Island B, L2 Arrivals Hall & GTC Smart Lockers",
                zh: "1号航站楼四层出发B岛、二层到达厅及GTC换乘中心智能柜",
                fr: "T1 niv. 4 Départs îlot B, niv. 2 Arrivées et casiers intelligents GTC",
                ja: "T1 4階出発B島・2階到着ロビー・GTC乗換センターのスマートロッカー",
                ru: "T1 4-й эт. Вылеты остров B, 2-й эт. Прилёты и смарт-ячейки в GTC",
                es: "T1 pl. 4 Salidas isla B, pl. 2 Llegadas y taquillas inteligentes GTC",
                ko: "T1 4층 출발 B아일랜드, 2층 도착홀 및 GTC 스마트 락커",
                de: "T1 Ebene 4 Abflug Insel B, Ebene 2 Ankunft & GTC Smart-Fächer"
            )
        case "tfu-t2":
            return language.pick(
                en: "T2 L4 Departures Island H & GTC Transport Center",
                zh: "2号航站楼四层出发H岛及GTC交通中心寄存处",
                fr: "T2 niv. 4 Départs îlot H et centre de transport GTC",
                ja: "T2 4階出発H島・GTC交通センター預かり所",
                ru: "T2 4-й эт. Вылеты остров H и транспортный центр GTC",
                es: "T2 pl. 4 Salidas isla H y centro de transporte GTC",
                ko: "T2 4층 출발 H아일랜드 및 GTC 교통센터 보관소",
                de: "T2 Ebene 4 Abflug Insel H & GTC Verkehrszentrum"
            )
        default: // hkg-t1
            return language.pick(
                en: "T1 L5 Arrivals Hall A Left Baggage Counter",
                zh: "一号客运大楼五层接机大堂A区行李寄存处",
                fr: "T1 niv. 5 Hall des Arrivées zone A, consigne bagages",
                ja: "第1ターミナル5階到着ロビーA区手荷物一時預かり所",
                ru: "T1 ур. 5 Зал прилёта зона A, камера хранения багажа",
                es: "T1 pl. 5 Hall de Llegadas zona A, consigna de equipaje",
                ko: "제1터미널 5층 입국장 A구역 수하물 보관소",
                de: "T1 Ebene 5 Ankunftshalle A Gepäckaufbewahrung"
            )
        }
    }

    // MARK: - Full 8-Language Localized Micro-Routes (Zero EN/ZH Fallback)

    public static func routeCorridor(
        hub: LioTransitFlashHub,
        tier: LioTransitFlashRouteTier,
        language: LioLanguage
    ) -> String {
        switch (hub, tier) {
        case (.pvg, .short2h30):
            return language.pick(
                en: "PVG Maglev → Longyang Rd → Lujiazui (Line 2)",
                zh: "浦东磁悬浮 → 龙阳路 → 地铁2号线陆家嘴站",
                fr: "Maglev PVG → Longyang Rd → Lujiazui (Ligne 2)",
                ja: "浦東リニア → 龍陽路 → 地下鉄2号線陸家嘴駅",
                ru: "Маглев PVG → Лунъянлу → Луцзяцзуй (Линия 2)",
                es: "Maglev PVG → Longyang Rd → Lujiazui (Línea 2)",
                ko: "푸둥 자기부상열차 → 룽양루 → 2호선 루자쭈이역",
                de: "PVG Maglev → Longyang Rd → Lujiazui (Linie 2)"
            )
        case (.pvg, .medium4h30):
            return language.pick(
                en: "PVG Maglev → Longyang Rd → The Bund & Yuyuan (Line 2/10)",
                zh: "浦东磁悬浮 → 龙阳路 → 南京东路/豫园（2/10号线）",
                fr: "Maglev PVG → Longyang Rd → Bund et Yuyuan (Lignes 2/10)",
                ja: "浦東リニア → 龍陽路 → 外灘・豫園（2・10号線）",
                ru: "Маглев PVG → Лунъянлу → Набережная Вайтань и Юйюань (Л2/10)",
                es: "Maglev PVG → Longyang Rd → El Bund y Yuyuan (Líneas 2/10)",
                ko: "푸둥 자기부상열차 → 룽양루 → 와이탄·예원 (2·10호선)",
                de: "PVG Maglev → Longyang Rd → Bund & Yuyuan (Linien 2/10)"
            )
        case (.pvg, .long7h):
            return language.pick(
                en: "PVG Maglev → Longyang Rd → Bund, Yuyuan & Xintiandi",
                zh: "浦东磁悬浮 → 龙阳路 → 外滩-豫园-新天地环线",
                fr: "Maglev PVG → Longyang Rd → Bund, Yuyuan et Xintiandi",
                ja: "浦東リニア → 龍陽路 → 外灘・豫園・新天地ループ",
                ru: "Маглев PVG → Лунъянлу → Вайтань, Юйюань и Синьтяньди",
                es: "Maglev PVG → Longyang Rd → Bund, Yuyuan y Xintiandi",
                ko: "푸둥 자기부상열차 → 룽양루 → 와이탄·예원·신톈디",
                de: "PVG Maglev → Longyang Rd → Bund, Yuyuan & Xintiandi"
            )
        case (.pkx, .short2h30):
            return language.pick(
                en: "Daxing Express → Caoqiao (19m) → Line 19",
                zh: "大兴机场线 → 草桥站（19分钟）→ 19号线",
                fr: "Daxing Express → Caoqiao (19 min) → Ligne 19",
                ja: "大興空港線 → 草橋駅（19分）→ 19号線",
                ru: "Экспресс Дасин → Цаоцяо (19 мин) → Линия 19",
                es: "Daxing Express → Caoqiao (19 min) → Línea 19",
                ko: "다싱 공항철도 → 차오차오(19분) → 19호선",
                de: "Daxing Express → Caoqiao (19 Min.) → Linie 19"
            )
        case (.pkx, .medium4h30):
            return language.pick(
                en: "Daxing Express → Caoqiao → Temple of Heaven & Qianmen",
                zh: "大兴机场线 → 草桥 → 天坛南门 + 前门大街",
                fr: "Daxing Express → Caoqiao → Temple du Ciel et Qianmen",
                ja: "大興空港線 → 草橋 → 天壇南門・前門大街",
                ru: "Экспресс Дасин → Цаоцяо → Храм Неба и Цяньмэнь",
                es: "Daxing Express → Caoqiao → Templo del Cielo y Qianmen",
                ko: "다싱 공항철도 → 차오차오 → 천단 남문·전문대가",
                de: "Daxing Express → Caoqiao → Himmelstempel & Qianmen"
            )
        case (.pkx, .long7h):
            return language.pick(
                en: "Daxing Express → Caoqiao → Temple of Heaven & Dashilar",
                zh: "大兴机场线 → 草桥 → 天坛 → 大栅栏胡同",
                fr: "Daxing Express → Caoqiao → Temple du Ciel et hutongs de Dashilar",
                ja: "大興空港線 → 草橋 → 天壇 → 大柵欄胡同",
                ru: "Экспресс Дасин → Цаоцяо → Храм Неба и хутуны Дашилань",
                es: "Daxing Express → Caoqiao → Templo del Cielo y Dashilar",
                ko: "다싱 공항철도 → 차오차오 → 천단·다스란 후통",
                de: "Daxing Express → Caoqiao → Himmelstempel & Dashilar-Hutongs"
            )
        case (.pek, .short2h30):
            return language.pick(
                en: "Capital Airport Express → Beixinqiao Terminus",
                zh: "首都机场线 → 北新桥站（终点直达）",
                fr: "Capital Airport Express → terminus Beixinqiao",
                ja: "首都空港線 → 北新橋駅（終点直通）",
                ru: "Аэроэкспресс Шоуду → конечная Бэйсиньцяо",
                es: "Capital Airport Express → terminal Beixinqiao",
                ko: "수도 공항철도 → 베이신차오 종점 직통",
                de: "Capital Airport Express → Endstation Beixinqiao"
            )
        case (.pek, .medium4h30):
            return language.pick(
                en: "Capital Airport Express → Beixinqiao → Lama Temple & Wudaoying",
                zh: "首都机场线 → 北新桥 → 雍和宫 + 五道营胡同",
                fr: "Capital Airport Express → Beixinqiao → Temple des Lamas et Wudaoying",
                ja: "首都空港線 → 北新橋 → 雍和宮・五道営胡同",
                ru: "Аэроэкспресс Шоуду → Бэйсиньцяо → Юнхэгун и Удоин",
                es: "Capital Airport Express → Beixinqiao → Templo de los Lamas y Wudaoying",
                ko: "수도 공항철도 → 베이신차오 → 옹화궁·우다오잉 후통",
                de: "Capital Airport Express → Beixinqiao → Lamatempel & Wudaoying"
            )
        case (.pek, .long7h):
            return language.pick(
                en: "Capital Airport Express → Lama Temple → Drum Tower & Shichahai",
                zh: "首都机场线 → 北新桥 → 雍和宫 → 鼓楼什刹海",
                fr: "Capital Airport Express → Temple des Lamas → Tour du Tambour et Shichahai",
                ja: "首都空港線 → 雍和宮 → 鼓楼・什刹海",
                ru: "Аэроэкспресс Шоуду → Юнхэгун → Барабанная башня и Шичахай",
                es: "Capital Airport Express → Templo de los Lamas → Torre del Tambor y Shichahai",
                ko: "수도 공항철도 → 옹화궁 → 고루·스차하이",
                de: "Capital Airport Express → Lamatempel → Trommelturm & Shichahai"
            )
        case (.can, .short2h30):
            return language.pick(
                en: "CAN T2 Line 3 (or T3 GTC → Line 3) → Zhujiang New Town",
                zh: "白云 T2 地铁3号线（或 T3 接驳转3号线）→ 珠江新城站",
                fr: "CAN T2 Ligne 3 (ou navette T3 → Ligne 3) → Zhujiang New Town",
                ja: "白雲 T2 地下鉄3号線（T3はGTC乗換）→ 珠江新城駅",
                ru: "CAN T2 Линия 3 (или T3 через GTC → Л3) → Чжуцзян Нью-Таун",
                es: "CAN T2 Línea 3 (o T3 vía GTC → L3) → Zhujiang New Town",
                ko: "바이윈 T2 3호선(T3는 GTC 환승) → 주장신성역",
                de: "CAN T2 Linie 3 (bzw. T3 über GTC → L3) → Zhujiang New Town"
            )
        case (.can, .medium4h30):
            return language.pick(
                en: "CAN Line 3 Corridor → Zhujiang New Town & Canton Tower",
                zh: "白云机场 → 地铁3号线 → 珠江新城 + 广州塔",
                fr: "CAN Ligne 3 → Zhujiang New Town et Tour de Canton",
                ja: "白雲空港 → 地下鉄3号線 → 珠江新城・広州タワー",
                ru: "CAN Линия 3 → Чжуцзян Нью-Таун и Телебашня Гуанчжоу",
                es: "CAN Línea 3 → Zhujiang New Town y Torre de Cantón",
                ko: "바이윈 공항 → 3호선 → 주장신성·광저우 타워",
                de: "CAN Linie 3 → Zhujiang New Town & Canton Tower"
            )
        case (.can, .long7h):
            return language.pick(
                en: "CAN Line 3 CBD → Line 1 Shamian Island",
                zh: "白云机场 → 3号线珠江新城 → 1号线沙面/永庆坊",
                fr: "CAN Ligne 3 CBD → Ligne 1 île de Shamian",
                ja: "白雲空港 → 3号線珠江新城 → 1号線沙面島・永慶坊",
                ru: "CAN Линия 3 CBD → Линия 1 остров Шамянь",
                es: "CAN Línea 3 CBD → Línea 1 isla Shamian",
                ko: "바이윈 공항 → 3호선 CBD → 1호선 사몐섬",
                de: "CAN Linie 3 CBD → Linie 1 Insel Shamian"
            )
        case (.tfu, .short2h30):
            return language.pick(
                en: "TFU → Metro Line 18 Express → South Station / SKP",
                zh: "天府机场 → 18号线直达快车 → 火车南站/锦城广场东",
                fr: "TFU → Métro Ligne 18 Express → Gare du Sud / SKP",
                ja: "天府空港 → 地下鉄18号線快車 → 成都南駅・SKP",
                ru: "TFU → Метро Линия 18 Экспресс → Южный вокзал / SKP",
                es: "TFU → Metro Línea 18 Exprés → Estación Sur / SKP",
                ko: "톈푸 공항 → 18호선 급행 → 청두남역·SKP",
                de: "TFU → U-Bahn Linie 18 Express → Südbahnhof / SKP"
            )
        case (.tfu, .medium4h30):
            return language.pick(
                en: "TFU → Line 18 Express → Chunxi Rd & Taikoo Li",
                zh: "天府机场 → 18号线快车 → 春熙路太古里",
                fr: "TFU → Ligne 18 Express → Chunxi Rd et Taikoo Li",
                ja: "天府空港 → 18号線快車 → 春熙路・太古里",
                ru: "TFU → Линия 18 Экспресс → Чуньсилу и Тайку Ли",
                es: "TFU → Línea 18 Exprés → Chunxi Rd y Taikoo Li",
                ko: "톈푸 공항 → 18호선 급행 → 춘시루·타이구리",
                de: "TFU → Linie 18 Express → Chunxi Rd & Taikoo Li"
            )
        case (.tfu, .long7h):
            return language.pick(
                en: "TFU → Line 18 Express → Taikoo Li, People’s Park & Kuanzhai Alley",
                zh: "天府机场 → 18号线快车 → 太古里 → 人民公园 → 宽窄巷子",
                fr: "TFU → Ligne 18 Express → Taikoo Li, Parc du Peuple et Kuanzhai",
                ja: "天府空港 → 18号線快車 → 太古里・人民公園・寛窄巷子",
                ru: "TFU → Линия 18 Экспресс → Тайку Ли, Народный парк и Куаньчжай",
                es: "TFU → Línea 18 Exprés → Taikoo Li, Parque del Pueblo y Kuanzhai",
                ko: "톈푸 공항 → 18호선 급행 → 타이구리·인민공원·관착항자",
                de: "TFU → Linie 18 Express → Taikoo Li, Volkspark & Kuanzhai-Gassen"
            )
        case (.hkg, .short2h30):
            return language.pick(
                en: "HKG Airport Express → Kowloon Station (22m direct)",
                zh: "香港机场快线 → 九龙站（22分钟直达）",
                fr: "HKG Airport Express → gare de Kowloon (22 min direct)",
                ja: "香港エアポート・エクスプレス → 九龍駅（直通22分）",
                ru: "HKG Airport Express → станция Коулун (22 мин без пересадок)",
                es: "HKG Airport Express → estación Kowloon (22 min directo)",
                ko: "홍콩 공항철도 → 구룡역 (직통 22분)",
                de: "HKG Airport Express → Bahnhof Kowloon (22 Min. direkt)"
            )
        case (.hkg, .medium4h30):
            return language.pick(
                en: "HKG Airport Express → Hong Kong Station (24m) → Central Pier",
                zh: "香港机场快线 → 香港站（24分钟）→ 中环码头",
                fr: "HKG Airport Express → Hong Kong Station (24 min) → embarcadère Central",
                ja: "香港エアポート・エクスプレス → 香港駅（24分）→ セントラル埠頭",
                ru: "HKG Airport Express → ст. Гонконг (24 мин) → причал Сентрал",
                es: "HKG Airport Express → estación Hong Kong (24 min) → muelle Central",
                ko: "홍콩 공항철도 → 홍콩역(24분) → 센트럴 페리 부두",
                de: "HKG Airport Express → Hong Kong Station (24 Min.) → Central Pier"
            )
        case (.hkg, .long7h):
            return language.pick(
                en: "HKG Airport Express → Hong Kong Station → Victoria Peak & Star Ferry",
                zh: "香港机场快线 → 香港站 → 太平山顶 → 天星小轮",
                fr: "HKG Airport Express → Hong Kong Station → Pic Victoria et Star Ferry",
                ja: "香港エアポート・エクスプレス → 香港駅 → ビクトリアピーク・スターフェリー",
                ru: "HKG Airport Express → ст. Гонконг → Пик Виктория и Star Ferry",
                es: "HKG Airport Express → estación Hong Kong → Pico Victoria y Star Ferry",
                ko: "홍콩 공항철도 → 홍콩역 → 빅토리아 피크·스타페리",
                de: "HKG Airport Express → Hong Kong Station → Victoria Peak & Star Ferry"
            )
        }
    }

    public static func routeStops(
        hub: LioTransitFlashHub,
        tier: LioTransitFlashRouteTier,
        language: LioLanguage
    ) -> String {
        switch (hub, tier) {
        case (.pvg, .short2h30):
            return language.pick(
                en: "Lujiazui Riverside · Shanghai Tower Plaza · Shengjianbao stop",
                zh: "陆家嘴滨江步道 · 上海中心大厦广场 · 生煎包茶歇",
                fr: "Promenade Lujiazui · Tour de Shanghai · pause shengjianbao",
                ja: "陸家嘴リバーサイド · 上海タワー広場 · 焼き小籠包",
                ru: "Набережная Луцзяцзуй · площадь Шанхайской башни · шэнцзяньбао",
                es: "Paseo Lujiazui · plaza Torre de Shanghái · shengjianbao",
                ko: "루자쭈이 강변 산책로 · 상하이타워 광장 · 성젠바오",
                de: "Lujiazui-Uferpromenade · Shanghai Tower Plaza · Shengjianbao"
            )
        case (.pvg, .medium4h30):
            return language.pick(
                en: "The Bund Waterfront · Yuyuan Old Street · Nanxiang Xiaolongbao",
                zh: "外滩万国建筑群 · 豫园老街与九曲桥 · 南翔小笼包",
                fr: "Quais du Bund · vieille rue Yuyuan · xiaolongbao de Nanxiang",
                ja: "外灘歴史建築群 · 豫園老街と九曲橋 · 南翔小籠包",
                ru: "Набережная Вайтань · старая улица Юйюань · сяолунбао Наньсян",
                es: "Paseo del Bund · calle antigua Yuyuan · xiaolongbao Nanxiang",
                ko: "와이탄 강변 · 예원 옛거리 · 난샹 샤오롱바오",
                de: "Bund-Uferpromenade · Yuyuan-Altstadt · Nanxiang Xiaolongbao"
            )
        case (.pvg, .long7h):
            return language.pick(
                en: "Bund & Waibaidu Bridge · Yu Garden Courtyard · Xintiandi Shikumen",
                zh: "外滩与外白渡桥 · 豫园古典园林 · 新天地石库门街区",
                fr: "Bund et pont Waibaidu · jardin Yu · quartier Shikumen de Xintiandi",
                ja: "外灘と外白渡橋 · 豫園古典庭園 · 新天地石庫門",
                ru: "Вайтань и мост Вайбайду · сад Юйюань · квартал Синьтяньди",
                es: "Bund y puente Waibaidu · Jardín Yu · barrio Xintiandi",
                ko: "와이탄·와이바이두 다리 · 예원 정원 · 신톈디 스쿠먼",
                de: "Bund & Waibaidu-Brücke · Yu-Garten · Xintiandi-Shikumen"
            )
        case (.pkx, .short2h30):
            return language.pick(
                en: "Caoqiao South Axis Park · Niujie Halal Snacks",
                zh: "草桥南中轴公园 · 牛街传统清真小吃",
                fr: "Parc de l’axe sud Caoqiao · spécialités halal de Niujie",
                ja: "草橋南中軸公園 · 牛街の伝統ハラル軽食",
                ru: "Парк Цаоцяо · традиционные халяльные закуски Нюцзе",
                es: "Parque del Eje Sur Caoqiao · bocados halal en Niujie",
                ko: "차오차오 남중축 공원 · 뉴제 전통 할랄 간식",
                de: "Caoqiao-Südachsenpark · Halal-Snacks in Niujie"
            )
        case (.pkx, .medium4h30):
            return language.pick(
                en: "Temple of Heaven · Qianmen Street · Copper-Pot Lamb Hotpot",
                zh: "天坛祈年殿 · 前门大街老字号 · 老北京铜锅涮肉",
                fr: "Temple du Ciel · rue Qianmen · fondue pékinoise au mouton",
                ja: "天壇祈年殿 · 前門大街の老舗 · 銅鍋しゃぶしゃぶ",
                ru: "Храм Неба · улица Цяньмэнь · хого в медном котелке",
                es: "Templo del Cielo · calle Qianmen · hotpot pekinés de cordero",
                ko: "천단 기년전 · 전문대가 · 베이징 동냄비 양고기 훠궈",
                de: "Himmelstempel · Qianmen-Straße · Pekinger Kupfertopf-Hotpot"
            )
        case (.pkx, .long7h):
            return language.pick(
                en: "Temple of Heaven Park · Yangmeizhu Xiejie Hutong · Peking Roast Duck",
                zh: "天坛公园全景 · 杨梅竹斜街胡同 · 老字号挂炉烤鸭",
                fr: "Parc du Temple du Ciel · hutong Yangmeizhu Xiejie · canard laqué",
                ja: "天壇公園全域 · 楊梅竹斜街胡同 · 老舗北京ダック",
                ru: "Парк Храма Неба · хутун Янмэйчжу · утка по-пекински",
                es: "Parque del Templo del Cielo · hutong Yangmeizhu · pato laqueado",
                ko: "천단공원 · 양메이주셰제 후통 · 베이징 오리구이",
                de: "Himmelstempel-Park · Yangmeizhu-Hutong · Pekingente"
            )
        case (.pek, .short2h30):
            return language.pick(
                en: "Beixinqiao Crossroads · Guijie Lantern Food Street",
                zh: "北新桥老街区 · 簋街京味美食",
                fr: "Quartier Beixinqiao · rue gastronomique aux lanternes Guijie",
                ja: "北新橋の街並み · 簋街の提灯グルメ通り",
                ru: "Квартал Бэйсиньцяо · гастрономическая улица Гуйцзе",
                es: "Barrio Beixinqiao · calle gastronómica Guijie",
                ko: "베이신차오 옛거리 · 구이제 먹자골목",
                de: "Altstadt Beixinqiao · Laternen-Foodstreet Guijie"
            )
        case (.pek, .medium4h30):
            return language.pick(
                en: "Yonghegong Lama Temple · Guozijian Street · Wudaoying Hutong Cafes",
                zh: "雍和宫古刹 · 国子监红墙街 · 五道营胡同咖啡",
                fr: "Temple Yonghegong · rue Guozijian · cafés du hutong Wudaoying",
                ja: "雍和宮 · 国子監の赤壁通り · 五道営胡同カフェ",
                ru: "Храм Юнхэгун · улица Гоцзыцзянь · кофейни хутуна Удоин",
                es: "Templo Yonghegong · calle Guozijian · cafés en Wudaoying",
                ko: "옹화궁 · 국자감 붉은 담장길 · 우다오잉 후통 카페",
                de: "Lamatempel Yonghegong · Guozijian-Straße · Wudaoying-Cafés"
            )
        case (.pek, .long7h):
            return language.pick(
                en: "Lama Temple · Bell & Drum Towers · Shichahai Lakes & Roast Duck",
                zh: "雍和宫 · 钟鼓楼广场 · 什刹海湖畔与烤鸭",
                fr: "Temple des Lamas · Tours de la Cloche et du Tambour · lacs Shichahai et canard laqué",
                ja: "雍和宮 · 鐘鼓楼広場 · 什刹海と北京ダック",
                ru: "Юнхэгун · Башни Колокола и Барабана · озёра Шичахай и утка",
                es: "Templo de los Lamas · Torres de Campana y Tambor · lagos Shichahai",
                ko: "옹화궁 · 종고루 광장 · 스차하이 호수·베이징덕",
                de: "Lamatempel · Glocken- & Trommelturm · Shichahai-Seen & Pekingente"
            )
        case (.can, .short2h30):
            return language.pick(
                en: "Flower City Square · Cantonese Dim Sum Tea House",
                zh: "花城广场中轴线 · 珠江新城粤式早茶",
                fr: "Place Huacheng · maison de thé dim sum cantonais",
                ja: "花城広場の中軸線 · 珠江新城の広東飲茶",
                ru: "Площадь Хуачэн · кантонский димсам в чайной",
                es: "Plaza Ciudad de las Flores · casa de té dim sum cantonés",
                ko: "화청광장 · 주장신성 광둥식 딤섬 찻집",
                de: "Flower City Square · Kantonesisches Dim-Sum-Teehaus"
            )
        case (.can, .medium4h30):
            return language.pick(
                en: "Dian Dou De Dim Sum · Flower City Square · Canton Tower Riverfront",
                zh: "点都德粤式早茶 · 花城广场与大剧院 · 广州塔珠江滨江",
                fr: "Dim sum Dian Dou De · place Huacheng · rives de la Tour de Canton",
                ja: "点都徳の飲茶 · 花城広場と大劇院 · 広州タワー川沿い",
                ru: "Димсам Dian Dou De · площадь Хуачэн · набережная у Телебашни",
                es: "Dim sum Dian Dou De · plaza Huacheng · ribera Torre de Cantón",
                ko: "뎬더우더 딤섬 · 화청광장 · 광저우 타워 강변",
                de: "Dian Dou De Dim Sum · Flower City Square · Canton-Tower-Ufer"
            )
        case (.can, .long7h):
            return language.pick(
                en: "Zhujiang Dim Sum · Canton Tower Promenade · Shamian Island & Roast Goose",
                zh: "珠江新城早茶 · 广州塔滨江 · 沙面岛与广式烧鹅",
                fr: "Dim sum Zhujiang · promenade Tour de Canton · île de Shamian et oie rôtie",
                ja: "珠江新城の飲茶 · 広州タワー遊歩道 · 沙面島と広東ローストグース",
                ru: "Димсам в Чжуцзян · набережная Телебашни · остров Шамянь и жареный гусь",
                es: "Dim sum Zhujiang · paseo Torre de Cantón · isla Shamian y ganso asado",
                ko: "주장신성 딤섬 · 광저우 타워 산책로 · 사몐섬·거위구이",
                de: "Zhujiang Dim Sum · Canton-Tower-Promenade · Insel Shamian & Gans"
            )
        case (.tfu, .short2h30):
            return language.pick(
                en: "SKP Bamboo Fountain Park · Dan Dan & Sweet Water Noodles",
                zh: "成都SKP生机之塔 · 担担面与甜水面",
                fr: "Fontaine bambou SKP · nouilles Dan Dan et nouilles douces",
                ja: "成都SKP竹の噴水 · 担々麺と甜水面",
                ru: "Бамбуковый фонтан SKP · лапша даньдань и сладкая лапша",
                es: "Fuente de bambú SKP · fideos Dan Dan y fideos dulces",
                ko: "청두 SKP 대나무 분수 · 탄탄면·톈수이몐",
                de: "SKP-Bambusbrunnen · Dan-Dan- & Süßwassernudeln"
            )
        case (.tfu, .medium4h30):
            return language.pick(
                en: "Chunxi Rd Climbing Panda · Taikoo Li · Daci Temple Gaiwan Tea & mild/spicy Sichuan snacks",
                zh: "春熙路爬墙熊猫 · 成都太古里 · 大慈寺盖碗茶与微辣/麻辣川味小吃",
                fr: "Panda grimpeur Chunxi Rd · Taikoo Li · thé gaiwan au temple Daci et snacks doux/épicés",
                ja: "春熙路のパンダ像 · 太古里 · 大慈寺の蓋碗茶と控えめ辛口／麻辣スナック",
                ru: "Панда на Чуньсилу · Тайку Ли · чай гайвань в храме Дацы и мягкие/острые закуски",
                es: "Panda de Chunxi Rd · Taikoo Li · té gaiwan en templo Daci y tapas suaves o picantes",
                ko: "춘시루 판다 조형물 · 타이구리 · 대자사 개완차와 순한맛/마라 간식",
                de: "Kletter-Panda Chunxi Rd · Taikoo Li · Gaiwan-Tee im Daci-Tempel & milde/scharfe Snacks"
            )
        case (.tfu, .long7h):
            return language.pick(
                en: "Taikoo Li & Daci Temple · Heming Bamboo Teahouse · Kuanzhai Alley",
                zh: "太古里与大慈寺 · 人民公园鹤鸣茶社 · 宽窄巷子",
                fr: "Taikoo Li et temple Daci · maison de thé Heming · allées Kuanzhai",
                ja: "太古里と大慈寺 · 人民公園鶴鳴茶社 · 寛窄巷子",
                ru: "Тайку Ли и храм Дацы · чайная Хэмин в Народном парке · Куаньчжай",
                es: "Taikoo Li y templo Daci · casa de té Heming · callejones Kuanzhai",
                ko: "타이구리·대자사 · 인민공원 허밍 찻집 · 관착항자",
                de: "Taikoo Li & Daci-Tempel · Heming-Teehaus · Kuanzhai-Gassen"
            )
        case (.hkg, .short2h30):
            return language.pick(
                en: "West Kowloon Waterfront · Victoria Harbour Deck · Kowloon Dim Sum",
                zh: "西九文化区海滨长廊 · 维多利亚港观景台 · 九龙站港式点心",
                fr: "Front de mer West Kowloon · belvédère Victoria Harbour · dim sum à Kowloon",
                ja: "西九龍海浜プロムナード · ビクトリアハーバー展望 · 九龍駅点心",
                ru: "Набережная Западного Коулуна · вид на бухту Виктория · димсам у станции Коулун",
                es: "Paseo marítimo West Kowloon · mirador Victoria Harbour · dim sum en Kowloon",
                ko: "서구룡 해변 산책로 · 빅토리아 하버 전망대 · 구룡역 딤섬",
                de: "West-Kowloon-Promenade · Victoria-Harbour-Deck · Kowloon Dim Sum"
            )
        case (.hkg, .medium4h30):
            return language.pick(
                en: "Central Harbourfront · Star Ferry Crossing · Avenue of Stars",
                zh: "中环海滨与天星码头 · 天星小轮横渡维港 · 尖沙咀星光大道",
                fr: "Front de mer de Central · traversée en Star Ferry · Avenue des Stars",
                ja: "セントラル海浜 · スターフェリー横断 · アベニュー・オブ・スターズ",
                ru: "Набережная Сентрал · паром Star Ferry · Аллея звёзд",
                es: "Paseo de Central · cruce en Star Ferry · Avenida de las Estrellas",
                ko: "센트럴 하버프런트 · 스타페리 횡단 · 스타의 거리",
                de: "Central Harbourfront · Star-Ferry-Überfahrt · Avenue of Stars"
            )
        case (.hkg, .long7h):
            return language.pick(
                en: "Central Escalator & Egg Tarts · Victoria Peak View · Star Ferry Sunset",
                zh: "中环半山扶梯与蛋挞 · 太平山顶全景 · 天星小轮维港日落",
                fr: "Escalator de Mid-Levels et tartelettes · Pic Victoria · coucher de soleil Star Ferry",
                ja: "ミッドレベルエスカレーター＆エッグタルト · ビクトリアピーク · スターフェリー夕景",
                ru: "Эскалатор Мид-Левелс и яичные тарты · Пик Виктория · закат на Star Ferry",
                es: "Escaleras de Mid-Levels y tartas de huevo · Pico Victoria · atardecer en Star Ferry",
                ko: "미드레벨 에스컬레이터·에그타르트 · 빅토리아 피크 · 스타페리 노을",
                de: "Mid-Levels-Rolltreppe & Egg Tarts · Victoria Peak · Star-Ferry-Sonnenuntergang"
            )
        }
    }

    // MARK: - Full 8-Language Localized Airside Options (Zero EN/ZH Fallback)

    public static func airsideOptionName(id: String, language: LioLanguage) -> String {
        switch id {
        case "pvg-lounge":
            return language.pick(
                en: "PVG T2 Intl Lounge (D69 / D73)",
                zh: "浦东T2国际出发贵宾厅（D69/D73）",
                fr: "Salon international PVG T2 (D69 / D73)",
                ja: "浦東T2国際線出発ラウンジ（D69/D73）",
                ru: "Международный бизнес-зал PVG T2 (D69/D73)",
                es: "Sala VIP internacional PVG T2 (D69 / D73)",
                ko: "푸둥 T2 국제선 출발 라운지 (D69/D73)",
                de: "PVG T2 Internationale Lounge (D69 / D73)"
            )
        case "pvg-rest":
            return language.pick(
                en: "PVG Hourly Transit Rest Pods / Airport Hotel",
                zh: "浦东机场中转钟点休息舱 / 大众空港宾馆",
                fr: "Capsules de repos horaires PVG / Hôtel d’aéroport",
                ja: "浦東空港時間制レストポッド・空港ホテル",
                ru: "Почасовые капсулы отдыха PVG / отель аэропорта",
                es: "Cabinas de descanso por horas PVG / Hotel del aeropuerto",
                ko: "푸둥 공항 시간제 수면 캡슐 / 공항 호텔",
                de: "PVG Stunden-Ruhekabinen / Flughafenhotel"
            )
        case "pvg-dining":
            return language.pick(
                en: "T2 Airside Xiaolongbao & Noodle Court",
                zh: "T2候机区本帮小笼与云南米线餐区",
                fr: "Zone restauration T2 : xiaolongbao et nouilles",
                ja: "T2制限区域内 小籠包＆ヌードルコート",
                ru: "Фудкорт T2: сяолунбао и лапша",
                es: "Zona gastronómica T2: xiaolongbao y fideos",
                ko: "T2 탑승구역 샤오롱바오·쌀국수 푸드코트",
                de: "T2 Airside Xiaolongbao & Nudel-Foodcourt"
            )
        case "pkx-rest":
            return language.pick(
                en: "Aerotel Beijing (Inside PKX Terminal)",
                zh: "大兴机场遨途酒店（航站楼内钟点房）",
                fr: "Aerotel Pékin (dans le terminal PKX)",
                ja: "エアロテル北京（大興ターミナル内時間制）",
                ru: "Aerotel Пекин (внутри терминала PKX)",
                es: "Aerotel Pekín (dentro de la terminal PKX)",
                ko: "에어로텔 베이징 (다싱 터미널 내 시간제 객실)",
                de: "Aerotel Peking (direkt im PKX-Terminal)"
            )
        case "pkx-lounge":
            return language.pick(
                en: "PKX Intl Airside Lounge & Showers",
                zh: "大兴机场国际出发贵宾厅与淋浴间",
                fr: "Salon international PKX avec douches",
                ja: "大興国際線ラウンジ＆シャワー",
                ru: "Международный зал PKX с душами",
                es: "Sala VIP internacional PKX con duchas",
                ko: "다싱 국제선 라운지·샤워실",
                de: "PKX Internationale Lounge & Duschen"
            )
        case "pkx-dining":
            return language.pick(
                en: "5F Chinese Garden Courtyard & Terminal Dining",
                zh: "五层中国园庭院与京味简餐",
                fr: "Jardin chinois du 5e ét. et restaurants du terminal",
                ja: "5階中国庭園＆北京グルメレストラン",
                ru: "Китайский сад на 5-м эт. и кафе терминала",
                es: "Jardín chino 5.ª pl. y restaurantes de la terminal",
                ko: "5층 중국 정원 및 베이징 간편식당",
                de: "Chinesischer Garten (5. OG) & Terminal-Gastronomie"
            )
        case "pek-lounge":
            return language.pick(
                en: "PEK T3-E Intl BGS / Air China Lounge",
                zh: "首都机场T3-E国际出发贵宾休息室",
                fr: "Salon international PEK T3-E (BGS / Air China)",
                ja: "首都空港T3-E国際線ラウンジ",
                ru: "Международный зал PEK T3-E (BGS / Air China)",
                es: "Sala VIP internacional PEK T3-E",
                ko: "수도공항 T3-E 국제선 라운지",
                de: "PEK T3-E Internationale Lounge"
            )
        case "pek-rest":
            return language.pick(
                en: "PEK T3-E Airside Hourly Sleeping Cabins",
                zh: "T3-E隔离区钟点休息舱（免入境）",
                fr: "Cabines de repos horaires PEK T3-E (zone transit)",
                ja: "T3-E制限区域内 時間制スリーピングキャビン",
                ru: "Почасовые спальные капсулы PEK T3-E (без выхода)",
                es: "Cabinas de descanso por horas PEK T3-E",
                ko: "T3-E 환승구역 시간제 수면 캡슐",
                de: "PEK T3-E Airside-Schlafkabinen (stundenweise)"
            )
        case "pek-dining":
            return language.pick(
                en: "T3-E 24h Beijing Noodles & Tea Pavilion",
                zh: "T3-E 24小时京味面档与茶饮区",
                fr: "Nouilles pékinoises et salon de thé 24h/24 (T3-E)",
                ja: "T3-E 24時間北京麺＆ティーパビリオン",
                ru: "Круглосуточная лапшичная и чайная T3-E",
                es: "Fideos de Pekín y té 24h en T3-E",
                ko: "T3-E 24시간 베이징 국수·차 코너",
                de: "T3-E 24h Pekinger Nudeln & Teepavillon"
            )
        case "can-lounge":
            return language.pick(
                en: "CAN T2 / T3 Intl Lounge (Showers & Dim Sum)",
                zh: "白云 T2/T3 国际出发贵宾厅（淋浴+广式茶点）",
                fr: "Salon international CAN T2/T3 (douches et dim sum)",
                ja: "白雲 T2/T3 国際線ラウンジ（シャワー＆飲茶）",
                ru: "Международный зал CAN T2/T3 (душ и димсам)",
                es: "Sala VIP internacional CAN T2/T3 (duchas y dim sum)",
                ko: "바이윈 T2/T3 국제선 라운지 (샤워·딤섬)",
                de: "CAN T2/T3 Internationale Lounge (Duschen & Dim Sum)"
            )
        case "can-rest":
            return language.pick(
                en: "CAN T2 / T3 Sleep Pods & Hourly Rooms",
                zh: "白云 T2/T3 航站楼睡眠舱与钟点房",
                fr: "Capsules de sommeil et chambres horaires CAN T2/T3",
                ja: "白雲 T2/T3 スリープポッド・時間制ルーム",
                ru: "Спальные капсулы и почасовые комнаты CAN T2/T3",
                es: "Cápsulas de sueño y habitaciones por horas CAN T2/T3",
                ko: "바이윈 T2/T3 수면 캡슐 및 시간제 객실",
                de: "CAN T2/T3 Schlafkapseln & Stundenzimmer"
            )
        case "can-dining":
            return language.pick(
                en: "CAN T2 / T3 Airside Roast Goose & Wonton Court",
                zh: "T2/T3候机区广式烧鹅与云吞面食街",
                fr: "Zone restauration CAN T2/T3 : oie rôtie et wontons",
                ja: "T2/T3制限区域内 ローストグース＆ワンタン麺",
                ru: "Фудкорт CAN T2/T3: жареный гусь и вонтоны",
                es: "Zona gastronómica CAN T2/T3: ganso asado y wonton",
                ko: "T2/T3 탑승구역 광둥식 거위구이·완탕면",
                de: "CAN T2/T3 Airside Braten-Gans & Wantan-Gerichte"
            )
        case "tfu-lounge":
            return language.pick(
                en: "TFU T1 Intl Lounge (Showers & Noodles)",
                zh: "天府T1国际出发贵宾厅（淋浴+担担面）",
                fr: "Salon international TFU T1 (douches et nouilles)",
                ja: "天府T1国際線ラウンジ（シャワー＆担々麺）",
                ru: "Международный зал TFU T1 (душ и лапша)",
                es: "Sala VIP internacional TFU T1 (duchas y fideos)",
                ko: "톈푸 T1 국제선 라운지 (샤워·탄탄면)",
                de: "TFU T1 Internationale Lounge (Duschen & Nudeln)"
            )
        case "tfu-rest":
            return language.pick(
                en: "TFU GTC Airport Transit Hotel (Hourly)",
                zh: "天府GTC航站楼中转钟点酒店",
                fr: "Hôtel de transit TFU GTC (à l’heure)",
                ja: "天府GTCトランジットホテル（時間制）",
                ru: "Транзитный отель TFU GTC (почасово)",
                es: "Hotel de tránsito TFU GTC (por horas)",
                ko: "톈푸 GTC 공항 환승 호텔 (시간제)",
                de: "TFU GTC Flughafen-Transithotel (stundenweise)"
            )
        case "tfu-dining":
            return language.pick(
                en: "TFU T1 Sichuan Snacks & Panda Courtyard",
                zh: "T1候机区川味小吃与熊猫庭院",
                fr: "Snacks du Sichuan et patio Panda (TFU T1)",
                ja: "T1制限区域内 四川スナック＆パンダ中庭",
                ru: "Сычуаньские закуски и дворик панд (TFU T1)",
                es: "Bocados de Sichuan y patio Panda (TFU T1)",
                ko: "T1 탑승구역 쓰촨 간식 및 판다 정원",
                de: "TFU T1 Sichuan-Snacks & Panda-Innenhof"
            )
        case "hkg-lounge":
            return language.pick(
                en: "Plaza Premium Lounge (T1 Gates 1 / 35 / 60)",
                zh: "香港机场环亚贵宾室（1/35/60号闸口）",
                fr: "Plaza Premium Lounge (T1 portes 1 / 35 / 60)",
                ja: "プラザプレミアムラウンジ（T1 1・35・60番ゲート）",
                ru: "Plaza Premium Lounge (T1 выходы 1 / 35 / 60)",
                es: "Plaza Premium Lounge (T1 puertas 1 / 35 / 60)",
                ko: "플라자 프리미엄 라운지 (T1 1·35·60번 게이트)",
                de: "Plaza Premium Lounge (T1 Gates 1 / 35 / 60)"
            )
        case "hkg-rest":
            return language.pick(
                en: "Refreshhh by Aerotel (T1 Airside)",
                zh: "香港机场遨途隔离区淋浴与休息房",
                fr: "Refreshhh by Aerotel (zone transit T1)",
                ja: "リフレッシュ・バイ・エアロテル（T1制限区域）",
                ru: "Refreshhh by Aerotel (транзитная зона T1)",
                es: "Refreshhh by Aerotel (zona tránsito T1)",
                ko: "리프레시 바이 에어로텔 (T1 환승구역)",
                de: "Refreshhh by Aerotel (T1 Airside)"
            )
        default: // hkg-dining
            return language.pick(
                en: "HKG T1 Airside Roast Goose & Dim Sum",
                zh: "一号客运大楼候机区烧鹅与点心食街",
                fr: "Zone restauration HKG T1 : oie rôtie et dim sum",
                ja: "HKG T1制限区域内 ローストグース＆点心",
                ru: "Фудкорт HKG T1: жареный гусь и димсам",
                es: "Zona gastronómica HKG T1: ganso asado y dim sum",
                ko: "HKG T1 탑승구역 거위구이·딤섬 푸드코트",
                de: "HKG T1 Airside Braten-Gans & Dim Sum"
            )
        }
    }
}
