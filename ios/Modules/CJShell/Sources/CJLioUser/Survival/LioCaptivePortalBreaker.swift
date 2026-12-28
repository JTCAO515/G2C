import Foundation

/// Captive-portal / fake-online failure reasons for China airport & hotel Wi-Fi (Build 110 / B110-3).
public enum LioCaptiveFailureReason: String, Error, Equatable, Hashable, Sendable {
    case timeout1800ms = "timeout_1800ms"
    case captiveRedirect = "captive_redirect"
    case unexpectedCaptiveBody = "unexpected_captive_body"
    case unexpectedStatus = "unexpected_status"
    case transportError = "transport_error"
}

/// Three-state connectivity model extending `NWPathMonitor` with 1.8s fake-online circuit breaking.
public enum LioConnectivityState: Equatable, Hashable, Sendable {
    case online
    case captiveOrDegraded(LioCaptiveFailureReason)
    case offline

    /// True whenever the app should immediately render Offline Survival Mode instead of spinning.
    public var usesOfflineSurvival: Bool {
        switch self {
        case .online: false
        case .captiveOrDegraded, .offline: true
        }
    }

    public var isCaptiveOrDegraded: Bool {
        if case .captiveOrDegraded = self { return true }
        return false
    }
}

/// Single HTTP probe observation fed into `LioCaptivePortalBreaker`.
public enum LioConnectivityProbeOutcome: Equatable, Sendable {
    /// Expected healthy endpoint response (HTTP 200 or 204 without HTML portal hijack).
    case healthy(statusCode: Int, latencySeconds: TimeInterval)
    /// HTTP 3xx redirect (typical airport / hotel captive portal login splash redirect).
    case redirect(statusCode: Int, location: String?)
    /// HTTP 200 containing a captive portal HTML login page instead of expected health payload.
    case captiveHTMLBody
    /// Non-healthy HTTP status code (e.g. 403/502/503).
    case unexpectedHTTPStatus(Int)
    /// Underlying socket/DNS/packet-loss transport failure.
    case transportFailure
}

/// Result of a bounded 1.8s captive-portal probe, distinguishing cancellation from timeout/failure.
public enum LioBoundedProbeResult: Equatable, Sendable {
    case outcome(LioConnectivityProbeOutcome)
    case timedOut1800ms
    case cancelled
}

/// Deterministic 1.8-second Fake-Online / Captive Portal Circuit Breaker state machine (Build 110 / B110-3).
///
/// China airport and hotel Wi-Fi networks frequently report `NWPath.Status.satisfied` while silently
/// blackholing packets or redirecting HTTP traffic to a `+86` SMS login portal. This breaker bounds
/// detection strictly at `1.8s` (1800ms) and immediately flips the UI to Offline Survival Mode.
public struct LioCaptivePortalBreaker: Equatable, Sendable {
    public static let timeoutSeconds: TimeInterval = 1.8
    public static let timeoutNanoseconds: UInt64 = 1_800_000_000
    public static let baseBackoffSeconds: TimeInterval = 5.0
    public static let maxBackoffSeconds: TimeInterval = 60.0

    public private(set) var state: LioConnectivityState
    public private(set) var consecutiveFailures: Int
    public private(set) var lastTransitionAt: Date?
    public private(set) var nextProbeAllowedAt: Date?

    public init(initialState: LioConnectivityState = .online) {
        self.state = initialState
        self.consecutiveFailures = 0
        self.lastTransitionAt = nil
        self.nextProbeAllowedAt = nil
    }

    public var usesOfflineSurvival: Bool {
        state.usesOfflineSurvival
    }

    /// Updates state from OS `NWPathMonitor` reachability (`pathSatisfied == false` transitions immediately to `.offline`).
    @discardableResult
    public mutating func applySystemPath(satisfied: Bool, at now: Date = .now) -> LioConnectivityState {
        if !satisfied {
            state = .offline
            lastTransitionAt = now
            nextProbeAllowedAt = nil
            return state
        }
        if state == .offline {
            // Path just returned; clear backoff so an immediate 1.8s captive-portal probe can verify real reachability.
            consecutiveFailures = 0
            nextProbeAllowedAt = nil
            state = .online
            lastTransitionAt = now
        }
        return state
    }

    /// Evaluates whether a new recovery probe should run (respects exponential backoff unless `force == true`).
    public func canProbe(at now: Date, force: Bool = false) -> Bool {
        if state == .offline { return false }
        if force { return true }
        guard let nextAllowed = nextProbeAllowedAt else { return true }
        return now >= nextAllowed
    }

