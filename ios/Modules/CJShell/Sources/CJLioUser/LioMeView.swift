#if os(iOS)
import CJRunClient
import SwiftUI

private struct LioCloseMemoryKey: EnvironmentKey {
    static let defaultValue: (@MainActor () -> Void)? = nil
}

public extension EnvironmentValues {
    /// Set when the memory page is presented from Me; the page shows Done on its root and calls this.
    var lioCloseMemory: (@MainActor () -> Void)? {
        get { self[LioCloseMemoryKey.self] }
        set { self[LioCloseMemoryKey.self] = newValue }
    }
}

struct LioMeView: View {
    let language: LioLanguage
    let memory: AnyView?
    let pages: LioMePages?
    @State private var showingMemory = false
    @Environment(LioMeAvatarModel.self) private var setupAvatar: LioMeAvatarModel?
    @State private var localAvatar = LioMeAvatarModel()
    private var avatar: LioMeAvatarModel { setupAvatar ?? localAvatar }
    @Environment(\.lioAvatarClient) private var avatarClient
    @Environment(\.lioMeSession) private var session
    /// #2010: the memory item a trip canvas's label asked for; the memory page shows it when it is still saved.
    @State private var memoryItem: String?
    @State private var copiedProblemNotes = false
    @State private var sealTrigger = 0
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @Environment(LioRouter.self) private var router: LioRouter?
    @Environment(\.lioLocationConsent) private var locationConsent
    @Environment(\.lioChatReviewConsent) private var chatReviewConsent
    @Environment(\.lioConsent) private var consent
    @Environment(\.lioOpenOfflineEmergencyCard) private var openOfflineEmergencyCard

    var body: some View {
        Group {
            if let pages = LioMePages.rebuilt(pages, language: language) {
                LioMeHomePage(avatar: avatar, language: language, pages: pages, memoryPage: memory)
            } else {
                current
            }
        }
        .task(id: session?.available == false ? nil : avatarClient?.sessionID) {
            guard session?.available != false else { return }
            await avatar.load(avatarClient)
        }
    }

