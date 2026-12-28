#if (G2C_DEMO_BETA || G2C_APP_STORE_RELEASE) && os(iOS)
import SwiftUI
import CJShell
import CJLioUser

struct DemoBetaRootView: View {
    let shell: ShellState
    let root: DevelopmentAccountRoot
    @Environment(\.scenePhase) private var phase
    @Environment(\.lioJourneyLiveActivityController) private var liveActivityController
    @State private var draftClearFailed = false
    @State private var contentUpdates: LioBetaContent?
    @State private var medicalCardCleanupFailure: DevelopmentAccountRoot.LocalSupportSignOutFailure?
    /// "Lio comes home" (SPEC §10, #2552): keeps the sign-in page over the new Chat while it hands over.
    @State private var handoff = LioSignInHandoff()
    /// #2854 (A-10): the offline view, opened only while the saved sign-in can't be reached (never after a refusal).
    @State private var showsOffline = false
    /// #1883: the setup steps cover Chat, so the emergency-help button shows over them.
    @State private var showsProfileSetup = false
    /// #2947: per-account privacy policy version tracking and major-change reconsent gate.
    @State private var privacyPolicyStore = PrivacyPolicyVersionStore()
    @State private var showsPrivacyPolicyUpdateSheet = false
    /// #3021: unauthenticated operational notice shown across signed-in, signed-out, and stopped states.
    @State private var publicNotice = LioPublicNoticeStore.live(origin: DemoBetaConfiguration.endpoint)
    var body: some View {
        ZStack {
            Group {
            if root.finishingDemoCleanup {
                NavigationStack { LioAccountDeletion(shell: shell, root: root) }
            } else if let trip = root.lioRetainedTrip {
                let profileSource = LioTravelProfileSource.device(
                    messageDirectory: trip.messages.lioMessageDirectory, savedPlans: trip.messages.lioSavedPlans,
                    tripHome: trip.messages.lioTripHomeStore, isCurrent: {
                        guard case .signedIn = root.accounts.state else { return false }
                        return root.trip === trip
                    })
                LioHome(language: shell.language.lio, service: trip.messages.lio, isDemo: false,
                        chatLibrary: trip.messages.lioChats, tripLibrary: trip.lioTripLibrary,
                        tripHistory: trip.messages.lioTripHistory,
                        memoryActions: trip.messages.lioMemoryActions,
                        memoryConsent: trip.messages.lioMemoryConsent,
                        chatReviewConsent: trip.messages.lioChatReviewConsent,
                        savedMemory: trip.typedMemory.map { AnyView(LioSavedMemoryView(host: $0.host, language: shell.language).id(trip.id)) },
                        recordedMap: { document in
                    AnyView(LioRecordedTripMap(document: document, language: shell.language))
                }, session: .init(revision: trip.id, available: sessionReady,
                                  showsRetry: root.accounts.state == .networkUnknown || root.accounts.state == .storageUnavailable,
                                  problem: root.lioSessionProblem), reconnect: {
                    root.accounts.suspend()
                    root.accounts.resume()
                }, showsTools: true, toolsHistory: trip.messages.lioTranslationHistory,
                   toolsRelay: trip.lioTranslationRelay, currencyRelay: trip.lioCurrencyRelay,
                   taxiRelay: trip.lioTaxiRelay, nearbyRelay: trip.lioNearbyRelay,
                   hotelRelay: trip.lioHotelRelay,
                   transportRelay: trip.lioTransportRelay,
                   taxiRecentDirectory: trip.messages.lioTaxiRecentDirectory,
                   savedPlans: trip.messages.lioSavedPlans,
                   roadbookDirectory: trip.messages.lioRoadbookDirectory,
                   roadbookRelay: trip.lioRoadbookRelay,
                   menuRelay: trip.lioMenuRelay,
                   journeyClient: trip.lioJourney,
                   reminderClient: trip.lioTripReminders,
                   tripHomeStore: trip.messages.lioTripHomeStore,
                   messageDirectory: trip.messages.lioMessageDirectory,
                   toolsDraftStorage: root.localSupportDraftStorage(),
                   toolsSessionIsCurrent: {
                    guard case .signedIn = root.accounts.state else { return false }
                    return root.trip === trip
                }, answerFeedback: trip.feedback?.lioAnswer, leaveToSignIn: signOut,
                   chatTripPlaces: trip.messages.lioChatTripPlaces) {
                    LioMenuSettings(shell: shell)
                    NavigationLink(shell.language.text("Delete account", "注销账号")) {
                        LioAccountDeletion(shell: shell, root: root)
                    }
                    Button(shell.language.text("Sign out", "退出登录"), action: signOut)
                }
                .lioAvatar(trip.lioAvatar)
                // #2672: the rebuilt Me page arranges these same rows; it shows behind G2CMeUnderstandingEnabled.
                .lioMePages(memory: trip.typedMemory?.host, language: shell.language,
                            deletion: AnyView(LioAccountDeletion(shell: shell, root: root)), signOut: signOut,
                            profile: trip.lioProfileSetup?.meProfileSource,
                            general: { LioMenuSettings(shell: shell, part: .general) },
                            about: {
                                LioMenuSettings(shell: shell, part: .about)
                                #if !G2C_APP_STORE_RELEASE
                                LioBetaContentRow(language: shell.language.lio)
                                #endif
                            })
                .lioCanvasSession(root: trip.messages.lioMessageDirectory, home: trip.messages.lioTripHomeStore,
                                  plans: trip.messages.lioSavedPlans, isCurrent: {
                    guard case .signedIn = root.accounts.state else { return false }
                    return root.trip === trip
                })
                .modifier(LioInformationHost(shell: shell))
                .lioMedicalCardStorage(root.localMedicalCardStorage())
                // #1741: the passport nationality is kept per account; migrated from the device-wide key on first read.
                .lioNationality(trip.messages.lioNationality)
                .lioPassport(stamps: trip.messages.lioPassportStamps)
                // #1922: sight booking reminders are set and read under this account's own identifier prefix.
                .lioReminderScope(trip.messages.lioReminderScope)
                .lioToolServices(LioToolServices().with(profileSource))
                .task(id: trip.messages.lioMessageDirectory) {
                    LioContentPrewarmer.startBackgroundPrewarm()
                    await profileSource.warm()
                }
                .safeAreaInset(edge: .top, spacing: 0) {
                    PrivacyUpdateNotice(language: shell.language,
                                        store: privacyPolicyStore,
                                        accountKey: privacyPolicyAccountKey,
                                        visible: sessionReady && !handoff.holdsSignIn && !showsProfileSetup,
                                        onReviewMajorUpdate: { showsPrivacyPolicyUpdateSheet = true })
                }
                .environment(\.privacyPolicyVersionStore, privacyPolicyStore)
                .environment(\.privacyPolicyAccountKey, privacyPolicyAccountKey)
                .modifier(PrivacyPolicyUpdateHost(
                    language: shell.language,
                    store: privacyPolicyStore,
                    accountKey: privacyPolicyAccountKey,
                    visible: sessionReady && !handoff.holdsSignIn && !showsProfileSetup,
                    isPresented: $showsPrivacyPolicyUpdateSheet
                ))
                .id(root.lioPresentationID)
                .lioProfileSetup(client: trip.lioProfileSetup, avatar: trip.lioAvatar, ready: sessionReady,
                                 presenting: $showsProfileSetup, signOut: signOut,
                                 accountDeletion: { AnyView(LioAccountDeletion(shell: shell, root: root)) })
                .lioWakeCeremony(enabled: LioRedesignFlags.current[.wake], language: shell.language.lio,
                                 scope: root.lioWakeScope, isCurrent: {
                    root.lioWakeScope == $0 && !root.finishingDemoCleanup
                })
                // Outside the chat screen, which is disabled while the session can't be checked.
                .safeAreaInset(edge: .bottom, spacing: 0) { offlineEntry }
            } else if root.accounts.isResuming && !handoff.holdsSignIn {
                LioSessionRecoveryView(language: shell.language.lio,
                                       showsRetry: root.accounts.state == .networkUnknown || root.accounts.state == .storageUnavailable,
                                       problem: root.lioSessionProblem,
                                       retry: {
                                           if root.accounts.state == .storageUnavailable { root.accounts.suspend() }
                                           root.accounts.resume()
                                       },
                                       signOut: signOut)
                    .safeAreaInset(edge: .bottom, spacing: 0) { offlineEntry }
            }
            }
            .lioSignInHandoffChat(handoff)
            // The same page as before, kept in place (not rebuilt) while it hands over to Chat underneath.
            if !root.finishingDemoCleanup
                && ((root.lioRetainedTrip == nil && !root.accounts.isResuming) || handoff.holdsSignIn) {
                DemoInviteView(shell: shell, accounts: root.accounts)
                    .lioSignInHandoffPage(handoff)
            }
        }
        .safeAreaInset(edge: .top, spacing: 0) {
            if LioPublicNoticeVisibility.shouldDisplay(
                notice: publicNotice.visibleNotice,
                accountState: root.accounts.state,
                isAccountStopped: root.finishingDemoCleanup || root.cleanup?.presentation.businessStopped == true
            ) {
                LioPublicNoticeBanner(store: publicNotice, language: shell.language)
            }
        }
        .task(id: phase) {
            guard phase == .active else { return }
            LioDeviceDefaultsCleanup.removeTemporaryExports()
            LioContentPrewarmer.startBackgroundPrewarm()
            await publicNotice.refresh()
        }
        .lioSignInHandoff(handoff, signedIn: root.lioRetainedTrip != nil, ceremony: wakeCeremonyShows)
        .lioEmergencySupportFallback(language: shell.language.lio,
                                     enabled: root.lioRetainedTrip == nil || handoff.holdsSignIn || root.finishingDemoCleanup
                                        || showsProfileSetup,
                                     draftStorage: root.localSupportDraftStorage())
        .alert(shell.language.text("Couldn’t clear the help draft.", "暂时无法清空求助草稿。"),
               isPresented: $draftClearFailed) {
            Button(shell.language.text("OK", "好"), role: .cancel) {}
        }
        .alert(medicalCardCleanupMessage, isPresented: Binding(
            get: { medicalCardCleanupFailure != nil },
            set: { if !$0 { medicalCardCleanupFailure = nil } }
        )) {
            Button(shell.language.text("OK", "好"), role: .cancel) {}
        }
        .fullScreenCover(isPresented: $showsOffline) {
            if let account = root.lioOfflineAccount() {
                LioOfflineView(language: shell.language.lio, account: account) { showsOffline = false }
            }
        }
        .onChange(of: root.lioOfflineAccount() == nil) { _, gone in
            // Back online and checked, refused, or signed out: the offline view closes.
            if gone { showsOffline = false }
        }
        #if !G2C_APP_STORE_RELEASE
        .lioBetaContent(contentUpdates)
        .task(id: phase) {
            guard phase == .active, Bundle.main.bundleIdentifier == DemoBetaConfiguration.bundleID,
                  (try? DevelopmentKeychainIdentity.read()) != nil else { return }
            if contentUpdates == nil {
                contentUpdates = LioBetaContent.signedBeta(origin: DemoBetaConfiguration.endpoint)
            }
            await contentUpdates?.check()
        }
        #endif
        .lioScenePrivacy()
        // SPEC §9: splash E plays only when the process opens on the sign-in page; after any other first screen a
        // later sign-out lands there without it.
        .onChange(of: showsSignIn, initial: true) { _, signIn in
            if !signIn { LioSplashLaunch.otherScreenShown() }
        }
        .onChange(of: phase) { _, current in
            guard !root.finishingDemoCleanup else { return }
            root.accounts.sceneChanged(current)
        }
        .onChange(of: root.accounts.state, initial: true) { _, state in
            switch state {
            case .signedOut, .expired, .rejected:
                LioTravelProfileSource.invalidateMemoryCache()
                LioLiveActivityRoute.shared.clear()
                LioVisaStayCountdownStore.clear()
                LioDeviceDefaultsCleanup.eraseForSignOut()
                LioDiagnosticLog.shared.clear()
                liveActivityController?.invalidateAndCancelPending()
                if let controller = liveActivityController {
                    Task { await controller.handleSignOut() }
                }
            default:
                break
            }
        }
        // A-8 (#2852): Go2China's reminders also show while the app is open.
        .task { LioReminderPresentation.install() }
        .task(id: phase) {
            guard phase == .active else { return }
            while !Task.isCancelled {
                if !root.finishingDemoCleanup { await root.accounts.recheckDemoSession() }
                do { try await Task.sleep(for: .seconds(20)) } catch { return }
            }
        }
    }

