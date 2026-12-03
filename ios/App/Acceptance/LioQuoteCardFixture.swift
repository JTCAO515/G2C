// Generated Debug simulator target only. Both the conversation and the copied image are synthetic.
#if DEBUG && G2C_LIO_APP && targetEnvironment(simulator)
import UIKit

private struct LioQuoteCardFixture: View {
    let language: LioLanguage
    private let arguments = ProcessInfo.processInfo.arguments

    var body: some View {
        let partial = arguments.contains("--lio-quote-streaming")
        let failure = arguments.contains("--lio-quote-failed")
        let language = language
        LioHome(language: language, service: LioService { _ in
            AsyncStream { stream in
                let short = language.text("Start with a short walk by the river.", "先去河边走一小段。")
                stream.yield(.text(short))
                if partial {
                    // Withhold completion for this fixture's lifetime, so the test can inspect a real pending answer.
                    let keepOpen = Task {
                        do { try await Task.sleep(for: .seconds(120)) }
                        catch is CancellationError { return }
                        catch { preconditionFailure("Unexpected fixture clock failure: \(error)") }
                        stream.finish()
                    }
                    stream.onTermination = { _ in keepOpen.cancel() }
                } else if failure {
                    stream.yield(.failed(.unfinished))
                    stream.finish()
                } else {
                    stream.yield(.text(language.text(
                        "\n\n**Morning:** Take the path along the water, then stop for tea near the old bridge. " +
                        "The shady streets are good for a slow walk. Find a quiet bench before lunch and watch the boats pass. " +
                        "In the afternoon, leave time to explore the small shops on your way back. Take the metro if it rains.",
                        "\n\n**早上：**沿着河边走，在老桥旁找个地方喝茶。可以穿过树荫下的小街，中午前在长椅上坐一会儿，看看河上的船。下午留一点时间逛小店。下雨时可以坐地铁回去。"
                    )))
                    stream.yield(.finished)
                    stream.finish()
                }
            }
        }, isDemo: true) {
            LioQuoteCardFixtureCapture()
        }
        .environment(\.lioQuoteCardEnabled, arguments.contains("--lio-quote-redesign"))
    }
}

private struct LioQuoteCardFixtureCapture: View {
    @Environment(\.colorScheme) private var scheme
    @State private var result = "Ready"

    var body: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
            Button("Capture copied quote image", action: capture)
                .accessibilityIdentifier("fixture.quote.capture")
            Text(result).accessibilityIdentifier("fixture.quote.capture-result")
        }
    }

    private func capture() {
        guard let image = UIPasteboard.general.image, let bitmap = image.cgImage,
              let png = image.pngData() else {
            result = "No image copied"
            return
        }

        do {
            let folder = URL.documentsDirectory.appendingPathComponent("LioQuoteAcceptance-__QUOTE_OUTPUT_TOKEN__", isDirectory: true)
            try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
            let mode = scheme == .dark ? "dark" : "light"
            try png.write(to: folder.appendingPathComponent("quote-\(mode).png"), options: .atomic)
            result = "\(bitmap.width)×\(bitmap.height)"
        } catch {
            result = "Could not save the copied image"
        }
    }
}
#endif
