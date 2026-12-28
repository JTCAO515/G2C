#if os(iOS)
import SwiftUI

/// Dispatcher for the 5 planned Toolkit commerce preview pages.
/// Mounted only when `LioCommercePreviewModeFeature.isEnabled()` is `true`.
struct LioPreviewServiceDetailView: View {
    let kind: LioPreviewServiceKind
    let language: LioLanguage

    var body: some View {
        Group {
            switch kind {
            case .airportTransfer:
                LioPreviewTransferView(language: language)
            case .luggageExpress:
                LioPreviewLuggageView(language: language)
            case .travelInsurance:
                LioPreviewInsuranceView(language: language)
            case .pharmacyCard:
                LioPreviewPharmacyCardView(language: language)
            case .diningDeposit:
                LioPreviewDiningDepositView(language: language)
            }
        }
        .foregroundStyle(LioTheme.ink)
        .tint(LioTheme.vermilion)
        .lioPageCanvas()
        .lioNavigationBarBackground()
        .navigationTitle(kind.title(language))
        .navigationBarTitleDisplayMode(.inline)
    }
}

// MARK: - 1. Airport Transfer Preview

private struct LioPreviewTransferView: View {
    let language: LioLanguage
    @State private var airport: LioPreviewAirport = .pvg
    @State private var flightNumber = "SM0001"
    @State private var travelerName = "SAMPLE TRAVELER"
    @State private var selectedVehicleID = LioCommercePreviewData.transferVehicles[0].id
    @State private var showPickupCard = false

