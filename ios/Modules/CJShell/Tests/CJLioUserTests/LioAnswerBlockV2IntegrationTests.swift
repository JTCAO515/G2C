import CJMessageHTTP
import Foundation
import Testing
@testable import CJLioUser

/// Build 109 WS-3 — iOS `AnswerBlock.v2` Native Integration, 474 `PlaceThumbs` Deterministic Binding,
/// 22-Tool Authorization Matrix, Default Chat Flow Cutover & Expiry Degradation Tests.
@MainActor
struct LioAnswerBlockV2IntegrationTests {
    private nonisolated static var repoRoot: URL {
        URL(fileURLWithPath: #filePath)
            .deletingLastPathComponent() // CJLioUserTests
            .deletingLastPathComponent() // Tests
            .deletingLastPathComponent() // CJShell
            .deletingLastPathComponent() // Modules
            .deletingLastPathComponent() // ios
            .deletingLastPathComponent() // repo root
    }

    // MARK: - 1. 474 PlaceThumbs Deterministic Binding & Zero-Misbinding Gate

    @Test func placeThumbAssetRegistryBindsAll474BundledPhotosDeterministicallyWithZeroMisbinding() throws {
        let registry = LioPlaceThumbAssetRegistry.bundled
        #expect(registry.count == 474, "Must deterministically bind all 474 PlaceThumbs assets")

        var seenPlaceIDs = Set<String>()
        var seenAssetRefs = Set<String>()
        var seenJPGs = Set<String>()

        for entry in registry.entries {
            #expect(seenPlaceIDs.insert(entry.placeID).inserted)
            #expect(seenAssetRefs.insert(entry.assetRef).inserted)
            #expect(seenJPGs.insert(entry.jpgFilename).inserted)
            #expect(entry.jpgFilename == "\(entry.placeID)_thumb.jpg")
            #expect(entry.fileURL.isFileURL)
            #expect(FileManager.default.fileExists(atPath: entry.fileURL.path))
            #expect(registry.entry(forAssetRef: entry.assetRef) == entry)
            #expect(registry.entry(forPlaceRef: entry.placeRef) == entry)
        }

        // Cross-place misbinding guard: Palace Museum's assetRef MUST NOT resolve for Jingshan Park!
        let gugong = try #require(registry.entry(forPlaceID: "pl_bj_gugong"))
        let jingshan = try #require(registry.entry(forPlaceID: "pl_bj_jingshan"))
        let gugongMedia = LioV4AnswerBlockV2Media(
            creditRef: gugong.creditRef,
            label: .illustration,
            assetRef: gugong.assetRef
        )
        #expect(registry.resolvedThumbnailURL(for: gugongMedia, placeRef: gugong.placeRef) == gugong.fileURL)
        #expect(registry.resolvedThumbnailURL(for: gugongMedia, placeRef: jingshan.placeRef) == nil)

        // Unknown / missing asset_ref gracefully returns nil (editorial placeholder, never guesses an external URL).
        let unknownMedia = LioV4AnswerBlockV2Media(
            creditRef: "00000000-0000-0000-0000-000000000999",
            label: .illustration,
            assetRef: "00000000-0000-0000-0000-000000000998"
        )
        #expect(registry.resolvedThumbnailURL(for: unknownMedia, placeRef: gugong.placeRef) == nil)
    }

    // MARK: - 2. 22 Registered Tools Authorization Matrix Gate

    @Test func all22RegisteredToolsRouteCleanlyAndUnauthorizedOrUnknownToolsFailClosed() throws {
        #expect(LioAnswerBlockV2ToolRouter.registeredTools.count == 22)
        let allLioTools = Set(LioToolRegistry.entries.map(\.tool))
        #expect(allLioTools.count == 22)

        let fullAuthorized = LioAnswerBlockV2ToolRouter.authorizedTools(
            routable: allLioTools,
            allowsAIProcessing: true,
            allowsLocation: true
        )
        #expect(fullAuthorized.count == 22)

        for tool in LioV4AnswerBlockV2Tool.allCases {
            let entry = LioV4AnswerBlockV2ToolEntry(tool: tool, parametersRef: nil)
            let route = LioAnswerBlockV2ToolRouter.route(for: entry, authorized: fullAuthorized)
            #expect(route != nil, "Registered tool \(tool.rawValue) must produce a valid LioRoute")
            #expect(route?.tool.rawValue == tool.rawValue)
        }

        // AI processing disabled blocks translation, face-to-face, menu-order, and scan fail-closed.
        let noAI = LioAnswerBlockV2ToolRouter.authorizedTools(
            routable: allLioTools,
            allowsAIProcessing: false,
            allowsLocation: true
        )
        for restricted in [LioV4AnswerBlockV2Tool.translation, .faceToFace, .menuOrder, .scan] {
            #expect(!noAI.contains(restricted))
            #expect(LioAnswerBlockV2ToolRouter.route(for: .init(tool: restricted, parametersRef: nil), authorized: noAI) == nil)
        }

        // Location consent disabled blocks nearby & convenience fail-closed.
        let noLoc = LioAnswerBlockV2ToolRouter.authorizedTools(
            routable: allLioTools,
            allowsAIProcessing: true,
            allowsLocation: false
        )
        for restricted in [LioV4AnswerBlockV2Tool.nearby, .convenience] {
            #expect(!noLoc.contains(restricted))
            #expect(LioAnswerBlockV2ToolRouter.route(for: .init(tool: restricted, parametersRef: nil), authorized: noLoc) == nil)
        }

        // Unregistered tool IDs (e.g. "esim", "external-pay") fail closed.
        #expect(LioAnswerBlockV2ToolRouter.route(rawToolID: "esim", authorized: fullAuthorized) == nil)
        #expect(LioAnswerBlockV2ToolRouter.route(rawToolID: "external-pay", authorized: fullAuthorized) == nil)
    }

    // MARK: - 3. Default Chat Flow Circuit-Breaker Cutover & Conversation Fusion

    @Test func defaultChatHostCutOverFromV1SignedTimelineToV2AnswerBlockV2AndConversationMergesRichAndPlainTurns() async throws {
        // Static guard: DevelopmentTripHost default chat must no longer route through legacy v1 `signedTimeline`.
        let hostURL = Self.repoRoot.appendingPathComponent("ios/App/DevelopmentTripHost.swift")
        let hostSource = try String(contentsOf: hostURL, encoding: .utf8)
        #expect(hostSource.contains("LioService.signedDefaultChat("))
        #expect(!hostSource.contains("let lioService = LioService.signedTimeline("))

        // Conversation seamlessly displays both historical plain-text turns and AnswerBlock.v2 rich turns.
        let gugong = try #require(LioPlaceThumbAssetRegistry.bundled.entry(forPlaceID: "pl_bj_gugong"))
        let futureDate = Date(timeIntervalSince1970: 4_102_444_800) // 2099-12-31
        let batch = LioV4AnswerBlockV2Batch(
            batchId: "00000000-0000-0000-0000-000000000001",
            viewRef: "00000000-0000-0000-0000-000000000002",
            revision: 1,
            risk: .r3,
            release: .verifiedBatch,
            blocks: [
                .prose(.init(
                    blockId: "00000000-0000-0000-0000-000000000010",
                    runs: [.text("建议优先游览"), .entity(label: "故宫博物院", slot: .init(
                        listId: "00000000-0000-0000-0000-000000000004",
                        ordinal: 1,
                        itemRef: "00000000-0000-0000-0000-000000000101"
                    ))]
                )),
                .placeCard(.init(
                    blockId: "00000000-0000-0000-0000-000000000011",
                    place: .init(
                        slot: .init(
                            listId: "00000000-0000-0000-0000-000000000004",
                            ordinal: 1,
                            itemRef: "00000000-0000-0000-0000-000000000101"
                        ),
                        placeRef: gugong.placeRef,
                        name: "故宫博物院",
                        areaLabel: "北京 · 东城区",
                        media: [.init(creditRef: gugong.creditRef, label: .illustration, assetRef: gugong.assetRef)],
                        actions: [.focus, .proposeStop, .showDriver]
                    )
                )),
                .toolActionStrip(.init(
                    blockId: "00000000-0000-0000-0000-000000000012",
                    entries: [.init(tool: .attractionBooking, parametersRef: nil)]
                )),
                .verifiedLinkCard(.init(
                    blockId: "00000000-0000-0000-0000-000000000013",
                    evidenceRef: "00000000-0000-0000-0000-000000000201",
                    targetRef: LioV4AnswerBlockV2Identity.officialVenueTargetRef(venueID: "beijing.palace-museum"),
                    linkScope: .officialOnly,
                    label: "故宫博物院官方渠道",
                    expiresAt: "2099-12-31T00:00:00Z",
                    expiresAtDate: futureDate,
                    policyRef: "00000000-0000-0000-0000-000000000202"
                )),
            ],
            projectionId: "00000000-0000-0000-0000-000000000500",
            authorityRef: "00000000-0000-0000-0000-000000000501"
        )

        // Plain-text historical message + AnswerBlock.v2 live turn coexist in LioConversation.
        let histMessage = LioTimelineWire.Message(
            id: "hist-plain-1",
            question: "Hello",
            answer: "Plain historical answer.",
            state: .completed,
            activity: nil,
            sources: [],
            trip: nil,
            memoryTags: []
        )
        let seedPage = LioTimelinePage(
            turns: [LioTimelineTurn(histMessage, richEnabled: false)],
            nextBefore: nil,
            conversationID: "lio-dialogue-aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
        )

        let service = LioService(
            updates: { _ in
                AsyncStream { cont in
                    cont.yield(.snapshot(seedPage))
                    cont.finish()
                }
            },
            events: { _ in
                AsyncStream { cont in
                    cont.yield(.answerBlockV2(batch))
                    cont.yield(.finished)
                    cont.finish()
                }
            }
        )

        let conversation = LioConversation(service: service)
        await conversation.refreshTimeline()
        #expect(conversation.turns.count == 1)
        #expect(conversation.turns[0].answerBlockV2 == nil)
        #expect(conversation.turns[0].answer == "Plain historical answer.")

        #expect(conversation.send("故宫怎么预约？", language: .chinese))
        let pending = try #require(conversation.pending)
        await conversation.receive(pending)
        #expect(conversation.turns.count == 2)
        #expect(conversation.turns[1].status == .finished)
        #expect(conversation.turns[1].answerBlockV2 == batch)
        #expect(conversation.turns[1].answer == "建议优先游览故宫博物院")

        // Verify v4 SSE wire event adapter produces `.answerBlockV2` and blocks tombstones!
        let tombstone = try LioV4TurnWireEvent(turnId: "t1", seq: 1, eventType: .verifiedBlock, tombstone: true, payload: nil)
        #expect(LioService.v4Event(from: tombstone) == nil)
    }

    @Test func presentationDegradesExpiredCommerceOfferToNoticeWithoutShowingStalePrice() {
        let now = Date(timeIntervalSince1970: 1_800_000_000)
        let expiredAt = now.addingTimeInterval(-3600)
        let expiredCommerce = LioV4AnswerBlockV2Block.commerceActionCard(.init(
            blockId: "00000000-0000-0000-0000-000000000099",
            category: .hotel,
            offerRef: "00000000-0000-0000-0000-000000000091",
            targetRef: "00000000-0000-0000-0000-000000000092",
            seller: "示例酒店",
            mor: "示例收款方",
            cancellationRef: "00000000-0000-0000-0000-000000000093",
            suitability: .verified,
            expiresAt: "2020-01-01T00:00:00Z",
            expiresAtDate: expiredAt,
            policyRef: "00000000-0000-0000-0000-000000000094"
        ))
        let batch = LioV4AnswerBlockV2Batch(
            batchId: "00000000-0000-0000-0000-000000000001",
            viewRef: "00000000-0000-0000-0000-000000000002",
            revision: 1,
            risk: .r3,
            release: .verifiedBatch,
            blocks: [expiredCommerce],
            projectionId: "00000000-0000-0000-0000-000000000500",
            authorityRef: "00000000-0000-0000-0000-000000000501"
        )
        let presentation = LioAnswerBlockV2Presentation(
            batch: batch,
            language: .chinese,
            now: now,
            routableTools: Set(LioToolRegistry.entries.map(\.tool))
        )
        #expect(presentation.blocks.count == 1)
        if case .prose(let prose) = presentation.blocks[0] {
            #expect(prose.plainText.contains("已过期"))
        } else {
            Issue.record("Expired commerce card must degrade to prose expiry notice")
        }
    }

    @Test func p1_4_locationConsentDisabledHidesNearbyAndConvenienceToolsAndLioHomePropagatesAllowsLocation() throws {
        let allRoutable = Set(LioToolRegistry.entries.map(\.tool))
        let strip = LioV4AnswerBlockV2Block.toolActionStrip(.init(
            blockId: "00000000-0000-0000-0000-000000000701",
            entries: [
                .init(tool: .nearby, parametersRef: nil),
                .init(tool: .convenience, parametersRef: nil),
                .init(tool: .metroGuide, parametersRef: nil),
            ]
        ))
        let batch = LioV4AnswerBlockV2Batch(
            batchId: "00000000-0000-0000-0000-000000000702",
            viewRef: "00000000-0000-0000-0000-000000000703",
            revision: 1,
            risk: .r1,
            release: .progressive,
            blocks: [strip],
            projectionId: "00000000-0000-0000-0000-000000000500",
            authorityRef: "00000000-0000-0000-0000-000000000501"
        )
        let denied = LioAnswerBlockV2Presentation(
            batch: batch,
            language: .english,
            routableTools: allRoutable,
            allowsAIProcessing: true,
            allowsLocation: false
        )
        #expect(!denied.authorizedTools.contains(.nearby))
        #expect(!denied.authorizedTools.contains(.convenience))
        #expect(denied.authorizedTools.contains(.metroGuide))
        #expect(denied.executableRoute(for: .init(tool: .nearby, parametersRef: nil)) == nil)
        #expect(denied.executableRoute(for: .init(tool: .convenience, parametersRef: nil)) == nil)
        #expect(denied.executableRoute(for: .init(tool: .metroGuide, parametersRef: nil)) != nil)

        // Verify LioHome.swift wires `allowsLocation` through LioTurnRowCoreProps, chatRoutableTools, and LioAnswerBlockV2BatchView.
        let homeURL = URL(fileURLWithPath: #filePath)
            .deletingLastPathComponent()
            .deletingLastPathComponent()
            .deletingLastPathComponent()
            .appendingPathComponent("Sources/CJLioUser/LioHome.swift")
        let homeSource = try String(contentsOf: homeURL, encoding: .utf8)
        #expect(homeSource.contains("allowsLocation: locationConsent?.allowed ?? true"))
        #expect(homeSource.contains("allowsLocation: core.allowsLocation"))
        #expect(homeSource.contains("requiresLocationConsent"))
    }

    @Test func p2_3_consecutiveProgressiveThenVerifiedAnswerBlockV2UpdatesTurnAnswerSummary() async throws {
        let progressive = LioV4AnswerBlockV2Batch(
            batchId: "00000000-0000-0000-0000-000000000801",
            viewRef: "00000000-0000-0000-0000-000000000802",
            revision: 1,
            risk: .r1,
            release: .progressive,
            blocks: [.prose(.init(blockId: "00000000-0000-0000-0000-000000000810", runs: [.text("初步检索中")]))],
            projectionId: "00000000-0000-0000-0000-000000000500",
            authorityRef: "00000000-0000-0000-0000-000000000501"
        )
        let verified = LioV4AnswerBlockV2Batch(
            batchId: "00000000-0000-0000-0000-000000000803",
            viewRef: "00000000-0000-0000-0000-000000000802",
            revision: 2,
            risk: .r2,
            release: .verifiedBatch,
            blocks: [.prose(.init(blockId: "00000000-0000-0000-0000-000000000811", runs: [.text("故宫需提前通过官方渠道预约")]))],
            projectionId: "00000000-0000-0000-0000-000000000500",
            authorityRef: "00000000-0000-0000-0000-000000000501"
        )
        let service = LioService(events: { _ in
            AsyncStream { cont in
                cont.yield(.answerBlockV2(progressive))
                cont.yield(.answerBlockV2(verified))
                cont.yield(.finished)
                cont.finish()
            }
        })
        let conversation = LioConversation(service: service)
        #expect(conversation.send("故宫怎么预约", language: .chinese))
        let pending = try #require(conversation.pending)
        await conversation.receive(pending)
        #expect(conversation.turns.count == 1)
        #expect(conversation.turns[0].answerBlockV2 == verified)
        #expect(conversation.turns[0].answer == "故宫需提前通过官方渠道预约")
    }

    @Test func primaryMediaFallsBackToBundledPlaceRefWhenMediaEmptyWhileBlockingCrossPlaceMisbinding() throws {
        let registry = LioPlaceThumbAssetRegistry.bundled
        #expect(registry.count == 474)
        let slot = LioV4AnswerBlockV2Slot(
            listId: "00000000-0000-0000-0000-000000000004",
            ordinal: 1,
            itemRef: "00000000-0000-0000-0000-000000000101"
        )

        // All 474 places resolve cleanly via byPlaceRef when server omits `media: []`.
        for entry in registry.entries {
            let emptyMediaPlace = LioV4AnswerBlockV2Place(
                slot: slot,
                placeRef: entry.placeRef,
                name: entry.place.nameZH,
                areaLabel: entry.place.city ?? entry.place.nameEN,
                media: [],
                actions: [.focus]
            )
            let resolved = try #require(registry.primaryMedia(for: emptyMediaPlace))
            #expect(resolved.url == entry.fileURL)
            #expect(resolved.label == LioV4AnswerBlockV2MediaLabel.illustration)
        }

        // Unknown placeRef still returns nil (never fabricates an external URL).
        let unknownPlace = LioV4AnswerBlockV2Place(
            slot: slot,
            placeRef: "00000000-0000-0000-0000-000000000999",
            name: "未知地点",
            areaLabel: "北京",
            media: [],
            actions: [.focus]
        )
        #expect(registry.primaryMedia(for: unknownPlace) == nil)

        // Explicit mismatched assetRef MUST NOT silently misbind another place's image.
        let gugong = try #require(registry.entry(forPlaceID: "pl_bj_gugong"))
        let jingshan = try #require(registry.entry(forPlaceID: "pl_bj_jingshan"))
        let mismatchedPlace = LioV4AnswerBlockV2Place(
            slot: slot,
            placeRef: jingshan.placeRef,
            name: "景山公园",
            areaLabel: "北京 · 西城区",
            media: [.init(creditRef: gugong.creditRef, label: .licensedPhoto, assetRef: gugong.assetRef)],
            actions: [.focus]
        )
        #expect(registry.primaryMedia(for: mismatchedPlace) == nil)
    }
}
