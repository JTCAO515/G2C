import CoreText
import Foundation
import PDFKit
import Testing
@testable import CJLioUser

@MainActor
struct LioTripPicksTransportI18nTests {
    private let zone = LioTripChecklist.beijing
    private let allLanguages = LioLanguage.allCases

    // MARK: - Language closed set

    @Test func supportsExactlySevenApprovedLanguages() {
        #expect(allLanguages.count == 8)
        #expect(allLanguages.map(\.bcp47) == ["en", "zh-Hans", "fr-FR", "ja-JP", "ru-RU", "es", "ko-KR", "de-DE"])
        #expect(!allLanguages.map(\.bcp47).contains("zh-Hant"))
        #expect(!allLanguages.map(\.bcp47).contains("ar"))
    }

    // MARK: - Russian CLDR 4-tier plurals (1/2/4/5/11/12/14/21/22/25)

    @Test func russianDayPluralsCoverOneFewManyAndTeenExceptions() {
        let cases: [(Int, String)] = [
            (1, "1 день"),
            (2, "2 дня"),
            (4, "4 дня"),
            (5, "5 дней"),
            (11, "11 дней"),
            (12, "12 дней"),
            (14, "14 дней"),
            (21, "21 день"),
            (22, "22 дня"),
            (25, "25 дней"),
        ]
        for (count, expected) in cases {
            #expect(LioTripLocaleCopy.days(count, .russian) == expected, "count=\(count)")
            #expect(LioTripLocaleCopy.daysToGo(count, .russian) == "Через \(expected)", "count=\(count)")
            #expect(LioTripLocaleCopy.daysUntilArrival(count, .russian) == "До прибытия \(expected)", "count=\(count)")
        }

        // Verify the decimal `.other` branch from foundation CLDR rules (`1.5 дня`).
        let ruForms = LioPluralForms(one: "{count} день", few: "{count} дня", many: "{count} дней", other: "{count} дня")
        #expect(ruForms.resolveDecimal(integerPart: 1, fractionDigits: 1, hasNonZeroFraction: true, for: .russian) == "{count} дня")
        #expect(LioPluralCategory.decimal(integerPart: 1, fractionDigits: 1, hasNonZeroFraction: true, for: .russian) == .other)
    }

    @Test func russianPluralsFlowIntoTripDatesPhaseStripBannerTransportAndReminders() throws {
        let arrival = try #require(LioTripDay("2026-12-01"))
        let dayCases: [(Int, String)] = [
            (1, "1 день"),
            (2, "2 дня"),
            (4, "4 дня"),
            (5, "5 дней"),
            (11, "11 дней"),
            (12, "12 дней"),
            (14, "14 дней"),
            (21, "21 день"),
            (22, "22 дня"),
            (25, "25 дней"),
        ]

        for (count, unit) in dayCases {
            // Dates span (`count` inclusive days)
            let lastDay = arrival.adding(days: count - 1)
            let datesText = LioTripHomeCopy.dates(arrival: arrival, lastDay: lastDay, .russian)
            #expect(datesText.hasSuffix(" · \(unit)"), "dates=\(datesText)")

            // Phase countdown
            let phaseText = LioTripHomeCopy.phase(.beforeTrip(daysToGo: count), .russian)
            if count == 1 {
                #expect(phaseText == "Прибытие завтра")
            } else {
                #expect(phaseText == "До прибытия \(unit)", "phase=\(phaseText)")
            }

            // NowStrip + StageBanner countdown
            let now = arrival.adding(days: -count).start(in: zone)
            let profile = LioTripProfile(arrival: arrival, stayDays: 3, cityID: "beijing", startedAt: now)
            let checklist = LioTripChecklist(.init(now: now, timeZone: zone, profile: profile))
            let strip = try #require(LioNowStripCopy(checklist: checklist, city: "Пекин", now: now, timeZone: zone, language: .russian))
            #expect(strip.leading == "Пекин · Через \(unit)")
            let banner = try #require(LioStageBannerCopy.resolve(
                hasRestoredHistory: false, checklist: checklist, city: "Пекин",
                now: now, timeZone: zone, language: .russian
            ))
            #expect(banner.title == "Пекин · Через \(unit)")

