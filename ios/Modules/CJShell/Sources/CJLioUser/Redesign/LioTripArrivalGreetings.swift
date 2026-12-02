import Foundation

/// Claim by the trip profile's original start, or by the saved plan if no profile has been filled out.
struct LioTripArrivalGreetings: Codable, Equatable, Sendable {
    private var profileStartedAt: Date?
    private var planIDs: Set<String> = []

    // Filling in the first checklist answer belongs to the trip already shown from a saved plan.
    mutating func continueWithProfile(startedAt: Date) {
        if !planIDs.isEmpty { profileStartedAt = startedAt }
    }

    mutating func claim(profileStartedAt: Date?, planID: String?) -> Bool {
        if let profileStartedAt, self.profileStartedAt == profileStartedAt { return false }
        if let planID, planIDs.contains(planID) { return false }
        guard profileStartedAt != nil || planID != nil else { return false }

        self.profileStartedAt = profileStartedAt
        if let planID { planIDs.insert(planID) }
        return true
    }
}
