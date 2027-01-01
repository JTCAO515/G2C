import CJMessageHTTP
import Foundation
import Testing
@testable import CJLioUser

/// Plan C Wave 1 (`WP-01` + `WP-02`) Red Team regression suite covering:
/// - RT-15 (iOS): exact `targetRef`/`sourceID` citation resolution, zero `turnSources.first` fallback, hide unresolved buttons
/// - RT-16 (iOS): full `LioPlaceLookupRegistry` coordinates decoupled from 474 thumbs + hard guard forbidding fallback to saved hotel
/// - RT-17 + EX-04: coexist-render safety & driver `showCards` alongside `answerBlockV2` with role deduplication
/// - RT-22 (iOS): 8-language wire codes (`en, zh, fr, ja, ru, es, ko, de`) for short ambiguous prompts + resend byte preservation
/// - EX-04 + RT-10: StoreKit listener & eSIM card gating + JT Decision #5 `UIBackgroundModes: audio` retention
@MainActor
struct LioRedTeamWP0102RegressionTests {
    private nonisolated static var repoRoot: URL {
        URL(fileURLWithPath: #filePath)
            .deletingLastPathComponent() // CJLioUserTests
            .deletingLastPathComponent() // Tests
            .deletingLastPathComponent() // CJShell
            .deletingLastPathComponent() // Modules
            .deletingLastPathComponent() // ios
            .deletingLastPathComponent() // repo root
    }

    private func makeSourceCard(
        blockID: String = "00000000-0000-0000-0000-000000000101",
        targetRef: String,
        label: String
    ) -> LioV4AnswerBlockV2VerifiedLinkCardBlock {
        LioV4AnswerBlockV2VerifiedLinkCardBlock(
            blockId: blockID,
            evidenceRef: "00000000-0000-0000-0000-000000000201",
            targetRef: targetRef,
            linkScope: .source,
            label: label,
            expiresAt: "2099-12-31T00:00:00Z",
            expiresAtDate: Date(timeIntervalSince1970: 4_102_444_800),
            action: "review_source",
            policyRef: "00000000-0000-0000-0000-000000000202"
        )
    }

    // MARK: - RT-15: Exact targetRef / sourceID resolution, ZERO turnSources.first fallback

    @Test func rt15_verifiedSourceURLMatchesStrictlyByTargetRefOrSourceIDAndNeverFallsBackToFirstSource() throws {
        let beilinRef = "00000000-0000-0000-0000-00000000a001"
        let terracottaRef = "00000000-0000-0000-0000-00000000a002"
        let palaceRef = "00000000-0000-0000-0000-00000000a003"

        let beilinSource = LioSource(
            id: "msg.0",
            title: "Xi'an Beilin Museum",
            url: URL(string: "https://www.beilin-museum.com/"),
            targetRef: beilinRef
        )
        let palaceSource = LioSource(
            id: "msg.1",
            title: "The Palace Museum",
            url: URL(string: "https://www.dpm.org.cn/"),
            sourceID: palaceRef
        )

        // 1. Missing mapping (Terracotta Warriors card when turnSources only has Beilin at index 0) -> MUST return nil!
        let terracottaCard = makeSourceCard(targetRef: terracottaRef, label: "Terracotta Warriors Official")
        #expect(
            LioAnswerBlockV2ActionResolver.verifiedSourceURL(for: terracottaCard, turnSources: [beilinSource, palaceSource]) == nil,
            "RT-15: must never fall back to turnSources.first (Beilin) when Terracotta targetRef is missing"
        )

        // 2. Fuzzy title match WITHOUT matching targetRef/sourceID -> MUST return nil!
        let titleOnlyCard = makeSourceCard(targetRef: "00000000-0000-0000-0000-00000000ffff", label: "Xi'an Beilin Museum")
        #expect(LioAnswerBlockV2ActionResolver.verifiedSourceURL(for: titleOnlyCard, turnSources: [beilinSource]) == nil)

        // 3. Exact targetRef and sourceID match regardless of source order!
        let palaceCard = makeSourceCard(targetRef: palaceRef, label: "Unrelated Label")
        #expect(LioAnswerBlockV2ActionResolver.verifiedSourceURL(for: palaceCard, turnSources: [beilinSource, palaceSource]) == palaceSource.url)
        #expect(LioAnswerBlockV2ActionResolver.verifiedSourceURL(for: palaceCard, turnSources: [palaceSource, beilinSource]) == palaceSource.url)

        // 4. Case-insensitive UUID match works; official S1/S2 server-authorized domains pass, while HTTP / reserved / internal / shortener / IP fail closed.
        let upperBeilinCard = makeSourceCard(targetRef: beilinRef.uppercased(), label: "Beilin")
        #expect(LioAnswerBlockV2ActionResolver.verifiedSourceURL(for: upperBeilinCard, turnSources: [beilinSource]) == beilinSource.url)

        let officialS1S2URLs = [
            "https://www.shanghai.gov.cn/nw12344/20261201/guide.html",
            "https://www.mtr.com.hk/en/customer/services/airport_express_index.html",
            "https://www.hongkongairport.com/en/transport/to-from-airport/airport-express.page",
            "https://www.pumch.cn/international.html",
        ]
        for (idx, rawURL) in officialS1S2URLs.enumerated() {
            let ref = "00000000-0000-0000-0000-00000000c00\(idx)"
            let url = try #require(URL(string: rawURL))
            let source = LioSource(id: "s1-\(idx)", title: "Official \(idx)", url: url, targetRef: ref)
            let card = makeSourceCard(targetRef: ref, label: "Official \(idx)")
            #expect(
                LioAnswerBlockV2ActionResolver.verifiedSourceURL(for: card, turnSources: [beilinSource, source]) == url,
                "RT-15 P1-1: same-turn official source \(rawURL) must not be falsely blocked"
            )
            // Unmatched ref still fails closed even when official source is present at index 0.
            let wrongRefCard = makeSourceCard(targetRef: "00000000-0000-0000-0000-00000000d99\(idx)", label: "Wrong Ref")
            #expect(LioAnswerBlockV2ActionResolver.verifiedSourceURL(for: wrongRefCard, turnSources: [source]) == nil)
        }

