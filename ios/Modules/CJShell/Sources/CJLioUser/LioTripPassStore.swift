import Foundation
import Observation
import StoreKit

/// Snapshot of a StoreKit 2 product loaded from App Store / `.storekit` configuration.
public struct LioStoreKitProductInfo: Equatable, Sendable {
    public let productID: String
    public let displayName: String
    public let displayPrice: String
    public let descriptionText: String

    public init(productID: String, displayName: String, displayPrice: String, descriptionText: String) {
        self.productID = productID
        self.displayName = displayName
        self.displayPrice = displayPrice
        self.descriptionText = descriptionText
    }
}

/// Verified StoreKit 2 transaction record mapped cleanly into domain types (macOS + iOS testable).
public struct LioStoreKitTransactionRecord: Equatable, Sendable {
    public let transactionID: String
    public let productID: String
    public let purchaseDate: Date
    public let expirationDate: Date?
    public let revocationDate: Date?
    public let isVerified: Bool
    public let jwsRepresentation: String?

    public init(
        transactionID: String,
        productID: String,
        purchaseDate: Date,
        expirationDate: Date? = nil,
        revocationDate: Date? = nil,
        isVerified: Bool = true,
        jwsRepresentation: String? = nil
    ) {
        self.transactionID = transactionID
        self.productID = productID
        self.purchaseDate = purchaseDate
        self.expirationDate = expirationDate
        self.revocationDate = revocationDate
        self.isVerified = isVerified
        self.jwsRepresentation = jwsRepresentation
    }
}

public enum LioStoreKitPurchaseOutcome: Equatable, Sendable {
    case verified(LioStoreKitTransactionRecord)
    case unverified
    case userCancelled
    case pending
    case productUnavailable
}

/// Injectable StoreKit 2 transport protocol so production runs real StoreKit 2 while tests stay 100% deterministic.
/// Transactions are NEVER finished prematurely before entitlement activation & optional account sync succeed.
public protocol LioStoreKitClient: Sendable {
    func fetchProducts(ids: [String]) async throws -> [LioStoreKitProductInfo]
    func purchase(productID: String) async throws -> LioStoreKitPurchaseOutcome
    func currentEntitlements() async -> [LioStoreKitTransactionRecord]
    func unfinishedTransactions() async -> [LioStoreKitTransactionRecord]
    func observeTransactionUpdates() -> AsyncStream<LioStoreKitTransactionRecord>
    func finishTransaction(id: String) async
    func restorePurchases() async throws
}

public extension LioStoreKitClient {
    func unfinishedTransactions() async -> [LioStoreKitTransactionRecord] { [] }
}

/// Live Apple StoreKit 2 implementation (Product.products, product.purchase, Transaction.updates, AppStore.sync).
public actor LiveStoreKit2Client: LioStoreKitClient {
    private var cachedProducts: [String: Product] = [:]
    private var pendingTransactions: [String: Transaction] = [:]

    public init() {}

    public func fetchProducts(ids: [String]) async throws -> [LioStoreKitProductInfo] {
        let products = try await Product.products(for: ids)
        var infos: [LioStoreKitProductInfo] = []
        for product in products {
            cachedProducts[product.id] = product
            infos.append(
                LioStoreKitProductInfo(
                    productID: product.id,
                    displayName: product.displayName,
                    displayPrice: product.displayPrice,
                    descriptionText: product.description
                )
            )
        }
        return infos
    }

    public func purchase(productID: String) async throws -> LioStoreKitPurchaseOutcome {
        let product: Product
        if let existing = cachedProducts[productID] {
            product = existing
        } else {
            let fetched = try await Product.products(for: [productID])
            guard let first = fetched.first else { return .productUnavailable }
            cachedProducts[first.id] = first
            product = first
        }
        let result = try await product.purchase()
        switch result {
        case .success(let verification):
            switch verification {
            case .verified(let transaction):
                let record = Self.mapTransaction(
                    transaction,
                    isVerified: true,
                    jwsRepresentation: verification.jwsRepresentation
                )
                pendingTransactions[record.transactionID] = transaction
                return .verified(record)
            case .unverified:
                return .unverified
            }
        case .userCancelled:
            return .userCancelled
        case .pending:
            return .pending
        @unknown default:
            return .productUnavailable
        }
    }

    public func currentEntitlements() async -> [LioStoreKitTransactionRecord] {
        var records: [LioStoreKitTransactionRecord] = []
        for await verification in Transaction.currentEntitlements {
            switch verification {
            case .verified(let transaction):
                records.append(
                    Self.mapTransaction(
                        transaction,
                        isVerified: true,
                        jwsRepresentation: verification.jwsRepresentation
                    )
                )
            case .unverified:
                continue
            }
        }
        return records
    }

    public func unfinishedTransactions() async -> [LioStoreKitTransactionRecord] {
        var records: [LioStoreKitTransactionRecord] = []
        for await verification in Transaction.unfinished {
            switch verification {
            case .verified(let transaction):
                let record = Self.mapTransaction(
                    transaction,
                    isVerified: true,
                    jwsRepresentation: verification.jwsRepresentation
                )
                pendingTransactions[record.transactionID] = transaction
                records.append(record)
            case .unverified:
                continue
            }
        }
        return records
    }

    public nonisolated func observeTransactionUpdates() -> AsyncStream<LioStoreKitTransactionRecord> {
        AsyncStream { continuation in
            let task = Task {
                for await verification in Transaction.updates {
                    switch verification {
                    case .verified(let transaction):
                        let record = Self.mapTransaction(
                            transaction,
                            isVerified: true,
                            jwsRepresentation: verification.jwsRepresentation
                        )
                        await self.holdPendingTransaction(transaction, id: record.transactionID)
                        continuation.yield(record)
                    case .unverified:
                        continue
                    }
                }
                continuation.finish()
            }
            continuation.onTermination = { _ in
                task.cancel()
            }
        }
    }

    private func holdPendingTransaction(_ transaction: Transaction, id: String) {
        pendingTransactions[id] = transaction
    }

    public func finishTransaction(id: String) async {
        guard let tx = pendingTransactions.removeValue(forKey: id) else { return }
        await tx.finish()
    }

    public func restorePurchases() async throws {
        try await AppStore.sync()
    }

    private static func mapTransaction(
        _ transaction: Transaction,
        isVerified: Bool,
        jwsRepresentation: String?
    ) -> LioStoreKitTransactionRecord {
        LioStoreKitTransactionRecord(
            transactionID: String(transaction.id),
            productID: transaction.productID,
            purchaseDate: transaction.purchaseDate,
            expirationDate: transaction.expirationDate,
            revocationDate: transaction.revocationDate,
            isVerified: isVerified,
            jwsRepresentation: jwsRepresentation
        )
    }
}

