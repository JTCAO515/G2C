import Foundation
import Observation
import SwiftUI
import CJSession
import CJLioUser

/// Non-secret choices supplied only by the DEBUG simulator composition root.
public struct DevelopmentAccountChoice: Identifiable, Equatable, Sendable {
    public let id: String
    public let label: String
    public init(id: String, label: String) { self.id = id; self.label = label }
}

public enum DevelopmentSessionCheck: Equatable, Sendable {
    case accepted(account: String), rejected, serverRejected, expired, networkUnknown
}

public enum DemoAccountExchangeFailure: Error {
    case rejected, expired, unavailable, responseUnavailable
}

public enum DevelopmentAccountState: Equatable, Sendable {
    case signedOut, checking, signedIn(String), paused, rejected, expired, networkUnknown, responseUnavailable, storageUnavailable
}

/// Local development identities only. This does not replace the production SDK host.
/// Verification and activation are supplied by the trusted DEBUG simulator root.
@MainActor @Observable public final class DevelopmentAccountHost {
    public enum SignOutIssue: Equatable, Sendable { case unconfirmed, cleanupPending }
    public private(set) var signOutIssue: SignOutIssue?
    public let choices: [DevelopmentAccountChoice]
    public let demoMode: Bool
    public private(set) var state: DevelopmentAccountState = .signedOut
    /// #1883: Restore found this phone's storage failing, on this tap or an earlier one in this process.
    /// The lifecycle stays blocked, so only a new sign-in helps; it is not "no saved sign-in".
    public private(set) var savedSignInUnreadable = false
    @ObservationIgnored private let shell: ShellState
    @ObservationIgnored private let session: SessionLifecycle
    @ObservationIgnored private let material: (String) throws -> SessionMaterial
    @ObservationIgnored private let verify: (SessionMaterial) async -> DevelopmentSessionCheck
    @ObservationIgnored private let refresh: ((SessionMaterial) async throws -> SessionMaterial?)?
    @ObservationIgnored private let activate: (SessionMaterial, SessionLifecycle, SessionOperation) throws -> Void
    @ObservationIgnored private let invalidate: () -> Void
    @ObservationIgnored private let clearOffline: (() throws -> Void)?
    @ObservationIgnored private let clearOfflineVault: () throws -> Void
    @ObservationIgnored private let serverRejected: ((SessionMaterial) throws -> Void)?
    @ObservationIgnored private let identityWillChange: (() -> Void)?
    @ObservationIgnored private let rejectedContext: ((SessionMaterial, SessionLifecycle, SessionOperation) async throws -> Void)?
    @ObservationIgnored private var request = UUID()
    @ObservationIgnored private var formalSignInID: UUID?
    @ObservationIgnored private var task: Task<Void, Never>?
    @ObservationIgnored private var active: (SessionMaterial, SessionOperation)?
    @ObservationIgnored private var resuming: (material: SessionMaterial, operation: SessionOperation, generation: ShellGeneration, save: Bool)?

    /// A foreground check is still the same sign-in, not a new login attempt.
    public var isResuming: Bool { state == .paused || resuming?.generation == shell.generation }

    /// #2854: the saved sign-in whose last check could not reach the server. Kept while the same sign-in is checked
    /// again on returning to the App (a phone call, the dial prompt); cleared by any answer from the server, a new
    /// sign-in, sign-out or cleanup.
    private var unreachable: SessionMaterial?
    @ObservationIgnored private var providerSession = false
    @ObservationIgnored private let mayUseSavedOffline: (SessionMaterial) throws -> Bool
    @ObservationIgnored private var awaitingFirstVerification = false
    @ObservationIgnored private var attemptedLaunch = false

    /// #2854: reads the saved sign-in that could not be checked because the server could not be reached, for the
    /// offline view only. Nil after the server refused it, after it expired, after sign-out, or once the server
    /// answered: only "could not connect" opens the offline view. Never activates; the credential is lent to `read`
    /// and never handed out.
    public func unreachableSignIn<Value>(_ read: (SessionMaterial) throws -> Value?) -> Value? {
        guard !awaitingFirstVerification, let unreachable, [.networkUnknown, .checking, .paused].contains(state),
              let resuming, resuming.generation == shell.generation else { return nil }
        return try? read(unreachable)
    }

