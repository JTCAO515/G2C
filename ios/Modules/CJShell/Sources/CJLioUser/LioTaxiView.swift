import Foundation

#if os(iOS)
import SwiftUI
import UIKit

struct LioTaxiView: View {
    private typealias Action = LioTaxiRequestState.Action
    let language: LioLanguage
    let service: LioTaxiService
    let tripPlaces: [LioTaxiPlace]
    let recentStore: LioTaxiRecentPlaces?
    @State var destination: LioTaxiPlace?
    /// #1766: open the destination search at once, with this text in the search field (the Business section's cards).
    var opensDestinationPicker = false
    var initialSearch = ""
    @State private var openedPicker = false
    @State private var pickup = LioTaxiPickupState()
    @Environment(\.lioLocationConsent) private var locationConsent
    @Environment(\.lioConsentSessionIsCurrent) private var sessionIsCurrent
    @State private var recent: [LioTaxiPlace] = []
    @State private var fares: [LioTaxiFare] = []
    @State private var recentNotice: String?
    @State private var failure: RequestFailure?
    @State private var preview = LioRidePreview()
    @State private var requests = LioTaxiRequestState()
    @State private var sheet: Sheet?
    @State private var driverPlace: LioTaxiPlace?
    @State private var outsideMainlandNotice = false
    @State private var activePreviewCity: LioMainlandPreviewCity?
    @AppStorage("lio.taxi.seen-guide.v1") private var seenGuide = false
    @Environment(\.scenePhase) private var scenePhase
    @Environment(\.dynamicTypeSize) private var typeSize

    private enum Sheet: String, Identifiable {
        case destination, pickup, guide
        var id: Self { self }
    }

    private struct RequestFailure {
        let action: Action
        let message: String
        let kind: LioStateKind
    }

    private var endpoints: LioTaxiEndpoints {
        LioTaxiEndpoints(pickup: pickup.place, destination: pickup.destinationAllowed ? destination : nil,
                         candidates: tripPlaces)
    }

    private var route: LioTaxiRoute? { endpoints.route }

    private var requestPending: Bool { requests.current != nil }

