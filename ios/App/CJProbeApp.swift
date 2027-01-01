import SwiftUI
import CJShell
#if G2C_LIO_APP
import CJLioUser
import CJRunClient
#endif
#if DEBUG && G2C_LIO_APP && targetEnvironment(simulator)
import CJTripClient
import UserNotifications
#endif

/// The native product uses Lio. Development profiles keep their existing shell.
///
/// The scene's content factory is called by SwiftUI's `LazyView`, which on iOS 27 may run it on the
/// `com.apple.SwiftUI.AsyncRenderer` thread. A closure written inside this `@MainActor` `App.body` is
/// inferred `@MainActor`, and Swift 6 traps at its entry when that happens off the main thread.
/// So the factory is a `@Sendable` function reference with no isolation, which only builds an empty
/// entry view. The state and the whole view tree live in `CJProbeRoot`, created from the entry view's
/// `body`, which SwiftUI always evaluates on the main thread.
@main
struct CJProbeApp: App {
    private static let makeEntry: @Sendable () -> CJProbeRootEntry = CJProbeRootEntry.init

    #if G2C_LIO_APP && os(iOS)
    /// A-8 (#2852): the notification delegate is set before launch finishes, so a reminder tapped while the app is
    /// not running still reaches it (set later, iOS drops that tap).
    /// B110-5: start StoreKit 2 Transaction.updates observation at launch so Ask-to-Buy/renewals/revocations are never missed.
    init() {
        LioReminderPresentation.install()
        // EX-04 / RT-10: only observe StoreKit 2 transactions when the Trip Pass store is enabled in this build.
        if LioAppStoreReleaseFeature.showsTripPassStore() {
            Task { @MainActor in
                LioTripPassStore.shared.startObservingTransactions()
            }
        }
    }
    #endif

    var body: some Scene { WindowGroup(content: Self.makeEntry) }
}

struct CJProbeRootEntry: View {
    nonisolated init() {}

    var body: some View { CJProbeRoot() }
}

#if G2C_DEMO_BETA || G2C_APP_STORE_RELEASE
private struct BetaSignOutRecovery: View {
    let language: ShellLanguage
    let issue: DevelopmentAccountHost.SignOutIssue
    let retry: () -> Void

    var body: some View {
        ScrollView {
            VStack(spacing: LioTheme.Spacing.lg) {
                if issue == .unconfirmed {
                    Text(language.text("Sign-out incomplete. Try again.", "退出未完成，请重试"))
                        .font(.title2.bold())
                    Text(language.text("If you reopen the app before sign-out finishes, your previous account may be restored.",
                                       "退出成功前，重新打开 App 仍可能恢复之前的账号"))
                } else {
                    Text(language.text("Device cleanup incomplete", "本机清理未完成"))
                        .font(.title2.bold())
                    Text(language.text("Your previous sign-in is blocked. Try again to finish clearing this device.",
                                       "已阻止恢复之前的账号，请重试以完成本机清理。"))
                }
                Button(language.text("Try again", "重试"), action: retry)
                    .buttonStyle(.borderedProminent)
                    .accessibilityIdentifier("lio.signout.retry")
            }
            .multilineTextAlignment(.center)
            .frame(maxWidth: 420)
            .padding(.horizontal, 24)
            .padding(.top, 96)
            .padding(.bottom, 32)
            .frame(maxWidth: .infinity)
        }
        .scrollBounceBehavior(.basedOnSize)
        .lioEmergencySupportFallback(language: language.lio, enabled: true)
        .lioScenePrivacy()
    }
}
#endif

struct CJProbeRoot: View {
    @State private var shell: ShellState
    #if G2C_LIO_APP
    @AppStorage(LioAppearance.preferenceKey) private var appearance = LioAppearance.system
    #endif
    #if G2C_DEMO_BETA || G2C_APP_STORE_RELEASE
    @Environment(\.scenePhase) private var betaPhase
    @State private var demo: DevelopmentAccountRoot?
    @State private var launchFailed = false
    #if os(iOS)
    @State private var liveActivityController = LioJourneyLiveActivityController(
        runtime: LioSystemLiveActivityRuntime(),
        isFeatureEnabled: {
            Bundle.main.object(forInfoDictionaryKey: "G2CLiveActivityEnabled") as? String == "YES"
        }
    )
    #endif

