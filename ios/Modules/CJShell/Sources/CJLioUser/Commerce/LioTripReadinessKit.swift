import CJTripClient
import Foundation

/// One derived official-exclusive venue trust anchor inside Trip Readiness Kit (ADR-0018: 0% commission, zero partner cards).
struct LioReadinessOfficialAnchor: Identifiable, Equatable, Sendable {
    let ruleID: String
    let nameZH: String
    let nameEN: String
    let cityZH: String
    let cityEN: String
    let visitDay: LioTripDay?
    let windowDays: Int?
    let releaseTimeText: String?
    let opensAtBeijing: Date?
    let reminderFireAt: Date?
    let reminderAlreadySet: Bool
    let isMatchedInTrip: Bool
    let officialURL: URL
    let officialChannelNameZH: String
    let officialChannelNameEN: String
    let isStale: Bool

    /// Hard ADR-0018 invariant: official-exclusive venues NEVER have commercial links or affiliate commissions.
    let officialOnly: Bool = true
    let commissionRate: Int = 0
    let affiliateActive: Bool = false
    let commercialOfferURL: URL? = nil

    var id: String { "\(ruleID).\(visitDay?.description ?? "ref")" }

    func displayName(_ language: LioLanguage) -> String {
        language == .chinese ? nameZH : nameEN
    }

    func displayCity(_ language: LioLanguage) -> String {
        language == .chinese ? cityZH : cityEN
    }

    func countdownLabel(_ language: LioLanguage, now: Date) -> String {
        if isStale {
            return LioReadinessCopy.checkOfficialNotice(language)
        }
        if let opensAtBeijing {
            let seconds = opensAtBeijing.timeIntervalSince(now)
            if seconds <= 0 {
                return LioReadinessCopy.ticketsOpenNow(language)
            }
            let days = Int(seconds / 86_400)
            let hours = Int((seconds.truncatingRemainder(dividingBy: 86_400)) / 3600)
            if days > 0 {
                return LioReadinessCopy.opensInDays(days, hours: hours, language)
            }
            return LioReadinessCopy.opensInHours(max(1, hours), language)
        }
        if let days = windowDays, let clock = releaseTimeText {
            return LioReadinessCopy.ruleWindowWithTime(days: days, clock: clock, language)
        }
        if let days = windowDays {
            return LioReadinessCopy.ruleWindowOnly(days: days, language)
        }
        return LioReadinessCopy.regularEntryNotice(language)
    }
}

/// Complete save-to-gap derivation output for Trip Readiness Kit (Build 110 / B110-3).
struct LioTripReadinessSnapshot: Equatable, Sendable {
    let tripDays: Int
    let esimPlan: TripReadinessESIMPlan
    let matchedOfficialAnchors: [LioReadinessOfficialAnchor]
    let allTenOfficialAnchors: [LioReadinessOfficialAnchor]
    let hasDomesticFlight: Bool

    /// Convenience verifying all official-exclusive trust anchors exist and carry zero commissions.
    var satisfiesZeroCommissionTrustInvariant: Bool {
        let expectedCount = LioTripReadinessDeriver.allTenOfficialExclusiveRules.count
        return expectedCount >= 10
            && allTenOfficialAnchors.count == expectedCount
            && (allTenOfficialAnchors + matchedOfficialAnchors).allSatisfy {
                $0.officialOnly && $0.commissionRate == 0 && !$0.affiliateActive && $0.commercialOfferURL == nil
            }
    }
}

/// Pure deterministic save-to-gap Trip Readiness Kit engine (zero paid external APIs, zero LLM calls).
enum LioTripReadinessDeriver {
    private static let domesticFlightHints: [String] = [
        "国内航班", "飞往", "航班", "机场", "domestic flight", "fly to", "airport", "flight ",
    ]

    /// All 10 official-exclusive (`partnerLinks == false`) venues from the bundled SSOT rule table.
    static var allTenOfficialExclusiveRules: [LioAttractionBookingRule] {
        LioAttractionBookingRule.all.filter { !$0.partnerLinks }
    }