    var body: some View {
        let read = pickup.pending
        ScrollView {
            VStack(alignment: .leading, spacing: 16) {
                if let driving = service.driving, sessionIsCurrent(), scenePhase != .background {
                    rideMap(driving)
                }
                routeCard
                if service.driving != nil, !seenGuide {
                    Button { sheet = .guide } label: {
                        Label(language.text("How to use DiDi", "如何使用滴滴"), systemImage: "questionmark.circle")
                            .frame(minHeight: 44)
                    }
                    .accessibilityIdentifier("lio.taxi.guide.inline")
                }
                if sessionIsCurrent() {
                    pickupStatus
                } else {
                    Text(message(LioTaxiFailure.signInRequired))
                        .foregroundStyle(LioTheme.inkSecondary)
                        .accessibilityIdentifier("lio.taxi.pickup.session-expired")
                }
                if outsideMainlandNotice || activePreviewCity != nil {
                    mainlandPreviewBanner
                }
                if let recentNotice { Text(recentNotice).foregroundStyle(LioTheme.inkSecondary) }
                estimateCard
                if LioStateKind.redesignEnabled, let failure {
                    LioStateView(kind: failure.kind, title: failure.message, identifier: "lio.taxi.problem") {
                        retryRide(failure)
                    }
                    .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
                }
            }
            .padding(LioTheme.Spacing.md)
            // At accessibility sizes the pinned action bar can cover the destination on small phones.
            if typeSize.isAccessibilitySize { rideActions }
        }
        .safeAreaInset(edge: .bottom, spacing: 0) {
            if !typeSize.isAccessibilitySize { rideActions }
        }
        .lioPageCanvas()
        .foregroundStyle(LioTheme.ink)
        .tint(LioTheme.vermilion)
        .navigationTitle(language.ride("Ride", "打车"))
        .navigationBarTitleDisplayMode(.inline)
        .toolbar {
            ToolbarItem(placement: .topBarTrailing) {
                Button { sheet = .guide } label: {
                    Image(systemName: "questionmark.circle").foregroundStyle(LioTheme.ink)
                }
                    .accessibilityLabel(language.ride("Ride guide", "打车指南"))
            }
        }
        .task {
            if service.driving == nil && !seenGuide { sheet = .guide }
            else { openInitialDestination() }
            do {
                if let recentStore { recent = try recentStore.load() }
            } catch {
                recentNotice = language.text("Recent places are unavailable.", "最近地点暂不可用。")
            }
            if case .initial = pickup.phase { useCurrentLocation() }
        }
        .task(id: read?.id) {
            guard let read, pickup.pending?.id == read.id, !Task.isCancelled else { return }
            guard read.isCurrent() else { retireLocation(); return }
            let result: Result<LioTaxiPlace, any Error>
            do { result = .success(try await service.currentPickup()) }
            catch { result = .failure(error) }
            guard !Task.isCancelled else { return }
            if case .success(let located) = result,
               !LioMainlandCoordinates.isLikelyInMainlandChina(located.coordinate) {
                pickup.finish(read, result: .failure(LioTaxiFailure.outOfService), candidates: tripPlaces)
                if pickup.place.map({ !LioMainlandCoordinates.isLikelyInMainlandChina($0.coordinate) }) == true {
                    pickup.clearSelection()
                }
                outsideMainlandNotice = true
            } else {
                if case .success = result {
                    outsideMainlandNotice = false
                    activePreviewCity = nil
                }
                pickup.finish(read, result: result, candidates: tripPlaces)
            }
            if pickup.needsNewDestination {
                destination = nil
                driverPlace = nil
            }
        }
        .onChange(of: pickup.expired, initial: true) {
            if pickup.expired { retireLocation() }
        }
        .onChange(of: endpoints.expired, initial: true) {
            let current = endpoints
            guard current.expired else { return }
            retireRouteRequest()
            if current.pickup == nil, pickup.place != nil { pickup.clearSelection() }
            destination = current.destination
            driverPlace = current.driver(driverPlace)
        }
        .onDisappear {
            preview.retire()
            pickup.cancelPending(candidates: tripPlaces)
            requests.retire()
        }
        .onChange(of: scenePhase) { _, phase in
            if phase == .inactive { preview.retire() }
            if phase == .background {
                if pickup.usesLocation { retireLocation() }
                else { preview.retire(); requests.retire() }
            }
        }
        .task(id: requests.current?.id) {
            guard let operation = requests.current else { return }
            await perform(operation)
        }
        .sheet(item: $sheet, onDismiss: openInitialDestination) { shown in
            switch shown {
            case .destination, .pickup:
                NavigationStack {
                    LioTaxiPlacePicker(
                        language: language, destination: shown == .destination,
                        tripPlaces: tripPlaces, recent: recent, near: endpoints.pickup?.coordinate,
                        pickupAddress: endpoints.pickup?.addressZH,
                        search: service.search,
                        locating: read != nil,
                        useCurrentLocation: {
                            guard sheet == .pickup else { return }
                            sheet = nil
                            useCurrentLocation()
                        },
                        initialQuery: shown == .destination ? initialSearch : ""
                    ) { place in
                        guard sheet == shown, sessionIsCurrent(), place.usable(in: tripPlaces) else { return }
                        if shown == .destination {
                            if pickup.destinationUsesLocation || !place.sameSelection(as: destination) {
                                retireRouteRequest()
                                pickup.chooseDestination()
                                destination = place
                            }
                            record(place.independent)
                        } else {
                            retireRouteRequest()
                            outsideMainlandNotice = false
                            activePreviewCity = nil
                            pickup.choose(place)
                        }
                        sheet = nil
                    }
                }
            case .guide:
                guide
                    .onDisappear {
                        if shown == .guide { seenGuide = true }
                    }
            }
        }
        .fullScreenCover(item: Binding(get: { endpoints.driver(driverPlace) }, set: { driverPlace = $0 })) { place in
            if let current = endpoints.driver(place) {
                LioTaxiDriverCard(language: language, place: current)
            }
        }
    }

    @ViewBuilder private func rideMap(_ driving: @escaping LioRideDirections) -> some View {
        let selected = endpoints
        if let request = preview.approved(for: selected) {
            let state = preview.state(for: selected)
            LioRideMap(language: language, scene: LioRideScene(endpoints: selected, state: state), state: state)
                .id(request.id)
                .task(id: request.id) {
                    guard !Task.isCancelled, scenePhase == .active,
                          let scene = preview.take(request, endpoints: endpoints, sessionCurrent: sessionIsCurrent())
                    else { return }
                    let path: LioRidePath?
                    do {
                        path = try await scene.load(using: driving)
                    } catch {
                        path = nil
                    }
                    guard !Task.isCancelled, sessionIsCurrent(), scenePhase == .active else { return }
                    preview.finish(request, path: path, endpoints: endpoints)
                }
            Button(language.text("Close preview", "关闭预览")) { preview.skip() }
                .frame(minHeight: 44)
                .accessibilityIdentifier("lio.ride.close-preview")
        } else if let route = selected.route {
            if preview.skipped {
                Button(language.text("Preview route", "预览路线")) { preview.retire() }
                    .frame(minHeight: 44)
                    .accessibilityIdentifier("lio.ride.reopen")
            } else {
                routeChoice(route, revision: preview.revision)
            }
        }
    }

