#if os(iOS)
import SwiftUI

/// Structured booking hand-off descriptor for intercity routes, keeping the booking slot decoupled so future
/// direct airline/rail ticketing providers can plug in without restructuring the route view.
struct LioTransportBookingIntent: Equatable, Sendable {
    let mode: LioTransportMode
    let query: LioTransportQuery
    let links: [LioTransportBookingLink]
    let showsDisclosure: Bool

    static func make(mode: LioTransportMode, query: LioTransportQuery, language: LioLanguage) -> Self {
        let links = LioTransportLinks.booking(mode, query: query, language: language)
        return Self(
            mode: mode,
            query: query,
            links: links,
            showsDisclosure: LioTransportCopy.showsDisclosure(links)
        )
    }
}

/// Standalone route search page kept for direct reuse. Inside `LioBigTransportView`, `Flight` and `Train`
/// embed `LioTransportRouteSection` directly so each tab has one scroll surface without a legacy Compare view.
struct LioTransportView: View {
    let language: LioLanguage
    let service: LioTransportService
    let fixedMode: LioTransportMode
    @State private var fromText: String
    @State private var toText: String
    @State private var date: Date

    init(language: LioLanguage, service: LioTransportService, from: String = "", to: String = "",
         date: LioTripDay? = nil, fixedMode: LioTransportMode = .rail) {
        self.language = language
        self.service = service
        self.fixedMode = fixedMode
        _fromText = State(initialValue: from)
        _toText = State(initialValue: to)
        _date = State(initialValue: date?.start() ?? Date())
    }

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.md) {
                LioTransportRouteSection(
                    language: language,
                    service: service,
                    mode: fixedMode,
                    fromText: $fromText,
                    toText: $toText,
                    date: $date
                )
                Text(LioTransportCopy.footer(fixedMode, language))
                    .font(.footnote)
                    .foregroundStyle(LioTheme.inkSecondary)
                    .accessibilityIdentifier("lio.transport.footer")
            }
            .padding(18)
        }
        .scrollDismissesKeyboard(.interactively)
        .foregroundStyle(LioTheme.ink)
        .tint(LioTheme.vermilion)
        .lioPageCanvas()
        .navigationTitle(LioBigTransportCopy.pageTitle(language))
        .navigationBarTitleDisplayMode(.inline)
        .environment(\.calendar, LioTransportQuery.calendar)
        .environment(\.timeZone, LioTransportQuery.calendar.timeZone)
    }
}

/// Mode-scoped route search + booking + tips + linked airports/stations (no cross-mode Compare switcher).
struct LioTransportRouteSection: View {
    let language: LioLanguage
    let service: LioTransportService
    let mode: LioTransportMode
    @Binding var fromText: String
    @Binding var toText: String
    @Binding var date: Date
    var hubPack: LioHubPack? = nil
    var onOpenHub: ((LioTransportHub) -> Void)? = nil

    @Environment(\.lioTransportRelay) private var relay
    @State private var problem: LioTransportQuery.Problem?
    @State private var pending: LioTransportQuery?
    @State private var result: LioTransportResult?
    @State private var failure: LioTransportRelayFailure?
    @State private var driverHub: LioTransportHub?

    private var previewQuery: LioTransportQuery? {
        try? LioTransportQuery.make(from: fromText, to: toText, date: date).get()
    }