    static func derive(
        plan: LioPlanSummary?,
        profile: LioTripProfile?,
        device: TripDeviceCapabilitySnapshot = TripDeviceCapabilitySnapshot(),
        scheduledReminders: Set<String> = [],
        reminderScope: LioAttractionReminderScope = LioAttractionReminderScope(account: nil),
        now: Date = .now
    ) -> LioTripReadinessSnapshot {
        let inferredDays = profile?.stayDays ?? plan.map { max($0.days.count, 1) } ?? 7
        let tripDays = max(1, min(180, inferredDays))
        let esimPlan = TripReadinessESIMPlan.derive(tripDays: tripDays, device: device)

        let officialRules = allTenOfficialExclusiveRules
        let officialByID = Dictionary(uniqueKeysWithValues: officialRules.map { ($0.id, $0) })

        var matched: [LioReadinessOfficialAnchor] = []
        var seen = Set<String>()
        var hasFlight = false

        if let plan {
            let start = plan.startDate.flatMap(LioTripDay.init) ?? profile?.arrival
            for day in plan.days {
                let visit = day.date.flatMap(LioTripDay.init) ?? start?.tripDay(day.number)
                for item in day.items {
                    let combinedLower = "\(item.label) \(item.labelEN ?? "")".lowercased()
                    if domesticFlightHints.contains(where: { combinedLower.contains($0) }) {
                        hasFlight = true
                    }
                    guard let rule = LioAttractionBookingRule.match(
                        nameZH: item.label,
                        nameEN: item.labelEN ?? item.label
                    ), officialByID[rule.id] != nil else {
                        continue
                    }
                    let dedup = "\(rule.id)|\(visit?.description ?? "none")"
                    guard seen.insert(dedup).inserted else { continue }
                    matched.append(
                        makeAnchor(
                            rule: rule,
                            visit: visit,
                            isMatchedInTrip: true,
                            scheduledReminders: scheduledReminders,
                            reminderScope: reminderScope,
                            now: now
                        )
                    )
                }
            }
        }

        if let arrivalNo = profile?.arrivalNumber, !arrivalNo.isEmpty {
            // Two-letter IATA flight number prefix (e.g. CA/MU/CZ/HU) alongside multi-day China trip.
            let upper = arrivalNo.uppercased()
            if upper.count >= 4, upper.prefix(2).allSatisfy(\.isLetter) {
                hasFlight = hasFlight || tripDays >= 4
            }
        }

        let allTen = officialRules.map { rule in
            makeAnchor(
                rule: rule,
                visit: nil,
                isMatchedInTrip: matched.contains(where: { $0.ruleID == rule.id }),
                scheduledReminders: scheduledReminders,
                reminderScope: reminderScope,
                now: now
            )
        }

        return LioTripReadinessSnapshot(
            tripDays: tripDays,
            esimPlan: esimPlan,
            matchedOfficialAnchors: matched,
            allTenOfficialAnchors: allTen,
            hasDomesticFlight: hasFlight
        )
    }

    private static func makeAnchor(
        rule: LioAttractionBookingRule,
        visit: LioTripDay?,
        isMatchedInTrip: Bool,
        scheduledReminders: Set<String>,
        reminderScope: LioAttractionReminderScope,
        now: Date
    ) -> LioReadinessOfficialAnchor {
        let stale = rule.isStale(on: now)
        var opensAt: Date? = nil
        var fireAt: Date? = nil
        var reminderSet = false

        if let visit {
            let visitDate = visit.start(in: LioTripChecklist.beijing)
            let remID = LioAttractionReminder.reminderID(for: rule, visit: visitDate, scope: reminderScope)
            reminderSet = scheduledReminders.contains(remID)
            switch LioAttractionReminder.plan(for: rule, visit: visitDate, now: now) {
            case .exact(let opens, let fire):
                opensAt = opens
                fireAt = fire
            case .firstDay(let day, let fire):
                opensAt = day
                fireAt = fire
            case .opensSoon(let opens):
                opensAt = opens
            case .alreadyOpen, .unknownWindow, .notNeeded, .pastVisit, .stale:
                break
            }
        }

        return LioReadinessOfficialAnchor(
            ruleID: rule.id,
            nameZH: rule.nameZH,
            nameEN: rule.nameEN,
            cityZH: rule.cityZH,
            cityEN: rule.cityEN,
            visitDay: visit,
            windowDays: stale ? nil : rule.windowDays,
            releaseTimeText: stale ? nil : rule.releaseTime?.text,
            opensAtBeijing: opensAt,
            reminderFireAt: fireAt,
            reminderAlreadySet: reminderSet,
            isMatchedInTrip: isMatchedInTrip,
            officialURL: rule.officialChannel.url,
            officialChannelNameZH: rule.officialChannel.nameZH,
            officialChannelNameEN: rule.officialChannel.nameEN,
            isStale: stale
        )
    }
}

/// Complete 8-language copy for Trip Readiness Kit and CH/A / Carrier-Locked physical SIM fallback.
enum LioReadinessCopy {
    private static func russianHours(_ count: Int) -> String {
        switch LioPluralCategory.integer(count, for: .russian) {
        case .one: "\(count) час"
        case .few: "\(count) часа"
        default: "\(count) часов"
        }
    }

