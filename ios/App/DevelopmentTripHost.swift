#if G2C_DEMO_BETA || G2C_APP_STORE_RELEASE || (DEBUG && (targetEnvironment(simulator) || (os(iOS) && G2C_M4_DEVICE_ACCEPTANCE)))
import Foundation
import Darwin
import CryptoKit
import CJShell
#if G2C_DEMO_BETA || G2C_APP_STORE_RELEASE
import CJLioUser
#endif
import CJTripClient
import CJManualPreviewClient
import CJMessageHTTP
import CJMessageClient
import CJRunClient
import CJOfflineTrip
import CJMemoryClient
import CJNeedsClient
import CJFeedbackClient
import CJCleanupClient
import CJMessageKeyBridge
import CJMessageKeys
import CJSession
import CJAPI
import HTTPTypes
import OpenAPIRuntime
import Observation

private var developmentHostEnvironment: [String: String] {
    #if G2C_DEMO_BETA || G2C_APP_STORE_RELEASE
    return [:]
    #else
    return ProcessInfo.processInfo.environment
    #endif
}

/// Provision only already-provided journal families before device enrollment.
/// No ciphertext/key is fabricated, and the offline cache is excluded until a
/// sealed formal sync provisions it. Old unconfigured roots retain their shape.
@MainActor private func provisionJournalSiblings(of base: URL, suffixes: [String]) throws {
    #if !G2C_DEMO_BETA && !G2C_APP_STORE_RELEASE
    let environment = developmentHostEnvironment
    guard environment["G2C_DEV_ACCOUNT_MODE"] == "1", let profile = environment["G2C_DEV_CLEANUP_PROFILE"], ["device-v3", "device-v4"].contains(profile) else { return }
    #endif
    // Resolve only the OS-supplied Application Support alias. App descendants
    // are appended unchanged and still undergo the physical no-follow walk.
    let support = try FileManager.default.url(for: .applicationSupportDirectory, in: .userDomainMask,
        appropriateFor: nil, create: true)
    guard base.isFileURL, let physical = realpath(support.path, nil) else { throw CleanupFailure.unavailable }
    defer { free(physical) }
    let physicalSupport = URL(fileURLWithPath: String(cString: physical))
    let parts = base.pathComponents, supplied = support.pathComponents, resolved = physicalSupport.pathComponents
    let relative: [String]
    if parts.starts(with: supplied) { relative = Array(parts.dropFirst(supplied.count)) }
    else if parts.starts(with: resolved) { relative = Array(parts.dropFirst(resolved.count)) }
    else { throw CleanupFailure.unavailable }
    guard !relative.isEmpty, relative.allSatisfy({ $0 != "." && $0 != ".." }) else { throw CleanupFailure.unavailable }
    let physicalBase = relative.reduce(physicalSupport) { $0.appendingPathComponent($1, isDirectory: true) }
    let original = try DeviceCleanupDirectory(existingPrivateDirectory: physicalBase)
    let parentURL = physicalBase.deletingLastPathComponent()
    let parent = try DeviceCleanupDirectory(existingPrivateDirectory: parentURL)
    let fd = open(parentURL.path, O_RDONLY | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC)
    guard fd >= 0 else { throw CleanupFailure.unavailable }; defer { close(fd) }
    var entry = stat()
    guard fstat(fd, &entry) == 0,
          try parent.identityReference() == "directory:" + String(entry.st_dev) + ":" + String(entry.st_ino) else { throw CleanupFailure.stale }
    for suffix in suffixes {
        try original.validateIdentity(); try parent.validateIdentity()
        let name = base.lastPathComponent + "." + suffix
        guard mkdirat(fd, name, 0o700) == 0 || errno == EEXIST else { throw CleanupFailure.unavailable }
        _ = try parent.child(name) // Exact private directory, never a link or unknown descendant.
    }
    guard fsync(fd) == 0 else { throw CleanupFailure.exchangeUnknown }
    try original.validateIdentity(); try parent.validateIdentity()
}

@MainActor private func provisionCurrentMemoryFamilies(_ root: URL) throws {
    #if !G2C_DEMO_BETA && !G2C_APP_STORE_RELEASE
    guard developmentHostEnvironment["G2C_DEV_CLEANUP_PROFILE"] == "device-v4" else { return }
    #endif
    try provisionJournalSiblings(of: root, suffixes: ["erasure-v1", "erasure-v1.CJMemoryErasureObservationsV1",
        "candidate-v1", "candidate-v1.CJMemoryCandidateRejectionsV1"])
}

@MainActor struct DevelopmentSessionLease {
    let session: SessionLifecycle
    let operation: SessionOperation
}

@MainActor private final class DevelopmentSessionPersistence: SessionPersistence {
    private var material: SessionMaterial?
    func load() throws -> SessionMaterial? { material }
    func save(_ material: SessionMaterial) throws { self.material = material }
    func clearAndBlock() throws { material = nil }
}

@MainActor private final class DevelopmentLifetime {
    var active = true
    let session: SessionLifecycle
    let operation: SessionOperation
    let trip: TripBinding
    let shell: ShellState
    let generation: ShellGeneration
    let ownsSession: Bool
    init(configuration: DevelopmentSessionConfiguration, shell: ShellState, lease: DevelopmentSessionLease?) throws {
        self.shell = shell; generation = shell.generation
        ownsSession = lease == nil
        if let lease {
            guard lease.session.isCurrent(lease.operation) else { throw SessionFailure.staleOperation }
            session = lease.session; operation = lease.operation
        } else {
            session = SessionLifecycle(persistence: DevelopmentSessionPersistence(), restorePolicy: .userInitiatedOnly)
            operation = try session.beginTrustedSDKSave()
            try session.save(SessionMaterial(trustedSDKBytes: Data(configuration.token.utf8)), for: operation)
        }
        trip = TripBinding(environment: configuration.environmentID, account: configuration.accountID,
                           generation: UUID(), selection: UUID())
    }
    var current: TripBinding? {
        active && session.isCurrent(operation) && shell.generation == generation ? trip : nil
    }
}

/// Only this explicitly configured DEBUG simulator root grants TripLiveWrites.
/// It uses the signed app_from_environment local fixture, never a production host.
@MainActor final class DevelopmentTripHost {
    let id = UUID()
    let trips: TripContainerHost
    #if G2C_DEMO_BETA || G2C_APP_STORE_RELEASE
    let lioTripLibrary: LioTripLibrary?
    let lioTranslationRelay: LioRelayTranslationClient?
    let lioTaxiRelay: LioTaxiRelayClient?
    let lioCurrencyRelay: LioCurrencyRelayClient?
    let lioNearbyRelay: LioNearbyRelayClient?
    let lioHotelRelay: LioHotelRelayClient?
    let lioTransportRelay: LioTransportRelayClient?
    let lioRoadbookRelay: LioRoadbookRelayClient?
    let lioMenuRelay: LioMenuRelayClient?
    let lioJourney: LioJourneyClient?
    let lioProfileSetup: LioProfileSetupClient?
    let lioAvatar: LioAvatarClient?
    /// A-8 (#2852): TRIP-REMINDERS.1. nil while `G2CRemindersEnabled` is off, so nothing asks the route.
    let lioTripReminders: LioTripReminderClient?
    /// B115-C (#2969): StoreKit 2 JWS backend verification & Postgres ledger sync hook.
    let lioStoreKitSyncHandler: LioTripPassStore.EntitlementSyncHandler
    /// B115-C (#2969): Signed-in backend endpoint & bearer provider for Call Lio live ticket issuance.
    let lioCallLioEndpoint: URL
    let lioCallLioBearerProvider: @Sendable () async -> String?
    #endif
    let messages: DevelopmentMessageHost
    #if DEBUG
    let memory: DevelopmentMemoryHost?
    #endif
    let typedMemory: DevelopmentTypedMemoryHost?
    let needs: DevelopmentNeedsHost?
    let structuredTrips: StructuredTripHost?
    let feedback: DevelopmentFeedbackHost?
    let memoryHistory: DevelopmentMemoryHistoryHost?
    private let lifetime: DevelopmentLifetime
    private let keys: ScopedMessageKeyProvider

    init(configuration: DevelopmentSessionConfiguration, shell: ShellState, lease: DevelopmentSessionLease? = nil,
         offline: OfflineTripController? = nil, memoryExtensionsAllowed: Bool = false,
         betaComposition: DevelopmentBetaComposition? = nil) throws {
        let environment = developmentHostEnvironment
        if let betaComposition {
            guard lease != nil, memoryExtensionsAllowed, configuration.endpoint == betaComposition.endpoint else {
                throw DevelopmentBetaComposition.Failure.invalidConfiguration
            }
        } else if environment[DevelopmentBetaComposition.setting] != nil {
            throw DevelopmentBetaComposition.Failure.invalidConfiguration
        }
        let historyProfile = try DevelopmentMemoryHistoryProfile.read(environment)
        guard historyProfile == nil || lease != nil else { throw MemoryFailure.unconfigured }
        let feedbackProfile = try betaComposition?.feedback ?? DevelopmentFeedbackProfile.read(environment)
        let messageProfile=try DevelopmentMessageProfile.read(environment)
        let typedMode = try betaComposition?.typedMemory ?? DevelopmentTypedMode.read(environment,messageProfile:messageProfile)
        let erasureEndpoint: URL?
        if let betaComposition {
            erasureEndpoint = betaComposition.endpoint
        } else if environment["G2C_DEV_MEMORY_ERASURE_URL"] != nil {
            guard memoryExtensionsAllowed, lease != nil, typedMode != nil,
                  let endpoint = DevelopmentSessionConfiguration.readEndpoint(environment, key: "G2C_DEV_MEMORY_ERASURE_URL") else { throw MemoryFailure.unconfigured }
            erasureEndpoint = endpoint
        } else { erasureEndpoint = nil }
        let candidateEndpoint: URL?
        if environment["G2C_DEV_MEMORY_CANDIDATE_URL"] != nil {
            guard memoryExtensionsAllowed, lease != nil, typedMode != nil,
                  let endpoint = DevelopmentSessionConfiguration.readEndpoint(environment, key: "G2C_DEV_MEMORY_CANDIDATE_URL") else { throw MemoryFailure.unconfigured }
            candidateEndpoint = endpoint
        } else { candidateEndpoint = nil }
        let needsProfile = try betaComposition?.needs ?? DevelopmentNeedsProfile.read(environment)
        let tripEditingProfile = try betaComposition?.manualEditing ?? DevelopmentTripEditingProfile.read(environment)
        let tripDiscussions=messageProfile == .discussion,scopedEdits=messageProfile == .edit || messageProfile == .editResults
        let scopedResults=messageProfile == .editResults
        let needsPlanning = betaComposition != nil || messageProfile == .planning
        let travelProfile = try messageProfile == .planning ? DevelopmentTravelProfile.read(environment) : typedMode?.travel
        let answerProfile=try DevelopmentSessionConfiguration.toolAnswerProfile(environment)
        try messageProfile?.validate(typed:typedMode,needs:needsProfile,answer:answerProfile,
            travel:travelProfile,legacyProposal:configuration.proposalID != nil)
        let endpoint = try MessageEndpoint(url: configuration.endpoint, maximumRequestBytes: tripEditingProfile == nil ? 4096 : 1_000_000,
            maximumResponseBytes: 1_000_000, allowLoopbackHTTP: true)
        let lifetime = try DevelopmentLifetime(configuration: configuration, shell: shell, lease: lease)
        self.lifetime = lifetime
        let namespace = MessageKeyNamespace(environment: lifetime.trip.environment, account: lifetime.trip.account,
                                             purpose: .localTripPendingV1)
        let applicationID = try DevelopmentKeychainIdentity.read()
        keys = try ScopedMessageKeyProvider(namespace: namespace, applicationIdentifier: applicationID,
                                             protection: .whenUnlockedThisDeviceOnly)
        let files = FileManager.default
        let support = try files.url(for: .applicationSupportDirectory, in: .userDomainMask,
                                    appropriateFor: nil, create: true)
        let directory = support.appendingPathComponent("G2CDevelopmentTrip", isDirectory: true)
            .appendingPathComponent(namespace.environment.uuidString, isDirectory: true)
            .appendingPathComponent(namespace.account.uuidString, isDirectory: true)
        try files.createDirectory(at: directory, withIntermediateDirectories: true, attributes: [.posixPermissions: 0o700])
        let root = directory.resolvingSymlinksInPath()
        let existing = try keys.existing(expectedID: nil, for: keys.begin(.lookup))
        let key: MessageEncryptionKey
        if let existing { key = existing }
        else {
            try TripPendingStore.requireEmptyNamespace(directory: root)
            let scopedDirectories = ["ScopedOriginals","ScopedReceipts","NeedsPlanningOriginals","NeedsPlanningReceipts"].map { root.appendingPathExtension($0) }
            for path in scopedDirectories where files.fileExists(atPath: path.path) {
                guard try files.contentsOfDirectory(atPath: path.path).isEmpty else { throw TripFailure.keyUnavailable }
            }
            key = try keys.create(storageState: .confirmedEmpty, for: keys.begin(.create))
        }
        try provisionJournalSiblings(of: root, suffixes: ["CJTripManual", "CJTripManual.CJTripManualRejections"])
        let store = try TripPendingStore(directory: root, maximumBytes: 1_000_000, maximumRecords: 100,
            binding: lifetime.trip, expectedKeyID: key.id, provider: keys)
        let transport = try NoRedirectTransport(requestTimeout: 10, resourceTimeout: 20)
        let credentials: TripCredentialCallback = { binding in
            guard lifetime.current == binding else { return nil }
            return configuration.token
        }
        let client: TripClient
        if tripEditingProfile != nil {
            client = try TripClient(developmentManual: endpoint, credentials: credentials, currentBinding: { lifetime.current },
                session: lifetime.session, sessionOperation: lifetime.operation, pendingStore: store,
                requestTimeout: 10, resourceTimeout: 20, maximumJournalBytes: 4_000_000, maximumJournalRecords: 100)
        } else {
            #if os(iOS) && !targetEnvironment(simulator) && G2C_M4_DEVICE_ACCEPTANCE
            client = try TripClient(developmentDevice: endpoint, credentials: credentials, currentBinding: { lifetime.current },
                session: lifetime.session, sessionOperation: lifetime.operation, pendingStore: store, liveTransport: transport, liveWrites: TripLiveWrites())
            #else
            client = TripClient(endpoint: endpoint, credentials: credentials, currentBinding: { lifetime.current },
                session: lifetime.session, sessionOperation: lifetime.operation, pendingStore: store, liveTransport: transport, liveWrites: TripLiveWrites())
            #endif
        }
        #if G2C_DEMO_BETA || G2C_APP_STORE_RELEASE
        let relaySessionIsCurrent: @MainActor () -> Bool = { lifetime.current == lifetime.trip }
        let relayBearer: @MainActor () -> String? = {
            guard relaySessionIsCurrent() else { return nil }
            return configuration.token
        }
        lioTaxiRelay = LioTaxiRelayClient.internalBeta(endpoint: endpoint, isCurrent: relaySessionIsCurrent,
                                                       bearer: relayBearer)
        lioTranslationRelay = LioRelayTranslationClient.internalBeta(endpoint: endpoint, isCurrent: relaySessionIsCurrent,
                                                                     bearer: relayBearer)
        lioCurrencyRelay = LioCurrencyRelayClient.internalBeta(endpoint: endpoint, isCurrent: relaySessionIsCurrent,
                                                               bearer: relayBearer)
        lioNearbyRelay = LioNearbyRelayClient.internalBeta(endpoint: endpoint, isCurrent: relaySessionIsCurrent,
                                                           bearer: relayBearer)
        lioHotelRelay = LioHotelRelayClient.internalBeta(endpoint: endpoint, isCurrent: relaySessionIsCurrent,
                                                         bearer: relayBearer)
        lioTransportRelay = LioTransportRelayClient.internalBeta(endpoint: endpoint, isCurrent: relaySessionIsCurrent,
                                                                 bearer: relayBearer)
        // ROADBOOK.1 answers up to eight places per call (tens of KB); this endpoint allows 1 MB.
        lioRoadbookRelay = LioRoadbookRelayClient.internalBeta(endpoint: endpoint, isCurrent: relaySessionIsCurrent,
                                                               bearer: relayBearer)
        // MENU.1 replies are capped at 256 KB by the client; the menu photo is the request body.
        lioMenuRelay = LioMenuRelayClient.internalBeta(endpoint: endpoint, isCurrent: relaySessionIsCurrent,
                                                       bearer: relayBearer)
        // TRIP-REMINDERS.1 (A-8 #2852): none while `G2CRemindersEnabled` is off.
        lioTripReminders = LioTripReminderClient.internalBeta(endpoint: endpoint, isCurrent: relaySessionIsCurrent,
                                                              bearer: relayBearer)
        // ME-PROFILE.1 (#1883): none while `G2COnboardingProfileEnabled` is off.
        lioProfileSetup = LioProfileSetupClient.internalBeta(
            endpoint: endpoint, owner: .init(environment: configuration.environmentID, account: configuration.accountID),
            isCurrent: relaySessionIsCurrent, bearer: relayBearer)
        lioAvatar = LioAvatarClient.internalBeta(
            endpoint: endpoint, owner: .init(environment: configuration.environmentID, account: configuration.accountID),
            isCurrent: relaySessionIsCurrent, bearer: relayBearer)
        // JOURNEY@1 (#2644): replies carry a whole Trip; the client caps them at 4.5 MB.
        lioJourney = LioJourneyClient.internalBeta(
            endpoint: endpoint, owner: .init(environment: configuration.environmentID, account: configuration.accountID),
            isCurrent: relaySessionIsCurrent, bearer: relayBearer)
        // B115-C (#2969): Bind signed session bearer to StoreKit 2 Trip Pass + Voice Pack backend sync & Call Lio live transport.
        let signedInBearer: @Sendable () async -> String? = { await MainActor.run { relayBearer() } }
        lioCallLioEndpoint = configuration.endpoint
        lioCallLioBearerProvider = signedInBearer
        lioStoreKitSyncHandler = LioTripPassStore.makeBackendEntitlementSyncHandler(
            endpoint: configuration.endpoint,
            bearer: signedInBearer
        )
        if tripEditingProfile != nil {
            lioTripLibrary = LioTripLibrary(list: {
                var rows: [StructuredTripSummary] = []
                var cursor: StructuredTripCursor?
                repeat {
                    try Task.checkCancellation()
                    let request = try client.prepareStructuredPage(limit: 20, after: cursor, binding: lifetime.trip)
                    let page = try await client.structuredPage(for: request)
                    rows.append(contentsOf: page.trips)
                    cursor = page.next
                } while cursor != nil
                return rows
            }, detail: { id in
                let request = try client.prepareStructuredDetail(id: id, binding: lifetime.trip)
                guard let snapshot = try await client.structuredDetail(for: request) else { return nil }
                return try client.withCurrentStructuredSnapshot(snapshot) { _, record, _, _ in record }
            })
        } else {
            lioTripLibrary = nil
        }
        #endif
        trips = TripContainerHost(shell: shell)
        guard trips.bind(TripContainerBinding(client: client, trip: lifetime.trip, shellGeneration: shell.generation,
            session: lifetime.session, sessionOperation: lifetime.operation, pageSize: 20,
            proposalID: configuration.proposalID, synthetic: false, offline: offline, currentBinding: { lifetime.current })) else {
            throw TripFailure.staleBinding
        }
        let makeNeeds = { try needsProfile.map { profile in
            try DevelopmentNeedsHost(configuration:configuration,profile:profile,shell:shell,
                session:lifetime.session,operation:lifetime.operation,isCurrent:{lifetime.current != nil})
        } }
        let messageNeeds=scopedEdits || needsPlanning
        let preparedNeeds=try messageNeeds ? makeNeeds() : nil
        let currentNeeds:(@MainActor ()->MessageNeedsSelection?)?
        if let preparedNeeds {
            currentNeeds = { [weak preparedNeeds] in
                do { return try preparedNeeds?.host.currentMessageSelection() }
                catch { return nil } // unavailable saved source; never substitute a draft/default
            }
        } else { currentNeeds=nil }
        messages = try DevelopmentMessageHost(configuration: configuration, shell: shell,
            session: lifetime.session, operation: lifetime.operation,travelProfile:travelProfile,tripDiscussions:tripDiscussions,
            scopedEdits:scopedEdits,scopedResults:scopedResults,needsPlanning:needsPlanning,currentNeeds:currentNeeds,isCurrent: { lifetime.current != nil })
        if scopedEdits {
            let originals = root.appendingPathExtension("ScopedOriginals")
            let receipts = root.appendingPathExtension("ScopedReceipts")
            for path in [originals, receipts] {
                try files.createDirectory(at: path, withIntermediateDirectories: true, attributes: [.posixPermissions: 0o700])
            }
            let scopedEndpoint = try MessageEndpoint(url: configuration.endpoint, maximumRequestBytes: 32768,
                maximumResponseBytes: 4_000_000, allowLoopbackHTTP: true)
            let scoped = try ScopedTripClient(endpoint: scopedEndpoint, binding: lifetime.trip, credentials: { binding in
                guard lifetime.current == binding else { return nil }; return configuration.token
            }, validate: { guard lifetime.current != nil else { throw TripFailure.staleBinding } },
                directory: originals, receiptDirectory: receipts, expectedKeyID: key.id, provider: keys)
            messages.messages.configureScopedCandidates(scoped)
            if scopedResults {
                let display=try ScopedDisplayClient(endpoint:scopedEndpoint,binding:lifetime.trip,credentials:{ binding in
                    guard lifetime.current == binding else { return nil };return configuration.token
                },validate:{ guard lifetime.current != nil else { throw TripFailure.staleBinding } })
                messages.messages.configureScopedDisplays(display,runs:messages.runs)
            }
        }
        if needsPlanning {
            let originals=root.appendingPathExtension("NeedsPlanningOriginals"),receipts=root.appendingPathExtension("NeedsPlanningReceipts")
            for path in [originals,receipts] {
                try files.createDirectory(at:path,withIntermediateDirectories:true,attributes:[.posixPermissions:0o700])
            }
            let planningEndpoint=try MessageEndpoint(url:configuration.endpoint,maximumRequestBytes:32768,maximumResponseBytes:4_000_000,allowLoopbackHTTP:true)
            let planning=try NeedsPlanningClient(endpoint:planningEndpoint,binding:lifetime.trip,credentials:{ binding in
                guard lifetime.current==binding else { return nil };return configuration.token
            },validate:{guard lifetime.current != nil else {throw TripFailure.staleBinding}},directory:originals,receiptDirectory:receipts,expectedKeyID:key.id,provider:keys)
            messages.messages.configurePlanningCandidates(planning)
        }
        needs=try messageNeeds ? preparedNeeds : makeNeeds()
        #if DEBUG
        memory = try typedMode == nil ? DevelopmentMemoryProfile.read(environment).map { profile in
            try DevelopmentMemoryHost(configuration: configuration, profile: profile, shell: shell,
                session: lifetime.session, operation: lifetime.operation, isCurrent: { lifetime.current != nil })
        } : nil
        #endif
        if let typedMode {
            guard let travel = messages.travelSelection else { throw MemoryFailure.unconfigured }
            #if G2C_DEMO_BETA || G2C_APP_STORE_RELEASE
            let clearLioChoices: (@MainActor (MemoryBinding, String) throws -> Void)? = { [actions = messages.lioMemoryActions] binding, itemID in
                try actions.clearErasedItem(itemID, environment: binding.environment, account: binding.account)
            }
            #else
            let clearLioChoices: (@MainActor (MemoryBinding, String) throws -> Void)? = nil
            #endif
            typedMemory = try DevelopmentTypedMemoryHost(configuration:configuration,mode:typedMode,shell:shell,
                session:lifetime.session,operation:lifetime.operation,travel:travel,messages:messages.messages,
                isCurrent:{lifetime.current != nil}, erasureEndpoint: erasureEndpoint, candidateEndpoint: candidateEndpoint,
                clearAdditionalOriginals: clearLioChoices)
        } else { typedMemory = nil }
        if tripEditingProfile != nil {
            let needsHost = needs?.host
            structuredTrips = StructuredTripHost(shell: shell, client: client, binding: lifetime.trip,
                session: lifetime.session, sessionOperation: lifetime.operation, currentBinding: { lifetime.current },
                needsSelection: {
                    guard let snapshot = needsHost?.presentation?.snapshot else { return nil }
                    return try TripNeedsReference(id: snapshot.needs_id, expectedVersion: snapshot.version)
                }, readNeeds: {
                    guard let needsHost, let context = needsHost.captureAction(), let work = needsHost.prepareDetail(context: context) else { return }
                    await needsHost.perform(work)
                }, offline: offline)
        } else { structuredTrips = nil }
        let historyMessages = messages.messages
        memoryHistory = try historyProfile.map { _ in
            try DevelopmentMemoryHistoryHost(configuration: configuration, shell: shell, messages: historyMessages,
                session: lifetime.session, operation: lifetime.operation, isCurrent: { lifetime.current != nil })
        }
        feedback = try feedbackProfile.map { _ in
            try DevelopmentFeedbackHost(configuration: configuration, shell: shell, session: lifetime.session,
                operation: lifetime.operation, isCurrent: { lifetime.current != nil })
        }
        shell.selectedTab = .trips
        // Disk restoration only selects an original action for GET reconciliation;
        // it never prepares or submits another action, even while the API is offline.
        trips.loadPending(context: trips.captureAction())
        if let original = trips.presentation?.pendingActions.first,
           trips.selectPending(original.actionID, context: trips.captureAction()) {
            shell.tripPath = [.originalAction]
        }
    }

