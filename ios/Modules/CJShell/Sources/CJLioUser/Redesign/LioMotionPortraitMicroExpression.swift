import CoreGraphics
import Foundation
import Observation
import SwiftUI
#if os(iOS)
import UIKit
#endif

// MARK: - Pure Static Pre-Decoded Micro-Expressions (WS-5 Safe, 0 Video, 0 repeatForever)

/// Restrained, purely static micro-expression feedback overlays for `LioMotionPortrait`.
/// Strictly limited to task-utility semantics (`ready`, `confirmed`, `cautious`) in full compliance
/// with the 2026-07-15 Anthropomorphic Interaction Measures (no guilt, pleading, or emotional hooks).
///
/// WS-5 HARD INVARIANT:
/// - NEVER plays H.264 video (`playsVideo == false`).
/// - NEVER runs `repeatForever` animations (`usesRepeatForeverAnimation == false`).
/// - ALWAYS yields (`nil`) whenever the traveler is typing, composing, or in `.listening`.
public nonisolated enum LioPortraitMicroExpression: String, CaseIterable, Equatable, Hashable, Sendable {
    /// Quiet readiness indicator (jade hairline ring + pre-decoded calm static still).
    case ready
    /// Discrete 1.2s task confirmation with vermilion seal mark + Jade Seal haptic.
    case confirmed
    /// Restrained practical alert (amber static ring for visa/delay/conflict notice; zero blinking).
    case cautious

    /// Guaranteed `false`: micro-expressions NEVER invoke `AVPlayer` or H.264 decoding.
    public var playsVideo: Bool { false }

    /// Guaranteed `false`: micro-expressions NEVER invoke `repeatForever` animations.
    public var usesRepeatForeverAnimation: Bool { false }

    /// Auto-dismiss interval for discrete confirmation; `nil` for persistent state cues.
    public var autoClearDuration: Duration? {
        switch self {
        case .confirmed: .milliseconds(1200)
        case .ready, .cautious: nil
        }
    }

    /// Corresponding Jade Seal haptic pattern triggered on discrete state entry (outside typing).
    public var hapticPattern: LioJadeSealHapticPattern? {
        switch self {
        case .confirmed: .sealStamp
        case .cautious: .travelAlert
        case .ready: nil
        }
    }

    /// Backing bundled still PNG reused for off-main-thread pre-decoding (zero new `.mp4` files!).
    internal var backingPortraitState: LioMotionPortraitState {
        switch self {
        case .ready: .idle
        case .confirmed: .speaking
        case .cautious: .listening
        }
    }

    public var badgeSymbolName: String? {
        switch self {
        case .ready: nil
        case .confirmed: "checkmark"
        case .cautious: "exclamationmark"
        }
    }
}

/// Pure WS-5 gate resolving whether a static micro-expression may appear over `LioMotionPortrait`.
public nonisolated enum LioPortraitMicroExpressionResolver {
    /// Resolves the active static micro-expression.
    /// Strictly yields (`nil`) during typing, composing, `.listening`, active server video turns
    /// (`.thinking`/`.searching`/`.speaking`), or session suspension so WS-5 typing invariants
    /// and real server timeline states are never disrupted.
    internal static func resolve(
        requested: LioPortraitMicroExpression?,
        portraitState: LioMotionPortraitState,
        isTyping: Bool,
        isComposing: Bool = false,
        sessionSuspended: Bool = false
    ) -> LioPortraitMicroExpression? {
        guard let requested,
              !sessionSuspended,
              !isTyping,
              !isComposing,
              portraitState == .idle else {
            return nil
        }
        return requested
    }
}

/// WCAG AA (`>= 4.5:1`) verified static ring & badge tokens for `LioPortraitMicroExpression`.
public nonisolated enum LioPortraitMicroExpressionPalette {
    public static func ringHex(for expression: LioPortraitMicroExpression, isDark: Bool) -> UInt32 {
        switch expression {
        case .ready:
            isDark ? LioLiveActivityColorPalette.darkJade : LioLiveActivityColorPalette.lightJade
        case .confirmed:
            isDark ? LioLiveActivityColorPalette.darkVermilion : LioLiveActivityColorPalette.lightVermilion
        case .cautious:
            isDark ? LioLiveActivityColorPalette.darkAmber : LioLiveActivityColorPalette.lightAmber
        }
    }

    public static func badgeForegroundHex(isDark: Bool) -> UInt32 {
        isDark ? LioLiveActivityColorPalette.onDarkAccent : LioLiveActivityColorPalette.onLightAccent
    }
}

