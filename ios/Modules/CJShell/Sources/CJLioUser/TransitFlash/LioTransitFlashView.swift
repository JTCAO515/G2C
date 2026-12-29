#if os(iOS)
import SwiftUI

/// Native iOS `#B01 Transit Flash` screen (6–24h international layover turnback OS).
/// Free L0 planning tool: zero network/LLM requirement, full 8-language `.pick(...)`,
/// WCAG AA contrast via `LioTheme`, real `LioArrivalRules` passport eligibility on Mainland hubs,
/// independent HKSAR disclaimer on HKG, pure Simplified Chinese BrightFace terminal driver card
/// (zero double greeting), and fail-closed zero-PII Lock Screen Live Activity push.
struct LioTransitFlashView: View {
    let language: LioLanguage

    @Environment(\.dynamicTypeSize) private var typeSize
    @Environment(\.lioJourneyLiveActivityController) private var liveActivityController

    @State private var hub: LioTransitFlashHub = .pvg
    @State private var terminal: String = LioTransitFlashHub.pvg.defaultTerminal
    @State private var nationalityCode: String = "US"
    @State private var arrivalHour: Int = 8
    @State private var arrivalMinute: Int = 0
    @State private var departureHour: Int = 18
    @State private var departureMinute: Int = 0
    @State private var arrivalDelayMinutes: Int = 0
    @State private var liveTransferMinutes: Int = LioTransitFlashHub.pvg.defaultLiveTransferMinutes
    @State private var bagsCheckedThrough: Bool = true
    @State private var usesLuggageStorage: Bool = true
    @State private var isRoundtripACnA: Bool = false

    @State private var showsDriverCard: Bool = false
    @State private var liveActivityBanner: String?

    private struct CountryOption: Identifiable {
        let code: String
        let label: String
        var id: String { code }
    }

    private var countryOptions: [CountryOption] {
        guard let rules = try? LioArrivalRules.bundled() else { return [] }
        let locale = Locale(identifier: language.bcp47)
        return rules.countries
            .map { country in
                let localized = language == .chinese
                    ? country.name.zh
                    : (locale.localizedString(forRegionCode: country.code) ?? country.name.en)
                return CountryOption(code: country.code, label: "\(localized) (\(country.code))")
            }
            .sorted { $0.label.localizedStandardCompare($1.label) == .orderedAscending }
    }

    private var evaluation: LioTransitFlashEvaluation {
        LioTransitFlashEngine.evaluate(
            LioTransitFlashInput(
                hub: hub,
                terminal: terminal,
                nationalityCode: nationalityCode,
                arrivalMinutesOfDay: arrivalHour * 60 + arrivalMinute,
                nextDepartureMinutesOfDay: departureHour * 60 + departureMinute,
                arrivalDelayMinutes: arrivalDelayMinutes,
                liveTransferMinutes: liveTransferMinutes,
                bagsCheckedThrough: bagsCheckedThrough,
                usesLuggageStorage: usesLuggageStorage,
                isRoundtripACnA: isRoundtripACnA
            )
        )
    }