    public init(shell: ShellState, choices: [DevelopmentAccountChoice], persistence: any SessionPersistence, demoMode: Bool = false,
                providerReceipt: URL? = nil,
                mayUseSavedOffline: ((SessionMaterial) throws -> Bool)? = nil,
                material: @escaping (String) throws -> SessionMaterial,
                verify: @escaping (SessionMaterial) async -> DevelopmentSessionCheck,
                refresh: ((SessionMaterial) async throws -> SessionMaterial?)? = nil,
                activate: @escaping (SessionMaterial, SessionLifecycle, SessionOperation) throws -> Void,
                invalidate: @escaping () -> Void,
                clearOffline: (() throws -> Void)? = nil,
                clearOfflineVault: @escaping () throws -> Void = { try LioEncryptedOfflineVault.clearDefaultStorageForLifecycle() },
                serverRejected: ((SessionMaterial) throws -> Void)? = nil,
                identityWillChange: (() -> Void)? = nil,
                rejectedContext: ((SessionMaterial, SessionLifecycle, SessionOperation) async throws -> Void)? = nil) {
        self.shell = shell; self.choices = choices; self.demoMode = demoMode
        self.mayUseSavedOffline = mayUseSavedOffline ?? { _ in providerReceipt == nil }
        let policy: SessionRestorePolicy
        if demoMode, let providerReceipt { policy = .confirmedProvider(receipt: providerReceipt) }
        else { policy = .userInitiatedOnly }
        self.session = SessionLifecycle(persistence: persistence, restorePolicy: policy)
        self.material = material; self.verify = verify; self.activate = activate; self.invalidate = invalidate
        self.refresh = refresh
        self.clearOffline = clearOffline; self.clearOfflineVault = clearOfflineVault; self.serverRejected = serverRejected; self.identityWillChange = identityWillChange; self.rejectedContext = rejectedContext
    }

    func belongs(to shell: ShellState) -> Bool { self.shell === shell }

    /// Fence every private projection synchronously, before a callback or an await.
    private func begin(cancelTask: Bool = true, cleanup: Bool = false, keepUnreachable: Bool = false) -> (UUID, ShellGeneration)? {
        let id = UUID(); request = id
        active = nil
        resuming = nil
        savedSignInUnreadable = false
        if !keepUnreachable { unreachable = nil }
        let old = task; task = nil; if cancelTask { old?.cancel() }
        guard request == id else { return nil }
        let generation = cleanup ? shell.retireBusinessForCleanup() : shell.invalidateIdentity()
        guard request == id, shell.generation == generation else { return nil }
        invalidate()
        guard request == id, shell.generation == generation else { return nil }
        shell.selectedTab = .memory
        if !cleanup { shell.memoryPath = [.account] }
        return (id, generation)
    }

    private func current(_ id: UUID, _ generation: ShellGeneration, _ operation: SessionOperation) -> Bool {
        request == id && shell.generation == generation && session.isCurrent(operation)
    }

    public func signIn(_ choiceID: String) {
        guard signOutIssue == nil, choices.contains(where: { $0.id == choiceID }) else { return }
        identityWillChange?()
        guard let (id, generation) = begin() else { return }
        do {
            guard let operation = try prepareExplicitSignIn(id, generation) else { return }
            let candidate = try material(choiceID)
            guard current(id, generation, operation) else { return }
            start(candidate, operation: operation, id: id, generation: generation, save: true)
        } catch {
            guard request == id, shell.generation == generation else { return }
            state = .storageUnavailable
        }
    }

    private func prepareExplicitSignIn(_ id: UUID, _ generation: ShellGeneration) throws -> SessionOperation? {
        providerSession = false
        awaitingFirstVerification = false
        if let clearOffline {
            var cacheFailure: (any Error)?
            do { try clearOffline() } catch { cacheFailure = error }
            do { try clearOfflineVault() } catch { if cacheFailure == nil { cacheFailure = error } }
            guard request == id, shell.generation == generation else { return nil }
            let result = session.clearWithSettlement()
            guard request == id, shell.generation == generation else { return nil }
            guard result == .cleared else { throw SessionFailure.storageUnavailable }
            if let cacheFailure { throw cacheFailure }
        }
        // A persisted logout marker can only be replaced by this explicit new login.
        if session.state == .blocked(.restorationBlocked) {
            guard session.clearWithSettlement() == .cleared else { throw SessionFailure.storageUnavailable }
        }
        guard request == id, shell.generation == generation else { return nil }
        return try session.beginTrustedSDKSave()
    }

    public struct FormalSignInAttempt {
        fileprivate let id: UUID
        fileprivate let generation: ShellGeneration
    }