    static func kitTitle(_ l: LioLanguage) -> String {
        l.pick(
            en: "Trip Readiness Kit",
            zh: "行程就绪作战包",
            fr: "Kit de préparation",
            ja: "渡航準備キット",
            ru: "Набор готовности к поездке",
            es: "Kit de preparación",
            ko: "여행 준비 키트",
            de: "Reisevorbereitungs-Kit"
        )
    }

    static func derivedBadge(_ l: LioLanguage) -> String {
        l.pick(
            en: "Auto-derived from your trip",
            zh: "按已存行程自动推导",
            fr: "Déduit automatiquement du voyage",
            ja: "旅程から自動算出",
            ru: "Рассчитано по маршруту",
            es: "Calculado según tu viaje",
            ko: "일정 기반 자동 계산",
            de: "Automatisch aus deiner Reise abgeleitet"
        )
    }

    static func esimTierSummary(tripDays: Int, bufferDays: Int, tierDays: Int, dataGB: Int, _ l: LioLanguage) -> String {
        switch l {
        case .english:
            "\(tripDays)d trip + 1 buffer day = \(bufferDays)d → Recommended \(tierDays)-day / \(dataGB) GB eSIM"
        case .chinese:
            "\(tripDays) 天行程 + 1 天缓冲 = \(bufferDays) 天 → 推荐 \(tierDays) 天 / \(dataGB) GB eSIM 档位"
        case .french:
            "Voyage \(tripDays) j + 1 j marge = \(bufferDays) j → Forfait recommandé \(tierDays) j / \(dataGB) Go"
        case .japanese:
            "\(tripDays)日間 + 予備1日 = \(bufferDays)日 → 推奨 \(tierDays)日 / \(dataGB) GB eSIM"
        case .russian:
            "\(LioVisaStayCopy.russianDays(tripDays)) + 1 день запаса = \(LioVisaStayCopy.russianDays(bufferDays)) → Рекомендуем eSIM на \(LioVisaStayCopy.russianDays(tierDays)) / \(dataGB) ГБ"
        case .spanish:
            "Viaje de \(tripDays) d + 1 d margen = \(bufferDays) d → Recomendado \(tierDays) d / \(dataGB) GB"
        case .korean:
            "\(tripDays)일 일정 + 여유 1일 = \(bufferDays)일 → 추천 \(tierDays)일 / \(dataGB) GB eSIM"
        case .german:
            "\(LioVisaStayCopy.germanDays(tripDays)) Reise + 1 Puffertag = \(LioVisaStayCopy.germanDays(bufferDays)) → Empfohlen: \(tierDays) Tage / \(dataGB) GB eSIM"
        }
    }

    static func fallbackHeading(_ eligibility: TripDeviceESIMEligibility, _ l: LioLanguage) -> String {
        switch eligibility {
        case .mainlandChinaDualPhysicalSIM:
            l.pick(
                en: "Mainland China dual-SIM iPhone (CH/A) detected — Physical SIM & +86 alternatives",
                zh: "检测到国行双实体卡机型（CH/A）— 已自动切换实体卡与合规 +86 方案",
                fr: "iPhone double SIM Chine continentale (CH/A) — Alternatives SIM physique & +86",
                ja: "中国本土向けデュアルSIM端末（CH/A）を検出 — 物理SIM・+86代替案内",
                ru: "Обнаружен iPhone с 2 физическими SIM (CH/A) — Физическая SIM и +86",
                es: "iPhone dual SIM de China continental (CH/A) — Alternativas SIM física y +86",
                ko: "중국 본토 듀얼 물리 SIM 모델(CH/A) 감지 — 공항 유심 및 +86 대안 안내",
                de: "Dual-SIM-iPhone aus Festlandchina (CH/A) erkannt — Physische SIM & +86-Optionen"
            )
        case .carrierLocked:
            l.pick(
                en: "Carrier-locked iPhone — Airport SIM / Pocket Wi-Fi & +86 guide",
                zh: "运营商锁网机 — 推荐机场随身 Wi-Fi、实体卡与合规 +86 方案",
                fr: "iPhone verrouillé opérateur — Wi-Fi de poche, SIM aéroport & +86",
                ja: "SIMロック端末 — 空港Wi-Fi・物理SIM・+86副番号ガイド",
                ru: "Телефон привязан к оператору — Карманный Wi-Fi, SIM в аэропорту и +86",
                es: "iPhone con bloqueo de operador — Wi-Fi portátil, SIM y guía +86",
                ko: "통신사 잠금 기기 — 공항 포켓 Wi-Fi, 물리 SIM 및 +86 안내",
                de: "iPhone mit SIM-Lock — Flughafen-SIM / Pocket-WLAN & +86-Leitfaden"
            )
        case .hardwareUnsupported:
            l.pick(
                en: "No eSIM hardware — Airport physical SIM & compliant +86 guide",
                zh: "设备不支持 eSIM — 已自动切换机场实体卡与合规 +86 指引",
                fr: "Sans eSIM — Guide SIM physique aéroport et numéro +86 conforme",
                ja: "eSIM非対応端末 — 空港物理SIM・公式+86番号ガイド",
                ru: "Без поддержки eSIM — Физическая SIM в аэропорту и +86",
                es: "Sin hardware eSIM — Guía de SIM física en aeropuerto y +86",
                ko: "eSIM 미지원 기기 — 공항 물리 SIM 및 공식 +86 안내",
                de: "Keine eSIM-Hardware — Physische Flughafen-SIM & konformer +86-Leitfaden"
            )
        case .esimReady:
            l.pick(
                en: "Device ready for eSIM",
                zh: "当前设备支持 eSIM",
                fr: "Appareil compatible eSIM",
                ja: "eSIM利用可能",
                ru: "Устройство готово к eSIM",
                es: "Dispositivo listo para eSIM",
                ko: "eSIM 사용 가능 기기",
                de: "Gerät unterstützt eSIM"
            )
        }
    }

