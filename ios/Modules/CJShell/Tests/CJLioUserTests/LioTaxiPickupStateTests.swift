import Foundation
import Testing
@testable import CJLioUser

@MainActor struct LioTaxiPickupStateTests {
    private let fix = LioTaxiPlace(nameZH: "当前位置", nameEN: "Current location", addressZH: nil,
                                   coordinate: .init(latitude: 31.24, longitude: 121.49, referenceSystem: .wgs84))
    private let station = LioTaxiPlace(nameZH: "北京站", nameEN: "Beijing Railway Station", addressZH: nil,
                                       coordinate: .init(latitude: 39.9, longitude: 116.4, referenceSystem: .gcj02))

    @Test func noReadWithoutConsentAndDecliningKeepsManualPickup() {
        let consent = LioLocationConsent(store: nil, isCurrent: { true })
        var state = LioTaxiPickupState()
        state.begin(consent: consent, isCurrent: { true })
        guard case .needsConsent = state.phase else { Issue.record("Missing consent"); return }
        #expect(state.pending == nil && state.place == nil)
        state.choose(station)
        let denied = !state.begin(consent: consent, isCurrent: { true })
        #expect(denied)
        #expect(state.place == station)
        let signedOut = !state.begin(consent: nil, isCurrent: { false })
        #expect(signedOut)
        #expect(state.place == station)
    }

    @Test func repeatedTapsCoalesceAndAnOlderReadCannotWin() throws {
        var state = LioTaxiPickupState()
        state.begin(consent: nil, isCurrent: { true })
        let first = try #require(state.pending)
        let duplicate = !state.begin(consent: nil, isCurrent: { true })
        #expect(duplicate)
        #expect(state.pending?.id == first.id)
        state.choose(station)
        state.finish(first, result: .success(fix))
        #expect(state.place == station)
        state.begin(consent: nil, isCurrent: { true })
        let second = try #require(state.pending)
        #expect(state.place == nil && second.id != first.id)
        state.finish(first, result: .failure(LioTaxiFailure.locationDenied))
        #expect(state.pending?.id == second.id)
        state.finish(second, result: .success(fix))
        state.finish(first, result: .success(station))
        #expect(state.place == fix && state.pending == nil)
    }

