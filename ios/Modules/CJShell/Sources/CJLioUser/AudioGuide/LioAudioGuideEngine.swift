import AVFoundation
import Foundation
import Observation
#if os(iOS)
import CoreLocation
import MediaPlayer
#endif

/// Pure deterministic Haversine + entry/exit hysteresis + cooldown geofence evaluator.
///
/// Privacy invariant: user coordinates are consumed transiently inside `evaluate(...)` and are
/// NEVER stored in state, NEVER returned in `LioAudioGuideGeofenceEvaluation`, and NEVER logged.
public struct LioAudioGuideGeofenceEvaluator: Sendable {
    public static let earthRadiusMeters: Double = 6_371_000.0
    public static let minTriggerRadiusMeters: Double = 20.0
    public static let maxTriggerRadiusMeters: Double = 500.0
    public static let minHysteresisMeters: Double = 20.0
    public static let maxHysteresisMeters: Double = 250.0
    public static let defaultCooldownSeconds: Double = 180.0
    public static let maxAcceptedAccuracyMeters: Double = 150.0

    public private(set) var activeStopIDs: Set<String> = []
    public private(set) var lastTriggeredAt: [String: Double] = [:]
    public let cooldownSeconds: Double

    public init(cooldownSeconds: Double = defaultCooldownSeconds) {
        if cooldownSeconds.isFinite, cooldownSeconds >= 0.0 {
            self.cooldownSeconds = cooldownSeconds
        } else {
            self.cooldownSeconds = Self.defaultCooldownSeconds
        }
    }

    public mutating func reset() {
        activeStopIDs.removeAll()
        lastTriggeredAt.removeAll()
    }

    public static func clampedTriggerRadiusMeters(_ raw: Double) -> Double {
        guard raw.isFinite else { return minTriggerRadiusMeters }
        return min(max(raw, minTriggerRadiusMeters), maxTriggerRadiusMeters)
    }

    public static func clampedHysteresisMeters(_ raw: Double) -> Double {
        guard raw.isFinite else { return minHysteresisMeters }
        return min(max(raw, minHysteresisMeters), maxHysteresisMeters)
    }

    /// Great-circle Haversine distance in meters; returns `nil` for non-finite or out-of-range coordinates.
    public static func haversineMeters(
        from a: LioAudioGuideCoordinate,
        to b: LioAudioGuideCoordinate
    ) -> Double? {
        guard a.isValid, b.isValid else { return nil }
        let phi1 = a.latitude * .pi / 180.0
        let phi2 = b.latitude * .pi / 180.0
        let dPhi = phi2 - phi1
        let dLambda = (b.longitude - a.longitude) * .pi / 180.0
        let sinHalfPhi = sin(dPhi / 2.0)
        let sinHalfLambda = sin(dLambda / 2.0)
        let h = sinHalfPhi * sinHalfPhi + cos(phi1) * cos(phi2) * sinHalfLambda * sinHalfLambda
        return 2.0 * earthRadiusMeters * asin(min(1.0, sqrt(max(0.0, h))))
    }

    public mutating func evaluate(
        latitude: Double,
        longitude: Double,
        coordinateSystem: LioAudioGuideCoordinateSystem = .gcj02,
        horizontalAccuracyMeters: Double? = nil,
        stops: [LioAudioGuideStop],
        now: Double,
        isAudioGuideUnlocked: Bool
    ) -> LioAudioGuideGeofenceEvaluation {
        let inputCoord = LioAudioGuideCoordinate(latitude: latitude, longitude: longitude, system: coordinateSystem)
        guard inputCoord.isValid, now.isFinite else {
            return LioAudioGuideGeofenceEvaluation(
                status: .invalidCoordinate,
                stopID: nil,
                packID: nil,
                distanceMeters: nil,
                requiresUnlock: false,
                activeStopIDs: activeStopIDs.sorted()
            )
        }

        if let accuracy = horizontalAccuracyMeters {
            guard accuracy.isFinite, accuracy >= 0.0, accuracy <= Self.maxAcceptedAccuracyMeters else {
                return LioAudioGuideGeofenceEvaluation(
                    status: .lowAccuracy,
                    stopID: nil,
                    packID: nil,
                    distanceMeters: nil,
                    requiresUnlock: false,
                    activeStopIDs: activeStopIDs.sorted()
                )
            }
        }

        let alignedPoint: LioAudioGuideCoordinate
        if coordinateSystem == .wgs84 {
            let converted = LioMainlandCoordinates.wgs84ToGcj02(latitude: latitude, longitude: longitude)
            alignedPoint = LioAudioGuideCoordinate(latitude: converted.latitude, longitude: converted.longitude, system: .gcj02)
        } else {
            alignedPoint = inputCoord
        }

        let fenced = stops.filter { $0.geofenceEnabled && $0.anchor.isValid }
        let fencedIDs = Set(fenced.map(\.id))
        // Prune stale stop IDs not present in the current fenced stop set.
        activeStopIDs.formIntersection(fencedIDs)

        guard !fenced.isEmpty else {
            return LioAudioGuideGeofenceEvaluation(
                status: .outside,
                stopID: nil,
                packID: nil,
                distanceMeters: nil,
                requiresUnlock: false,
                activeStopIDs: []
            )
        }

        var scored: [(distance: Double, stop: LioAudioGuideStop, triggerMeters: Double, exitMeters: Double)] = []
        scored.reserveCapacity(fenced.count)
        for stop in fenced {
            guard let dist = Self.haversineMeters(from: alignedPoint, to: stop.anchor) else { continue }
            let triggerMeters = Self.clampedTriggerRadiusMeters(stop.triggerRadiusMeters)
            let exitMeters = triggerMeters + Self.clampedHysteresisMeters(stop.exitHysteresisMeters)
            scored.append((dist, stop, triggerMeters, exitMeters))
        }

        guard !scored.isEmpty else {
            activeStopIDs.removeAll()
            return LioAudioGuideGeofenceEvaluation(
                status: .outside,
                stopID: nil,
                packID: nil,
                distanceMeters: nil,
                requiresUnlock: false,
                activeStopIDs: []
            )
        }

        // 1. Release stops strictly outside their hysteresis exit boundary.
        for item in scored where activeStopIDs.contains(item.stop.id) && item.distance > item.exitMeters {
            activeStopIDs.remove(item.stop.id)
        }

        // 2. Deterministic nearest-first ordering.
        scored.sort { lhs, rhs in
            if lhs.distance != rhs.distance { return lhs.distance < rhs.distance }
            if lhs.stop.order != rhs.stop.order { return lhs.stop.order < rhs.stop.order }
            return lhs.stop.id < rhs.stop.id
        }

        // 3. Check newly entered stops.
        if let entry = scored.first(where: { $0.distance <= $0.triggerMeters && !activeStopIDs.contains($0.stop.id) }) {
            let roundedDistance = (entry.distance * 100.0).rounded() / 100.0

            // Check entitlement BEFORE marking active so unlocking in place triggers immediately.
            if !entry.stop.isAccessible(isAudioGuideUnlocked: isAudioGuideUnlocked) {
                return LioAudioGuideGeofenceEvaluation(
                    status: .lockedPreviewOnly,
                    stopID: entry.stop.id,
                    packID: entry.stop.packID,
                    distanceMeters: roundedDistance,
                    requiresUnlock: true,
                    activeStopIDs: activeStopIDs.sorted()
                )
            }

            activeStopIDs.insert(entry.stop.id)
            if let previousTimestamp = lastTriggeredAt[entry.stop.id] {
                if now < previousTimestamp {
                    // Clock moved backwards: clear stale timestamp instead of permanently suppressing triggers.
                    lastTriggeredAt.removeValue(forKey: entry.stop.id)
                } else if (now - previousTimestamp) < cooldownSeconds {
                    return LioAudioGuideGeofenceEvaluation(
                        status: .cooldownSuppressed,
                        stopID: entry.stop.id,
                        packID: entry.stop.packID,
                        distanceMeters: roundedDistance,
                        requiresUnlock: false,
                        activeStopIDs: activeStopIDs.sorted()
                    )
                }
            }

            lastTriggeredAt[entry.stop.id] = now
            return LioAudioGuideGeofenceEvaluation(
                status: .triggered,
                stopID: entry.stop.id,
                packID: entry.stop.packID,
                distanceMeters: roundedDistance,
                requiresUnlock: false,
                activeStopIDs: activeStopIDs.sorted()
            )
        }

        // 4. Inside active zone or hysteresis band: remain calmly debounced.
        if let active = scored.first(where: { activeStopIDs.contains($0.stop.id) }) {
            let roundedDistance = (active.distance * 100.0).rounded() / 100.0
            return LioAudioGuideGeofenceEvaluation(
                status: .insideDebounced,
                stopID: active.stop.id,
                packID: active.stop.packID,
                distanceMeters: roundedDistance,
                requiresUnlock: false,
                activeStopIDs: activeStopIDs.sorted()
            )
        }

        let nearest = scored[0]
        let roundedDistance = (nearest.distance * 100.0).rounded() / 100.0
        return LioAudioGuideGeofenceEvaluation(
            status: .outside,
            stopID: nil,
            packID: nil,
            distanceMeters: roundedDistance,
            requiresUnlock: false,
            activeStopIDs: activeStopIDs.sorted()
        )
    }
}