    static func fallbackOptionTitle(_ option: TripConnectivityFallbackOption, _ l: LioLanguage) -> String {
        switch option {
        case .airportPhysicalTouristSIM:
            l.pick(
                en: "Airport Physical Tourist SIM Counter",
                zh: "机场到达厅实体旅游 SIM 卡柜台",
                fr: "Comptoir SIM touristique physique à l'aéroport",
                ja: "空港到着ロビー 物理観光SIMカウンター",
                ru: "Стойка физических туристических SIM в аэропорту",
                es: "Mostrador de SIM física turística en el aeropuerto",
                ko: "공항 입국장 실물 여행자 SIM 카운터",
                de: "Schalter für physische Touristen-SIM am Flughafen"
            )
        case .compliantPlus86SecondaryNumber:
            l.pick(
                en: "Compliant +86 SMS Secondary Number (eSender / CMLink)",
                zh: "合规 +86 短信副号指引（易博通 / CMLink）",
                fr: "Numéro secondaire SMS +86 conforme (eSender / CMLink)",
                ja: "公式 +86 SMS 副番号ガイド（eSender / CMLink）",
                ru: "Официальный доп. номер +86 для SMS (eSender / CMLink)",
                es: "Número secundario SMS +86 oficial (eSender / CMLink)",
                ko: "합법 +86 SMS 보조 번호 안내 (eSender / CMLink)",
                de: "Konforme +86-SMS-Zweitnummer (eSender / CMLink)"
            )
        case .airportPocketWiFi:
            l.pick(
                en: "Airport Pocket 4G/5G Wi-Fi Rental",
                zh: "机场随身 4G/5G Wi-Fi 租借",
                fr: "Location de Wi-Fi de poche 4G/5G à l'aéroport",
                ja: "空港ポケット 4G/5G Wi-Fi レンタル",
                ru: "Аренда карманного 4G/5G Wi-Fi в аэропорту",
                es: "Alquiler de Wi-Fi portátil 4G/5G en aeropuerto",
                ko: "공항 포켓 4G/5G Wi-Fi 대여",
                de: "Pocket-4G/5G-WLAN-Verleih am Flughafen"
            )
        }
    }