    func invalidate() {
        lifetime.active = false
        memoryHistory?.invalidate()
        feedback?.invalidate()
        messages.invalidate()
        #if DEBUG
        memory?.invalidate()
        #endif
        typedMemory?.invalidate()
        needs?.invalidate()
        structuredTrips?.invalidate()
        trips.invalidate()
        keys.invalidate()
        if lifetime.ownsSession { _ = lifetime.session.clearWithSettlement() }
    }
}

/// Current account and real selected MESSAGE conversation, with a separate
/// history journal domain in the existing canonical Memory key namespace.
@MainActor final class DevelopmentMemoryHistoryHost {
    let host: MemoryHistoryContainerHost
    private let keys: ScopedMessageKeyProvider
    init(configuration: DevelopmentSessionConfiguration, shell: ShellState, messages: AssistantMessageHost,
         session: SessionLifecycle, operation: SessionOperation, isCurrent: @escaping @MainActor () -> Bool) throws {
        let binding = MemoryBinding(environment: configuration.environmentID, account: configuration.accountID,
                                    generation: UUID(), selection: UUID())
        let generation = shell.generation
        let namespace = MessageKeyNamespace(environment: binding.environment, account: binding.account, purpose: .localMemoryPendingV1)
        let applicationID = try DevelopmentKeychainIdentity.read()
        let keys = try ScopedMessageKeyProvider(namespace: namespace, applicationIdentifier: applicationID,
                                                protection: .whenUnlockedThisDeviceOnly)
        let files = FileManager.default
        let support = try files.url(for: .applicationSupportDirectory, in: .userDomainMask, appropriateFor: nil, create: true)
        let legacy = support.appendingPathComponent("G2CDevelopmentMemory", isDirectory: true)
            .appendingPathComponent(binding.environment.uuidString, isDirectory: true)
            .appendingPathComponent(binding.account.uuidString, isDirectory: true)
        try files.createDirectory(at: legacy, withIntermediateDirectories: true, attributes: [.posixPermissions: 0o700])
        try provisionCurrentMemoryFamilies(legacy)
        let key: MessageEncryptionKey
        if let existing = try keys.existing(expectedID: nil, for: keys.begin(.lookup)) { key = existing }
        else {
            // This accepted helper checks every account-owned sibling journal,
            // including history-v1, before any new canonical key is created.
            guard try DevelopmentMemoryStorageNamespace.isEmpty(legacyRoot: legacy, files: files) else { throw MemoryFailure.keyUnavailable }
            key = try keys.create(storageState: .confirmedEmpty, for: keys.begin(.create))
        }
        let root = legacy.appendingPathExtension("history-v1")
        if !files.fileExists(atPath: root.path) {
            try files.createDirectory(at: root, withIntermediateDirectories: false, attributes: [.posixPermissions: 0o700])
        }
        try provisionJournalSiblings(of: root, suffixes: ["CJMemoryHistoryRejectionsV1"])
        let store = try MemoryHistoryPendingStore(directory: root, maximumBytes: 100_000, maximumRecords: 100,
            binding: binding, expectedKeyID: key.id, provider: keys)
        let current: @MainActor () -> MemoryBinding? = {
            isCurrent() && session.isCurrent(operation) && shell.generation == generation && !shell.messageBindingBlocked ? binding : nil
        }
        let endpoint = try MemoryEndpoint(url: configuration.endpoint, maximumRequestBytes: 32768, maximumResponseBytes: 65536, allowLoopbackHTTP: true)
        let client = try MemoryHistoryClient(development: endpoint, credentials: { captured in
            guard current() == captured else { return nil }; return configuration.token
        }, currentBinding: current, currentConversation: { [weak messages] in
            guard current() != nil else { return nil }; return messages?.selectedConversation
        }, session: session, sessionOperation: operation, pendingStore: store, requestTimeout: 10, resourceTimeout: 20)
        host = MemoryHistoryContainerHost(shell: shell)
        guard host.bind(MemoryHistoryContainerBinding(client: client, memory: binding, shellGeneration: generation,
            messages: messages, session: session, sessionOperation: operation, currentBinding: current)) else { throw MemoryFailure.staleBinding }
        self.keys = keys
    }
    func invalidate() { host.invalidate(); keys.invalidate() }
}

/// Two independent feedback surfaces, sharing only the canonical account-scoped key.
/// These files are original feedback attempts, not a second MESSAGE journal.
@MainActor final class DevelopmentFeedbackHost {
    let answer: FeedbackContainerHost
    let general: FeedbackContainerHost
    /// #1753: Lio's "Not helpful" under answers. Its own client over the same Answer folder and key as `answer`,
    /// never `answer`'s client, so neither surface can retire the other's work.
    let lioAnswer: LioAnswerFeedbackHost
    private static let maximumRecords = 100
    private let keys: ScopedMessageKeyProvider
    init(configuration: DevelopmentSessionConfiguration, shell: ShellState, session: SessionLifecycle,
         operation: SessionOperation, isCurrent: @escaping @MainActor () -> Bool) throws {
        let namespace = MessageKeyNamespace(environment: configuration.environmentID, account: configuration.accountID,
                                             purpose: .localFeedbackPendingV1)
        let applicationID = try DevelopmentKeychainIdentity.read()
        let keys = try ScopedMessageKeyProvider(namespace: namespace, applicationIdentifier: applicationID,
                                                protection: .whenUnlockedThisDeviceOnly)
        let files = FileManager.default
        let support = try files.url(for: .applicationSupportDirectory, in: .userDomainMask, appropriateFor: nil, create: true)
        let root = support.appendingPathComponent("G2CDevelopmentFeedback", isDirectory: true)
            .appendingPathComponent(namespace.environment.uuidString, isDirectory: true)
            .appendingPathComponent(namespace.account.uuidString, isDirectory: true)
        let answerDirectory = root.appendingPathComponent("Answer", isDirectory: true)
        let generalDirectory = root.appendingPathComponent("General", isDirectory: true)
        for directory in [answerDirectory, generalDirectory] {
            try files.createDirectory(at: directory, withIntermediateDirectories: true, attributes: [.posixPermissions: 0o700])
        }
        let key: MessageEncryptionKey
        if let existing = try keys.existing(expectedID: nil, for: keys.begin(.lookup)) { key = existing }
        else {
            // Neither surface can replace a missing key while any encrypted original remains.
            for directory in [answerDirectory, generalDirectory] {
                guard try files.contentsOfDirectory(atPath: directory.path).isEmpty else { throw FeedbackFailure.keyUnavailable }
            }
            key = try keys.create(storageState: .confirmedEmpty, for: keys.begin(.create))
        }
        let endpoint = try FeedbackEndpoint(url: configuration.endpoint, maximumRequestBytes: 16384,
                                             maximumResponseBytes: 1_000_000, allowLoopbackHTTP: true)
        let generation = shell.generation
        let makeCurrent: @MainActor (FeedbackAnswerSource?) -> (FeedbackBinding, @MainActor () -> FeedbackBinding?) = { source in
            let feedback = FeedbackBinding(environment: namespace.environment, account: namespace.account,
                                           generation: UUID(), selection: UUID())
            return (feedback, {
                guard isCurrent(), session.isCurrent(operation), shell.generation == generation,
                      !shell.messageBindingBlocked else { return nil }
                if let source, !source.isCurrent(session: session, operation: operation, generation: generation) { return nil }
                guard isCurrent(), session.isCurrent(operation), shell.generation == generation,
                      !shell.messageBindingBlocked else { return nil }
                return feedback
            })
        }
        let makeClient: @MainActor (URL, FeedbackBinding, @escaping @MainActor () -> FeedbackBinding?) throws -> FeedbackClient = {
            directory, feedback, current in
            let store = try FeedbackPendingStore(directory: directory, maximumBytes: 32768, maximumRecords: Self.maximumRecords,
                                                 binding: feedback, expectedKeyID: key.id, provider: keys)
            return try FeedbackClient(development: endpoint, credentials: { binding in
                guard current() == binding else { return nil }; return configuration.token
            }, currentBinding: current, session: session, sessionOperation: operation, pendingStore: store,
                requestTimeout: 10, resourceTimeout: 20)
        }
        let makeBinding: @MainActor (FeedbackAnswerSource?) throws -> FeedbackContainerBinding = { source in
            let (feedback, current) = makeCurrent(source)
            let client = try makeClient(source == nil ? generalDirectory : answerDirectory, feedback, current)
            return FeedbackContainerBinding(client: client, feedback: feedback, shellGeneration: generation,
                session: session, sessionOperation: operation, context: source?.context, runSource: source,
                synthetic: false, currentBinding: current)
        }
        answer = FeedbackContainerHost(shell: shell, surface: .answer, answerBinding: { try makeBinding($0) })
        general = FeedbackContainerHost(shell: shell, surface: .general)
        guard general.bind(try makeBinding(nil)) else { throw FeedbackFailure.staleBinding }
        let (lioFeedback, lioCurrent) = makeCurrent(nil)
        lioAnswer = LioAnswerFeedbackHost(client: try makeClient(answerDirectory, lioFeedback, lioCurrent),
                                          currentBinding: lioCurrent, maximumRecords: Self.maximumRecords)
        self.keys = keys
    }
    func invalidate() { lioAnswer.invalidate(); answer.invalidate(); general.invalidate(); keys.invalidate() }
}

/// Only an explicit DEBUG Simulator manual-v1 root activates these old HTTP
/// methods. A model preview neither constructs this capability nor selects IDs.
@MainActor final class DevelopmentNeedsHost {
    let host: NeedsContainerHost
    private let client: NeedsClient
    private let keys: ScopedMessageKeyProvider
    init(configuration: DevelopmentSessionConfiguration, profile: DevelopmentNeedsProfile, shell: ShellState,
         session: SessionLifecycle, operation: SessionOperation, isCurrent: @escaping @MainActor () -> Bool) throws {
        let binding = NeedsBinding(environment: configuration.environmentID, account: configuration.accountID,
                                   generation: UUID(), selection: UUID())
        let generation = shell.generation
        let namespace = MessageKeyNamespace(environment: binding.environment, account: binding.account, purpose: .localNeedsPendingV1)
        let applicationID = try DevelopmentKeychainIdentity.read()
        keys = try ScopedMessageKeyProvider(namespace: namespace, applicationIdentifier: applicationID,
                                            protection: .whenUnlockedThisDeviceOnly)
        let files = FileManager.default
        let support = try files.url(for: .applicationSupportDirectory, in: .userDomainMask, appropriateFor: nil, create: true)
        let directory = support.appendingPathComponent("G2CDevelopmentNeeds", isDirectory: true)
            .appendingPathComponent(binding.environment.uuidString, isDirectory: true)
            .appendingPathComponent(binding.account.uuidString, isDirectory: true)
        try files.createDirectory(at: directory, withIntermediateDirectories: true, attributes: [.posixPermissions: 0o700])
        let root = directory.resolvingSymlinksInPath()
        let key: MessageEncryptionKey
        if let existing = try keys.existing(expectedID: nil, for: keys.begin(.lookup)) { key = existing }
        else {
            // Reuse the filesystem-only adjacent-journal check. No Memory key
            // or Memory client is involved; a missing Needs key is never reset.
            guard try DevelopmentMemoryStorageNamespace.isEmpty(legacyRoot: directory, files: files) else { throw NeedsFailure.keyUnavailable }
            key = try keys.create(storageState: .confirmedEmpty, for: keys.begin(.create))
        }
        try provisionJournalSiblings(of: root, suffixes: ["CJNeedsRejections"])
        let store = try NeedsPendingStore(directory: root, maximumBytes: 1048576, maximumRecords: 100,
                                         binding: binding, expectedKeyID: key.id, provider: keys)
        let endpoint = try NeedsEndpoint(url: configuration.endpoint, maximumRequestBytes: 131072,
                                         maximumResponseBytes: 1048576, allowLoopbackHTTP: true)
        let current: @MainActor () -> NeedsBinding? = {
            isCurrent() && session.isCurrent(operation) && shell.generation == generation ? binding : nil
        }
        client = try NeedsClient(localEndpoint: endpoint, credentials: { captured in
            guard current() == captured else { return nil }
            return configuration.token
        }, currentBinding: current, session: session, sessionOperation: operation, pendingStore: store,
            requestTimeout: 10, resourceTimeout: 20)
        host = NeedsContainerHost(shell: shell)
        guard host.bind(NeedsContainerBinding(client: client, needs: binding, selectedNeedsID: profile.needsID,
            shellGeneration: generation, session: session, sessionOperation: operation, synthetic: true,
            currentBinding: current)) else { throw NeedsFailure.staleBinding }
        host.loadPending(context: host.captureAction()) // Local encrypted records only; never an automatic POST.
    }
    func invalidate() { host.invalidate(); client.invalidate(); keys.invalidate() }
}

#if DEBUG
/// The server receives the existing manual command, with no caller source/owner flags.
@MainActor final class DevelopmentMemoryHost {
    let host: MemoryContainerHost
    private let keys: ScopedMessageKeyProvider

    init(configuration: DevelopmentSessionConfiguration, profile: DevelopmentMemoryProfile, shell: ShellState,
         session: SessionLifecycle, operation: SessionOperation, isCurrent: @escaping @MainActor () -> Bool) throws {
        let binding = MemoryBinding(environment: configuration.environmentID, account: configuration.accountID,
                                    generation: UUID(), selection: UUID())
        let generation = shell.generation
        let namespace = MessageKeyNamespace(environment: binding.environment, account: binding.account, purpose: .localMemoryPendingV1)
        let applicationID = try DevelopmentKeychainIdentity.read()
        keys = try ScopedMessageKeyProvider(namespace: namespace, applicationIdentifier: applicationID,
                                            protection: .whenUnlockedThisDeviceOnly)
        let files = FileManager.default
        let support = try files.url(for: .applicationSupportDirectory, in: .userDomainMask, appropriateFor: nil, create: true)
        let directory = support.appendingPathComponent("G2CDevelopmentMemory", isDirectory: true)
            .appendingPathComponent(binding.environment.uuidString, isDirectory: true)
            .appendingPathComponent(binding.account.uuidString, isDirectory: true)
        try files.createDirectory(at: directory, withIntermediateDirectories: true, attributes: [.posixPermissions: 0o700])
        try provisionCurrentMemoryFamilies(directory)
        let root = directory.resolvingSymlinksInPath()
        let lifecycleRoot = root.appendingPathExtension("lifecycle")
        let managementURL = try DevelopmentMemoryProfile.managementEndpoint(developmentHostEnvironment)
        let key: MessageEncryptionKey
        if let existing = try keys.existing(expectedID: nil, for: keys.begin(.lookup)) { key = existing }
        else {
            guard try DevelopmentMemoryStorageNamespace.isEmpty(legacyRoot:directory,files:files) else { throw MemoryFailure.keyUnavailable }
            key = try keys.create(storageState: .confirmedEmpty, for: keys.begin(.create))
        }
        try provisionJournalSiblings(of: root, suffixes: ["CJMemoryRejections"])
        let store = try MemoryPendingStore(directory: root, maximumBytes: 100_000, maximumRecords: 100,
                                           binding: binding, expectedKeyID: key.id, provider: keys)
        let endpoint = try MemoryEndpoint(url: configuration.endpoint, maximumRequestBytes: 32768,
                                         maximumResponseBytes: 1_000_000, allowLoopbackHTTP: true)
        // The lifetime is shared with account/Trip/MESSAGE; callbacks cannot revive an old identity.
        let current: @MainActor () -> MemoryBinding? = {
            isCurrent() && session.isCurrent(operation) && shell.generation == generation ? binding : nil
        }
        let legacyWritesAllowed: Bool
        do { legacyWritesAllowed = try DevelopmentMemoryStorageNamespace.legacyWritesAllowed(legacyRoot:root) }
        catch { legacyWritesAllowed = false } // Unreadable storage cannot authorize a writer.
        let transport = try NoRedirectTransport.developmentMemory(endpoint: endpoint, requestTimeout: 10,
            resourceTimeout: 20, validate: {
                guard current() == binding else { throw MemoryFailure.staleBinding }
                guard try DevelopmentMemoryStorageNamespace.legacyWritesAllowed(legacyRoot:root) else { throw MemoryFailure.pendingRequiresQuery }
            })
        let credentials: MemoryCredentialCallback = { requested in
            guard current() == requested else { return nil }
            return configuration.token
        }
        let managementEndpoint = try managementURL.map {
            try MemoryEndpoint(url:$0,maximumRequestBytes:32768,maximumResponseBytes:65536,allowLoopbackHTTP:true)
        }
        let lifecycle: MemoryManagementPendingStore?
        if managementURL != nil {
            if !files.fileExists(atPath: lifecycleRoot.path) {
                try files.createDirectory(at: lifecycleRoot, withIntermediateDirectories: false, attributes: [.posixPermissions: 0o700])
            }
            try provisionJournalSiblings(of: lifecycleRoot, suffixes: ["CJMemoryManagementRejections"])
            lifecycle = try MemoryManagementPendingStore(directory: lifecycleRoot, maximumBytes: 100_000,
                maximumRecords: 100, binding: binding, expectedKeyID: key.id, provider: keys)
        } else { lifecycle = nil }
        let client: MemoryClient
        if !legacyWritesAllowed {
            client = MemoryClient(endpoint:endpoint,credentials:credentials,currentBinding:current,pendingStore:store,
                liveReadTransport:try NoRedirectTransport(requestTimeout:10,resourceTimeout:20),
                managementPendingStore:lifecycle,managementReadEndpoint:managementEndpoint)
        } else if let managementEndpoint,let lifecycle {
            let managementTransport = try NoRedirectTransport.developmentMemoryManagement(endpoint: managementEndpoint,
                requestTimeout: 10, resourceTimeout: 20, validate: {
                    guard current() == binding else { throw MemoryFailure.staleBinding }
                    guard try DevelopmentMemoryStorageNamespace.legacyWritesAllowed(legacyRoot:root) else { throw MemoryFailure.pendingRequiresQuery }
                })
            client = try MemoryClient(localEndpoint: endpoint, credentials: credentials, currentBinding: current,
                pendingStore: store, localTransport: transport, managementEndpoint: managementEndpoint,
                managementTransport: managementTransport, managementPendingStore: lifecycle)
        } else {
            client = try MemoryClient(localEndpoint: endpoint, credentials: credentials, currentBinding: current,
                pendingStore: store, localTransport: transport)
        }
        var options: [MemoryManualOption] = []
        for subject in profile.subjects {
            for slot in profile.slots.keys.sorted() {
                let policy = profile.slots[slot]!
                guard policy.collection_allowed,
                      let kind = Components.Schemas.MemoryManualSaveCommand.kindPayload(rawValue: policy.kind) else { continue }
                for extent in profile.extents {
                    let contexts: [String?] = extent == "current" ? profile.context_ids.map(Optional.some) : [nil]
                    for context in contexts {
                        let scope: Components.Schemas.MemoryManualSaveCommand.extentPayload = extent == "current" ? .current : .long_term
                        let scopeLabel = context.map { "Current conversation / 当前会话: " + $0 } ?? "Long term / 长期"
                        options.append(MemoryManualOption(id: UUID(), label: subject + " · " + slot + " · " + scopeLabel,
                            disclosure: "Save only what you explicitly enter for this subject and scope. Inference stays unconfirmed. / 仅保存你为该对象及范围明确输入的内容；推断仍待确认。"
                                + (context.map { " Conversation / 会话: " + $0 } ?? ""),
                            subject: subject, slot: slot, kind: kind, extent: scope, contextID: context))
                    }
                }
            }
        }
        host = MemoryContainerHost(shell: shell)
        guard host.bind(MemoryContainerBinding(client: client, memory: binding, shellGeneration: generation,
            pageSize: 20, manualOptions: options, synthetic: false, currentBinding: current)) else {
            throw MemoryFailure.staleBinding
        }
    }
    func invalidate() { host.invalidate(); keys.invalidate() }
}

#endif

