#if os(iOS)
import SwiftUI

struct LioTripHeroPresentation<LegacyHeader: View, NowCard: View>: View {
    let language: LioLanguage
    let list: LioTripChecklist
    let model: LioTripHomeModel
    let phaseSymbol: String
    /// #2693: nothing sits above the header, so its photo runs up under the navigation bar.
    var photoOnTop = false
    let isHomeVisible: Bool
    @ViewBuilder let legacyHeader: () -> LegacyHeader
    @ViewBuilder let nowCard: () -> NowCard

    @Environment(LioRouter.self) private var router: LioRouter?
    @Environment(\.scenePhase) private var scenePhase
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @State private var headerOnScreen = false
    @State private var displayedGreeting: Arrival?

    private struct Arrival: Equatable {
        let profileStartedAt: Date?
        let planID: String?
    }

    private var arrival: Arrival? {
        guard list.phase == .arrivalDay, isHomeVisible, headerOnScreen, scenePhase == .active,
              router == nil || router?.tab == .trips else { return nil }
        return Arrival(profileStartedAt: model.profile?.startedAt, planID: list.plan?.tripID)
    }

    var body: some View {
        let city = model.profile?.cityID.flatMap(LioMetroCity.named)
        let arrival = arrival
        let showsGreeting = arrival != nil && displayedGreeting == arrival
        VStack(alignment: .leading, spacing: LioTheme.Spacing.lg) {
            ZStack {
                Group {
                    if let city, let cover = LioTripHeroHeader.cover(city: city.id) {
                        LioTripHeroHeader(city: city, cover: cover, language: language, list: list, phaseSymbol: phaseSymbol,
                                          photoOnTop: photoOnTop)
                            .padding(.horizontal, -LioTheme.Spacing.gutter)
                    } else {
                        legacyHeader()
                    }
                }
                .accessibilityHidden(showsGreeting)
                if showsGreeting {
                    LioTripArrivalGreeting(city: city, language: language)
                        .transition(reduceMotion ? .identity : .opacity)
                }
            }
            .lioOnScreenChange { headerOnScreen = $0 }
            nowCard()
                .offset(y: showsGreeting && !reduceMotion ? LioTheme.Spacing.sm : 0)
                .animation(LioTheme.Motion.animation(LioTheme.Motion.enter, reduceMotion: reduceMotion), value: showsGreeting)
        }
        .task(id: arrival) {
            guard let arrival, !Task.isCancelled else { return }
            if displayedGreeting != arrival {
                guard model.claimArrivalGreeting(phase: list.phase, planID: arrival.planID) else { return }
                displayedGreeting = arrival
            }
            do {
                try await Task.sleep(for: LioTripArrivalGreeting.hold)
            } catch {
                return
            }
            guard !Task.isCancelled else { return }
            withAnimation(LioTheme.Motion.animation(LioTheme.Motion.change, reduceMotion: reduceMotion)) {
                if displayedGreeting == arrival { displayedGreeting = nil }
            }
        }
    }
}

struct LioTripHeroHeader: View {
    let city: LioMetroCity
    let cover: Image
    let language: LioLanguage
    let list: LioTripChecklist
    let phaseSymbol: String
    var photoOnTop = false
    @Environment(\.dynamicTypeSize) private var typeSize

    private static let imageHeight: CGFloat = 200