/// Abstract speech playback driver enabling deterministic unit tests without audio hardware.
@MainActor
public protocol LioAudioGuideSpeechDriver: AnyObject {
    var onDidFinishSpeaking: (@MainActor () -> Void)? { get set }
    var onDidCancelSpeaking: (@MainActor () -> Void)? { get set }
    var onDidPauseSpeaking: (@MainActor () -> Void)? { get set }
    var onDidResumeSpeaking: (@MainActor () -> Void)? { get set }
    func speak(text: String, voiceIdentifier: String, rate: LioAudioGuidePlaybackRate)
    func pause()
    func resume()
    func stop()
}

/// Abstract local audio file player enabling cached offline `.m4a` playback with graceful TTS fallback.
@MainActor
public protocol LioAudioGuideAudioFileDriver: AnyObject {
    var onDidFinishPlaying: (@MainActor () -> Void)? { get set }
    var onDidPausePlaying: (@MainActor () -> Void)? { get set }
    var onDidResumePlaying: (@MainActor () -> Void)? { get set }
    func play(url: URL, rate: LioAudioGuidePlaybackRate) -> Bool
    func setRate(_ rate: LioAudioGuidePlaybackRate)
    func pause()
    func resume()
    func stop()
}

/// Abstract ephemeral location controller allowing deterministic testing of authorization & stop lifecycles.
@MainActor
public protocol LioAudioGuideLocationControlling: AnyObject {
    var onFix: (@MainActor (Double, Double, Double) -> Void)? { get set }
    var onAuthorizationDenied: (@MainActor () -> Void)? { get set }
    func start()
    func stop()
}

#if os(iOS)
private enum LioAudioGuideSessionHelper {
    static func activateSpokenAudio() {
        let session = AVAudioSession.sharedInstance()
        try? session.setCategory(.playback, mode: .spokenAudio, options: [])
        try? session.setActive(true)
    }

    static func deactivateSpokenAudio() {
        let session = AVAudioSession.sharedInstance()
        try? session.setActive(false, options: [.notifyOthersOnDeactivation])
    }
}
#endif

/// On-device zero-cost `AVSpeechSynthesizer` driver supporting all 8 Go2China runtime languages offline.
@MainActor
public final class LioAVSpeechAudioGuideDriver: NSObject, LioAudioGuideSpeechDriver, AVSpeechSynthesizerDelegate {
    private nonisolated(unsafe) let synthesizer = AVSpeechSynthesizer()
    private nonisolated(unsafe) var ownsActiveAudioSession = false
    private var activeUtteranceID: ObjectIdentifier?
    private var playbackGeneration: UInt64 = 0
    #if os(iOS)
    private nonisolated(unsafe) var interruptionObserver: NSObjectProtocol?
    #endif

    public var onDidFinishSpeaking: (@MainActor () -> Void)?
    public var onDidCancelSpeaking: (@MainActor () -> Void)?
    public var onDidPauseSpeaking: (@MainActor () -> Void)?
    public var onDidResumeSpeaking: (@MainActor () -> Void)?

    public override init() {
        super.init()
        synthesizer.delegate = self
        #if os(iOS)
        interruptionObserver = NotificationCenter.default.addObserver(
            forName: AVAudioSession.interruptionNotification,
            object: AVAudioSession.sharedInstance(),
            queue: .main
        ) { [weak self] notification in
            let typeRaw = notification.userInfo?[AVAudioSessionInterruptionTypeKey] as? UInt
            let optionsRaw = notification.userInfo?[AVAudioSessionInterruptionOptionKey] as? UInt ?? 0
            Task { @MainActor [weak self] in
                self?.handleAudioInterruption(typeRaw: typeRaw, optionsRaw: optionsRaw)
            }
        }
        #endif
    }

    deinit {
        synthesizer.delegate = nil
        synthesizer.stopSpeaking(at: .immediate)
        #if os(iOS)
        if let observer = interruptionObserver {
            NotificationCenter.default.removeObserver(observer)
        }
        if ownsActiveAudioSession {
            ownsActiveAudioSession = false
            LioAudioGuideSessionHelper.deactivateSpokenAudio()
        }
        #endif
    }

    private func activateSessionIfNeeded() {
        #if os(iOS)
        LioAudioGuideSessionHelper.activateSpokenAudio()
        ownsActiveAudioSession = true
        #endif
    }

