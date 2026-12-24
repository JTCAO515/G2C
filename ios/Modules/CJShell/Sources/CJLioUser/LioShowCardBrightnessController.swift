import CoreGraphics
import Foundation

/// Gentle, idempotent screen-brightness controller for full-screen Chinese show cards (Wave U3).
///
/// Guarantees:
/// - Raises brightness gently to the highest active `targetBrightness` (default `0.85`) only when current
///   brightness is lower.
/// - Never dims the screen if the user already runs above the requested target brightness.
/// - Supports nested/overlapping show-card tokens with distinct targets without overwriting the saved
///   baseline or restoring early.
/// - Restores the original brightness immediately when the last token exits, on disappear, or on
///   `setSceneActive(false)` (backgrounding).
/// - Zero system side effects inside the controller core: reads/writes go through injected closures.
@MainActor
public final class LioShowCardBrightnessController {
    public static let defaultTargetBrightness: CGFloat = 0.85

    public let targetBrightness: CGFloat
    private let readBrightness: () -> CGFloat
    private let writeBrightness: (CGFloat) -> Void

    private var activeTargets: [UUID: CGFloat] = [:]
    private var savedBrightness: CGFloat?
    private var lastWrittenBrightness: CGFloat?
    private var isSceneActive = true

    public init(
        targetBrightness: CGFloat = LioShowCardBrightnessController.defaultTargetBrightness,
        readBrightness: @escaping () -> CGFloat,
        writeBrightness: @escaping (CGFloat) -> Void
    ) {
        self.targetBrightness = Self.clamp(targetBrightness)
        self.readBrightness = readBrightness
        self.writeBrightness = writeBrightness
    }

    /// Whether this controller currently holds a saved pre-boost brightness value.
    public var hasBoosted: Bool { savedBrightness != nil }

    /// The brightness that will be restored when the last active token exits or the scene leaves `.active`.
    public var restoredBrightnessCandidate: CGFloat? { savedBrightness }

    /// Number of currently active show-card presentations tracked by this controller.
    public var activeCount: Int { activeTargets.count }

    /// Highest target brightness requested by currently active tokens, if any.
    public var activeTargetBrightness: CGFloat? { activeTargets.values.max() }

    /// Registers a show-card presentation token with an optional per-card target brightness and gently
    /// boosts if the scene is active and below the highest active target.
    /// Re-entering with the same token and target is idempotent.
    public func begin(token: UUID, targetBrightness: CGFloat? = nil) {
        let clamped = Self.clamp(targetBrightness ?? self.targetBrightness)
        if activeTargets[token] == clamped { return }
        activeTargets[token] = clamped
        reconcile()
    }

    /// Ends a single presentation token. Reconciles to the highest remaining target, or restores
    /// original brightness once no active tokens remain. Unknown or duplicate tokens are safe no-ops.
    public func end(token: UUID) {
        guard activeTargets.removeValue(forKey: token) != nil else { return }
        reconcile()
    }

    /// Updates app foreground/background state.
    /// Leaving `.active` restores user brightness immediately while remembering open cards so returning
    /// to `.active` re-applies the gentle floor only if the user's current brightness is below target.
    public func setSceneActive(_ active: Bool) {
        guard isSceneActive != active else { return }
        isSceneActive = active
        reconcile()
    }

    /// Clears all presentation tokens and restores original brightness immediately.
    public func restoreAll() {
        activeTargets.removeAll()
        restoreIfNeeded()
    }

    private func reconcile() {
        guard isSceneActive, let desired = activeTargets.values.max() else {
            restoreIfNeeded()
            return
        }
        if let baseline = savedBrightness {
            if desired <= baseline {
                restoreIfNeeded()
            } else if lastWrittenBrightness != desired {
                lastWrittenBrightness = desired
                writeBrightness(desired)
            }
        } else {
            let current = Self.clamp(readBrightness())
            guard current < desired else {
                // User already has brightness >= desired; never dim it down.
                return
            }
            savedBrightness = current
            lastWrittenBrightness = desired
            writeBrightness(desired)
        }
    }

