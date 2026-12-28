import CJMessageHTTP
import Foundation

/// A received save result is the only evidence used by the decorative stamp.
enum LioChatTripSealState: Equatable {
    case pending, saved

    init(receipt: LioTimelineWire.TripReceipt?) {
        self = receipt?.status == .saved ? .saved : .pending
    }
}

#if os(iOS)
import SwiftUI

extension EnvironmentValues {
    @Entry var lioChatTripFlags = LioRedesignFlags.current
}

struct LioChatTripCard<Content: View>: View {
    let title: String
    let days: Int
    let dates: [String]
    let language: LioLanguage
    /// A received save result: the only evidence the stamp shows as saved. Nothing sends one since the automatic save
    /// was removed (#1994), so the stamp stays pending.
    var receipt: LioTimelineWire.TripReceipt? = nil
    var animateSeal = false
    @ViewBuilder let content: () -> Content
    @Environment(\.lioChatTripFlags) private var flags
    @Environment(\.dynamicTypeSize) private var typeSize
    @State private var press = false

    private var saveState: LioChatTripSealState { .init(receipt: receipt) }

    private var city: LioTimelineWire.CardCity? {
        receipt?.summary?.days.compactMap(\.city).first
    }

    var body: some View {
        if flags[.unroll] || flags[.seal] {
            VStack(alignment: .leading, spacing: 0) {
                if flags[.unroll] { cover }
                if flags[.seal] { stampBand }
                content()
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            .clipShape(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
            .contentShape(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
            .lioElevatedCard(cornerRadius: LioTheme.Radius.card)
            .lioPress(trigger: press, element: .hostCard)
            .onChange(of: saveState, initial: true) { _, state in
                if flags[.seal], state == .saved, animateSeal, !press { press = true }
            }
        } else {
            content()
        }
    }

    private var cover: some View {
        let image = typeSize.isAccessibilitySize ? nil
            : city.flatMap { LioRedesignAssets.image(id: "city.\($0.id).cover.wide") }
        return VStack(alignment: .leading, spacing: LioTheme.Spacing.xxs) {
            Text(verbatim: city?.zh ?? title)
                .lioTypeface(.hanziTitle)
                .accessibilityAddTraits(.isHeader)
            Text(verbatim: summary)
                .lioTypeface(.meta)
        }
        .fixedSize(horizontal: false, vertical: true)
        .foregroundStyle(image == nil ? LioTheme.ink : LioTheme.onPhoto)
        .padding(LioTheme.Spacing.md)
        .frame(maxWidth: .infinity, minHeight: LioTheme.ChatTripCover.height, alignment: .bottomLeading)
        .background {
            GeometryReader { geometry in
                if let image {
                    image.resizable().scaledToFill()
                        .frame(width: geometry.size.width, height: geometry.size.height)
                        .clipped()
                        .contentShape(Rectangle())
                        .overlay(alignment: .bottom) {
                            LioTheme.photoScrim.frame(height: geometry.size.height * LioTheme.photoScrimHeightRatio)
                        }
                        .accessibilityHidden(true)
                } else {
                    LioTheme.surfaceSunken
                }
            }
            .allowsHitTesting(false)
        }
        .accessibilityIdentifier("lio.redesign.trip.cover")
    }

    private var summary: String {
        let ruDuration: String = switch LioPluralCategory.integer(days, for: .russian) {
        case .one: "\(days) день"
        case .few: "\(days) дня"
        case .zero, .two, .many, .other: "\(days) дней"
        }
        let duration = language.pick(
            en: days == 1 ? "1 day" : "\(days) days",
            zh: "\(days) 天",
            fr: days == 1 ? "1 jour" : "\(days) jours",
            ja: "\(days)日間",
            ru: ruDuration,
            es: days == 1 ? "1 día" : "\(days) días",
            ko: "\(days)일",
            de: days == 1 ? "1 Tag" : "\(days) Tage"
        )
        let dateRange = dates.first.map { first in
            let start = LioRoadbook.shortDate(first, language)
            guard let last = dates.last, last != first else { return start }
            let end = LioRoadbook.shortDate(last, language)
            return language == .chinese ? "\(start)–\(end)" : "\(start) – \(end)"
        }
        let cityName = language == .chinese ? nil : city?.en
        return [cityName, duration, dateRange].compactMap { $0 }.joined(separator: " · ")
    }

    private var stampBand: some View {
        let overlapsCover = flags[.unroll]
        return HStack(alignment: .top, spacing: LioTheme.Spacing.sm) {
            Spacer(minLength: 0)
            seal
                .lioPress(trigger: press)
                .alignmentGuide(.top) { dimensions in overlapsCover ? dimensions.height / 2 : 0 }
        }
        .padding(.horizontal, LioTheme.Spacing.md)
        .zIndex(1)
    }
    private var seal: some View {
        let saved = saveState == .saved
        return LioSeal(saved ? "已存" : (language == .chinese ? "待定" : "…"),
                       sub: saved ? "SAVED" : nil, style: saved ? .solid : .pending,
                       accessibilityLabel: saved
                           ? language.pick(en: "Saved", zh: "已保存", fr: "Enregistré", ja: "保存済み", ru: "Сохранено", es: "Guardado", ko: "저장됨", de: "Gespeichert")
                           : language.pick(en: "Save not confirmed", zh: "尚未确认保存", fr: "Enregistrement non confirmé", ja: "保存未確認", ru: "Сохранение не подтверждено", es: "Guardado sin confirmar", ko: "저장 미확인", de: "Speicherung nicht bestätigt"))
    }
}

extension View {
    @ViewBuilder
    func lioChatPlanZoomSource(_ id: Data?, in namespace: Namespace.ID, reduceMotion: Bool) -> some View {
        if #available(iOS 18, *), let id, !reduceMotion {
            matchedTransitionSource(id: id, in: namespace)
        } else {
            self
        }
    }

    @ViewBuilder
    func lioChatPlanZoomDestination(_ id: Data?, in namespace: Namespace.ID, reduceMotion: Bool) -> some View {
        if #available(iOS 18, *), let id, !reduceMotion {
            navigationTransition(.zoom(sourceID: id, in: namespace))
        } else {
            self
        }
    }
}

extension LioTheme {
    enum ChatTripCover {
        static let height: CGFloat = 104
    }
}
#endif
