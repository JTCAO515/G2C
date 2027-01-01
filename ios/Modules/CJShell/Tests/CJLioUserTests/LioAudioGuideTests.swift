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
    var onDidCancelSpeaking: (@MainActor () -> Void)?
    var onDidPauseSpeaking: (@MainActor () -> Void)?
    var onDidResumeSpeaking: (@MainActor () -> Void)?

    private(set) var spokenCalls: [SpokenCall] = []
    private(set) var pauseCount = 0
    private(set) var resumeCount = 0
    private(set) var stopCount = 0

    func speak(text: String, voiceIdentifier: String, rate: LioAudioGuidePlaybackRate) {
        spokenCalls.append(SpokenCall(text: text, voiceIdentifier: voiceIdentifier, rate: rate))
    }

    func pause() { pauseCount += 1 }
    func resume() { resumeCount += 1 }
    func stop() { stopCount += 1 }

    func simulateFinish() { onDidFinishSpeaking?() }
    func simulateCancel() { onDidCancelSpeaking?() }
    func simulatePause() { onDidPauseSpeaking?() }
    func simulateResume() { onDidResumeSpeaking?() }
}

@MainActor
private final class MockAudioGuideAudioFileDriver: LioAudioGuideAudioFileDriver {
    var onDidFinishPlaying: (@MainActor () -> Void)?
    var onDidPausePlaying: (@MainActor () -> Void)?
    var onDidResumePlaying: (@MainActor () -> Void)?

    var shouldSucceedPlay = true
    private(set) var playedURLs: [URL] = []
    private(set) var lastRate: LioAudioGuidePlaybackRate?
    private(set) var pauseCount = 0
    private(set) var resumeCount = 0
    private(set) var stopCount = 0

    func play(url: URL, rate: LioAudioGuidePlaybackRate) -> Bool {
        playedURLs.append(url)
        lastRate = rate
        return shouldSucceedPlay
    }

    func setRate(_ rate: LioAudioGuidePlaybackRate) { lastRate = rate }
    func pause() { pauseCount += 1 }
    func resume() { resumeCount += 1 }
    func stop() { stopCount += 1 }

    func simulateFinish() { onDidFinishPlaying?() }
}

@MainActor
private final class MockAudioGuideLocationController: LioAudioGuideLocationControlling {
    var onFix: (@MainActor (Double, Double, Double) -> Void)?
    var onAuthorizationDenied: (@MainActor () -> Void)?
    private(set) var startCount = 0
    private(set) var stopCount = 0
    private(set) var isStarted = false

    func start() {
        startCount += 1
        isStarted = true
    }

    func stop() {
        stopCount += 1
        isStarted = false
    }

    func simulateFix(lat: Double, lng: Double, accuracy: Double) {
        onFix?(lat, lng, accuracy)
    }

    func simulateDenied() {
        isStarted = false
        onAuthorizationDenied?()
    }
}

