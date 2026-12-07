#if os(iOS)
import SwiftUI
import UIKit

/// The tabs (#1724; floating bar 2026-12-07): Trip, Tools (when the build shows it), Me and Ask Lio. It owns nothing
/// but the tabs; the chat, the trip pages and the tool pages are passed in, and `router` says which tab is selected.
/// The router is put in the environment, so any page can open a tool with `LioRouter.open(_:)`.
///
/// The system tab bar is hidden; `LioFloatingTabBar` floats over the pages instead, partly over the home-indicator
/// area. The pages' bottom safe area ends at the bar's top edge, so lists and the chat composer stay above it.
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
    @State private var keyboardShown = false
    /// The bottom safe area without the keyboard: the home indicator's height, or 0 on Touch ID phones.
    @State private var homeInset: CGFloat = 0
    /// The window's bottom edge in global coordinates, for `lioTabBarTop`.
    @State private var screenBottom: CGFloat = 0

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
            router.tab = .chat
        }
    }

    private var barShown: Bool { !keyboardShown && !visibility.hidden }

    /// Screen bottom to the bar's bottom edge.
    private var barBottom: CGFloat {
        homeInset > 0 ? max(homeInset - LioGlassMetrics.tabIntoHomeArea, 8) : LioGlassMetrics.composerToTabs
    }

    /// How far above the safe area's bottom the bar's top edge is: the pages' extra bottom inset.
    private var reservedHeight: CGFloat {
        max(LioGlassMetrics.tabHeight + barBottom - homeInset, 0)
    }

    /// One tab's page: no system bar, and a bottom safe area that ends at the floating bar's top edge.
    /// Every tab sits on the Ask Lio background (Ask Lio since 2026-12-07, the others since JT 2026-12-08). It is drawn here,
    /// under the reserved band too, so nothing blank shows behind the bar; the pages' own backgrounds
    /// (`lioPageCanvas`, `lioPage`) draw the same picture because `lioAskLioCanvas` is on.
    private func page<Content: View>(_ content: Content) -> some View {
        content
            .toolbar(.hidden, for: .tabBar)
            .safeAreaInset(edge: .bottom, spacing: 0) {
                Color.clear
                    .frame(height: barShown ? reservedHeight : 0)
                    .allowsHitTesting(false)
                    .accessibilityHidden(true)
            }
            .background { LioAskLioBackground().ignoresSafeArea() }
            .environment(\.lioAskLioCanvas, true)
            .environment(\.lioTabBarTop, barShown && screenBottom > 0
                         ? screenBottom - LioGlassMetrics.tabHeight - barBottom : nil)
    }

    var body: some View {
        TabView(selection: $router.tab) {
            page(chat)
                .tag(LioTab.chat)
            page(trips.environment(\.lioTripCanvasDraft, tripDraftAction))
                .tag(LioTab.trips)
            if let tools {
                page(tools)
                    .tag(LioTab.tools)
            }
            // #1452: Memory moves into Me, together with the settings and account rows from the chat menu.
            page(me)
                .tag(LioTab.me)
        }
        .background {
            GeometryReader { proxy in
                Color.clear
                    .onAppear { homeInset = proxy.safeAreaInsets.bottom }
                    .onChange(of: proxy.safeAreaInsets.bottom) { _, inset in homeInset = inset }
                    .onChange(of: proxy.frame(in: .global).maxY + proxy.safeAreaInsets.bottom, initial: true) { _, bottom in
                        screenBottom = bottom
                    }
            }
            .ignoresSafeArea(.keyboard)
            .accessibilityHidden(true)
        }
        // The reader reaches the screen's bottom edge, so the bar can sit partly over the home-indicator area.
        .overlay {
            GeometryReader { proxy in
                VStack(spacing: 0) {
                    Spacer(minLength: 0)
                    if barShown {
                        LioTabBarHost(language: language, toolsShown: tools != nil, selection: $router.tab)
                            .frame(maxWidth: LioGlassMetrics.maxBarWidth)
                            .frame(height: LioGlassMetrics.tabHeight)
                            .padding(.horizontal, LioGlassMetrics.edge)
                            .padding(.bottom, barBottom)
                            .transition(.opacity)
                    }
                }
                .frame(width: proxy.size.width, height: proxy.size.height)
            }
            .ignoresSafeArea(.container, edges: .bottom)
            .ignoresSafeArea(.keyboard)
        }
        .onReceive(NotificationCenter.default.publisher(for: UIResponder.keyboardWillShowNotification)) { _ in
            keyboardShown = true
        }
        .onReceive(NotificationCenter.default.publisher(for: UIResponder.keyboardWillHideNotification)) { _ in
            keyboardShown = false
        }
        .environment(\.lioTabBarVisibility, visibility)
        .environment(router)
    }
}
#endif