    private func routeChoice(_ route: LioTaxiRoute, revision: UUID) -> some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
            Text(language.text(
                "To preview a driving route, the app sends pickup and destination coordinates to Apple Maps, even if you picked them manually. If you use your current location, the pickup may be precise.",
                "预览驾车路线时，App 会把上车点和目的地坐标发给 Apple 地图计算路线。手动选点也会发送。若使用当前位置，上车点可能是精确位置。"))
                .font(.subheadline)
                .fixedSize(horizontal: false, vertical: true)
                .accessibilityIdentifier("lio.ride.disclosure")
            Button(language.text("Preview route", "预览路线")) {
                guard scenePhase == .active, sessionIsCurrent(), revision == preview.revision,
                      route.pickup.sameSelection(as: endpoints.pickup),
                      route.destination.sameSelection(as: endpoints.destination) else { return }
                preview.begin(route)
            }
            .buttonStyle(.borderedProminent)
            .frame(minHeight: 44)
            .accessibilityIdentifier("lio.ride.preview")
            Button(language.text("Skip", "跳过")) { preview.skip() }
                .frame(minHeight: 44)
                .accessibilityIdentifier("lio.ride.skip")
        }
        .padding(LioTheme.Spacing.md)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
    }

    private var routeCard: some View {
        HStack(alignment: .center, spacing: LioTheme.Spacing.sm) {
            if !typeSize.isAccessibilitySize {
                VStack(spacing: 0) {
                    Circle().fill(LioTheme.jade).frame(width: 10, height: 10)
                    Rectangle().fill(LioTheme.hairline).frame(width: 2).frame(maxHeight: .infinity)
                    Circle().fill(LioTheme.vermilion).frame(width: 10, height: 10)
                }
                .padding(.vertical, 18)
                .accessibilityHidden(true)
            }
            VStack(spacing: 0) {
                HStack(spacing: LioTheme.Spacing.sm) {
                    placeRow(language.text("Pickup", "起点"), place: endpoints.pickup, identifier: "lio.taxi.pickup",
                             placeholder: pickup.pending == nil ? language.text("Choose a pickup point", "选择起点")
                                 : language.text("Finding your location…", "正在定位…")) { sheet = .pickup }
                    pickupLocationButton
                }
                Divider().overlay(LioTheme.hairline)
                HStack(spacing: LioTheme.Spacing.sm) {
                    placeRow(language.text("Destination", "终点"), place: endpoints.destination, identifier: "lio.taxi.destination",
                             placeholder: language.text("Choose a destination", "选择终点")) { sheet = .destination }
                    Button(action: swapPlaces) {
                        // R1 §2 (#2777): ink, not vermilion — swapping is not the page's primary action.
                        Image(systemName: "arrow.up.arrow.down")
                            .font(.body.weight(.semibold))
                            .foregroundStyle(LioTheme.ink)
                            // The glyph stays inside its 44pt circle at the largest text sizes.
                            .dynamicTypeSize(...DynamicTypeSize.xxxLarge)
                            .frame(width: 44, height: 44)
                            .background(LioTheme.surfaceSunken, in: Circle())
                    }
                    .buttonStyle(.plain)
                    .disabled(route == nil || requestPending)
                    .accessibilityLabel(language.text("Swap pickup and destination", "互换起点和终点"))
                    .accessibilityIdentifier("lio.taxi.swap")
                }
            }
        }
        .padding(.horizontal, LioTheme.Spacing.md)
        .padding(.vertical, LioTheme.Spacing.xs)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
    }

    private var pickupLocationButton: some View {
        let locating = pickup.pending != nil
        return LioTaxiLocationButton(language: language, locating: locating, action: useCurrentLocation) {
            ZStack {
                Circle().fill(LioTheme.jade.opacity(0.10)).frame(width: 36, height: 36)
                if locating {
                    ProgressView().controlSize(.small).tint(LioTheme.jade)
                } else {
                    Image(systemName: "location.fill")
                        .font(.system(size: 17, weight: .medium))
                        .foregroundStyle(LioTheme.jade)
                }
            }
            // Keep at least 44 pt after pixel alignment in tall, multiline pickup rows.
            .frame(width: 46, height: 46)
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .accessibilityLabel(language.text("Use current location as pickup", "用当前位置作为起点"))
        .accessibilityValue(locating ? language.text("Finding your location…", "正在定位…") : "")
        .accessibilityIdentifier("lio.taxi.pickup.locate")
    }

    private func placeRow(_ title: String, place: LioTaxiPlace?, identifier: String, placeholder: String,
                          action: @escaping () -> Void) -> some View {
        Button(action: action) {
            HStack(spacing: 12) {
                VStack(alignment: .leading, spacing: 2) {
                    Text(title).font(.footnote).foregroundStyle(LioTheme.inkSecondary)
                    if let place, place.secondaryName(in: language) != nil {
                        // R1 §3 (#2777): the Chinese name on top in `hanziStop`, the English one under it in `meta`,
                        // so the line a driver or a sign shows is the one read first.
                        Text(place.nameZH).lioTypeface(.hanziStop, text: place.nameZH).foregroundStyle(LioTheme.ink)
                        Text(place.nameEN).lioTypeface(.meta).foregroundStyle(LioTheme.inkSecondary)
                            .lineLimit(typeSize.isAccessibilitySize ? nil : 1)
                    } else {
                        Text(place?.name(in: language) ?? placeholder)
                            .font(.headline)
                            .foregroundStyle(place == nil ? LioTheme.inkSecondary : LioTheme.ink)
                    }
                    if let address = place?.address(in: language) {
                        Text(address).font(.subheadline).foregroundStyle(LioTheme.inkSecondary)
                            .lineLimit(typeSize.isAccessibilitySize ? nil : 1)
                    }
                }
                Spacer(minLength: 0)
                Image(systemName: "chevron.forward").font(.footnote).foregroundStyle(LioTheme.inkSecondary)
                    .dynamicTypeSize(...DynamicTypeSize.xxxLarge)
                    .accessibilityHidden(true)
            }
            .frame(maxWidth: .infinity, minHeight: 64, alignment: .leading)
            .padding(.vertical, 6)
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .accessibilityIdentifier(identifier)
    }

    private func swapPlaces() {
        guard let pickup = endpoints.pickup, let destination = endpoints.destination else { return }
        retireRouteRequest()
        self.pickup.swap(with: destination)
        self.destination = pickup
    }

    private var estimateCard: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
            Text(language.text("Estimated fares", "预估车费")).font(.headline).accessibilityAddTraits(.isHeader)
            ForEach(fares) { fare in
                HStack {
                    VStack(alignment: .leading, spacing: 2) {
                        Text(language.text(fare.nameEN, fare.nameZH))
                        if let secondary = fare.secondaryName(in: language) {
                            Text(secondary).font(.footnote).foregroundStyle(LioTheme.inkSecondary)
                        }
                    }
                    Spacer(minLength: 8)
                    Text(fare.priceDisplay).font(.headline).monospacedDigit()
                }
                .accessibilityElement(children: .combine)
            }
            if !fares.isEmpty {
                Text(language.text("Final price is set by DiDi", "以滴滴实际价格为准"))
                    .font(.footnote)
                    .foregroundStyle(LioTheme.inkSecondary)
            }
            Button(fares.isEmpty ? language.text("Get an estimate", "查看估价")
                                 : language.text("Update the estimate", "重新估价")) { start(.estimate) }
                .buttonStyle(LioSecondaryButtonStyle())
                .accessibilityIdentifier("lio.taxi.estimate")
                .disabled(route == nil || requestPending)
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .padding(LioTheme.Spacing.md)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
    }

    private var missingEndpoint: String {
        if pickup.needsNewDestination {
            return language.text("Choose a new destination after switching pickup.", "起点已切换，请重新选择终点。")
        }
        if endpoints.destination == nil { return language.text("Choose a destination.", "请选择终点。") }
        if pickup.pending != nil { return language.text("Waiting for your location…", "正在等待定位…") }
        return language.text("Choose a pickup point to continue.", "请选择起点。")
    }

    private var rideActions: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            if requestPending { ProgressView(language.text("Getting ride details…", "正在获取打车信息…")) }
            if let failure, !LioStateKind.redesignEnabled {
                HStack {
                    Text(failure.message).font(.subheadline)
                    Spacer(minLength: 8)
                    retryRide(failure)
                }
            }
            if route == nil {
                Text(missingEndpoint)
                    .font(.footnote)
                    .foregroundStyle(LioTheme.inkSecondary)
                    .accessibilityIdentifier("lio.taxi.handoff-reason")
            }
            let actions = typeSize.isAccessibilitySize
                ? AnyLayout(VStackLayout(spacing: LioTheme.Spacing.xs))
                : AnyLayout(HStackLayout(spacing: LioTheme.Spacing.xs))
            actions {
                if let destination = endpoints.destination, destination.addressZH != nil {
                    Button(language.text("Show the driver", "给司机看")) { driverPlace = destination }
                        .buttonStyle(LioSecondaryButtonStyle(fullWidth: typeSize.isAccessibilitySize))
                        .accessibilityIdentifier("lio.taxi.driver")
                }
                Button(language.text("Open in DiDi", "在滴滴打开")) { start(.handoff) }
                    .buttonStyle(LioPrimaryButtonStyle())
                    .accessibilityIdentifier("lio.taxi.handoff")
                    .disabled(route == nil || requestPending)
            }
        }
        .padding(.horizontal, LioTheme.Spacing.md)
        .padding(.vertical, LioTheme.Spacing.sm)
        .background(LioTheme.paper)
        .overlay(alignment: .top) {
            Rectangle().fill(LioTheme.hairline).frame(height: LioTheme.outlineWidth).accessibilityHidden(true)
        }
    }

    private func record(_ place: LioTaxiPlace) {
        guard let recentStore else { return }
        do {
            recent = try recentStore.record(place)
            recentNotice = nil
        } catch {
            recentNotice = language.text("Couldn’t save to recent places.", "暂时无法保存到最近地点。")
        }
    }

    private func start(_ action: Action) {
        guard let route else { return }
        requests.start(action, route: route)
    }

    private func openInitialDestination() {
        guard opensDestinationPicker, !openedPicker else { return }
        openedPicker = true
        sheet = .destination
    }

    @ViewBuilder private var pickupStatus: some View {
        switch pickup.phase {
        case .locating:
            Text(endpoints.destination == nil
                 ? language.text("You can choose a destination now.", "可以直接选择终点。")
                 : language.text("You can also choose a pickup point manually.", "也可以手动选择起点。"))
                .accessibilityIdentifier("lio.taxi.locating")
        case .needsConsent:
            Text(language.text("Choose a pickup point, or use your location.", "请选择起点，或使用你的位置。"))
                .foregroundStyle(LioTheme.inkSecondary)
            LioLocationConsentButton(language: language, allowed: useCurrentLocation)
        case .unavailable, .empty:
            if case .unavailable(let previous) = pickup.phase {
                Text(previous == nil ? message(LioTaxiFailure.locationDenied)
                     : language.text("Location unavailable. Your selected pickup is unchanged.", "定位不可用，已保留手选起点。"))
                    .foregroundStyle(LioTheme.inkSecondary)
            }
            Button(action: useCurrentLocation) {
                Label(language.text("Try location again", "重新定位"), systemImage: "location")
                    .frame(minHeight: 44)
            }
            .accessibilityIdentifier("lio.taxi.pickup.retry")
        case .initial, .selected:
            EmptyView()
        }
    }

    private var mainlandPreviewBanner: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            if let city = activePreviewCity {
                Text(language.text(
                    "Preview mode: \(city.title(language)). Switch cities or pick any address in China.",
                    "体验模式：\(city.title(language))。可切换城市或手动选择中国大陆地点。"))
                    .font(.subheadline)
                    .foregroundStyle(LioTheme.ink)
                    .fixedSize(horizontal: false, vertical: true)
                    .accessibilityIdentifier("lio.taxi.preview.active")
            } else {
                Text(language.text(
                    "DiDi rides cover mainland China. Switch to Beijing or Shanghai below to try fare estimates and the driver card.",
                    "滴滴打车覆盖中国大陆。点击下方一键切换北京或上海体验模式，即可查看车费预估和司机出示卡。"))
                    .font(.subheadline)
                    .foregroundStyle(LioTheme.ink)
                    .fixedSize(horizontal: false, vertical: true)
                    .accessibilityIdentifier("lio.taxi.outside-mainland")
            }
            HStack(spacing: 8) {
                ForEach(LioMainlandPreviewCity.allCases) { city in
                    Button(city.buttonTitle(language)) {
                        applyPreviewCity(city)
                    }
                    .buttonStyle(.borderedProminent)
                    .tint(LioTheme.vermilion)
                    .frame(minHeight: 44)
                    .accessibilityIdentifier("lio.taxi.preview.\(city.rawValue)")
                }
            }
        }
        .padding(LioTheme.Spacing.md)
        .frame(maxWidth: .infinity, alignment: .leading)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
    }

    private func applyPreviewCity(_ city: LioMainlandPreviewCity) {
        retireRouteRequest()
        pickup.choose(city.pickupPlace)
        pickup.chooseDestination()
        destination = city.sampleDestination
        activePreviewCity = city
        outsideMainlandNotice = false
    }

    private func useCurrentLocation() {
        guard scenePhase != .background,
              pickup.begin(consent: locationConsent, isCurrent: sessionIsCurrent) else { return }
        retireRouteRequest()
    }

    private func retireLocation() {
        retireRouteRequest()
        if pickup.invalidateLocation(consent: locationConsent, candidates: tripPlaces) {
            destination = nil
            driverPlace = nil
        }
    }

    private func retireRouteRequest() {
        preview.retire()
        requests.retire()
        failure = nil
        fares = []
    }

    private func isCurrent(_ operation: LioTaxiRequestState.Operation) -> Bool {
        !Task.isCancelled && endpoints.accepts(operation, in: requests)
    }

    private func perform(_ operation: LioTaxiRequestState.Operation) async {
        guard isCurrent(operation) else { return }
        failure = nil
        do {
            switch operation.action {
            case .estimate:
                let result = try await service.estimate(operation.route)
                guard isCurrent(operation) else { return }
                fares = result
            case .handoff:
                let link = try await service.rideLink(operation.route)
                guard isCurrent(operation) else { return }
                guard UIApplication.shared.applicationState == .active else {
                    requests.retire()
                    return
                }
                let opened = try await service.openRideLink(link)
                guard isCurrent(operation) else { return }
                // DiDi isn't installed: go straight to the App Store (#1451); other ways stay in the help sheet.
                if !opened { service.openAppStore() }
            }
        } catch is CancellationError {
            if isCurrent(operation) { requests.retire() }
            return
        } catch {
            guard isCurrent(operation) else { return }
            if (error as? LioTaxiFailure) == .outOfService {
                outsideMainlandNotice = true
            }
            failure = RequestFailure(action: operation.action, message: message(error), kind: .init(failure: error))
        }
        requests.retire()
    }

    private func retryRide(_ failure: RequestFailure) -> some View {
        Button(language.text("Try again", "重试")) { start(failure.action) }
            .frame(minHeight: 44)
            .disabled(route == nil || requestPending)
    }

    private func message(_ error: Error) -> String {
        if LioToolOffline.matches(error) { return LioToolOffline.message(language) }
        return switch error as? LioTaxiFailure {
        case .locationDenied:
            language.text("Location is unavailable. Choose a pickup point.", "无法使用定位，请手动选择起点。")
        case .outOfService:
            language.text("Rides aren’t available in this area.", "这个区域暂不提供打车服务。")
        case .rateLimited:
            language.text("Too many requests. Try again in a moment.", "请求过于频繁，请稍后重试。")
        case .quotaExceeded:
            language.text("You’ve reached today’s limit.", "已达到今天的使用上限。")
        case .coordinateUnverified:
            language.text("Choose a more specific pickup or destination.", "请选择更具体的起点或终点。")
        case .signInRequired:
            language.text("Sign in again, then try again.", "请重新登录后重试。")
        case .notEnabled:
            language.ride("Ride isn’t available for this account.", "此账号暂未开通打车。")
        case .timedOut:
            language.text("DiDi took too long. Try again.", "滴滴响应超时，请重试。")
        case .queryTooLong:
            language.text("Use a shorter name.", "请输入更短的地点名称。")
        case .unavailable, nil:
            language.ride("Ride details aren’t available right now. Try again.", "暂时无法获取打车信息，请重试。")
        }
    }

    private var guide: some View {
        NavigationStack {
            ScrollView {
                VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
                    LioStepCard(step: 1, symbol: "globe",
                                text: language.text("In DiDi settings, switch the app language to English.",
                                                    "在滴滴设置中把语言切换到英文。"))
                    LioStepCard(step: 2, symbol: "creditcard",
                                text: language.text("In DiDi payment settings, add your international card and check that it is accepted.",
                                                    "在滴滴的支付设置中添加境外银行卡，并确认是否可用。"))
                    LioStepCard(step: 3, symbol: "app.badge",
                                text: language.text("In Alipay, search for the DiDi mini program and choose your ride there.",
                                                    "在支付宝搜索滴滴小程序，可在小程序里打车。"))
                }
                .padding(LioTheme.Spacing.md)
            }
            .background(LioTheme.paper)
            .navigationTitle(language.ride("Ride guide", "打车指南"))
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .topBarTrailing) {
                    Button(language.text("Done", "完成")) { sheet = nil }
                }
            }
        }
    }
}

