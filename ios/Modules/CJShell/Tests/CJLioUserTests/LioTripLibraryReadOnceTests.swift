import Testing
@testable import CJLioUser

/// #2468: on iOS 27 opening a trip from Chat a second time built the trip page twice, and each copy read the same trip
/// from the server. A read already under way is shared; a later read goes to the server again.
@MainActor struct LioTripLibraryReadOnceTests {
    /// Counts the server reads and holds each one open until `release()`.
    @MainActor private final class Server {
        var reads: [String] = []
        private var waiting: [CheckedContinuation<Void, Never>] = []

        func read(_ tripID: String) async throws -> LioTripLibrary.Record? {
            reads.append(tripID)
            await withCheckedContinuation { waiting.append($0) }
            try Task.checkCancellation()
            return nil
        }

        func release() {
            let all = waiting
            waiting = []
            all.forEach { $0.resume() }
        }
    }

    private static func library(_ server: Server) -> LioTripLibrary {
        LioTripLibrary(entries: { [] }, record: { try await server.read($0) })
    }

    /// Lets the tasks started so far reach their first suspension.
    private static func settle() async {
        for _ in 0..<20 { await Task.yield() }
    }

    @Test func twoPagesReadingTheSameTripAtOnceAskTheServerOnce() async throws {
        let server = Server()
        let library = Self.library(server)
        let first = Task { try await library.detail("trip-a") }
        let second = Task { try await library.detail("trip-a") }
        await Self.settle()
        #expect(server.reads == ["trip-a"])
        server.release()
        _ = try await first.value
        _ = try await second.value
        #expect(server.reads == ["trip-a"])
    }

    @Test func differentTripsAreReadSeparately() async throws {
        let server = Server()
        let library = Self.library(server)
        let first = Task { try await library.detail("trip-a") }
        let second = Task { try await library.detail("trip-b") }
        await Self.settle()
        #expect(server.reads.sorted() == ["trip-a", "trip-b"])
        server.release()
        _ = try await first.value
        _ = try await second.value
    }

    @Test func aReadAfterTheLastOneEndedGoesToTheServerAgain() async throws {
        let server = Server()
        let library = Self.library(server)
        let first = Task { try await library.detail("trip-a") }
        await Self.settle()
        server.release()
        _ = try await first.value
        let second = Task { try await library.detail("trip-a") }
        await Self.settle()
        server.release()
        _ = try await second.value
        #expect(server.reads == ["trip-a", "trip-a"])
    }

    @Test func onePageLeavingDoesNotStopTheReadTheOtherStillWaitsFor() async throws {
        let server = Server()
        let library = Self.library(server)
        let leaving = Task { try await library.detail("trip-a") }
        let staying = Task { try await library.detail("trip-a") }
        await Self.settle()
        leaving.cancel()
        await Self.settle()
        server.release()
        _ = try await staying.value
        #expect(server.reads == ["trip-a"])
    }

    @Test func theLastPageLeavingStopsTheRead() async throws {
        let server = Server()
        let library = Self.library(server)
        let leaving = Task { try await library.detail("trip-a") }
        await Self.settle()
        leaving.cancel()
        await Self.settle()
        server.release()
        await #expect(throws: CancellationError.self) { try await leaving.value }
        // The next page reads afresh rather than joining the stopped read.
        let next = Task { try await library.detail("trip-a") }
        await Self.settle()
        server.release()
        _ = try await next.value
        #expect(server.reads == ["trip-a", "trip-a"])
    }
}