    var body: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
            sectionHeader
            LioTransportSearchForm(
                language: language,
                mode: mode,
                fromText: $fromText,
                toText: $toText,
                date: $date,
                isSearching: pending != nil,
                onSubmit: search
            )
            if result == nil, pending == nil, let previewQuery {
                LioTransportBookingCard(
                    language: language,
                    intent: LioTransportBookingIntent.make(mode: mode, query: previewQuery, language: language),
                    compact: true
                )
            }
            searchFeedback
            if let result, pending == nil {
                LioTransportRouteResults(
                    language: language,
                    mode: mode,
                    result: result,
                    hubPack: hubPack,
                    driverHub: $driverHub,
                    onOpenHub: onOpenHub
                )
            }
        }
        .sheet(item: $driverHub) { hub in
            LioDriverSign(
                language: language,
                nameZH: hub.nameZH,
                nameEN: hub.driverNameEN,
                requestZH: hub.driverRequestZH,
                identifierPrefix: "lio.transport.driver"
            )
        }
        .task(id: pending) {
            guard let pending else { return }
            do {
                let found = try await service.upgraded(with: relay).search(pending)
                guard !Task.isCancelled, self.pending == pending else { return }
                result = found
            } catch {
                guard !Task.isCancelled, self.pending == pending else { return }
                failure = (error as? LioTransportRelayFailure) ?? .unavailable
                result = .guideOnly(for: pending)
            }
            self.pending = nil
        }
    }

    private var sectionHeader: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xxs) {
            Text(LioBigTransportCopy.routeHeading(mode, language))
                .font(.headline)
                .foregroundStyle(LioTheme.ink)
                .accessibilityAddTraits(.isHeader)
            Text(LioBigTransportCopy.routeSubtitle(mode, language))
                .font(.subheadline)
                .foregroundStyle(LioTheme.inkSecondary)
                .fixedSize(horizontal: false, vertical: true)
        }
    }

    @ViewBuilder private var searchFeedback: some View {
        if let problem {
            let message = problem.message(language)
            Text(message)
                .font(.subheadline)
                .foregroundStyle(LioTheme.danger)
                .accessibilityIdentifier("lio.transport.problem")
                .lioStateNotice(.error, title: message, identifier: "lio.transport.problem")
        }
        if pending != nil {
            ProgressView(LioBigTransportCopy.searching(mode, language))
                .frame(maxWidth: .infinity)
        }
        if let failure {
            let message = failure.message(language)
            Text(message)
                .font(.subheadline)
                .accessibilityIdentifier("lio.transport.failed")
                .lioStateNotice(failure == .offline ? .offline : .error, title: message, identifier: "lio.transport.failed")
        }
    }

    private func search() {
        failure = nil
        switch LioTransportQuery.make(from: fromText, to: toText, date: date) {
        case .success(let routeQuery):
            problem = nil
            result = nil
            pending = routeQuery
        case .failure(let reason):
            problem = reason
        }
    }
}

// MARK: - Search Form

private struct LioTransportSearchForm: View {
    private enum Field: Hashable { case from, to }

    let language: LioLanguage
    let mode: LioTransportMode
    @Binding var fromText: String
    @Binding var toText: String
    @Binding var date: Date
    let isSearching: Bool
    let onSubmit: () -> Void

    @Environment(\.dynamicTypeSize) private var dynamicTypeSize
    @FocusState private var focus: Field?

