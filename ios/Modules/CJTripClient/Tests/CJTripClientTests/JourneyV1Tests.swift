import Foundation
import Testing
@testable import CJTripClient

/// JOURNEY@1 (contracts/journey/V1.md) as the server's `journey_wire` and `WriteResult.wire()` write it.
struct JourneyV1Tests {
    private func content() throws -> (text: String, hash: String) {
        let input = try RichStructuredTripTests().frozenCanonicalContent("matched")
        return (String(decoding: input, as: UTF8.self), try RichStructuredTripDocument.decode(input).contentSHA256)
    }

    private func snapshotJSON(hash: String? = nil, extra: String = "", wishes: String? = nil) throws -> Data {
        let (text, real) = try content()
        let wishList = wishes ?? #"[{"wish_id":"w-1","text":"颐和园","place":null,"note":null,"origin":"user","added_at":"2026-12-09T03:00:00Z","color":"blue"}]"#
        return Data(("""
        {"version":"journey.1"\(extra),
         "journey":{"journey_id":"j-1","state":"active","origin":"auto","created_at":"2026-12-09T03:00:00Z","last_active_at":"2026-12-09T04:00:00Z"},
         "trip":{"trip_id":"trip-j-1","version":7,"content_sha256":"\(hash ?? real)","content":\(text),
                 "origins":{"a":"lio","b":"user","c":"robot"}},
         "facts":{"needs_version":3,"fields":{"party_size":{"state":"known","value":2}}},
         "wishes":\(wishList),
         "proposals":[{"proposal_ref":"p-1","base_version":7,"expires_at":"2026-12-10T03:00:00Z","summary":"加一项",
                       "ops":[{"op":0,"diff":[{"op":0,"kind":"wish_add","item":"w-2","before":null,
                               "after":{"wish":"w-2","text":"x","day":null},"marks":["user","sparkle"]}],"depends_on":[]},
                              {"op":1,"diff":[],"depends_on":[0]}]}]}
        """).utf8)
    }