    var body: some View {
        let eval = evaluation
        ScrollView {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.md) {
                headerSection
                borderDisclaimerBanner(eval)
                inputsSection
                turnbackRedlineCard(eval)
                if !eval.canEnterCity {
                    airsideSection(eval)
                }
                luggageSection(eval)
                routesSection(eval)
                unbundledSection(eval)
            }
            .padding(.horizontal, LioTheme.Spacing.md)
            .padding(.vertical, LioTheme.Spacing.md)
        }
        .lioPage()
        .navigationTitle(LioTransitFlashCopy.title(language))
        .navigationBarTitleDisplayMode(.inline)
        .sheet(isPresented: $showsDriverCard) {
            LioShowCardSheet(
                language: language,
                content: eval.driverShowCardContent(language: language),
                title: LioTransitFlashCopy.driverCardTitle(language),
                identifierPrefix: "lio.transit-flash.driver"
            )
        }
    }

    private var headerSection: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            Text(LioTransitFlashCopy.title(language))
                .font(LioTheme.display(.title2).bold())
                .foregroundStyle(LioTheme.ink)
                .fixedSize(horizontal: false, vertical: true)
                .accessibilityAddTraits(.isHeader)
            Text(LioTransitFlashCopy.introLede(language))
                .font(.subheadline)
                .foregroundStyle(LioTheme.inkSecondary)
                .fixedSize(horizontal: false, vertical: true)
        }
    }

    private func borderDisclaimerBanner(_ eval: LioTransitFlashEvaluation) -> some View {
        HStack(alignment: .top, spacing: LioTheme.Spacing.xs) {
            Image(systemName: "exclamationmark.shield.fill")
                .foregroundStyle(LioTheme.vermilion)
                .accessibilityHidden(true)
            Text(eval.usesHKGSARRules
                ? LioTransitFlashCopy.hkgDisclaimer(language)
                : LioTransitFlashCopy.borderDisclaimer(language))
                .font(.caption.weight(.medium))
                .foregroundStyle(LioTheme.ink)
                .fixedSize(horizontal: false, vertical: true)
        }
        .padding(LioTheme.Spacing.sm)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(
            LioTheme.surfaceSunken,
            in: RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous)
        )
        .accessibilityIdentifier("lio.transit-flash.disclaimer")
    }

    private var inputsSection: some View {
        let cols = typeSize.isAccessibilitySize ? 2 : 3
        return VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
            Text(LioTransitFlashCopy.inputsHeading(language))
                .font(.headline.weight(.bold))
                .foregroundStyle(LioTheme.ink)

            LazyVGrid(
                columns: Array(repeating: GridItem(.flexible(), spacing: LioTheme.Spacing.xs), count: cols),
                spacing: LioTheme.Spacing.xs
            ) {
                ForEach(LioTransitFlashHub.allCases) { item in
                    let selected = (item == hub)
                    Button {
                        hub = item
                        terminal = item.defaultTerminal
                        liveTransferMinutes = item.defaultLiveTransferMinutes
                    } label: {
                        VStack(spacing: LioTheme.Spacing.xxs) {
                            Text(verbatim: item.rawValue)
                                .font(.subheadline.weight(.bold))
                                .monospacedDigit()
                            Text(LioTransitFlashCopy.hubCityName(item, language))
                                .font(.caption2)
                                .lineLimit(1)
                                .minimumScaleFactor(0.75)
                        }
                        .foregroundStyle(selected ? LioTheme.onVermilion : LioTheme.ink)
                        .frame(maxWidth: .infinity, minHeight: 48)
                        .padding(.horizontal, LioTheme.Spacing.xs)
                        .background(
                            selected ? LioTheme.vermilion : LioTheme.surfaceSunken,
                            in: RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous)
                        )
                    }
                    .accessibilityAddTraits(selected ? .isSelected : [])
                    .accessibilityIdentifier("lio.transit-flash.hub.\(item.rawValue)")
                }
            }

            if hub.terminals.count > 1 {
                HStack(spacing: LioTheme.Spacing.xs) {
                    Text(LioTransitFlashCopy.terminalLabel(language))
                        .font(.subheadline.weight(.semibold))
                        .foregroundStyle(LioTheme.ink)
                    Spacer(minLength: LioTheme.Spacing.xs)
                    ForEach(hub.terminals, id: \.self) { term in
                        let selected = (term == terminal)
                        Button {
                            terminal = term
                        } label: {
                            Text(verbatim: term)
                                .font(.caption.weight(.bold))
                                .foregroundStyle(selected ? LioTheme.onVermilion : LioTheme.ink)
                                .padding(.horizontal, LioTheme.Spacing.sm)
                                .frame(minWidth: 44, minHeight: 44)
                                .background(selected ? LioTheme.vermilion : LioTheme.surfaceSunken, in: Capsule())
                        }
                        .accessibilityAddTraits(selected ? .isSelected : [])
                        .accessibilityIdentifier("lio.transit-flash.terminal.\(term)")
                    }
                }
            }

            if let transitNote = LioTransitFlashCopy.terminalTransitNote(hub: hub, terminal: terminal, language: language) {
                Text(transitNote)
                    .font(.caption)
                    .foregroundStyle(LioTheme.inkSecondary)
                    .fixedSize(horizontal: false, vertical: true)
                    .padding(LioTheme.Spacing.xs)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .background(
                        LioTheme.surfaceSunken,
                        in: RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous)
                    )
                    .accessibilityIdentifier("lio.transit-flash.terminal-note")
            }

            if hub.isMainlandChina {
                HStack(spacing: LioTheme.Spacing.xs) {
                    Text(LioTransitFlashCopy.nationalityLabel(language))
                        .font(.subheadline.weight(.semibold))
                        .foregroundStyle(LioTheme.ink)
                        .lineLimit(1)
                        .minimumScaleFactor(0.8)
                    Spacer(minLength: LioTheme.Spacing.xs)
                    Picker(LioTransitFlashCopy.nationalityLabel(language), selection: $nationalityCode) {
                        ForEach(countryOptions) { option in
                            Text(option.label).tag(option.code)
                        }
                        Text(LioTransitFlashCopy.nationalityOtherLabel(language)).tag("OTHER")
                    }
                    .pickerStyle(.menu)
                    .tint(LioTheme.porcelain)
                    .accessibilityIdentifier("lio.transit-flash.nationality-picker")
                }
            }

            clockRow(
                label: LioTransitFlashCopy.arrivalClockLabel(language),
                hour: $arrivalHour,
                minute: $arrivalMinute,
                idPrefix: "arrival"
            )
            clockRow(
                label: LioTransitFlashCopy.departureClockLabel(language),
                hour: $departureHour,
                minute: $departureMinute,
                idPrefix: "departure"
            )

            Stepper(value: $arrivalDelayMinutes, in: LioTransitFlashEngine.minArrivalDelayMinutes...LioTransitFlashEngine.maxArrivalDelayMinutes, step: 15) {
                Text(LioTransitFlashCopy.delayStepperLabel(arrivalDelayMinutes, language))
                    .font(.subheadline)
                    .foregroundStyle(LioTheme.ink)
                    .monospacedDigit()
            }

            Stepper(value: $liveTransferMinutes, in: LioTransitFlashEngine.minLiveTransferMinutes...LioTransitFlashEngine.maxLiveTransferMinutes, step: 5) {
                Text(LioTransitFlashCopy.transferStepperLabel(liveTransferMinutes, language))
                    .font(.subheadline)
                    .foregroundStyle(LioTheme.ink)
                    .monospacedDigit()
            }

            Toggle(isOn: $bagsCheckedThrough) {
                Text(LioTransitFlashCopy.bagsCheckedThroughToggle(language))
                    .font(.footnote)
                    .foregroundStyle(LioTheme.ink)
            }
            .tint(LioTheme.jade)

            Toggle(isOn: $usesLuggageStorage) {
                Text(LioTransitFlashCopy.luggageStorageToggle(language))
                    .font(.footnote)
                    .foregroundStyle(LioTheme.ink)
            }
            .tint(LioTheme.jade)

            if hub.isMainlandChina {
                Toggle(isOn: $isRoundtripACnA) {
                    Text(LioTransitFlashCopy.roundtripToggle(language))
                        .font(.footnote.weight(.semibold))
                        .foregroundStyle(isRoundtripACnA ? LioTheme.vermilion : LioTheme.ink)
                }
                .tint(LioTheme.vermilion)
                .accessibilityIdentifier("lio.transit-flash.roundtrip-toggle")
            }
        }
        .padding(LioTheme.Spacing.md)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
    }

    private func clockRow(
        label: String,
        hour: Binding<Int>,
        minute: Binding<Int>,
        idPrefix: String
    ) -> some View {
        let clockText = LioTransitFlashEngine.formatClock(hour.wrappedValue * 60 + minute.wrappedValue)
        return ViewThatFits(in: .horizontal) {
            HStack(spacing: LioTheme.Spacing.xs) {
                Text(label)
                    .font(.subheadline.weight(.semibold))
                    .foregroundStyle(LioTheme.ink)
                    .lineLimit(1)
                    .minimumScaleFactor(0.8)
                Spacer(minLength: LioTheme.Spacing.xs)
                Text(verbatim: clockText)
                    .font(.headline.weight(.bold))
                    .monospacedDigit()
                    .foregroundStyle(LioTheme.porcelain)
                Stepper("", value: hour, in: 0...23)
                    .labelsHidden()
                    .accessibilityIdentifier("lio.transit-flash.\(idPrefix).hour")
                Button {
                    minute.wrappedValue = (minute.wrappedValue + 15) % 60
                } label: {
                    Text(verbatim: "+15m")
                        .font(.caption.weight(.semibold))
                        .foregroundStyle(LioTheme.ink)
                        .padding(.horizontal, LioTheme.Spacing.sm)
                        .frame(minWidth: 44, minHeight: 44)
                        .background(LioTheme.surfaceSunken, in: Capsule())
                }
                .accessibilityIdentifier("lio.transit-flash.\(idPrefix).min")
            }
            VStack(alignment: .leading, spacing: LioTheme.Spacing.xxs) {
                HStack {
                    Text(label)
                        .font(.subheadline.weight(.semibold))
                        .foregroundStyle(LioTheme.ink)
                    Spacer()
                    Text(verbatim: clockText)
                        .font(.headline.weight(.bold))
                        .monospacedDigit()
                        .foregroundStyle(LioTheme.porcelain)
                }
                HStack {
                    Stepper("", value: hour, in: 0...23)
                        .labelsHidden()
                    Button {
                        minute.wrappedValue = (minute.wrappedValue + 15) % 60
                    } label: {
                        Text(verbatim: "+15m")
                            .font(.caption.weight(.semibold))
                            .foregroundStyle(LioTheme.ink)
                            .padding(.horizontal, LioTheme.Spacing.sm)
                            .frame(minWidth: 44, minHeight: 44)
                            .background(LioTheme.surfaceSunken, in: Capsule())
                    }
                }
            }
        }
    }

    private func turnbackRedlineCard(_ eval: LioTransitFlashEvaluation) -> some View {
        let accent = eval.canEnterCity ? LioTheme.jade : LioTheme.vermilion
        let cols = typeSize.isAccessibilitySize ? 1 : 2
        let infeasibleText = LioTransitFlashCopy.turnbackInfeasibleLabel(language)
        return VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
            HStack(spacing: LioTheme.Spacing.xs) {
                Image(systemName: eval.canEnterCity ? "checkmark.seal.fill" : "hand.raised.fill")
                    .foregroundStyle(accent)
                    .accessibilityHidden(true)
                Text(eval.canEnterCity ? LioTransitFlashCopy.statusGoTitle(language) : LioTransitFlashCopy.statusStayTitle(language))
                    .font(.headline.weight(.bold))
                    .foregroundStyle(accent)
                    .fixedSize(horizontal: false, vertical: true)
            }

            Text(LioTransitFlashCopy.statusDetail(for: eval, language))
                .font(.footnote)
                .foregroundStyle(LioTheme.ink)
                .fixedSize(horizontal: false, vertical: true)

            LazyVGrid(
                columns: Array(repeating: GridItem(.flexible(), spacing: LioTheme.Spacing.xs), count: cols),
                spacing: LioTheme.Spacing.xs
            ) {
                kpiBox(
                    label: LioTransitFlashCopy.turnbackRedlineLabel(language),
                    value: eval.latestTurnbackClock ?? infeasibleText,
                    tint: LioTheme.vermilion
                )
                kpiBox(
                    label: LioTransitFlashCopy.turnbackAlertLabel(language),
                    value: eval.turnbackAlertClock ?? infeasibleText,
                    tint: LioTheme.gold
                )
                kpiBox(
                    label: LioTransitFlashCopy.earliestCityLabel(language),
                    value: eval.earliestCityArrivalClock,
                    tint: LioTheme.porcelain
                )
                kpiBox(
                    label: LioTransitFlashCopy.netWindowLabel(language),
                    value: LioTransitFlashEngine.formatDuration(eval.netCityWindowMinutes),
                    tint: accent
                )
            }

            Text(verbatim: "−\(eval.intlCheckinSecurityBufferMinutes)m − \(eval.bufferedReturnTransferMinutes)m (\(eval.liveTransferMinutes)m×1.35) − \(eval.luggagePickupMinutes)m = −\(eval.totalReturnDeductionMinutes)m · \(LioTransitFlashCopy.lastTrainLabel(language)): \(eval.hub.lastExpressToAirport)")
                .font(.caption)
                .foregroundStyle(LioTheme.inkSecondary)
                .monospacedDigit()
                .fixedSize(horizontal: false, vertical: true)

            Button {
                showsDriverCard = true
            } label: {
                Label(LioTransitFlashCopy.driverCardButton(language), systemImage: "car.fill")
                    .font(.subheadline.weight(.bold))
                    .foregroundStyle(LioTheme.onVermilion)
                    .frame(maxWidth: .infinity, minHeight: 48)
                    .padding(.horizontal, LioTheme.Spacing.sm)
                    .background(
                        LioTheme.vermilion,
                        in: RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous)
                    )
            }
            .accessibilityIdentifier("lio.transit-flash.open-driver-card")

            Button {
                Task { await pinTurnbackLiveActivity(eval) }
            } label: {
                Label(LioTransitFlashCopy.pushLiveActivityButton(language), systemImage: "clock.badge.exclamationmark")
                    .font(.subheadline.weight(.semibold))
                    .foregroundStyle(eval.canPinLiveActivity ? LioTheme.porcelain : LioTheme.inkSecondary)
                    .frame(maxWidth: .infinity, minHeight: 46)
                    .padding(.horizontal, LioTheme.Spacing.sm)
                    .background(
                        LioTheme.surfaceSunken,
                        in: RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous)
                    )
                    .overlay {
                        RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous)
                            .stroke(LioTheme.hairline, lineWidth: LioTheme.outlineWidth)
                    }
            }
            .disabled(!eval.canPinLiveActivity)
            .opacity(eval.canPinLiveActivity ? 1 : 0.6)
            .accessibilityIdentifier("lio.transit-flash.pin-live-activity")

            if !eval.canPinLiveActivity {
                Text(LioTransitFlashCopy.liveActivityBlockedAirsideNotice(language))
                    .font(.caption)
                    .foregroundStyle(LioTheme.inkSecondary)
                    .fixedSize(horizontal: false, vertical: true)
            } else if let liveActivityBanner {
                Text(liveActivityBanner)
                    .font(.caption)
                    .foregroundStyle(LioTheme.inkSecondary)
                    .fixedSize(horizontal: false, vertical: true)
            }
        }
        .padding(LioTheme.Spacing.md)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
        .overlay {
            RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous)
                .stroke(accent, lineWidth: 2)
        }
        .accessibilityIdentifier("lio.transit-flash.redline-card")
    }

    private func kpiBox(label: String, value: String, tint: Color) -> some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xxs) {
            Text(label)
                .font(.caption2)
                .foregroundStyle(LioTheme.inkSecondary)
                .lineLimit(1)
                .minimumScaleFactor(0.75)
            Text(verbatim: value)
                .font(.title3.weight(.bold))
                .monospacedDigit()
                .foregroundStyle(tint)
                .lineLimit(1)
                .minimumScaleFactor(0.75)
        }
        .padding(LioTheme.Spacing.sm)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(
            LioTheme.surfaceSunken,
            in: RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous)
        )
    }

    private func airsideSection(_ eval: LioTransitFlashEvaluation) -> some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            Text(LioTransitFlashCopy.airsideHeading(language))
                .font(.headline.weight(.bold))
                .foregroundStyle(LioTheme.vermilion)
            ForEach(eval.airsideOptions) { option in
                VStack(alignment: .leading, spacing: LioTheme.Spacing.xxs) {
                    Text(LioTransitFlashCopy.airsideOptionName(id: option.id, language: language))
                        .font(.subheadline.weight(.semibold))
                        .foregroundStyle(LioTheme.ink)
                        .fixedSize(horizontal: false, vertical: true)
                    Text(verbatim: "\(option.priceAnchor) · \(option.sellerName)")
                        .font(.caption)
                        .foregroundStyle(LioTheme.inkSecondary)
                }
                .padding(LioTheme.Spacing.sm)
                .frame(maxWidth: .infinity, alignment: .leading)
                .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous))
            }
        }
        .accessibilityIdentifier("lio.transit-flash.airside")
    }

    private func luggageSection(_ eval: LioTransitFlashEvaluation) -> some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            Text(LioTransitFlashCopy.luggageHeading(language))
                .font(.headline.weight(.bold))
                .foregroundStyle(LioTheme.ink)
            ForEach(eval.luggageSpots) { spot in
                VStack(alignment: .leading, spacing: LioTheme.Spacing.xxs) {
                    HStack {
                        Text(verbatim: "\(eval.hub.rawValue) \(spot.terminal)")
                            .font(.subheadline.weight(.bold))
                            .foregroundStyle(LioTheme.ink)
                        Spacer()
                        if spot.qrLockerSupported {
                            Text(LioTransitFlashCopy.qrLockerBadge(language))
                                .font(.caption2.weight(.semibold))
                                .foregroundStyle(LioTheme.jade)
                                .padding(.horizontal, LioTheme.Spacing.xs)
                                .padding(.vertical, LioTheme.Spacing.xxs)
                                .background(LioTheme.surfaceSunken, in: Capsule())
                        }
                    }
                    Text(LioTransitFlashCopy.luggageLocation(id: spot.id, language: language))
                        .font(.footnote)
                        .foregroundStyle(LioTheme.ink)
                        .fixedSize(horizontal: false, vertical: true)
                    Text(verbatim: "\(spot.hours) · \(spot.priceAnchor)")
                        .font(.caption)
                        .foregroundStyle(LioTheme.inkSecondary)
                }
                .padding(LioTheme.Spacing.sm)
                .frame(maxWidth: .infinity, alignment: .leading)
                .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous))
            }
        }
    }

    private func routesSection(_ eval: LioTransitFlashEvaluation) -> some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            Text(LioTransitFlashCopy.routesHeading(language))
                .font(.headline.weight(.bold))
                .foregroundStyle(LioTheme.ink)
            ForEach(eval.microRoutes) { route in
                let isRecommended = eval.recommendedRoute?.tier == route.tier
                VStack(alignment: .leading, spacing: LioTheme.Spacing.xxs) {
                    HStack {
                        Text(verbatim: route.tier.rawValue)
                            .font(.subheadline.weight(.bold))
                            .monospacedDigit()
                            .foregroundStyle(isRecommended ? LioTheme.jade : LioTheme.ink)
                        if isRecommended {
                            Text(LioTransitFlashCopy.recommendedBadge(language))
                                .font(.caption2.weight(.bold))
                                .foregroundStyle(LioTheme.onVermilion)
                                .padding(.horizontal, LioTheme.Spacing.xs)
                                .padding(.vertical, LioTheme.Spacing.xxs)
                                .background(LioTheme.jade, in: Capsule())
                        }
                        Spacer()
                        Text(verbatim: "≤\(route.maxRadiusFromExpressMinutes)m")
                            .font(.caption2.weight(.semibold))
                            .monospacedDigit()
                            .foregroundStyle(LioTheme.inkSecondary)
                    }
                    Text(LioTransitFlashCopy.routeCorridor(hub: eval.hub, tier: route.tier, language: language))
                        .font(.footnote.weight(.semibold))
                        .foregroundStyle(LioTheme.ink)
                        .fixedSize(horizontal: false, vertical: true)
                    Text(LioTransitFlashCopy.routeStops(hub: eval.hub, tier: route.tier, language: language))
                        .font(.caption)
                        .foregroundStyle(LioTheme.inkSecondary)
                        .fixedSize(horizontal: false, vertical: true)
                }
                .padding(LioTheme.Spacing.sm)
                .frame(maxWidth: .infinity, alignment: .leading)
                .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous))
                .overlay {
                    if isRecommended {
                        RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous)
                            .stroke(LioTheme.jade, lineWidth: 2)
                    }
                }
            }
        }
        .opacity(eval.canEnterCity ? 1 : 0.65)
    }

    private func unbundledSection(_ eval: LioTransitFlashEvaluation) -> some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            Text(LioTransitFlashCopy.unbundledHeading(language))
                .font(.headline.weight(.bold))
                .foregroundStyle(LioTheme.ink)
            Text(LioTransitFlashCopy.adrUnbundledNotice(language))
                .font(.caption)
                .foregroundStyle(LioTheme.inkSecondary)
                .fixedSize(horizontal: false, vertical: true)
            ForEach(eval.unbundledItems) { item in
                HStack(alignment: .top, spacing: LioTheme.Spacing.sm) {
                    VStack(alignment: .leading, spacing: LioTheme.Spacing.xxs) {
                        Text(LioTransitFlashCopy.unbundledItemTitle(item.id, language))
                            .font(.footnote.weight(.semibold))
                            .foregroundStyle(LioTheme.ink)
                        Text(verbatim: item.sellerName)
                            .font(.caption2)
                            .foregroundStyle(LioTheme.inkSecondary)
                    }
                    Spacer(minLength: LioTheme.Spacing.xs)
                    Text(verbatim: item.priceAnchor)
                        .font(.caption.weight(.semibold))
                        .monospacedDigit()
                        .foregroundStyle(LioTheme.porcelain)
                        .multilineTextAlignment(.trailing)
                }
                .padding(LioTheme.Spacing.sm)
                .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous))
            }
        }
    }

    @MainActor
    private func pinTurnbackLiveActivity(_ eval: LioTransitFlashEvaluation) async {
        guard eval.canPinLiveActivity, let snapshot = eval.liveActivitySnapshot(language: language, now: .now) else {
            liveActivityBanner = LioTransitFlashCopy.liveActivityBlockedAirsideNotice(language)
            return
        }
        guard let controller = liveActivityController else {
            liveActivityBanner = LioTransitFlashCopy.liveActivityUnavailableNotice(language)
            return
        }
        let outcome = await controller.startOrUpdate(snapshot: snapshot, now: .now)
        switch outcome {
        case .started, .updated, .deduplicated:
            LioTransitFlashPinnedTerminalStore.shared.save(
                LioTransitFlashPinnedTerminal(hub: eval.hub, terminal: eval.terminal)
            )
            liveActivityBanner = LioTransitFlashCopy.liveActivityPinnedNotice(language)
        default:
            liveActivityBanner = LioTransitFlashCopy.liveActivityUnavailableNotice(language)
        }
    }
}
#endif
