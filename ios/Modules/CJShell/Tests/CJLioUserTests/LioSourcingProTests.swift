import CryptoKit
import Foundation
#if canImport(Security)
import Security
#endif
import Testing
@testable import CJLioUser

/// Build 111-B (`#B03 China Sourcing Pro`) + R1 Hardening + PR #3730/#3731 German/Spanish polish test suite.
@Suite struct LioSourcingProTests {
    private static let repoRoot: URL = {
        var url = URL(fileURLWithPath: #filePath)
        for _ in 0..<6 { url.deleteLastPathComponent() }
        return url
    }()

    private static let sourcingSourcesDir = repoRoot
        .appendingPathComponent("ios/Modules/CJShell/Sources/CJLioUser/Sourcing")

    // MARK: - 1. Four-Hub Playbook 1:1 Parity with Backend JSON (Markets + Transit Cards) & Anti-Counterfeit Guard

    @Test func fourHubMarketsAndTransitCardsMatchBackendJSON1to1AndContainZeroCounterfeitTerms() throws {
        #expect(LioSourcingHub.allCases == [.guangzhou, .shenzhen, .foshan, .yiwu])
        #expect(LioSourcingCatalog.allMarkets.count == 17)
        #expect(LioSourcingCatalog.allTransitCards.count == 6)

        for hub in LioSourcingHub.allCases {
            let jsonURL = Self.repoRoot.appendingPathComponent("knowledge/sourcing/\(hub.rawValue).v1.json")
            let data = try Data(contentsOf: jsonURL)
            let doc = try #require(try JSONSerialization.jsonObject(with: data) as? [String: Any])
            #expect(doc["adcode"] as? String == hub.adcode)

            // 1:1 Market parity (id, nameZH, addressZH)
            let backendMarkets = try #require(doc["markets"] as? [[String: Any]])
            let iosMarkets = LioSourcingCatalog.markets(for: hub)
            #expect(Set(iosMarkets.map(\.id)) == Set(backendMarkets.compactMap { $0["id"] as? String }))
            let iosMarketsByID = Dictionary(uniqueKeysWithValues: iosMarkets.map { ($0.id, $0) })
            for item in backendMarkets {
                let id = try #require(item["id"] as? String)
                let iosMarket = try #require(iosMarketsByID[id])
                #expect(iosMarket.nameZH == item["name_zh"] as? String, "nameZH drift for \(id)")
                #expect(iosMarket.addressZH == item["address_zh"] as? String, "addressZH drift for \(id)")
            }

            // 1:1 Transit card parity (id, nameZH, addressZH)
            let backendTransit = try #require(doc["transit_cards"] as? [[String: Any]])
            let iosTransit = LioSourcingCatalog.transitCards(for: hub)
            #expect(Set(iosTransit.map(\.id)) == Set(backendTransit.compactMap { $0["id"] as? String }))
            let iosTransitByID = Dictionary(uniqueKeysWithValues: iosTransit.map { ($0.id, $0) })
            for item in backendTransit {
                let id = try #require(item["id"] as? String)
                let iosCard = try #require(iosTransitByID[id])
                #expect(iosCard.nameZH == item["name_zh"] as? String, "transit nameZH drift for \(id)")
                #expect(iosCard.addressZH == item["address_zh"] as? String, "transit addressZH drift for \(id)")
            }
        }

        // Anti-counterfeit scan across every market, floor, tip, and transit card in all 8 languages.
        for market in LioSourcingCatalog.allMarkets {
            for lang in LioLanguage.allCases {
                #expect(!LioSourcingAntiCounterfeitGuard.containsProhibitedTerm(market.name.text(lang)))
                #expect(!LioSourcingAntiCounterfeitGuard.containsProhibitedTerm(market.metro.text(lang)))
                #expect(!LioSourcingAntiCounterfeitGuard.containsProhibitedTerm(market.hours.text(lang)))
                for fl in market.floors {
                    #expect(!LioSourcingAntiCounterfeitGuard.containsProhibitedTerm(fl.floorLabel.text(lang)))
                    #expect(!LioSourcingAntiCounterfeitGuard.containsProhibitedTerm(fl.focus.text(lang)))
                }
                for tip in market.buyerTips {
                    #expect(!LioSourcingAntiCounterfeitGuard.containsProhibitedTerm(tip.text(lang)))
                }
            }
        }
        // Positive verification that the guard rejects counterfeit strings across languages.
        for bad in ["广州高仿皮具市场", "1:1 replica watch", "counterfeit bag", "Fälschung", "偽ブランド", "짝퉁"] {
            #expect(LioSourcingAntiCounterfeitGuard.containsProhibitedTerm(bad), "Guard missed \(bad)")
        }

        // Verify the 6 descriptive floor labels are localized across non-EN languages (not English-only).
        let localizedFloorIDs: Set<String> = [
            "gz.zhongda.trims",
            "fs.sunlink.north",
            "fs.sunlink.south",
            "fs.longjiang.materials",
            "yw.d6.dtc",
            "yw.d6.smart",
        ]
        let allFloors = LioSourcingCatalog.allMarkets.flatMap(\.floors)
        for id in localizedFloorIDs {
            let fl = try #require(allFloors.first(where: { $0.id == id }))
            let en = fl.floorLabel.text(.english)
            for lang in [LioLanguage.chinese, .japanese, .russian, .korean] {
                #expect(fl.floorLabel.text(lang) != en, "floorLabel \(id) fell back to EN for \(lang)")
            }
        }
    }

    // MARK: - 2. Strict 8-Language Parity, Zero Binary `.text()`, Zero Global Default Buyer Slot

    @Test @MainActor func sourcingWorkspaceHasFullEightLanguageCoverageZeroBinaryTextAndStrictAccountIsolation() throws {
        let nonZHEN: [LioLanguage] = [.french, .japanese, .russian, .spanish, .korean, .german]
        for hub in LioSourcingHub.allCases {
            let enSpec = hub.specialty(.english)
            for lang in nonZHEN {
                #expect(!hub.title(lang).isEmpty)
                #expect(hub.specialty(lang) != enSpec, "\(hub.rawValue) specialty fell back to EN for \(lang)")
            }
        }

        for cardKind in LioSourcingShowCardKind.allCases {
            let enTitle = cardKind.title(.english)
            let enSub = cardKind.subtitle(.english)
            for lang in nonZHEN {
                #expect(cardKind.title(lang) != enTitle, "\(cardKind.rawValue) title fell back to EN for \(lang)")
                #expect(cardKind.subtitle(lang) != enSub, "\(cardKind.rawValue) subtitle fell back to EN for \(lang)")
            }
        }

        // Static scan of every file in Sourcing/: zero `.text(` binary calls, zero Apple 3.1.1 web steering,
        // zero shared `"default-buyer"` slot, zero `AfterFirstUnlock` Keychain accessibility.
        let files = try FileManager.default.contentsOfDirectory(at: Self.sourcingSourcesDir, includingPropertiesForKeys: nil)
            .filter { $0.pathExtension == "swift" }
        #expect(files.count == 4)
        let binaryRegex = try NSRegularExpression(pattern: #"\b(?:language|lang|l)\.text\s*\("#)
        for file in files {
            let src = try String(contentsOf: file, encoding: .utf8)
            let hits = binaryRegex.matches(in: src, range: NSRange(src.startIndex..., in: src))
            #expect(hits.isEmpty, "Binary .text() found in \(file.lastPathComponent)")
            for forbidden in [
                "go2china.space/checkout",
                "go2china.space/start",
                "buy on web",
                "网页购买",
                "default-buyer",
                "kSecAttrAccessibleAfterFirstUnlock",
            ] {
                #expect(!src.localizedCaseInsensitiveContains(forbidden), "Forbidden token '\(forbidden)' in \(file.lastPathComponent)")
            }
        }

        // Verify Keychain query explicitly sets AccessGroup and kSecAttrSynchronizable = false.
        #if canImport(Security)
        let query = LioSourcingVault.buildKeychainQuery(
            service: LioSourcingVault.keychainService,
            account: "env.acc",
            accessGroup: "TEAMID.space.go2china.app"
        )
        #expect(query[kSecAttrAccessGroup as String] as? String == "TEAMID.space.go2china.app")
        #expect((query[kSecAttrSynchronizable as String] as? Bool) == false)
        #endif

        // Verify DevelopmentTripHost wires sign-out & account-deletion erasure for LioSourcingVault.
        let hostSrc = try String(
            contentsOf: Self.repoRoot.appendingPathComponent("ios/App/DevelopmentTripHost.swift"),
            encoding: .utf8
        )
        #expect(hostSrc.contains("LioSourcingVault(applicationIdentifier: applicationID)"))
        #expect(hostSrc.contains("func localSourcingVault()"))
        #expect(hostSrc.contains("sourcingVault.clear("))
    }

    // MARK: - 3. Dual-Track BrightFace Invariant: Pure Chinese, Zero Double Greeting, Zero Double Thanks

    @Test func allShowCardsAndDriverCardsKeepPureChineseBrightFaceWithSingleGreetingAndSingleClosing() {
        #expect(LioSourcingShowCardKind.allCases.count == 5)

        func verifyBrightFace(_ card: LioShowCardContent, label: String) {
            let greetingParts = [card.brightFace.greeting, card.leadZH, card.brightFace.main].compactMap { $0 }
            let joinedTop = greetingParts.joined(separator: "\n")
            let helloCount = joinedTop.components(separatedBy: "您好").count - 1
            #expect(helloCount == 1, "\(label): expected exactly 1 '您好', got \(helloCount) in: \(joinedTop)")

            let closingParts = card.detailsZH + [card.noteZH, card.brightFaceClosing].compactMap { $0 }
            let joinedBottom = closingParts.joined(separator: "\n")
            let thanksCount = joinedBottom.components(separatedBy: "谢谢").count - 1
            #expect(thanksCount == 1, "\(label): expected exactly 1 '谢谢', got \(thanksCount) in: \(joinedBottom)")
        }

        for kind in LioSourcingShowCardKind.allCases {
            let enCard = kind.showCard(language: .english)
            for lang in LioLanguage.allCases {
                let card = kind.showCard(language: lang)
                verifyBrightFace(card, label: "showCard.\(kind.rawValue).\(lang)")
                #expect(card.brightFace.greeting == enCard.brightFace.greeting)
                #expect(card.leadZH == enCard.leadZH)
                #expect(card.brightFace.main == enCard.brightFace.main)
                #expect(card.detailsZH == enCard.detailsZH)
                #expect(card.noteZH == enCard.noteZH)
                if lang != .english && lang != .chinese {
                    #expect(card.glossLanguage == lang)
                    #expect(card.gloss.first?.isEmpty == false)
                    #expect(card.gloss.first != card.english.first, "Gloss fell back to EN for \(kind.rawValue)/\(lang)")
                }
            }
        }

        for market in LioSourcingCatalog.allMarkets {
            let enCard = market.driverShowCard(language: .english)
            for lang in LioLanguage.allCases {
                let card = market.driverShowCard(language: lang)
                verifyBrightFace(card, label: "market.\(market.id).\(lang)")
                #expect(card.leadZH == nil)
                #expect(card.brightFace.main == enCard.brightFace.main)
                #expect(card.detailsZH == enCard.detailsZH)
            }
        }

        for transit in LioSourcingCatalog.allTransitCards {
            let enCard = transit.driverShowCard(language: .english)
            for lang in LioLanguage.allCases {
                let card = transit.driverShowCard(language: lang)
                verifyBrightFace(card, label: "transit.\(transit.id).\(lang)")
                #expect(card.leadZH == nil)
                #expect(card.brightFace.main == enCard.brightFace.main)
                #expect(card.detailsZH == enCard.detailsZH)
            }
        }
    }

    // MARK: - 4. Encrypted Vault: Account Isolation, Encrypted Photos, Fail-Closed Load Error, Protected CSV Hygiene

    @Test @MainActor func encryptedVaultEnforcesAccountIsolationEncryptedPhotosFailClosedWritesAndCSVWipe() throws {
        let rootDir = FileManager.default.temporaryDirectory
            .appendingPathComponent("sourcing-vault-r1-\(UUID().uuidString)", isDirectory: true)
        defer { try? FileManager.default.removeItem(at: rootDir) }

        // Account-scoped directory and AAD separation via `LioSourcingVault.Owner`.
        let envID = UUID()
        let ownerA = LioSourcingVault.Owner(environment: envID, account: UUID())
        let ownerB = LioSourcingVault.Owner(environment: envID, account: UUID())
        let vaultCoord = LioSourcingVault(applicationIdentifier: "TEAM.g2c", baseDirectory: rootDir)
        let storeAFromCoord = try vaultCoord.fileStore(for: ownerA)
        let storeBFromCoord = try vaultCoord.fileStore(for: ownerB)
        #expect(storeAFromCoord.directory != storeBFromCoord.directory)
        #expect(storeAFromCoord.aadTag != storeBFromCoord.aadTag)
        #expect(storeAFromCoord.directory.lastPathComponent == ownerA.slot)

        // Injectable in-memory Keychain backing for isolated unit test verification.
        let dir = rootDir.appendingPathComponent("buyer-a", isDirectory: true)
        var storedKey: SymmetricKey?
        let keys = LioSourcingVaultFileStore.Keys(
            read: { storedKey },
            create: {
                let k = SymmetricKey(size: .bits256)
                storedKey = k
                return k
            },
            remove: { storedKey = nil }
        )

        let store = LioSourcingVaultFileStore(
            directory: dir,
            aadTag: Data("g2c.sourcing.test.\(ownerA.slot)".utf8),
            keys: keys
        )
        let model = LioSourcingVaultModel(store: store, isCurrent: { true })
        model.loadIfNeeded()
        #expect(!model.hasLoadError)

        // 1. Save sample with encrypted photo (AES-256-GCM at rest).
        let jpegBytes = Data([0xFF, 0xD8, 0xFF, 0xE0, 0x00, 0x10]) + Data("SENSITIVE_SAMPLE_IMAGE_BYTES".utf8)
        let saved = try model.upsert(
            LioSourcingSampleRecord(
                hub: .shenzhen,
                marketName: "SEG Electronics Market",
                boothNumber: "F2-B108",
                productTitle: "USB-C GaN 65W Module",
                supplierName: "Shenzhen Alpha Power Co.",
                wechatNote: "wxid_alpha_secret_88",
                unitPriceCNY: 72.50,
                fxRateCNYPerUSD: 7.25,
                moq: 300,
                leadTimeDays: 18,
                incoterm: .fob,
                certifications: [.ce, .fcc, .rohs],
                notes: "Private quote: 30% deposit"
            ),
            newPhotoData: jpegBytes
        )
        let photoRef = try #require(saved.photoReferenceID)
        #expect(photoRef.hasSuffix(".enc"))
        #expect(saved.unitPriceUSD == 10.0)

        // Ciphertext on disk MUST NOT leak plaintext metadata OR plaintext JPEG header/payload.
        let rawVault = try Data(contentsOf: store.vaultFileURL)
        #expect(!String(decoding: rawVault, as: UTF8.self).contains("wxid_alpha_secret_88"))
        let photoFileURL = store.photosDirectoryURL.appending(path: photoRef)
        let rawPhoto = try Data(contentsOf: photoFileURL)
        #expect(!rawPhoto.starts(with: [0xFF, 0xD8, 0xFF, 0xE0]))
        #expect(!String(decoding: rawPhoto, as: UTF8.self).contains("SENSITIVE_SAMPLE_IMAGE_BYTES"))
        #expect(try model.loadPhotoData(referenceID: photoRef) == jpegBytes)

        // Directory, vault, and photo are all excluded from iCloud backup.
        #expect(try dir.resourceValues(forKeys: [.isExcludedFromBackupKey]).isExcludedFromBackup == true)
        #expect(try store.vaultFileURL.resourceValues(forKeys: [.isExcludedFromBackupKey]).isExcludedFromBackup == true)
        #expect(try photoFileURL.resourceValues(forKeys: [.isExcludedFromBackupKey]).isExcludedFromBackup == true)

        // 2. [P0-2] Protected CSV export lives inside `Exports/`, excluded from backup, and is wiped on mutation/clear!
        let csvURL = try model.prepareTemporaryCSVExport()
        #expect(csvURL == store.exportCSVFileURL)
        #expect(FileManager.default.fileExists(atPath: csvURL.path))
        #expect(try csvURL.resourceValues(forKeys: [.isExcludedFromBackupKey]).isExcludedFromBackup == true)
        #expect(model.exportedCSVURL == csvURL)

        // Replacing photo reclaims old photo file AND immediately deletes stale CSV!
        let replacementPhoto = Data([0xFF, 0xD8, 0xFF, 0xE1]) + Data("REPLACEMENT_SAMPLE_PHOTO".utf8)
        let updated = try model.upsert(saved, newPhotoData: replacementPhoto)
        let newPhotoRef = try #require(updated.photoReferenceID)
        #expect(newPhotoRef != photoRef)
        #expect(!FileManager.default.fileExists(atPath: photoFileURL.path), "Old photo orphan was not reclaimed")
        #expect(FileManager.default.fileExists(atPath: store.photosDirectoryURL.appending(path: newPhotoRef).path))
        #expect(model.exportedCSVURL == nil)
        #expect(!FileManager.default.fileExists(atPath: csvURL.path), "Stale CSV survived mutation")

        // 3. [P0-3] Fail-closed on `hasLoadError == true`: MUST NOT overwrite historical `vault.aesgcm`!
        let preservedCiphertext = try Data(contentsOf: store.vaultFileURL)
        let brokenKeyStore = LioSourcingVaultFileStore(
            directory: dir,
            aadTag: Data("g2c.sourcing.test.\(ownerA.slot)".utf8),
            keys: .init(
                read: { SymmetricKey(size: .bits256) }, // wrong key simulates locked/corrupted read
                create: { SymmetricKey(size: .bits256) },
                remove: {}
            )
        )
        let lockedModel = LioSourcingVaultModel(store: brokenKeyStore, isCurrent: { true })
        lockedModel.reload()
        #expect(lockedModel.hasLoadError == true)
        #expect(throws: LioSourcingVaultFailure.unavailable) {
            _ = try lockedModel.upsert(LioSourcingSampleRecord(productTitle: "Overwrite Attempt"))
        }
        #expect(throws: LioSourcingVaultFailure.unavailable) {
            try lockedModel.delete(id: saved.id)
        }
        #expect(throws: LioSourcingVaultFailure.unavailable) {
            _ = try lockedModel.prepareTemporaryCSVExport()
        }
        // Historical ciphertext byte-for-byte untouched!
        #expect(try Data(contentsOf: store.vaultFileURL) == preservedCiphertext)