    private func openBeta() {
        guard demo == nil, betaPhase == .active, UIApplication.shared.isProtectedDataAvailable else { return }
        do {
            let root = try DevelopmentAccountRoot(demo: shell)
            try root.restoreAtLaunch()
            demo = root
        } catch {
            launchFailed = true
        }
    }
    #endif
    #if DEBUG && (targetEnvironment(simulator) || (os(iOS) && G2C_M4_DEVICE_ACCEPTANCE))
    @State private var development: DevelopmentTripHost?
    @State private var developmentAccounts: DevelopmentAccountRoot?
    @State private var developmentFailed = false
    @Environment(\.scenePhase) private var scenePhase
    #endif

    #if DEBUG && targetEnvironment(simulator) && G2C_LIO_APP
    private let localMedicalCardPreview = Self.makeMedicalCardPreview()
    private let travelProfilePreview = LioTravelProfilePreview.make()
    #endif

    init() {
        #if G2C_LIO_APP
        LioRedesignFont.register()
        #endif
        #if G2C_DEMO_BETA || G2C_APP_STORE_RELEASE
        let interrupted = DevelopmentAccountRoot.interruptedSignOut
        let shell = interrupted?.interruptedShell ?? ShellState()
        _demo = State(initialValue: interrupted)
        #else
        let shell = ShellState()
        #endif
        _shell = State(initialValue: shell)
        #if DEBUG && (targetEnvironment(simulator) || (os(iOS) && G2C_M4_DEVICE_ACCEPTANCE))
        do {
            let environment = ProcessInfo.processInfo.environment
            #if os(iOS) && !targetEnvironment(simulator) && G2C_M4_DEVICE_ACCEPTANCE
            if environment["G2C_M4_DISCARD_ACCOUNTS_FILE"] == "1" {
                try DevelopmentAccountInput.discardStaged()
            }
            #endif
            if environment["G2C_DEV_ACCOUNT_MODE"] != nil {
                _developmentAccounts = State(initialValue: try DevelopmentAccountRoot(environment: environment, shell: shell))
                _development = State(initialValue: nil)
            } else {
                let host = try DevelopmentSessionConfiguration.read(environment)
                    .map { try DevelopmentTripHost(configuration: $0, shell: shell) }
                _development = State(initialValue: host)
                _developmentAccounts = State(initialValue: nil)
            }
        } catch {
            _development = State(initialValue: nil)
            _developmentAccounts = State(initialValue: nil)
            _developmentFailed = State(initialValue: true)
        }
        #endif
    }