    private func deactivateSessionIfOwned() {
        #if os(iOS)
        guard ownsActiveAudioSession else { return }
        ownsActiveAudioSession = false
        LioAudioGuideSessionHelper.deactivateSpokenAudio()
        #endif
    }

    public func speak(text: String, voiceIdentifier: String, rate: LioAudioGuidePlaybackRate) {
        playbackGeneration &+= 1
        // Clear active utterance BEFORE stopping previous utterance so stale cancel/finish callbacks are ignored.
        activeUtteranceID = nil
        synthesizer.stopSpeaking(at: .immediate)
        activateSessionIfNeeded()
        let utterance = AVSpeechUtterance(string: text)
        utterance.voice = AVSpeechSynthesisVoice(language: voiceIdentifier)
        utterance.rate = rate.utteranceRate(
            defaultRate: AVSpeechUtteranceDefaultSpeechRate,
            minRate: AVSpeechUtteranceMinimumSpeechRate,
            maxRate: AVSpeechUtteranceMaximumSpeechRate
        )
        activeUtteranceID = ObjectIdentifier(utterance)
        synthesizer.speak(utterance)
    }

    public func pause() {
        guard synthesizer.isSpeaking else { return }
        _ = synthesizer.pauseSpeaking(at: .word)
    }

    public func resume() {
        guard synthesizer.isPaused else { return }
        activateSessionIfNeeded()
        _ = synthesizer.continueSpeaking()
    }

    public func stop() {
        playbackGeneration &+= 1
        activeUtteranceID = nil
        synthesizer.stopSpeaking(at: .immediate)
        deactivateSessionIfOwned()
    }

    #if os(iOS)
    private func handleAudioInterruption(typeRaw: UInt?, optionsRaw: UInt) {
        guard let typeRaw, let type = AVAudioSession.InterruptionType(rawValue: typeRaw) else { return }
        switch type {
        case .began:
            if synthesizer.isSpeaking {
                _ = synthesizer.pauseSpeaking(at: .immediate)
                onDidPauseSpeaking?()
            }
        case .ended:
            let options = AVAudioSession.InterruptionOptions(rawValue: optionsRaw)
            if options.contains(.shouldResume), synthesizer.isPaused, activeUtteranceID != nil {
                activateSessionIfNeeded()
                if synthesizer.continueSpeaking() {
                    onDidResumeSpeaking?()
                }
            }
        @unknown default:
            break
        }
    }
    #endif

    public nonisolated func speechSynthesizer(_ synthesizer: AVSpeechSynthesizer, didFinish utterance: AVSpeechUtterance) {
        let finishedID = ObjectIdentifier(utterance)
        Task { @MainActor [weak self] in
            guard let self, self.activeUtteranceID == finishedID else { return }
            self.activeUtteranceID = nil
            self.deactivateSessionIfOwned()
            self.onDidFinishSpeaking?()
        }
    }

    public nonisolated func speechSynthesizer(_ synthesizer: AVSpeechSynthesizer, didCancel utterance: AVSpeechUtterance) {
        let cancelledID = ObjectIdentifier(utterance)
        Task { @MainActor [weak self] in
            guard let self, self.activeUtteranceID == cancelledID else { return }
            self.activeUtteranceID = nil
            self.deactivateSessionIfOwned()
            self.onDidCancelSpeaking?()
        }
    }

    public nonisolated func speechSynthesizer(_ synthesizer: AVSpeechSynthesizer, didPause utterance: AVSpeechUtterance) {
        let pausedID = ObjectIdentifier(utterance)
        Task { @MainActor [weak self] in
            guard let self, self.activeUtteranceID == pausedID else { return }
            self.onDidPauseSpeaking?()
        }
    }

    public nonisolated func speechSynthesizer(_ synthesizer: AVSpeechSynthesizer, didContinue utterance: AVSpeechUtterance) {
        let resumedID = ObjectIdentifier(utterance)
        Task { @MainActor [weak self] in
            guard let self, self.activeUtteranceID == resumedID else { return }
            self.onDidResumeSpeaking?()
        }
    }
}

/// Real `AVAudioPlayer`-backed local audio file driver with interruption handling, owned audio-session release, and TTS fallback.
@MainActor
public final class LioAVAudioFileGuideDriver: NSObject, LioAudioGuideAudioFileDriver, AVAudioPlayerDelegate {
    private nonisolated(unsafe) var player: AVAudioPlayer?
    private nonisolated(unsafe) var ownsActiveAudioSession = false
    private var pausedByInterruption = false
    #if os(iOS)
    private nonisolated(unsafe) var interruptionObserver: NSObjectProtocol?
    #endif

    public var onDidFinishPlaying: (@MainActor () -> Void)?
    public var onDidPausePlaying: (@MainActor () -> Void)?
    public var onDidResumePlaying: (@MainActor () -> Void)?

    public override init() {
        super.init()
        #if os(iOS)
        interruptionObserver = NotificationCenter.default.addObserver(
            forName: AVAudioSession.interruptionNotification,
            object: AVAudioSession.sharedInstance(),
            queue: .main
        ) { [weak self] notification in
            let typeRaw = notification.userInfo?[AVAudioSessionInterruptionTypeKey] as? UInt
            let optionsRaw = notification.userInfo?[AVAudioSessionInterruptionOptionKey] as? UInt ?? 0
            Task { @MainActor [weak self] in
                self?.handleAudioInterruption(typeRaw: typeRaw, optionsRaw: optionsRaw)
            }
        }
        #endif
    }

    deinit {
        player?.delegate = nil
        player?.stop()
        #if os(iOS)
        if let observer = interruptionObserver {
            NotificationCenter.default.removeObserver(observer)
        }
        if ownsActiveAudioSession {
            ownsActiveAudioSession = false
            LioAudioGuideSessionHelper.deactivateSpokenAudio()
        }
        #endif
    }

    private func activateSessionIfNeeded() {
        #if os(iOS)
        LioAudioGuideSessionHelper.activateSpokenAudio()
        ownsActiveAudioSession = true
        #endif
    }

    private func deactivateSessionIfOwned() {
        #if os(iOS)
        guard ownsActiveAudioSession else { return }
        ownsActiveAudioSession = false
        LioAudioGuideSessionHelper.deactivateSpokenAudio()
        #endif
    }

    public func play(url: URL, rate: LioAudioGuidePlaybackRate) -> Bool {
        stop()
        guard let nextPlayer = try? AVAudioPlayer(contentsOf: url) else {
            return false
        }
        activateSessionIfNeeded()
        nextPlayer.delegate = self
        nextPlayer.enableRate = true
        nextPlayer.rate = Float(rate.rawValue)
        guard nextPlayer.prepareToPlay(), nextPlayer.play() else {
            nextPlayer.delegate = nil
            deactivateSessionIfOwned()
            return false
        }
        pausedByInterruption = false
        player = nextPlayer
        return true
    }

