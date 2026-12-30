import CJLioUser
import Foundation
import Observation
import SwiftUI

public enum LioPublicNoticeSeverity: String, Codable, Equatable, Sendable {
    case info
    case warning
}

/// Public, unauthenticated operational notice served by `GET /v1/notice` (Refs #3021).
public struct LioPublicNotice: Codable, Equatable, Sendable, Identifiable {
    public static let maxResponseBytes = 16_384

    public let id: String
    public let titleEn: String
    public let titleZh: String
    public let bodyEn: String
    public let bodyZh: String
    public let startsAt: Date?
    public let endsAt: Date?
    public let severity: LioPublicNoticeSeverity

    enum CodingKeys: String, CodingKey {
        case id
        case titleEn = "title_en"
        case titleZh = "title_zh"
        case bodyEn = "body_en"
        case bodyZh = "body_zh"
        case startsAt = "starts_at"
        case endsAt = "ends_at"
        case severity
    }

    public init(
        id: String,
        titleEn: String,
        titleZh: String,
        bodyEn: String,
        bodyZh: String,
        startsAt: Date? = nil,
        endsAt: Date? = nil,
        severity: LioPublicNoticeSeverity = .info
    ) {
        self.id = id
        self.titleEn = titleEn
        self.titleZh = titleZh
        self.bodyEn = bodyEn
        self.bodyZh = bodyZh
        self.startsAt = startsAt
        self.endsAt = endsAt
        self.severity = severity
    }

    public func isActive(at now: Date) -> Bool {
        guard Self.hasNonEmptyText(id),
              Self.hasNonEmptyText(titleEn),
              Self.hasNonEmptyText(titleZh),
              Self.hasNonEmptyText(bodyEn),
              Self.hasNonEmptyText(bodyZh) else {
            return false
        }
        if let startsAt, let endsAt, startsAt > endsAt {
            return false
        }
        if let startsAt, now < startsAt {
            return false
        }
        if let endsAt, now >= endsAt {
            return false
        }
        return true
    }

    public func title(for language: ShellLanguage) -> String {
        title(for: language.lioLanguage)
    }

    public func body(for language: ShellLanguage) -> String {
        body(for: language.lioLanguage)
    }

    public func title(for language: LioLanguage) -> String {
        language == .chinese ? titleZh.trimmingCharacters(in: .whitespacesAndNewlines)
                             : titleEn.trimmingCharacters(in: .whitespacesAndNewlines)
    }

    public func body(for language: LioLanguage) -> String {
        language == .chinese ? bodyZh.trimmingCharacters(in: .whitespacesAndNewlines)
                             : bodyEn.trimmingCharacters(in: .whitespacesAndNewlines)
    }

    /// Decodes `{"notice": ...}` safely. Returns `nil` for empty, malformed, oversized,
    /// not-yet-started, or expired payloads without throwing.
    public static func decodeEnvelope(from data: Data, now: Date) -> LioPublicNotice? {
        guard !data.isEmpty, data.count <= maxResponseBytes else { return nil }
        guard let root = try? JSONSerialization.jsonObject(with: data, options: []) as? [String: Any],
              let rawValue = root["notice"] else {
            return nil
        }
        if rawValue is NSNull { return nil }
        guard let object = rawValue as? [String: Any] else { return nil }
        guard let id = requiredString("id", in: object),
              let titleEn = requiredString("title_en", in: object),
              let titleZh = requiredString("title_zh", in: object),
              let bodyEn = requiredString("body_en", in: object),
              let bodyZh = requiredString("body_zh", in: object) else {
            return nil
        }

        let severity: LioPublicNoticeSeverity
        if let rawSeverity = object["severity"] {
            guard let text = rawSeverity as? String,
                  let parsed = LioPublicNoticeSeverity(rawValue: text) else {
                return nil
            }
            severity = parsed
        } else {
            severity = .info
        }

        guard let startsAt = parseOptionalTimestamp("starts_at", in: object),
              let endsAt = parseOptionalTimestamp("ends_at", in: object) else {
            return nil
        }

        let notice = LioPublicNotice(
            id: id,
            titleEn: titleEn,
            titleZh: titleZh,
            bodyEn: bodyEn,
            bodyZh: bodyZh,
            startsAt: startsAt,
            endsAt: endsAt,
            severity: severity
        )
        return notice.isActive(at: now) ? notice : nil
    }

    private static func hasNonEmptyText(_ value: String) -> Bool {
        !value.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
    }

