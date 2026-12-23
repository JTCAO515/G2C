import CJTripClient
import Foundation

/// What local trip details exist on the phone and would be uploaded after explicit consent (ADR-0014 §8).
struct LioJourneyDeviceImportSummary: Equatable, Sendable {
    var hasArrivalDate: Bool
    var hasFlight: Bool
    var hasHotel: Bool
    var hasPartySize: Bool

    init(hasArrivalDate: Bool = false, hasFlight: Bool = false, hasHotel: Bool = false, hasPartySize: Bool = false) {
        self.hasArrivalDate = hasArrivalDate
        self.hasFlight = hasFlight
        self.hasHotel = hasHotel
        self.hasPartySize = hasPartySize
    }

    var isEmpty: Bool { !hasArrivalDate && !hasFlight && !hasHotel && !hasPartySize }

    /// The categories listed on the consent card, matching privacy policy 1.2 `#trip-sync`.
    func disclosedCategories(_ language: LioLanguage) -> [String] {
        [
            language.text("Arrival date", "抵达日"),
            language.text("Flight", "航班"),
            language.text("Hotel", "酒店"),
            language.text("Number of travelers", "人数")
        ]
    }
}

/// Bilingual copy for the phone-data sync consent card (ADR-0014 §8, privacy policy `#trip-sync`).
enum LioJourneyDeviceImportCopy {
    enum Status: Equatable, Sendable {
        case idle
        case saved
        case alreadyImported
        case declined
        case waiting
        case failed
    }

    static func title(_ language: LioLanguage) -> String {
        language.text("Sync trip details from this phone?", "把手机上的行程信息同步到账号？")
    }

    static func body(_ language: LioLanguage) -> String {
        language.text(
            "If you agree, Lio uploads your arrival date, flight, hotel and number of travelers to your account so your trip stays in sync across Lio.",
            "同意后，我们会把你的抵达日、航班、酒店和人数同步到账号，方便 Lio 结合这些信息安排行程。"
        )
    }

    static func editAndRetention(_ language: LioLanguage) -> String {
        language.text(
            "You can edit or delete these details anytime on the trip page. Earlier revisions and change history stay with your account until you close your account.",
            "你可以随时在行程页修改或删除这些信息。之前的修订和修改记录会随你的账号保存，直到注销账号时删除。"
        )
    }

    static func declineGuarantee(_ language: LioLanguage) -> String {
        language.text(
            "If you do not agree, the details already on this phone will not be uploaded.",
            "如果不同意，手机上已有的这些信息绝不会上传。"
        )
    }

    static func agreeButton(_ language: LioLanguage) -> String {
        language.text("Agree and sync", "同意并同步")
    }

    static func declineButton(_ language: LioLanguage) -> String {
        language.text("Not now", "不同意，先不上传")
    }

    static func statusText(_ status: Status, _ language: LioLanguage) -> String? {
        switch status {
        case .idle: nil
        case .saved: language.text("Synced to your account.", "已同步到账号。")
        case .alreadyImported: language.text("Phone details were already synced for this trip.", "这趟行程已经同步过手机信息。")
        case .declined: language.text("Kept on this phone only. Nothing was uploaded.", "仅留在这台手机，没有上传。")
        case .waiting: language.text("Still updating. It will refresh shortly.", "还在保存中，稍后会自动更新。")
        case .failed: language.text("Could not sync right now. Nothing was uploaded.", "暂时没能同步，没有上传。")
        }
    }
}

/// Bilingual copy for clearing saved trip details or removing a wish on the Itinerary page (ADR-0014 §8).
enum LioJourneyFieldDeleteCopy {
    static func sectionTitle(_ language: LioLanguage) -> String {
        language.text("Saved trip details", "已保存的行程信息")
    }

    static func retentionNote(_ language: LioLanguage) -> String {
        language.text(
            "Removing this hides it from your current trip and Lio right away. Earlier revisions and change history stay with your account until you close your account.",
            "清除后，当前行程和 Lio 都不会再显示这项内容。之前的修订和修改记录仍随你的账号保存，直到注销账号时删除。"
        )
    }