    /// Capture the page's attempt before waiting for the provider or network response.
    public func beginFormalSignInAttempt() -> FormalSignInAttempt {
        let attempt = FormalSignInAttempt(id: UUID(), generation: shell.generation)
        formalSignInID = attempt.id
        return attempt
    }

    public func checkFormalSignIn(_ attempt: FormalSignInAttempt) throws {
        try Task.checkCancellation()
        guard signOutIssue == nil, formalSignInID == attempt.id, shell.generation == attempt.generation else { throw CancellationError() }
    }

    /// Check again on the main actor before accepting the response or handing a grant to the session host.
    public func finishFormalSignIn<Response>(_ attempt: FormalSignInAttempt,
                                             providerLogin: Bool = false,
                                             exchange: @MainActor () async throws -> Response,
                                             material: @MainActor (Response) throws -> SessionMaterial) async throws {
        try checkFormalSignIn(attempt)
        let response = try await exchange()
        try checkFormalSignIn(attempt)
        let candidate = try material(response)
        // Verification can suspend after the grant arrives. Keep it inside the page's
        // task, before changing shell generation or taking ownership of the candidate.
        let result = await verify(candidate)
        try checkFormalSignIn(attempt)
        guard demoMode else { throw SessionFailure.invalidConfiguration }
        identityWillChange?()
        guard let (id, generation) = begin() else { throw CancellationError() }
        let operation: SessionOperation
        do {
            guard let prepared = try prepareExplicitSignIn(id, generation) else { throw CancellationError() }
            operation = prepared
        } catch {
            if request == id, shell.generation == generation { state = .storageUnavailable }
            throw error
        }
        providerSession = providerLogin
        await settleVerification(result, candidate: candidate, operation: operation, id: id,
                                 generation: generation, save: true, formalAttemptID: attempt.id)
        try Task.checkCancellation()
        guard formalSignInID == attempt.id else { throw CancellationError() }
        switch state {
        case .signedIn where current(id, generation, operation): return
        case .rejected: throw DemoAccountExchangeFailure.rejected
        case .expired: throw DemoAccountExchangeFailure.expired
        case .storageUnavailable: throw SessionFailure.storageUnavailable
        case .networkUnknown, .responseUnavailable: throw DemoAccountExchangeFailure.unavailable
        default: throw CancellationError()
        }
    }

    /// A signed Beta obtains candidate bytes from the fixed-origin invite
    /// exchange. A late exchange cannot save or activate after identity changes.
    public func signIn(exchanging exchange: @escaping @MainActor () async throws -> SessionMaterial) {
        guard demoMode, signOutIssue == nil else { return }
        identityWillChange?()
        guard let (id, generation) = begin() else { return }
        let operation: SessionOperation
        do {
            guard let prepared = try prepareExplicitSignIn(id, generation) else { return }
            operation = prepared
        } catch {
            if request == id, shell.generation == generation { state = .storageUnavailable }
            return
        }
        state = .checking
        task = Task { [weak self] in
            guard let self else { return }
            do {
                let candidate = try await exchange()
                guard !Task.isCancelled, self.current(id, generation, operation) else { return }
                self.start(candidate, operation: operation, id: id, generation: generation, save: true)
            } catch {
                guard !Task.isCancelled, self.current(id, generation, operation) else { return }
                switch error as? DemoAccountExchangeFailure {
                case .rejected: self.state = .rejected
                case .expired: self.state = .expired
                case .responseUnavailable: self.state = .responseUnavailable
                default: self.state = .networkUnknown
                }
                self.task = nil
            }
        }
    }

    /// Recheck the current material without changing its generation on success.
    /// A late denial for a replaced session cannot sign out the new owner.
    public func recheckDemoSession() async {
        guard demoMode, let (candidate, operation) = active else { return }
        let id = request, generation = shell.generation
        guard current(id, generation, operation) else { return }
        let result = await verify(candidate)
        guard !Task.isCancelled, current(id, generation, operation) else { return }
        _ = settleDemoDenial(result)
    }

    private func settleDemoDenial(_ result: DevelopmentSessionCheck) -> Bool {
        guard demoMode else { return false }
        let denial: DevelopmentAccountState
        switch result {
        case .expired: denial = .expired
        case .rejected, .serverRejected: denial = .rejected
        case .accepted, .networkUnknown: return false
        }
        endSession(userRequested: false)
        if state == .signedOut { state = denial }
        return true
    }