    private static func requiredString(_ key: String, in object: [String: Any]) -> String? {
        guard let value = object[key] as? String else { return nil }
        let trimmed = value.trimmingCharacters(in: .whitespacesAndNewlines)
        return trimmed.isEmpty ? nil : trimmed
    }

    private static func parseOptionalTimestamp(_ key: String, in object: [String: Any]) -> Date?? {
        guard let raw = object[key], !(raw is NSNull) else { return .some(nil) }
        guard let text = raw as? String else { return nil }
        let trimmed = text.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty,
              trimmed.range(
                  of: #"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:\d{2})$"#,
                  options: [.regularExpression, .caseInsensitive]
              ) != nil else {
            return nil
        }
        let fractional = ISO8601DateFormatter()
        fractional.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
        if let parsed = fractional.date(from: trimmed) { return .some(parsed) }
        let standard = ISO8601DateFormatter()
        standard.formatOptions = [.withInternetDateTime]
        guard let parsed = standard.date(from: trimmed) else { return nil }
        return .some(parsed)
    }
}

/// Short-timeout, unauthenticated client for `GET /v1/notice`. Never throws and never
/// blocks sign-in or any product surface.
public struct LioPublicNoticeClient: Sendable {
    public static let defaultTimeout: TimeInterval = 4.0
    public static let noticePath = "/v1/notice"

    public typealias Transport = @Sendable (URLRequest) async throws -> (Data, URLResponse)

    public let origin: URL
    public let timeout: TimeInterval
    private let transport: Transport
    private let clock: @Sendable () -> Date

    public init(
        origin: URL,
        timeout: TimeInterval = defaultTimeout,
        transport: Transport? = nil,
        clock: @escaping @Sendable () -> Date = Date.init
    ) {
        self.origin = origin
        self.timeout = min(max(timeout, 0.5), 10.0)
        self.transport = transport ?? Self.defaultTransport
        self.clock = clock
    }

    public func makeRequest() -> URLRequest? {
        guard var components = URLComponents(url: origin, resolvingAgainstBaseURL: false),
              components.scheme == "https" || components.scheme == "http",
              components.host != nil else {
            return nil
        }
        components.path = Self.noticePath
        components.query = nil
        components.fragment = nil
        guard let url = components.url else { return nil }
        var request = URLRequest(
            url: url,
            cachePolicy: .reloadIgnoringLocalAndRemoteCacheData,
            timeoutInterval: timeout
        )
        request.httpMethod = "GET"
        request.httpShouldHandleCookies = false
        request.setValue("application/json", forHTTPHeaderField: "Accept")
        return request
    }

    public func fetchNotice() async -> LioPublicNotice? {
        guard let request = makeRequest() else { return nil }
        do {
            let (data, response) = try await transport(request)
            guard let http = response as? HTTPURLResponse, http.statusCode == 200 else {
                return nil
            }
            if let contentType = http.value(forHTTPHeaderField: "Content-Type") {
                let mediaType = contentType.split(separator: ";").first?.trimmingCharacters(in: .whitespaces).lowercased()
                guard mediaType == "application/json" else { return nil }
            }
            return LioPublicNotice.decodeEnvelope(from: data, now: clock())
        } catch {
            return nil
        }
    }

    private static let defaultTransport: Transport = { request in
        let configuration = URLSessionConfiguration.ephemeral
        configuration.timeoutIntervalForRequest = request.timeoutInterval
        configuration.timeoutIntervalForResource = request.timeoutInterval
        configuration.httpShouldSetCookies = false
        configuration.httpCookieAcceptPolicy = .never
        let session = URLSession(configuration: configuration)
        defer { session.finishTasksAndInvalidate() }
        return try await session.data(for: request)
    }
}

/// Shared visibility policy: operational notices stay visible across signed-in home,
/// unauthenticated sign-in, and stopped/deactivated account states.
public enum LioPublicNoticeVisibility {
    public static func shouldDisplay(
        notice: LioPublicNotice?,
        accountState: DevelopmentAccountState,
        isAccountStopped: Bool = false
    ) -> Bool {
        guard notice != nil else { return false }
        if isAccountStopped { return true }
        switch accountState {
        case .signedIn, .signedOut, .checking, .paused, .rejected, .expired,
             .networkUnknown, .responseUnavailable, .storageUnavailable:
            return true
        }
    }
}

@MainActor @Observable
public final class LioPublicNoticeStore {
    public private(set) var activeNotice: LioPublicNotice?
    public private(set) var dismissedNoticeID: String?
    public private(set) var isRefreshing = false

    @ObservationIgnored private let client: LioPublicNoticeClient?
    @ObservationIgnored private let clock: () -> Date

