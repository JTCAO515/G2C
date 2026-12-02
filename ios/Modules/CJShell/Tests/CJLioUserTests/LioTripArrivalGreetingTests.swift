import Foundation
import Testing
@testable import CJLioUser

@MainActor
struct LioTripArrivalGreetingTests {
    private let date = Date(timeIntervalSince1970: 1_800_000_000)

    @Test func greetingWaitsForArrivalAndPersistsThroughEditsReloadAndAnotherView() throws {
        let folder = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: folder) }
        let store = LioTripHomeStore(directory: folder, isCurrent: { true })
        let model = LioTripHomeModel(store: store)
        model.start(.init(arrival: LioTripDay("2027-01-20"), stayDays: 7, cityID: "beijing", startedAt: date))
        let anotherView = LioTripHomeModel(store: store)

        #expect(!model.claimArrivalGreeting(phase: .beforeTrip(daysToGo: 1), planID: nil))
        #expect(model.claimArrivalGreeting(phase: .arrivalDay, planID: nil))
        #expect(!anotherView.claimArrivalGreeting(phase: .arrivalDay, planID: nil))
        anotherView.setTick("payment", done: true, at: date)
        anotherView.update { $0.cityID = "shanghai" }
        model.reload()
        #expect(model.ticks.isDone("payment"))
        #expect(!model.claimArrivalGreeting(phase: .arrivalDay, planID: "later-plan"))

        model.start(.init(arrival: LioTripDay("2027-02-16"), stayDays: 2, cityID: "shanghai",
                          startedAt: date.addingTimeInterval(100)))
        #expect(model.claimArrivalGreeting(phase: .arrivalDay, planID: nil))
    }

    @Test(arguments: [true, false])
    func anAlreadyLoadedViewCannotEraseTheGreeting(editsProfile: Bool) throws {
        let folder = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: folder) }
        let store = LioTripHomeStore(directory: folder, isCurrent: { true })
        let active = LioTripHomeModel(store: store)
        active.start(.init(arrival: LioTripDay("2027-01-20"), stayDays: 7, cityID: "beijing", startedAt: date))
        let stale = LioTripHomeModel(store: store)

        #expect(active.claimArrivalGreeting(phase: .arrivalDay, planID: nil))
        if editsProfile {
            stale.update { $0.cityID = "shanghai" }
            #expect(try store.load().profile?.cityID == "shanghai")
        } else {
            stale.setTick("payment", done: true, at: date)
            #expect(try store.load().ticks.isDone("payment"))
        }

        let reopened = LioTripHomeModel(store: store)
        #expect(!reopened.claimArrivalGreeting(phase: .arrivalDay, planID: nil))
    }

    @Test func aSavedPlanGreetingSurvivesCreatingTheProfileFromAStaleView() throws {
        let folder = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: folder) }
        let store = LioTripHomeStore(directory: folder, isCurrent: { true })
        let active = LioTripHomeModel(store: store)
        let stale = LioTripHomeModel(store: store)
        #expect(active.claimArrivalGreeting(phase: .arrivalDay, planID: "plan"))
        stale.updateOrStart(at: date) { $0.cityID = "beijing" }
        let reopened = LioTripHomeModel(store: store)
        #expect(reopened.profile?.cityID == "beijing")
        #expect(!reopened.claimArrivalGreeting(phase: .arrivalDay, planID: "replacement-plan"))
    }

    @Test func planOnlyGreetingSurvivesFillingInTheTripProfile() {
        let model = LioTripHomeModel(store: nil)
        #expect(model.claimArrivalGreeting(phase: .arrivalDay, planID: "plan"))
        #expect(!model.claimArrivalGreeting(phase: .arrivalDay, planID: "plan"))
        model.updateOrStart(at: date) { $0.cityID = "beijing" }
        #expect(!model.claimArrivalGreeting(phase: .arrivalDay, planID: "replacement-plan"))
    }

    @Test func olderArchiveReadsAndAutomaticGreetingNeverOverwritesUnsupportedArchive() throws {
        let folder = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
        defer { try? FileManager.default.removeItem(at: folder) }
        let file = folder.appendingPathComponent(LioTripHomeStore.fileName)
        let store = LioTripHomeStore(directory: folder, isCurrent: { true })
        let legacy = Data(#"{"version":1,"snapshot":{"profile":{"arrival":"2027-01-20","startedAt":0},"ticks":{"done":{"payment":0}}}}"#.utf8)
        try legacy.write(to: file)
        let model = LioTripHomeModel(store: store)
        #expect(model.ticks.isDone("payment"))
        #expect(try store.load().arrivalGreetings == nil)
        #expect(model.claimArrivalGreeting(phase: .arrivalDay, planID: "plan"))
        #expect(try store.load().ticks.isDone("payment"))

        let unsupported = Data(#"{"version":2,"snapshot":{"trip":"future"}}"#.utf8)
        try unsupported.write(to: file)
        let earlierApp = LioTripHomeModel(store: store)
        #expect(!earlierApp.claimArrivalGreeting(phase: .arrivalDay, planID: "plan"))
        #expect(try Data(contentsOf: file) == unsupported)
    }

    @Test func aStaleAccountCannotClaim() throws {
        let folder = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: folder) }
        final class AccountSelection { var isCurrent = true }
        let account = AccountSelection()
        let store = LioTripHomeStore(directory: folder, isCurrent: { account.isCurrent })
        let model = LioTripHomeModel(store: store)
        account.isCurrent = false
        #expect(!model.claimArrivalGreeting(phase: .arrivalDay, planID: "plan"))
        #expect(!FileManager.default.fileExists(atPath: folder.path))
    }
}
