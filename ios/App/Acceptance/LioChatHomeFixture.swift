#if DEBUG && G2C_LIO_APP && targetEnvironment(simulator)
private struct LioChatHomeFixture: View {
    let language: LioLanguage
    @State private var store: LioTripHomeStore?
    @State private var ready = false
    @State private var unavailable = false
    @State private var sample = LioChatHomeSample()
    private let arguments = ProcessInfo.processInfo.arguments

    var body: some View {
        if ready {
            let sample = sample
            LioHome(language: language, service: LioService { _ in
                AsyncStream { output in
                    Task {
                        await sample.sent()
                        output.yield(.text("A synthetic reply."))
                        output.yield(.finished)
                        output.finish()
                    }
                }
            }, isDemo: true, tripHomeStore: store) {
                LioChatHomeSendCount(sample: sample)
            }
            .environment(\.lioChatHomeEnabled, arguments.contains("--lio-chat-home-redesign"))
        } else if unavailable {
            Text("Sample unavailable").accessibilityIdentifier("fixture.failed")
        } else {
            ProgressView().task {
                do {
                    if arguments.contains("--lio-chat-home-current-trip") {
                        let folder = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
                        let seeded = LioTripHomeStore(directory: folder, isCurrent: { true })
                        let arrival = LioTripDay(date: .now).adding(days: 4)
                        let profile = LioTripProfile(arrival: arrival, stayDays: 3, cityID: "shanghai", startedAt: .now)
                        try seeded.save(.init(profile: profile))
                        store = seeded
                    }
                    ready = true
                } catch {
                    unavailable = true
                }
            }
        }
    }
}

private actor LioChatHomeSample {
    private(set) var count = 0

    func sent() { count += 1 }
}

private struct LioChatHomeSendCount: View {
    let sample: LioChatHomeSample
    @State private var count = "–"

    var body: some View {
        Text(count)
            .accessibilityIdentifier("fixture.chat-home.sent")
            .task { count = String(await sample.count) }
    }
}
#endif