    private var selectedVehicle: LioPreviewTransferVehicle {
        LioCommercePreviewData.transferVehicles.first { $0.id == selectedVehicleID }
            ?? LioCommercePreviewData.transferVehicles[0]
    }

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.md) {
                LioCommercePreviewBanner(
                    language: language,
                    subtitle: LioCommercePreviewCopy.servicePreviewSubtitle(language)
                )

                VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
                    Text(language.pick(
                        en: "Flight & airport",
                        zh: "机场与航班信息",
                        fr: "Vol et aéroport",
                        ja: "空港・フライト情報",
                        ru: "Рейс и аэропорт",
                        es: "Vuelo y aeropuerto",
                        ko: "공항 및 항공편 정보",
                        de: "Flug & Flughafen"
                    ))
                    .font(.headline)
                    .accessibilityAddTraits(.isHeader)
                    Picker(
                        language.pick(
                            en: "Airport",
                            zh: "机场",
                            fr: "Aéroport",
                            ja: "空港",
                            ru: "Аэропорт",
                            es: "Aeropuerto",
                            ko: "공항",
                            de: "Flughafen"
                        ),
                        selection: $airport
                    ) {
                        ForEach(LioPreviewAirport.allCases) { item in
                            Text(verbatim: item.label(language)).tag(item)
                        }
                    }
                    .pickerStyle(.menu)
                    .frame(minHeight: 44)
                    .accessibilityIdentifier("lio.preview.transfer.airport")

                    TextField(
                        language.pick(
                            en: "Sample flight number",
                            zh: "示例航班号",
                            fr: "Numéro de vol (exemple)",
                            ja: "サンプル便名",
                            ru: "Пример номера рейса",
                            es: "Número de vuelo (muestra)",
                            ko: "샘플 항공편명",
                            de: "Beispiel-Flugnummer"
                        ),
                        text: $flightNumber
                    )
                    .textInputAutocapitalization(.characters)
                    .autocorrectionDisabled()
                    .font(.subheadline.monospaced())
                    .padding(.horizontal, LioTheme.Spacing.sm)
                    .frame(minHeight: 44)
                    .background(LioTheme.surfaceSunken, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small))

                    TextField(
                        language.pick(
                            en: "Name on pickup sign (sample)",
                            zh: "举牌展示姓名（示例）",
                            fr: "Nom sur la pancarte (exemple)",
                            ja: "お迎えボード表記名（サンプル）",
                            ru: "Имя на табличке (пример)",
                            es: "Nombre en el cartel (muestra)",
                            ko: "픽업 피켓 이름 (샘플)",
                            de: "Name auf Abholschild (Beispiel)"
                        ),
                        text: $travelerName
                    )
                    .padding(.horizontal, LioTheme.Spacing.sm)
                    .frame(minHeight: 44)
                    .background(LioTheme.surfaceSunken, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small))
                }
                .padding(LioTheme.Spacing.md)
                .frame(maxWidth: .infinity, alignment: .leading)
                .lioElevatedCard(cornerRadius: LioTheme.Radius.card)

                VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                    Text(language.pick(
                        en: "Compare vehicles (Sample rates)",
                        zh: "车型对比（演示参考价）",
                        fr: "Comparer les véhicules (tarifs exemple)",
                        ja: "車種比較（デモ参考料金）",
                        ru: "Сравнение авто (примерные цены)",
                        es: "Comparar vehículos (tarifas de muestra)",
                        ko: "차량 비교 (데모 참고 요금)",
                        de: "Fahrzeuge vergleichen (Beispielpreise)"
                    ))
                    .font(.headline)
                    .accessibilityAddTraits(.isHeader)
                    ForEach(LioCommercePreviewData.transferVehicles) { vehicle in
                        let selected = vehicle.id == selectedVehicle.id
                        Button {
                            selectedVehicleID = vehicle.id
                        } label: {
                            HStack(alignment: .top, spacing: LioTheme.Spacing.sm) {
                                Image(systemName: selected ? "checkmark.circle.fill" : "circle")
                                    .foregroundStyle(selected ? LioTheme.vermilion : LioTheme.inkSecondary)
                                    .accessibilityHidden(true)
                                VStack(alignment: .leading, spacing: 2) {
                                    Text(verbatim: vehicle.name(language))
                                        .font(.subheadline.weight(.semibold))
                                        .foregroundStyle(LioTheme.ink)
                                    Text(language.pick(
                                        en: "\(vehicle.seats) seats · \(vehicle.bags) bags",
                                        zh: "\(vehicle.seats) 座 · \(vehicle.bags) 件行李",
                                        fr: "\(vehicle.seats) places · \(vehicle.bags) bagages",
                                        ja: "\(vehicle.seats)席・荷物\(vehicle.bags)個",
                                        ru: "\(vehicle.seats) мест · \(vehicle.bags) баг.",
                                        es: "\(vehicle.seats) plazas · \(vehicle.bags) maletas",
                                        ko: "\(vehicle.seats)인승 · 수하물 \(vehicle.bags)개",
                                        de: "\(vehicle.seats) Sitze · \(vehicle.bags) Koffer"
                                    ))
                                    .font(.caption)
                                    .foregroundStyle(LioTheme.inkSecondary)
                                    Text(verbatim: vehicle.note(language))
                                        .font(.caption)
                                        .foregroundStyle(LioTheme.inkSecondary)
                                        .fixedSize(horizontal: false, vertical: true)
                                }
                                Spacer(minLength: 8)
                                Text(verbatim: "USD \(vehicle.sampleFareUSD)")
                                    .font(.subheadline.weight(.bold).monospacedDigit())
                                    .foregroundStyle(LioTheme.ink)
                            }
                            .padding(LioTheme.Spacing.md)
                            .frame(maxWidth: .infinity, alignment: .leading)
                            .lioElevatedCard(cornerRadius: LioTheme.Radius.card)
                            .overlay {
                                if selected {
                                    RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous)
                                        .stroke(LioTheme.vermilion, lineWidth: 1.5)
                                        .allowsHitTesting(false)
                                }
                            }
                        }
                        .buttonStyle(.plain)
                    }
                }

                Button {
                    showPickupCard = true
                } label: {
                    Label(
                        language.pick(
                            en: "Preview pickup sign",
                            zh: "预览全屏接机举牌卡",
                            fr: "Aperçu de la pancarte d'accueil",
                            ja: "お迎えボードをプレビュー",
                            ru: "Предпросмотр таблички встречи",
                            es: "Vista previa del cartel de recogida",
                            ko: "픽업 피켓 미리보기",
                            de: "Abholschild-Vorschau"
                        ),
                        systemImage: "rectangle.portrait.and.arrow.right"
                    )
                    .frame(maxWidth: .infinity, minHeight: 44)
                }
                .buttonStyle(LioPrimaryButtonStyle())
                .accessibilityIdentifier("lio.preview.transfer.sign-button")
            }
            .padding(LioTheme.Spacing.md)
        }
        .fullScreenCover(isPresented: $showPickupCard) {
            LioShowCardSheet(
                language: language,
                content: LioCommercePreviewData.transferPickupCard(
                    airport: airport,
                    flightNumber: flightNumber,
                    travelerName: travelerName,
                    vehicle: selectedVehicle
                ),
                title: language.pick(
                    en: "Pickup sign (Preview)",
                    zh: "接机举牌卡（预览）",
                    fr: "Pancarte d'accueil (Aperçu)",
                    ja: "お迎えボード（プレビュー）",
                    ru: "Табличка встречи (Предпросмотр)",
                    es: "Cartel de recogida (Vista previa)",
                    ko: "픽업 피켓 (미리보기)",
                    de: "Abholschild (Vorschau)"
                ),
                identifierPrefix: "lio.preview.transfer.sheet"
            )
        }
    }
}