    private var current: some View {
        NavigationStack {
            LioSettingsScrollPage {
                VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                    header
                    if avatar.notice != nil { LioAvatarStatus(language: language, model: avatar) }
                }
                .padding(.horizontal, LioTheme.Spacing.xs)
                LioSettingsGroupCard {
                    // The memory page owns its NavigationStack (it was a tab root), so it is presented on its
                    // own instead of being pushed into this stack: no stack inside a stack (#1458 review).
                    Button { showingMemory = true } label: {
                        row(language.pick(
                            en: "My memory",
                            zh: "我的记忆",
                            fr: "Ma mémoire",
                            ja: "マイメモリ",
                            ru: "Моя память",
                            es: "Mi memoria",
                            ko: "내 메모리",
                            de: "Mein Speicher"
                        ), symbol: "bookmark.fill", prominent: true,
                            detail: language.pick(
                                en: "What Lio remembers about you",
                                zh: "Lio 记住的你的偏好",
                                fr: "Ce que Lio retient de vous",
                                ja: "Lio が覚えているあなたの好み",
                                ru: "Что Lio помнит о вас",
                                es: "Lo que Lio recuerda sobre ti",
                                ko: "Lio가 기억하는 내 선호",
                                de: "Was Lio sich über dich merkt"
                            ),
                            trailingChevron: true)
                    }
                    .buttonStyle(.plain)
                    .accessibilityIdentifier("lio.me.memory")
                    // #1747: AI processing, on or off.
                    if let consent {
                        LioSettingsRowDivider()
                        NavigationLink {
                            LioPrivacyView(language: language, consent: consent)
                        } label: {
                            row(LioConsentCopy.privacyTitle(language), symbol: "lock.shield",
                                detail: consent.aiProcessing
                                    ? language.pick(
                                        en: "AI processing is on",
                                        zh: "AI 处理已开启",
                                        fr: "Traitement IA activé",
                                        ja: "AI 処理はオンです",
                                        ru: "ИИ-обработка включена",
                                        es: "Procesamiento IA activado",
                                        ko: "AI 처리가 켜져 있습니다",
                                        de: "KI-Verarbeitung ist aktiv"
                                    )
                                    : language.pick(
                                        en: "AI processing is off",
                                        zh: "AI 处理已关闭",
                                        fr: "Traitement IA désactivé",
                                        ja: "AI 処理はオフです",
                                        ru: "ИИ-обработка выключена",
                                        es: "Procesamiento IA desactivado",
                                        ko: "AI 처리가 꺼져 있습니다",
                                        de: "KI-Verarbeitung ist aus"
                                    ),
                                trailingChevron: true)
                        }
                        .buttonStyle(.plain)
                        .accessibilityIdentifier("lio.me.privacy")
                    }
                    // #2790: where no consent record is kept (previews), Me → Privacy holds only the chat review choice.
                    if consent == nil, let chatReviewConsent {
                        LioSettingsRowDivider()
                        NavigationLink {
                            LioChatReviewPrivacyView(language: language, consent: chatReviewConsent)
                        } label: {
                            row(LioConsentCopy.privacyTitle(language), symbol: "lock.shield",
                                detail: LioChatReviewConsentCopy.settingTitle(language),
                                trailingChevron: true)
                        }
                        .buttonStyle(.plain)
                        .accessibilityIdentifier("lio.me.privacy")
                    }
                    // #1748: where the in-app location choice is turned off (or on again).
                    if let locationConsent {
                        LioSettingsRowDivider()
                        NavigationLink {
                            LioLocationSettingsView(language: language, consent: locationConsent)
                        } label: {
                            row(language.pick(
                                en: "Location",
                                zh: "位置",
                                fr: "Localisation",
                                ja: "位置情報",
                                ru: "Геолокация",
                                es: "Ubicación",
                                ko: "위치",
                                de: "Standort"
                            ), symbol: "location",
                                detail: locationConsent.withdrawalIssue != nil
                                    ? language.pick(
                                        en: "Review location settings",
                                        zh: "请检查位置设置",
                                        fr: "Vérifier les réglages de localisation",
                                        ja: "位置情報の設定を確認してください",
                                        ru: "Проверьте настройки геолокации",
                                        es: "Revisa los ajustes de ubicación",
                                        ko: "위치 설정을 확인해 주세요",
                                        de: "Standorteinstellungen prüfen"
                                    )
                                    : locationConsent.allowed ? LioLocationConsentCopy.meRowOn(language)
                                                                : language.pick(
                                                                    en: "Off",
                                                                    zh: "已关闭",
                                                                    fr: "Désactivé",
                                                                    ja: "オフ",
                                                                    ru: "Выкл.",
                                                                    es: "Desactivado",
                                                                    ko: "꺼짐",
                                                                    de: "Aus"
                                                                ),
                                trailingChevron: true)
                        }
                        .buttonStyle(.plain)
                        .accessibilityIdentifier("lio.me.location")
                    }
                }
                if LioRedesignFlags.current[.share] {
                    inviteSection
                }
                LioSettingsGroupCard {
                    LioSectionHeader(language.pick(
                        en: "Help and feedback",
                        zh: "帮助与反馈",
                        fr: "Aide et retours",
                        ja: "ヘルプとフィードバック",
                        ru: "Помощь и обратная связь",
                        es: "Ayuda y comentarios",
                        ko: "도움말 및 피드백",
                        de: "Hilfe und Feedback"
                    ))
                } content: {
                    VStack(alignment: .leading, spacing: 4) {
                        Text(language.pick(
                            en: "Report a problem",
                            zh: "反馈问题",
                            fr: "Signaler un problème",
                            ja: "問題を報告",
                            ru: "Сообщить о проблеме",
                            es: "Informar de un problema",
                            ko: "문제 신고",
                            de: "Problem melden"
                        ))
                            .font(.body)
                            .foregroundStyle(LioTheme.ink)
                            .multilineTextAlignment(.leading)
                            .fixedSize(horizontal: false, vertical: true)
                        Text(language.pick(
                            en: "Share a screenshot, the copied issue record and the time by email to admin@go2china.space.",
                            zh: "请将截图、复制的问题记录和发生时间发送邮件至 admin@go2china.space。",
                            fr: "Envoyez une capture d’écran, le journal copié et l’heure par e-mail à admin@go2china.space.",
                            ja: "スクリーンショット、コピーした問題メモ、発生時刻を admin@go2china.space 宛にメールでお送りください。",
                            ru: "Отправьте скриншот, скопированную запись о проблеме и время на admin@go2china.space.",
                            es: "Envía una captura de pantalla, el registro copiado y la hora por correo a admin@go2china.space.",
                            ko: "스크린샷, 복사한 문제 기록 및 발생 시각을 admin@go2china.space로 이메일 전송해 주세요.",
                            de: "Sende einen Screenshot, das kopierte Problemprotokoll und die Uhrzeit per E-Mail an admin@go2china.space."
                        ))
                            .font(.subheadline)
                            .foregroundStyle(LioTheme.inkSecondary)
                            .multilineTextAlignment(.leading)
                            .fixedSize(horizontal: false, vertical: true)
                        // R1 (#2782): the record the text mentions can be copied here; it only reads the notes
                        // already kept on this device, nothing is sent.
                        if !LioDiagnosticLog.shared.entries.isEmpty {
                            Button {
                                UIPasteboard.general.string = LioDiagnosticLog.shared.text(language)
                                withAnimation(LioMemoryCapsuleMotion.animation(reduceMotion: reduceMotion)) {
                                    copiedProblemNotes = true
                                }
                                sealTrigger += 1
                            } label: {
                                Text(copiedProblemNotes
                                    ? language.pick(
                                        en: "Copied",
                                        zh: "已复制",
                                        fr: "Copié",
                                        ja: "コピー済み",
                                        ru: "Скопировано",
                                        es: "Copiado",
                                        ko: "복사됨",
                                        de: "Kopiert"
                                    )
                                    : language.pick(
                                        en: "Copy issue record",
                                        zh: "复制问题记录",
                                        fr: "Copier le journal du problème",
                                        ja: "問題メモをコピー",
                                        ru: "Скопировать запись о проблеме",
                                        es: "Copiar registro del problema",
                                        ko: "문제 기록 복사",
                                        de: "Problemprotokoll kopieren"
                                    ))
                                    .foregroundStyle(LioTheme.ink)
                                    .multilineTextAlignment(.leading)
                                    .fixedSize(horizontal: false, vertical: true)
                                    .frame(maxWidth: .infinity, minHeight: 44, alignment: .leading)
                                    .contentShape(Rectangle())
                            }
                            .buttonStyle(.plain)
                            .accessibilityIdentifier("lio.me.copy-problem-notes")
                        }
                    }
                    .padding(.vertical, 4)
                    .frame(maxWidth: .infinity, alignment: .leading)
                }
                if LioAppStoreReleaseFeature.showsTripPassStore() {
                    tripPassEntry
                }
                if LioAppStoreReleaseFeature.showsPlaceholderSubscription() {
                    previews
                }
            }
            .navigationTitle(language.pick(
                en: "Me",
                zh: "我的",
                fr: "Moi",
                ja: "マイページ",
                ru: "Профиль",
                es: "Yo",
                ko: "나",
                de: "Ich"
            ))
            .lioNavigationBarBackground(alwaysVisible: false)
            .lioSealCelebration(
                trigger: sealTrigger,
                text: "已定",
                sub: "COPIED",
                accessibilityLabel: language.pick(
                    en: "Copied",
                    zh: "已复制",
                    fr: "Copié",
                    ja: "コピー済み",
                    ru: "Скопировано",
                    es: "Copiado",
                    ko: "복사됨",
                    de: "Kopiert"
                )
            )
        }
        .tint(LioTheme.vermilion)
        .sheet(isPresented: $showingMemory, onDismiss: { memoryItem = nil }) { memorySheet }
        .onChange(of: router?.memoryRequest, initial: true) { _, request in
            guard let request, let router else { return }
            memoryItem = request.itemID
            showingMemory = true
            router.memoryRequest = nil
        }
    }

    private var tripPassEntry: some View {
        LioSettingsGroupCard {
            LioSectionHeader(language.pick(
                en: "Trip Pass",
                zh: "出行通行证",
                fr: "Trip Pass",
                ja: "Trip Pass",
                ru: "Trip Pass",
                es: "Trip Pass",
                ko: "Trip Pass",
                de: "Trip Pass"
            ))
        } content: {
            NavigationLink {
                LioSubscriptionView(language: language)
            } label: {
                row(
                    language.pick(
                        en: "Go2China Trip Pass",
                        zh: "Go2China 通行证",
                        fr: "Go2China Trip Pass",
                        ja: "Go2China Trip Pass",
                        ru: "Go2China Trip Pass",
                        es: "Go2China Trip Pass",
                        ko: "Go2China 트립 패스",
                        de: "Go2China Trip Pass"
                    ),
                    symbol: "sparkles",
                    detail: language.pick(
                        en: "Non-renewing 7–30 day passes via App Store",
                        zh: "非自动续期 7–30 天出行通行证 · App Store 购买",
                        fr: "Pass 7–30 jours sans renouvellement via App Store",
                        ja: "自動更新なし 7〜30日間パス（App Store）",
                        ru: "Разовые пропуска на 7–30 дней в App Store",
                        es: "Pases de 7–30 días sin renovación vía App Store",
                        ko: "자동 갱신 없는 7–30일 패스 · App Store 결제",
                        de: "Einmalpässe für 7–30 Tage im App Store (ohne Abo)"
                    ),
                    trailingChevron: true
                )
            }
            .buttonStyle(.plain)
            .accessibilityIdentifier("lio.me.subscription")
        }
    }

    private var previews: some View {
        LioSettingsGroupCard {
            LioSectionHeader(language.pick(
                en: "Previews",
                zh: "功能预览",
                fr: "Aperçus",
                ja: "プレビュー",
                ru: "Предпросмотр",
                es: "Vistas previas",
                ko: "미리보기",
                de: "Vorschau"
            ))
        } content: {
            NavigationLink {
                LioProfilePreview(language: language)
            } label: {
                row(language.pick(
                    en: "Profile",
                    zh: "个人信息",
                    fr: "Profil",
                    ja: "プロフィール",
                    ru: "Профиль",
                    es: "Perfil",
                    ko: "프로필",
                    de: "Profil"
                ), symbol: "person.text.rectangle",
                    detail: language.pick(
                        en: "Read-only preview",
                        zh: "仅供预览，暂不能编辑",
                        fr: "Aperçu en lecture seule",
                        ja: "閲覧専用プレビュー",
                        ru: "Только просмотр",
                        es: "Vista previa de solo lectura",
                        ko: "읽기 전용 미리보기",
                        de: "Schreibgeschützte Vorschau"
                    ),
                    trailingChevron: true)
            }
            .buttonStyle(.plain)
            .accessibilityIdentifier("lio.me.profile")
        }
    }

    private var inviteSection: some View {
        LioSettingsGroupCard {
            LioArrivalInviteEntry(language: language, trailingChevron: true)
                .buttonStyle(.plain)
        }
    }

    /// The memory page keeps its own NavigationStack and puts Done in its own navigation bar (via
    /// `lioCloseMemory`), so nothing covers its back or keyboard Done buttons (#1489 follow-up).
    @ViewBuilder private var memorySheet: some View {
        if let memory {
            memory.environment(\.lioCloseMemory) { showingMemory = false }
                .environment(\.lioOpenMemoryItem, memoryItem)
        } else {
            NavigationStack {
                unavailable
                    .toolbar {
                        ToolbarItem(placement: .confirmationAction) {
                            let doneTitle = language.pick(
                                en: "Done",
                                zh: "完成",
                                fr: "Terminé",
                                ja: "完了",
                                ru: "Готово",
                                es: "Listo",
                                ko: "완료",
                                de: "Fertig"
                            )
                            Button { showingMemory = false } label: {
                                RunReadableText(text: doneTitle, color: LioTheme.vermilion)
                                    .fixedSize()
                                    .frame(minHeight: 44)
                            }
                            .accessibilityLabel(doneTitle)
                            .accessibilityIdentifier("lio.me.memory.done")
                        }
                    }
            }
            .tint(LioTheme.vermilion)
        }
    }

    private var header: some View {
        HStack(spacing: LioTheme.Spacing.sm) {
            LioMeAvatarSlot(language: language, model: avatar) {
                Text("G")
                    .font(LioTheme.display(.title).weight(.bold))
                    .foregroundStyle(LioTheme.onVermilion)
                    .frame(width: 60, height: 60)
                    .background(LioTheme.vermilion, in: Circle())
                    .accessibilityHidden(true)
            }
            VStack(alignment: .leading, spacing: 4) {
                Text(language.pick(
                    en: "Traveller",
                    zh: "旅行者",
                    fr: "Voyageur",
                    ja: "トラベラー",
                    ru: "Путешественник",
                    es: "Viajero",
                    ko: "여행자",
                    de: "Reisender"
                ))
                    .font(LioTheme.display(.title2).weight(.semibold))
                    .foregroundStyle(LioTheme.ink)
                    .fixedSize(horizontal: false, vertical: true)
                if LioAppStoreReleaseFeature.showsBetaChrome() {
                    Text(language.pick(
                        en: "Internal tester",
                        zh: "内部测试账号",
                        fr: "Testeur interne",
                        ja: "社内テスター",
                        ru: "Внутренний тестер",
                        es: "Evaluador interno",
                        ko: "내부 테스터",
                        de: "Interner Tester"
                    ))
                        .font(.footnote.weight(.medium))
                        .foregroundStyle(LioTheme.jade)
                        .padding(.horizontal, 10).padding(.vertical, 4)
                        // Jade text on the plain surface keeps WCAG AA contrast; a tinted fill fell just short.
                        // A continuous rounded card keeps capsule styling at default sizes without clipping wrapped AX5 lines.
                        .background(LioTheme.surface, in: RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
                        .overlay {
                            RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous)
                                .stroke(LioTheme.jade.opacity(0.5), lineWidth: 1)
                        }
                        .fixedSize(horizontal: false, vertical: true)
                }
            }
            Spacer(minLength: 0)
            if let openOfflineEmergencyCard {
                Button {
                    openOfflineEmergencyCard()
                } label: {
                    Image(systemName: "sos.circle")
                        .font(.system(size: 20, weight: .regular))
                        .foregroundStyle(LioGlassPalette.sos)
                        .frame(width: 44, height: 44)
                        .contentShape(Circle())
                }
                .buttonStyle(.plain)
                .lioFloatingSurface(Circle(), interactive: true, style: .clear)
                .accessibilityLabel(LioV4FocusCopy.emergencyTitle(language))
                .accessibilityHint(LioV4FocusCopy.emergencyHelpAccessibilityHint(language))
                .accessibilityIdentifier("lio.v4.me.sos")
            }
        }
        .padding(.vertical, LioTheme.Spacing.sm)
    }

    private var unavailable: some View {
        Text(language.pick(
            en: "Nothing saved yet.",
            zh: "还没有记住的内容。",
            fr: "Rien n’est encore enregistré.",
            ja: "まだ保存された内容はありません。",
            ru: "Пока ничего не сохранено.",
            es: "Aún no hay nada guardado.",
            ko: "아직 저장된 내용이 없습니다.",
            de: "Noch nichts gespeichert."
        ))
            .foregroundStyle(LioTheme.inkSecondary)
            .frame(maxWidth: .infinity, maxHeight: .infinity)
            .lioPageCanvas()
    }

    private func row(_ title: String, symbol: String, prominent: Bool = false,
                     detail: String, trailingChevron: Bool = false) -> some View {
        HStack(spacing: 12) {
            LioMeRowIcon(symbol)
            VStack(alignment: .leading, spacing: 2) {
                Text(title)
                    .font(prominent ? .headline : .body)
                    .foregroundStyle(LioTheme.ink)
                Text(detail)
                    .font(.subheadline)
                    .foregroundStyle(LioTheme.inkSecondary)
            }
            .multilineTextAlignment(.leading)
            .fixedSize(horizontal: false, vertical: true)
            .frame(maxWidth: .infinity, alignment: .leading)
            if trailingChevron {
                Image(systemName: "chevron.forward")
                    .font(.footnote.weight(.semibold))
                    .foregroundStyle(LioTheme.inkSecondary)
                    .accessibilityHidden(true)
            }
        }
        .padding(.vertical, 4)
        .frame(maxWidth: .infinity, minHeight: 52, alignment: .leading)
        .contentShape(Rectangle())
    }
}

