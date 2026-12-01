#if os(iOS)
import SwiftUI
import UIKit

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
    let plans: [LioPlanSummary]
    let messageDirectory: URL?
    let sessionIsCurrent: @MainActor () -> Bool
    let openTrip: () -> Void
    let useDraft: (String) -> Void

    @Environment(\.scenePhase) private var scenePhase
    @Environment(\.lioTaxiEntry) private var taxiEntry
    @Environment(\.lioHotelFinder) private var hotelFinder
    @Environment(\.lioReminderScope) private var reminderScope
    @Environment(LioRouter.self) private var router: LioRouter?
    @LioNationalityBinding private var nationality
    @State private var trip: TripRead?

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
            VStack(alignment: .leading, spacing: LioTheme.Spacing.md) {
                if let now = context?.now {
                    LioNowStrip(copy: now, action: openTrip)
                }
                greeting
                if let context {
                    ideas(city: context.ideaCity)
                }
                shortcuts
            }
        }
        .task(id: Refresh(store: tripStore?.id, tab: router?.tab, active: scenePhase == .active, language: language)) {
            guard scenePhase == .active, router?.tab == .chat || router == nil else { return }
            let model = LioTripHomeModel(store: tripStore)
            let tools = LioTripHomeTools.fromBuild(messageDirectory: messageDirectory, isCurrent: sessionIsCurrent,
                arrival: LioTripHomeArrival.fromBuild(language: language),
                reminderScope: reminderScope ?? LioAttractionReminderScope(account: nil))
            trip = TripRead(model: model, tools: tools, hasHotel: tools.hotelStore.map { _ in tools.savedHotel() != nil })
        }
        .accessibilityElement(children: .contain)
        .accessibilityIdentifier("lio.chat-home")
    }

    private func tripDisplay(at date: Date) -> (now: LioNowStripCopy?, ideaCity: String?)? {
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
        let label = city?.name(in: language) ?? checklist.plan?.title ?? language.text("Your China trip", "这趟中国之行")
        let now = LioNowStripCopy(checklist: checklist, city: label, now: date, timeZone: timeZone, language: language)
        return (now, now == nil ? "beijing" : city?.id)
    }

    private var greeting: some View {
        let title = language.text("Hi, I'm Lio.", "你好，我是 Lio")
        let subtitle = language.text("Where are you headed?", "这次想去哪儿？")
        return VStack(alignment: .leading, spacing: LioTheme.Spacing.xxs) {
            Text(title)
                .lioTypeface(language == .chinese ? .hanziTitle : .displayEN)
                .foregroundStyle(LioTheme.ink)
                .accessibilityAddTraits(.isHeader)
            Text(subtitle)
                .lioTypeface(.secondary)
                .foregroundStyle(LioTheme.inkSecondary)
        }
        .fixedSize(horizontal: false, vertical: true)
        .accessibilityElement(children: .combine)
        .accessibilityIdentifier("lio.opening")
        .contextMenu {
            Button {
                UIPasteboard.general.string = title + "\n" + subtitle
            } label: {
                Label(language.text("Copy", "复制"), systemImage: "doc.on.doc")
            }
            .accessibilityIdentifier("lio.copy.opening")
        }
    }

    @ViewBuilder private func ideas(city: String?) -> some View {
        let cards = LioChatIdea.cards(city: city)
        if !cards.isEmpty {
            ScrollView(.horizontal, showsIndicators: false) {
                HStack(alignment: .top, spacing: LioTheme.Spacing.sm) {
                    ForEach(cards) { idea in
                        LioIdeaCard(idea: idea, language: language, useDraft: useDraft)
                    }
                }
            }
            .accessibilityIdentifier("lio.chat-home.ideas")
        }
    }

    private var shortcuts: some View {
        ScrollView(.horizontal, showsIndicators: false) {
            HStack(spacing: LioTheme.Spacing.xs) {
                ForEach(Shortcut.allCases, id: \.rawValue) { shortcut in
                    let label = shortcut.label.text(language)
                    Button {
                        useDraft(shortcut.prefix.text(language))
                    } label: {
                        HStack(spacing: LioTheme.Spacing.xxs) {
                            LioGlyphBadge(shortcut.glyph, size: .compact)
                            Text(label).lioTypeface(.meta).foregroundStyle(LioTheme.ink)
                        }
                        .padding(.horizontal, LioTheme.Spacing.xs)
                        .frame(minWidth: 44, minHeight: 44)
                        .fixedSize(horizontal: true, vertical: false)
                        .contentShape(Rectangle())
                    }
                    .buttonStyle(.plain)
                    .accessibilityLabel(label)
                    .accessibilityHint(language.text("Adds a starter. Finish your question, then send it.",
                                                     "填入开头，补充问题后自行发送。"))
                    .accessibilityIdentifier("lio.example.\(shortcut.rawValue)")
                }
            }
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

        var label: LioTripText {
            switch self {
            case .eat: .init(en: "Eat", zh: "美食")
            case .go: .init(en: "Go", zh: "出行")
            case .see: .init(en: "See", zh: "游览")
            case .stay: .init(en: "Stay", zh: "住宿")
            }
        }

        var prefix: LioTripText {
            switch self {
            case .eat: .init(en: "Food: ", zh: "美食：")
            case .go: .init(en: "Getting around: ", zh: "出行：")
            case .see: .init(en: "Sights: ", zh: "景点：")
            case .stay: .init(en: "Where to stay: ", zh: "住宿：")
            }
        }
    }
}
#endif
