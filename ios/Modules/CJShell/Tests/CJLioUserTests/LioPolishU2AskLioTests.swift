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

    private static func exactBlendContrast(_ foreground: UInt32, overlay: UInt32, alpha: Double, over background: UInt32) -> Double {
        func linear(_ value: Double) -> Double {
            value <= 0.04045 ? value / 12.92 : pow((value + 0.055) / 1.055, 2.4)
        }
        func compositeLuminance(_ color: UInt32, alpha: Double, over base: UInt32) -> Double {
            let channels = [(16 as UInt32), 8, 0].map { shift -> Double in
                let fg = Double((color >> shift) & 0xFF) / 255
                let bg = Double((base >> shift) & 0xFF) / 255
                return linear(fg * alpha + bg * (1 - alpha))
            }
            return 0.2126 * channels[0] + 0.7152 * channels[1] + 0.0722 * channels[2]
        }
        func luminance(_ color: UInt32) -> Double {
            let channels = [(16 as UInt32), 8, 0].map { shift in
                linear(Double((color >> shift) & 0xFF) / 255)
            }
            return 0.2126 * channels[0] + 0.7152 * channels[1] + 0.0722 * channels[2]
        }
        let a = luminance(foreground)
        let b = compositeLuminance(overlay, alpha: alpha, over: background)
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

        let deadline = ContinuousClock.now.advanced(by: .seconds(15))
        var attempts = 0
        while !(throttle.displayedText == "First second third"
                && throttle.pendingText == nil
                && throttle.flushCount == 2)
                && (ContinuousClock.now < deadline || attempts < 10) {
            attempts += 1
            try await Task.sleep(for: .milliseconds(25))
            await Task.yield()
        }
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

    @Test func harnessSourceRejectsUnsafeSchemesAndUserinfoURLs() {
        let validHTTPS = LioHarnessSource(
            id: "ok-https",
            title: "Official",
            url: URL(string: "https://www.visitbeijing.com.cn/guide")
        )
        #expect(validHTTPS.url != nil)
        #expect(validHTTPS.hostLabel == "visitbeijing.com.cn")

        let validHTTP = LioHarnessSource(
            id: "ok-http",
            title: "Plain HTTP",
            url: URL(string: "http://example.com/info")
        )
        #expect(validHTTP.url != nil)
        #expect(validHTTP.hostLabel == "example.com")

        let validUppercase = LioHarnessSource(
            id: "ok-upper",
            title: "Uppercase Scheme",
            url: URL(string: "HTTPS://EN.NIA.GOV.CN/n147418/index.html")
        )
        #expect(validUppercase.url != nil)
        #expect(validUppercase.hostLabel == "EN.NIA.GOV.CN")

        let unsafeURLs = [
            "javascript:alert(1)",
            "javascript://example.com/%0aalert(1)",
            "file:///etc/passwd",
            "file://localhost/etc/passwd",
            "data:text/html,<script>alert(1)</script>",
            "data://text/html;base64,PHNjcmlwdD4=",
            "tel:+8613800138000",
            "https://user:pass@example.com/guide",
            "https://user@example.com/guide",
            "https://:pass@example.com/guide",
            "https://@example.com/guide",
            "http:///empty-host"
        ]
        for raw in unsafeURLs {
            let parsed = URL(string: raw)
            #expect(LioHarnessSource.safeWebURL(parsed) == nil, "Expected rejection for \(raw)")
            let source = LioHarnessSource(id: "bad", title: "Untrusted", url: parsed, hostLabel: "spoofed.example")
            #expect(source.url == nil, "Expected nil URL for \(raw)")
            #expect(source.hostLabel == nil, "Expected nil hostLabel for \(raw)")
        }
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

        #expect(LioChatActionCardMetrics.badgeBackingLightOpacity == 0.94)

        let lightBase: UInt32 = 0xF7F2F1
        let lightRedPeak = Self.blend(0xE0505E, alpha: 0.58, over: lightBase)
        let lightVioletPeak = Self.blend(0x9466D6, alpha: 0.56, over: lightBase)
        let pureBlackPhoto: UInt32 = 0x000000
        let pureWhitePhoto: UInt32 = 0xFFFFFF

        let darkBase: UInt32 = 0x1A1420
        let darkRedPeak = Self.blend(0xE0505E, alpha: 0.38, over: darkBase)
        let darkVioletPeak = Self.blend(0x9466D6, alpha: 0.44, over: darkBase)

        for badge in LioChatActionBadge.allCases {
            #expect(!badge.label(.english).isEmpty)
            #expect(!badge.label(.chinese).isEmpty)
            for backdrop in [lightBase, lightRedPeak, lightVioletPeak, pureBlackPhoto, pureWhitePhoto] {
                let backingHex = LioChatActionCardMetrics.badgeBackingHex(for: .light)
                let backingAlpha = LioChatActionCardMetrics.badgeBackingOpacity(for: .light, reduceTransparency: false)
                let backing = Self.blend(backingHex, alpha: backingAlpha, over: backdrop)
                let ratio = Self.contrast(badge.foregroundHex(for: .light), backing)
                #expect(ratio >= 4.5, "Light badge \(badge.rawValue) rounded contrast was \(ratio)")
                let exactRatio = Self.exactBlendContrast(
                    badge.foregroundHex(for: .light),
                    overlay: backingHex,
                    alpha: backingAlpha,
                    over: backdrop
                )
                #expect(exactRatio >= 4.5, "Light badge \(badge.rawValue) unrounded contrast was \(exactRatio)")
            }
            for backdrop in [darkBase, darkRedPeak, darkVioletPeak] {
                let backingHex = LioChatActionCardMetrics.badgeBackingHex(for: .dark)
                let backingAlpha = LioChatActionCardMetrics.badgeBackingOpacity(for: .dark, reduceTransparency: false)
                let backing = Self.blend(backingHex, alpha: backingAlpha, over: backdrop)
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

    @Test func askLioFixesReviewP1AndP2Regressions() throws {
        let home = try loadSource("LioHome.swift")
        // Spec P1: single source of truth via scrollFollowState (no redundant followsAnswer state).
        #expect(!home.contains("followsAnswer"))
        #expect(home.components(separatedBy: "scrollFollowState.reset()").count - 1 >= 2)
        #expect(home.components(separatedBy: "scrollFollowState.userScrolledUp()").count - 1 >= 2)
        #expect(home.components(separatedBy: "scrollFollowState.jumpToBottom()").count - 1 >= 5)
        #expect(home.contains("if scrollFollowState.isFollowing, status == .finished, let latest"))
        #expect(home.contains("showsAttachments = false"))

        // Spec P2-1: composer + menu caps height with scrollable AX5 fallback and hides jump pill when open.
        #expect(home.contains("let showsJump = !showsAttachments && scrollFollowState.showsPill("))
        #expect(home.contains("composerMenuMaxHeight"))
        #expect(home.contains("ViewThatFits(in: .vertical)"))
        #expect(home.contains("ScrollView {\n                menuList\n            }"))

        // Standards P2: no AnyView or unpaired glassEffectID on composerAttachmentButton.
        #expect(!home.contains("return AnyView(button"))
        #expect(!home.contains("glassEffectID(\"lio.composer.attach.trigger\""))
        #expect(!home.contains("composerGlassNamespace"))

        // Spec P2-2: conflicting whole-block flushCount animation removed.
        let streaming = try loadSource("LioStreamingText.swift")
        #expect(!streaming.contains("value: throttle.flushCount"))

        // Standards P1 & P2: safeWebURL checked in sourceRow; Reduce Transparency uses solidBorderWidth.
        let harness = try loadSource("Redesign/LioHarnessStatusPill.swift")
        #expect(harness.contains("let safeURL = LioHarnessSource.safeWebURL(source.url)"))
        #expect(harness.contains("LioElevatedCardPalette.solidBorderWidth"))
        #expect(harness.contains("reduceTransparency: reduceTransparency"))

        // Standards P2: no double .lioElevatedCard nesting when LioChatTripCard already wraps LioPlanCard.
        let planViews = try loadSource("LioPlanViews.swift")
        #expect(planViews.contains("if flags[.unroll] || flags[.seal]"))

        // Standards P2: continuous corner style & accurate grapheme-cluster documentation.
        let placeCards = try loadSource("Redesign/LioAnswerPlaceCards.swift")
        #expect(placeCards.contains("RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous)"))
        let throttle = try loadSource("Redesign/LioStreamingTextThrottle.swift")
        #expect(throttle.contains("grapheme-cluster"))
        #expect(!throttle.contains("UTF-16/character range"))
    }
}