    var body: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
            cityInputs
            dateRow
            cityChips
            Button(LioBigTransportCopy.searchCTA(mode, language)) {
                focus = nil
                onSubmit()
            }
            .buttonStyle(LioPrimaryButtonStyle())
            .disabled(isSearching)
            .accessibilityIdentifier("lio.transport.search")
        }
        .padding(LioTheme.Spacing.md)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
    }

    private var cityInputs: some View {
        HStack(alignment: .center, spacing: LioTheme.Spacing.xs) {
            VStack(spacing: LioTheme.Spacing.xs) {
                cityField(LioBigTransportCopy.fromLabel(language), text: $fromText, field: .from, id: "lio.transport.from")
                Rectangle().fill(LioTheme.hairline).frame(height: LioTheme.outlineWidth)
                cityField(LioBigTransportCopy.toLabel(language), text: $toText, field: .to, id: "lio.transport.to")
            }
            Button {
                swap(&fromText, &toText)
            } label: {
                Image(systemName: "arrow.up.arrow.down")
                    .font(.body.weight(.semibold))
                    .frame(width: 44, height: 44)
                    .background(LioTheme.surfaceSunken, in: Circle())
            }
            .buttonStyle(.plain)
            .accessibilityLabel(LioBigTransportCopy.swapCitiesLabel(language))
            .accessibilityIdentifier("lio.transport.swap")
        }
    }

    private var dateRow: some View {
        let dateLayout = dynamicTypeSize.isAccessibilitySize
            ? AnyLayout(VStackLayout(alignment: .leading, spacing: LioTheme.Spacing.xxs))
            : AnyLayout(HStackLayout(spacing: LioTheme.Spacing.sm))
        return dateLayout {
            Text(LioBigTransportCopy.dateLabel(language))
                .accessibilityHidden(true)
            if !dynamicTypeSize.isAccessibilitySize { Spacer(minLength: 0) }
            DatePicker(
                LioBigTransportCopy.dateLabel(language),
                selection: $date,
                in: LioTransportQuery.calendar.startOfDay(for: Date())...LioTransportQuery.lastBookableDay(),
                displayedComponents: [.date]
            )
            .labelsHidden()
            .environment(\.locale, language.locale)
            .accessibilityIdentifier("lio.transport.date")
        }
        .frame(minHeight: 44)
    }

    private var cityChips: some View {
        ScrollView(.horizontal, showsIndicators: false) {
            HStack(spacing: LioTheme.Spacing.xs) {
                ForEach(LioTransportCity.all) { city in
                    Button(city.name(in: language)) { pick(city) }
                        .buttonStyle(.plain)
                        .font(.subheadline)
                        .padding(.horizontal, LioTheme.Spacing.sm)
                        .frame(minHeight: 44)
                        .background(LioTheme.surfaceSunken, in: Capsule())
                        .accessibilityIdentifier("lio.transport.city.\(city.id)")
                }
            }
            .padding(.trailing, LioTheme.Spacing.lg)
        }
        .mask {
            HStack(spacing: 0) {
                Rectangle()
                LinearGradient(colors: [LioTheme.ink, LioTheme.ink.opacity(0)], startPoint: .leading, endPoint: .trailing)
                    .frame(width: LioTheme.Spacing.lg)
            }
        }
    }

    private func cityField(_ label: String, text: Binding<String>, field: Field, id: String) -> some View {
        let prompt = field == .from
            ? LioBigTransportCopy.fromPlaceholder(language)
            : LioBigTransportCopy.toPlaceholder(language)
        return HStack(spacing: LioTheme.Spacing.sm) {
            Text(label)
                .font(.subheadline)
                .foregroundStyle(LioTheme.inkSecondary)
                .frame(minWidth: 46, alignment: .leading)
            TextField(prompt, text: text)
                .focused($focus, equals: field)
                .textInputAutocapitalization(.words)
                .autocorrectionDisabled()
                .submitLabel(field == .from ? .next : .search)
                .onSubmit {
                    if field == .from {
                        focus = .to
                    } else {
                        focus = nil
                        onSubmit()
                    }
                }
                .frame(minHeight: 44)
                .accessibilityIdentifier(id)
        }
    }

    private func pick(_ city: LioTransportCity) {
        let name = city.name(in: language)
        if focus == .to || (focus == nil && !fromText.isEmpty && toText.isEmpty) {
            toText = name
        } else {
            fromText = name
            if toText.isEmpty { focus = .to }
        }
    }
}

// MARK: - Results & Booking Slot

private struct LioTransportRouteResults: View {
    let language: LioLanguage
    let mode: LioTransportMode
    let result: LioTransportResult
    let hubPack: LioHubPack?
    @Binding var driverHub: LioTransportHub?
    let onOpenHub: ((LioTransportHub) -> Void)?