/// One account/key namespace across wire versions. V1 recovery is query-only;
/// V2 has its own encrypted domain and cannot bypass unresolved V1 originals.
@MainActor final class DevelopmentTypedMemoryHost {
    let host: TypedMemoryContainerHost
    private let keys: ScopedMessageKeyProvider
    private let erasure: DevelopmentMemoryErasureComponents?
    private let candidates: DevelopmentMemoryCandidateComponents?
    init(configuration: DevelopmentSessionConfiguration,mode: DevelopmentTypedMode,shell: ShellState,
         session: SessionLifecycle,operation: SessionOperation,travel: TravelSelectionModel,messages: AssistantMessageHost,
         isCurrent: @escaping @MainActor () -> Bool, erasureEndpoint: URL? = nil, candidateEndpoint: URL? = nil,
         clearAdditionalOriginals: (@MainActor (MemoryBinding, String) throws -> Void)? = nil) throws {
        let binding = MemoryBinding(environment:configuration.environmentID,account:configuration.accountID,generation:UUID(),selection:UUID())
        let generation = shell.generation
        let namespace = MessageKeyNamespace(environment:binding.environment,account:binding.account,purpose:.localMemoryPendingV1)
        let applicationID = try DevelopmentKeychainIdentity.read()
        keys = try ScopedMessageKeyProvider(namespace:namespace,applicationIdentifier:applicationID,protection:.whenUnlockedThisDeviceOnly)
        let files = FileManager.default
        let support = try files.url(for:.applicationSupportDirectory,in:.userDomainMask,appropriateFor:nil,create:true)
        let directory = support.appendingPathComponent("G2CDevelopmentMemory",isDirectory:true)
            .appendingPathComponent(binding.environment.uuidString,isDirectory:true).appendingPathComponent(binding.account.uuidString,isDirectory:true)
        try files.createDirectory(at:directory,withIntermediateDirectories:true,attributes:[.posixPermissions:0o700])
        try provisionCurrentMemoryFamilies(directory)
        let key: MessageEncryptionKey
        if let existing = try keys.existing(expectedID:nil,for:keys.begin(.lookup)) { key = existing }
        else {
            guard try DevelopmentMemoryStorageNamespace.isEmpty(legacyRoot:directory,files:files) else { throw MemoryFailure.keyUnavailable }
            key = try keys.create(storageState:.confirmedEmpty,for:keys.begin(.create))
        }
        let legacyRoot = directory.resolvingSymlinksInPath()
        let lifecycleRoot = legacyRoot.appendingPathExtension("lifecycle"),typedRoot = legacyRoot.appendingPathExtension("typed-v2")
        for root in [lifecycleRoot,typedRoot] where !files.fileExists(atPath:root.path) {
            try files.createDirectory(at:root,withIntermediateDirectories:false,attributes:[.posixPermissions:0o700])
        }
        try provisionJournalSiblings(of: legacyRoot, suffixes: ["CJMemoryRejections"])
        try provisionJournalSiblings(of: lifecycleRoot, suffixes: ["CJMemoryManagementRejections"])
        try provisionJournalSiblings(of: typedRoot, suffixes: ["CJMemoryTypedRejectionsV2", "CJMemoryTypedManagementV2", "CJMemoryTypedManagementV2.CJMemoryTypedManagementRejectionsV2"])
        let oldStore = try MemoryPendingStore(directory:legacyRoot,maximumBytes:100_000,maximumRecords:100,binding:binding,expectedKeyID:key.id,provider:keys)
        let oldManagement = try MemoryManagementPendingStore(directory:lifecycleRoot,maximumBytes:100_000,maximumRecords:100,binding:binding,expectedKeyID:key.id,provider:keys)
        let store = try TypedMemoryPendingStore(directory:typedRoot,maximumBytes:100_000,maximumRecords:100,binding:binding,expectedKeyID:key.id,provider:keys)
        let current: @MainActor () -> MemoryBinding? = {
            isCurrent() && session.isCurrent(operation) && shell.generation == generation ? binding : nil
        }
        let credentials: MemoryCredentialCallback = { requested in current() == requested ? configuration.token : nil }
        let oldEndpoint = try MemoryEndpoint(url:configuration.endpoint,maximumRequestBytes:32768,maximumResponseBytes:1_000_000,allowLoopbackHTTP:true)
        let oldManagementEndpoint = try DevelopmentMemoryProfile.managementEndpoint(developmentHostEnvironment).map {
            try MemoryEndpoint(url:$0,maximumRequestBytes:32768,maximumResponseBytes:65536,allowLoopbackHTTP:true)
        }
        let reads = try NoRedirectTransport(requestTimeout:10,resourceTimeout:20)
        let legacy = MemoryClient(endpoint:oldEndpoint,credentials:credentials,currentBinding:current,pendingStore:oldStore,
            liveReadTransport:reads,managementPendingStore:oldManagement,managementReadEndpoint:oldManagementEndpoint)
        let endpoint = try MemoryEndpoint(url:mode.memoryEndpoint,maximumRequestBytes:32768,maximumResponseBytes:1_000_000,allowLoopbackHTTP:true)
        let transport = try NoRedirectTransport.developmentTypedMemory(endpoint:endpoint,requestTimeout:10,resourceTimeout:20,validate:{
            guard current() == binding else { throw MemoryFailure.staleBinding }
        })
        #if G2C_DEMO_BETA || G2C_APP_STORE_RELEASE
        let memoryReadVersion: TypedMemoryReadVersion = .v3
        #else
        let memoryReadVersion: TypedMemoryReadVersion = .v2
        #endif
        let client = try TypedMemoryClient(localEndpoint:endpoint,credentials:credentials,currentBinding:current,pendingStore:store,
            localTransport:transport,readVersion:memoryReadVersion,validatePriorOriginals:{
                if try legacy.requiresOriginalReconciliation(binding:binding) { throw MemoryFailure.pendingRequiresQuery }
            })
        var options: [TypedMemoryManualOption] = []
        for subject in mode.memory.subjects {
            for slot in mode.memory.slots.keys.sorted() {
                let policy = mode.memory.slots[slot]!
                guard policy.collection_allowed else { continue }
                let kind = Components.Schemas.MemoryManualSaveCommand.kindPayload(rawValue:policy.kind)!
                for extent in mode.memory.extents {
                    let scope: TypedMemoryScopeChoice = extent == "current" ? .selectedTravel : .longTerm
                    let label = extent == "current" ? "Selected travel / 所选旅行" : "Long term / 长期"
                    options.append(TypedMemoryManualOption(label:subject + " · " + slot + " · " + label,subject:subject,slot:slot,kind:kind,scope:scope))
                }
            }
        }
        if let erasureEndpoint {
            erasure = try DevelopmentMemoryErasureComponents(configuration: configuration, endpointURL: erasureEndpoint, binding: binding,
                legacyRoot: legacyRoot, key: key, keys: keys, manual: oldStore, management: oldManagement, typed: store,
                session: session, operation: operation, current: current, clearAdditionalOriginals: clearAdditionalOriginals)
        } else { erasure = nil }
        host = try TypedMemoryContainerHost(shell:shell,client:client,binding:binding,pageSize:20,options:options,travel:travel,legacy:legacy,currentBinding:current, erasureClient: erasure?.client, itemCleanup: erasure?.cleanup)
        if let candidateEndpoint {
            candidates = try DevelopmentMemoryCandidateComponents(configuration: configuration, endpointURL: candidateEndpoint,
                binding: binding, key: key, keys: keys, shell: shell, messages: messages,
                session: session, operation: operation, current: current)
        } else { candidates = nil }
    }
    func invalidate() { candidates?.invalidate();host.invalidate();erasure?.invalidate();keys.invalidate() }
}

/// Provided App constructor for the erasure journal family. Normal Root
/// activation waits for B's merged device coverage of these exact paths and the
/// shared Memory key emptiness check; DEVICE3 is never expanded locally.
@MainActor final class DevelopmentMemoryErasureComponents {
    let client: MemoryErasureClient
    let cleanup: MemoryItemLocalCleanup
    init(configuration: DevelopmentSessionConfiguration, endpointURL: URL, binding: MemoryBinding,
        legacyRoot: URL, key: MessageEncryptionKey, keys: ScopedMessageKeyProvider,
        manual: MemoryPendingStore, management: MemoryManagementPendingStore, typed: TypedMemoryPendingStore,
        session: SessionLifecycle, operation: SessionOperation,
        current: @escaping @MainActor () -> MemoryBinding?,
        clearAdditionalOriginals: (@MainActor (MemoryBinding, String) throws -> Void)? = nil) throws {
        let files = FileManager.default
        let support = try files.url(for: .applicationSupportDirectory, in: .userDomainMask, appropriateFor: nil, create: true)
        let expected = support.appendingPathComponent("G2CDevelopmentMemory", isDirectory: true)
            .appendingPathComponent(configuration.environmentID.uuidString, isDirectory: true)
            .appendingPathComponent(configuration.accountID.uuidString, isDirectory: true)
        let existing = try keys.existing(expectedID: key.id, for: keys.begin(.lookup))
        guard legacyRoot == expected, binding.environment == configuration.environmentID,
              binding.account == configuration.accountID, current() == binding, session.isCurrent(operation),
              key.namespace == keys.namespace, key.id == existing?.id else {
            throw MemoryFailure.staleBinding
        }
        let root = legacyRoot.appendingPathExtension("erasure-v1")
        if !files.fileExists(atPath: root.path) {
            try files.createDirectory(at: root, withIntermediateDirectories: false, attributes: [.posixPermissions: 0o700])
        }
        try provisionJournalSiblings(of: root, suffixes: ["CJMemoryErasureObservationsV1"])
        let store = try MemoryErasurePendingStore(directory: root, maximumBytes: 100_000, maximumRecords: 100,
            binding: binding, expectedKeyID: key.id, provider: keys)
        let endpoint = try MemoryEndpoint(url: endpointURL, maximumRequestBytes: 32768, maximumResponseBytes: 524288, allowLoopbackHTTP: true)
        client = try MemoryErasureClient(development: endpoint, credentials: { requested in
            guard requested == binding, current() == binding, session.isCurrent(operation) else { return nil }
            return configuration.token
        }, currentBinding: current, session: session, sessionOperation: operation, pendingStore: store,
            requestTimeout: 10, resourceTimeout: 20)
        cleanup = MemoryItemLocalCleanup(manual: manual, management: management, typed: typed,
                                         clearAdditionalOriginals: clearAdditionalOriginals)
    }
    func invalidate() { client.invalidate() }
}

/// Exact provided candidate family, activated only with merged DEVICE4 coverage
/// and its shared Memory-key emptiness rule.
/// No environment job, attempt or candidate ID is accepted by the constructor.
@MainActor final class DevelopmentMemoryCandidateComponents {
    let host: MemoryCandidateContainerHost
    private let client: MemoryCandidateClient
    init(configuration: DevelopmentSessionConfiguration, endpointURL: URL, binding: MemoryBinding,
        key: MessageEncryptionKey, keys: ScopedMessageKeyProvider, shell: ShellState,
        messages: AssistantMessageHost, session: SessionLifecycle, operation: SessionOperation,
        current: @escaping @MainActor () -> MemoryBinding?) throws {
        let files = FileManager.default
        let support = try files.url(for: .applicationSupportDirectory, in: .userDomainMask, appropriateFor: nil, create: true)
        let legacy = support.appendingPathComponent("G2CDevelopmentMemory", isDirectory: true)
            .appendingPathComponent(configuration.environmentID.uuidString, isDirectory: true)
            .appendingPathComponent(configuration.accountID.uuidString, isDirectory: true)
        let existing = try keys.existing(expectedID: key.id, for: keys.begin(.lookup))
        guard binding.environment == configuration.environmentID, binding.account == configuration.accountID,
              key.namespace == keys.namespace, key.id == existing?.id,
              current() == binding, session.isCurrent(operation) else { throw MemoryFailure.staleBinding }
        let root = legacy.appendingPathExtension("candidate-v1")
        if !files.fileExists(atPath: root.path) {
            try files.createDirectory(at: root, withIntermediateDirectories: false, attributes: [.posixPermissions: 0o700])
        }
        try provisionJournalSiblings(of: root, suffixes: ["CJMemoryCandidateRejectionsV1"])
        let store = try MemoryCandidatePendingStore(directory: root, maximumBytes: 100_000, maximumRecords: 100,
            binding: binding, expectedKeyID: key.id, provider: keys)
        let endpoint = try MemoryEndpoint(url: endpointURL, maximumRequestBytes: 32768, maximumResponseBytes: 524288, allowLoopbackHTTP: true)
        client = try MemoryCandidateClient(development: endpoint, readWire: .canonicalProjectionV2,
            credentials: { requested in
                guard requested == binding, current() == binding, session.isCurrent(operation) else { return nil }
                return configuration.token
            }, currentBinding: current, currentConversation: {
                guard current() == binding, session.isCurrent(operation) else { return nil }
                let selected = messages.selectedConversation
                guard current() == binding, session.isCurrent(operation) else { return nil }
                return selected
            }, session: session, sessionOperation: operation, pendingStore: store, requestTimeout: 10, resourceTimeout: 20)
        host = MemoryCandidateContainerHost(shell: shell)
        guard host.bind(.init(client: client, memory: binding, shellGeneration: shell.generation, messages: messages,
            session: session, sessionOperation: operation, currentBinding: current)) else { throw MemoryFailure.staleBinding }
    }
    func invalidate() { host.invalidate(); client.invalidate() }
}

@MainActor private final class DevelopmentMessageLifetime {
    var active = true
    let isCurrent: @MainActor () -> Bool
    init(isCurrent: @escaping @MainActor () -> Bool) { self.isCurrent = isCurrent }
    var current: Bool {
        guard active else { return false }
        let value = isCurrent();return value && active
    }
    func validate() throws {
        guard current else { throw RecoveryError.inactive }
    }
}

@MainActor private final class DevelopmentMessageCredentials: MessageCredentialsProvider {
    private let token: String
    private let scope: StorageScope
    private let lease: Lease
    private let lifetime: DevelopmentMessageLifetime
    init(token: String, scope: StorageScope, lease: Lease, lifetime: DevelopmentMessageLifetime) {
        self.token = token; self.scope = scope; self.lease = lease; self.lifetime = lifetime
    }
    func bearer(for requested: StorageScope, lease: Lease) async throws -> String? {
        try lifetime.validate()
        guard lease == self.lease, Data(requested.environment.utf8) == Data(scope.environment.utf8),
              Data(requested.account.utf8) == Data(scope.account.utf8) else { throw RecoveryError.inactive }
        return token
    }
}

/// Uses the same development account/session lifetime as the Trip host; no interceptor.
@MainActor final class DevelopmentMessageHost {
    let messages: AssistantMessageHost
    let history: ServerHistoryHost
    let runs: RunContainerHost
    let travelSelection: TravelSelectionModel?
    #if G2C_DEMO_BETA || G2C_APP_STORE_RELEASE
    let lio: LioService
    let lioChats: LioChatLibrary
    let lioTripHistory: LioTripHistoryClient
    let lioMemoryActions: LioMemoryActionsClient
    let lioMemoryConsent: LioMemoryConsentClient
    /// #2790: the account's chat review consent (does nothing unless `G2CChatReviewConsentEnabled`).
    let lioChatReviewConsent: LioChatReviewConsentClient
    /// #1723 PR-2: reads a chat plan's places before saving (does nothing unless `G2CChatTripPlacesEnabled`).
    let lioChatTripPlaces: LioChatTripPlaces
    let lioTranslationHistory: LioTranslationHistory
    let lioTaxiRecentDirectory: URL
    let lioSavedPlans: LioSavedPlans
    let lioRoadbookDirectory: URL
    /// #1647: the trip home's profile and ticks, and the account's message folder for tools that keep files there.
    let lioTripHomeStore: LioTripHomeStore
    let lioPassportStamps: LioPassportStamps
    let lioMessageDirectory: URL
    /// #1741: the passport nationality, under a key scoped to this account.
    let lioNationality: LioNationalityStore
    /// #1922: the sight booking reminders this account sets carry its (hashed) id; account deletion removes only those.
    let lioReminderScope: LioAttractionReminderScope
    private let lioPosition: LioChatContinuity
    private let lioPositionKeys: ScopedMessageKeyProvider
    private let lioPositionStore: LioChatPositionStore
    #endif
    private let lifetime: DevelopmentMessageLifetime
    private let keyAdapter: ExistingMessageKeyAdapter

    init(configuration: DevelopmentSessionConfiguration, shell: ShellState,
         session: SessionLifecycle, operation: SessionOperation,travelProfile: DevelopmentTravelProfile? = nil,tripDiscussions:Bool = false,
         scopedEdits:Bool=false,scopedResults:Bool=false,needsPlanning:Bool=false,currentNeeds:(@MainActor ()->MessageNeedsSelection?)?=nil,isCurrent: @escaping @MainActor () -> Bool) throws {
        guard !tripDiscussions || travelProfile == nil else { throw DevelopmentDiscussionProfile.Failure.incompatibleProfiles }
        let answerFormat: RunAnswerFormat
        switch try DevelopmentSessionConfiguration.toolAnswerProfile(developmentHostEnvironment) {
        case .plain:answerFormat = .plainText
        case .place:answerFormat = .placeToolV1
        case .fact:answerFormat = .factToolV1
        case .needs:answerFormat = .needsPreviewV1
        }
        let lifetime = DevelopmentMessageLifetime(isCurrent: isCurrent)
        let scope = try StorageScope(environment: configuration.environmentID.uuidString, account: configuration.accountID.uuidString)
        let namespace = MessageKeyNamespace(environment: configuration.environmentID, account: configuration.accountID,
                                             purpose: .localMessageStorageV1)
        let applicationID = try DevelopmentKeychainIdentity.read()
        let keys = try ScopedMessageKeyProvider(namespace: namespace, applicationIdentifier: applicationID,
                                                 protection: .whenUnlockedThisDeviceOnly)
        let files = FileManager.default
        let support = try files.url(for: .applicationSupportDirectory, in: .userDomainMask, appropriateFor: nil, create: true)
        let directory = support.appendingPathComponent("G2CDevelopmentMessages", isDirectory: true)
            .appendingPathComponent(namespace.environment.uuidString, isDirectory: true)
            .appendingPathComponent(namespace.account.uuidString, isDirectory: true)
        try files.createDirectory(at: directory, withIntermediateDirectories: true, attributes: [.posixPermissions: 0o700])
        let root = directory.resolvingSymlinksInPath()
        if try keys.existing(expectedID: nil, for: keys.begin(.lookup)) == nil {
            guard try files.contentsOfDirectory(atPath: root.path).isEmpty else { throw RecoveryError.keyUnavailable }
            _ = try keys.create(storageState: .confirmedEmpty, for: keys.begin(.create))
        }
        let keyAdapter = try ExistingMessageKeyAdapter(provider: keys, scope: scope, namespace: namespace)
        let storage = try EncryptedFileStorage(directory: root, keys: keyAdapter)
        let recovery = MessageRecovery(storage: storage)
        let lease = try recovery.activate(scope)
        let endpoint = try MessageEndpoint(url: configuration.endpoint, maximumRequestBytes: 16384,
                                           maximumResponseBytes: 1_000_000, allowLoopbackHTTP: true)
        let transport: NoRedirectTransport
        if scopedEdits {
            transport=try NoRedirectTransport.developmentTripEdits(endpoint:endpoint,requestTimeout:10,resourceTimeout:20,validate:{try lifetime.validate()})
        } else if tripDiscussions {
            transport=try NoRedirectTransport.developmentTripDiscussions(endpoint:endpoint,requestTimeout:10,resourceTimeout:20,validate:{try lifetime.validate()})
        } else if travelProfile != nil {
            transport = try NoRedirectTransport.developmentTravelMessages(endpoint:endpoint,requestTimeout:10,resourceTimeout:20,validate:{try lifetime.validate()})
        } else {
            transport = try NoRedirectTransport.developmentMessages(endpoint:endpoint,requestTimeout:10,resourceTimeout:20,validate:{try lifetime.validate()})
        }
        let credentials = DevelopmentMessageCredentials(token: configuration.token, scope: scope, lease: lease, lifetime: lifetime)
        #if G2C_DEMO_BETA || G2C_APP_STORE_RELEASE
        lioTaxiRecentDirectory = LioTaxiRecentPlaces.storageDirectory(inMessageDirectory: root)
        lioSavedPlans = LioSavedPlans(directory: LioSavedPlans.storageDirectory(inMessageDirectory: root), isCurrent: isCurrent)
        lioRoadbookDirectory = LioAccountFolders.roadbooks(inMessageDirectory: root)
        lioTripHomeStore = LioTripHomeStore(directory: LioTripHomeStore.storageDirectory(inMessageDirectory: root), isCurrent: isCurrent)
        lioPassportStamps = LioPassportStamps.developmentAccount(applicationSupport: support,
            environment: namespace.environment, account: namespace.account, isCurrent: { lifetime.current })
        lioMessageDirectory = root
        lioNationality = LioNationalityStore(account: configuration.accountID.uuidString)
        lioReminderScope = LioAttractionReminderScope(account: configuration.accountID.uuidString)
        lioTranslationHistory = LioTranslationHistory(
            directory: root.appendingPathComponent(LioTranslationHistory.directoryName, isDirectory: true),
            isCurrent: isCurrent)
        let lioEndpoint = try MessageEndpoint(url: configuration.endpoint, maximumRequestBytes: LioMemoryWire.maximumRequestBytes,
                                              maximumResponseBytes: 4_500_000)
        let lioClient = try LioTimelineHTTP(endpoint: lioEndpoint, scope: scope, lease: lease,
                                           credentials: credentials, firstChatRecovery: recovery,
                                           validate: { try lifetime.validate() })
        // #2852: none while `G2CReminderMutedHeaderEnabled` is off.
        lioClient.mutedReminderKinds = LioReminderMutedKinds.provider(
            account: configuration.accountID, messageDirectory: root, isCurrent: { lifetime.current })
        let lioService = LioService.signedDefaultChat(
            lioClient,
            answerLayout: Bundle.main.object(forInfoDictionaryKey: "G2CAnswerLayoutEnabled") as? String == "YES",
            answerRich: Bundle.main.object(forInfoDictionaryKey: "G2CAnswerRichEnabled") as? String == "YES",
            adaptivePolling: Bundle.main.object(forInfoDictionaryKey: "G2CAdaptivePollingEnabled") as? String == "YES",
            timelineProbe: Bundle.main.object(forInfoDictionaryKey: "G2CTimelineProbeEnabled") as? String == "YES",
            readFailed: { error in
                let observation = lioClient.lastObservation.flatMap { $0.kind == .timeline ? $0 : nil }
                LioDiagnosticLog.shared.record(error: error, stage: .timeline, observation: observation)
            }
        )
        lio = lioService
        let position = LioChatContinuity()
        let positionKeys = try ScopedMessageKeyProvider(
            namespace: namespace,
            applicationIdentifier: applicationID,
            protection: .whenUnlockedThisDeviceOnly
        )
        lioPosition = position
        lioPositionKeys = positionKeys
        lioPositionStore = try LioChatPositionStore(directory: root, namespace: namespace, keys: positionKeys,
                                                   validate: { try lifetime.validate() })
        lioChats = .signed(client: lioClient, defaultService: lioService, language: { shell.language.lio }, continuity: position,
                           tripHistory: { conversationID in
            LioTripHistoryClient(timeline: lioClient, recovery: recovery, scope: scope, lease: lease,
                                 conversationID: conversationID)
        })
        lioTripHistory = LioTripHistoryClient(timeline: lioClient, recovery: recovery, scope: scope, lease: lease)
        lioMemoryActions = LioMemoryActionsClient(timeline: lioClient, recovery: recovery, scope: scope, lease: lease)
        lioMemoryConsent = LioMemoryConsentClient(timeline: lioClient)
        lioChatReviewConsent = LioChatReviewConsentClient(timeline: lioClient)
        lioChatTripPlaces = .signed(lioClient, selectedHistory: { conversationID in
            try lifetime.validate()
            let page = try await lioClient.readTripHistoryV4(conversationID: conversationID, recovery: recovery)
            try lifetime.validate()
            return page
        }, isCurrent: {
            guard lifetime.current else { return false }
            do { try recovery.validateScope(scope, lease: lease); return true }
            catch { return false }
        })
        #endif
        let remoteRead = configuration.endpoint.host == "api-beta.go2china.space"
            || configuration.endpoint.host == "api.go2china.space"
        let runReads = try NoRedirectTransport(requestTimeout: remoteRead ? 30 : 15, resourceTimeout: 150)
        let client = MessageHTTPClient(recovery: recovery, scope: scope, endpoint: endpoint,
            credentials: credentials, liveReadTransport: transport,readsScopedEditResults:scopedResults,
            preservedRunReadTransport:remoteRead ? runReads:nil)
        let selectedTravel = try travelProfile.map { try TravelSelectionModel(ids:$0.travel_ids,client:client,lease:lease,isCurrent:{lifetime.current}) }
        let needsForBinding:(@MainActor ()->MessageNeedsSelection?)?
        if needsPlanning {
            needsForBinding = {
                guard lifetime.current,let selectedTravel else { return nil }
                do {
                    let travel=try selectedTravel.capture()
                    guard travel.context != nil else { return nil }
                    let needs=currentNeeds?()
                    try selectedTravel.validate(travel)
                    guard lifetime.current else { return nil }
                    return needs
                } catch { return nil } // No current explicit namespace; never substitute another journey.
            }
        } else { needsForBinding=currentNeeds }
        let messages = AssistantMessageHost(shell: shell), history = ServerHistoryHost(shell: shell)
        #if G2C_DEMO_BETA || G2C_APP_STORE_RELEASE
        let positionForInvalidation = lioPosition
        let positionStoreForInvalidation = lioPositionStore
        let positionKeysForInvalidation = lioPositionKeys
        #endif
        guard messages.bind(AssistantMessageBinding(recovery: recovery, scope: scope, lease: lease,
            generation: shell.generation, synthetic: false,
            isCurrent: { lifetime.current },
            invalidateResources: {
                lifetime.active = false
                #if G2C_DEMO_BETA || G2C_APP_STORE_RELEASE
                positionForInvalidation.invalidate()
                positionStoreForInvalidation.invalidate()
                positionKeysForInvalidation.invalidate()
                #endif
                selectedTravel?.invalidate()
                keyAdapter.invalidate()
            },sendClient:client,travelSelection:selectedTravel,
            currentNeeds:needsForBinding,tripDiscussions:tripDiscussions,scopedEdits:scopedEdits)) else {
            throw RecoveryError.inactive
        }
        let limits = try MessageReadLimits(maximumPageItems: 20, maximumCursorBytes: 4096,
                                           maximumDecodedBytes: 1_000_000, maximumPages: 50)
        guard history.bind(ServerHistoryBinding(client: client, recovery: recovery, scope: scope, lease: lease,
            generation: shell.generation, limit: 20, limits: limits, synthetic: false,tripDiscussions:tripDiscussions,scopedEdits:scopedEdits,preservedHumanHistory:true,
            isCurrent: { lifetime.current },
            selectForSending: { [weak messages] cid in messages?.selectConversationForSending(cid) == true })) else {
            messages.invalidate(); throw RecoveryError.inactive
        }
        #if G2C_DEMO_BETA || G2C_APP_STORE_RELEASE
        let runStops = try RunCancellationTransport.developmentTravel(endpoint: endpoint, validate: { try lifetime.validate() })
        #else
        let runStops = try scopedEdits ? RunCancellationTransport.developmentEditCompatible(endpoint:endpoint,validate:{try lifetime.validate()})
            : tripDiscussions ? RunCancellationTransport.developmentTripCompatible(endpoint:endpoint,validate:{try lifetime.validate()})
            : travelProfile == nil ? RunCancellationTransport.development(endpoint:endpoint,validate:{try lifetime.validate()})
            : RunCancellationTransport.developmentCompatible(endpoint:endpoint,validate:{try lifetime.validate()})
        #endif
        let runModel = try RunDisplayModel(endpoint: endpoint, maximumMessageIDBytes:(tripDiscussions || scopedEdits) ? 16384 : 256, maximumTextBytes: 200000,
            credentials: { captured in
                try lifetime.validate()
                guard captured == operation, session.isCurrent(captured) else { throw RecoveryError.inactive }
                return configuration.token
            }, liveReadTransport: runReads, liveCancellationTransport: runStops, readsDraftStatus: true, draftStatusVersion: scopedResults ? .v6 : .v2)
        let runs = RunContainerHost(shell: shell)
        guard runs.configure(RunContainerConfiguration(model: runModel, session: session, operation: operation,
            generation: shell.generation, synthetic: false, followAcceptedMessages: true,
            answerFormat:answerFormat,
            isCurrent: { lifetime.current })) else { throw RecoveryError.inactive }
        self.lifetime = lifetime; self.keyAdapter = keyAdapter
        self.messages = messages; self.history = history; self.runs = runs
        travelSelection = selectedTravel
    }