    // The nesting below keeps the layout the acceptance scripts patch by exact text.
    var body: some View {
        Group {
            Group {
                #if G2C_DEMO_BETA || G2C_APP_STORE_RELEASE
                if let demo {
                    if let issue = demo.signOutIssue {
                        BetaSignOutRecovery(language: shell.language, issue: issue) {
                            demo.retrySignOut()
                            #if os(iOS)
                            LioTravelProfileSource.invalidateMemoryCache()
                            LioLiveActivityRoute.shared.clear()
                            LioVisaStayCountdownStore.clear()
                            if demo.signOutIssue == nil {
                                liveActivityController.invalidateAndCancelPending()
                                Task { await liveActivityController.handleSignOut() }
                            }
                            #endif
                        }
                        #if os(iOS)
                        .task {
                            LioTravelProfileSource.invalidateMemoryCache()
                            LioLiveActivityRoute.shared.clear()
                            LioVisaStayCountdownStore.clear()
                            liveActivityController.invalidateAndCancelPending()
                            await liveActivityController.handleSignOut()
                        }
                        #endif
                    } else {
                        DemoBetaRootView(shell: shell, root: demo)
                    }
                } else {
                    VStack {
                        if launchFailed {
                            Text(shell.language.text("Lio is temporarily unavailable.", "暂时打不开 Lio。"))
                            Button(shell.language.text("Try again", "重试"), action: openBeta)
                                .accessibilityIdentifier("lio.launch.retry")
                        } else {
                            ProgressView()
                        }
                    }
                    .frame(maxWidth: .infinity, maxHeight: .infinity)
                    .lioEmergencySupportFallback(language: shell.language.lio, enabled: true)
                    .onChange(of: betaPhase, initial: true) { _, _ in openBeta() }
                    .onReceive(NotificationCenter.default.publisher(for: UIApplication.protectedDataDidBecomeAvailableNotification)) { _ in
                        openBeta()
                    }
                }
                #elseif DEBUG && (targetEnvironment(simulator) || (os(iOS) && G2C_M4_DEVICE_ACCEPTANCE))
                #if targetEnvironment(simulator)
                #if G2C_LIO_APP
                if canPreviewLio, ProcessInfo.processInfo.arguments.contains("--lio-profile-setup-preview") {
                    // #1883: one setup step with made-up values and no server.
                    LioProfileSetupPreview(language: shell.language.lio)
                } else if canPreviewLio, ProcessInfo.processInfo.arguments.contains("--lio-trip-change-canvas-preview") {
                    // U-4 (#2839): the trip page with a change card and the stop it moves marked.
                    LioTripChangePreview.canvas(language: shell.language.lio)
                } else if canPreviewLio, ProcessInfo.processInfo.arguments.contains("--lio-trip-change-preview") {
                    // U-4 (#2839): the change card on its own, with a made-up proposal.
                    LioTripChangePreview(language: shell.language.lio)
                } else if canPreviewLio, ProcessInfo.processInfo.arguments.contains("--lio-rd-gallery") {
                    if ProcessInfo.processInfo.arguments.contains("--lio-rd-gallery-typeface") {
                        LioRedesignTypefaceGallery(language: shell.language.lio)
                    } else {
                        LioRedesignGallery(language: shell.language.lio)
                    }
                } else if canPreviewLio, ProcessInfo.processInfo.arguments.contains("--lio-onboarding-preview") {
                    LioOnboardingPreview(shell: shell)
                        .lioEmergencySupportFallback(
                            language: shell.language.lio,
                            enabled: ProcessInfo.processInfo.arguments.contains("--lio-support-sos")
                        )
                } else if canPreviewLio,
                          ProcessInfo.processInfo.arguments.contains("--lio-preview") || LioReminderTapProbe.on {
                    lioPreview
                } else {
                    debugPreviewOrShell
                }
                #else
                debugPreviewOrShell
                #endif
                #else
                developmentShell
                #endif
                #elseif DEBUG || !G2C_LIO_APP
                // The generated acceptance projects keep the disconnected shell
                // to exercise their existing Release negative cases.
                ShellView(state: shell)
                #else
                LioHome(language: shell.language.lio, service: .unavailable, isDemo: false) { LioMenuSettings(shell: shell) }
                #endif
            }
            #if G2C_LIO_APP
            #if !G2C_DEMO_BETA && !G2C_APP_STORE_RELEASE
            .modifier(LioInformationHost(shell: shell))
            #endif
            #if (G2C_DEMO_BETA || G2C_APP_STORE_RELEASE) && os(iOS)
            .environment(\.lioJourneyLiveActivityController, liveActivityController)
            .onOpenURL { url in
                _ = LioLiveActivityRoute.shared.open(url)
            }
            #endif
            .preferredColorScheme(appearance.colorScheme)
            #endif
        }
    }

    #if DEBUG && targetEnvironment(simulator) && G2C_LIO_APP
    private var canPreviewLio: Bool {
        !ProcessInfo.processInfo.environment.keys.contains(where: { $0.hasPrefix("G2C_DEV_") })
            && development == nil && developmentAccounts == nil && !developmentFailed
    }

    @ViewBuilder private var lioPreview: some View {
        if let encoded = ProcessInfo.processInfo.environment["G2C_LIO_PREVIEW_TRIP"] {
            switch Result(catching: { try LioPreviewTripFixture.library(encoded) }) {
            case .success(let library):
                LioHome(language: shell.language.lio, service: .demo, isDemo: true, tripLibrary: library,
                        recordedMap: { document in
                    AnyView(LioRecordedTripMap(document: document, language: shell.language))
                }) { LioMenuSettings(shell: shell) }
            case .failure:
                Text(shell.language.text("Sample trip unavailable.", "示例行程暂不可用。"))
            }
        } else {
            let previewProfileSource = travelProfilePreview.map {
                LioTravelProfileSource.device(messageDirectory: $0.messageDirectory, savedPlans: $0.savedPlans,
                                              tripHome: $0.tripHome, isCurrent: { true })
            }
            let home = LioHome(language: shell.language.lio, service: .demo, isDemo: true,
                               showsTools: ProcessInfo.processInfo.arguments.contains("--lio-tools-preview"),
                               toolsRelay: translationRelayPreview,
                               savedPlans: travelProfilePreview?.savedPlans,
                               roadbookDirectory: travelProfilePreview.map { LioAccountFolders.roadbooks(inMessageDirectory: $0.messageDirectory) },
                               tripHomeStore: travelProfilePreview?.tripHome,
                               messageDirectory: travelProfilePreview?.messageDirectory,
                               toolsDraftStorage: localSupportDraftPreview,
                               answerFeedback: LioAnswerFeedbackPreview.launch) {
                LioMenuSettings(shell: shell)
            }
            .lioMedicalCardStorage(localMedicalCardPreview)
            .lioSourcingVault(localSourcingVaultPreview)
            .lioToolServices(LioToolServices().with(previewProfileSource))
            .task {
                LioContentPrewarmer.startBackgroundPrewarm()
                await previewProfileSource?.warm()
            }
            .modifier(LioReminderTapProbe())
            if ProcessInfo.processInfo.arguments.contains("--lio-support-dial-preview"),
               let number = ProcessInfo.processInfo.environment["G2C_LOCAL_SUPPORT_TEST_PHONE"] {
                LioSupportDialPreview(number: number, content: home)
            } else {
                home
            }
        }
    }