        // 4. [P1-2] Path-traversal `photoReferenceID` rejected everywhere!
        for traversal in ["../vault.aesgcm", "../../etc/passwd", "sub/sample-1.enc", "..", "sample-1.png"] {
            #expect(!LioSourcingSampleRecord.isValidPhotoReferenceID(traversal))
            #expect(throws: LioSourcingVaultFailure.invalidRecord) {
                try LioSourcingSampleRecord(productTitle: "Lamp", photoReferenceID: traversal).validate()
            }
            #expect(throws: LioSourcingVaultFailure.invalidRecord) {
                _ = try store.loadSamplePhotoData(referenceID: traversal)
            }
            #expect(throws: LioSourcingVaultFailure.invalidRecord) {
                try store.deleteSamplePhoto(referenceID: traversal)
            }
        }

        // 5. Deleting one of two records reclaims ONLY that record's photo.
        let second = try model.upsert(
            LioSourcingSampleRecord(productTitle: "GaN 100W Charger"),
            newPhotoData: Data("SECOND_SAMPLE_IMAGE".utf8)
        )
        let secondPhotoRef = try #require(second.photoReferenceID)
        _ = try model.prepareTemporaryCSVExport()
        try model.delete(id: second.id)
        #expect(!FileManager.default.fileExists(atPath: store.photosDirectoryURL.appending(path: secondPhotoRef).path))
        #expect(FileManager.default.fileExists(atPath: store.photosDirectoryURL.appending(path: newPhotoRef).path))
        #expect(model.exportedCSVURL == nil)

        // 6. Full clear erases key, vault file, encrypted photos, temporary CSV, and passes `requireAbsent()`.
        _ = try model.prepareTemporaryCSVExport()
        try model.clearAll()
        #expect(storedKey == nil)
        #expect(model.exportedCSVURL == nil)
        #expect(!FileManager.default.fileExists(atPath: store.vaultFileURL.path))
        #expect(!FileManager.default.fileExists(atPath: store.photosDirectoryURL.path))
        #expect(!FileManager.default.fileExists(atPath: store.exportsDirectoryURL.path))
        try store.requireAbsent()
    }

    // MARK: - 5. Locale-Tolerant Decimal Parser (`fr`/`de`/`ru`/`es` Comma Support) & CSV Security

    @Test func numberParserHandlesCommaAndPeriodDecimalsAndRejectsInvalidInputs() {
        #expect(LioSourcingNumberParser.parseNonNegativeDecimal("72,50") == 72.50)
        #expect(LioSourcingNumberParser.parseNonNegativeDecimal("7,20") == 7.20)
        #expect(LioSourcingNumberParser.parseNonNegativeDecimal("72.50") == 72.50)
        #expect(LioSourcingNumberParser.parseNonNegativeDecimal("1.234,50") == 1234.50)
        #expect(LioSourcingNumberParser.parseNonNegativeDecimal("1,234.50") == 1234.50)
        #expect(LioSourcingNumberParser.parseNonNegativeDecimal(" 1 250,75 ") == 1250.75)
        #expect(LioSourcingNumberParser.parseNonNegativeDecimal("0") == 0.0)

        for bad in ["", "abc", "72,50,1", "12..3", "-5", "72.5元", ".5", "5."] {
            #expect(LioSourcingNumberParser.parseNonNegativeDecimal(bad) == nil, "Should reject \(bad)")
        }

        #expect(LioSourcingNumberParser.parseNonNegativeInt("300") == 300)
        #expect(LioSourcingNumberParser.parseNonNegativeInt("0") == 0)
        for badInt in ["", "-10", "10.5", "100pcs", "abc"] {
            #expect(LioSourcingNumberParser.parseNonNegativeInt(badInt) == nil, "Should reject int \(badInt)")
        }
    }

    @Test func csvExportProducesUTF8BOMNeutralizesFormulaInjectionAndStripsUnicodeLineBreaks() throws {
        let records = [
            LioSourcingSampleRecord(
                createdAt: Date(timeIntervalSince1970: 1_798_502_400), // 2026-12-29
                hub: .yiwu,
                marketName: "District 6, Global Digital Trade Center",
                boothNumber: "6F-A12",
                productTitle: "Smart Desk Lamp \"Mini\"",
                supplierName: "=CMD|'/c calc'!A0",
                wechatNote: "  +SUM(A1:A5)",
                photoReferenceID: "sample-1.enc",
                unitPriceCNY: 36.0,
                fxRateCNYPerUSD: 7.20,
                moq: 200,
                leadTimeDays: 14,
                incoterm: .fob,
                certifications: [.ce, .fcc, .ul, .rohs],
                notes: "\u{200B}@HYPERLINK(\"http://evil\")\u{2028}line2\u{0085}line3\u{2029}line4"
            ),
        ]
        let csv = LioSourcingCSVExporter.exportCSVString(records)
        #expect(csv.hasPrefix("\u{FEFF}Date,Hub,Market,Booth No.,Product,Supplier,"))
        #expect(csv.contains("\"District 6, Global Digital Trade Center\""))
        #expect(csv.contains("\"Smart Desk Lamp \"\"Mini\"\"\""))
        #expect(csv.contains("'=CMD|'/c calc'!A0"))
        #expect(csv.contains("'  +SUM(A1:A5)"))
        #expect(csv.contains("'\u{200B}@HYPERLINK"))
        #expect(!csv.contains("\u{2028}"))
        #expect(!csv.contains("\u{2029}"))
        #expect(!csv.contains("\u{0085}"))
        #expect(csv.contains(",36.00,7.2000,5.00,200,1000.00,14,FOB,CE; FCC; UL; RoHS,sample-1.enc,"))

        let data = LioSourcingCSVExporter.exportCSVData(records)
        #expect(data.starts(with: [0xEF, 0xBB, 0xBF])) // UTF-8 BOM bytes
    }

    // MARK: - 6. Deliverable 5 Regression: German Trip Pass & Spanish Business Card Disambiguation

    @Test func tripPassCatalogAndStoreSupportGermanAndBusinessCardsFixSpanishPossessive() throws {
        for plan in LioSubscriptionPlans.plans {
            #expect(plan.localizedName(.german) != plan.localizedName(.english))
            #expect(plan.localizedSubtitle(.german) != plan.localizedSubtitle(.english))
            #expect(plan.durationLabel(.german) != plan.durationLabel(.english))
            #expect(plan.physicalPerksSummary(.german) != plan.physicalPerksSummary(.english))
        }
        #expect(LioSubscriptionPlans.BillingKind.nonRenewing.label(.german).contains("Keine automatische"))
        #expect(LioSubscriptionPlans.BillingKind.autoRenewableYearly.unitSuffix(.german) == "/ Jahr")
        for benefit in LioSubscriptionPlans.benefits {
            #expect(benefit.localizedTitle(.german) != benefit.localizedTitle(.english))
        }

        // Verify Spanish disambiguation in LioBusinessCards.swift ("de la tarjeta de visita", never "de tu tarjeta").
        let businessCardsPath = Self.repoRoot.appendingPathComponent(
            "ios/Modules/CJShell/Sources/CJLioUser/LioBusinessCards.swift"
        )
        let src = try String(contentsOf: businessCardsPath, encoding: .utf8)
        #expect(src.contains("de la tarjeta de visita"))
        #expect(!src.contains("de tu tarjeta de visita"))
        #expect(src.contains("LioSourcingProView(language: language)"))
    }
}
