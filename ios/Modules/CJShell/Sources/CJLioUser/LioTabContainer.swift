#if os(iOS)
import SwiftUI
import UIKit

/// The tabs (#1724; floating bar 2026-12-07; Wave 1 order): Trips, Toolkit (when the build shows it), Me and Lio. It owns nothing
/// but the tabs; the chat, the trip pages and the tool pages are passed in, and `router` says which tab is selected.
/// The router is put in the environment, so any page can open a tool with `LioRouter.open(_:)`.
///
/// The system tab bar is hidden; `LioFloatingTabBar` floats over the pages instead, partly over the home-indicator
/// area. Every page's bottom safe area ends 12pt above the bar's top edge (`LioTabBarReservation`), so lists, bottom
/// action bars and the chat composer stay clear of it, on the tabs' root pages and on the pages pushed onto them.
/// The bar steps aside while the keyboard is up and while a page asks for the whole screen (`lioHidesTabBar`).
struct LioTabContainer<Chat: View, Trips: View, Tools: View, Me: View>: View {
    let language: LioLanguage
    @Bindable var router: LioRouter
    let chat: Chat
    let trips: Trips
    let tools: Tools?
    let me: Me
    private let prefillTripDraft: (@MainActor (String) -> Void)?
    @State private var visibility = LioTabBarVisibility()
    @State private var backgroundPlayback = LioBackgroundPlaybackController()
    @State private var keyboardShown = false
    /// The bottom safe area without the keyboard: the home indicator's height, or 0 on Touch ID phones.
    @State private var homeInset: CGFloat = 0
    /// Counts taps on the tab that is already selected; each one returns that tab to its root page.
    @State private var reselection = LioTabReselection()
    /// Build 109 zero-auth / zero-network / zero-LLM offline static emergency card accessible from any tab.
    @State private var showsOfflineEmergencyCard = false
    @State private var offlineEmergencyActionID = UUID()

    init(language: LioLanguage, router: LioRouter, prefillTripDraft: (@MainActor (String) -> Void)? = nil,
         @ViewBuilder chat: () -> Chat, @ViewBuilder trips: () -> Trips,
         @ViewBuilder tools: () -> Tools, @ViewBuilder me: () -> Me) {
        self.language = language
        self.router = router
        self.prefillTripDraft = prefillTripDraft
        self.chat = chat()
        self.trips = trips()
        self.tools = router.toolsShown ? tools() : nil
        self.me = me()
    }

    private var tripDraftAction: (@MainActor (String) -> Void)? {
        guard let prefillTripDraft else { return nil }
        return { prefix in
            prefillTripDraft(prefix)
            withTransaction(LioFloatingTabBarMotion.instantTabTransaction()) {
                router.tab = .chat
            }
        }
    }

    /// Binding for `TabView(selection:)` that disables animations on tab changes so page swaps happen immediately.
    private var tabSelectionBinding: Binding<LioTab> {
        Binding(
            get: { router.tab },
            set: { newTab in
                guard router.tab != newTab else { return }
                withTransaction(LioFloatingTabBarMotion.instantTabTransaction()) {
                    router.tab = newTab
                }
            }
        )
    }

    private var barShown: Bool { !keyboardShown && !visibility.hidden }

    /// Screen bottom to the bar's bottom edge.
    private var barBottom: CGFloat {
        homeInset > 0 ? max(homeInset - LioGlassMetrics.tabIntoHomeArea, 8) : LioGlassMetrics.composerToTabs
    }

    /// The pages' extra bottom inset: from the safe area's bottom up to 12pt above the bar's top edge, the same gap
    /// the composer keeps, so the last line of a page never touches the glass.
    private var reservedHeight: CGFloat {
        max(LioGlassMetrics.tabHeight + barBottom - homeInset, 0) + LioGlassMetrics.composerToTabs
    }

