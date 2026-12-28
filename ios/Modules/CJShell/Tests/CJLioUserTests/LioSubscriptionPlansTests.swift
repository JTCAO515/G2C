import Foundation
import Testing
@testable import CJLioUser

/// ADR-0006 (2026-12-28 revision) Trip Pass matrix + StoreKit 2 implementation tests.
@Suite struct LioSubscriptionPlansTests {
    private static let shellRoot = URL(fileURLWithPath: #filePath)
        .deletingLastPathComponent()
        .deletingLastPathComponent()
        .deletingLastPathComponent()
    private static let iosRoot = shellRoot
        .deletingLastPathComponent()
        .deletingLastPathComponent()

    private actor FakeStoreKitClient: LioStoreKitClient {
        var products: [LioStoreKitProductInfo] = []
        var fetchError: Error?
        var purchaseOutcomes: [String: LioStoreKitPurchaseOutcome] = [:]
        var purchaseError: Error?
        var entitlements: [LioStoreKitTransactionRecord] = []
        var restoreError: Error?
        var restoreCallCount = 0
        var purchaseCallCount = 0
        var finishedTransactionIDs: [String] = []
        private var streamContinuation: AsyncStream<LioStoreKitTransactionRecord>.Continuation?

        func configure(
            products: [LioStoreKitProductInfo] = [],
            fetchError: Error? = nil,
            purchaseOutcomes: [String: LioStoreKitPurchaseOutcome] = [:],
            purchaseError: Error? = nil,
            entitlements: [LioStoreKitTransactionRecord] = [],
            restoreError: Error? = nil
        ) {
            self.products = products
            self.fetchError = fetchError
            self.purchaseOutcomes = purchaseOutcomes
            self.purchaseError = purchaseError
            self.entitlements = entitlements
            self.restoreError = restoreError
        }

        func fetchProducts(ids: [String]) async throws -> [LioStoreKitProductInfo] {
            if let fetchError { throw fetchError }
            let set = Set(ids)
            return products.filter { set.contains($0.productID) }
        }

        func purchase(productID: String) async throws -> LioStoreKitPurchaseOutcome {
            purchaseCallCount += 1
            if let purchaseError { throw purchaseError }
            return purchaseOutcomes[productID] ?? .productUnavailable
        }

        func currentEntitlements() async -> [LioStoreKitTransactionRecord] {
            entitlements
        }

        nonisolated func observeTransactionUpdates() -> AsyncStream<LioStoreKitTransactionRecord> {
            AsyncStream { continuation in
                Task { await self.setContinuation(continuation) }
            }
        }

        private func setContinuation(_ continuation: AsyncStream<LioStoreKitTransactionRecord>.Continuation) {
            streamContinuation = continuation
        }

        func emitUpdate(_ record: LioStoreKitTransactionRecord) {
            streamContinuation?.yield(record)
        }

        func finishTransaction(id: String) async {
            finishedTransactionIDs.append(id)
        }

        func restorePurchases() async throws {
            restoreCallCount += 1
            if let restoreError { throw restoreError }
        }

        func restoreCalls() -> Int { restoreCallCount }
        func purchaseCalls() -> Int { purchaseCallCount }
        func finishedIDs() -> [String] { finishedTransactionIDs }
    }

    private struct FakeNetworkError: Error {}

    @Test func sixTierTripPassMatrixMatchesADR0006ExactSKUsAndPrices() {
        let plans = LioSubscriptionPlans.plans
        #expect(plans.count == 6)
        #expect(plans.map(\.skuID) == [
            "pass_sprint_7d",
            "pass_explorer_14d",
            "pass_explorer_30d",
            "pass_duo_14d",
            "pass_guardian_14d",
            "pass_business_annual",
        ])
        #expect(plans.map(\.priceText) == ["$11.99", "$19.99", "$29.99", "$34.99", "$49.99", "$59.99"])
        #expect(plans.map(\.durationDays) == [7, 14, 30, 14, 14, 365])
        #expect(plans.map(\.seatCount) == [1, 1, 1, 2, 1, 1])
        #expect(plans.filter(\.highlighted).map(\.id) == ["explorer14d"])
        #expect(plans.filter(\.isAutoRenewable).map(\.id) == ["businessAnnual"])
        for plan in plans {
            #expect(plan.esimCouponUSDCents == 500)
            #expect(plan.transferCouponUSDCents == 800)
        }
    }

    @Test func storeKitConfigFileMatchesAllSixSKUsAndExactPricesAndHasNoPlaceholderTeamID() throws {
        let configURL = Self.iosRoot.appendingPathComponent("App/Go2ChinaTripPasses.storekit")
        let rawText = try String(contentsOf: configURL, encoding: .utf8)
        #expect(!rawText.contains("REPLACE_TEAM_ID"))
        let data = Data(rawText.utf8)
        let root = try #require(try JSONSerialization.jsonObject(with: data) as? [String: Any])
        let nonRenewing = try #require(root["nonRenewingSubscriptions"] as? [[String: Any]])
        let groups = try #require(root["subscriptionGroups"] as? [[String: Any]])
        let annual = groups.flatMap { ($0["subscriptions"] as? [[String: Any]]) ?? [] }

        var byID: [String: String] = [:]
        for item in nonRenewing + annual {
            let pid = try #require(item["productID"] as? String)
            let price = try #require(item["displayPrice"] as? String)
            byID[pid] = price
        }
        #expect(byID.count == 6)
        for plan in LioSubscriptionPlans.plans {
            let expectedPrice = String(format: "%.2f", Double(plan.priceUSCents) / 100.0)
            #expect(byID[plan.appleProductID] == expectedPrice, "Price mismatch in .storekit for \(plan.appleProductID)")
        }
    }

    @Test func appStoreReleaseFeatureGateFailsClosedOnReleaseAndParsesBoolAndString() {
        // Beta build defaults ON
        #expect(LioAppStoreReleaseFeature.showsTripPassStore(info: [:]))
        #expect(LioAppStoreReleaseFeature.showsTripPassStore(info: ["G2CAppStoreRelease": false]))
        // App Store Release defaults OFF (fail-closed) unless explicitly opted in
        #expect(!LioAppStoreReleaseFeature.showsTripPassStore(info: ["G2CAppStoreRelease": true]))
        #expect(!LioAppStoreReleaseFeature.showsTripPassStore(info: ["G2CAppStoreRelease": "1"]))
        #expect(LioAppStoreReleaseFeature.showsTripPassStore(info: [
            "G2CAppStoreRelease": true,
            "G2CTripPassStoreEnabled": true,
        ]))
        #expect(LioAppStoreReleaseFeature.showsTripPassStore(info: [
            "G2CAppStoreRelease": "true",
            "G2CTripPassStoreEnabled": "1",
        ]))
        #expect(!LioAppStoreReleaseFeature.showsTripPassStore(info: [
            "G2CAppStoreRelease": false,
            "G2CTripPassStoreEnabled": false,
        ]))
    }

    @Test func benefitsMakeNoUnlimitedPromiseAndMatchSixPlans() {
        for benefit in LioSubscriptionPlans.benefits {
            #expect(benefit.values.count == LioSubscriptionPlans.plans.count)
            for case let .text(en, zh) in benefit.values {
                #expect(!en.localizedCaseInsensitiveContains("unlimited") && !zh.contains("不限"))
            }
        }
    }

    @Test func storeKit2LiveImplementationIsPresentWithEULALinksAndZeroWebSteering() throws {
        let storeSource = try String(
            contentsOf: Self.shellRoot.appendingPathComponent("Sources/CJLioUser/LioTripPassStore.swift"),
            encoding: .utf8
        )
        #expect(storeSource.contains("import StoreKit"))
        #expect(storeSource.contains("Product.products(for:"))
        #expect(storeSource.contains("product.purchase()"))
        #expect(storeSource.contains("Transaction.updates"))
        #expect(storeSource.contains("Transaction.currentEntitlements"))
        #expect(storeSource.contains("AppStore.sync()"))
        #expect(storeSource.contains("finishTransaction(id:"))
        #expect(storeSource.contains("jwsRepresentation"))
        #expect(storeSource.contains("deinit"))
        #expect(storeSource.contains("configure(entitlementSyncHandler:"))

        let probeAppSource = try String(
            contentsOf: Self.iosRoot.appendingPathComponent("App/CJProbeApp.swift"),
            encoding: .utf8
        )
        #expect(probeAppSource.contains("LioTripPassStore.shared.startObservingTransactions()"))

        let meViewSource = try String(
            contentsOf: Self.shellRoot.appendingPathComponent("Sources/CJLioUser/LioMeView.swift"),
            encoding: .utf8
        )
        // Apple 3.1.2(c) legal links & live localized price display in comparison table
        #expect(meViewSource.contains("LioAppStoreReleaseFeature.termsURL"))
        #expect(meViewSource.contains("LioAppStoreReleaseFeature.privacyURL"))
        #expect(meViewSource.contains("store.displayPrice(for: plan)"))
        #expect(meViewSource.contains("isActivePlan"))
        #expect(meViewSource.contains("entitlement.syncedWithAccount"))

        // Apple 3.1.1 hard red line: iOS Trip Pass view must NEVER steer users to web checkout!
        for forbidden in ["go2china.space/checkout", "go2china.space/start", "buy on web", "网页购买"] {
            #expect(!storeSource.localizedCaseInsensitiveContains(forbidden))
            #expect(!meViewSource.localizedCaseInsensitiveContains(forbidden))
        }
    }

    @Test @MainActor func storeKit2PurchaseSyncDelayedFinishRevocationRestoreAndOfflineFallback() async throws {
        let now = Date(timeIntervalSince1970: 1_800_000_000)
        let client = FakeStoreKitClient()
        let products = LioSubscriptionPlans.plans.map {
            LioStoreKitProductInfo(
                productID: $0.appleProductID,
                displayName: $0.nameEN,
                displayPrice: $0.priceText,
                descriptionText: $0.subtitleEN
            )
        }
        let explorer14 = try #require(LioSubscriptionPlans.plan(forSKU: "pass_explorer_14d"))
        let verifiedTx = LioStoreKitTransactionRecord(
            transactionID: "2000000888123",
            productID: explorer14.appleProductID,
            purchaseDate: now,
            expirationDate: nil,
            revocationDate: nil,
            isVerified: true,
            jwsRepresentation: "header.payload.signature"
        )
        await client.configure(
            products: products,
            purchaseOutcomes: [
                explorer14.appleProductID: .verified(verifiedTx),
                "space.go2china.app.pass.duo14d": .userCancelled,
                "space.go2china.app.pass.explorer30d": .pending,
                "space.go2china.app.pass.guardian14d": .unverified,
            ]
        )

        actor SyncRecorder {
            var syncedIDs: [String] = []
            var shouldSucceed = true
            func setSuccess(_ value: Bool) { shouldSucceed = value }
            func record(_ id: String) -> Bool {
                syncedIDs.append(id)
                return shouldSucceed
            }
            func all() -> [String] { syncedIDs }
        }
        let recorder = SyncRecorder()

        let store = LioTripPassStore(
            client: client,
            clock: { now.addingTimeInterval(60) },
            entitlementSyncHandler: { tx in
                await recorder.record(tx.transactionID)
            }
        )
        store.startObservingTransactions()
        await store.loadCatalogAndEntitlements()
        #expect(store.catalogAvailability == .liveStoreKit)
        #expect(store.canPurchaseFromStoreKit)
        #expect(store.activeEntitlement == nil)

        // 1. Purchase 14-Day Explorer Pass -> verified, active for 14 days, synced to account, THEN finished.
        await store.purchase(explorer14)
        let active = try #require(store.activeEntitlement)
        #expect(active.plan.id == "explorer14d")
        #expect(active.syncedWithAccount)
        #expect(active.isActive(at: now.addingTimeInterval(13 * 86_400)))
        #expect(!active.isActive(at: now.addingTimeInterval(15 * 86_400)))
        #expect(await recorder.all() == ["2000000888123"])
        #expect(await client.finishedIDs() == ["2000000888123"])
        #expect(store.notice == .activated(planID: "explorer14d", synced: true))

        // 1b. Attempting to re-purchase an already-active plan is a safe no-op; lower tier sets .alreadyCovered without charging.
        let callsBeforeDuplicate = await client.purchaseCalls()
        await store.purchase(explorer14)
        #expect(await client.purchaseCalls() == callsBeforeDuplicate)
        let sprint7 = try #require(LioSubscriptionPlans.plan(forSKU: "pass_sprint_7d"))
        await store.purchase(sprint7)
        #expect(await client.purchaseCalls() == callsBeforeDuplicate)
        #expect(store.notice == .alreadyCovered(activePlanID: "explorer14d"))
        #expect(store.noticeMessage(.english) != nil)

        // 1c. Per-transaction sync tracking: arriving lower-tier tx failing sync does NOT clobber higher-tier syncedWithAccount!
        await recorder.setSuccess(false)
        let lowerTx = LioStoreKitTransactionRecord(
            transactionID: "2000000888124",
            productID: sprint7.appleProductID,
            purchaseDate: now,
            isVerified: true
        )
        await client.emitUpdate(lowerTx)
        try await Task.sleep(for: .milliseconds(40))
        #expect(store.activeEntitlement?.plan.id == "explorer14d")
        #expect(store.activeEntitlement?.syncedWithAccount == true)
        await recorder.setSuccess(true)

        // 2. Cancelled, pending, and unverified upgrades fail closed cleanly.
        await store.purchase(try #require(LioSubscriptionPlans.plan(forSKU: "pass_duo_14d")))
        #expect(store.notice == .cancelled)
        await store.purchase(try #require(LioSubscriptionPlans.plan(forSKU: "pass_explorer_30d")))
        #expect(store.notice == .pendingApproval)
        await store.purchase(try #require(LioSubscriptionPlans.plan(forSKU: "pass_guardian_14d")))
        #expect(store.notice == .validationFailed)

        // 3. Transaction.updates revocation of higher tier falls back cleanly to remaining sprint7d,
        //    and revoking sprint7d clears activeEntitlement completely.
        let revokedTx = LioStoreKitTransactionRecord(
            transactionID: "2000000888123",
            productID: explorer14.appleProductID,
            purchaseDate: now,
            expirationDate: nil,
            revocationDate: now.addingTimeInterval(120),
            isVerified: true
        )
        await client.emitUpdate(revokedTx)
        try await Task.sleep(for: .milliseconds(40))
        #expect(store.activeEntitlement?.plan.id == "sprint7d")
        let revokedSprintTx = LioStoreKitTransactionRecord(
            transactionID: "2000000888124",
            productID: sprint7.appleProductID,
            purchaseDate: now,
            expirationDate: nil,
            revocationDate: now.addingTimeInterval(120),
            isVerified: true
        )
        await client.emitUpdate(revokedSprintTx)
        try await Task.sleep(for: .milliseconds(40))
        #expect(store.activeEntitlement == nil)

        // 4. Failed backend sync does NOT finish StoreKit transaction and emits .syncPending (no false coupon claim).
        await recorder.setSuccess(false)
        await store.purchase(explorer14)
        #expect(store.activeEntitlement?.syncedWithAccount == false)
        #expect(store.notice == .syncPending(planID: "explorer14d"))
        #expect(await client.finishedIDs().filter { $0 == "2000000888123" }.count == 2) // initial purchase + revocation only; failed sync NOT finished!
        let pendingMsg = try #require(store.noticeMessage(.english))
        #expect(!pendingMsg.localizedCaseInsensitiveContains("coupons are ready"))

        // 5. refreshEntitlements() rebuilds from Transaction.currentEntitlements (removes stale/refunded records).
        await recorder.setSuccess(true)
        await client.configure(products: products, entitlements: [])
        await store.refreshEntitlements()
        #expect(store.activeEntitlement == nil)

        // 6. Restore purchases invokes AppStore.sync() and recovers an active Guardian entitlement.
        // Also verify configure(entitlementSyncHandler:) dynamically binds/unbinds sync handler on singleton-style store.
        let guardianTx = LioStoreKitTransactionRecord(
            transactionID: "2000000888999",
            productID: "space.go2china.app.pass.guardian14d",
            purchaseDate: now,
            isVerified: true
        )
        await client.configure(products: products, entitlements: [guardianTx])
        await store.restorePurchases()
        #expect(await client.restoreCalls() == 1)
        #expect(store.activeEntitlement?.plan.id == "guardian14d")
        #expect(store.notice == .restored)
        store.configure(entitlementSyncHandler: nil)
        await store.refreshEntitlements()
        #expect(store.activeEntitlement?.syncedWithAccount == false)
        store.stopObservingTransactions()

        // 7. Offline / sandbox error degrades gracefully to reference prices without crashing.
        let offlineClient = FakeStoreKitClient()
        await offlineClient.configure(fetchError: FakeNetworkError())
        let offlineStore = LioTripPassStore(client: offlineClient, clock: { now })
        await offlineStore.loadCatalogAndEntitlements()
        #expect(offlineStore.catalogAvailability == .offlineOrSandboxFallback)
        #expect(!offlineStore.canPurchaseFromStoreKit)
        #expect(offlineStore.displayPrice(for: explorer14) == "$19.99")
        await offlineStore.purchase(explorer14)
        #expect(offlineStore.notice == .offlineOrSandboxUnavailable)
    }
}
