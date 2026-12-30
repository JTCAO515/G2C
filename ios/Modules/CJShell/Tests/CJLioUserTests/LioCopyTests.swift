import Foundation
import Testing

struct LioCopyTests {
    // Scan Swift literals and decoded resource strings on the app-owned user surface, including
    // both languages, accessibility labels, invite and consent. Do not inspect
    // traveller text or server answer content. Never pass raw statuses to views.
    private let banned = #"原|运行|投递|上下文|回执|候选|版本号|核实|对账|读取|查询|确认结果|待\s*#\d+|(?<![A-Za-z])(?:run|needs|unknown|scope|receipt|delivery|context|candidate|query|reconcil(?:e|iation)|backend|payload|idempotenc(?:y|e)|(?:version|request)\s+(?:number|id)|original\s+(?:request|action|operation)|(?:check|read|verify)\s+(?:the\s+)?result|pending\s+#\d+)(?![A-Za-z])"#

    @Test func vocabularyCatchesTechnicalCopyInBothLanguages() throws {
        let vocabulary = try NSRegularExpression(pattern: banned, options: [.caseInsensitive])
        for copy in ["查看原操作", "读取结果", "待 #225 定案后替换", "Placeholder pending #225.", "RUN", "REQUEST ID", "original  action",
                     "Verify the result", "Reconciliation", "Backend", "Payload"] {
            #expect(vocabulary.firstMatch(in: copy, range: NSRange(copy.startIndex..., in: copy)) != nil, "\(copy)")
        }
        for copy in ["Go for a runaround", "Open your saved trip", "Ask again", "Meet at gate #4", "查看已保存的行程", "这次没答完"] {
            #expect(vocabulary.firstMatch(in: copy, range: NSRange(copy.startIndex..., in: copy)) == nil, "\(copy)")
        }
    }

