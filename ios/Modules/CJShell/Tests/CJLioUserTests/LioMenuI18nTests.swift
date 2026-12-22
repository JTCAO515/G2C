import Foundation
import Testing
@testable import CJLioUser

struct LioMenuI18nTests {
    private let newLanguages: [LioLanguage] = [.french, .japanese, .russian, .spanish, .korean]

    private func localizedDish(
        localizations: [LioLanguage: LioMenuDishLocalization] = [:]
    ) -> LioMenuDish {
        LioMenuDish(
            id: "d1",
            nameZH: "宫保鸡丁",
            nameEN: "Kung Pao Chicken",
            summaryEN: "Diced chicken stir-fried with peanuts.",
            summaryZH: "鸡丁与花生同炒。",
            ingredientsEN: "Chicken, peanuts",
            ingredientsZH: "鸡肉、花生",
            methodEN: "Stir-fried",
            methodZH: "爆炒",
            portionEN: "About 2 people",
            portionZH: "约 2 人份",
            spice: .medium,
            contains: [.poultry: .likely, .peanut: .likely],
            priceText: "¥38",
            localizations: localizations
        )
    }

    @Test func dishExplanationsSupportSevenLanguagesAndFallBackToEnglishNeverChinese() {
        let fr = LioMenuDishLocalization(
            name: "Poulet Kung Pao",
            summary: "Dés de poulet sautés aux cacahuètes.",
            ingredients: "Poulet, cacahuètes",
            method: "Sauté au wok",
            portion: "Environ 2 personnes"
        )
        let partialJA = LioMenuDishLocalization(
            name: "宮保鶏丁",
            summary: "   ",
            ingredients: "",
            method: nil,
            portion: "約2人前"
        )
        let dish = localizedDish(localizations: [.french: fr, .japanese: partialJA])

        #expect(dish.localizedName(.chinese) == "宫保鸡丁")
        #expect(dish.localizedSummary(.chinese) == "鸡丁与花生同炒。")
        #expect(dish.localizedName(.english) == "Kung Pao Chicken")
        #expect(dish.localizedSummary(.english) == "Diced chicken stir-fried with peanuts.")

        #expect(dish.localizedName(.french) == "Poulet Kung Pao")
        #expect(dish.localizedSummary(.french) == "Dés de poulet sautés aux cacahuètes.")
        #expect(dish.localizedIngredients(.french) == "Poulet, cacahuètes")
        #expect(dish.localizedMethod(.french) == "Sauté au wok")
        #expect(dish.localizedPortion(.french) == "Environ 2 personnes")

        // Blank/nil Japanese fields fall back strictly to English, never Chinese.
        #expect(dish.localizedName(.japanese) == "宮保鶏丁")
        #expect(dish.localizedSummary(.japanese) == dish.summaryEN)
        #expect(dish.localizedIngredients(.japanese) == dish.ingredientsEN)
        #expect(dish.localizedMethod(.japanese) == dish.methodEN)
        #expect(dish.localizedPortion(.japanese) == "約2人前")

        // Missing languages fall back strictly to English, never Chinese.
        for missing in [LioLanguage.russian, .spanish, .korean] {
            #expect(dish.localizedName(missing) == dish.nameEN)
            #expect(dish.localizedSummary(missing) == dish.summaryEN)
            #expect(dish.localizedIngredients(missing) == dish.ingredientsEN)
            #expect(dish.localizedMethod(missing) == dish.methodEN)
            #expect(dish.localizedPortion(missing) == dish.portionEN)
            #expect(dish.localizedSummary(missing) != dish.summaryZH)
        }
    }

