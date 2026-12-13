import Foundation

/// One page's pickup choice. A fix keeps its original permission and session even after a swap.
/// Manually chosen places have no such dependency, even when they coincide with a fix.
@MainActor
struct LioTaxiPickupState {
    struct Read {
        let id = UUID()
        let isCurrent: @MainActor () -> Bool
    }

    enum Phase {
        case initial, locating(Read), needsConsent, unavailable, empty
        case selected(LioTaxiPlace, Read?)
    }

    private(set) var phase = Phase.initial
    private var destinationRead: Read?

    var pending: Read? {
        if case .locating(let read) = phase { return read }
        return nil
    }

    var place: LioTaxiPlace? {
        guard case let .selected(place, read) = phase, read?.isCurrent() != false else { return nil }
        return place
    }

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
        let revision = consent?.revision
        phase = .locating(Read {
            isCurrent() && consent?.revision == revision && consent?.allowed != false
        })
        return true
    }

    mutating func finish(_ read: Read, result: Result<LioTaxiPlace, any Error>) {
        guard pending?.id == read.id else { return }
        guard read.isCurrent() else {
            phase = .empty
            return
        }
        switch result {
        case .success(let place): phase = .selected(place, read)
        case .failure(is LioLocationConsentFailure): phase = .needsConsent
        case .failure: phase = .unavailable
        }
    }

    mutating func choose(_ place: LioTaxiPlace) { phase = .selected(place, nil) }

    mutating func chooseDestination() { destinationRead = nil }

    mutating func swap(with destination: LioTaxiPlace) {
        let previous = pickupRead
        phase = .selected(destination, destinationRead)
        destinationRead = previous
    }

    mutating func clearSelection() { phase = .empty }

    /// A revoked grant also invalidates a fix moved to the destination. Keep any manual choice.
    mutating func invalidateLocation(consent: LioLocationConsent?) -> Bool {
        if pickupRead != nil { phase = consent?.allowed == false ? .needsConsent : .empty }
        let clearDestination = destinationRead != nil
        destinationRead = nil
        return clearDestination
    }

    mutating func cancelPending() {
        if pending != nil { phase = .initial }
    }
}