/// Complete 8-language accessibility announcements for static Lio micro-expressions.
public nonisolated enum LioPortraitMicroExpressionCopy {
    public static func accessibilityLabel(
        _ expression: LioPortraitMicroExpression,
        language: LioLanguage
    ) -> String {
        switch expression {
        case .ready:
            switch language {
            case .english: "Lio is ready"
            case .chinese: "Lio 已就绪"
            case .french: "Lio est prêt"
            case .japanese: "Lio の準備ができました"
            case .russian: "Lio готов к работе"
            case .spanish: "Lio está listo"
            case .korean: "Lio 준비 완료"
            case .german: "Lio ist bereit"
            }
        case .confirmed:
            switch language {
            case .english: "Confirmed"
            case .chinese: "已确认落定"
            case .french: "Confirmé"
            case .japanese: "確定しました"
            case .russian: "Подтверждено"
            case .spanish: "Confirmado"
            case .korean: "확인 완료"
            case .german: "Bestätigt"
            }
        case .cautious:
            switch language {
            case .english: "Travel update"
            case .chinese: "行程有提醒需留意"
            case .french: "Alerte de voyage à vérifier"
            case .japanese: "確認が必要な旅行メモがあります"
            case .russian: "Есть важное уведомление по поездке"
            case .spanish: "Aviso de viaje que requiere atención"
            case .korean: "확인이 필요한 여행 알림이 있습니다"
            case .german: "Reisehinweis prüfen"
            }
        }
    }
}

/// Discrete, non-looping controller managing one-shot `.confirmed` auto-clear and state-edge
/// static micro-expressions with injectable clock/sleep for deterministic unit testing.
@MainActor @Observable
public final class LioPortraitMicroExpressionController {
    public typealias SleepFn = @MainActor (Duration) async throws -> Void

    private final class TaskBox: @unchecked Sendable {
        private let lock = NSLock()
        private var task: Task<Void, Never>?

        func replace(_ newTask: Task<Void, Never>?) {
            lock.lock()
            let previous = task
            task = newTask
            lock.unlock()
            previous?.cancel()
        }

        func clearIfCurrent(_ expected: Task<Void, Never>?) {
            lock.lock()
            if task == expected {
                task = nil
            }
            lock.unlock()
        }

        deinit {
            lock.lock()
            let current = task
            task = nil
            lock.unlock()
            current?.cancel()
        }
    }

    public private(set) var current: LioPortraitMicroExpression?
    public private(set) var triggerCount: Int = 0

    @ObservationIgnored private let sleep: SleepFn
    @ObservationIgnored private let haptics: LioHaptics
    @ObservationIgnored private let clearTaskBox = TaskBox()
    @ObservationIgnored private var generation: UInt64 = 0

    public init(
        haptics: LioHaptics = .system,
        sleep: @escaping SleepFn = { try await Task.sleep(for: $0) }
    ) {
        self.haptics = haptics
        self.sleep = sleep
    }

    /// Presents a purely static micro-expression. Ignored/cleared whenever typing or composing.
    public func show(
        _ expression: LioPortraitMicroExpression,
        isTyping: Bool = false,
        isComposing: Bool = false,
        sessionSuspended: Bool = false,
        emitHaptic: Bool = true
    ) {
        guard !isTyping, !isComposing, !sessionSuspended else {
            clear()
            return
        }
        cancelClearTask()
        current = expression
        triggerCount += 1

        if emitHaptic, let pattern = expression.hapticPattern {
            haptics.playJadeSeal(pattern)
        }

        guard let duration = expression.autoClearDuration else { return }
        generation &+= 1
        let activeGen = generation
        let sleepFn = self.sleep
        let scheduled = Task { @MainActor [weak self] in
            do {
                try await sleepFn(duration)
            } catch {
                return
            }
            guard let self, !Task.isCancelled, self.generation == activeGen else { return }
            self.current = nil
            self.clearTaskBox.replace(nil)
        }
        clearTaskBox.replace(scheduled)
    }

    /// Immediately clears any active micro-expression and cancels pending auto-clear work.
    public func clear() {
        cancelClearTask()
        current = nil
    }

    private func cancelClearTask() {
        generation &+= 1
        clearTaskBox.replace(nil)
    }
}

/// Cross-platform background pre-decoder for static micro-expression portrait bitmaps.
/// Runs strictly off `@MainActor` via `LioListeningStaticFrameDecoder.decodeStill`.
enum LioPortraitMicroExpressionStaticDecoder {
    struct DecodedSet: @unchecked Sendable {
        let images: [LioPortraitMicroExpression: CGImage]
    }

    static func decodeAll(targetPixelSide: Int) -> DecodedSet {
        var result: [LioPortraitMicroExpression: CGImage] = [:]
        for expression in LioPortraitMicroExpression.allCases {
            guard let url = expression.backingPortraitState.stillURL,
                  let image = LioListeningStaticFrameDecoder.decodeStill(
                      url: url,
                      targetPixelSide: targetPixelSide
                  ) else {
                continue
            }
            result[expression] = image
        }
        return DecodedSet(images: result)
    }
}
