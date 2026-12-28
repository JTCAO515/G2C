#if os(iOS)
import SwiftUI

private struct LioChatHomeEnabledKey: EnvironmentKey {
    static let defaultValue = LioRedesignFlags.current[.chatHome]
}

extension EnvironmentValues {
    var lioChatHomeEnabled: Bool {
        get { self[LioChatHomeEnabledKey.self] }
        set { self[LioChatHomeEnabledKey.self] = newValue }
    }
}

/// The known-empty chat only. Both ideas and shortcuts write to the same existing draft action.
struct LioChatHomeView: View {
    let language: LioLanguage
    let tripStore: LioTripHomeStore?
    var sharedTripModel: LioTripHomeModel? = nil
    let plans: [LioPlanSummary]
    let messageDirectory: URL?
    let sessionIsCurrent: @MainActor () -> Bool
    let openTrip: () -> Void
    let useDraft: (String) -> Void
    /// #3432 (`G2C_RD_NO_HOME_PILLS_ENABLED`): off removes the Eat/Go/See/Stay row; the input asks the same questions.
    var showsShortcuts = LioRedesignFlags.current.showsChatHomeShortcuts
    /// True when opening an existing conversation or restoring history (never repeat the welcome card).
    var hasRestoredHistory = false
    /// Suppresses daytime recommendation banners while the traveller is handling an urgent issue.
    var urgentActive = false
    /// Account-scoped key namespace for local banner/welcome dismissals.
    var dismissScope = "local"

    @Environment(\.scenePhase) private var scenePhase
    @Environment(\.dynamicTypeSize) private var typeSize
    @Environment(\.lioTaxiEntry) private var taxiEntry
    @Environment(\.lioHotelFinder) private var hotelFinder
    @Environment(\.lioReminderScope) private var reminderScope
    @Environment(\.lioReturnHotelModel) private var returnHotelModel
    @Environment(LioRouter.self) private var router: LioRouter?
    @LioNationalityBinding private var nationality
    @State private var trip: TripRead?
    /// #2328: the lion's pose; a shortcut tap changes it and makes the lion hop.
    @State private var pose: LioChatHomePose = .hello
    @State private var hops = 0
    @State private var dismissedBannerKeys: Set<String> = []
    @State private var dismissedBannerScope = ""
    @State private var welcomeDismissed = false

    private var debugHidesWelcome: Bool {
        #if DEBUG
        ProcessInfo.processInfo.arguments.contains("--lio-hide-welcome")
        #else
        false
        #endif
    }

    private struct TripRead {
        let model: LioTripHomeModel
        let tools: LioTripHomeTools
        let hasHotel: Bool?
    }

    private struct Refresh: Equatable {
        let store: UUID?
        let tab: LioTab?
        let active: Bool
        let language: LioLanguage
        let dismissScope: String
    }

    private var routableTools: Set<LioTool> {
        guard router?.toolsShown == true else { return [] }
        var context = LioToolContext(language: language)
        context.taxiEntry = taxiEntry
        context.hotelFinder = hotelFinder
        return Set(LioToolCatalog.visible(context.availability()))
    }

