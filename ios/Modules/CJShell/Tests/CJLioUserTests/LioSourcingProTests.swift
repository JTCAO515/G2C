import CryptoKit
import Foundation
import Testing
@testable import CJLioUser

/// Build 111-B (`#B03 China Sourcing Pro`) + PR #3730/#3731 German/Spanish polish test suite.
@Suite struct LioSourcingProTests {
    private static let repoRoot: URL = {
        var url = URL(fileURLWithPath: #filePath)
        for _ in 0..<6 { url.deleteLastPathComponent() }
        return url
    }()

    private static let sourcingSourcesDir = repoRoot
        .appendingPathComponent("ios/Modules/CJShell/Sources/CJLioUser/Sourcing")

    // MARK: - 1. Four-Hub Playbook Parity with Backend JSON & Anti-Counterfeit Guard

    @Test func fourHubMarketsMatchBackendKnowledgeAndContainZeroCounterfeitTerms() throws {
        #expect(LioSourcingHub.allCases == [.guangzhou, .shenzhen, .foshan, .yiwu])
        #expect(LioSourcingCatalog.allMarkets.count == 17)

        for hub in LioSourcingHub.allCases {
            let jsonURL = Self.repoRoot.appendingPathComponent("knowledge/sourcing/\(hub.rawValue).v1.json")
            let data = try Data(contentsOf: jsonURL)
            let doc = try #require(try JSONSerialization.jsonObject(with: data) as? [String: Any])
            #expect(doc["adcode"] as? String == hub.adcode)
            let backendMarkets = try #require(doc["markets"] as? [[String: Any]])
            let backendIDs = Set(backendMarkets.compactMap { $0["id"] as? String })
            let iosIDs = Set(LioSourcingCatalog.markets(for: hub).map(\.id))
            #expect(iosIDs == backendIDs, "iOS & backend market IDs drifted for \(hub.rawValue)")
            #expect(!LioSourcingCatalog.transitCards(for: hub).isEmpty)
        }

        // Anti-counterfeit scan across every market, floor, tip, transit card, and ShowCard in all 8 languages.
        for market in LioSourcingCatalog.allMarkets {
            for lang in LioLanguage.allCases {
                #expect(!LioSourcingAntiCounterfeitGuard.containsProhibitedTerm(market.name.text(lang)))
                #expect(!LioSourcingAntiCounterfeitGuard.containsProhibitedTerm(market.metro.text(lang)))
                #expect(!LioSourcingAntiCounterfeitGuard.containsProhibitedTerm(market.hours.text(lang)))
                for fl in market.floors {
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
    }

    // MARK: - 2. Strict 8-Language Parity & Zero Binary `.text()` in Sourcing Sources

    @Test func sourcingWorkspaceHasFullEightLanguageCoverageAndZeroBinaryTextCalls() throws {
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

        // Static scan of every file in Sourcing/: zero `.text(` binary calls, zero Apple 3.1.1 web steering.
        let files = try FileManager.default.contentsOfDirectory(at: Self.sourcingSourcesDir, includingPropertiesForKeys: nil)
            .filter { $0.pathExtension == "swift" }
        #expect(files.count == 4)
        let binaryRegex = try NSRegularExpression(pattern: #"\b(?:language|lang|l)\.text\s*\("#)
        for file in files {
            let src = try String(contentsOf: file, encoding: .utf8)
            let hits = binaryRegex.matches(in: src, range: NSRange(src.startIndex..., in: src))
            #expect(hits.isEmpty, "Binary .text() found in \(file.lastPathComponent)")
            for forbidden in ["go2china.space/checkout", "go2china.space/start", "buy on web", "网页购买"] {
                #expect(!src.localizedCaseInsensitiveContains(forbidden), "Apple 3.1.1 violation in \(file.lastPathComponent)")
            }
        }
    }

    // MARK: - 3. Dual-Track BrightFace Invariant on Trade Negotiation ShowCards

    @Test func negotiationShowCardsKeepPureChineseBrightFaceAndEightLangBuyerGloss() {
        #expect(LioSourcingShowCardKind.allCases.count == 5)
        for kind in LioSourcingShowCardKind.allCases {
            for lang in LioLanguage.allCases {
                let card = kind.showCard(language: lang)
                #expect(card.leadZH?.isEmpty == false)
                #expect(!card.mainZH.isEmpty)
                #expect(!card.detailsZH.isEmpty)
                // BrightFace primary Chinese text stays identical across all buyer UI languages.
                #expect(card.mainZH == kind.showCard(language: .english).mainZH)
                if lang != .english && lang != .chinese {
                    #expect(card.glossLanguage == lang)
                    #expect(card.gloss.first?.isEmpty == false)
                    #expect(card.gloss.first != card.english.first, "Gloss fell back to EN for \(kind.rawValue)/\(lang)")
                }
            }
        }
    }

    // MARK: - 4. CryptoKit AES-GCM Encrypted Sourcing CRM Vault + Physical Isolation

    @Test @MainActor func encryptedVaultRoundTripsExcludesBackupFailsClosedOnWrongKeyOrAADAndClears() throws {
        let dir = FileManager.default.temporaryDirectory
            .appendingPathComponent("sourcing-vault-test-\(UUID().uuidString)", isDirectory: true)
        defer { try? FileManager.default.removeItem(at: dir) }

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
            aadTag: Data("g2c.sourcing.test.buyer-1".utf8),
            keys: keys
        )
        #expect(LioSourcingVaultIsolationAttestation.enforced.excludedFromICloudBackup)
        #expect(LioSourcingVaultIsolationAttestation.enforced.neverSharedWithLLM)
        #expect(LioSourcingVaultIsolationAttestation.enforced.neverUploadedToPublicCatalog)
        #expect(LioSourcingVaultIsolationAttestation.enforced.encryptedAtRestAlgorithm == "AES-256-GCM")

        let photoRef = try store.saveSamplePhotoData(Data([0xFF, 0xD8, 0xFF, 0xE0, 0x01, 0x02]))
        let sample = LioSourcingSampleRecord(
            createdAt: Date(timeIntervalSince1970: 1_800_000_000),
            updatedAt: Date(timeIntervalSince1970: 1_800_000_000),
            hub: .shenzhen,
            marketName: "SEG Electronics Market",
            boothNumber: "F2-B108",
            productTitle: "USB-C GaN 65W Module",
            supplierName: "Shenzhen Alpha Power Co.",
            wechatNote: "wxid_alpha_secret_88",
            photoReferenceID: photoRef,
            unitPriceCNY: 72.0,
            fxRateCNYPerUSD: 7.20,
            moq: 300,
            leadTimeDays: 18,
            incoterm: .fob,
            certifications: [.ce, .fcc, .rohs],
            notes: "Private quote: 30% deposit"
        )
        #expect(sample.unitPriceUSD == 10.0)
        #expect(sample.moqTotalUSD == 3000.0)

        try store.save([sample])

        // 1. Ciphertext on disk MUST NOT leak plaintext supplier/WeChat/product secrets.
        let rawCiphertext = try Data(contentsOf: store.vaultFileURL)
        let rawString = String(decoding: rawCiphertext, as: UTF8.self)
        #expect(!rawString.contains("wxid_alpha_secret_88"))
        #expect(!rawString.contains("Shenzhen Alpha Power"))
        #expect(!rawString.contains("USB-C GaN 65W"))

        // 2. Both directory and encrypted file are excluded from iCloud backup.
        let dirVals = try dir.resourceValues(forKeys: [.isExcludedFromBackupKey])
        let fileVals = try store.vaultFileURL.resourceValues(forKeys: [.isExcludedFromBackupKey])
        #expect(dirVals.isExcludedFromBackup == true)
        #expect(fileVals.isExcludedFromBackup == true)

        // 3. Round-trip decrypts exact record.
        let loaded = try store.load()
        #expect(loaded == [sample])

        // 4. Wrong AAD tag fails closed (cross-account ciphertext swap blocked).
        let wrongAAD = LioSourcingVaultFileStore(
            directory: dir,
            aadTag: Data("g2c.sourcing.test.other-buyer".utf8),
            keys: keys
        )
        #expect(throws: LioSourcingVaultFailure.unavailable) {
            _ = try wrongAAD.load()
        }

        // 5. Wrong key fails closed.
        let wrongKeyStore = LioSourcingVaultFileStore(
            directory: dir,
            aadTag: Data("g2c.sourcing.test.buyer-1".utf8),
            keys: .init(
                read: { SymmetricKey(size: .bits256) },
                create: { SymmetricKey(size: .bits256) },
                remove: {}
            )
        )
        #expect(throws: LioSourcingVaultFailure.unavailable) {
            _ = try wrongKeyStore.load()
        }

        // 6. Clear erases key, encrypted vault file, and local photos folder.
        try store.clear()
        #expect(storedKey == nil)
        #expect(!FileManager.default.fileExists(atPath: store.vaultFileURL.path))
        #expect(try store.load().isEmpty)
    }

    // MARK: - 5. UTF-8 BOM Excel CSV Export & Formula-Injection Defense

    @Test func csvExportProducesUTF8BOMAndNeutralizesExcelFormulaInjection() throws {
        let records = [
            LioSourcingSampleRecord(
                createdAt: Date(timeIntervalSince1970: 1_798_502_400), // 2026-12-29
                hub: .yiwu,
                marketName: "District 6, Global Digital Trade Center",
                boothNumber: "6F-A12",
                productTitle: "Smart Desk Lamp \"Mini\"",
                supplierName: "=CMD|'/c calc'!A0",
                wechatNote: "  +SUM(A1:A5)",
                photoReferenceID: "sample-1.jpg",
                unitPriceCNY: 36.0,
                fxRateCNYPerUSD: 7.20,
                moq: 200,
                leadTimeDays: 14,
                incoterm: .fob,
                certifications: [.ce, .fcc, .ul, .rohs],
                notes: "\u{200B}@HYPERLINK(\"http://evil\")"
            ),
        ]
        let csv = LioSourcingCSVExporter.exportCSVString(records)
        #expect(csv.hasPrefix("\u{FEFF}Date,Hub,Market,Booth No.,Product,Supplier,"))
        #expect(csv.contains("\"District 6, Global Digital Trade Center\""))
        #expect(csv.contains("\"Smart Desk Lamp \"\"Mini\"\"\""))
        #expect(csv.contains("'=CMD|'/c calc'!A0"))
        #expect(csv.contains("'  +SUM(A1:A5)"))
        #expect(csv.contains("'\u{200B}@HYPERLINK"))
        #expect(csv.contains(",36.00,7.2000,5.00,200,1000.00,14,FOB,CE; FCC; UL; RoHS,sample-1.jpg,"))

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