/// Profile page proposal: fields gathered from saved memory, editable later.
private struct LioProfilePreview: View {
    let language: LioLanguage

    var body: some View {
        let notSet = language.pick(
            en: "Not set",
            zh: "未设置",
            fr: "Non défini",
            ja: "未設定",
            ru: "Не указано",
            es: "Sin definir",
            ko: "미설정",
            de: "Nicht festgelegt"
        )
        List {
            Section {
                field(language.pick(
                    en: "What Lio calls you",
                    zh: "称呼",
                    fr: "Nom utilisé par Lio",
                    ja: "Lio からの呼び方",
                    ru: "Как Lio к вам обращается",
                    es: "Cómo te llama Lio",
                    ko: "Lio가 부르는 이름",
                    de: "Wie Lio dich nennt"
                ), notSet)
                field(language.pick(
                    en: "Home country",
                    zh: "常住国家",
                    fr: "Pays de résidence",
                    ja: "居住国",
                    ru: "Страна проживания",
                    es: "País de residencia",
                    ko: "거주 국가",
                    de: "Wohnsitzland"
                ), notSet)
                field(language.pick(
                    en: "Languages",
                    zh: "语言",
                    fr: "Langues",
                    ja: "言語",
                    ru: "Языки",
                    es: "Idiomas",
                    ko: "언어",
                    de: "Sprachen"
                ), language.pick(
                    en: "English",
                    zh: "中文",
                    fr: "Français",
                    ja: "日本語",
                    ru: "Русский",
                    es: "Español",
                    ko: "한국어",
                    de: "Deutsch"
                ))
                field(language.pick(
                    en: "Food and travel style",
                    zh: "饮食与出行偏好",
                    fr: "Cuisine et style de voyage",
                    ja: "食事と旅のスタイル",
                    ru: "Еда и стиль поездок",
                    es: "Comida y estilo de viaje",
                    ko: "음식 및 여행 스타일",
                    de: "Essen und Reisestil"
                ),
                      language.pick(
                          en: "From your memory",
                          zh: "来自「我的记忆」",
                          fr: "Depuis votre mémoire",
                          ja: "マイメモリより",
                          ru: "Из вашей памяти",
                          es: "De tu memoria",
                          ko: "내 메모리에서",
                          de: "Aus deinem Speicher"
                      ))
            } footer: {
                Text(language.pick(
                    en: "Lio fills these in from what you tell it. You can change or clear them any time.",
                    zh: "Lio 会根据你说过的内容整理这些信息，你可以随时修改或清除。",
                    fr: "Lio complète ces informations d’après ce que vous lui dites. Vous pouvez les modifier ou les effacer à tout moment.",
                    ja: "Lio はあなたの会話内容からこれらを整理します。いつでも変更・消去できます。",
                    ru: "Lio заполняет эти поля на основе ваших слов. Вы можете изменить или очистить их в любой момент.",
                    es: "Lio completa estos datos con lo que le cuentas. Puedes cambiarlos o borrarlos cuando quieras.",
                    ko: "Lio가 대화 내용을 바탕으로 정리해 두며, 언제든 수정하거나 지울 수 있습니다.",
                    de: "Lio füllt dies anhand deiner Angaben aus. Du kannst es jederzeit ändern oder löschen."
                ))
                    .foregroundStyle(LioTheme.ink)
            }
            .lioRow()
        }
        .lioPage()
        .navigationTitle(language.pick(
            en: "Profile",
            zh: "个人信息",
            fr: "Profil",
            ja: "プロフィール",
            ru: "Профиль",
            es: "Perfil",
            ko: "프로필",
            de: "Profil"
        ))
        .navigationBarTitleDisplayMode(.inline)
    }