/// Both shortcuts request consent before changing a manual pickup.
private struct LioTaxiLocationButton<Content: View>: View {
    let language: LioLanguage
    let locating: Bool
    let action: () -> Void
    @ViewBuilder let label: () -> Content
    @Environment(\.lioLocationConsent) private var locationConsent
    @Environment(\.lioConsentSessionIsCurrent) private var sessionIsCurrent
    @State private var asksForLocation = false

    var body: some View {
        Button {
            guard !locating, sessionIsCurrent() else { return }
            if locationConsent?.allowed == false { asksForLocation = true }
            else { action() }
        } label: {
            label()
        }
        .disabled(locating || !sessionIsCurrent())
        .sheet(isPresented: $asksForLocation) {
            if let locationConsent {
                LioLocationConsentSheet(language: language, allow: {
                    asksForLocation = false
                    if sessionIsCurrent(), locationConsent.allow() { action() }
                }, decline: { asksForLocation = false })
            }
        }
    }
}

private struct LioTaxiPlacePicker: View {
    let language: LioLanguage
    let destination: Bool
    let tripPlaces: [LioTaxiPlace]
    let recent: [LioTaxiPlace]
    let near: LioTaxiPlace.Coordinate?
    var pickupAddress: String? = nil
    let search: @MainActor (LioTaxiSearchQuery) async throws -> [LioTaxiPlace]
    let locating: Bool
    let useCurrentLocation: () -> Void
    var initialQuery = ""
    let select: (LioTaxiPlace) -> Void
    @Environment(\.dismiss) private var dismiss
    @State private var city: LioTaxiCity?
    @State private var lookup = LioTaxiPickerSearch()
    @State private var filled = false

