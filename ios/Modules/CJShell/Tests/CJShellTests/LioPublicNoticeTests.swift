import CJLioUser
import Foundation
import Testing
@testable import CJShell

@MainActor struct LioPublicNoticeTests {
    private nonisolated static let origin = URL(string: "https://api-beta.go2china.space")!
    private nonisolated static let fixedNow = ISO8601DateFormatter().date(from: "2027-01-20T12:00:00Z")!

    private nonisolated static let validJSON = Data("""
    {
      "notice": {
        "id": "beta-cleanup-2027-01",
        "title_en": "Account cleanup notice",
        "title_zh": "账号清理公告",
        "body_en": "Beta accounts will be deleted after 2027-02-01.",
        "body_zh": "内测账号将于 2027-02-01 后删除。",
        "starts_at": "2027-01-20T00:00:00Z",
        "ends_at": "2027-02-01T00:00:00Z",
        "severity": "warning"
      }
    }
    """.utf8)

    private func httpResponse(status: Int = 200, contentType: String = "application/json") -> HTTPURLResponse {
        HTTPURLResponse(
            url: Self.origin.appending(path: "/v1/notice"),
            statusCode: status,
            httpVersion: "HTTP/1.1",
            headerFields: ["Content-Type": contentType]
        )!
    }

    @Test func fetchesActiveNoticeWithoutAuthorizationAndWithShortTimeout() async {
        actor Recorder {
            var lastRequest: URLRequest?
            func record(_ request: URLRequest) { lastRequest = request }
        }
        let recorder = Recorder()
        let response = httpResponse()
        let client = LioPublicNoticeClient(
            origin: Self.origin,
            timeout: 4.0,
            transport: { request in
                await recorder.record(request)
                return (Self.validJSON, response)
            },
            clock: { Self.fixedNow }
        )

        let notice = await client.fetchNotice()
        let captured = await recorder.lastRequest

        #expect(notice?.id == "beta-cleanup-2027-01")
        #expect(notice?.severity == .warning)
        #expect(captured?.httpMethod == "GET")
        #expect(captured?.url?.path == "/v1/notice")
        #expect(captured?.value(forHTTPHeaderField: "Authorization") == nil)
        #expect(captured?.httpShouldHandleCookies == false)
        #expect((captured?.timeoutInterval ?? 99) <= 5.0)
    }

    @Test func bilingualCopyUsesChineseForZhAndEnglishFallbackForOtherLocales() {
        let notice = LioPublicNotice.decodeEnvelope(from: Self.validJSON, now: Self.fixedNow)!
        #expect(notice.title(for: ShellLanguage.chinese) == "账号清理公告")
        #expect(notice.body(for: ShellLanguage.chinese) == "内测账号将于 2027-02-01 后删除。")
        #expect(notice.title(for: LioLanguage.chinese) == "账号清理公告")
        #expect(notice.body(for: LioLanguage.chinese) == "内测账号将于 2027-02-01 后删除。")

        for language in [ShellLanguage.english, .french, .japanese, .russian, .spanish, .korean] {
            #expect(notice.title(for: language) == "Account cleanup notice")
            #expect(notice.body(for: language) == "Beta accounts will be deleted after 2027-02-01.")
        }
    }

    @Test func timeWindowBoundariesHideFutureAndExpiredNotices() {
        let formatter = ISO8601DateFormatter()
        let before = formatter.date(from: "2027-01-19T23:59:59Z")!
        let start = formatter.date(from: "2027-01-20T00:00:00Z")!
        let beforeEnd = formatter.date(from: "2027-01-31T23:59:59Z")!
        let exactEnd = formatter.date(from: "2027-02-01T00:00:00Z")!
        let after = formatter.date(from: "2027-02-02T00:00:00Z")!

        #expect(LioPublicNotice.decodeEnvelope(from: Self.validJSON, now: before) == nil)
        #expect(LioPublicNotice.decodeEnvelope(from: Self.validJSON, now: start) != nil)
        #expect(LioPublicNotice.decodeEnvelope(from: Self.validJSON, now: beforeEnd) != nil)
        #expect(LioPublicNotice.decodeEnvelope(from: Self.validJSON, now: exactEnd) == nil)
        #expect(LioPublicNotice.decodeEnvelope(from: Self.validJSON, now: after) == nil)
    }