    public func setRate(_ rate: LioAudioGuidePlaybackRate) {
        guard let player else { return }
        player.enableRate = true
        player.rate = Float(rate.rawValue)
    }

    public func pause() {
        guard let player, player.isPlaying else { return }
        pausedByInterruption = false
        player.pause()
        onDidPausePlaying?()
    }

    public func resume() {
        guard let player, !player.isPlaying else { return }
        pausedByInterruption = false
        activateSessionIfNeeded()
        if player.play() {
            onDidResumePlaying?()
        }
    }

    public func stop() {
        pausedByInterruption = false
        if let current = player {
            current.delegate = nil
            current.stop()
            player = nil
        }
        deactivateSessionIfOwned()
    }

    #if os(iOS)
    private func handleAudioInterruption(typeRaw: UInt?, optionsRaw: UInt) {
        guard let typeRaw, let type = AVAudioSession.InterruptionType(rawValue: typeRaw) else { return }
        switch type {
        case .began:
            if let current = player, current.isPlaying {
                pausedByInterruption = true
                current.pause()
                onDidPausePlaying?()
            }
        case .ended:
            let options = AVAudioSession.InterruptionOptions(rawValue: optionsRaw)
            if pausedByInterruption, options.contains(.shouldResume), let current = player, !current.isPlaying {
                pausedByInterruption = false
                activateSessionIfNeeded()
                if current.play() {
                    onDidResumePlaying?()
                }
            } else {
                pausedByInterruption = false
            }
        @unknown default:
            break
        }
    }
    #endif

    public nonisolated func audioPlayerDidFinishPlaying(_ player: AVAudioPlayer, successfully flag: Bool) {
        let finishedID = ObjectIdentifier(player)
        Task { @MainActor [weak self] in
            guard let self, let current = self.player, ObjectIdentifier(current) == finishedID else { return }
            self.pausedByInterruption = false
            current.delegate = nil
            self.player = nil
            self.deactivateSessionIfOwned()
            self.onDidFinishPlaying?()
        }
    }
}

#if os(iOS)
/// Ephemeral on-device `CLLocationManager` bridge; forwards raw WGS-84 fixes transiently without ever saving them.
@MainActor
private final class LioAudioGuideLocationBridge: NSObject, CLLocationManagerDelegate, LioAudioGuideLocationControlling {
    private nonisolated(unsafe) let manager = CLLocationManager()
    private var isActive = false

    var onFix: (@MainActor (Double, Double, Double) -> Void)?
    var onAuthorizationDenied: (@MainActor () -> Void)?

    override init() {
        super.init()
        manager.delegate = self
        manager.desiredAccuracy = kCLLocationAccuracyNearestTenMeters
        manager.distanceFilter = 15
    }

    deinit {
        manager.delegate = nil
        manager.stopUpdatingLocation()
    }

    func start() {
        isActive = true
        let auth = manager.authorizationStatus
        switch auth {
        case .notDetermined:
            manager.requestWhenInUseAuthorization()
        case .authorizedWhenInUse, .authorizedAlways:
            manager.startUpdatingLocation()
        case .denied, .restricted:
            isActive = false
            manager.stopUpdatingLocation()
            onAuthorizationDenied?()
        @unknown default:
            isActive = false
            manager.stopUpdatingLocation()
        }
    }

    func stop() {
        isActive = false
        manager.stopUpdatingLocation()
    }

    nonisolated func locationManagerDidChangeAuthorization(_ manager: CLLocationManager) {
        let status = manager.authorizationStatus
        Task { @MainActor [weak self] in
            guard let self else { return }
            switch status {
            case .authorizedWhenInUse, .authorizedAlways:
                if self.isActive {
                    self.manager.startUpdatingLocation()
                } else {
                    self.manager.stopUpdatingLocation()
                }
            case .denied, .restricted:
                let wasActive = self.isActive
                self.isActive = false
                self.manager.stopUpdatingLocation()
                if wasActive {
                    self.onAuthorizationDenied?()
                }
            case .notDetermined:
                if !self.isActive {
                    self.manager.stopUpdatingLocation()
                }
            @unknown default:
                self.isActive = false
                self.manager.stopUpdatingLocation()
            }
        }
    }

    nonisolated func locationManager(_ manager: CLLocationManager, didUpdateLocations locations: [CLLocation]) {
        guard let latest = locations.last(where: { $0.horizontalAccuracy >= 0 && CLLocationCoordinate2DIsValid($0.coordinate) }) else {
            return
        }
        let lat = latest.coordinate.latitude
        let lng = latest.coordinate.longitude
        let acc = latest.horizontalAccuracy
        Task { @MainActor [weak self] in
            guard let self, self.isActive else { return }
            self.onFix?(lat, lng, acc)
        }
    }
}
#endif

/// Native 8-language offline GPS audio guide playback & geofence state machine.
///
/// - Zero location persistence or server upload: GPS fixes are evaluated transiently in memory only.
/// - Zero inline date or number formatter allocations on hot paths.
/// - Controlled entitlement gate (`isAudioGuideUnlocked`): free Chapter 1 previews at every landmark.
/// - Fail-closed ADR-0018 & Apple 3.1.1 compliance filtering on initialization.
@MainActor
@Observable
public final class LioAudioGuideEngine {
    public enum CatalogMode: String, CaseIterable, Equatable, Sendable {
        case flagship
        case deepTours
    }

    public enum PlaybackState: String, Equatable, Sendable {
        case idle
        case playing
        case paused
        case finished
    }

    private enum ActiveDriverMode {
        case none
        case speech
        case audioFile
    }

    public let packs: [LioAudioGuidePack]
    public private(set) var deepTourPacks: [LioAudioGuidePack]
    public let cache: any LioAudioGuideCacheProtocol
    private let speechDriver: any LioAudioGuideSpeechDriver
    private let audioFileDriver: any LioAudioGuideAudioFileDriver
    private var locationController: (any LioAudioGuideLocationControlling)?
    private var geofenceEvaluator: LioAudioGuideGeofenceEvaluator
    private var activeLanguage: LioLanguage = .english
    private var activeDriverMode: ActiveDriverMode = .none
    private var shouldHydrateBundledDeepTours: Bool
    private let preferredInitialCity: LioAudioGuideCity?
    #if os(iOS)
    private nonisolated(unsafe) var remoteCommandTokens: [(command: MPRemoteCommand, token: Any)] = []
    #endif

    /// Optional pre-authorization / consent gate invoked before arming live GPS geofencing.
    public var onBeforeRequestLocationPermission: (@MainActor () -> Bool)?