    static func fallbackOptionDetail(_ option: TripConnectivityFallbackOption, _ l: LioLanguage) -> String {
        switch option {
        case .airportPhysicalTouristSIM:
            l.pick(
                en: "Pick up a 7–30 day China Unicom / China Mobile tourist SIM with +86 SMS & data at PVG, PEK, PKX, CAN, SZX, or TFU arrival halls with your passport.",
                zh: "抵达浦东/首都/大兴/白云/宝安/天府机场到达厅后，可凭护照在运营商柜台现场办理 7–30 天短期旅游实体卡（含 +86 短信与流量）。",
                fr: "Retirez une SIM touristique 7–30 j (China Unicom / Mobile) avec +86 et données aux arrivées de PVG, PEK, PKX, CAN, SZX ou TFU avec votre passeport.",
                ja: "PVG・PEK・PKX・CAN・SZX・TFUなどの到着ロビーでパスポートを提示し、7〜30日用の+86付き物理SIMを購入できます。",
                ru: "Получите туристическую SIM на 7–30 дней (с +86 и интернетом) по паспорту на стойках прилёта в PVG, PEK, PKX, CAN, SZX или TFU.",
                es: "Recoge una SIM física turística de 7–30 días con +86 y datos en llegadas de PVG, PEK, PKX, CAN, SZX o TFU presentando tu pasaporte.",
                ko: "PVG·PEK·PKX·CAN·SZX·TFU 공항 입국장에서 여권으로 7~30일 +86 포함 실물 여행자 SIM을 수령할 수 있습니다.",
                de: "Hole dir mit deinem Reisepass eine 7–30-Tage-Touristen-SIM (China Unicom / Mobile) mit +86-SMS & Daten in den Ankunftshallen von PVG, PEK, PKX, CAN, SZX oder TFU."
            )
        case .compliantPlus86SecondaryNumber:
            l.pick(
                en: "Real-name passport verification happens 100% on the licensed carrier's own page — Go2China never collects or stores passport photos.",
                zh: "用于接收景区、寄存柜与打车验证码。实名制认证 100% 在持牌运营商官方页面完成，Go2China 绝不接触护照照片。",
                fr: "La vérification d'identité se fait 100 % sur le site officiel de l'opérateur agréé — Go2China ne collecte jamais de photo de passeport.",
                ja: "実名認証は100%認可通信事業者の公式サイトで行われ、Go2Chinaがパスポート写真を収集・保存することはありません。",
                ru: "Верификация паспорта проходит на 100% на сайте лицензированного оператора — Go2China никогда не собирает фото паспорта.",
                es: "La verificación de pasaporte ocurre al 100 % en el sitio del operador con licencia; Go2China nunca recopila fotos de pasaporte.",
                ko: "실명 인증은 100% 인가 통신사 공식 페이지에서만 진행되며 Go2China는 여권 사진을 수집하지 않습니다.",
                de: "Die Pass-Identitätsprüfung erfolgt zu 100 % auf der Seite des lizenzierten Anbieters — Go2China erfasst oder speichert niemals Passfotos."
            )
        case .airportPocketWiFi:
            l.pick(
                en: "Best backup for carrier-locked phones or groups: no SIM swap or carrier unlock needed.",
                zh: "最适合运营商锁网机或多人同行：无需解锁手机或换卡，到达厅即取即还。",
                fr: "Idéal pour un téléphone verrouillé ou un groupe : aucun déverrouillage ni changement de SIM.",
                ja: "SIMロック端末やグループ旅行に最適：ロック解除やSIM交換不要で利用できます。",
                ru: "Лучший вариант для заблокированного телефона или группы: без разблокировки и замены SIM.",
                es: "Ideal para móviles con bloqueo de operador o grupos: sin desbloquear ni cambiar la SIM.",
                ko: "통신사 잠금 기기나 단체 여행에 적합하며 잠금 해제나 유심 교체가 필요 없습니다.",
                de: "Beste Alternative für Geräte mit SIM-Lock oder Gruppen: kein SIM-Wechsel und keine Entsperrung nötig."
            )
        }
    }

    static func officialTrustSectionTitle(_ l: LioLanguage) -> String {
        l.pick(
            en: "10 Official-Exclusive Venues · Free Ticket Countdown (0% Commission)",
            zh: "10 大官方独家场馆 · 免费抢票倒计时（零返佣信任锚）",
            fr: "10 sites officiels exclusifs · Compte à rebours gratuit (0 % commission)",
            ja: "公式限定10施設 · 無料チケット発売カウントダウン（手数料0%）",
            ru: "10 официальных площадок · Бесплатный таймер билетов (0% комиссии)",
            es: "10 recintos oficiales exclusivos · Cuenta atrás gratis (0 % comisión)",
            ko: "10대 공식 독점 명소 · 무료 티켓 오픈 카운트다운 (수수료 0%)",
            de: "10 rein offizielle Stätten · Kostenloser Ticket-Countdown (0 % Provision)"
        )
    }

    static func officialTrustSubtitle(_ l: LioLanguage) -> String {
        l.pick(
            en: "Zero markup, zero third-party partner ads. Book only through the official channel.",
            zh: "坚持零返佣与零加价承诺，绝无商业导流卡片，仅直达官方预约渠道。",
            fr: "Zéro commission, aucune pub partenaire. Réservez uniquement via le canal officiel.",
            ja: "仲介手数料ゼロ・商業広告なし。公式チャネルのみで予約してください。",
            ru: "Без наценок и коммерческих партнёров. Бронирование только на официальном сайте.",
            es: "Cero comisiones y cero anuncios comerciales. Reserva solo en el canal oficial.",
            ko: "수수료 0%, 상업 제휴 광고 없음. 오직 공식 채널로만 예약하세요.",
            de: "Kein Aufschlag, keine Partnerwerbung. Buche ausschließlich über den offiziellen Kanal."
        )
    }