    @Test func retryCannotUseAPreviousFixOrAnOldEstimate() throws {
        var state = LioTaxiPickupState()
        var requests = LioTaxiRequestState()
        state.begin(consent: nil, isCurrent: { true })
        let first = try #require(state.pending)
        state.finish(first, result: .success(fix))
        let route = LioTaxiRoute(pickup: try #require(state.place), destination: station)
        requests.start(.estimate, route: route)
        let old = try #require(requests.current)
        state.begin(consent: nil, isCurrent: { true })
        let pending = LioTaxiEndpoints(pickup: state.place, destination: station, candidates: [])
        #expect(pending.route == nil && pending.destination == station)
        #expect(!requests.accepts(old, route: pending.route))
        let second = try #require(state.pending)
        state.finish(second, result: .failure(LioTaxiFailure.locationDenied))
        guard case .unavailable = state.phase else { Issue.record("Missing failure"); return }
        #expect(state.place == nil && state.pending == nil)
        state.begin(consent: nil, isCurrent: { true })
        let third = try #require(state.pending)
        state.finish(third, result: .success(fix))
        #expect(state.place == fix)
    }

    @Test func withdrawalThenRegrantCannotReviveAnOldRead() throws {
        let consent = LioLocationConsent(store: nil, isCurrent: { true })
        try #require(consent.allow())
        var state = LioTaxiPickupState()
        state.begin(consent: consent, isCurrent: { true })
        let read = try #require(state.pending)
        consent.withdraw()
        try #require(consent.allow())
        #expect(state.expired)
        state.finish(read, result: .success(fix))
        #expect(state.place == nil && state.pending == nil)
    }

    @Test func sessionRetirementAndCancellationDropLateResponses() throws {
        final class Session { var current = true }
        let old = Session()
        var state = LioTaxiPickupState()
        state.begin(consent: nil, isCurrent: { old.current })
        let read = try #require(state.pending)
        old.current = false
        state.finish(read, result: .success(fix))
        #expect(state.place == nil)
        state.begin(consent: nil, isCurrent: { true })
        let pending = try #require(state.pending)
        state.cancelPending(candidates: [])
        state.finish(pending, result: .success(fix))
        #expect(state.place == nil && state.pending == nil)
        state.begin(consent: nil, isCurrent: { true })
        #expect(state.pending != nil)
    }

    @Test func withdrawalFollowsTheFixAcrossSwapsAndLeavesManualChoicesAlone() throws {
        let consent = LioLocationConsent(store: nil, isCurrent: { true })
        try #require(consent.allow())
        var state = LioTaxiPickupState()
        state.begin(consent: consent, isCurrent: { true })
        let read = try #require(state.pending)
        state.finish(read, result: .success(fix))
        state.swap(with: station)
        #expect(state.place == station && state.destinationUsesLocation)
        state.swap(with: fix)
        #expect(state.place == fix && !state.destinationUsesLocation)
        state.swap(with: station)
        consent.withdraw()
        #expect(state.expired && !state.destinationAllowed)
        let clearDestination = state.invalidateLocation(consent: consent, candidates: [])
        #expect(clearDestination)
        #expect(state.place == station && !state.usesLocation)
        state.choose(fix)
        #expect(!state.expired && state.place == fix && !state.usesLocation)
    }

    @Test func failedShortcutRestoresOnlyAManualSelection() throws {
        var state = LioTaxiPickupState()
        state.choose(station)
        state.begin(consent: nil, isCurrent: { true })
        let denied = try #require(state.pending)
        #expect(state.place == nil)
        state.finish(denied, result: .failure(LioTaxiFailure.locationDenied))
        #expect(state.place == station && !state.usesLocation)
        state.begin(consent: nil, isCurrent: { true })
        let retry = try #require(state.pending)
        state.finish(retry, result: .success(fix))
        #expect(state.place == fix && state.usesLocation)
        state.begin(consent: nil, isCurrent: { true })
        let refresh = try #require(state.pending)
        #expect(state.place == nil)
        state.finish(refresh, result: .failure(LioTaxiFailure.locationDenied))
        #expect(state.place == nil && !state.usesLocation)
    }

    @Test func onlyASuccessfulRefreshClearsASwappedLocationDestination() throws {
        var state = LioTaxiPickupState()
        state.begin(consent: nil, isCurrent: { true })
        let first = try #require(state.pending)
        state.finish(first, result: .success(fix))
        state.swap(with: station)
        state.begin(consent: nil, isCurrent: { true })
        let denied = try #require(state.pending)
        #expect(state.destinationUsesLocation && !state.needsNewDestination)
        state.finish(denied, result: .failure(LioTaxiFailure.locationDenied))
        #expect(state.place == station && state.destinationUsesLocation && !state.needsNewDestination)
        state.begin(consent: nil, isCurrent: { true })
        let retry = try #require(state.pending)
        state.finish(denied, result: .success(fix))
        #expect(!state.needsNewDestination && state.destinationUsesLocation)
        state.finish(retry, result: .success(fix))
        #expect(state.place == fix && state.needsNewDestination && !state.destinationUsesLocation)
        state.chooseDestination()
        #expect(!state.needsNewDestination)
    }

    @Test func manualDestinationReplacingASwappedFixSurvivesEvenWithTheSameName() throws {
        var state = LioTaxiPickupState()
        state.begin(consent: nil, isCurrent: { true })
        let first = try #require(state.pending)
        state.finish(first, result: .success(fix))
        state.swap(with: station)
        state.chooseDestination()
        state.begin(consent: nil, isCurrent: { true })
        let refresh = try #require(state.pending)
        state.finish(refresh, result: .success(fix))
        #expect(!state.needsNewDestination && state.destinationAllowed)
    }
}

extension LioTaxiPickupStateTests {
    private func cancel(_ state: inout LioTaxiPickupState, background: Bool, candidates: [LioTaxiPlace]) {
        if background {
            _ = state.invalidateLocation(consent: nil, candidates: candidates)
        } else {
            state.cancelPending(candidates: candidates)
        }
    }

    @Test(arguments: [false, true])
    func cancellingRefreshPreservesManualPickupAndRejectsLateReplies(background: Bool) throws {
        var state = LioTaxiPickupState()
        state.choose(station)
        state.begin(consent: nil, isCurrent: { true })
        let read = try #require(state.pending)
        cancel(&state, background: background, candidates: [])
        #expect(state.pending == nil && !state.usesLocation)
        #expect(state.place == station)
        state.finish(read, result: .success(fix))
        #expect(state.place == station)
    }

