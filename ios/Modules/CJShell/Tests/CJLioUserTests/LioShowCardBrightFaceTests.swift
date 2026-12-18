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
}
