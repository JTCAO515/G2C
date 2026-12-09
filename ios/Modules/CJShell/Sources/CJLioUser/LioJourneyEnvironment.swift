import Foundation

/// U-4 (#2839): what reaches the pages as `lioJourneyStore`. Only with a journey client (the build's
/// `G2CJourneyEnabled` on) is there a store; off, the pages get nil and draw nothing of the journey (the change
/// cards included, which have no switch of their own: reminders 719).
extension LioJourneySource {
    func environmentStore(client: LioJourneyClient?) -> LioJourneyStore? {
        client == nil ? nil : store
    }
}