    public var catalogMode: CatalogMode = .flagship
    public var selectedCity: LioAudioGuideCity
    public var activePackID: String
    public var activeStopID: String
    public var playbackState: PlaybackState = .idle
    public var playbackRate: LioAudioGuidePlaybackRate = .normal
    public var isAudioGuideUnlocked: Bool
    public var isGeofenceArmed: Bool = false
    public var lastGeofenceEvaluation: LioAudioGuideGeofenceEvaluation?
    public var noticeCopy: LioAudioGuideCopy?
    public var lastPlaybackSourceWasCachedFile: Bool = false
    /// True while pre-recorded GPS guide narration was paused specifically for a Call Lio "Ask Lio" interruption.
    public private(set) var suspendedPlaybackForCallLio: Bool = false

    public init(
        packs: [LioAudioGuidePack]? = nil,
        deepTourPacks: [LioAudioGuidePack]? = nil,
        initialCity: LioAudioGuideCity? = nil,
        loadDeepToursSynchronously: Bool = true,
        entitlement: any LioAudioGuideEntitlementProviding = LioAudioGuideEntitlementGate(isAudioGuideUnlocked: false),
        cache: any LioAudioGuideCacheProtocol = LioAudioGuideLocalCache(directoryURL: LioAudioGuideLocalCache.defaultDirectoryURL()),
        speechDriver: (any LioAudioGuideSpeechDriver)? = nil,
        audioFileDriver: (any LioAudioGuideAudioFileDriver)? = nil,
        locationController: (any LioAudioGuideLocationControlling)? = nil,
        cooldownSeconds: Double = LioAudioGuideGeofenceEvaluator.defaultCooldownSeconds
    ) {
        self.preferredInitialCity = initialCity
        // Built-in static packs are pre-verified once per process; caller-injected arrays are strictly filtered fail-closed.
        let resolvedPacks: [LioAudioGuidePack]
        if let injectedPacks = packs {
            let compliantInput = injectedPacks.filter(LioAudioGuideCompliance.isPackCompliant)
            resolvedPacks = compliantInput.isEmpty ? LioAudioGuideData.verifiedFlagshipPacks : compliantInput
        } else {
            resolvedPacks = LioAudioGuideData.verifiedFlagshipPacks
        }
        self.packs = resolvedPacks

        let resolvedDeepTours: [LioAudioGuidePack]
        if let injectedDeepTours = deepTourPacks {
            resolvedDeepTours = injectedDeepTours.filter(LioAudioGuideCompliance.isPackCompliant)
            self.shouldHydrateBundledDeepTours = false
        } else if loadDeepToursSynchronously {
            resolvedDeepTours = LioAudioGuideData.deepTourPacks
            self.shouldHydrateBundledDeepTours = false
        } else {
            resolvedDeepTours = []
            self.shouldHydrateBundledDeepTours = true
        }
        self.deepTourPacks = resolvedDeepTours
        self.cache = cache
        self.isAudioGuideUnlocked = entitlement.isAudioGuideUnlocked
        let sDriver = speechDriver ?? LioAVSpeechAudioGuideDriver()
        let fDriver = audioFileDriver ?? LioAVAudioFileGuideDriver()
        self.speechDriver = sDriver
        self.audioFileDriver = fDriver
        self.locationController = locationController
        self.geofenceEvaluator = LioAudioGuideGeofenceEvaluator(cooldownSeconds: cooldownSeconds)

        let initialPack: LioAudioGuidePack
        let initialMode: CatalogMode
        if let targetCity = initialCity {
            if let flagshipMatch = resolvedPacks.first(where: { $0.city == targetCity }) {
                initialPack = flagshipMatch
                initialMode = .flagship
            } else if let deepMatch = resolvedDeepTours.first(where: { $0.city == targetCity }) {
                initialPack = deepMatch
                initialMode = .deepTours
            } else {
                initialPack = resolvedPacks[0]
                initialMode = .flagship
            }
        } else {
            initialPack = resolvedPacks[0]
            initialMode = .flagship
        }
        self.catalogMode = initialMode
        self.selectedCity = initialPack.city
        self.activePackID = initialPack.id
        self.activeStopID = initialPack.stops[0].id

        sDriver.onDidFinishSpeaking = { [weak self] in
            self?.handlePlaybackFinished(from: .speech)
        }
        sDriver.onDidCancelSpeaking = { [weak self] in
            self?.handlePlaybackCancelled(from: .speech)
        }
        sDriver.onDidPauseSpeaking = { [weak self] in
            self?.handlePlaybackPaused(from: .speech)
        }
        sDriver.onDidResumeSpeaking = { [weak self] in
            self?.handlePlaybackResumed(from: .speech)
        }
        fDriver.onDidFinishPlaying = { [weak self] in
            self?.handlePlaybackFinished(from: .audioFile)
        }
        fDriver.onDidPausePlaying = { [weak self] in
            self?.handlePlaybackPaused(from: .audioFile)
        }
        fDriver.onDidResumePlaying = { [weak self] in
            self?.handlePlaybackResumed(from: .audioFile)
        }
        if let locationController {
            wireLocationController(locationController)
        }
    }

    deinit {
        #if os(iOS)
        let pendingTokens = remoteCommandTokens
        remoteCommandTokens.removeAll()
        if !pendingTokens.isEmpty {
            nonisolated(unsafe) let cleanupTokens = pendingTokens
            let cleanup = {
                for item in cleanupTokens {
                    item.command.removeTarget(item.token)
                }
                MPNowPlayingInfoCenter.default().nowPlayingInfo = nil
            }
            if Thread.isMainThread {
                cleanup()
            } else {
                DispatchQueue.main.async(execute: cleanup)
            }
        }
        #endif
    }

    /// Maps every supported Go2China `LioLanguage` to an explicit BCP-47 `AVSpeechSynthesisVoice` tag.
    public static func speechVoiceIdentifier(for language: LioLanguage) -> String {
        switch language {
        case .english: "en-US"
        case .chinese: "zh-CN"
        case .french: "fr-FR"
        case .japanese: "ja-JP"
        case .russian: "ru-RU"
        case .spanish: "es-ES"
        case .korean: "ko-KR"
        case .german: "de-DE"
        }
    }

    /// Selects the natural TTS voice matching a stop's narration script policy (`zh-CN` / `en-US` for bilingual masters).
    public static func speechVoiceIdentifier(
        for language: LioLanguage,
        policy: LioAudioGuideNarrationLanguagePolicy
    ) -> String {
        switch policy {
        case .allEightLanguages:
            speechVoiceIdentifier(for: language)
        case .bilingualMasterEnZh:
            language == .chinese ? "zh-CN" : "en-US"
        }
    }

    /// Selects the exact TTS voice when a stop natively supports `language`, falling back safely to `en-US`.
    public static func speechVoiceIdentifier(
        for language: LioLanguage,
        stop: LioAudioGuideStop
    ) -> String {
        let resolved = stop.resolvedScriptLanguage(for: language)
        return speechVoiceIdentifier(for: resolved)
    }