    var body: some View {
        let modeResult = result.result(for: mode)
        let bookingIntent = LioTransportBookingIntent.make(mode: mode, query: result.query, language: language)
        let (from, to, day) = (result.query.from, result.query.to, result.query.day)
        let routeTitle = language == .chinese
            ? "\(from.nameZH) → \(to.nameZH) · \(day)"
            : "\(from.nameEN) → \(to.nameEN) · \(day)"

        VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
            Text(routeTitle)
                .font(.headline)
                .accessibilityAddTraits(.isHeader)
            if result.isSample {
                Label(LioBigTransportCopy.sampleDataLabel(language), systemImage: "testtube.2")
                    .font(.footnote.weight(.semibold))
                    .foregroundStyle(LioTheme.inkSecondary)
                    .accessibilityIdentifier("lio.transport.sample")
            }
            optionsSection(modeResult)
            Text(mode.availabilityNote(language))
                .font(.footnote)
                .foregroundStyle(LioTheme.inkSecondary)
            LioTransportBookingCard(language: language, intent: bookingIntent, compact: false)
            LioTransportTips(language: language, mode: mode)
            LioTransportHubList(
                language: language,
                mode: mode,
                route: result.query,
                hubPack: hubPack,
                driverHub: $driverHub,
                onOpenHub: onOpenHub
            )
        }
    }

    @ViewBuilder private func optionsSection(_ modeResult: LioTransportModeResult) -> some View {
        switch modeResult {
        case .options(let options):
            if options.isEmpty {
                Text(LioBigTransportCopy.noDirectServices(language))
                    .font(.subheadline)
                    .foregroundStyle(LioTheme.inkSecondary)
            }
            ForEach(options) { option in
                NavigationLink {
                    LioTransportOptionDetail(
                        language: language,
                        option: option,
                        route: result.query,
                        driverHub: $driverHub
                    )
                } label: {
                    LioTransportOptionCard(language: language, option: option)
                }
                .buttonStyle(.plain)
                .accessibilityIdentifier("lio.transport.option.\(option.number)")
            }
        case .guideOnly:
            Text(LioBigTransportCopy.guideOnlyText(mode, language))
                .font(.subheadline)
                .fixedSize(horizontal: false, vertical: true)
                .accessibilityIdentifier("lio.transport.guide-only")
        case .unavailable:
            Text(LioBigTransportCopy.modeUnavailableText(language))
                .font(.subheadline)
                .foregroundStyle(LioTheme.inkSecondary)
        }
    }
}

/// Booking hand-off container ready for future airline/rail ticketing APIs to slot directly into this surface.
private struct LioTransportBookingCard: View {
    let language: LioLanguage
    let intent: LioTransportBookingIntent
    let compact: Bool

    var body: some View {
        if !intent.links.isEmpty {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                HStack(alignment: .firstTextBaseline, spacing: LioTheme.Spacing.xs) {
                    Text(compact
                         ? LioBigTransportCopy.quickBookingHeading(intent.mode, language)
                         : LioBigTransportCopy.bookingHeading(intent.mode, language))
                        .font(.subheadline.weight(.semibold))
                        .foregroundStyle(LioTheme.ink)
                    Spacer(minLength: LioTheme.Spacing.xs)
                    Text(routeSummary)
                        .font(.caption)
                        .foregroundStyle(LioTheme.inkSecondary)
                }
                LioTransportBookingButtons(
                    language: language,
                    mode: intent.mode,
                    links: intent.links,
                    prominentPrimary: !compact
                )
                if intent.showsDisclosure || LioTransportLinks.affiliateBooking(intent.mode, query: intent.query, language: language).contains(where: \.affiliateActive) {
                    Text(LioTransportCopy.disclosure(language))
                        .font(.footnote)
                        .foregroundStyle(LioTheme.inkSecondary)
                        .accessibilityIdentifier("lio.transport.disclosure")
                }
            }
            .padding(compact ? LioTheme.Spacing.sm : LioTheme.Spacing.md)
            .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
        }
    }

    private var routeSummary: String {
        let from = intent.query.from.name(in: language)
        let to = intent.query.to.name(in: language)
        let day = intent.query.day
        return "\(from) → \(to) · \(day)"
    }
}

