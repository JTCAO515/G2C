import CJTripClient
import Foundation
import Testing
@testable import CJLioUser

/// Build 109 Option A — Wave 2 WS-4 Automated Gate Suite:
/// 1. Plan E 2-state top bar (`Now` / `Full Plan`) across all 7 languages + in-session lock (`hasUserOrSessionSelectedMode`)
///    across repeated `LioTripHomeModel.reloadAsync()` refreshes.
/// 2. Expandable fullscreen route map overlay + zero always-on mini-map on the Now first screen + Reduce Motion & Close a11y.
/// 3. In-place stop passes (hotel / ticket / transit / taxi ShowCard) + R12 hard privacy isolation against passport,
///    phone, confirmation/PNR code, room number, legal name, private notes, email, and medical/allergy leaks.
/// 4. Card information density cap (2-second scan ceiling <= 4 fields, <= 4 lines, <= 2 visible pass chips, <= 3 later stops).
/// 5. P12 `items[]` zero-tombstone incremental upgrade (plus negative `stops[]` rename rejection proof).
/// 6. P11 / R09 client `end()` idempotent reconciliation (J1 end replay never clears active J2) + independent read-only
///    historical journey query (`GET /v1/journey/history/{journey_id}`).
@Suite @MainActor
struct LioTripPlanEWS4Tests {
    private nonisolated static var repoRoot: URL {
        URL(fileURLWithPath: #filePath)
            .deletingLastPathComponent() // CJLioUserTests
            .deletingLastPathComponent() // Tests
            .deletingLastPathComponent() // CJShell
            .deletingLastPathComponent() // Modules
            .deletingLastPathComponent() // ios
            .deletingLastPathComponent() // repo root
    }

    private nonisolated static var cjLioUserRoot: URL {
        repoRoot.appendingPathComponent("ios/Modules/CJShell/Sources/CJLioUser")
    }

    private nonisolated static let origin = URL(string: "https://api-beta.go2china.space")!

    // MARK: - 1. Plan E 2-State Top Bar (7 Languages) & In-Session Lock Across reloadAsync()

    @Test func planEHasStrictlyTwoSegmentsLocalizedAcrossAllSevenLanguages() {
        #expect(LioTripsSegment.allCases == [.now, .fullPlan])
        #expect(LioTripsSegment.now.title(.english) == "Now")
        #expect(LioTripsSegment.now.title(.chinese) == "此刻")
        #expect(LioTripsSegment.fullPlan.title(.english) == "Full Plan")
        #expect(LioTripsSegment.fullPlan.title(.chinese) == "全程")

        for lang in LioLanguage.allCases {
            let nowTitle = LioTripsSegment.now.title(lang)
            let fullTitle = LioTripsSegment.fullPlan.title(lang)
            #expect(!nowTitle.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
            #expect(!fullTitle.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
            #expect(nowTitle != fullTitle)

            // Verify map overlay & in-place pass 7-language copy are complete and non-empty.
            let copies = [
                LioTripsMapScopeCopy.openRouteMap(lang),
                LioTripsMapScopeCopy.openRouteMapHint(lang),
                LioTripsMapScopeCopy.closeRouteMap(lang),
                LioTripsMapScopeCopy.closeRouteMapHint(lang),
                LioTripsHeaderCopy.pastTripsHistory(lang),
                LioTripPlanEPassCopy.hotelVoucherChip(lang),
                LioTripPlanEPassCopy.ticketPassChip(lang),
                LioTripPlanEPassCopy.transitPassChip(lang),
                LioTripPlanEPassCopy.taxiCardChip(lang),
                LioTripPlanEPassCopy.personalPassBadge(lang),
                LioTripPlanEPassCopy.publicShowCardButton(lang),
                LioTripPlanEPassCopy.privacyGuardNote(lang),
                LioTripPlanEPassCopy.viewFullPlan(lang),
                LioTripPlanEPassCopy.historyTitle(lang),
                LioTripPlanEPassCopy.readOnlyBadge(lang),
                LioTripPlanEPassCopy.historyUnavailable(lang),
                LioTripPlanEPassCopy.endingInProgress(lang),
                LioTripPlanEPassCopy.showCardUnavailableTitle(lang),
                LioTripPlanEPassCopy.showCardUnavailableMessage(lang),
                LioTripPlanEPassCopy.closeButton(lang),
            ]
            for text in copies {
                #expect(!text.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty, "Missing 7-lang copy for \(lang)")
            }
            if lang != .english {
                #expect(nowTitle != "Now", "Untranslated Now for \(lang)")
                #expect(fullTitle != "Full Plan", "Untranslated Full Plan for \(lang)")
            }
        }
    }

    @Test func sessionLockNeverAutoJumpsAcrossRepeatedBackgroundReloadAsyncCalls() async throws {
        let dir = FileManager.default.temporaryDirectory.appendingPathComponent("ws4-session-lock-\(UUID().uuidString)")
        defer { try? FileManager.default.removeItem(at: dir) }

        let store = LioTripHomeStore(directory: dir, isCurrent: { true })
        let model = LioTripHomeModel(store: store)
        let arrival = try #require(LioTripDay("2027-05-10"))
        model.start(LioTripProfile(arrival: arrival, stayDays: 5, cityID: "beijing", planID: "trip-bj-1", startedAt: .now))

        // 1. First entry while pre-trip latches `.fullPlan` and sets `hasUserOrSessionSelectedMode == true`.
        var session = LioTripsTabSession()
        #expect(!session.hasUserOrSessionSelectedMode)
        session.sync(tripID: "trip-bj-1", accountKey: store.id.uuidString, phase: .beforeTrip(daysToGo: 10), hasTrip: true)
        #expect(session.hasUserOrSessionSelectedMode)
        #expect(session.lockedSegment == .fullPlan)

        // 2. Repeated background `reloadAsync()` + phase ticking to in-trip MUST NOT jump user away from Full Plan!
        let phases: [LioTripPhase] = [.beforeTrip(daysToGo: 1), .arrivalDay, .inChina(day: 1), .inChina(day: 2), .departureDay(day: 5)]
        for phase in phases {
            await model.reloadAsync()
            let reset = session.sync(tripID: "trip-bj-1", accountKey: store.id.uuidString, phase: phase, hasTrip: true)
            #expect(!reset)
            #expect(session.hasUserOrSessionSelectedMode)
            #expect(session.activeSegment(phase: phase, hasTrip: true) == .fullPlan)
        }

        // 3. User manually switches to `.now`; repeated `reloadAsync()` while pre-trip MUST NOT bounce back to `.fullPlan`!
        session.select(.now)
        for dayOffset in [10, 8, 5, 3, 1] {
            await model.reloadAsync()
            let phase = LioTripPhase.beforeTrip(daysToGo: dayOffset)
            let reset = session.sync(tripID: "trip-bj-1", accountKey: store.id.uuidString, phase: phase, hasTrip: true)
            #expect(!reset)
            #expect(session.activeSegment(phase: phase, hasTrip: true) == .now)
        }

        // 4. Opening & closing the fullscreen route map overlay preserves the locked segment.
        session.openMap(day: 2)
        #expect(session.isMapOverlayPresented)
        #expect(session.lockedSegment == .now)
        session.closeMapOverlay()
        #expect(!session.isMapOverlayPresented)
        #expect(session.activeSegment(phase: .beforeTrip(daysToGo: 5), hasTrip: true) == .now)

        // 5. Explicit trip switch resets lock and re-applies initial stage default (`inChina` -> `.now`, `beforeTrip` -> `.fullPlan`).
        let switchedToInTrip = session.sync(tripID: "trip-gz-2", accountKey: store.id.uuidString, phase: .inChina(day: 1), hasTrip: true)
        #expect(switchedToInTrip)
        #expect(session.activeSegment(phase: .inChina(day: 1), hasTrip: true) == .now)

        let switchedToPreTrip = session.sync(tripID: "trip-sh-3", accountKey: store.id.uuidString, phase: .beforeTrip(daysToGo: 4), hasTrip: true)
        #expect(switchedToPreTrip)
        #expect(session.activeSegment(phase: .beforeTrip(daysToGo: 4), hasTrip: true) == .fullPlan)
    }

    // MARK: - 2. Fullscreen Map Overlay & Zero Always-On Mini-Map Structural Gate

    @Test func tripHomeUsesExpandableMapOverlayWithZeroAlwaysOnMiniMapAndPreservesWS5Fence() throws {
        let tripHome = try String(contentsOf: Self.cjLioUserRoot.appendingPathComponent("LioTripHomeView.swift"), encoding: .utf8)
        #expect(!tripHome.contains("private func todayMapCard("))
        #expect(!tripHome.contains("LioTripMapSnapshotView("))
        #expect(tripHome.contains("fullscreenMapOverlay(list: list)"))
        #expect(tripHome.contains("lio.trips.map.expand"))
        #expect(tripHome.contains("lio.trips.map.close"))
        #expect(tripHome.contains("transaction.disablesAnimations = reduceMotion"))
        #expect(tripHome.contains("LioTripStopPassChipBar("))
        #expect(tripHome.contains("LioTripPublicShowCardSanitizer.makePublicShowCard("))
        #expect(tripHome.contains("LioTripStopCardPresentation.bounded("))
        #expect(tripHome.contains("LioHistoricalJourneySheet("))
        // P1-3: dual-sheet handoff via `pendingPublicShowCard` inside `onDismiss`, plus safe non-empty fallback sheets.
        #expect(tripHome.contains("pendingPublicShowCard"))
        #expect(tripHome.contains(".sheet(item: $presentedStopPass, onDismiss:"))
        #expect(tripHome.contains("LioTripSafeShowCardFallbackSheet("))
        // P2-2: LioTripHomeView reads access-gated `visibleArchivedEndedJourneyIDs`, never ungated `archivedEndedJourneyIDs`.
        #expect(tripHome.contains("visibleArchivedEndedJourneyIDs"))
        #expect(!tripHome.contains(".archivedEndedJourneyIDs"))

        // P1-1: LioTripNextStopCard routes strictly through LioTripPublicShowCardSanitizer + safe fallback sheet.
        let nextStopCard = try String(contentsOf: Self.cjLioUserRoot.appendingPathComponent("Redesign/LioTripNextStopCard.swift"), encoding: .utf8)
        #expect(nextStopCard.contains("LioTripPublicShowCardSanitizer.makeNextStopDriverContent("))
        #expect(!nextStopCard.contains("LioPlaceActions(stop:"))
        #expect(nextStopCard.contains("LioTripSafeShowCardFallbackSheet("))

        // Preserve WS-5 async reload fence intact.
        let tripModel = try String(contentsOf: Self.cjLioUserRoot.appendingPathComponent("LioTripHomeModel.swift"), encoding: .utf8)
        #expect(tripModel.contains("func reloadAsync() async"))
        #expect(tripModel.contains("mutationGeneration"))
    }

    // MARK: - 3. R12 Privacy Isolation for Taxi / Passerby ShowCards

    @Test func r12ShowCardSanitizerBlocksPassportPhoneConfirmationRoomLegalNameNotesAndMedicalLeaks() throws {
        let forbiddenSamples: [(label: String, sample: String)] = [
            ("passport_code", "E12345678"),
            ("cn_epassport_ea", "EA1234567"),
            ("passport_labeled", "Passport: G98765432"),
            ("passport_no_dot", "Passport No. 551234567"),
            ("passport_zh", "护照号：E87654321"),
            ("passport_zh_glued", "王府井酒店护照号：A12345678"),
            ("id_zh_labeled", "证件号：11010119900101123X"),
            ("id_zh_bare", "证件号："),
            ("cn_id", "11010119900101123X"),
            ("cn_phone", "13800138000"),
            ("intl_phone", "+1 (415) 555-0199"),
            ("us_phone_parens", "(415) 555-0199"),
            ("us_phone_dashes", "415-555-0199"),
            ("cn_landline", "010-65258888"),
            ("phone_zh", "手机：139-1234-5678"),
            ("pnr", "PNR: X9K2LP"),
            ("conf_code", "Confirmation: CONF-99881"),
            ("conf_hash_colon", "Confirmation #: ABC123"),
            ("booking_zh", "预订号：BK20261228"),
            ("booking_zh_alt", "预定号：BK123456"),
            ("reservation_zh", "预约码：99881"),
            ("order_zh_full", "订单编号：20261228001"),
            ("room_en", "Room 1804"),
            ("room_en_colon", "Room: 1804"),
            ("room_en_no", "Room No. 1804"),
            ("room_zh", "1804室"),
            ("room_zh_glued", "王府井大酒店1804室"),
            ("room_zh_floor", "18楼1804"),
            ("guest_name", "Guest: Jane Doe"),
            ("guest_name_full", "Guest Name: Jane Doe"),
            ("guest_zh", "旅客姓名：张三"),
            ("name_zh", "姓名：张三"),
            ("resident_zh", "住客：李四"),
            ("email", "jane.doe@example.com"),
            ("personal_note_en", "Personal note: safe code 9912"),
            ("private_note", "私密备注：保险箱密码1234"),
            ("private_note_bare", "私密备注"),
            ("allergy_en", "Severe peanut allergy"),
            ("allergy_zh", "青霉素过敏"),
            ("medical_en", "Diabetes insulin"),
            ("medical_zh", "哮喘用药"),
        ]

        // 1. Every sensitive sample is positively detected by `containsPrivateLeak` and fails closed when standalone.
        for (label, sample) in forbiddenSamples {
            #expect(LioTripPublicShowCardSanitizer.containsPrivateLeak(sample), "Failed to flag \(label): \(sample)")
            #expect(
                LioTripPublicShowCardSanitizer.makePublicShowCard(
                    id: "leak-\(label)",
                    requestZH: nil,
                    placeNameZH: sample,
                    placeNameEN: nil,
                    addressZH: nil
                ) == nil,
                "Fail-closed check leaked \(label): \(sample)"
            )
        }

        // 1b. Clean public place names & addresses have zero false positives.
        let cleanPublicSamples = [
            "王府井大酒店",
            "北京市东城区王府井大街1号",
            "Wangfujing Grand Hotel",
            "北京南站",
            "上海外滩华尔道夫酒店",
            "上海市黄浦区中山东一路2号",
            "故宫博物院",
            "地址未确认",
            "Address not confirmed",
        ]
        for sample in cleanPublicSamples {
            #expect(!LioTripPublicShowCardSanitizer.containsPrivateLeak(sample), "False positive on public text: \(sample)")
        }

        // 1c. LioTripNextStopCard driver builder strictly enforces R12 sanitization on rich stops (matched & unmatched).
        let dirtyMatchedStop = LioRichItinerary.Stop(
            id: "s-dirty-matched",
            kind: .sight,
            text: "Visit",
            time: "14:00",
            place: LioRichItinerary.Place(
                nameZH: "王府井大酒店 (Room: 1804) | 预定号：BK123456",
                nameEN: "Wangfujing Grand Hotel | Guest Name: Jane Doe",
                address: "北京市东城区王府井大街1号; (415) 555-0199; 010-65258888",
                matched: true,
                point: nil
            ),
            note: "Personal note: safe code 9912",
            tip: nil
        )
        let matchedDriver = try #require(LioTripPublicShowCardSanitizer.makeNextStopDriverContent(stop: dirtyMatchedStop))
        #expect(matchedDriver.mainZH == "王府井大酒店")
        #expect(matchedDriver.detailsZH == ["北京市东城区王府井大街1号"])
        #expect(matchedDriver.noteZH == nil)
        #expect(matchedDriver.noteEN == nil)
        let matchedDriverJoined = ([matchedDriver.leadZH, matchedDriver.mainZH, matchedDriver.noteZH, matchedDriver.noteEN].compactMap { $0 }
            + matchedDriver.detailsZH + matchedDriver.travelerGloss).joined(separator: "\n")
        for sentinel in ["1804", "BK123456", "Jane Doe", "415", "010-65258888", "9912"] {
            #expect(!matchedDriverJoined.contains(sentinel), "NextStop driver leaked: \(sentinel)")
        }

        let unmatchedStop = LioRichItinerary.Stop(
            id: "s-unmatched",
            kind: .sight,
            text: "Visit",
            time: "14:30",
            place: LioRichItinerary.Place(
                nameZH: "王府井大酒店 (Room: 1804)",
                nameEN: "Wangfujing Grand Hotel",
                address: "北京市东城区王府井大街1号",
                matched: false,
                point: nil
            ),
            note: nil,
            tip: nil
        )
        let unmatchedDriver = try #require(LioTripPublicShowCardSanitizer.makeNextStopDriverContent(stop: unmatchedStop))
        #expect(unmatchedDriver.mainZH == "王府井大酒店")
        #expect(unmatchedDriver.detailsZH.isEmpty)
        #expect(unmatchedDriver.noteZH == "地址未确认")
        #expect(unmatchedDriver.noteEN == "Address not confirmed")

        let fullyPrivateStop = LioRichItinerary.Stop(
            id: "s-private",
            kind: .hotel,
            text: "Check in",
            time: "15:00",
            place: LioRichItinerary.Place(
                nameZH: "王府井酒店护照号：A12345678",
                nameEN: "Passport No. 551234567",
                address: "王府井大酒店1804室",
                matched: true,
                point: nil
            ),
            note: nil,
            tip: nil
        )
        #expect(LioTripPublicShowCardSanitizer.makeNextStopDriverContent(stop: fullyPrivateStop) == nil)

        // 2. Dirty mixed hotel input keeps ONLY public Chinese hotel name & street address; zero sentinels survive!
        let dirtyName = "王府井大酒店 (Room 1804) | Confirmation: CONF-99881 | 护照号：E87654321 | 青霉素过敏"
        let dirtyAddress = "北京市东城区王府井大街1号; 手机：13912345678; Guest: Jane Doe; jane.doe@example.com"
        let card = try #require(LioTripPublicShowCardSanitizer.makePublicShowCard(
            id: "r12-hotel",
            requestZH: LioStayHotel.driverRequestZH,
            placeNameZH: dirtyName,
            placeNameEN: "Wangfujing Grand Hotel (PNR: X9K2LP)",
            addressZH: dirtyAddress,
            publicTransitCode: "CONF9988" // PNR/booking ref must be dropped!
        ))
        #expect(card.placeNameZH == "王府井大酒店")
        #expect(card.addressZH == "北京市东城区王府井大街1号")
        #expect(card.publicTransitCode == nil)

        let rendered = card.showCardContent
        let renderedAll = ([rendered.leadZH, rendered.mainZH, rendered.noteZH, rendered.travelerNote].compactMap { $0 }
            + rendered.detailsZH + rendered.travelerGloss).joined(separator: "\n")
        for sentinel in ["1804", "CONF-99881", "CONF9988", "E87654321", "13912345678", "Jane Doe", "jane.doe@example.com", "X9K2LP", "青霉素", "过敏"] {
            #expect(!renderedAll.contains(sentinel), "R12 leak survived into rendered ShowCard: \(sentinel)")
        }
        #expect(!LioTripPublicShowCardSanitizer.containsPrivateLeak(renderedAll))

        // 3. Purely private input fails closed (returns nil rather than leaking).
        #expect(LioTripPublicShowCardSanitizer.makePublicShowCard(
            id: "r12-fail-closed",
            requestZH: nil,
            placeNameZH: "护照号：E87654321",
            placeNameEN: "Guest: Jane Doe",
            addressZH: "13800138000"
        ) == nil)

        // 4. Public transit codes accept valid flight/train codes and reject booking/PNR codes.
        #expect(LioTripPublicShowCardSanitizer.sanitizePublicTransitCode("G1") == "G1")
        #expect(LioTripPublicShowCardSanitizer.sanitizePublicTransitCode("ca1234") == "CA1234")
        #expect(LioTripPublicShowCardSanitizer.sanitizePublicTransitCode("D321") == "D321")
        #expect(LioTripPublicShowCardSanitizer.sanitizePublicTransitCode("CONF9988") == nil)
        #expect(LioTripPublicShowCardSanitizer.sanitizePublicTransitCode("PNR123") == nil)
        #expect(LioTripPublicShowCardSanitizer.sanitizePublicTransitCode("E12345678") == nil)

        // 5. Personal hotel pass keeps room number in `personalLines` for self view, NEVER in its `publicShowCard`!
        let savedHotel = LioStayHotel(
            place: LioTaxiPlace(
                nameZH: "王府井大酒店",
                nameEN: "Wangfujing Grand Hotel",
                addressZH: "北京市东城区王府井大街1号",
                addressEN: "1 Wangfujing St",
                coordinate: .init(latitude: 39.9142, longitude: 116.4106, referenceSystem: .gcj02)
            ),
            roomNumber: "1804",
            placeID: "h-1",
            stayBinding: .init(journeyID: "j-1", cityKey: "beijing"),
            source: .manual
        )
        let passes = LioTripStopPassResolver.passes(
            stopID: "stop-h1",
            kind: .hotel,
            nameZH: "王府井大酒店",
            nameEN: "Wangfujing Grand Hotel",
            addressZH: "北京市东城区王府井大街1号",
            time: "15:00",
            savedHotel: savedHotel,
            fixedItems: [.init(id: "hotel-1", description: "王府井大酒店", kind: "hotel", bookingStatus: .booked)],
            arrivalNumber: nil,
            language: .chinese
        )
        let hotelPass = try #require(passes.first { $0.kind == .hotelConfirmation })
        #expect(hotelPass.personalLines.contains { $0.contains("1804") })
        let hotelPublic = try #require(hotelPass.publicShowCard)
        let hotelPublicText = ([hotelPublic.requestZH, hotelPublic.placeNameZH, hotelPublic.placeNameEN, hotelPublic.addressZH]
            .compactMap { $0 }).joined(separator: " ")
        #expect(!hotelPublicText.contains("1804"))
        #expect(hotelPublicText.contains("王府井大酒店"))
    }

    // MARK: - 3b. P1-2 Multi-City Hotel & Multi-Leg Transport Pass Isolation

    @Test func stopPassResolverPreventsMultiCityHotelAndMultiLegTransportCrossBinding() throws {
        let beijingSavedHotel = LioStayHotel(
            place: LioTaxiPlace(
                nameZH: "北京王府井大酒店",
                nameEN: "Beijing Wangfujing Grand Hotel",
                addressZH: "北京市东城区王府井大街1号",
                addressEN: "1 Wangfujing St, Beijing",
                coordinate: .init(latitude: 39.9142, longitude: 116.4106, referenceSystem: .gcj02)
            ),
            roomNumber: "1804",
            placeID: "bj-hotel-1",
            stayBinding: .init(journeyID: "j-1", cityKey: "beijing"),
            source: .manual
        )
        let fixedItems: [LioTripsFixedItemStatus] = [
            .init(id: "h-bj", description: "北京王府井大酒店", kind: "hotel", bookingStatus: .booked),
            .init(id: "h-sh", description: "上海外滩华尔道夫酒店", kind: "hotel", bookingStatus: .booked),
            .init(id: "t-1", description: "CA981 北京首都机场", kind: "transport", bookingStatus: .booked),
            .init(id: "t-2", description: "G1 北京南站 -> 上海虹桥", kind: "transport", bookingStatus: .booked),
            .init(id: "t-3", description: "G1305 上海虹桥 -> 广州南站", kind: "transport", bookingStatus: .booked),
        ]

        // 1. Day 1 Beijing hotel stop matches savedHotel -> includes Beijing address & room 1804 in personalLines only.
        let bjPasses = LioTripStopPassResolver.passes(
            stopID: "stop-bj-hotel",
            placeID: "bj-hotel-1",
            kind: .hotel,
            nameZH: "北京王府井大酒店",
            nameEN: "Beijing Wangfujing Grand Hotel",
            addressZH: "北京市东城区王府井大街1号",
            time: "15:00",
            savedHotel: beijingSavedHotel,
            fixedItems: fixedItems,
            arrivalNumber: "CA981",
            language: .chinese
        )
        let bjHotelPass = try #require(bjPasses.first { $0.kind == .hotelConfirmation })
        #expect(bjHotelPass.personalLines.contains { $0.contains("1804") })
        #expect(bjHotelPass.publicShowCard?.placeNameZH == "北京王府井大酒店")
        #expect(bjHotelPass.publicShowCard?.addressZH == "北京市东城区王府井大街1号")

        // 2. Day 3 Shanghai hotel stop MUST NOT be overwritten by Beijing savedHotel address or room 1804!
        let shPasses = LioTripStopPassResolver.passes(
            stopID: "stop-sh-hotel",
            placeID: "sh-hotel-2",
            kind: .hotel,
            nameZH: "上海外滩华尔道夫酒店",
            nameEN: "Waldorf Astoria Shanghai on the Bund",
            addressZH: "上海市黄浦区中山东一路2号",
            time: "16:00",
            savedHotel: beijingSavedHotel,
            fixedItems: fixedItems,
            arrivalNumber: "CA981",
            language: .chinese
        )
        let shHotelPass = try #require(shPasses.first { $0.kind == .hotelConfirmation })
        #expect(shHotelPass.publicShowCard?.placeNameZH == "上海外滩华尔道夫酒店")
        #expect(shHotelPass.publicShowCard?.addressZH == "上海市黄浦区中山东一路2号")
        #expect(!shHotelPass.personalLines.contains { $0.contains("1804") })
        #expect(!shHotelPass.personalLines.contains { $0.contains("王府井") })

        // 3. Day 5 Foshan hotel stop (not in fixedItems, not savedHotel) keeps Foshan info with zero Beijing bleed.
        let fsPasses = LioTripStopPassResolver.passes(
            stopID: "stop-fs-hotel",
            placeID: "fs-hotel-3",
            kind: .hotel,
            nameZH: "佛山岭南天地马哥孛罗酒店",
            nameEN: "Marco Polo Lingnan Tiandi Foshan",
            addressZH: "佛山市禅城区人民路97号",
            time: "17:00",
            savedHotel: beijingSavedHotel,
            fixedItems: fixedItems,
            arrivalNumber: "CA981",
            language: .chinese
        )
        let fsHotelPass = try #require(fsPasses.first { $0.kind == .hotelConfirmation })
        #expect(fsHotelPass.publicShowCard?.placeNameZH == "佛山岭南天地马哥孛罗酒店")
        #expect(fsHotelPass.publicShowCard?.addressZH == "佛山市禅城区人民路97号")
        #expect(!fsHotelPass.personalLines.contains { $0.contains("1804") || $0.contains("王府井") })

        // 4. Generic unnamed hotel stop safely falls back to savedHotel ONLY when stop city matches savedHotel city.
        let unnamedHotelPasses = LioTripStopPassResolver.passes(
            stopID: "stop-unnamed-hotel",
            kind: .hotel,
            nameZH: "",
            nameEN: "",
            addressZH: nil,
            time: "21:00",
            savedHotel: beijingSavedHotel,
            fixedItems: fixedItems,
            arrivalNumber: "CA981",
            stopCityKey: "beijing",
            language: .chinese
        )
        let unnamedHotelPass = try #require(unnamedHotelPasses.first { $0.kind == .hotelConfirmation })
        #expect(unnamedHotelPass.publicShowCard?.placeNameZH == "北京王府井大酒店")

        // 5. Multi-leg transport: exact transit code G1 matches G1 (NOT CA981).
        let g1Passes = LioTripStopPassResolver.passes(
            stopID: "stop-g1",
            kind: .transport,
            nameZH: "G1 北京南站",
            nameEN: "G1 Beijing South Station",
            addressZH: "北京市丰台区永外大街车站路12号",
            time: "09:00",
            savedHotel: beijingSavedHotel,
            fixedItems: fixedItems,
            arrivalNumber: "CA981",
            language: .chinese
        )
        let g1Pass = try #require(g1Passes.first { $0.kind == .transitPass })
        #expect(g1Pass.chipTitle == "G1")
        #expect(g1Pass.publicShowCard?.publicTransitCode == "G1")
        #expect(!g1Pass.personalLines.contains { $0.contains("CA981") })

        // 6. Multi-leg transport: station match selects G1305.
        let gzPasses = LioTripStopPassResolver.passes(
            stopID: "stop-gz",
            kind: .transport,
            nameZH: "广州南站",
            nameEN: "Guangzhou South Station",
            addressZH: "广州市番禺区南站北路",
            time: "18:30",
            savedHotel: beijingSavedHotel,
            fixedItems: fixedItems,
            arrivalNumber: "CA981",
            language: .chinese
        )
        let gzPass = try #require(gzPasses.first { $0.kind == .transitPass })
        #expect(gzPass.chipTitle == "G1305")
        #expect(gzPass.publicShowCard?.publicTransitCode == "G1305")

        // 7. Multi-leg transport: stop with its own distinct code D2808 keeps D2808 and is NEVER hijacked by CA981/G1.
        let d2808Passes = LioTripStopPassResolver.passes(
            stopID: "stop-d2808",
            kind: .transport,
            nameZH: "D2808 桂林北站",
            nameEN: "D2808 Guilin North",
            addressZH: nil,
            time: "11:00",
            savedHotel: beijingSavedHotel,
            fixedItems: fixedItems,
            arrivalNumber: "CA981",
            language: .chinese
        )
        let d2808Pass = try #require(d2808Passes.first { $0.kind == .transitPass })
        #expect(d2808Pass.chipTitle == "D2808")
        #expect(d2808Pass.publicShowCard?.publicTransitCode == "D2808")

        // 8. Multi-leg transport: unmatched generic transfer with >1 transport items MUST NOT hijack CA981!
        let shuttlePasses = LioTripStopPassResolver.passes(
            stopID: "stop-shuttle",
            kind: .transport,
            nameZH: "市内接驳大巴",
            nameEN: "City Shuttle Bus",
            addressZH: nil,
            time: "13:00",
            savedHotel: beijingSavedHotel,
            fixedItems: fixedItems,
            arrivalNumber: "CA981",
            language: .chinese
        )
        let shuttlePass = try #require(shuttlePasses.first { $0.kind == .transitPass })
        #expect(shuttlePass.chipTitle == LioTripPlanEPassCopy.transitPassChip(.chinese))
        #expect(shuttlePass.publicShowCard?.publicTransitCode == nil)
        #expect(!shuttlePass.personalLines.contains { $0.contains("CA981") || $0.contains("G1") })

        // 9. Single transport fixed item fallback works when stop has no code of its own.
        let singleTransportOnly: [LioTripsFixedItemStatus] = [
            .init(id: "t-only", description: "G1 北京南站 -> 上海虹桥", kind: "transport", bookingStatus: .booked),
        ]
        let singleFallback = LioTripStopPassResolver.passes(
            stopID: "stop-single-train",
            kind: .transport,
            nameZH: "高铁出发",
            nameEN: "Train departure",
            addressZH: nil,
            time: "08:30",
            savedHotel: nil,
            fixedItems: singleTransportOnly,
            arrivalNumber: nil,
            language: .chinese
        )
        let singlePass = try #require(singleFallback.first { $0.kind == .transitPass })
        #expect(singlePass.chipTitle == "G1")
    }

    // MARK: - 4. In-Place Stop Passes & Card Information Density Cap (2-Second Scan)

    @Test func stopCardDensityPolicyCapsFieldsLinesPassChipsLaterStopsAndFirstScreenModules() {
        // Even if a stop matches hotel + transit + ticket + taxi simultaneously, visible chips are capped at <= 2.
        let crowdedFixed: [LioTripsFixedItemStatus] = [
            .init(id: "h1", description: "故宫酒店", kind: "hotel", bookingStatus: .booked),
            .init(id: "t1", description: "G1 故宫酒店", kind: "transport", bookingStatus: .booked),
            .init(id: "a1", description: "故宫酒店门票", kind: "appointment", bookingStatus: .booked),
        ]
        for lang in LioLanguage.allCases {
            let passes = LioTripStopPassResolver.passes(
                stopID: "crowded-1",
                kind: .hotel,
                nameZH: "故宫酒店",
                nameEN: "Palace Hotel",
                addressZH: "景山前街4号",
                time: "09:00",
                savedHotel: nil,
                fixedItems: crowdedFixed,
                arrivalNumber: "G1",
                language: lang
            )
            #expect(passes.count <= LioTripCardDensityPolicy.maxVisiblePassChipsPerCard)
            let card = LioTripStopCardPresentation.bounded(
                id: "crowded-1",
                time: "09:00",
                title: "故宫酒店",
                subtitle: "景山前街4号",
                passes: passes
            )
            #expect(LioTripCardDensityPolicy.passesAudit(card))
            #expect(card.fieldCount <= 4)
            #expect(card.estimatedTextLines <= 4)
            #expect(card.visiblePasses.count <= 2)
        }

        // P2-1 non-tautological negative proofs: `passesAudit` MUST return false on density violations!
        let dummyPass = LioTripStopPass(
            id: "p1", kind: .taxiShowCard, chipTitle: "Driver", symbol: "car",
            title: "Place", subtitle: nil, personalLines: [], publicShowCard: nil
        )
        let tooManyPasses = LioTripStopCardPresentation(
            id: "bad-passes",
            time: "09:00",
            title: "故宫",
            subtitle: "东城区",
            passes: [dummyPass, dummyPass, dummyPass]
        )
        #expect(!LioTripCardDensityPolicy.passesAudit(tooManyPasses))

        let tooManyFields = LioTripStopCardPresentation(
            id: "bad-fields",
            time: "09:00",
            title: "故宫",
            subtitle: "东城区",
            passes: [dummyPass],
            extraFieldCount: 1
        )
        #expect(tooManyFields.fieldCount == 5)
        #expect(!LioTripCardDensityPolicy.passesAudit(tooManyFields))

        let tooManyLines = LioTripStopCardPresentation(
            id: "bad-lines",
            time: "09:00",
            title: String(repeating: "A", count: 80),
            subtitle: String(repeating: "B", count: 80),
            passes: [],
            titleLineLimit: 3,
            detailLineLimit: 2
        )
        #expect(tooManyLines.estimatedTextLines == 6)
        #expect(!LioTripCardDensityPolicy.passesAudit(tooManyLines))

        // First-screen module count ceilings (Round 2 §3.1) and later-today cap (<= 3).
        #expect(LioTripCardDensityPolicy.maxFirstScreenModules(for: .beforeTrip(daysToGo: nil), hasTrip: false) == 2)
        #expect(LioTripCardDensityPolicy.maxFirstScreenModules(for: .beforeTrip(daysToGo: 5), hasTrip: true) == 3)
        #expect(LioTripCardDensityPolicy.maxFirstScreenModules(for: .arrivalDay, hasTrip: true) == 4)
        #expect(LioTripCardDensityPolicy.maxFirstScreenModules(for: .inChina(day: 2), hasTrip: true) == 4)
        #expect(LioTripCardDensityPolicy.maxFirstScreenModules(for: .departureDay(day: 5), hasTrip: true) == 4)
        #expect(LioTripCardDensityPolicy.maxFirstScreenModules(for: .ended, hasTrip: true) == 2)
        #expect(LioTripCardDensityPolicy.maxLaterTodayStops == 3)
    }

    // MARK: - 5. P12 Swift items[] Zero-Tombstone Incremental Upgrade (+ Negative stops[] Proof)

    @Test func p12UpgradePreservesItemsAndItemIDsWithZeroTombstonesAndRejectsStopsRename() throws {
        let fixtureURL = Self.repoRoot.appendingPathComponent("contracts/trip/structured-examples.4.json")
        let rawFixture = try Data(contentsOf: fixtureURL)
        let root = try #require(JSONSerialization.jsonObject(with: rawFixture) as? [String: Any])
        let cases = try #require(root["cases"] as? [String: [String: Any]])
        let sourceDoc = try #require(cases["matched"]?["content"] as? [String: Any])
        let sourceItems = try #require(sourceDoc["items"] as? [[String: Any]])
        let expectedIDs = sourceItems.compactMap { $0["id"] as? String }
        #expect(expectedIDs.count == 8)

        let sourceBytes = try JSONSerialization.data(withJSONObject: sourceDoc, options: [.sortedKeys, .withoutEscapingSlashes])

        // Positive: Plan E compatible upgrade keeps `"items"` and all 8 `items[].id` with 0 new tombstones.
        let audit = try LioTripPlanEUpgradeGuard.audit(previousBytes: sourceBytes, upgradedBytes: sourceBytes)
        #expect(audit.sourceCount == 8)
        #expect(audit.upgradedCount == 8)
        #expect(audit.newTombstones.isEmpty)
        #expect(audit.preservedIDs == expectedIDs)

        // End-to-end Swift projection: RichStructuredTripDocument -> LioPlanSummary -> LioTripCanvas preserves 100% of item IDs.
        let decoded = try RichStructuredTripDocument.decode(sourceBytes)
        let snapshotJSON = try Self.snapshotJSON(journeyID: "j-11111111111111111111111111111111", state: "active", tripDoc: sourceDoc, tripHash: decoded.contentSHA256)
        let snap = try JourneyV1.snapshot(Data(snapshotJSON.utf8))
        let plan = try #require(LioJourneyPlans.plan(of: snap))
        let canvas = LioTripCanvas(plan: plan)
        let projectedIDs = canvas.days.flatMap(\.points).map(\.id)
        #expect(projectedIDs == expectedIDs)

        // Negative P12 proof: renaming `"items"` -> `"stops"` creates 8 tombstones and MUST fail BOTH guards!
        var renamed = sourceDoc
        renamed["stops"] = renamed.removeValue(forKey: "items")
        let renamedBytes = try JSONSerialization.data(withJSONObject: renamed, options: [.sortedKeys, .withoutEscapingSlashes])
        #expect(throws: LioTripPlanEUpgradeGuard.Failure.renamedItemsToStops(tombstoneCount: 8)) {
            try LioTripPlanEUpgradeGuard.audit(previousBytes: sourceBytes, upgradedBytes: renamedBytes)
        }
        #expect(throws: (any Error).self) {
            try RichStructuredTripDocument.decode(renamedBytes)
        }

        // Negative: changing even a single `items[].id` fails with 1 tombstone.
        var rekeyed = sourceDoc
        var modifiedItems = sourceItems
        modifiedItems[0]["id"] = "mutated-item-id"
        rekeyed["items"] = modifiedItems
        let rekeyedBytes = try JSONSerialization.data(withJSONObject: rekeyed, options: [.sortedKeys, .withoutEscapingSlashes])
        #expect(throws: LioTripPlanEUpgradeGuard.Failure.tombstonesCreated([expectedIDs[0]])) {
            try LioTripPlanEUpgradeGuard.audit(previousBytes: sourceBytes, upgradedBytes: rekeyedBytes)
        }
    }

    // MARK: - 6. P11 / R09 Client end() Idempotency, J2 Protection & Read-Only History Query

    @Test func p11R09EndReconciliationProtectsActiveJ2AndReadsEndedJ1ViaIndependentHistoryRoute() async throws {
        let j1 = "j-11111111111111111111111111111111"
        let j2 = "j-22222222222222222222222222222222"
        let server = LioJourneyStoreTests.Server()
        let client = LioJourneyClient(baseURL: Self.origin, isCurrent: { true }, bearer: { "tok-owner" }) {
            try await server.exchange($0)
        }
        let store = LioJourneyStore(client: client, pause: { _ in })
        let owner = UUID()

        let j1ActiveJSON = Self.simpleJourneyJSON(journeyID: j1, state: "active")
        let j2ActiveJSON = Self.simpleJourneyJSON(journeyID: j2, state: "active")
        let j1EndedHistoryJSON = Self.simpleJourneyJSON(
            journeyID: j1,
            state: "ended",
            endedAt: "2026-12-28T09:15:00Z",
            endedReason: "user_ended",
            readOnly: true
        )
        let savedEndJSON = #"{"action_id":"app-end-j1","state":"saved","reason":null,"trip":null,"needs_version":null,"diff":[],"summary":""}"#

        // Step 1: Load active J1.
        server.script = [.json(j1ActiveJSON)]
        #expect(await store.refresh(owner: owner))
        #expect(store.snapshot?.journey?.journeyID == j1)

        // Step 2: End J1, but response is lost (offline) and immediate lookup gets 404 (in-flight).
        server.script = [.offline, .status(404, #"{"failure":"unknown_action"}"#)]
        let outcome = await store.end(actionID: "app-end-j1")
        #expect(outcome == .unknown(actionID: "app-end-j1"))
        #expect(store.unresolved == ["app-end-j1"])
        #expect(store.pendingEnds["app-end-j1"] == j1)
        #expect(store.archivedEndedJourneyIDs.isEmpty)

        // Step 3: Meanwhile J2 becomes active on the server; GET /v1/journey now returns J2.
        server.script = [.json(j2ActiveJSON)]
        #expect(await store.refresh(owner: owner))
        #expect(store.snapshot?.journey?.journeyID == j2)

        // Step 4: Reconcile J1's end action by its original client_action_id -> server confirms `saved`,
        //         then `GET /v1/journey` returns active J2. J1 is archived; J2 stays 100% active & untouched!
        server.script = [.json(savedEndJSON), .json(j2ActiveJSON)]
        await store.reconcile()
        #expect(store.unresolved.isEmpty)
        #expect(store.pendingEnds.isEmpty)
        #expect(store.archivedEndedJourneyIDs == [j1])
        #expect(store.snapshot?.journey?.journeyID == j2)
        // POST /v1/journey/end was sent strictly once (reconciled via GET /v1/journey/actions).
        #expect(server.routes.filter { $0 == "POST /v1/journey/end" }.count == 1)
        #expect(server.routes.contains("GET /v1/journey/actions?id=app-end-j1"))

        // Step 5: Read ended J1 via independent read-only history endpoint -> succeeds without touching active J2!
        server.script = [.json(j1EndedHistoryJSON)]
        let historyResult = await store.readHistory(journeyID: j1)
        guard case .success(let histSnapshot) = historyResult else {
            Issue.record("Expected historical snapshot, got \(historyResult)")
            return
        }
        #expect(server.routes.last == "GET /v1/journey/history/\(j1)")
        #expect(histSnapshot.journey?.journeyID == j1)
        #expect(histSnapshot.journey?.state == "ended")
        #expect(histSnapshot.journey?.endedReason == "user_ended")
        #expect(histSnapshot.journey?.endedAt == "2026-12-28T09:15:00Z")
        #expect(histSnapshot.journey?.readOnly == true)
        #expect(histSnapshot.proposals.isEmpty)
        // Active J2 in store.snapshot is untouched!
        #expect(store.snapshot?.journey?.journeyID == j2)

        // Step 6: Unknown / cross-account / active journey history returns `.unknownJourney` (404).
        server.script = [.status(404, #"{"failure":"unknown_journey"}"#)]
        let missingHistory = await store.readHistory(journeyID: j2)
        if case .failure(.unknownJourney) = missingHistory {
            // expected
        } else {
            Issue.record("Expected .failure(.unknownJourney), got \(missingHistory)")
        }
        #expect(store.snapshot?.journey?.journeyID == j2)

        // Step 7: Invalid journey_id fails client-side before sending any HTTP request.
        let countBefore = server.sent.count
        let badHistory = await store.readHistory(journeyID: "../secret")
        if case .failure(.invalidRequest) = badHistory {
            // expected
        } else {
            Issue.record("Expected .failure(.invalidRequest), got \(badHistory)")
        }
        #expect(server.sent.count == countBefore)

        // Step 8: P2-2 accessRefused hides archived ended journeys via `visibleArchivedEndedJourneyIDs`.
        #expect(store.visibleArchivedEndedJourneyIDs == [j1])
        server.script = [.status(403, #"{"failure":"denied"}"#)]
        #expect(await store.refresh(owner: owner) == false)
        #expect(store.accessRefused)
        #expect(store.visibleArchivedEndedJourneyIDs.isEmpty)
        server.script = [.json(j2ActiveJSON)]
        #expect(await store.refresh(owner: owner))
        #expect(!store.accessRefused)
        #expect(store.visibleArchivedEndedJourneyIDs == [j1])

        // Step 9: Switching account clears archived ended journey IDs and pending ends.
        server.script = [.json(j2ActiveJSON)]
        _ = await store.refresh(owner: UUID())
        #expect(store.archivedEndedJourneyIDs.isEmpty)
        #expect(store.visibleArchivedEndedJourneyIDs.isEmpty)
        #expect(store.pendingEnds.isEmpty)
    }

    @Test func p23EndReturnsAccountChangedWhenAccountSwitchesDuringSettleRead() async {
        let jA = "j-aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
        let jB = "j-bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"
        let ownerA = UUID()
        let ownerB = UUID()
        let server = LioJourneyStoreTests.Server()
        let client = LioJourneyClient(baseURL: Self.origin, isCurrent: { true }, bearer: { "tok" }) {
            try await server.exchange($0)
        }
        let store = LioJourneyStore(client: client, pause: { _ in })

        let jAActiveJSON = Self.simpleJourneyJSON(journeyID: jA, state: "active")
        let jBActiveJSON = Self.simpleJourneyJSON(journeyID: jB, state: "active")
        let savedEndJSON = #"{"action_id":"app-end-a","state":"saved","reason":null,"trip":null,"needs_version":null,"diff":[],"summary":""}"#

        // 1. Load Account A's active journey.
        server.script = [.json(jAActiveJSON)]
        #expect(await store.refresh(owner: ownerA))
        #expect(store.snapshot?.journey?.journeyID == jA)

        // 2. Account A calls `end()`. `POST /v1/journey/end` returns `.saved`, then during `settle()`'s
        //    follow-up `GET /v1/journey`, Account B signs in via `store.refresh(owner: ownerB)`.
        server.script = [.json(savedEndJSON), .json(jAActiveJSON)]
        var readCountAfterEnd = 0
        let interceptingClient = LioJourneyClient(baseURL: Self.origin, isCurrent: { true }, bearer: { "tok" }) { req in
            let response = try await server.exchange(req)
            if req.httpMethod == "GET", req.url?.path == "/v1/journey" {
                readCountAfterEnd += 1
                if readCountAfterEnd == 1 {
                    // Account B takes over while Account A's settle read is in flight.
                    server.script.insert(.json(jBActiveJSON), at: 0)
                    _ = await store.refresh(owner: ownerB)
                }
            }
            return response
        }
        store.rebind(client: interceptingClient)

        let outcome = await store.end(actionID: "app-end-a")
        #expect(outcome == .failed(.accountChanged))
        #expect(store.snapshot?.journey?.journeyID == jB)
        #expect(store.archivedEndedJourneyIDs.isEmpty)
        #expect(store.visibleArchivedEndedJourneyIDs.isEmpty)
        #expect(store.pendingEnds.isEmpty)
    }

    // MARK: - Helpers

    private static func simpleJourneyJSON(
        journeyID: String,
        state: String,
        endedAt: String? = nil,
        endedReason: String? = nil,
        readOnly: Bool = false
    ) -> String {
        var extra = ""
        if let endedAt { extra += #","ended_at":"\#(endedAt)""# }
        if let endedReason { extra += #","ended_reason":"\#(endedReason)""# }
        if readOnly { extra += #","read_only":true"# }
        return #"{"version":"journey.1","journey":{"journey_id":"\#(journeyID)","state":"\#(state)","origin":"user","created_at":"2026-12-28T08:00:00Z","last_active_at":"2026-12-28T08:30:00Z"\#(extra)},"trip":null,"facts":{"needs_version":1,"fields":{}},"wishes":[],"proposals":[]}"#
    }

    private static func snapshotJSON(
        journeyID: String,
        state: String,
        tripDoc: [String: Any],
        tripHash: String
    ) throws -> String {
        let root: [String: Any] = [
            "version": "journey.1",
            "journey": [
                "journey_id": journeyID,
                "state": state,
                "origin": "user",
                "created_at": "2026-12-28T08:00:00Z",
                "last_active_at": "2026-12-28T08:30:00Z",
            ],
            "trip": [
                "trip_id": "trip-\(journeyID)",
                "version": 1,
                "content_sha256": tripHash,
                "content": tripDoc,
                "origins": [String: Any](),
            ],
            "facts": ["needs_version": 1, "fields": [String: Any]()],
            "wishes": [Any](),
            "proposals": [Any](),
        ]
        let data = try JSONSerialization.data(withJSONObject: root, options: [.sortedKeys, .withoutEscapingSlashes])
        return String(decoding: data, as: UTF8.self)
    }
}