    @ViewBuilder private var offlineEntry: some View {
        if root.lioOfflineAccount() != nil {
            LioOfflineEntry(language: shell.language.lio) { showsOffline = true }
        }
    }

    private func signOut() {
        LioTravelProfileSource.invalidateMemoryCache()
        LioLiveActivityRoute.shared.clear()
        LioVisaStayCountdownStore.clear()
        LioDeviceDefaultsCleanup.eraseForSignOut()
        LioDiagnosticLog.shared.clear()
        liveActivityController?.invalidateAndCancelPending()
        if let controller = liveActivityController {
            Task { await controller.handleSignOut() }
        }
        do { try root.signOutWithLocalSupportCleanup() }
        catch let failure as DevelopmentAccountRoot.LocalSupportSignOutFailure { medicalCardCleanupFailure = failure }
        catch { draftClearFailed = true }
    }

    private var medicalCardCleanupMessage: String {
        switch medicalCardCleanupFailure {
        case .medicalCardAndHelpDraft:
            shell.language.text("Couldn’t clear the medical card and help draft.",
                                "暂时无法清空医疗卡和求助草稿。")
        case .medicalCard, nil:
            shell.language.text("Couldn’t clear the medical card.",
                                "暂时无法清空医疗卡。")
        }
    }

    /// The first-sign-in wake ceremony shows instead of Chat (the hand-off then cross-fades).
    private var wakeCeremonyShows: Bool {
        guard LioRedesignFlags.current[.wake], let scope = root.lioWakeScope else { return false }
        return LioWakeReceipt().shouldPresent(for: scope, enabled: true)
    }

