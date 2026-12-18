import Foundation
import Testing
@testable import CJLioUser

/// #3433: the App's ICP filing number in Settings > About. Fixed text; the number is the same in both languages.
struct LioIcpFilingTests {
    @Test func theLineIsPinnedInBothLanguages() {
        #expect(LioIcpFiling.line(.chinese) == "ICP备案号：粤ICP备2026210160号-2A")
        #expect(LioIcpFiling.line(.english) == "ICP Filing No.: 粤ICP备2026210160号-2A")
    }

    @Test func onlyTheLabelIsTranslated() {
        #expect(LioIcpFiling.label(.chinese) == "ICP备案号")
        #expect(LioIcpFiling.label(.english) == "ICP Filing No.")
        for language in [LioLanguage.chinese, .english] {
            #expect(LioIcpFiling.line(language).hasSuffix(LioIcpFiling.number))
        }
        #expect(LioIcpFiling.number == "粤ICP备2026210160号-2A")
    }

    @Test func theNumberIsTheAppsAndNotTheWebsites() {
        // The website go2cn.space has its own number (-1); this App is -2A.
        #expect(LioIcpFiling.number.hasSuffix("号-2A"))
        #expect(!LioIcpFiling.number.hasSuffix("号-1"))
    }

    @Test func tappingOnlyHandsTheGovernmentQuerySiteToTheSystemBrowser() {
        #expect(LioIcpFiling.queryURL.absoluteString == "https://beian.miit.gov.cn/")
        #expect(LioIcpFiling.queryURL.scheme == "https")
        #expect(LioIcpFiling.queryURL.host == "beian.miit.gov.cn")
    }
}