    /// Called once by the unlocked Beta launch root, after cleanup recovery. The App checks
    /// the grant format independently of the device receipt. No business client before verify.
    public func restoreConfirmedProvider(eligible: (SessionMaterial) throws -> Bool) throws {
        guard demoMode, signOutIssue == nil, !attemptedLaunch, state == .signedOut, formalSignInID == nil else { return }
        attemptedLaunch = true
        guard let (candidate, operation) = try session.beginConfirmedRestore(),
              try eligible(candidate), let (id, generation) = begin(),
              current(id, generation, operation) else { return }
        providerSession = true
        awaitingFirstVerification = true
        resuming = (candidate, operation, generation, false)
        start(candidate, operation: operation, id: id, generation: generation, save: false)
    }

    public func recordDeparture() throws { try session.recordDeparture() }

    /// Called only by an explicit Restore button.
    public func restore() {
        guard signOutIssue == nil else { return }
        identityWillChange?()
        guard let (id, generation) = begin() else { return }
        providerSession = false
        do {
            let operation = try session.beginUserRestore()
            guard let candidate = try session.load(for: operation) else {
                if current(id, generation, operation) { state = .signedOut }
                return
            }
            guard current(id, generation, operation) else { return }
            if demoMode {
                awaitingFirstVerification = try !mayUseSavedOffline(candidate)
                resuming = (candidate, operation, generation, false)
            }
            start(candidate, operation: operation, id: id, generation: generation, save: false)
        } catch {
            guard request == id, shell.generation == generation else { return }
            // After a storage failure the lifecycle refuses the next tap with restorationBlocked. Only a block
            // that the logout marker itself caused means there is nothing to restore.
            var nothingToRestore = error as? SessionFailure == .restorationBlocked
            if nothingToRestore, case .blocked(let cause) = session.state, cause != .restorationBlocked {
                nothingToRestore = false
            }
            state = nothingToRestore ? .signedOut : .storageUnavailable
            savedSignInUnreadable = !nothingToRestore
        }
    }

    public func signOut() { endSession(userRequested: true) }

    /// The server has already retired the account. Do not report a recoverable login.
    public func finishConfirmedDeletion() { endSession(userRequested: false) }

    private func endSession(userRequested: Bool) {
        identityWillChange?()
        guard let (id, generation) = begin() else { return }
        // The shell and all pending callbacks are fenced. Persist departure before
        // fallible auxiliary cleanup. A cache error must not prevent the Keychain attempt.
        let result = session.clearWithSettlement()
        guard request == id, shell.generation == generation else { return }
        var cacheFailed = false
        if let clearOffline { do { try clearOffline() } catch { cacheFailed = true } }
        do { try clearOfflineVault() } catch { cacheFailed = true }
        guard request == id, shell.generation == generation else { return }
        switch result {
        case .cleared:
            state = cacheFailed ? .storageUnavailable : .signedOut
            signOutIssue = userRequested && demoMode && cacheFailed ? .cleanupPending : nil
        case .failed:
            state = .storageUnavailable
            if userRequested && demoMode {
                signOutIssue = session.departureRecorded ? .cleanupPending : .unconfirmed
            }
        case .replaced: break
        }
    }

    /// Original account-cleanup exit: retire in-memory SDK material as well as
    /// its canonical secure slot. Does not clear another workflow's evidence.
    public func clearForAccountCleanup() throws {
        guard let (id, generation) = begin(cancelTask: false, cleanup: true) else { throw SessionFailure.staleOperation }
        let result = session.clearWithSettlement()
        guard request == id, shell.generation == generation else { throw SessionFailure.staleOperation }
        guard result == .cleared else { state = .storageUnavailable; throw SessionFailure.storageUnavailable }
        do {
            try clearOfflineVault()
        } catch {
            state = .storageUnavailable
            throw error
        }
        state = .signedOut
    }

    /// A system interruption is still the same foreground session. Only a true
    /// background transition retires its clients; the App masks interrupted UI.
    public func sceneChanged(_ phase: ScenePhase) {
        switch phase {
        case .active: resume()
        case .inactive: if awaitingFirstVerification { suspend() }
        case .background: suspend()
        @unknown default: suspend()
        }
    }

    /// Backgrounding fences visible data; it never clears the Keychain credential.
    public func suspend() {
        guard active != nil || state == .checking || isResuming else { return }
        let previous = active.map { ($0.0, $0.1, false) } ?? resuming.flatMap { candidate in
            candidate.generation == shell.generation ? (candidate.material, candidate.operation, candidate.save) : nil
        }
        guard begin(keepUnreachable: true) != nil else { return }
        if let previous, session.isCurrent(previous.1) {
            resuming = (previous.0, previous.1, shell.generation, previous.2)
            state = .paused
        } else { unreachable = nil; state = .signedOut }
    }