        let blockedURLs = [
            "http://www.dpm.org.cn/",
            "https://phishing.invalid/dpm",
            "https://evil.example/dpm",
            "https://example.com/dpm",
            "https://localhost/dpm",
            "https://service.local/dpm",
            "https://127.0.0.1/dpm",
            "https://bit.ly/fake-dpm",
            "https://api.go2china.space/internal",
            "https://user:pass@www.dpm.org.cn/",
        ]
        for rawURL in blockedURLs {
            let badSource = LioSource(id: "bad", title: "Bad", url: URL(string: rawURL), targetRef: palaceRef)
            #expect(
                LioAnswerBlockV2ActionResolver.verifiedSourceURL(for: palaceCard, turnSources: [badSource]) == nil,
                "RT-15: \(rawURL) must be rejected"
            )
        }

        // 5. Conflicting URLs bound to the same targetRef fail closed.
        let conflictingPalace = LioSource(id: "msg.2", title: "Conflict", url: URL(string: "https://weather.com.cn/"), targetRef: palaceRef)
        #expect(LioAnswerBlockV2ActionResolver.verifiedSourceURL(for: palaceCard, turnSources: [palaceSource, conflictingPalace]) == nil)

        // 6. filteringUnresolvedSourceCards hides broken source jump buttons while keeping resolved & officialOnly cards.
        let proseBlock = LioV4AnswerBlockV2Block.prose(.init(
            blockId: "00000000-0000-0000-0000-000000000010",
            runs: [.text("Official booking details.")]
        ))
        let batch = LioV4AnswerBlockV2Batch(
            batchId: "00000000-0000-0000-0000-000000000001",
            viewRef: "00000000-0000-0000-0000-000000000002",
            revision: 1,
            risk: .r1,
            release: .verifiedBatch,
            blocks: [proseBlock, .verifiedLinkCard(terracottaCard), .verifiedLinkCard(palaceCard)],
            projectionId: "00000000-0000-0000-0000-000000000500",
            authorityRef: "00000000-0000-0000-0000-000000000501"
        )
        let filtered = LioAnswerBlockV2ActionResolver.filteringUnresolvedSourceCards(
            in: batch,
            turnSources: [beilinSource, palaceSource]
        )
        #expect(filtered.blocks.count == 2)
        #expect(filtered.blocks.contains(.verifiedLinkCard(palaceCard)))
        #expect(!filtered.blocks.contains(.verifiedLinkCard(terracottaCard)))
    }

    // MARK: - RT-16: Full Place Lookup Decoupled from 474 Thumbs + Forbid Saved Hotel Fallback

    @Test func rt16_thumblessPlaceCoordinatesResolveFromFullRegistryAndUngeocodedDestinationNeverFallsBackToSavedHotel() throws {
        // 1. A place WITHOUT a thumbnail (thumb == nil, NOT in 474 PlaceThumbs) but WITH verified coordinates
        // must still resolve full lat/lng in LioPlaceLookupRegistry & taxiRoute!
        let thumblessWithCoords = try JSONDecoder().decode(
            LioPlace.self,
            from: Data(#"""
                {
                  "id": "pl_dh_mogao_test",
                  "city": "dunhuang",
                  "category": "attraction",
                  "name_zh": "敦煌莫高窟",
                  "name_en": "Mogao Caves",
                  "address_zh": "甘肃省酒泉市敦煌市阳关中路",
                  "lat": 40.0422,
                  "lng": 94.8089,
                  "thumb": null
                }
                """#.utf8)
        )
        let thumblessNoCoords = try JSONDecoder().decode(
            LioPlace.self,
            from: Data(#"""
                {
                  "id": "pl_dh_crescent_lake_test",
                  "city": "dunhuang",
                  "category": "attraction",
                  "name_zh": "鸣沙山月牙泉",
                  "name_en": "Crescent Lake",
                  "lat": null,
                  "lng": null,
                  "thumb": null
                }
                """#.utf8)
        )
        let fullRegistry = LioPlaceLookupRegistry(places: [thumblessWithCoords, thumblessNoCoords])
        #expect(fullRegistry.count == 2)
        #expect(LioPlaceThumbAssetRegistry.bundled.entry(forPlaceID: thumblessWithCoords.id) == nil)
        #expect(LioPlaceLookupRegistry.bundled.count > LioPlaceThumbAssetRegistry.bundled.count)

        let allTools = Set(LioV4AnswerBlockV2Tool.allCases)
        let v2WithCoords = LioV4AnswerBlockV2Place(
            slot: .init(listId: "00000000-0000-0000-0000-000000000004", ordinal: 1, itemRef: "00000000-0000-0000-0000-000000000101"),
            placeRef: LioV4AnswerBlockV2Identity.placeRef(forPlaceID: thumblessWithCoords.id),
            name: "敦煌莫高窟",
            areaLabel: "敦煌",
            media: [],
            actions: [.focus, .navigate]
        )
        let routeWithCoords = try #require(
            LioAnswerBlockV2ActionResolver.taxiRoute(for: v2WithCoords, authorized: allTools, placeRegistry: fullRegistry)
        )
        #expect(routeWithCoords["destination"] == "敦煌莫高窟")
        #expect(routeWithCoords["lat"] == "40.0422")
        #expect(routeWithCoords["lng"] == "94.8089")

        // 2. Saved hotel fixture.
        let savedHotel = LioTaxiPlace(
            nameZH: "北京王府井希尔顿酒店",
            nameEN: "Hilton Beijing Wangfujing",
            addressZH: "王府井东街8号",
            coordinate: .init(latitude: 39.9145, longitude: 116.4135, referenceSystem: .gcj02)
        )

        // 2a. Thumbless place WITH coordinates + saved hotel -> launches directly to Mogao Caves (NOT saved hotel!).
        let targetWithCoords = LioToolRegistry.taxiLaunchTarget(route: routeWithCoords, fallbackHotel: savedHotel)
        #expect(targetWithCoords.destination?.nameZH == "敦煌莫高窟")
        #expect(targetWithCoords.destination?.nameZH != savedHotel.nameZH)
        #expect(!targetWithCoords.opensDestinationPicker)

        // 2b. Un-geocoded explicit destination + saved hotel -> MUST NOT fall back to savedHotel; opens picker with plain name!
        let v2NoCoords = LioV4AnswerBlockV2Place(
            slot: .init(listId: "00000000-0000-0000-0000-000000000004", ordinal: 2, itemRef: "00000000-0000-0000-0000-000000000102"),
            placeRef: LioV4AnswerBlockV2Identity.placeRef(forPlaceID: thumblessNoCoords.id),
            name: "鸣沙山月牙泉",
            areaLabel: "敦煌",
            media: [],
            actions: [.focus, .navigate]
        )
        let routeNoCoords = try #require(
            LioAnswerBlockV2ActionResolver.taxiRoute(for: v2NoCoords, authorized: allTools, placeRegistry: fullRegistry)
        )
        #expect(routeNoCoords["destination"] == "鸣沙山月牙泉")
        #expect(routeNoCoords["lat"] == nil && routeNoCoords["lng"] == nil)

        for hotelOption: LioTaxiPlace? in [savedHotel, nil] {
            let target = LioToolRegistry.taxiLaunchTarget(route: routeNoCoords, fallbackHotel: hotelOption)
            #expect(target.destination == nil, "RT-16: un-geocoded explicit destination must NEVER fall back to saved hotel")
            #expect(target.opensDestinationPicker)
            #expect(target.initialSearch == "鸣沙山月牙泉")
        }

        // 2c. Blank taxi route (no explicit destination parameter) + saved hotel -> preserves My Hotel shortcut!
        let blankTaxiRoute = try #require(LioRoute(tool: .taxi, parameters: [:]))
        let blankTarget = LioToolRegistry.taxiLaunchTarget(route: blankTaxiRoute, fallbackHotel: savedHotel)
        #expect(blankTarget.destination == savedHotel)
        #expect(!blankTarget.opensDestinationPicker)
        #expect(blankTarget.initialSearch.isEmpty)
    }

    // MARK: - RT-17 + EX-04: Coexist Render Safety & Driver showCards alongside AnswerBlock.v2

    @Test func rt17_answerBlockV2CoexistsWithDriverAllergyAskLocalHelpAndStepsWhileDeduplicatingReplacedKinds() throws {
        let driverCard = LioCatalogCard.driver(destinationZH: "故宫博物院", addressZH: "景山前街4号", landmark: "午门", pickupNote: nil)
        let allergyCard = LioCatalogCard.allergyOffer(items: [.peanut, .shellfish])
        let askCard = LioCatalogCard.ask(zh: "请问洗手间在哪里？", gloss: "Where is the restroom?", original: nil)
        let localHelpCard = LioCatalogCard.localHelp(channels: ["拨打 120 急救"], numbers: ["120"])
        let stepsCard = LioCatalogCard.steps(["进站安检", "乘 1 号线"], destinationZH: "天安门东")
        let sourceCard = LioCatalogCard.source(
            title: "Palace Museum",
            url: URL(string: "https://www.dpm.org.cn/")!,
            observedAt: "2027-01-01",
            publisher: "Palace Museum",
            publishedOn: "2027-01-01"
        )

        let v2Link = makeSourceCard(targetRef: "00000000-0000-0000-0000-00000000b001", label: "Palace Museum")
        let batchWithLink = LioV4AnswerBlockV2Batch(
            batchId: "00000000-0000-0000-0000-000000000001",
            viewRef: "00000000-0000-0000-0000-000000000002",
            revision: 1,
            risk: .r1,
            release: .verifiedBatch,
            blocks: [
                .prose(.init(blockId: "00000000-0000-0000-0000-000000000010", runs: [.text("Answer")])),
                .verifiedLinkCard(v2Link),
            ],
            projectionId: "00000000-0000-0000-0000-000000000500",
            authorityRef: "00000000-0000-0000-0000-000000000501"
        )

        let kept = LioAnswerBlockV2ShowCardCoexistence.coexistingShowCards(
            from: [driverCard, allergyCard, askCard, localHelpCard, stepsCard, sourceCard],
            with: batchWithLink
        )
        #expect(kept.contains(driverCard), "RT-17: driver card must never disappear under answerBlockV2")
        #expect(kept.contains(allergyCard), "RT-17 / EX-04: allergy_offer safety card must never disappear under answerBlockV2")
        #expect(kept.contains(askCard), "RT-17 / EX-04: ask card must never disappear under answerBlockV2")
        #expect(kept.contains(localHelpCard), "RT-17 / EX-04: local_help emergency card must never disappear under answerBlockV2")
        #expect(kept.contains(stepsCard), "RT-17 / EX-04: steps card must never disappear under answerBlockV2")
        #expect(!kept.contains(sourceCard), "RT-17: legacy source card should deduplicate when answerBlockV2 already has verifiedLinkCard")

        // Static check: LioHome.swift wires coexistingShowCards into LioCatalogCards inside the answerBlockV2 branch
        // and keeps savePhraseHandler enabled whenever answerBlockV2 != nil even if answerRichOn is false (P1-2).
        let homeURL = Self.repoRoot.appendingPathComponent("ios/Modules/CJShell/Sources/CJLioUser/LioHome.swift")
        let homeSource = try String(contentsOf: homeURL, encoding: .utf8)
        #expect(homeSource.contains("LioAnswerBlockV2ShowCardCoexistence.coexistingShowCards("))
        #expect(homeSource.contains("((answerRichOn || turn.answerBlockV2 != nil) && turn.status == .finished && !turn.showCards.isEmpty)"))

        // P1-2: LioTimelineTurn preserves showCards when richEnabled == false and answerBlockV2 != nil.
        let convID = "lio-dialogue-0123456789abcdef0123456789abcdef"
        let pageJSON = Data("""
            {
              "version": "LIO-timeline.2",
              "conversation_id": "\(convID)",
              "messages": [
                {
                  "message_id": "m-rt17-p1-2",
                  "text": "Take me to the hotel and ask for restroom",
                  "status": "completed",
                  "answer": "Show these cards to the driver and staff.",
                  "sources": [],
                  "rich": {
                    "version": "AnswerBlock.v2",
                    "show": {
                      "version": "cards.1",
                      "cards": [
                        {"kind": "driver", "destination_zh": "北京王府井希尔顿酒店", "address_zh": "王府井东街8号"},
                        {"kind": "ask", "zh": "请问洗手间在哪里？", "gloss": "Where is the restroom?"}
                      ]
                    },
                    "answer_block_v2": {
                      "schema": "AnswerBlock.v2",
                      "batch_id": "00000000-0000-0000-0000-000000000001",
                      "view_ref": "00000000-0000-0000-0000-000000000002",
                      "revision": 1,
                      "risk": "R3",
                      "release": "verified_batch",
                      "projection_id": "00000000-0000-0000-0000-000000000500",
                      "authority_ref": "00000000-0000-0000-0000-000000000501",
                      "blocks": [
                        {
                          "kind": "prose",
                          "block_id": "00000000-0000-0000-0000-000000000010",
                          "runs": [{"type": "text", "text": "Show the driver and ask cards below."}]
                        }
                      ]
                    }
                  }
                }
              ],
              "next_before": null
            }
            """.utf8)
        let decodedPage = try LioTimelineWire.decodePage(pageJSON, for: convID, version: .v2)
        let wireMessage = try #require(decodedPage.messages.first)
        let turnWithRichOff = LioTimelineTurn(wireMessage, richEnabled: false)
        #expect(turnWithRichOff.answerBlockV2 != nil)
        #expect(turnWithRichOff.showCards.count == 2, "P1-2: answerBlockV2 turns must keep showCards even when richEnabled is false")
        let coexistingFromRichOff = LioAnswerBlockV2ShowCardCoexistence.coexistingShowCards(
            from: turnWithRichOff.showCards,
            with: try #require(turnWithRichOff.answerBlockV2)
        )
        #expect(coexistingFromRichOff.count == 2)
    }

    // MARK: - RT-22: 8-Language Wire Transmission for Short Prompts + Resend Byte Preservation

    @Test func rt22_timelineServiceSendsExactWireLocaleForAll8LanguagesAndPreservesResendBytes() async throws {
        actor Capture {
            var sends: [LioTimelineWire.Send] = []
            func append(_ s: LioTimelineWire.Send) { sends.append(s) }
        }
        let capture = Capture()
        let service = LioService.timeline(
            send: { original in
                await capture.append(original)
                return .notSent
            },
            read: { _, _ in
                try LioTimelineWire.decodePage(
                    Data(#"{"version":"LIO-timeline.2","conversation_id":null,"messages":[],"next_before":null}"#.utf8),
                    version: .v2
                )
            },
            destination: .defaultChat,
            scopedVersion: .v2
        )

        let shortPrompts: [(LioLanguage, String)] = [
            (.english, "12306?"),
            (.chinese, "故宫"),
            (.french, "Beijing?"),
            (.japanese, "故宮"),
            (.russian, "12306?"),
            (.spanish, "Alipay?"),
            (.korean, "12306?"),
            (.german, "Beijing?"),
        ]

        for (index, item) in shortPrompts.enumerated() {
            let q = LioQuestion(messageID: "rt22-\(index)", text: item.1, language: item.0)
            for await _ in service.events(q) {}
        }

        // Resend Japanese short prompt ("故宮") -> must reuse exact originalUTF8 bytes unchanged!
        var retryJA = LioQuestion(messageID: "rt22-3", text: "故宮", language: .japanese)
        retryJA.isResend = true
        for await _ in service.events(retryJA) {}

        let recorded = await capture.sends
        #expect(recorded.count == 9)
        for (index, item) in shortPrompts.enumerated() {
            let obj = try #require(JSONSerialization.jsonObject(with: recorded[index].originalUTF8) as? [String: Any])
            #expect(
                obj["locale"] as? String == item.0.wireCode,
                "RT-22: expected locale \(item.0.wireCode) for \(item.1), got \(String(describing: obj["locale"]))"
            )
        }
        #expect(recorded[8].originalUTF8 == recorded[3].originalUTF8, "Resend must reuse exact originalUTF8 bytes")
    }

    // MARK: - EX-04 + RT-10 + JT Decision #5 Compliance Gates

    @Test func ex04_esimCardStoreKitListenersAndAudioBackgroundModePolicyAreEnforced() throws {
        let allTools = Set(LioV4AnswerBlockV2Tool.allCases)
        let esimCard = LioV4AnswerBlockV2CommerceActionCardBlock(
            blockId: "00000000-0000-0000-0000-00000000e001",
            category: .connectivity,
            offerRef: "00000000-0000-0000-0000-00000000e002",
            targetRef: "00000000-0000-0000-0000-00000000e003",
            partner: true,
            seller: "Airalo",
            mor: "Airalo",
            cancellationRef: "00000000-0000-0000-0000-00000000e004",
            suitability: .verified,
            expiresAt: "2099-12-31T00:00:00Z",
            expiresAtDate: Date(timeIntervalSince1970: 4_102_444_800),
            action: "review_partner",
            policyRef: "00000000-0000-0000-0000-00000000e005"
        )
        #expect(LioAnswerBlockV2ActionResolver.partnerDestination(for: esimCard, authorized: allTools, showsESIM: false) == .unavailable)
        #expect(LioAnswerBlockV2ActionResolver.partnerDestination(for: esimCard, authorized: allTools, showsESIM: true) == .openESIMStore)

        // App Store v1.0 Info.plist dictionary gates eSIM off.
        let appStoreInfo: [String: Any] = ["G2CAppStoreRelease": true, "G2CCommerceESIMEnabled": "NO"]
        let esimAllowedInAppStore = LioAppStoreReleaseFeature.showsESIMToolkitEntry(info: appStoreInfo, hasLivePlans: false)
        #expect(!esimAllowedInAppStore)
        #expect(LioAnswerBlockV2ActionResolver.partnerDestination(for: esimCard, authorized: allTools, showsESIM: esimAllowedInAppStore) == .unavailable)

        // Static gates: CJProbeApp.swift and DemoBetaApp.swift gate StoreKit listener/sync with showsTripPassStore().
        let probeSource = try String(contentsOf: Self.repoRoot.appendingPathComponent("ios/App/CJProbeApp.swift"), encoding: .utf8)
        let betaSource = try String(contentsOf: Self.repoRoot.appendingPathComponent("ios/App/DemoBetaApp.swift"), encoding: .utf8)
        #expect(probeSource.contains("if LioAppStoreReleaseFeature.showsTripPassStore()"))
        #expect(betaSource.contains("if LioAppStoreReleaseFeature.showsTripPassStore()"))

        // JT Decision #5 redline: Info.plist MUST retain UIBackgroundModes: audio (for Wave 2 20-city GPS audio guide + Wave 3 Call Lio).
        let plistSource = try String(contentsOf: Self.repoRoot.appendingPathComponent("ios/App/Info.plist"), encoding: .utf8)
        #expect(plistSource.contains("<key>UIBackgroundModes</key>"))
        #expect(plistSource.contains("<string>audio</string>"))

        // P0-2: LioPrivacyView & PublicInformation propagate active AI processing region; P1-3: save-failed alert lives inside LioAIOptInConsentSheet.
        let privacyViewSource = try String(contentsOf: Self.repoRoot.appendingPathComponent("ios/Modules/CJShell/Sources/CJLioUser/LioPrivacyView.swift"), encoding: .utf8)
        #expect(privacyViewSource.contains("LioConsentCopy.aiOnDetail(language, region: consent.activeRegion)"))
        #expect(privacyViewSource.contains("LioConsentCopy.turnOffConfirm(language, region: consent.activeRegion)"))
        #expect(privacyViewSource.contains("LioConsentCopy.turnOnConfirm(language, region: consent.activeRegion)"))

        let publicInfoSource = try String(contentsOf: Self.repoRoot.appendingPathComponent("ios/Modules/CJShell/Sources/CJShell/PublicInformation.swift"), encoding: .utf8)
        #expect(publicInfoSource.contains("@Environment(\\.lioAIProcessingRegion)"))
        #expect(publicInfoSource.contains("aiRegion: aiRegion ?? environmentAIRegion"))

        let consentSource = try String(contentsOf: Self.repoRoot.appendingPathComponent("ios/Modules/CJShell/Sources/CJLioUser/LioConsent.swift"), encoding: .utf8)
        #expect(consentSource.contains("isPresented: $saveFailed"))
    }
}