// MARK: - Option Cards & Detail

private struct LioTransportOptionCard: View {
    let language: LioLanguage
    let option: LioTransportOption

    var body: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            HStack(alignment: .firstTextBaseline) {
                Text(option.number).font(.headline)
                if let carrier = option.carrier(language) {
                    Text(carrier).font(.subheadline).foregroundStyle(LioTheme.inkSecondary)
                }
                Spacer(minLength: LioTheme.Spacing.xs)
                if let lowest = option.lowestPriceMinor {
                    Text(LioTransportFormat.from(lowest, language)).font(.headline).foregroundStyle(LioTheme.vermilion)
                }
            }
            HStack(alignment: .firstTextBaseline, spacing: LioTheme.Spacing.xs) {
                Text(option.departTime).font(LioTheme.display(.title3).weight(.semibold))
                Image(systemName: "arrow.right").font(.caption).foregroundStyle(LioTheme.inkSecondary)
                    .accessibilityHidden(true)
                Text(LioTransportFormat.arrival(option, language))
                    .font(LioTheme.display(.title3).weight(.semibold))
                    .accessibilityLabel(LioTransportFormat.arrivalSpoken(option, language))
                Spacer(minLength: LioTheme.Spacing.xs)
                Text(LioTransportFormat.duration(option.durationMinutes, language))
                    .font(.subheadline).foregroundStyle(LioTheme.inkSecondary)
            }
            Text(option.departure.name(in: language) + " → " + option.arrival.name(in: language))
                .font(.subheadline)
                .fixedSize(horizontal: false, vertical: true)
            if language != .chinese {
                Text(option.departure.nameZH + " → " + option.arrival.nameZH)
                    .font(.footnote).foregroundStyle(LioTheme.inkSecondary)
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .padding(LioTheme.Spacing.md)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
        .contentShape(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
    }
}

private struct LioTransportOptionDetail: View {
    let language: LioLanguage
    let option: LioTransportOption
    let route: LioTransportQuery
    @Binding var driverHub: LioTransportHub?

    var body: some View {
        let links = LioTransportLinks.booking(option.mode, query: route, language: language)
        ScrollView {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.md) {
                summaryCard
                if !option.fares.isEmpty { faresCard }
                Text(option.mode.availabilityNote(language))
                    .font(.footnote).foregroundStyle(LioTheme.inkSecondary)
                LioTransportBookingButtons(language: language, mode: option.mode, links: links, prominentPrimary: true)
                if LioTransportCopy.showsDisclosure(links) {
                    Text(LioTransportCopy.disclosure(language))
                        .font(.footnote)
                        .foregroundStyle(LioTheme.inkSecondary)
                        .accessibilityIdentifier("lio.transport.detail.disclosure")
                }
                LioTransportHubActions(language: language, hub: option.departure, driverHub: $driverHub)
                LioTransportTips(language: language, mode: option.mode)
                Text(LioTransportCopy.footer(option.mode, language))
                    .font(.footnote)
                    .foregroundStyle(LioTheme.inkSecondary)
                    .accessibilityIdentifier("lio.transport.detail.footer")
            }
            .padding(18)
        }
        .foregroundStyle(LioTheme.ink)
        .lioPageCanvas()
        .navigationTitle(option.number)
        .navigationBarTitleDisplayMode(.inline)
    }