    public init(
        client: LioPublicNoticeClient? = nil,
        initialNotice: LioPublicNotice? = nil,
        clock: @escaping () -> Date = Date.init
    ) {
        self.client = client
        self.clock = clock
        self.activeNotice = initialNotice
    }

    public static func live(origin: URL) -> LioPublicNoticeStore {
        LioPublicNoticeStore(client: LioPublicNoticeClient(origin: origin))
    }

    public var visibleNotice: LioPublicNotice? {
        guard let activeNotice,
              activeNotice.isActive(at: clock()),
              activeNotice.id != dismissedNoticeID else {
            return nil
        }
        return activeNotice
    }

    public func refresh() async {
        guard !isRefreshing, let client else { return }
        isRefreshing = true
        defer { isRefreshing = false }
        let fetched = await client.fetchNotice()
        guard let fetched, fetched.isActive(at: clock()) else {
            activeNotice = nil
            return
        }
        if dismissedNoticeID != nil && dismissedNoticeID != fetched.id {
            dismissedNoticeID = nil
        }
        activeNotice = fetched
    }

    public func dismissCurrent() {
        guard let id = activeNotice?.id else { return }
        dismissedNoticeID = id
    }

    public func clear() {
        activeNotice = nil
        dismissedNoticeID = nil
    }
}

public enum LioPublicNoticeCopy {
    public static func dismissLabel(_ language: ShellLanguage) -> String {
        language.pick(
            en: "Dismiss notice",
            zh: "关闭公告",
            fr: "Fermer l’avis",
            ja: "お知らせを閉じる",
            ru: "Закрыть объявление",
            es: "Cerrar aviso",
            ko: "공지 닫기",
            de: "Hinweis schließen"
        )
    }
}

/// Non-blocking top banner rendered across home, signed-out, and deactivated states.
/// Silently renders nothing when `notice` is `nil`.
public struct LioPublicNoticeBanner: View {
    private let notice: LioPublicNotice?
    private let language: ShellLanguage
    private let onDismiss: (() -> Void)?

    public init(
        notice: LioPublicNotice?,
        language: ShellLanguage,
        onDismiss: (() -> Void)? = nil
    ) {
        self.notice = notice
        self.language = language
        self.onDismiss = onDismiss
    }

    public init(
        store: LioPublicNoticeStore,
        language: ShellLanguage
    ) {
        self.init(
            notice: store.visibleNotice,
            language: language,
            onDismiss: { store.dismissCurrent() }
        )
    }

    public var body: some View {
        if let notice {
            let isWarning = notice.severity == .warning
            let accent = isWarning ? LioTheme.gold : LioTheme.porcelain
            HStack(alignment: .top, spacing: 10) {
                Image(systemName: isWarning ? "exclamationmark.triangle.fill" : "info.circle.fill")
                    .font(.footnote.weight(.semibold))
                    .foregroundStyle(accent)
                    .padding(.top, 2)
                    .accessibilityHidden(true)

                VStack(alignment: .leading, spacing: 2) {
                    Text(notice.title(for: language))
                        .font(.footnote.weight(.semibold))
                        .foregroundStyle(LioTheme.ink)
                        .fixedSize(horizontal: false, vertical: true)
                        .accessibilityIdentifier("lio.public.notice.title")
                    Text(notice.body(for: language))
                        .font(.footnote)
                        .foregroundStyle(LioTheme.inkSecondary)
                        .fixedSize(horizontal: false, vertical: true)
                        .accessibilityIdentifier("lio.public.notice.body")
                }
                .frame(maxWidth: .infinity, alignment: .leading)

                if let onDismiss {
                    Button(action: onDismiss) {
                        Image(systemName: "xmark")
                            .font(.footnote.weight(.medium))
                            .foregroundStyle(LioTheme.inkSecondary)
                            .frame(width: 44, height: 44)
                            .contentShape(Rectangle())
                    }
                    .buttonStyle(.plain)
                    .accessibilityLabel(LioPublicNoticeCopy.dismissLabel(language))
                    .accessibilityIdentifier("lio.public.notice.dismiss")
                }
            }
            .padding(.leading, 16)
            .padding(.trailing, onDismiss == nil ? 16 : 4)
            .padding(.vertical, 8)
            .background(LioTheme.surfaceSunken)
            .overlay(alignment: .bottom) {
                Rectangle()
                    .fill(accent.opacity(0.35))
                    .frame(height: 1)
            }
            .accessibilityElement(children: .contain)
            .accessibilityIdentifier("lio.public.notice")
        }
    }
}
