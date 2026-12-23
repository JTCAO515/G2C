import Foundation
import Testing
@testable import CJLioUser

/// Menu ordering (点餐模式): explain dishes, flag them against the user's dietary memory, build a waiter card.
struct LioMenuMemoryTests {
    private func note(_ text: String, slot: String = "diet.spicy") -> LioMenuDietNote {
        LioMenuDietNote(slot: slot, text: text)
    }

    @Test func spicyMemoryPreselectsNoSpicyIncludingCannotForms() {
        for text in ["不吃辣", "不能吃辣", "不可以吃辣", "吃不了辣", "怕辣", "只能吃微辣", "No spicy food",
                     "I can't eat spicy food", "Mild only, please", "不能吃辣，但爱吃麻"] {
            #expect(LioMenuMemory.noSpicySource([note(text)]) == text, "\(text)")
        }
    }

    @Test func spicyLoversAreNotMarked() {
        for text in ["能吃辣", "不怕辣", "爱吃辣", "I love spicy food", "Spicy is fine"] {
            #expect(LioMenuMemory.noSpicySource([note(text)]) == nil, "\(text)")
        }
    }

    /// Health memory is sensitive and taste memory is not a restriction: neither is ever read.
    @Test func onlyTheSpicySlotIsRead() {
        for slot in ["diet.taste", "health.condition", "food.spice", "dietary", "trip.hotel"] {
            #expect(LioMenuMemory.noSpicySource([note("不吃辣", slot: slot)]) == nil, "\(slot)")
        }
        #expect(LioMenuMemory.noSpicySource([note("对花生过敏", slot: "health.condition"), note("爱吃辣")]) == nil)
    }
}

struct LioDietaryNeedTests {
    @Test func everyNeedHasBothLanguagesAndAStaffSentence() {
        #expect(Set(LioDietaryNeed.preferences + LioDietaryNeed.allergies) == Set(LioDietaryNeed.allCases))
        for need in LioDietaryNeed.allCases {
            #expect(!need.text(.english).isEmpty && !need.text(.chinese).isEmpty)
            #expect(need.staffSentenceZH.hasSuffix("。"))
            #expect(!need.staffSentenceEN.isEmpty)
        }
        #expect(LioDietaryNeed.peanut.staffSentenceZH == "我们这桌有人对花生过敏。请不要放，包括调料、酱汁和高汤，也请不要共用锅和油。不确定请告诉我们。")
        #expect(LioDietaryNeed.peanut.staffSentenceEN == "Someone at our table is allergic to Peanuts. Please leave it out, including in seasonings, sauces and stock, and please don't cook our food in a shared wok or shared oil. If you're not sure, please tell us.")
        #expect(LioDietaryNeed.peanut.text(.english) == "Peanut allergy")
        #expect(LioDietaryNeed.noSpicy.staffSentenceZH == "请不要放辣椒。")
    }

    /// Travellers often don't know soy sauce has wheat in it; the show-staff cards print these examples.
    @Test func hiddenSourcesAreSpelledOutWhereTravellersMissThem() {
        #expect(LioDietaryNeed.gluten.examples(.chinese) == "小麦（面粉、面条、酱油等）")
        #expect(LioDietaryNeed.gluten.examples(.english) == "Wheat (flour, noodles, soy sauce…)")
        #expect(LioDietaryNeed.treeNut.examples(.chinese) == "坚果（核桃、杏仁、腰果等）")
        #expect(LioDietaryNeed.treeNut.examples(.english) == "Tree nuts (walnuts, almonds, cashews…)")
        let others = LioDietaryNeed.allCases.filter { ![.gluten, .treeNut].contains($0) }
        #expect(others.allSatisfy { $0.examples(.chinese) == nil && $0.examples(.english) == nil })
    }
}

struct LioMenuFlagTests {
    private func dish(_ contains: [LioMenuIngredient: LioMenuCertainty] = [:], spice: LioMenuSpice? = .notSpicy,
                      legible: Bool = true) -> LioMenuDish {
        LioMenuDish(id: "d", nameZH: legible ? "宫保鸡丁" : nil, nameEN: "Kung Pao Chicken",
                    summaryEN: "", summaryZH: "", ingredientsEN: "", ingredientsZH: "", methodEN: "", methodZH: "",
                    portionEN: "", portionZH: "", spice: spice, contains: contains, priceText: nil)
    }

