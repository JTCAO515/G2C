import Foundation
import CJAPI
import CJStrictJSON
import HTTPTypes

/// A single difference for display. Neither this value nor its digest grants acceptance.
struct StopReview {
    let bytes: Data
    let status: String
    let expiresAt: Int
    let marks: [String]
    let original, candidate: RichStructuredTripDocument
    let slot: Int

    static func editable(_ item: RichStructuredTripDocument.Item) -> Bool {
        let point = item.calendarItem.value
        return [.sight, .meal, .freeTime].contains(item.kind) && point.fixed == .known(false)
            && point.verification == .pending && point.evidence.isEmpty
            && point.sourceCategory == .unknown && point.sourceReferences.isEmpty
    }

    /// Only a traced, well-formed GET response can mean "not observed".
    static func decode(_ response: HTTPResponse, _ data: Data, query: Bool, request: StopRequest,
                       original: RichStructuredTripDocument, slot: Int) throws -> Self? {
        let traces = response.headerFields.filter { $0.name.canonicalName == "x-request-id" }
        let media = response.headerFields.filter { $0.name == .contentType }
        let cache = response.headerFields.filter { $0.name == .cacheControl }
        guard traces.count == 1, let trace = traces.first?.value, trace.utf8.count == 36, UUID(uuidString: trace) != nil,
              media.count == 1, let type = media.first?.value.lowercased(),
              type == "application/json" || type == "application/json; charset=utf-8",
              cache.count == 1, cache[0].value.lowercased().split(separator: ",").contains(where: {
                  $0.trimmingCharacters(in: .whitespaces) == "no-store"
              }) else { throw TripFailure.invalidResponse }
        var reader = StrictJSONReader<RichTripJSONPolicy>(bytes: Array(data))
        let envelope = try reader.document()
        try factBounds(envelope, maxDepth: 64, maxNodes: 65536)
        guard try same(envelope.object().required("request_id").text(), trace) else { throw TripFailure.invalidResponse }
        let code = response.status.code
        if code != 200 {
            guard (400...599).contains(code) else { throw TripFailure.invalidResponse }
            // BASE describes this attempt. A failed GET says nothing about the original POST.
            let error = try JSONDecoder().decode(Components.Schemas.ErrorResponse.self, from: data).error
            if query { throw TripFailure.rejected(code, "TRIP_UNAVAILABLE") }
            guard error.outcome == .failed else { throw TripFailure.exchangeUnknown }
            if code == 409 {
                // Only the Trip producer and BASE conflict fixture establish a definitive conflict.
                guard error.category == "conflict",
                      (error.code == "TRIP_CONFLICT" && error.recovery == .do_not_retry) ||
                      (error.code == "VERSION_CONFLICT" && error.recovery == .reconcile_original)
                else { throw TripFailure.exchangeUnknown }
                throw TripFailure.rejected(409, "TRIP_CONFLICT")
            }
            guard error.recovery == .do_not_retry else { throw TripFailure.exchangeUnknown }
            throw TripFailure.rejected(code, "TRIP_UNAVAILABLE")
        }
        let fields = try envelope.fields("request_id review")
        guard tripCanonicalJSON(envelope) == data, let range = reader.rootMemberRanges["review"] else {
            throw TripFailure.invalidResponse
        }
        let raw = try fields.required("review")
        if case .null = raw {
            guard query else { throw TripFailure.invalidResponse }
            return nil
        }
        let r = try raw.fields("version request proposal_id candidate_hash expires_at status marks content content_sha256")
        let status = try r.required("status").text()
        let marks = try r.required("marks").elements().map { try $0.text() }
        let expires = try tripWireVersion(r.required("expires_at"))
        _ = try tripWireID(r.required("proposal_id"))
        guard try r.required("version").text() == "TRIP-stop-review.1",
              try tripCanonicalJSON(r.required("request")) == request.bytes,
              try tripHash(r.required("candidate_hash").text()),
              ["pending", "accepted", "rejected", "expired", "superseded"].contains(status),
              [[], ["user"], ["tombstone"], ["user", "tombstone"]].contains(marks) else { throw TripFailure.invalidResponse }

        let content = try r.required("content")
        let candidate = try RichStructuredTripDocument.decode(tripCanonicalJSON(content))
        guard try r.required("content_sha256").text() == candidate.contentSHA256,
              candidate.items.count == original.items.count else { throw TripFailure.invalidResponse }
        let review = Self(bytes: data.subdata(in: data.startIndex + range.lowerBound ..< data.startIndex + range.upperBound),
                          status: status, expiresAt: expires, marks: marks, original: original, candidate: candidate, slot: slot)
        try review.checkDelta(content, name: request.text)
        return review
    }

    /// Compare the canonical nodes, including the complete schedule and the exact numeric leg tokens.
    private func checkDelta(_ content: TripJSONValue, name: String) throws {
        var reader = StrictJSONReader<RichTripJSONPolicy>(bytes: Array(original.originalUTF8))
        let from = try reader.document().object(), to = try content.object()
        for key in ["title", "calendar", "days", "sources", "lodging"] {
            guard try tripCanonicalJSON(from.required(key)) == tripCanonicalJSON(to.required(key)) else {
                throw TripFailure.invalidResponse
            }
        }
        let before = try from.required("items").elements(), after = try to.required("items").elements()
        for i in before.indices where i != slot {
            guard tripCanonicalJSON(before[i]) == tripCanonicalJSON(after[i]) else { throw TripFailure.invalidResponse }
        }
        let stop = candidate.items[slot], point = stop.calendarItem.value
        guard !original.items.contains(where: { $0.calendarItem.value.id == point.id }),
              try tripCanonicalJSON(before[slot].object().required("schedule")) == tripCanonicalJSON(after[slot].object().required("schedule")),
              stop.kind == original.items[slot].kind, Self.editable(stop),
              same(point.text, name), !stop.place.matched, stop.place.englishNameReference == nil,
              same(stop.place.nameZH, name), same(stop.place.nameEN, name),
              stop.note == nil, stop.tip == nil, stop.reasonReferences.isEmpty else { throw TripFailure.invalidResponse }
        let oldLegs = try from.required("legs").elements(), newLegs = try to.required("legs").elements()
        guard oldLegs.count == newLegs.count else { throw TripFailure.invalidResponse }
        for (i, leg) in candidate.legs.enumerated() {
            if leg.fromItemID == point.id || leg.toItemID == point.id {
                guard leg.estimate == nil else { throw TripFailure.invalidResponse }
            } else if tripCanonicalJSON(oldLegs[i]) != tripCanonicalJSON(newLegs[i]) { throw TripFailure.invalidResponse }
        }
        for check in candidate.dateChecks {
            guard check.state == (candidate.calendar == .undated ? .notChecked : .unknown),
                  check.reason == (candidate.calendar == .undated ? "date_not_set" : "changed_after_check"),
                  check.evidenceReferences.isEmpty, check.itemIDs.isEmpty,
                  check.dayIndices == candidate.days.map(\.index) else { throw TripFailure.invalidResponse }
        }
    }

    /// Only the status may change on lookup. Never derive a missing pending original from a terminal reply.
    func matchesPending(_ held: Data) throws -> Bool {
        var reader = StrictJSONReader<RichTripJSONPolicy>(bytes: Array(held))
        var fields = try reader.document().object()
        guard try fields.required("status").text() == "pending" else { throw TripFailure.storageUnavailable }
        fields["status"] = .string(status)
        return tripCanonicalJSON(.object(fields)) == bytes
    }
}