    private var detectedUnsupportedCity: String? {
        guard city == nil, let key = LioNearbyCityParser.confirmedCityKey(city: nil, address: pickupAddress),
              LioTaxiCity(rawValue: key) == nil else { return nil }
        return LioTripsCityResolver.displayName(for: key, fallback: key, language: language)
    }

    private var searchPlaceholder: String {
        if let city {
            return language.text("Place name, e.g. \(city.exampleZH)", "地点名，例如\(city.exampleZH)")
        }
        return LioTaxiCityConfirmation.confirmCityPrompt(language)
    }

    var body: some View {
        let request = lookup.pending
        List {
            if !destination {
                Section {
                    LioTaxiLocationButton(language: language, locating: locating, action: useCurrentLocation) {
                        Label(language.text("Current location", "当前位置"), systemImage: "location.fill")
                            .font(.headline)
                            .frame(minHeight: 44)
                    }
                    .accessibilityIdentifier("lio.taxi.pickup.current")
                }
            }
            Section {
                Picker(language.text("City", "城市"), selection: Binding(
                    get: { city },
                    set: { chosen in
                        city = chosen
                        lookup.clear()
                    }
                )) {
                    Text(LioTaxiCityConfirmation.chooseCityLabel(language)).tag(LioTaxiCity?.none)
                    ForEach(LioTaxiCity.allCases) { option in
                        Text(option.name(in: language)).tag(LioTaxiCity?.some(option))
                    }
                }
                .accessibilityIdentifier("lio.taxi.search-city")
                if let unsupported = detectedUnsupportedCity {
                    Text(LioTaxiCityConfirmation.unsupportedDetectedCityNotice(detectedCity: unsupported, language))
                        .font(.footnote)
                        .foregroundStyle(LioTheme.inkSecondary)
                        .fixedSize(horizontal: false, vertical: true)
                        .accessibilityIdentifier("lio.taxi.unsupported-city-notice")
                } else if city == nil {
                    Text(LioTaxiCityConfirmation.confirmCityPrompt(language))
                        .font(.footnote)
                        .foregroundStyle(LioTheme.inkSecondary)
                        .fixedSize(horizontal: false, vertical: true)
                        .accessibilityIdentifier("lio.taxi.confirm-city-notice")
                }
                TextField(searchPlaceholder,
                          text: Binding(get: { lookup.text }, set: { editQuery($0) }))
                    .submitLabel(.search)
                    .onSubmit(submit)
                    .accessibilityIdentifier("lio.taxi.search-field")
                Button(language.text("Search", "搜索"), action: submit)
                    .disabled(city == nil || lookup.text.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty || request != nil)
                // #1789: a place shared from a map or social app; LioSharedPlace reads it before searching.
                if LioSharedPlace.enabledInBuild {
                    HStack {
                        Text(language.text("Shared a place from a map app? Paste it here.", "从地图 App 分享了地点？粘贴到这里。"))
                            .font(.subheadline).foregroundStyle(LioTheme.inkSecondary)
                        Spacer()
                        PasteButton(payloadType: String.self) { strings in
                            Task { @MainActor in
                                guard let shared = strings.first, lookup.pending == nil else { return }
                                editQuery(shared)
                                submit()
                            }
                        }
                        .labelStyle(.iconOnly)
                        .accessibilityIdentifier("lio.taxi.paste-share")
                    }
                }
                if request != nil { ProgressView(language.text("Searching…", "正在搜索…")) }
                if let searchNotice = lookup.notice {
                    if LioStateKind.redesignEnabled {
                        LioStateView(kind: searchNotice.kind, title: searchNotice.text, identifier: "lio.taxi.search-notice")
                    } else {
                        Label(searchNotice.text, systemImage: "magnifyingglass")
                            .foregroundStyle(LioTheme.inkSecondary)
                            .accessibilityIdentifier("lio.taxi.search-notice")
                    }
                }
                rows(lookup.matches, identifier: "lio.taxi.search-row", searchID: lookup.resultID)
            } header: {
                Text(language.text("Search for a place", "搜索地点"))
            }
            Section(language.text("My trip", "我的行程")) {
                if tripPlaces.isEmpty { Text(language.text("No places from your trip.", "当前行程暂无可选地点。")) }
                rows(tripPlaces, identifier: "lio.taxi.trip-row")
            }
            if destination {
                Section(language.text("Recent", "最近")) {
                    if recent.isEmpty { Text(language.text("No recent destinations.", "暂无最近终点。")) }
                    rows(recent, identifier: "lio.taxi.recent-row")
                }
            }
        }
        .lioPage()
        .onAppear {
            guard !filled else { return }
            filled = true
            if city == nil, let confirmed = LioTaxiCityConfirmation.confirmedFromAddress(pickupAddress) {
                city = confirmed
            }
            if lookup.text.isEmpty { editQuery(initialQuery) }
        }
        .navigationTitle(destination ? language.text("Choose a destination", "选择终点")
                                     : language.text("Choose a pickup point", "选择起点"))
        .navigationBarTitleDisplayMode(.inline)
        .toolbar {
            ToolbarItem(placement: .topBarTrailing) {
                Button(language.text("Cancel", "取消")) { dismiss() }
            }
        }
        .task(id: request?.id) {
            guard let request, lookup.pending?.id == request.id, !Task.isCancelled else { return }
            let result: Result<[LioTaxiPlace], any Error>
            do { result = .success(try await search(request.query)) }
            catch { result = .failure(error) }
            guard !Task.isCancelled else { return }
            lookup.finish(request, result: result, language: language)
        }
    }