    @Test func allergiesAreAlwaysMayContainAndAskStaff() {
        let flags = LioMenuFlag.flags(for: dish([.peanut: .likely]), restrictions: [.peanut])
        #expect(flags == [.mayContain(.peanut)])
        #expect(LioMenuFlag.mayContain(.peanut).text(.chinese) == "可能含有花生，请向服务员确认")
        let possible = LioMenuFlag.flags(for: dish([.peanut: .possible]), restrictions: [.peanut])
        #expect(possible == [.mayContain(.peanut)])
    }

    @Test func preferencesAreUnsuitableWhenLikelyAndMayContainWhenPossible() {
        #expect(LioMenuFlag.flags(for: dish([.pork: .likely]), restrictions: [.halal]) == [.unsuitable(.halal)])
        #expect(LioMenuFlag.flags(for: dish([.pork: .possible]), restrictions: [.halal]) == [.check(.halal)])
        #expect(LioMenuFlag.flags(for: dish([.poultry: .likely]), restrictions: [.vegetarian]) == [.unsuitable(.vegetarian)])
        #expect(LioMenuFlag.flags(for: dish([.animalBroth: .possible]), restrictions: [.vegetarian]) == [.check(.vegetarian)])
        // Halal slaughter cannot be read from a menu: other meat is a question for staff, not a verdict.
        #expect(LioMenuFlag.flags(for: dish([.beef: .likely]), restrictions: [.halal]) == [.check(.halal)])
    }

    @Test func spiceLevels() {
        #expect(LioMenuFlag.flags(for: dish(spice: .hot), restrictions: [.noSpicy]) == [.unsuitable(.noSpicy)])
        #expect(LioMenuFlag.flags(for: dish(spice: .medium), restrictions: [.noSpicy]) == [.unsuitable(.noSpicy)])
        #expect(LioMenuFlag.flags(for: dish(spice: .mild), restrictions: [.noSpicy]) == [.check(.noSpicy)])
        #expect(LioMenuFlag.flags(for: dish(spice: nil), restrictions: [.noSpicy]) == [.check(.noSpicy)])
        #expect(LioMenuFlag.flags(for: dish(spice: .notSpicy), restrictions: [.noSpicy]).isEmpty)
    }

    @Test func treeNutAllergyAlsoAsksAboutPeanuts() {
        #expect(LioMenuFlag.flags(for: dish([.peanut: .likely]), restrictions: [.treeNut]) == [.mayContain(.treeNut)])
        #expect(LioMenuFlag.flags(for: dish([.treeNut: .possible]), restrictions: [.treeNut]) == [.mayContain(.treeNut)])
    }

    @Test func blankNamesAreUnreadable() {
        let blank = LioMenuDish(id: "b", nameZH: "  ", nameEN: "", summaryEN: "", summaryZH: "", ingredientsEN: "",
                                ingredientsZH: "", methodEN: "", methodZH: "", portionEN: "", portionZH: "",
                                spice: .hot, contains: [.peanut: .likely], priceText: nil)
        #expect(!blank.isLegible)
        #expect(LioMenuFlag.flags(for: blank, restrictions: [.peanut, .noSpicy]) == [.unreadable])
    }

    @Test func unreadableDishesAskStaffAndAreNeverJudged() {
        let flags = LioMenuFlag.flags(for: dish([.peanut: .likely], legible: false), restrictions: [.peanut])
        #expect(flags == [.unreadable])
        #expect(LioMenuFlag.unreadable.text(.chinese) == "看不清，请问服务员")
    }

    @Test func noRestrictionsMeansNoFlagsAndNothingIsCalledSafe() {
        #expect(LioMenuFlag.flags(for: dish([.peanut: .likely]), restrictions: []).isEmpty)
        let all = LioDietaryNeed.allCases.map { LioMenuFlag.check($0).text(.english) }
            + LioDietaryNeed.allCases.map { LioMenuFlag.unsuitable($0).text(.english) }
        #expect(all.allSatisfy { !$0.localizedCaseInsensitiveContains("safe") })
    }

    @Test func flagsFollowRestrictionOrderAndDoNotRepeat() {
        let flags = LioMenuFlag.flags(for: dish([.peanut: .likely, .pork: .likely], spice: .hot),
                                      restrictions: [.noSpicy, .peanut, .halal, .vegetarian])
        #expect(flags == [.unsuitable(.noSpicy), .mayContain(.peanut), .unsuitable(.halal), .unsuitable(.vegetarian)])
    }
}