    var body: some View {
        TimelineView(.everyMinute) { clock in
            let context = tripDisplay(at: clock.date)
            let showWelcome = context.map {
                LioWelcomeEntry.shouldShow(
                    hasRestoredHistory: hasRestoredHistory,
                    hasTrip: $0.hasTrip,
                    dismissed: debugHidesWelcome || welcomeDismissed || LioStageBannerDismissals.isWelcomeDismissed(scope: dismissScope)
                )
            } ?? false
            VStack(alignment: .leading, spacing: LioTheme.Spacing.md) {
                if let banner = context?.banner,
                   banner.situation != .firstUse,
                   !(dismissedBannerScope == dismissScope && dismissedBannerKeys.contains(banner.dismissalKey.rawValue)),
                   !LioStageBannerDismissals.isDismissed(banner.dismissalKey, scope: dismissScope) {
                    LioStageBannerView(
                        copy: banner,
                        language: language,
                        open: { if banner.actionOpensTrips { openTrip() } },
                        dismiss: {
                            LioStageBannerDismissals.dismiss(banner.dismissalKey, scope: dismissScope)
                            if dismissedBannerScope != dismissScope {
                                dismissedBannerScope = dismissScope
                                dismissedBannerKeys = []
                            }
                            dismissedBannerKeys.insert(banner.dismissalKey.rawValue)
                        }
                    )
                } else if showWelcome {
                    LioWelcomeEntryCard(
                        language: language,
                        select: { entry in
                            LioStageBannerDismissals.dismissWelcome(scope: dismissScope)
                            welcomeDismissed = true
                            useDraft(entry.starterDraft(language))
                        },
                        skip: {
                            LioStageBannerDismissals.dismissWelcome(scope: dismissScope)
                            welcomeDismissed = true
                        }
                    )
                }
                // SPEC §10: after signing in, the lion with the greeting rows, then the shortcuts.
                // Only the shortcut row changes the pose, so without it the lion keeps its greeting.
                LioChatHomeLion(pose: showsShortcuts ? pose : .hello, hops: hops, language: language)
                    .lioHandoffEntrance(.greetingRow)
                    .lioHandoffFocus()
                Group {
                    if showsShortcuts && !showWelcome {
                        shortcuts
                    }
                    if let context {
                        ideas(city: context.ideaCity)
                    }
                }
                .lioHandoffEntrance(.shortcuts)
            }
        }
        .onChange(of: dismissScope) { _, newScope in
            dismissedBannerScope = newScope
            dismissedBannerKeys = []
            welcomeDismissed = LioStageBannerDismissals.isWelcomeDismissed(scope: newScope)
        }
        .task(id: Refresh(store: tripStore?.id, tab: router?.tab, active: scenePhase == .active,
                          language: language, dismissScope: dismissScope)) {
            guard scenePhase == .active, router?.tab == .chat || router == nil else { return }
            if dismissedBannerScope != dismissScope {
                dismissedBannerScope = dismissScope
                dismissedBannerKeys = []
            }
            welcomeDismissed = LioStageBannerDismissals.isWelcomeDismissed(scope: dismissScope)
            let model: LioTripHomeModel
            if let sharedTripModel, sharedTripModel.storeID == tripStore?.id {
                model = sharedTripModel
                model.reload()
            } else {
                model = LioTripHomeModel(store: tripStore)
            }
            let tools = LioTripHomeTools.fromBuild(messageDirectory: messageDirectory, isCurrent: sessionIsCurrent,
                arrival: LioTripHomeArrival.fromBuild(language: language),
                reminderScope: reminderScope ?? LioAttractionReminderScope(account: nil))
            let hasHotel: Bool?
            if let returnHotelModel, returnHotelModel.store != nil {
                hasHotel = returnHotelModel.hotel != nil
            } else {
                hasHotel = tools.hotelStore.map { _ in tools.savedHotel() != nil }
            }
            trip = TripRead(model: model, tools: tools, hasHotel: hasHotel)
        }
        .accessibilityElement(children: .contain)
        .accessibilityIdentifier("lio.chat-home")
    }

    private func tripDisplay(at date: Date) -> (hasTrip: Bool, banner: LioStageBannerCopy?, ideaCity: String?)? {
        guard let trip, trip.model.storeID == tripStore?.id else { return nil }
        let profile = trip.model.profile
        let timeZone = TimeZone.current
        let checklist = LioTripChecklist(.init(now: date, timeZone: timeZone, profile: profile, plans: plans,
            endedPlanIDs: trip.model.endedPlanIDs, ticks: trip.model.ticks,
            entry: trip.tools.arrival?.entry(profile, nationality, date),
            arrivalChecklist: trip.tools.arrival?.checklist(), hotelSaved: trip.hasHotel, showCards: trip.tools.showCards,
            attractionBooking: trip.tools.reminders != nil,
            reminderScope: trip.tools.reminders?.scope ?? LioAttractionReminderScope(account: nil),
            business: trip.tools.business, routableTools: routableTools))
        let city = profile?.cityID.flatMap(LioMetroCity.named)
        let label = city?.name(in: language) ?? checklist.plan?.title ?? language.pick(
            en: "Your China trip",
            zh: "这趟中国之行",
            fr: "Votre voyage en Chine",
            ja: "中国旅行",
            ru: "Ваша поездка в Китай",
            es: "Tu viaje a China",
            ko: "중국 여행",
            de: "Deine Chinareise"
        )
        let banner = LioStageBannerCopy.resolve(
            hasRestoredHistory: hasRestoredHistory,
            checklist: checklist,
            city: label,
            now: date,
            timeZone: timeZone,
            language: language,
            hotelSaved: trip.hasHotel == true,
            urgentActive: urgentActive
        )
        return (checklist.hasTrip, banner, checklist.hasTrip ? city?.id : "beijing")
    }