    /// Pure integer duration formatting (`M:SS`), avoiding inline formatter allocations.
    public static func formatDuration(_ seconds: Int) -> String {
        let clamped = max(0, seconds)
        let mins = clamped / 60
        let secs = clamped % 60
        return secs < 10 ? "\(mins):0\(secs)" : "\(mins):\(secs)"
    }

    public var activeCatalogPacks: [LioAudioGuidePack] {
        switch catalogMode {
        case .flagship:
            packs
        case .deepTours:
            deepTourPacks.isEmpty ? packs : deepTourPacks
        }
    }

    public var cityPacks: [LioAudioGuidePack] {
        activeCatalogPacks.filter { $0.city == selectedCity }
    }

    public var activePack: LioAudioGuidePack {
        activeCatalogPacks.first { $0.id == activePackID }
            ?? packs.first { $0.id == activePackID }
            ?? deepTourPacks.first { $0.id == activePackID }
            ?? activeCatalogPacks[0]
    }

    public var activeStop: LioAudioGuideStop {
        activePack.stops.first { $0.id == activeStopID } ?? activePack.stops[0]
    }

    public var canGoPrevious: Bool {
        guard let idx = activePack.stops.firstIndex(where: { $0.id == activeStop.id }) else { return false }
        return idx > 0
    }

    public var canGoNext: Bool {
        guard let idx = activePack.stops.firstIndex(where: { $0.id == activeStop.id }) else { return false }
        return idx + 1 < activePack.stops.count
    }

    public func isStopAccessible(_ stop: LioAudioGuideStop) -> Bool {
        stop.isAccessible(isAudioGuideUnlocked: isAudioGuideUnlocked)
    }

    public func setAudioGuideUnlocked(_ unlocked: Bool) {
        isAudioGuideUnlocked = unlocked
        if unlocked {
            noticeCopy = nil
        }
    }

    /// Synchronizes active runtime language (restarting live playback seamlessly in the new language).
    public func updateLanguage(_ nextLanguage: LioLanguage) {
        guard activeLanguage != nextLanguage else { return }
        activeLanguage = nextLanguage
        switch playbackState {
        case .playing:
            _ = playCurrent(language: nextLanguage)
        case .paused:
            stop()
        case .idle, .finished:
            break
        }
    }

    /// Asynchronously hydrates bundled 20-city deep tours off the main thread when initialized deferred.
    public func loadBundledDeepToursIfNeeded() async {
        guard shouldHydrateBundledDeepTours else { return }
        shouldHydrateBundledDeepTours = false
        let loaded = await LioAudioGuideData.loadBundledDeepTourPacksAsync()
        if deepTourPacks.isEmpty {
            deepTourPacks = loaded
            if let targetCity = preferredInitialCity,
               activePack.city != targetCity,
               let firstPreferred = loaded.first(where: { $0.city == targetCity }) {
                catalogMode = .deepTours
                selectedCity = targetCity
                activePackID = firstPreferred.id
                activeStopID = firstPreferred.stops[0].id
                noticeCopy = nil
            } else if cityPacks.isEmpty, let first = loaded.first(where: { $0.city == selectedCity }) {
                catalogMode = .deepTours
                activePackID = first.id
                activeStopID = first.stops[0].id
                noticeCopy = nil
            }
        }
    }

    public var availableCities: [LioAudioGuideCity] {
        let populated = Set(packs.map(\.city)).union(deepTourPacks.map(\.city))
        return LioAudioGuideCity.allCases.filter { populated.contains($0) }
    }

    public func selectCatalogMode(_ mode: CatalogMode) {
        let resolvedMode: CatalogMode = (mode == .deepTours && deepTourPacks.isEmpty) ? .flagship : mode
        guard catalogMode != resolvedMode else { return }
        stop()
        catalogMode = resolvedMode
        lastGeofenceEvaluation = nil
        noticeCopy = nil
        let targetPacks = activeCatalogPacks
        if let cityMatch = targetPacks.first(where: { $0.city == selectedCity }) ?? targetPacks.first {
            selectedCity = cityMatch.city
            activePackID = cityMatch.id
            activeStopID = cityMatch.stops[0].id
        }
    }

    public func selectCity(_ city: LioAudioGuideCity) {
        selectedCity = city
        lastGeofenceEvaluation = nil
        if activePack.city != city {
            if let first = activeCatalogPacks.first(where: { $0.city == city }) {
                stop()
                activePackID = first.id
                activeStopID = first.stops[0].id
                noticeCopy = nil
            } else if let firstDeep = deepTourPacks.first(where: { $0.city == city }) {
                stop()
                catalogMode = .deepTours
                activePackID = firstDeep.id
                activeStopID = firstDeep.stops[0].id
                noticeCopy = nil
            }
        }
    }

    public func selectPack(_ packID: String) {
        if let pack = activeCatalogPacks.first(where: { $0.id == packID }) {
            stop()
            selectedCity = pack.city
            activePackID = pack.id
            activeStopID = pack.stops[0].id
            lastGeofenceEvaluation = nil
            noticeCopy = nil
            return
        }
        if let deepPack = deepTourPacks.first(where: { $0.id == packID }) {
            stop()
            catalogMode = .deepTours
            selectedCity = deepPack.city
            activePackID = deepPack.id
            activeStopID = deepPack.stops[0].id
            lastGeofenceEvaluation = nil
            noticeCopy = nil
            return
        }
        if let flagshipPack = packs.first(where: { $0.id == packID }) {
            stop()
            catalogMode = .flagship
            selectedCity = flagshipPack.city
            activePackID = flagshipPack.id
            activeStopID = flagshipPack.stops[0].id
            lastGeofenceEvaluation = nil
            noticeCopy = nil
        }
    }

    public func selectStop(_ stopID: String) {
        guard let match = findStop(id: stopID) else { return }
        stop()
        catalogMode = (match.pack.kind == .deepTour && !deepTourPacks.isEmpty) ? .deepTours : .flagship
        selectedCity = match.pack.city
        activePackID = match.pack.id
        activeStopID = match.stop.id
        noticeCopy = match.stop.isAccessible(isAudioGuideUnlocked: isAudioGuideUnlocked)
            ? nil
            : LioAudioGuideData.previewGateNotice
    }

    @discardableResult
    public func playCurrent(language: LioLanguage) -> Bool {
        play(stop: activeStop, in: activePack, language: language)
    }