    private func restoreIfNeeded() {
        guard let previous = savedBrightness else { return }
        savedBrightness = nil
        lastWrittenBrightness = nil
        writeBrightness(Self.clamp(previous))
    }

    private static func clamp(_ value: CGFloat) -> CGFloat {
        guard value.isFinite else { return 0.5 }
        return min(max(value, 0), 1)
    }
}

/// Shared per-screen registry so nested or overlapping show cards on the same `UIScreen` share one
/// `LioShowCardBrightnessController` instance, keyed by `ObjectIdentifier(screen)` with weak cleanup.
@MainActor
public final class LioShowCardBrightnessRegistry {
    public static let shared = LioShowCardBrightnessRegistry()

    private final class Entry {
        weak var screen: AnyObject?
        let controller: LioShowCardBrightnessController

        init(screen: AnyObject, controller: LioShowCardBrightnessController) {
            self.screen = screen
            self.controller = controller
        }
    }

    private var entries: [ObjectIdentifier: Entry] = [:]

    public init() {}

    public func controller(
        for screen: AnyObject,
        readBrightness: @escaping () -> CGFloat,
        writeBrightness: @escaping (CGFloat) -> Void
    ) -> LioShowCardBrightnessController {
        pruneReleasedScreens()
        let key = ObjectIdentifier(screen)
        if let existing = entries[key], existing.screen === screen {
            return existing.controller
        }
        let created = LioShowCardBrightnessController(
            readBrightness: readBrightness,
            writeBrightness: writeBrightness
        )
        entries[key] = Entry(screen: screen, controller: created)
        return created
    }

    public func existingController(for screen: AnyObject) -> LioShowCardBrightnessController? {
        pruneReleasedScreens()
        let key = ObjectIdentifier(screen)
        guard let existing = entries[key], existing.screen === screen else { return nil }
        return existing.controller
    }

    public var trackedScreenCount: Int {
        pruneReleasedScreens()
        return entries.count
    }

    public func pruneReleasedScreens() {
        entries = entries.filter { $0.value.screen != nil }
    }
}

/// Non-`@State` reference handle backing `LioShowCardAutoBrightnessModifier` so UIKit window
/// lifecycle callbacks never mutate SwiftUI `@State` synchronously.
@MainActor
final class LioShowCardBrightnessRegistration {
    let token = UUID()
    private let registry: LioShowCardBrightnessRegistry
    private weak var screen: AnyObject?
    private var controller: LioShowCardBrightnessController?
    private var isPresented = false
    private var isAppeared = false
    private var isSceneActive = true
    private var targetBrightness: CGFloat = LioShowCardBrightnessController.defaultTargetBrightness

    init(registry: LioShowCardBrightnessRegistry = .shared) {
        self.registry = registry
    }

    func attach(
        screen next: AnyObject?,
        readBrightness: @escaping () -> CGFloat,
        writeBrightness: @escaping (CGFloat) -> Void
    ) {
        guard screen !== next else {
            sync()
            return
        }
        controller?.end(token: token)
        screen = next
        if let next {
            controller = registry.controller(
                for: next,
                readBrightness: readBrightness,
                writeBrightness: writeBrightness
            )
        } else {
            controller = nil
        }
        sync()
    }

    func detach() {
        controller?.end(token: token)
        screen = nil
        controller = nil
    }

    func update(
        isPresented: Bool,
        targetBrightness: CGFloat,
        isSceneActive: Bool
    ) {
        self.isPresented = isPresented
        self.targetBrightness = targetBrightness
        self.isSceneActive = isSceneActive
        sync()
    }

    func setAppeared(_ appeared: Bool) {
        isAppeared = appeared
        sync()
    }

    private func sync() {
        guard let controller else { return }
        if isAppeared {
            controller.setSceneActive(isSceneActive)
        }
        if isPresented && isAppeared {
            controller.begin(token: token, targetBrightness: targetBrightness)
        } else {
            controller.end(token: token)
        }
    }
}