    @Test(arguments: [false, true])
    func cancellingRefreshChecksCurrentSessionAndTrip(background: Bool) throws {
        @MainActor final class Binding {
            var current = true
        }
        let session = Binding(), trip = Binding()
        var stop = station
        stop.tripReference = .init(key: .init(session: UUID(), owner: nil, journeyID: nil, localStore: UUID(),
                                             tripID: "trip", version: 1, item: .stop("stop"))) { _ in trip.current }

        func cancelled(_ previous: LioTaxiPlace, candidates: [LioTaxiPlace],
                       retireSession: Bool = false, withdrawTrip: Bool = false) throws -> LioTaxiPickupState {
            var state = LioTaxiPickupState()
            state.choose(previous)
            state.begin(consent: nil, isCurrent: { session.current })
            let read = try #require(state.pending)
            if retireSession { session.current = false }
            if withdrawTrip { trip.current = false }
            cancel(&state, background: background, candidates: candidates)
            state.finish(read, result: .success(fix))
            return state
        }

        let valid = try cancelled(stop, candidates: [stop])
        #expect(valid.place?.sameSelection(as: stop) == true)
        #expect(try cancelled(stop, candidates: []).place == nil)
        #expect(try cancelled(stop, candidates: [stop], withdrawTrip: true).place == nil)
        #expect(try cancelled(station, candidates: [], retireSession: true).place == nil)
    }