    #if G2C_DEMO_BETA || G2C_APP_STORE_RELEASE
    func restoreLioPosition(previous: LioChatContinuity?) throws -> LioChatContinuity {
        try restoreLioChatPosition(lioPosition, store: lioPositionStore, previous: previous)
        return lioPosition
    }

    func invalidateLioPosition(flushPending: Bool = false) {
        if flushPending {
            lioPosition.flushPositionSynchronouslyIfNeeded()
        }
        lioPosition.invalidate()
        lioPositionStore.invalidate()
        lioPositionKeys.invalidate()
    }
    #endif

    func invalidate() {
        #if G2C_DEMO_BETA || G2C_APP_STORE_RELEASE
        // WS5-P1-1: flush any pending debounced chat draft synchronously BEFORE tearing down
        // lifetime/keys/store during background suspension so 0-1500ms drafts are never dropped.
        invalidateLioPosition(flushPending: true)
        #endif
        lifetime.active = false
        travelSelection?.invalidate()
        runs.invalidate(); history.invalidate(); messages.invalidate(); keyAdapter.invalidate()
    }
}

/// Explicit DEBUG simulator account root; its volatile tokens are never UI state or preferences.
@MainActor @Observable final class DevelopmentAccountRoot {
    var trip: DevelopmentTripHost?
    let offline: OfflineTripController?
    var cleanup: AccountCleanupContainerHost?
    @ObservationIgnored private var cleanupWorkflow: DevelopmentCleanupWorkflow?
    private let cleanupEnabled: Bool
    private let cleanupVersion: CleanupDeviceVersion
    private let shell: ShellState
    private let endpoint: URL
    private let approvedLocalHost: String?
    private let approvedBetaAPI: Bool
    private let betaComposition: DevelopmentBetaComposition?
    private let proposalID: String?
    private let tokens: [String: String]
    private let persistence: KeychainSessionStore
    private let providerReceipt: URL?
    private let demoMode: Bool
    #if G2C_DEMO_BETA || G2C_APP_STORE_RELEASE
    private let localSupportVault: LocalSupportKeychainDraft
    private let medicalCardVault: LocalMedicalCardVault
    private let sourcingVault: LioSourcingVault
    @ObservationIgnored private var medicalCardStorageForTrip: (UUID, LocalMedicalCardStorage)?
    @ObservationIgnored private var sourcingVaultForTrip: (UUID, LioSourcingVaultModel)?
    @ObservationIgnored private var lioChatContinuity: LioChatContinuity?
    @ObservationIgnored private var lioPresentationOwner: LioPresentationOwner?
    private typealias LioPresentationOwner = LioWakeReceipt.Scope
    var lioWakeScope: LioWakeReceipt.Scope? { lioPresentationOwner }
    var lioRetainedTrip: DevelopmentTripHost?
    var lioPresentationID = UUID()
    var lioSessionProblem: LioRequestProblem?
    #endif
    @ObservationIgnored private var verificationRequest = UUID()
    @ObservationIgnored lazy var accounts: DevelopmentAccountHost = {
        DevelopmentAccountHost(shell: shell,
            choices: tokens.keys.sorted().map { .init(id: $0, label: $0) }, persistence: persistence, demoMode: demoMode, providerReceipt: providerReceipt,
            mayUseSavedOffline: { material in
                #if G2C_DEMO_BETA || G2C_APP_STORE_RELEASE
                // Old formal grants do not identify their provider. Only legacy invite
                // sessions retain the pre-verification offline flow on a manual restore.
                let saved = try material.withBytes { try DemoInviteSession.decode($0) }
                return saved.grant.version != AccountSignIn.sessionVersion
                #else
                return true
                #endif
            },
            material: { [weak self] choice in
                guard let token = self?.tokens[choice] else { throw SessionFailure.invalidConfiguration }
                return try SessionMaterial(trustedSDKBytes: Data(token.utf8))
            }, verify: { [weak self] material in
                guard let self else { return .networkUnknown }
                return await self.verify(material)
            }, refresh: { material in
                #if G2C_DEMO_BETA || G2C_APP_STORE_RELEASE
                return try await DemoInviteClient.renew(material)
                #else
                return nil
                #endif
            }, activate: { [weak self] material, session, operation in
                guard let self else { throw SessionFailure.invalidConfiguration }
                let generation = self.shell.generation
                do {
                    guard let inputs = try self.sessionInputs(material) else { throw SessionFailure.invalidConfiguration }
                    let configuration = inputs.configuration
                    try self.offline?.bindSynchronizationIdentity(material: material, account: configuration.accountID,
                        session: session, operation: operation)
                    if self.cleanupEnabled {
                        try self.attachCleanup(configuration: configuration, material: material, lease: .init(session: session, operation: operation))
                    }
                    if self.cleanupWorkflow?.holdsBusinessFence != true {
                        #if G2C_DEMO_BETA || G2C_APP_STORE_RELEASE
                        let owner = LioPresentationOwner(environment: configuration.environmentID, account: configuration.accountID)
                        if let previous = self.lioPresentationOwner, previous != owner {
                            self.clearLioPresentation()
                        }
                        #endif
                        let activeTrip = try DevelopmentTripHost(configuration: configuration, shell: self.shell,
                            lease: DevelopmentSessionLease(session: session, operation: operation), offline: self.offline,
                            memoryExtensionsAllowed: self.cleanupWorkflow?.version == .v4, betaComposition: inputs.composition)
                        self.trip = activeTrip
                        #if G2C_DEMO_BETA || G2C_APP_STORE_RELEASE
                        self.lioChatContinuity = try activeTrip.messages.restoreLioPosition(previous: self.lioChatContinuity)
                        self.lioPresentationOwner = owner
                        self.lioRetainedTrip = activeTrip
                        #endif
                        #if !G2C_DEMO_BETA && !G2C_APP_STORE_RELEASE
                        if let conversation = inputs.conversation {
                            _ = self.trip?.messages.messages.selectConversationForSending(conversation)
                        }
                        #endif
                    }
                    if self.cleanupEnabled, let workflow = self.cleanupWorkflow {
                        Task { await workflow.enrollOnline() }
                    }
                    self.shell.selectedTab = .memory
                    self.shell.memoryPath = [.account]
                } catch {
                    #if G2C_DEMO_BETA || G2C_APP_STORE_RELEASE
                    if self.shell.generation == generation && !Task.isCancelled {
                        let problem = LioRequestProblem(error, stage: .localRecord)
                        self.lioSessionProblem = problem
                        LioDiagnosticLog.shared.record(error: problem, stage: .localRecord)
                    }
                    #endif
                    throw error
                }
            }, invalidate: { [weak self] in
                self?.verificationRequest = UUID()
                self?.trip?.invalidate(); self?.trip = nil
            },
            clearOffline: offline == nil ? nil : { [weak self] in try self?.offline?.clearLocally() },
            clearOfflineVault: { try LioOfflineVaultCleanup.eraseAll() },
            serverRejected: offline == nil || cleanupEnabled ? nil : { [weak self] material in try self?.offline?.identityRejected(material: material) },
            identityWillChange: { [weak self] in
                #if G2C_DEMO_BETA || G2C_APP_STORE_RELEASE
                self?.clearLioPresentation()
                #endif
                self?.cleanupWorkflow?.invalidate(); self?.cleanupWorkflow = nil; self?.cleanup = nil
            },
            rejectedContext: cleanupEnabled ? { [weak self] material, session, operation in
                guard let self else { throw CleanupFailure.stale }
                try await self.reconcileRejectedDevice(material: material, lease: .init(session: session, operation: operation))
            } : nil)
    }()

    #if DEBUG
    convenience init(environment: [String: String], shell: ShellState) throws {
        let composition = try DevelopmentBetaComposition.read(environment)
        if composition == nil { _ = try DevelopmentTripEditingProfile.read(environment) }
        guard environment["G2C_DEV_ACCOUNT_MODE"] == "1",
              let endpoint = composition?.endpoint ?? DevelopmentSessionConfiguration.readEndpoint(environment) else { throw SessionFailure.invalidConfiguration }
        let tokens = try DevelopmentAccountInput.read(environment)
        let cleanupProfile = environment["G2C_DEV_CLEANUP_PROFILE"]
        if let cleanupProfile, !["device-v3", "device-v4"].contains(cleanupProfile) { throw SessionFailure.invalidConfiguration }
        try self.init(shell: shell, endpoint: endpoint, tokens: tokens,
                      approvedLocalHost: environment["G2C_M4_LOCAL_HOST"], approvedBetaAPI: environment["G2C_M4_BETA_API"] == "1",
                      composition: composition, proposalID: environment["G2C_DEV_PROPOSAL_ID"],
                      offlineProfile: composition?.offline ?? DevelopmentOfflineProfile.read(environment),
                      cleanup: cleanupProfile.map { $0 == "device-v4" ? .v4 : .v3 }, demoMode: false)
    }
    #endif

    #if G2C_DEMO_BETA || G2C_APP_STORE_RELEASE
    convenience init(demo shell: ShellState) throws {
        try self.init(shell: shell, endpoint: DemoBetaConfiguration.endpoint, tokens: [:],
                      approvedLocalHost: nil, approvedBetaAPI: false, composition: nil, proposalID: nil,
                      offlineProfile: .init(wallOffset: 0, uptimeOffset: 0, trusted: true), cleanup: .v4, demoMode: true)
    }

    func restoreAtLaunch() throws {
        guard providerReceipt != nil, !finishingDemoCleanup else { return }
        // A pending finalizer never opens a normal sign-in screen. A terminal cleanup
        // with no material has no account to resume.
        if cleanup?.presentation.controlsPending == true { throw CleanupFailure.unavailable }
        if cleanup?.presentation.controlsFinalized == true { return }
        try accounts.restoreConfirmedProvider { material in
            // No automatic verification over a damaged or unreadable original journal.
            guard cleanup == nil || cleanupWorkflow != nil else { throw CleanupFailure.unavailable }
            let session = try material.withBytes { try DemoInviteSession.decode($0) }
            return session.version == DemoInviteSession.lioVersion && session.grant.version == AccountSignIn.sessionVersion
        }
    }

    /// Retain no account display across explicit identity change or cleanup.
    /// Background suspension only invalidates clients and keeps this same-owner RAM view.
    private func clearLioPresentation() {
        lioChatContinuity?.invalidate()
        lioRetainedTrip?.messages.invalidateLioPosition(flushPending: false)
        lioRetainedTrip = nil
        lioPresentationOwner = nil
        lioPresentationID = UUID()
        lioChatContinuity = nil
        lioSessionProblem = nil
        LioDeviceDefaultsCleanup.eraseForSignOut()
        LioAppIntentRouteBridge.clearSharedSurfaces()
        LioDeviceDefaultsCleanup.eraseAppGroupDefaults()
        try? LioOfflineVaultCleanup.eraseAll()
        LioDiagnosticLog.shared.clear()
    }

    var finishingDemoCleanup: Bool { cleanupWorkflow?.holdsBusinessFence == true }

    private var localSupportDraftScope: LocalSupportKeychainDraft.Scope {
        guard let owner = lioPresentationOwner else { return .guest }
        return .account(environment: owner.environment, account: owner.account)
    }

    func localSupportDraftStorage() -> LocalSupportDraftStorage? {
        let scope = localSupportDraftScope
        guard canUseLocalSupportDraft(scope) else { return nil }
        return localSupportVault.storage(for: scope) { [weak self] in
            guard let self else { return false }
            return self.canUseLocalSupportDraft(scope)
        }
    }

    private func canUseLocalSupportDraft(_ scope: LocalSupportKeychainDraft.Scope) -> Bool {
        guard !finishingDemoCleanup, !accounts.isResuming, localSupportDraftScope == scope else { return false }
        switch scope {
        case .guest:
            return accounts.state == .signedOut
        case .account:
            guard case .signedIn = accounts.state, let trip else { return false }
            return trip === lioRetainedTrip
        }
    }

    #if G2C_DEMO_BETA || G2C_APP_STORE_RELEASE
    /// #2854 (A-10): the offline view's folder for the sign-in the App could not reach (never one the server refused).
    /// Read only: it does not activate the session, create a folder or contact a server. Nil when the switch is off or
    /// the account has no folder on this phone.
    func lioOfflineAccount() -> LioOfflineAccount? {
        guard LioOfflineModeFeature.enabledInBuild,
              let (configuration, expiry) = accounts.unreachableSignIn({ material in
                  try self.sessionInputs(material).map { inputs in
                      (inputs.configuration, try material.withBytes { try DemoInviteSession.decode($0, now: Date()).grant.expiry })
                  }
              }),
              let support = try? FileManager.default.url(for: .applicationSupportDirectory, in: .userDomainMask,
                                                         appropriateFor: nil, create: false) else { return nil }
        let directory = support.appendingPathComponent("G2CDevelopmentMessages", isDirectory: true)
            .appendingPathComponent(configuration.environmentID.uuidString, isDirectory: true)
            .appendingPathComponent(configuration.accountID.uuidString, isDirectory: true)
            .resolvingSymlinksInPath()
        var isDirectory: ObjCBool = false
        guard FileManager.default.fileExists(atPath: directory.path, isDirectory: &isDirectory), isDirectory.boolValue else {
            return nil
        }
        let environment = configuration.environmentID, account = configuration.accountID
        return LioOfflineAccount(messageDirectory: directory, accountID: account.uuidString, availableUntil: expiry,
                                 isCurrent: { [weak self] in
            guard let self, let now = self.accounts.unreachableSignIn({ try self.sessionInputs($0)?.configuration }) else {
                return false
            }
            return now.environmentID == environment && now.accountID == account
        })
    }
    #endif

    func localMedicalCardStorage() -> LocalMedicalCardStorage? {
        let scope = localSupportDraftScope
        guard case .account(let environment, let account) = scope, let trip,
              canUseLocalSupportDraft(scope) else {
            medicalCardStorageForTrip = nil
            return nil
        }
        if let (identity, storage) = medicalCardStorageForTrip, identity == trip.id { return storage }
        let tripID = trip.id
        guard let storage = try? medicalCardVault.storage(for: .init(environment: environment, account: account),
                                                         isCurrent: { [weak self] in
            self?.trip?.id == tripID && self?.canUseLocalSupportDraft(scope) == true
        }) else { return nil }
        medicalCardStorageForTrip = (tripID, storage)
        return storage
    }

    func localSourcingVault() -> LioSourcingVaultModel? {
        let scope = localSupportDraftScope
        guard case .account(let environment, let account) = scope, let trip,
              canUseLocalSupportDraft(scope) else {
            sourcingVaultForTrip = nil
            return nil
        }
        if let (identity, model) = sourcingVaultForTrip, identity == trip.id { return model }
        let tripID = trip.id
        guard let model = try? sourcingVault.model(for: .init(environment: environment, account: account),
                                                   isCurrent: { [weak self] in
            self?.trip?.id == tripID && self?.canUseLocalSupportDraft(scope) == true
        }) else { return nil }
        sourcingVaultForTrip = (tripID, model)
        return model
    }

    enum LocalSupportSignOutFailure: Error {
        case medicalCard, medicalCardAndHelpDraft
    }

    private func supportScopeForSignOut() throws -> LocalSupportKeychainDraft.Scope {
        var scope = localSupportDraftScope
        if scope == .guest {
            do {
                if let material = try persistence.load() {
                    let invite = try material.withBytes { try DemoInviteSession.decode($0) }
                    let configuration = DevelopmentSessionConfiguration.demo(invite)
                    scope = .account(environment: configuration.environmentID, account: configuration.accountID)
                }
            } catch SessionFailure.restorationBlocked {
                scope = .guest
            }
        }
        return scope
    }

    // Keep the failed owner if SwiftUI recreates the launch view in this process.
    // This is not a durable logout marker and cannot survive a force quit.
    private(set) static var interruptedSignOut: DevelopmentAccountRoot?
    var interruptedShell: ShellState { shell }
    private enum PendingSupportCleanup {
        case resolve
        case clear(LocalSupportKeychainDraft.Scope)
    }
    private var pendingSupportCleanup: PendingSupportCleanup?

    var signOutIssue: DevelopmentAccountHost.SignOutIssue? {
        accounts.signOutIssue ?? (pendingSupportCleanup == nil ? nil : .cleanupPending)
    }

    func signOutWithLocalSupportCleanup() throws {
        let captured = Result { try supportScopeForSignOut() }
        accounts.signOut()
        if accounts.signOutIssue != nil {
            Self.interruptedSignOut = self
            // Only retain the cleanup scope, never a private draft or credential.
            switch captured {
            case .success(let scope): pendingSupportCleanup = .clear(scope)
            case .failure: pendingSupportCleanup = .resolve
            }
            retrySupportCleanup()
            return
        }
        // Preserve the existing, distinct help-draft and medical-card alerts.
        try clearLocalSupport(try captured.get())
    }

    func retrySignOut() {
        guard Self.interruptedSignOut === self, signOutIssue != nil else { return }
        retrySupportCleanup()
        if accounts.signOutIssue != nil { accounts.signOut() }
        if signOutIssue == nil { Self.interruptedSignOut = nil }
    }

    private func retrySupportCleanup() {
        guard let pendingSupportCleanup else { return }
        do {
            let scope: LocalSupportKeychainDraft.Scope
            switch pendingSupportCleanup {
            case .resolve:
                scope = try supportScopeForSignOut()
                self.pendingSupportCleanup = .clear(scope)
            case .clear(let original): scope = original
            }
            try clearLocalSupport(scope)
            self.pendingSupportCleanup = nil
        } catch {
            // Keep the original cleanup pending and the retry surface visible.
            return
        }
    }

    private func clearLocalSupport(_ scope: LocalSupportKeychainDraft.Scope) throws {
        var medicalCardFailed = false
        if case .account(_, let account) = scope {
            // A-8 (#2852, #1790): this account's reminders on this phone, waiting and shown. Read asynchronously
            // and in the background; a failure leaves them for the next sign-in's sync, which clears what is off.
            let reminders = account.uuidString
            Task { try? await LioAttractionReminderPurge.signOut(account: reminders, in: LioSystemReminderNotifications()) }
        }
        if case .account(let environment, let account) = scope {
            sourcingVaultForTrip = nil
            do { try medicalCardVault.clear(.init(environment: environment, account: account)) }
            catch { medicalCardFailed = true }
            do { try sourcingVault.clear(.init(environment: environment, account: account)) }
            catch { medicalCardFailed = true }
        }
        do { try LioOfflineVaultCleanup.eraseAll() }
        catch { medicalCardFailed = true }
        LioAppIntentRouteBridge.clearSharedSurfaces()
        LioDeviceDefaultsCleanup.eraseAppGroupDefaults()
        do {
            try localSupportVault.clear(scope)
            if scope != .guest { try localSupportVault.clear(.guest) }
        } catch {
            if medicalCardFailed { throw LocalSupportSignOutFailure.medicalCardAndHelpDraft }
            throw error
        }
        if medicalCardFailed { throw LocalSupportSignOutFailure.medicalCard }
    }

    func finishDemoCleanup() {
        guard cleanup?.presentation.controlsFinalized == true else { return }
        accounts.finishConfirmedDeletion()
    }
    #endif

    private init(shell: ShellState, endpoint: URL, tokens: [String: String], approvedLocalHost: String?,
                 approvedBetaAPI: Bool, composition: DevelopmentBetaComposition?, proposalID: String?,
                 offlineProfile: DevelopmentOfflineProfile?, cleanup: CleanupDeviceVersion?, demoMode: Bool) throws {
        let applicationID = try DevelopmentKeychainIdentity.read()
        #if G2C_DEMO_BETA || G2C_APP_STORE_RELEASE
        localSupportVault = LocalSupportKeychainDraft(applicationIdentifier: applicationID)
        medicalCardVault = LocalMedicalCardVault(applicationIdentifier: applicationID)
        sourcingVault = LioSourcingVault(applicationIdentifier: applicationID)
        #endif
        cleanupEnabled = cleanup != nil
        cleanupVersion = cleanup ?? .v3
        self.shell = shell; self.endpoint = endpoint; self.tokens = tokens
        self.approvedLocalHost = approvedLocalHost
        self.approvedBetaAPI = approvedBetaAPI
        betaComposition = composition
        self.proposalID = proposalID
        self.demoMode = demoMode
        let scope = try KeychainSessionScope(namespace: SessionNamespace(
            environment: DevelopmentSessionConfiguration.environmentNamespace(endpoint), slot: demoMode ? "M4.DemoInvite.Active" : "M1.Development.Active"),
            applicationIdentifier: applicationID)
        let sdkStore = KeychainSessionStore(scope: scope, protection: .whenUnlockedThisDeviceOnly)
        persistence = sdkStore
        #if G2C_DEMO_BETA || G2C_APP_STORE_RELEASE
        if demoMode && LioFormalSignInFeature.enabledInBuild {
            let files = FileManager.default
            var directory = try files.url(for: .applicationSupportDirectory, in: .userDomainMask,
                                           appropriateFor: nil, create: true).appendingPathComponent("G2CSessionResume", isDirectory: true)
            try files.createDirectory(at: directory, withIntermediateDirectories: true, attributes: [.posixPermissions: 0o700])
            var values = URLResourceValues()
            values.isExcludedFromBackup = true
            try directory.setResourceValues(values)
            providerReceipt = directory.appendingPathComponent(DevelopmentSessionConfiguration.environmentNamespace(endpoint).uuidString)
        } else { providerReceipt = nil }
        #else
        providerReceipt = nil
        #endif
        if let profile = offlineProfile {
            let files = FileManager.default
            let support = try files.url(for: .applicationSupportDirectory, in: .userDomainMask, appropriateFor: nil, create: true)
            // Resolve the OS-supplied container alias before adding App-owned
            // descendants. Their no-symlink walk remains unchanged.
            guard let physical = realpath(support.path, nil) else { throw OfflineFailure.invalidPath }
            defer { free(physical) }
            let directory = URL(fileURLWithPath: String(cString: physical)).appendingPathComponent("G2COfflineTrip", isDirectory: true)
                .appendingPathComponent(DevelopmentSessionConfiguration.environmentNamespace(endpoint).uuidString, isDirectory: true)
            try files.createDirectory(at: directory, withIntermediateDirectories: true, attributes: [.posixPermissions: 0o700])
            let deviceClock = try OfflineDeviceClock.makeReader(directory: directory)
            offline = try OfflineTripController(environment: DevelopmentSessionConfiguration.environmentNamespace(endpoint),
                applicationIdentifier: applicationID, directory: directory,
                sdkMaterial: sdkStore.load, policy: .acceptedTrip, clock: {
                    guard let value = deviceClock(), let wall = value.trustedWallSeconds else { return nil }
                    let (shifted, overflow) = wall.addingReportingOverflow(profile.wallOffset)
                    guard !overflow else { return nil }
                    return .init(trustedWallSeconds: profile.trusted ? shifted : nil,
                        boot: value.boot, uptime: value.uptime + Double(profile.uptimeOffset))
                })
        } else { offline = nil }
        if cleanupEnabled {
            guard offline != nil else { throw SessionFailure.invalidConfiguration }
            try restoreCleanup()
        }
    }