    /// Revalidate only the already-active in-memory session, never load Keychain automatically.
    public func resume() {
        guard state == .paused || (state == .networkUnknown && isResuming) else { return }
        let enteringForeground = state == .paused
        let previous = active.map { ($0.0, $0.1, false) } ?? resuming.map { ($0.material, $0.operation, $0.save) }
        guard let previous, session.isCurrent(previous.1), let (id, generation) = begin(keepUnreachable: true) else { return }
        resuming = (previous.0, previous.1, generation, previous.2)
        guard demoMode, !awaitingFirstVerification, enteringForeground, !previous.2, let refresh else {
            start(previous.0, operation: previous.1, id: id, generation: generation, save: previous.2)
            return
        }
        state = .checking
        task = Task { [weak self] in
            guard let self else { return }
            do {
                let renewed = try await refresh(previous.0)
                guard !Task.isCancelled, self.current(id, generation, previous.1) else { return }
                if let renewed {
                    let operation = try self.session.beginTrustedSDKSave()
                    self.resuming = (renewed, operation, generation, true)
                    self.start(renewed, operation: operation, id: id, generation: generation, save: true)
                } else {
                    self.start(previous.0, operation: previous.1, id: id, generation: generation, save: false)
                }
            } catch {
                guard !Task.isCancelled, self.current(id, generation, previous.1) else { return }
                switch error as? DemoAccountExchangeFailure {
                case .expired: _ = self.settleDemoDenial(.expired)
                case .rejected: _ = self.settleDemoDenial(.serverRejected)
                default:
                    // A failed renewal is not sign-out. The unchanged credential
                    // still requires ordinary server verification before use.
                    self.start(previous.0, operation: previous.1, id: id, generation: generation, save: false)
                }
            }
        }
    }

    private func start(_ candidate: SessionMaterial, operation: SessionOperation,
                       id: UUID, generation: ShellGeneration, save: Bool) {
        state = .checking
        task = Task { [weak self] in
            guard let self else { return }
            let result = await self.verify(candidate)
            await self.settleVerification(result, candidate: candidate, operation: operation, id: id,
                                          generation: generation, save: save)
        }
    }

    private func settleVerification(_ result: DevelopmentSessionCheck, candidate: SessionMaterial,
                                    operation: SessionOperation, id: UUID, generation: ShellGeneration,
                                    save: Bool, formalAttemptID: UUID? = nil) async {
        guard !Task.isCancelled, current(id, generation, operation),
              formalAttemptID == nil || formalAttemptID == formalSignInID else { return }
        if settleDemoDenial(result) { return }
        // #2854: any answer from the server ends "could not connect", before any step below can return early.
        if result != .networkUnknown { unreachable = nil }
        switch result {
        case .accepted(let account):
            do {
                if save { try session.save(candidate, for: operation, confirmedProvider: providerSession) }
                guard current(id, generation, operation) else { return }
                // Retire only this verified identity's local cleanup fence.
                // Each domain still requires its own current session/binding.
                shell.messageBindingBlocked = false
                try activate(candidate, session, operation)
                guard current(id, generation, operation) else { return }
                awaitingFirstVerification = false
                active = (candidate, operation)
                state = .signedIn(account)
            } catch {
                guard request == id, shell.generation == generation,
                      session.ownsOperation(operation) else { return }
                shell.messageBindingBlocked = true
                invalidate()
                guard request == id, shell.generation == generation else { return }
                state = .storageUnavailable
            }
        case .rejected: state = .rejected
        case .serverRejected:
            do {
                try serverRejected?(candidate)
                try await rejectedContext?(candidate, session, operation)
                guard current(id, generation, operation) else { return }
                state = .rejected
            } catch {
                guard current(id, generation, operation) else { return }
                state = .storageUnavailable
            }
        case .expired: state = .expired
        case .networkUnknown:
            session.noteNetworkUnknown()
            // Only a saved sign-in being resumed has something on this phone to show.
            unreachable = resuming != nil ? candidate : nil
            state = .networkUnknown
        }
        if request == id {
            task = nil
            let localActivationFailed: Bool
            if case .accepted = result {
                localActivationFailed = state == .storageUnavailable && session.isCurrent(operation)
            } else { localActivationFailed = false }
            // Preserve only a still-current verified candidate for explicit retry.
            // Business remains fenced, and rejected/expired/uncertain-save sessions stay excluded.
            if result != .networkUnknown && !localActivationFailed { resuming = nil }
        }
    }
}