    private var summaryCard: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            Text([option.number, option.carrier(language)].compactMap { $0 }.joined(separator: " · "))
                .font(LioTheme.display(.title2).weight(.bold))
                .accessibilityAddTraits(.isHeader)
            stop(option.departTime, option.departure)
            Label(LioTransportFormat.duration(option.durationMinutes, language), systemImage: "clock")
                .font(.subheadline).foregroundStyle(LioTheme.inkSecondary)
            stop(LioTransportFormat.arrival(option, language), option.arrival)
                .accessibilityElement(children: .combine)
                .accessibilityLabel(
                    LioTransportFormat.arrivalSpoken(option, language)
                    + language.text(", ", "，") + option.arrival.name(in: language)
                )
        }
        .padding(LioTheme.Spacing.md)
        .frame(maxWidth: .infinity, alignment: .leading)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
    }

    private var faresCard: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            ForEach(option.fares, id: \.self) { fare in
                HStack {
                    Text(fare.className(language))
                    Spacer()
                    Text(LioTransportFormat.price(fare.priceMinor)).font(.headline)
                }
                .frame(minHeight: 32)
            }
        }
        .padding(LioTheme.Spacing.md)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
    }

    private func stop(_ time: String, _ hub: LioTransportHub) -> some View {
        HStack(alignment: .firstTextBaseline, spacing: LioTheme.Spacing.sm) {
            Text(time).font(LioTheme.display(.title3).weight(.semibold)).frame(minWidth: 64, alignment: .leading)
            VStack(alignment: .leading, spacing: 2) {
                Text(hub.name(in: language)).font(.body.weight(.semibold))
                if let secondary = hub.secondaryName(in: language) {
                    Text(secondary).font(.subheadline).foregroundStyle(LioTheme.inkSecondary)
                }
            }
        }
    }
}

private struct LioTransportBookingButtons: View {
    let language: LioLanguage
    let mode: LioTransportMode
    let links: [LioTransportBookingLink]
    var prominentPrimary: Bool = true
    @State private var safariTarget: LioSafariDestination?
    @Environment(\.openURL) private var openURL

    var body: some View {
        if !links.isEmpty {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                ForEach(Array(links.enumerated()), id: \.offset) { index, link in
                    let isPrimary = prominentPrimary && index == 0
                    let attributed = LioAffiliateLinkBuilder.buildTransportLink(link, mode: mode)
                    let isOfficial = attributed?.isOfficial ?? (link.provider == .railway12306)
                    let affiliateActive = attributed?.affiliateActive ?? link.affiliate
                    Button {
                        if let attributed,
                           let destination = LioSafariDestination.make(from: attributed, language: language) {
                            safariTarget = destination
                        } else if let fallback = (isOfficial
                            ? LioSafariDestination.official(url: link.url, name: link.provider.label(language), language: language)
                            : LioSafariDestination.partner(url: link.url, name: link.provider.label(language), affiliateActive: affiliateActive, language: language)) {
                            safariTarget = fallback
                        } else {
                            openURL(link.url)
                        }
                    } label: {
                        HStack(spacing: LioTheme.Spacing.xs) {
                            Text(LioBigTransportCopy.bookOnProvider(link.provider.label(language), language))
                                .font(prominentPrimary ? .headline : .subheadline.weight(.semibold))
                            Spacer()
                            LioChannelDisclosureBadge(
                                isOfficial: isOfficial,
                                language: language,
                                affiliateActive: affiliateActive
                            )
                            Image(systemName: "arrow.up.right.square").accessibilityHidden(true)
                        }
                        .foregroundStyle(isPrimary ? LioTheme.onVermilion : LioTheme.ink)
                        .padding(.horizontal, LioTheme.Spacing.md)
                        .frame(maxWidth: .infinity, minHeight: prominentPrimary ? 48 : 44)
                        .background(
                            isPrimary ? LioTheme.vermilion : LioTheme.surfaceSunken,
                            in: RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous)
                        )
                    }
                    .buttonStyle(.plain)
                    .accessibilityIdentifier("lio.transport.book.\(mode.rawValue).\(index)")
                }
            }
            .lioInAppSafari(item: $safariTarget, language: language)
        }
    }
}

// MARK: - Airports & Stations

private struct LioTransportHubList: View {
    let language: LioLanguage
    let mode: LioTransportMode
    let route: LioTransportQuery
    let hubPack: LioHubPack?
    @Binding var driverHub: LioTransportHub?
    let onOpenHub: ((LioTransportHub) -> Void)?

