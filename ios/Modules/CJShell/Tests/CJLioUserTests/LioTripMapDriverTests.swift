import Testing
@testable import CJLioUser

@MainActor struct LioTripMapDriverTests {
    private func place(_ id: String, name: String = "甲园", english: String = "Park A",
                       address: String? = "甲路", longitude: Double? = 116) -> LioTripMapPlace {
        .init(id: id, nameZH: name, nameEN: english, address: address,
              latitude: longitude == nil ? nil : 39, longitude: longitude, day: 1, number: 2, time: nil)
    }

    @Test func onlyTheExplicitlyOpenedDestinationCanBeShown() {
        let a = place("target")
        let b = place("target", name: "乙园", english: "Park B", address: "乙路", longitude: 118)
        let other = place("manual", address: "同名路", longitude: 117)
        let opened = LioTripMapDriver(opened: a, sessionIsCurrent: { true })
        #expect(opened.visible(in: [a, other], selected: a.id) == a)
        #expect(opened.visible(in: [b, other], selected: a.id) == nil)
        #expect(opened.visible(in: [], selected: a.id) == nil)
        #expect(opened.visible(in: [a, other], selected: other.id) == nil)
        #expect(opened.visible(in: [a], selected: nil) == nil)
        for changed in [place("target", address: nil, longitude: nil), place("target", longitude: 118),
                        place("target", address: "乙路"), place("target", english: "Other"), place("target", name: "乙园")] {
            #expect(opened.visible(in: [changed], selected: a.id) == nil)
        }
        let manual = LioTripMapDriver(opened: other, sessionIsCurrent: { true })
        #expect(manual.visible(in: [b, other], selected: other.id) == other)
        let reopened = LioTripMapDriver(opened: b, sessionIsCurrent: { true })
        #expect(reopened.visible(in: [b], selected: b.id) == b)
    }

    @Test func oldSessionCannotShowAnIdenticalPlace() {
        let a = place("target")
        final class Session { var isCurrent = true }
        let session = Session()
        let old = LioTripMapDriver(opened: a, sessionIsCurrent: { session.isCurrent })
        #expect(old.visible(in: [a], selected: a.id) == a)
        session.isCurrent = false
        #expect(old.visible(in: [a], selected: a.id) == nil)
    }
}
