#if os(iOS)
import SwiftUI

private struct LioPassportSource: Sendable {
    let stamps: LioPassportStamps
    let savedPlans: LioSavedPlans
    let tripHome: LioTripHomeStore
}

private struct LioPassportSourceKey: EnvironmentKey {
    static let defaultValue: LioPassportSource? = nil
}

extension EnvironmentValues {
    fileprivate var lioPassportSource: LioPassportSource? {
        get { self[LioPassportSourceKey.self] }
        set { self[LioPassportSourceKey.self] = newValue }
    }

    /// The current account's store, shared by the passport, canvas and recap.
    public var lioPassportStamps: LioPassportStamps? { lioPassportSource?.stamps }
}

public extension View {
    func lioPassport(stamps: LioPassportStamps, savedPlans: LioSavedPlans, tripHome: LioTripHomeStore) -> some View {
        environment(\.lioPassportSource, LioPassportSource(stamps: stamps, savedPlans: savedPlans, tripHome: tripHome))
    }
}

struct LioPassportHeader: View {
    let language: LioLanguage
    @Environment(\.lioPassportSource) private var source
    @Environment(\.dynamicTypeSize) private var dynamicType
    @Environment(\.scenePhase) private var scenePhase
    @Environment(LioRouter.self) private var router: LioRouter?

    @State private var selectedCityID: String?
    @State private var tripCityID: String?
    @State private var savedTripCount: Int?
    @State private var arrivals: [LioPassportStamps.Stamp]?

    private struct Refresh: Equatable {
        let storeID: UUID?
        let active: Bool
    }

    private var refresh: Refresh {
        Refresh(storeID: source?.stamps.id,
                active: scenePhase == .active && (router?.tab ?? .me) == .me)
    }

    var body: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.lg) {
            identity
            preferences
            if let city = LioPassportPlaces.cities.first(where: { $0.id == (selectedCityID ?? tripCityID) })
                ?? LioPassportPlaces.cities.first {
                stampCollection(city)
            }
        }
        .padding(.vertical, LioTheme.Spacing.md)
        .task(id: refresh) {
            guard refresh.active else { return }
            readPassport()
        }
    }

    private var identity: some View {
        HStack(spacing: LioTheme.Spacing.sm) {
            Text(language.text("T", "旅"))
                .lioTypeface(.cardTitle)
                .foregroundStyle(LioTheme.onVermilion)
                .frame(width: 44, height: 44)
                .background(LioTheme.vermilion, in: Circle())
                .accessibilityHidden(true)
            VStack(alignment: .leading, spacing: LioTheme.Spacing.xxs) {
                Text(language.text("Traveller’s passport", "旅行者的护照"))
                    .lioTypeface(language == .chinese ? .hanziTitle : .displayEN)
                    .accessibilityAddTraits(.isHeader)
                    .accessibilityIdentifier("lio.me.passport")
                if source?.stamps.current == true, let savedTripCount {
                    Text(language.text(
                        savedTripCount == 1 ? "Traveller · 1 trip with Lio" : "Traveller · \(savedTripCount) trips with Lio",
                        "旅行者 · 与 Lio 的 \(savedTripCount) 趟旅程"))
                        .lioTypeface(.meta)
                        .foregroundStyle(LioTheme.inkSecondary)
                }
            }
        }
        .foregroundStyle(LioTheme.ink)
    }

    private var preferences: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            Text(language.text("How Lio sees you", "Lio 眼中的你"))
                .lioTypeface(.kicker)
                .accessibilityAddTraits(.isHeader)
            // The current Profile page has no saved preference fields.
            Text(language.text("Tell Lio what you like when you travel.", "和 Lio 聊聊你的出行偏好。"))
                .lioTypeface(.secondary)
                .foregroundStyle(LioTheme.inkSecondary)
        }
        .foregroundStyle(LioTheme.ink)
    }

    private func stampCollection(_ city: LioPassportPlaces.City) -> some View {
        let recorded = source?.stamps.current == false ? nil : arrivals
        let arrived = Set((recorded ?? []).filter { $0.city == city.id }.map(\.placeKey))
        let displayedCount = city.stops.count { arrived.contains($0.id) }
        let title = language.text("Stamps · \(city.name.name(language))", "集章 · \(city.name.name(language))")
        let columns = Array(repeating: GridItem(.flexible(), spacing: LioTheme.Spacing.xs, alignment: .top),
                            count: dynamicType.isAccessibilitySize ? 2 : 4)
        return VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            Menu {
                ForEach(LioPassportPlaces.cities) { option in
                    Button { selectedCityID = option.id } label: {
                        if city.id == option.id {
                            Label(option.name.name(language), systemImage: "checkmark")
                        } else {
                            Text(option.name.name(language))
                        }
                    }
                }
            } label: {
                HStack(spacing: LioTheme.Spacing.xxs) {
                    Text(recorded == nil && source != nil ? title : "\(title) \(displayedCount) / \(city.stops.count)")
                    Image(systemName: "chevron.down").accessibilityHidden(true)
                }
                .lioTypeface(.kicker)
                .foregroundStyle(LioTheme.ink)
                .frame(minHeight: 44)
                .contentShape(Rectangle())
            }
            .accessibilityHint(language.text("Select a city", "选择城市"))

            if recorded == nil && source != nil {
                Text(language.text("Stamps are unavailable right now.", "暂时无法读取集章。"))
                    .lioTypeface(.secondary)
                    .foregroundStyle(LioTheme.inkSecondary)
            } else {
                LazyVGrid(columns: columns, alignment: .leading, spacing: LioTheme.Spacing.sm) {
                    ForEach(city.stops) { stop in
                        let collected = arrived.contains(stop.id)
                        let status = collected ? language.text("Visited", "已到") : language.text("Available", "待集章")
                        VStack(spacing: LioTheme.Spacing.xxs) {
                            LioSeal(collected ? "到此" : "待", style: collected ? .outline : .pending,
                                    size: .small, accessibilityLabel: status)
                                .accessibilityHidden(true)
                            Text(stop.name(language))
                                .lioTypeface(.meta)
                                .foregroundStyle(LioTheme.ink)
                                .multilineTextAlignment(.center)
                                .fixedSize(horizontal: false, vertical: true)
                        }
                        .frame(maxWidth: .infinity)
                        .accessibilityElement(children: .ignore)
                        .accessibilityLabel(stop.name(language))
                        .accessibilityValue(status)
                    }
                }
            }
        }
    }

    private func readPassport() {
        guard let source, source.stamps.current else {
            tripCityID = nil
            savedTripCount = nil
            arrivals = nil
            return
        }
        // These two sections depend independently on existing stores, so an unreadable source does not hide the others.
        do { savedTripCount = try source.savedPlans.load().count } catch { savedTripCount = nil }
        do { tripCityID = try source.tripHome.load().profile?.cityID } catch { tripCityID = nil }
        do { arrivals = try source.stamps.load() } catch { arrivals = nil }
    }
}
#endif
