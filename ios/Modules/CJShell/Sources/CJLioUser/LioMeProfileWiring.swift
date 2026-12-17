import Foundation

/// Me's profile on `/v4/me/profile` (#2672, #3375, contracts/me/ME-PROFILE-V1.md). `saveMe` is a single row's change and
/// never ticks a need, so it sends no consent text version; the edit page's `saveEdit` sends one only with a newly
/// ticked need or new words.
public extension LioProfileSetupClient {
    var meProfileSource: LioMeProfileSource {
        var source = LioMeProfileSource(owner: owner, load: { LioMeProfile(try await read()) }) { shown, wanted in
            LioMeProfile(try await saveMe(from: shown, to: wanted))
        }
        source.edit = { shown, wanted in LioMeProfile(try await saveEdit(shown: shown, wanted: wanted)) }
        return source
    }
}

extension LioProfileSetupClient {
    func saveMe(from shown: LioMeProfile, to wanted: LioMeProfile) async throws -> LioProfileRequired {
        if wanted.preferredName != shown.preferredName {
            if let name = wanted.preferredName { return try await saveName(name) }
            return try await deleteName()
        }
        if wanted.birthYearMonth != shown.birthYearMonth {
            if let value = wanted.birthYearMonth { return try await saveBirthYearMonth(value) }
            return try await deleteBirthYearMonth()
        }
        let droppedHelp = Set(shown.helpWith).subtracting(wanted.helpWith)
        var droppedNeeds = Set(shown.needs).subtracting(wanted.needs)
        let clearsWords = shown.needsOther != nil && wanted.needsOther == nil
        if clearsWords { droppedNeeds.insert("other") }
        // A list is replaced whole, so what remains is taken from what is stored now, not from what the page last
        // read: an item deleted elsewhere since then does not come back, and one added elsewhere is not deleted.
        let stored = try await read()
        let help = stored.helpWith.filter { !droppedHelp.contains($0) }
        let ticked = stored.needCodes.filter { !droppedNeeds.contains($0) }
        let newHelp = help != stored.helpWith ? help : nil
        let newNeeds = ticked != stored.needCodes ? ticked : nil
        // Without `other` the service clears the words itself.
        let orphanWords = clearsWords && newNeeds == nil && stored.needsOther != nil
        guard newHelp != nil || newNeeds != nil || orphanWords else { return stored }
        return try await remove(keepingHelp: newHelp, keepingNeeds: newNeeds, clearingOther: orphanWords)
    }
}

extension LioMeProfile {
    init(_ stored: LioProfileRequired) {
        self.init(preferredName: stored.preferredName, birthYearMonth: stored.birthYearMonth, helpWith: stored.helpWith,
                  needs: stored.needCodes, needsOther: stored.needsOther,
                  updatedAt: stored.updatedAt.flatMap {
                      try? Date($0, strategy: Date.ISO8601FormatStyle(includingFractionalSeconds: true))
                  })
    }
}