    /// The `else` branch of `body`: the sign-in page.
    private var showsSignIn: Bool {
        !root.finishingDemoCleanup && root.lioRetainedTrip == nil && !root.accounts.isResuming
    }

    private var sessionReady: Bool {
        guard case .signedIn = root.accounts.state else { return false }
        return root.trip === root.lioRetainedTrip
    }

    private var privacyPolicyAccountKey: String? {
        root.lioWakeScope.map {
            PrivacyPolicyVersionPolicy.accountKey(environment: $0.environment, account: $0.account)
        }
    }

}

/// Also reaches returning accounts that resume without seeing the sign-in links.
/// Dismissal belongs to this presentation only. It never changes a permission.
/// When a major update or reconsent release is active (#2947), shows the versioned gate banner instead.
private struct PrivacyUpdateNotice: View {
    let language: ShellLanguage
    let store: PrivacyPolicyVersionStore
    let accountKey: String?
    let visible: Bool
    let onReviewMajorUpdate: () -> Void
    @Environment(\.accessibilityReduceTransparency) private var reduceTransparency
    @State private var dismissed = false

    var body: some View {
        if visible && store.shouldPresentUpdate(for: accountKey) {
            PrivacyPolicyUpdateBanner(language: language, store: store, accountKey: accountKey,
                                      onReview: onReviewMajorUpdate)
        } else if visible && !dismissed &&
                    PrivacyPolicyVersionPolicy.compareVersions(store.policy.activeRelease.version,
                                                               PrivacySummary.currentVersion) == .orderedSame {
            HStack(spacing: 8) {
                Link(PrivacySummary.updateNotice(language), destination: URL(string: PrivacySummary.policyURL)!)
                    .font(.footnote)
                    .fixedSize(horizontal: false, vertical: true)
                    .frame(maxWidth: .infinity, minHeight: 44, alignment: .leading)
                    .accessibilityIdentifier("lio.privacy.update")
                Button { dismissed = true } label: {
                    Image(systemName: "xmark").frame(width: 44, height: 44)
                }
                .accessibilityLabel(language.text("Dismiss notice", "关闭提示"))
                .accessibilityIdentifier("lio.privacy.update.dismiss")
            }
            .padding(.horizontal)
            .background {
                if reduceTransparency {
                    LioTheme.surface
                } else {
                    Rectangle().fill(.regularMaterial)
                }
            }
        }
    }
}