#if os(iOS)
import SwiftUI
import UIKit

/// Window-scene-scoped screen anchor avoiding deprecated `UIScreen.main` lookups.
/// Mutates only the non-`@State` `LioShowCardBrightnessRegistration` handle, never SwiftUI `@State`.
private struct LioShowCardBrightnessAnchor: UIViewRepresentable {
    let registration: LioShowCardBrightnessRegistration

    func makeCoordinator() -> Coordinator {
        Coordinator(registration: registration)
    }

    func makeUIView(context: Context) -> AnchorView {
        let view = AnchorView()
        context.coordinator.registration = registration
        view.coordinator = context.coordinator
        return view
    }

    func updateUIView(_ uiView: AnchorView, context: Context) {
        context.coordinator.registration = registration
        uiView.coordinator = context.coordinator
        context.coordinator.updateScreen(uiView.window?.windowScene?.screen)
    }

    static func dismantleUIView(_ uiView: AnchorView, coordinator: Coordinator) {
        coordinator.registration?.detach()
        coordinator.registration = nil
        uiView.coordinator = nil
    }

    @MainActor
    final class Coordinator {
        var registration: LioShowCardBrightnessRegistration?

        init(registration: LioShowCardBrightnessRegistration) {
            self.registration = registration
        }

        func updateScreen(_ screen: UIScreen?) {
            guard let registration else { return }
            if let screen {
                registration.attach(
                    screen: screen,
                    readBrightness: { [weak screen] in
                        screen?.brightness ?? LioShowCardBrightnessController.defaultTargetBrightness
                    },
                    writeBrightness: { [weak screen] value in
                        screen?.brightness = value
                    }
                )
            } else {
                registration.detach()
            }
        }
    }

    final class AnchorView: UIView {
        weak var coordinator: Coordinator?

        override func didMoveToWindow() {
            super.didMoveToWindow()
            coordinator?.updateScreen(window?.windowScene?.screen)
        }
    }
}

private struct LioShowCardAutoBrightnessModifier: ViewModifier {
    let isPresented: Bool
    let targetBrightness: CGFloat

    @Environment(\.scenePhase) private var scenePhase
    @State private var registration = LioShowCardBrightnessRegistration()

    func body(content: Content) -> some View {
        content
            .background {
                LioShowCardBrightnessAnchor(registration: registration)
                    .allowsHitTesting(false)
                    .accessibilityHidden(true)
            }
            .onAppear {
                registration.update(
                    isPresented: isPresented,
                    targetBrightness: targetBrightness,
                    isSceneActive: scenePhase == .active
                )
                registration.setAppeared(true)
            }
            .onChange(of: isPresented, initial: true) { _, presented in
                registration.update(
                    isPresented: presented,
                    targetBrightness: targetBrightness,
                    isSceneActive: scenePhase == .active
                )
            }
            .onChange(of: targetBrightness) { _, target in
                registration.update(
                    isPresented: isPresented,
                    targetBrightness: target,
                    isSceneActive: scenePhase == .active
                )
            }
            .onChange(of: scenePhase, initial: true) { _, phase in
                registration.update(
                    isPresented: isPresented,
                    targetBrightness: targetBrightness,
                    isSceneActive: phase == .active
                )
            }
            .onDisappear {
                registration.setAppeared(false)
            }
    }
}

extension View {
    /// Gently raises screen brightness to `target` (default `0.85`) while showing a full-screen Chinese
    /// card, never lowers an already-brighter screen, and seamlessly restores on exit or backgrounding.
    func lioShowCardAutoBrightness(
        isPresented: Bool = true,
        target: CGFloat = LioShowCardBrightnessController.defaultTargetBrightness
    ) -> some View {
        modifier(LioShowCardAutoBrightnessModifier(isPresented: isPresented, targetBrightness: target))
    }
}
#endif