    static func clearButton(_ language: LioLanguage) -> String {
        language.text("Clear", "清除")
    }

    static func removeButton(_ language: LioLanguage) -> String {
        language.text("Remove", "移除")
    }

    static func confirmClear(_ label: String, _ language: LioLanguage) -> String {
        language.text("Clear \(label)?", "清除\(label)？")
    }

    static func confirmRemove(_ label: String, _ language: LioLanguage) -> String {
        language.text("Remove \(label)?", "移除\(label)？")
    }

    static func cancel(_ language: LioLanguage) -> String {
        language.text("Cancel", "取消")
    }
}

/// One clearable saved trip detail, fixed item (flight/hotel), or wish row for the Itinerary deletion section.
struct LioJourneyDeletableEntry: Identifiable, Equatable, Sendable {
    enum Target: Equatable, Sendable {
        case field(LioJourneyStore.ClearableField)
        case wish(id: String)

        var isRemoval: Bool {
            switch self {
            case .field(.fixedItem), .wish: true
            case .field: false
            }
        }
    }

    let id: String
    let target: Target
    let titleEN: String
    let titleZH: String
    let detail: String

    func title(_ language: LioLanguage) -> String { language.text(titleEN, titleZH) }

    /// Extracts currently filled fields, fixed items, and wishes from a journey snapshot; cleared (`missing`) values
    /// are omitted.
    static func entries(from snapshot: JourneyV1.Snapshot?) -> [LioJourneyDeletableEntry] {
        guard let snapshot else { return [] }
        var result: [LioJourneyDeletableEntry] = []
        if let fieldsData = snapshot.facts?.fieldsJSON,
           let object = (try? JSONSerialization.jsonObject(with: fieldsData)) as? [String: Any] {
            if let summary = eventSummary(object["arrival"]) {
                result.append(.init(id: "field.arrival", target: .field(.arrival),
                                    titleEN: "Arrival date", titleZH: "抵达日", detail: summary))
            }
            if let summary = eventSummary(object["departure"]) {
                result.append(.init(id: "field.departure", target: .field(.departure),
                                    titleEN: "Departure", titleZH: "离开日期", detail: summary))
            }
            if let summary = observationSummary(object["party_size"]) {
                result.append(.init(id: "field.party_size", target: .field(.partySize),
                                    titleEN: "Number of travelers", titleZH: "人数", detail: summary))
            }
            if let summary = observationSummary(object["pace"]) {
                result.append(.init(id: "field.pace", target: .field(.pace),
                                    titleEN: "Pace", titleZH: "节奏", detail: summary))
            }
            if let items = object["fixed_items"] as? [[String: Any]] {
                for item in items {
                    guard let itemID = item["item_id"] as? String,
                          let kind = item["kind"] as? String,
                          let description = item["description"] as? String
                    else { continue }
                    let (en, zh) = fixedItemLabel(kind)
                    result.append(.init(id: "fixed.\(itemID)", target: .field(.fixedItem(id: itemID)),
                                        titleEN: en, titleZH: zh, detail: description))
                }
            }
        }
        for wish in snapshot.wishes {
            result.append(.init(id: "wish.\(wish.wishID)", target: .wish(id: wish.wishID),
                                titleEN: "Want to go", titleZH: "想去", detail: wish.text))
        }
        return result
    }

    @MainActor
    static func performDelete(_ target: Target, on store: LioJourneyStore) async -> LioJourneyStore.Outcome {
        switch target {
        case .field(let field): return await store.clearField(field)
        case .wish(let id): return await store.removeWish(id)
        }
    }

    private static func fixedItemLabel(_ kind: String) -> (String, String) {
        switch kind {
        case "hotel": ("Hotel", "酒店")
        case "transport": ("Flight", "航班")
        case "appointment": ("Booking", "预约")
        default: ("Saved plan", "已定安排")
        }
    }