    /// A Swift literal that is nothing but one web address (ASCII address characters only: no spaces, escapes,
    /// interpolation or non-ASCII text) is a link target, not copy, so its query parameter names are not
    /// scanned. Text around an address, with or without a space, still is.
    private static let bareURLLiteral = try! NSRegularExpression(
        pattern: ##"^"https://[A-Za-z0-9\-._~:/?#\[\]@!$&'()*+,;=%]+"$"##)

    private func isBareURL(_ literal: String) -> Bool {
        Self.bareURLLiteral.firstMatch(in: literal, range: NSRange(literal.startIndex..., in: literal)) != nil
    }

    @Test func onlyBareWebAddressesAreExempt() throws {
        let vocabulary = try NSRegularExpression(pattern: banned, options: [.caseInsensitive])
        func flagged(_ literal: String) -> Bool {
            !isBareURL(literal) && vocabulary.firstMatch(in: literal, range: NSRange(literal.startIndex..., in: literal)) != nil
        }
        // An address whose parameter is named query is a link, not copy.
        #expect(!flagged(#""https://www.klook.com/search/result/?query=Mutianyu""#))
        // Copy that says query is still caught, and so is an address with text after it.
        #expect(flagged(#""Search query""#))
        #expect(flagged(#""https://www.klook.com/search/result/?query=x 查询""#))
        #expect(flagged(#""Open https://www.klook.com/search/result/?query=x""#))
        #expect(flagged(#""https://example.com/?query=\(name)""#))
        #expect(flagged(#""http://example.com/?query=x""#))
        // Chinese straight after the address, with no space or after full-width punctuation, is still copy.
        #expect(flagged(#""https://www.klook.com/search/result/?query=x查询""#))
        #expect(flagged(#""https://example.com/?query=x，查看原操作""#))
    }

    private func resourceStrings(_ value: Any) -> [String] {
        if let text = value as? String { return [text] }
        if let array = value as? [Any] { return array.flatMap(resourceStrings) }
        if let object = value as? [String: Any] { return object.values.flatMap(resourceStrings) }
        return []
    }

    /// Strings a metro map file shows, leaving out only place names: station names, the operator, and the
    /// city and its province (Xi'an's 龙首原 and the city 太原 are places, not the banned "原操作"). Line
    /// names, river names and the rest of the source note are still checked.
    private func metroMapStrings(_ object: Any) -> [String] {
        guard let file = object as? [String: Any] else { return resourceStrings(object) }
        let stations = (file["stations"] as? [[String: Any]] ?? []).map { station in
            station.filter { $0.key != "nameZH" && $0.key != "nameEN" }
        }
        let source = (file["source"] as? [String: Any] ?? [:]).filter { $0.key != "operatorZH" && $0.key != "operatorEN" }
        let city = (file["cityInfo"] as? [String: Any] ?? [:]).filter { !["nameZH", "nameEN", "provinceZH"].contains($0.key) }
        return file.filter { !["stations", "source", "cityInfo"].contains($0.key) }.values.flatMap(resourceStrings)
            + stations.flatMap(resourceStrings) + resourceStrings(source) + resourceStrings(city)
    }

    @Test func metroMapsSkipOnlyStationNames() throws {
        let vocabulary = try NSRegularExpression(pattern: banned, options: [.caseInsensitive])
        func flagged(_ object: [String: Any]) -> [String] {
            metroMapStrings(object).filter { vocabulary.firstMatch(in: $0, range: NSRange($0.startIndex..., in: $0)) != nil }
        }
        let station: [String: Any] = ["id": "s1", "nameZH": "龙首原", "nameEN": "Longshouyuan"]
        #expect(flagged(["stations": [station]]).isEmpty)
        // The same character anywhere else in a map file is still caught.
        #expect(flagged(["stations": [station], "lines": [["nameZH": "原线", "nameEN": "Line 1"]]]) == ["原线"])
        #expect(flagged(["stations": [station], "water": [["nameZH": "原江", "nameEN": "River"]]]) == ["原江"])
        #expect(flagged(["stations": [station], "source": ["operatorZH": "太原地铁"]]).isEmpty)
        #expect(flagged(["stations": [station], "cityInfo": ["nameZH": "太原", "provinceZH": "山西省", "featured": 1]]).isEmpty)
        #expect(flagged(["stations": [station], "source": ["operatorZH": "太原地铁", "englishZH": "原来的拼音"]]) == ["原来的拼音"])
    }

    /// G4's 「去办」 copy (`LioTodoContent.v1.json`, #1979) is shown as written. Six plain phrases in it contain a
    /// banned string by accident: 托运**行李** (运行), 原号码, 原运营商 and 证件原件 (原), "run through" and "Customs
    /// needs". Only these exact phrases are set aside, only in that file, and only while the file still has them; the
    /// next test fails if one is no longer there, so the list cannot go stale and hide a real hit.
    private static let todoContentFile = "LioTodoContent.v1.json"
    private static let todoContentPhrases = ["托运行李", "原号码", "原运营商", "原件", "run through", "Customs needs"]

    private func withoutTodoContentPhrases(_ text: String) -> String {
        Self.todoContentPhrases.reduce(text) { $0.replacingOccurrences(of: $1, with: " ") }
    }

    @Test func todoContentSetsAsideOnlyItsSixPhrases() throws {
        let vocabulary = try NSRegularExpression(pattern: banned, options: [.caseInsensitive])
        func flagged(_ text: String) -> Bool {
            vocabulary.firstMatch(in: text, range: NSRange(text.startIndex..., in: text)) != nil
        }
        let file = URL(fileURLWithPath: #filePath).deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()
            .appendingPathComponent("Sources/CJLioUser/Resources/" + Self.todoContentFile)
        let strings = resourceStrings(try JSONSerialization.jsonObject(with: Data(contentsOf: file)))
        for phrase in Self.todoContentPhrases {
            #expect(strings.contains { $0.contains(phrase) }, "\(phrase) is no longer in the file")
            #expect(flagged(phrase), "\(phrase) is not flagged, so it needs no exemption")
        }
        #expect(strings.filter { flagged(withoutTodoContentPhrases($0)) }.isEmpty)
        // A real hit next to a set-aside phrase is still caught.
        for sample in ["原件和原操作", "托运行李，查询结果", "run through the backend", "Customs needs the payload"] {
            #expect(flagged(withoutTodoContentPhrases(sample)), "\(sample)")
        }
    }

    /// The chat review consent notice (#2790) is reviewed wording, bound to a text version, and has to say that chats
    /// are read ("读取"). Only these four exact clauses are set aside, only in that file; the next test fails when one
    /// of them is gone or appears a different number of times, so the list cannot outlive the wording.
    private static let chatReviewFile = "LioChatReviewConsent.swift"
    private static let chatReviewPhrases = [
        "只有你同意后，我们才会读取你的对话": 1,
        "不同意的，我们不读取你的对话": 1,
        "未同意：我们不会读取你的对话。": 1,
        "已撤回：从下一次抽取起不再读取你的对话。": 1,
    ]

    private func withoutChatReviewPhrases(_ literal: String, in fileName: String) -> String {
        guard fileName == Self.chatReviewFile else { return literal }
        return Self.chatReviewPhrases.keys.reduce(literal) { $0.replacingOccurrences(of: $1, with: " ") }
    }

    @Test func chatReviewSetsAsideOnlyItsFourClauses() throws {
        let vocabulary = try NSRegularExpression(pattern: banned, options: [.caseInsensitive])
        func flagged(_ text: String, in fileName: String = Self.chatReviewFile) -> Bool {
            let shown = withoutChatReviewPhrases(text, in: fileName)
            return vocabulary.firstMatch(in: shown, range: NSRange(shown.startIndex..., in: shown)) != nil
        }
        let file = URL(fileURLWithPath: #filePath).deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()
            .appendingPathComponent("Sources/CJLioUser/" + Self.chatReviewFile)
        let source = try String(contentsOf: file, encoding: .utf8)
        #expect(Self.chatReviewPhrases.count == 4)
        for (phrase, count) in Self.chatReviewPhrases {
            #expect(source.components(separatedBy: phrase).count - 1 == count, "\(phrase) no longer appears \(count) time(s)")
            #expect(!flagged(phrase))
            // The same clause in any other file is still caught, and so is a real hit next to it.
            #expect(flagged(phrase, in: "LioHome.swift"), "\(phrase)")
            #expect(flagged(phrase + "查询结果"), "\(phrase)")
        }
        for sample in ["读取结果", "我们会读取你的对话", "原操作"] {
            #expect(flagged(sample), "\(sample)")
        }
    }

    @Test func userCopyHasZeroBackendTerms() throws {
        let shell = URL(fileURLWithPath: #filePath)
            .deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()
        let ios = shell.deletingLastPathComponent().deletingLastPathComponent()
        let userSources = shell.appendingPathComponent("Sources/CJLioUser")
        let enumerator = try #require(FileManager.default.enumerator(at: userSources, includingPropertiesForKeys: nil))
        let userFiles = enumerator.compactMap { $0 as? URL }.filter { ["swift", "json"].contains($0.pathExtension) }
        #expect(!userFiles.isEmpty)
        let files = userFiles + [
            shell.appendingPathComponent("Sources/CJShell/LioRecordedTripMap.swift"),
            shell.appendingPathComponent("Sources/CJShell/LioSavedMemoryView.swift"),
            shell.appendingPathComponent("Sources/CJShell/LioMemoryCategory.swift"),
            shell.appendingPathComponent("Sources/CJShell/LioMemoryDeletionView.swift"),
            ios.appendingPathComponent("App/DemoBetaApp.swift"),
            ios.appendingPathComponent("App/CJProbeApp.swift")
        ]
        let literals = try NSRegularExpression(pattern: #"\"\"\"[\s\S]*?\"\"\"|\"(?:\\.|[^\"\\\n])*\""#)
        let vocabulary = try NSRegularExpression(pattern: banned, options: [.caseInsensitive])
        let matches = try files.flatMap { file -> [String] in
            let text = try String(contentsOf: file, encoding: .utf8)
            if file.pathExtension == "json" {
                let object = try JSONSerialization.jsonObject(with: Data(text.utf8))
                if file.lastPathComponent == Self.audioGuideToursFile {
                    let strictBackend = try NSRegularExpression(pattern: Self.audioGuideToursBanned, options: [.caseInsensitive])
                    return resourceStrings(object).filter { value in
                        strictBackend.firstMatch(in: value, range: NSRange(value.startIndex..., in: value)) != nil
                    }.map { "\(file.lastPathComponent): \($0)" }
                }
                let strings = file.lastPathComponent.hasPrefix("LioMetroMap.") ? metroMapStrings(object) : resourceStrings(object)
                return strings.filter { value in
                    let todoCleared = file.lastPathComponent == Self.todoContentFile ? withoutTodoContentPhrases(value) : value
                    let shown = withoutPlacesI18nJAPhrases(todoCleared, in: file.lastPathComponent)
                    return vocabulary.firstMatch(in: shown, range: NSRange(shown.startIndex..., in: shown)) != nil
                }.map { "\(file.lastPathComponent): \($0)" }
            }
            return literals.matches(in: text, range: NSRange(text.startIndex..., in: text)).compactMap { match in
                guard let span = Range(match.range, in: text) else { return nil }
                let literal = String(text[span])
                let shown = withoutChatReviewPhrases(literal, in: file.lastPathComponent)
                guard !isBareURL(literal), vocabulary.firstMatch(in: shown, range: NSRange(shown.startIndex..., in: shown)) != nil else {
                    return nil
                }
                let line = text[..<span.lowerBound].filter { $0 == "\n" }.count + 1
                return "\(file.lastPathComponent):\(line): \(literal)"
            }
        }
        #expect(matches.isEmpty, "Forbidden copy: \(matches.joined(separator: "\n"))")
        print("Lio user copy: \(matches.count) forbidden terms in \(files.count) source/resource files")
    }

    /// The Me card's English title is settled as "What Lio knows about you", lower-case k (JT). A capital K once
    /// shipped on screen and in the privacy path; any literal on the user surface that says "Knows about you"
    /// is that old wording back.
    @Test func meCardTitleKeepsItsSettledWording() throws {
        let userSources = URL(fileURLWithPath: #filePath)
            .deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()
            .appendingPathComponent("Sources/CJLioUser")
        let enumerator = try #require(FileManager.default.enumerator(at: userSources, includingPropertiesForKeys: nil))
        let files = enumerator.compactMap { $0 as? URL }.filter { ["swift", "json"].contains($0.pathExtension) }
        #expect(!files.isEmpty)
        let old = try files.filter { try String(contentsOf: $0, encoding: .utf8).contains("Knows about you") }
        #expect(old.isEmpty, "Old Me card title: \(old.map(\.lastPathComponent))")
        let pages = try String(contentsOf: userSources.appendingPathComponent("LioMePages.swift"), encoding: .utf8)
        #expect(pages.contains("\"What Lio knows about you\""))
        let paths = try String(contentsOf: userSources.appendingPathComponent("LioPrivacyPaths.swift"), encoding: .utf8)
        #expect(paths.contains("Me → What Lio knows about you"))
    }

    /// Two Japanese proper/nature words in `LioPlacesI18n.ja.v1.json` contain the kanji 原 (not Chinese 原操作):
    /// 周口店北京**原人**遺跡 (Peking Man) and 葦**原** (reed marsh in Xixi Wetland). Only these exact phrases are
    /// set aside, only in that file, and only while each appears its exact count.
    private static let placesI18nJAFile = "LioPlacesI18n.ja.v1.json"
    private static let placesI18nJAPhrases = [
        "北京原人": 1,
        "葦原": 1,
    ]

    private func withoutPlacesI18nJAPhrases(_ text: String, in fileName: String) -> String {
        guard fileName == Self.placesI18nJAFile else { return text }
        return Self.placesI18nJAPhrases.keys.reduce(text) { $0.replacingOccurrences(of: $1, with: " ") }
    }

    @Test func placesI18nJASetsAsideOnlyItsTwoPhrases() throws {
        let vocabulary = try NSRegularExpression(pattern: banned, options: [.caseInsensitive])
        func flagged(_ text: String, in fileName: String = Self.placesI18nJAFile) -> Bool {
            let shown = withoutPlacesI18nJAPhrases(text, in: fileName)
            return vocabulary.firstMatch(in: shown, range: NSRange(shown.startIndex..., in: shown)) != nil
        }
        let file = URL(fileURLWithPath: #filePath)
            .deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()
            .appendingPathComponent("Sources/CJLioUser/Resources/I18n/" + Self.placesI18nJAFile)
        let strings = resourceStrings(try JSONSerialization.jsonObject(with: Data(contentsOf: file)))
        let joined = strings.joined(separator: "\n")
        #expect(Self.placesI18nJAPhrases.count == 2)
        for (phrase, count) in Self.placesI18nJAPhrases {
            #expect(joined.components(separatedBy: phrase).count - 1 == count, "\(phrase) count changed")
            #expect(!flagged(phrase))
            #expect(flagged(phrase, in: "LioPlacesI18n.fr.v1.json"), "\(phrase)")
            #expect(flagged(phrase + "查询结果"), "\(phrase)")
        }
        #expect(strings.filter { flagged($0) }.isEmpty)
    }

    /// `#KB33` curated museum audio scripts (`LioAudioGuideTours.v1.json`) contain authentic historical prose
    /// (e.g. `原汇丰银行大楼`, `原貌重建`, `原本`, `run straight`), so single-char `原`, `核实`, and the English
    /// verb `run` are excluded ONLY for this museum corpus while every genuine backend/technical term remains banned.
    private static let audioGuideToursFile = "LioAudioGuideTours.v1.json"
    private static let audioGuideToursBanned = #"原操作|运行|投递|上下文|回执|候选|版本号|对账|读取|查询|确认结果|待\s*#\d+|(?<![A-Za-z])(?:needs|unknown|scope|receipt|delivery|context|candidate|query|reconcil(?:e|iation)|backend|payload|idempotenc(?:y|e)|(?:version|request)\s+(?:number|id)|original\s+(?:request|action|operation)|(?:check|read|verify)\s+(?:the\s+)?result|pending\s+#\d+)(?![A-Za-z])"#

    @Test func audioGuideToursStillCatchesBackendTerms() throws {
        let strictBackend = try NSRegularExpression(pattern: Self.audioGuideToursBanned, options: [.caseInsensitive])
        func flagged(_ text: String) -> Bool {
            strictBackend.firstMatch(in: text, range: NSRange(text.startIndex..., in: text)) != nil
        }
        let file = URL(fileURLWithPath: #filePath).deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()
            .appendingPathComponent("Sources/CJLioUser/Resources/" + Self.audioGuideToursFile)
        let strings = resourceStrings(try JSONSerialization.jsonObject(with: Data(contentsOf: file)))
        #expect(!strings.isEmpty)
        #expect(strings.filter(flagged).isEmpty)
        for leak in ["查看原操作", "查询结果", "待 #225", "backend", "payload", "idempotency", "request id", "original action"] {
            #expect(flagged(leak), "Expected strict audio guide regex to catch \(leak)")
        }
    }
}