    private func editQuery(_ text: String) {
        lookup.text = text
    }

    private func submit() {
        guard lookup.pending == nil else { return }
        var target = city, place: LioTaxiPlace.Coordinate?
        switch LioSharedPlace.enabledInBuild ? LioSharedPlace.read(lookup.text) : nil {
        case .place(let shared)?:
            editQuery(shared.name)
            if let named = shared.city { target = named; city = named }
            place = shared.coordinate
        case .unreadable(let source)?:
            lookup.unreadable(LioSharedPlace.unreadableNotice(source, language: language))
            return
        case nil:
            break
        }
        guard let confirmedCity = LioTaxiCityConfirmation.resolvedCity(explicitSelection: city, sharedCity: target) else {
            lookup.unreadable(LioTaxiCityConfirmation.confirmCityPrompt(language))
            return
        }
        let bias = LioSharedPlace.searchBias(shared: place, pickup: near, city: confirmedCity)
        if lookup.submit(city: confirmedCity, near: bias, english: language == .english) { city = confirmedCity }
    }

    private func rows(_ places: [LioTaxiPlace], identifier: String, searchID: UUID? = nil) -> some View {
        ForEach(places) { place in
            Button {
                if let searchID, lookup.resultID != searchID { return }
                select(place)
            } label: {
                VStack(alignment: .leading, spacing: 4) {
                    Text(place.name(in: language)).foregroundStyle(LioTheme.ink)
                    if let secondary = place.secondaryName(in: language) {
                        Text(secondary).font(.subheadline).foregroundStyle(LioTheme.inkSecondary)
                    }
                    if let address = place.address(in: language) {
                        Text(address).font(.subheadline).foregroundStyle(LioTheme.inkSecondary)
                    }
                }
                .frame(minHeight: 44)
            }
            .accessibilityIdentifier(identifier)
        }
    }
}