/// Active entitlement resolved from verified StoreKit 2 transactions (and optional cross-platform account sync).
public struct LioTripPassEntitlementState: Equatable, Sendable {
    public let plan: LioSubscriptionPlans.Plan
    public let transactionID: String
    public let activatedAt: Date
    public let expiresAt: Date
    public let syncedWithAccount: Bool

    public func isActive(at now: Date) -> Bool {
        now < expiresAt
    }

    public func formattedExpiryDate(language: LioLanguage) -> String {
        LioCachedFormatters.formatMediumDate(expiresAt, localeIdentifier: language.bcp47)
    }
}

public enum LioTripPassCatalogAvailability: Equatable, Sendable {
    case idle
    case loading
    case liveStoreKit
    case offlineOrSandboxFallback
}

public enum LioTripPassNotice: Equatable, Sendable {
    case activated(planID: String, synced: Bool)
    case syncPending(planID: String)
    case voicePackCredited(packID: String, minutes: Int, synced: Bool)
    case voicePackSyncPending(packID: String, minutes: Int)
    case signInRequiredForVoicePack
    case alreadyCovered(activePlanID: String)
    case restored
    case nothingToRestore
    case pendingApproval
    case validationFailed
    case offlineOrSandboxUnavailable
    case purchaseFailed
    case cancelled
}

/// Injectable HTTP transport for StoreKit 2 JWS backend verification & Postgres ledger sync.
public protocol LioTripPassEntitlementSyncTransport: Sendable {
    func send(_ request: URLRequest) async throws -> (Data, HTTPURLResponse)
}

public struct URLSessionTripPassEntitlementSyncTransport: LioTripPassEntitlementSyncTransport {
    private let session: URLSession

    public init(session: URLSession = .shared) {
        self.session = session
    }

    public func send(_ request: URLRequest) async throws -> (Data, HTTPURLResponse) {
        let (data, response) = try await session.data(for: request)
        guard let http = response as? HTTPURLResponse else {
            throw URLError(.badServerResponse)
        }
        return (data, http)
    }
}

/// App-wide StoreKit 2 Trip Pass store managing product fetch, purchase, persistent Transaction.updates
/// observation, safe post-sync finish(), full-rebuild entitlement refresh, and offline/sandbox fallback.
@MainActor
@Observable
public final class LioTripPassStore {
    public typealias EntitlementSyncHandler = @Sendable (LioStoreKitTransactionRecord) async -> Bool

    /// Shared app-level singleton so Transaction.updates stays active across navigation transitions.
    public static let shared = LioTripPassStore()

    public private(set) var productsByID: [String: LioStoreKitProductInfo] = [:]
    public private(set) var catalogAvailability: LioTripPassCatalogAvailability = .idle
    public private(set) var activeEntitlement: LioTripPassEntitlementState?
    public private(set) var purchasingProductID: String?
    public private(set) var isRestoring: Bool = false
    public private(set) var notice: LioTripPassNotice?
    /// Cumulative verified voice-pack seconds credited in this session (deduped by Apple `transactionID`).
    public private(set) var creditedVoiceSecondsFromPacks: Int = 0
    public private(set) var creditedVoicePackTransactionIDs: Set<String> = []
    public var onVoicePackCredited: (@MainActor (LioSubscriptionPlans.VoicePack, String) -> Void)?
    private var voicePackCreditedObservers: [UUID: @MainActor (LioSubscriptionPlans.VoicePack, String) -> Void] = [:]

    private let client: LioStoreKitClient
    private let clock: @Sendable () -> Date
    private var entitlementSyncHandler: EntitlementSyncHandler?
    @ObservationIgnored nonisolated(unsafe) private var updatesTask: Task<Void, Never>?
    private var knownTransactions: [String: LioStoreKitTransactionRecord] = [:]
    private var pendingConsumableTransactions: [String: LioStoreKitTransactionRecord] = [:]
    private var syncedTransactionIDs: Set<String> = []
    private var syncedVoicePackTransactionIDs: Set<String> = []
    private var inFlightTransactionIDs: Set<String> = []
    private var isLoadingCatalog: Bool = false

