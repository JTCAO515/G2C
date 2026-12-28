import CJTripClient
import Foundation
import Observation

/// Version pair bound to a confirmation dialog or import preview (`T05`).
struct LioJourneyShownVersion: Equatable, Hashable, Sendable {
    let tripVersion: Int
    let needsVersion: Int

    static func from(_ snapshot: JourneyV1.Snapshot?) -> LioJourneyShownVersion? {
        guard snapshot?.journey != nil else { return nil }
        return LioJourneyShownVersion(
            tripVersion: snapshot?.trip?.version ?? 0,
            needsVersion: snapshot?.facts?.needsVersion ?? 0
        )
    }
}

/// Strongly binds `(journeyID, target, shownVersion, clientActionID)` to a destructive delete/clear dialog (`T05`).
struct LioJourneyDeleteConfirmation: Equatable, Sendable {
    let journeyID: String
    let entry: LioJourneyDeletableEntry
    let shownVersion: LioJourneyShownVersion
    let clientActionID: String

    var target: LioJourneyDeletableEntry.Target { entry.target }
}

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

    static func versionChangedNotice(label: String, newDetail: String?, _ language: LioLanguage) -> String {
        if let newDetail, !newDetail.isEmpty {
            return language.text(
                "\(label) updated while you were confirming (\(newDetail)). Please review the latest details and tap again to confirm.",
                "「\(label)」在确认前已更新为新版本（\(newDetail)）。请核对最新内容后再点一次确认。"
            )
        }
        return language.text(
            "Your trip updated while you were confirming. Please review the latest details before making changes.",
            "你的行程在确认前已更新为新版本，旧确认弹窗已作废，请核对最新内容后再操作。"
        )
    }
}

