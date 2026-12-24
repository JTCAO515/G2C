import Foundation
import SwiftUI
import Testing
@testable import CJLioUser

/// Wave U2 Ask Lio unit tests (Refs #3642):
/// 1. `LioStreamingTextThrottle`: immediate first token, 35ms coalescing window, finish flush zero loss, reset, Reduce Motion fade.
/// 2. `LioScrollFollowState` & `LioScrollToBottomMetrics`: anti-scroll-hijack, unread turn vs streaming chunk counts, badge cap, bottom re-engagement, Reduce Motion/Transparency rules.
/// 3. `LioHarnessPhase` / `LioHarnessSourcesState` / `LioHarnessStatusPresentation`: source folding state, bilingual labels, Reduce Motion gating.
/// 4. `LioChatActionCard`: badge tokens, single-CTA discipline, Light/Dark WCAG AA contrast (>= 4.5:1) over frosted badge backings.
/// 5. Source-level regressions: Option A floating header, all Ask Lio `accessibilityIdentifier`s preserved, and Wave U1 component reuse.
struct LioPolishU2AskLioTests {
    private static var iosURL: URL {
        URL(fileURLWithPath: #filePath)
            .deletingLastPathComponent() // CJLioUserTests
            .deletingLastPathComponent() // Tests
            .deletingLastPathComponent() // CJShell
            .deletingLastPathComponent() // Modules
            .deletingLastPathComponent() // ios
    }

    private static var sourcesURL: URL {
        iosURL.appendingPathComponent("Modules/CJShell/Sources/CJLioUser")
    }

    private func loadSource(_ relativePath: String) throws -> String {
        try String(contentsOf: Self.sourcesURL.appendingPathComponent(relativePath), encoding: .utf8)
    }

    // MARK: - sRGB alpha compositing & WCAG 2.x contrast helpers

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

    // MARK: - 1. Streaming Text Throttle (35ms Coalescing)

    @MainActor
    @Test func streamingThrottleShowsFirstTokenImmediatelyCoalescesInsideWindowAndFlushesZeroLoss() {
        var clock = ContinuousClock.now
        let throttle = LioStreamingTextThrottle(
            flushInterval: .milliseconds(35),
            autoSchedule: false,
            now: { clock }
        )

        #expect(throttle.flushInterval == .milliseconds(35))
        #expect(throttle.displayedText == "")
        #expect(throttle.flushCount == 0)

        // First non-empty token renders immediately without waiting for the 35ms window.
        throttle.receive("H")
        #expect(throttle.displayedText == "H")
        #expect(throttle.pendingText == nil)
        #expect(throttle.flushCount == 1)
        #expect(throttle.lastAppendedRange == 0..<1)

        // Rapid updates inside 35ms coalesce into a single pending snapshot.
        clock = clock.advanced(by: .milliseconds(10))
        throttle.receive("He")
        clock = clock.advanced(by: .milliseconds(10))
        throttle.receive("Hel")
        clock = clock.advanced(by: .milliseconds(10))
        throttle.receive("Hell")
        #expect(throttle.displayedText == "H")
        #expect(throttle.pendingText == "Hell")
        #expect(throttle.flushCount == 1)
        #expect(throttle.flushIfDue() == false)

        // At 35ms the coalesced batch flushes once.
        clock = clock.advanced(by: .milliseconds(5))
        #expect(throttle.flushIfDue() == true)
        #expect(throttle.displayedText == "Hell")
        #expect(throttle.pendingText == nil)
        #expect(throttle.flushCount == 2)
        #expect(throttle.lastAppendedRange == 1..<4)

        // Another burst followed immediately by finish() drops zero characters.
        clock = clock.advanced(by: .milliseconds(8))
        throttle.append("o, ")
        throttle.append("Shanghai!")
        #expect(throttle.displayedText == "Hell")
        #expect(throttle.pendingText == "Hello, Shanghai!")

        throttle.finish()
        #expect(throttle.displayedText == "Hello, Shanghai!")
        #expect(throttle.pendingText == nil)
        #expect(throttle.isStreaming == false)
        #expect(throttle.flushCount == 3)

        // Explicit final text override guarantees completeness even if final token arrived only on finish.
        throttle.finish(finalText: "Hello, Shanghai! 欢迎")
        #expect(throttle.displayedText == "Hello, Shanghai! 欢迎")

        throttle.reset()
        #expect(throttle.displayedText == "")
        #expect(throttle.flushCount == 0)
        #expect(throttle.lastAppendedRange == nil)
        #expect(throttle.lastFlushInstant == nil)
    }

    @MainActor
    @Test func streamingThrottleAutoScheduleFlushesAsyncAndRespectsReduceMotion() async throws {
        let throttle = LioStreamingTextThrottle(flushInterval: .milliseconds(35))
        throttle.receive("First")
        #expect(throttle.displayedText == "First")
        throttle.receive("First second")
        throttle.receive("First second third")
        #expect(throttle.displayedText == "First")

        try await Task.sleep(for: .milliseconds(80))
        #expect(throttle.displayedText == "First second third")
        #expect(throttle.pendingText == nil)
        #expect(throttle.flushCount == 2)

        #expect(LioStreamingTextThrottle.segmentFadeDuration == 0.15)
        #expect(LioStreamingTextThrottle.segmentFadeAnimation(reduceMotion: false) != nil)
        #expect(LioStreamingTextThrottle.segmentFadeAnimation(reduceMotion: true) == nil)
    }

    // MARK: - 2. Anti-Scroll-Hijack & Scroll-to-Bottom Pill

    @Test func scrollFollowStatePreventsScrollHijackAndTracksUnreadCounts() {
        var state = LioScrollFollowState()
        #expect(state.isFollowing)
        #expect(!state.showsPill(hasMessages: true))
        #expect(!state.showsPill(hasMessages: false))

        // User scrolls up to read history.
        state.userScrolledUp()
        #expect(!state.isFollowing)
        #expect(state.showsPill(hasMessages: true))
        #expect(!state.showsPill(hasMessages: false))

        // Streaming chunks mark at least 1 unread without inflating per token or hijacking scroll.
        state.receiveStreamingChunk()
        state.receiveStreamingChunk()
        #expect(!state.isFollowing)
        #expect(state.unreadCount == 1)

        // New turns increment the unread counter without hijacking scroll.
        state.receiveNewTurn()
        state.receiveNewTurn(count: 2)
        #expect(!state.isFollowing)
        #expect(state.unreadCount == 4)

        // Streaming growth reported with allowDetach: false must not re-engage or alter unread state.
        state.updateScrollGeometry(distanceFromBottom: 240, allowDetach: false)
        #expect(!state.isFollowing)
        #expect(state.unreadCount == 4)

        // Scrolling back near the bottom re-engages follow and clears unread count.
        state.updateScrollGeometry(distanceFromBottom: 20, allowDetach: false)
        #expect(state.isFollowing)
        #expect(state.unreadCount == 0)
        #expect(!state.showsPill(hasMessages: true))

        // Explicit detach threshold hysteresis ignores minor jitter; large scroll detaches when allowed.
        state.updateScrollGeometry(distanceFromBottom: 80, allowDetach: true)
        #expect(state.isFollowing)
        state.updateScrollGeometry(distanceFromBottom: 150, allowDetach: true)
        #expect(!state.isFollowing)

        // Jump-to-bottom resets cleanly.
        state.receiveNewTurn()
        #expect(state.unreadCount == 1)
        state.jumpToBottom()
        #expect(state.isFollowing && state.isNearBottom && state.unreadCount == 0)
    }

    @Test func scrollToBottomMetricsEnforceTouchTargetBadgeCapAndAccessibility() {
        #expect(LioScrollToBottomMetrics.defaultIdentifier == "lio.chat.scrollToBottom")
        #expect(LioScrollToBottomMetrics.diameter >= 44)
        #expect(LioScrollToBottomMetrics.badgeText(unreadCount: 0) == nil)
        #expect(LioScrollToBottomMetrics.badgeText(unreadCount: 3) == "3")
        #expect(LioScrollToBottomMetrics.badgeText(unreadCount: 99) == "99")
        #expect(LioScrollToBottomMetrics.badgeText(unreadCount: 140) == "99+")

        #expect(LioScrollToBottomMetrics.presentationAnimation(reduceMotion: false) != nil)
        #expect(LioScrollToBottomMetrics.presentationAnimation(reduceMotion: true) == nil)

        #expect(LioScrollToBottomMetrics.shouldPulseBadge(unreadCount: 2, reduceMotion: false, isAppActive: true))
        #expect(!LioScrollToBottomMetrics.shouldPulseBadge(unreadCount: 0, reduceMotion: false, isAppActive: true))
        #expect(!LioScrollToBottomMetrics.shouldPulseBadge(unreadCount: 2, reduceMotion: true, isAppActive: true))
        #expect(!LioScrollToBottomMetrics.shouldPulseBadge(unreadCount: 2, reduceMotion: false, isAppActive: false))

        #expect(LioScrollToBottomMetrics.accessibilityValue(unreadCount: 0, language: .english) == "")
        #expect(LioScrollToBottomMetrics.accessibilityValue(unreadCount: 1, language: .english) == "1 new message")
        #expect(LioScrollToBottomMetrics.accessibilityValue(unreadCount: 3, language: .chinese) == "3 条新消息")
    }

    // MARK: - 3. Harness 2.0 Status Pill & Collapsible Sources

    @Test func harnessSourcesStateAndPresentationContract() {
        let empty = LioHarnessSourcesState(sources: [])
        #expect(!empty.hasSources && !empty.isExpanded)
        var mutableEmpty = empty
        mutableEmpty.toggle()
        #expect(!mutableEmpty.isExpanded)

        let sources = [
            LioHarnessSource(id: "s1", title: "Beijing Official Guide", url: URL(string: "https://www.visitbeijing.com.cn/guide")),
            LioHarnessSource(id: "s2", title: "NIA 240h Transit Notice", url: URL(string: "https://en.nia.gov.cn/n147418/index.html")),
            LioHarnessSource(id: "s3", title: "Verified Hotel Note", url: nil)
        ]
        #expect(sources[0].hostLabel == "visitbeijing.com.cn")
        #expect(sources[1].hostLabel == "en.nia.gov.cn")
        #expect(sources[2].hostLabel == nil)

        var state = LioHarnessSourcesState(sources: sources)
        #expect(state.hasSources && !state.isExpanded)
        state.toggle()
        #expect(state.isExpanded)
        state.collapse()
        #expect(!state.isExpanded)

        #expect(LioHarnessStatusPresentation.sourceCountLabel(count: 1, language: .english) == "1 verified source")
        #expect(LioHarnessStatusPresentation.sourceCountLabel(count: 3, language: .english) == "3 verified sources")
        #expect(LioHarnessStatusPresentation.sourceCountLabel(count: 3, language: .chinese) == "3 条已核验来源")

        #expect(LioHarnessStatusPresentation.usesVariableColorSymbol(reduceMotion: false, isAppActive: true))
        #expect(!LioHarnessStatusPresentation.usesVariableColorSymbol(reduceMotion: true, isAppActive: true))
        #expect(!LioHarnessStatusPresentation.usesVariableColorSymbol(reduceMotion: false, isAppActive: false))
        #expect(LioHarnessStatusPresentation.usesShimmer(reduceMotion: false, isAppActive: true))
        #expect(!LioHarnessStatusPresentation.usesShimmer(reduceMotion: true, isAppActive: true))
        #expect(LioHarnessStatusPresentation.transitionAnimation(reduceMotion: false) != nil)
        #expect(LioHarnessStatusPresentation.transitionAnimation(reduceMotion: true) == nil)
    }

    // MARK: - 4. Magazine Action Card Badges, Single-CTA & WCAG AA Contrast

    @Test func actionCardBadgesMeetWCAGAAInLightAndDarkAndValidateSingleAction() {
        #expect(abs(LioChatActionCardMetrics.headerAspectRatio - 1.6) < 0.001)
        #expect(LioChatActionCardMetrics.isValidSingleAction(
            primaryActionTitle: "View room",
            policyNote: "Free cancellation before 18:00 check-in day"
        ))
        #expect(!LioChatActionCardMetrics.isValidSingleAction(primaryActionTitle: " ", policyNote: "Note"))
        #expect(!LioChatActionCardMetrics.isValidSingleAction(primaryActionTitle: "Book", policyNote: ""))