    private static func observationSummary(_ raw: Any?) -> String? {
        guard let obs = raw as? [String: Any], let state = obs["state"] as? String else { return nil }
        switch state {
        case "known":
            if let text = obs["value"] as? String, !text.isEmpty { return text }
            if let number = obs["value"] as? Int { return String(number) }
            if let number = obs["value"] as? NSNumber { return number.stringValue }
            return nil
        case "uncertain":
            return obs["note"] as? String
        default:
            return nil
        }
    }

    private static func eventSummary(_ raw: Any?) -> String? {
        guard let event = raw as? [String: Any] else { return nil }
        let parts = ["date", "time", "place"].compactMap { observationSummary(event[$0]) }
        return parts.isEmpty ? nil : parts.joined(separator: " · ")
    }
}

#if os(iOS)
import SwiftUI

/// Explicit consent card shown before uploading any phone-saved trip details (ADR-0014 §8, privacy policy `#trip-sync`).
/// Never triggers an upload automatically; the traveler must tap Agree.
struct LioJourneyDeviceImportCard: View {
    let language: LioLanguage
    let summary: LioJourneyDeviceImportSummary
    var status: LioJourneyDeviceImportCopy.Status = .idle
    var isBusy = false
    let onAgree: @MainActor () async -> Void
    let onDecline: @MainActor () -> Void
    var onRecheck: (@MainActor () async -> Void)? = nil

    var body: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
            Text(LioJourneyDeviceImportCopy.title(language))
                .font(.headline)
                .foregroundStyle(LioTheme.ink)
                .fixedSize(horizontal: false, vertical: true)
            Text(LioJourneyDeviceImportCopy.body(language))
                .font(.subheadline)
                .foregroundStyle(LioTheme.ink)
                .fixedSize(horizontal: false, vertical: true)
            HStack(spacing: LioTheme.Spacing.xs) {
                ForEach(summary.disclosedCategories(language), id: \.self) { label in
                    Text(label)
                        .font(.caption.weight(.semibold))
                        .foregroundStyle(LioTheme.inkSecondary)
                        .padding(.horizontal, LioTheme.Spacing.xs)
                        .padding(.vertical, 4)
                        .background(LioTheme.surfaceSunken, in: Capsule())
                }
            }
            Text(LioJourneyDeviceImportCopy.editAndRetention(language))
                .font(.footnote)
                .foregroundStyle(LioTheme.inkSecondary)
                .fixedSize(horizontal: false, vertical: true)
            Text(LioJourneyDeviceImportCopy.declineGuarantee(language))
                .font(.footnote)
                .foregroundStyle(LioTheme.inkSecondary)
                .fixedSize(horizontal: false, vertical: true)
            if let text = LioJourneyDeviceImportCopy.statusText(status, language) {
                Text(text)
                    .font(.subheadline.weight(.semibold))
                    .foregroundStyle(status == .saved ? LioTheme.jade : LioTheme.inkSecondary)
                    .fixedSize(horizontal: false, vertical: true)
                    .accessibilityIdentifier("lio.journey.deviceImport.status")
            }
            if status == .waiting {
                if let onRecheck {
                    Button {
                        Task { await onRecheck() }
                    } label: {
                        if isBusy {
                            ProgressView()
                        } else {
                            Text(LioTripsPhase2Copy.checkImportStatus(language))
                        }
                    }
                    .buttonStyle(LioSecondaryButtonStyle())
                    .disabled(isBusy)
                    .accessibilityIdentifier("lio.journey.deviceImport.recheck")
                }
            } else if status != .saved && status != .alreadyImported && status != .declined {
                Button {
                    Task { await onAgree() }
                } label: {
                    if isBusy {
                        ProgressView()
                    } else {
                        Text(LioJourneyDeviceImportCopy.agreeButton(language))
                    }
                }
                .buttonStyle(LioPrimaryButtonStyle())
                .disabled(isBusy)
                .accessibilityIdentifier("lio.journey.deviceImport.agree")

                Button(LioJourneyDeviceImportCopy.declineButton(language)) {
                    onDecline()
                }
                .buttonStyle(LioSecondaryButtonStyle())
                .disabled(isBusy)
                .accessibilityIdentifier("lio.journey.deviceImport.decline")
            }
        }
        .padding(LioTheme.Spacing.md)
        .frame(maxWidth: .infinity, alignment: .leading)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
        .accessibilityElement(children: .contain)
        .accessibilityIdentifier("lio.journey.deviceImport.card")
    }
}

