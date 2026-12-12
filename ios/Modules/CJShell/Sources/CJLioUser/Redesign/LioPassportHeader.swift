#if os(iOS)
import SwiftUI

private struct LioPassportStampsKey: EnvironmentKey {
    static let defaultValue: LioPassportStamps? = nil
}

extension EnvironmentValues {
    /// The current account's store, shared by the passport, canvas and recap.
    public fileprivate(set) var lioPassportStamps: LioPassportStamps? {
        get { self[LioPassportStampsKey.self] }
        set { self[LioPassportStampsKey.self] = newValue }
    }
}

public extension View {
    func lioPassport(stamps: LioPassportStamps) -> some View {
        environment(\.lioPassportStamps, stamps)
    }
}

struct LioPassportHeader: View {
    let language: LioLanguage
    @Environment(\.lioPassportStamps) private var source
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
        Refresh(storeID: source?.id,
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
                // §7.14 meta line (#2683): always there; the trip count only once this account's trips are read.
                Group {
                    if source?.current == true, let savedTripCount {
                        Text(language.text(
                            savedTripCount == 1 ? "Traveller · 1 trip with Lio" : "Traveller · \(savedTripCount) trips with Lio",
                            "旅行者 · 与 Lio 的 \(savedTripCount) 趟旅程"))
                    } else {
                        Text(language.text("Traveller", "旅行者"))
                    }
                }
                .lioTypeface(.meta)
                .foregroundStyle(LioTheme.inkSecondary)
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
        let recorded = source?.current == false ? nil : arrivals
        let arrived = Set((recorded ?? []).filter { $0.city == city.id }.map(\.placeKey))
        let displayedCount = city.stops.count { arrived.contains($0.id) }
        let title = language.text("Stamps · \(city.name.name(language))", "集章 · \(city.name.name(language))")
        let progress = recorded == nil && source != nil ? nil : "\(displayedCount) / \(city.stops.count)"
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
                    Text(title)
                        .lineLimit(nil)
                        .fixedSize(horizontal: false, vertical: true)
                        .multilineTextAlignment(.leading)
                    if let progress {
                        Text(progress).fixedSize()
                    }
                    Image(systemName: "chevron.down").accessibilityHidden(true)
                }
                .lioTypeface(.kicker)
                .foregroundStyle(LioTheme.ink)
                .frame(minHeight: 44)
                .contentShape(Rectangle())
            }
            .fixedSize(horizontal: false, vertical: true)
            .accessibilityLabel(progress.map { "\(title) \($0)" } ?? title)
            .accessibilityHint(language.text("Select a city", "选择城市"))

            if recorded == nil && source != nil {
                Text(language.text("Stamps are unavailable right now.", "暂时看不了集章。"))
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
                            // G4 (#2683): the Chinese name on top; in English the English one under it, shrunk to fit
                            // rather than broken inside a word.
                            Text(stop.nameZH)
                                .lioTypeface(.secondary)
                                .fontWeight(.semibold)
                                .foregroundStyle(LioTheme.ink)
                                .multilineTextAlignment(.center)
                                .fixedSize(horizontal: false, vertical: true)
                            if language == .english {
                                Text(stop.nameEN)
                                    // One word ("Nanluoguxiang") shrinks on one line; several words wrap at spaces.
                                    // The scale factor sits inside lioTypeface, whose own factor would win otherwise.
                                    .minimumScaleFactor(0.7)
                                    // R1 (#2782): at accessibility sizes no limit, so a long word wraps rather than ends in "…".
                                    .lineLimit(dynamicType.isAccessibilitySize ? nil : (stop.nameEN.contains(" ") ? 2 : 1))
                                    .lioTypeface(.meta)
                                    .foregroundStyle(LioTheme.inkSecondary)
                                    .multilineTextAlignment(.center)
                            }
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
        guard let source, source.current else {
            tripCityID = nil
            savedTripCount = nil
            arrivals = nil
            return
        }
        // These records can fail independently after the shared account scope is verified.
        do { savedTripCount = try source.savedTripCount() } catch { savedTripCount = nil }
        do { tripCityID = try source.tripCityID() } catch { tripCityID = nil }
        do { arrivals = try source.load() } catch { arrivals = nil }
    }
}
#endif
