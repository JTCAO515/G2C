import Foundation

/// What the Nearby page shows (#1421 item 5). Kept outside the iOS-only view so the relocation rule is tested on the host.
enum LioNearbyPhase: Equatable {
    case locating, searching, ready, failed(LioNearbyFailure)

    enum AfterSameSpot: Equatable { case keep, show(LioNearbyPhase), searchAgain }

    /// The line above the filters (#2342). Without an address it says what is true now: we have a position but no
    /// address for it, the lookup failed, or we are still looking.
    func locationLine(address: String?, located: Bool, language: LioLanguage) -> String {
        if let address { return address }
        if located { return language.text("Your current location", "你的当前位置") }
        if case .failed = self { return language.text("Location not available", "没有取得位置") }
        return language.text("Finding where you are…", "正在确定你的位置…")
    }

    /// Relocating landed on the same coordinate, so the page's search task (keyed by the query) will not rerun.
    /// `before` is the phase when relocating started; `self` is the phase now.
    func afterRelocatingToSameSpot(before: LioNearbyPhase) -> AfterSameSpot {
        // A search that finished while locating already set the right phase.
        guard self == .locating else { return .keep }
        switch before {
        case .ready: return .show(.ready)
        case .searching: return .show(.searching) // That search is still running and will finish the page.
        case .locating, .failed: return .searchAgain // No results yet, or an earlier failure that is now stale.
        }
    }
}