    /// True only when an authenticated backend JWS sync handler is active (required fail-closed for consumables).
    public var isAccountSyncConfigured: Bool {
        entitlementSyncHandler != nil
    }

    public var pendingConsumableTransactionCount: Int {
        pendingConsumableTransactions.count
    }

    @discardableResult
    public func addVoicePackCreditedObserver(
        _ observer: @escaping @MainActor (LioSubscriptionPlans.VoicePack, String) -> Void
    ) -> UUID {
        let token = UUID()
        voicePackCreditedObservers[token] = observer
        return token
    }

    public func removeVoicePackCreditedObserver(_ token: UUID) {
        voicePackCreditedObservers.removeValue(forKey: token)
    }

    public init(
        client: LioStoreKitClient = LiveStoreKit2Client(),
        clock: @escaping @Sendable () -> Date = { Date() },
        entitlementSyncHandler: EntitlementSyncHandler? = nil
    ) {
        self.client = client
        self.clock = clock
        self.entitlementSyncHandler = entitlementSyncHandler
    }

    /// Injects or updates the account sync closure on the shared singleton (e.g. on sign-in / sign-out).
    /// When a non-nil handler is attached, automatically replays any unfinished consumable Voice Pack
    /// transactions from both the in-memory pending queue and `Transaction.unfinished`.
    public func configure(entitlementSyncHandler: EntitlementSyncHandler?) {
        self.entitlementSyncHandler = entitlementSyncHandler
        if entitlementSyncHandler == nil {
            syncedTransactionIDs.removeAll()
            syncedVoicePackTransactionIDs.removeAll()
            creditedVoiceSecondsFromPacks = 0
            creditedVoicePackTransactionIDs.removeAll()
        } else {
            Task { @MainActor [weak self] in
                await self?.replayPendingConsumableTransactions()
            }
        }
    }

    /// Replays unfinished consumable Voice Pack transactions (from cold-start `Transaction.unfinished` or
    /// previously offline/signed-out purchases) through backend JWS verification before calling `finish()`.
    public func replayPendingConsumableTransactions() async {
        guard entitlementSyncHandler != nil else { return }
        let unfinished = await client.unfinishedTransactions()
        for record in unfinished where record.isVerified {
            if LioSubscriptionPlans.voicePack(forAppleProductID: record.productID) != nil {
                pendingConsumableTransactions[record.transactionID] = record
            }
        }
        let queued = Array(pendingConsumableTransactions.values)
        for record in queued {
            guard let pack = LioSubscriptionPlans.voicePack(forAppleProductID: record.productID) else { continue }
            _ = await ingestConsumableVoicePack(record, pack: pack, shouldFinishAfterDelivery: true)
        }
    }

    /// Builds a fail-closed backend StoreKit 2 JWS verification & Postgres sync handler (RT-10):
    /// - Trip Passes -> `POST /v1/commerce/trip-pass/apple-iap/sync`
    /// - Consumable Voice Packs (`g2c.voice.pack.*`) -> `POST /v1/voice/wallet/apple-iap/sync`
    /// Sends strictly the single-contract `{"signed_transaction_info": jws}` payload (no extra keys) and
    /// decodes an explicit backend delivery confirmation (`acknowledged: true`, `delivered: true`, and
    /// `wallet`/`entitlement` object) BEFORE returning `true` to trigger `Transaction.finish()`.
    /// Returns `false` (leaving StoreKit transaction unfinished for safe retry) on missing JWS, missing auth,
    /// non-2xx, empty/malformed body, or missing delivery confirmation.
    public static func makeBackendEntitlementSyncHandler(
        endpoint: URL,
        bearer: @escaping @Sendable () async -> String?,
        transport: any LioTripPassEntitlementSyncTransport = URLSessionTripPassEntitlementSyncTransport()
    ) -> EntitlementSyncHandler {
        { record in
            guard record.isVerified,
                  let jws = record.jwsRepresentation?.trimmingCharacters(in: .whitespacesAndNewlines),
                  !jws.isEmpty else {
                return false
            }
            guard let scheme = endpoint.scheme?.lowercased(),
                  scheme == "https" || (scheme == "http" && endpoint.host == "127.0.0.1") else {
                return false
            }
            guard let token = await bearer()?.trimmingCharacters(in: .whitespacesAndNewlines),
                  !token.isEmpty else {
                return false
            }
            let isVoicePack = LioSubscriptionPlans.voicePack(forAppleProductID: record.productID) != nil
            let path = isVoicePack
                ? "v1/voice/wallet/apple-iap/sync"
                : "v1/commerce/trip-pass/apple-iap/sync"
            let url = endpoint.appendingPathComponent(path)
            var request = URLRequest(url: url)
            request.httpMethod = "POST"
            request.timeoutInterval = 10.0
            request.setValue("application/json", forHTTPHeaderField: "Content-Type")
            request.setValue("no-store", forHTTPHeaderField: "Cache-Control")
            request.setValue("Bearer \(token)", forHTTPHeaderField: "Authorization")

            // Single-contract request body matching backend strict `extra="forbid"` Pydantic schema.
            let payload: [String: String] = [
                "signed_transaction_info": jws,
            ]
            guard let body = try? JSONSerialization.data(withJSONObject: payload) else {
                return false
            }
            request.httpBody = body

            do {
                let (data, response) = try await transport.send(request)
                guard (200...299).contains(response.statusCode), !data.isEmpty else {
                    return false
                }
                guard let json = try? JSONSerialization.jsonObject(with: data) as? [String: Any] else {
                    return false
                }
                guard (json["acknowledged"] as? Bool) == true else {
                    return false
                }
                if let echoedTxID = json["transaction_id"] as? String,
                   !echoedTxID.isEmpty,
                   echoedTxID != record.transactionID {
                    return false
                }
                let isLocallyRevoked = record.revocationDate != nil
                let isDelivered = (json["delivered"] as? Bool) == true
                let isBackendRevoked = (json["revoked"] as? Bool) == true
                let isTombstoned = (json["tombstoned"] as? Bool) == true
                if isVoicePack {
                    guard json["wallet"] is [String: Any] else {
                        return false
                    }
                    if !isLocallyRevoked {
                        return isDelivered && !isBackendRevoked && !isTombstoned
                    }
                    return true
                } else {
                    guard json["entitlement"] is [String: Any] else {
                        return false
                    }
                    if !isLocallyRevoked {
                        return isDelivered && !isBackendRevoked && !isTombstoned
                    }
                    return true
                }
            } catch {
                return false
            }
        }
    }