    /// `--lio-reminder-tap-probe` only (A-8 #2852): sets one Go2China reminder notification 15 seconds out and shows
    /// which one the app was opened from, so a tap while the app is not running (a cold start) can be checked.
    private struct LioReminderTapProbe: ViewModifier {
        @State private var opened: String?
        @State private var state = "probe on"
        private static let key = "g2c.debug.reminder-tap-probe"
        /// Kept across launches: a tap on the notification starts the app without launch arguments.
        static var on: Bool {
            let arguments = ProcessInfo.processInfo.arguments
            if arguments.contains("--lio-reminder-tap-probe") { UserDefaults.standard.set(true, forKey: key) }
            if arguments.contains("--lio-reminder-tap-probe-off") { UserDefaults.standard.removeObject(forKey: key) }
            return UserDefaults.standard.bool(forKey: key)
        }
        private var on: Bool { Self.on }

        func body(content: Content) -> some View {
            content
                .onChange(of: LioReminderRoute.shared.pending, initial: true) { _, id in if let id { opened = id } }
                .overlay(alignment: .top) {
                    if on {
                        Text(opened.map { "Opened from reminder: \($0)" } ?? state).font(.caption2).padding(6)
                            .background(.yellow).accessibilityIdentifier("probe.reminder-opened")
                    }
                }
                .task {
                    guard ProcessInfo.processInfo.arguments.contains("--lio-reminder-tap-probe") else { return }
                    let center = UNUserNotificationCenter.current()
                    guard (try? await center.requestAuthorization(options: [.alert, .sound])) == true else {
                        state = "notifications not allowed"; return
                    }
                    let body = UNMutableNotificationContent()
                    body.title = "故宫博物院 12月15日闭馆"
                    body.body = "按你上次打开 App 时的行程。北京时间。"
                    let id = LioAttractionReminderScope(account: nil).prefix + "closed-beijing.palace-museum.2026-12-15"
                    try? await center.add(UNNotificationRequest(
                        identifier: id, content: body, trigger: UNTimeIntervalNotificationTrigger(timeInterval: 15, repeats: false)))
                    state = "set: \(id)"
                }
        }
    }

    /// `--lio-home-plan-acceptance` only: one throwaway account folder per launch (never the signed-in account's),
    /// so the trip home, Back to Hotel and show-card details typed in the preview prefill the tools as on Beta.
    private struct LioTravelProfilePreview {
        let messageDirectory: URL
        let savedPlans: LioSavedPlans
        let tripHome: LioTripHomeStore

        @MainActor static func make() -> Self? {
            guard ProcessInfo.processInfo.arguments.contains("--lio-home-plan-acceptance") else { return nil }
            let root = FileManager.default.temporaryDirectory
                .appendingPathComponent("LioTravelProfilePreview-\(ProcessInfo.processInfo.processIdentifier)", isDirectory: true)
            return Self(messageDirectory: root,
                        savedPlans: LioSavedPlans(directory: LioSavedPlans.storageDirectory(inMessageDirectory: root),
                                                  isCurrent: { true }),
                        tripHome: LioTripHomeStore(directory: LioTripHomeStore.storageDirectory(inMessageDirectory: root),
                                                   isCurrent: { true }))
        }
    }