    @Test func avoidsSpiceCoversAllSevenLanguagesWithoutFalsePositives() {
        let shouldAvoid: [(String, [String])] = [
            ("zh", ["不吃辣", "不能吃辣", "怕辣", "微辣", "不要辣"]),
            ("en", ["No spicy food", "I can’t eat spicy", "Avoid spicy", "no chilli", "mild only"]),
            ("fr", ["pas épicé", "pas epice", "sans piment", "Je ne supporte pas le piment", "n’aime pas épicé", "peu épicé"]),
            ("ja", ["辛くない料理がいい", "辛いのが苦手", "辛いものはダメ", "辛さ控えめ", "唐辛子抜き", "甘口のみ", "辛いの食べられない"]),
            ("ru", ["не острый", "без острого", "не ем острое", "без чили", "слабоострое", "не переношу острое"]),
            ("es", ["sin picante", "no puedo comer picante", "sin chile", "sin ají", "poco picante", "no me gusta el picante"]),
            ("ko", ["안 매운 음식", "덜 맵게", "맵지 않게", "매운 거 못 먹어요", "매운 음식 안 먹어", "고추 빼 주세요", "순한 맛"]),
        ]
        for (tag, samples) in shouldAvoid {
            for sample in samples {
                #expect(LioMenuMemory.avoidsSpice(sample), "\(tag) should avoid: \(sample)")
            }
        }

        // NFD-decomposed French & Korean strings must still match after canonical precomposition.
        #expect(LioMenuMemory.avoidsSpice("sans piment, pas e\u{0301}pice\u{0301}"))
        #expect(LioMenuMemory.avoidsSpice("안 매운 음식".decomposedStringWithCanonicalMapping))

        let shouldNotAvoid: [(String, [String])] = [
            ("zh", ["能吃辣", "不怕辣", "爱吃辣"]),
            ("en", ["I love spicy food", "Spicy is fine"]),
            ("fr", ["J’adore le piment", "J’aime les plats épicés", "pas peur du piment"]),
            ("ja", ["辛いのが好き", "辛いのは平気", "唐辛子が大好き", "辛くないと物足りない", "辛いのは苦手じゃない", "甘口は苦手"]),
            ("ru", ["Люблю острое", "Острая еда нравится", "не боюсь острого"]),
            ("es", ["Me encanta el picante", "Me gusta el picante", "textura suave", "no le tengo miedo al picante"]),
            ("ko", ["매운 거 좋아해요", "매운 음식 잘 먹어요", "매워도 괜찮아요", "안 매운 건 싫어", "고기를 안 먹는 사람", "매운탕 좋아요"]),
        ]
        for (tag, samples) in shouldNotAvoid {
            for sample in samples {
                #expect(!LioMenuMemory.avoidsSpice(sample), "\(tag) should NOT avoid: \(sample)")
            }
        }
    }

    @Test func menuCopyFlagsSpiceNotesAndFailuresCoverAllSevenLanguages() {
        let failures: [LioMenuFailure] = [
            .signInRequired, .notEnabled, .alreadyUsed, .quota, .unavailable, .timedOut, .offline, .unreadablePhoto,
        ]
        let unsafeWords = ["safe", "sûr", "安全", "безопасно", "seguro", "안전"]

        for language in LioLanguage.allCases {
            for spice in LioMenuSpice.allCases {
                let text = spice.text(language)
                #expect(!text.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty, "spice \(spice) \(language.bcp47)")
                if language != .english && language != .chinese {
                    #expect(text != spice.text(.english), "spice \(spice) untranslated for \(language.bcp47)")
                }
            }

            for need in LioDietaryNeed.allCases {
                #expect(!LioMenuCopy.dietaryNeed(need, language).isEmpty)
                #expect(!LioMenuCopy.allergen(need, language).isEmpty)
                #expect(!LioMenuCopy.staffSentence(for: need, language: language).isEmpty)
                let unsuitable = LioMenuFlag.unsuitable(need).text(language)
                let check = LioMenuFlag.check(need).text(language)
                let mayContain = LioMenuFlag.mayContain(need).text(language)
                for text in [unsuitable, check, mayContain] {
                    #expect(!text.isEmpty)
                    for word in unsafeWords {
                        #expect(!text.localizedCaseInsensitiveContains(word), "Unsafe word '\(word)' in \(language.bcp47): \(text)")
                    }
                }
            }
            #expect(!LioMenuFlag.unreadable.text(language).isEmpty)

            for note in LioMenuNote.common {
                #expect(!note.text(language).isEmpty)
                #expect(!note.chinese.isEmpty)
                if language != .english && language != .chinese {
                    #expect(note.text(language) != note.english, "note \(note.id) untranslated for \(language.bcp47)")
                }
            }

            for failure in failures {
                #expect(!LioMenuCopy.failureMessage(failure, language: language).isEmpty)
            }

            let uiStrings = [
                LioMenuCopy.navigationTitle(language),
                LioMenuCopy.newMenu(language),
                LioMenuCopy.showStaffOrder(1, language: language),
                LioMenuCopy.showStaffOrder(3, language: language),
                LioMenuCopy.readingMenu(language),
                LioMenuCopy.photographMenu(language),
                LioMenuCopy.choosePhoto(language),
                LioMenuCopy.cameraUnavailable(language),
                LioMenuCopy.cameraPermissionDenied(language),
                LioMenuCopy.introTitle(language),
                LioMenuCopy.introSubtitle(language),
                LioMenuCopy.whatDoYouAvoid(language),
                LioMenuCopy.dietGroup(language),
                LioMenuCopy.allergiesGroup(language),
                LioMenuCopy.spicyMemoryNote("test", language: language),
                LioMenuCopy.privacyNotice(language),
                LioMenuCopy.keptTicksNotice(language),
                LioMenuCopy.sampleNotice(language),
                LioMenuCopy.truncatedNotice(language),
                LioMenuCopy.dishCountSummary(1, language: language),
                LioMenuCopy.dishCountSummary(5, language: language),
                LioMenuCopy.resultsFooter(language),
                LioMenuCopy.unreadableDish(language),
                LioMenuCopy.mainIngredients(language),
                LioMenuCopy.method(language),
                LioMenuCopy.portion(language),
                LioMenuCopy.colonSeparator(language),
                LioMenuCopy.spiceUnclear(language),
                LioMenuCopy.removeOne(language),
                LioMenuCopy.addOne(language),
                LioMenuCopy.showStaff(language),
                LioMenuCopy.addNoteForStaff(language),
                LioMenuCopy.cardTravellerGreeting(language),
            ]
            for value in uiStrings {
                #expect(!value.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty, "empty menu copy for \(language.bcp47)")
            }
        }
    }

