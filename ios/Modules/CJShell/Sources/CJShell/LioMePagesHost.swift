#if os(iOS)
import CJLioUser
import SwiftUI

public extension View {
    /// Gives the rebuilt Me page (#2672) the host's settings rows, account actions and, when the account has one,
    /// its memory host. The page itself decides whether it shows (`G2CMeUnderstandingEnabled`).
    func lioMePages<General: View, About: View>(
        memory host: TypedMemoryContainerHost?, language: ShellLanguage,
        deletion: AnyView?, signOut: @escaping @MainActor () -> Void,
        profile: LioMeProfileSource? = nil,
        @ViewBuilder general: () -> General, @ViewBuilder about: () -> About
    ) -> some View {
        modifier(LioMePagesHost(host: host, language: language, deletion: deletion, signOut: signOut, profile: profile,
                                general: AnyView(general()), about: AnyView(about())))
    }
}

private struct LioMePagesHost: ViewModifier {
    let host: TypedMemoryContainerHost?
    let language: ShellLanguage
    let deletion: AnyView?
    let signOut: @MainActor () -> Void
    let profile: LioMeProfileSource?
    let general: AnyView
    let about: AnyView
    /// One controller per memory host: a new session brings a new host and with it a new controller.
    @State private var cache = Cache()

    @MainActor private final class Cache {
        private var id: UUID?
        private var controller: LioUnderstandingMemoryController?
        var language: ShellLanguage = .english

        func controller(for host: TypedMemoryContainerHost) -> LioUnderstandingMemoryController {
            if let controller, id == host.id { return controller }
            let made = LioUnderstandingMemoryController(host: host) { [weak self] in self?.language ?? .english }
            id = host.id
            controller = made
            return made
        }
    }

    func body(content: Content) -> some View {
        content.lioMePages(pages)
    }

    private var pages: LioMePages {
        cache.language = language
        let host = host, language = language
        let deletionPage: (@MainActor () -> AnyView?)? = host.flatMap { host in
            guard host.erasurePresentation != nil else { return nil }
            return {
                guard let model = host.erasurePresentation, let id = model.entry?.itemID else { return nil }
                return AnyView(LioMemoryDeletionView(host: host, model: model, route: .memory(Data(id.utf8)),
                                                     language: language) {})
            }
        }
        return LioMePages(deletion: deletion, signOut: signOut, profile: profile,
                          memory: host.map(cache.controller(for:)), memoryDeletion: deletionPage,
                          general: { general }, about: { about })
    }
}
#endif