struct LioMenuOrderCardTests {
    @Test func waiterCardListsChineseNamesQuantitiesAndNotes() throws {
        var order = LioMenuOrder()
        let reading = LioMenuReading.sample
        let kungPao = try #require(reading.dishes.first { $0.nameZH == "宫保鸡丁" })
        let rice = try #require(reading.dishes.first { $0.nameZH == "蛋炒饭" })
        order.add(kungPao)
        order.add(rice)
        order.add(rice)
        order.toggle(.need(.noSpicy))
        order.toggle(.need(.noCoriander))
        let card = order.card(in: reading)
        #expect(card.lines == ["宫保鸡丁 × 1", "蛋炒饭 × 2"])
        #expect(card.notes == ["请不要放辣椒。", "请不要放香菜。"])
        #expect(card.greeting == "您好，我想点这些菜：")
        #expect(order.count == 3)
    }

    /// The waiter card is drawn by the shared show card (#1611): dishes largest, needs and thanks under them,
    /// English for the traveller.
    @Test func waiterCardBecomesTheSharedShowCard() throws {
        var order = LioMenuOrder()
        let reading = LioMenuReading.sample
        order.add(try #require(reading.dishes.first { $0.nameZH == "宫保鸡丁" }))
        let rice = try #require(reading.dishes.first { $0.nameZH == "蛋炒饭" })
        order.add(rice)
        order.add(rice)
        order.toggle(.need(.peanut))
        let content = order.card(in: reading).showCard
        #expect(content.leadZH == "您好，我想点这些菜：")
        #expect(content.mainZH == "宫保鸡丁 × 1\n蛋炒饭 × 2")
        #expect(content.detailsZH == ["我们这桌有人对花生过敏。请不要放，包括调料、酱汁和高汤，也请不要共用锅和油。不确定请告诉我们。", "谢谢！"])
        #expect(content.english == ["Hello, I'd like to order:", "Kung Pao Chicken × 1", "Egg Fried Rice × 2",
                                    "Someone at our table is allergic to Peanuts. Please leave it out, including in seasonings, sauces and stock, and please don't cook our food in a shared wok or shared oil. If you're not sure, please tell us."])
        #expect(content.noteZH == nil && content.noteEN == nil)
    }

    @Test func showCardNeverRepeatsTheGreetingAndFallsBackToChineseNames() throws {
        let empty = LioMenuOrder().card(in: .sample).showCard
        #expect(empty.leadZH == nil && empty.mainZH == "您好，我想点这些菜：")
        let unnamed = LioMenuDish(id: "x", nameZH: "夫妻肺片", nameEN: "", summaryEN: "", summaryZH: "",
                                  ingredientsEN: "", ingredientsZH: "", methodEN: "", methodZH: "", portionEN: "",
                                  portionZH: "", spice: nil, contains: [:], priceText: nil)
        var order = LioMenuOrder()
        order.add(unnamed)
        let card = order.card(in: LioMenuReading(dishes: [unnamed, unnamed]))
        #expect(card.lines == ["夫妻肺片 × 1"] && card.englishLines == ["夫妻肺片 × 1"])
    }

    @Test func quantitiesAreBoundedAndRemovable() throws {
        var order = LioMenuOrder()
        let dish = try #require(LioMenuReading.sample.dishes.first { $0.nameZH != nil })
        for _ in 0..<30 { order.add(dish) }
        #expect(order.quantity(of: dish) == LioMenuOrder.maximumQuantity)
        for _ in 0..<40 { order.remove(dish) }
        #expect(order.quantity(of: dish) == 0)
        #expect(order.isEmpty)
    }

    @Test func unreadableDishesCannotBeOrderedByName() throws {
        var order = LioMenuOrder()
        let unreadable = try #require(LioMenuReading.sample.dishes.first { $0.nameZH == nil })
        order.add(unreadable)
        #expect(order.isEmpty)
    }

    @Test func duplicateDishIDsDoNotBreakTheCard() {
        let twin = LioMenuReading.sample.dishes[0]
        var order = LioMenuOrder()
        order.add(twin)
        let card = order.card(in: LioMenuReading(dishes: [twin, twin]))
        #expect(card.lines == ["宫保鸡丁 × 1"])
    }

    @Test func suggestedNotesFollowNeeds() {
        #expect(LioMenuNote.suggested(for: [.noSpicy, .peanut]) == [.need(.noSpicy), .need(.peanut)])
        #expect(LioMenuNote.need(.peanut).chinese == "我们这桌有人对花生过敏。请不要放，包括调料、酱汁和高汤，也请不要共用锅和油。不确定请告诉我们。")
        #expect(Set(LioMenuNote.common.map(\.id)).count == LioMenuNote.common.count)
    }
}