    deinit {
        updatesTask?.cancel()
    }

    public func displayPrice(for plan: LioSubscriptionPlans.Plan) -> String {
        productsByID[plan.appleProductID]?.displayPrice ?? plan.priceText
    }

    public func displayPrice(for pack: LioSubscriptionPlans.VoicePack) -> String {
        productsByID[pack.appleProductID]?.displayPrice ?? pack.priceText
    }

    public var canPurchaseFromStoreKit: Bool {
        catalogAvailability == .liveStoreKit && !productsByID.isEmpty
    }

    /// Loads live StoreKit 2 products (6 Trip Passes + 2 Consumable Voice Packs) and refreshes active entitlements.
    public func loadCatalogAndEntitlements() async {
        guard !isLoadingCatalog else { return }
        isLoadingCatalog = true
        defer { isLoadingCatalog = false }
        catalogAvailability = .loading
        do {
            let fetched = try await client.fetchProducts(ids: LioSubscriptionPlans.allStoreKitProductIDs)
            var map: [String: LioStoreKitProductInfo] = [:]
            for info in fetched {
                map[info.productID] = info
            }
            productsByID = map
            catalogAvailability = map.isEmpty ? .offlineOrSandboxFallback : .liveStoreKit
        } catch {
            productsByID = [:]
            catalogAvailability = .offlineOrSandboxFallback
        }
        await refreshEntitlements()
        await replayPendingConsumableTransactions()
    }

    /// Starts observing `Transaction.updates` for renewals, Ask-to-Buy approvals, and revocations without retain cycles.
    /// Also scans `Transaction.unfinished` at launch so interrupted consumables are queued safely until synced.
    public func startObservingTransactions() {
        guard updatesTask == nil else { return }
        let stream = client.observeTransactionUpdates()
        updatesTask = Task { [weak self] in
            if let self {
                let unfinished = await self.client.unfinishedTransactions()
                for record in unfinished where record.isVerified {
                    await self.ingestTransaction(record, shouldFinishAfterDelivery: true)
                }
            }
            for await record in stream {
                guard let self else { return }
                await self.ingestTransaction(record, shouldFinishAfterDelivery: true)
            }
        }
    }

    public func stopObservingTransactions() {
        updatesTask?.cancel()
        updatesTask = nil
    }

    public func purchase(_ plan: LioSubscriptionPlans.Plan) async {
        guard purchasingProductID == nil else { return }
        if let active = activeEntitlement, active.isActive(at: clock()) {
            if active.plan.id == plan.id {
                return
            }
            if plan.tierRank <= active.plan.tierRank {
                notice = .alreadyCovered(activePlanID: active.plan.id)
                return
            }
        }
        guard catalogAvailability == .liveStoreKit else {
            notice = .offlineOrSandboxUnavailable
            return
        }
        purchasingProductID = plan.appleProductID
        notice = nil
        defer { purchasingProductID = nil }

        do {
            let outcome = try await client.purchase(productID: plan.appleProductID)
            switch outcome {
            case .verified(let record):
                let delivered = await ingestTransaction(record, shouldFinishAfterDelivery: true)
                if activeEntitlement?.plan.id == plan.id {
                    if entitlementSyncHandler != nil && !delivered {
                        notice = .syncPending(planID: plan.id)
                    } else {
                        notice = .activated(planID: plan.id, synced: activeEntitlement?.syncedWithAccount == true)
                    }
                }
            case .unverified:
                notice = .validationFailed
            case .userCancelled:
                notice = .cancelled
            case .pending:
                notice = .pendingApproval
            case .productUnavailable:
                catalogAvailability = .offlineOrSandboxFallback
                notice = .offlineOrSandboxUnavailable
            }
        } catch {
            notice = .purchaseFailed
        }
    }