    private func field(_ title: String, _ value: String) -> some View {
        HStack {
            Text(title)
            Spacer(minLength: 8)
            Text(value).foregroundStyle(LioTheme.inkSecondary)
        }
        .frame(minHeight: 44)
    }
}

/// StoreKit 2 Trip Pass store (ADR-0006 2026-12-28 revision): real Apple IAP for digital passes,
/// strictly separated from external physical-service perks (Apple 3.1.1 & 3.1.3(e)).
struct LioSubscriptionView: View {
    let language: LioLanguage
    @State private var store: LioTripPassStore
    private let ownsStoreLifecycle: Bool

    init(language: LioLanguage, store: LioTripPassStore? = nil) {
        self.language = language
        if let customStore = store {
            _store = State(initialValue: customStore)
            self.ownsStoreLifecycle = true
        } else {
            _store = State(initialValue: LioTripPassStore.shared)
            self.ownsStoreLifecycle = false
        }
    }

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.md) {
                headerBanner
                if let active = store.activeEntitlement {
                    activePassCard(active)
                }
                if store.catalogAvailability == .offlineOrSandboxFallback {
                    offlineBanner
                }
                if let noticeText = store.noticeMessage(language) {
                    Text(noticeText)
                        .font(.subheadline)
                        .foregroundStyle(LioTheme.ink)
                        .padding(LioTheme.Spacing.sm)
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
                        .accessibilityIdentifier("lio.subscription.notice")
                }
                ForEach(LioSubscriptionPlans.plans) { plan in
                    planCard(plan)
                }
                voicePacksSection
                restoreRow
                comparison
                guaranteesCard
            }
            .padding(18)
        }
        .lioPageCanvas()
        .navigationTitle(language.pick(
            en: "Go2China Trip Pass",
            zh: "Go2China 通行证",
            fr: "Go2China Trip Pass",
            ja: "Go2China Trip Pass",
            ru: "Go2China Trip Pass",
            es: "Go2China Trip Pass",
            ko: "Go2China 트립 패스",
            de: "Go2China Trip Pass"
        ))
        .navigationBarTitleDisplayMode(.inline)
        .task {
            store.startObservingTransactions()
            await store.loadCatalogAndEntitlements()
        }
        .onDisappear {
            if ownsStoreLifecycle {
                store.stopObservingTransactions()
            }
        }
    }

    private var headerBanner: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            Text(language.pick(
                en: "Pay once for your China trip — 7 to 30 day passes never auto-renew. Only China Business Annual renews yearly.",
                zh: "按趟付费、安心出行：7–30 天通行证到期不自动续费；仅商旅年卡按年续期。",
                fr: "Payez une seule fois pour votre séjour : les pass 7–30 jours ne se renouvellent pas automatiquement. Seul le Pass Business Annuel est renouvelable.",
                ja: "旅行ごとの1回払い：7〜30日間パスは自動更新されません。ビジネス年パスのみ年額自動更新です。",
                ru: "Оплата один раз за поездку: пропуска на 7–30 дней не продлеваются автоматически. Автопродление только у годового бизнес-пропуска.",
                es: "Paga una vez por tu viaje: los pases de 7 a 30 días nunca se renuevan solos. Solo el Pase Business Anual se renueva al año.",
                ko: "여행마다 한 번만 결제하세요. 7–30일 패스는 자동 갱신되지 않으며 비즈니스 연간 패스만 매년 갱신됩니다.",
                de: "Einmal zahlen für deine Chinareise: Pässe für 7 bis 30 Tage verlängern sich nie automatisch. Nur der China Business Jahrespass verlängert sich jährlich."
            ))
            .font(.subheadline)
            .foregroundStyle(LioTheme.inkSecondary)
            Text(language.pick(
                en: "Emergency P0 safety help is always free, and your saved memory is never deleted when a pass expires.",
                zh: "P0 紧急安全协助永久免费；通行证到期后你的记忆永远不会被系统删除。",
                fr: "L'aide d'urgence P0 reste toujours gratuite et votre mémoire enregistrée n'est jamais supprimée à l'expiration.",
                ja: "緊急P0安全サポートは常に無料。パス期限切れでも保存メモリは削除されません。",
                ru: "Экстренная помощь P0 всегда бесплатна, а сохранённая память не удаляется после окончания пропуска.",
                es: "La ayuda de emergencia P0 es siempre gratuita y tu memoria guardada nunca se borra al vencer un pase.",
                ko: "긴급 P0 안전 지원은 항상 무료이며 패스가 만료되어도 저장된 메모리는 삭제되지 않습니다.",
                de: "Notfallhilfe (P0) ist immer kostenlos, und dein gespeicherter Verlauf wird bei Ablauf eines Passes niemals gelöscht."
            ))
            .font(.footnote)
            .foregroundStyle(LioTheme.jade)
        }
    }

    private func activePassCard(_ entitlement: LioTripPassEntitlementState) -> some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            HStack {
                Text(language.pick(
                    en: "Active Pass",
                    zh: "当前有效通行证",
                    fr: "Pass actif",
                    ja: "有効なパス",
                    ru: "Активный пропуск",
                    es: "Pase activo",
                    ko: "활성 패스",
                    de: "Aktiver Pass"
                ))
                    .font(.caption.weight(.semibold))
                    .foregroundStyle(LioTheme.jade)
                Spacer(minLength: 8)
                let expiry = entitlement.formattedExpiryDate(language: language)
                Text(language.pick(
                    en: "Through \(expiry)",
                    zh: "有效期至 \(expiry)",
                    fr: "Valable jusqu'au \(expiry)",
                    ja: "\(expiry) まで有効",
                    ru: "Действует до \(expiry)",
                    es: "Válido hasta \(expiry)",
                    ko: "\(expiry)까지 유효",
                    de: "Gültig bis \(expiry)"
                ))
                .font(.caption)
                .foregroundStyle(LioTheme.inkSecondary)
            }
            Text(entitlement.plan.localizedName(language))
                .font(LioTheme.display(.title3).weight(.bold))
                .foregroundStyle(LioTheme.ink)
            Text(
                entitlement.syncedWithAccount
                    ? entitlement.plan.physicalPerksSummary(language)
                    : LioSubscriptionPlans.localize(
                        language,
                        en: "Sign in to sync member eSIM & airport pickup coupons to Travel Wallet.",
                        zh: "登录账号后即可在旅行卡包中同步会员 eSIM 与接机抵扣券。",
                        ja: "サインインすると会員eSIM・空港送迎クーポンが同期されます。",
                        ko: "로그인하면 회원 eSIM 및 공항 픽업 쿠폰이 동기화됩니다.",
                        fr: "Connectez-vous pour synchroniser vos coupons eSIM et transfert.",
                        es: "Inicia sesión para sincronizar tus cupones de eSIM y traslado.",
                        ru: "Войдите в аккаунт для синхронизации купонов eSIM и трансфера.",
                        de: "Melde dich an, um deine eSIM- und Flughafentransfer-Gutscheine ins Reise-Wallet zu synchronisieren."
                    )
            )
                .font(.footnote)
                .foregroundStyle(LioTheme.inkSecondary)
        }
        .padding(LioTheme.Spacing.md)
        .frame(maxWidth: .infinity, alignment: .leading)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
        .overlay {
            RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous)
                .stroke(LioTheme.jade, lineWidth: 1.5)
        }
        .accessibilityIdentifier("lio.subscription.active")
    }

    private var offlineBanner: some View {
        HStack(alignment: .top, spacing: LioTheme.Spacing.xs) {
            Image(systemName: "wifi.slash")
                .foregroundStyle(LioTheme.gold)
                .accessibilityHidden(true)
            VStack(alignment: .leading, spacing: 4) {
                Text(language.pick(
                    en: "Offline or App Store sandbox mode",
                    zh: "离线或沙盒降级模式",
                    fr: "Mode hors ligne ou sandbox App Store",
                    ja: "オフラインまたはApp Storeサンドボックス",
                    ru: "Офлайн или режим песочницы App Store",
                    es: "Modo sin conexión o sandbox de App Store",
                    ko: "오프라인 또는 App Store 샌드박스 모드",
                    de: "Offline- oder App-Store-Sandbox-Modus"
                ))
                    .font(.subheadline.weight(.semibold))
                    .foregroundStyle(LioTheme.ink)
                Text(language.pick(
                    en: "Showing reference USD prices while App Store products are unreachable. Reconnect to purchase or restore.",
                    zh: "暂未连接 App Store 商品目录，以下仅展示美元参考价，联网后即可购买或恢复。",
                    fr: "Prix indicatifs en USD affichés tant que l'App Store est inaccessible. Reconnectez-vous pour acheter ou restaurer.",
                    ja: "App Storeに接続できないため参考USD価格を表示中です。再接続後に購入・復元できます。",
                    ru: "Показаны ориентировочные цены в USD, пока App Store недоступен. Подключитесь к сети для покупки или восстановления.",
                    es: "Mostrando precios de referencia en USD mientras App Store no responde. Reconéctate para comprar o restaurar.",
                    ko: "App Store에 연결할 수 없어 USD 참고 가격을 표시 중입니다. 재연결 후 구매하거나 복원하세요.",
                    de: "Es werden USD-Richtpreise angezeigt, solange App-Store-Produkte nicht erreichbar sind. Zum Kaufen oder Wiederherstellen erneut verbinden."
                ))
                .font(.footnote)
                .foregroundStyle(LioTheme.inkSecondary)
                Button(language.pick(
                    en: "Retry App Store",
                    zh: "重新连接 App Store",
                    fr: "Réessayer App Store",
                    ja: "App Storeへ再接続",
                    ru: "Повторить подключение",
                    es: "Reintentar App Store",
                    ko: "App Store 다시 연결",
                    de: "App Store erneut laden"
                )) {
                    Task { await store.loadCatalogAndEntitlements() }
                }
                .font(.footnote.weight(.semibold))
                .foregroundStyle(LioTheme.vermilion)
                .accessibilityIdentifier("lio.subscription.retry")
            }
        }
        .padding(LioTheme.Spacing.md)
        .frame(maxWidth: .infinity, alignment: .leading)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
        .accessibilityIdentifier("lio.subscription.offline")
    }

    private func planCard(_ plan: LioSubscriptionPlans.Plan) -> some View {
        let isActivePlan = store.activeEntitlement?.plan.id == plan.id
        let isPurchasing = store.purchasingProductID == plan.appleProductID
        let priceDisplay = store.displayPrice(for: plan)
        return VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            HStack(alignment: .firstTextBaseline) {
                VStack(alignment: .leading, spacing: 2) {
                    HStack(spacing: 6) {
                        Text(plan.localizedName(language))
                            .font(LioTheme.display(.title3).weight(.bold))
                            .foregroundStyle(LioTheme.ink)
                        if plan.highlighted {
                            Text(language.pick(
                                en: "Popular",
                                zh: "主推",
                                fr: "Populaire",
                                ja: "人気",
                                ru: "Хит",
                                es: "Popular",
                                ko: "인기",
                                de: "Beliebt"
                            ))
                                .font(.caption.weight(.semibold))
                                .lineLimit(1)
                                .fixedSize()
                                .foregroundStyle(LioTheme.onVermilion)
                                .padding(.horizontal, 8).padding(.vertical, 3)
                                .background(LioTheme.vermilion, in: Capsule())
                        }
                    }
                    Text(plan.localizedSubtitle(language))
                        .font(.footnote)
                        .foregroundStyle(LioTheme.inkSecondary)
                }
                Spacer(minLength: 8)
                VStack(alignment: .trailing, spacing: 2) {
                    Text(priceDisplay)
                        .font(.title3.weight(.semibold))
                        .monospacedDigit()
                        .foregroundStyle(LioTheme.ink)
                    Text(plan.billingKind.unitSuffix(language))
                        .font(.caption)
                        .foregroundStyle(LioTheme.inkSecondary)
                }
            }
            Text("\(plan.durationLabel(language)) · \(plan.billingKind.label(language))")
                .font(.caption)
                .foregroundStyle(LioTheme.inkSecondary)
            Text(plan.physicalPerksSummary(language))
                .font(.caption)
                .foregroundStyle(LioTheme.jade)
            Button {
                Task { await store.purchase(plan) }
            } label: {
                if isPurchasing {
                    ProgressView()
                        .frame(maxWidth: .infinity)
                } else if isActivePlan {
                    Text(language.pick(
                        en: "Active on this Apple ID",
                        zh: "当前已生效",
                        fr: "Actif sur cet identifiant Apple",
                        ja: "このApple IDで有効",
                        ru: "Активен для этого Apple ID",
                        es: "Activo en este Apple ID",
                        ko: "이 Apple ID에서 활성",
                        de: "Für diese Apple-ID aktiv"
                    ))
                } else if store.canPurchaseFromStoreKit {
                    Text(language.pick(
                        en: "Buy with App Store · \(priceDisplay)",
                        zh: "通过 App Store 购买 · \(priceDisplay)",
                        fr: "Acheter via App Store · \(priceDisplay)",
                        ja: "App Storeで購入 · \(priceDisplay)",
                        ru: "Купить в App Store · \(priceDisplay)",
                        es: "Comprar en App Store · \(priceDisplay)",
                        ko: "App Store에서 구매 · \(priceDisplay)",
                        de: "Über App Store kaufen · \(priceDisplay)"
                    ))
                } else {
                    Text(language.pick(
                        en: "Reconnect to purchase",
                        zh: "联网后即可购买",
                        fr: "Reconnectez-vous pour acheter",
                        ja: "再接続して購入",
                        ru: "Подключитесь для покупки",
                        es: "Reconéctate para comprar",
                        ko: "재연결 후 구매",
                        de: "Zum Kaufen erneut verbinden"
                    ))
                }
            }
            .buttonStyle(LioSecondaryButtonStyle())
            .disabled(isActivePlan || isPurchasing || !store.canPurchaseFromStoreKit)
            .accessibilityIdentifier("lio.subscription.\(plan.id)")
        }
        .padding(LioTheme.Spacing.md)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
        .overlay {
            if plan.highlighted {
                RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous)
                    .stroke(LioTheme.vermilion, lineWidth: 1.5)
            }
        }
    }

    private var voicePacksSection: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            Text(verbatim: LioCallLioCopy.voicePackSectionTitle.text(language))
                .font(.headline)
                .foregroundStyle(LioTheme.ink)
            Text(verbatim: LioCallLioCopy.voicePackSectionSubtitle.text(language))
                .font(.caption)
                .foregroundStyle(LioTheme.inkSecondary)
                .fixedSize(horizontal: false, vertical: true)
            if !store.isAccountSyncConfigured {
                Text(verbatim: LioCallLioCopy.signInRequiredToPurchaseVoicePack.text(language))
                    .font(.footnote.weight(.medium))
                    .foregroundStyle(LioTheme.gold)
                    .fixedSize(horizontal: false, vertical: true)
                    .padding(LioTheme.Spacing.sm)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous))
                    .accessibilityIdentifier("lio.subscription.voice-packs.signin-required")
            }
            ForEach(LioSubscriptionPlans.voicePacks) { pack in
                let priceDisplay = store.displayPrice(for: pack)
                let isPurchasing = store.purchasingProductID == pack.appleProductID
                let canPurchase = store.canPurchaseFromStoreKit && store.isAccountSyncConfigured
                VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                    HStack(alignment: .firstTextBaseline) {
                        Text(verbatim: pack.localizedName(language))
                            .font(.subheadline.weight(.bold))
                            .foregroundStyle(LioTheme.ink)
                        Spacer(minLength: LioTheme.Spacing.xs)
                        Text(verbatim: priceDisplay)
                            .font(.headline.weight(.semibold))
                            .monospacedDigit()
                            .foregroundStyle(LioTheme.ink)
                    }
                    Text(verbatim: pack.localizedSubtitle(language))
                        .font(.caption)
                        .foregroundStyle(LioTheme.inkSecondary)
                        .fixedSize(horizontal: false, vertical: true)
                    Text(verbatim: pack.validityLabel(language))
                        .font(.caption2.weight(.medium))
                        .foregroundStyle(LioTheme.jade)
                    Button {
                        Task { await store.purchaseVoicePack(pack) }
                    } label: {
                        if isPurchasing {
                            ProgressView()
                                .frame(maxWidth: .infinity)
                        } else if !store.isAccountSyncConfigured {
                            Text(verbatim: LioCallLioCopy.signInRequiredToPurchaseVoicePack.text(language))
                                .fixedSize(horizontal: false, vertical: true)
                        } else if store.canPurchaseFromStoreKit {
                            Text(verbatim: "\(LioCallLioCopy.topUpMinutesButton.text(language)) · \(priceDisplay)")
                        } else {
                            Text(language.pick(
                                en: "Reconnect to purchase",
                                zh: "联网后即可购买",
                                fr: "Reconnectez-vous pour acheter",
                                ja: "再接続して購入",
                                ru: "Подключитесь для покупки",
                                es: "Reconéctate para comprar",
                                ko: "재연결 후 구매",
                                de: "Zum Kaufen erneut verbinden"
                            ))
                        }
                    }
                    .buttonStyle(LioSecondaryButtonStyle())
                    .disabled(isPurchasing || !canPurchase)
                    .accessibilityIdentifier("lio.subscription.\(pack.id)")
                }
                .padding(LioTheme.Spacing.md)
                .frame(maxWidth: .infinity, alignment: .leading)
                .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
            }
        }
        .accessibilityIdentifier("lio.subscription.voice-packs")
    }

    private var restoreRow: some View {
        Button {
            Task { await store.restorePurchases() }
        } label: {
            if store.isRestoring {
                ProgressView()
            } else {
                Text(language.pick(
                    en: "Restore App Store purchases",
                    zh: "恢复 App Store 购买记录",
                    fr: "Restaurer les achats App Store",
                    ja: "App Storeの購入を復元",
                    ru: "Восстановить покупки App Store",
                    es: "Restaurar compras de App Store",
                    ko: "App Store 구매 복원",
                    de: "App-Store-Käufe wiederherstellen"
                ))
                    .font(.subheadline.weight(.medium))
            }
        }
        .buttonStyle(LioSecondaryButtonStyle())
        .disabled(store.isRestoring)
        .accessibilityIdentifier("lio.subscription.restore")
    }

    private var comparison: some View {
        VStack(alignment: .leading, spacing: 0) {
            Text(language.pick(
                en: "Compare passes",
                zh: "通行证权益对比",
                fr: "Comparer les pass",
                ja: "パス特典を比較",
                ru: "Сравнение пропусков",
                es: "Comparar pases",
                ko: "패스 혜택 비교",
                de: "Pässe vergleichen"
            ))
                .font(.headline)
                .padding(.bottom, LioTheme.Spacing.xs)
            ScrollView(.horizontal, showsIndicators: false) {
                VStack(alignment: .leading, spacing: 0) {
                    HStack {
                        Text(language.pick(
                            en: "Feature",
                            zh: "权益",
                            fr: "Avantage",
                            ja: "特典",
                            ru: "Опция",
                            es: "Ventaja",
                            ko: "혜택",
                            de: "Funktion"
                        ))
                            .font(.footnote.weight(.semibold))
                            .frame(width: 132, alignment: .leading)
                        ForEach(LioSubscriptionPlans.plans) { plan in
                            Text(store.displayPrice(for: plan))
                                .font(.footnote.weight(.semibold))
                                .monospacedDigit()
                                .frame(width: 68)
                        }
                    }
                    .padding(.vertical, 6)
                    ForEach(LioSubscriptionPlans.benefits) { benefit in
                        Divider().overlay(LioTheme.hairline)
                        HStack {
                            Text(benefit.localizedTitle(language))
                                .font(.footnote)
                                .frame(width: 132, alignment: .leading)
                            ForEach(Array(benefit.values.enumerated()), id: \.offset) { _, value in
                                cell(value).frame(width: 68)
                            }
                        }
                        .padding(.vertical, 8)
                    }
                }
            }
        }
        .padding(LioTheme.Spacing.md)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
    }

    private var guaranteesCard: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            Text(language.pick(
                en: "Billing & privacy terms",
                zh: "计费与隐私说明",
                fr: "Facturation et confidentialité",
                ja: "課金とプライバシー条件",
                ru: "Условия оплаты и конфиденциальности",
                es: "Facturación y privacidad",
                ko: "결제 및 개인정보 안내",
                de: "Abrechnung & Datenschutz"
            ))
                .font(.subheadline.weight(.semibold))
                .foregroundStyle(LioTheme.ink)
            Text(language.pick(
                en: "Digital Trip Passes are billed through Apple In-App Purchase. External travel services (eSIM, airport pickup) are settled separately from App Store billing.",
                zh: "数字通行证通过 Apple App 内购买结算。实体旅行服务（eSIM、接机）与 App Store 账单完全分离，互不混结。",
                fr: "Les Trip Pass numériques sont facturés via Apple In-App Purchase. Les services externes (eSIM, transfert) sont réglés séparément.",
                ja: "デジタルTrip PassはAppleアプリ内課金で決済されます。eSIMや空港送迎など外部サービスは別会計です。",
                ru: "Цифровые Trip Pass оплачиваются через Apple In-App Purchase. Внешние услуги (eSIM, трансфер) оплачиваются отдельно.",
                es: "Los Trip Pass digitales se cobran mediante Apple In-App Purchase. Los servicios externos (eSIM, traslado) se facturan por separado.",
                ko: "디지털 Trip Pass는 Apple 인앱 결제로 청구됩니다. eSIM 및 공항 픽업 등 외부 서비스는 별도로 정산됩니다.",
                de: "Digitale Trip Pässe werden über Apple In-App-Käufe abgerechnet. Externe Reisedienste (eSIM, Flughafentransfer) werden getrennt vom App Store abgerechnet."
            ))
            .font(.caption)
            .foregroundStyle(LioTheme.inkSecondary)
            Text(language.pick(
                en: "China Business Annual renews yearly unless cancelled at least 24 hours before renewal in Apple Account Settings.",
                zh: "商旅年卡按年自动续期，可随时在 Apple 账号设置中提前 24 小时取消。",
                fr: "Le Pass Business Annuel se renouvelle chaque année sauf annulation au moins 24 h avant dans les réglages Apple.",
                ja: "中国ビジネス年パスは更新24時間前までにAppleアカウント設定で解約しない限り年額自動更新されます。",
                ru: "Годовой бизнес-пропуск продлевается ежегодно, если не отменить его минимум за 24 часа в настройках Apple.",
                es: "El Pase Business Anual se renueva anualmente salvo cancelación al menos 24 horas antes en ajustes de Apple.",
                ko: "중국 비즈니스 연간 패스는 갱신 24시간 전까지 Apple 계정 설정에서 해지하지 않으면 매년 자동 갱신됩니다.",
                de: "Der China Business Jahrespass verlängert sich jährlich, sofern er nicht mindestens 24 Stunden vorher in den Apple-Kontoeinstellungen gekündigt wird."
            ))
            .font(.caption)
            .foregroundStyle(LioTheme.inkSecondary)
            HStack(spacing: LioTheme.Spacing.md) {
                Link(
                    LioSubscriptionPlans.localize(
                        language,
                        en: "Terms of Use (EULA)",
                        zh: "使用条款（EULA）",
                        ja: "利用規約（EULA）",
                        ko: "이용약관 (EULA)",
                        fr: "Conditions d’utilisation",
                        es: "Términos de uso",
                        ru: "Условия использования",
                        de: "Nutzungsbedingungen (EULA)"
                    ),
                    destination: LioAppStoreReleaseFeature.termsURL
                )
                .font(.caption.weight(.semibold))
                .foregroundStyle(LioTheme.vermilion)
                .accessibilityIdentifier("lio.subscription.terms")

                Link(
                    LioSubscriptionPlans.localize(
                        language,
                        en: "Privacy Policy",
                        zh: "隐私政策",
                        ja: "プライバシーポリシー",
                        ko: "개인정보 처리방침",
                        fr: "Politique de confidentialité",
                        es: "Política de privacidad",
                        ru: "Политика конфиденциальности",
                        de: "Datenschutzerklärung"
                    ),
                    destination: LioAppStoreReleaseFeature.privacyURL
                )
                .font(.caption.weight(.semibold))
                .foregroundStyle(LioTheme.vermilion)
                .accessibilityIdentifier("lio.subscription.privacy")
            }
            .padding(.top, 4)
        }
        .padding(LioTheme.Spacing.md)
        .frame(maxWidth: .infinity, alignment: .leading)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
    }

    @ViewBuilder private func cell(_ value: LioSubscriptionPlans.Benefit.Value) -> some View {
        switch value {
        case .included:
            Image(systemName: "checkmark").foregroundStyle(LioTheme.jade)
                .accessibilityLabel(value.localized(language))
        case .excluded:
            Text("—").foregroundStyle(LioTheme.inkSecondary)
                .accessibilityLabel(value.localized(language))
        case .text:
            Text(value.localized(language)).font(.caption).multilineTextAlignment(.center)
        }
    }
}
#endif
