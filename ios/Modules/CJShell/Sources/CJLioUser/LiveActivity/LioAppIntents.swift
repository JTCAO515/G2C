import Foundation
#if canImport(AppIntents)
import AppIntents
#endif
#if os(iOS) && canImport(ActivityKit)
import ActivityKit
#endif
#if os(iOS) && canImport(WidgetKit)
import WidgetKit
#endif

// MARK: - Unified AppIntents Surface (Action Button, ControlWidget, Widgets, Siri, Live Activity)

#if canImport(AppIntents)

/// Closed zero-PII enum parameter for Go2China's 3 high-frequency on-site quick actions.
/// Deliberately contains ZERO free-text or personal fields so Siri/Spotlight/Shortcuts
/// can never log or surface PII.
@available(iOS 17.0, macOS 14.0, *)
public nonisolated enum LioQuickActionAppEnum: String, CaseIterable, AppEnum, Sendable {
    case scanMenu = "scan_menu"
    case faceToFace = "face_to_face"
    case returnHotelDriverCard = "return_hotel_driver_card"

    public static let typeDisplayRepresentation = TypeDisplayRepresentation(name: "Go2China Quick Action")

    public static let caseDisplayRepresentations: [LioQuickActionAppEnum: DisplayRepresentation] = [
        .scanMenu: DisplayRepresentation(
            title: "Scan Chinese Menu",
            subtitle: "Translate dishes and spot dietary notes",
            image: .init(systemName: "camera.viewfinder")
        ),
        .faceToFace: DisplayRepresentation(
            title: "Face-to-Face Interpret",
            subtitle: "Live bilingual conversation mode",
            image: .init(systemName: "person.2.wave.2")
        ),
        .returnHotelDriverCard: DisplayRepresentation(
            title: "Show Hotel Driver Card",
            subtitle: "Large Chinese taxi address card",
            image: .init(systemName: "car.fill")
        )
    ]

    public var quickAction: LioQuickActionKind {
        switch self {
        case .scanMenu: .scanMenu
        case .faceToFace: .faceToFace
        case .returnHotelDriverCard: .returnHotelDriverCard
        }
    }
}

/// Shared execution core so AppIntents can be deterministically verified in unit tests
/// without invoking system launch hooks.
public nonisolated enum LioAppIntentExecutor {
    @discardableResult
    public static func performQuickAction(
        _ action: LioQuickActionKind,
        store: LioLiveActivityInteractiveStore = .shared,
        now: Date = .now
    ) -> LioPendingQuickAction {
        store.recordPendingQuickAction(action, now: now)
        return LioPendingQuickAction(action: action, requestedAt: now)
    }

    @discardableResult
    public static func performAdvanceNextStop(
        store: LioLiveActivityInteractiveStore = .shared,
        now: Date = .now
    ) async -> LioAdvanceStopResult? {
        let result = store.advanceNextStop(now: now)
        #if os(iOS) && canImport(ActivityKit)
        if let snapshot = result?.snapshot {
            let state = snapshot.contentState
            for activity in Activity<LioJourneyActivityAttributes>.activities {
                await activity.update(ActivityContent(state: state, staleDate: nil))
            }
        }
        #endif
        #if os(iOS) && canImport(WidgetKit)
        WidgetCenter.shared.reloadTimelines(ofKind: LioQuickLaunchWidgetMetadata.kind)
        #endif
        return result
    }

    @discardableResult
    public static func performSpeakChinese(
        store: LioLiveActivityInteractiveStore = .shared,
        player: any LioChineseSpeechPlayer = LioSystemChineseSpeechPlayer.shared,
        now: Date = .now
    ) async -> String {
        let phrase = store.loadJourneyState()?.spokenChineseDirective(now: now)
            ?? "您好，请问可以帮我指一下路吗？谢谢！"
        await player.speakMandarin(phrase)
        return phrase
    }
}

/// One-tap intent to open Go2China's Chinese menu photo translator.
/// Compatible with Action Button, ControlWidget, Widgets, Siri, and Shortcuts. Zero PII parameters.
@available(iOS 17.0, macOS 14.0, *)
public nonisolated struct LioScanMenuIntent: AppIntent {
    public static let title: LocalizedStringResource = "Scan Chinese Menu"
    public static let description = IntentDescription(
        "Open Go2China directly to snap and translate a Chinese restaurant menu."
    )
    public static let openAppWhenRun: Bool = true
    public static let isDiscoverable: Bool = true
    public static let authenticationPolicy: IntentAuthenticationPolicy = .alwaysAllowed

    @available(iOS 26.0, macOS 26.0, *)
    public static var supportedModes: IntentModes { .foreground }

    public init() {}

    public func perform() async throws -> some IntentResult {
        _ = LioAppIntentExecutor.performQuickAction(.scanMenu)
        return .result()
    }
}

/// One-tap intent to open Go2China's face-to-face bilingual speech interpreter.
/// Compatible with Action Button, ControlWidget, Widgets, Siri, and Shortcuts. Zero PII parameters.
@available(iOS 17.0, macOS 14.0, *)
public nonisolated struct LioFaceToFaceIntent: AppIntent {
    public static let title: LocalizedStringResource = "Face-to-Face Interpret"
    public static let description = IntentDescription(
        "Open Go2China directly in bilingual face-to-face interpretation mode."
    )
    public static let openAppWhenRun: Bool = true
    public static let isDiscoverable: Bool = true
    public static let authenticationPolicy: IntentAuthenticationPolicy = .alwaysAllowed

    @available(iOS 26.0, macOS 26.0, *)
    public static var supportedModes: IntentModes { .foreground }

    public init() {}

    public func perform() async throws -> some IntentResult {
        _ = LioAppIntentExecutor.performQuickAction(.faceToFace)
        return .result()
    }
}