    /// Purchases a StoreKit 2 consumable Call Lio Voice Pack (`g2c.voice.pack.30m` or `g2c.voice.pack.120m`).
    /// Strictly fail-closed (P0-1):
    /// - Blocks initiating purchase when signed out (`entitlementSyncHandler == nil`) so users are never charged without an account.
    /// - NEVER calls `finishTransaction` until backend JWS verification & Postgres ledger credit succeeds.
    public func purchaseVoicePack(_ pack: LioSubscriptionPlans.VoicePack) async {
        guard purchasingProductID == nil else { return }
        guard isAccountSyncConfigured else {
            notice = .signInRequiredForVoicePack
            return
        }
        guard catalogAvailability == .liveStoreKit else {
            notice = .offlineOrSandboxUnavailable
            return
        }
        purchasingProductID = pack.appleProductID
        notice = nil
        defer { purchasingProductID = nil }

        do {
            let outcome = try await client.purchase(productID: pack.appleProductID)
            switch outcome {
            case .verified(let record):
                let delivered = await ingestConsumableVoicePack(record, pack: pack, shouldFinishAfterDelivery: true)
                if !delivered {
                    notice = .voicePackSyncPending(packID: pack.id, minutes: pack.minutes)
                } else {
                    notice = .voicePackCredited(
                        packID: pack.id,
                        minutes: pack.minutes,
                        synced: true
                    )
                }
            case .unverified:
                notice = .validationFailed
            case .userCancelled:
                notice = .cancelled
            case .pending:
                notice = .pendingApproval
            case .productUnavailable:
                catalogAvailability = .offlineOrSandboxFallback
                notice = .offlineOrSandboxUnavailable
            }
        } catch {
            notice = .purchaseFailed
        }
    }

    public func restorePurchases() async {
        guard !isRestoring else { return }
        isRestoring = true
        notice = nil
        defer { isRestoring = false }

        do {
            try await client.restorePurchases()
            await refreshEntitlements()
            await replayPendingConsumableTransactions()
            notice = activeEntitlement != nil ? .restored : .nothingToRestore
        } catch {
            notice = .offlineOrSandboxUnavailable
        }
    }

    /// Rebuilds the known entitlement set strictly from `Transaction.currentEntitlements` so refunded
    /// or revoked transactions disappear immediately without leaving stale entries behind.
    public func refreshEntitlements() async {
        let records = await client.currentEntitlements()
        var rebuilt: [String: LioStoreKitTransactionRecord] = [:]
        for record in records where record.isVerified {
            rebuilt[record.transactionID] = record
        }
        knownTransactions = rebuilt
        syncedTransactionIDs = syncedTransactionIDs.intersection(Set(rebuilt.keys))
        await recomputeActiveEntitlement()
    }

    @discardableResult
    private func ingestConsumableVoicePack(
        _ record: LioStoreKitTransactionRecord,
        pack: LioSubscriptionPlans.VoicePack,
        shouldFinishAfterDelivery: Bool
    ) async -> Bool {
        guard record.isVerified else { return false }
        if inFlightTransactionIDs.contains(record.transactionID) {
            return syncedVoicePackTransactionIDs.contains(record.transactionID)
        }
        inFlightTransactionIDs.insert(record.transactionID)
        defer { inFlightTransactionIDs.remove(record.transactionID) }

        // P0-1 Strict Fail-Closed: NEVER finish a consumable transaction before account sync handler is mounted!
        // Retain in pendingConsumableTransactions so configure(entitlementSyncHandler:) immediately replays it.
        guard let handler = entitlementSyncHandler else {
            if record.revocationDate == nil {
                pendingConsumableTransactions[record.transactionID] = record
            }
            return false
        }

        let syncSucceeded = await handler(record)
        guard syncSucceeded else {
            syncedVoicePackTransactionIDs.remove(record.transactionID)
            if record.revocationDate == nil {
                pendingConsumableTransactions[record.transactionID] = record
            }
            return false
        }

        pendingConsumableTransactions.removeValue(forKey: record.transactionID)
        if record.revocationDate == nil {
            syncedVoicePackTransactionIDs.insert(record.transactionID)
            if !creditedVoicePackTransactionIDs.contains(record.transactionID) {
                creditedVoicePackTransactionIDs.insert(record.transactionID)
                creditedVoiceSecondsFromPacks += pack.seconds
                onVoicePackCredited?(pack, record.transactionID)
                for observer in voicePackCreditedObservers.values {
                    observer(pack, record.transactionID)
                }
            }
        } else {
            syncedVoicePackTransactionIDs.remove(record.transactionID)
        }

        // Only finish the consumable transaction AFTER backend verification & Postgres ledger credit succeed!
        if shouldFinishAfterDelivery {
            await client.finishTransaction(id: record.transactionID)
        }
        return true
    }

