import Foundation
import Testing
@testable import CJLioUser

@MainActor struct LioMeMemoryUpdateTests {
    private let owner = LioProfileSetupClient.Owner(environment: UUID(), account: UUID())
    private let trace = "12345678-1234-4234-8234-123456789abc"
    private let timestamp = "2026-12-17T09:12:13.123456+00:00"

    private func payload(_ raw: String) -> Data {
        Data(#"{"version":"ME-MEMORY-UPDATES.1","request_id":"\#(trace)","memory_updated_at":\#(raw)}"#.utf8)
    }

    private func client(_ data: Data, status: Int = 200, cache: String = "no-store",
                        traceID: String? = nil, current: @escaping @MainActor () -> Bool = { true },
                        received: @escaping @MainActor () -> Void = {}) -> LioProfileSetupClient {
        let headers = ["X-Request-ID": traceID ?? trace, "Cache-Control": cache]
        return LioProfileSetupClient(baseURL: URL(string: "https://example.test")!, owner: owner,
                                     isCurrent: current, bearer: { "synthetic" }) { request in
            #expect(request.httpMethod == "GET")
            #expect(request.httpBody == nil)
            #expect(request.url?.absoluteString == "https://example.test/v4/me/memory-updates")
            #expect(request.value(forHTTPHeaderField: "Authorization") == "Bearer synthetic")
            received()
            return (data, HTTPURLResponse(url: request.url!, statusCode: status, httpVersion: nil, headerFields: headers)!)
        }
    }

    @Test func usesTheServerTimestampEvenAfterTheLastMemoryDisappears() async throws {
        let source = client(payload("\"\(timestamp)\"")).meProfileSource
        let read = try #require(source.readMemoryUpdate)
        let value = await LioMeMemoryUpdate.read(owner: owner, using: read)
        let expected = try Date(timestamp, strategy: Date.ISO8601FormatStyle(includingFractionalSeconds: true))
        #expect(value == .changed(owner, expected))
        #expect(value.label(profile: nil, owner: owner, language: .chinese, timeZone: .gmt) == "记忆更新于 2026-12-17 09:12")
        #expect(value.label(profile: expected.addingTimeInterval(-180), owner: owner, language: .english,
                            timeZone: .gmt) == "Updated 2026-12-17 09:12")
        #expect(value.label(profile: expected.addingTimeInterval(180), owner: owner, language: .chinese,
                            timeZone: .gmt) == "更新于 2026-12-17 09:15")
        let other = LioProfileSetupClient.Owner(environment: owner.environment, account: UUID())
        #expect(value.label(profile: nil, owner: other, language: .english) == nil)
        #expect(value.label(profile: nil, owner: nil, language: .english) == nil)
    }

    @Test func oldServerAndUnknownHistoryNeverInventAnUpdate() async throws {
        let profile = try Date(timestamp, strategy: Date.ISO8601FormatStyle(includingFractionalSeconds: true))
        for c in [client(payload("null")), client(Data(), status: 404)] {
            let value = await LioMeMemoryUpdate.read(owner: owner, using: c.readMemoryUpdate)
            #expect(value == .unknown)
            #expect(value.label(profile: nil, owner: owner, language: .chinese) == nil)
            #expect(value.label(profile: profile, owner: owner, language: .english,
                                timeZone: .gmt) == "Profile updated 2026-12-17 09:12")
        }
    }

    @Test func badOrUnavailableRepliesCannotBecomeDates() async {
        let valid = payload("\"\(timestamp)\"")
        let text = String(decoding: valid, as: UTF8.self)
        let missing = Data(#"{"version":"ME-MEMORY-UPDATES.1","request_id":"\#(trace)"}"#.utf8)
        let duplicate = Data((text.dropLast() + ",\"memory_updated_at\":null}").utf8)
        let extra = Data((text.dropLast() + ",\"scope\":\"unexpected\"}").utf8)
        for c in [client(missing), client(duplicate), client(extra), client(payload("true")),
                  client(payload("\"2026-02-31T03:04:05.000000+00:00\"")),
                  client(payload("\"2026-02-28T03:04:05.000000+08:00\"")),
                  client(Data(text.replacingOccurrences(of: "UPDATES.1", with: "UPDATES.2").utf8)),
                  client(valid, status: 401), client(valid, status: 503), client(valid, cache: "public"),
                  client(valid, traceID: UUID().uuidString), client(Data(count: 16_385))] {
            let value = await LioMeMemoryUpdate.read(owner: owner, using: c.readMemoryUpdate)
            #expect(value == .failed(owner))
            #expect(value.label(profile: nil, owner: owner, language: .english) == "Memory update time unavailable")
        }
    }

    @Test func aRetiredSessionCannotPublishOrStartAnotherRead() async {
        var active = true
        var count = 0
        let c = client(payload("\"\(timestamp)\""), current: { active }, received: { count += 1; active = false })
        #expect(await LioMeMemoryUpdate.read(owner: owner, using: c.readMemoryUpdate) == .unknown)
        #expect(await LioMeMemoryUpdate.read(owner: owner, using: c.readMemoryUpdate) == .failed(owner))
        #expect(count == 1)
    }
}