    /// One tab's page: no system bar, and a bottom safe area that ends above the floating bar.
    /// All tabs share the single root `LioAskLioBackground` mounted behind `TabView` (no per-tab duplicates).
    private func page<Content: View>(_ content: Content, _ tab: LioTab) -> some View {
        content
            .toolbar(.hidden, for: .tabBar)
            .background {
                LioTabBarReservation(bottom: barShown ? reservedHeight : 0,
                                     reselected: reselection.tab == tab ? reselection.count : 0)
                    .accessibilityHidden(true)
            }
    }

    var body: some View {
        ZStack {
            // Single root background for the entire tab app: never duplicated per tab or per page.
            LioAskLioBackground()
                .ignoresSafeArea()
            TabView(selection: tabSelectionBinding) {
                page(chat, .chat)
                    .tag(LioTab.chat)
                page(trips.environment(\.lioTripCanvasDraft, tripDraftAction), .trips)
                    .tag(LioTab.trips)
                if let tools {
                    page(tools, .tools)
                        .tag(LioTab.tools)
                }
                // #1452: Memory moves into Me, together with the settings and account rows from the chat menu.
                page(me, .me)
                    .tag(LioTab.me)
            }
        }
        .background {
            GeometryReader { proxy in
                Color.clear
                    .onAppear { homeInset = proxy.safeAreaInsets.bottom }
                    .onChange(of: proxy.safeAreaInsets.bottom) { _, inset in homeInset = inset }
            }
            .ignoresSafeArea(.keyboard)
            .accessibilityHidden(true)
        }
        // Keep `LioTabBarHost` permanently mounted so keyboard show/hide never tears down and rebuilds
        // its `UIHostingController`; hide cleanly with opacity, hit-testing, and accessibility gating.
        .overlay {
            VStack(spacing: 0) {
                Spacer(minLength: 0)
                LioTabBarHost(router: router, language: language, toolsShown: tools != nil,
                              isVisible: barShown,
                              reselect: { tab in
                                  router.reselect(tab)
                                  reselection.request(tab)
                              })
                    .frame(maxWidth: LioGlassMetrics.maxBarWidth)
                    .frame(height: LioGlassMetrics.tabHeight)
                    .padding(.horizontal, LioGlassMetrics.edge)
                    .padding(.bottom, barBottom)
                    .opacity(barShown ? 1 : 0)
                    .allowsHitTesting(barShown)
                    .accessibilityHidden(!barShown)
            }
            .frame(maxWidth: .infinity, maxHeight: .infinity)
            .ignoresSafeArea(.container, edges: .bottom)
            .ignoresSafeArea(.keyboard)
        }
        .onReceive(NotificationCenter.default.publisher(for: UIResponder.keyboardWillShowNotification)) { _ in
            // Guard against repeated keyboard frame/IME-candidate notifications during typing.
            if !keyboardShown { keyboardShown = true }
            backgroundPlayback.setTyping(true)
        }
        .onReceive(NotificationCenter.default.publisher(for: UIResponder.keyboardWillHideNotification)) { _ in
            if keyboardShown { keyboardShown = false }
            backgroundPlayback.setTyping(false)
        }
        .sheet(isPresented: $showsOfflineEmergencyCard) {
            LioV4OfflineEmergencyCardView(language: language)
        }
        .environment(\.lioAskLioCanvas, true)
        .environment(\.lioBackgroundPlayback, backgroundPlayback)
        .environment(\.lioTabBarVisibility, visibility)
        .environment(
            \.lioOpenOfflineEmergencyCard,
            LioOpenOfflineEmergencyAction(id: offlineEmergencyActionID) {
                showsOfflineEmergencyCard = true
            }
        )
        .environment(router)
    }
}

/// Taps on the already selected tab. The system tab bar returned the tab to its root page; the floating bar asks each
/// tab's `LioTabBarReservation` to do the same.
@Observable final class LioTabReselection {
    private(set) var tab: LioTab?
    private(set) var count = 0