    @ViewBuilder private func ideas(city: String?) -> some View {
        let cards = LioChatIdea.cards(city: city)
        if !cards.isEmpty {
            // #2328: ideas are lines of text; the lion is the picture.
            VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                ForEach(cards.prefix(3)) { idea in
                    LioIdeaLine(idea: idea, language: language, useDraft: useDraft)
                }
            }
            .accessibilityElement(children: .contain)
            .accessibilityIdentifier("lio.chat-home.ideas")
        }
    }

    /// Four tiles in a row; at accessibility text sizes two rows of two, so the labels are not squeezed.
    private var shortcuts: some View {
        let rows: [[Shortcut]] = typeSize.isAccessibilitySize ? [[.eat, .go], [.see, .stay]] : [Shortcut.allCases]
        return VStack(spacing: LioTheme.Spacing.xs) {
            ForEach(rows, id: \.first) { row in
                HStack(spacing: LioTheme.Spacing.xs) {
                    ForEach(row, id: \.rawValue) { shortcutTile($0) }
                }
            }
        }
    }

    private func shortcutTile(_ shortcut: Shortcut) -> some View {
        let label = shortcut.label(language)
        let selected = pose == shortcut.pose
        return Button {
            pose = shortcut.pose
            hops += 1
            useDraft(shortcut.prefix(language))
        } label: {
            VStack(spacing: LioTheme.Spacing.xxs) {
                shortcutFigure(shortcut)
                    .frame(width: LioTheme.ChatHomeLion.shortcutSide, height: LioTheme.ChatHomeLion.shortcutSide)
                    .accessibilityHidden(true)
                Text(label).lioTypeface(.meta).foregroundStyle(LioTheme.ink)
                    .multilineTextAlignment(.center)
                    .lineLimit(typeSize.isAccessibilitySize ? nil : 1)
                    .minimumScaleFactor(0.8)
            }
            .padding(.vertical, LioTheme.Spacing.xs)
            .frame(maxWidth: .infinity, minHeight: 44)
            .lioElevatedCard(cornerRadius: LioTheme.Radius.card)
            .overlay {
                if selected {
                    RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous)
                        .strokeBorder(LioTheme.vermilion, lineWidth: LioTheme.GlyphBadge.stroke)
                }
            }
            .contentShape(Rectangle())
        }
        .buttonStyle(.lioHapticPressableCard)
        .accessibilityLabel(label)
        .accessibilityHint(language.pick(
            en: "Adds a starter. Finish your question, then send it.",
            zh: "填入开头，补充问题后自行发送。",
            fr: "Ajoute un début de phrase. Complétez votre question puis envoyez-la.",
            ja: "質問の書き出しを入力します。続きを入力して送信してください。",
            ru: "Подставляет начало фразы. Допишите вопрос и отправьте.",
            es: "Añade un inicio de pregunta. Complétala y envíala.",
            ko: "질문 시작 문구를 채워줘요. 내용을 이어서 보낼 수 있어요.",
            de: "Fügt einen Satzanfang ein. Ergänze deine Frage und sende sie ab."
        ))
        .accessibilityAddTraits(selected ? .isSelected : [])
        .accessibilityIdentifier("lio.example.\(shortcut.rawValue)")
    }

    /// The shortcut's own little lion; without the bundled sticker, its category pictogram.
    @ViewBuilder private func shortcutFigure(_ shortcut: Shortcut) -> some View {
        if let image = LioRedesignAssets.image(id: shortcut.pose.assetID) {
            image.resizable().scaledToFit()
        } else {
            LioGlyphBadge(shortcut.glyph, size: .header)
        }
    }

    private enum Shortcut: Int, CaseIterable {
        case eat, go, see, stay

        var glyph: Character {
            switch self {
            case .eat: "食"
            case .go: "行"
            case .see: "游"
            case .stay: "住"
            }
        }

        var pose: LioChatHomePose {
            switch self {
            case .eat: .eat
            case .go: .walk
            case .see: .photo
            case .stay: .night
            }
        }

        func label(_ language: LioLanguage) -> String {
            switch self {
            case .eat: language.pick(en: "Eat", zh: "美食", fr: "Repas", ja: "グルメ", ru: "Еда", es: "Comer", ko: "맛집", de: "Essen")
            case .go: language.pick(en: "Go", zh: "出行", fr: "Trajet", ja: "移動", ru: "Дорога", es: "Moverse", ko: "이동", de: "Unterwegs")
            case .see: language.pick(en: "See", zh: "游览", fr: "Visiter", ja: "観光", ru: "Места", es: "Visitar", ko: "관광", de: "Sehen")
            case .stay: language.pick(en: "Stay", zh: "住宿", fr: "Hôtel", ja: "宿泊", ru: "Отель", es: "Dormir", ko: "숙소", de: "Wohnen")
            }
        }

        func prefix(_ language: LioLanguage) -> String {
            switch self {
            case .eat: language.pick(en: "Food: ", zh: "美食：", fr: "Repas : ", ja: "グルメ：", ru: "Еда: ", es: "Comida: ", ko: "맛집: ", de: "Essen: ")
            case .go: language.pick(en: "Getting around: ", zh: "出行：", fr: "Se déplacer : ", ja: "移動：", ru: "Как добраться: ", es: "Cómo moverse: ", ko: "이동: ", de: "Unterwegs: ")
            case .see: language.pick(en: "Sights: ", zh: "景点：", fr: "Visites : ", ja: "観光：", ru: "Достопримечательности: ", es: "Lugares: ", ko: "명소: ", de: "Sehenswertes: ")
            case .stay: language.pick(en: "Where to stay: ", zh: "住宿：", fr: "Où séjourner : ", ja: "宿泊：", ru: "Где остановиться: ", es: "Dónde alojarse: ", ko: "숙소: ", de: "Unterkunft: ")
            }
        }
    }
}
#endif