/// One clearable saved trip detail, fixed item (flight/hotel), or wish row for the Itinerary deletion section.
struct LioJourneyDeletableEntry: Identifiable, Equatable, Sendable {
    enum Target: Equatable, Hashable, Sendable {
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
    static func performDelete(
        _ target: Target,
        on store: LioJourneyStore,
        expectedJourneyID: String? = nil,
        expectedVersion: LioJourneyShownVersion? = nil,
        actionID: String = JourneyV1.newActionID()
    ) async -> LioJourneyStore.Outcome {
        switch target {
        case .field(let field):
            return await store.clearField(
                field,
                expectedJourneyID: expectedJourneyID,
                expectedVersion: expectedVersion,
                actionID: actionID
            )
        case .wish(let id):
            return await store.removeWish(
                id,
                expectedJourneyID: expectedJourneyID,
                expectedVersion: expectedVersion,
                actionID: actionID
            )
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

/// Owns confirmation dialog version-binding and per-(journeyID, target) `clientActionID` reuse (`T05`).
///
/// Guarantees:
/// 1. Every confirmation dialog binds `(journeyID, target, shownVersion, clientActionID)`.
/// 2. If the snapshot advances (e.g. v2 -> v3) or switches journey while a dialog is open, the old dialog is
///    invalidated immediately and its refreshed diff is surfaced for fresh review (never applied to v3).
/// 3. If a network drop leaves an action `.unknown`, retrying the same `(journeyID, target)` strictly reuses
///    the original `clientActionID` and never mints a second action ID.
@MainActor @Observable
final class LioJourneyDeleteCoordinator {
    struct ActionKey: Equatable, Hashable, Sendable {
        let journeyID: String
        let target: LioJourneyDeletableEntry.Target
    }

    private(set) var pending: LioJourneyDeleteConfirmation?
    private(set) var refreshedDiffEntry: LioJourneyDeletableEntry?
    private(set) var refreshedDiffNotice: String?
    private(set) var staleInvalidationCount = 0
    private(set) var unresolvedActionIDs: [ActionKey: String] = [:]

    @ObservationIgnored private let newActionID: () -> String

    init(newActionID: @escaping () -> String = JourneyV1.newActionID) {
        self.newActionID = newActionID
    }

    /// Opens a confirmation dialog strictly bound to `snapshot`'s `(journeyID, shownVersion)` and reuses any
    /// unresolved `clientActionID` for `(journeyID, entry.target)`.
    @discardableResult
    func begin(entry: LioJourneyDeletableEntry, snapshot: JourneyV1.Snapshot?) -> LioJourneyDeleteConfirmation? {
        guard let journeyID = snapshot?.journey?.journeyID,
              let shownVersion = LioJourneyShownVersion.from(snapshot) else {
            return nil
        }
        let key = ActionKey(journeyID: journeyID, target: entry.target)
        let actionID = unresolvedActionIDs[key] ?? newActionID()
        let confirmation = LioJourneyDeleteConfirmation(
            journeyID: journeyID,
            entry: entry,
            shownVersion: shownVersion,
            clientActionID: actionID
        )
        pending = confirmation
        refreshedDiffEntry = nil
        refreshedDiffNotice = nil
        return confirmation
    }

    func cancel() {
        pending = nil
    }

    func resetForAccountChange() {
        pending = nil
        refreshedDiffEntry = nil
        refreshedDiffNotice = nil
        unresolvedActionIDs = [:]
    }

    /// Drops keys whose action IDs have settled on `store`.
    func syncSettled(on store: LioJourneyStore) {
        let active = Set(store.unresolved)
        unresolvedActionIDs = unresolvedActionIDs.filter { active.contains($0.value) }
    }

    /// Checks whether the currently open dialog has gone stale against `snapshot` (e.g. v2 -> v3).
    /// When stale, invalidates the old dialog immediately and records the refreshed v3 diff for re-confirmation.
    @discardableResult
    func reconcileSnapshot(_ snapshot: JourneyV1.Snapshot?, language: LioLanguage = .english) -> Bool {
        guard let current = pending else { return false }
        let liveJourneyID = snapshot?.journey?.journeyID
        let liveVersion = LioJourneyShownVersion.from(snapshot)
        guard liveJourneyID != current.journeyID || liveVersion != current.shownVersion else {
            return false
        }
        pending = nil
        staleInvalidationCount += 1
        let updatedEntries = LioJourneyDeletableEntry.entries(from: snapshot)
        let updated = liveJourneyID == current.journeyID
            ? updatedEntries.first(where: { $0.target == current.target })
            : nil
        refreshedDiffEntry = updated
        refreshedDiffNotice = LioJourneyFieldDeleteCopy.versionChangedNotice(
            label: current.entry.title(language),
            newDetail: updated?.detail,
            language
        )
        return true
    }

    /// Confirms the bound dialog against `store`, refusing if the snapshot already moved past `shownVersion`
    /// and strictly reusing the original `clientActionID` on unknown/offline retries.
    func confirm(
        _ bound: LioJourneyDeleteConfirmation? = nil,
        on store: LioJourneyStore,
        language: LioLanguage = .english
    ) async -> LioJourneyStore.Outcome? {
        guard let confirmation = bound ?? pending else { return nil }
        let liveSnapshot = store.visibleSnapshot
        let liveJourneyID = liveSnapshot?.journey?.journeyID
        let liveVersion = LioJourneyShownVersion.from(liveSnapshot)
        if liveJourneyID != confirmation.journeyID || liveVersion != confirmation.shownVersion {
            pending = confirmation
            reconcileSnapshot(liveSnapshot, language: language)
            let reason: JourneyV1.Reason = liveJourneyID == confirmation.journeyID ? .version : .journey
            return .notSaved(JourneyV1.WriteResult(
                actionID: confirmation.clientActionID,
                state: .notSaved,
                reason: reason,
                needsVersion: liveSnapshot?.facts?.needsVersion
            ))
        }
        pending = nil
        let key = ActionKey(journeyID: confirmation.journeyID, target: confirmation.target)
        let actionID = unresolvedActionIDs[key] ?? confirmation.clientActionID
        let outcome = await LioJourneyDeletableEntry.performDelete(
            confirmation.target,
            on: store,
            expectedJourneyID: confirmation.journeyID,
            expectedVersion: confirmation.shownVersion,
            actionID: actionID
        )
        switch outcome {
        case .unknown(let id):
            unresolvedActionIDs[key] = id
        case .notSaved(let result):
            if !store.unresolved.contains(actionID) {
                unresolvedActionIDs.removeValue(forKey: key)
            }
            if result.reason == .version || result.reason == .journey {
                let updatedEntries = LioJourneyDeletableEntry.entries(from: store.visibleSnapshot)
                let updated = store.visibleSnapshot?.journey?.journeyID == confirmation.journeyID
                    ? updatedEntries.first(where: { $0.target == confirmation.target })
                    : nil
                refreshedDiffEntry = updated
                refreshedDiffNotice = LioJourneyFieldDeleteCopy.versionChangedNotice(
                    label: confirmation.entry.title(language),
                    newDetail: updated?.detail,
                    language
                )
            }
        case .saved, .failed:
            if !store.unresolved.contains(actionID) {
                unresolvedActionIDs.removeValue(forKey: key)
            }
        }
        return outcome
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

/// Standalone field-level clear/remove section designed to be mounted inside the Itinerary view (ADR-0014 §8, T05).
struct LioJourneyFieldDeleteSection: View {
    let language: LioLanguage
    let entries: [LioJourneyDeletableEntry]
    var snapshot: JourneyV1.Snapshot? = nil
    var coordinator: LioJourneyDeleteCoordinator? = nil
    var isBusy = false
    var statusMessage: String? = nil
    let onDelete: @MainActor (LioJourneyDeletableEntry.Target) async -> Void
    var onConfirmBound: (@MainActor (LioJourneyDeleteConfirmation) async -> Void)? = nil

    @State private var fallbackCoordinator = LioJourneyDeleteCoordinator()

    private var activeCoordinator: LioJourneyDeleteCoordinator {
        coordinator ?? fallbackCoordinator
    }

    private var snapshotVersionKey: String {
        let jid = snapshot?.journey?.journeyID ?? "none"
        let tv = snapshot?.trip?.version ?? -1
        let nv = snapshot?.facts?.needsVersion ?? -1
        return "\(jid):\(tv):\(nv):\(entries.map { "\($0.id)=\($0.detail)" }.joined(separator: "|"))"
    }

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
                            _ = activeCoordinator.begin(entry: entry, snapshot: snapshot)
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
                if let notice = activeCoordinator.refreshedDiffNotice {
                    Text(notice)
                        .font(.footnote.weight(.semibold))
                        .foregroundStyle(LioTheme.inkSecondary)
                        .fixedSize(horizontal: false, vertical: true)
                        .accessibilityIdentifier("lio.journey.deleteSection.refreshedDiff")
                }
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
            .onChange(of: snapshotVersionKey) {
                activeCoordinator.reconcileSnapshot(snapshot, language: language)
            }
            .confirmationDialog(
                dialogTitle,
                isPresented: Binding(
                    get: { activeCoordinator.pending != nil },
                    set: { if !$0 { activeCoordinator.cancel() } }
                ),
                titleVisibility: .visible
            ) {
                if let confirmation = activeCoordinator.pending {
                    Button(confirmation.entry.target.isRemoval
                           ? LioJourneyFieldDeleteCopy.removeButton(language)
                           : LioJourneyFieldDeleteCopy.clearButton(language),
                           role: .destructive) {
                        if let onConfirmBound {
                            Task { await onConfirmBound(confirmation) }
                        } else {
                            activeCoordinator.cancel()
                            Task { await onDelete(confirmation.entry.target) }
                        }
                    }
                }
                Button(LioJourneyFieldDeleteCopy.cancel(language), role: .cancel) {
                    activeCoordinator.cancel()
                }
            } message: {
                Text(dialogMessage)
            }
        }
    }

    private var dialogTitle: String {
        guard let confirmation = activeCoordinator.pending else { return "" }
        let label = confirmation.entry.title(language)
        return confirmation.entry.target.isRemoval
            ? LioJourneyFieldDeleteCopy.confirmRemove(label, language)
            : LioJourneyFieldDeleteCopy.confirmClear(label, language)
    }

    private var dialogMessage: String {
        guard let confirmation = activeCoordinator.pending else {
            return LioJourneyFieldDeleteCopy.retentionNote(language)
        }
        return "\(confirmation.entry.detail)\n\n\(LioJourneyFieldDeleteCopy.retentionNote(language))"
    }
}
#endif
