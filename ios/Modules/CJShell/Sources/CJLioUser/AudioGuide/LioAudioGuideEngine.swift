import AVFoundation
import Foundation
import Observation
#if os(iOS)
import CoreLocation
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
        self.cooldownSeconds = max(0.0, cooldownSeconds.isFinite ? cooldownSeconds : Self.defaultCooldownSeconds)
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
        guard !fenced.isEmpty else {
            return LioAudioGuideGeofenceEvaluation(
                status: .outside,
                stopID: nil,
                packID: nil,
                distanceMeters: nil,
                requiresUnlock: false,
                activeStopIDs: activeStopIDs.sorted()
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
            return LioAudioGuideGeofenceEvaluation(
                status: .outside,
                stopID: nil,
                packID: nil,
                distanceMeters: nil,
                requiresUnlock: false,
                activeStopIDs: activeStopIDs.sorted()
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
            activeStopIDs.insert(entry.stop.id)
            let roundedDistance = (entry.distance * 100.0).rounded() / 100.0

            if let previousTimestamp = lastTriggeredAt[entry.stop.id], (now - previousTimestamp) < cooldownSeconds {
                return LioAudioGuideGeofenceEvaluation(
                    status: .cooldownSuppressed,
                    stopID: entry.stop.id,
                    packID: entry.stop.packID,
                    distanceMeters: roundedDistance,
                    requiresUnlock: false,
                    activeStopIDs: activeStopIDs.sorted()
                )
            }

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
    func speak(text: String, voiceIdentifier: String, rate: LioAudioGuidePlaybackRate)
    func pause()
    func resume()
    func stop()
}

/// On-device zero-cost `AVSpeechSynthesizer` driver supporting all 8 Go2China runtime languages offline.
@MainActor
public final class LioAVSpeechAudioGuideDriver: NSObject, LioAudioGuideSpeechDriver, AVSpeechSynthesizerDelegate {
    private let synthesizer = AVSpeechSynthesizer()
    private var playbackGeneration: UInt64 = 0
    public var onDidFinishSpeaking: (@MainActor () -> Void)?

    public override init() {
        super.init()
        synthesizer.delegate = self
    }

    public func speak(text: String, voiceIdentifier: String, rate: LioAudioGuidePlaybackRate) {
        playbackGeneration &+= 1
        synthesizer.stopSpeaking(at: .immediate)
        #if os(iOS)
        let session = AVAudioSession.sharedInstance()
        try? session.setCategory(.playback, mode: .spokenAudio, options: [.duckOthers])
        try? session.setActive(true)
        #endif
        let utterance = AVSpeechUtterance(string: text)
        utterance.voice = AVSpeechSynthesisVoice(language: voiceIdentifier)
        utterance.rate = rate.utteranceRate(
            defaultRate: AVSpeechUtteranceDefaultSpeechRate,
            minRate: AVSpeechUtteranceMinimumSpeechRate,
            maxRate: AVSpeechUtteranceMaximumSpeechRate
        )
        synthesizer.speak(utterance)
    }

    public func pause() {
        guard synthesizer.isSpeaking else { return }
        _ = synthesizer.pauseSpeaking(at: .word)
    }

    public func resume() {
        guard synthesizer.isPaused else { return }
        _ = synthesizer.continueSpeaking()
    }

    public func stop() {
        playbackGeneration &+= 1
        synthesizer.stopSpeaking(at: .immediate)
    }

    public nonisolated func speechSynthesizer(_ synthesizer: AVSpeechSynthesizer, didFinish utterance: AVSpeechUtterance) {
        Task { @MainActor [weak self] in
            self?.onDidFinishSpeaking?()
        }
    }
}

#if os(iOS)
/// Ephemeral on-device `CLLocationManager` bridge; forwards raw WGS-84 fixes transiently without ever saving them.
@MainActor
private final class LioAudioGuideLocationBridge: NSObject, CLLocationManagerDelegate {
    private let manager = CLLocationManager()
    private let onFix: @MainActor (Double, Double, Double) -> Void

    init(onFix: @escaping @MainActor (Double, Double, Double) -> Void) {
        self.onFix = onFix
        super.init()
        manager.delegate = self
        manager.desiredAccuracy = kCLLocationAccuracyNearestTenMeters
        manager.distanceFilter = 15
    }

    func start() {
        let auth = manager.authorizationStatus
        if auth == .notDetermined {
            manager.requestWhenInUseAuthorization()
        } else if auth == .authorizedWhenInUse || auth == .authorizedAlways {
            manager.startUpdatingLocation()
        }
    }

    func stop() {
        manager.stopUpdatingLocation()
    }

    nonisolated func locationManagerDidChangeAuthorization(_ manager: CLLocationManager) {
        let status = manager.authorizationStatus
        Task { @MainActor [weak self] in
            guard let self else { return }
            if status == .authorizedWhenInUse || status == .authorizedAlways {
                self.manager.startUpdatingLocation()
            } else {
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
            self?.onFix(lat, lng, acc)
        }
    }
}
#endif

/// Native 8-language offline GPS audio guide playback & geofence state machine.
///
/// - Zero location persistence or server upload: GPS fixes are evaluated transiently in memory only.
/// - Zero inline date or number formatter allocations on hot paths.
/// - Controlled entitlement gate (`isAudioGuideUnlocked`): free Chapter 1 previews at every landmark.
@MainActor
@Observable
public final class LioAudioGuideEngine {
    public enum PlaybackState: String, Equatable, Sendable {
        case idle
        case playing
        case paused
        case finished
    }

    public let packs: [LioAudioGuidePack]
    public let cache: any LioAudioGuideCacheProtocol
    private let speechDriver: any LioAudioGuideSpeechDriver
    private var geofenceEvaluator: LioAudioGuideGeofenceEvaluator
    private var activeLanguage: LioLanguage = .english

    #if os(iOS)
    private var locationBridge: LioAudioGuideLocationBridge?
    #endif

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

    public init(
        packs: [LioAudioGuidePack] = LioAudioGuideData.packs,
        entitlement: any LioAudioGuideEntitlementProviding = LioAudioGuideEntitlementGate(isAudioGuideUnlocked: false),
        cache: any LioAudioGuideCacheProtocol = LioAudioGuideLocalCache(directoryURL: LioAudioGuideLocalCache.defaultDirectoryURL()),
        speechDriver: (any LioAudioGuideSpeechDriver)? = nil,
        cooldownSeconds: Double = LioAudioGuideGeofenceEvaluator.defaultCooldownSeconds
    ) {
        let resolvedPacks = packs.isEmpty ? LioAudioGuideData.packs : packs
        self.packs = resolvedPacks
        self.cache = cache
        self.isAudioGuideUnlocked = entitlement.isAudioGuideUnlocked
        let driver = speechDriver ?? LioAVSpeechAudioGuideDriver()
        self.speechDriver = driver
        self.geofenceEvaluator = LioAudioGuideGeofenceEvaluator(cooldownSeconds: cooldownSeconds)

        let firstPack = resolvedPacks[0]
        self.selectedCity = firstPack.city
        self.activePackID = firstPack.id
        self.activeStopID = firstPack.stops[0].id

        driver.onDidFinishSpeaking = { [weak self] in
            self?.handleSpeechFinished()
        }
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

    /// Pure integer duration formatting (`M:SS`), avoiding inline formatter allocations.
    public static func formatDuration(_ seconds: Int) -> String {
        let clamped = max(0, seconds)
        let mins = clamped / 60
        let secs = clamped % 60
        return secs < 10 ? "\(mins):0\(secs)" : "\(mins):\(secs)"
    }

    public var cityPacks: [LioAudioGuidePack] {
        packs.filter { $0.city == selectedCity }
    }

    public var activePack: LioAudioGuidePack {
        packs.first { $0.id == activePackID } ?? packs[0]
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

    public func selectCity(_ city: LioAudioGuideCity) {
        selectedCity = city
        if activePack.city != city, let first = packs.first(where: { $0.city == city }) {
            stop()
            activePackID = first.id
            activeStopID = first.stops[0].id
            noticeCopy = nil
        }
    }

    public func selectPack(_ packID: String) {
        guard let pack = packs.first(where: { $0.id == packID }) else { return }
        stop()
        selectedCity = pack.city
        activePackID = pack.id
        activeStopID = pack.stops[0].id
        noticeCopy = nil
    }

    public func selectStop(_ stopID: String) {
        guard let match = findStop(id: stopID) else { return }
        stop()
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
        selectedCity = pack.city
        activePackID = pack.id
        activeStopID = stop.id

        guard stop.isAccessible(isAudioGuideUnlocked: isAudioGuideUnlocked) else {
            speechDriver.stop()
            playbackState = .idle
            noticeCopy = LioAudioGuideData.previewGateNotice
            return false
        }

        noticeCopy = nil
        lastPlaybackSourceWasCachedFile = cache.hasCachedAudio(forStopID: stop.id, language: language)
        let narrationText = stop.script.text(language)
        let voiceID = Self.speechVoiceIdentifier(for: language)
        speechDriver.speak(text: narrationText, voiceIdentifier: voiceID, rate: playbackRate)
        playbackState = .playing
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
        speechDriver.pause()
        playbackState = .paused
    }

    public func resume() {
        guard playbackState == .paused else { return }
        speechDriver.resume()
        playbackState = .playing
    }

    public func stop() {
        speechDriver.stop()
        playbackState = .idle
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
        if playbackState == .playing {
            _ = playCurrent(language: language)
        }
    }

    public func resetGeofenceSession() {
        geofenceEvaluator.reset()
        lastGeofenceEvaluation = nil
    }

    /// Evaluates a single transient GPS sample locally on-device and triggers offline audio when entering a geofence.
    /// User latitude & longitude are NEVER saved to properties, disk, or logs.
    @discardableResult
    public func processLocationSample(
        latitude: Double,
        longitude: Double,
        coordinateSystem: LioAudioGuideCoordinateSystem = .gcj02,
        horizontalAccuracyMeters: Double? = nil,
        language: LioLanguage,
        now: Double = Date().timeIntervalSince1970
    ) -> LioAudioGuideGeofenceEvaluation {
        activeLanguage = language
        let allStops = packs.flatMap(\.geofencedStops)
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

    public func setGeofenceArmed(_ armed: Bool, language: LioLanguage) {
        activeLanguage = language
        isGeofenceArmed = armed
        #if os(iOS)
        if armed {
            if locationBridge == nil {
                locationBridge = LioAudioGuideLocationBridge { [weak self] lat, lng, acc in
                    guard let self, self.isGeofenceArmed else { return }
                    self.processLocationSample(
                        latitude: lat,
                        longitude: lng,
                        coordinateSystem: .wgs84,
                        horizontalAccuracyMeters: acc,
                        language: self.activeLanguage
                    )
                }
            }
            locationBridge?.start()
        } else {
            locationBridge?.stop()
        }
        #endif
    }

    public func tearDownLiveResources() {
        stop()
        #if os(iOS)
        locationBridge?.stop()
        locationBridge = nil
        #endif
        isGeofenceArmed = false
    }

    private func handleSpeechFinished() {
        guard playbackState == .playing else { return }
        playbackState = .finished
    }

    private func findStop(id: String) -> (pack: LioAudioGuidePack, stop: LioAudioGuideStop)? {
        for pack in packs {
            if let stop = pack.stops.first(where: { $0.id == id }) {
                return (pack, stop)
            }
        }
        return nil
    }
}
