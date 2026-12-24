import CoreGraphics
import Foundation

/// Gentle, idempotent screen-brightness controller for full-screen Chinese show cards (Wave U3).
///
/// Guarantees:
/// - Raises brightness gently to `targetBrightness` (default `0.85`) only when current brightness is lower.
/// - Never dims the screen if the user already runs above `targetBrightness`.
/// - Supports nested/overlapping show-card tokens without overwriting the saved baseline or restoring early.
/// - Restores the original brightness immediately on exit, `disappear()`, or `setSceneActive(false)` (backgrounding).
/// - Zero system side effects inside the controller core: reads/writes go through injected closures.
@MainActor
public final class LioShowCardBrightnessController {
    public static let defaultTargetBrightness: CGFloat = 0.85

    public let targetBrightness: CGFloat
    private let readBrightness: () -> CGFloat
    private let writeBrightness: (CGFloat) -> Void

    private var activeTokens: Set<UUID> = []
    private var savedBrightness: CGFloat?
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
    public var activeCount: Int { activeTokens.count }

    /// Registers a show-card presentation token and gently boosts if scene is active and below target.
    /// Re-entering with the same token is idempotent.
    public func begin(token: UUID) {
        let inserted = activeTokens.insert(token).inserted
        guard inserted else { return }
        applyIfNeeded()
    }

    /// Ends a single presentation token. Restores original brightness only once no active tokens remain.
    /// Unknown or duplicate tokens are safe no-ops.
    public func end(token: UUID) {
        guard activeTokens.remove(token) != nil else { return }
        if activeTokens.isEmpty {
            restoreIfNeeded()
        }
    }

    /// Updates app foreground/background state.
    /// Leaving `.active` restores user brightness immediately while remembering open cards so returning
    /// to `.active` re-applies the gentle floor only if the user's current brightness is below target.
    public func setSceneActive(_ active: Bool) {
        guard isSceneActive != active else { return }
        isSceneActive = active
        if active {
            applyIfNeeded()
        } else {
            restoreIfNeeded()
        }
    }

    /// Clears all presentation tokens and restores original brightness immediately (e.g. `onDisappear`).
    public func restoreAll() {
        activeTokens.removeAll()
        restoreIfNeeded()
    }

    private func applyIfNeeded() {
        guard isSceneActive, !activeTokens.isEmpty, savedBrightness == nil else { return }
        let current = Self.clamp(readBrightness())
        guard current < targetBrightness else {
            // User already has brightness >= target; never dim it down.
            return
        }
        savedBrightness = current
        writeBrightness(targetBrightness)
    }

    private func restoreIfNeeded() {
        guard let previous = savedBrightness else { return }
        savedBrightness = nil
        writeBrightness(Self.clamp(previous))
    }

    private static func clamp(_ value: CGFloat) -> CGFloat {
        guard value.isFinite else { return 0.5 }
        return min(max(value, 0), 1)
    }
}

#if os(iOS)
import SwiftUI
import UIKit

/// Window-scene-scoped screen anchor avoiding deprecated `UIScreen.main` lookups.
private struct LioShowCardBrightnessAnchor: UIViewRepresentable {
    let onScreenChange: @MainActor (UIScreen?) -> Void

    func makeUIView(context: Context) -> AnchorView {
        let view = AnchorView()
        view.onScreenChange = onScreenChange
        return view
    }

    func updateUIView(_ uiView: AnchorView, context: Context) {
        uiView.onScreenChange = onScreenChange
    }

    static func dismantleUIView(_ uiView: AnchorView, coordinator: ()) {
        uiView.onScreenChange?(nil)
    }

    final class AnchorView: UIView {
        var onScreenChange: (@MainActor (UIScreen?) -> Void)?

        override func didMoveToWindow() {
            super.didMoveToWindow()
            onScreenChange?(window?.windowScene?.screen)
        }
    }
}

private struct LioShowCardAutoBrightnessModifier: ViewModifier {
    let isPresented: Bool
    let targetBrightness: CGFloat

    @Environment(\.scenePhase) private var scenePhase
    @State private var screen: UIScreen?
    @State private var controller: LioShowCardBrightnessController?
    @State private var token = UUID()

    func body(content: Content) -> some View {
        content
            .background {
                LioShowCardBrightnessAnchor { next in
                    guard screen !== next else { return }
                    controller?.restoreAll()
                    screen = next
                    if let next {
                        let created = LioShowCardBrightnessController(
                            targetBrightness: targetBrightness,
                            readBrightness: { [weak next] in next?.brightness ?? targetBrightness },
                            writeBrightness: { [weak next] value in next?.brightness = value }
                        )
                        created.setSceneActive(scenePhase == .active)
                        if isPresented { created.begin(token: token) }
                        controller = created
                    } else {
                        controller = nil
                    }
                }
                .allowsHitTesting(false)
                .accessibilityHidden(true)
            }
            .onChange(of: isPresented, initial: true) { _, presented in
                guard let controller else { return }
                if presented {
                    controller.begin(token: token)
                } else {
                    controller.end(token: token)
                }
            }
            .onChange(of: scenePhase, initial: true) { _, phase in
                controller?.setSceneActive(phase == .active)
            }
            .onDisappear {
                controller?.restoreAll()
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
