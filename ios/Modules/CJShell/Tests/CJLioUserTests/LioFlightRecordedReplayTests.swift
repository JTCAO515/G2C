import Foundation
import Testing
@testable import CJLioUser

/// #2850: flight reminders replayed from real VariFlight replies recorded on 2026-12-16 (UTC), as the relay forwards
/// them (`deploy/tests/fixtures/variflight-2850/flights1.json`, pinned to the raw replies by
/// `deploy/tests/test_variflight_recorded.py`). No network. The recording has no row whose status says delayed, so the
/// delayed and moved cards stay on the synthetic replies in `LioTravelNumberReminderTests`.
struct LioFlightRecordedReplayTests {
    private let arrival = LioTripDay("2026-12-16")!

    private var now: Date {
        LioAttractionBookingRule.calendar.date(bySettingHour: 12, minute: 30, second: 0,
                                               of: LioAttractionBookingRule.day("2026-12-15")!)!
    }

    private func recorded(_ flight: String) throws -> Data {
        var root = URL(fileURLWithPath: #filePath)
        for _ in 0..<6 { root.deleteLastPathComponent() }
        let file = root.appendingPathComponent("deploy/tests/fixtures/variflight-2850/flights1.json")
        let all = try #require(JSONSerialization.jsonObject(with: Data(contentsOf: file)) as? [String: Any])
        return try JSONSerialization.data(withJSONObject: try #require(all[flight]))
    }

    @MainActor
    private func replay(_ flight: String, enabled: Bool = true, watch: inout LioFlightWatch) async throws
        -> (LioReminderTrigger?, Int, LioFlightStatus?) {
        let body = try recorded(flight)
        var calls = 0
        var row: LioFlightStatus?
        let record = await LioTravelNumberReminders.checkFlight(
            number: flight, arrival: arrival, watch: &watch, enabled: enabled, departureInChina: true, now: now
        ) { query in
            calls += 1
            guard let result = LioTransportRelayClient.decodeFlights(body, for: query) else {
                throw LioTransportRelayFailure.lookupUnavailable
            }
            row = result.flights.first
            return result
        }
        return (record, calls, row)
    }

    @MainActor @Test func aFlightThatRanOnTimeSaysNothing() async throws {
        var watch = LioFlightWatch(number: "CA1501", day: "2026-12-16")
        let (record, calls, row) = try await replay("CA1501", watch: &watch)
        #expect(row?.status == "到达")
        #expect(record == nil && calls == 1)
        #expect(watch.baseline == "2026-12-16 08:25:00" && watch.checks.count == 1)
    }

    @MainActor @Test func aCancelledFlightSaysCancelledInTheSuppliersWords() async throws {
        var watch = LioFlightWatch(number: "CA1831", day: "2026-12-16")
        let (record, calls, _) = try await replay("CA1831", watch: &watch)
        let card = try #require(record)
        #expect(calls == 1 && card.variant == "cancelled")
        #expect(card.facts["status"] == .text("提前取消"))
        #expect(card.facts["scheduled_departure"] == .text("2026-12-16 06:45:00"))
        #expect(card.fireAt == nil)
    }

    @MainActor @Test func aFlightTheSupplierDoesNotKnowSaysNothing() async throws {
        var watch = LioFlightWatch(number: "CA9998", day: "2026-12-16")
        let (record, calls, row) = try await replay("CA9998", watch: &watch)
        #expect(row == nil && record == nil && calls == 1)
        #expect(watch.baseline == nil && watch.checks.count == 1)
    }

    /// Left 51 minutes late, but the planned departure did not change and the status never says delayed: the rules
    /// compare planned times only, so there is no card.
    @MainActor @Test func aLateActualDepartureAloneSaysNothing() async throws {
        var watch = LioFlightWatch(number: "MU5103", day: "2026-12-16")
        let (record, calls, row) = try await replay("MU5103", watch: &watch)
        #expect(row?.plannedDeparture == "2026-12-16 09:00:00" && row?.status == "到达")
        #expect(record == nil && calls == 1)
    }

    @MainActor @Test func offSendsNothingEvenForTheCancelledFlight() async throws {
        var watch = LioFlightWatch(number: "CA1831", day: "2026-12-16")
        let (record, calls, _) = try await replay("CA1831", enabled: false, watch: &watch)
        #expect(record == nil && calls == 0 && watch.checks.isEmpty)
    }
}
