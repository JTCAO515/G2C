import CJMessageHTTP
import Foundation
import Testing
@testable import CJLioUser

/// Final CI gate suite for the 8-language architecture (`zh-Hans / en / fr-FR / ja-JP / ru-RU / es / ko-KR / de-DE`, Refs #3645).
struct LioI18nGatesTests {
    // MARK: - Paths

    private static var shellRoot: URL {
        URL(fileURLWithPath: #filePath)
            .deletingLastPathComponent() // CJLioUserTests
            .deletingLastPathComponent() // Tests
            .deletingLastPathComponent() // CJShell
    }

    private static var iosRoot: URL {
        shellRoot
            .deletingLastPathComponent() // Modules
            .deletingLastPathComponent() // ios
    }

    private static var repoRoot: URL {
        iosRoot.deletingLastPathComponent()
    }

    // MARK: - Shared Patterns & Exemptions

    /// Core ZH/EN technical-term ban (aligned with `LioCopyTests`).
    private static let bannedZHENPattern = #"原|运行|投递|上下文|回执|候选|版本号|核实|对账|读取|查询|确认结果|待\s*#\d+|(?<![A-Za-z])(?:run|needs|unknown|scope|receipt|delivery|context|candidate|query|reconcil(?:e|iation)|backend|payload|idempotenc(?:y|e)|(?:version|request)\s+(?:number|id)|original\s+(?:request|action|operation)|(?:check|read|verify)\s+(?:the\s+)?result|pending\s+#\d+)(?![A-Za-z])"#

    /// Additional technical-term ban for the six non-ZH/EN languages (`fr/ja/ru/es/ko/de`).
    private static let bannedSixLangPattern = #"バックエンド|ペイロード|冪等|リコンシリエーション|リクエスト\s*ID|オリジナルリクエスト|백엔드|페이로드|멱등|요청\s*ID|재조정|бэкенд|пейлоад|идемпотент|id\s+запроса|исходный\s+запрос|requête\s+originale|id\s+de\s+requête|charge\s+utile|idempotence|réconciliation|solicitud\s+original|id\s+de\s+solicitud|carga\s+útil|idempotencia|reconciliación|(?<![A-Za-z])(?:idempotenz|anfrage-id|originalanfrage)(?![A-Za-z])"#

    private static let bareURLLiteral = try! NSRegularExpression(
        pattern: ##"^"https://[A-Za-z0-9\-._~:/?#\[\]@!$&'()*+,;=%]+"$"##
    )

    private static let todoContentFile = "LioTodoContent.v1.json"
    private static let todoContentPhrases = ["托运行李", "原号码", "原运营商", "原件", "run through", "Customs needs"]

    private static let chatReviewFile = "LioChatReviewConsent.swift"
    private static let chatReviewPhrases = [
        "只有你同意后，我们才会读取你的对话",
        "不同意的，我们不读取你的对话",
        "未同意：我们不会读取你的对话。",
        "已撤回：从下一次抽取起不再读取你的对话。",
    ]

    private static let placesI18nJAFile = "LioPlacesI18n.ja.v1.json"
    private static let placesI18nJAPhrases = ["北京原人": 1, "葦原": 1]

    private static let placeholderTokens = try! NSRegularExpression(
        pattern: #"(?<![A-Za-z])(?:TODO|FIXME|TBD|PLACEHOLDER|LOREM IPSUM)(?![A-Za-z])|待\s*#\d+|pending\s+#\d+"#,
        options: [.caseInsensitive]
    )

    private static func jsonStrings(_ value: Any) -> [String] {
        if let text = value as? String { return [text] }
        if let array = value as? [Any] { return array.flatMap(jsonStrings) }
        if let object = value as? [String: Any] { return object.values.flatMap(jsonStrings) }
        return []
    }

    private static func isBareURL(_ literal: String) -> Bool {
        bareURLLiteral.firstMatch(in: literal, range: NSRange(literal.startIndex..., in: literal)) != nil
    }

    private static func containsControlCharacters(_ text: String) -> Bool {
        text.unicodeScalars.contains { s in
            s.value < 0x20 || s.value == 0x7F || (0x80...0x9F).contains(s.value) || s.value == 0x2028 || s.value == 0x2029
        }
    }

    private static func containsHan(_ text: String) -> Bool {
        text.unicodeScalars.contains { (0x4E00...0x9FFF).contains($0.value) }
    }

    private static func containsKana(_ text: String) -> Bool {
        text.unicodeScalars.contains { (0x3040...0x30FF).contains($0.value) }
    }

    private static func containsHangul(_ text: String) -> Bool {
        text.unicodeScalars.contains { (0xAC00...0xD7AF).contains($0.value) }
    }

    private static func containsCyrillic(_ text: String) -> Bool {
        text.unicodeScalars.contains { (0x0400...0x052F).contains($0.value) }
    }

    private static func containsLatinLetter(_ text: String) -> Bool {
        text.unicodeScalars.contains { (0x41...0x5A).contains($0.value) || (0x61...0x7A).contains($0.value) }
    }

    private static func sanitizeForBanCheck(_ text: String, fileName: String) -> String {
        var result = text
        if fileName == todoContentFile {
            for phrase in todoContentPhrases {
                result = result.replacingOccurrences(of: phrase, with: " ")
            }
        }
        if fileName == chatReviewFile {
            for phrase in chatReviewPhrases {
                result = result.replacingOccurrences(of: phrase, with: " ")
            }
        }
        if fileName == placesI18nJAFile {
            for phrase in placesI18nJAPhrases.keys {
                result = result.replacingOccurrences(of: phrase, with: " ")
            }
        }
        return result
    }

    // MARK: - Gate 1: Eight-Language Banned Technical Terms

    @Test func eightLanguageBannedRegexCatchesTechnicalTermsAndExemptsOnlyProperNouns() throws {
        let zhen = try NSRegularExpression(pattern: Self.bannedZHENPattern, options: [.caseInsensitive])
        let sixLang = try NSRegularExpression(pattern: Self.bannedSixLangPattern, options: [.caseInsensitive])

        for sample in ["查看原操作", "查询结果", "backend", "payload", "idempotency", "pending #225"] {
            #expect(zhen.firstMatch(in: sample, range: NSRange(sample.startIndex..., in: sample)) != nil, "\(sample)")
        }
        for sample in [
            "バックエンド障害", "ペイロード異常", "冪等キー", "リクエスト ID",
            "백엔드 오류", "페이로드 누락", "멱등성", "요청 ID",
            "ошибка бэкенд", "пейлоад", "идемпотентность", "id запроса",
            "requête originale", "id de requête", "charge utile", "réconciliation",
            "solicitud original", "id de solicitud", "carga útil", "reconciliación",
            "Idempotenz-Fehler", "Anfrage-ID fehlt", "Originalanfrage",
        ] {
            #expect(sixLang.firstMatch(in: sample, range: NSRange(sample.startIndex..., in: sample)) != nil, "\(sample)")
        }
        for clean in [
            "故宮博物院（紫禁城）", "고궁박물원(자금성)", "Запретный город",
            "Cité interdite", "Ciudad Prohibida", "Verbotene Stadt", "Open your saved trip",
        ] {
            #expect(zhen.firstMatch(in: clean, range: NSRange(clean.startIndex..., in: clean)) == nil, "\(clean)")
            #expect(sixLang.firstMatch(in: clean, range: NSRange(clean.startIndex..., in: clean)) == nil, "\(clean)")
        }
    }

    @Test func placesMetroAndEightLanguageSwiftTablesHaveZeroBannedTerms() throws {
        let zhen = try NSRegularExpression(pattern: Self.bannedZHENPattern, options: [.caseInsensitive])
        let sixLang = try NSRegularExpression(pattern: Self.bannedSixLangPattern, options: [.caseInsensitive])

        func check(_ text: String, fileName: String) -> Bool {
            let shown = Self.sanitizeForBanCheck(text, fileName: fileName)
            let range = NSRange(shown.startIndex..., in: shown)
            return zhen.firstMatch(in: shown, range: range) != nil
                || sixLang.firstMatch(in: shown, range: range) != nil
        }

        var hits: [String] = []

        // 1) Bundled Resources/I18n/*.json (6 × 474 places)
        let i18nDir = Self.shellRoot.appendingPathComponent("Sources/CJLioUser/Resources/I18n")
        let placeFiles = try FileManager.default.contentsOfDirectory(at: i18nDir, includingPropertiesForKeys: nil)
            .filter { $0.pathExtension == "json" }
            .sorted { $0.lastPathComponent < $1.lastPathComponent }
        #expect(placeFiles.count == 6)
        for file in placeFiles {
            let obj = try JSONSerialization.jsonObject(with: Data(contentsOf: file))
            for text in Self.jsonStrings(obj) where check(text, fileName: file.lastPathComponent) {
                hits.append("\(file.lastPathComponent): \(text)")
            }
        }

        // 2) Backend metro sidecars (5 × 41 cities × 338 lines)
        let apiDir = Self.repoRoot.appendingPathComponent("backend/cj_api")
        for lang in LioPlaceI18nStore.SidecarLanguage.allCases {
            let file = apiDir.appendingPathComponent("metro_lines_i18n.\(lang.rawValue).v1.json")
            let doc = try #require(try JSONSerialization.jsonObject(with: Data(contentsOf: file)) as? [String: Any])
            let cities = try #require(doc["cities"] as? [String: [String: Any]])
            for (cityID, city) in cities {
                // Match `LioCopyTests.metroMapStrings`: Taiyuan (太原 / 太原地下鉄) is a real city name.
                let cityName = city["name"] as? String ?? ""
                let operatorName = city["operator"] as? String ?? ""
                let skipTaiyuan = lang == .ja && cityID == "taiyuan"
                if !skipTaiyuan && check(cityName, fileName: file.lastPathComponent) {
                    hits.append("\(file.lastPathComponent): city \(cityID)=\(cityName)")
                }
                if !skipTaiyuan && check(operatorName, fileName: file.lastPathComponent) {
                    hits.append("\(file.lastPathComponent): operator \(cityID)=\(operatorName)")
                }
                let lines = try #require(city["lines"] as? [String: String])
                for (lineID, lineName) in lines where check(lineName, fileName: file.lastPathComponent) {
                    hits.append("\(file.lastPathComponent): line \(cityID).\(lineID)=\(lineName)")
                }
            }
        }

        // 3) All Swift user-facing files in CJLioUser (covers all 7-language copy tables)
        let userSources = Self.shellRoot.appendingPathComponent("Sources/CJLioUser")
        let enumerator = try #require(FileManager.default.enumerator(at: userSources, includingPropertiesForKeys: nil))
        let swiftFiles = enumerator.compactMap { $0 as? URL }.filter { $0.pathExtension == "swift" }
        #expect(!swiftFiles.isEmpty)
        let literals = try NSRegularExpression(pattern: #"\"\"\"[\s\S]*?\"\"\"|\"(?:\\.|[^\"\\\n])*\""#)
        for file in swiftFiles {
            let source = try String(contentsOf: file, encoding: .utf8)
            for match in literals.matches(in: source, range: NSRange(source.startIndex..., in: source)) {
                guard let span = Range(match.range, in: source) else { continue }
                let literal = String(source[span])
                guard !Self.isBareURL(literal) else { continue }
                if check(literal, fileName: file.lastPathComponent) {
                    let line = source[..<span.lowerBound].filter { $0 == "\n" }.count + 1
                    hits.append("\(file.lastPathComponent):\(line): \(literal)")
                }
            }
        }

        #expect(hits.isEmpty, "Forbidden 7-lang technical copy:\n\(hits.joined(separator: "\n"))")
    }

    // MARK: - Gate 2: Eight-Language Copy Key Symmetry & Placeholders

    @Test func eightLanguageCopyTablesAreSymmetricNonEmptyAndPlaceholderFree() {
        let all = LioLanguage.allCases
        #expect(all.count == 8)
        #expect(all.map(\.bcp47) == ["en", "zh-Hans", "fr-FR", "ja-JP", "ru-RU", "es", "ko-KR", "de-DE"])
        #expect(all.map(\.wireCode) == ["en", "zh", "fr", "ja", "ru", "es", "ko", "de"])
        #expect(Set(all.map(\.nativeDisplayName)).count == 8)
        #expect(Set(all.map(LioMeLanguagePickerModel.shortLabel)).count == 8)
        #expect(Set(all.map(LioMeLanguagePickerModel.accessibilityValue)).count == 8)
        #expect(Set(all.map(LioSignInACopy.languageShortTag)).count == 8)

        for language in all {
            let samples: [String] = [
                LioIcpFiling.label(language),
                LioIcpFiling.line(language),
                LioMeLanguagePickerModel.title(language),
                LioMeLanguagePickerModel.shortLabel(language),
                LioMeLanguagePickerModel.accessibilityValue(language),
                LioMePagesCopy.account.value(language),
                LioMePagesCopy.general.value(language),
                LioMePagesCopy.privacy.value(language),
                LioMePagesCopy.about.value(language),
                LioMePagesCopy.signOut.value(language),
                LioMePagesCopy.deleteAccount.value(language),
                LioMePagesCopy.settings(language),
                LioMePagesCopy.notSet(language),
                LioSignInACopy.tagline(language),
                LioSignInACopy.signIn(language),
                LioSignInACopy.register(language),
                LioSignInACopy.language(language),
                LioSignInACopy.wrongCode(language, left: 1),
                LioSignInACopy.wrongCode(language, left: 2),
                LioSignInACopy.wrongCode(language, left: 5),
                LioOfflineCopy.title(language),
                LioOfflineCopy.intro(language),
                LioOfflineCopy.showCards(language),
                LioOfflineCopy.helpNumbers(language),
                LioTranslationCopy.title(language),
                LioTranslationCopy.scanTab(language),
                LioTranslationCopy.quickPhotoScan(language),
                LioTranslationCopy.quickLibraryScan(language),
                LioTranslationCopy.quickMenuScan(language),
                LioTranslationCopy.quickScanHint(language),
                LioTranslationCopy.from(language),
                LioTranslationCopy.to(language),
                LioTranslationCopy.swapLanguages(language),
                LioTranslationCopy.retry(language),
                LioMyCardsCopy.title(language),
                LioMyCardsCopy.subtitle(language),
                LioShowCardSpeechPlan.readChineseTitle(language),
                LioShowCardSpeechPlan.readEnglishTitle(language),
                LioShowCardSpeechPlan.readTravelerTitle(language),
                LioMenuCopy.navigationTitle(language),
                LioMenuCopy.newMenu(language),
                LioMenuCopy.photographMenu(language),
                LioMenuCopy.choosePhoto(language),
                LioMenuCopy.showStaffOrder(2, language: language),
                LioScanCopy.navigationTitle(language),
                LioScanCopy.takePhoto(language),
                LioScanCopy.chooseFromLibrary(language),
                LioScanCopy.showStaff(language),
                LioScanCopy.openSettings(language),
                LioShopCopy.specChecklistTitle(language),
                LioShopCopy.termsAndTimingTitle(language),
                LioShopCopy.showInquiryCard(language),
                LioShopCopy.openFaceToFace(language),
                LioTripHomeCopy.go(language),
                LioTripHomeCopy.reminderSet(language),
                LioTripLocaleCopy.days(3, language),
                LioTripHomeCopy.doneCount(2, language),
            ]
            for value in samples {
                let trimmed = value.trimmingCharacters(in: .whitespacesAndNewlines)
                #expect(!trimmed.isEmpty, "Empty copy for \(language.bcp47)")
                #expect(!Self.containsControlCharacters(value), "Control char in \(language.bcp47): \(value)")
                let range = NSRange(value.startIndex..., in: value)
                #expect(
                    Self.placeholderTokens.firstMatch(in: value, range: range) == nil,
                    "Untranslated placeholder in \(language.bcp47): \(value)"
                )
            }
        }

        // Foundation catalog symmetry across all 8 languages.
        for key in LioCopyKey.allCases {
            for language in LioLanguage.allCases {
                let table = LioLocalizer.foundationTables[language]
                let hasEntry = table?.entries[key].map { !$0.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty } ?? false
                let hasPlural = table?.pluralEntries[key].map { !$0.other.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty } ?? false
                #expect(hasEntry || hasPlural, "Missing foundation key \(key.rawValue) for \(language.bcp47)")
            }
        }
    }

    // MARK: - Gate 3: BrightFace Pure-Chinese Hard Red Line

    @Test func brightFaceIsStrictlyPureChineseAcrossAllSevenLanguages() throws {
        #expect(LioI18nPolicy.showCardFaceLanguage == .chinese)

        var chineseOnlyInput = LioShowCardInput(
            hotel: .init(nameZH: "北京王府井希尔顿酒店", addressZH: "北京市东城区王府井东街8号"),
            nights: 2,
            destinationZH: "北京南站"
        )
        chineseOnlyInput.pickUpTime = "17:30"
        chineseOnlyInput.symptoms = [.fever]
        chineseOnlyInput.symptomDays = .today
        chineseOnlyInput.conditions = [.pregnant]
        chineseOnlyInput.drugAllergies = [.penicillin]
        chineseOnlyInput.foodAllergies = [.peanut, .sesame]
        chineseOnlyInput.wallet = .alipay
        chineseOnlyInput.placeZH = "故宫博物院"
        chineseOnlyInput.nearest = .metro
        chineseOnlyInput.amount = "200"
        chineseOnlyInput.currency = .eur
        chineseOnlyInput.atmLocation = "王府井"

        for language in LioLanguage.allCases {
            for allowUnreviewed in [false, true] {
                for kind in LioShowCardKind.allCases {
                    let base = kind.content(chineseOnlyInput)
                    let localized = kind.content(
                        chineseOnlyInput,
                        language: language,
                        allowUnreviewedMedicalCopy: allowUnreviewed
                    )
                    let baseLines = [base.brightFace.greeting, base.leadZH, base.brightFace.main,
                                     base.noteZH, base.brightFaceClosing].compactMap { $0 } + base.detailsZH
                    let localizedLines = [localized.brightFace.greeting, localized.leadZH, localized.brightFace.main,
                                          localized.noteZH, localized.brightFaceClosing].compactMap { $0 } + localized.detailsZH
                    #expect(
                        localizedLines == baseLines,
                        "BrightFace mutated for \(kind) \(language.bcp47) allowUnreviewed=\(allowUnreviewed)"
                    )
                    let joined = localizedLines.joined(separator: "\n")
                    #expect(Self.containsHan(joined), "BrightFace missing Chinese for \(kind) \(language.bcp47)")
                    #expect(!Self.containsKana(joined), "Kana leaked onto BrightFace for \(kind) \(language.bcp47)")
                    #expect(!Self.containsHangul(joined), "Hangul leaked onto BrightFace for \(kind) \(language.bcp47)")
                    #expect(!Self.containsCyrillic(joined), "Cyrillic leaked onto BrightFace for \(kind) \(language.bcp47)")
                    let withoutCardAcronyms: String
                    if [.payForeignCard, .atmCard, .foreignCardATM].contains(kind) {
                        withoutCardAcronyms = joined.replacingOccurrences(
                            of: #"(?<![A-Za-z])(?:ATM|Visa|Mastercard)(?![A-Za-z])"#,
                            with: "",
                            options: .regularExpression
                        )
                    } else {
                        withoutCardAcronyms = joined
                    }
                    #expect(
                        !Self.containsLatinLetter(withoutCardAcronyms),
                        "Latin text leaked onto BrightFace for \(kind) \(language.bcp47): \(joined)"
                    )
                    for line in localized.gloss where !line.isEmpty && !base.detailsZH.contains(line) {
                        #expect(!joined.contains(line), "gloss leaked on BrightFace for \(kind) \(language.bcp47): \(line)")
                    }
                    if let noteLocalized = localized.noteLocalized, !noteLocalized.isEmpty {
                        #expect(!joined.contains(noteLocalized), "noteLocalized leaked on BrightFace for \(kind) \(language.bcp47)")
                    }
                }

                let allergyBase = try #require(LioAllergyStaffCard.content([.peanut, .sesame]))
                let allergyLoc = try #require(
                    LioAllergyStaffCard.content([.peanut, .sesame], language: language, allowUnreviewed: allowUnreviewed)
                )
                #expect(allergyLoc.brightFace.main == allergyBase.brightFace.main)
                #expect(allergyLoc.brightFace.greeting == nil)
                #expect(allergyLoc.brightFaceClosing == nil)
                #expect(allergyLoc.leadZH == nil && allergyLoc.detailsZH.isEmpty && allergyLoc.noteZH == nil)
                #expect(Self.containsHan(allergyLoc.brightFace.main))
                #expect(!Self.containsLatinLetter(allergyLoc.brightFace.main))
                #expect(!Self.containsKana(allergyLoc.brightFace.main))
                #expect(!Self.containsHangul(allergyLoc.brightFace.main))
                #expect(!Self.containsCyrillic(allergyLoc.brightFace.main))
            }
        }
    }

    // MARK: - Gate 4: 474 Places × 5 Sidecars Integrity, Byte-Sync & Bundle Decode

    @Test func placesSidecarsAreCompleteByteSyncedAndDecodedFromBundle() throws {
        let baseBundleURL = try #require(Bundle.module.url(forResource: "LioPlaces.v1", withExtension: "json"))
        let baseDiskURL = Self.shellRoot.appendingPathComponent("Sources/CJLioUser/Resources/LioPlaces.v1.json")
        let baseData = try Data(contentsOf: baseDiskURL)
        #expect(try Data(contentsOf: baseBundleURL) == baseData)

        let baseDoc = try #require(try JSONSerialization.jsonObject(with: baseData) as? [String: Any])
        #expect(baseDoc["version"] as? String == LioPlaceI18nStore.baseVersion)
        let rawPlaces = try #require(baseDoc["places"] as? [[String: Any]])
        #expect(rawPlaces.count == 696)
        for place in rawPlaces {
            #expect(place.keys.count == 19, "Frozen LioPlaces.v1.json 19-key contract changed")
        }

        let decodedPlaces = LioPlaceRepository.places(in: baseData)
        #expect(decodedPlaces.count == 696)
        let baseIDs = Set(decodedPlaces.map(\.id))
        let baseIntroRequiredIDs = Set(
            decodedPlaces
                .filter { $0.introShortEN != nil || $0.introShortZH != nil }
                .map(\.id)
        )
        #expect(baseIDs.count == 696)
        #expect(baseIntroRequiredIDs.count == 588)

        let knowledgeI18nDir = Self.repoRoot.appendingPathComponent("knowledge/places/i18n")
        let bundleI18nDir = Self.shellRoot.appendingPathComponent("Sources/CJLioUser/Resources/I18n")

        // Verify unsupported ar / zh-Hant sidecars do not exist anywhere.
        for forbidden in ["ar", "zh-Hant", "zh_Hant", "zh-TW"] {
            let name = "LioPlacesI18n.\(forbidden).v1.json"
            #expect(!FileManager.default.fileExists(atPath: knowledgeI18nDir.appendingPathComponent(name).path))
            #expect(!FileManager.default.fileExists(atPath: bundleI18nDir.appendingPathComponent(name).path))
        }

        // Byte-for-byte sync + strict sidecar completeness for all 5 languages.
        for lang in LioPlaceI18nStore.SidecarLanguage.allCases {
            let fileName = "LioPlacesI18n.\(lang.rawValue).v1.json"
            let srcData = try Data(contentsOf: knowledgeI18nDir.appendingPathComponent(fileName))
            let dstData = try Data(contentsOf: bundleI18nDir.appendingPathComponent(fileName))
            #expect(srcData == dstData, "\(fileName) drifted from knowledge/places/i18n/")

            let bundledURL = try #require(
                Bundle.module.url(
                    forResource: LioPlaceI18nStore.resourceName(for: lang),
                    withExtension: "json",
                    subdirectory: LioPlaceI18nStore.sidecarSubdirectory
                ),
                "\(fileName) missing from Bundle.module/\(LioPlaceI18nStore.sidecarSubdirectory)"
            )
            let bundledData = try Data(contentsOf: bundledURL)
            #expect(bundledData == srcData, "Bundled \(fileName) differs from source bytes")

            let sidecar = try LioPlaceI18nStore.decodeSidecar(from: bundledData, expectedLanguage: lang)
            #expect(sidecar.language == lang)
            #expect(sidecar.entries.count == 696)
            #expect(Set(sidecar.entries.keys) == baseIDs)
            for (id, entry) in sidecar.entries {
                #expect(entry.name?.isEmpty == false, "\(lang.rawValue) missing name for \(id)")
                if baseIntroRequiredIDs.contains(id) {
                    #expect(entry.introShort?.isEmpty == false, "\(lang.rawValue) missing intro_short for \(id)")
                }
            }
        }

        // Verify real multi-language bundle decoding via LioPlaceI18nStore and immutable nameZH.
        let store = LioPlaceI18nStore.bundled(subdirectory: LioPlaceI18nStore.sidecarSubdirectory)
        #expect(Set(store.sidecars.keys) == Set(LioPlaceI18nStore.SidecarLanguage.allCases))
        for place in decodedPlaces {
            #expect(place.name(languageCode: "zh", i18nStore: store) == place.nameZH)
            #expect(place.name(languageCode: "zh-Hans", i18nStore: store) == place.nameZH)
            #expect(place.name(languageCode: "zh-CN", i18nStore: store) == place.nameZH)
            #expect(place.name(languageCode: "ar", i18nStore: store) == place.nameEN)
            #expect(place.name(languageCode: "zh-Hant", i18nStore: store) == place.nameEN)
            for lang in LioPlaceI18nStore.SidecarLanguage.allCases {
                let expected = try #require(store.sidecars[lang]?.entries[place.id]?.name)
                #expect(place.name(languageCode: lang.rawValue, i18nStore: store) == expected)
            }
        }
    }

    // MARK: - Gate 5: 41 Cities × 338 Metro Lines × 5 Sidecars Completeness

    @Test func metroLineSidecarsCoverAll41CitiesAnd338LinesAcrossFiveLanguages() throws {
        let apiDir = Self.repoRoot.appendingPathComponent("backend/cj_api")
        let baseData = try Data(contentsOf: apiDir.appendingPathComponent("metro_lines.v1.json"))
        let baseDoc = try #require(try JSONSerialization.jsonObject(with: baseData) as? [String: [String: Any]])
        #expect(baseDoc.count == 41)

        var expectedLinesByCity: [String: Set<String>] = [:]
        var totalBaseLines = 0
        for (cityID, city) in baseDoc {
            let lines = try #require(city["lines"] as? [String: Any])
            expectedLinesByCity[cityID] = Set(lines.keys)
            totalBaseLines += lines.count
        }
        #expect(totalBaseLines == 338)

        // Cross-check bundled iOS metro maps match the exact 41 cities and 338 lines.
        let metroDir = Self.shellRoot.appendingPathComponent("Sources/CJLioUser/Resources/Metro")
        let metroFiles = try FileManager.default.contentsOfDirectory(at: metroDir, includingPropertiesForKeys: nil)
            .filter { $0.lastPathComponent.hasPrefix("LioMetroMap.") && $0.pathExtension == "json" }
        #expect(metroFiles.count == 41)
        var iosLineCount = 0
        for file in metroFiles {
            let doc = try #require(try JSONSerialization.jsonObject(with: Data(contentsOf: file)) as? [String: Any])
            let cityID = try #require(doc["city"] as? String)
            let lines = try #require(doc["lines"] as? [[String: Any]])
            let lineIDs = Set(lines.compactMap { $0["id"] as? String })
            #expect(lineIDs == expectedLinesByCity[cityID], "iOS metro lines mismatch for \(cityID)")
            iosLineCount += lines.count
        }
        #expect(iosLineCount == 338)

        // Verify unsupported ar / zh-Hant metro sidecars do not exist.
        for forbidden in ["ar", "zh-Hant", "zh_Hant", "zh-TW"] {
            let path = apiDir.appendingPathComponent("metro_lines_i18n.\(forbidden).v1.json").path
            #expect(!FileManager.default.fileExists(atPath: path))
        }

        // Verify all 5 sidecars cover 41/41 cities and 338/338 lines cleanly.
        let validStatuses = Set(["ai_draft", "spot_checked", "native_reviewed"])
        for lang in LioPlaceI18nStore.SidecarLanguage.allCases {
            let fileName = "metro_lines_i18n.\(lang.rawValue).v1.json"
            let data = try Data(contentsOf: apiDir.appendingPathComponent(fileName))
            #expect(data.count <= 80_000, "\(fileName) exceeds 80 KB budget")
            let doc = try #require(try JSONSerialization.jsonObject(with: data) as? [String: Any])
            #expect(doc["schema"] as? String == "g2c-metro-lines-i18n.1")
            #expect(doc["lang"] as? String == lang.rawValue)
            #expect(validStatuses.contains(doc["review_status"] as? String ?? ""))
            let cities = try #require(doc["cities"] as? [String: [String: Any]])
            #expect(Set(cities.keys) == Set(baseDoc.keys))
            var sidecarLines = 0
            for (cityID, city) in cities {
                let name = try #require(city["name"] as? String)
                let operatorName = try #require(city["operator"] as? String)
                let lines = try #require(city["lines"] as? [String: String])
                #expect(Set(lines.keys) == expectedLinesByCity[cityID], "\(fileName) lines mismatch for \(cityID)")
                for value in [name, operatorName] + Array(lines.values) {
                    let trimmed = value.trimmingCharacters(in: .whitespacesAndNewlines)
                    #expect(!trimmed.isEmpty && trimmed == value, "\(fileName) blank/untrimmed text in \(cityID)")
                    #expect(!Self.containsControlCharacters(value), "\(fileName) control char in \(cityID)")
                    if lang != .ja {
                        #expect(!Self.containsHan(value), "\(fileName) leaked Hanzi in \(cityID): \(value)")
                    }
                    if lang == .ru {
                        #expect(Self.containsCyrillic(value), "\(fileName) missing Cyrillic in \(cityID): \(value)")
                    }
                    if lang == .ko {
                        #expect(Self.containsHangul(value), "\(fileName) missing Hangul in \(cityID): \(value)")
                        #expect(!Self.containsKana(value), "\(fileName) leaked Kana in \(cityID): \(value)")
                    }
                }
                sidecarLines += lines.count
            }
            #expect(sidecarLines == 338)
        }
    }

    // MARK: - Gate 6: Unlocked 8-Language Policy & Unsupported Locale Guard

    @Test func eightLanguagesUnlockedByDefaultAndRejectArabicAndTraditionalChineseOnAppRuntime() throws {
        // iOS runtime policy unlocks all 8 supported languages by default (`B110-7`).
        let defaultPolicy = LioI18nPolicy.defaultPolicy
        #expect(defaultPolicy.sevenLanguageEnabled)
        #expect(defaultPolicy.eightLanguageEnabled)
        #expect(defaultPolicy.enabledLanguages == Set(LioLanguage.allCases))
        #expect(defaultPolicy.orderedEnabledLanguages == LioLanguage.allCases)
        #expect(LioMeLanguagePickerModel.availableLanguages() == LioLanguage.allCases)

        let gateOff = LioI18nPolicy(sevenLanguageEnabled: false, enabledLanguageList: "fr,ja,ru,es,ko,de,ar,zh-Hant")
        #expect(gateOff.enabledLanguages == [.english, .chinese])

        let forbiddenOnly = LioI18nPolicy(sevenLanguageEnabled: true, enabledLanguageList: "ar,ar-SA,zh-Hant,zh-TW,zh-HK,zh-MO,pt-BR")
        #expect(forbiddenOnly.enabledLanguages == [.english, .chinese])

        for rejected in ["ar", "ar-SA", "zh-Hant", "zh-TW", "zh-HK", "zh-MO", "pt-BR", ""] {
            #expect(LioLanguage.parseSupported(rejected) == nil, "\(rejected) must not be accepted")
            #expect(LioLanguage(normalizing: rejected) == .english, "\(rejected) must fall back to English")
            #expect(LioPlaceI18nStore.normalizeLanguage(rejected) == .en, "\(rejected) must fall back to .en")
        }

        #expect(LioLanguage.parseSupported("de") == .german)
        #expect(LioLanguage.parseSupported("de-DE") == .german)
        #expect(LioLanguage(normalizing: "de-AT") == .german)
        #expect(LioPlaceI18nStore.normalizeLanguage("de-DE") == .sidecar(.de))

        for rejectedSidecarLang in ["ar", "zh-Hant", "zh-TW", "zh", "en", "pt"] {
            let payload = Data("""
            {"schema":"g2c-places-i18n.1","base_version":"g2c-places-app.1","lang":"\(rejectedSidecarLang)","generated_on":"2026-12-22","entries":{}}
            """.utf8)
            #expect(throws: LioPlaceI18nStore.DecodeError.unsupportedLanguage) {
                try LioPlaceI18nStore.decodeSidecar(from: payload)
            }
        }

        // Info.plist must not ship G2CI18nLangEnabledList enabled beyond empty / zh,en.
        let plist = try String(contentsOf: Self.iosRoot.appendingPathComponent("App/Info.plist"), encoding: .utf8)
        #expect(!plist.contains("G2CI18nLangEnabledList"))

        // Backend single source of truth must include all 8 languages (including de) and exclude ar / zh-Hant.
        let backendLocales = try String(
            contentsOf: Self.repoRoot.appendingPathComponent("backend/cj_api/i18n_locales.py"),
            encoding: .utf8
        )
        #expect(backendLocales.contains("SUPPORTED_LOCALES = ('zh', 'en', 'fr', 'ja', 'ru', 'es', 'ko', 'de')"))
        #expect(backendLocales.contains("DEFAULT_LOCALES = ('zh', 'en')"))
        #expect(backendLocales.contains("os.environ.get(SWITCH_7LANG, 'off')"))
        #expect(!backendLocales.contains("'ar'"))
        #expect(!backendLocales.contains("'zh-Hant'"))
    }

    // MARK: - Gate 7: Permanent Zero-Binary `.text(` Anti-Regression Gate on Swept Core Files

    @Test func sweptCoreSwiftFilesHaveZeroBinaryTextFallbacks() throws {
        let sweptCoreFiles = [
            "Redesign/LioNamingCopy.swift",
            "Redesign/LioChatHomeView.swift",
            "Redesign/LioAskLioBar.swift",
            "Redesign/LioChatActionCard.swift",
            "Redesign/LioChatHomeLion.swift",
            "Redesign/LioChatTripCard.swift",
            "Redesign/LioHarnessStatusPill.swift",
            "Redesign/LioScrollToBottomPill.swift",
            "Redesign/LioStatusCopy.swift",
            "Redesign/LioThinkingCopy.swift",
            "Redesign/LioWakeCopy.swift",
            "Redesign/LioWakeCeremonyView.swift",
            "Redesign/LioToolSuggestionRow.swift",
            "Redesign/LioAnswerPlaceCards.swift",
            "Redesign/LioArrivalInviteCopy.swift",
            "Redesign/LioTripCanvasCopy.swift",
            "Redesign/LioTripHeroCopy.swift",
            "Redesign/LioTripNowCopy.swift",
            "LioToolCatalog.swift",
            "LioToolRegistry.swift",
            "LioToolsView.swift",
            "LioAnswerBlockV2Registry.swift",
            "LioAnswerBlockV2Views.swift",
            "LioHome.swift",
            "LioSignInScreen.swift",
            "LioFormalSignIn.swift",
            "LioSignInA.swift",
            "LioConsentCopy.swift",
            "LioLocationConsentCopy.swift",
            "Commerce/LioESIMStore.swift",
            "Commerce/LioESIMStoreView.swift",
            "Commerce/LioInAppSafariSheet.swift",
            "Commerce/LioAntiScamGuideView.swift",
            "Commerce/LioVisaStayCountdown.swift",
            "LioPaymentGuide.swift",
            "MyCards/LioMyCardsStore.swift",
            "MyCards/LioMyCardsView.swift",
            "Trips/LioTripPlanEPassCard.swift",
            "Trips/LioTripHomeTabs.swift",
            "Trips/LioLiveJourneyHeroCard.swift",
        ]
        let binaryCallRegex = try NSRegularExpression(pattern: #"\b(?:language|lang|appLanguage|uiLanguage|l)\.text\s*\("#)
        let userSources = Self.shellRoot.appendingPathComponent("Sources/CJLioUser")
        var leaks: [String] = []
        for rel in sweptCoreFiles {
            let fileURL = userSources.appendingPathComponent(rel)
            let source = try String(contentsOf: fileURL, encoding: .utf8)
            var debugDepth = 0
            for (idx, line) in source.components(separatedBy: .newlines).enumerated() {
                let trimmed = line.trimmingCharacters(in: .whitespaces)
                if trimmed.hasPrefix("#if DEBUG") {
                    debugDepth += 1
                    continue
                }
                if debugDepth > 0 {
                    if trimmed.hasPrefix("#if ") { debugDepth += 1 }
                    else if trimmed.hasPrefix("#endif") { debugDepth -= 1 }
                    continue
                }
                let range = NSRange(line.startIndex..., in: line)
                if binaryCallRegex.firstMatch(in: line, range: range) != nil {
                    leaks.append("\(rel):\(idx + 1): \(trimmed)")
                }
            }
        }
        #expect(leaks.isEmpty, "Binary .text(en, zh) regression in swept core files:\n\(leaks.joined(separator: "\n"))")
    }

    // MARK: - Gate 8: #A03 Grammar (RU Plurals, ES tú), eSIM Compliance & DE/RU AX5 Layout Protection

    @Test func auditA03GrammarComplianceAndLongWordProtectionsHold() throws {
        // 1. Russian CLDR plurals (1/2/5/10/21) — regression guard against "10 блюда" etc.
        let ruMenu1 = LioV4FocusCopy.capsuleTitle(
            for: try LioV4FocusFrame(deviceAlias: "ios", viewId: "v1", revision: 1, episodeId: "e1", mode: .inspect, capsuleKind: .viewedMenu(venueName: "A", dishCount: 1)),
            language: .russian
        )
        let ruMenu2 = LioV4FocusCopy.capsuleTitle(
            for: try LioV4FocusFrame(deviceAlias: "ios", viewId: "v1", revision: 2, episodeId: "e2", mode: .inspect, capsuleKind: .viewedMenu(venueName: "A", dishCount: 2)),
            language: .russian
        )
        let ruMenu10 = LioV4FocusCopy.capsuleTitle(
            for: try LioV4FocusFrame(deviceAlias: "ios", viewId: "v1", revision: 3, episodeId: "e3", mode: .inspect, capsuleKind: .viewedMenu(venueName: "A", dishCount: 10)),
            language: .russian
        )
        let ruMenu21 = LioV4FocusCopy.capsuleTitle(
            for: try LioV4FocusFrame(deviceAlias: "ios", viewId: "v1", revision: 4, episodeId: "e4", mode: .inspect, capsuleKind: .viewedMenu(venueName: "A", dishCount: 21)),
            language: .russian
        )
        #expect(ruMenu1.contains("1 блюдо"))
        #expect(ruMenu2.contains("2 блюда"))
        #expect(ruMenu10.contains("10 блюд") && !ruMenu10.contains("10 блюда"))
        #expect(ruMenu21.contains("21 блюдо"))

        #expect(LioAnswerBlockV2Copy.stopsCountCaption(1, .russian) == "1 остановка")
        #expect(LioAnswerBlockV2Copy.stopsCountCaption(2, .russian) == "2 остановки")
        #expect(LioAnswerBlockV2Copy.stopsCountCaption(5, .russian) == "5 остановок")
        #expect(LioAnswerBlockV2Copy.stopsCountCaption(10, .russian) == "10 остановок")
        #expect(LioAnswerBlockV2Copy.stopsCountCaption(21, .russian) == "21 остановка")
        #expect(LioAnswerBlockV2Copy.stopsCountCaption(1, .german) == "1 Stopp")
        #expect(LioAnswerBlockV2Copy.stopsCountCaption(3, .german) == "3 Stopps")

        #expect(LioNaming.showAllDays(1, .russian).contains("1 день"))
        #expect(LioNaming.showAllDays(2, .russian).contains("2 дня"))
        #expect(LioNaming.showAllDays(5, .russian).contains("5 дней"))
        #expect(LioNaming.showAllDays(10, .russian).contains("10 дней"))

        // 2. Spanish tú consistency (no formal usted pronouns in Medical Card / Allergy Offer traveler UI).
        let esMedical = LioMedicalCardCopy.onDeviceDisclosure(.spanish).lowercased()
        #expect(!esMedical.contains("su ficha") && !esMedical.contains("guarde"))
        let esAllergy = LioAllergyOfferCopy.outsideTheListDraft(.spanish).text.lowercased()
        #expect(!esAllergy.contains("usted") && !esAllergy.contains("elija"))

        // 3. 8-language eSIM zero forbidden compliance terms & softened roaming note.
        let esimAudit = LioESIMCopy.allComplianceAuditStrings
        #expect(!esimAudit.isEmpty)
        for text in esimAudit {
            let lower = text.lowercased()
            for term in LioESIMCopy.forbiddenComplianceTerms {
                #expect(!lower.contains(term), "Forbidden eSIM term '\(term)' found in: \(text)")
            }
            #expect(!lower.contains("data routing region"), "Unsuitable routing phrase leaked: \(text)")
        }
        for language in LioLanguage.allCases {
            let note = LioESIMCopy.egressNote(region: "HK", language)
            #expect(!note.isEmpty && !note.localizedCaseInsensitiveContains("data routing region"))
        }

        // 4. DE/RU long-word AX5 / Dynamic Type anti-truncation & tab conciseness checks.
        for language in [LioLanguage.german, .russian] {
            for tab in [LioTab.chat, .trips, .tools, .me] {
                let title = LioTabCopy.title(tab, language: language)
                #expect(!title.isEmpty && title.count <= 14, "Tab title too long for \(language.wireCode): \(title)")
            }
            for tool in LioTool.allCases {
                #expect(!tool.name(language).isEmpty && !tool.summary(language).isEmpty, "Missing tool copy for \(tool.rawValue) in \(language.wireCode)")
                #expect(tool.name(language) != tool.name(.chinese), "Chinese leaked into \(language.wireCode) for \(tool.rawValue)")
            }
        }
        let userSources = Self.shellRoot.appendingPathComponent("Sources/CJLioUser")
        for (rel, requiredModifier) in [
            ("FocusV4/LioV4FocusBarView.swift", "minimumScaleFactor"),
            ("LioAnswerBlockV2Views.swift", "ViewThatFits"),
            ("Commerce/LioInAppSafariSheet.swift", "minimumScaleFactor"),
            ("LiveActivity/LioJourneyLiveActivityViews.swift", "minimumScaleFactor"),
            ("LioToolsView.swift", "minimumScaleFactor"),
        ] {
            let src = try String(contentsOf: userSources.appendingPathComponent(rel), encoding: .utf8)
            #expect(src.contains(requiredModifier), "\(rel) missing \(requiredModifier) for DE/RU long-word AX5 protection")
        }
    }
}