/// Full-screen Chinese name and address for a driver; also used by hotel search (#1510).
struct LioTaxiDriverCard: View {
    let language: LioLanguage
    let place: LioTaxiPlace

    var body: some View {
        LioDriverSign(language: language, nameZH: place.nameZH, nameEN: place.nameEN, addressZH: place.addressZH,
                      identifierPrefix: "lio.taxi.driver-card")
    }
}
#endif

/// Editing or changing city retires both the request and its visible output.
/// Identical queries submitted again must not accept a previous reply.
struct LioTaxiPickerSearch {
    struct Request {
        let id = UUID()
        let query: LioTaxiSearchQuery
    }

    var text = "" {
        didSet { if text != oldValue { clear() } }
    }
    private(set) var pending: Request?
    private(set) var matches: [LioTaxiPlace] = []
    private(set) var resultID: UUID?
    private(set) var notice: (kind: LioStateKind, text: String)?

    mutating func clear() {
        pending = nil
        matches = []
        resultID = nil
        notice = nil
    }

    mutating func unreadable(_ message: String) {
        clear()
        notice = (.empty, message)
    }

    @discardableResult
    mutating func submit(city: LioTaxiCity, near: LioTaxiPlace.Coordinate?, english: Bool) -> Bool {
        let query = LioTaxiSearchQuery(text: text, city: city, near: near, english: english)
        guard pending == nil, !query.text.isEmpty else { return false }
        clear()
        pending = Request(query: query)
        return true
    }

    mutating func finish(_ request: Request, result: Result<[LioTaxiPlace], any Error>, language: LioLanguage) {
        guard pending?.id == request.id else { return }
        pending = nil
        switch result {
        case .success(let places) where places.isEmpty:
            notice = (.empty, LioTaxiSearchNotice.noMatches(for: request.query, language: language))
        case .success(let places):
            matches = places
            resultID = request.id
        case .failure(is CancellationError):
            break
        case .failure(let error):
            notice = (.init(failure: error), LioTaxiSearchNotice.failure(error, language: language))
        }
    }
}