    private static func makeMedicalCardPreview() -> LocalMedicalCardStorage? {
        guard let value = ProcessInfo.processInfo.environment["G2C_LIO_MEDICAL_CARD_FIXTURE"],
              let identity = UUID(uuidString: value),
              let applicationID = try? DevelopmentKeychainIdentity.read() else { return nil }
        return try? LocalMedicalCardVault(applicationIdentifier: applicationID)
            .storage(for: .init(environment: identity, account: identity), isCurrent: { true })
    }

    private var localSourcingVaultPreview: LioSourcingVaultModel? {
        guard let value = ProcessInfo.processInfo.environment["G2C_LIO_SOURCING_VAULT_FIXTURE"],
              let identity = UUID(uuidString: value),
              let applicationID = try? DevelopmentKeychainIdentity.read() else { return nil }
        return try? LioSourcingVault(applicationIdentifier: applicationID)
            .model(for: .init(environment: identity, account: identity), isCurrent: { true })
    }

    private var localSupportDraftPreview: LocalSupportDraftStorage? {
        guard let value = ProcessInfo.processInfo.environment["G2C_LIO_SUPPORT_DRAFT_FIXTURE"],
              let identity = UUID(uuidString: value),
              let applicationID = try? DevelopmentKeychainIdentity.read() else { return nil }
        return LocalSupportKeychainDraft(applicationIdentifier: applicationID)
            .storage(for: .account(environment: identity, account: identity), isCurrent: { true })
    }