    /// Pure deterministic transition from one probe outcome (enforcing the 1.8s timeout threshold).
    @discardableResult
    public mutating func applyProbeOutcome(
        _ outcome: LioConnectivityProbeOutcome,
        at now: Date = .now
    ) -> LioConnectivityState {
        switch outcome {
        case .healthy(let statusCode, let latencySeconds):
            if (statusCode == 200 || statusCode == 204), latencySeconds <= Self.timeoutSeconds {
                state = .online
                consecutiveFailures = 0
                lastTransitionAt = now
                nextProbeAllowedAt = nil
            } else if latencySeconds > Self.timeoutSeconds {
                trip(reason: .timeout1800ms, at: now)
            } else {
                trip(reason: .unexpectedStatus, at: now)
            }
        case .redirect:
            trip(reason: .captiveRedirect, at: now)
        case .captiveHTMLBody:
            trip(reason: .unexpectedCaptiveBody, at: now)
        case .unexpectedHTTPStatus:
            trip(reason: .unexpectedStatus, at: now)
        case .transportFailure:
            trip(reason: .transportError, at: now)
        }
        return state
    }

    /// Explicitly trips the circuit breaker on a 1.8s timeout.
    @discardableResult
    public mutating func recordTimeout(at now: Date = .now) -> LioConnectivityState {
        trip(reason: .timeout1800ms, at: now)
        return state
    }

    private mutating func trip(reason: LioCaptiveFailureReason, at now: Date) {
        consecutiveFailures += 1
        state = .captiveOrDegraded(reason)
        lastTransitionAt = now
        let exponent = min(consecutiveFailures - 1, 4)
        let backoff = min(Self.maxBackoffSeconds, Self.baseBackoffSeconds * pow(2.0, Double(exponent)))
        nextProbeAllowedAt = now.addingTimeInterval(backoff)
    }

    /// Executes an async probe bounded strictly by `timeoutSeconds` (1.8s).
    /// Cancellation returns `.cancelled` and NEVER trips the circuit breaker or advances exponential backoff.
    public static func runBoundedProbe(
        timeoutSeconds: TimeInterval = LioCaptivePortalBreaker.timeoutSeconds,
        probe: @escaping @Sendable () async -> LioConnectivityProbeOutcome,
        sleep: @escaping @Sendable (TimeInterval) async throws -> Void = { seconds in
            try await Task.sleep(nanoseconds: UInt64(max(0, seconds) * 1_000_000_000))
        }
    ) async -> LioBoundedProbeResult {
        if Task.isCancelled {
            return .cancelled
        }
        return await withTaskGroup(of: LioBoundedProbeResult.self) { group in
            group.addTask {
                let outcome = await probe()
                if Task.isCancelled { return .cancelled }
                return .outcome(outcome)
            }
            group.addTask {
                do {
                    try await sleep(timeoutSeconds)
                    if Task.isCancelled { return .cancelled }
                    return .timedOut1800ms
                } catch is CancellationError {
                    return .cancelled
                } catch {
                    return .outcome(.transportFailure)
                }
            }
            var first = await group.next() ?? .cancelled
            group.cancelAll()
            if Task.isCancelled {
                first = .cancelled
            }
            return first
        }
    }

    /// Evaluates a live URLResponse + optional body bytes into a deterministic probe outcome.
    /// Status-code errors (3xx redirect, 4xx/5xx) are classified BEFORE latency timeout checks,
    /// and body sniffing uses lossy UTF-8 decoding so GBK/GB2312 & JS redirect portals are caught reliably.
    public static func classifyHTTPResponse(
        statusCode: Int,
        contentType: String?,
        body: Data?,
        latencySeconds: TimeInterval
    ) -> LioConnectivityProbeOutcome {
        if (300...399).contains(statusCode) {
            return .redirect(statusCode: statusCode, location: nil)
        }
        guard statusCode == 200 || statusCode == 204 else {
            return .unexpectedHTTPStatus(statusCode)
        }
        if let ct = contentType?.lowercased(),
           ct.contains("text/html") || ct.contains("application/xhtml") {
            return .captiveHTMLBody
        }
        if let body, !body.isEmpty {
            // Lossy decoding preserves ASCII HTML/JS tags even in GBK/GB2312/ISO-8859-1 portals.
            let snippet = String(decoding: body.prefix(1024), as: UTF8.self).lowercased()
            let captiveMarkers = [
                "<html", "<!doctype", "<script", "<meta", "<body", "<title",
                "window.location", "location.href", "location.replace",
            ]
            if captiveMarkers.contains(where: { snippet.contains($0) }) {
                return .captiveHTMLBody
            }
        }
        return .healthy(statusCode: statusCode, latencySeconds: latencySeconds)
    }
}