struct LioMenuServiceBuildTests {
    @Test func hiddenUnlessTheBuildTurnsItOn() {
        #expect(LioMenuService.fromBuild(arguments: [], info: [:]) == nil)
        #expect(LioMenuService.fromBuild(arguments: [], info: ["G2CMenuOrderEnabled": "NO"]) == nil)
        #expect(LioMenuService.fromBuild(arguments: [], info: ["G2CMenuOrderEnabled": "$(G2C_MENU_ORDER_ENABLED)"]) == nil)
    }

    @Test func debugPreviewReturnsSampleMenuMarkedAsSample() async throws {
        let service = try #require(LioMenuService.fromBuild(arguments: ["--lio-menu-preview"], info: nil))
        let reading = try await service.read(Data([0xff, 0xd8, 0xff, 0x00]))
        #expect(reading.isSample)
        #expect(reading.dishes.contains { $0.nameZH == nil })
    }
}

struct LioMenuSubtotalTests {
    private func dish(id: String, nameZH: String? = "菜品", priceText: String?) -> LioMenuDish {
        LioMenuDish(id: id, nameZH: nameZH, nameEN: id, summaryEN: "", summaryZH: "",
                    ingredientsEN: "", ingredientsZH: "", methodEN: "", methodZH: "",
                    portionEN: "", portionZH: "", spice: .notSpicy, contains: [:], priceText: priceText)
    }

    @Test func emptyOrderHasNoKnownTotalAndNoUnpricedItems() {
        let subtotal = LioMenuOrder().subtotal(in: .sample)
        #expect(subtotal.knownTotal == nil)
        #expect(subtotal.unknownPriceCount == 0)
        #expect(!subtotal.hasUnpricedItems)
        #expect(subtotal.formattedSummary(.english) == "No items selected")
        #expect(subtotal.formattedSummary(.chinese) == "未选择菜品")
    }

    @Test func knownPricesMultiplyByQuantityAndFormatDeterministically() {
        let d1 = dish(id: "d1", nameZH: "宫保鸡丁", priceText: "¥38")
        let d2 = dish(id: "d2", nameZH: "米饭", priceText: "2.5元")
        let reading = LioMenuReading(dishes: [d1, d2])
        var order = LioMenuOrder()
        order.add(d1)
        order.add(d2)
        order.add(d2)
        let subtotal = order.subtotal(in: reading)
        #expect(subtotal.knownTotal == Decimal(43))
        #expect(subtotal.unknownPriceCount == 0)
        #expect(!subtotal.hasUnpricedItems)
        #expect(subtotal.formattedSummary(.english) == "¥43")
        #expect(subtotal.formattedSummary(.chinese) == "¥43")

        var singleFractional = LioMenuOrder()
        singleFractional.add(d2)
        #expect(singleFractional.subtotal(in: reading).formattedSummary(.english) == "¥2.50")
    }

    @Test func unknownPricesAreNeverCountedAsZero() {
        let known = dish(id: "k", nameZH: "蛋炒饭", priceText: "¥15")
        let market = dish(id: "m", nameZH: "清蒸石斑", priceText: "时价")
        let uncertain = dish(id: "u", nameZH: "拍黄瓜", priceText: "¥4?")
        let reading = LioMenuReading(dishes: [known, market, uncertain])

        var mixed = LioMenuOrder()
        mixed.add(known)
        mixed.add(market)
        mixed.add(uncertain)
        let mixedSubtotal = mixed.subtotal(in: reading)
        #expect(mixedSubtotal.knownTotal == Decimal(15))
        #expect(mixedSubtotal.unknownPriceCount == 2)
        #expect(mixedSubtotal.hasUnpricedItems)
        #expect(mixedSubtotal.formattedSummary(.chinese) == "已知小计 ¥15 + 2 项待确认价格")
        #expect(mixedSubtotal.formattedSummary(.english) == "¥15 known + 2 items to confirm price")

        var onlyUnknown = LioMenuOrder()
        onlyUnknown.add(market)
        let unknownSubtotal = onlyUnknown.subtotal(in: reading)
        #expect(unknownSubtotal.knownTotal == nil)
        #expect(unknownSubtotal.unknownPriceCount == 1)
        #expect(unknownSubtotal.hasUnpricedItems)
        #expect(unknownSubtotal.formattedSummary(.chinese) == "1 项待确认价格")
        #expect(unknownSubtotal.formattedSummary(.english) == "1 item to confirm price")
        #expect(!unknownSubtotal.formattedSummary(.english).contains("¥0"))
    }