    var body: some View {
        if mode != .bus {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
                Text(mode == .flight ? LioBigTransportCopy.airportsHeading(language) : LioBigTransportCopy.stationsHeading(language))
                    .font(.headline)
                    .accessibilityAddTraits(.isHeader)
                Text(LioBigTransportCopy.hubsHelper(language))
                    .font(.footnote)
                    .foregroundStyle(LioTheme.inkSecondary)
                ForEach([route.from, route.to]) { city in
                    cityCard(city)
                }
            }
        }
    }

    private func cityCard(_ city: LioTransportCity) -> some View {
        VStack(alignment: .leading, spacing: 0) {
            Text(city.name(in: language))
                .font(.subheadline.weight(.semibold))
                .foregroundStyle(LioTheme.inkSecondary)
                .padding(.bottom, LioTheme.Spacing.xxs)
            let hubs = mode == .flight ? city.airports : city.stations
            ForEach(Array(hubs.enumerated()), id: \.element) { index, hub in
                if index > 0 { Rectangle().fill(LioTheme.hairline).frame(height: LioTheme.outlineWidth) }
                LioTransportHubRow(
                    language: language,
                    hub: hub,
                    canOpenInfo: canOpenInfo(for: hub),
                    driverHub: $driverHub,
                    onOpenHub: onOpenHub
                )
            }
        }
        .padding(LioTheme.Spacing.md)
        .frame(maxWidth: .infinity, alignment: .leading)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
    }

    private func canOpenInfo(for hub: LioTransportHub) -> Bool {
        guard onOpenHub != nil, let hubPack else { return false }
        if let code = hub.code, hubPack.airport(code: code) != nil { return true }
        return hubPack.places.contains { $0.nameZh == hub.nameZH }
    }
}

private struct LioTransportHubRow: View {
    let language: LioLanguage
    let hub: LioTransportHub
    let canOpenInfo: Bool
    @Binding var driverHub: LioTransportHub?
    let onOpenHub: ((LioTransportHub) -> Void)?
    @Environment(\.lioTaxiEntry) private var taxiEntry

    var body: some View {
        HStack(alignment: .center, spacing: LioTheme.Spacing.xs) {
            VStack(alignment: .leading, spacing: 2) {
                HStack(alignment: .firstTextBaseline, spacing: LioTheme.Spacing.xs) {
                    Text(hub.name(in: language)).font(.body.weight(.semibold))
                        .fixedSize(horizontal: false, vertical: true)
                    if let code = hub.code { Text(code).font(.subheadline).foregroundStyle(LioTheme.inkSecondary) }
                }
                if let secondary = hub.secondaryName(in: language) {
                    Text(secondary).font(.subheadline).foregroundStyle(LioTheme.inkSecondary)
                }
            }
            Spacer(minLength: LioTheme.Spacing.xs)
            if canOpenInfo, let onOpenHub {
                Button { onOpenHub(hub) } label: { icon("info.circle") }
                    .buttonStyle(.plain)
                    .accessibilityLabel(hub.kind == .airport
                        ? LioBigTransportCopy.airportInfoButton(language)
                        : LioBigTransportCopy.stationInfoButton(language))
                    .accessibilityIdentifier("lio.transport.hubinfo.\(hub.id)")
            }
            Button { driverHub = hub } label: { icon("text.bubble") }
                .buttonStyle(.plain)
                .accessibilityLabel(language.text("Show the driver: \(hub.nameEN)", "给司机看：\(hub.nameZH)"))
                .accessibilityIdentifier("lio.transport.driver.\(hub.id)")
            if let taxiEntry, let place = hub.taxiPlace {
                NavigationLink {
                    LioTaxiView(
                        language: language,
                        service: taxiEntry.service,
                        tripPlaces: taxiEntry.tripPlaces,
                        recentStore: taxiEntry.recentStore,
                        destination: place
                    )
                } label: { icon("car.fill") }
                .buttonStyle(.plain)
                .accessibilityLabel(language.text(
                    LioRideFeature.enabledInBuild ? "Ride to \(hub.nameEN)" : "Taxi to \(hub.nameEN)",
                    "打车去\(hub.nameZH)"
                ))
                .accessibilityIdentifier("lio.transport.taxi.\(hub.id)")
            }
        }
        .padding(.vertical, LioTheme.Spacing.xs)
    }