    private func fenceCleanupBusiness() throws {
        guard let original = cleanupWorkflow else { throw CleanupFailure.stale }
        try original.requireCurrent()
        #if G2C_DEMO_BETA || G2C_APP_STORE_RELEASE
        clearLioPresentation()
        #endif
        trip?.invalidate()
        guard cleanupWorkflow === original else { throw CleanupFailure.stale }
        try original.requireCurrent(); offline?.hide()
        guard cleanupWorkflow === original else { throw CleanupFailure.stale }
        let generation = shell.retireBusinessForCleanup()
        guard shell.generation == generation, cleanupWorkflow === original else { throw CleanupFailure.stale }
        try original.requireCurrent()
        // Business projections retire; the original cleanup surface remains reachable.
        shell.selectedTab = .memory
        guard shell.generation == generation, cleanupWorkflow === original else { throw CleanupFailure.stale }
        if shell.memoryPath.last != .accountDeletion { throw CleanupFailure.stale }
    }
    private func clearCleanupSDK() throws {
        try accounts.clearForAccountCleanup()
        shell.selectedTab = .memory; shell.memoryPath = [.accountDeletion]
    }
    private func attachCleanup(configuration: DevelopmentSessionConfiguration, material: SessionMaterial, lease: DevelopmentSessionLease) throws {
        cleanupWorkflow?.invalidate()
        guard let offline else { throw CleanupFailure.unavailable }
        let workflow = try DevelopmentCleanupWorkflow(scope: .init(environment: configuration.environmentID, account: configuration.accountID, generation: UUID()),
            endpoint: endpoint, sdkStore: persistence, offline: offline, ordinary: (configuration, lease, material.withBytes(developmentCleanupHash)), preferredVersion: cleanupVersion,
            quiesce: { [weak self] in guard let self else { throw CleanupFailure.stale }; try self.fenceCleanupBusiness() },
            clearSDK: { [weak self] in guard let self else { throw CleanupFailure.stale }; try self.clearCleanupSDK() })
        cleanupWorkflow = workflow; cleanup = workflow.host
        offline.bindStorageProvision { [weak workflow] provision in workflow?.recordOfflineProvision(provision) }
        offline.bindDeviceIdentityRejection { [weak workflow] material in
            guard let workflow else { throw CleanupFailure.stale }
            await workflow.reconnectIdentityRefused(material: material)
        }
    }
    private func reconcileRejectedDevice(material: SessionMaterial, lease: DevelopmentSessionLease) async throws {
        // This callback runs only for the actual verification HTTP401/403. Deny
        // cached reads immediately; its original DEVICE call owns physical work.
        try offline?.denyRejectedIdentity(material: material)
        guard let configuration = configuration(material) else { throw CleanupFailure.unavailable }
        try attachCleanup(configuration: configuration, material: material, lease: lease)
        guard let workflow = cleanupWorkflow else { throw CleanupFailure.unavailable }
        await workflow.reconnectIdentityRefused(material: material)
    }
    private func restoreCleanup() throws {
        guard let offline else { return }
        let environment = DevelopmentSessionConfiguration.environmentNamespace(endpoint)
        var selected = try DevelopmentCleanupWorkflow.selection(environment: environment)
        if case .finalizing(let plan) = selected {
            do {
                let store = try DevelopmentCleanupWorkflow.controlStore(scope: plan.scope)
                selected = .terminal(try CleanupControlFinalizer.resume(plan: plan, store: store))
            } catch {
                let host = AccountCleanupContainerHost(); var value = AccountCleanupPresentation()
                value.businessStopped = true; value.controlsPending = true; value.unknown = true
                host.show(value); cleanup = host; return
            }
        }
        if case .terminal = selected {
            let saved: SessionMaterial?
            do { saved = try persistence.load() } catch SessionFailure.restorationBlocked { saved = nil }
            guard saved == nil else { return }
            let host = AccountCleanupContainerHost(); var value = AccountCleanupPresentation()
            value.businessStopped = true; value.originalContentComplete = true; value.controlsFinalized = true
            value.nativeOutcome = .confirmed; value.deviceState = .confirmed
            host.show(value); cleanup = host; return
        }
        guard case .original(let scope) = selected else { return }
        do {
            let saved: SessionMaterial?
            do { saved = try persistence.load() } catch SessionFailure.restorationBlocked { saved = nil }
            if let saved {
                #if G2C_DEMO_BETA || G2C_APP_STORE_RELEASE
                let storedOwner = try? saved.withBytes { try DevelopmentSessionConfiguration.demo(DemoInviteSession.decode($0)).accountID }
                guard storedOwner == scope.account else { return }
                #else
                guard configuration(saved)?.accountID == scope.account else { return }
                #endif
            }
            let workflow = try DevelopmentCleanupWorkflow(scope: scope, endpoint: endpoint, sdkStore: persistence, offline: offline,
                ordinary: nil, preferredVersion: cleanupVersion, providerLaunch: providerReceipt != nil && saved != nil,
                quiesce: { [weak self] in guard let self else { throw CleanupFailure.stale }; try self.fenceCleanupBusiness() },
                clearSDK: { [weak self] in guard let self else { throw CleanupFailure.stale }; try self.clearCleanupSDK() })
            cleanupWorkflow = workflow; cleanup = workflow.host
        } catch {
            // An unacknowledged enrollment/preparation still needs explicit SDK
            // verification; corrupted state never opens an ordinary fallback.
            let host = AccountCleanupContainerHost(); var value = AccountCleanupPresentation(); value.unavailable = true
            host.show(value); cleanup = host
        }
    }

    private func sessionInputs(_ material: SessionMaterial) throws -> (configuration: DevelopmentSessionConfiguration,
        composition: DevelopmentBetaComposition?, conversation: String?)? {
        try material.withBytes { bytes in
            #if G2C_DEMO_BETA || G2C_APP_STORE_RELEASE
            let invite = try DemoInviteSession.decode(bytes, now: Date())
            if let composition = invite.composition {
                return (.demo(invite), .demo(composition), composition.conversation_id)
            }
            #if G2C_LIO_APP
            return (.demo(invite), .lio(), nil)
            #else
            throw SessionFailure.invalidConfiguration
            #endif
            #else
            guard let token = String(data: bytes, encoding: .utf8),
                  let configuration = DevelopmentSessionConfiguration.restoring(endpoint: endpoint, token: token,
                    proposalID: proposalID, approvedLocalHost: approvedLocalHost, approvedBetaAPI: approvedBetaAPI) else { return nil }
            return (configuration, betaComposition, nil)
            #endif
        }
    }

    private func configuration(_ material: SessionMaterial) -> DevelopmentSessionConfiguration? {
        try? sessionInputs(material)?.configuration
    }

    private func verify(_ material: SessionMaterial) async -> DevelopmentSessionCheck {
        let request = UUID()
        verificationRequest = request
        #if G2C_DEMO_BETA || G2C_APP_STORE_RELEASE
        lioSessionProblem = nil
        #endif
        let observation = DevelopmentSessionCheckObservation()
        let configuration: DevelopmentSessionConfiguration
        do {
            guard let inputs = try sessionInputs(material) else { return .rejected }
            configuration = inputs.configuration
        } catch {
            #if G2C_DEMO_BETA || G2C_APP_STORE_RELEASE
            if error as? DemoBetaConfiguration.Failure == .expired { return .expired }
            #endif
            return .rejected
        }
        // Untrusted token metadata can deny an expired attempt, never authorize one.
        if let expiry = configuration.expiresAt, expiry <= Date().timeIntervalSince1970 { return .expired }
        do {
            let transport = try DevelopmentVerificationTransport(endpoint: endpoint, token: configuration.token,
                                                                  observedResponse: { observation.capture($0) })
            let client = Client(serverURL: endpoint, transport: transport)
            let result = try await client.queryMessageReceipt(.init(query: .init(message_id: "session-" + UUID().uuidString)))
            try Task.checkCancellation()
            switch result {
            case .ok(let response):
                let body = try response.body.json
                guard UUID(uuidString: body.request_id) != nil,
                      body.request_id == response.headers.X_hyphen_Request_hyphen_ID else {
                    noteSessionCheck(request: request, observation: observation.value, error: MessageHTTPFailure.invalidResponse)
                    return .networkUnknown
                }
                return .accepted(account: configuration.subject)
            case .default(let status, _):
                noteSessionCheck(request: request, observation: observation.value, error: MessageHTTPFailure.invalidResponse)
                return status == 401 || status == 403 ? .serverRejected : .networkUnknown
            }
        } catch {
            let underlying = (error as? ClientError)?.underlyingError ?? error
            noteSessionCheck(request: request, observation: observation.value, error: Task.isCancelled ? CancellationError() : underlying)
            return .networkUnknown
        }
    }

    /// Adds an on-device note only; the verification outcome above is unchanged.
    private func noteSessionCheck(request: UUID, observation: LioTimelineHTTP.Observation?, error: any Error) {
        #if G2C_DEMO_BETA || G2C_APP_STORE_RELEASE
        guard verificationRequest == request else { return }
        let problem = LioRequestProblem(error, stage: .sessionCheck, observation: observation)
        LioDiagnosticLog.shared.record(error: problem, stage: .sessionCheck, observation: observation)
        if !Task.isCancelled { lioSessionProblem = problem }
        #endif
    }
}

@MainActor private final class DevelopmentSessionCheckObservation {
    private(set) var value: LioTimelineHTTP.Observation?
    func capture(_ response: HTTPResponse) {
        value = .init(kind: .sessionCheck, response: response, offline: false)
    }
}

private struct DevelopmentVerificationTransport: ClientTransport {
    let endpoint: URL
    private let token: String
    private let transport: NoRedirectTransport
    private let observedResponse: @MainActor @Sendable (HTTPResponse) -> Void
    init(endpoint: URL, token: String, observedResponse: @escaping @MainActor @Sendable (HTTPResponse) -> Void) throws {
        self.endpoint = endpoint; self.token = token
        self.observedResponse = observedResponse
        transport = try NoRedirectTransport(requestTimeout: 5, resourceTimeout: 10)
    }
    func send(_ request: HTTPRequest, body: HTTPBody?, baseURL: URL, operationID: String) async throws -> (HTTPResponse, HTTPBody?) {
        guard baseURL == endpoint, request.method == .get, request.scheme == nil, request.authority == nil,
              operationID == Operations.queryMessageReceipt.id,
              request.path?.hasPrefix("/v1/message-receipts?") == true, body == nil,
              !request.headerFields.contains(where: { $0.name.canonicalName == "host" }) else {
            throw MessageHTTPFailure.invalidConfiguration
        }
        var request = request; request.headerFields[.authorization] = "Bearer " + token
        try Task.checkCancellation()
        let (response, body) = try await transport.send(request, body: nil, baseURL: baseURL, operationID: operationID)
        await observedResponse(response)
        guard !(300..<400).contains(response.status.code), let body else { throw MessageHTTPFailure.invalidResponse }
        let bytes = try await Data(collecting: body, upTo: 16384)
        try Task.checkCancellation()
        return (response, HTTPBody(bytes))
    }
}

/// Fixed App-owned locations. Native erasure is allowed only after writers are quiesced.
/// Neither an HTTP field nor a target string is ever concatenated into a path.
@MainActor private final class DevelopmentDeviceNativeLayout {
    let scope: AccountCleanupScope
    let version: CleanupDeviceVersion
    private let support: DeviceCleanupDirectory
    private let roots: [DeviceCleanupTarget: [DeviceCleanupDirectory]]
    init(scope: AccountCleanupScope, version: CleanupDeviceVersion = .v3) throws {
        self.scope = scope; self.version = version
        let supplied = try FileManager.default.url(for: .applicationSupportDirectory, in: .userDomainMask,
            appropriateFor: nil, create: false)
        guard let physical = realpath(supplied.path, nil) else { throw CleanupFailure.unavailable }
        defer { free(physical) }
        let base = try DeviceCleanupDirectory(existingOwnedAncestor: URL(fileURLWithPath: String(cString: physical)))
        support = base
        let environment = scope.environment.uuidString, account = scope.account.uuidString
        func capture(_ folder: String, _ child: String, _ nested: String? = nil) throws -> DeviceCleanupDirectory {
            let root = try base.child(folder).child(environment).child(child)
            return try nested.map { try root.child($0) } ?? root
        }
        let trip = try capture("G2CDevelopmentTrip", account)
        let manual = try capture("G2CDevelopmentTrip", account + ".CJTripManual")
        let manualRejected = try capture("G2CDevelopmentTrip", account + ".CJTripManual.CJTripManualRejections")
        let scoped = try [".ScopedOriginals", ".ScopedReceipts"].map { try capture("G2CDevelopmentTrip", account + $0) }
        let planning = try [".NeedsPlanningOriginals", ".NeedsPlanningReceipts"].map { try capture("G2CDevelopmentTrip", account + $0) }
        let memory = try ["", ".CJMemoryRejections"].map { try capture("G2CDevelopmentMemory", account + $0) }
        let lifecycle = try [".lifecycle", ".lifecycle.CJMemoryManagementRejections"].map { try capture("G2CDevelopmentMemory", account + $0) }
        let typed = try [".typed-v2", ".typed-v2.CJMemoryTypedRejectionsV2", ".typed-v2.CJMemoryTypedManagementV2", ".typed-v2.CJMemoryTypedManagementV2.CJMemoryTypedManagementRejectionsV2"].map { try capture("G2CDevelopmentMemory", account + $0) }
        let history = try [".history-v1", ".history-v1.CJMemoryHistoryRejectionsV1"].map { try capture("G2CDevelopmentMemory", account + $0) }
        let needs = try ["", ".CJNeedsRejections"].map { try capture("G2CDevelopmentNeeds", account + $0) }
        let feedback = try ["Answer", "General"].map { try capture("G2CDevelopmentFeedback", account, $0) }
        let offline = try capture("G2COfflineTrip", account)
        var roots: [DeviceCleanupTarget: [DeviceCleanupDirectory]] = [
            .encryptedMessage: [try capture("G2CDevelopmentMessages", account)],
            .tripPending: [trip, manual, manualRejected], .tripScoped: scoped, .needsPlanning: planning,
            .memoryManual: memory, .memoryLifecycle: lifecycle, .memoryTyped: typed, .memoryHistory: history,
            .needsPending: needs, .feedbackPending: feedback, .offlineTrip: [offline], .offlineWriteResidue: [offline],
            .tripKey: [trip, manual, manualRejected] + scoped + planning,
            .memoryKey: memory + lifecycle + typed + history, .needsKey: needs, .feedbackKey: feedback,
            .offlineKey: [offline], .messageKey: [try capture("G2CDevelopmentMessages", account)]
        ]
        if version == .v4 {
            let erasure = try [".erasure-v1", ".erasure-v1.CJMemoryErasureObservationsV1"].map { try capture("G2CDevelopmentMemory", account + $0) }
            let candidates = try [".candidate-v1", ".candidate-v1.CJMemoryCandidateRejectionsV1"].map { try capture("G2CDevelopmentMemory", account + $0) }
            roots[.memoryErasure] = erasure; roots[.memoryCandidate] = candidates
            roots[.memoryKey] = memory + lifecycle + typed + history + erasure + candidates
        }
        self.roots = roots
    }
    func directories(for target: DeviceCleanupTarget) throws -> [DeviceCleanupDirectory] {
        try support.validateIdentity()
        guard let result = roots[target] else { throw CleanupFailure.unavailable }
        for directory in result { try directory.validateIdentity() }
        return result
    }
    func requireEmpty(for target: DeviceCleanupTarget) throws {
        for directory in try directories(for: target) { try directory.requireEmpty() }
    }
    func primaryURL(for target: DeviceCleanupTarget) throws -> URL? {
        guard let first = try directories(for: target).first else { throw CleanupFailure.unavailable }
        return try first.existingURLForTrustedHost()
    }
    func manifestReferences() throws -> [String: [String]] {
        var result: [String: [String]] = [:]
        for target in version.nativeTargets where target != .sdkSession {
            result[target.rawValue] = try directories(for: target).map { try $0.identityReference() }
        }
        return result
    }
}


/// Actual keyless domain erasure, using each domain's accepted primitive. Key IDs
/// are captured from existing canonical Keychain records; missing keys are never
/// replaced or fabricated to construct a readable store.
@MainActor private final class DevelopmentDeviceNativeStores {
    let scope: AccountCleanupScope
    let layout: DevelopmentDeviceNativeLayout
    private let applicationID: String
    private let endpoint: MessageEndpoint
    private let keys: [MessageKeyPurpose: ScopedMessageKeyProvider]
    let keyIDs: [MessageKeyPurpose: UUID]
    init(scope: AccountCleanupScope, layout: DevelopmentDeviceNativeLayout, endpoint: URL, originalKeyIDs: [String: UUID]? = nil) throws {
        let applicationID = try DevelopmentKeychainIdentity.read()
        self.scope = scope; self.layout = layout; self.applicationID = applicationID
        self.endpoint = try MessageEndpoint(url: endpoint, maximumRequestBytes: 32768, maximumResponseBytes: 4_000_000, allowLoopbackHTTP: true)
        var keys: [MessageKeyPurpose: ScopedMessageKeyProvider] = [:], ids: [MessageKeyPurpose: UUID] = [:]
        for purpose in [MessageKeyPurpose.localMessageStorageV1, .localTripPendingV1, .localMemoryPendingV1,
                        .localNeedsPendingV1, .localFeedbackPendingV1, .localOfflineTripSnapshotV1] {
            let provider = try ScopedMessageKeyProvider(namespace: .init(environment: scope.environment, account: scope.account, purpose: purpose),
                applicationIdentifier: applicationID, protection: .whenUnlockedThisDeviceOnly)
            let actual = try provider.existing(expectedID: nil, for: provider.begin(.lookup))?.id
            if let originalKeyIDs {
                let expected = originalKeyIDs[purpose.rawValue]
                guard actual == nil || actual == expected else { throw CleanupFailure.stale }
                ids[purpose] = expected
            } else { ids[purpose] = actual }
            keys[purpose] = provider
        }
        self.keys = keys; keyIDs = ids
    }
    private func provider(_ purpose: MessageKeyPurpose) throws -> (ScopedMessageKeyProvider, UUID) {
        guard let provider = keys[purpose], let id = keyIDs[purpose] else { throw CleanupFailure.unavailable }
        return (provider, id)
    }
    private var memoryBinding: MemoryBinding { .init(environment: scope.environment, account: scope.account, generation: scope.generation, selection: scope.generation) }
    private var tripBinding: TripBinding { .init(environment: scope.environment, account: scope.account, generation: scope.generation, selection: scope.generation) }
    #if G2C_DEMO_BETA || G2C_APP_STORE_RELEASE
    private var localSupportScope: LocalSupportKeychainDraft.Scope {
        .account(environment: scope.environment, account: scope.account)
    }

    func clearLocalSupportDraft() throws {
        try LocalSupportKeychainDraft(applicationIdentifier: applicationID).clear(localSupportScope)
        try LocalMedicalCardVault(applicationIdentifier: applicationID)
            .clear(.init(environment: scope.environment, account: scope.account))
        try LioSourcingVault(applicationIdentifier: applicationID)
            .clear(.init(environment: scope.environment, account: scope.account))
    }

    func verifyLocalSupportDraftAbsent() throws {
        try LocalSupportKeychainDraft(applicationIdentifier: applicationID).requireAbsent(localSupportScope)
        try LocalMedicalCardVault(applicationIdentifier: applicationID)
            .requireAbsent(.init(environment: scope.environment, account: scope.account))
        try LioSourcingVault(applicationIdentifier: applicationID)
            .requireAbsent(.init(environment: scope.environment, account: scope.account))
    }
    #endif

    func eraseFiles(for target: DeviceCleanupTarget) throws {
        let captured = try layout.directories(for: target)
        let firstPhysical = try layout.primaryURL(for: target)
        if captured.allSatisfy({ !$0.existsInOriginalCapture }) { try layout.requireEmpty(for: target); return }
        if firstPhysical == nil && target != .feedbackPending { throw CleanupFailure.unavailable }
        let url = firstPhysical?.resolvingSymlinksInPath() // Domain ctors retain their original root checks.
        switch target {
        case .encryptedMessage:
            guard let url else { throw CleanupFailure.unavailable }
            let (provider, _) = try provider(.localMessageStorageV1)
            let scope = try StorageScope(environment: self.scope.environment.uuidString, account: self.scope.account.uuidString)
            let adapter = try ExistingMessageKeyAdapter(provider: provider, scope: scope, namespace: provider.namespace)
            let store = try EncryptedFileStorage(directory: url, keys: adapter)
            for directory in captured { try directory.validateIdentity() }
            try store.clearLocalSnapshot(scope: scope)
            let position = try LioChatPositionStore(directory: url, namespace: provider.namespace, keys: provider,
                                                    validate: { throw RecoveryError.inactive })
            try position.clearRetiredPosition()
            #if G2C_DEMO_BETA || G2C_APP_STORE_RELEASE
            let translation = try captured[0].child(LioTranslationHistory.directoryName)
            try translation.removeOwnedFile(named: LioTranslationHistory.fileName)
            try translation.removeOwnedFile(named: LioTranslationHistory.relayOriginalsFileName)
            try translation.removeEmptyChild()
            try LioTaxiRecentsCleanup.erase(in: captured[0])
            try LioSavedPlansCleanup.erase(in: captured[0])
            try LioReturnHotelCleanup.erase(in: captured[0])
            try LioShowCardDetailsCleanup.erase(in: captured[0])
            try LioMyCardsCleanup.erase(in: captured[0])
            try LioRoadbookCleanup.erase(in: captured[0])
            try LioPaymentReadinessCleanup.erase(in: captured[0])
            try LioVisaStayCountdownCleanup.erase(in: captured[0])
            try LioLivingCleanup.erase(in: captured[0])
            try LioTripHomeCleanup.erase(in: captured[0])
            try LioPassportCleanup.erase(in: captured[0])
            try LioLocationConsentCleanup.erase(in: captured[0])
            try LioConsentCleanup.erase(in: captured[0])
            try LioChatReviewConsentCleanup.erase(in: captured[0])
            #endif
        case .tripPending:
            guard let url else { throw CleanupFailure.unavailable }
            let (provider, id) = try provider(.localTripPendingV1)
            let store = try TripPendingStore(directory: url, maximumBytes: 1_000_000, maximumRecords: 100,
                binding: tripBinding, expectedKeyID: id, provider: provider)
            for directory in captured { try directory.validateIdentity() }
            try store.clearLocalFiles()
        case .tripScoped, .needsPlanning:
            let (provider, id) = try provider(.localTripPendingV1)
            guard captured.count == 2 else { throw CleanupFailure.unavailable }
            let original = try captured[0].existingURLForTrustedHost(), receipt = try captured[1].existingURLForTrustedHost()
            if original == nil && receipt == nil { try layout.requireEmpty(for: target); return }
            guard let original, let receipt else { throw CleanupFailure.unavailable }
            let validate: @MainActor () throws -> Void = { for directory in captured { try directory.validateIdentity() } }
            if target == .tripScoped {
                let client = try ScopedTripClient(endpoint: endpoint, binding: tripBinding, credentials: { _ in nil }, validate: validate,
                    directory: original.resolvingSymlinksInPath(), receiptDirectory: receipt.resolvingSymlinksInPath(), expectedKeyID: id, provider: provider)
                try validate(); try client.clearLocalFiles()
            } else {
                let client = try NeedsPlanningClient(endpoint: endpoint, binding: tripBinding, credentials: { _ in nil }, validate: validate,
                    directory: original.resolvingSymlinksInPath(), receiptDirectory: receipt.resolvingSymlinksInPath(), expectedKeyID: id, provider: provider)
                try validate(); try client.clearLocalFiles()
            }
        case .memoryManual:
            guard let url else { throw CleanupFailure.unavailable }
            let (provider, id) = try provider(.localMemoryPendingV1)
            let store = try MemoryPendingStore(directory: url, maximumBytes: 100_000, maximumRecords: 100,
                binding: memoryBinding, expectedKeyID: id, provider: provider)
            for directory in captured { try directory.validateIdentity() }
            try store.clearLocalFiles()
        case .memoryLifecycle:
            guard let url else { throw CleanupFailure.unavailable }
            let (provider, id) = try provider(.localMemoryPendingV1)
            let store = try MemoryManagementPendingStore(directory: url, maximumBytes: 100_000, maximumRecords: 100,
                binding: memoryBinding, expectedKeyID: id, provider: provider)
            for directory in captured { try directory.validateIdentity() }
            try store.clearLocalFiles()
        case .memoryTyped:
            guard let url else { throw CleanupFailure.unavailable }
            let (provider, id) = try provider(.localMemoryPendingV1)
            let store = try TypedMemoryPendingStore(directory: url, maximumBytes: 100_000, maximumRecords: 100,
                binding: memoryBinding, expectedKeyID: id, provider: provider)
            for directory in captured { try directory.validateIdentity() }
            try store.clearLocalFiles()
        case .memoryHistory:
            guard let url else { throw CleanupFailure.unavailable }
            let (provider, id) = try provider(.localMemoryPendingV1)
            let store = try MemoryHistoryPendingStore(directory: url, maximumBytes: 100_000, maximumRecords: 100,
                binding: memoryBinding, expectedKeyID: id, provider: provider)
            for directory in captured { try directory.validateIdentity() }
            try store.clearLocalFiles()
        case .memoryErasure, .memoryCandidate:
            guard let url else { throw CleanupFailure.unavailable }
            guard keyIDs[.localMemoryPendingV1] != nil else { try layout.requireEmpty(for: target); return }
            let (provider, id) = try provider(.localMemoryPendingV1)
            for directory in captured { try directory.validateIdentity() }
            if target == .memoryErasure {
                let store = try MemoryErasurePendingStore(directory: url, maximumBytes: 100_000, maximumRecords: 100,
                    binding: memoryBinding, expectedKeyID: id, provider: provider)
                for directory in captured { try directory.validateIdentity() }
                try store.clearLocalFiles()
            } else {
                let store = try MemoryCandidatePendingStore(directory: url, maximumBytes: 100_000, maximumRecords: 100,
                    binding: memoryBinding, expectedKeyID: id, provider: provider)
                for directory in captured { try directory.validateIdentity() }
                try store.clearLocalFiles()
            }
        case .needsPending:
            guard let url else { throw CleanupFailure.unavailable }
            let (provider, id) = try provider(.localNeedsPendingV1)
            let binding = NeedsBinding(environment: scope.environment, account: scope.account, generation: scope.generation, selection: scope.generation)
            let store = try NeedsPendingStore(directory: url, maximumBytes: 1_048_576, maximumRecords: 100,
                binding: binding, expectedKeyID: id, provider: provider)
            for directory in captured { try directory.validateIdentity() }
            try store.clearLocalFiles()
        case .feedbackPending:
            let (provider, id) = try provider(.localFeedbackPendingV1)
            let binding = FeedbackBinding(environment: scope.environment, account: scope.account, generation: scope.generation, selection: scope.generation)
            for directory in captured {
                guard let physical = try directory.existingURLForTrustedHost() else { continue }
                let store = try FeedbackPendingStore(directory: physical.resolvingSymlinksInPath(), maximumBytes: 100_000,
                    maximumRecords: 100, binding: binding, expectedKeyID: id, provider: provider)
                try directory.validateIdentity(); try store.clearLocalFiles()
            }
        default: throw CleanupFailure.unavailable // SDK/offline/paired handlers are explicitly supplied separately.
        }
        try layout.requireEmpty(for: target)
    }
    private func purpose(for target: DeviceCleanupTarget) throws -> MessageKeyPurpose {
        let purpose: MessageKeyPurpose
        switch target {
        case .messageKey: purpose = .localMessageStorageV1
        case .tripKey: purpose = .localTripPendingV1
        case .memoryKey: purpose = .localMemoryPendingV1
        case .needsKey: purpose = .localNeedsPendingV1
        case .feedbackKey: purpose = .localFeedbackPendingV1
        case .offlineKey: purpose = .localOfflineTripSnapshotV1
        default: throw CleanupFailure.unavailable
        }
        return purpose
    }
    func eraseKey(for target: DeviceCleanupTarget) throws {
        let purpose = try purpose(for: target)
        try layout.requireEmpty(for: target) // Every shared sibling, not only the base journal.
        guard let provider = keys[purpose] else { throw CleanupFailure.unavailable }
        guard let id = keyIDs[purpose] else {
            guard try provider.existing(expectedID: nil, for: provider.begin(.lookup)) == nil else { throw CleanupFailure.stale }
            return
        }
        try provider.clear(expectedID: id, storageState: .confirmedEmpty, for: provider.begin(.clear))
        guard try provider.existing(expectedID: nil, for: provider.begin(.lookup)) == nil else { throw CleanupFailure.exchangeUnknown }
        try layout.requireEmpty(for: target)
    }
    func verifyKeyAbsent(for target: DeviceCleanupTarget) throws {
        let purpose = try purpose(for: target)
        try layout.requireEmpty(for: target)
        guard let provider = keys[purpose], try provider.existing(expectedID: nil, for: provider.begin(.lookup)) == nil else { throw CleanupFailure.unavailable }
    }
}