    @discardableResult
    public func play(stop: LioAudioGuideStop, in pack: LioAudioGuidePack, language: LioLanguage) -> Bool {
        activeLanguage = language
        catalogMode = (pack.kind == .deepTour && !deepTourPacks.isEmpty) ? .deepTours : .flagship
        selectedCity = pack.city
        activePackID = pack.id
        activeStopID = stop.id

        guard stop.isAccessible(isAudioGuideUnlocked: isAudioGuideUnlocked) else {
            self.stop()
            noticeCopy = LioAudioGuideData.previewGateNotice
            return false
        }

        noticeCopy = nil
        let resolvedLang = stop.resolvedScriptLanguage(for: language)
        let candidateCacheLanguages: [LioLanguage] = resolvedLang == language ? [language] : [language, resolvedLang]
        for candidateLang in candidateCacheLanguages {
            if let cachedURL = cache.cachedAudioURL(forStopID: stop.id, language: candidateLang) {
                speechDriver.stop()
                if audioFileDriver.play(url: cachedURL, rate: playbackRate) {
                    activeDriverMode = .audioFile
                    lastPlaybackSourceWasCachedFile = true
                    playbackState = .playing
                    configureRemoteCommandsIfNeeded()
                    updateNowPlayingInfo(isPlaying: true)
                    return true
                }
                // Cached audio decode/play failed: try fallback language or fall back gracefully to offline voice synthesis.
                audioFileDriver.stop()
            }
        }
        audioFileDriver.stop()

        lastPlaybackSourceWasCachedFile = false
        let narrationText = stop.script.text(resolvedLang)
        let voiceID = Self.speechVoiceIdentifier(for: language, stop: stop)
        activeDriverMode = .speech
        speechDriver.speak(text: narrationText, voiceIdentifier: voiceID, rate: playbackRate)
        playbackState = .playing
        configureRemoteCommandsIfNeeded()
        updateNowPlayingInfo(isPlaying: true)
        return true
    }

    public func togglePlayPause(language: LioLanguage) {
        activeLanguage = language
        switch playbackState {
        case .playing:
            pause()
        case .paused:
            resume()
        case .idle, .finished:
            _ = playCurrent(language: language)
        }
    }

    public func pause() {
        guard playbackState == .playing else { return }
        switch activeDriverMode {
        case .audioFile:
            audioFileDriver.pause()
        case .speech:
            speechDriver.pause()
        case .none:
            break
        }
        playbackState = .paused
        updateNowPlayingInfo(isPlaying: false)
    }

    public func resume() {
        guard playbackState == .paused else { return }
        switch activeDriverMode {
        case .audioFile:
            audioFileDriver.resume()
        case .speech:
            speechDriver.resume()
        case .none:
            break
        }
        playbackState = .playing
        updateNowPlayingInfo(isPlaying: true)
    }

    public func stop() {
        suspendedPlaybackForCallLio = false
        activeDriverMode = .none
        audioFileDriver.stop()
        speechDriver.stop()
        playbackState = .idle
        clearNowPlayingInfo()
    }

    /// Pauses active pre-recorded narration and captures the exact `tour_id`, `waypoint_id`, and `place_id`
    /// handoff context for Call Lio ("Ask Lio" interrupt).
    public func prepareCallLioInterrupt(language: LioLanguage? = nil) -> LioCallLioAudioGuideContext {
        let resolvedLang = language ?? activeLanguage
        let wasPlaying = (playbackState == .playing)
        if wasPlaying {
            pause()
            suspendedPlaybackForCallLio = true
        } else {
            suspendedPlaybackForCallLio = false
        }
        return LioCallLioAudioGuideContext(
            tourID: activePack.id,
            waypointID: activeStop.id,
            placeID: activeStop.placeID,
            city: activePack.city,
            tourTitle: activePack.title.text(resolvedLang),
            waypointTitle: activeStop.title.text(resolvedLang),
            wasPlayingBeforeCall: wasPlaying
        )
    }

    /// Automatically resumes pre-recorded guide narration if it was paused for Call Lio.
    @discardableResult
    public func resumeAfterCallLioIfNeeded() -> Bool {
        guard suspendedPlaybackForCallLio else { return false }
        suspendedPlaybackForCallLio = false
        if playbackState == .paused {
            resume()
            noticeCopy = LioAudioGuideData.askLioAutoResumedNotice
            return true
        }
        return false
    }

    @discardableResult
    public func nextStop(language: LioLanguage) -> Bool {
        let stops = activePack.stops
        guard let idx = stops.firstIndex(where: { $0.id == activeStop.id }),
              idx + 1 < stops.count else {
            return false
        }
        let target = stops[idx + 1]
        return play(stop: target, in: activePack, language: language)
    }

    @discardableResult
    public func previousStop(language: LioLanguage) -> Bool {
        let stops = activePack.stops
        guard let idx = stops.firstIndex(where: { $0.id == activeStop.id }),
              idx > 0 else {
            return false
        }
        let target = stops[idx - 1]
        return play(stop: target, in: activePack, language: language)
    }

    public func cyclePlaybackRate(language: LioLanguage) {
        setPlaybackRate(playbackRate.next, language: language)
    }

    public func setPlaybackRate(_ nextRate: LioAudioGuidePlaybackRate, language: LioLanguage) {
        playbackRate = nextRate
        guard playbackState == .playing else { return }
        switch activeDriverMode {
        case .audioFile:
            audioFileDriver.setRate(nextRate)
            updateNowPlayingInfo(isPlaying: true)
        case .speech:
            _ = playCurrent(language: language)
        case .none:
            break
        }
    }

    public func resetGeofenceSession() {
        geofenceEvaluator.reset()
        lastGeofenceEvaluation = nil
    }

    /// Evaluates a single transient GPS sample locally on-device using monotonic uptime by default.
    /// User latitude & longitude are NEVER saved to properties, disk, or logs.
    @discardableResult
    public func processLocationSample(
        latitude: Double,
        longitude: Double,
        coordinateSystem: LioAudioGuideCoordinateSystem = .gcj02,
        horizontalAccuracyMeters: Double? = nil,
        language: LioLanguage,
        now: Double = ProcessInfo.processInfo.systemUptime
    ) -> LioAudioGuideGeofenceEvaluation {
        activeLanguage = language
        let allStops = activeCatalogPacks.flatMap(\.geofencedStops)
        let evaluation = geofenceEvaluator.evaluate(
            latitude: latitude,
            longitude: longitude,
            coordinateSystem: coordinateSystem,
            horizontalAccuracyMeters: horizontalAccuracyMeters,
            stops: allStops,
            now: now,
            isAudioGuideUnlocked: isAudioGuideUnlocked
        )
        lastGeofenceEvaluation = evaluation

        switch evaluation.status {
        case .triggered:
            if let stopID = evaluation.stopID, let match = findStop(id: stopID) {
                _ = play(stop: match.stop, in: match.pack, language: language)
            }
        case .lockedPreviewOnly:
            if let stopID = evaluation.stopID, let match = findStop(id: stopID) {
                selectedCity = match.pack.city
                activePackID = match.pack.id
                activeStopID = match.stop.id
            }
            noticeCopy = LioAudioGuideData.previewGateNotice
        case .insideDebounced, .cooldownSuppressed, .outside, .lowAccuracy, .invalidCoordinate:
            break
        }
        return evaluation
    }