// MARK: - 2. SF Express Luggage Express Preview

private struct LioPreviewLuggageView: View {
    let language: LioLanguage
    @State private var route: LioPreviewLuggageRoute = .airportToHotel
    @State private var size: LioPreviewLuggageSize = .checked
    @State private var bags = 1
    @State private var showHandoverCard = false

    private var estimateUSD: Int {
        LioCommercePreviewData.luggageEstimateUSD(route: route, size: size, bags: bags)
    }

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.md) {
                LioCommercePreviewBanner(
                    language: language,
                    subtitle: LioCommercePreviewCopy.servicePreviewSubtitle(language)
                )

                VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
                    Text(language.pick(
                        en: "Route & bags",
                        zh: "路线与件数估算",
                        fr: "Trajet et bagages",
                        ja: "区間と個数の目安",
                        ru: "Маршрут и багаж",
                        es: "Ruta y maletas",
                        ko: "경로 및 수하물 수량",
                        de: "Route & Gepäckstücke"
                    ))
                    .font(.headline)
                    .accessibilityAddTraits(.isHeader)
                    Picker(
                        language.pick(
                            en: "Route",
                            zh: "路线",
                            fr: "Trajet",
                            ja: "区間",
                            ru: "Маршрут",
                            es: "Ruta",
                            ko: "경로",
                            de: "Route"
                        ),
                        selection: $route
                    ) {
                        ForEach(LioPreviewLuggageRoute.allCases) { item in
                            Text(verbatim: item.title(language)).tag(item)
                        }
                    }
                    .pickerStyle(.menu)
                    .frame(minHeight: 44)

                    Picker(
                        language.pick(
                            en: "Bag size",
                            zh: "尺寸",
                            fr: "Taille du bagage",
                            ja: "サイズ",
                            ru: "Размер багажа",
                            es: "Tamaño",
                            ko: "크기",
                            de: "Gepäckgröße"
                        ),
                        selection: $size
                    ) {
                        ForEach(LioPreviewLuggageSize.allCases) { item in
                            Text(verbatim: item.title(language)).tag(item)
                        }
                    }
                    .pickerStyle(.menu)
                    .frame(minHeight: 44)

                    Stepper(
                        language.pick(
                            en: "Bags: \(bags)",
                            zh: "行李件数：\(bags) 件",
                            fr: "Bagages : \(bags)",
                            ja: "荷物個数：\(bags)個",
                            ru: "Мест багажа: \(bags)",
                            es: "Maletas: \(bags)",
                            ko: "수하물 수량: \(bags)개",
                            de: "Gepäckstücke: \(bags)"
                        ),
                        value: $bags,
                        in: 1...6
                    )
                    .frame(minHeight: 44)

                    Rectangle().fill(LioTheme.hairline).frame(height: LioTheme.outlineWidth)
                    HStack {
                        Text(language.pick(
                            en: "Estimated sample fee",
                            zh: "演示参考费用",
                            fr: "Tarif exemple estimé",
                            ja: "デモ参考料金",
                            ru: "Примерная стоимость",
                            es: "Tarifa de muestra estimada",
                            ko: "예상 데모 요금",
                            de: "Geschätzter Beispielpreis"
                        ))
                        .font(.subheadline.weight(.semibold))
                        Spacer()
                        Text(verbatim: "USD \(estimateUSD)")
                            .font(.title3.weight(.bold).monospacedDigit())
                            .foregroundStyle(LioTheme.vermilion)
                    }
                    Text(language.pick(
                        en: "Bags are dropped at the hotel concierge desk only — no private info or ID numbers are shared.",
                        zh: "行李统一交接至酒店前台礼宾处，不传递证件号码等个人敏感信息。",
                        fr: "Les bagages sont déposés uniquement à la conciergerie de l'hôtel — aucune donnée personnelle ni numéro de pièce n'est partagé.",
                        ja: "荷物はホテルのコンシェルジュでのみ受け渡し、身分証番号などの個人情報は共有しません。",
                        ru: "Багаж передаётся только на стойку консьержа отеля — личные данные и номера документов не передаются.",
                        es: "El equipaje se entrega solo en conserjería del hotel; no se comparten datos privados ni documentos.",
                        ko: "수하물은 호텔 컨시어지 데스크에서만 전달되며 신분증 번호 등 개인정보는 공유되지 않습니다.",
                        de: "Gepäck wird ausschließlich beim Hotel-Concierge abgegeben – keine Ausweisnummern oder privaten Daten werden geteilt."
                    ))
                    .font(.caption)
                    .foregroundStyle(LioTheme.inkSecondary)
                    .fixedSize(horizontal: false, vertical: true)
                }
                .padding(LioTheme.Spacing.md)
                .frame(maxWidth: .infinity, alignment: .leading)
                .lioElevatedCard(cornerRadius: LioTheme.Radius.card)

                Button {
                    showHandoverCard = true
                } label: {
                    Label(
                        language.pick(
                            en: "Preview front desk handover card",
                            zh: "预览双语前台交接卡",
                            fr: "Aperçu de la carte de remise réception",
                            ja: "フロント引継カードをプレビュー",
                            ru: "Предпросмотр карточки для ресепшена",
                            es: "Vista previa de tarjeta de entrega",
                            ko: "프런트 전달 카드 미리보기",
                            de: "Rezeptions-Übergabekarte ansehen"
                        ),
                        systemImage: "person.text.rectangle"
                    )
                    .frame(maxWidth: .infinity, minHeight: 44)
                }
                .buttonStyle(LioPrimaryButtonStyle())
                .accessibilityIdentifier("lio.preview.luggage.handover-button")
            }
            .padding(LioTheme.Spacing.md)
        }
        .fullScreenCover(isPresented: $showHandoverCard) {
            LioShowCardSheet(
                language: language,
                content: LioCommercePreviewData.luggageHandoverCard(route: route, size: size, bags: bags),
                title: language.pick(
                    en: "Front desk handover (Preview)",
                    zh: "前台交接卡（预览）",
                    fr: "Remise à la réception (Aperçu)",
                    ja: "フロント引継カード（プレビュー）",
                    ru: "Передача на ресепшене (Предпросмотр)",
                    es: "Entrega en recepción (Vista previa)",
                    ko: "프런트 전달 카드 (미리보기)",
                    de: "Übergabe an der Rezeption (Vorschau)"
                ),
                identifierPrefix: "lio.preview.luggage.sheet"
            )
        }
    }
}

