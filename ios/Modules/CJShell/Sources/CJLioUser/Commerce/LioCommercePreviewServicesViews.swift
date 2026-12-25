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
                    Text(language.text("Flight & airport", "机场与航班信息"))
                        .font(.headline)
                        .accessibilityAddTraits(.isHeader)
                    Picker(language.text("Airport", "机场"), selection: $airport) {
                        ForEach(LioPreviewAirport.allCases) { item in
                            Text(verbatim: item.label(language)).tag(item)
                        }
                    }
                    .pickerStyle(.menu)
                    .frame(minHeight: 44)
                    .accessibilityIdentifier("lio.preview.transfer.airport")

                    TextField(language.text("Sample flight number", "示例航班号"), text: $flightNumber)
                        .textInputAutocapitalization(.characters)
                        .autocorrectionDisabled()
                        .font(.subheadline.monospaced())
                        .padding(.horizontal, LioTheme.Spacing.sm)
                        .frame(minHeight: 44)
                        .background(LioTheme.surfaceSunken, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small))

                    TextField(language.text("Name on pickup sign (sample)", "举牌展示姓名（示例）"), text: $travelerName)
                        .padding(.horizontal, LioTheme.Spacing.sm)
                        .frame(minHeight: 44)
                        .background(LioTheme.surfaceSunken, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small))
                }
                .padding(LioTheme.Spacing.md)
                .frame(maxWidth: .infinity, alignment: .leading)
                .lioElevatedCard(cornerRadius: LioTheme.Radius.card)

                VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                    Text(language.text("Compare vehicles (Sample rates)", "车型对比（演示参考价）"))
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
                                    Text(language.text(
                                        "\(vehicle.seats) seats · \(vehicle.bags) bags",
                                        "\(vehicle.seats) 座 · \(vehicle.bags) 件行李"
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
                    Label(language.text("Preview pickup sign", "预览全屏接机举牌卡"), systemImage: "rectangle.portrait.and.arrow.right")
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
                title: language.text("Pickup sign (Preview)", "接机举牌卡（预览）"),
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
                    Text(language.text("Route & bags", "路线与件数估算"))
                        .font(.headline)
                        .accessibilityAddTraits(.isHeader)
                    Picker(language.text("Route", "路线"), selection: $route) {
                        ForEach(LioPreviewLuggageRoute.allCases) { item in
                            Text(verbatim: item.title(language)).tag(item)
                        }
                    }
                    .pickerStyle(.menu)
                    .frame(minHeight: 44)

                    Picker(language.text("Bag size", "尺寸"), selection: $size) {
                        ForEach(LioPreviewLuggageSize.allCases) { item in
                            Text(verbatim: item.title(language)).tag(item)
                        }
                    }
                    .pickerStyle(.menu)
                    .frame(minHeight: 44)

                    Stepper(
                        language.text("Bags: \(bags)", "行李件数：\(bags) 件"),
                        value: $bags,
                        in: 1...6
                    )
                    .frame(minHeight: 44)

                    Rectangle().fill(LioTheme.hairline).frame(height: LioTheme.outlineWidth)
                    HStack {
                        Text(language.text("Estimated sample fee", "演示参考费用"))
                            .font(.subheadline.weight(.semibold))
                        Spacer()
                        Text(verbatim: "USD \(estimateUSD)")
                            .font(.title3.weight(.bold).monospacedDigit())
                            .foregroundStyle(LioTheme.vermilion)
                    }
                    Text(language.text(
                        "Bags are dropped at the hotel concierge desk only — no private info or ID numbers are shared.",
                        "行李统一交接至酒店前台礼宾处，不传递证件号码等个人敏感信息。"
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
                        language.text("Preview front desk handover card", "预览双语前台交接卡"),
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
                title: language.text("Front desk handover (Preview)", "前台交接卡（预览）"),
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
                    Text(language.text("Trip estimate", "保障方案试算"))
                        .font(.headline)
                        .accessibilityAddTraits(.isHeader)
                    Stepper(
                        language.text("Days: \(tripDays)", "行程天数：\(tripDays) 天"),
                        value: $tripDays,
                        in: 1...30
                    )
                    .frame(minHeight: 44)
                    Stepper(
                        language.text("Travelers: \(travelers)", "投保人数：\(travelers) 位"),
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
                        language.text("Emergency rescue & English policy guide", "紧急救援与英文保单说明"),
                        systemImage: "doc.text.fill"
                    )
                    .font(.subheadline.weight(.semibold))
                    Text(language.text(
                        "Sample preview only. Licensed coverage terms, waiting periods, exclusions, and official policy PDFs will appear once the partner API is enabled.",
                        "仅作界面预览。接入持牌合作伙伴 API 后，将在此展示正式保障条款、等待期、免责说明与英文保单文档。"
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
                    Text(language.text("Common symptoms", "常见症状"))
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
                    Text(language.text("Drug allergies", "药物过敏史勾选"))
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
                        language.text("Show full screen to pharmacist", "全屏出示给药师"),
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
                title: language.text("Pharmacy card", "药房沟通卡"),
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
                    Text(language.text("Featured venues (Sample)", "热门门店与体验示例"))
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
                        language.text("Guests: \(partySize)", "人数：\(partySize) 位"),
                        value: $partySize,
                        in: 1...8
                    )
                    .frame(minHeight: 44)

                    Text(language.text("Time slot", "时段选择"))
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
                        Text(language.text("Sample deposit total", "演示定金合计"))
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
                            language.text("Sample deposit voucher", "演示定金核销凭证"),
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
                        language.text("Preview deposit voucher (no charge)", "预览定金核销凭证（不扣款）"),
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