    static func setAlarmLabel(_ l: LioLanguage) -> String {
        l.pick(en: "Remind me", zh: "设放票提醒", fr: "Rappel", ja: "通知を設定", ru: "Напомнить", es: "Recordar", ko: "알림 설정", de: "Erinnern")
    }

    static func alarmSetLabel(_ l: LioLanguage) -> String {
        l.pick(en: "Reminder set", zh: "已设提醒", fr: "Rappel actif", ja: "設定済み", ru: "Установлено", es: "Activado", ko: "알림 설정됨", de: "Erinnerung aktiv")
    }

    static func openOfficialChannel(_ l: LioLanguage) -> String {
        l.pick(en: "Official channel", zh: "官方渠道", fr: "Canal officiel", ja: "公式サイト", ru: "Официальный сайт", es: "Canal oficial", ko: "공식 채널", de: "Offizieller Kanal")
    }

    static func checkOfficialNotice(_ l: LioLanguage) -> String {
        l.pick(en: "Check official schedule", zh: "请核对官方最新放票时间", fr: "Vérifiez l'horaire officiel", ja: "公式スケジュールを確認", ru: "Уточните на официальном сайте", es: "Consulta el horario oficial", ko: "공식 일정을 확인하세요", de: "Offiziellen Zeitplan prüfen")
    }

    static func ticketsOpenNow(_ l: LioLanguage) -> String {
        l.pick(en: "Booking window open now", zh: "当前已开放预约", fr: "Réservation ouverte", ja: "予約受付中", ru: "Бронирование открыто", es: "Reserva abierta ahora", ko: "지금 예약 가능", de: "Buchungsfenster geöffnet")
    }

    static func opensInDays(_ days: Int, hours: Int, _ l: LioLanguage) -> String {
        switch l {
        case .english: "Opens in \(days)d \(hours)h (Beijing time)"
        case .chinese: "距放票还有 \(days) 天 \(hours) 小时（北京时间）"
        case .french: "Ouverture dans \(days) j \(hours) h (Pékin)"
        case .japanese: "発売まであと \(days)日\(hours)時間（北京時間）"
        case .russian: "Открытие через \(LioVisaStayCopy.russianDays(days)) \(russianHours(hours)) (Пекин)"
        case .spanish: "Abre en \(days) d \(hours) h (Pekín)"
        case .korean: "오픈까지 \(days)일 \(hours)시간 (베이징 시간)"
        case .german: "Öffnet in \(days) T \(hours) Std. (Pekinger Zeit)"
        }
    }

    static func opensInHours(_ hours: Int, _ l: LioLanguage) -> String {
        switch l {
        case .english: "Opens in \(hours)h (Beijing time)"
        case .chinese: "距放票还有 \(hours) 小时（北京时间）"
        case .french: "Ouverture dans \(hours) h (Pékin)"
        case .japanese: "発売まであと \(hours)時間（北京時間）"
        case .russian: "Открытие через \(russianHours(hours)) (Пекин)"
        case .spanish: "Abre en \(hours) h (Pekín)"
        case .korean: "오픈까지 \(hours)시간 (베이징 시간)"
        case .german: "Öffnet in \(hours) Std. (Pekinger Zeit)"
        }
    }

    static func ruleWindowWithTime(days: Int, clock: String, _ l: LioLanguage) -> String {
        switch l {
        case .english: "Opens \(days) days ahead at \(clock) Beijing time"
        case .chinese: "提前 \(days) 天 \(clock)（北京时间）放票"
        case .french: "Ouverture \(days) j avant à \(clock) (Pékin)"
        case .japanese: "\(days)日前の \(clock)（北京時間）に発売"
        case .russian: "За \(LioVisaStayCopy.russianDays(days)) в \(clock) по Пекину"
        case .spanish: "Abre \(days) días antes a las \(clock) (Pekín)"
        case .korean: "\(days)일 전 \(clock)(베이징 시간) 오픈"
        case .german: "Öffnet \(LioVisaStayCopy.germanDays(days)) vorher um \(clock) (Pekinger Zeit)"
        }
    }