/// These control records retain only original cleanup reconciliation evidence.
/// Separate device-only Keychain slots are never included in business-store erasure.
private struct DevelopmentNativeManifest: Codable {
    let version: String
    var deviceVersion: CleanupDeviceVersion { version == "NativeDeviceManifest@2" ? .v3 : .v4 }
    let scope: AccountCleanupScope
    let nonce: UUID
    let sdkHash: String
    // The server's registered stateRef always uses the original SDK digest.
    // Demo renewal separately pins the current Keychain bytes for local erasure.
    var renewedSDKHash: String? = nil
    var currentSDKHash: String { renewedSDKHash ?? sdkHash }
    let directories: [String: [String]]
    let keyIDs: [String: UUID]
    func encoded() throws -> Data {
        let encoder = JSONEncoder(); encoder.outputFormatting = [.sortedKeys, .withoutEscapingSlashes]
        return try encoder.encode(self)
    }
    // Stable SDK/installation identity, not a frozen directory inventory. Native
    // roots/keys are pinned after writer retirement for each actual invocation.
    private struct Identity: Encodable { let version: String; let scope: AccountCleanupScope; let nonce: UUID; let sdkHash: String }
    var stateRef: String {
        get throws {
            let encoder = JSONEncoder(); encoder.outputFormatting = [.sortedKeys, .withoutEscapingSlashes]
            return developmentCleanupHash(try encoder.encode(Identity(version: version, scope: scope, nonce: nonce, sdkHash: sdkHash)))
        }
    }
}
private enum DevelopmentNativeStep: String, Codable { case started, confirmed }
private struct DevelopmentNativeExecution: Codable {
    let version: String
    let stateRef: String
    let intentID: UUID
    let operationID: String
    let invocationID: String
    let requestDigest: String
    let directories: [String: [String]]
    let keyIDs: [String: UUID]
    var steps: [String: DevelopmentNativeStep]
}
private func developmentCleanupHash(_ value: Data) -> String {
    SHA256.hash(data: value).map { String(format: "%02x", $0) }.joined()
}

/// The only concrete device executor. A server call supplies no native path/key.
/// Original per-target intent precedes each syscall; restart inspects a started
/// target without re-erasing it, then may continue targets never started before.
@MainActor private final class DevelopmentDeviceNativeExecutor: DeviceCleanupNativeExecuting {
    let scope: AccountCleanupScope
    let stateRef: String
    let manifest: DevelopmentNativeManifest
    private let manifestStore: KeychainSessionStore
    private let executionStore: KeychainSessionStore
    private let sdkStore: KeychainSessionStore
    private let offline: OfflineTripController
    private let layout: DevelopmentDeviceNativeLayout
    private let stores: DevelopmentDeviceNativeStores
    private let nativeDirectories: [String: [String]]
    private let nativeKeyIDs: [String: UUID]
    private let validateOwner: @MainActor () throws -> Void
    private let quiesce: @MainActor () throws -> Void
    private let clearSDK: @MainActor () throws -> Void
    private var execution: DevelopmentNativeExecution?
    private var executionBytes: Data?
    private var usable = true
    #if G2C_DEMO_BETA || G2C_APP_STORE_RELEASE
    /// #1689: the notification lists, read asynchronously just before each native run; nil outside one.
    var reminderSnapshot: LioReminderSnapshot?
    #endif

    init(manifest: DevelopmentNativeManifest, manifestStore: KeychainSessionStore,
         executionStore: KeychainSessionStore, sdkStore: KeychainSessionStore,
         offline: OfflineTripController, endpoint: URL,
         validateOwner: @escaping @MainActor () throws -> Void,
         quiesce: @escaping @MainActor () throws -> Void, clearSDK: @escaping @MainActor () throws -> Void) throws {
        self.manifest = manifest; scope = manifest.scope; stateRef = try manifest.stateRef
        self.manifestStore = manifestStore; self.executionStore = executionStore; self.sdkStore = sdkStore
        self.offline = offline; self.quiesce = quiesce; self.clearSDK = clearSDK; self.validateOwner = validateOwner
        guard ["NativeDeviceManifest@2", "NativeDeviceManifest@3"].contains(manifest.version), manifest.sdkHash.count == 64,
              manifest.currentSDKHash.count == 64 else { throw CleanupFailure.stale }
        layout = try DevelopmentDeviceNativeLayout(scope: manifest.scope, version: manifest.deviceVersion)
        executionBytes = try executionStore.load()?.withBytes { $0 }
        let restored: DevelopmentNativeExecution?
        if let bytes = executionBytes {
            guard bytes.count <= 32768 else { throw CleanupFailure.unavailable }
            let value = try JSONDecoder().decode(DevelopmentNativeExecution.self, from: bytes)
            let encoder = JSONEncoder(); encoder.outputFormatting = [.sortedKeys, .withoutEscapingSlashes]
            guard try encoder.encode(value) == bytes, value.version == "NativeDeviceExecution@2", value.stateRef == stateRef,
                  Set(value.steps.keys).isSubset(of: Set(manifest.deviceVersion.nativeTargets.map(\.rawValue))) else { throw CleanupFailure.stale }
            restored = value
        } else { restored = nil }
        let references = try layout.manifestReferences()
        guard references == manifest.directories else { throw CleanupFailure.stale }
        if let restored { guard restored.directories == references, restored.keyIDs == manifest.keyIDs else { throw CleanupFailure.stale } }
        stores = try DevelopmentDeviceNativeStores(scope: manifest.scope, layout: layout, endpoint: endpoint, originalKeyIDs: manifest.keyIDs)
        nativeDirectories = references
        nativeKeyIDs = Dictionary(uniqueKeysWithValues: stores.keyIDs.map { ($0.key.rawValue, $0.value) })
        guard nativeKeyIDs == manifest.keyIDs else { throw CleanupFailure.stale }
        execution = restored
        try validateManifest()
    }
    private func currentSDKHash() throws -> String? {
        do { return try sdkStore.load()?.withBytes(developmentCleanupHash) }
        catch SessionFailure.restorationBlocked { return nil }
    }
    private func validateManifest() throws {
        try validateOwner()
        guard usable, try manifestStore.load()?.withBytes({ $0 }) == manifest.encoded(),
              try layout.manifestReferences() == nativeDirectories else { throw CleanupFailure.stale }
        let sdk = try currentSDKHash()
        guard sdk == nil || sdk == manifest.currentSDKHash else { throw CleanupFailure.stale }
    }
    private func validateExecution(_ invocation: DeviceCleanupInvocation, _ intent: UUID) throws {
        try validateManifest()
        guard invocation.version == manifest.deviceVersion, invocation.stateRef == stateRef, let execution,
              execution.intentID == intent, execution.operationID == invocation.operationID,
              execution.invocationID == invocation.invocationID, execution.requestDigest == invocation.requestDigest,
              Set(execution.steps.keys).isSubset(of: Set(invocation.targets.map(\.rawValue))),
              try executionStore.load()?.withBytes({ $0 }) == executionBytes else { throw CleanupFailure.stale }
    }
    private func save(_ next: DevelopmentNativeExecution) throws {
        try validateManifest()
        guard try executionStore.load()?.withBytes({ $0 }) == executionBytes else { throw CleanupFailure.stale }
        let encoder = JSONEncoder(); encoder.outputFormatting = [.sortedKeys, .withoutEscapingSlashes]
        let bytes = try encoder.encode(next)
        do {
            try executionStore.save(SessionMaterial(trustedSDKBytes: bytes))
            guard try executionStore.load()?.withBytes({ $0 }) == bytes else { throw CleanupFailure.exchangeUnknown }
            try validateManifest()
            execution = next; executionBytes = bytes
        } catch { usable = false; throw CleanupFailure.exchangeUnknown }
    }
    func executeOriginal(_ invocation: DeviceCleanupInvocation, intentID: UUID) throws -> DeviceCleanupNativeOutcome {
        try validateManifest()
        guard execution == nil, executionBytes == nil, invocation.state == .pending,
              invocation.version == manifest.deviceVersion, invocation.stateRef == stateRef else { throw CleanupFailure.stale }
        // SDK stays intact until the original account confirmation exit. All
        // business hosts are retired before filesystem/key operations begin.
        try quiesce(); try validateManifest()
        try save(.init(version: "NativeDeviceExecution@2", stateRef: stateRef, intentID: intentID,
            operationID: invocation.operationID, invocationID: invocation.invocationID,
            requestDigest: invocation.requestDigest, directories: nativeDirectories, keyIDs: nativeKeyIDs, steps: [:]))
        return try advance(invocation, intent: intentID)
    }
    func reconcileOriginal(_ invocation: DeviceCleanupInvocation, intentID: UUID) throws -> DeviceCleanupNativeOutcome {
        try quiesce(); try validateExecution(invocation, intentID)
        return try advance(invocation, intent: intentID)
    }
    private func advance(_ invocation: DeviceCleanupInvocation, intent: UUID) throws -> DeviceCleanupNativeOutcome {
        try validateExecution(invocation, intent)
        // Shared keys are last. Fixed snapshot precedes residue so aggregate
        // emptiness is proved before deleting its one canonical key.
        let order: [DeviceCleanupTarget] = [.sdkSession, .encryptedMessage, .tripPending, .tripScoped, .needsPlanning,
            .memoryManual, .memoryLifecycle, .memoryTyped, .memoryHistory, .memoryErasure, .memoryCandidate, .needsPending, .feedbackPending,
            .offlineTrip, .offlineWriteResidue, .messageKey, .tripKey, .memoryKey, .needsKey, .feedbackKey, .offlineKey]
        for target in order where invocation.targets.contains(target) {
            try validateExecution(invocation, intent)
            guard var next = execution else { throw CleanupFailure.stale }
            if next.steps[target.rawValue] != nil {
                // An existing intent never repeats an uncertain deletion.
                do { try verify(target, reason: invocation.reason) } catch { return .unknown }
                if next.steps[target.rawValue] == .confirmed { continue }
            } else {
                next.steps[target.rawValue] = .started; try save(next)
                do { try erase(target, reason: invocation.reason); try verify(target, reason: invocation.reason) } catch { return .unknown }
            }
            guard var completed = execution else { throw CleanupFailure.stale }
            completed.steps[target.rawValue] = .confirmed; try save(completed)
        }
        try validateExecution(invocation, intent)
        for target in invocation.targets { try verify(target, reason: invocation.reason) }
        return .confirmed
    }
    private func erase(_ target: DeviceCleanupTarget, reason: DeviceCleanupReason) throws {
        switch target {
        case .sdkSession:
            let current = try currentSDKHash()
            guard current == nil || current == manifest.currentSDKHash else { throw CleanupFailure.stale }
            if current != nil { try clearSDK() }
        case .offlineTrip:
            if try layout.primaryURL(for: target) != nil { try offline.clearDeviceAccount(account: scope.account) }
            else { try offline.verifyDeviceAnchorCleared() }
        case .offlineWriteResidue:
            if try layout.primaryURL(for: target) != nil { try offline.clearDeviceTemporaryWrites(account: scope.account) }
        case .messageKey, .tripKey, .memoryKey, .needsKey, .feedbackKey, .offlineKey:
            try stores.eraseKey(for: target)
        #if G2C_DEMO_BETA || G2C_APP_STORE_RELEASE
        case .encryptedMessage:
            try stores.eraseFiles(for: target)
            try stores.clearLocalSupportDraft()
            // Nationality and arrival progress sit in shared UserDefaults. JT 2026-11-25 approved clearing them
            // when the account is deleted only, not when a session is found invalid or offline data expires.
            if LioDeviceDefaultsCleanup.applies(to: reason.rawValue) {
                LioDeviceDefaultsCleanup.erase()
                try LioOfflineVaultCleanup.eraseAll()
                LioAppIntentRouteBridge.clearSharedSurfaces()
                LioDeviceDefaultsCleanup.eraseAppGroupDefaults()
                // #1741: the nationality now lives under this account's own key; only this account's is removed.
                LioNationalityStore.erase(account: scope.account.uuidString)
                try LioLocationConsentStore.eraseWithdrawal(environment: scope.environment, account: scope.account)
                LioWakeReceipt().erase(for: .init(environment: scope.environment, account: scope.account))
                PrivacyPolicyVersionStore().erase(
                    for: PrivacyPolicyVersionPolicy.accountKey(environment: scope.environment, account: scope.account)
                )
                // #1689 / #1922: the sight booking reminders this account set, waiting and shown; other notifications,
                // other accounts' reminders and reminders set before #1922 stay.
                // The lists were read asynchronously before this step (`reminderSnapshot`); none read: unknown.
                let reminders = LioAttractionReminderScope(account: scope.account.uuidString)
                try LioAttractionReminderPurge.erase(reminderSnapshot, of: reminders, in: LioSystemReminderNotifications())
                reminderSnapshot = reminderSnapshot?.withoutSightReminders(of: reminders)
                LioAttractionReminderPurge.forgetServerRecords(account: scope.account.uuidString)
                // A-8 (#2852): and the sight booking reminders set before #1922, which carry no account segment.
                // Notifications on this phone only.
                try LioAttractionReminderPurge.eraseLegacy(reminderSnapshot, in: LioSystemReminderNotifications())
                reminderSnapshot = reminderSnapshot?.withoutLegacySightReminders()
            }
        #endif
        default: try stores.eraseFiles(for: target)
        }
    }
    private func verify(_ target: DeviceCleanupTarget, reason: DeviceCleanupReason) throws {
        switch target {
        case .sdkSession: guard try currentSDKHash() == nil else { throw CleanupFailure.unavailable }
        case .messageKey, .tripKey, .memoryKey, .needsKey, .feedbackKey, .offlineKey:
            try stores.verifyKeyAbsent(for: target)
        case .offlineTrip, .offlineWriteResidue:
            if target == .offlineTrip { try offline.verifyDeviceAnchorCleared() }
            let directories = try layout.directories(for: target)
            for directory in directories {
                guard let url = try directory.existingURLForTrustedHost() else { continue }
                let names = try FileManager.default.contentsOfDirectory(atPath: url.path)
                if target == .offlineTrip { guard !names.contains("snapshot.aesgcm") else { throw CleanupFailure.unavailable } }
                else { guard names.allSatisfy({ $0 == "snapshot.aesgcm" }) else { throw CleanupFailure.unavailable } }
                try directory.validateIdentity()
            }
        #if G2C_DEMO_BETA || G2C_APP_STORE_RELEASE
        case .encryptedMessage:
            try layout.requireEmpty(for: target)
            try stores.verifyLocalSupportDraftAbsent()
            if LioDeviceDefaultsCleanup.applies(to: reason.rawValue) {
                // A resumed cleanup only verifies a started step; removing two shared keys again is harmless and
                // keeps an interrupted deletion from ending as unknown.
                LioDeviceDefaultsCleanup.erase()
                try LioDeviceDefaultsCleanup.requireAbsent()
                try LioOfflineVaultCleanup.eraseAll()
                try LioOfflineVaultCleanup.requireAbsent()
                LioAppIntentRouteBridge.clearSharedSurfaces()
                LioDeviceDefaultsCleanup.eraseAppGroupDefaults()
                try LioDeviceDefaultsCleanup.requireAppGroupAbsent()
                // #1741 / #1689: the same holds for the account's nationality and the sight booking reminders:
                // remove again (harmless), then read back and fail the step if anything is left.
                LioNationalityStore.erase(account: scope.account.uuidString)
                try LioLocationConsentStore.eraseWithdrawal(environment: scope.environment, account: scope.account)
                guard LioNationalityStore.isAbsent(account: scope.account.uuidString) else { throw CleanupFailure.unavailable }
                let wakeReceipt = LioWakeReceipt()
                let wakeScope = LioWakeReceipt.Scope(environment: scope.environment, account: scope.account)
                wakeReceipt.erase(for: wakeScope)
                try wakeReceipt.requireAbsent(for: wakeScope)
                let privacyPolicyStore = PrivacyPolicyVersionStore()
                let privacyPolicyKey = PrivacyPolicyVersionPolicy.accountKey(environment: scope.environment, account: scope.account)
                privacyPolicyStore.erase(for: privacyPolicyKey)
                try privacyPolicyStore.requireAbsent(for: privacyPolicyKey)
                // A fresh snapshot (a resumed cleanup) that still lists a sight reminder removes it and leaves
                // the step unknown, so the next pass reads again; the workflow also re-reads before the receipt.
                let reminders = LioAttractionReminderScope(account: scope.account.uuidString)
                if let snapshot = reminderSnapshot, !snapshot.residue(of: reminders).isEmpty {
                    try LioAttractionReminderPurge.erase(snapshot, of: reminders, in: LioSystemReminderNotifications())
                    reminderSnapshot = snapshot.withoutSightReminders(of: reminders)
                    throw LioAttractionReminderPurge.Failure.stillPresent
                }
                if let snapshot = reminderSnapshot, !snapshot.legacySightReminders.isEmpty {
                    try LioAttractionReminderPurge.eraseLegacy(snapshot, in: LioSystemReminderNotifications())
                    reminderSnapshot = snapshot.withoutLegacySightReminders()
                    throw LioAttractionReminderPurge.Failure.stillPresent
                }
                try LioAttractionReminderPurge.requireAbsent(reminderSnapshot, of: reminders)
                try LioAttractionReminderPurge.requireLegacyAbsent(reminderSnapshot)
            }
        #endif
        default: try layout.requireEmpty(for: target)
        }
    }
}

/// One original workflow per protected account slot, exposed through safe UI commands.
@MainActor private final class DevelopmentCleanupWorkflow {
    let host = AccountCleanupContainerHost()
    private let endpoint: MessageEndpoint
    private let preferredVersion: CleanupDeviceVersion
    var version: CleanupDeviceVersion { manifest?.deviceVersion ?? preferredVersion }
    private let sdkStore: KeychainSessionStore
    private let offline: OfflineTripController
    private let manifestStore: KeychainSessionStore
    private let executionStore: KeychainSessionStore
    private let deviceStore: KeychainSessionStore
    private let accountStore: KeychainSessionStore
    private let indexStore: KeychainSessionStore
    private let ordinary: (configuration: DevelopmentSessionConfiguration, lease: DevelopmentSessionLease, sdkHash: String)?
    private let quiesce: @MainActor () throws -> Void
    private let clearSDK: @MainActor () throws -> Void
    private var manifest: DevelopmentNativeManifest?
    private var executor: DevelopmentDeviceNativeExecutor?
    private var device: DeviceCleanupClient?
    private var account: AccountCleanupClient?
    private var lifetime: AccountCleanupLifetime
    private var active = true
    private var enrolling = false
    private var terminalControls: CleanupControlTerminal?
    private var controlsPending = false
    /// The fresh Apple authorization before confirming (#2408) was cancelled or failed; the screen offers
    /// "delete anyway" (CLEANUP-API@1, no revocation) or "back". Nothing was sent.
    private var appleDeclined = false
    var holdsBusinessFence: Bool {
        if terminalControls != nil || controlsPending { return true }
        if preferredVersion == .v4 && manifest?.deviceVersion == .v3 { return true } // Original recovery only; never upgrade its scope.
        do {
            if let device, try device.hasVerifiedIdentityRefusal { return true }
            return try account?.requiresRestrictedProgress ?? false
        } catch { return true }
    }