private struct LioAccountDeletion: View {
    let shell: ShellState
    let root: DevelopmentAccountRoot
    @Environment(\.scenePhase) private var phase
    @Environment(\.lioJourneyLiveActivityController) private var liveActivityController
    @State private var confirmed = false

    private var language: ShellLanguage { shell.language }

    var body: some View {
        Form {
            Text(language.text(
                "This requests deletion of your Go2China account and its data. Saved content may still be visible on other devices while they’re offline. Backups roll off after 30 days. Other services manage their own copies.",
                "注销会申请删除你的 Go2China 账号及其数据。其他设备离线时可能仍能看到已保存的内容。备份按 30 天滚动保留，其他服务的副本由各自管理。"))
            if let host = root.cleanup {
                controls(host)
            } else {
                Text(language.text("Account deletion is temporarily unavailable.", "暂时无法注销账号。"))
            }
        }
        .navigationTitle(language.text("Delete account", "注销账号"))
        .navigationBarTitleDisplayMode(.inline)
    }

    @ViewBuilder
    private func controls(_ host: AccountCleanupContainerHost) -> some View {
        let value = host.presentation
        if value.controlsFinalized {
            Text(language.text("Your account was deleted and data on this device was cleared.", "账号已注销，本机数据已清理。"))
            Button(language.text("Done", "完成")) {
                LioLiveActivityRoute.shared.clear()
                LioVisaStayCountdownStore.clear()
                liveActivityController?.invalidateAndCancelPending()
                if let controller = liveActivityController {
                    Task { await controller.handleAccountDeletion() }
                }
                root.finishDemoCleanup()
            }
                .accessibilityIdentifier("demo.cleanup.done")
                .task(id: value.controlsFinalized) {
                    LioLiveActivityRoute.shared.clear()
                    LioVisaStayCountdownStore.clear()
                    liveActivityController?.invalidateAndCancelPending()
                    await liveActivityController?.handleAccountDeletion()
                }
        } else if value.unavailable || value.unknown {
            Text(language.text("Account deletion information is temporarily unavailable. Keep this device connected.",
                               "暂时无法显示注销信息，请保持联网。"))
        } else if value.businessStopped {
            Text(language.text("You can’t use this account on this device while cleanup continues.",
                               "清理期间，暂时无法在本机使用此账号。"))
                .task(id: value.businessStopped) {
                    LioLiveActivityRoute.shared.clear()
                    LioVisaStayCountdownStore.clear()
                    liveActivityController?.invalidateAndCancelPending()
                    await liveActivityController?.handleAccountDeletion()
                }
        }
        if host.busy || value.preparing { ProgressView() }
        if value.canReview {
            Button(language.text("Continue", "继续")) { host.perform(.review) }
                .disabled(host.busy)
        }
        if value.canConfirm {
            Toggle(language.text("I understand that this deletes my account and its data.",
                                 "我已了解，注销会删除我的账号和数据。"), isOn: $confirmed)
            Button(language.text("Delete my account", "注销我的账号"), role: .destructive) {
                confirmed = false
                host.perform(.confirm)
            }
            .disabled(!confirmed || host.busy)
            if value.appleDeclined {
                Text(AccountCleanupAppleCopy.notice(language))
                    .accessibilityIdentifier("demo.cleanup.apple.notice")
                Button(AccountCleanupAppleCopy.deleteAnyway(language), role: .destructive) {
                    host.perform(.confirmWithoutApple)
                }
                .disabled(host.busy)
                .accessibilityIdentifier("demo.cleanup.apple.anyway")
                Button(AccountCleanupAppleCopy.back(language)) { host.dismissAppleChoice() }
                    .disabled(host.busy)
                    .accessibilityIdentifier("demo.cleanup.apple.back")
            }
        }
        if value.canCleanDevice {
            Button(language.text("Clear data on this device", "清除本机数据"), role: .destructive) {
                host.perform(.cleanDevice)
            }
            .disabled(host.busy)
        }
        if value.canFinalizeControls {
            Button(language.text("Finish clearing this device", "清理本机剩余数据"), role: .destructive) {
                host.perform(.finalizeControls)
            }
            .disabled(host.busy)
        }
        Color.clear.frame(height: 0).accessibilityHidden(true)
            .task(id: phase) {
                guard phase == .active else { return }
                await followUp(host)
            }
    }

