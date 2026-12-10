import Foundation
import Testing
@testable import CJLioUser

struct LioConsulateDirectoryTests {
    @Test(arguments: [
        ("英国", "大不列颠及北爱尔兰联合王国", 4), ("UK", "大不列颠及北爱尔兰联合王国", 4),
        ("美国", "美利坚合众国", 4), ("US", "美利坚合众国", 4),
        ("韩国", "大韩民国", 7), ("South Korea", "大韩民国", 7),
        ("朝鲜", "朝鲜民主主义人民共和国", 1), ("North Korea", "朝鲜民主主义人民共和国", 1),
    ])
    func commonCountryNamesSelectOnlyTheMatchingCountry(alias: String, official: String, count: Int) throws {
        let matched = try LioConsulateDirectory.bundled().filter { $0.matches(alias) }
        #expect(matched.count == count)
        #expect(Set(matched.map(\.countryZh)) == [official])
    }

    @Test func officialDirectorySupportsCountryCityAndDistrictSearch() throws {
        let consulates = try LioConsulateDirectory.bundled()
        #expect(consulates.count == 199)
        #expect(Set(consulates.map(\.id)).count == consulates.count)
        let shanghai = try #require(consulates.first {
            $0.nameZh == "澳大利亚驻上海总领事馆"
        })
        #expect(shanghai.matches("Australia"))
        #expect(shanghai.matches("上海"))
        #expect(shanghai.matches("江苏"))
        #expect(!shanghai.matches("lorem-unknown"))
        #expect(shanghai.districtEn?.contains("Jiangsu") == true)
        let guangzhou = try #require(consulates.first { $0.source.lastPathComponent == "t20090802_9330086.shtml" })
        #expect(guangzhou.districtZh == nil)
        #expect(guangzhou.districtEn == nil)
        #expect(guangzhou.additionalDistrictSource?.host == "www.bmeia.gv.at")
        #expect(shanghai.additionalDistrictSource == nil)
    }

    @Test(arguments: [
        ("Consulate General of the Arab Republic of Egypt in Shanghai", "Egypt"),
        ("Consulate General of the Republic of the Union of Myanmar in Kunming", "Myanmar"),
        ("Consulate General of the Democratic People's Republic of Korea in Shenyang", "Korea"),
        ("Consulate General of the State of Israel in Shanghai", "Israel"),
        ("Consulate General of the Kingdom of the Netherlands in Guangzhou", "Netherlands"),
        ("Consulate General of the Czech Republic in Shanghai", "Czech Republic"),
        ("Consulate General of Japan in Shanghai", "Japan"),
        ("Royal Thai Consulate-General in Xiamen", "Thai"),
    ])
    func englishSortKeyIsTheCountry(name: String, key: String) {
        #expect(LioConsulateDirectory.countrySortKey(english: name) == key)
    }

    @Test func englishListReadsByCountryAndChineseKeepsTheBundledOrder() throws {
        let consulates = try LioConsulateDirectory.bundled()
        let english = LioConsulateDirectory.ordered(consulates, in: .english)
        let keys = english.map { LioConsulateDirectory.countrySortKey(english: $0.name(in: .english)) }
        #expect(zip(keys, keys.dropFirst()).allSatisfy {
            $0.compare($1, options: [.caseInsensitive, .diacriticInsensitive], locale: Locale(identifier: "en_US"))
                != .orderedDescending
        })
        #expect(Set(english.map(\.id)) == Set(consulates.map(\.id)))
        #expect(LioConsulateDirectory.ordered(consulates, in: .chinese).map(\.id) == consulates.map(\.id))
    }
}
