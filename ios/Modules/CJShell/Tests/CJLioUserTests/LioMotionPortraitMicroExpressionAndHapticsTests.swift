import CoreGraphics
import Foundation
import Testing
@testable import CJLioUser

/// Build 110 B110-4 — Lio Static Micro-Expressions + Oriental Jade Seal `CoreHaptics` tests (Refs #35, #3651):
/// - Strict WS-5 preservation: zero H.264 video decoding & zero `repeatForever` animation during
///   typing / `.listening` / `.composing` across all micro-expressions
/// - Off-main-thread pre-decoded static micro-expression frames & discrete one-shot `.confirmed` auto-clear
/// - Oriental Jade Seal `CoreHaptics` curves & safe degradation for unsupported hardware,
///   Reduce Motion, Low Power Mode, and background state
/// - 7-language accessibility copy & WCAG AA (`>= 4.5:1`) contrast verification
@Suite(.serialized)
struct LioMotionPortraitMicroExpressionAndHapticsTests {
    private static var sourcesRoot: URL {
        URL(fileURLWithPath: #filePath)
            .deletingLastPathComponent()
            .deletingLastPathComponent()
            .deletingLastPathComponent()
            .appendingPathComponent("Sources/CJLioUser")
    }

    private static func isRunningOffMainThread() -> Bool {
        !Thread.isMainThread
    }

    // MARK: - 1. Static Micro-Expression WS-5 Invariants (0 Video, 0 repeatForever, Yields While Typing)

    @Test func microExpressionsArePurelyStaticAndStrictlyYieldDuringTypingComposingAndListening() {
        #expect(LioPortraitMicroExpression.allCases == [.ready, .confirmed, .cautious])

        for expression in LioPortraitMicroExpression.allCases {
            #expect(!expression.playsVideo, "Micro-expression .\(expression.rawValue) must NEVER play H.264 video")
            #expect(!expression.usesRepeatForeverAnimation, "Micro-expression .\(expression.rawValue) must NEVER use repeatForever")

            // Visible only when resting in `.idle` with typing, composing, and suspension all false.
            #expect(LioPortraitMicroExpressionResolver.resolve(
                requested: expression,
                portraitState: .idle,
                isTyping: false,
                isComposing: false,
                sessionSuspended: false
            ) == expression)

            // MUST yield during typing (`isTyping == true`), composing (`isComposing == true`),
            // `.listening`, active server video turns, or session suspension.
            #expect(LioPortraitMicroExpressionResolver.resolve(
                requested: expression,
                portraitState: .idle,
                isTyping: true,
                isComposing: false,
                sessionSuspended: false
            ) == nil)
            #expect(LioPortraitMicroExpressionResolver.resolve(
                requested: expression,
                portraitState: .idle,
                isTyping: false,
                isComposing: true,
                sessionSuspended: false
            ) == nil)
            #expect(LioPortraitMicroExpressionResolver.resolve(
                requested: expression,
                portraitState: .listening,
                isTyping: false,
                isComposing: false,
                sessionSuspended: false
            ) == nil)
            for serverState in [LioMotionPortraitState.thinking, .searching, .speaking] {
                #expect(LioPortraitMicroExpressionResolver.resolve(
                    requested: expression,
                    portraitState: serverState,
                    isTyping: false,
                    isComposing: false,
                    sessionSuspended: false
                ) == nil)
            }
            #expect(LioPortraitMicroExpressionResolver.resolve(
                requested: expression,
                portraitState: .idle,
                isTyping: false,
                isComposing: false,
                sessionSuspended: true
            ) == nil)
        }
    }

    @Test @MainActor func microExpressionControllerAutoClearsConfirmedAndSuppressesWhileTyping() async {
        @MainActor
        final class FakeSleepScheduler {
            var pending: [(Duration, CheckedContinuation<Void, any Error>)] = []

            func sleep(_ duration: Duration) async throws {
                try await withTaskCancellationHandler {
                    try await withCheckedThrowingContinuation { cont in
                        pending.append((duration, cont))
                    }
                } onCancel: {
                    Task { @MainActor in
                        let items = self.pending
                        self.pending.removeAll()
                        for (_, cont) in items {
                            cont.resume(throwing: CancellationError())
                        }
                    }
                }
            }

            func fireNext() async {
                for _ in 0..<20 where pending.isEmpty { await Task.yield() }
                guard !pending.isEmpty else { return }
                let (_, cont) = pending.removeFirst()
                cont.resume()
                for _ in 0..<5 { await Task.yield() }
            }
        }

        let scheduler = FakeSleepScheduler()
        var jadeSealEvents: [LioJadeSealHapticPattern] = []
        let haptics = LioHaptics(
            emit: { _ in },
            emitJadeSeal: { jadeSealEvents.append($0) }
        )
        let controller = LioPortraitMicroExpressionController(
            haptics: haptics,
            sleep: { try await scheduler.sleep($0) }
        )

        // 1. Typing / composing suppresses both micro-expression and haptics.
        controller.show(.confirmed, isTyping: true)
        #expect(controller.current == nil)
        #expect(jadeSealEvents.isEmpty)

        controller.show(.cautious, isComposing: true)
        #expect(controller.current == nil)
        #expect(jadeSealEvents.isEmpty)

        // 2. Showing `.confirmed` outside typing emits `.sealStamp` and auto-clears after 1.2s (one-shot, no loop).
        controller.show(.confirmed, isTyping: false, isComposing: false)
        #expect(controller.current == .confirmed)
        #expect(jadeSealEvents == [.sealStamp])
        for _ in 0..<10 where scheduler.pending.isEmpty { await Task.yield() }
        #expect(scheduler.pending.first?.0 == .milliseconds(1200))

        await scheduler.fireNext()
        #expect(controller.current == nil)
        #expect(scheduler.pending.isEmpty, "One-shot confirmation must not repeat")

        // 3. Showing `.cautious` stays static (no scheduled timer loop) and emits `.travelAlert`.
        controller.show(.cautious)
        #expect(controller.current == .cautious)
        #expect(jadeSealEvents == [.sealStamp, .travelAlert])
        #expect(scheduler.pending.isEmpty)

        // 4. Showing `.ready` stays static without unnecessary alert haptics.
        controller.show(.ready)
        #expect(controller.current == .ready)
        #expect(jadeSealEvents == [.sealStamp, .travelAlert])
        controller.clear()
        #expect(controller.current == nil)

        // 5. P2-1: Deallocating the controller cancels pending `.confirmed` sleep task without retaining `self`.
        var cancelledOnDeinit = false
        do {
            let ephemeral = LioPortraitMicroExpressionController(
                haptics: haptics,
                sleep: { duration in
                    do {
                        try await scheduler.sleep(duration)
                    } catch {
                        cancelledOnDeinit = true
                        throw error
                    }
                }
            )
            ephemeral.show(.confirmed, emitHaptic: false)
            for _ in 0..<10 where scheduler.pending.isEmpty { await Task.yield() }
            #expect(scheduler.pending.count == 1)
        }
        for _ in 0..<10 where !cancelledOnDeinit { await Task.yield() }
        #expect(cancelledOnDeinit, "Controller deinit must cancel pending auto-clear task without strong retain cycle")
    }

    @Test func microExpressionStaticFramesDecodeOffMainThreadWithExactDimensionsAndWCAGAAContrast() async throws {
        let side3x = LioPortraitDownsampler.targetPixelSide(pointSize: LioMotionPortraitMetrics.diameter, displayScale: 3)
        #expect(side3x == 216)

        let decoded: (LioPortraitMicroExpressionStaticDecoder.DecodedSet, Bool) = await Task.detached(priority: .utility) {
            let offMain = Self.isRunningOffMainThread()
            let set = LioPortraitMicroExpressionStaticDecoder.decodeAll(targetPixelSide: side3x)
            return (set, offMain)
        }.value

        #expect(decoded.1, "Static micro-expression pre-decoding must run off @MainActor")
        for expression in LioPortraitMicroExpression.allCases {
            let image = try #require(decoded.0.images[expression], "Missing decoded still for .\(expression.rawValue)")
            #expect(image.width == side3x && image.height == side3x)

            // Verify WCAG AA (>= 4.5:1) ring contrast on Light/Dark surfaces and badge foreground contrast.
            let lightRing = LioPortraitMicroExpressionPalette.ringHex(for: expression, isDark: false)
            let darkRing = LioPortraitMicroExpressionPalette.ringHex(for: expression, isDark: true)
            #expect(
                LioLiveActivityColorPalette.contrastRatio(
                    foreground: lightRing,
                    background: LioLiveActivityColorPalette.lightCardSurface
                ) >= 4.5
            )
            #expect(
                LioLiveActivityColorPalette.contrastRatio(
                    foreground: darkRing,
                    background: LioLiveActivityColorPalette.darkCardSurface
                ) >= 4.5
            )
            #expect(
                LioLiveActivityColorPalette.contrastRatio(
                    foreground: LioPortraitMicroExpressionPalette.badgeForegroundHex(isDark: false),
                    background: lightRing
                ) >= 4.5
            )
            #expect(
                LioLiveActivityColorPalette.contrastRatio(
                    foreground: LioPortraitMicroExpressionPalette.badgeForegroundHex(isDark: true),
                    background: darkRing
                ) >= 4.5
            )
        }

        // Verify 7-language accessibility copy completeness.
        let nonEnglish: [LioLanguage] = [.chinese, .french, .japanese, .russian, .spanish, .korean]
        for lang in LioLanguage.allCases {
            for expression in LioPortraitMicroExpression.allCases {
                let text = LioPortraitMicroExpressionCopy.accessibilityLabel(expression, language: lang)
                #expect(!text.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
                #expect(!text.contains("TODO") && !text.contains("{"))
                if nonEnglish.contains(lang) {
                    #expect(text != LioPortraitMicroExpressionCopy.accessibilityLabel(expression, language: .english))
                }
            }
        }
    }

    // MARK: - 2. Oriental Jade Seal CoreHaptics Curves & Safe Degradation Policy

    @Test func jadeSealCoreHapticsCurvesAreBoundedWellFormedAndDegradeSafelyAcrossEnvironments() {
        #expect(LioJadeSealHapticPattern.allCases == [.sealStamp, .cardFlip, .voiceTurnReady, .travelAlert])

        for pattern in LioJadeSealHapticPattern.allCases {
            let full = LioJadeSealHapticCurve.fullCurve(for: pattern)
            #expect(!full.steps.isEmpty)
            #expect(full.totalDuration > 0 && full.totalDuration <= LioJadeSealHapticCurve.maximumDuration)

            var previousTime: TimeInterval = 0
            for step in full.steps {
                #expect(step.relativeTime >= previousTime, "Steps must be monotonically ordered")
                previousTime = step.relativeTime
                #expect(step.intensity >= 0 && step.intensity <= 1)
                #expect(step.sharpness >= 0 && step.sharpness <= 1)
                if step.kind == .continuous {
                    #expect(step.duration >= 0.01)
                }
            }

            // Reduced Motion curve: strictly single restrained transient, intensity <= 0.55, zero continuous rumble.
            let reduced = LioJadeSealHapticCurve.reducedMotionCurve(for: pattern)
            #expect(reduced.steps.count == 1)
            #expect(reduced.steps[0].kind == .transient)
            #expect(reduced.steps[0].intensity <= LioJadeSealHapticCurve.reducedMotionIntensityCap)
        }

        // Policy degradation matrix:
        // 1. Supported hardware + normal foreground -> full CoreHaptics.
        let fullEnv = LioHapticsEnvironmentSnapshot(
            hardwareSupportsHaptics: true,
            reduceMotion: false,
            isLowPowerModeEnabled: false,
            isAppActive: true
        )
        #expect(LioHapticsEnvironmentPolicy.resolve(fullEnv) == .coreHapticsFull)
        #expect(LioHapticsEnvironmentPolicy.curve(for: .sealStamp, environment: fullEnv)?.steps.count == 3)

        // 2. Reduce Motion -> single restrained transient (zero continuous waves).
        let reducedEnv = LioHapticsEnvironmentSnapshot(
            hardwareSupportsHaptics: true,
            reduceMotion: true,
            isLowPowerModeEnabled: false,
            isAppActive: true
        )
        #expect(LioHapticsEnvironmentPolicy.resolve(reducedEnv) == .coreHapticsReducedSingleTap)
        let reducedCurve = LioHapticsEnvironmentPolicy.curve(for: .sealStamp, environment: reducedEnv)
        #expect(reducedCurve?.steps.count == 1)
        #expect(reducedCurve?.steps.allSatisfy { $0.kind == .transient } == true)

        // 3. Low Power Mode -> degraded UIKit fallback (zero CHHapticEngine wake).
        let lowPowerEnv = LioHapticsEnvironmentSnapshot(
            hardwareSupportsHaptics: true,
            reduceMotion: false,
            isLowPowerModeEnabled: true,
            isAppActive: true
        )
        #expect(LioHapticsEnvironmentPolicy.resolve(lowPowerEnv) == .degradedUIKitFallback)
        #expect(LioHapticsEnvironmentPolicy.curve(for: .sealStamp, environment: lowPowerEnv) == nil)

        // 4. Unsupported hardware (iPad / Simulator / legacy device) -> safe UIKit fallback.
        let unsupportedEnv = LioHapticsEnvironmentSnapshot(
            hardwareSupportsHaptics: false,
            reduceMotion: false,
            isLowPowerModeEnabled: false,
            isAppActive: true
        )
        #expect(LioHapticsEnvironmentPolicy.resolve(unsupportedEnv) == .degradedUIKitFallback)
        #expect(LioHapticsEnvironmentPolicy.curve(for: .cardFlip, environment: unsupportedEnv) == nil)

        // 5. Background / inactive -> suppressed completely.
        let bgEnv = LioHapticsEnvironmentSnapshot(
            hardwareSupportsHaptics: true,
            reduceMotion: false,
            isLowPowerModeEnabled: false,
            isAppActive: false
        )
        #expect(LioHapticsEnvironmentPolicy.resolve(bgEnv) == .suppressed)
        #expect(LioHapticsEnvironmentPolicy.curve(for: .travelAlert, environment: bgEnv) == nil)
    }

    @Test @MainActor func lioHapticsPreservesExistingEventsAndSupportsJadeSealDispatch() {
        #expect(Set(LioHaptics.Event.allCases) == Set([
            .sent, .selection, .pressDown, .pressDone, .flip, .wake, .warning, .error
        ]))

        var fallbackEvents: [LioHaptics.Event] = []
        let fallbackRecorder = LioHaptics(emit: { fallbackEvents.append($0) })
        fallbackRecorder.playJadeSeal(.sealStamp)
        fallbackRecorder.playJadeSeal(.cardFlip)
        fallbackRecorder.playJadeSeal(.voiceTurnReady)
        fallbackRecorder.playJadeSeal(.travelAlert)
        #expect(fallbackEvents == [.pressDone, .flip, .wake, .warning])

        var customPatterns: [LioJadeSealHapticPattern] = []
        var preparedCount = 0
        let customRecorder = LioHaptics(
            emit: { _ in },
            emitJadeSeal: { customPatterns.append($0) },
            prepareJadeSeal: { preparedCount += 1 }
        )
        customRecorder.prepareJadeSeal()
        customRecorder.playJadeSeal(.sealStamp)
        #expect(preparedCount == 1)
        #expect(customPatterns == [.sealStamp])
    }

    // MARK: - 3. Static Source Assertions (WS-5 + CoreHaptics Guardrails)

    @Test func staticSourceAssertionsGuardZeroTypingVideoZeroRepeatForeverAndCoreHapticsSafety() throws {
        let microRaw = try String(
            contentsOf: Self.sourcesRoot.appendingPathComponent("Redesign/LioMotionPortraitMicroExpression.swift"),
            encoding: .utf8
        )
        let microSrc = microRaw
            .components(separatedBy: .newlines)
            .filter { !$0.trimmingCharacters(in: .whitespaces).hasPrefix("//") }
            .joined(separator: "\n")
        #expect(!microSrc.contains("AVPlayer"))
        #expect(!microSrc.contains(".repeatForever"))
        #expect(!microSrc.contains(".shadow("))
        #expect(!microSrc.contains(".compositingGroup()"))
        #expect(!microSrc.contains("FileManager.default"))
        #expect(!microSrc.contains("Data(contentsOf:"))

        let portraitSrc = try String(
            contentsOf: Self.sourcesRoot.appendingPathComponent("Redesign/LioMotionPortrait.swift"),
            encoding: .utf8
        )
        #expect(portraitSrc.contains("LioPortraitMicroExpressionResolver.resolve("))
        #expect(portraitSrc.contains("currentMicroExpression == nil"))
        #expect(!portraitSrc.contains("state == .listening || !isTyping"))
        // P2-2: single shared still cache (no duplicate micro-expression PNG cache) & eviction clears prewarmedBuckets.
        #expect(!portraitSrc.contains("LioPortraitMicroExpressionStillCache"))
        #expect(portraitSrc.contains("prewarmedBuckets.removeAll(keepingCapacity: true)"))

        let coreHapticsSrc = try String(
            contentsOf: Self.sourcesRoot.appendingPathComponent("Redesign/LioCoreHapticsEngine.swift"),
            encoding: .utf8
        )
        #expect(coreHapticsSrc.contains("#if os(iOS) && canImport(CoreHaptics)"))
        #expect(coreHapticsSrc.contains("CHHapticEngine.capabilitiesForHardware().supportsHaptics"))
        #expect(coreHapticsSrc.contains("UIAccessibility.isReduceMotionEnabled"))
        #expect(coreHapticsSrc.contains("ProcessInfo.processInfo.isLowPowerModeEnabled"))
        #expect(coreHapticsSrc.contains("didEnterBackgroundNotification"))
        #expect(coreHapticsSrc.contains("willResignActiveNotification"))
        #expect(coreHapticsSrc.contains("UIApplication.shared.applicationState == .active"))
        #expect(coreHapticsSrc.contains("MainActor.assumeIsolated"))
        #expect(coreHapticsSrc.contains("engineInstanceID"))
        #expect(coreHapticsSrc.contains("startGeneration"))
        #expect(coreHapticsSrc.contains("targetEngine.start {"))
        #expect(!coreHapticsSrc.contains("try engine.start()"))
        #expect(coreHapticsSrc.contains("isAutoShutdownEnabled = true"))
    }
}