    private func followUp(_ host: AccountCleanupContainerHost) async {
        var preferDevice = false
        while !Task.isCancelled, root.cleanup === host, !host.presentation.controlsFinalized {
            let value = host.presentation
            if !host.busy {
                let needsAccountUpdate = value.canRead && (value.unknown || value.businessStopped)
                if value.canReportDevice {
                    // The journal permits a new receipt only for an eligible
                    // device result and blocks reuse after an ambiguous write.
                    host.perform(.reportDevice)
                } else if value.canReadDevice, preferDevice || !needsAccountUpdate {
                    host.perform(.checkDevice)
                    preferDevice = false
                } else if needsAccountUpdate {
                    host.perform(.checkOriginal)
                    preferDevice = true
                }
            }
            do { try await Task.sleep(for: .seconds(20)) } catch { return }
        }
    }
}

private struct DemoInviteView: View {
    let shell: ShellState
    let accounts: DevelopmentAccountHost
    @State private var triedRestore = false
    /// Formal sign-in (#1883): only when the build says G2CFormalSignInEnabled = YES.
    @State private var formal = FormalSignInHolder()
    private var language: ShellLanguage { shell.language }

    var body: some View {
        LioInvitationView(language: language.lio, isBusy: accounts.state == .checking, notice: notice,
                          onInvite: signIn, onRestore: restore, formal: formalActions,
                          selectLanguage: { shell.selectLanguage($0 == .chinese ? .chinese : .english) }) {
            LioLanguagePicker(shell: shell)
        }
    }

