import Foundation
import Testing
@testable import CJLioUser

@MainActor
struct LioToolReturnTests {
    @Test(arguments: [LioTab.chat, .trips])
    func onlyLastPopReturnsOnce(to origin: LioTab) throws {
        let router = LioRouter(tab: origin, toolsShown: true)
        let route = try #require(LioRoute(tool: .metro))
        #expect(router.open(route))
        router.toolsPath.append(try #require(LioRoute(tool: .taxi)))
        router.toolsPath.removeLast()
        #expect(router.tab == .tools && router.toolsPath == [route])
        router.toolsPath.removeLast()
        #expect(router.tab == origin)

        router.tab = .tools
        router.toolsPath.append(route)
        router.toolsPath.removeLast()
        #expect(router.tab == .tools)
    }

    @Test func switchingTabsKeepsTheToolButEndsTheReturn() throws {
        let router = LioRouter(tab: .trips, toolsShown: true)
        let route = try #require(LioRoute(tool: .metro))
        #expect(router.open(route))
        router.tab = .chat
        router.tab = .tools
        #expect(router.toolsPath == [route])
        router.toolsPath = []
        #expect(router.tab == .tools)
    }

    @Test func reselectingToolsReturnsToItsRoot() throws {
        let router = LioRouter(tab: .chat, toolsShown: true)
        #expect(router.open(try #require(LioRoute(tool: .taxi))))
        router.reselect(.tools)
        router.toolsPath = []
        #expect(router.tab == .tools)
    }

    @Test func invalidLinkLeavesVisitAloneAndValidLinkReplacesIt() throws {
        let router = LioRouter(tab: .trips, toolsShown: true)
        let route = try #require(LioRoute(tool: .metro))
        let invalid = try #require(URL(string: "go2china://tool/unknown"))
        let link = try #require(route.url)
        #expect(router.open(route))
        #expect(!router.open(url: invalid))
        router.toolsPath = []
        #expect(router.tab == .trips)
        #expect(router.open(route))
        #expect(router.open(url: link))
        router.toolsPath = []
        #expect(router.tab == .tools)
        router.tab = .chat
        #expect(router.open(url: link))
        router.toolsPath = []
        #expect(router.tab == .tools)
    }
}
