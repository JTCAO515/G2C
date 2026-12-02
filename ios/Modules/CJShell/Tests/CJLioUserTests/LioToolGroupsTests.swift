import Testing
@testable import CJLioUser

struct LioToolGroupsTests {
    @Test func everyRegisteredToolBelongsToExactlyOneGroup() {
        let registered = LioTool.allCases
        #expect(Set(LioToolCatalog.groupsByTool.keys) == Set(registered))
        let grouped = LioToolCatalog.grouped(registered).flatMap(\.tools)
        #expect(Set(grouped) == Set(registered))
        #expect(grouped.count == registered.count)
    }

    @Test func emptyGroupsAreOmittedAndCardOrderIsPreservedWithinAGroup() {
        let sections = LioToolCatalog.grouped([.translation, .taxi, .metro, .showCards])
        #expect(sections.map(\.group) == [.transit, .talk])
        #expect(sections.map(\.tools) == [[.taxi, .metro], [.translation, .showCards]])
        #expect(LioToolCatalog.grouped([]).isEmpty)
    }
}
