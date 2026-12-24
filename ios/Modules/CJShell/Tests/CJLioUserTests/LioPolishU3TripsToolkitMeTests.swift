import Foundation
import SwiftUI
import Testing
@testable import CJLioUser

/// Wave U3 unit tests (Refs #3643):
/// 1. `LioLiveJourneyHeroModel`: stay countdown ring progress clamping, rollover labels, `minutesUntil` & formatting.
/// 2. `LioFlightyTransitModel`: progress clamping `[0, 1]` (incl. NaN/inf), amber delay/cross-day alerts,
///    pulse gating (Reduce Motion / background), honest flight vs rail inference.
/// 3. `LioShowCardBrightnessController`: gentle `0.85` boost, never dims higher brightness, restores on exit /
///    backgrounding / `restoreAll()`, re-applies on foreground return, nested token idempotency.
/// 4. `LioSealCelebrationMetrics`, `LioMemoryCapsuleMotion`, and `LioPicksCarouselMotion`: Reduce Motion contracts.
/// 5. WCAG AA (`>= 4.5:1`) contrast across Light & Dark modes for hero & transit palettes over elevated cards.
/// 6. Source-level zero-regression checks for Trips, Toolkit Picks, Show Card, and Me identifiers & red lines.
struct LioPolishU3TripsToolkitMeTests {
    private static var sourcesURL: URL {
        URL(fileURLWithPath: #filePath)
            .deletingLastPathComponent() // CJLioUserTests
            .deletingLastPathComponent() // Tests
            .deletingLastPathComponent() // CJShell
            .appendingPathComponent("Sources/CJLioUser")
    }

    private func loadSource(_ relativePath: String) throws -> String {
        try String(contentsOf: Self.sourcesURL.appendingPathComponent(relativePath), encoding: .utf8)
    }

    private static func blend(_ foreground: UInt32, alpha: Double, over background: UInt32) -> UInt32 {
        func channel(_ color: UInt32, shift: UInt32) -> Double {
            Double((color >> shift) & 0xFF)
        }
        let r = UInt32((channel(foreground, shift: 16) * alpha + channel(background, shift: 16) * (1 - alpha)).rounded())
        let g = UInt32((channel(foreground, shift: 8) * alpha + channel(background, shift: 8) * (1 - alpha)).rounded())
        let b = UInt32((channel(foreground, shift: 0) * alpha + channel(background, shift: 0) * (1 - alpha)).rounded())
        return (min(r, 255) << 16) | (min(g, 255) << 8) | min(b, 255)
    }

    private static func contrast(_ first: UInt32, _ second: UInt32) -> Double {
        func luminance(_ color: UInt32) -> Double {
            let channels = [(color >> 16) & 0xFF, (color >> 8) & 0xFF, color & 0xFF].map { raw -> Double in
                let value = Double(raw) / 255
                return value <= 0.04045 ? value / 12.92 : pow((value + 0.055) / 1.055, 2.4)
            }
            return 0.2126 * channels[0] + 0.7152 * channels[1] + 0.0722 * channels[2]
        }
        let (a, b) = (luminance(first), luminance(second))
        return (max(a, b) + 0.05) / (min(a, b) + 0.05)
    }

    // MARK: - 1. Live Journey Hero

    @Test func liveJourneyHeroRingProgressAndLabelsAcrossUrgencies() throws {
        let arrival = try #require(LioArrivalDay("2026-12-01"))

        let upcoming = LioVisaStayCountdownState.compute(
            arrivalDay: arrival,
            policy: .transit240h,
            today: try #require(LioArrivalDay("2026-11-28"))
        )
        let upcomingModel = LioLiveJourneyHeroModel.make(
            cityName: "Shanghai",
            dateLabel: "Dec 1 – Dec 8",
            phase: .beforeTrip(daysToGo: 3),
            stayCountdown: upcoming,
            nextStopTitle: "The Bund",
            nextStopTime: "18:00",
            nextStopMinutesAway: 45,
            hasDriverAction: true,
            hasNavigateAction: true,
            language: .english
        )
        #expect(upcomingModel.ringProgress == 1.0)
        #expect(upcomingModel.ringCenterValue == "10")
        #expect(upcomingModel.stayPolicyTag == "240h Transit")
        #expect(upcomingModel.nextStopCountdown == "In 45 min")

        let comfortable = LioVisaStayCountdownState.compute(
            arrivalDay: arrival,
            policy: .transit240h,
            today: try #require(LioArrivalDay("2026-12-05"))
        )
        let comfortableModel = LioLiveJourneyHeroModel.make(
            cityName: "上海",
            dateLabel: "12月1日 – 12月8日",
            phase: .inChina(day: 5),
            stayCountdown: comfortable,
            nextStopTitle: "外滩",
            nextStopTime: "18:00",
            nextStopMinutesAway: 75,
            hasDriverAction: true,
            hasNavigateAction: false,
            language: .chinese
        )
        #expect(abs(comfortableModel.ringProgress - 0.5) < 0.0001)
        #expect(comfortableModel.ringCenterValue == "5")
        #expect(comfortableModel.nextStopCountdown == "1 小时 15 分后")

        let overdue = LioVisaStayCountdownState.compute(
            arrivalDay: arrival,
            policy: .transit240h,
            today: try #require(LioArrivalDay("2026-12-13"))
        )
        let overdueModel = LioLiveJourneyHeroModel.make(
            cityName: nil,
            dateLabel: "Dec 1 – Dec 10",
            phase: .departureDay(day: 10),
            stayCountdown: overdue,
            nextStopTitle: nil,
            nextStopTime: "09:00",
            nextStopMinutesAway: 10,
            hasDriverAction: false,
            hasNavigateAction: false,
            language: .english
        )
        #expect(overdueModel.ringProgress == 0.0)
        #expect(overdueModel.ringCenterValue == "3")
        #expect(overdueModel.stayUrgency == .overdue)
        #expect(overdueModel.cityName == "Your China trip")
        #expect(overdueModel.nextStopCountdown == nil)

        let noStayTimer = LioLiveJourneyHeroModel.make(
            cityName: "Beijing",
            dateLabel: "Dec 10",
            phase: .inChina(day: 1),
            stayCountdown: nil,
            nextStopTitle: "Palace Museum",
            nextStopTime: "09:30",
            nextStopMinutesAway: 0,
            hasDriverAction: false,
            hasNavigateAction: true,
            language: .english
        )
        #expect(!noStayTimer.hasStayTimer)
        #expect(noStayTimer.ringProgress == 0)
        #expect(noStayTimer.ringCenterValue == "—")
        #expect(noStayTimer.nextStopCountdown == "Now")
    }

    @Test func liveJourneyHeroMinutesUntilBoundaries() throws {
        let tz = try #require(TimeZone(identifier: "Asia/Shanghai"))
        var cal = Calendar(identifier: .gregorian)
        cal.timeZone = tz
        let now = try #require(cal.date(from: DateComponents(year: 2026, month: 12, day: 25, hour: 14, minute: 30)))

        #expect(LioLiveJourneyHeroModel.minutesUntil(time: "15:15", now: now, timeZone: tz) == 45)
        #expect(LioLiveJourneyHeroModel.minutesUntil(time: "14:20", now: now, timeZone: tz) == 0)
        #expect(LioLiveJourneyHeroModel.minutesUntil(time: "14:00", now: now, timeZone: tz) == nil)
        #expect(LioLiveJourneyHeroModel.minutesUntil(time: "25:00", now: now, timeZone: tz) == nil)
        #expect(LioLiveJourneyHeroModel.minutesUntil(time: "invalid", now: now, timeZone: tz) == nil)
        #expect(LioLiveJourneyHeroModel.minutesUntil(time: nil, now: now, timeZone: tz) == nil)
        #expect(LioLiveJourneyHeroModel.formatCountdown(minutesAway: 120, time: nil, language: .english) == "In 2h")
        #expect(LioLiveJourneyHeroModel.formatCountdown(minutesAway: -5, time: nil, language: .chinese) == "就是现在")
        #expect(LioLiveJourneyHeroModel.formatCountdown(minutesAway: nil, time: "16:00", language: .english) == "16:00")
    }

    // MARK: - 2. Flighty Transit Bar

    @Test func flightyTransitBarClampsProgressAndHandlesAmberAlerts() {
        let negative = LioFlightyTransitModel(
            id: "1", code: "MU5101", mode: .flight, originCode: "SHA", destinationCode: "PEK",
            rawProgress: -0.4, status: .scheduled, subtitle: nil, bookingStatus: nil
        )
        #expect(negative.clampedProgress == 0.0)
        #expect(!negative.hasAmberAlert)
        #expect(negative.alertMessage(.english) == nil)

        let overOne = LioFlightyTransitModel(
            id: "2", code: "G1", mode: .rail, originCode: "BJP", destinationCode: "SHH",
            rawProgress: 1.8, status: .arrived, subtitle: nil, bookingStatus: .booked
        )
        #expect(overOne.clampedProgress == 1.0)
        #expect(!overOne.hasAmberAlert)

        let nonFinite = LioFlightyTransitModel(
            id: "3", code: "CA123", mode: .flight, originCode: "PEK", destinationCode: "PVG",
            rawProgress: .nan, status: .delayed(minutes: 40), subtitle: nil, bookingStatus: nil
        )
        #expect(nonFinite.clampedProgress == 0.0)
        #expect(nonFinite.hasAmberAlert)
        #expect(nonFinite.alertMessage(.english)?.contains("40 min") == true)
        #expect(nonFinite.alertMessage(.chinese)?.contains("40 分钟") == true)

        let infinity = LioFlightyTransitModel(
            id: "4", code: "D22", mode: .rail, originCode: "SHH", destinationCode: "CTU",
            rawProgress: .infinity, status: .crossDay(arrivalOffsetDays: 1), subtitle: nil, bookingStatus: nil
        )
        #expect(infinity.clampedProgress == 0.0)
        #expect(infinity.hasAmberAlert)
        #expect(infinity.alertMessage(.english)?.contains("+1 day") == true)
        #expect(infinity.alertMessage(.chinese)?.contains("次日到达") == true)

        // Pulse pauses under Reduce Motion or inactive scene.
        #expect(LioFlightyTransitModel.shouldPulseIndicator(status: .inTransit, reduceMotion: false, isAppActive: true))
        #expect(LioFlightyTransitModel.shouldPulseIndicator(status: .delayed(minutes: 15), reduceMotion: false, isAppActive: true))
        #expect(!LioFlightyTransitModel.shouldPulseIndicator(status: .inTransit, reduceMotion: true, isAppActive: true))
        #expect(!LioFlightyTransitModel.shouldPulseIndicator(status: .inTransit, reduceMotion: false, isAppActive: false))
        #expect(!LioFlightyTransitModel.shouldPulseIndicator(status: .scheduled, reduceMotion: false, isAppActive: true))
        #expect(!LioFlightyTransitModel.shouldPulseIndicator(status: .arrived, reduceMotion: false, isAppActive: true))
        #expect(!LioFlightyTransitModel.shouldPulseIndicator(status: .delayed(minutes: 0), reduceMotion: false, isAppActive: true))
    }

    @Test func flightyTransitInferenceDetectsModeWithoutFabricatingDelays() {
        let railItem = LioTripsFixedItemStatus(
            id: "train-1",
            description: "G1 Beijing to Shanghai",
            kind: "transport",
            bookingStatus: .booked
        )
        let rail = LioFlightyTransitModel.infer(from: railItem)
        #expect(rail?.mode == .rail)
        #expect(rail?.code == "G1")
        #expect(rail?.originCode == "Beijing")
        #expect(rail?.destinationCode == "Shanghai")
        #expect(rail?.clampedProgress == 0)
        #expect(rail?.hasAmberAlert == false)
        #expect(rail?.bookingStatus == .booked)

        let flight = LioFlightyTransitModel.infer(id: "arr", description: "MU5101")
        #expect(flight?.mode == .flight)
        #expect(flight?.code == "MU5101")
        #expect(flight?.originCode == "DEP")
        #expect(flight?.destinationCode == "ARR")
        #expect(flight?.hasAmberAlert == false)

        let hotelItem = LioTripsFixedItemStatus(
            id: "h-1",
            description: "Hilton Wangfujing",
            kind: "hotel",
            bookingStatus: .booked
        )
        #expect(LioFlightyTransitModel.infer(from: hotelItem) == nil)
    }

    // MARK: - 3. Show Card Brightness Controller

    @MainActor
    @Test func showCardBrightnessBoostsBelowTargetAndRestoresOnExitAndBackground() {
        var current: CGFloat = 0.35
        var writes: [CGFloat] = []
        let controller = LioShowCardBrightnessController(
            targetBrightness: 0.85,
            readBrightness: { current },
            writeBrightness: {
                current = $0
                writes.append($0)
            }
        )

        let token = UUID()
        controller.begin(token: token)
        #expect(current == 0.85)
        #expect(controller.hasBoosted)
        #expect(controller.restoredBrightnessCandidate == 0.35)
        #expect(writes == [0.85])

        // App moves to background: restores immediately while keeping token tracked.
        controller.setSceneActive(false)
        #expect(current == 0.35)
        #expect(!controller.hasBoosted)
        #expect(controller.activeCount == 1)

        // User changed brightness to 0.50 while away; returning to active boosts again and saves 0.50.
        current = 0.50
        controller.setSceneActive(true)
        #expect(current == 0.85)
        #expect(controller.restoredBrightnessCandidate == 0.50)

        // Closing restores 0.50.
        controller.end(token: token)
        #expect(current == 0.50)
        #expect(!controller.hasBoosted)
        #expect(controller.activeCount == 0)
    }

    @MainActor
    @Test func showCardBrightnessNeverDimsWhenUserAlreadyBrighterThanTarget() {
        var current: CGFloat = 0.94
        var writes: [CGFloat] = []
        let controller = LioShowCardBrightnessController(
            targetBrightness: 0.85,
            readBrightness: { current },
            writeBrightness: {
                current = $0
                writes.append($0)
            }
        )

        let token = UUID()
        controller.begin(token: token)
        #expect(current == 0.94)
        #expect(!controller.hasBoosted)
        #expect(writes.isEmpty)

        controller.end(token: token)
        controller.setSceneActive(false)
        controller.restoreAll()
        #expect(current == 0.94)
        #expect(writes.isEmpty)
    }

    @MainActor
    @Test func showCardBrightnessNestedTokensAreIdempotent() {
        var current: CGFloat = 0.28
        var writes: [CGFloat] = []
        let controller = LioShowCardBrightnessController(
            targetBrightness: 0.85,
            readBrightness: { current },
            writeBrightness: {
                current = $0
                writes.append($0)
            }
        )

        let cardA = UUID()
        let cardB = UUID()
        let unknown = UUID()

        controller.begin(token: cardA)
        controller.begin(token: cardA) // duplicate begin is idempotent
        #expect(current == 0.85)
        #expect(writes == [0.85])

        // Opening nested card B does not overwrite baseline (0.28) with 0.85.
        controller.begin(token: cardB)
        #expect(controller.activeCount == 2)
        #expect(controller.restoredBrightnessCandidate == 0.28)
        #expect(writes == [0.85])

        // Unknown token is a no-op.
        controller.end(token: unknown)
        #expect(current == 0.85)

        // Closing B keeps A boosted.
        controller.end(token: cardB)
        #expect(current == 0.85)
        #expect(controller.activeCount == 1)

        // Duplicate end of B is a no-op.
        controller.end(token: cardB)
        #expect(current == 0.85)

        // Closing A finally restores 0.28 exactly once.
        controller.end(token: cardA)
        #expect(current == 0.28)
        #expect(writes == [0.85, 0.28])

        // restoreAll when already restored is a no-op.
        controller.restoreAll()
        #expect(writes == [0.85, 0.28])
    }

    // MARK: - 4. LioSeal Celebration, Memory Capsules & Picks Carousel Motion

    @Test func sealCelebrationAndMemoryCapsuleRespectReduceMotion() {
        #expect(LioSealCelebrationMetrics.hapticEvent == .pressDone)
        #expect(LioSealCelebrationMetrics.usesBounce(reduceMotion: false))
        #expect(!LioSealCelebrationMetrics.usesBounce(reduceMotion: true))
        #expect(LioSealCelebrationMetrics.pressAnimation(reduceMotion: false) != nil)
        #expect(LioSealCelebrationMetrics.pressAnimation(reduceMotion: true) == nil)

        // Normal press lands from 1.32 -> 0.94 -> 1.0.
        #expect(LioSealCelebrationMetrics.scale(progress: 0, reduceMotion: false) == LioSealCelebrationMetrics.startScale)
        #expect(abs(LioSealCelebrationMetrics.scale(progress: 0.55, reduceMotion: false) - LioSealCelebrationMetrics.impactScale) < 0.001)
        #expect(LioSealCelebrationMetrics.scale(progress: 1.0, reduceMotion: false) == LioSealCelebrationMetrics.restingScale)

        // Reduce Motion stays strictly at scale 1.0 with softer glow.
        for p in [0.0, 0.25, 0.55, 0.8, 1.0] {
            #expect(LioSealCelebrationMetrics.scale(progress: p, reduceMotion: true) == 1.0)
        }
        #expect(LioSealCelebrationMetrics.glowOpacity(progress: 0.25, reduceMotion: true) < LioSealCelebrationMetrics.glowOpacity(progress: 0.25, reduceMotion: false))
        #expect(LioSealCelebrationMetrics.glowOpacity(progress: 1.0, reduceMotion: false) == 0)

        // Memory capsule motion.
        #expect(LioMemoryCapsuleMotion.animation(reduceMotion: false) != nil)
        #expect(LioMemoryCapsuleMotion.animation(reduceMotion: true) == nil)
        #expect(LioMemoryCapsuleMotion.usesScaleTransition(reduceMotion: false))
        #expect(!LioMemoryCapsuleMotion.usesScaleTransition(reduceMotion: true))

        // Picks carousel motion.
        #expect(LioPicksCarouselMotion.scale(isIdentity: true, reduceMotion: false) == 1.0)
        #expect(LioPicksCarouselMotion.scale(isIdentity: false, reduceMotion: false) == 0.97)
        #expect(LioPicksCarouselMotion.scale(isIdentity: false, reduceMotion: true) == 1.0)
        #expect(LioPicksCarouselMotion.opacity(isIdentity: false, reduceMotion: false) == 0.94)
        #expect(LioPicksCarouselMotion.opacity(isIdentity: false, reduceMotion: true) == 1.0)
        #expect(LioPicksCarouselMotion.usesZoomTransition(reduceMotion: false))
        #expect(!LioPicksCarouselMotion.usesZoomTransition(reduceMotion: true))
    }

    // MARK: - 5. WCAG AA Contrast Checks

    @Test func heroAndTransitPalettesMeetWCAGAAInLightAndDark() {
        let lightBase: UInt32 = 0xF7F2F1
        let lightRedPeak = Self.blend(0xE0505E, alpha: 0.58, over: lightBase)
        let lightVioletPeak = Self.blend(0x9466D6, alpha: 0.56, over: lightBase)
        let darkBase: UInt32 = 0x1A1420
        let darkRedPeak = Self.blend(0xE0505E, alpha: 0.38, over: darkBase)
        let darkVioletPeak = Self.blend(0x9466D6, alpha: 0.44, over: darkBase)

        for scheme in [ColorScheme.light, ColorScheme.dark] {
            // Hero button & secondary pill contrast.
            let pRatio = Self.contrast(
                LioLiveJourneyHeroPalette.primaryInkHex(for: scheme),
                LioLiveJourneyHeroPalette.primaryFillHex(for: scheme)
            )
            #expect(pRatio >= 4.5, "\(scheme) hero primary button contrast was \(pRatio)")

            let sRatio = Self.contrast(
                LioLiveJourneyHeroPalette.secondaryInkHex(for: scheme),
                LioLiveJourneyHeroPalette.secondaryFillHex(for: scheme)
            )
            #expect(sRatio >= 4.5, "\(scheme) hero secondary button contrast was \(sRatio)")

            // Hero stay urgency text contrast on elevated card across base & peak aurora glows.
            let fill = LioElevatedCardPalette.resolvedFill(for: scheme, reduceTransparency: false)
            let backdrops = scheme == .light ? [lightBase, lightRedPeak, lightVioletPeak] : [darkBase, darkRedPeak, darkVioletPeak]
            let urgencies: [LioVisaStayCountdownState.Urgency] = [.upcoming, .comfortable, .warning, .critical, .overdue]
            for backdrop in backdrops {
                let surface = Self.blend(fill.hex, alpha: fill.opacity, over: backdrop)
                for urgency in urgencies {
                    let ratio = Self.contrast(LioLiveJourneyHeroPalette.ringTintHex(urgency: urgency, colorScheme: scheme), surface)
                    #expect(ratio >= 4.5, "\(scheme) hero ring/label \(urgency) contrast was \(ratio)")
                }
            }

            // Transit amber alert, neutral chip & arrived chip contrast.
            let amberRatio = Self.contrast(
                LioFlightyTransitBarPalette.amberInkHex(for: scheme),
                LioFlightyTransitBarPalette.amberBackgroundHex(for: scheme)
            )
            #expect(amberRatio >= 4.5, "\(scheme) amber alert contrast was \(amberRatio)")

            let neutralRatio = Self.contrast(
                LioFlightyTransitBarPalette.neutralChipInkHex(for: scheme),
                LioFlightyTransitBarPalette.neutralChipBackgroundHex(for: scheme)
            )
            #expect(neutralRatio >= 4.5, "\(scheme) neutral chip contrast was \(neutralRatio)")

            let arrivedRatio = Self.contrast(
                LioFlightyTransitBarPalette.arrivedChipInkHex(for: scheme),
                LioFlightyTransitBarPalette.arrivedChipBackgroundHex(for: scheme)
            )
            #expect(arrivedRatio >= 4.5, "\(scheme) arrived chip contrast was \(arrivedRatio)")
        }
    }

    // MARK: - 6. Zero-Regression Identifier & Safety Checks

    @Test func tripsToolkitShowCardAndMePreserveIdentifiersAndSafetyLines() throws {
        let trips = try loadSource("LioTripHomeView.swift")
        #expect(trips.contains("LioLiveJourneyHeroCard("))
        #expect(trips.contains("LioFlightyTransitBar("))
        #expect(trips.contains(".lioSealCelebration("))
        #expect(!trips.contains("isIdleTimerDisabled"))
        #expect(!trips.contains(".background(.bar)"))
        if let nonMapStart = trips.range(of: "private func nonMapScrollContent"),
           let nonMapEnd = trips.range(of: "private var isHotelCardDriverPresented") {
            let nonMapSlice = String(trips[nonMapStart.lowerBound..<nonMapEnd.lowerBound])
            #expect(!nonMapSlice.contains(".safeAreaInset(edge: .top"))
        }
        for id in [
            "lio.trips.header",
            "lio.trip-home",
            "lio.trip-home.today-map",
            "lio.trip-home.now",
            "lio.trip-home.now.lets-go",
            "lio.trip-home.picks",
            "lio.trips.itinerary.overview",
            "lio.trips.itinerary.adjust",
            "lio.trips.map",
            "lio.trips.map.filters",
            "lio.trips.map.locate",
            "lio.trips.map.directions",
            "lio.trips.map.show-card",
            "lio.trip-home.task.",
            "lio.trip-home.go.",
        ] {
            #expect(trips.contains(id), "Missing Trips identifier: \(id)")
        }

        let tabs = try loadSource("Trips/LioTripHomeTabs.swift")
        #expect(tabs.contains("LioLiquidSegmentedControl("))
        #expect(tabs.contains(#".accessibilityIdentifier("lio.trips.segments")"#))
        #expect(tabs.contains("identifier: { $0.accessibilityIdentifier }"))

        let tools = try loadSource("LioToolsView.swift")
        #expect(tools.contains(".scrollTargetLayout()"))
        #expect(tools.contains(".scrollTargetBehavior(.viewAligned)"))
        #expect(tools.contains(".scrollTransition(.interactive, axis: .horizontal)"))
        #expect(tools.contains(".lioPicksZoomSource("))
        #expect(tools.contains(".lioPicksZoomDestination("))
        #expect(tools.contains(#".accessibilityIdentifier("lio.tools.picks.carousel")"#))
        #expect(tools.contains(#".accessibilityIdentifier("lio.tools.picks.segments")"#))
        #expect(tools.contains(#"identifier: "lio.tools.picks.more""#))
        #expect(!tools.contains(".safeAreaInset(edge: .top"))

        let picksView = try loadSource("Picks/LioPicksView.swift")
        #expect(picksView.contains(".lioPicksZoomSource("))
        #expect(picksView.contains(".lioPicksZoomDestination("))

        let showCard = try loadSource("LioShowCard.swift")
        #expect(showCard.contains(".lioShowCardAutoBrightness("))
        #expect(showCard.contains("isIdleTimerDisabled")) // existing idle-timer logic untouched

        let medicalCard = try loadSource("LioMedicalCardView.swift")
        #expect(medicalCard.contains(".lioShowCardAutoBrightness("))
        #expect(!medicalCard.contains("isIdleTimerDisabled"))

        let meView = try loadSource("LioMeView.swift")
        #expect(meView.contains(".lioSealCelebration("))
        #expect(meView.contains("LioMemoryCapsuleMotion.transition("))
        for id in [
            "lio.me.memory",
            "lio.me.privacy",
            "lio.me.location",
            "lio.me.profile",
            "lio.me.subscription",
            "lio.me.copy-problem-notes",
        ] {
            #expect(meView.contains(id), "Missing Me identifier: \(id)")
        }
    }
}