    static func ruleWindowOnly(days: Int, _ l: LioLanguage) -> String {
        switch l {
        case .english: "Book up to \(days) days ahead"
        case .chinese: "最多提前 \(days) 天官方预约"
        case .french: "Réservation jusqu'à \(days) jours avant"
        case .japanese: "最長 \(days) 日前から公式予約"
        case .russian: "Бронирование за \(LioVisaStayCopy.russianDays(days))"
        case .spanish: "Reserva hasta \(days) días antes"
        case .korean: "최대 \(days)일 전 공식 예약"
        case .german: "Buchbar bis zu \(LioVisaStayCopy.germanDays(days)) im Voraus"
        }
    }

    static func regularEntryNotice(_ l: LioLanguage) -> String {
        l.pick(
            en: "Regular galleries walk-in; special halls require official booking",
            zh: "常设展免约，特展/专馆需官方预约",
            fr: "Accès libre ; salles spéciales sur réservation officielle",
            ja: "常設展は予約不要・特別展は公式予約が必要",
            ru: "Основной вход свободный; спецзалы по официальной записи",
            es: "Galerías generales sin cita; salas especiales con reserva oficial",
            ko: "상설전 무료 입장 · 특별전은 공식 예약 필요",
            de: "Ständige Galerien ohne Termin; Sonderhallen erfordern offizielle Buchung"
        )
    }

    static func domesticFlight3CAlert(_ l: LioLanguage) -> String {
        l.pick(
            en: "Domestic flight detected: scan your power bank for a clear 3C (CCC) mark before security (effective 2025-06-28).",
            zh: "检测到国内航班行程：出发前请用 3C 充电宝安检秒扫仪核对铭牌（2025-06-28 起无 3C 标高风险没收）。",
            fr: "Vol intérieur détecté : vérifiez le marquage 3C (CCC) de votre batterie externe avant le contrôle.",
            ja: "中国国内線を検出：保安検査前にモバイルバッテリーの3C（CCC）表示を確認してください。",
            ru: "Обнаружен внутренний рейс: проверьте маркировку 3C (CCC) на пауэрбанке до досмотра.",
            es: "Vuelo nacional detectado: revisa la marca 3C (CCC) de tu batería externa antes del control.",
            ko: "중국 국내선 감지: 보안검색 전 보조배터리의 3C(CCC) 인증 마크를 확인하세요.",
            de: "Inlandsflug erkannt: Prüfe deine Powerbank vor der Sicherheitskontrolle auf ein gut lesbares 3C-(CCC-)Zeichen (gültig ab 28.06.2025)."
        )
    }
}

#if os(iOS)
import SwiftUI

/// Inline Physical SIM + Compliant +86 fallback card shown whenever a device is CH/A or carrier-locked.
struct LioPhysicalSIMFallbackCard: View {
    let language: LioLanguage
    let eligibility: TripDeviceESIMEligibility

    var body: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
            Label(LioReadinessCopy.fallbackHeading(eligibility, language), systemImage: "simcard.2")
                .font(.subheadline.weight(.semibold))
                .foregroundStyle(LioTheme.vermilion)
                .fixedSize(horizontal: false, vertical: true)
            ForEach(TripConnectivityFallbackOption.allCases) { option in
                VStack(alignment: .leading, spacing: 2) {
                    Text(LioReadinessCopy.fallbackOptionTitle(option, language))
                        .font(.footnote.weight(.semibold))
                        .foregroundStyle(LioTheme.ink)
                        .fixedSize(horizontal: false, vertical: true)
                    Text(LioReadinessCopy.fallbackOptionDetail(option, language))
                        .font(.caption)
                        .foregroundStyle(LioTheme.inkSecondary)
                        .fixedSize(horizontal: false, vertical: true)
                }
                .padding(LioTheme.Spacing.xs)
                .frame(maxWidth: .infinity, alignment: .leading)
                .background(LioTheme.surfaceSunken, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small))
            }
        }
        .padding(LioTheme.Spacing.md)
        .frame(maxWidth: .infinity, alignment: .leading)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
        .accessibilityIdentifier("lio.readiness.physical-sim-fallback")
    }
}

/// Compact Trip Readiness Kit card mounted in Trips (save-to-gap derivation + 10 official-exclusive trust anchors).
struct LioTripReadinessKitCard: View {
    let language: LioLanguage
    let snapshot: LioTripReadinessSnapshot
    var onOpenESIM: (() -> Void)? = nil
    var onOpenAllAnchors: (() -> Void)? = nil

    @State private var expanded = false
    @Environment(\.openURL) private var openURL