// MARK: - 3. Travel Insurance Preview

private struct LioPreviewInsuranceView: View {
    let language: LioLanguage
    @State private var tripDays = 7
    @State private var travelers = 1
    @State private var selectedTierID = LioCommercePreviewData.insuranceTiers[1].id

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.md) {
                LioCommercePreviewBanner(
                    language: language,
                    subtitle: LioCommercePreviewCopy.servicePreviewSubtitle(language)
                )

                VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
                    Text(language.pick(
                        en: "Trip estimate",
                        zh: "保障方案试算",
                        fr: "Estimation du voyage",
                        ja: "補償プラン試算",
                        ru: "Расчёт поездки",
                        es: "Estimación del viaje",
                        ko: "보장 플랜 계산",
                        de: "Reiseschätzung"
                    ))
                    .font(.headline)
                    .accessibilityAddTraits(.isHeader)
                    Stepper(
                        language.pick(
                            en: "Days: \(tripDays)",
                            zh: "行程天数：\(tripDays) 天",
                            fr: "Jours : \(tripDays)",
                            ja: "旅行日数：\(tripDays)日",
                            ru: "Дней: \(tripDays)",
                            es: "Días: \(tripDays)",
                            ko: "일정 일수: \(tripDays)일",
                            de: "Tage: \(tripDays)"
                        ),
                        value: $tripDays,
                        in: 1...30
                    )
                    .frame(minHeight: 44)
                    Stepper(
                        language.pick(
                            en: "Travelers: \(travelers)",
                            zh: "投保人数：\(travelers) 位",
                            fr: "Voyageurs : \(travelers)",
                            ja: "人数：\(travelers)名",
                            ru: "Путешественников: \(travelers)",
                            es: "Viajeros: \(travelers)",
                            ko: "인원: \(travelers)명",
                            de: "Reisende: \(travelers)"
                        ),
                        value: $travelers,
                        in: 1...6
                    )
                    .frame(minHeight: 44)
                }
                .padding(LioTheme.Spacing.md)
                .frame(maxWidth: .infinity, alignment: .leading)
                .lioElevatedCard(cornerRadius: LioTheme.Radius.card)

                ForEach(LioCommercePreviewData.insuranceTiers) { tier in
                    let selected = tier.id == selectedTierID
                    Button {
                        selectedTierID = tier.id
                    } label: {
                        VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                            HStack {
                                Text(verbatim: tier.name(language))
                                    .font(.headline)
                                    .foregroundStyle(LioTheme.ink)
                                Spacer()
                                Text(verbatim: tier.formattedTotalUSD(days: tripDays, travelers: travelers))
                                    .font(.headline.monospacedDigit())
                                    .foregroundStyle(LioTheme.vermilion)
                            }
                            Text(verbatim: "\(tier.medicalLimit(language)) · \(tier.evacuation(language))")
                                .font(.caption.weight(.semibold))
                                .foregroundStyle(LioTheme.jade)
                            ForEach(tier.highlights(language), id: \.self) { point in
                                Label(point, systemImage: "checkmark")
                                    .font(.caption)
                                    .foregroundStyle(LioTheme.inkSecondary)
                            }
                        }
                        .padding(LioTheme.Spacing.md)
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .lioElevatedCard(cornerRadius: LioTheme.Radius.card)
                        .overlay {
                            if selected {
                                RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous)
                                    .stroke(LioTheme.vermilion, lineWidth: 1.5)
                                    .allowsHitTesting(false)
                            }
                        }
                    }
                    .buttonStyle(.plain)
                }

                VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                    Label(
                        language.pick(
                            en: "Emergency rescue & English policy guide",
                            zh: "紧急救援与英文保单说明",
                            fr: "Assistance d'urgence et guide de police en anglais",
                            ja: "緊急救援・英語保険約款ガイド",
                            ru: "Экстренная помощь и полис на английском",
                            es: "Asistencia de emergencia y guía de póliza en inglés",
                            ko: "긴급 구호 및 영문 약관 안내",
                            de: "Notfallhilfe & englische Policenübersicht"
                        ),
                        systemImage: "doc.text.fill"
                    )
                    .font(.subheadline.weight(.semibold))
                    Text(language.pick(
                        en: "Sample preview only. Licensed coverage terms, waiting periods, exclusions, and official policy PDFs will appear once the partner API is enabled.",
                        zh: "仅作界面预览。接入持牌合作伙伴 API 后，将在此展示正式保障条款、等待期、免责说明与英文保单文档。",
                        fr: "Aperçu uniquement. Les conditions officielles, délais de carence, exclusions et PDF de police apparaîtront dès l'activation de l'API partenaire.",
                        ja: "画面プレビューのみです。認可パートナーAPIの連携後、正式な補償規約・待機期間・免責事項および英語約款PDFが表示されます。",
                        ru: "Только предпросмотр. Официальные условия, сроки ожидания, исключения и PDF полиса появятся после подключения API партнёра.",
                        es: "Solo vista previa. Las condiciones oficiales, carencias, exclusiones y pólizas en PDF aparecerán al activar la API del socio.",
                        ko: "화면 미리보기 전용입니다. 정식 파트너 API 연동 후 공식 보장 약관, 대기 기간, 면책 사항 및 영문 증권 PDF가 표시됩니다.",
                        de: "Nur Vorschau. Offizielle Deckungsbedingungen, Wartezeiten, Ausschlüsse und Policen-PDFs erscheinen nach Aktivierung der Partner-API."
                    ))
                    .font(.caption)
                    .foregroundStyle(LioTheme.inkSecondary)
                    .fixedSize(horizontal: false, vertical: true)
                }
                .padding(LioTheme.Spacing.md)
                .frame(maxWidth: .infinity, alignment: .leading)
                .lioElevatedCard(cornerRadius: LioTheme.Radius.card)
            }
            .padding(LioTheme.Spacing.md)
        }
    }
}