    static func slot(environment: UUID, suffix: String) throws -> KeychainSessionStore {
        let app = try DevelopmentKeychainIdentity.read()
        return KeychainSessionStore(scope: try .init(namespace: .init(environment: environment, slot: suffix),
            applicationIdentifier: app), protection: .whenUnlockedThisDeviceOnly)
    }
    static func selection(environment: UUID) throws -> CleanupControlSelection? {
        let index = try slot(environment: environment, suffix: "M3.Cleanup.Selected")
        guard let data = try index.load()?.withBytes({ $0 }) else { return nil }
        let selected = try CleanupControlSelection(bytes: data)
        switch selected {
        case .original(let scope): guard scope.environment == environment else { throw CleanupFailure.stale }
        case .finalizing(let plan): guard plan.scope.environment == environment else { throw CleanupFailure.stale }
        case .terminal: break
        }
        return selected
    }
    static func controlStore(scope: AccountCleanupScope) throws -> DevelopmentControlRecordStore {
        try .init(scope: scope,
            manifest: slot(environment: scope.environment, suffix: "M3.Cleanup.Manifest." + scope.account.uuidString),
            execution: slot(environment: scope.environment, suffix: "M3.Cleanup.Execution." + scope.account.uuidString),
            device: slot(environment: scope.environment, suffix: "M3.Cleanup.Device." + scope.account.uuidString),
            account: slot(environment: scope.environment, suffix: "M3.Cleanup.Account." + scope.account.uuidString),
            selected: slot(environment: scope.environment, suffix: "M3.Cleanup.Selected"))
    }
    init(scope: AccountCleanupScope, endpoint: URL, sdkStore: KeychainSessionStore, offline: OfflineTripController,
         ordinary: (DevelopmentSessionConfiguration, DevelopmentSessionLease, String)?, preferredVersion: CleanupDeviceVersion = .v3,
         providerLaunch: Bool = false,
         quiesce: @escaping @MainActor () throws -> Void, clearSDK: @escaping @MainActor () throws -> Void) throws {
        self.preferredVersion = preferredVersion
        self.endpoint = try MessageEndpoint(url: endpoint, maximumRequestBytes: 16384, maximumResponseBytes: 65536, allowLoopbackHTTP: true)
        self.sdkStore = sdkStore; self.offline = offline; self.ordinary = ordinary; self.quiesce = quiesce; self.clearSDK = clearSDK
        manifestStore = try Self.slot(environment: scope.environment, suffix: "M3.Cleanup.Manifest." + scope.account.uuidString)
        executionStore = try Self.slot(environment: scope.environment, suffix: "M3.Cleanup.Execution." + scope.account.uuidString)
        deviceStore = try Self.slot(environment: scope.environment, suffix: "M3.Cleanup.Device." + scope.account.uuidString)
        accountStore = try Self.slot(environment: scope.environment, suffix: "M3.Cleanup.Account." + scope.account.uuidString)
        indexStore = try Self.slot(environment: scope.environment, suffix: "M3.Cleanup.Selected")
        if let bytes = try manifestStore.load()?.withBytes({ $0 }) {
            guard bytes.count <= 32768 else { throw CleanupFailure.unavailable }
            let original = try JSONDecoder().decode(DevelopmentNativeManifest.self, from: bytes)
            guard ["NativeDeviceManifest@2", "NativeDeviceManifest@3"].contains(original.version), original.scope.environment == scope.environment, original.scope.account == scope.account,
                  try original.encoded() == bytes else { throw CleanupFailure.stale }
            manifest = original
        }
        lifetime = AccountCleanupLifetime(scope: manifest?.scope ?? scope)
        if let manifest {
            // A pending registration has no enrolled-device credential yet. Require the original
            // scope, grant and registration, with neither account nor erasure work, before allowing
            // the launch host to check that grant online. Activation still reopens both journals.
            if providerLaunch, ordinary == nil, preferredVersion == .v4, manifest.deviceVersion == .v4,
               manifest.scope == scope, try executionStore.load() == nil, try accountStore.load() == nil,
               try sdkStore.load()?.withBytes(developmentCleanupHash) == manifest.currentSDKHash,
               try DeviceCleanupClient.hasOnlyPendingRegistration(in: deviceStore, scope: scope,
                   stateRef: manifest.stateRef, version: .v4) {
                refresh()
                return
            }
            try configureClients()
        }
        #if G2C_DEMO_BETA || G2C_APP_STORE_RELEASE
        try pinRenewedDemoCredential()
        #endif
        host.bind { [weak self] command in await self?.perform(command) }
        host.appleChoiceDismissed = { [weak self] in self?.appleDeclined = false }
        refresh()
    }
    #if G2C_DEMO_BETA || G2C_APP_STORE_RELEASE
    /// Only a newly verified, current session for the same owner can repin local
    /// SDK bytes. The registered stateRef and any in-flight cleanup stay sealed.
    private func pinRenewedDemoCredential() throws {
        guard let original = manifest, let ordinary, ordinary.sdkHash != original.currentSDKHash else { return }
        try check()
        guard ordinary.configuration.accountID == original.scope.account,
              ordinary.lease.session.isCurrent(ordinary.lease.operation),
              try sdkStore.load()?.withBytes(developmentCleanupHash) == ordinary.sdkHash,
              try executionStore.load() == nil, let device, let account else { throw CleanupFailure.stale }
        switch device.state {
        case .ready, .registrationUnknown, .enrolled: break
        default: throw CleanupFailure.stale
        }
        guard try account.permitsOrdinaryCredentialRenewal, try !device.hasVerifiedIdentityRefusal,
              try manifestStore.load()?.withBytes({ $0 }) == original.encoded() else { throw CleanupFailure.stale }
        var next = original
        next.renewedSDKHash = ordinary.sdkHash
        let bytes = try next.encoded()
        try manifestStore.save(SessionMaterial(trustedSDKBytes: bytes))
        guard try manifestStore.load()?.withBytes({ $0 }) == bytes else { throw CleanupFailure.exchangeUnknown }
        manifest = next
    }
    #endif
    func invalidate() { active = false; lifetime.invalidate(); device?.invalidate(); account?.invalidate(); host.invalidate() }
    func requireCurrent() throws { try check() }
    private func check() throws { guard active else { throw CleanupFailure.stale }; try Task.checkCancellation() }
    private func configureClients() throws {
        try check()
        if let ordinary {
            device = try DeviceCleanupClient(development: endpoint, lifetime: lifetime, securePersistence: deviceStore,
                session: ordinary.lease.session, sessionOperation: ordinary.lease.operation,
                credentials: { [weak self] in try self?.check(); return self?.ordinary?.configuration.token }, requestTimeout: 10, resourceTimeout: 20, version: version)
            account = try AccountCleanupClient(development: endpoint, lifetime: lifetime, securePersistence: accountStore,
                session: ordinary.lease.session, sessionOperation: ordinary.lease.operation,
                credentials: { [weak self] in try self?.check(); return self?.ordinary?.configuration.token },
                beforeConfirmation: { [weak self] _ in guard let self else { throw CleanupFailure.stale }; try self.validateBeforeConfirmation(); try self.quiesce() },
                requestTimeout: 10, resourceTimeout: 20)
        } else {
            device = try DeviceCleanupClient(developmentOriginalDevice: endpoint, lifetime: lifetime,
                securePersistence: deviceStore, requestTimeout: 10, resourceTimeout: 20)
            if try accountStore.load() != nil {
                do {
                    account = try AccountCleanupClient(developmentRestrictedProgress: endpoint, lifetime: lifetime,
                        securePersistence: accountStore, requestTimeout: 10, resourceTimeout: 20)
                } catch CleanupFailure.unavailable { account = nil } // No prepared capability; never fabricate one.
            }
        }
    }
    /// Every native run goes through here (#1689): the notification lists are read asynchronously first, so the
    /// synchronous cleanup steps never wait on the main thread for the system.
    private func executeNative(_ device: DeviceCleanupClient) async throws -> DeviceCleanupNativeOutcome {
        let executor = try nativeExecutor()
        #if G2C_DEMO_BETA || G2C_APP_STORE_RELEASE
        executor.reminderSnapshot = await LioAttractionReminderPurge.read(LioSystemReminderNotifications())
        defer { executor.reminderSnapshot = nil }
        try check()
        #endif
        return try device.executeNative(using: executor)
    }

    /// Before a device receipt is reported for account deletion: read both notification lists again and stop
    /// (recorded as unknown) while any sight booking reminder is still there. Other reasons are not checked.
    private func requireSightRemindersCleared(_ device: DeviceCleanupClient) async throws {
        #if G2C_DEMO_BETA || G2C_APP_STORE_RELEASE
        guard case .invocation(let invocation, _) = device.state,
              LioAttractionReminderPurge.applies(to: invocation.reason.rawValue) else { return }
        // The same account the native executor erased for: the manifest's scope.
        guard let manifest else { throw CleanupFailure.unavailable }
        let reminders = LioAttractionReminderScope(account: manifest.scope.account.uuidString)
        let snapshot = await LioAttractionReminderPurge.read(LioSystemReminderNotifications())
        try check()
        do {
            try LioAttractionReminderPurge.requireAbsent(snapshot, of: reminders)
            try LioAttractionReminderPurge.requireLegacyAbsent(snapshot)
        } catch {
            // A-8 (#2852): the native cleanup does not run again once confirmed, so whatever is still listed here
            // (a reminder that went off between the read and the removal, or old sight reminders left by a build
            // from before A-8 that ran the cleanup) is removed now, and the next pass reads again before the
            // receipt. The same scope as the cleanup step: this account's prefix and the ones without a segment.
            let notifications = LioSystemReminderNotifications()
            try? LioAttractionReminderPurge.erase(snapshot, of: reminders, in: notifications)
            try? LioAttractionReminderPurge.eraseLegacy(snapshot, in: notifications)
            throw CleanupFailure.unavailable
        }
        #endif
    }

    private func nativeExecutor() throws -> DevelopmentDeviceNativeExecutor {
        if let executor { return executor }
        try check(); try quiesce(); try check()
        guard let manifest else { throw CleanupFailure.unavailable }
        let value = try DevelopmentDeviceNativeExecutor(manifest: manifest, manifestStore: manifestStore,
            executionStore: executionStore, sdkStore: sdkStore, offline: offline, endpoint: endpoint.url,
            validateOwner: { [weak self] in guard let self else { throw CleanupFailure.stale }; try self.check() },
            quiesce: quiesce, clearSDK: clearSDK)
        executor = value; return value
    }
    private func prepareResources() throws {
        try check()
        if case .finalizing = try Self.selection(environment: lifetime.scope.environment) { throw CleanupFailure.unavailable }
        guard manifest == nil, let ordinary, ordinary.lease.session.isCurrent(ordinary.lease.operation),
              let material = try sdkStore.load() else { throw CleanupFailure.unavailable }
        try check()
        let layout = try DevelopmentDeviceNativeLayout(scope: lifetime.scope, version: version)
        let stores = try DevelopmentDeviceNativeStores(scope: lifetime.scope, layout: layout, endpoint: endpoint.url)
        let next = DevelopmentNativeManifest(version: version == .v3 ? "NativeDeviceManifest@2" : "NativeDeviceManifest@3", scope: lifetime.scope, nonce: UUID(),
            sdkHash: material.withBytes(developmentCleanupHash), directories: try layout.manifestReferences(),
            keyIDs: Dictionary(uniqueKeysWithValues: stores.keyIDs.map { ($0.key.rawValue, $0.value) }))
        let bytes = try next.encoded()
        guard try manifestStore.load() == nil, try deviceStore.load() == nil, try accountStore.load() == nil,
              try executionStore.load() == nil else { throw CleanupFailure.stale }
        try manifestStore.save(SessionMaterial(trustedSDKBytes: bytes))
        guard try manifestStore.load()?.withBytes({ $0 }) == bytes else { throw CleanupFailure.exchangeUnknown }
        // Selection is local original-state routing only, never an operation ID.
        let scopeBytes = try JSONEncoder().encode(next.scope)
        try indexStore.save(SessionMaterial(trustedSDKBytes: scopeBytes))
        guard try indexStore.load()?.withBytes({ $0 }) == scopeBytes else { throw CleanupFailure.exchangeUnknown }
        manifest = next; try configureClients()
    }
    private func validateBeforeConfirmation() throws {
        try check()
        guard let manifest else { throw CleanupFailure.unavailable }
        let layout = try DevelopmentDeviceNativeLayout(scope: manifest.scope, version: manifest.deviceVersion)
        guard try layout.manifestReferences() == manifest.directories,
              try manifestStore.load()?.withBytes({ $0 }) == manifest.encoded(),
              try sdkStore.load()?.withBytes(developmentCleanupHash) == manifest.currentSDKHash else { throw CleanupFailure.stale }
        _ = try DevelopmentDeviceNativeStores(scope: manifest.scope, layout: layout, endpoint: endpoint.url, originalKeyIDs: manifest.keyIDs)
    }
    /// Only a sealed successful formal synchronization can provision the previously
    /// absent offline directory/key. Existing objects/keys can never be replaced.
    func recordOfflineProvision(_ provision: OfflineTripStorageProvision) {
        do {
            try check()
            guard let original = manifest, let device else { return }
            switch device.state { case .ready, .registrationUnknown, .enrolled: break; default: throw CleanupFailure.stale }
            guard provision.namespace.backend == original.scope.environment, provision.namespace.account == original.scope.account else { throw CleanupFailure.stale }
            try offline.validateStorageProvision(provision)
            let layout = try DevelopmentDeviceNativeLayout(scope: original.scope, version: original.deviceVersion)
            let current = try layout.manifestReferences()
            let offlineTargets: Set<String> = Set([DeviceCleanupTarget.offlineTrip, .offlineWriteResidue, .offlineKey].map(\.rawValue))
            for (target, before) in original.directories {
                guard let now = current[target], before.count == now.count else { throw CleanupFailure.stale }
                for (old, new) in zip(before, now) {
                    guard old == new || (offlineTargets.contains(target) && old.hasPrefix("absent:") && new.hasPrefix("directory:")) else { throw CleanupFailure.stale }
                }
            }
            let stores = try DevelopmentDeviceNativeStores(scope: original.scope, layout: layout, endpoint: endpoint.url)
            let actual = Dictionary(uniqueKeysWithValues: stores.keyIDs.map { ($0.key.rawValue, $0.value) })
            let offlinePurpose = MessageKeyPurpose.localOfflineTripSnapshotV1.rawValue
            guard actual[offlinePurpose] == provision.keyID else { throw CleanupFailure.stale }
            for (purpose, id) in original.keyIDs { guard actual[purpose] == nil || actual[purpose] == id else { throw CleanupFailure.stale } }
            for (purpose, _) in actual where original.keyIDs[purpose] == nil { guard purpose == offlinePurpose else { throw CleanupFailure.stale } }
            var expected = original.keyIDs; expected[offlinePurpose] = provision.keyID
            let next = DevelopmentNativeManifest(version: original.version, scope: original.scope, nonce: original.nonce,
                sdkHash: original.sdkHash, renewedSDKHash: original.renewedSDKHash, directories: current, keyIDs: expected)
            guard try next.stateRef == original.stateRef,
                  try manifestStore.load()?.withBytes({ $0 }) == original.encoded() else { throw CleanupFailure.stale }
            try check(); try offline.validateStorageProvision(provision)
            let bytes = try next.encoded(); try manifestStore.save(SessionMaterial(trustedSDKBytes: bytes))
            guard try manifestStore.load()?.withBytes({ $0 }) == bytes else { throw CleanupFailure.exchangeUnknown }
            try check(); try offline.validateStorageProvision(provision)
            manifest = next
        } catch { if active { refresh(unknown: true) } }
    }
    private func settleRevocation() throws {
        guard let account, try account.requiresRestrictedProgress else { return }
        try check(); try quiesce()
        let current: String?
        do { current = try sdkStore.load()?.withBytes(developmentCleanupHash) }
        catch SessionFailure.restorationBlocked { current = nil }
        guard let manifest, current == nil || current == manifest.currentSDKHash else { throw CleanupFailure.stale }
        if current != nil { try clearSDK() }
    }
    func enrollOnline() async {
        guard active, !enrolling, terminalControls == nil, !controlsPending else { return }
        enrolling = true; refresh()
        do {
            if manifest == nil { try prepareResources() }
            guard let device, let manifest, let ordinary,
                  ordinary.lease.session.isCurrent(ordinary.lease.operation),
                  try sdkStore.load()?.withBytes(developmentCleanupHash) == manifest.currentSDKHash else { throw CleanupFailure.stale }
            // A verified switch back to an existing account must restore its own
            // original recovery locator. Never replace an unfinished clear plan.
            if case .finalizing = try Self.selection(environment: lifetime.scope.environment) { throw CleanupFailure.unavailable }
            let selected = try JSONEncoder().encode(manifest.scope)
            try indexStore.save(SessionMaterial(trustedSDKBytes: selected))
            guard try indexStore.load()?.withBytes({ $0 }) == selected else { throw CleanupFailure.exchangeUnknown }
            if case .ready = device.state {
                _ = try await device.perform(device.prepareRegistration(stateRef: manifest.stateRef)); try check()
            }
            enrolling = false; refresh()
        } catch { enrolling = false; if active { refresh(unknown: true) } }
    }
    func reconnectIdentityRefused(material: SessionMaterial) async {
        guard active, !enrolling else { return }
        enrolling = true; refresh()
        var unknown = false
        defer { enrolling = false; if active { refresh(unknown: unknown) } }
        do {
            try check()
            guard let device, let manifest, let ordinary,
                  material.withBytes(developmentCleanupHash) == manifest.currentSDKHash,
                  ordinary.sdkHash == manifest.currentSDKHash else { throw CleanupFailure.stale }
            try quiesce(); try check()
            let verified = try await device.perform(device.prepareIdentityVerification()); try check()
            if case .identityAllowed = verified { return } // No clearing and no offline renewal.
            guard case .identityRefused = verified else { throw CleanupFailure.unavailable }
            try offline.denyRejectedIdentity(material: material)
            try check(); try quiesce()
            if case .enrolled = device.state {
                _ = try await device.perform(device.prepareSessionInvalidation()); try check()
            }
            if case .invocation = device.state {
                _ = try await executeNative(device); try check()
                if try device.canPrepareReceipt {
                    try await requireSightRemindersCleared(device)
                    _ = try await device.perform(device.prepareReceipt()); try check()
                }
            }
            refresh()
        } catch { unknown = true }
    }
    private func perform(_ command: AccountCleanupCommand) async {
        do {
            try check()
            if command == .finalizeControls {
                try await finalizeControlRecords(); refresh(); return
            }
            if command == .review {
                if manifest == nil { try prepareResources() }
                guard let device, let account, let manifest else { throw CleanupFailure.unavailable }
                if case .ready = device.state { _ = try await device.perform(device.prepareRegistration(stateRef: manifest.stateRef)); try check() }
                let enrolled = try device.acceptedEnrollment()
                if case .ready = account.state { try account.adoptDeviceEnrollment(enrolled) }
                if case .registered = account.state { try await account.perform(account.prepareAccountDeletion()); try check() }
            } else if command == .confirm || command == .confirmWithoutApple {
                guard let account else { throw CleanupFailure.unavailable }
                appleDeclined = false
                let original: AccountCleanupPreparation, staged: Bool
                switch account.state {
                case .awaitingConfirmation(let value): original = value; staged = false
                case .confirmationStaged(let value): original = value; staged = true  // never entered the HTTP exit
                default: throw CleanupFailure.unavailable
                }
                #if (G2C_DEMO_BETA || G2C_APP_STORE_RELEASE) && os(iOS)
                // #2408: an account that signed in with Apple here is asked once more on this final step (also when an
                // unsent confirmation resumes); the code goes only into this confirmation (CLEANUP-API@1.1). Cancelled
                // or failed: nothing is sent and the user chooses "delete anyway" (@1, Apple not revoked) or "back".
                let appleCode: String?
                if command == .confirm {
                    switch await AppleRevocationAuthorization.ask(account: lifetime.scope.account) {
                    case .notAsked: appleCode = nil
                    case .code(let code): appleCode = code
                    case .declined:
                        try check()
                        appleDeclined = true; refresh(); return
                    }
                    try check()
                    let current: AccountCleanupPreparation?
                    switch account.state {
                    case .awaitingConfirmation(let value) where !staged: current = value
                    case .confirmationStaged(let value) where staged: current = value
                    default: current = nil
                    }
                    guard self.account === account, let current, current.operationID == original.operationID,
                          current.registryDigest == original.registryDigest else { throw CleanupFailure.stale }
                    // While the sheet was up a reconnect may have found the identity refused (or still be checking):
                    // refresh() would no longer offer the confirmation, so it is not sent either.
                    guard !enrolling, let device, try !device.hasVerifiedIdentityRefusal,
                          try !account.requiresRestrictedProgress else { throw CleanupFailure.stale }
                } else { appleCode = nil }
                #else
                let appleCode: String? = nil
                #endif
                let work = staged
                    ? try account.prepareStagedConfirmation(operationID: original.operationID, registryDigest: original.registryDigest,
                                                            confirmation: "DELETE_ACCOUNT", appleAuthorizationCode: appleCode)
                    : try account.prepareConfirmation(operationID: original.operationID, registryDigest: original.registryDigest,
                                                      confirmation: "DELETE_ACCOUNT", appleAuthorizationCode: appleCode)
                do { try await account.perform(work); try check() }
                catch { try settleRevocation(); throw error }
                try settleRevocation()
                forgetAppleAccountIfRevoked(account)
            } else if command == .checkOriginal {
                guard let device, let account else { throw CleanupFailure.unavailable }
                if case .registrationUnknown = device.state { _ = try await device.perform(device.prepareRegistrationQuery()); try check() }
                else {
                    _ = try await account.read(account.prepareOriginalRead()); try check(); try settleRevocation()
                    forgetAppleAccountIfRevoked(account)
                }
            } else if command == .cleanDevice {
                guard let device else { throw CleanupFailure.unavailable }
                if case .enrolled = device.state {
                    let work: DeviceCleanupWork
                    if try device.hasVerifiedIdentityRefusal { work = try device.prepareSessionInvalidation() }
                    else {
                        guard let account else { throw CleanupFailure.unavailable }
                        work = try device.prepareAccountCleanup(account.originalDeviceAuthorization())
                    }
                    _ = try await device.perform(work); try check()
                }
                _ = try await executeNative(device); try check()
                try await requireSightRemindersCleared(device)
                _ = try await device.perform(device.prepareReceipt()); try check()
            } else if command == .reportDevice {
                guard let device else { throw CleanupFailure.unavailable }
                try await requireSightRemindersCleared(device)
                _ = try await device.perform(device.prepareReceipt()); try check()
            } else if command == .checkDevice {
                guard let device else { throw CleanupFailure.unavailable }
                if case .callUnknown = device.state { _ = try await device.perform(device.prepareOriginalCallQuery()); try check() }
                else {
                    _ = try await device.perform(device.prepareOriginalInvocationQuery()); try check()
                    if case .invocation(_, local: .unknown) = device.state {
                        _ = try await executeNative(device); try check()
                    }
                }
            }
            refresh()
        } catch {
            guard active else { return }
            refresh(unknown: error as? CleanupFailure != .stale)
        }
    }
    private func finalizeControlRecords() async throws {
        try check()
        if case .finalizing(let plan) = try Self.selection(environment: lifetime.scope.environment) {
            guard plan.scope == lifetime.scope else { throw CleanupFailure.stale }
            terminalControls = try CleanupControlFinalizer.resume(plan: plan, store: Self.controlStore(scope: plan.scope))
            controlsPending = false; return
        }
        guard let device, let manifest else { throw CleanupFailure.unavailable }
        guard case .invocation(let invocation, .confirmed) = device.state, invocation.state == .confirmed else { throw CleanupFailure.unavailable }
        guard try await executeNative(device) == .confirmed else { throw CleanupFailure.unavailable }
        try await requireSightRemindersCleared(device)
        guard case .completion(let completion) = try await device.perform(device.prepareCompletionQuery()) else { throw CleanupFailure.unavailable }
        try check()
        guard completion.scope == manifest.scope, completion.permitsAccountRecordFinalization else {
            controlsPending = true; throw CleanupFailure.unavailable
        }
        if let account {
            switch account.state {
            case .ready, .registered: break
            case .progress(let progress): guard progress.operationID == completion.operationID else { throw CleanupFailure.stale }
            case .awaitingConfirmation(let original), .confirmationStaged(let original), .confirmationUnknown(let original):
                guard original.operationID == completion.operationID else { throw CleanupFailure.stale }
            case .registrationUnknown, .preparationUnknown, .unavailable: throw CleanupFailure.unavailable
            }
        }
        try quiesce(); try check()
        let store = DevelopmentControlRecordStore(scope: manifest.scope, manifest: manifestStore, execution: executionStore,
            device: deviceStore, account: accountStore, selected: indexStore)
        lifetime.invalidate(); device.invalidate(); account?.invalidate()
        self.device = nil; self.account = nil; executor = nil; controlsPending = true
        terminalControls = try CleanupControlFinalizer.start(completion: completion, store: store)
        controlsPending = false
    }
    /// #2408: once the account's access is revoked it is gone; drop its "signed in with Apple" entry.
    private func forgetAppleAccountIfRevoked(_ account: AccountCleanupClient) {
        #if (G2C_DEMO_BETA || G2C_APP_STORE_RELEASE) && os(iOS)
        if case .progress(let progress) = account.state, progress.businessRevoked {
            AppleRevocationAuthorization.forget(account: lifetime.scope.account)
        }
        #endif
    }
    private func refresh(unknown: Bool = false) {
        var value = AccountCleanupPresentation(); value.unknown = unknown
        guard active else { value.unavailable = true; host.show(value); return }
        if terminalControls != nil {
            value.businessStopped = true; value.originalContentComplete = true; value.controlsFinalized = true
            value.nativeOutcome = .confirmed; value.deviceState = .confirmed
            host.show(value); return
        }
        if controlsPending, device == nil {
            value.businessStopped = true; value.controlsPending = true; value.canFinalizeControls = true
            host.show(value); return
        }
        guard let device else {
            value.canReview = ordinary != nil && manifest == nil
            value.unavailable = manifest != nil
            host.show(value); return
        }
        var identityRefused = false
        do {
            identityRefused = try device.hasVerifiedIdentityRefusal
            value.businessStopped = try identityRefused || account?.requiresRestrictedProgress == true
        } catch { value.unavailable = true }
        if let account {
            switch account.state {
            case .ready, .registered: value.canReview = ordinary != nil
            case .awaitingConfirmation, .confirmationStaged: value.canConfirm = ordinary != nil; value.canRead = true
            case .preparationUnknown, .confirmationUnknown: value.canRead = true; value.unknown = true
            case .progress(let progress):
                value.progress = progress; value.canRead = true
                if progress.businessRevoked { value.canCleanDevice = true }
            case .registrationUnknown, .unavailable: value.unavailable = true
            }
        }
        if identityRefused { value.canCleanDevice = true }
        if value.businessStopped { value.canReview = false; value.canConfirm = false }
        switch device.state {
        case .registrationUnknown: value.canRead = true; value.canReview = false; value.unknown = true
        case .callUnknown: value.canReadDevice = true; value.canCleanDevice = false; value.unknown = true
        case .invocation(let invocation, let local):
            value.canReadDevice = true; value.canCleanDevice = local == nil && invocation.state == .pending
            value.nativeOutcome = local; value.deviceState = invocation.state
            value.controlsPending = invocation.reason == .accountCleanup
            value.canFinalizeControls = local == .confirmed && invocation.state == .confirmed && invocation.reason == .accountCleanup
            do { value.canReportDevice = try device.canPrepareReceipt }
            catch { value.unavailable = true }
        case .unavailable: value.unavailable = true; value.canReview = false; value.canConfirm = false
        case .ready, .enrolled: break
        }
        if enrolling {
            value.canReview = false; value.canConfirm = false; value.canRead = false
            value.canCleanDevice = false; value.canReadDevice = false; value.canReportDevice = false; value.canFinalizeControls = false; value.preparing = true
        }
        value.appleDeclined = appleDeclined && value.canConfirm
        host.show(value)
    }
}