    var body: some View {
        Group {
            if typeSize >= .xxLarge {
                VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
                    photo
                    caption(overPhoto: false)
                        .padding(.horizontal, LioTheme.Spacing.gutter)
                }
            } else {
                photo.overlay(alignment: .bottom) {
                    caption(overPhoto: true)
                        .padding(.horizontal, LioTheme.Spacing.gutter)
                        .padding(.bottom, LioTheme.Spacing.xs)
                }
            }
        }
        .accessibilityElement(children: .combine)
        .accessibilityIdentifier("lio.trip-home.header")
    }

    private var photo: some View {
        GeometryReader { proxy in
            // #2693: up to the top of the screen, stretching when pulled down; while the page scrolls up its top edge
            // stays at the screen top until the header leaves it, so the picture trims slightly from above.
            let above = photoOnTop ? max(0, proxy.frame(in: .global).minY) : 0
            cover.resizable().scaledToFill()
                .frame(width: proxy.size.width, height: proxy.size.height + above)
                .clipped()
                .contentShape(Rectangle())
                .overlay(alignment: .bottom) {
                    LioTheme.photoScrim.frame(height: proxy.size.height * LioTheme.photoScrimHeightRatio)
                }
                .overlay(alignment: .top) {
                    // The status bar and the bar's buttons sit on a paper wash that fades into the photo, so they
                    // read in light and dark mode whatever the picture is.
                    if above > 0 {
                        LinearGradient(stops: [.init(color: LioTheme.paper.opacity(0.9), location: 0),
                                               .init(color: LioTheme.paper.opacity(0.75), location: 0.55),
                                               .init(color: LioTheme.paper.opacity(0), location: 1)],
                                       startPoint: .top, endPoint: .bottom)
                            .frame(height: above + LioTheme.Spacing.xl)
                    }
                }
                .clipShape(UnevenRoundedRectangle(bottomLeadingRadius: LioTheme.Radius.hero,
                                                  bottomTrailingRadius: LioTheme.Radius.hero))
                .offset(y: -above)
        }
        .frame(height: Self.imageHeight)
        .contentShape(Rectangle())
        .allowsHitTesting(false)
        .accessibilityHidden(true)
    }

    @ViewBuilder private func caption(overPhoto: Bool) -> some View {
        if overPhoto {
            // #2693: the phase on one line beside the city, else on its own line under the dates; never wrapped.
            ViewThatFits(in: .horizontal) {
                HStack(alignment: .bottom, spacing: LioTheme.Spacing.xs) {
                    cityAndDate(overPhoto: true)
                    Spacer(minLength: 0)
                    phase.fixedSize()
                }
                VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                    cityAndDate(overPhoto: true)
                    phase.fixedSize(horizontal: false, vertical: true)
                }
                .frame(maxWidth: .infinity, alignment: .leading)
            }
            .frame(maxWidth: .infinity)
        } else {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                cityAndDate(overPhoto: false)
                phase
            }
            .frame(maxWidth: .infinity, alignment: .leading)
        }
    }

    private func cityAndDate(overPhoto: Bool) -> some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xxs) {
            Text(city.nameZH)
                .lioTypeface(.hanziHero, text: city.nameZH)
                .accessibilityAddTraits(.isHeader)
            if language == .english { Text(city.nameEN).lioTypeface(.secondary) }
            Text(LioTripHomeCopy.dates(arrival: list.arrival, lastDay: list.lastDay, language))
                .lioTypeface(.secondary)
        }
        .foregroundStyle(overPhoto ? LioTheme.onPhoto : LioTheme.ink)
        .fixedSize(horizontal: false, vertical: true)
    }

    @ViewBuilder private var phase: some View {
        if list.phase != .beforeTrip(daysToGo: nil) {
            Label(LioTripHomeCopy.phase(list.phase, language), systemImage: phaseSymbol)
                .lioTypeface(.secondary)
                .fontWeight(.semibold)
                .foregroundStyle(LioTheme.ink)
                .padding(.horizontal, LioTheme.Spacing.sm)
                .padding(.vertical, LioTheme.Spacing.xs)
                .background(LioTheme.surfaceSunken, in: Capsule())
                .accessibilityIdentifier("lio.trip-home.phase")
        }
    }

    static func cover(city: String) -> Image? {
        #if DEBUG
        if LioTripHomePreview.requested {
            let arguments = ProcessInfo.processInfo.arguments
            if arguments.contains("--lio-trip-home-cover-fixture") {
                return LioRedesignAssets.image(id: "fixture.ra1.placeholder")
            }
            if arguments.contains("--lio-trip-home-cover-none") { return nil }
        }
        #endif
        return LioRedesignAssets.image(id: "city.\(city).cover.wide")
    }
}

private struct LioTripArrivalGreeting: View {
    static let hold: Duration = .milliseconds(1_600)
    let city: LioMetroCity?
    let language: LioLanguage

    var body: some View {
        let welcome = LioTripHeroCopy.welcome(city, .chinese)
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            Text(welcome)
                .lioTypeface(.hanziHero, text: welcome)
            if language == .english {
                Text(LioTripHeroCopy.welcome(city, .english))
                    .lioTypeface(.displayEN)
            }
        }
        .fixedSize(horizontal: false, vertical: true)
        .foregroundStyle(LioTheme.ink)
        .padding(LioTheme.Spacing.gutter)
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .leading)
        .background(LioTheme.surface, in: RoundedRectangle(cornerRadius: LioTheme.Radius.hero))
        .accessibilityElement(children: .combine)
        .accessibilityAddTraits(.isHeader)
        .accessibilityIdentifier("lio.trip-home.arrival-greeting")
        .allowsHitTesting(false)
    }
}
#endif