            // Reminder mute confirmation
            let expectedReminderNoun: String = switch LioPluralCategory.integer(count, for: .russian) {
            case .one: "напоминание"
            case .few: "напоминания"
            case .many, .zero, .two, .other: "напоминаний"
            }
            #expect(LioReminderCardWords.muteMessage(count, language: .russian).contains("\(count) \(expectedReminderNoun)"))
        }

        // Transport arrivalSpoken multi-day Russian plurals
        let sh = LioTransportCity.resolve("上海")!.stations[0]
        let bj = LioTransportCity.resolve("北京")!.stations[0]
        for (days, unit) in [(2, "2 дня"), (5, "5 дней"), (11, "11 дней"), (21, "21 день"), (22, "22 дня"), (25, "25 дней")] {
            let option = LioTransportOption(
                mode: .rail, number: "Z1", carrierZH: nil, carrierEN: nil,
                departure: sh, arrival: bj, departTime: "00:00", arriveTime: "08:00",
                durationMinutes: days * 1440 + 480, fares: []
            )
            #expect(LioTransportFormat.arrivalSpoken(option, .russian) == "Прибытие в 08:00, через \(unit)")
        }
    }

    // MARK: - 7-language date formatting & zero zh/en regression

    @Test func dateFormattingUsesBcp47LocaleAcrossAllSevenLanguages() throws {
        let day = try #require(LioTripDay("2026-12-08"))
        let last = try #require(LioTripDay("2026-12-14"))

        // Settled zh/en regression
        #expect(LioTripHomeCopy.dayText(day, .english) == "8 Dec")
        #expect(LioTripHomeCopy.dayText(day, .chinese) == "12月8日")
        #expect(LioTripHomeCopy.dates(arrival: day, lastDay: last, .english) == "8 Dec–14 Dec · 7 days")
        #expect(LioTripHomeCopy.dates(arrival: day, lastDay: last, .chinese) == "12月8日–12月14日 · 7 天")

        // New 5 languages strictly match Foundation `Date.FormatStyle` with `Locale(identifier: language.bcp47)`
        for language in [LioLanguage.french, .japanese, .russian, .spanish, .korean] {
            let expectedDay = LioLocalizedFormat.monthDay(day.start(in: zone), language: language, timeZone: zone)
            #expect(LioTripHomeCopy.dayText(day, language) == expectedDay, "\(language.bcp47)")
            let dates = LioTripHomeCopy.dates(arrival: day, lastDay: last, language)
            #expect(dates.contains(expectedDay), "\(language.bcp47): \(dates)")
        }
        #expect(LioTripHomeCopy.dayText(day, .french).localizedCaseInsensitiveContains("déc"))
        #expect(LioTripHomeCopy.dayText(day, .russian).localizedCaseInsensitiveContains("дек"))
        #expect(LioTripHomeCopy.dayText(day, .spanish).localizedCaseInsensitiveContains("dic"))
        #expect(LioTripHomeCopy.dayText(day, .japanese) == "12月8日")
        #expect(LioTripHomeCopy.dayText(day, .korean) == "12월 8일")

        // NowStrip + StageBanner time formatting across all 7 languages
        let arrival = try #require(LioTripDay("2026-03-10"))
        let day2 = arrival.adding(days: 1)
        let now = day2.start(in: zone).addingTimeInterval(9 * 3_600 + 30 * 60)
        let profile = LioTripProfile(arrival: arrival, stayDays: 4, cityID: "beijing", startedAt: now)
        let checklist = LioTripChecklist(.init(now: now, timeZone: zone, profile: profile))
        for language in allLanguages {
            let strip = try #require(LioNowStripCopy(checklist: checklist, city: "Beijing", now: now, timeZone: zone, language: language))
            let banner = try #require(LioStageBannerCopy.resolve(
                hasRestoredHistory: false, checklist: checklist, city: "Beijing",
                now: now, timeZone: zone, language: language
            ))
            let expectedTime = LioTripLocaleCopy.shortTime(now, language: language, timeZone: zone)
            #expect(strip.leading.contains(expectedTime), "\(language.bcp47): \(strip.leading)")
            #expect(banner.title.contains(expectedTime), "\(language.bcp47): \(banner.title)")
        }

        // Cross-date local clock formatting in LioReminderCardWords
        let bjLate = try #require(LioAttractionBookingRule.calendar.date(from: DateComponents(year: 2026, month: 12, day: 15, hour: 0, minute: 30)))
        let london = try #require(TimeZone(identifier: "Europe/London"))
        #expect(LioReminderCardWords.localClock(bjLate, language: .english, local: london) == "12/14 16:30")
        #expect(LioReminderCardWords.localClock(bjLate, language: .chinese, local: london) == "12月14日 16:30")
        for language in [LioLanguage.french, .japanese, .russian, .spanish, .korean] {
            let formatted = try #require(LioReminderCardWords.localClock(bjLate, language: language, local: london))
            let expectedDay = LioLocalizedFormat.monthDay(bjLate, language: language, timeZone: london)
            #expect(formatted == "\(expectedDay) 16:30", "\(language.bcp47)")
        }
    }

    // MARK: - Picks 7-language labels & BCP-47 sorting

    @Test func picksLabelsCoverAllSevenLanguagesAndSortByLocale() {
        for language in allLanguages {
            #expect(Set(LioPicksCategory.allCases.map { $0.title(language) }).count == LioPicksCategory.allCases.count)
            #expect(Set(LioPicksSort.allCases.map { $0.title(language) }).count == LioPicksSort.allCases.count)
            #expect(Set(LioPickFactKey.allCases.map { $0.title(language) }).count == LioPickFactKey.allCases.count)
        }
        // Distinct non-English translations for the 5 new languages
        for language in [LioLanguage.french, .japanese, .russian, .spanish, .korean] {
            #expect(LioPicksCategory.hotels.title(language) != LioPicksCategory.hotels.title(.english))
            #expect(LioPicksCategory.food.title(language) != LioPicksCategory.food.title(.english))
            #expect(LioPickFactKey.englishFrontDesk.title(language) != LioPickFactKey.englishFrontDesk.title(.english))
        }

        // Locale collation check: French accents, Chinese pinyin, English numeric order
        let library = Data(#"""
        {
          "version": "g2c-places-app.1",
          "places": [
            {"id":"p_sh","city":"shanghai","category":"attraction","kind":"museum","tier":"main","rank":1,"name_zh":"上海博物馆","name_en":"Stop 10 Museum"},
            {"id":"p_bj","city":"beijing","category":"attraction","kind":"museum","tier":"main","rank":2,"name_zh":"北京博物馆","name_en":"Stop 2 Museum"},
            {"id":"p_cd","city":"chengdu","category":"attraction","kind":"museum","tier":"main","rank":3,"name_zh":"成都博物馆","name_en":"Étoile Gallery"},
            {"id":"p_xa","city":"xian","category":"attraction","kind":"museum","tier":"main","rank":4,"name_zh":"西安博物馆","name_en":"Ecole Gallery"}
          ]
        }
        """#.utf8)
        let picks = LioPicksCatalog(base: LioPlaceCatalog(library: library, developmentPack: nil))

        // zh-Hans sorts by pinyin: 北京 (B) < 成都 (C) < 上海 (S) < 西安 (X)
        let zhIDs = picks.items(category: .sights, sort: .name, language: .chinese).map(\.id)
        #expect(zhIDs == ["p_bj", "p_cd", "p_sh", "p_xa"])

        // fr-FR keeps Ecole before Étoile and Stop 2 before Stop 10
        let frIDs = picks.items(category: .sights, sort: .name, language: .french).map(\.id)
        #expect(frIDs == ["p_xa", "p_cd", "p_bj", "p_sh"])
    }

    // MARK: - Trip / Hotel / Transport / Relay 7-language coverage + pure Chinese driver face

    @Test func hotelTransportAndRelayCoverSevenLanguagesAndKeepPureChineseDriverFace() throws {
        // Pure Chinese driver requests must never change across languages.
        for city in LioTransportCity.all {
            for station in city.stations {
                #expect(station.driverRequestZH == "请送我到这个火车站")
                for language in allLanguages where language != .chinese {
                    #expect(station.secondaryName(in: language) == station.nameZH)
                }
                #expect(station.secondaryName(in: .chinese) == nil)
            }
            for airport in city.airports {
                #expect(airport.driverRequestZH == "请送我到这个机场")
            }
        }

        let hub = LioHubPlace(
            id: "hub-pek", city: "beijing", hubType: .airport,
            nameZh: "北京首都国际机场", nameEn: "Beijing Capital International Airport", code: "PEK",
            terminals: [.init(name: "T3", noteZh: "国际航班", noteEn: "International flights")],
            toCityZh: ["机场快线"], toCityEn: ["Airport Express"],
            foreignerTipsZh: ["带好护照"], foreignerTipsEn: ["Keep your passport ready"],
            officialUrl: "https://example.com", checkedOn: "2026-12-01"
        )
        #expect(hub.driverRequestZH == "请送我到这个机场")
        for language in allLanguages where language != .chinese {
            #expect(hub.secondaryName(language) == "北京首都国际机场")
            #expect(hub.toCity(language) == ["Airport Express"])
            #expect(hub.tips(language) == ["Keep your passport ready"])
            #expect(hub.terminalNote(hub.terminals![0], language) == "International flights")
        }

        let hotel = LioHotelOffer(
            id: "h1", nameZH: "北京王府井希尔顿酒店", nameEN: "Hilton Beijing Wangfujing",
            addressZH: "东城区王府井东街8号", addressEN: "8 Wangfujing East Street, Dongcheng",
            coordinate: .init(latitude: 39.9139, longitude: 116.4127, referenceSystem: .gcj02),
            rating: "4.7",
            price: .init(min: 980, max: 1460, kind: .reference),
            metro: .init(nameZH: "王府井站", nameEN: "Wangfujing Station", meters: 1250),
            foreignGuests: .accepted,
            booking: URL(string: "https://relay.example.invalid/v1/tools/hotel/out/handle_aaaaaaaaaaaaaaaa")!
        )
        let results = LioHotelResults(source: .tripCom, offers: [hotel], unappliedFilters: [.checkIn, .price], affiliateLinks: true)
        #expect(hotel.taxiPlace.nameZH == "北京王府井希尔顿酒店")
        #expect(hotel.taxiPlace.addressZH == "东城区王府井东街8号")

        for language in allLanguages {
            #expect(!LioHotelResults.disclosure(language).isEmpty)
            #expect(results.notice(language)?.contains("Trip.com") == true)
            #expect(!(hotel.priceText(language) ?? "").isEmpty)
            #expect(!(hotel.metroText(language) ?? "").isEmpty)
            for band in LioHotelPriceBand.allCases { #expect(!band.title(language).isEmpty) }
            for failure in [LioHotelFailure.signInRequired, .notEnabled, .quotaExceeded, .rateLimited, .timedOut, .unavailable] {
                #expect(!failure.message(language).isEmpty)
            }
            for mode in LioTransportMode.allCases {
                #expect(!mode.name(language).isEmpty)
                #expect(!mode.availabilityNote(language).isEmpty)
                #expect(!LioTransportCopy.footer(mode, language).isEmpty)
            }
            #expect(LioTransportMode.rail.availabilityNote(language).contains("12306"))
            #expect(!LioTransportCopy.disclosure(language).isEmpty)
            for problem in [LioTransportQuery.Problem.unknownFrom, .unknownTo, .sameCity, .pastDate, .tooFarAhead] {
                #expect(!problem.message(language).isEmpty)
            }
            for failure in [LioTransportRelayFailure.signInRequired, .unavailableForAccount, .quotaExceeded, .offline, .timedOut, .unavailable, .lookupUnavailable] {
                #expect(!failure.message(language).isEmpty)
            }
            #expect(!LioTransportFormat.duration(135, language).isEmpty)
            #expect(!LioTransportFormat.from(55_300, language).isEmpty)
            if language != .chinese {
                #expect(hotel.subtitle(language) == "北京王府井希尔顿酒店")
                #expect(hotel.title(language) == "Hilton Beijing Wangfujing")
            }
        }
    }

    // MARK: - Roadbook templates & PDF fonts / pure Chinese driver address

    @Test func roadbookTemplatesHaveNoPricesOrLiveClaimsAcrossAllSevenLanguages() throws {
        let price = try NSRegularExpression(pattern: #"\d\s*(元|块|yuan|RMB)|[¥$]"#, options: [.caseInsensitive])
        let live = try NSRegularExpression(pattern: #"今天|今日|余票|售罄|today|sold out"#, options: [.caseInsensitive])
        for language in allLanguages {
            let books = LioRoadbookTemplates.all(language)
            #expect(books.count == 2)
            for book in books {
                let text = book.itinerary.days.flatMap(\.stops).map { [$0.text, $0.tip ?? "", $0.note ?? ""].joined(separator: " ") }
                    .joined(separator: " ") + book.itinerary.lodgingArea
                let range = NSRange(text.startIndex..., in: text)
                #expect(price.firstMatch(in: text, range: range) == nil, "\(language.bcp47) \(book.id)")
                #expect(live.firstMatch(in: text, range: range) == nil, "\(language.bcp47) \(book.id)")
                #expect(book.itinerary.days.flatMap(\.stops).allSatisfy { LioRoadbook.driverAddress($0.place) != nil })
            }
        }
        #expect(LioRoadbookTemplates.beijing(.french).itinerary.title == "Trois jours classiques à Pékin")
        #expect(LioRoadbookTemplates.beijing(.japanese).itinerary.title == "北京 定番3日間コース")
        #expect(LioRoadbookTemplates.beijing(.russian).itinerary.title == "Три классических дня в Пекине")
        #expect(LioRoadbookTemplates.beijing(.spanish).itinerary.title == "Tres días clásicos en Pekín")
        #expect(LioRoadbookTemplates.beijing(.korean).itinerary.title == "베이징 클래식 3일 코스")
    }

    @Test func roadbookPdfBuildsWithScriptAppropriateFontsAndKeepsChineseAddressesInAllLanguages() throws {
        let expectedMarkers: [LioLanguage: String] = [
            .english: "Travel roadbook",
            .chinese: "自由行路书",
            .french: "Carnet de voyage",
            .japanese: "旅のロードブック",
            .russian: "Путевой маршрут",
            .spanish: "Guía de viaje",
            .korean: "여행 로드북",
            .german: "Reisehandbuch",
        ]
        for language in allLanguages {
            let cascade = LioRoadbookPDF.fontCascadeNames(for: language, bold: false)
            #expect(cascade.contains("PingFangSC-Regular"), "\(language.bcp47) must retain CJK fallback for Chinese driver addresses")
            if language == .japanese {
                #expect(cascade.first == "HiraginoSans-W3")
            } else if language == .korean {
                #expect(cascade.first == "AppleSDGothicNeo-Regular")
            }

            let book = LioRoadbookTemplates.beijing(language)
            let pdfData = LioRoadbookPDF.data(for: book, language: language)
            let pdf = try #require(PDFDocument(data: pdfData))
            #expect(pdf.pageCount >= 4, "\(language.bcp47)")
            let text = try #require(pdf.string)
            #expect(text.contains(expectedMarkers[language]!), "\(language.bcp47)")
            #expect(text.contains("景山前街4号"), "\(language.bcp47) must preserve pure Chinese driver address")
            #expect(text.contains("故宫博物院"), "\(language.bcp47) must preserve pure Chinese place name")
            #expect(!LioRoadbookPDF.fileName(for: book, language: language).isEmpty)

            // Verify the selected CTFont exists with a valid positive size.
            let font = LioRoadbookPDF.font(for: language, size: 12, bold: false)
            #expect(CTFontGetSize(font) == 12)
        }
    }

    // MARK: - Reminders across all 7 languages

    @Test func reminderCardsAndWeatherWarningsSupportAllSevenLanguages() throws {
        var weatherRecord = LioServerReminderTests.record(
            kind: "weather_alert", key: "1003@39.9,116.3", day: "2026-12-11",
            fire: nil, proposal: ["review_change", "dismiss", "mute_kind"]
        )
        weatherRecord["facts"] = ["event": "rainstorm", "color": "yellow", "headline": "北京市气象台发布暴雨黄色预警信号"]
        weatherRecord["sources"] = [["title": "北京市气象台", "url": "https://www.qweather.com/", "checked_at": "2026-12-10"]]
        let weatherTrigger = try #require(LioReminderTrigger(record: weatherRecord))
        let warning = try #require(weatherTrigger.weather)

        let day = try #require(LioTripDay("2026-12-14"))
        let now = try #require(LioAttractionBookingRule.day("2026-12-10"))
        let trainRecord = try #require(LioTravelNumberReminders.trainCheck(
            number: "G79",
            day: day,
            now: now
        ))

        for language in allLanguages {
            let weatherWords = LioReminderCardWords(trigger: weatherTrigger, language: language)
            #expect(!warning.badge(language).isEmpty)
            #expect(!weatherWords.title.isEmpty)
            #expect(weatherWords.detail.contains("北京市气象台发布暴雨黄色预警信号"), "\(language.bcp47)")
            #expect(!warning.draft(day: "2026-12-11", language: language).isEmpty)

            let trainWords = LioReminderCardWords(trigger: trainRecord, language: language)
            #expect(trainWords.title.contains("G79"))
            #expect(trainWords.detail.contains("12306"))
            #expect(!LioReminderCardWords.muteTitle(language).isEmpty)
            #expect(!LioReminderCardWords.muteMessage(3, language: language).isEmpty)
        }
    }
}