    var body: some View {
        DisclosureGroup(isExpanded: $expanded) {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
                esimSection
                if snapshot.hasDomesticFlight {
                    Label(LioReadinessCopy.domesticFlight3CAlert(language), systemImage: "battery.100percent.bolt")
                        .font(.caption.weight(.semibold))
                        .foregroundStyle(LioTheme.vermilion)
                        .fixedSize(horizontal: false, vertical: true)
                        .padding(LioTheme.Spacing.xs)
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .background(LioTheme.surfaceSunken, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small))
                        .accessibilityIdentifier("lio.readiness.3c-alert")
                }
                officialAnchorsSection
            }
            .padding(.top, LioTheme.Spacing.sm)
        } label: {
            HStack(spacing: LioTheme.Spacing.xs) {
                Image(systemName: "checklist.checked")
                    .font(.body.weight(.semibold))
                    .foregroundStyle(LioTheme.jade)
                    .accessibilityHidden(true)
                VStack(alignment: .leading, spacing: 2) {
                    Text(LioReadinessCopy.kitTitle(language))
                        .font(.subheadline.weight(.semibold))
                        .foregroundStyle(LioTheme.ink)
                    Text(LioReadinessCopy.derivedBadge(language))
                        .font(.caption)
                        .foregroundStyle(LioTheme.inkSecondary)
                }
                Spacer(minLength: 4)
            }
        }
        .padding(LioTheme.Spacing.md)
        .frame(maxWidth: .infinity, alignment: .leading)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
        .accessibilityIdentifier("lio.readiness.kit-card")
    }

    @ViewBuilder
    private var esimSection: some View {
        let plan = snapshot.esimPlan
        if plan.recommendsPhysicalSIMFallback {
            LioPhysicalSIMFallbackCard(language: language, eligibility: plan.eligibility)
        } else {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                Text(LioReadinessCopy.esimTierSummary(
                    tripDays: plan.tripDays,
                    bufferDays: plan.bufferedCoverageDays,
                    tierDays: plan.recommendedTierDays,
                    dataGB: plan.suggestedDataGB,
                    language
                ))
                .font(.footnote.weight(.semibold))
                .foregroundStyle(LioTheme.ink)
                .fixedSize(horizontal: false, vertical: true)

                if let onOpenESIM {
                    Button(action: onOpenESIM) {
                        Label(LioESIMCopy.pageTitle(language), systemImage: "esim")
                            .frame(maxWidth: .infinity, minHeight: 44)
                    }
                    .buttonStyle(LioSecondaryButtonStyle())
                    .accessibilityIdentifier("lio.readiness.open-esim")
                }
            }
            .padding(LioTheme.Spacing.sm)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(LioTheme.surfaceSunken, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small))
        }
    }

    private var officialAnchorsSection: some View {
        let items = snapshot.matchedOfficialAnchors.isEmpty
            ? Array(snapshot.allTenOfficialAnchors.prefix(4))
            : snapshot.matchedOfficialAnchors
        return VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            Text(LioReadinessCopy.officialTrustSectionTitle(language))
                .font(.footnote.weight(.bold))
                .foregroundStyle(LioTheme.ink)
                .fixedSize(horizontal: false, vertical: true)
            Text(LioReadinessCopy.officialTrustSubtitle(language))
                .font(.caption2)
                .foregroundStyle(LioTheme.inkSecondary)
                .fixedSize(horizontal: false, vertical: true)

            ForEach(items) { anchor in
                HStack(alignment: .top, spacing: LioTheme.Spacing.xs) {
                    VStack(alignment: .leading, spacing: 2) {
                        Text("\(anchor.displayName(language)) · \(anchor.displayCity(language))")
                            .font(.caption.weight(.semibold))
                            .foregroundStyle(LioTheme.ink)
                        Text(anchor.countdownLabel(language, now: .now))
                            .font(.caption2)
                            .foregroundStyle(LioTheme.inkSecondary)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                    Spacer(minLength: 4)
                    Button {
                        openURL(anchor.officialURL)
                    } label: {
                        Text(LioReadinessCopy.openOfficialChannel(language))
                            .font(.caption2.weight(.semibold))
                    }
                    .buttonStyle(.bordered)
                    .accessibilityIdentifier("lio.readiness.official.\(anchor.ruleID)")
                }
                .padding(LioTheme.Spacing.xs)
                .background(LioTheme.surfaceSunken, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small))
            }

            if let onOpenAllAnchors {
                Button(action: onOpenAllAnchors) {
                    Text("\(LioReadinessCopy.officialTrustSectionTitle(language)) (\(snapshot.allTenOfficialAnchors.count))")
                        .font(.caption.weight(.semibold))
                        .frame(maxWidth: .infinity, minHeight: 40)
                }
                .buttonStyle(LioSecondaryButtonStyle())
                .accessibilityIdentifier("lio.readiness.official-all")
            }
        }
    }
}
#endif