/// Standalone field-level clear/remove section designed to be mounted inside the Itinerary view (ADR-0014 §8).
struct LioJourneyFieldDeleteSection: View {
    let language: LioLanguage
    let entries: [LioJourneyDeletableEntry]
    var isBusy = false
    var statusMessage: String? = nil
    let onDelete: @MainActor (LioJourneyDeletableEntry.Target) async -> Void

    @State private var pending: LioJourneyDeletableEntry?

    var body: some View {
        if !entries.isEmpty {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
                Text(LioJourneyFieldDeleteCopy.sectionTitle(language))
                    .font(.headline)
                    .foregroundStyle(LioTheme.ink)
                ForEach(entries) { entry in
                    HStack(alignment: .center, spacing: LioTheme.Spacing.sm) {
                        VStack(alignment: .leading, spacing: 2) {
                            Text(entry.title(language))
                                .font(.subheadline.weight(.semibold))
                                .foregroundStyle(LioTheme.ink)
                            Text(entry.detail)
                                .font(.footnote)
                                .foregroundStyle(LioTheme.inkSecondary)
                                .fixedSize(horizontal: false, vertical: true)
                        }
                        Spacer(minLength: LioTheme.Spacing.xs)
                        Button(entry.target.isRemoval
                               ? LioJourneyFieldDeleteCopy.removeButton(language)
                               : LioJourneyFieldDeleteCopy.clearButton(language),
                               role: .destructive) {
                            pending = entry
                        }
                        .font(.subheadline.weight(.semibold))
                        .frame(minHeight: 44)
                        .disabled(isBusy)
                        .accessibilityIdentifier("lio.journey.delete.\(entry.id)")
                    }
                    .padding(.vertical, LioTheme.Spacing.xxs)
                }
                Text(LioJourneyFieldDeleteCopy.retentionNote(language))
                    .font(.footnote)
                    .foregroundStyle(LioTheme.inkSecondary)
                    .fixedSize(horizontal: false, vertical: true)
                if let statusMessage {
                    Text(statusMessage)
                        .font(.footnote.weight(.semibold))
                        .foregroundStyle(LioTheme.inkSecondary)
                        .accessibilityIdentifier("lio.journey.deleteSection.status")
                }
            }
            .padding(LioTheme.Spacing.md)
            .frame(maxWidth: .infinity, alignment: .leading)
            .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
            .accessibilityElement(children: .contain)
            .accessibilityIdentifier("lio.journey.deleteSection")
            .confirmationDialog(
                dialogTitle,
                isPresented: Binding(get: { pending != nil }, set: { if !$0 { pending = nil } }),
                titleVisibility: .visible
            ) {
                if let entry = pending {
                    Button(entry.target.isRemoval
                           ? LioJourneyFieldDeleteCopy.removeButton(language)
                           : LioJourneyFieldDeleteCopy.clearButton(language),
                           role: .destructive) {
                        pending = nil
                        Task { await onDelete(entry.target) }
                    }
                }
                Button(LioJourneyFieldDeleteCopy.cancel(language), role: .cancel) {
                    pending = nil
                }
            } message: {
                Text(LioJourneyFieldDeleteCopy.retentionNote(language))
            }
        }
    }

    private var dialogTitle: String {
        guard let pending else { return "" }
        let label = pending.title(language)
        return pending.target.isRemoval
            ? LioJourneyFieldDeleteCopy.confirmRemove(label, language)
            : LioJourneyFieldDeleteCopy.confirmClear(label, language)
    }
}
#endif