/// One-tap intent to show the large-text Chinese hotel / destination taxi driver card.
/// Compatible with Action Button, ControlWidget, Widgets, Siri, and Shortcuts. Zero PII parameters.
@available(iOS 17.0, macOS 14.0, *)
public nonisolated struct LioReturnHotelDriverCardIntent: AppIntent {
    public static let title: LocalizedStringResource = "Show Hotel Driver Card"
    public static let description = IntentDescription(
        "Open Go2China's large-text Chinese driver card for returning to your hotel."
    )
    public static let openAppWhenRun: Bool = true
    public static let isDiscoverable: Bool = true
    public static let authenticationPolicy: IntentAuthenticationPolicy = .alwaysAllowed

    @available(iOS 26.0, macOS 26.0, *)
    public static var supportedModes: IntentModes { .foreground }

    public init() {}

    public func perform() async throws -> some IntentResult {
        _ = LioAppIntentExecutor.performQuickAction(.returnHotelDriverCard)
        return .result()
    }
}

/// Parameterized unified intent accepting only the closed `LioQuickActionAppEnum` (zero PII).
@available(iOS 17.0, macOS 14.0, *)
public struct LioOpenQuickActionIntent: OpenIntent {
    public static let title: LocalizedStringResource = "Open Go2China Quick Action"
    public static let description = IntentDescription(
        "Launch menu translation, face-to-face interpretation, or the hotel driver card in Go2China."
    )
    public static let isDiscoverable: Bool = true
    public static let authenticationPolicy: IntentAuthenticationPolicy = .alwaysAllowed

    @available(iOS 26.0, macOS 26.0, *)
    public static var supportedModes: IntentModes { .foreground }

    @Parameter(title: "Quick Action")
    public var target: LioQuickActionAppEnum

    public init() {
        self.target = .returnHotelDriverCard
    }

    public init(target: LioQuickActionAppEnum) {
        self.target = target
    }

    public func perform() async throws -> some IntentResult {
        _ = LioAppIntentExecutor.performQuickAction(target.quickAction)
        return .result()
    }
}

#if os(iOS)
/// Interactive Lock Screen / Dynamic Island intent that advances the traveler's Live Activity
/// directly to the next stop without unlocking the phone. Zero PII parameters.
@available(iOS 17.0, *)
public nonisolated struct LioAdvanceNextStopLiveActivityIntent: LiveActivityIntent {
    public static let title: LocalizedStringResource = "Advance to Next Stop"
    public static let description = IntentDescription(
        "Marks the current stop done and advances the Go2China Live Activity to the next stop."
    )
    public static let isDiscoverable: Bool = false
    public static let authenticationPolicy: IntentAuthenticationPolicy = .alwaysAllowed

    public init() {}

    public func perform() async throws -> some IntentResult {
        _ = await LioAppIntentExecutor.performAdvanceNextStop()
        return .result()
    }
}

/// Interactive Lock Screen / Dynamic Island intent that speaks the sanitized Chinese
/// destination phrase aloud without unlocking the phone. Zero PII parameters.
@available(iOS 17.0, *)
public nonisolated struct LioSpeakDestinationChineseIntent: LiveActivityIntent {
    public static let title: LocalizedStringResource = "Speak Chinese Destination"
    public static let description = IntentDescription(
        "Speaks the current stop's polite Mandarin direction phrase aloud for a driver or local."
    )
    public static let isDiscoverable: Bool = false
    public static let authenticationPolicy: IntentAuthenticationPolicy = .alwaysAllowed

    public init() {}

    public func perform() async throws -> some IntentResult {
        _ = await LioAppIntentExecutor.performSpeakChinese()
        return .result()
    }
}
#endif

/// Canonical shortcut descriptors mirrored by the host app target's `G2CAppShortcutsProvider`
/// (`ios/App/G2CAppShortcuts.swift`, required in the main app target for Siri SSU extraction).
@available(iOS 17.0, macOS 14.0, *)
public nonisolated enum LioAppShortcutsCatalog {
    public struct Entry: Equatable, Hashable, Sendable {
        public let action: LioQuickActionKind
        public let shortTitle: String
        public let systemImageName: String
        public let samplePhrases: [String]
    }

    public static let entries: [Entry] = [
        Entry(
            action: .scanMenu,
            shortTitle: "Scan Menu",
            systemImageName: "camera.viewfinder",
            samplePhrases: [
                "Scan menu with Go2China",
                "Translate menu in Go2China",
                "用Go2China拍菜单"
            ]
        ),
        Entry(
            action: .faceToFace,
            shortTitle: "Face to Face",
            systemImageName: "person.2.wave.2",
            samplePhrases: [
                "Start face to face in Go2China",
                "Interpret with Go2China",
                "用Go2China面对面同传"
            ]
        ),
        Entry(
            action: .returnHotelDriverCard,
            shortTitle: "Hotel Driver Card",
            systemImageName: "car.fill",
            samplePhrases: [
                "Show hotel driver card in Go2China",
                "Show my hotel card in Go2China",
                "用Go2China打开回酒店司机卡"
            ]
        )
    ]
}

/// Declares this Swift package target's AppIntents metadata to host apps and widget extensions.
@available(iOS 17.0, macOS 14.0, *)
public nonisolated struct LioAppIntentsPackage: AppIntentsPackage {}

#endif