    private var formalActions: LioFormalSignInActions? {
        #if DEBUG
        if SignInAMock.enabled { return SignInAMock.actions }
        #endif
        guard LioFormalSignInFeature.enabledInBuild else { return nil }
        return formal.client(accounts: accounts, shell: shell).actions
    }

    private func signIn(_ code: String) {
        guard accounts.state != .checking else { return }
        triedRestore = false
        let starter: DemoStarterLanguage = language == .chinese ? .zh : .en
        accounts.signIn { try await DemoInviteClient.exchange(code: code, consent: true, language: starter) }
    }

    private func restore() {
        guard accounts.state != .checking else { return }
        triedRestore = true
        accounts.restore()
    }

    private var notice: String? {
        #if G2C_APP_STORE_RELEASE
        switch accounts.state {
        case .checking: language.text("Signing you in…", "正在登录…")
        case .expired: language.text("Your sign-in expired. Please sign in again.", "登录已过期，请重新登录。")
        case .rejected: language.text("We couldn’t sign you in. Please try again or email admin@go2china.space.", "暂时无法登录，请重试或发邮件至 admin@go2china.space。")
        case .networkUnknown: language.text("We couldn’t sign you in. Check your connection and try again.", "暂时无法登录，请检查网络后重试。")
        case .responseUnavailable: language.text("Sign-in could not be completed. Please try again or email admin@go2china.space.", "登录暂未完成，请重试或发邮件至 admin@go2china.space。")
        case .storageUnavailable where accounts.savedSignInUnreadable:
            language.text("Your saved sign-in couldn’t be opened on this phone. Please sign in again.", "这台手机上保存的登录打不开了，请重新登录。")
        case .storageUnavailable: language.text("Sign-in is temporarily unavailable.", "暂时无法登录。")
        case .signedOut where triedRestore:
            language.text("Please sign in to continue.", "请先登录以继续。")
        case .paused, .signedOut, .signedIn: nil
        }
        #else
        switch accounts.state {
        case .checking: language.text("Signing you in…", "正在登录…")
        case .expired: language.text("Your sign-in expired. Use an invitation code to sign in again.", "登录已过期，请使用邀请码重新登录。")
        case .rejected: language.text("We couldn’t sign you in. Ask your demo organizer for access.", "暂时无法登录，请联系演示组织者。")
        case .networkUnknown: language.text("We couldn’t sign you in. Check your connection and try again.", "暂时无法登录，请检查网络后重试。")
        case .responseUnavailable: language.text("Sign-in could not be completed. Share the problem notes from the information page with your demo organizer.", "登录暂未完成。请把说明页中的问题记录提供给演示组织者。")
        case .storageUnavailable where accounts.savedSignInUnreadable:
            language.text("Your saved sign-in couldn’t be opened on this phone. Please sign in again.", "这台手机上保存的登录打不开了，请重新登录。")
        case .storageUnavailable: language.text("Sign-in is temporarily unavailable.", "暂时无法登录。")
        case .signedOut where triedRestore:
            language.text("Enter an invitation code to sign in.", "请输入邀请码登录。")
        case .paused, .signedOut, .signedIn: nil
        }
        #endif
    }
}
#if DEBUG
/// Debug only (`--lio-signin-a-mock`): canned answers for design A's password pages, for screenshots and UI tests
/// without a server. Sends nothing; never signs in.
@MainActor
private enum SignInAMock {
    static var enabled: Bool { ProcessInfo.processInfo.arguments.contains("--lio-signin-a-mock") }

