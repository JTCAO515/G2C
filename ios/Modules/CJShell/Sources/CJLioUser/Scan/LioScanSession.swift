import Foundation
import Observation

/// Unified Scan state machine for `.askLio`, `.menu`, and `.shop`.
///
/// Invariants:
/// 1. Switching `mode` never clears `asset` or `crop`, never triggers network/billing, and keeps mode drafts isolated.
/// 2. Only `submitCurrent(using:)` dispatches work, and only when an asset exists and `aiProcessingAllowed()` is true.
/// 3. Every async response (success or failure) is ignored unless `activeToken == jobToken`, `mode`, `asset`, `crop`,
///    and `aiProcessingAllowed()` all still match.
/// 4. `reset()` wipes `asset`, `crop`, `drafts`, `states`, `lastNotice`, and any in-flight token immediately.
@MainActor
@Observable
final class LioScanSession {
    private(set) var mode: LioScanMode
    private(set) var permissionState: LioScanPermissionState
    private(set) var asset: LioScanAsset?
    private(set) var crop: LioScanCrop?
    var drafts: [LioScanMode: LioScanModeDraft]
    private(set) var states: [LioScanMode: LioScanResultState]
    private(set) var activeToken: LioScanJobToken?
    private(set) var lastNotice: LioScanFailure?

    private var sequence: UInt64 = 0

    init(
        initialMode: LioScanMode = .askLio,
        permissionState: LioScanPermissionState = .notDetermined
    ) {
        mode = initialMode
        self.permissionState = permissionState
        asset = nil
        crop = nil
        drafts = Self.emptyDrafts()
        states = Self.idleStates()
        activeToken = nil
        lastNotice = nil
    }

    var currentDraft: LioScanModeDraft {
        get { drafts[mode] ?? LioScanModeDraft() }
        set { drafts[mode] = newValue }
    }

    var currentState: LioScanResultState {
        states[mode] ?? .idle
    }

    func draft(for target: LioScanMode) -> LioScanModeDraft {
        drafts[target] ?? LioScanModeDraft()
    }

    func updateDraft(for target: LioScanMode, _ mutate: (inout LioScanModeDraft) -> Void) {
        var value = drafts[target] ?? LioScanModeDraft()
        mutate(&value)
        drafts[target] = value
    }

    func mutateMenuOrder(_ mutate: (inout LioMenuOrder) -> Void) {
        updateDraft(for: .menu) { draft in
            mutate(&draft.menuOrder)
        }
    }

    func menuSubtotal() -> LioMenuSubtotal? {
        guard case .ready(_, .menu(let reading)) = states[.menu] else { return nil }
        return draft(for: .menu).menuOrder.subtotal(in: reading)
    }

    func updatePermissionState(_ next: LioScanPermissionState) {
        permissionState = next
    }

    /// Zero-network mode switch: preserves `asset`, `crop`, and per-mode drafts; invalidates any in-flight token
    /// so a late response from the previous mode can never overwrite the active mode or reappear later.
    func switchMode(to next: LioScanMode) {
        guard mode != next else { return }
        invalidateInFlight()
        mode = next
        lastNotice = nil
    }

    func setAsset(_ nextAsset: LioScanAsset?) {
        invalidateInFlight()
        asset = nextAsset
        crop = nil
        states = Self.idleStates()
        lastNotice = nil
        // A new image invalidates previous dish IDs; other modes retain their typed drafts.
        updateDraft(for: .menu) { $0.menuOrder = .init() }
    }

    func setCrop(_ nextCrop: LioScanCrop?) {
        guard crop != nextCrop else { return }
        invalidateInFlight()
        crop = nextCrop
        lastNotice = nil
    }

    /// Explicit user submission entry point.
    func submitCurrent(using deps: LioScanDependencies) async {
        guard let asset else {
            lastNotice = .noAsset
            return
        }
        guard deps.aiProcessingAllowed() else {
            invalidateInFlight()
            lastNotice = .aiProcessingNotAllowed
            return
        }

        sequence &+= 1
        let token = LioScanJobToken(assetID: asset.id, crop: crop, mode: mode, sequence: sequence)
        activeToken = token
        states[token.mode] = .loading(token)
        lastNotice = nil

        let current = draft(for: token.mode)
        let submission = LioScanSubmission(
            token: token,
            mode: token.mode,
            asset: asset,
            crop: crop,
            askQuestion: current.askQuestion,
            shopQuotedPriceCNY: current.shopQuotedPriceCNY,
            shopNote: current.shopNote
        )

        do {
            let result = try await deps.submit(submission)
            guard accepts(token, deps: deps) else {
                retireIfConsentRevoked(token, deps: deps)
                return
            }
            states[token.mode] = .ready(token, result)
        } catch is CancellationError {
            if activeToken == token {
                states[token.mode] = .idle
                activeToken = nil
            }
        } catch let failure as LioScanFailure {
            guard accepts(token, deps: deps) else {
                retireIfConsentRevoked(token, deps: deps)
                return
            }
            states[token.mode] = .failed(token, failure)
        } catch {
            guard accepts(token, deps: deps) else {
                retireIfConsentRevoked(token, deps: deps)
                return
            }
            states[token.mode] = .failed(token, .serviceUnavailable)
        }
    }

    /// Immediately clears all media, crop, drafts, results, notices, and in-flight tokens (sign-out / account switch / revoke).
    func reset() {
        sequence &+= 1
        activeToken = nil
        asset = nil
        crop = nil
        drafts = Self.emptyDrafts()
        states = Self.idleStates()
        lastNotice = nil
    }

    private func accepts(_ token: LioScanJobToken, deps: LioScanDependencies) -> Bool {
        guard !Task.isCancelled,
              activeToken == token,
              mode == token.mode,
              asset?.id == token.assetID,
              crop == token.crop,
              deps.aiProcessingAllowed() else {
            return false
        }
        return true
    }

    private func retireIfConsentRevoked(_ token: LioScanJobToken, deps: LioScanDependencies) {
        guard activeToken == token, !deps.aiProcessingAllowed() else { return }
        states[token.mode] = .idle
        activeToken = nil
        lastNotice = .aiProcessingNotAllowed
    }

    private func invalidateInFlight() {
        guard let token = activeToken else { return }
        if case .loading(let loadingToken) = states[token.mode], loadingToken == token {
            states[token.mode] = .idle
        }
        activeToken = nil
    }

    private static func emptyDrafts() -> [LioScanMode: LioScanModeDraft] {
        var result: [LioScanMode: LioScanModeDraft] = [:]
        for mode in LioScanMode.allCases {
            result[mode] = LioScanModeDraft()
        }
        return result
    }

    private static func idleStates() -> [LioScanMode: LioScanResultState] {
        var result: [LioScanMode: LioScanResultState] = [:]
        for mode in LioScanMode.allCases {
            result[mode] = .idle
        }
        return result
    }
}