    private var translationRelayPreview: LioRelayTranslationClient? {
        guard ProcessInfo.processInfo.arguments.contains("--lio-translation-relay-preview") else { return nil }
        let photoQuotaFixture = ProcessInfo.processInfo.arguments.contains("--lio-translation-photo-quota-preview")
        let photoEmptyFixture = ProcessInfo.processInfo.arguments.contains("--lio-translation-photo-empty-preview")
        let photoTimeoutFixture = ProcessInfo.processInfo.arguments.contains("--lio-translation-photo-timeout-preview")
        let photoLoginFixture = ProcessInfo.processInfo.arguments.contains("--lio-translation-photo-login-preview")
        let layoutFixture = ProcessInfo.processInfo.arguments.contains("--lio-translation-photo-layout-preview")
        var timedOutOriginal: Data?
        var timedOutPhoto: Data?
        var reauthPhoto: Data?
        return LioRelayTranslationClient(supportsImageLayout: layoutFixture) { route, data in
            guard let fields = try JSONSerialization.jsonObject(with: data) as? [String: String],
                  fields["source_lang"] == "en", fields["target_lang"] == "zh" else {
                return (400, Data())
            }
            if layoutFixture && route == "/v1/tools/translate/image-layout" &&
                fields["version"] == "IMAGE-LAYOUT.1" && fields["kind"] == "image",
               let media = fields["media"], let bytes = Data(base64Encoded: media),
               let bitmap = UIImage(data: bytes)?.cgImage {
                let width = bitmap.width, height = bitmap.height
                let left = width * 8 / 100, right = width * 45 / 100
                let firstTop = height * 8 / 100, firstBottom = height * 42 / 100
                let secondTop = height * 50 / 100, secondBottom = height * 86 / 100
                let items: [[String: Any]] = [
                    ["source_text": "Tea", "translated_text": "茶",
                     "location": [left, firstTop, right, firstTop, right, firstBottom, left, firstBottom]],
                    ["source_text": "Coffee", "translated_text": "咖啡",
                     "location": [left, secondTop, right, secondTop, right, secondBottom, left, secondBottom]]
                ]
                return (200, try JSONSerialization.data(withJSONObject: [
                    "version": "IMAGE-LAYOUT.1", "image_width": width, "image_height": height, "items": items
                ]))
            }
            guard route == "/v1/tools/translate", fields["version"] == "TRANSLATION.1" else { return (400, Data()) }
            if fields["kind"] == "text", fields["text"] == "Timed out" {
                if let timedOutOriginal {
                    return timedOutOriginal == data ? (409, Data()) : (422, Data())
                }
                timedOutOriginal = data
                throw URLError(.timedOut)
            }
            if fields["kind"] == "text", fields["text"] == "Already sent" {
                return (409, Data(#"{"version":"TRANSLATION.1","error":"request_already_used"}"#.utf8))
            }
            if fields["kind"] == "text" {
                switch fields["text"] {
                case "Offline input": throw URLError(.notConnectedToInternet)
                case "Expired input": return (401, Data())
                case "Unavailable input": return (503, Data())
                default: break
                }
            }
            if fields["kind"] == "text", fields["text"] == "Hello" {
                return (200, Data(#"{"version":"TRANSLATION.1","kind":"text","items":[{"source_text":"Hello","translated_text":"你好"}]}"#.utf8))
            }
            if fields["kind"] == "image", let media = fields["media"], let image = Data(base64Encoded: media),
               image.starts(with: [0xff, 0xd8, 0xff]), fields["media_type"] == nil {
                if photoLoginFixture {
                    if let reauthPhoto {
                        guard reauthPhoto == data else { return (422, Data()) }
                    } else {
                        reauthPhoto = data
                        return (401, Data())
                    }
                }
                if photoQuotaFixture {
                    return (429, Data(#"{"version":"TRANSLATION.1","error":"quota_exceeded"}"#.utf8))
                }
                if photoEmptyFixture {
                    return (200, Data(#"{"version":"TRANSLATION.1","kind":"image","items":[]}"#.utf8))
                }
                if photoTimeoutFixture {
                    if let timedOutPhoto {
                        guard timedOutPhoto == data else { return (422, Data()) }
                    } else {
                        timedOutPhoto = data
                        throw URLError(.timedOut)
                    }
                }
                return (200, Data(#"{"version":"TRANSLATION.1","kind":"image","items":[{"source_text":"Tea","translated_text":"茶"},{"source_text":"Coffee","translated_text":"咖啡"}]}"#.utf8))
            }
            return (400, Data())
        }
    }
    #endif

    #if DEBUG && targetEnvironment(simulator)
    @ViewBuilder private var debugPreviewOrShell: some View {
        if ProcessInfo.processInfo.arguments.contains("--demo-v2-preview"),
           !ProcessInfo.processInfo.environment.keys.contains(where: { $0.hasPrefix("G2C_DEV_") }),
           development == nil, developmentAccounts == nil, !developmentFailed {
            DemoV2Preview(shell: shell)
        } else {
            developmentShell
        }
    }
    #endif

    #if DEBUG && (targetEnvironment(simulator) || (os(iOS) && G2C_M4_DEVICE_ACCEPTANCE))
    private var developmentShell: some View {
        ShellView(state: shell, messageHost: developmentAccounts?.trip?.messages.messages ?? development?.messages.messages,
                  serverHistoryHost: developmentAccounts?.trip?.messages.history ?? development?.messages.history,
                  memoryContainerHost: developmentAccounts?.trip?.memory?.host ?? development?.memory?.host,
                  typedMemoryContainerHost:developmentAccounts?.trip?.typedMemory?.host ?? development?.typedMemory?.host,
                  tripContainerHost: developmentAccounts?.trip?.trips ?? development?.trips,
                  structuredTripHost: developmentAccounts?.trip?.structuredTrips ?? development?.structuredTrips,
                  needsContainerHost: developmentAccounts?.trip?.needs?.host ?? development?.needs?.host,
                  answerFeedbackHost: developmentAccounts?.trip?.feedback?.answer ?? development?.feedback?.answer,
                  generalFeedbackHost: developmentAccounts?.trip?.feedback?.general ?? development?.feedback?.general,
                  runContainerHost: developmentAccounts?.trip?.messages.runs ?? development?.messages.runs,
                  developmentAccountHost: developmentAccounts?.accounts, offlineTripController: developmentAccounts?.offline,
                  memoryHistoryContainerHost: developmentAccounts?.trip?.memoryHistory?.host ?? development?.memoryHistory?.host)
            .environment(\.accountCleanupHost, developmentAccounts?.cleanup)
            .id(developmentAccounts?.trip?.id ?? development?.id) // host lifetime only; ShellState/language retained
            .safeAreaInset(edge: .top) {
                if developmentFailed {
                    Text(shell.language.text("Development trip connection unavailable", "开发行程连接不可用"))
                        .font(.caption).accessibilityIdentifier("g2c.dev.error")
                }
            }
            .onChange(of: scenePhase) { _, phase in
                if let developmentAccounts {
                    if phase == .active { developmentAccounts.accounts.resume() }
                    else { developmentAccounts.accounts.suspend() }
                    return
                }
                if phase != .active { development?.invalidate() }
                else if let configuration = DevelopmentSessionConfiguration.read(ProcessInfo.processInfo.environment),
                        development?.trips.isConfigured != true {
                    do { development = try DevelopmentTripHost(configuration: configuration, shell: shell); developmentFailed = false }
                    catch { development = nil; developmentFailed = true }
                }
            }
    }
    #endif
}

#if G2C_LIO_APP
extension ShellLanguage {
    var lio: LioLanguage { lioLanguage }
}

struct LioLanguagePicker: View {
    let shell: ShellState
    /// The Me icon well; off on the invitation and sign-in pages, whose design is settled (#2683).
    var showsIcon = false
    @Environment(\.dynamicTypeSize) private var typeSize

    private var labelTitle: String {
        shell.language.pick(
            en: "Language",
            zh: "语言",
            fr: "Langue",
            ja: "言語",
            ru: "Язык",
            es: "Idioma",
            ko: "언어",
            de: "Sprache"
        )
    }

    private var availableLanguages: [ShellLanguage] {
        LioI18nPolicy.defaultPolicy.orderedEnabledLanguages.map(ShellLanguage.init)
    }

    var body: some View {
        Menu {
            Picker(labelTitle,
                   selection: Binding(get: { shell.language }, set: { shell.selectLanguage($0) })) {
                ForEach(availableLanguages, id: \.self) { option in
                    Text(option.nativeDisplayName).tag(option)
                }
            }
        } label: {
            let stacked = showsIcon && typeSize.isAccessibilitySize
            let layout = stacked
                ? AnyLayout(VStackLayout(alignment: .leading, spacing: 4))
                : AnyLayout(HStackLayout(spacing: showsIcon ? 12 : nil))
            layout {
                HStack(spacing: 12) {
                    if showsIcon { LioMeRowIcon("globe") }
                    RunReadableText(text: labelTitle, color: LioTheme.ink)
                }
                if !stacked { Spacer(minLength: 8) }
                HStack(spacing: showsIcon ? 12 : nil) {
                    RunReadableText(text: shell.language.nativeDisplayName, color: LioTheme.inkSecondary)
                        .fixedSize(horizontal: !stacked, vertical: true)
                    if stacked { Spacer(minLength: 8) }
                    Image(systemName: "chevron.up.chevron.down").font(.caption)
                        .foregroundStyle(showsIcon ? AnyShapeStyle(LioTheme.inkSecondary) : AnyShapeStyle(.tint))
                        .accessibilityHidden(true)
                }
            }
            .padding(.vertical, showsIcon ? 4 : 0)
            .frame(maxWidth: showsIcon ? .infinity : nil, minHeight: 44, alignment: .leading)
            .contentShape(Rectangle())
        }
        .accessibilityLabel(labelTitle)
        .accessibilityValue(shell.language.nativeDisplayName)
        .accessibilityIdentifier("lio.language")
    }
}

struct LioMenuSettings: View {
    /// #2672: the rebuilt Me page shows the two halves in different groups; Me as it was shows both.
    enum Part { case all, general, about }
    let shell: ShellState
    var part: Part = .all

    var body: some View {
        if part != .about {
            LioLanguagePicker(shell: shell, showsIcon: true)
            LioAppearancePicker(language: shell.language.lio)
        }
        if part != .general { LioMenuAboutRows(shell: shell) }
        // #3433: the rebuilt Me page puts the filing number after its own Version row. Where a host gives no Me pages,
        // this list is the whole settings list and ends with it; LioHome adds it itself after the host's `about` rows.
        if part == .all { LioIcpFilingRow(language: shell.language.lio) }
    }
}

private struct LioMenuAboutRows: View {
    let shell: ShellState
    @Environment(LioInformationPresentation.self) private var information

    var body: some View {
        // #2683: an ink row with the Me icon well, not a vermilion text button (§2).
        if !LioAppStoreReleaseFeature.isAppStoreRelease() {
            Button { information.isPresented = true } label: {
                HStack(spacing: 12) {
                    LioMeRowIcon("info.circle")
                    Text(shell.language.text("Internal demo information", "内部演示说明"))
                        .foregroundStyle(LioTheme.ink)
                        .multilineTextAlignment(.leading)
                        .fixedSize(horizontal: false, vertical: true)
                        .frame(maxWidth: .infinity, alignment: .leading)
                    Spacer(minLength: 8)
                    Image(systemName: "chevron.forward").font(.footnote.weight(.semibold))
                        .foregroundStyle(LioTheme.inkSecondary).accessibilityHidden(true)
                }
                .padding(.vertical, 4)
                .frame(maxWidth: .infinity, minHeight: 44, alignment: .leading)
                .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .accessibilityLabel(shell.language.text("Internal demo information", "内部演示说明"))
            .accessibilityIdentifier("lio.information")
        }
        // #1880: the privacy summary, reachable from Me in every Lio build.
        NavigationLink {
            PrivacyNoticeView(language: shell.language, showsSupportLink: false)
        } label: {
            HStack(spacing: 12) {
                LioMeRowIcon("hand.raised")
                Text(PrivacySummary.title(shell.language))
                    .foregroundStyle(LioTheme.ink)
                    .multilineTextAlignment(.leading)
                    .fixedSize(horizontal: false, vertical: true)
                    .frame(maxWidth: .infinity, alignment: .leading)
                Spacer(minLength: 8)
                Image(systemName: "chevron.forward").font(.footnote.weight(.semibold))
                    .foregroundStyle(LioTheme.inkSecondary).accessibilityHidden(true)
            }
            .padding(.vertical, 4)
            .frame(maxWidth: .infinity, minHeight: 44, alignment: .leading)
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .accessibilityIdentifier("lio.privacy-summary")
    }
}

@Observable private final class LioInformationPresentation {
    var isPresented = false
}

// The settings row leaves the lazy list when text size changes. Keep its presentation
// on the signed-in home, so the sheet survives a reflow and closes with that session.
struct LioInformationHost: ViewModifier {
    let shell: ShellState
    @State private var information = LioInformationPresentation()

    func body(content: Content) -> some View {
        content
            .environment(information)
            .sheet(isPresented: $information.isPresented) {
                NavigationStack {
                    LioDemoNoticePage(language: shell.language.lio) { EmptyView() }
                        .safeAreaInset(edge: .top, spacing: 0) {
                            HStack {
                                Spacer()
                                Button { information.isPresented = false } label: {
                                    Text(shell.language.text("Done", "完成"))
                                        .font(.body)
                                        .foregroundStyle(LioTheme.ink)
                                        .fixedSize()
                                        .frame(minWidth: 44, minHeight: 44)
                                        .contentShape(Rectangle())
                                }
                                .buttonStyle(.plain)
                                .accessibilityIdentifier("lio.information.done")
                            }
                            .padding(.horizontal, 24)
                            .padding(.vertical, 8)
                            .background(LioTheme.paper)
                        }
                }
                .tint(LioTheme.vermilion)
            }
    }
}
#endif


#if DEBUG && G2C_LIO_APP && targetEnvironment(simulator)
private struct LioSupportDialPreview<Content: View>: View {
    let number: String
    let content: Content
    @State private var matched = false

    var body: some View {
        content
            .environment(\.openURL, OpenURLAction { url in
                matched = url.absoluteString == "tel:" + number
                return matched ? .handled : .discarded
            })
            .overlay(alignment: .topLeading) {
                Text(matched ? "Test dial request matched" : "Dial fixture ready")
                    .font(.footnote)
                    .accessibilityIdentifier(matched ? "fixture.support.dial-matched" : "fixture.support.dial-intercept-ready")
                    .allowsHitTesting(false)
            }
    }
}

private struct LioPreviewTripFixture: Decodable {
    let trace: String
    let list: Data
    let detail: Data

    static func library(_ encoded: String) throws -> LioTripLibrary {
        guard let data = Data(base64Encoded: encoded) else { throw TripFailure.invalidResponse }
        let fixture = try JSONDecoder().decode(Self.self, from: data)
        let page = try StructuredTripReadV1.page(fixture.list, requestID: fixture.trace)
        guard let record = try StructuredTripReadV1.detail(fixture.detail, requestID: fixture.trace),
              page.trips.contains(where: { $0.tripID == record.tripID }) else {
            throw TripFailure.invalidResponse
        }
        return LioTripLibrary(list: { page.trips }, detail: { id in
            id == record.tripID ? record : nil
        })
    }
}

private struct LioOnboardingPreview: View {
    let shell: ShellState
    @State private var admitted = false

    var body: some View {
        if admitted {
            LioHome(language: shell.language.lio, service: .demo, isDemo: true) { LioMenuSettings(shell: shell) }
        } else {
            LioInvitationView(language: shell.language.lio, isBusy: false, notice: nil,
                              onInvite: { _ in admitted = true }, onRestore: { admitted = true }) {
                LioLanguagePicker(shell: shell)
            }
        }
    }
}
#endif