    static let actions = LioFormalSignInActions(
        methods: { [.apple, .google] },
        provider: { _ in await pause(); return .failed(.unavailable) },
        email: { email in
            await pause()
            return .code(LioFormalCodeRequest(challenge: "mock-challenge", link: false, email: email))
        },
        code: { _, _ in await pause(); return .failed(.denied) },
        password: LioPasswordSignInActions(
            listed: { true },
            signIn: { _, _ in await pause(); return .failed(.passwordDenied) },
            setPassword: { _, code, _ in
                await pause()
                // 000000: wrong code; 111111: the server calls the password common; 123456: "signed in" (the page
                // shows its success state; nothing is signed in); anything else: unavailable.
                switch code {
                case "000000": return .failed(.denied)
                case "111111": return .failed(.passwordRejected(.common))
                case "123456": return .signedIn
                default: return .failed(.unavailable)
                }
            }))

    private static func pause() async { try? await Task.sleep(for: .milliseconds(400)) }
}
#endif

/// Keeps one formal sign-in client per sign-in screen (it holds the Apple sheet and the Google web session while
/// they are up). A plain reference, so creating it lazily never writes view state during a body update.
@MainActor
private final class FormalSignInHolder {
    private var made: AccountSignInClient?

    func client(accounts: DevelopmentAccountHost, shell: ShellState) -> AccountSignInClient {
        if let made { return made }
        let client = AccountSignInClient(accounts: accounts) { [weak shell] in shell?.language.lio ?? .english }
        made = client
        return client
    }
}
#endif
