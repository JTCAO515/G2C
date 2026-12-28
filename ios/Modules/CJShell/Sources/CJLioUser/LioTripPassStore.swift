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

    public init(
        transactionID: String,
        productID: String,
        purchaseDate: Date,
        expirationDate: Date? = nil,
        revocationDate: Date? = nil,
        isVerified: Bool = true
    ) {
        self.transactionID = transactionID
        self.productID = productID
        self.purchaseDate = purchaseDate
        self.expirationDate = expirationDate
        self.revocationDate = revocationDate
        self.isVerified = isVerified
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
public protocol LioStoreKitClient: Sendable {
    func fetchProducts(ids: [String]) async throws -> [LioStoreKitProductInfo]
    func purchase(productID: String) async throws -> LioStoreKitPurchaseOutcome
    func currentEntitlements() async -> [LioStoreKitTransactionRecord]
    func observeTransactionUpdates() -> AsyncStream<LioStoreKitTransactionRecord>
    func restorePurchases() async throws
}

/// Live Apple StoreKit 2 implementation (Product.products, product.purchase, Transaction.updates, AppStore.sync).
public actor LiveStoreKit2Client: LioStoreKitClient {
    private var cachedProducts: [String: Product] = [:]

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
                let record = Self.mapTransaction(transaction, isVerified: true)
                await transaction.finish()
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
                records.append(Self.mapTransaction(transaction, isVerified: true))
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
                        let record = Self.mapTransaction(transaction, isVerified: true)
                        await transaction.finish()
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

    public func restorePurchases() async throws {
        try await AppStore.sync()
    }

    private static func mapTransaction(
        _ transaction: Transaction,
        isVerified: Bool
    ) -> LioStoreKitTransactionRecord {
        LioStoreKitTransactionRecord(
            transactionID: String(transaction.id),
            productID: transaction.productID,
            purchaseDate: transaction.purchaseDate,
            expirationDate: transaction.expirationDate,
            revocationDate: transaction.revocationDate,
            isVerified: isVerified
        )
    }
}

/// Active entitlement resolved from verified StoreKit 2 transactions (and optional cross-platform web sync).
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
        let formatter = DateFormatter()
        formatter.dateStyle = .medium
        formatter.timeStyle = .none
        formatter.locale = Locale(identifier: language.bcp47)
        return formatter.string(from: expiresAt)
    }
}

public enum LioTripPassCatalogAvailability: Equatable, Sendable {
    case idle
    case loading
    case liveStoreKit
    case offlineOrSandboxFallback
}

public enum LioTripPassNotice: Equatable, Sendable {
    case activated(planID: String)
    case restored
    case nothingToRestore
    case pendingApproval
    case verificationFailed
    case offlineOrSandboxUnavailable
    case purchaseFailed
    case cancelled
}

/// Main-actor StoreKit 2 Trip Pass store managing product fetch, purchase, Transaction.updates listening,
/// restore, entitlement status sync, and offline/sandbox graceful fallback.
@MainActor
@Observable
public final class LioTripPassStore {
    public typealias EntitlementSyncHandler = @Sendable (LioStoreKitTransactionRecord) async -> Bool

    public private(set) var productsByID: [String: LioStoreKitProductInfo] = [:]
    public private(set) var catalogAvailability: LioTripPassCatalogAvailability = .idle
    public private(set) var activeEntitlement: LioTripPassEntitlementState?
    public private(set) var purchasingProductID: String?
    public private(set) var isRestoring: Bool = false
    public private(set) var notice: LioTripPassNotice?

    private let client: LioStoreKitClient
    private let clock: @Sendable () -> Date
    private let entitlementSyncHandler: EntitlementSyncHandler?
    private var updatesTask: Task<Void, Never>?
    private var knownTransactions: [String: LioStoreKitTransactionRecord] = [:]

    public init(
        client: LioStoreKitClient = LiveStoreKit2Client(),
        clock: @escaping @Sendable () -> Date = { Date() },
        entitlementSyncHandler: EntitlementSyncHandler? = nil
    ) {
        self.client = client
        self.clock = clock
        self.entitlementSyncHandler = entitlementSyncHandler
    }