// MARK: - 4. Bilingual Pharmacy Safety Card Preview

private struct LioPreviewPharmacyCardView: View {
    let language: LioLanguage
    @State private var symptoms: Set<LioPreviewPharmacySymptom> = [.cold]
    @State private var allergies: Set<LioPreviewPharmacyAllergy> = []
    @State private var showFullCard = false

    private var cardContent: LioShowCardContent {
        LioCommercePreviewData.pharmacyShowCard(
            symptoms: symptoms,
            allergies: allergies,
            language: language
        )
    }

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.md) {
                LioCommercePreviewBanner(
                    language: language,
                    subtitle: LioCommercePreviewCopy.servicePreviewSubtitle(language)
                )

                VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                    Text(language.pick(
                        en: "Common symptoms",
                        zh: "常见症状",
                        fr: "Symptômes courants",
                        ja: "よくある症状",
                        ru: "Частые симптомы",
                        es: "Síntomas comunes",
                        ko: "자주 나타나는 증상",
                        de: "Häufige Symptome"
                    ))
                    .font(.headline)
                    .accessibilityAddTraits(.isHeader)
                    ForEach(LioPreviewPharmacySymptom.allCases) { symptom in
                        Toggle(isOn: binding(for: symptom, in: $symptoms)) {
                            Text(verbatim: symptom.title(language))
                                .font(.subheadline)
                        }
                        .frame(minHeight: 44)
                    }
                }
                .padding(LioTheme.Spacing.md)
                .frame(maxWidth: .infinity, alignment: .leading)
                .lioElevatedCard(cornerRadius: LioTheme.Radius.card)

                VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                    Text(language.pick(
                        en: "Drug allergies",
                        zh: "药物过敏史勾选",
                        fr: "Allergies médicamenteuses",
                        ja: "薬物アレルギー",
                        ru: "Лекарственные аллергии",
                        es: "Alergias a medicamentos",
                        ko: "약물 알레르기",
                        de: "Arzneimittelallergien"
                    ))
                    .font(.headline)
                    .accessibilityAddTraits(.isHeader)
                    ForEach(LioPreviewPharmacyAllergy.allCases) { allergy in
                        Toggle(isOn: binding(for: allergy, in: $allergies)) {
                            Text(verbatim: allergy.title(language))
                                .font(.subheadline)
                        }
                        .frame(minHeight: 44)
                    }
                }
                .padding(LioTheme.Spacing.md)
                .frame(maxWidth: .infinity, alignment: .leading)
                .lioElevatedCard(cornerRadius: LioTheme.Radius.card)

                LioShowCardFace(
                    content: cardContent,
                    compact: true,
                    identifierPrefix: "lio.preview.pharmacy.face"
                )
                .padding(LioTheme.Spacing.md)
                .lioElevatedCard(cornerRadius: LioTheme.Radius.card)

                Button {
                    showFullCard = true
                } label: {
                    Label(
                        language.pick(
                            en: "Show full screen to pharmacist",
                            zh: "全屏出示给药师",
                            fr: "Afficher en plein écran au pharmacien",
                            ja: "薬剤師に全画面で見せる",
                            ru: "Показать фармацевту на весь экран",
                            es: "Mostrar a pantalla completa al farmacéutico",
                            ko: "약사에게 전체 화면으로 보여주기",
                            de: "Vollbild für Apotheker zeigen"
                        ),
                        systemImage: "arrow.up.left.and.arrow.down.right"
                    )
                    .frame(maxWidth: .infinity, minHeight: 44)
                }
                .buttonStyle(LioPrimaryButtonStyle())
                .accessibilityIdentifier("lio.preview.pharmacy.show-button")
            }
            .padding(LioTheme.Spacing.md)
        }
        .fullScreenCover(isPresented: $showFullCard) {
            LioShowCardSheet(
                language: language,
                content: cardContent,
                title: language.pick(
                    en: "Pharmacy card",
                    zh: "药房沟通卡",
                    fr: "Carte pharmacie",
                    ja: "薬局相談カード",
                    ru: "Карточка для аптеки",
                    es: "Tarjeta de farmacia",
                    ko: "약국 소통 카드",
                    de: "Apothekenkarte"
                ),
                identifierPrefix: "lio.preview.pharmacy.sheet"
            )
        }
    }

    private func binding<T: Hashable>(for item: T, in set: Binding<Set<T>>) -> Binding<Bool> {
        Binding(
            get: { set.wrappedValue.contains(item) },
            set: { isOn in
                if isOn {
                    set.wrappedValue.insert(item)
                } else {
                    set.wrappedValue.remove(item)
                }
            }
        )
    }
}

