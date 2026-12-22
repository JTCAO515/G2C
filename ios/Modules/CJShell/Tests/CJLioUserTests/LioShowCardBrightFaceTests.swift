import Testing
@testable import CJLioUser

/// #2676: the visitor-facing side never greets twice. A main sentence that opens with 您好， drops it under the plain
/// 您好： for every card except the driver's, whose opening line is its own request.
struct LioShowCardBrightFaceTests {
    @Test func frontDeskCardsDoNotGreetTwice() {
        let card = LioShowCardKind.checkIn.content(LioShowCardInput())
        #expect(card.presentation == .frontDesk)
        let face = card.brightFace
        #expect(face.greeting == "您好：")
        #expect(face.main == "我有预订，想办理入住。")
        #expect(!face.main.hasPrefix("您好"))
    }

    @Test func noCardOpensTheMainSentenceWithAGreetingUnderAGreeting() {
        for kind in LioShowCardKind.allCases {
            for input in [LioShowCardInput(), LioShowCardInput(hotel: .init(nameZH: "北京王府井希尔顿酒店", addressZH: "北京市东城区王府井东街8号"), nights: 2)]
            where kind.canShow(input) {
                let face = kind.content(input).brightFace
                #expect(!face.main.isEmpty, "\(kind)")
                #expect(!((face.greeting ?? "").hasPrefix("您好") && face.main.hasPrefix("您好")), "\(kind)")
            }
        }
    }

    /// The allergy card with something chosen opens with JT's sentence and no greeting under a greeting.
    @Test func theAllergyCardWithAChoiceHasAMainSentence() {
        var input = LioShowCardInput()
        input.foodAllergies = [.peanut]
        let face = LioShowCardKind.foodAllergy.content(input).brightFace
        #expect(!face.main.isEmpty && face.main.hasPrefix("我们这桌有人对花生过敏。"))
        #expect(!((face.greeting ?? "").hasPrefix("您好") && face.main.hasPrefix("您好")))
    }

    @Test func generalCardsKeepTheirGreetingAndDriverCardsAreUntouched() {
        let general = LioShowCardContent(mainZH: "您好，请问可以付现金吗？")
        #expect(general.brightFace.greeting == "您好：")
        #expect(general.brightFace.main == "请问可以付现金吗？")

        let plain = LioShowCardContent(mainZH: "请帮我叫车。")
        #expect(plain.brightFace.greeting == "您好：")
        #expect(plain.brightFace.main == "请帮我叫车。")

        let driver = LioShowCardContent(mainZH: "您好，北京南站", presentation: .driver)
        #expect(driver.brightFace.greeting == "师傅您好，请送我到：")
        #expect(driver.brightFace.main == "您好，北京南站")

        let bare = LioShowCardContent(mainZH: "您好，", presentation: .frontDesk)
        #expect(bare.brightFace.greeting == "您好，我想办理：")
        #expect(bare.brightFace.main == "您好，")
    }

    @Test func aLeadLineThatGreetsReplacesTheOpeningLine() {
        let meeting = LioShowCardContent.meeting(LioMeetingCardInput(contact: "张经理", time: "", address: ""))
        #expect(meeting.brightFace.greeting == nil)
        #expect(meeting.brightFace.main == "张经理")

        let menu = LioShowCardContent(leadZH: "您好，我想点这些菜：", mainZH: "宫保鸡丁")
        #expect(menu.brightFace.greeting == nil)

        let plainLead = LioShowCardContent(leadZH: "请送我到这个火车站", mainZH: "北京南站")
        #expect(plainLead.brightFace.greeting == "您好：")

        let driver = LioShowCardContent(leadZH: "您好，请送我到", mainZH: "北京南站", presentation: .driver)
        #expect(driver.brightFace.greeting == "师傅您好，请送我到：")
    }

    /// Dual-track invariant (I18N-01..05): across all 5 newly supported languages (`fr/ja/ru/es/ko`),
    /// the bright face rendered for local Chinese staff/drivers contains strictly the Simplified Chinese
    /// fields with zero non-Chinese traveler gloss or localized notes leaking onto it.
    @Test func brightFaceRemainsStrictlySimplifiedChineseAcrossFiveNewLanguages() {
        let newLanguages: [LioLanguage] = [.french, .japanese, .russian, .spanish, .korean]
        var input = LioShowCardInput(
            hotel: .init(nameZH: "北京王府井希尔顿酒店", addressZH: "北京市东城区王府井东街8号"),
            nights: 2,
            destinationZH: "北京南站"
        )
        input.bookingName = "DUPONT MARIE"
        input.roomNumber = "808"
        input.pickUpTime = "17:30"
        input.symptoms = [.fever]
        input.symptomDays = .today
        input.conditions = [.pregnant]
        input.medicineName = "Paracetamol"
        input.drugAllergies = [.penicillin]
        input.foodAllergies = [.peanut, .sesame]
        input.wallet = .alipay
        input.placeZH = "故宫博物院"
        input.nearest = .metro
        input.amount = "200"
        input.currency = .eur
        input.atmLocation = "王府井"

        for language in newLanguages {
            for kind in LioShowCardKind.allCases {
                let base = kind.content(input)
                let localized = kind.content(input, language: language, allowUnreviewedMedicalCopy: true)
                let rendered = ([localized.brightFace.greeting, localized.leadZH, localized.brightFace.main,
                                 localized.noteZH, localized.brightFaceClosing].compactMap { $0 }
                                + localized.detailsZH)
                let baseRendered = ([base.brightFace.greeting, base.leadZH, base.brightFace.main,
                                     base.noteZH, base.brightFaceClosing].compactMap { $0 }
                                    + base.detailsZH)
                #expect(rendered == baseRendered, "\(kind) \(language)")
                let joined = rendered.joined(separator: "\n")
                for line in localized.gloss where !line.isEmpty && !base.detailsZH.contains(line) {
                    #expect(!joined.contains(line), "gloss leaked on bright face for \(kind) \(language): \(line)")
                }
                if let noteLocalized = localized.noteLocalized, !noteLocalized.isEmpty {
                    #expect(!joined.contains(noteLocalized), "noteLocalized leaked on bright face for \(kind) \(language)")
                }
                // Verify no Kana, Hangul, or Cyrillic leaked onto bright face.
                let leakedForeignScript = joined.unicodeScalars.contains { s in
                    let v = s.value
                    return (0x3040...0x30FF).contains(v)
                        || (0xAC00...0xD7AF).contains(v)
                        || (0x0400...0x052F).contains(v)
                }
                #expect(!leakedForeignScript, "foreign script leaked on bright face for \(kind) \(language)")
            }

            // Allergy staff card bright face must stay verbatim JT Chinese with no gloss leakage.
            let allergyBase = LioAllergyStaffCard.content([.peanut, .sesame])!
            let allergyLoc = LioAllergyStaffCard.content([.peanut, .sesame], language: language, allowUnreviewed: true)!
            #expect(allergyLoc.brightFace.greeting == nil)
            #expect(allergyLoc.brightFaceClosing == nil)
            #expect(allergyLoc.brightFace.main == allergyBase.brightFace.main)
            #expect(allergyLoc.leadZH == nil && allergyLoc.detailsZH.isEmpty && allergyLoc.noteZH == nil)
        }
    }
}