    @Test(arguments: [false, true])
    func cancellingRefreshCannotRestoreAnEarlierGPSFix(background: Bool) throws {
        var state = LioTaxiPickupState()
        state.begin(consent: nil, isCurrent: { true })
        let first = try #require(state.pending)
        state.finish(first, result: .success(fix))
        state.begin(consent: nil, isCurrent: { true })
        let second = try #require(state.pending)
        cancel(&state, background: background, candidates: [])
        state.finish(second, result: .success(fix))
        #expect(state.place == nil && state.pending == nil)
    }
}

extension LioTaxiPickupStateTests {
    @Test(arguments: [false, true], [false, true])
    func withdrawingDuringRefreshKeepsOnlyLiveManualPickup(callbackFirst: Bool, regrant: Bool) throws {
        let consent = LioLocationConsent(store: nil, isCurrent: { true })
        try #require(consent.allow())
        var stop = station
        stop.tripReference = .init(key: .init(session: UUID(), owner: nil, journeyID: nil, localStore: UUID(),
                                             tripID: "trip", version: 1, item: .stop("stop"))) { _ in true }
        var state = LioTaxiPickupState()
        state.choose(stop)
        var requests = LioTaxiRequestState()
        requests.start(.estimate, route: .init(pickup: stop, destination: fix))
        let old = try #require(requests.current)
        state.begin(consent: consent, isCurrent: { true })
        requests.retire()
        let read = try #require(state.pending)
        consent.withdraw()
        if regrant { try #require(consent.allow()) }
        #expect(state.expired)
        if callbackFirst { state.finish(read, result: .success(fix), candidates: [stop]) }
        _ = state.invalidateLocation(consent: consent, candidates: [stop])
        state.finish(read, result: .success(fix), candidates: [stop])
        #expect(state.place?.sameSelection(as: stop) == true)
        #expect(state.pending == nil && !state.usesLocation)
        let endpoints = LioTaxiEndpoints(pickup: state.place, destination: fix, candidates: [stop])
        #expect(!endpoints.accepts(old, in: requests))
    }

    enum ManualSource: CaseIterable { case valid, removedStop, expiredTrip, retiredSession }

    @Test(arguments: ManualSource.allCases)
    func withdrawalChecksSourceBeforeRestoringManualPickup(_ source: ManualSource) throws {
        @MainActor final class Binding { var current = true }
        let session = Binding(), trip = Binding()
        let consent = LioLocationConsent(store: nil, isCurrent: { true })
        try #require(consent.allow())
        var place = station
        if source == .removedStop || source == .expiredTrip {
            place.tripReference = .init(key: .init(session: UUID(), owner: nil, journeyID: nil, localStore: UUID(),
                                                  tripID: "trip", version: 1, item: .stop("stop"))) { _ in trip.current }
        }
        var state = LioTaxiPickupState()
        state.choose(place)
        state.begin(consent: consent, isCurrent: { session.current })
        let read = try #require(state.pending)
        consent.withdraw()
        session.current = source != .retiredSession
        trip.current = source != .expiredTrip
        let candidates = source == .expiredTrip ? [place] : []
        state.finish(read, result: .failure(LioTaxiFailure.locationDenied), candidates: candidates)
        #expect(state.place == (source == .valid ? station : nil))
    }

    @Test func regrantCannotRestoreSwappedGPSOrCompleteANewerRefresh() throws {
        let consent = LioLocationConsent(store: nil, isCurrent: { true })
        try #require(consent.allow())
        var state = LioTaxiPickupState()
        state.begin(consent: consent, isCurrent: { true })
        let first = try #require(state.pending)
        state.finish(first, result: .success(fix))
        state.swap(with: station)
        state.begin(consent: consent, isCurrent: { true })
        let old = try #require(state.pending)
        consent.withdraw()
        try #require(consent.allow())
        #expect(!state.destinationAllowed)
        let clearDestination = state.invalidateLocation(consent: consent, candidates: [])
        #expect(clearDestination && state.place == station && !state.usesLocation)
        state.begin(consent: consent, isCurrent: { true })
        let fresh = try #require(state.pending)
        state.finish(old, result: .success(fix))
        #expect(state.pending?.id == fresh.id && state.place == nil)
        state.finish(fresh, result: .success(fix))
        #expect(state.place == fix && !state.destinationUsesLocation)
    }

    @Test func editingRetiresCompletedMatchesAndNotices() throws {
        var search = LioTaxiPickerSearch()
        search.text = "北京站"
        search.submit(city: .beijing, near: nil, english: false)
        let first = try #require(search.pending)
        search.finish(first, result: .success([station]), language: .chinese)
        #expect(search.matches == [station] && search.resultID == first.id)
        search.text = "故宫"
        #expect(search.matches.isEmpty && search.resultID == nil)
        search.submit(city: .beijing, near: nil, english: false)
        let second = try #require(search.pending)
        search.finish(second, result: .success([]), language: .chinese)
        #expect(search.notice?.text.contains("故宫") == true)
        search.text = "天坛"
        #expect(search.notice == nil)
        search.submit(city: .beijing, near: nil, english: false)
        let third = try #require(search.pending)
        search.finish(third, result: .failure(URLError(.timedOut)), language: .chinese)
        #expect(search.notice?.kind == .error)
        search.text = ""
        #expect(search.notice == nil)
    }

    @Test func editingRetiresInFlightSearchEvenWhenResubmittingSameWord() throws {
        var search = LioTaxiPickerSearch()
        search.text = "北京站"
        search.submit(city: .beijing, near: nil, english: false)
        let old = try #require(search.pending)
        search.text = "天坛"
        #expect(search.pending == nil)
        search.finish(old, result: .success([station]), language: .chinese)
        search.finish(old, result: .failure(URLError(.timedOut)), language: .chinese)
        #expect(search.matches.isEmpty && search.notice == nil)
        search.text = "北京站"
        search.submit(city: .beijing, near: nil, english: false)
        let current = try #require(search.pending)
        #expect(current.query == old.query && current.id != old.id)
        search.finish(old, result: .success([]), language: .chinese)
        search.finish(old, result: .failure(CancellationError()), language: .chinese)
        #expect(search.pending?.id == current.id && search.notice == nil)
        search.finish(current, result: .success([station]), language: .chinese)
        #expect(search.matches == [station] && search.resultID == current.id)
    }

    @Test func changingCityRetiresSameWordAndSessionCancellationAllowsRetry() throws {
        var search = LioTaxiPickerSearch()
        search.text = "Museum"
        search.submit(city: .beijing, near: nil, english: true)
        let old = try #require(search.pending)
        search.clear()
        search.submit(city: .shanghai, near: nil, english: true)
        let current = try #require(search.pending)
        search.finish(old, result: .success([station]), language: .english)
        #expect(search.matches.isEmpty && search.pending?.query.city == .shanghai)
        search.finish(current, result: .failure(CancellationError()), language: .english)
        #expect(search.pending == nil && search.notice == nil)
        search.submit(city: .shanghai, near: nil, english: true)
        let retry = try #require(search.pending)
        search.finish(retry, result: .success([]), language: .english)
        #expect(search.notice?.text.contains("Shanghai") == true)
    }
}
