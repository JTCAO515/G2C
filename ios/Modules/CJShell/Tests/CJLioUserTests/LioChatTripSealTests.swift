import CJMessageHTTP
import Testing
@testable import CJLioUser

struct LioChatTripSealTests {
    @Test(arguments: [LioTimelineWire.TripReceipt.Status.saved, .notSaved, .unknown])
    func usesOnlyReceivedSaveConfirmation(status: LioTimelineWire.TripReceipt.Status) {
        let receipt = LioTimelineWire.TripReceipt(status: status, actionID: "fixture")
        #expect(LioChatTripSealState(receipt: receipt) == (status == .saved ? .saved : .pending))
    }

    @Test func remainsPendingWithoutReceipt() {
        #expect(LioChatTripSealState(receipt: nil) == .pending)
    }
}