    public func handleLocationAuthorizationDenied() {
        isGeofenceArmed = false
        locationController?.stop()
        noticeCopy = LioAudioGuideData.locationPermissionDeniedNotice
    }

    public func setGeofenceArmed(_ armed: Bool, language: LioLanguage) {
        activeLanguage = language
        if armed {
            if let gate = onBeforeRequestLocationPermission, !gate() {
                handleLocationAuthorizationDenied()
                return
            }
            isGeofenceArmed = true
            if noticeCopy == LioAudioGuideData.locationPermissionDeniedNotice {
                noticeCopy = nil
            }
            #if os(iOS)
            if locationController == nil {
                let bridge = LioAudioGuideLocationBridge()
                wireLocationController(bridge)
                locationController = bridge
            }
            #endif
            locationController?.start()
        } else {
            isGeofenceArmed = false
            locationController?.stop()
        }
    }

    /// Returns `false` when disappearance is caused solely by presenting the Call Lio interrupt cover
    /// so paused pre-recorded guide state is preserved for automatic post-call resume (P1-1).
    public func shouldTearDownOnDisappear(hasStandaloneCallSession: Bool = false) -> Bool {
        !suspendedPlaybackForCallLio && !hasStandaloneCallSession
    }

    public func tearDownLiveResources() {
        stop()
        tearDownRemoteCommands()
        isGeofenceArmed = false
        locationController?.stop()
    }

    // MARK: - Lock Screen & Control Center Background Audio Controls (Apple 2.5.4)

    private func configureRemoteCommandsIfNeeded() {
        #if os(iOS)
        guard remoteCommandTokens.isEmpty else { return }
        let center = MPRemoteCommandCenter.shared()

        center.playCommand.isEnabled = true
        let playToken = center.playCommand.addTarget { [weak self] _ in
            Task { @MainActor [weak self] in
                guard let self else { return }
                if self.playbackState == .paused {
                    self.resume()
                } else if self.playbackState != .playing {
                    _ = self.playCurrent(language: self.activeLanguage)
                }
            }
            return .success
        }

        center.pauseCommand.isEnabled = true
        let pauseToken = center.pauseCommand.addTarget { [weak self] _ in
            Task { @MainActor [weak self] in
                self?.pause()
            }
            return .success
        }

        center.togglePlayPauseCommand.isEnabled = true
        let toggleToken = center.togglePlayPauseCommand.addTarget { [weak self] _ in
            Task { @MainActor [weak self] in
                guard let self else { return }
                self.togglePlayPause(language: self.activeLanguage)
            }
            return .success
        }

        center.nextTrackCommand.isEnabled = true
        let nextToken = center.nextTrackCommand.addTarget { [weak self] _ in
            Task { @MainActor [weak self] in
                guard let self else { return }
                _ = self.nextStop(language: self.activeLanguage)
            }
            return .success
        }

        center.previousTrackCommand.isEnabled = true
        let prevToken = center.previousTrackCommand.addTarget { [weak self] _ in
            Task { @MainActor [weak self] in
                guard let self else { return }
                _ = self.previousStop(language: self.activeLanguage)
            }
            return .success
        }

        remoteCommandTokens = [
            (center.playCommand, playToken),
            (center.pauseCommand, pauseToken),
            (center.togglePlayPauseCommand, toggleToken),
            (center.nextTrackCommand, nextToken),
            (center.previousTrackCommand, prevToken),
        ]
        #endif
    }

    private func tearDownRemoteCommands() {
        #if os(iOS)
        for item in remoteCommandTokens {
            item.command.removeTarget(item.token)
        }
        remoteCommandTokens.removeAll()
        #endif
    }

    private func updateNowPlayingInfo(isPlaying: Bool) {
        #if os(iOS)
        let stop = activeStop
        let pack = activePack
        MPNowPlayingInfoCenter.default().nowPlayingInfo = [
            MPMediaItemPropertyTitle: stop.title.text(activeLanguage),
            MPMediaItemPropertyAlbumTitle: pack.venueName.text(activeLanguage),
            MPMediaItemPropertyArtist: LioAudioGuideData.screenTitle.text(activeLanguage),
            MPMediaItemPropertyPlaybackDuration: TimeInterval(stop.durationSeconds),
            MPNowPlayingInfoPropertyPlaybackRate: isPlaying ? playbackRate.rawValue : 0.0,
        ]
        #else
        _ = isPlaying
        #endif
    }

    private func clearNowPlayingInfo() {
        #if os(iOS)
        MPNowPlayingInfoCenter.default().nowPlayingInfo = nil
        #endif
    }

    private func wireLocationController(_ controller: any LioAudioGuideLocationControlling) {
        controller.onFix = { [weak self] lat, lng, acc in
            guard let self, self.isGeofenceArmed else { return }
            self.processLocationSample(
                latitude: lat,
                longitude: lng,
                coordinateSystem: .wgs84,
                horizontalAccuracyMeters: acc,
                language: self.activeLanguage,
                now: ProcessInfo.processInfo.systemUptime
            )
        }
        controller.onAuthorizationDenied = { [weak self] in
            self?.handleLocationAuthorizationDenied()
        }
    }

    private func handlePlaybackFinished(from mode: ActiveDriverMode) {
        guard activeDriverMode == mode, playbackState == .playing else { return }
        activeDriverMode = .none
        playbackState = .finished
        clearNowPlayingInfo()
    }

    private func handlePlaybackCancelled(from mode: ActiveDriverMode) {
        guard activeDriverMode == mode else { return }
        activeDriverMode = .none
        playbackState = .idle
        clearNowPlayingInfo()
    }

    private func handlePlaybackPaused(from mode: ActiveDriverMode) {
        guard activeDriverMode == mode, playbackState == .playing else { return }
        playbackState = .paused
        updateNowPlayingInfo(isPlaying: false)
    }

    private func handlePlaybackResumed(from mode: ActiveDriverMode) {
        guard activeDriverMode == mode, playbackState == .paused else { return }
        playbackState = .playing
        updateNowPlayingInfo(isPlaying: true)
    }

    private func findStop(id: String) -> (pack: LioAudioGuidePack, stop: LioAudioGuideStop)? {
        for pack in activeCatalogPacks {
            if let stop = pack.stops.first(where: { $0.id == id }) {
                return (pack, stop)
            }
        }
        for pack in packs + deepTourPacks {
            if let stop = pack.stops.first(where: { $0.id == id }) {
                return (pack, stop)
            }
        }
        return nil
    }
}
