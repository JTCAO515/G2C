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
                    NavigationLink(shell.language.pick(
                        en: "Delete account",
                        zh: "注销账号",
                        fr: "Supprimer le compte",
                        ja: "アカウントを削除",
                        ru: "Удалить аккаунт",
                        es: "Eliminar cuenta",
                        ko: "계정 삭제",
                        de: "Konto löschen"
                    )) {
                        LioAccountDeletion(shell: shell, root: root)
                    }
                    Button(shell.language.pick(
                        en: "Sign out",
                        zh: "退出登录",
                        fr: "Se déconnecter",
                        ja: "サインアウト",
                        ru: "Выйти",
                        es: "Cerrar sesión",
                        ko: "로그아웃",
                        de: "Abmelden"
                    ), action: signOut)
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
                .lioSourcingVault(root.localSourcingVault())
                // #1741: the passport nationality is kept per account; migrated from the device-wide key on first read.
                .lioNationality(trip.messages.lioNationality)
                .lioPassport(stamps: trip.messages.lioPassportStamps)
                // #1922: sight booking reminders are set and read under this account's own identifier prefix.
                .lioReminderScope(trip.messages.lioReminderScope)
                .lioToolServices(LioToolServices().with(profileSource))
                .task(id: trip.messages.lioMessageDirectory) {
                    if LioAppStoreReleaseFeature.showsTripPassStore() {
                        LioTripPassStore.shared.configure(entitlementSyncHandler: trip.lioStoreKitSyncHandler)
                    }
                    LioCallLioLifecycleCoordinator.shared.configureHostSession(
                        endpoint: trip.lioCallLioEndpoint,
                        bearerProvider: trip.lioCallLioBearerProvider
                    )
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
        .alert(shell.language.pick(
            en: "Couldn’t clear the help draft.",
            zh: "暂时无法清空求助草稿。",
            fr: "Impossible d’effacer le brouillon d’aide.",
            ja: "ヘルプの下書きを消去できませんでした。",
            ru: "Не удалось очистить черновик обращения.",
            es: "No se pudo borrar el borrador de ayuda.",
            ko: "도움 초안을 지우지 못했습니다.",
            de: "Der Hilfe-Entwurf konnte nicht gelöscht werden."
        ),
               isPresented: $draftClearFailed) {
            Button(shell.language.pick(en: "OK", zh: "好", fr: "OK", ja: "OK", ru: "ОК", es: "Aceptar", ko: "확인", de: "OK"), role: .cancel) {}
        }
        .alert(medicalCardCleanupMessage, isPresented: Binding(
            get: { medicalCardCleanupFailure != nil },
            set: { if !$0 { medicalCardCleanupFailure = nil } }
        )) {
            Button(shell.language.pick(en: "OK", zh: "好", fr: "OK", ja: "OK", ru: "ОК", es: "Aceptar", ko: "확인", de: "OK"), role: .cancel) {}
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
                LioTripPassStore.shared.configure(entitlementSyncHandler: nil)
                LioCallLioLifecycleCoordinator.shared.terminateForSignOut()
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
        LioTripPassStore.shared.configure(entitlementSyncHandler: nil)
        LioCallLioLifecycleCoordinator.shared.terminateForSignOut()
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
            shell.language.pick(
                en: "Couldn’t clear the medical card and help draft.",
                zh: "暂时无法清空医疗卡和求助草稿。",
                fr: "Impossible d’effacer la fiche médicale et le brouillon d’aide.",
                ja: "医療カードとヘルプの下書きを消去できませんでした。",
                ru: "Не удалось очистить медицинскую карту и черновик обращения.",
                es: "No se pudieron borrar la tarjeta médica y el borrador de ayuda.",
                ko: "의료 카드와 도움 초안을 지우지 못했습니다.",
                de: "Die medizinische Karte und der Hilfe-Entwurf konnten nicht gelöscht werden."
            )
        case .medicalCard, nil:
            shell.language.pick(
                en: "Couldn’t clear the medical card.",
                zh: "暂时无法清空医疗卡。",
                fr: "Impossible d’effacer la fiche médicale.",
                ja: "医療カードを消去できませんでした。",
                ru: "Не удалось очистить медицинскую карту.",
                es: "No se pudo borrar la tarjeta médica.",
                ko: "의료 카드를 지우지 못했습니다.",
                de: "Die medizinische Karte konnte nicht gelöscht werden."
            )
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
                .accessibilityLabel(language.pick(
                    en: "Dismiss notice",
                    zh: "关闭提示",
                    fr: "Fermer l’avis",
                    ja: "お知らせを閉じる",
                    ru: "Скрыть уведомление",
                    es: "Cerrar aviso",
                    ko: "알림 닫기",
                    de: "Hinweis schließen"
                ))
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
            Text(language.pick(
                en: "This requests deletion of your Go2China account and its data. Saved content may still be visible on other devices while they’re offline. Backups roll off after 30 days. Other services manage their own copies.",
                zh: "注销会申请删除你的 Go2China 账号及其数据。其他设备离线时可能仍能看到已保存的内容。备份按 30 天滚动保留，其他服务的副本由各自管理。",
                fr: "Cette action demande la suppression de votre compte Go2China et de ses données. Le contenu enregistré peut rester visible sur d’autres appareils hors ligne. Les sauvegardes expirent au bout de 30 jours. Les autres services gèrent leurs propres copies.",
                ja: "Go2China アカウントと関連データの削除を申請します。オフラインの他端末では保存済み内容が表示される場合があります。バックアップは 30 日で順次削除され、外部サービスの控えは各社が管理します。",
                ru: "Это запрос на удаление вашего аккаунта Go2China и его данных. Сохранённые материалы могут оставаться видны на других устройствах в офлайне. Резервные копии удаляются через 30 дней. Сторонние сервисы управляют своими копиями отдельно.",
                es: "Esto solicita la eliminación de tu cuenta de Go2China y sus datos. El contenido guardado puede seguir visible en otros dispositivos sin conexión. Las copias de seguridad caducan a los 30 días. Otros servicios gestionan sus propias copias.",
                ko: "Go2China 계정과 데이터 삭제를 요청합니다. 오프라인 상태의 다른 기기에서는 저장된 내용이 계속 보일 수 있습니다. 백업은 30일 후 순차 삭제되며, 다른 서비스의 사본은 각 서비스에서 관리합니다.",
                de: "Hiermit beantragst du die Löschung deines Go2China-Kontos und seiner Daten. Gespeicherte Inhalte können auf anderen Geräten offline sichtbar bleiben. Backups laufen nach 30 Tagen aus. Andere Dienste verwalten ihre eigenen Kopien."
            ))
            if let host = root.cleanup {
                controls(host)
            } else {
                Text(language.pick(
                    en: "Account deletion is temporarily unavailable.",
                    zh: "暂时无法注销账号。",
                    fr: "La suppression du compte est temporairement indisponible.",
                    ja: "現在アカウント削除は利用できません。",
                    ru: "Удаление аккаунта временно недоступно.",
                    es: "La eliminación de cuenta no está disponible temporalmente.",
                    ko: "지금은 계정 삭제를 이용할 수 없습니다.",
                    de: "Die Kontolöschung ist vorübergehend nicht verfügbar."
                ))
            }
        }
        .navigationTitle(language.pick(
            en: "Delete account",
            zh: "注销账号",
            fr: "Supprimer le compte",
            ja: "アカウントを削除",
            ru: "Удалить аккаунт",
            es: "Eliminar cuenta",
            ko: "계정 삭제",
            de: "Konto löschen"
        ))
        .navigationBarTitleDisplayMode(.inline)
    }

    @ViewBuilder
    private func controls(_ host: AccountCleanupContainerHost) -> some View {
        let value = host.presentation
        if value.controlsFinalized {
            Text(language.pick(
                en: "Your account was deleted and data on this device was cleared.",
                zh: "账号已注销，本机数据已清理。",
                fr: "Votre compte a été supprimé et les données sur cet appareil ont été effacées.",
                ja: "アカウントは削除され、この端末のデータは消去されました。",
                ru: "Ваш аккаунт удалён, а данные на этом устройстве очищены.",
                es: "Tu cuenta se eliminó y se borraron los datos de este dispositivo.",
                ko: "계정이 삭제되었고 이 기기의 데이터가 정리되었습니다.",
                de: "Dein Konto wurde gelöscht und die Daten auf diesem Gerät wurden entfernt."
            ))
            Button(language.pick(en: "Done", zh: "完成", fr: "Terminé", ja: "完了", ru: "Готово", es: "Listo", ko: "완료", de: "Fertig")) {
                LioTripPassStore.shared.configure(entitlementSyncHandler: nil)
                LioCallLioLifecycleCoordinator.shared.terminateForSignOut()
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
                    LioTripPassStore.shared.configure(entitlementSyncHandler: nil)
                    LioCallLioLifecycleCoordinator.shared.terminateForSignOut()
                    LioLiveActivityRoute.shared.clear()
                    LioVisaStayCountdownStore.clear()
                    liveActivityController?.invalidateAndCancelPending()
                    await liveActivityController?.handleAccountDeletion()
                }
        } else if value.unavailable || value.unknown {
            Text(language.pick(
                en: "Account deletion information is temporarily unavailable. Keep this device connected.",
                zh: "暂时无法显示注销信息，请保持联网。",
                fr: "Les informations de suppression sont temporairement indisponibles. Gardez cet appareil connecté.",
                ja: "削除状況を一時的に取得できません。この端末をオンラインのままにしてください。",
                ru: "Сведения об удалении аккаунта временно недоступны. Не отключайте устройство от сети.",
                es: "La información de eliminación no está disponible ahora. Mantén este dispositivo conectado.",
                ko: "계정 삭제 정보를 잠시 불러올 수 없습니다. 이 기기의 네트워크 연결을 유지해 주세요.",
                de: "Informationen zur Kontolöschung sind vorübergehend nicht verfügbar. Bitte bleib online."
            ))
        } else if value.businessStopped {
            Text(language.pick(
                en: "You can’t use this account on this device while cleanup continues.",
                zh: "清理期间，暂时无法在本机使用此账号。",
                fr: "Vous ne pouvez pas utiliser ce compte sur cet appareil pendant le nettoyage.",
                ja: "データ整理が完了するまで、この端末でアカウントは利用できません。",
                ru: "Пока идёт очистка, использовать этот аккаунт на этом устройстве нельзя.",
                es: "No puedes usar esta cuenta en este dispositivo mientras continúa la limpieza.",
                ko: "데이터 정리가 진행되는 동안 이 기기에서 이 계정을 사용할 수 없습니다.",
                de: "Während der Bereinigung kannst du dieses Konto auf diesem Gerät nicht nutzen."
            ))
                .task(id: value.businessStopped) {
                    LioTripPassStore.shared.configure(entitlementSyncHandler: nil)
                    LioCallLioLifecycleCoordinator.shared.terminateForSignOut()
                    LioLiveActivityRoute.shared.clear()
                    LioVisaStayCountdownStore.clear()
                    liveActivityController?.invalidateAndCancelPending()
                    await liveActivityController?.handleAccountDeletion()
                }
        }
        if host.busy || value.preparing { ProgressView() }
        if value.canReview {
            Button(language.pick(en: "Continue", zh: "继续", fr: "Continuer", ja: "続ける", ru: "Продолжить", es: "Continuar", ko: "계속", de: "Weiter")) { host.perform(.review) }
                .disabled(host.busy)
        }
        if value.canConfirm {
            Toggle(language.pick(
                en: "I understand that this deletes my account and its data.",
                zh: "我已了解，注销会删除我的账号和数据。",
                fr: "Je comprends que cela supprime mon compte et ses données.",
                ja: "アカウントとデータが削除されることを理解しました。",
                ru: "Я понимаю, что это удалит мой аккаунт и его данные.",
                es: "Entiendo que esto elimina mi cuenta y sus datos.",
                ko: "계정과 데이터가 삭제된다는 점을 이해했습니다.",
                de: "Mir ist bewusst, dass mein Konto und seine Daten gelöscht werden."
            ), isOn: $confirmed)
            Button(language.pick(
                en: "Delete my account",
                zh: "注销我的账号",
                fr: "Supprimer mon compte",
                ja: "アカウントを削除する",
                ru: "Удалить мой аккаунт",
                es: "Eliminar mi cuenta",
                ko: "내 계정 삭제",
                de: "Mein Konto löschen"
            ), role: .destructive) {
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
            Button(language.pick(
                en: "Clear data on this device",
                zh: "清除本机数据",
                fr: "Effacer les données de cet appareil",
                ja: "この端末のデータを消去",
                ru: "Очистить данные на устройстве",
                es: "Borrar datos en este dispositivo",
                ko: "이 기기의 데이터 지우기",
                de: "Daten auf diesem Gerät löschen"
            ), role: .destructive) {
                host.perform(.cleanDevice)
            }
            .disabled(host.busy)
        }
        if value.canFinalizeControls {
            Button(language.pick(
                en: "Finish clearing this device",
                zh: "清理本机剩余数据",
                fr: "Terminer le nettoyage de l’appareil",
                ja: "端末の残りデータを消去完了",
                ru: "Завершить очистку устройства",
                es: "Finalizar limpieza del dispositivo",
                ko: "기기 잔여 데이터 정리 완료",
                de: "Gerätebereinigung abschließen"
            ), role: .destructive) {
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
                          selectLanguage: { shell.selectLanguage($0.shellLanguage) }) {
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
        case .checking:
            language.pick(en: "Signing you in…", zh: "正在登录…", fr: "Connexion…", ja: "サインイン中…", ru: "Выполняется вход…", es: "Iniciando sesión…", ko: "로그인 중…", de: "Anmeldung läuft…")
        case .expired:
            language.pick(en: "Your sign-in expired. Please sign in again.", zh: "登录已过期，请重新登录。", fr: "Votre session a expiré. Veuillez vous reconnecter.", ja: "サインインの有効期限が切れました。もう一度サインインしてください。", ru: "Сеанс входа истёк. Пожалуйста, войдите снова.", es: "Tu sesión caducó. Vuelve a iniciar sesión.", ko: "로그인이 만료되었습니다. 다시 로그인해 주세요.", de: "Deine Anmeldung ist abgelaufen. Bitte melde dich erneut an.")
        case .rejected:
            language.pick(en: "We couldn’t sign you in. Please try again or email admin@go2china.space.", zh: "暂时无法登录，请重试或发邮件至 admin@go2china.space。", fr: "Connexion impossible. Réessayez ou écrivez à admin@go2china.space.", ja: "サインインできませんでした。もう一度お試しいただくか、admin@go2china.space までご連絡ください。", ru: "Не удалось войти. Попробуйте снова или напишите на admin@go2china.space.", es: "No pudimos iniciar sesión. Inténtalo de nuevo o escribe a admin@go2china.space.", ko: "로그인할 수 없습니다. 다시 시도하거나 admin@go2china.space로 문의해 주세요.", de: "Anmeldung fehlgeschlagen. Versuche es erneut oder schreib an admin@go2china.space.")
        case .networkUnknown:
            language.pick(en: "We couldn’t sign you in. Check your connection and try again.", zh: "暂时无法登录，请检查网络后重试。", fr: "Connexion impossible. Vérifiez votre réseau et réessayez.", ja: "サインインできませんでした。通信環境をご確認のうえ再試行してください。", ru: "Не удалось войти. Проверьте соединение и попробуйте снова.", es: "No pudimos iniciar sesión. Comprueba tu conexión e inténtalo de nuevo.", ko: "로그인할 수 없습니다. 네트워크 연결을 확인한 뒤 다시 시도해 주세요.", de: "Anmeldung fehlgeschlagen. Prüfe deine Verbindung und versuche es erneut.")
        case .responseUnavailable:
            language.pick(en: "Sign-in could not be completed. Please try again or email admin@go2china.space.", zh: "登录暂未完成，请重试或发邮件至 admin@go2china.space。", fr: "La connexion n’a pas pu aboutir. Réessayez ou écrivez à admin@go2china.space.", ja: "サインインを完了できませんでした。再試行するか、admin@go2china.space までご連絡ください。", ru: "Не удалось завершить вход. Попробуйте снова или напишите на admin@go2china.space.", es: "No se pudo completar el inicio de sesión. Inténtalo de nuevo o escribe a admin@go2china.space.", ko: "로그인을 완료하지 못했습니다. 다시 시도하거나 admin@go2china.space로 문의해 주세요.", de: "Die Anmeldung konnte nicht abgeschlossen werden. Versuche es erneut oder schreib an admin@go2china.space.")
        case .storageUnavailable where accounts.savedSignInUnreadable:
            language.pick(en: "Your saved sign-in couldn’t be opened on this phone. Please sign in again.", zh: "这台手机上保存的登录打不开了，请重新登录。", fr: "Votre connexion enregistrée n’a pas pu être ouverte sur ce téléphone. Veuillez vous reconnecter.", ja: "この端末に保存されたサインイン情報を開けませんでした。もう一度サインインしてください。", ru: "Сохранённый вход не удалось открыть на этом телефоне. Пожалуйста, войдите снова.", es: "No se pudo abrir tu sesión guardada en este teléfono. Vuelve a iniciar sesión.", ko: "이 기기에 저장된 로그인 정보를 열 수 없습니다. 다시 로그인해 주세요.", de: "Deine gespeicherte Anmeldung konnte auf diesem Telefon nicht geöffnet werden. Bitte melde dich erneut an.")
        case .storageUnavailable:
            language.pick(en: "Sign-in is temporarily unavailable.", zh: "暂时无法登录。", fr: "La connexion est temporairement indisponible.", ja: "現在サインインは利用できません。", ru: "Вход временно недоступен.", es: "El inicio de sesión no está disponible temporalmente.", ko: "지금은 로그인할 수 없습니다.", de: "Die Anmeldung ist vorübergehend nicht verfügbar.")
        case .signedOut where triedRestore:
            language.pick(en: "Please sign in to continue.", zh: "请先登录以继续。", fr: "Veuillez vous connecter pour continuer.", ja: "続けるにはサインインしてください。", ru: "Пожалуйста, войдите, чтобы продолжить.", es: "Inicia sesión para continuar.", ko: "계속하려면 로그인해 주세요.", de: "Bitte melde dich an, um fortzufahren.")
        case .paused, .signedOut, .signedIn: nil
        }
        #else
        switch accounts.state {
        case .checking:
            language.pick(en: "Signing you in…", zh: "正在登录…", fr: "Connexion…", ja: "サインイン中…", ru: "Выполняется вход…", es: "Iniciando sesión…", ko: "로그인 중…", de: "Anmeldung läuft…")
        case .expired:
            language.pick(en: "Your sign-in expired. Use an invitation code to sign in again.", zh: "登录已过期，请使用邀请码重新登录。", fr: "Votre session a expiré. Utilisez un code d’invitation pour vous reconnecter.", ja: "サインインの有効期限が切れました。招待コードでもう一度サインインしてください。", ru: "Сеанс входа истёк. Используйте код приглашения для повторного входа.", es: "Tu sesión caducó. Usa un código de invitación para volver a entrar.", ko: "로그인이 만료되었습니다. 초대 코드로 다시 로그인해 주세요.", de: "Deine Anmeldung ist abgelaufen. Melde dich mit einem Einladungscode erneut an.")
        case .rejected:
            language.pick(en: "We couldn’t sign you in. Ask your demo organizer for access.", zh: "暂时无法登录，请联系演示组织者。", fr: "Connexion impossible. Demandez l’accès à votre organisateur.", ja: "サインインできませんでした。デモ担当者にお問い合わせください。", ru: "Не удалось войти. Обратитесь к организатору демо.", es: "No pudimos iniciar sesión. Pide acceso al organizador de la demo.", ko: "로그인할 수 없습니다. 데모 담당자에게 문의해 주세요.", de: "Anmeldung fehlgeschlagen. Bitte wende dich an die Demo-Organisation.")
        case .networkUnknown:
            language.pick(en: "We couldn’t sign you in. Check your connection and try again.", zh: "暂时无法登录，请检查网络后重试。", fr: "Connexion impossible. Vérifiez votre réseau et réessayez.", ja: "サインインできませんでした。通信環境をご確認のうえ再試行してください。", ru: "Не удалось войти. Проверьте соединение и попробуйте снова.", es: "No pudimos iniciar sesión. Comprueba tu conexión e inténtalo de nuevo.", ko: "로그인할 수 없습니다. 네트워크 연결을 확인한 뒤 다시 시도해 주세요.", de: "Anmeldung fehlgeschlagen. Prüfe deine Verbindung und versuche es erneut.")
        case .responseUnavailable:
            language.pick(en: "Sign-in could not be completed. Share the problem notes from the information page with your demo organizer.", zh: "登录暂未完成。请把说明页中的问题记录提供给演示组织者。", fr: "La connexion n’a pas pu aboutir. Partagez les notes d’incident de la page d’informations avec votre organisateur.", ja: "サインインを完了できませんでした。案内ページの問題メモをデモ担当者へ共有してください。", ru: "Не удалось завершить вход. Передайте заметки о проблеме со страницы информации организатору.", es: "No se pudo completar el inicio de sesión. Comparte las notas de incidencias de la página de información con el organizador.", ko: "로그인을 완료하지 못했습니다. 안내 페이지의 문제 기록을 데모 담당자에게 공유해 주세요.", de: "Die Anmeldung konnte nicht abgeschlossen werden. Teile die Problemhinweise der Infoseite mit der Demo-Organisation.")
        case .storageUnavailable where accounts.savedSignInUnreadable:
            language.pick(en: "Your saved sign-in couldn’t be opened on this phone. Please sign in again.", zh: "这台手机上保存的登录打不开了，请重新登录。", fr: "Votre connexion enregistrée n’a pas pu être ouverte sur ce téléphone. Veuillez vous reconnecter.", ja: "この端末に保存されたサインイン情報を開けませんでした。もう一度サインインしてください。", ru: "Сохранённый вход не удалось открыть на этом телефоне. Пожалуйста, войдите снова.", es: "No se pudo abrir tu sesión guardada en este teléfono. Vuelve a iniciar sesión.", ko: "이 기기에 저장된 로그인 정보를 열 수 없습니다. 다시 로그인해 주세요.", de: "Deine gespeicherte Anmeldung konnte auf diesem Telefon nicht geöffnet werden. Bitte melde dich erneut an.")
        case .storageUnavailable:
            language.pick(en: "Sign-in is temporarily unavailable.", zh: "暂时无法登录。", fr: "La connexion est temporairement indisponible.", ja: "現在サインインは利用できません。", ru: "Вход временно недоступен.", es: "El inicio de sesión no está disponible temporalmente.", ko: "지금은 로그인할 수 없습니다.", de: "Die Anmeldung ist vorübergehend nicht verfügbar.")
        case .signedOut where triedRestore:
            language.pick(en: "Enter an invitation code to sign in.", zh: "请输入邀请码登录。", fr: "Saisissez un code d’invitation pour vous connecter.", ja: "招待コードを入力してサインインしてください。", ru: "Введите код приглашения для входа.", es: "Introduce un código de invitación para iniciar sesión.", ko: "초대 코드를 입력해 로그인해 주세요.", de: "Gib zum Anmelden einen Einladungscode ein.")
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
