import Testing
@testable import CJLioUser

struct LioQuoteLionTests {
    @Test func eachCategoryPicksItsPoseInBothLanguages() {
        #expect(LioQuoteLion.pose(for: "早上去胡同口吃煎饼，晚餐留给烤鸭。") == .eat)
        #expect(LioQuoteLion.pose(for: "Try the dumplings for lunch and a hotpot restaurant for dinner.") == .eat)
        #expect(LioQuoteLion.pose(for: "步行十分钟到地铁站，换乘 2 号线。") == .walk)
        #expect(LioQuoteLion.pose(for: "Take the metro two stops, then transfer to a bus.") == .walk)
        #expect(LioQuoteLion.pose(for: "景山是拍故宫全景最好的机位，日落前到。") == .photo)
        #expect(LioQuoteLion.pose(for: "Jingshan has the best view for photos; come before sunset.") == .photo)
        #expect(LioQuoteLion.pose(for: "晚上去后海，夜里的酒吧街很热闹。") == .night)
        #expect(LioQuoteLion.pose(for: "In the evening the bars by the lake stay open late at night.") == .night)
    }

    @Test func anAnswerWithNoCueWaves() {
        #expect(LioQuoteLion.pose(for: "") == .hello)
        #expect(LioQuoteLion.pose(for: "很高兴认识你！告诉我去哪座城市、玩几天。") == .hello)
        #expect(LioQuoteLion.pose(for: "Nice to meet you! Which city, and for how many days?") == .hello)
    }

    @Test func englishCuesMatchWholeWordsOrPluralsOnly() {
        #expect(LioQuoteLion.pose(for: "Take a seat; it is barely a minute.") == .hello)
        #expect(LioQuoteLion.pose(for: "Two great restaurants.") == .eat)
        #expect(LioQuoteLion.pose(for: "WALK along the moat.") == .walk)
    }

    @Test func theMostCuesWinAndATieGoesToTheEarlierPose() {
        // eat 1 (lunch), walk 2 (walk, metro)
        #expect(LioQuoteLion.pose(for: "After lunch, walk to the metro.") == .walk)
        // eat 1 (dinner), night 1 (hotel): tie, eat comes first
        #expect(LioQuoteLion.pose(for: "Dinner near the hotel.") == .eat)
        // walk 1 (taxi), night 1 (night): tie, walk comes first
        #expect(LioQuoteLion.pose(for: "A taxi at night.") == .walk)
    }

    @Test func everyPoseHasABundledStickerAndAName() {
        for pose in LioChatHomePose.allCases {
            #expect(LioRedesignAssets.asset(id: pose.assetID)?.kind == .sticker)
            #expect(!pose.cardName.en.isEmpty && !pose.cardName.zh.isEmpty)
        }
        #expect(Set(LioQuoteLion.cues.map(\.pose)) == [.eat, .walk, .photo, .night])
    }
}