/// Build 113-E (`#2969`): 8-language GPS-geofenced city audio guide MVP test suite (including R1 adversarial hardening).
@Suite struct LioAudioGuideTests {
    private static let repoRoot: URL = {
        var url = URL(fileURLWithPath: #filePath)
        for _ in 0..<6 { url.deleteLastPathComponent() }
        return url
    }()

    private static let audioGuideSourcesDir = repoRoot
        .appendingPathComponent("ios/Modules/CJShell/Sources/CJLioUser/AudioGuide")

    // MARK: - 1. 20 Cities × 6 Core Landmarks × 8 Languages (Zero English Fallback)

    @Test func twentyCitiesSixPacksAndAllStopsHaveCompleteEightLanguageParity() throws {
        #expect(LioAudioGuideCity.allCases == [
            .beijing, .shanghai, .xian,
            .chengdu, .guangzhou, .hangzhou, .suzhou,
            .chongqing, .guilin, .hongkong, .macau,
            .nanjing, .zhangjiajie, .lijiang, .harbin,
            .shenzhen, .xiamen, .wuhan, .qingdao, .sanya,
        ])
        #expect(LioAudioGuideCity.beijing.adcode == "110000")
        #expect(LioAudioGuideCity.shanghai.adcode == "310000")
        #expect(LioAudioGuideCity.xian.adcode == "610100")
        #expect(LioAudioGuideCity.chengdu.adcode == "510100")
        #expect(LioAudioGuideCity.guangzhou.adcode == "440100")
        #expect(LioAudioGuideCity.hangzhou.adcode == "330100")
        #expect(LioAudioGuideCity.suzhou.adcode == "320500")
        #expect(LioAudioGuideCity.chongqing.adcode == "500000")
        #expect(LioAudioGuideCity.guilin.adcode == "450300")
        #expect(LioAudioGuideCity.hongkong.adcode == "810000")
        #expect(LioAudioGuideCity.macau.adcode == "820000")
        #expect(LioAudioGuideCity.nanjing.adcode == "320100")
        #expect(LioAudioGuideCity.zhangjiajie.adcode == "430800")
        #expect(LioAudioGuideCity.lijiang.adcode == "530700")
        #expect(LioAudioGuideCity.harbin.adcode == "230100")
        #expect(LioAudioGuideCity.shenzhen.adcode == "440300")
        #expect(LioAudioGuideCity.xiamen.adcode == "350200")
        #expect(LioAudioGuideCity.wuhan.adcode == "420100")
        #expect(LioAudioGuideCity.qingdao.adcode == "370200")
        #expect(LioAudioGuideCity.sanya.adcode == "460200")
        for city in LioAudioGuideCity.allCases {
            for lang in LioLanguage.allCases {
                #expect(!city.title(lang).isEmpty, "City title empty for \(city.rawValue).\(lang.wireCode)")
            }
        }
        #expect(LioAudioGuideData.screenSubtitle.en.contains("20"))
        #expect(LioAudioGuideData.screenSubtitle.zh.contains("20"))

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
            ("locationPermissionDeniedNotice", LioAudioGuideData.locationPermissionDeniedNotice),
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
                    #expect(!LioAudioGuideCompliance.containsForbiddenTicketOrOTA(text))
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
                        #expect(!LioAudioGuideCompliance.containsForbiddenTicketOrOTA(text))
                    }
                }
            }
        }
    }

    // MARK: - 2. Exact Knowledge Base Coordinates/URLs + P0-1 Adversarial Compliance Hardening

    @MainActor
    @Test func coordinatesOfficialURLsAndAdversarialComplianceGuardsHold() throws {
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

        // View structural checks (P0-1 URL gate, P1-5/R2-P1-2 language sync & zero force-unwrap lazy host, P2-2 .isSelected).
        let viewSrc = try String(contentsOf: Self.audioGuideSourcesDir.appendingPathComponent("LioAudioGuideView.swift"), encoding: .utf8)
        #expect(viewSrc.contains(".onChange(of: language)"))
        #expect(viewSrc.contains("LioAudioGuideCompliance.isOfficialTicketURLCompliant"))
        #expect(viewSrc.contains("LioAudioGuideOwnedHost"))
        #expect(!viewSrc.contains("internalEngine!"))
        #expect(viewSrc.contains(".accessibilityAddTraits(isSelected ? .isSelected : [])"))
        #expect(viewSrc.contains(".accessibilityAddTraits(isCurrent ? .isSelected : [])"))

        // Engine structural checks (R2-P1-3 owned audio session gating & file driver interruption observer).
        let engineSrc = try String(contentsOf: Self.audioGuideSourcesDir.appendingPathComponent("LioAudioGuideEngine.swift"), encoding: .utf8)
        #expect(engineSrc.contains("ownsActiveAudioSession"))
        #expect(engineSrc.components(separatedBy: "AVAudioSession.interruptionNotification").count - 1 >= 2)

        // P0-1 & R2-P1-1/R2-P2-1 Adversarial steering bypasses: full-width, zero-width Cf, hyphens, diacritics, Traditional Chinese, percent-encoding.
        var deeplyEncoded = "%61"
        for _ in 0..<10 { deeplyEncoded = deeplyEncoded.replacingOccurrences(of: "%", with: "%25") }
        for steeringSample in [
            "0% apple",
            "ｂｕｙ　ｏｎ　ｗｅｂ",
            "buy\u{200B}on\u{200B}web",
            "buy-on-web",
            "búy òñ wéb",
            "save_on_web",
            "web-discount",
            "external-payment",
            "go2china.space/%63heckout",
            "go2china.space/%2563heckout",
            "網頁購買更便宜",
            "免蘋果稅",
            "繞過蘋果",
            "0%\u{200B}Apple",
            deeplyEncoded,
        ] {
            #expect(LioAudioGuideCompliance.containsForbiddenSteering(steeringSample), "Missed steering: \(steeringSample)")
        }

        // P0-1 & R2-P2-1 Adversarial ADR-0018 ticket/OTA bypasses.
        for otaOrTicketSample in [
            "ｋｌｏｏｋ．ｃｏｍ",
            "klóok.com",
            "代\u{200B}搶\u{200B}票",
            "含\u{200B}門\u{200B}票",
            "含故宫门票",
            "包含门票",
            "含珍宝馆联票",
            "捆綁門票",
            "ticket-bundle",
            "includes_ticket",
            "%E4%BB%A3%E6%8A%A2%E7%A5%A8",
            deeplyEncoded,
        ] {
            #expect(LioAudioGuideCompliance.containsForbiddenTicketOrOTA(otaOrTicketSample), "Missed OTA/ticket: \(otaOrTicketSample)")
        }

        // R2-P1-1 & R2-P2-1: Literal '%' in real UI copy and negated '不包含门票' must produce ZERO false positives!
        #expect(!LioAudioGuideCompliance.containsForbiddenSteering(LioAudioGuideData.privacyBadgeTitle.en))
        #expect(!LioAudioGuideCompliance.containsForbiddenTicketOrOTA(LioAudioGuideData.privacyBadgeTitle.en))
        #expect(!LioAudioGuideCompliance.containsForbiddenTicketOrOTA(LioAudioGuideData.independentNoticeTitle.ko))
        #expect(!LioAudioGuideCompliance.containsForbiddenSteering(LioAudioGuideData.independentNoticeTitle.ko))
        #expect(!LioAudioGuideCompliance.containsForbiddenSteering("100% offline cultural guide"))
        #expect(!LioAudioGuideCompliance.containsForbiddenTicketOrOTA("100% offline cultural guide"))
        #expect(!LioAudioGuideCompliance.containsForbiddenTicketOrOTA("本语音导览不含入园门票"))
        #expect(!LioAudioGuideCompliance.containsForbiddenTicketOrOTA("本导览不包含门票"))
        #expect(!LioAudioGuideCompliance.containsForbiddenSteering(LioAudioGuideData.previewGateNotice.text(.english)))

        // P0-1 URL userinfo / custom port / OTA param rejection.
        for badURLString in [
            "https://ticket.dpm.org.cn@evil.com/",
            "https://user:pass@ticket.dpm.org.cn/",
            "https://ticket.dpm.org.cn:8443/",
            "http://ticket.dpm.org.cn/",
            "https://www.klook.com/activity/palace-museum",
            "https://ticket.dpm.org.cn/?sub_id%3Dabc",
        ] {
            let url = try #require(URL(string: badURLString))
            #expect(!LioAudioGuideCompliance.isOfficialTicketURLCompliant(url), "Failed to reject URL: \(badURLString)")
        }

        // P0-1 Runtime fail-closed guard in LioAudioGuideEngine.init filters out non-compliant injected packs!
        let base = LioAudioGuideData.packs[0]
        let taintedScriptStop = LioAudioGuideStop(
            id: base.stops[0].id,
            packID: base.id,
            placeID: base.placeID,
            order: 1,
            isPreview: true,
            geofenceEnabled: true,
            anchor: base.stops[0].anchor,
            triggerRadiusMeters: 160,
            exitHysteresisMeters: 60,
            durationSeconds: 120,
            title: base.stops[0].title,
            summary: base.stops[0].summary,
            script: LioAudioGuideCopy(
                en: "Visit now with ticket-bundle!",
                zh: "本讲解含故宫门票",
                fr: "x", ja: "x", ru: "x", es: "x", ko: "x", de: "x"
            )
        )
        let taintedPack = LioAudioGuidePack(
            id: "tainted.pack",
            bookingRuleID: base.bookingRuleID,
            placeID: base.placeID,
            city: .beijing,
            title: base.title,
            subtitle: base.subtitle,
            venueName: base.venueName,
            officialOnly: true,
            partnerLinks: false,
            includesTicket: false,
            officialTicketURL: base.officialTicketURL,
            officialChannelName: base.officialChannelName,
            officialBookingNote: base.officialBookingNote,
            stops: [taintedScriptStop]
        )
        #expect(!LioAudioGuideCompliance.isPackCompliant(taintedPack))
        let guardedEngine = LioAudioGuideEngine(packs: [taintedPack], speechDriver: MockAudioGuideSpeechDriver())
        #expect(!guardedEngine.packs.contains { $0.id == "tainted.pack" })
        #expect(guardedEngine.packs.count == LioAudioGuideData.packs.count)
    }

    // MARK: - 3. Pure Haversine & GPS Geofence State Machine (Hysteresis, Cooldown, In-Place Unlock, Clock Rollback)

    @Test func geofenceEvaluatorEnforcesHysteresisCooldownInPlaceUnlockAndClockRollback() throws {
        // Negative or NaN cooldown falls back to defaultCooldownSeconds (180s), NOT 0!
        #expect(LioAudioGuideGeofenceEvaluator(cooldownSeconds: -50).cooldownSeconds == LioAudioGuideGeofenceEvaluator.defaultCooldownSeconds)
        #expect(LioAudioGuideGeofenceEvaluator(cooldownSeconds: .nan).cooldownSeconds == LioAudioGuideGeofenceEvaluator.defaultCooldownSeconds)

        var evaluator = LioAudioGuideGeofenceEvaluator(cooldownSeconds: 180)
        let stops = LioAudioGuideData.allGeofencedStops
        #expect(stops.count == 8)

        let gugong = try #require(stops.first { $0.id == "bj_gugong_01_axis_gate" })
        let jingshan = try #require(stops.first { $0.id == "bj_gugong_03_jingshan_axis" })
        let shEast = try #require(stops.first { $0.id == "sh_museum_01_east_bronzes" })

        // P2-2: exitRadiusMeters is clamped consistently with evaluator bounds.
        let oversizedStop = LioAudioGuideStop(
            id: "clamped_test",
            packID: gugong.packID,
            placeID: gugong.placeID,
            order: 1,
            isPreview: true,
            geofenceEnabled: true,
            anchor: gugong.anchor,
            triggerRadiusMeters: 99_999,
            exitHysteresisMeters: 99_999,
            durationSeconds: 60,
            title: gugong.title,
            summary: gugong.summary,
            script: gugong.script
        )
        #expect(oversizedStop.exitRadiusMeters == 750.0)

        // 1. Invalid coordinates & poor accuracy fail closed without crashing or mutating state.
        for (badLat, badLng) in [
            (Double.nan, 116.39),
            (39.91, Double.infinity),
            (95.0, 116.39),
            (39.91, -185.0),
        ] {
            let res = evaluator.evaluate(latitude: badLat, longitude: badLng, stops: stops, now: 1000, isAudioGuideUnlocked: false)
            #expect(res.status == .invalidCoordinate)
        }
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

        // 2. Arrival -> Hysteresis jitter -> Exit -> Cooldown -> Re-trigger.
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

        let jitter = evaluator.evaluate(
            latitude: gugong.anchor.latitude + 0.0018,
            longitude: gugong.anchor.longitude,
            stops: stops,
            now: 1020,
            isAudioGuideUnlocked: false
        )
        #expect(jitter.status == .insideDebounced)

        let exitLat = gugong.anchor.latitude + 0.0027
        let exit = evaluator.evaluate(latitude: exitLat, longitude: gugong.anchor.longitude, stops: stops, now: 1040, isAudioGuideUnlocked: false)
        #expect(exit.status == .outside)

        let suppressed = evaluator.evaluate(latitude: gugong.anchor.latitude, longitude: gugong.anchor.longitude, stops: stops, now: 1100, isAudioGuideUnlocked: false)
        #expect(suppressed.status == .cooldownSuppressed)

        // P1-2: Clock rollback (now < lastTriggeredAt) resets stale timestamp and triggers cleanly!
        _ = evaluator.evaluate(latitude: exitLat, longitude: gugong.anchor.longitude, stops: stops, now: 1110, isAudioGuideUnlocked: false)
        let afterRollback = evaluator.evaluate(latitude: gugong.anchor.latitude, longitude: gugong.anchor.longitude, stops: stops, now: 50, isAudioGuideUnlocked: false)
        #expect(afterRollback.status == .triggered)

        // P1-2: Stale activeStopIDs pruned when stop list changes or empties!
        let pruned = evaluator.evaluate(latitude: shEast.anchor.latitude, longitude: shEast.anchor.longitude, stops: [shEast], now: 200, isAudioGuideUnlocked: false)
        #expect(!pruned.activeStopIDs.contains("bj_gugong_01_axis_gate"))
        #expect(pruned.status == .triggered)

        let emptyEval = evaluator.evaluate(latitude: shEast.anchor.latitude, longitude: shEast.anchor.longitude, stops: [], now: 210, isAudioGuideUnlocked: false)
        #expect(emptyEval.status == .outside)
        #expect(emptyEval.activeStopIDs.isEmpty)

        // P1-2: Locked non-preview geofence hit -> unlock IN PLACE -> immediately triggers without exiting!
        let lockedArrive = evaluator.evaluate(
            latitude: jingshan.anchor.latitude,
            longitude: jingshan.anchor.longitude,
            stops: stops,
            now: 1300,
            isAudioGuideUnlocked: false
        )
        #expect(lockedArrive.status == .lockedPreviewOnly)
        #expect(lockedArrive.requiresUnlock)
        #expect(!evaluator.activeStopIDs.contains("bj_gugong_03_jingshan_axis"))

        let unlockedInPlace = evaluator.evaluate(
            latitude: jingshan.anchor.latitude,
            longitude: jingshan.anchor.longitude,
            stops: stops,
            now: 1305,
            isAudioGuideUnlocked: true
        )
        #expect(unlockedInPlace.status == .triggered)
        #expect(unlockedInPlace.stopID == "bj_gugong_03_jingshan_axis")
        #expect(!unlockedInPlace.requiresUnlock)

        // WGS-84 Mainland China fix converts to GCJ-02 and triggers Shanghai Museum East.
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
    }

    // MARK: - 4. Engine Controls, Location Lifecycle (P0-2), Local Cache Symlink Defense & Audio Fallback (P1-3/P1-4/P1-5)

    @MainActor
    @Test func engineControlsLocationDeniedSymlinkCacheAndAudioFallbackWorkDeterministically() throws {
        let tempRoot = FileManager.default.temporaryDirectory
            .appendingPathComponent("lio-audioguide-r1-\(UUID().uuidString)", isDirectory: true)
        let cacheDir = tempRoot.appendingPathComponent("cache", isDirectory: true)
        let outsideSecret = tempRoot.appendingPathComponent("outside.m4a", isDirectory: false)
        try FileManager.default.createDirectory(at: cacheDir, withIntermediateDirectories: true)
        try Data("secret".utf8).write(to: outsideSecret)
        defer { try? FileManager.default.removeItem(at: tempRoot) }

        let cache = LioAudioGuideLocalCache(directoryURL: cacheDir)
        let speechDriver = MockAudioGuideSpeechDriver()
        let audioFileDriver = MockAudioGuideAudioFileDriver()
        let locationController = MockAudioGuideLocationController()

        let engine = LioAudioGuideEngine(
            entitlement: LioAudioGuideEntitlementGate(isAudioGuideUnlocked: false),
            cache: cache,
            speechDriver: speechDriver,
            audioFileDriver: audioFileDriver,
            locationController: locationController,
            cooldownSeconds: 180
        )

        // Voice identifiers & duration formatting.
        #expect(LioAudioGuideEngine.speechVoiceIdentifier(for: .english) == "en-US")
        #expect(LioAudioGuideEngine.speechVoiceIdentifier(for: .chinese) == "zh-CN")
        #expect(LioAudioGuideEngine.speechVoiceIdentifier(for: .french) == "fr-FR")
        #expect(LioAudioGuideEngine.speechVoiceIdentifier(for: .japanese) == "ja-JP")
        #expect(LioAudioGuideEngine.speechVoiceIdentifier(for: .russian) == "ru-RU")
        #expect(LioAudioGuideEngine.speechVoiceIdentifier(for: .spanish) == "es-ES")
        #expect(LioAudioGuideEngine.speechVoiceIdentifier(for: .korean) == "ko-KR")
        #expect(LioAudioGuideEngine.speechVoiceIdentifier(for: .german) == "de-DE")
        #expect(LioAudioGuideEngine.formatDuration(185) == "3:05")

        // Play preview Chapter 1 in German + P1-5 language switch while playing -> switches seamlessly to Japanese!
        #expect(engine.playCurrent(language: .german))
        #expect(engine.playbackState == .playing)
        #expect(speechDriver.spokenCalls.last?.voiceIdentifier == "de-DE")

        engine.updateLanguage(.japanese)
        #expect(engine.playbackState == .playing)
        #expect(speechDriver.spokenCalls.last?.voiceIdentifier == "ja-JP")

        // P1-4 interruption callbacks sync playbackState accurately.
        speechDriver.simulatePause()
        #expect(engine.playbackState == .paused)
        speechDriver.simulateResume()
        #expect(engine.playbackState == .playing)
        speechDriver.simulateCancel()
        #expect(engine.playbackState == .idle)

        // Switching language while paused resets cleanly to idle.
        #expect(engine.playCurrent(language: .japanese))
        engine.pause()
        #expect(engine.playbackState == .paused)
        engine.updateLanguage(.french)
        #expect(engine.playbackState == .idle)

        // P0-2 Location permission pre-consent hook blocks arming when declined.
        engine.onBeforeRequestLocationPermission = { false }
        engine.setGeofenceArmed(true, language: .english)
        #expect(!engine.isGeofenceArmed)
        #expect(locationController.startCount == 0)
        #expect(engine.noticeCopy == LioAudioGuideData.locationPermissionDeniedNotice)

        // P0-2 Arming succeeds when gate permits; denied callback disarms cleanly & shows localized notice.
        engine.onBeforeRequestLocationPermission = { true }
        engine.setGeofenceArmed(true, language: .english)
        #expect(engine.isGeofenceArmed)
        #expect(locationController.startCount == 1)

        locationController.simulateDenied()
        #expect(!engine.isGeofenceArmed)
        #expect(locationController.stopCount >= 1)
        #expect(engine.noticeCopy == LioAudioGuideData.locationPermissionDeniedNotice)

        // P0-2 Stale location fix arriving after disarm does NOT trigger audio or mutate lastGeofenceEvaluation!
        engine.resetGeofenceSession()
        let qin = try #require(LioAudioGuideData.stop(id: "xa_qin_01_pit1_vanguard")?.stop)
        locationController.simulateFix(lat: qin.anchor.latitude, lng: qin.anchor.longitude, accuracy: 10)
        #expect(engine.lastGeofenceEvaluation == nil)
        #expect(engine.playbackState == .idle)

        // P1-2 Switching city/pack clears stale lastGeofenceEvaluation.
        _ = engine.processLocationSample(
            latitude: qin.anchor.latitude,
            longitude: qin.anchor.longitude,
            coordinateSystem: .gcj02,
            horizontalAccuracyMeters: 10,
            language: .korean,
            now: 2000
        )
        #expect(engine.lastGeofenceEvaluation?.status == .triggered)
        engine.selectCity(.shanghai)
        #expect(engine.lastGeofenceEvaluation == nil)

        // P1-3 Strict ASCII allowlist + symlink escape defense on LioAudioGuideLocalCache.
        #expect(cache.fileURL(forStopID: "../escape", language: .english) == nil)
        #expect(cache.fileURL(forStopID: "bad stop", language: .english) == nil)
        #expect(cache.fileURL(forStopID: ".hidden", language: .english) == nil)
        let symlinkURL = try #require(cache.fileURL(forStopID: "bj_gugong_01_axis_gate", language: .english))
        try FileManager.default.createSymbolicLink(at: symlinkURL, withDestinationURL: outsideSecret)
        #expect(cache.cachedAudioURL(forStopID: "bj_gugong_01_axis_gate", language: .english) == nil)
        try FileManager.default.removeItem(at: symlinkURL)

        // Valid regular cached audio file dispatches to audioFileDriver (`lastPlaybackSourceWasCachedFile == true`).
        let validFile = try #require(cache.fileURL(forStopID: "sh_museum_01_east_bronzes", language: .korean))
        try Data([0x01, 0x02, 0x03]).write(to: validFile)
        #expect(cache.hasCachedAudio(forStopID: "sh_museum_01_east_bronzes", language: .korean))

        audioFileDriver.shouldSucceedPlay = true
        #expect(engine.playCurrent(language: .korean))
        #expect(engine.lastPlaybackSourceWasCachedFile)
        #expect(audioFileDriver.playedURLs.last == validFile)
        engine.cyclePlaybackRate(language: .korean)
        #expect(audioFileDriver.lastRate == .brisk)
        audioFileDriver.simulateFinish()
        #expect(engine.playbackState == .finished)

        // Corrupt cached file (audioFileDriver returns false) falls back cleanly to TTS with `lastPlaybackSourceWasCachedFile == false`!
        let speechBefore = speechDriver.spokenCalls.count
        audioFileDriver.shouldSucceedPlay = false
        #expect(engine.playCurrent(language: .korean))
        #expect(!engine.lastPlaybackSourceWasCachedFile)
        #expect(speechDriver.spokenCalls.count == speechBefore + 1)
        #expect(speechDriver.spokenCalls.last?.voiceIdentifier == "ko-KR")

        // Real LioAVAudioFileGuideDriver also gracefully rejects invalid audio bytes and falls back to TTS!
        let realFileEngine = LioAudioGuideEngine(
            cache: cache,
            speechDriver: speechDriver,
            audioFileDriver: LioAVAudioFileGuideDriver()
        )
        realFileEngine.selectCity(.shanghai)
        let speechBeforeReal = speechDriver.spokenCalls.count
        #expect(realFileEngine.playCurrent(language: .korean))
        #expect(!realFileEngine.lastPlaybackSourceWasCachedFile)
        #expect(speechDriver.spokenCalls.count == speechBeforeReal + 1)

        try cache.evictAllCachedAudio()
        #expect(!cache.hasCachedAudio(forStopID: "sh_museum_01_east_bronzes", language: .korean))

        engine.tearDownLiveResources()
        #expect(engine.playbackState == .idle)
        #expect(!engine.isGeofenceArmed)
    }

    // MARK: - 5. 20-City Museum-Grade Corpus (44 Routes · 372 Waypoints · 186 CC0 Anchors · All 20 Cities Flagship True 8-Lang)

    @Test func twentyCityDeepToursLoadAll44Routes372WaypointsAndMatchKnowledgeCorpusSHA256() throws {
        let tours = LioAudioGuideData.deepTours
        #expect(tours.count == 44)
        #expect(LioAudioGuideData.deepTours(for: .beijing).count == 5)
        #expect(LioAudioGuideData.deepTours(for: .shanghai).count == 3)
        #expect(LioAudioGuideData.deepTours(for: .xian).count == 3)
        #expect(LioAudioGuideData.deepTours(for: .chengdu).count == 3)
        #expect(LioAudioGuideData.deepTours(for: .guangzhou).count == 3)
        #expect(LioAudioGuideData.deepTours(for: .hangzhou).count == 3)
        #expect(LioAudioGuideData.deepTours(for: .suzhou).count == 2)
        #expect(LioAudioGuideData.deepTours(for: .chongqing).count == 2)
        #expect(LioAudioGuideData.deepTours(for: .guilin).count == 2)
        #expect(LioAudioGuideData.deepTours(for: .hongkong).count == 3)
        #expect(LioAudioGuideData.deepTours(for: .macau).count == 2)
        #expect(LioAudioGuideData.deepTours(for: .nanjing).count == 2)
        #expect(LioAudioGuideData.deepTours(for: .zhangjiajie).count == 2)
        #expect(LioAudioGuideData.deepTours(for: .lijiang).count == 2)
        #expect(LioAudioGuideData.deepTours(for: .harbin).count == 2)
        #expect(LioAudioGuideData.deepTours(for: .shenzhen).count == 1)
        #expect(LioAudioGuideData.deepTours(for: .xiamen).count == 1)
        #expect(LioAudioGuideData.deepTours(for: .wuhan).count == 1)
        #expect(LioAudioGuideData.deepTours(for: .qingdao).count == 1)
        #expect(LioAudioGuideData.deepTours(for: .sanya).count == 1)

        let totalWaypoints = tours.reduce(0) { $0 + $1.waypoints.count }
        #expect(totalWaypoints == 372)
        #expect(LioAudioGuideData.deepTours(for: .beijing).reduce(0) { $0 + $1.waypoints.count } == 40)
        #expect(LioAudioGuideData.deepTours(for: .shanghai).reduce(0) { $0 + $1.waypoints.count } == 25)
        #expect(LioAudioGuideData.deepTours(for: .xian).reduce(0) { $0 + $1.waypoints.count } == 25)
        #expect(LioAudioGuideData.deepTours(for: .chengdu).reduce(0) { $0 + $1.waypoints.count } == 25)
        #expect(LioAudioGuideData.deepTours(for: .guangzhou).reduce(0) { $0 + $1.waypoints.count } == 25)
        #expect(LioAudioGuideData.deepTours(for: .hangzhou).reduce(0) { $0 + $1.waypoints.count } == 25)
        #expect(LioAudioGuideData.deepTours(for: .suzhou).reduce(0) { $0 + $1.waypoints.count } == 18)
        #expect(LioAudioGuideData.deepTours(for: .chongqing).reduce(0) { $0 + $1.waypoints.count } == 20)
        #expect(LioAudioGuideData.deepTours(for: .guilin).reduce(0) { $0 + $1.waypoints.count } == 18)
        #expect(LioAudioGuideData.deepTours(for: .hongkong).reduce(0) { $0 + $1.waypoints.count } == 25)
        #expect(LioAudioGuideData.deepTours(for: .macau).reduce(0) { $0 + $1.waypoints.count } == 18)
        #expect(LioAudioGuideData.deepTours(for: .nanjing).reduce(0) { $0 + $1.waypoints.count } == 18)
        #expect(LioAudioGuideData.deepTours(for: .zhangjiajie).reduce(0) { $0 + $1.waypoints.count } == 18)
        #expect(LioAudioGuideData.deepTours(for: .lijiang).reduce(0) { $0 + $1.waypoints.count } == 18)
        #expect(LioAudioGuideData.deepTours(for: .harbin).reduce(0) { $0 + $1.waypoints.count } == 18)
        #expect(LioAudioGuideData.deepTours(for: .shenzhen).reduce(0) { $0 + $1.waypoints.count } == 7)
        #expect(LioAudioGuideData.deepTours(for: .xiamen).reduce(0) { $0 + $1.waypoints.count } == 7)
        #expect(LioAudioGuideData.deepTours(for: .wuhan).reduce(0) { $0 + $1.waypoints.count } == 7)
        #expect(LioAudioGuideData.deepTours(for: .qingdao).reduce(0) { $0 + $1.waypoints.count } == 8)
        #expect(LioAudioGuideData.deepTours(for: .sanya).reduce(0) { $0 + $1.waypoints.count } == 7)

        let bridgedPacks = LioAudioGuideData.deepTourPacks
        #expect(bridgedPacks.count == 44)
        #expect(LioAudioGuideData.allPacks.count == 50)
        #expect(LioAudioGuideData.allDeepTourGeofencedStops.count == 186)

        // RT-24: Exact 100% corpus_sha256 & i18n_sha256 parity between bundled 20-city pack and knowledge/audio-guides/index.v1.json.
        let indexURL = Self.repoRoot.appendingPathComponent("knowledge/audio-guides/index.v1.json")
        let indexDoc = try #require(try JSONSerialization.jsonObject(with: Data(contentsOf: indexURL)) as? [String: Any])
        let expectedSHA = try #require(indexDoc["corpus_sha256"] as? String)
        let expectedI18nSHA = try #require(indexDoc["i18n_sha256"] as? String)
        let bundledSHA = try #require(LioAudioGuideData.deepTourCorpusSHA256)
        let bundledI18nSHA = try #require(LioAudioGuideData.deepTourI18nSHA256)
        #expect(bundledSHA == expectedSHA)
        #expect(bundledI18nSHA == expectedI18nSHA)

        // All new 8-language UI copy bundles & 8 mobility modes + 3 difficulties have ZERO English fallback.
        let nonEN: [LioLanguage] = [.chinese, .french, .japanese, .russian, .spanish, .korean, .german]
        let kb33UIBundles: [(String, LioAudioGuideCopy)] = [
            ("flagshipSectionLabel", LioAudioGuideData.flagshipSectionLabel),
            ("deepToursSectionLabel", LioAudioGuideData.deepToursSectionLabel),
            ("bilingualScriptFallbackNotice", LioAudioGuideData.bilingualScriptFallbackNotice),
            ("officialOnlyVenueBadge", LioAudioGuideData.officialOnlyVenueBadge),
            ("manualTapToPlayLabel", LioAudioGuideData.manualTapToPlayLabel),
            ("walkingCueHeading", LioAudioGuideData.walkingCueHeading),
            ("insiderStoryHeading", LioAudioGuideData.insiderStoryHeading),
            ("familyHookHeading", LioAudioGuideData.familyHookHeading),
            ("photoTipHeading", LioAudioGuideData.photoTipHeading),
        ]
        for (label, copy) in kb33UIBundles {
            let en = copy.text(.english)
            #expect(!en.isEmpty, "\(label) EN empty")
            for lang in nonEN {
                let localized = copy.text(lang)
                #expect(!localized.isEmpty, "\(label) empty for \(lang.wireCode)")
                #expect(localized != en, "\(label) fell back to EN for \(lang.wireCode)")
            }
        }
        #expect(LioAudioGuideTourMobilityMode.allCases.count == 8)
        for mode in LioAudioGuideTourMobilityMode.allCases {
            let en = mode.label(.english)
            for lang in nonEN {
                #expect(mode.label(lang) != en, "mobility \(mode) fell back to EN for \(lang.wireCode)")
            }
        }
        for difficulty in LioAudioGuideTourDifficulty.allCases {
            let en = difficulty.label(.english)
            for lang in nonEN {
                #expect(difficulty.label(lang) != en, "difficulty \(difficulty) fell back to EN for \(lang.wireCode)")
            }
        }

        // Strict ADR-0018 & official-only enforcement across all 44 tours and 372 waypoints.
        let officialOnlyTourIDs = Set(tours.filter(\.officialOnlyVenue).map(\.id))
        #expect(officialOnlyTourIDs == LioAudioGuideCompliance.mandatoryOfficialOnlyTourIDs)
        let flagship8LangIDs = Set(tours.filter(\.hasFullEightLanguageLocalization).map(\.id))
        #expect(flagship8LangIDs == [
            "tour_bj_forbidden_city",
            "tour_sh_bund",
            "tour_xa_terracotta_warriors",
            "tour_cd_panda_base",
            "tour_gz_shamian_yongqing",
            "tour_hz_west_lake",
            "tour_su_humble_administrator",
            "tour_hk_central_peak",
            "tour_mo_historic_centre",
            "tour_cq_yuzhong_8d",
            "tour_gl_li_river_cruise",
            "tour_nj_zijinshan_ming_republic",
            "tour_zjj_yuanjiajie_tianzishan",
            "tour_lj_dayan_unesco_mufu",
            "tour_hrb_central_street_sophia",
            "tour_sz_futian_civic_bay",
            "tour_xm_kulangsu_harbour_heritage",
            "tour_wh_yellow_crane_chu_hankou",
            "tour_qd_old_town_coast",
            "tour_sy_tropical_coast_culture",
        ])
        // All 20 cities have 1 flagship true 8-language tour (174 total flagship waypoints × 8 languages).
        let flagshipCities = Set(tours.filter(\.hasFullEightLanguageLocalization).map(\.city))
        #expect(flagshipCities == Set(LioAudioGuideCity.allCases))
        let flagshipWaypointsCount = tours.filter(\.hasFullEightLanguageLocalization).reduce(0) { $0 + $1.waypoints.count }
        #expect(flagshipWaypointsCount == 174)
        for tour in tours {
            #expect(LioAudioGuideCompliance.isTourPackCompliant(tour), "Tour failed ADR-0018: \(tour.id)")
            #expect(!tour.partnerLinks)
            #expect(!tour.ticketIncluded)
            let bridged = try #require(LioAudioGuideData.deepTourPack(id: tour.id))
            #expect(LioAudioGuideCompliance.isPackCompliant(bridged))
            #expect(bridged.kind == .deepTour)
            #expect(bridged.stops.first?.isPreview == true)
            if flagship8LangIDs.contains(tour.id) {
                for stop in bridged.stops {
                    #expect(stop.narrationLanguagePolicy == .allEightLanguages)
                    for lang in LioLanguage.allCases {
                        #expect(!stop.usesEnglishScriptFallback(for: lang))
                        #expect(stop.resolvedScriptLanguage(for: lang) == lang)
                        if lang != .english {
                            #expect(stop.script.text(lang) != stop.script.text(.english))
                        }
                    }
                }
            } else {
                for stop in bridged.stops {
                    #expect(stop.narrationLanguagePolicy == .bilingualMasterEnZh)
                    #expect(stop.resolvedScriptLanguage(for: .english) == .english)
                    #expect(stop.resolvedScriptLanguage(for: .chinese) == .chinese)
                    #expect(stop.resolvedScriptLanguage(for: .german) == .english)
                    #expect(stop.usesEnglishScriptFallback(for: .german))
                }
            }
        }

        // Hong Kong & Macau WGS-84 coordinates receive ZERO GCJ-02 shift!
        for sarCity in [LioAudioGuideCity.hongkong, .macau] {
            for tour in LioAudioGuideData.deepTours(for: sarCity) {
                for wp in tour.waypoints {
                    if let coord = wp.coordinates {
                        let anchor = coord.gcj02Anchor
                        #expect(anchor.latitude == coord.lat, "SAR coord shifted for \(wp.id)")
                        #expect(anchor.longitude == coord.lng, "SAR coord shifted for \(wp.id)")
                    }
                }
            }
        }
    }

    @MainActor
    @Test func kb33DeepToursEngineVoiceSelectionGeofenceAndFailClosedComplianceWork() throws {
        let tempCacheDir = FileManager.default.temporaryDirectory
            .appendingPathComponent("lio-audioguide-fallback-cache-\(UUID().uuidString)", isDirectory: true)
        try FileManager.default.createDirectory(at: tempCacheDir, withIntermediateDirectories: true)
        defer { try? FileManager.default.removeItem(at: tempCacheDir) }

        let cache = LioAudioGuideLocalCache(directoryURL: tempCacheDir)
        let speechDriver = MockAudioGuideSpeechDriver()
        let audioFileDriver = MockAudioGuideAudioFileDriver()
        let engine = LioAudioGuideEngine(
            entitlement: LioAudioGuideEntitlementGate(isAudioGuideUnlocked: false),
            cache: cache,
            speechDriver: speechDriver,
            audioFileDriver: audioFileDriver,
            cooldownSeconds: 180
        )

        #expect(engine.catalogMode == .flagship)
        #expect(engine.deepTourPacks.count == 44)
        #expect(engine.availableCities.count == 20)

        // Switch to deepTours mode -> Beijing exposes 5 curated routes starting with Forbidden City (10 stops, true 8-lang!).
        engine.selectCatalogMode(.deepTours)
        #expect(engine.catalogMode == .deepTours)
        #expect(engine.cityPacks.count == 5)
        #expect(engine.activePack.id == "tour_bj_forbidden_city")
        #expect(engine.activePack.stops.count == 10)
        #expect(engine.activeStop.id == "wp_bj_fc_01")

        // True 8-language voice selection on flagship Forbidden City tour: German speaks native de-DE, Japanese speaks ja-JP, Chinese speaks zh-CN!
        #expect(engine.playCurrent(language: .german))
        #expect(speechDriver.spokenCalls.last?.voiceIdentifier == "de-DE")
        #expect(speechDriver.spokenCalls.last?.text == engine.activeStop.script.de)
        engine.updateLanguage(.japanese)
        #expect(speechDriver.spokenCalls.last?.voiceIdentifier == "ja-JP")
        #expect(speechDriver.spokenCalls.last?.text == engine.activeStop.script.ja)
        engine.updateLanguage(.chinese)
        #expect(speechDriver.spokenCalls.last?.voiceIdentifier == "zh-CN")
        engine.stop()

        // Wave 2/3/4 flagship cities (e.g. Chengdu, Nanjing, Harbin) now speak NATIVE 8-lang voices!
        engine.selectCatalogMode(.flagship)
        engine.selectCity(.chengdu)
        #expect(engine.catalogMode == .deepTours)
        #expect(engine.selectedCity == .chengdu)
        #expect(engine.activePack.id == "tour_cd_panda_base")
        #expect(engine.playCurrent(language: .german))
        #expect(speechDriver.spokenCalls.last?.voiceIdentifier == "de-DE")
        #expect(speechDriver.spokenCalls.last?.text == engine.activeStop.script.de)
        engine.stop()

        // Wave 4 Harbin flagship speaks native Russian ru-RU!
        engine.selectCity(.harbin)
        #expect(engine.activePack.id == "tour_hrb_central_street_sophia")
        #expect(engine.playCurrent(language: .russian))
        #expect(speechDriver.spokenCalls.last?.voiceIdentifier == "ru-RU")
        #expect(speechDriver.spokenCalls.last?.text == engine.activeStop.script.ru)
        engine.stop()

        // Wave 4 secondary route (Zhangjiajie Tianmen Mountain) falls back cleanly to EN (en-US) when playing in German,
        // AND PR #3768 P2: local .m4a cache lookup falls back cleanly to resolvedLang (.english -> .en.m4a)!
        engine.selectPack("tour_zjj_tianmen_skyway_999")
        #expect(engine.activePack.mobilityMode == .walkingPlusCableway)
        #expect(engine.playCurrent(language: .german))
        #expect(!engine.lastPlaybackSourceWasCachedFile)
        #expect(speechDriver.spokenCalls.last?.voiceIdentifier == "en-US")
        engine.stop()

        let zjjFallbackStop = engine.activeStop
        let enCachedFile = try #require(cache.fileURL(forStopID: zjjFallbackStop.id, language: .english))
        try Data([0x01, 0x02, 0x03]).write(to: enCachedFile)
        #expect(!cache.hasCachedAudio(forStopID: zjjFallbackStop.id, language: .german))
        #expect(cache.hasCachedAudio(forStopID: zjjFallbackStop.id, language: .english))
        #expect(engine.playCurrent(language: .german))
        #expect(engine.lastPlaybackSourceWasCachedFile)
        #expect(audioFileDriver.playedURLs.last == enCachedFile)
        engine.stop()

        // Switch back to Beijing Forbidden City for geofence trigger test
        engine.selectPack("tour_bj_forbidden_city")

        // Indoor sub-hall waypoint wp_bj_fc_07 has nil coordinates -> geofenceEnabled == false.
        let fcTour = try #require(LioAudioGuideData.deepTours.first { $0.id == "tour_bj_forbidden_city" })
        let wp01 = try #require(fcTour.waypoints.first { $0.id == "wp_bj_fc_01" })
        let wp02 = try #require(fcTour.waypoints.first { $0.id == "wp_bj_fc_02" })
        let wp07 = try #require(fcTour.waypoints.first { $0.id == "wp_bj_fc_07" })
        #expect(wp07.coordinates == nil)
        #expect(!wp07.geofenceEnabled)
        let coord01 = try #require(wp01.coordinates)
        let coord02 = try #require(wp02.coordinates)

        // WGS-84 Wikidata Q1140102 auto-triggers Meridian Gate preview stop in French with NATIVE fr-FR broadcast voice!
        let trigger1 = engine.processLocationSample(
            latitude: coord01.lat,
            longitude: coord01.lng,
            coordinateSystem: .wgs84,
            horizontalAccuracyMeters: 8,
            language: .french,
            now: 500
        )
        #expect(trigger1.status == .triggered)
        #expect(trigger1.stopID == "wp_bj_fc_01")
        #expect(speechDriver.spokenCalls.last?.voiceIdentifier == "fr-FR")

        // Hong Kong raw WGS-84 fix triggers unshifted HK flagship stop with NATIVE Korean ko-KR broadcast voice!
        let hkTour = try #require(LioAudioGuideData.deepTours(for: .hongkong).first)
        let hkWP01 = try #require(hkTour.waypoints.first)
        let hkCoord = try #require(hkWP01.coordinates)
        let hkTrigger = engine.processLocationSample(
            latitude: hkCoord.lat,
            longitude: hkCoord.lng,
            coordinateSystem: .wgs84,
            horizontalAccuracyMeters: 8,
            language: .korean,
            now: 520
        )
        #expect(hkTrigger.status == .triggered)
        #expect(hkTrigger.stopID == hkWP01.id)
        #expect((hkTrigger.distanceMeters ?? 999) < 1.0)
        #expect(speechDriver.spokenCalls.last?.voiceIdentifier == "ko-KR")

        // Chapter 2 (wp_bj_fc_02) is locked until entitlement is active, then triggers in place on unlock!
        let locked2 = engine.processLocationSample(
            latitude: coord02.lat,
            longitude: coord02.lng,
            coordinateSystem: .wgs84,
            horizontalAccuracyMeters: 8,
            language: .english,
            now: 540
        )
        #expect(locked2.status == .lockedPreviewOnly)
        #expect(locked2.stopID == "wp_bj_fc_02")

        engine.setAudioGuideUnlocked(true)
        let unlocked2 = engine.processLocationSample(
            latitude: coord02.lat,
            longitude: coord02.lng,
            coordinateSystem: .wgs84,
            horizontalAccuracyMeters: 8,
            language: .english,
            now: 545
        )
        #expect(unlocked2.status == .triggered)
        #expect(unlocked2.stopID == "wp_bj_fc_02")

        // Fail-closed compliance check rejects ODbL coordinate license & unverified OTA source host.
        let badCoord = LioAudioGuideTourCoordinate(
            lat: 39.9125,
            lng: 116.391111,
            crs: "WGS-84",
            license: "ODbL-1.0",
            source: "osm:node/12345"
        )
        #expect(!badCoord.isVerifiedCC0WGS84)
        let otaURL = try #require(URL(string: "https://www.klook.com/activity/palace-museum"))
        #expect(!LioAudioGuideCompliance.isOfficialSourceURLCompliant(otaURL))
        let wikiURL = try #require(URL(string: "https://en.wikipedia.org/wiki/Forbidden_City"))
        #expect(!LioAudioGuideCompliance.isOfficialSourceURLCompliant(wikiURL))

        // P2: Cross-catalog selectStop and play(stop:in:language:) sync catalogMode automatically.
        engine.selectCatalogMode(.flagship)
        #expect(engine.catalogMode == .flagship)
        engine.selectStop("wp_bj_fc_01")
        #expect(engine.catalogMode == .deepTours)
        #expect(engine.activePack.id == "tour_bj_forbidden_city")

        let flagshipGugong = try #require(LioAudioGuideData.pack(id: "beijing.palace-museum"))
        #expect(engine.play(stop: flagshipGugong.stops[0], in: flagshipGugong, language: .english))
        #expect(engine.catalogMode == .flagship)
        #expect(engine.activePack.id == "beijing.palace-museum")

        engine.tearDownLiveResources()
    }

    @MainActor
    @Test func kb33R1DeferredAsyncHydrationAndZeroInternalCodesInTravelerCopyHold() async throws {
        // P0-1: Zero internal engineering codes in traveler-facing copy of bundled 15-city tours + 15 flagship 6-lang localizations.
        let internalCodeRegex = try NSRegularExpression(
            pattern: #"(?:ADR-\d+|B11[0-9](?:-?[A-Z])?|\bKB\d+(?:-W\d)?\b|PR\s*#\d+|\bS[123]\b(?![0-9])|合规红线|医疗红线|\(G2C\)|\bCodex\b|主库|本卡|置信度|置\s*null|待复核)"#,
            options: [.caseInsensitive]
        )
        for tour in LioAudioGuideData.deepTours {
            for field in [
                tour.titleEN, tour.titleZH, tour.subtitleEN, tour.subtitleZH,
                tour.ticketNoticeEN, tour.ticketNoticeZH,
                tour.startPointEN, tour.startPointZH, tour.endPointEN, tour.endPointZH,
            ] {
                #expect(
                    internalCodeRegex.firstMatch(in: field, range: NSRange(field.startIndex..., in: field)) == nil,
                    "Internal code leaked in \(tour.id): \(field)"
                )
            }
            if let localizedTours = tour.localizedContent {
                for (langCode, loc) in localizedTours {
                    for field in [loc.title, loc.subtitle, loc.ticketNotice, loc.startPoint, loc.endPoint, loc.commercialDisclosure] {
                        #expect(
                            internalCodeRegex.firstMatch(in: field, range: NSRange(field.startIndex..., in: field)) == nil,
                            "Internal code leaked in \(tour.id).\(langCode): \(field)"
                        )
                    }
                }
            }
            for wp in tour.waypoints {
                for field in [
                    wp.titleEN, wp.titleZH, wp.summaryEN, wp.summaryZH,
                    wp.walkingCueEN, wp.walkingCueZH, wp.scriptEN, wp.scriptZH,
                    wp.insiderFactOrStoryEN, wp.familyKidHookEN, wp.photoSpotTipEN,
                ] {
                    #expect(
                        internalCodeRegex.firstMatch(in: field, range: NSRange(field.startIndex..., in: field)) == nil,
                        "Internal code leaked in \(wp.id): \(field)"
                    )
                }
                if let localizedWPs = wp.localizedContent {
                    for (langCode, loc) in localizedWPs {
                        for field in [loc.title, loc.summary, loc.walkingCue, loc.script, loc.insiderFactOrStory, loc.familyKidHook, loc.photoSpotTip] {
                            #expect(
                                internalCodeRegex.firstMatch(in: field, range: NSRange(field.startIndex..., in: field)) == nil,
                                "Internal code leaked in \(wp.id).\(langCode): \(field)"
                            )
                        }
                    }
                }
            }
        }

        // P1-1: Deferred engine initializes on @MainActor without synchronously decoding 5.6 MB JSON, then hydrates off-main.
        let deferredEngine = LioAudioGuideEngine(
            loadDeepToursSynchronously: false,
            speechDriver: MockAudioGuideSpeechDriver()
        )
        #expect(deferredEngine.packs.count == 6)
        #expect(deferredEngine.deepTourPacks.isEmpty)
        await deferredEngine.loadBundledDeepToursIfNeeded()
        #expect(deferredEngine.deepTourPacks.count == 44)

        // Calling hydrate a second time is an idempotent no-op.
        await deferredEngine.loadBundledDeepToursIfNeeded()
        #expect(deferredEngine.deepTourPacks.count == 44)

        // Structural check: LioAudioGuideView uses deferred init + .task background hydration.
        let viewSrc = try String(contentsOf: Self.audioGuideSourcesDir.appendingPathComponent("LioAudioGuideView.swift"), encoding: .utf8)
        #expect(viewSrc.contains("loadDeepToursSynchronously: false"))
        #expect(viewSrc.contains("await engine.loadBundledDeepToursIfNeeded()"))

        // Injected tainted deepTourPacks are still rejected fail-closed!
        let base = try #require(LioAudioGuideData.deepTourPacks.first)
        let taintedDeep = LioAudioGuidePack(
            id: "tainted.deep",
            bookingRuleID: base.bookingRuleID,
            placeID: base.placeID,
            city: base.city,
            title: LioAudioGuideCopy.bilingualMaster(en: "Buy on web at go2china.space/checkout", zh: "官网直充免苹果税"),
            subtitle: base.subtitle,
            venueName: base.venueName,
            officialOnly: true,
            partnerLinks: false,
            includesTicket: false,
            officialTicketURL: base.officialTicketURL,
            officialChannelName: base.officialChannelName,
            officialBookingNote: base.officialBookingNote,
            stops: base.stops,
            kind: .deepTour
        )
        let filteredEngine = LioAudioGuideEngine(
            deepTourPacks: [taintedDeep],
            speechDriver: MockAudioGuideSpeechDriver()
        )
        #expect(filteredEngine.deepTourPacks.isEmpty)
    }

    // MARK: - 6. WP-09 (RT-24 + EX-01): Five New Cities 8-Lang Playback & User-Visible App Store Entry

    @MainActor
    @Test func wp09FiveNewCitiesPlayNativeEightLanguageScriptsAndSupportInitialCityHydration() async throws {
        let speechDriver = MockAudioGuideSpeechDriver()
        let engine = LioAudioGuideEngine(
            speechDriver: speechDriver,
            audioFileDriver: MockAudioGuideAudioFileDriver()
        )

        let expectedCityTours: [(city: LioAudioGuideCity, tourID: String, lang: LioLanguage, voice: String)] = [
            (.shenzhen, "tour_sz_futian_civic_bay", .german, "de-DE"),
            (.xiamen, "tour_xm_kulangsu_harbour_heritage", .french, "fr-FR"),
            (.wuhan, "tour_wh_yellow_crane_chu_hankou", .japanese, "ja-JP"),
            (.qingdao, "tour_qd_old_town_coast", .korean, "ko-KR"),
            (.sanya, "tour_sy_tropical_coast_culture", .russian, "ru-RU"),
        ]

        for item in expectedCityTours {
            engine.selectCity(item.city)
            #expect(engine.catalogMode == .deepTours)
            #expect(engine.selectedCity == item.city)
            #expect(engine.activePack.id == item.tourID)
            #expect(engine.playCurrent(language: item.lang))
            #expect(speechDriver.spokenCalls.last?.voiceIdentifier == item.voice)
            #expect(speechDriver.spokenCalls.last?.text == engine.activeStop.script.text(item.lang))
            #expect(engine.activeStop.script.text(item.lang) != engine.activeStop.script.en)
            engine.stop()
        }

        // City slug resolver normalizes aliases cleanly.
        #expect(LioAudioGuideCity.resolve(cityID: "shenzhen") == .shenzhen)
        #expect(LioAudioGuideCity.resolve(cityID: "hong_kong") == .hongkong)
        #expect(LioAudioGuideCity.resolve(cityID: "Xi'an") == .xian)
        #expect(LioAudioGuideCity.resolve(cityID: "SANYA") == .sanya)
        #expect(LioAudioGuideCity.resolve(cityID: "unknown-city") == nil)

        // Deferred hydration with initialCity automatically switches to that city once bundled tours hydrate.
        let deferredShenzhen = LioAudioGuideEngine(
            initialCity: .shenzhen,
            loadDeepToursSynchronously: false,
            speechDriver: MockAudioGuideSpeechDriver()
        )
        await deferredShenzhen.loadBundledDeepToursIfNeeded()
        #expect(deferredShenzhen.catalogMode == .deepTours)
        #expect(deferredShenzhen.selectedCity == .shenzhen)
        #expect(deferredShenzhen.activePack.id == "tour_sz_futian_civic_bay")
    }

    @Test func wp09Ex01UserVisibleToolsEntryIsReachableInAppStoreReleaseWithBackgroundAudioControls() throws {
        // 1. Dedicated Tools entry metadata has full 8-language localization (zero English fallback).
        #expect(LioTool.audioGuide.identifier == "lio.tools.audio-guide")
        #expect(LioTool.audioGuide.symbol == "headphones")
        #expect(LioToolRegistry.audioGuideEntry.tool == .audioGuide)
        let enName = LioTool.audioGuide.name(.english)
        let enSummary = LioTool.audioGuide.summary(.english)
        #expect(!enName.isEmpty)
        #expect(!enSummary.isEmpty)
        for lang in LioLanguage.allCases where lang != .english {
            #expect(!LioTool.audioGuide.name(lang).isEmpty)
            #expect(LioTool.audioGuide.name(lang) != enName, "Audio Guide name fell back to EN for \(lang.wireCode)")
            #expect(!LioTool.audioGuide.summary(lang).isEmpty)
            #expect(LioTool.audioGuide.summary(lang) != enSummary, "Audio Guide summary fell back to EN for \(lang.wireCode)")
        }

        // 2. Always visible in App Store Release even when Call Lio & Trip Pass Store are strictly disabled.
        let appStoreInfo: [String: Any] = [
            LioAppStoreReleaseFeature.infoKey: "YES",
            "G2CCallLioEnabled": "NO",
            "G2CTripPassStoreEnabled": "NO",
        ]
        #expect(LioAppStoreReleaseFeature.isAppStoreRelease(info: appStoreInfo))
        #expect(!LioAppStoreReleaseFeature.showsTripPassStore(info: appStoreInfo))
        #expect(LioAudioGuideData.isToolsEntryVisible(info: appStoreInfo))

        // 3. Static verification: LioToolsView mounts LioAudioGuideView in Travel Essentials unconditionally.
        let toolsViewPath = Self.audioGuideSourcesDir.deletingLastPathComponent().appendingPathComponent("LioToolsView.swift")
        let toolsViewSrc = try String(contentsOf: toolsViewPath, encoding: .utf8)
        #expect(toolsViewSrc.contains("LioAudioGuideData.isToolsEntryVisible()"))
        #expect(toolsViewSrc.contains("LioTool.audioGuide.identifier"))
        #expect(toolsViewSrc.contains("LioAudioGuideView("))

        // 4. Background audio controls (exclusive AVAudioSession .playback without .duckOthers/.mixWithOthers
        //    so Lock Screen Now Playing & MPRemoteCommandCenter stay visible, plus deinit fallback cleanup),
        //    with zero CallKit and zero PushKit.
        let engineSrc = try String(contentsOf: Self.audioGuideSourcesDir.appendingPathComponent("LioAudioGuideEngine.swift"), encoding: .utf8)
        #expect(engineSrc.contains(".setCategory(.playback, mode: .spokenAudio, options: [])"))
        #expect(!engineSrc.contains(".duckOthers"))
        #expect(engineSrc.contains("MPNowPlayingInfoCenter.default().nowPlayingInfo"))
        #expect(engineSrc.contains("MPRemoteCommandCenter.shared()"))
        #expect(engineSrc.contains("deinit {"))
        #expect(engineSrc.contains("item.command.removeTarget(item.token)"))
        #expect(!engineSrc.contains("CallKit"))
        #expect(!engineSrc.contains("PushKit"))
    }

    @MainActor
    @Test func wp09PlaybackLifecycleAndDeinitWithoutExplicitTearDownCleanUpSafely() throws {
        let tempCacheDir = FileManager.default.temporaryDirectory
            .appendingPathComponent("lio-audioguide-lifecycle-\(UUID().uuidString)", isDirectory: true)
        try FileManager.default.createDirectory(at: tempCacheDir, withIntermediateDirectories: true)
        defer { try? FileManager.default.removeItem(at: tempCacheDir) }

        let cache = LioAudioGuideLocalCache(directoryURL: tempCacheDir)
        let speechDriver = MockAudioGuideSpeechDriver()
        let audioFileDriver = MockAudioGuideAudioFileDriver()

        // 1. Full speech playback lifecycle: playCurrent -> pause -> resume -> setPlaybackRate -> stop -> tearDownLiveResources.
        let speechEngine = LioAudioGuideEngine(
            loadDeepToursSynchronously: false,
            cache: cache,
            speechDriver: speechDriver,
            audioFileDriver: audioFileDriver
        )
        #expect(speechEngine.playCurrent(language: .english))
        #expect(speechEngine.playbackState == .playing)
        speechEngine.pause()
        #expect(speechEngine.playbackState == .paused)
        #expect(speechDriver.pauseCount == 1)
        speechEngine.resume()
        #expect(speechEngine.playbackState == .playing)
        #expect(speechDriver.resumeCount == 1)
        speechEngine.setPlaybackRate(.brisk, language: .english)
        #expect(speechEngine.playbackRate == .brisk)
        #expect(speechDriver.spokenCalls.last?.rate == .brisk)
        speechEngine.stop()
        #expect(speechEngine.playbackState == .idle)
        speechEngine.tearDownLiveResources()
        #expect(speechEngine.playbackState == .idle)

        // 2. Cached audio-file branch updates playback rate cleanly and deallocates safely even WITHOUT calling tearDownLiveResources().
        let firstStopID = speechEngine.activeStop.id
        let cachedURL = try #require(cache.fileURL(forStopID: firstStopID, language: .english))
        try Data([0x01, 0x02, 0x03]).write(to: cachedURL)

        weak var weakEngine: LioAudioGuideEngine?
        do {
            let scopedEngine = LioAudioGuideEngine(
                loadDeepToursSynchronously: false,
                cache: cache,
                speechDriver: speechDriver,
                audioFileDriver: audioFileDriver
            )
            weakEngine = scopedEngine
            #expect(scopedEngine.playCurrent(language: .english))
            #expect(scopedEngine.lastPlaybackSourceWasCachedFile)
            scopedEngine.setPlaybackRate(.fast, language: .english)
            #expect(audioFileDriver.lastRate == .fast)
            scopedEngine.pause()
            #expect(scopedEngine.playbackState == .paused)
            scopedEngine.resume()
            #expect(scopedEngine.playbackState == .playing)
            // Intentionally drop scopedEngine without calling tearDownLiveResources() to exercise deinit cleanup.
        }
        #expect(weakEngine == nil)
    }
}