    public func displayPrice(for plan: LioSubscriptionPlans.Plan) -> String {
        productsByID[plan.appleProductID]?.displayPrice ?? plan.priceText
    }

    public var canPurchaseFromStoreKit: Bool {
        catalogAvailability == .liveStoreKit && !productsByID.isEmpty
    }

    /// Loads live StoreKit 2 products and refreshes active entitlements; degrades gracefully when offline or in unconfigured sandbox.
    public func loadCatalogAndEntitlements() async {
        catalogAvailability = .loading
        do {
            let fetched = try await client.fetchProducts(ids: LioSubscriptionPlans.allAppleProductIDs)
            var map: [String: LioStoreKitProductInfo] = [:]
            for info in fetched {
                map[info.productID] = info
            }
            productsByID = map
            if map.isEmpty {
                catalogAvailability = .offlineOrSandboxFallback
            } else {
                catalogAvailability = .liveStoreKit
            }
        } catch {
            productsByID = [:]
            catalogAvailability = .offlineOrSandboxFallback
        }
        await refreshEntitlements()
    }

    /// Starts observing `Transaction.updates` for renewals, Ask-to-Buy approvals, and revocations without retain cycles.
    public func startObservingTransactions() {
        guard updatesTask == nil else { return }
        let stream = client.observeTransactionUpdates()
        updatesTask = Task { [weak self] in
            for await record in stream {
                guard let self else { return }
                await self.ingestTransaction(record)
            }
        }
    }

    public func stopObservingTransactions() {
        updatesTask?.cancel()
        updatesTask = nil
    }

    public func purchase(_ plan: LioSubscriptionPlans.Plan) async {
        guard purchasingProductID == nil else { return }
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
                await ingestTransaction(record)
                if activeEntitlement?.plan.id == plan.id {
                    notice = .activated(planID: plan.id)
                }
            case .unverified:
                notice = .verificationFailed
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
            notice = activeEntitlement != nil ? .restored : .nothingToRestore
        } catch {
            notice = .offlineOrSandboxUnavailable
        }
    }

    public func refreshEntitlements() async {
        let records = await client.currentEntitlements()
        for record in records where record.isVerified {
            knownTransactions[record.transactionID] = record
        }
        await recomputeActiveEntitlement()
    }

    private func ingestTransaction(_ record: LioStoreKitTransactionRecord) async {
        guard record.isVerified else { return }
        knownTransactions[record.transactionID] = record
        await recomputeActiveEntitlement()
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

        var synced = false
        if let handler = entitlementSyncHandler {
            synced = await handler(winner.record)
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
        case .activated(let planID):
            let name = LioSubscriptionPlans.plan(forSKU: planID).map { language.text($0.nameEN, $0.nameZH) } ?? "Trip Pass"
            return language.text(
                "\(name) is active. Member eSIM ($5 off) and airport pickup ($8 off) perks are now unlocked in Travel Wallet.",
                "\(name)已生效。会员专享 eSIM 立减 $5 与接机立减 $8 抵扣券已在旅行卡包中解锁。"
            )
        case .restored:
            return language.text("Your active Trip Pass has been restored.", "已恢复你的有效 Trip Pass 权益。")
        case .nothingToRestore:
            return language.text("No active App Store Trip Pass was found for this Apple ID.", "当前 Apple ID 下未发现有效的 App Store 通行证。")
        case .pendingApproval:
            return language.text("Purchase is awaiting approval from your Apple ID.", "购买正在等待 Apple ID 授权确认。")
        case .verificationFailed:
            return language.text("App Store confirmation did not pass validation. No pass was activated.", "App Store 交易校验未通过，未激活通行证。")
        case .offlineOrSandboxUnavailable:
            return language.text(
                "App Store catalog is currently offline or unavailable in this sandbox. Reference prices are shown below; reconnect to purchase.",
                "当前离线或沙盒暂未连接 App Store 商品目录，以下为参考价，联网后即可购买。"
            )
        case .purchaseFailed:
            return language.text("Could not finish App Store purchase right now. Please try again.", "暂时无法完成 App Store 购买，请稍后重试。")
        case .cancelled:
            return nil
        }
    }
}