    private func icon(_ symbol: String) -> some View {
        Image(systemName: symbol)
            .font(.body.weight(.semibold))
            .foregroundStyle(LioTheme.vermilion)
            .frame(width: 44, height: 44)
            .background(LioTheme.surfaceSunken, in: Circle())
    }
}

private struct LioTransportHubActions: View {
    let language: LioLanguage
    let hub: LioTransportHub
    @Binding var driverHub: LioTransportHub?
    @Environment(\.lioTaxiEntry) private var taxiEntry

    var body: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            Text(language.text("Getting to \(hub.nameEN)", "去\(hub.nameZH)"))
                .font(.headline)
            HStack(spacing: LioTheme.Spacing.xs) {
                Button { driverHub = hub } label: {
                    action(language.text("Show the driver", "给司机看"), symbol: "text.bubble")
                }
                .buttonStyle(.plain)
                .accessibilityIdentifier("lio.transport.detail.driver")
                if let taxiEntry, let place = hub.taxiPlace {
                    NavigationLink {
                        LioTaxiView(
                            language: language,
                            service: taxiEntry.service,
                            tripPlaces: taxiEntry.tripPlaces,
                            recentStore: taxiEntry.recentStore,
                            destination: place
                        )
                    } label: {
                        action(language.ride("Ride there", "打车去"), symbol: "car.fill")
                    }
                    .buttonStyle(.plain)
                    .accessibilityIdentifier("lio.transport.detail.taxi")
                }
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .padding(LioTheme.Spacing.md)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
    }

    private func action(_ title: String, symbol: String) -> some View {
        Label(title, systemImage: symbol)
            .font(.subheadline.weight(.semibold))
            .padding(.horizontal, LioTheme.Spacing.sm)
            .frame(minHeight: 44)
            .background(LioTheme.surfaceSunken, in: Capsule())
    }
}

private struct LioTransportTips: View {
    let language: LioLanguage
    let mode: LioTransportMode
    @State private var expanded = false

    var body: some View {
        DisclosureGroup(isExpanded: $expanded) {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
                ForEach(LioTransportGuide.tips(for: mode)) { tip in
                    VStack(alignment: .leading, spacing: LioTheme.Spacing.xxs) {
                        Text(tip.title(language)).font(.subheadline.weight(.semibold))
                        Text(tip.body(language)).font(.subheadline).fixedSize(horizontal: false, vertical: true)
                    }
                }
                VStack(alignment: .leading, spacing: LioTheme.Spacing.xxs) {
                    Text(language.text(
                        "Sources (checked \(LioTransportGuide.checkedOn))",
                        "来源（核对于 \(LioTransportGuide.checkedOn)）"
                    ))
                    .font(.footnote.weight(.semibold))
                    ForEach(LioTransportGuide.sources(for: mode), id: \.url) { source in
                        Link(source.name, destination: source.url).font(.footnote).lioExternalLink()
                    }
                }
                .foregroundStyle(LioTheme.inkSecondary)
            }
            .padding(.top, LioTheme.Spacing.xs)
        } label: {
            Text(LioBigTransportCopy.tipsHeading(language))
                .font(.headline)
                .foregroundStyle(LioTheme.ink)
        }
        .padding(LioTheme.Spacing.md)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
        .accessibilityIdentifier("lio.transport.tips")
    }
}

extension LioTransportHub: Identifiable {
    var id: String { kind.rawValue + nameZH }
}
#endif