    @discardableResult
    private func ingestTransaction(
        _ record: LioStoreKitTransactionRecord,
        shouldFinishAfterDelivery: Bool
    ) async -> Bool {
        guard record.isVerified else { return false }
        if let voicePack = LioSubscriptionPlans.voicePack(forAppleProductID: record.productID) {
            return await ingestConsumableVoicePack(
                record,
                pack: voicePack,
                shouldFinishAfterDelivery: shouldFinishAfterDelivery
            )
        }
        if inFlightTransactionIDs.contains(record.transactionID) {
            return syncedTransactionIDs.contains(record.transactionID)
        }
        inFlightTransactionIDs.insert(record.transactionID)
        defer { inFlightTransactionIDs.remove(record.transactionID) }

        if record.revocationDate != nil {
            knownTransactions.removeValue(forKey: record.transactionID)
            syncedTransactionIDs.remove(record.transactionID)
        } else {
            knownTransactions[record.transactionID] = record
        }

        var syncSucceeded = true
        if let handler = entitlementSyncHandler {
            syncSucceeded = await handler(record)
            if syncSucceeded && record.revocationDate == nil {
                syncedTransactionIDs.insert(record.transactionID)
            } else {
                syncedTransactionIDs.remove(record.transactionID)
            }
        }
        await recomputeActiveEntitlement()

        // Only finish the StoreKit transaction AFTER local activation and account sync succeed!
        if shouldFinishAfterDelivery && syncSucceeded {
            await client.finishTransaction(id: record.transactionID)
        }
        return syncSucceeded
    }

    private func recomputeActiveEntitlement() async {
        let now = clock()
        var best: (plan: LioSubscriptionPlans.Plan, record: LioStoreKitTransactionRecord, expiresAt: Date)?

        for record in knownTransactions.values {
            guard record.isVerified, record.revocationDate == nil else { continue }
            guard let plan = LioSubscriptionPlans.plan(forAppleProductID: record.productID) else { continue }
            let computedExpiry = record.expirationDate
                ?? Calendar(identifier: .gregorian).date(byAdding: .day, value: plan.durationDays, to: record.purchaseDate)
                ?? record.purchaseDate.addingTimeInterval(TimeInterval(plan.durationDays * 86_400))
            guard now < computedExpiry else { continue }
            if let current = best {
                if plan.tierRank > current.plan.tierRank
                    || (plan.tierRank == current.plan.tierRank && computedExpiry > current.expiresAt) {
                    best = (plan, record, computedExpiry)
                }
            } else {
                best = (plan, record, computedExpiry)
            }
        }

        guard let winner = best else {
            activeEntitlement = nil
            return
        }

        var synced = syncedTransactionIDs.contains(winner.record.transactionID)
        if !synced, let handler = entitlementSyncHandler, !inFlightTransactionIDs.contains(winner.record.transactionID) {
            if await handler(winner.record) {
                syncedTransactionIDs.insert(winner.record.transactionID)
                synced = true
            }
        }
        activeEntitlement = LioTripPassEntitlementState(
            plan: winner.plan,
            transactionID: winner.record.transactionID,
            activatedAt: winner.record.purchaseDate,
            expiresAt: winner.expiresAt,
            syncedWithAccount: synced
        )
    }