/// 8-language copy for the 1.8s Captive Portal / Offline Survival banner.
enum LioCaptivePortalCopy {
    static func bannerTitle(_ state: LioConnectivityState, _ language: LioLanguage) -> String {
        switch state {
        case .online:
            language.pick(
                en: "Connection verified",
                zh: "网络连通正常",
                fr: "Connexion vérifiée",
                ja: "通信を確認済み",
                ru: "Подключение подтверждено",
                es: "Conexión verificada",
                ko: "네트워크 연결 확인됨",
                de: "Verbindung bestätigt"
            )
        case .captiveOrDegraded:
            language.pick(
                en: "Captive Wi-Fi or slow network (1.8s breaker) · Offline Survival active",
                zh: "机场/酒店假在线或弱网（1.8 秒熔断）· 已切换离线生存模式",
                fr: "Wi-Fi captif ou réseau lent (coupure 1,8 s) · Mode survie hors ligne actif",
                ja: "認証待ちWi-Fi・低速回線（1.8秒遮断）· オフライン生存モード稼働中",
                ru: "Wi-Fi с авторизацией или слабая сеть (1,8 с) · Включён офлайн-режим выживания",
                es: "Wi-Fi cautivo o red lenta (corte 1,8 s) · Modo supervivencia sin conexión activo",
                ko: "인증 필요 Wi-Fi 또는 지연 네트워크(1.8초 차단) · 오프라인 생존 모드 활성",
                de: "Anmelde-WLAN oder langsames Netz (1,8-s-Schutz) · Offline-Modus aktiv"
            )
        case .offline:
            language.pick(
                en: "Offline Survival Mode active · Cached trip, eSIM QR & cards ready",
                zh: "离线生存模式已开启 · 本机行程、eSIM 二维码与出示卡均可秒开",
                fr: "Mode survie hors ligne actif · Voyage, QR eSIM et cartes prêts",
                ja: "オフライン生存モード · 旅程・eSIM QR・見せるカードは利用可能",
                ru: "Офлайн-режим выживания · Маршрут, QR eSIM и карточки готовы",
                es: "Modo supervivencia sin conexión · Viaje, QR eSIM y tarjetas listos",
                ko: "오프라인 생존 모드 활성 · 일정, eSIM QR, 보여주기 카드 사용 가능",
                de: "Offline-Modus aktiv · Gespeicherte Reise, eSIM-QR & Karten bereit"
            )
        }
    }

    static func captiveTip(_ language: LioLanguage) -> String {
        language.pick(
            en: "Airport or hotel Wi-Fi may require browser login or +86 SMS. Switch to your travel eSIM with Data Roaming ON, or keep using offline cards below.",
            zh: "中国机场或酒店免费 Wi-Fi 往往需要网页认证或 +86 短信验证码。可切换旅行 eSIM 并开启数据漫游，或直接使用下方离线生存工具。",
            fr: "Le Wi-Fi d'aéroport ou d'hôtel peut exiger un portail ou un SMS +86. Passez sur votre eSIM (données en itinérance activées) ou utilisez les cartes hors ligne ci-dessous.",
            ja: "空港やホテルのWi-Fiはブラウザ認証や+86 SMSが必要な場合があります。旅行用eSIM（データローミングON）へ切り替えるか、下のオフラインカードをご利用ください。",
            ru: "Wi-Fi в аэропорту или отеле может требовать вход в браузере или SMS +86. Переключитесь на туристическую eSIM (роуминг данных ВКЛ) или используйте офлайн-карточки ниже.",
            es: "El Wi-Fi de aeropuerto u hotel puede pedir inicio de sesión o SMS +86. Cambia a tu eSIM de viaje (datos en itinerancia activados) o usa las tarjetas sin conexión.",
            ko: "공항이나 호텔 Wi-Fi는 브라우저 인증이나 +86 SMS가 필요할 수 있습니다. 여행용 eSIM(데이터 로밍 켜기)으로 전환하거나 아래 오프라인 카드를 사용하세요.",
            de: "Flughafen- oder Hotel-WLAN erfordert oft eine Browser-Anmeldung oder +86-SMS. Wechsle auf deine Reise-eSIM (Datenroaming EIN) oder nutze unten die Offline-Karten."
        )
    }

    static func recheckButton(_ language: LioLanguage) -> String {
        language.pick(
            en: "Start 1.8s Landing Pulse Check",
            zh: "启动 1.8 秒落地连通首测",
            fr: "Lancer le test réseau 1,8 s",
            ja: "1.8秒 到着回線チェックを実行",
            ru: "Проверить связь за 1,8 с",
            es: "Ejecutar prueba de red de 1,8 s",
            ko: "1.8초 도착 네트워크 점검 실행",
            de: "1,8-s-Verbindungstest starten"
        )
    }
}