        let lightBase: UInt32 = 0xF7F2F1
        let lightRedPeak = Self.blend(0xE0505E, alpha: 0.58, over: lightBase)
        let lightVioletPeak = Self.blend(0x9466D6, alpha: 0.56, over: lightBase)

        let darkBase: UInt32 = 0x1A1420
        let darkRedPeak = Self.blend(0xE0505E, alpha: 0.38, over: darkBase)
        let darkVioletPeak = Self.blend(0x9466D6, alpha: 0.44, over: darkBase)

        for badge in LioChatActionBadge.allCases {
            #expect(!badge.label(.english).isEmpty)
            #expect(!badge.label(.chinese).isEmpty)
            for backdrop in [lightBase, lightRedPeak, lightVioletPeak] {
                let backing = Self.blend(
                    LioChatActionCardMetrics.badgeBackingHex(for: .light),
                    alpha: LioChatActionCardMetrics.badgeBackingOpacity(for: .light, reduceTransparency: false),
                    over: backdrop
                )
                let ratio = Self.contrast(badge.foregroundHex(for: .light), backing)
                #expect(ratio >= 4.5, "Light badge \(badge.rawValue) contrast was \(ratio)")
            }
            for backdrop in [darkBase, darkRedPeak, darkVioletPeak] {
                let backing = Self.blend(
                    LioChatActionCardMetrics.badgeBackingHex(for: .dark),
                    alpha: LioChatActionCardMetrics.badgeBackingOpacity(for: .dark, reduceTransparency: false),
                    over: backdrop
                )
                let ratio = Self.contrast(badge.foregroundHex(for: .dark), backing)
                #expect(ratio >= 4.5, "Dark badge \(badge.rawValue) contrast was \(ratio)")
            }
        }
        // Vermilion primary CTA button contrast check (onVermilion over vermilion).
        #expect(Self.contrast(0xFFFFFF, 0xC0352B) >= 4.5)
        #expect(Self.contrast(0x16130F, 0xE86655) >= 4.5)
    }

    // MARK: - 5. Existing Ask Lio Accessibility Identifiers & Wave U2 Wiring

    @Test func askLioPreservesAllAccessibilityIdentifiersAndReusesWaveU1Foundations() throws {
        let home = try loadSource("LioHome.swift")
        let requiredHomeIDs = [
            "lio.name",
            "lio.chat.settings",
            "lio.composer",
            "lio.send",
            "lio.voice",
            "lio.jumpToLatest",
            "lio.answer",
            "lio.question",
            "lio.opening",
            "lio.chat.attachments",
            "lio.chat.attachments.menu"
        ]
        for id in requiredHomeIDs {
            #expect(home.contains("\"\(id)\""), "LioHome.swift missing identifier \(id)")
        }
        #expect(home.contains("LioScrollToBottomMetrics.defaultIdentifier"))
        #expect(home.contains("LioStatusBarSoftener()"))
        #expect(home.contains("LioHarnessSourcesBadge("))
        #expect(home.contains(".lioElevatedCard("))
        #expect(home.contains(".lioFloatingGroup()"))
        #expect(home.contains("haptics.play(.sent)"))
        #expect(home.contains("glassEffect(.regular.tint(LioGlassPalette.tint).interactive()"))

        let chatHome = try loadSource("Redesign/LioChatHomeView.swift")
        #expect(chatHome.contains("lio.chat-home"))
        #expect(chatHome.contains("lio.chat-home.ideas"))
        #expect(chatHome.contains("lio.example."))
        #expect(chatHome.contains(".lioElevatedCard("))
        #expect(chatHome.contains(".lioHapticPressableCard"))

        let tripCard = try loadSource("Redesign/LioChatTripCard.swift")
        #expect(tripCard.contains("lio.redesign.trip.cover"))
        #expect(tripCard.contains(".lioElevatedCard("))

        let streaming = try loadSource("LioStreamingText.swift")
        #expect(streaming.contains("LioStreamingTextThrottle"))
        #expect(streaming.contains("lio.reply.unavailable"))

        let thinking = try loadSource("LioThinkingIndicator.swift")
        #expect(thinking.contains("LioHarnessStatusPill"))
        #expect(thinking.contains("lio.progress"))

        let actionCard = try loadSource("Redesign/LioChatActionCard.swift")
        #expect(actionCard.contains(".lioElevatedCard("))
        #expect(actionCard.contains(".lioPressableCard"))
        #expect(actionCard.contains(".lioNumericStyle("))
    }
}