// MARK: - 5. Dining & Experience Deposit Preview

private struct LioPreviewDiningDepositView: View {
    let language: LioLanguage
    @State private var selectedVenueID = LioCommercePreviewData.diningVenues[0].id
    @State private var partySize = 2
    @State private var selectedSlotIndex = 0
    @State private var showVoucherPreview = false

    private var venue: LioPreviewDiningVenue {
        LioCommercePreviewData.diningVenues.first { $0.id == selectedVenueID }
            ?? LioCommercePreviewData.diningVenues[0]
    }

    private var activeSlot: String {
        let slots = venue.timeSlots
        guard !slots.isEmpty else { return "14:00" }
        return slots[min(max(0, selectedSlotIndex), slots.count - 1)]
    }

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.md) {
                LioCommercePreviewBanner(
                    language: language,
                    subtitle: LioCommercePreviewCopy.servicePreviewSubtitle(language)
                )

                VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                    Text(language.pick(
                        en: "Featured venues (Sample)",
                        zh: "热门门店与体验示例",
                        fr: "Lieux mis en avant (Exemple)",
                        ja: "注目スポット・体験（サンプル）",
                        ru: "Популярные места (Пример)",
                        es: "Lugares destacados (Muestra)",
                        ko: "추천 매장 및 체험 (샘플)",
                        de: "Ausgewählte Orte (Beispiel)"
                    ))
                    .font(.headline)
                    .accessibilityAddTraits(.isHeader)
                    ForEach(LioCommercePreviewData.diningVenues) { item in
                        let selected = item.id == venue.id
                        Button {
                            selectedVenueID = item.id
                            selectedSlotIndex = 0
                        } label: {
                            HStack {
                                VStack(alignment: .leading, spacing: 2) {
                                    Text(verbatim: item.name(language))
                                        .font(.subheadline.weight(.semibold))
                                        .foregroundStyle(LioTheme.ink)
                                    Text(verbatim: "\(item.city(language)) · \(item.category(language))")
                                        .font(.caption)
                                        .foregroundStyle(LioTheme.inkSecondary)
                                }
                                Spacer()
                                Text(verbatim: item.formattedDeposit(guests: 1) + "/pp")
                                    .font(.caption.weight(.bold).monospacedDigit())
                                    .foregroundStyle(LioTheme.ink)
                            }
                            .padding(LioTheme.Spacing.md)
                            .frame(maxWidth: .infinity, alignment: .leading)
                            .lioElevatedCard(cornerRadius: LioTheme.Radius.card)
                            .overlay {
                                if selected {
                                    RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous)
                                        .stroke(LioTheme.vermilion, lineWidth: 1.5)
                                        .allowsHitTesting(false)
                                }
                            }
                        }
                        .buttonStyle(.plain)
                    }
                }

                VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
                    Stepper(
                        language.pick(
                            en: "Guests: \(partySize)",
                            zh: "人数：\(partySize) 位",
                            fr: "Personnes : \(partySize)",
                            ja: "人数：\(partySize)名",
                            ru: "Гостей: \(partySize)",
                            es: "Personas: \(partySize)",
                            ko: "인원: \(partySize)명",
                            de: "Gäste: \(partySize)"
                        ),
                        value: $partySize,
                        in: 1...8
                    )
                    .frame(minHeight: 44)

                    Text(language.pick(
                        en: "Time slot",
                        zh: "时段选择",
                        fr: "Créneau horaire",
                        ja: "時間帯",
                        ru: "Время",
                        es: "Franja horaria",
                        ko: "시간대 선택",
                        de: "Zeitfenster"
                    ))
                    .font(.subheadline.weight(.semibold))
                    HStack(spacing: LioTheme.Spacing.xs) {
                        ForEach(Array(venue.timeSlots.enumerated()), id: \.offset) { index, slot in
                            let isSelected = index == selectedSlotIndex
                            Button {
                                selectedSlotIndex = index
                            } label: {
                                Text(verbatim: slot)
                                    .font(.subheadline.weight(.semibold).monospacedDigit())
                                    .padding(.horizontal, LioTheme.Spacing.sm)
                                    .frame(minHeight: 44)
                                    .foregroundStyle(isSelected ? LioTheme.onVermilion : LioTheme.ink)
                                    .background(isSelected ? LioTheme.vermilion : LioTheme.surfaceSunken, in: Capsule())
                            }
                            .buttonStyle(.plain)
                        }
                    }

                    Rectangle().fill(LioTheme.hairline).frame(height: LioTheme.outlineWidth)
                    HStack {
                        Text(language.pick(
                            en: "Sample deposit total",
                            zh: "演示定金合计",
                            fr: "Total acompte exemple",
                            ja: "デモ予約金合計",
                            ru: "Итоговый демо-депозит",
                            es: "Total de depósito de muestra",
                            ko: "데모 예약금 합계",
                            de: "Beispiel-Anzahlung gesamt"
                        ))
                        .font(.subheadline.weight(.semibold))
                        Spacer()
                        Text(verbatim: venue.formattedDeposit(guests: partySize))
                            .font(.title3.weight(.bold).monospacedDigit())
                            .foregroundStyle(LioTheme.vermilion)
                    }
                }
                .padding(LioTheme.Spacing.md)
                .frame(maxWidth: .infinity, alignment: .leading)
                .lioElevatedCard(cornerRadius: LioTheme.Radius.card)

                if showVoucherPreview {
                    let formattedCode = "\(venue.sampleVoucherCode.prefix(3)) \(venue.sampleVoucherCode.suffix(3))"
                    VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                        Label(
                            language.pick(
                                en: "Sample deposit voucher",
                                zh: "演示定金核销凭证",
                                fr: "Bon d'acompte exemple",
                                ja: "デモ予約金バウチャー",
                                ru: "Демо-ваучер депозита",
                                es: "Vale de depósito de muestra",
                                ko: "데모 예약금 바우처",
                                de: "Beispiel-Anzahlungsgutschein"
                            ),
                            systemImage: "checkmark.seal.fill"
                        )
                        .font(.subheadline.weight(.semibold))
                        .foregroundStyle(LioTheme.jade)
                        Text(verbatim: "\(venue.name(language)) · \(activeSlot) · \(partySize)")
                            .font(.caption)
                            .foregroundStyle(LioTheme.inkSecondary)
                        Text(verbatim: formattedCode)
                            .font(.largeTitle.weight(.heavy).monospacedDigit())
                            .tracking(2)
                            .frame(maxWidth: .infinity, alignment: .center)
                            .padding(.vertical, LioTheme.Spacing.xs)
                            .background(LioTheme.surfaceSunken, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small))
                        Text(verbatim: LioCommercePreviewCopy.simulatedNotice(language))
                            .font(.caption2)
                            .foregroundStyle(LioTheme.inkSecondary)
                    }
                    .padding(LioTheme.Spacing.md)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .lioElevatedCard(cornerRadius: LioTheme.Radius.card)
                    .accessibilityIdentifier("lio.preview.dining.voucher")
                }

                Button {
                    showVoucherPreview = true
                } label: {
                    Label(
                        language.pick(
                            en: "Preview deposit voucher (no charge)",
                            zh: "预览定金核销凭证（不扣款）",
                            fr: "Aperçu du bon d'acompte (sans frais)",
                            ja: "予約金バウチャーをプレビュー（課金なし）",
                            ru: "Предпросмотр ваучера (без списания)",
                            es: "Vista previa del vale (sin cargo)",
                            ko: "예약금 바우처 미리보기 (청구 없음)",
                            de: "Anzahlungsgutschein-Vorschau (kostenlos)"
                        ),
                        systemImage: "ticket.fill"
                    )
                    .frame(maxWidth: .infinity, minHeight: 44)
                }
                .buttonStyle(LioPrimaryButtonStyle())
                .accessibilityIdentifier("lio.preview.dining.voucher-button")
            }
            .padding(LioTheme.Spacing.md)
        }
    }
}
#endif
