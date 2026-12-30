import Foundation
import Testing
@testable import CJLioUser

@MainActor
private final class MockAudioGuideSpeechDriver: LioAudioGuideSpeechDriver {
    struct SpokenCall: Equatable {
        let text: String
        let voiceIdentifier: String
        let rate: LioAudioGuidePlaybackRate
    }

    var onDidFinishSpeaking: (@MainActor () -> Void)?
    private(set) var spokenCalls: [SpokenCall] = []
    private(set) var pauseCount = 0
    private(set) var resumeCount = 0
    private(set) var stopCount = 0

    func speak(text: String, voiceIdentifier: String, rate: LioAudioGuidePlaybackRate) {
        spokenCalls.append(SpokenCall(text: text, voiceIdentifier: voiceIdentifier, rate: rate))
    }

    func pause() {
        pauseCount += 1
    }

    func resume() {
        resumeCount += 1
    }

    func stop() {
        stopCount += 1
    }

    func simulateFinish() {
        onDidFinishSpeaking?()
    }
}

/// Build 113-E (`#2969`): 8-language GPS-geofenced city audio guide MVP test suite.
@Suite struct LioAudioGuideTests {
    private static let repoRoot: URL = {
        var url = URL(fileURLWithPath: #filePath)
        for _ in 0..<6 { url.deleteLastPathComponent() }
        return url
    }()

    private static let audioGuideSourcesDir = repoRoot
        .appendingPathComponent("ios/Modules/CJShell/Sources/CJLioUser/AudioGuide")

    // MARK: - 1. 3 Cities × 6 Core Landmarks × 8 Languages (Zero English Fallback)

    @Test func threeCitiesSixPacksAndAllStopsHaveCompleteEightLanguageParity() throws {
        #expect(LioAudioGuideCity.allCases == [.beijing, .shanghai, .xian])
        #expect(LioAudioGuideCity.beijing.adcode == "110000")
        #expect(LioAudioGuideCity.shanghai.adcode == "310000")
        #expect(LioAudioGuideCity.xian.adcode == "610100")

        #expect(LioAudioGuideData.packs.count == 6)
        #expect(LioAudioGuideData.packs.map(\.id) == [
            "beijing.palace-museum",
            "beijing.national-museum",
            "beijing.summer-palace",
            "shanghai.museum",
            "xian.qin-mausoleum-museum",
            "xian.shaanxi-history-museum",
        ])
        #expect(LioAudioGuideData.packs(for: .beijing).count == 3)
        #expect(LioAudioGuideData.packs(for: .shanghai).count == 1)
        #expect(LioAudioGuideData.packs(for: .xian).count == 2)

        let nonEN: [LioLanguage] = [.chinese, .french, .japanese, .russian, .spanish, .korean, .german]

        let uiBundles: [(String, LioAudioGuideCopy)] = [
            ("screenTitle", LioAudioGuideData.screenTitle),
            ("screenSubtitle", LioAudioGuideData.screenSubtitle),
            ("independentNoticeTitle", LioAudioGuideData.independentNoticeTitle),
            ("independentNoticeBody", LioAudioGuideData.independentNoticeBody),
            ("officialChannelActionLabel", LioAudioGuideData.officialChannelActionLabel),
            ("privacyBadgeTitle", LioAudioGuideData.privacyBadgeTitle),
            ("privacyBadgeDetail", LioAudioGuideData.privacyBadgeDetail),
            ("previewBadgeLabel", LioAudioGuideData.previewBadgeLabel),
            ("unlockedBadgeLabel", LioAudioGuideData.unlockedBadgeLabel),
            ("lockedBadgeLabel", LioAudioGuideData.lockedBadgeLabel),
            ("previewGateNotice", LioAudioGuideData.previewGateNotice),
            ("geofenceToggleLabel", LioAudioGuideData.geofenceToggleLabel),
            ("transcriptHeading", LioAudioGuideData.transcriptHeading),
            ("chaptersHeading", LioAudioGuideData.chaptersHeading),
            ("playLabel", LioAudioGuideData.playLabel),
            ("stopLabel", LioAudioGuideData.stopLabel),
            ("previousChapterLabel", LioAudioGuideData.previousChapterLabel),
            ("nextChapterLabel", LioAudioGuideData.nextChapterLabel),
            ("speedLabel", LioAudioGuideData.speedLabel),
            ("offlineVoiceTag", LioAudioGuideData.offlineVoiceTag),
        ]
        for (label, copy) in uiBundles {
            let en = copy.text(.english)
            #expect(!en.isEmpty, "\(label) EN empty")
            for lang in nonEN {
                let localized = copy.text(lang)
                #expect(!localized.isEmpty, "\(label) empty for \(lang.wireCode)")
                #expect(localized != en, "\(label) fell back to EN for \(lang.wireCode)")
            }
        }

