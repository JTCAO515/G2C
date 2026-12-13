import Foundation

/// One page's pickup choice. A fix keeps its original permission and session even after a swap.
/// Manually chosen places have no such dependency, even when they coincide with a fix.
@MainActor
struct LioTaxiPickupState {
    struct Read {
        let id = UUID()
        let sessionIsCurrent: @MainActor () -> Bool
        let consent: LioLocationConsent?
        let revision: Int?

        @MainActor func isCurrent() -> Bool {
            sessionIsCurrent() && consent?.revision == revision && consent?.allowed != false
        }
    }

    enum Phase {
        case initial, needsConsent, empty
        case locating(Read, previous: LioTaxiPlace?), unavailable(previous: LioTaxiPlace?)
        case selected(LioTaxiPlace, Read?)
    }

    private(set) var phase = Phase.initial
    private var destinationRead: Read?

    var pending: Read? {
        if case .locating(let read, _) = phase { return read }
        return nil
    }

    var place: LioTaxiPlace? {
        if case .unavailable(let previous) = phase { return previous }
        guard case let .selected(place, read) = phase, read?.isCurrent() != false else { return nil }
        return place
    }

    /// A swapped GPS destination survives a failed refresh, but not a successful second fix.
    private(set) var needsNewDestination = false
    var destinationUsesLocation: Bool { destinationRead != nil }
    var usesLocation: Bool { pickupRead != nil || destinationUsesLocation }
    var destinationAllowed: Bool { destinationRead?.isCurrent() != false }

    private var pickupRead: Read? {
        if case .selected(_, let read) = phase { return read }
        return pending
    }

    var expired: Bool { pickupRead?.isCurrent() == false || !destinationAllowed }

    @discardableResult
    mutating func begin(consent: LioLocationConsent?, isCurrent: @escaping @MainActor () -> Bool) -> Bool {
        guard pending == nil, isCurrent() else { return false }
        guard consent?.allowed != false else {
            guard place == nil else { return false }
            phase = .needsConsent
            return true
        }
        let manual = pickupRead == nil ? place : nil
        let read = Read(sessionIsCurrent: isCurrent, consent: consent, revision: consent?.revision)
        phase = .locating(read, previous: manual)
        return true
    }

    mutating func finish(_ read: Read, result: Result<LioTaxiPlace, any Error>, candidates: [LioTaxiPlace] = []) {
        guard case let .locating(active, previous) = phase, active.id == read.id else { return }
        guard read.isCurrent() else {
            phase = afterCancellation(in: candidates, otherwise: read.consent?.allowed == false ? .needsConsent : .empty)
            return
        }
        switch result {
        case .success(let place):
            phase = .selected(place, read)
            if destinationRead != nil {
                destinationRead = nil
                needsNewDestination = true
            }
        case .failure(is LioLocationConsentFailure) where previous == nil: phase = .needsConsent
        case .failure: phase = .unavailable(previous: previous)
        }
    }

    mutating func choose(_ place: LioTaxiPlace) { phase = .selected(place, nil) }

    mutating func chooseDestination() {
        destinationRead = nil
        needsNewDestination = false
    }

    mutating func swap(with destination: LioTaxiPlace) {
        let previous = pickupRead
        phase = .selected(destination, destinationRead)
        destinationRead = previous
    }

    mutating func clearSelection() { phase = .empty }

    /// A revoked grant also invalidates a fix moved to the destination. Keep any manual choice.
    mutating func invalidateLocation(consent: LioLocationConsent?, candidates: [LioTaxiPlace]) -> Bool {
        if pickupRead != nil {
            phase = afterCancellation(in: candidates, otherwise: consent?.allowed == false ? .needsConsent : .empty)
        }
        let clearDestination = destinationRead != nil
        destinationRead = nil
        return clearDestination
    }

    mutating func cancelPending(candidates: [LioTaxiPlace]) {
        if pending != nil { phase = afterCancellation(in: candidates, otherwise: .initial) }
    }

    /// Only begin's manual selection may survive. Recheck the original session and live trip binding.
    private func afterCancellation(in candidates: [LioTaxiPlace], otherwise fallback: Phase) -> Phase {
        guard case let .locating(read, previous?) = phase, read.sessionIsCurrent(),
              previous.usable(in: candidates) else { return fallback }
        return .selected(previous, nil)
    }
}