#endif

#if DEBUG && G2C_DEMO_BETA && targetEnvironment(simulator)
/// Local-only evidence of the actual Beta cleanup coordinator. No public API,
/// remote host, real credential, deletion, or seven-day elapsed-time claim.
struct DemoCleanupRenewalProbeResult: Codable {
    let scenario: String
    let renewalAccepted: Bool
    let originalStateRefUnchanged: Bool
    let originalControlsUnchanged: Bool
    let manifestChangeIsOnlyRenewedSDKHash: Bool
    let recoveryStatus: String
    let recoveryOriginalActionID: String?
    let recoveryOriginalRequestSha256: String?
}

@MainActor enum DemoCleanupRenewalProbe {
    static let scenarios = ["ready", "registrationUnknown", "enrolled", "preparedUnregister",
                            "preparationUnknown", "foreignOwner", "confirmationDispatched", "verifiedRefusal"]
    static func run(endpoint: URL, scenario: String) async throws -> DemoCleanupRenewalProbeResult {
        guard endpoint.scheme == "http", endpoint.host == "127.0.0.1", endpoint.port != nil,
              scenarios.contains(scenario) else { throw CleanupFailure.unavailable }
        return try await DevelopmentCleanupWorkflow.probeCredentialRenewal(endpoint: endpoint, scenario: scenario)
    }
}

private extension DevelopmentCleanupWorkflow {
    struct RenewalControlSnapshot: Equatable {
        let manifest: Data?
        let device: Data?
        let account: Data?
        let execution: Data?
        let selection: Data?
        let sdk: Data?
    }
    func renewalControlSnapshot() throws -> RenewalControlSnapshot {
        try .init(manifest: manifestStore.load()?.withBytes { $0 },
                  device: deviceStore.load()?.withBytes { $0 },
                  account: accountStore.load()?.withBytes { $0 },
                  execution: executionStore.load()?.withBytes { $0 },
                  selection: indexStore.load()?.withBytes { $0 },
                  sdk: sdkStore.load()?.withBytes { $0 })
    }
    static func probeOriginalRequest(_ record: Data?, field: String) throws -> Data {
        guard let record, let fields = try JSONSerialization.jsonObject(with: record) as? [String: Any],
              let encoded = fields[field] as? String, let raw = Data(base64Encoded: encoded), !raw.isEmpty else {
            throw CleanupFailure.unavailable
        }
        return raw
    }
    func probeSeedState(_ scenario: String) async throws {
        try prepareResources()
        guard let manifest = manifest, let device = device, let account = account else {
            throw CleanupFailure.unavailable
        }
        if scenario == "registrationUnknown" {
            _ = try device.prepareRegistration(stateRef: manifest.stateRef)
            guard case .registrationUnknown = device.state else { throw CleanupFailure.unavailable }
        } else if ["enrolled", "preparedUnregister", "preparationUnknown", "confirmationDispatched", "verifiedRefusal"].contains(scenario) {
            _ = try await device.perform(device.prepareRegistration(stateRef: manifest.stateRef))
            guard case .enrolled = device.state else { throw CleanupFailure.unavailable }
            if ["preparedUnregister", "preparationUnknown", "confirmationDispatched"].contains(scenario) {
                try account.adoptDeviceEnrollment(device.acceptedEnrollment())
                let preparation = try account.prepareAccountDeletion()
                if scenario == "preparationUnknown" {
                    guard case .preparationUnknown = account.state else { throw CleanupFailure.unavailable }
                } else {
                    try await account.perform(preparation)
                    guard case .awaitingConfirmation(let prepared) = account.state else { throw CleanupFailure.unavailable }
                    if scenario == "confirmationDispatched" {
                        let confirmation = try account.prepareConfirmation(operationID: prepared.operationID,
                            registryDigest: prepared.registryDigest, confirmation: "DELETE_ACCOUNT")
                        do {
                            try await account.perform(confirmation)
                            throw CleanupFailure.unavailable
                        } catch CleanupFailure.exchangeUnknown { }
                        guard try account.requiresRestrictedProgress else { throw CleanupFailure.unavailable }
                    }
                }
            } else if scenario == "verifiedRefusal" {
                guard case .identityRefused = try await device.perform(device.prepareIdentityVerification()),
                      try device.hasVerifiedIdentityRefusal else { throw CleanupFailure.unavailable }
            }
        } else {
            guard case .ready = device.state, case .ready = account.state else { throw CleanupFailure.unavailable }
        }
    }
    static func probeCredentialRenewal(endpoint: URL, scenario: String) async throws -> DemoCleanupRenewalProbeResult {
        let environment = UUID(), owner = UUID()
        let scope = AccountCleanupScope(environment: environment, account: owner, generation: UUID())
        let sdk = try slot(environment: environment, suffix: "B691.SyntheticSDK." + owner.uuidString)
        let oldToken = "SDK.SYNTHETIC.B691." + scenario
        let oldMaterial = try SessionMaterial(trustedSDKBytes: Data(oldToken.utf8))
        let oldSession = SessionLifecycle(persistence: sdk, restorePolicy: .userInitiatedOnly)
        let oldOperation = try oldSession.beginTrustedSDKSave()
        try oldSession.save(oldMaterial, for: oldOperation)
        let originalConfiguration = DevelopmentSessionConfiguration(endpoint: endpoint, token: oldToken,
            proposalID: nil, environmentID: environment, accountID: owner, subject: "synthetic-" + scenario,
            expiresAt: Date().addingTimeInterval(7200).timeIntervalSince1970)
        let support = try FileManager.default.url(for: .applicationSupportDirectory, in: .userDomainMask,
                                                   appropriateFor: nil, create: true)
        let directory = support.appendingPathComponent("B691SyntheticOffline", isDirectory: true)
            .appendingPathComponent(environment.uuidString, isDirectory: true)
        try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true,
                                                attributes: [.posixPermissions: 0o700])
        let offline = try OfflineTripController(environment: environment,
            applicationIdentifier: DevelopmentKeychainIdentity.read(), directory: directory,
            sdkMaterial: sdk.load, policy: .acceptedTrip, clock: { nil })
        let original = try Self(scope: scope, endpoint: endpoint, sdkStore: sdk, offline: offline,
            ordinary: (originalConfiguration, .init(session: oldSession, operation: oldOperation), oldMaterial.withBytes(developmentCleanupHash)),
            preferredVersion: .v4, quiesce: {}, clearSDK: { throw CleanupFailure.unavailable })
        defer { original.invalidate() }
        try await original.probeSeedState(scenario)
        guard let manifest = original.manifest else { throw CleanupFailure.unavailable }
        // A verified new SDK save is the fixture input to the same production
        // coordinator init; its existing pin guard remains the decision maker.
        original.invalidate()
        let newToken = oldToken + ".renewed"
        let material = try SessionMaterial(trustedSDKBytes: Data(newToken.utf8))
        let session = SessionLifecycle(persistence: sdk, restorePolicy: .userInitiatedOnly)
        let operation = try session.beginTrustedSDKSave()
        try session.save(material, for: operation)
        let configuration = DevelopmentSessionConfiguration(endpoint: endpoint, token: newToken,
            proposalID: nil, environmentID: environment, accountID: scenario == "foreignOwner" ? UUID() : owner,
            subject: "synthetic-" + scenario, expiresAt: Date().addingTimeInterval(604800).timeIntervalSince1970)
        let before = try original.renewalControlSnapshot()
        let shouldAccept = !["foreignOwner", "confirmationDispatched", "verifiedRefusal"].contains(scenario)
        var accepted = false
        var afterRenewal: RenewalControlSnapshot?
        var recovery = "UNRUN_DENIED"
        var originalActionID: String?
        var originalRequestHash: String?
        do {
            let renewed = try Self(scope: scope, endpoint: endpoint, sdkStore: sdk, offline: offline,
                ordinary: (configuration, .init(session: session, operation: operation), material.withBytes(developmentCleanupHash)),
                preferredVersion: .v4, quiesce: {}, clearSDK: { throw CleanupFailure.unavailable })
            defer { renewed.invalidate() }
            accepted = true
            afterRenewal = try renewed.renewalControlSnapshot()
            if scenario == "ready" {
                recovery = "NOT_APPLICABLE_NO_ORIGINAL"
            } else {
                let registration = ["registrationUnknown", "enrolled"].contains(scenario)
                let request = try probeOriginalRequest(registration ? before.device : before.account,
                                                       field: registration ? "registration" : "preparation")
                guard let fields = try JSONSerialization.jsonObject(with: request) as? [String: Any],
                      let actionID = fields["action_id"] as? String else { throw CleanupFailure.unavailable }
                originalActionID = actionID; originalRequestHash = developmentCleanupHash(request)
                guard let currentDevice = renewed.device, let currentAccount = renewed.account else {
                    throw CleanupFailure.unavailable
                }
                if registration {
                    let result = try await currentDevice.perform(currentDevice.prepareRegistrationQuery())
                    if scenario == "registrationUnknown" {
                        guard case .notObserved = result else { throw CleanupFailure.unavailable }
                    } else {
                        guard case .enrolled = result else { throw CleanupFailure.unavailable }
                    }
                } else {
                    let result = try await currentAccount.read(currentAccount.prepareOriginalRead())
                    if scenario == "preparationUnknown" {
                        guard case .notObserved = result else { throw CleanupFailure.unavailable }
                    } else {
                        guard case .progress(let progress) = result,
                              progress.status == .awaitingConfirmation else { throw CleanupFailure.unavailable }
                    }
                }
                let afterRead = try renewed.renewalControlSnapshot()
                guard try probeOriginalRequest(registration ? afterRead.device : afterRead.account,
                    field: registration ? "registration" : "preparation") == request else { throw CleanupFailure.unavailable }
                recovery = "PASS"
            }
        } catch CleanupFailure.stale {
            guard !shouldAccept else { throw CleanupFailure.stale }
            afterRenewal = try original.renewalControlSnapshot()
        }
        guard accepted == shouldAccept else { throw CleanupFailure.unavailable }
        guard let after = afterRenewal else { throw CleanupFailure.unavailable }
        guard before.device == after.device, before.account == after.account,
              before.execution == after.execution, before.selection == after.selection,
              before.sdk == after.sdk, let actualManifest = after.manifest else { throw CleanupFailure.unavailable }
        let actual = try JSONDecoder().decode(DevelopmentNativeManifest.self, from: actualManifest)
        var expected = manifest
        if accepted { expected.renewedSDKHash = material.withBytes(developmentCleanupHash) }
        guard actualManifest == (try expected.encoded()), try actual.stateRef == manifest.stateRef else {
            throw CleanupFailure.unavailable
        }
        return .init(scenario: scenario, renewalAccepted: accepted, originalStateRefUnchanged: true,
                     originalControlsUnchanged: true, manifestChangeIsOnlyRenewedSDKHash: true,
                     recoveryStatus: recovery, recoveryOriginalActionID: originalActionID,
                     recoveryOriginalRequestSha256: originalRequestHash)
    }
}

struct DemoCleanupRootProbeResult: Codable {
    let scenario: String
    let state: String
    let ordinaryBlocked: Bool
    let tripAbsent: Bool
    let originalStateRefUnchanged: Bool
    let originalRequestsUnchanged: Bool
    let originalSelectionUnchanged: Bool
    let savedNewMaterial: Bool
    let recoveryStatus: String
    let recoveryOriginalActionID: String?
    let recoveryOriginalRequestSha256: String?
    let activeAccountOwnsCleanup: Bool
    let activeAccountOwnsTrip: Bool
    let independentOwnerCannotReadOriginal: Bool
}

@MainActor private extension DevelopmentAccountRoot {
    static func unwrapProbeManifest(_ value: Data?) throws -> Data {
        guard let value else { throw CleanupFailure.unavailable }; return value
    }
    static func probeRootRenewal(scenario: String) async throws -> DemoCleanupRootProbeResult {
        let shell = ShellState()
        let root = try DevelopmentAccountRoot(demo: shell)
        guard try root.persistence.load() == nil,
              try DevelopmentCleanupWorkflow.selection(environment: DevelopmentSessionConfiguration.environmentNamespace(DemoBetaConfiguration.endpoint)) == nil,
              let offline = root.offline else { throw CleanupFailure.unavailable }
        func material(owner: String, renewed: Bool) throws -> SessionMaterial {
            let expiry = Date().addingTimeInterval(renewed ? 604700 : 3600)
            let claims: [String: Any] = ["sub": owner, "iss": "https://local.g2c.invalid", "aud": "g2c-local",
                "exp": expiry.timeIntervalSince1970, "b691_scenario": scenario, "b691_renewed": renewed]
            let payload = try JSONSerialization.data(withJSONObject: claims).base64EncodedString()
                .replacingOccurrences(of: "+", with: "-").replacingOccurrences(of: "/", with: "_").replacingOccurrences(of: "=", with: "")
            let grant = DemoInviteGrant(version: DemoBetaConfiguration.inviteVersion,
                access_token: "b691fixture." + payload + ".synthetic", subject: owner,
                expires_at: ISO8601DateFormatter().string(from: expiry))
            let selection = try DemoCompositionProfile(language: .zh, travelID: String(repeating: "a", count: 32), travelVersion: 1)
            return try SessionMaterial(trustedSDKBytes: JSONEncoder().encode(DemoInviteSession(grant: grant, composition: selection)))
        }
        let subject = "m4-synthetic-demo-" + UUID().uuidString.replacingOccurrences(of: "-", with: "").lowercased().prefix(12)
        let old = try material(owner: subject, renewed: false)
        let oldConfiguration = try old.withBytes { try DevelopmentSessionConfiguration.demo(DemoInviteSession.decode($0)) }
        let scope = AccountCleanupScope(environment: oldConfiguration.environmentID, account: oldConfiguration.accountID, generation: UUID())
        let session = SessionLifecycle(persistence: root.persistence, restorePolicy: .userInitiatedOnly)
        let operation = try session.beginTrustedSDKSave(); try session.save(old, for: operation)
        let original = try DevelopmentCleanupWorkflow(scope: scope, endpoint: DemoBetaConfiguration.endpoint,
            sdkStore: root.persistence, offline: offline,
            ordinary: (oldConfiguration, .init(session: session, operation: operation), old.withBytes(developmentCleanupHash)),
            preferredVersion: .v4, quiesce: {}, clearSDK: { throw CleanupFailure.unavailable })
        try await original.probeSeedState(scenario == "foreignOwner" ? "preparedUnregister" : scenario)
        let before = try original.renewalControlSnapshot()
        original.invalidate()
        let renewedSubject = scenario == "foreignOwner" ? "m4-synthetic-demo-" + UUID().uuidString.replacingOccurrences(of: "-", with: "").lowercased().prefix(12) : subject
        let candidate = try material(owner: renewedSubject, renewed: true)
        defer {
            root.cleanupWorkflow?.invalidate(); root.trip?.invalidate(); original.invalidate()
        }
        root.accounts.signIn(exchanging: { candidate })
        let deadline = Date().addingTimeInterval(15)
        while root.accounts.state == .checking, Date() < deadline { try await Task.sleep(for: .milliseconds(10)) }
        let accepted: Bool
        if case .signedIn = root.accounts.state { accepted = true } else { accepted = false }
        let shouldAccept = !["confirmationDispatched", "verifiedRefusal"].contains(scenario)
        if accepted, scenario == "foreignOwner", let current = root.cleanupWorkflow {
            await current.enrollOnline()
            while current.probeEnrollmentInFlight, Date() < deadline { try await Task.sleep(for: .milliseconds(10)) }
        }
        let after = try original.renewalControlSnapshot()
        let beforeManifest = try JSONDecoder().decode(DevelopmentNativeManifest.self, from: try unwrapProbeManifest(before.manifest))
        let afterManifest = try JSONDecoder().decode(DevelopmentNativeManifest.self, from: try unwrapProbeManifest(after.manifest))
        let selectedAccount = scenario == "foreignOwner" ? try candidate.withBytes { try DevelopmentSessionConfiguration.demo(DemoInviteSession.decode($0)).accountID } : scope.account
        var expectedManifest = beforeManifest
        if accepted, scenario != "foreignOwner" { expectedManifest.renewedSDKHash = candidate.withBytes(developmentCleanupHash) }
        let expectedSelection = scenario == "foreignOwner" ? root.cleanupWorkflow?.probeScope : scope
        let ownsCleanup = !accepted || root.cleanupWorkflow?.probeOwner == selectedAccount
        let ownsTrip = !accepted || root.trip?.probeOwner == selectedAccount
        var independentReadDenied = true
        if scenario == "foreignOwner" {
            guard let current = root.cleanupWorkflow else { throw CleanupFailure.unavailable }
            independentReadDenied = try current.probeOriginalReadUnavailable()
        }
        let selectionUnchanged: Bool
        if let bytes = after.selection, case .original(let actualScope) = try CleanupControlSelection(bytes: bytes) {
            selectionUnchanged = actualScope == expectedSelection
        } else { selectionUnchanged = false }
        let blocked = shell.messageBindingBlocked
        guard accepted == shouldAccept, shouldAccept || (blocked && root.trip == nil),
              try beforeManifest.stateRef == afterManifest.stateRef, after.manifest == (try expectedManifest.encoded()),
              before.device == after.device, before.account == after.account, before.execution == after.execution,
              selectionUnchanged, ownsCleanup, ownsTrip, independentReadDenied,
              try root.persistence.load()?.withBytes({ $0 }) == candidate.withBytes({ $0 }) else {
            let failure = DemoCleanupRootProbeFailure(scenario: scenario, state: String(describing: root.accounts.state), blocked: blocked, tripAbsent: root.trip == nil)
            root.cleanupWorkflow?.invalidate(); root.trip?.invalidate(); original.invalidate()
            try root.cleanupWorkflow?.probeRemoveExactSyntheticControls(fixtureMaterial: candidate)
            try original.probeRemoveExactSyntheticControls(fixtureMaterial: candidate)
            throw failure
        }
        let recovery: (String, String?, String?)
        if accepted, scenario != "foreignOwner" {
            guard let current = root.cleanupWorkflow else { throw CleanupFailure.unavailable }
            recovery = try await current.probeRecoverOriginal(before: before, scenario: scenario)
        } else { recovery = ("UNRUN_DENIED_OR_INDEPENDENT_OWNER", nil, nil) }
        let result = DemoCleanupRootProbeResult(scenario: scenario, state: scenario == "foreignOwner" ? "independentOwnerSignedIn" : accepted ? "signedIn" : "blocked",
            ordinaryBlocked: blocked, tripAbsent: root.trip == nil, originalStateRefUnchanged: true,
            originalRequestsUnchanged: true, originalSelectionUnchanged: before.selection == after.selection, savedNewMaterial: true,
            recoveryStatus: recovery.0, recoveryOriginalActionID: recovery.1, recoveryOriginalRequestSha256: recovery.2, activeAccountOwnsCleanup: ownsCleanup, activeAccountOwnsTrip: ownsTrip, independentOwnerCannotReadOriginal: independentReadDenied)
        // Only fixture-owned exact records, after retiring every writer. No
        // production terminal-cleanup authority or remote erase is exercised.
        root.cleanupWorkflow?.invalidate(); root.trip?.invalidate(); original.invalidate()
        try root.cleanupWorkflow?.probeRemoveExactSyntheticControls(fixtureMaterial: candidate)
        try original.probeRemoveExactSyntheticControls(fixtureMaterial: candidate)
        return result
    }
}

private struct DemoCleanupRootProbeFailure: Error, CustomStringConvertible {
    let scenario: String; let state: String; let blocked: Bool; let tripAbsent: Bool
    var description: String { "root_" + scenario + ":" + state + ":blocked=" + String(blocked) + ":tripAbsent=" + String(tripAbsent) }
}

private extension DevelopmentCleanupWorkflow {
    var probeEnrollmentInFlight: Bool { enrolling }
    var probeOwner: UUID { lifetime.scope.account }
    var probeScope: AccountCleanupScope { lifetime.scope }
    func probeOriginalReadUnavailable() throws -> Bool {
        guard let account else { throw CleanupFailure.unavailable }
        do { _ = try account.prepareOriginalRead(); return false }
        catch CleanupFailure.unavailable { return true }
    }
    func probeRecoverOriginal(before: RenewalControlSnapshot, scenario: String) async throws -> (String, String?, String?) {
        let registration = scenario == "registrationUnknown"
        let raw = try Self.probeOriginalRequest(registration ? before.device : before.account,
                                               field: registration ? "registration" : "preparation")
        guard let fields = try JSONSerialization.jsonObject(with: raw) as? [String: Any],
              let actionID = fields["action_id"] as? String,
              let device, let account else { throw CleanupFailure.unavailable }
        if registration {
            guard case .notObserved = try await device.perform(device.prepareRegistrationQuery()) else { throw CleanupFailure.unavailable }
        } else {
            let result = try await account.read(account.prepareOriginalRead())
            if scenario == "preparationUnknown" {
                guard case .notObserved = result else { throw CleanupFailure.unavailable }
            } else {
                guard case .progress(let progress) = result, progress.status == .awaitingConfirmation else { throw CleanupFailure.unavailable }
            }
        }
        let after = try renewalControlSnapshot()
        guard try Self.probeOriginalRequest(registration ? after.device : after.account,
            field: registration ? "registration" : "preparation") == raw else { throw CleanupFailure.unavailable }
        return ("PASS", actionID, developmentCleanupHash(raw))
    }
    func probeRemoveExactSyntheticControls(fixtureMaterial: SessionMaterial) throws {
        guard !active,
              try fixtureMaterial.withBytes({ try DemoInviteSession.decode($0).grant.access_token.hasPrefix("b691fixture.") }) else { throw CleanupFailure.unavailable }
        for store in [manifestStore, deviceStore, accountStore, executionStore, indexStore, sdkStore] {
            if let value = try store.load() {
                guard try store.removeIfMatching(value) else { throw CleanupFailure.unavailable }
            }
        }
    }
}

extension DemoCleanupRenewalProbe {
    static func runRoot(scenario: String) async throws -> DemoCleanupRootProbeResult {
        try await DevelopmentAccountRoot.probeRootRenewal(scenario: scenario)
    }
}

private extension DevelopmentTripHost {
    var probeOwner: UUID { lifetime.trip.account }
}

#endif