        // Verify all geofence status labels localize across all 8 languages.
        for status in [
            LioAudioGuideTriggerStatus.triggered,
            .insideDebounced,
            .cooldownSuppressed,
            .outside,
            .lockedPreviewOnly,
            .lowAccuracy,
            .invalidCoordinate,
        ] {
            let copy = LioAudioGuideData.geofenceStatusLabel(status)
            let en = copy.text(.english)
            for lang in nonEN {
                #expect(copy.text(lang) != en, "status \(status) fell back to EN for \(lang.wireCode)")
            }
        }

        // Russian CLDR plurals for chapters count.
        #expect(LioAudioGuideData.chaptersCountLabel(1, language: .russian) == "1 глава")
        #expect(LioAudioGuideData.chaptersCountLabel(2, language: .russian) == "2 главы")
        #expect(LioAudioGuideData.chaptersCountLabel(5, language: .russian) == "5 глав")
        #expect(LioAudioGuideData.chaptersCountLabel(11, language: .russian) == "11 глав")
        #expect(LioAudioGuideData.chaptersCountLabel(21, language: .russian) == "21 глава")

        // Every pack and stop has full 8-language localization with zero English fallback.
        for pack in LioAudioGuideData.packs {
            #expect(LioAudioGuideCompliance.isPackCompliant(pack), "ADR-0018 check failed for \(pack.id)")
            #expect(pack.officialOnly)
            #expect(!pack.partnerLinks)
            #expect(!pack.includesTicket)

            for (field, bundle) in [
                ("title", pack.title),
                ("subtitle", pack.subtitle),
                ("venueName", pack.venueName),
                ("officialChannelName", pack.officialChannelName),
                ("officialBookingNote", pack.officialBookingNote),
            ] {
                let en = bundle.text(.english)
                for lang in nonEN {
                    let text = bundle.text(lang)
                    #expect(!text.isEmpty, "\(pack.id).\(field) empty for \(lang.wireCode)")
                    #expect(text != en, "\(pack.id).\(field) fell back to EN for \(lang.wireCode)")
                    #expect(!LioAudioGuideCompliance.containsForbiddenSteering(text))
                }
            }

            for stop in pack.stops {
                #expect(stop.anchor.isValid)
                #expect(stop.durationSeconds > 0)
                for (field, bundle) in [
                    ("title", stop.title),
                    ("summary", stop.summary),
                    ("script", stop.script),
                ] {
                    let en = bundle.text(.english)
                    for lang in nonEN {
                        let text = bundle.text(lang)
                        #expect(!text.isEmpty, "\(stop.id).\(field) empty for \(lang.wireCode)")
                        #expect(text != en, "\(stop.id).\(field) fell back to EN for \(lang.wireCode)")
                        #expect(!LioAudioGuideCompliance.containsForbiddenSteering(text))
                    }
                }
            }
        }
    }

    // MARK: - 2. Exact Knowledge Base Coordinate & Official URL Verification + Static Guards

    @Test func coordinatesOfficialURLsAndSourceComplianceGuardsMatchRepoStandards() throws {
        var placesByID: [String: (lat: Double, lng: Double)] = [:]
        for city in ["beijing", "shanghai", "xian"] {
            let fileURL = Self.repoRoot.appendingPathComponent("knowledge/places/\(city).v1.json")
            let data = try Data(contentsOf: fileURL)
            let doc = try #require(try JSONSerialization.jsonObject(with: data) as? [String: Any])
            let places = try #require(doc["places"] as? [[String: Any]])
            for place in places {
                if let id = place["id"] as? String,
                   let loc = place["location"] as? [String: Any],
                   let gcj = loc["gcj02"] as? [String: Any],
                   let lat = gcj["lat"] as? Double,
                   let lng = gcj["lng"] as? Double {
                    placesByID[id] = (lat, lng)
                }
            }
        }

        let rulesURL = Self.repoRoot.appendingPathComponent("knowledge/attractions/booking-rules.v1.json")
        let rulesDoc = try #require(try JSONSerialization.jsonObject(with: Data(contentsOf: rulesURL)) as? [String: Any])
        let rules = try #require(rulesDoc["rules"] as? [[String: Any]])
        var officialURLByRule: [String: String] = [:]
        for rule in rules {
            if let id = rule["id"] as? String,
               let channel = rule["official_channel"] as? [String: Any],
               let url = channel["url"] as? String {
                officialURLByRule[id] = url
            }
        }

        for pack in LioAudioGuideData.packs {
            let expectedURL = try #require(officialURLByRule[pack.bookingRuleID], "Missing booking rule \(pack.bookingRuleID)")
            #expect(pack.officialTicketURL.absoluteString == expectedURL)
            for stop in pack.stops {
                let verified = try #require(placesByID[stop.placeID], "Missing verified place \(stop.placeID)")
                #expect(abs(stop.anchor.latitude - verified.lat) < 1e-6)
                #expect(abs(stop.anchor.longitude - verified.lng) < 1e-6)
            }
        }

        // Static scan across all 4 AudioGuide Swift files.
        let files = try FileManager.default.contentsOfDirectory(at: Self.audioGuideSourcesDir, includingPropertiesForKeys: nil)
            .filter { $0.pathExtension == "swift" }
        #expect(files.count == 4)

        let binaryRegex = try NSRegularExpression(pattern: #"\b(?:language|lang|l)\.text\s*\("#)
        let themeForbidden = try NSRegularExpression(pattern: #"systemBackground|SystemBackground|accentColor|[Rr]adius\s*[:(]\s*[0-9]"#)
        for file in files {
            let src = try String(contentsOf: file, encoding: .utf8)
            #expect(binaryRegex.matches(in: src, range: NSRange(src.startIndex..., in: src)).isEmpty, "Binary .text() in \(file.lastPathComponent)")
            #expect(themeForbidden.matches(in: src, range: NSRange(src.startIndex..., in: src)).isEmpty, "Forbidden theme token in \(file.lastPathComponent)")
            #expect(!src.contains("DateFormatter()"), "Inline DateFormatter in \(file.lastPathComponent)")
            #expect(!src.contains("ISO8601DateFormatter()"), "Inline ISO8601DateFormatter in \(file.lastPathComponent)")
            #expect(!src.contains("NumberFormatter()"), "Inline NumberFormatter in \(file.lastPathComponent)")
            #expect(!src.contains("UserDefaults"), "Unexpected UserDefaults persistence in \(file.lastPathComponent)")
        }

        // Negative ADR-0018 compliance checks.
        let base = LioAudioGuideData.packs[0]
        let nonOfficial = LioAudioGuidePack(
            id: base.id,
            bookingRuleID: base.bookingRuleID,
            placeID: base.placeID,
            city: base.city,
            title: base.title,
            subtitle: base.subtitle,
            venueName: base.venueName,
            officialOnly: false,
            partnerLinks: false,
            includesTicket: false,
            officialTicketURL: base.officialTicketURL,
            officialChannelName: base.officialChannelName,
            officialBookingNote: base.officialBookingNote,
            stops: base.stops
        )
        let withPartnerLinks = LioAudioGuidePack(
            id: base.id,
            bookingRuleID: base.bookingRuleID,
            placeID: base.placeID,
            city: base.city,
            title: base.title,
            subtitle: base.subtitle,
            venueName: base.venueName,
            officialOnly: true,
            partnerLinks: true,
            includesTicket: false,
            officialTicketURL: URL(string: "https://www.klook.com/activity/palace-museum")!,
            officialChannelName: base.officialChannelName,
            officialBookingNote: base.officialBookingNote,
            stops: base.stops
        )
        let bundledTicket = LioAudioGuidePack(
            id: base.id,
            bookingRuleID: base.bookingRuleID,
            placeID: base.placeID,
            city: base.city,
            title: base.title,
            subtitle: base.subtitle,
            venueName: base.venueName,
            officialOnly: true,
            partnerLinks: false,
            includesTicket: true,
            officialTicketURL: base.officialTicketURL,
            officialChannelName: base.officialChannelName,
            officialBookingNote: base.officialBookingNote,
            stops: base.stops
        )
        #expect(!LioAudioGuideCompliance.isPackCompliant(nonOfficial))
        #expect(!LioAudioGuideCompliance.isPackCompliant(withPartnerLinks))
        #expect(!LioAudioGuideCompliance.isPackCompliant(bundledTicket))
        #expect(LioAudioGuideCompliance.containsForbiddenSteering("Buy on web at go2china.space/checkout"))
        #expect(!LioAudioGuideCompliance.containsForbiddenSteering(LioAudioGuideData.previewGateNotice.text(.english)))
    }

    // MARK: - 3. Pure Haversine & GPS Geofence State Machine (Hysteresis, Cooldown, WGS-84, Fail-Closed)

    @Test func geofenceEvaluatorEnforcesHysteresisCooldownWGS84AndRejectsInvalidFixes() throws {
        var evaluator = LioAudioGuideGeofenceEvaluator(cooldownSeconds: 180)
        let stops = LioAudioGuideData.allGeofencedStops
        #expect(stops.count == 8)

        let gugong = try #require(stops.first { $0.id == "bj_gugong_01_axis_gate" })
        let jingshan = try #require(stops.first { $0.id == "bj_gugong_03_jingshan_axis" })
        let shEast = try #require(stops.first { $0.id == "sh_museum_01_east_bronzes" })

        // 1. Invalid coordinates & poor accuracy fail closed without crashing or mutating state.
        for (badLat, badLng) in [
            (Double.nan, 116.39),
            (39.91, Double.infinity),
            (95.0, 116.39),
            (39.91, -185.0),
        ] {
            let res = evaluator.evaluate(
                latitude: badLat,
                longitude: badLng,
                stops: stops,
                now: 1000,
                isAudioGuideUnlocked: false
            )
            #expect(res.status == .invalidCoordinate)
            #expect(res.stopID == nil)
        }
        #expect(LioAudioGuideGeofenceEvaluator.haversineMeters(
            from: LioAudioGuideCoordinate(latitude: .nan, longitude: 116.0),
            to: gugong.anchor
        ) == nil)

        let lowAcc = evaluator.evaluate(
            latitude: gugong.anchor.latitude,
            longitude: gugong.anchor.longitude,
            horizontalAccuracyMeters: 220,
            stops: stops,
            now: 1005,
            isAudioGuideUnlocked: false
        )
        #expect(lowAcc.status == .lowAccuracy)
        #expect(evaluator.activeStopIDs.isEmpty)

        // 2. Arrival at Forbidden City preview stop triggers cleanly.
        let enter = evaluator.evaluate(
            latitude: gugong.anchor.latitude,
            longitude: gugong.anchor.longitude,
            horizontalAccuracyMeters: 12,
            stops: stops,
            now: 1010,
            isAudioGuideUnlocked: false
        )
        #expect(enter.status == .triggered)
        #expect(enter.stopID == "bj_gugong_01_axis_gate")
        #expect(enter.packID == "beijing.palace-museum")
        #expect(enter.distanceMeters == 0)
        #expect(!enter.requiresUnlock)

        // 3. Jitter inside hysteresis band (~200 m north: >180m trigger, <240m exit) stays debounced.
        let jitterLat = gugong.anchor.latitude + 0.0018
        let jitter = evaluator.evaluate(
            latitude: jitterLat,
            longitude: gugong.anchor.longitude,
            stops: stops,
            now: 1020,
            isAudioGuideUnlocked: false
        )
        #expect(jitter.status == .insideDebounced)
        #expect(jitter.activeStopIDs.contains("bj_gugong_01_axis_gate"))

        // 4. Move past exit hysteresis (~300 m north) -> releases active stop.
        let exitLat = gugong.anchor.latitude + 0.0027
        let exit = evaluator.evaluate(
            latitude: exitLat,
            longitude: gugong.anchor.longitude,
            stops: stops,
            now: 1040,
            isAudioGuideUnlocked: false
        )
        #expect(exit.status == .outside)
        #expect(!exit.activeStopIDs.contains("bj_gugong_01_axis_gate"))

        // 5. Re-enter before cooldown expires -> cooldownSuppressed; after cooldown -> triggers again.
        let suppressed = evaluator.evaluate(
            latitude: gugong.anchor.latitude,
            longitude: gugong.anchor.longitude,
            stops: stops,
            now: 1100,
            isAudioGuideUnlocked: false
        )
        #expect(suppressed.status == .cooldownSuppressed)

        _ = evaluator.evaluate(latitude: exitLat, longitude: gugong.anchor.longitude, stops: stops, now: 1200, isAudioGuideUnlocked: false)
        let retrigger = evaluator.evaluate(
            latitude: gugong.anchor.latitude,
            longitude: gugong.anchor.longitude,
            stops: stops,
            now: 1250,
            isAudioGuideUnlocked: false
        )
        #expect(retrigger.status == .triggered)

        // 6. Locked non-preview geofence (Jingshan Hill) respects entitlement gate.
        let lockedArrive = evaluator.evaluate(
            latitude: jingshan.anchor.latitude,
            longitude: jingshan.anchor.longitude,
            stops: stops,
            now: 1300,
            isAudioGuideUnlocked: false
        )
        #expect(lockedArrive.status == .lockedPreviewOnly)
        #expect(lockedArrive.stopID == "bj_gugong_03_jingshan_axis")
        #expect(lockedArrive.requiresUnlock)

        evaluator.reset()
        let unlockedArrive = evaluator.evaluate(
            latitude: jingshan.anchor.latitude,
            longitude: jingshan.anchor.longitude,
            stops: stops,
            now: 1400,
            isAudioGuideUnlocked: true
        )
        #expect(unlockedArrive.status == .triggered)
        #expect(!unlockedArrive.requiresUnlock)

        // 7. WGS-84 Mainland China fix converts to GCJ-02 and triggers Shanghai Museum East.
        evaluator.reset()
        let wgsShanghai = LioMainlandCoordinates.gcj02ToWgs84(
            latitude: shEast.anchor.latitude,
            longitude: shEast.anchor.longitude
        )
        let wgsTrigger = evaluator.evaluate(
            latitude: wgsShanghai.latitude,
            longitude: wgsShanghai.longitude,
            coordinateSystem: .wgs84,
            horizontalAccuracyMeters: 10,
            stops: stops,
            now: 1500,
            isAudioGuideUnlocked: false
        )
        #expect(wgsTrigger.status == .triggered)
        #expect(wgsTrigger.stopID == "sh_museum_01_east_bronzes")
        #expect((wgsTrigger.distanceMeters ?? 999) < 2.0)

        // 8. Radius clamping guards prevent anomalous geofence sizes.
        #expect(LioAudioGuideGeofenceEvaluator.clampedTriggerRadiusMeters(5) == 20)
        #expect(LioAudioGuideGeofenceEvaluator.clampedTriggerRadiusMeters(50_000) == 500)
        #expect(LioAudioGuideGeofenceEvaluator.clampedTriggerRadiusMeters(.nan) == 20)
        #expect(LioAudioGuideGeofenceEvaluator.clampedHysteresisMeters(5) == 20)
        #expect(LioAudioGuideGeofenceEvaluator.clampedHysteresisMeters(9_000) == 250)
    }

    // MARK: - 4. Engine Playback Controls, 8-Lang Voices, Entitlement Gate & Local Cache

    @MainActor
    @Test func engineControlsPreviewGateVoiceMappingAndLocalCacheWorkDeterministically() throws {
        let tempCacheDir = FileManager.default.temporaryDirectory
            .appendingPathComponent("lio-audioguide-test-\(UUID().uuidString)", isDirectory: true)
        defer { try? FileManager.default.removeItem(at: tempCacheDir) }

        let cache = LioAudioGuideLocalCache(directoryURL: tempCacheDir)
        let driver = MockAudioGuideSpeechDriver()
        let engine = LioAudioGuideEngine(
            entitlement: LioAudioGuideEntitlementGate(isAudioGuideUnlocked: false),
            cache: cache,
            speechDriver: driver,
            cooldownSeconds: 180
        )

        // Voice identifiers cover all 8 runtime languages.
        #expect(LioAudioGuideEngine.speechVoiceIdentifier(for: .english) == "en-US")
        #expect(LioAudioGuideEngine.speechVoiceIdentifier(for: .chinese) == "zh-CN")
        #expect(LioAudioGuideEngine.speechVoiceIdentifier(for: .french) == "fr-FR")
        #expect(LioAudioGuideEngine.speechVoiceIdentifier(for: .japanese) == "ja-JP")
        #expect(LioAudioGuideEngine.speechVoiceIdentifier(for: .russian) == "ru-RU")
        #expect(LioAudioGuideEngine.speechVoiceIdentifier(for: .spanish) == "es-ES")
        #expect(LioAudioGuideEngine.speechVoiceIdentifier(for: .korean) == "ko-KR")
        #expect(LioAudioGuideEngine.speechVoiceIdentifier(for: .german) == "de-DE")

        // Duration formatting uses pure integer math (no DateFormatter/NumberFormatter).
        #expect(LioAudioGuideEngine.formatDuration(0) == "0:00")
        #expect(LioAudioGuideEngine.formatDuration(65) == "1:05")
        #expect(LioAudioGuideEngine.formatDuration(185) == "3:05")

        // Play free preview Chapter 1 in German.
        #expect(engine.playCurrent(language: .german))
        #expect(engine.playbackState == .playing)
        #expect(driver.spokenCalls.count == 1)
        #expect(driver.spokenCalls[0].voiceIdentifier == "de-DE")
        #expect(driver.spokenCalls[0].rate == .normal)
        #expect(!engine.lastPlaybackSourceWasCachedFile)

        // Pause, resume, speed cycle, and speech finish.
        engine.pause()
        #expect(engine.playbackState == .paused)
        #expect(driver.pauseCount == 1)

        engine.resume()
        #expect(engine.playbackState == .playing)
        #expect(driver.resumeCount == 1)

        engine.cyclePlaybackRate(language: .german)
        #expect(engine.playbackRate == .brisk)
        #expect(driver.spokenCalls.last?.rate == .brisk)

        driver.simulateFinish()
        #expect(engine.playbackState == .finished)

        // Attempting Next chapter while locked fails cleanly and shows preview gate notice.
        #expect(!engine.nextStop(language: .german))
        #expect(engine.noticeCopy == LioAudioGuideData.previewGateNotice)
        #expect(engine.playbackState == .idle)

        // Unlock via controlled protocol gate -> Chapter 2 plays immediately.
        engine.setAudioGuideUnlocked(true)
        #expect(engine.playCurrent(language: .japanese))
        #expect(engine.activeStopID == "bj_gugong_02_three_halls")
        #expect(driver.spokenCalls.last?.voiceIdentifier == "ja-JP")

        // Previous returns to Chapter 1.
        #expect(engine.previousStop(language: .french))
        #expect(engine.activeStopID == "bj_gugong_01_axis_gate")
        #expect(driver.spokenCalls.last?.voiceIdentifier == "fr-FR")

        // Geofence trigger through engine auto-switches city/pack and plays Xi'an Terracotta Warriors!
        let qin = try #require(LioAudioGuideData.stop(id: "xa_qin_01_pit1_vanguard")?.stop)
        let eval = engine.processLocationSample(
            latitude: qin.anchor.latitude,
            longitude: qin.anchor.longitude,
            coordinateSystem: .gcj02,
            horizontalAccuracyMeters: 15,
            language: .korean,
            now: 2000
        )
        #expect(eval.status == .triggered)
        #expect(engine.selectedCity == .xian)
        #expect(engine.activePackID == "xian.qin-mausoleum-museum")
        #expect(engine.activeStopID == "xa_qin_01_pit1_vanguard")
        #expect(engine.playbackState == .playing)
        #expect(driver.spokenCalls.last?.voiceIdentifier == "ko-KR")

        // Local audio cache: path traversal rejected, real file detected, eviction cleans cleanly.
        #expect(cache.fileURL(forStopID: "../escape", language: .english) == nil)
        #expect(!cache.hasCachedAudio(forStopID: "xa_qin_01_pit1_vanguard", language: .korean))
        try FileManager.default.createDirectory(at: tempCacheDir, withIntermediateDirectories: true)
        let audioFile = try #require(cache.fileURL(forStopID: "xa_qin_01_pit1_vanguard", language: .korean))
        try Data([0x00, 0x01, 0x02]).write(to: audioFile)
        #expect(cache.hasCachedAudio(forStopID: "xa_qin_01_pit1_vanguard", language: .korean))
        #expect(engine.playCurrent(language: .korean))
        #expect(engine.lastPlaybackSourceWasCachedFile)
        try cache.evictAllCachedAudio()
        #expect(!cache.hasCachedAudio(forStopID: "xa_qin_01_pit1_vanguard", language: .korean))

        engine.tearDownLiveResources()
        #expect(engine.playbackState == .idle)
        #expect(!engine.isGeofenceArmed)
    }
}