    @Test func subtotalPluralRulesWorkAcrossSevenLanguages() {
        #expect(LioMenuSubtotal(knownTotal: nil, unknownPriceCount: 1).formattedSummary(.russian) == "1 позиция — цену уточнить")
        #expect(LioMenuSubtotal(knownTotal: nil, unknownPriceCount: 2).formattedSummary(.russian) == "2 позиции — цену уточнить")
        #expect(LioMenuSubtotal(knownTotal: nil, unknownPriceCount: 5).formattedSummary(.russian) == "5 позиций — цену уточнить")
        #expect(LioMenuSubtotal(knownTotal: nil, unknownPriceCount: 11).formattedSummary(.russian) == "11 позиций — цену уточнить")
        #expect(LioMenuSubtotal(knownTotal: nil, unknownPriceCount: 21).formattedSummary(.russian) == "21 позиция — цену уточнить")

        #expect(LioMenuSubtotal(knownTotal: nil, unknownPriceCount: 1).formattedSummary(.french) == "1 plat au prix à confirmer")
        #expect(LioMenuSubtotal(knownTotal: nil, unknownPriceCount: 2).formattedSummary(.french) == "2 plats au prix à confirmer")

        #expect(LioMenuSubtotal(knownTotal: nil, unknownPriceCount: 1).formattedSummary(.spanish) == "1 plato con precio por confirmar")
        #expect(LioMenuSubtotal(knownTotal: nil, unknownPriceCount: 2).formattedSummary(.spanish) == "2 platos con precio por confirmar")

        for language in newLanguages {
            let mixed = LioMenuSubtotal(knownTotal: Decimal(38), unknownPriceCount: 2).formattedSummary(language)
            #expect(mixed.contains("¥38") && mixed.contains("2"), "\(language.bcp47): \(mixed)")
            let empty = LioMenuSubtotal(knownTotal: nil, unknownPriceCount: 0).formattedSummary(language)
            #expect(!empty.isEmpty && empty != "No items selected" && empty != "未选择菜品")
        }
    }

    @Test func menuShowCardBrightFaceStaysPureChineseAcrossAllSevenLanguages() {
        let dish = localizedDish(localizations: [
            .french: LioMenuDishLocalization(name: "Poulet Kung Pao"),
            .japanese: LioMenuDishLocalization(name: "宮保鶏丁"),
            .russian: LioMenuDishLocalization(name: "Курица Гунбао"),
            .spanish: LioMenuDishLocalization(name: "Pollo Kung Pao"),
            .korean: LioMenuDishLocalization(name: "궁바오지딩"),
        ])
        let reading = LioMenuReading(dishes: [dish])
        var order = LioMenuOrder()
        order.add(dish)
        order.toggle(.need(.noSpicy))
        order.toggle(.lessSpicy)

        let baseline = order.card(in: reading).showCard
        for language in LioLanguage.allCases {
            let content = order.card(in: reading, language: language).showCard
            // Bright face fields are strictly locked to Simplified Chinese across all 7 languages.
            #expect(content.leadZH == "您好，我想点这些菜：")
            #expect(content.mainZH == "宫保鸡丁 × 1")
            #expect(content.detailsZH == ["请不要放辣椒。", "请少放辣。", "谢谢！"])
            #expect(content.leadZH == baseline.leadZH)
            #expect(content.mainZH == baseline.mainZH)
            #expect(content.detailsZH == baseline.detailsZH)
            #expect(content.noteZH == nil)

            // Traveller gloss follows language for the 5 new languages and preserves English for zh/en.
            if language == .english || language == .chinese {
                #expect(content.english == baseline.english)
            } else {
                #expect(content.english.count == baseline.english.count)
                #expect(content.english.first == LioMenuCopy.cardTravellerGreeting(language))
                #expect(content.english != baseline.english)
                #expect(content.english[1].contains(dish.localizedName(language)), "\(language.bcp47): \(content.english)")
                // Ensure none of the traveller-side translated lines leaked into the Chinese face.
                let chineseFace = ([content.leadZH, content.mainZH].compactMap { $0 } + content.detailsZH).joined(separator: "\n")
                for gloss in content.english {
                    #expect(!chineseFace.contains(gloss), "Foreign gloss leaked into Chinese face for \(language.bcp47): \(gloss)")
                }
            }
        }
    }
}