    func request(_ tab: LioTab) {
        self.tab = tab
        count += 1
    }
}

/// Reserves the band above the floating bar in the tab's own view controller (`additionalSafeAreaInsets`), so every page
/// in the tab ends above the bar: the root page and the pages pushed onto its NavigationStack, with their bottom action
/// bars. A SwiftUI `safeAreaInset` on the tab reached only the root page. Sheets and full-screen pages are presented, not
/// children of the tab, so they keep their own safe area; the bar is under them anyway.
/// It also returns the tab to its root page when its selected tab is tapped again.
struct LioTabBarReservation: UIViewControllerRepresentable {
    let bottom: CGFloat
    /// The reselection count when this tab was the last one tapped again, else 0. It is read in the container's body, so
    /// a tap on the selected tab always updates this view; a rising count is a new tap.
    let reselected: Int

    func makeUIViewController(context: Context) -> Controller {
        let controller = Controller()
        // A page built again (the tools tab shown or hidden) takes the taps so far as handled.
        controller.handledReselection = reselected
        return controller
    }

    func updateUIViewController(_ controller: Controller, context: Context) {
        controller.bottom = bottom
        if reselected > controller.handledReselection {
            controller.handledReselection = reselected
            controller.popToRoot()
        }
    }

    final class Controller: UIViewController {
        var bottom: CGFloat = 0 { didSet { if oldValue != bottom { apply() } } }
        var handledReselection = 0
        private weak var lastClearedRoot: UIViewController?
        private weak var lastClearedSuperview: UIView?

        override func loadView() {
            view = UIView()
            view.isUserInteractionEnabled = false
            view.backgroundColor = .clear
        }

        override func didMove(toParent parent: UIViewController?) {
            super.didMove(toParent: parent)
            lastClearedRoot = nil
            apply()
        }

        override func viewWillAppear(_ animated: Bool) {
            super.viewWillAppear(animated)
            apply()
        }

        /// The controller the tab bar controller holds for this tab: its safe area reaches every page in the tab.
        private var tabRoot: UIViewController? {
            var current = parent
            while let controller = current {
                if controller.parent is UITabBarController { return controller }
                current = controller.parent
            }
            return nil
        }

        private func apply() {
            guard let root = tabRoot else { return }
            if root.additionalSafeAreaInsets.bottom != bottom {
                root.additionalSafeAreaInsets.bottom = bottom
            }
            if lastClearedRoot !== root || lastClearedSuperview !== view.superview {
                lastClearedRoot = root
                lastClearedSuperview = view.superview
                clearContainerBackgrounds(from: root)
            }
        }

        /// Keeps the tab's hosting chain transparent so the single root `LioAskLioBackground` behind
        /// `TabView` shows through without duplicating animated canvases per tab.
        private func clearContainerBackgrounds(from root: UIViewController) {
            if let tabController = root.parent as? UITabBarController {
                if tabController.view.backgroundColor != .clear {
                    tabController.view.backgroundColor = .clear
                }
                if tabController.view.isOpaque {
                    tabController.view.isOpaque = false
                }
            }
            var node: UIView? = view.superview
            while let current = node {
                if current.backgroundColor != .clear {
                    current.backgroundColor = .clear
                }
                if current.isOpaque {
                    current.isOpaque = false
                }
                if current === root.parent?.view { break }
                node = current.superview
            }
            if root.view.backgroundColor != .clear {
                root.view.backgroundColor = .clear
            }
            if root.view.isOpaque {
                root.view.isOpaque = false
            }
        }

        func popToRoot() {
            guard let root = tabRoot else { return }
            var queue = [root]
            while !queue.isEmpty {
                let controller = queue.removeFirst()
                if let navigation = controller as? UINavigationController {
                    if navigation.viewControllers.count > 1 { navigation.popToRootViewController(animated: true) }
                    return
                }
                queue.append(contentsOf: controller.children)
            }
        }
    }
}
#endif