    @Test func noJourneyIsEmptyAndNeverCreatesOne() throws {
        let value = try JourneyV1.snapshot(Data(#"{"version":"journey.1","journey":null,"trip":null,"facts":null,"wishes":[],"proposals":[]}"#.utf8))
        #expect(value.journey == nil && value.trip == nil && value.facts == nil && value.wishes.isEmpty && value.proposals.isEmpty)
    }

    @Test func fullReadKeepsTheTripBytesAndToleratesUnknownFieldsAndEnums() throws {
        let value = try JourneyV1.snapshot(snapshotJSON(extra: #","shared_with":[]"#))
        #expect(value.journey == JourneyV1.Journey(journeyID: "j-1", state: "active", origin: .auto,
                                                   createdAt: "2026-12-09T03:00:00Z", lastActiveAt: "2026-12-09T04:00:00Z"))
        let trip = try #require(value.trip)
        #expect(trip.tripID == "trip-j-1" && trip.version == 7)
        #expect(trip.content.originalUTF8 == (try RichStructuredTripTests().frozenCanonicalContent("matched")))
        #expect(trip.origin(of: "a") == .lio && trip.origin(of: "b") == .user)
        #expect(trip.origin(of: "c") == .user && trip.origin(of: "missing") == .user)   // unknown or unrecorded: the traveler's
        #expect(value.facts?.needsVersion == 3)
        #expect(String(decoding: try #require(value.facts).fieldsJSON, as: UTF8.self) == #"{"party_size":{"state":"known","value":2}}"#)
        #expect(value.wishes.map(\.wishID) == ["w-1"] && value.wishes[0].placeJSON == nil && value.wishes[0].origin == .user)
        let proposal = try #require(value.proposals.first)
        #expect(proposal.ops.map(\.dependsOn) == [[], [0]])
        #expect(proposal.ops[0].diff[0].marks == ["user", "sparkle"] && proposal.ops[0].diff[0].kind == "wish_add")
    }

    @Test func oneUnreadableWishIsLeftOutNotThePage() throws {
        let wishes = #"[{"wish_id":"w-1","text":"颐和园","place":null,"note":null,"origin":"user","added_at":"2026-12-09T03:00:00Z"},{"wish_id":"w-2","text":"x","origin":"user","added_at":"yesterday"}]"#
        #expect(try JourneyV1.snapshot(snapshotJSON(wishes: wishes)).wishes.map(\.wishID) == ["w-1"])
    }

    @Test func oneUnreadableProposalIsLeftOutAndAnOddOriginIsTheTravelers() throws {
        var text = String(decoding: try snapshotJSON(), as: UTF8.self)
        text = text.replacingOccurrences(of: #""proposals":["#, with: #""proposals":[{"proposal_ref":"p-0","ops":"none"},"#)
        text = text.replacingOccurrences(of: #""c":"robot""#, with: #""c":7"#)
        let value = try JourneyV1.snapshot(Data(text.utf8))
        #expect(value.proposals.map(\.proposalRef) == ["p-1"])
        #expect(try #require(value.trip).origin(of: "c") == .user)
    }

    @Test func aTripWhoseBytesDoNotMatchItsHashFailsTheRead() throws {
        #expect(throws: Error.self) { try JourneyV1.snapshot(snapshotJSON(hash: String(repeating: "0", count: 64))) }
        let wrongVersion = String(decoding: try snapshotJSON(), as: UTF8.self).replacingOccurrences(of: "journey.1", with: "journey.2")
        #expect(throws: Error.self) { try JourneyV1.snapshot(Data(wrongVersion.utf8)) }
        #expect(throws: Error.self) { try JourneyV1.snapshot(Data(#"{"version":"journey.1","version":"journey.1","journey":null}"#.utf8)) }
    }

    @Test func writeResultsReadEveryStateAndTreatTheUnknownAsUnknown() throws {
        let saved = try JourneyV1.writeResult(Data(#"{"action_id":"app-1","state":"saved","reason":null,"trip":{"trip_id":"trip-j-1","version":8,"content_sha256":"\#(String(repeating: "a", count: 64))"},"needs_version":null,"diff":[{"op":0,"kind":"move_item","item":"a","before":{"day":1,"time":null,"name":"长城"},"after":{"day":3,"time":null,"name":"长城"},"time_cleared":true,"marks":[]}],"summary":"挪到第 3 天"}"#.utf8))
        #expect(saved.state == .saved && saved.trip?.version == 8 && saved.diff[0].timeCleared && saved.summary == "挪到第 3 天")
        let unknown = try JourneyV1.writeResult(Data(#"{"action_id":"app-1","state":"queued","reason":null,"trip":null,"needs_version":null,"diff":[],"summary":""}"#.utf8))
        #expect(unknown.state == .unknown)
        let refused = try JourneyV1.writeResult(Data(#"{"action_id":"app-1","state":"not_saved","reason":"glacier","trip":null,"needs_version":null,"diff":[],"summary":""}"#.utf8))
        #expect(refused.reason == .other("glacier"))
        let stale = try JourneyV1.writeResult(Data(#"{"action_id":"app-1","state":"not_saved","reason":"stale","trip":null,"needs_version":null,"diff":[],"summary":""}"#.utf8))
        #expect(stale.reason == .stale)
        // Only a refused confirmation has no action id.
        #expect(throws: Error.self) { try JourneyV1.writeResult(Data(#"{"action_id":null,"state":"saved","reason":null,"trip":null,"needs_version":null,"diff":[],"summary":""}"#.utf8)) }
    }

    @Test func confirmationIsIssuedOrRefused() throws {
        let issued = try JourneyV1.confirmation(Data(#"{"confirmation":"jc1.abc","expires_at":"2026-12-10T03:00:00Z","diff":[]}"#.utf8))
        #expect(issued == .issued(.init(reference: "jc1.abc", expiresAt: "2026-12-10T03:00:00Z", diff: [])))
        let refused = try JourneyV1.confirmation(Data(#"{"action_id":null,"state":"not_saved","reason":"expired","trip":null,"needs_version":null,"diff":[],"summary":""}"#.utf8))
        guard case .refused(let result) = refused else { Issue.record("refusal expected"); return }
        #expect(result.reason == .expired && result.actionID == nil)
        #expect(JourneyV1.failure(Data(#"{"failure":"dependency_missing"}"#.utf8)) == "dependency_missing")
        #expect(JourneyV1.failure(Data("<html>".utf8)) == nil)
        #expect(JourneyV1.failureCode(Data(#"{"failure":"unknown_action"}"#.utf8)) == .unknownAction)
        #expect(JourneyV1.failureCode(Data(#"{"failure":"busy"}"#.utf8)) == .busy)
        #expect(JourneyV1.failureCode(Data(#"{"failure":"unavailable"}"#.utf8)) == .other)
    }

    @Test func opsBodyCarriesExactlyTheContractsFields() throws {
        let body = try JourneyV1.opsBody(actionID: "app-1", journeyID: "j-1", tripID: "trip-j-1", expectedVersion: 7,
                                         expectedNeedsVersion: 3, ops: [.moveItem("a", toDay: 3), .setTime("b", start: nil)])
        #expect(String(decoding: body, as: UTF8.self) ==
                #"{"client_action_id":"app-1","expected_version":7,"journey_id":"j-1","ops":[{"item":"a","op":"move_item","to_day":3},{"item":"b","op":"set_time","start":null}],"trip_id":"trip-j-1"}"#)
        let facts = try JourneyV1.opsBody(actionID: "app-2", journeyID: "j-1", tripID: nil, expectedVersion: 0,
                                          expectedNeedsVersion: 0, ops: [.setFact("party_size", .object(["state": .string("known"), "value": .int(3)]))])
        #expect(String(decoding: facts, as: UTF8.self) ==
                #"{"client_action_id":"app-2","expected_needs_version":0,"expected_version":0,"journey_id":"j-1","ops":[{"field":"party_size","op":"set_fact","value":{"state":"known","value":3}}],"trip_id":null}"#)
        #expect(throws: Error.self) {   // a facts step needs the NEEDS version
            try JourneyV1.opsBody(actionID: "app-3", journeyID: "j-1", tripID: nil, expectedVersion: 0,
                                  expectedNeedsVersion: nil, ops: [.fixedItemRemove("hotel-1")])
        }
        #expect(throws: Error.self) {   // App ids start with app-
            try JourneyV1.opsBody(actionID: "trip-ops-x", journeyID: "j-1", tripID: nil, expectedVersion: 0,
                                  expectedNeedsVersion: nil, ops: [.wishAdd("x")])
        }
        #expect(throws: Error.self) {
            try JourneyV1.opsBody(actionID: "app-4", journeyID: "j-1", tripID: nil, expectedVersion: 0,
                                  expectedNeedsVersion: nil, ops: [])
        }
        #expect(JourneyV1.newActionID().hasPrefix("app-"))
    }

    @Test func otherBodiesAndPassThroughValues() throws {
        #expect(String(decoding: try JourneyV1.confirmationBody(journeyID: "j", proposalRef: "p", opIDs: nil), as: UTF8.self) ==
                #"{"journey_id":"j","proposal_ref":"p"}"#)
        #expect(String(decoding: try JourneyV1.acceptBody(actionID: "app-1", journeyID: "j", proposalRef: "p", opIDs: [0, 1], confirmation: "jc1.x"), as: UTF8.self) ==
                #"{"client_action_id":"app-1","confirmation":"jc1.x","journey_id":"j","op_ids":[0,1],"proposal_ref":"p"}"#)
        let ref = JourneyV1.TripRef(tripID: "trip-j", version: 2, contentSHA256: "ab")
        #expect(String(decoding: try JourneyV1.undoBody(actionID: "app-2", journeyID: "j", trip: ref), as: UTF8.self) ==
                #"{"client_action_id":"app-2","content_sha256":"ab","expected_version":2,"journey_id":"j","trip_id":"trip-j"}"#)
        let place = try JourneyV1.Value.json(Data(#"{"state":"unconfirmed","name_zh":"颐和园/东门","n":1}"#.utf8))
        #expect(String(decoding: JourneyV1.Op.wishAdd("颐和园", place: place).value.encoded, as: UTF8.self) ==
                #"{"op":"wish_add","place":{"n":1,"name_zh":"颐和园/东门","state":"unconfirmed"},"text":"颐和园"}"#)
        #expect(String(decoding: JourneyV1.Value.string("a\"\n\u{1}").encoded, as: UTF8.self) == #""a\"\n\u0001""#)
    }
}