    @Test func emptyAndInvalidPayloadsSilentlyReturnNil() {
        let payloads = [
            #"{"notice": null}"#,
            #"{}"#,
            #"{broken"#,
            #"{"notice": []}"#,
            #"{"notice": {"id":"x","title_en":"","title_zh":"标题","body_en":"Body","body_zh":"正文"}}"#,
            #"{"notice": {"id":"x","title_en":"T","title_zh":"标题","body_en":"Body","body_zh":"正文","severity":"critical"}}"#,
            #"{"notice": {"id":"x","title_en":"T","title_zh":"标题","body_en":"Body","body_zh":"正文","starts_at":"2027-01-20T00:00:00"}}"#,
            #"{"notice": {"id":"x","title_en":"T","title_zh":"标题","body_en":"Body","body_zh":"正文","starts_at":"2027-02-02T00:00:00Z","ends_at":"2027-02-01T00:00:00Z"}}"#,
        ]
        for payload in payloads {
            #expect(LioPublicNotice.decodeEnvelope(from: Data(payload.utf8), now: Self.fixedNow) == nil)
        }
        let oversized = Data(repeating: 0x20, count: LioPublicNotice.maxResponseBytes + 1)
        #expect(LioPublicNotice.decodeEnvelope(from: oversized, now: Self.fixedNow) == nil)
    }

    @Test func networkFailureAndNon200SilentlyHideWithoutThrowing() async {
        let errorClient = LioPublicNoticeClient(
            origin: Self.origin,
            transport: { _ in throw URLError(.timedOut) },
            clock: { Self.fixedNow }
        )
        #expect(await errorClient.fetchNotice() == nil)

        let serverErrorResponse = httpResponse(status: 503)
        let statusClient = LioPublicNoticeClient(
            origin: Self.origin,
            transport: { _ in (Self.validJSON, serverErrorResponse) },
            clock: { Self.fixedNow }
        )
        #expect(await statusClient.fetchNotice() == nil)

        let htmlResponse = httpResponse(status: 200, contentType: "text/html")
        let typeClient = LioPublicNoticeClient(
            origin: Self.origin,
            transport: { _ in (Self.validJSON, htmlResponse) },
            clock: { Self.fixedNow }
        )
        #expect(await typeClient.fetchNotice() == nil)
    }

    @Test func storeClearsOnFailureAndReappearsForNewNoticeID() async {
        actor SequenceState {
            var responses: [Result<(Data, URLResponse), Error>]
            init(_ responses: [Result<(Data, URLResponse), Error>]) { self.responses = responses }
            func next() throws -> (Data, URLResponse) {
                let first = responses.removeFirst()
                return try first.get()
            }
        }
        let secondJSON = Data("""
        {
          "notice": {
            "id": "beta-cleanup-2027-01-v2",
            "title_en": "Updated notice",
            "title_zh": "更新公告",
            "body_en": "Final reminder.",
            "body_zh": "最后提醒。"
          }
        }
        """.utf8)
        let ok = httpResponse()
        let seq = SequenceState([
            .success((Self.validJSON, ok)),
            .success((secondJSON, ok)),
            .failure(URLError(.notConnectedToInternet)),
        ])
        let client = LioPublicNoticeClient(
            origin: Self.origin,
            transport: { _ in try await seq.next() },
            clock: { Self.fixedNow }
        )
        let store = LioPublicNoticeStore(client: client, clock: { Self.fixedNow })

        await store.refresh()
        #expect(store.visibleNotice?.id == "beta-cleanup-2027-01")

        store.dismissCurrent()
        #expect(store.visibleNotice == nil)

        await store.refresh()
        #expect(store.visibleNotice?.id == "beta-cleanup-2027-01-v2")

        await store.refresh()
        #expect(store.visibleNotice == nil)
    }

    @Test func noticeRemainsVisibleWhenSignedInSignedOutOrDeactivated() {
        let notice = LioPublicNotice.decodeEnvelope(from: Self.validJSON, now: Self.fixedNow)!
        let states: [DevelopmentAccountState] = [
            .signedIn("acct-1"),
            .signedOut,
            .rejected,
            .expired,
            .paused,
            .networkUnknown,
            .responseUnavailable,
            .storageUnavailable,
            .checking,
        ]
        for state in states {
            #expect(LioPublicNoticeVisibility.shouldDisplay(notice: notice, accountState: state, isAccountStopped: false))
            #expect(LioPublicNoticeVisibility.shouldDisplay(notice: notice, accountState: state, isAccountStopped: true))
            #expect(!LioPublicNoticeVisibility.shouldDisplay(notice: nil, accountState: state, isAccountStopped: true))
        }

        // Banner constructs cleanly for nil, active EN, and active ZH.
        _ = LioPublicNoticeBanner(notice: nil, language: .english)
        _ = LioPublicNoticeBanner(notice: notice, language: .english, onDismiss: {})
        _ = LioPublicNoticeBanner(notice: notice, language: .chinese, onDismiss: {})
    }
}