    public func noticeMessage(_ language: LioLanguage) -> String? {
        guard let notice else { return nil }
        switch notice {
        case .activated(let planID, let synced):
            let name = LioSubscriptionPlans.plan(forSKU: planID)?.localizedName(language) ?? "Trip Pass"
            if synced {
                return LioSubscriptionPlans.localize(
                    language,
                    en: "\(name) is active and synced. Member eSIM ($5 off) and airport pickup ($8 off) perks are ready in Travel Wallet.",
                    zh: "\(name)已生效并同步账号。会员专享 eSIM 立减 $5 与接机立减 $8 抵扣券已在旅行卡包中就绪。",
                    ja: "\(name)が有効化・同期されました。会員限定eSIM $5割引・空港送迎 $8割引クーポンがトラベルウォレットで利用できます。",
                    ko: "\(name)이(가) 활성화 및 동기화되었습니다. 회원 전용 eSIM $5 할인 및 공항 픽업 $8 할인 쿠폰이 트래블 월렛에 준비되었습니다.",
                    fr: "\(name) est actif et synchronisé. Vos avantages eSIM (-5 $) et transfert aéroport (-8 $) sont prêts dans le portefeuille.",
                    es: "\(name) está activo y sincronizado. Tus cupones de eSIM ($5) y traslado ($8) ya están listos en la cartera.",
                    ru: "Пропуск «\(name)» активирован и синхронизирован. Купоны на eSIM ($5) и трансфер ($8) доступны в кошельке.",
                    de: "\(name) ist aktiv und synchronisiert. Deine eSIM- (5 $) und Flughafentransfer-Gutscheine (8 $) sind im Reise-Wallet bereit."
                )
            }
            return LioSubscriptionPlans.localize(
                language,
                en: "\(name) is active on this Apple ID. Sign in to sync member eSIM and airport pickup coupons.",
                zh: "\(name)已在当前 Apple ID 生效。登录账号后将自动同步会员 eSIM 与接机抵扣券。",
                ja: "\(name)がこのApple IDで有効になりました。サインインすると会員クーポンが同期されます。",
                ko: "\(name)이(가) 이 Apple ID에서 활성화되었습니다. 로그인하면 회원 쿠폰이 동기화됩니다.",
                fr: "\(name) est actif sur cet identifiant Apple. Connectez-vous pour synchroniser vos coupons membres.",
                es: "\(name) está activo en este Apple ID. Inicia sesión para sincronizar tus cupones.",
                ru: "Пропуск «\(name)» активен для этого Apple ID. Войдите в аккаунт для синхронизации купонов.",
                de: "\(name) ist für diese Apple-ID aktiv. Melde dich an, um deine eSIM- und Transfergutscheine zu synchronisieren."
            )
        case .syncPending(let planID):
            let name = LioSubscriptionPlans.plan(forSKU: planID)?.localizedName(language) ?? "Trip Pass"
            return LioSubscriptionPlans.localize(
                language,
                en: "\(name) is active on this device; account sync will retry automatically when online.",
                zh: "\(name)已在本机生效；账号同步将在联网后自动重试。",
                ja: "\(name)はこの端末で有効です。オンライン時にアカウント同期を自動再試行します。",
                ko: "\(name)이(가) 이 기기에서 활성화되었습니다. 온라인 연결 시 계정 동기화가 자동으로 재시도됩니다.",
                fr: "\(name) est actif sur cet appareil ; la synchronisation du compte reprendra dès le retour en ligne.",
                es: "\(name) está activo en este dispositivo; la sincronización se reintentará al recuperar conexión.",
                ru: "Пропуск «\(name)» активен на устройстве; синхронизация аккаунта повторится при подключении к сети.",
                de: "\(name) ist auf diesem Gerät aktiv; die Kontosynchronisierung wird online automatisch wiederholt."
            )
        case .voicePackCredited(let packID, let minutes, let synced):
            let name = LioSubscriptionPlans.voicePack(forID: packID)?.localizedName(language) ?? "Voice Pack"
            if synced {
                return LioSubscriptionPlans.localize(
                    language,
                    en: "\(name) credited (+\(minutes) min) and synced to your Call Lio wallet.",
                    zh: "\(name)已入账（+\(minutes) 分钟）并同步至 Call Lio 语音钱包。",
                    ja: "\(name)（+\(minutes)分）が Call Lio ウォレットに反映・同期されました。",
                    ko: "\(name)(+\(minutes)분)이 Call Lio 음성 지갑에 충전 및 동기화되었습니다.",
                    fr: "\(name) crédité (+\(minutes) min) et synchronisé sur votre portefeuille Call Lio.",
                    es: "\(name) acreditado (+\(minutes) min) y sincronizado con tu saldo de Call Lio.",
                    ru: "Пакет «\(name)» зачислен (+\(minutes) мин) и синхронизирован с кошельком Call Lio.",
                    de: "\(name) gutgeschrieben (+\(minutes) Min.) und mit deinem Call-Lio-Guthaben synchronisiert."
                )
            }
            return LioSubscriptionPlans.localize(
                language,
                en: "\(name) credited (+\(minutes) min) on this Apple ID. Sign in to sync across devices.",
                zh: "\(name)已在本机 Apple ID 入账（+\(minutes) 分钟），登录账号后自动跨端同步。",
                ja: "\(name)（+\(minutes)分）がこの Apple ID に反映されました。サインインすると同期されます。",
                ko: "\(name)(+\(minutes)분)이 이 Apple ID에 충전되었습니다. 로그인하면 기기 간 동기화됩니다.",
                fr: "\(name) crédité (+\(minutes) min) sur cet identifiant Apple. Connectez-vous pour synchroniser.",
                es: "\(name) acreditado (+\(minutes) min) en este Apple ID. Inicia sesión para sincronizar.",
                ru: "Пакет «\(name)» зачислен (+\(minutes) мин) для этого Apple ID. Войдите для синхронизации.",
                de: "\(name) (+\(minutes) Min.) für diese Apple-ID gutgeschrieben. Melde dich zur Synchronisierung an."
            )
        case .voicePackSyncPending(let packID, let minutes):
            let name = LioSubscriptionPlans.voicePack(forID: packID)?.localizedName(language) ?? "Voice Pack"
            return LioSubscriptionPlans.localize(
                language,
                en: "\(name) (+\(minutes) min) purchase confirmed; syncing to your Call Lio balance will retry automatically when online.",
                zh: "\(name)（+\(minutes) 分钟）购买已确认，联网后将自动完成服务端验签入账（绝不丢单）。",
                ja: "\(name)（+\(minutes)分）の購入を確認しました。オンライン時にサーバー反映を自動再試行します。",
                ko: "\(name)(+\(minutes)분) 결제가 확인되었습니다. 온라인 연결 시 서버 반영이 자동으로 재시도됩니다.",
                fr: "Achat \(name) (+\(minutes) min) confirmé ; la synchronisation avec votre solde reprendra automatiquement en ligne.",
                es: "Compra de \(name) (+\(minutes) min) confirmada; la sincronización con tu saldo se reintentará al recuperar conexión.",
                ru: "Покупка «\(name)» (+\(minutes) мин) подтверждена; зачисление на сервер повторится автоматически онлайн.",
                de: "Kauf von \(name) (+\(minutes) Min.) bestätigt; die Gutschrift auf dem Server wird online automatisch wiederholt."
            )
        case .signInRequiredForVoicePack:
            return LioCallLioCopy.signInRequiredToPurchaseVoicePack.text(language)
        case .alreadyCovered(let activePlanID):
            let name = LioSubscriptionPlans.plan(forSKU: activePlanID)?.localizedName(language) ?? "Trip Pass"
            return LioSubscriptionPlans.localize(
                language,
                en: "Your active \(name) already covers this tier, so no duplicate purchase is needed.",
                zh: "你当前的\(name)已覆盖更高档位权益，无需重复购买。",
                ja: "現在有効な\(name)にこのプランの内容が含まれているため、重複購入は不要です。",
                ko: "현재 활성화된 \(name)에 이 등급 혜택이 포함되어 있어 중복 구매가 필요하지 않습니다.",
                fr: "Votre \(name) actif couvre déjà ce niveau ; aucun nouvel achat n’est requis.",
                es: "Tu \(name) activo ya cubre este nivel; no hace falta comprar otro pase.",
                ru: "Ваш активный «\(name)» уже включает этот уровень — повторная покупка не требуется.",
                de: "Dein aktiver \(name) deckt diese Stufe bereits ab; ein weiterer Kauf ist nicht nötig."
            )
        case .restored:
            return LioSubscriptionPlans.localize(
                language,
                en: "Your active Trip Pass has been restored.",
                zh: "已恢复你的有效 Trip Pass 权益。",
                ja: "有効なTrip Passを復元しました。",
                ko: "유효한 Trip Pass가 복원되었습니다.",
                fr: "Votre Trip Pass actif a été restauré.",
                es: "Tu Trip Pass activo ha sido restaurado.",
                ru: "Ваш активный Trip Pass восстановлен.",
                de: "Dein aktiver Trip Pass wurde wiederhergestellt."
            )
        case .nothingToRestore:
            return LioSubscriptionPlans.localize(
                language,
                en: "No active App Store Trip Pass was found for this Apple ID.",
                zh: "当前 Apple ID 下未发现有效的 App Store 通行证。",
                ja: "このApple IDには有効なApp StoreのTrip Passが見つかりませんでした。",
                ko: "이 Apple ID에서 활성화된 App Store Trip Pass를 찾을 수 없습니다.",
                fr: "Aucun Trip Pass App Store actif trouvé pour cet identifiant Apple.",
                es: "No se encontró ningún Trip Pass activo de App Store para este Apple ID.",
                ru: "Активный Trip Pass в App Store для этого Apple ID не найден.",
                de: "Für diese Apple-ID wurde kein aktiver App-Store-Trip-Pass gefunden."
            )
        case .pendingApproval:
            return LioSubscriptionPlans.localize(
                language,
                en: "Purchase is awaiting approval from your Apple ID.",
                zh: "购买正在等待 Apple ID 授权确认。",
                ja: "購入はApple IDの承認待ちです。",
                ko: "Apple ID 승인을 기다리고 있습니다.",
                fr: "L’achat attend l’approbation de votre identifiant Apple.",
                es: "La compra espera la aprobación de tu Apple ID.",
                ru: "Покупка ожидает одобрения вашего Apple ID.",
                de: "Der Kauf wartet auf die Freigabe durch deine Apple-ID."
            )
        case .validationFailed:
            return LioSubscriptionPlans.localize(
                language,
                en: "App Store confirmation did not pass validation. No pass was activated.",
                zh: "App Store 交易校验未通过，未激活通行证。",
                ja: "App Storeの検証に失敗したためパスは有効化されませんでした。",
                ko: "App Store 확인에 실패하여 패스가 활성화되지 않았습니다.",
                fr: "La validation App Store a échoué. Aucun pass n’a été activé.",
                es: "La validación de App Store falló. No se activó ningún pase.",
                ru: "Проверка App Store не пройдена. Пропуск не активирован.",
                de: "Die App-Store-Bestätigung konnte nicht geprüft werden. Es wurde kein Pass aktiviert."
            )
        case .offlineOrSandboxUnavailable:
            return LioSubscriptionPlans.localize(
                language,
                en: "App Store catalog is currently offline or unavailable in this environment. Reference prices are shown below; reconnect to purchase.",
                zh: "当前离线或暂未连接 App Store 商品目录，以下为参考价，联网后即可购买。",
                ja: "現在オフラインまたはApp Storeカタログに接続できません。参考価格を表示しています。再接続後に購入できます。",
                ko: "현재 오프라인이거나 App Store 카탈로그에 연결할 수 없습니다. 참고 가격이 표시되며 재연결 후 구매할 수 있습니다.",
                fr: "Le catalogue App Store est hors ligne. Prix indicatifs affichés ; reconnectez-vous pour acheter.",
                es: "El catálogo de App Store no está disponible sin conexión. Se muestran precios de referencia; reconéctate para comprar.",
                ru: "Каталог App Store недоступен офлайн. Показаны ориентировочные цены; подключитесь к сети для покупки.",
                de: "Der App-Store-Katalog ist derzeit offline. Unten siehst du Richtpreise; verbinde dich zum Kaufen erneut."
            )
        case .purchaseFailed:
            return LioSubscriptionPlans.localize(
                language,
                en: "Could not finish App Store purchase right now. Please try again.",
                zh: "暂时无法完成 App Store 购买，请稍后重试。",
                ja: "現在App Storeでの購入を完了できませんでした。もう一度お試しください。",
                ko: "지금 App Store 결제를 완료할 수 없습니다. 다시 시도해 주세요.",
                fr: "Impossible de finaliser l’achat App Store pour le moment. Veuillez réessayer.",
                es: "No se pudo completar la compra en App Store. Inténtalo de nuevo.",
                ru: "Не удалось завершить покупку в App Store. Повторите попытку.",
                de: "Der App-Store-Kauf konnte gerade nicht abgeschlossen werden. Bitte versuche es erneut."
            )
        case .cancelled:
            return nil
        }
    }
}