    @Test func priceParserRejectsAmbiguousRangeWeightAndNonCNYPrices() {
        #expect(LioMenuSubtotal.parseCNYPrice("¥38") == Decimal(38))
        #expect(LioMenuSubtotal.parseCNYPrice("￥12.50") == Decimal(string: "12.50"))
        #expect(LioMenuSubtotal.parseCNYPrice("CNY 28") == Decimal(28))
        #expect(LioMenuSubtotal.parseCNYPrice("rmb 18.5") == Decimal(string: "18.5"))
        #expect(LioMenuSubtotal.parseCNYPrice("38元") == Decimal(38))
        #expect(LioMenuSubtotal.parseCNYPrice("¥0") == nil)
        #expect(LioMenuSubtotal.parseCNYPrice("¥4?") == nil)
        #expect(LioMenuSubtotal.parseCNYPrice("¥38-58") == nil)
        #expect(LioMenuSubtotal.parseCNYPrice("¥38/斤") == nil)
        #expect(LioMenuSubtotal.parseCNYPrice("时价") == nil)
        #expect(LioMenuSubtotal.parseCNYPrice("$10") == nil)
        #expect(LioMenuSubtotal.parseCNYPrice("-12") == nil)
        #expect(LioMenuSubtotal.parseCNYPrice(nil) == nil)
        #expect(LioMenuSubtotal.parseCNYPrice("  ") == nil)
    }

    @Test func missingDishInReadingCountsAsUnpricedInsteadOfZero() {
        let oldDish = dish(id: "missing", nameZH: "红烧肉", priceText: "¥58")
        var order = LioMenuOrder()
        order.add(oldDish)
        order.add(oldDish)
        let subtotal = order.subtotal(in: LioMenuReading(dishes: []))
        #expect(subtotal.knownTotal == nil)
        #expect(subtotal.unknownPriceCount == 2)
        #expect(subtotal.hasUnpricedItems)
    }

    @Test func priceParserRejectsAdditionalEdgeCasesAndOverlongInput() {
        #expect(LioMenuSubtotal.parseCNYPrice("¥0.00") == nil)
        #expect(LioMenuSubtotal.parseCNYPrice("-¥12") == nil)
        #expect(LioMenuSubtotal.parseCNYPrice("HK$10") == nil)
        #expect(LioMenuSubtotal.parseCNYPrice("€10") == nil)
        #expect(LioMenuSubtotal.parseCNYPrice("¥38~58") == nil)
        #expect(LioMenuSubtotal.parseCNYPrice("¥38/两") == nil)
        #expect(LioMenuSubtotal.parseCNYPrice("¥12.345") == nil)
        #expect(LioMenuSubtotal.parseCNYPrice(String(repeating: "9", count: LioMenuSubtotal.maxPriceTextLength + 1)) == nil)
    }

    @Test func decimalSubtotalAvoidsBinaryFloatingPointErrorForPointOnePlusPointTwo() {
        let d1 = dish(id: "d1", nameZH: "小菜一", priceText: "¥0.10")
        let d2 = dish(id: "d2", nameZH: "小菜二", priceText: "¥0.20")
        let reading = LioMenuReading(dishes: [d1, d2])
        var order = LioMenuOrder()
        order.add(d1)
        order.add(d2)
        let subtotal = order.subtotal(in: reading)
        #expect(subtotal.knownTotal == Decimal(string: "0.30"))
        #expect(subtotal.unknownPriceCount == 0)
        #expect(subtotal.formattedSummary(.english) == "¥0.30")
        #expect(subtotal.formattedSummary(.chinese) == "¥0.30")
    }
}

struct LioMenuPhotoLoadGateTests {
    @Test func newerSelectionRejectsSlowerPreviousResult() {
        var gate = LioMenuPhotoLoadGate()
        let slow = gate.begin()
        let fast = gate.begin()
        #expect(!gate.accepts(slow, isCancelled: false))
        #expect(gate.accepts(fast, isCancelled: false))
        gate.finish(fast)
        #expect(gate.current == nil)
        #expect(!gate.accepts(slow, isCancelled: false))
    }

    @Test func cancelledOrDisappearedLoadIsIgnored() {
        var gate = LioMenuPhotoLoadGate()
        let token = gate.begin()
        #expect(!gate.accepts(token, isCancelled: true))
        gate.cancel()
        #expect(!gate.accepts(token, isCancelled: false))
        #expect(gate.current == nil)
    }

    @Test func finishingSupersededTokenDoesNotClearActiveRequest() {
        var gate = LioMenuPhotoLoadGate()
        let old = gate.begin()
        let active = gate.begin()
        gate.finish(old)
        #expect(gate.current == active)
        #expect(gate.accepts(active, isCancelled: false))
    }
}
