import Foundation
import Observation

/// Minimal, explicit, removable object reference shown above the Lio composer for a single turn.
///
/// Privacy & trust-boundary invariants:
/// - Contains only kind, opaque/library id, bilingual display labels, and `ownerAccountID`.
/// - Never captures screen contents, room numbers, phone numbers, addresses, or private notes.
/// - Never persists to disk or writes to long-term memory.
/// - Never renders or attaches to an outgoing message unless `ownerAccountID` matches the active account.
struct LioComposerContextChip: Equatable, Identifiable, Sendable {
    enum Kind: String, CaseIterable, Equatable, Sendable {
        case place
        case hotel
        case tripStop
        case scanAsset
        case city
        case trip

        var symbol: String {
            switch self {
            case .place: "mappin.and.ellipse"
            case .hotel: "bed.double"
            case .tripStop: "flag"
            case .scanAsset: "viewfinder"
            case .city: "building.2"
            case .trip: "calendar"
            }
        }

        func title(_ language: LioLanguage) -> String {
            switch self {
            case .place:
                switch language {
                case .english: "Place"
                case .chinese: "地点"
                case .french: "Lieu"
                case .japanese: "場所"
                case .russian: "Место"
                case .spanish: "Lugar"
                case .korean: "장소"
                case .german: "Ort"
                }
            case .hotel:
                switch language {
                case .english: "Hotel"
                case .chinese: "酒店"
                case .french: "Hôtel"
                case .japanese: "ホテル"
                case .russian: "Отель"
                case .spanish: "Hotel"
                case .korean: "호텔"
                case .german: "Hotel"
                }
            case .tripStop:
                switch language {
                case .english: "Trip stop"
                case .chinese: "行程站"
                case .french: "Étape"
                case .japanese: "立ち寄り先"
                case .russian: "Пункт маршрута"
                case .spanish: "Parada"
                case .korean: "경유지"
                case .german: "Reisestopp"
                }
            case .scanAsset:
                switch language {
                case .english: "Scan"
                case .chinese: "扫描"
                case .french: "Scan"
                case .japanese: "スキャン"
                case .russian: "Скан"
                case .spanish: "Escaneo"
                case .korean: "스캔"
                case .german: "Scan"
                }
            case .city:
                LioTripLocaleCopy.pick(
                    language,
                    en: "City",
                    zh: "城市",
                    fr: "Ville",
                    ja: "都市",
                    ru: "Город",
                    es: "Ciudad",
                    ko: "도시",
                    de: "Stadt"
                )
            case .trip:
                LioTripLocaleCopy.pick(
                    language,
                    en: "Trip",
                    zh: "行程",
                    fr: "Voyage",
                    ja: "旅行",
                    ru: "Поездка",
                    es: "Viaje",
                    ko: "여행",
                    de: "Reise"
                )
            }
        }
    }

    /// Minimal explicit payload derived from an owned chip. Deliberately excludes `ownerAccountID`,
    /// room numbers, private notes, addresses, and any long-term memory directive.
    struct ExplicitReference: Equatable, Sendable {
        let kind: Kind
        let id: String
        let labelZH: String
        let labelEN: String
    }

    static let maxIDLength = 128
    static let maxLabelLength = 80
    static let maxOwnerIDLength = 128

    let kind: Kind
    let id: String
    let labelZH: String
    let labelEN: String
    let ownerAccountID: String

    init?(kind: Kind, id: String, labelZH: String, labelEN: String, ownerAccountID: String) {
        guard let cleanID = Self.cleanIdentifier(id, maxLength: Self.maxIDLength),
              let cleanOwner = Self.cleanIdentifier(ownerAccountID, maxLength: Self.maxOwnerIDLength)
        else { return nil }
        let cleanZH = Self.cleanLabel(labelZH)
        let cleanEN = Self.cleanLabel(labelEN)
        guard cleanZH != nil || cleanEN != nil else { return nil }
        self.kind = kind
        self.id = cleanID
        self.labelZH = cleanZH ?? cleanEN!
        self.labelEN = cleanEN ?? cleanZH!
        self.ownerAccountID = cleanOwner
    }

    /// Builds a minimal place reference from the place library without addresses, tips, or coordinates.
    static func place(_ place: LioPlace, ownerAccountID: String) -> LioComposerContextChip? {
        LioComposerContextChip(
            kind: .place,
            id: place.id,
            labelZH: place.nameZH,
            labelEN: place.nameEN,
            ownerAccountID: ownerAccountID
        )
    }

    /// Builds a minimal hotel reference from `LioStayHotel`.
    /// Prefers the stable `placeID` when present; deliberately excludes `roomNumber`, `phone`, `addressZH`, `addressEN`, and coordinates.
    static func hotel(_ hotel: LioStayHotel, ownerAccountID: String) -> LioComposerContextChip? {
        Self.hotel(
            placeID: hotel.placeID,
            nameZH: hotel.place.nameZH,
            nameEN: hotel.place.nameEN,
            coordinate: hotel.place.coordinate,
            ownerAccountID: ownerAccountID
        )
    }

    /// Builds a minimal hotel reference from raw hotel match fields without exposing raw names in `id`.
    static func hotel(
        placeID: String?,
        nameZH: String,
        nameEN: String,
        coordinate: LioTaxiPlace.Coordinate? = nil,
        ownerAccountID: String
    ) -> LioComposerContextChip? {
        let trimmedPlaceID = placeID?.trimmingCharacters(in: .whitespacesAndNewlines) ?? ""
        let stableID: String
        if !trimmedPlaceID.isEmpty,
           trimmedPlaceID.unicodeScalars.count <= maxIDLength,
           trimmedPlaceID.unicodeScalars.allSatisfy({ $0.properties.generalCategory != .spaceSeparator }) {
            stableID = trimmedPlaceID
        } else {
            let coordPart = coordinate.map { "\($0.latitude)|\($0.longitude)" } ?? ""
            let raw = "\(nameZH)|\(nameEN)|\(coordPart)"
            stableID = "hotel-\(opaqueHash(raw))"
        }
        return LioComposerContextChip(
            kind: .hotel,
            id: stableID,
            labelZH: nameZH,
            labelEN: nameEN,
            ownerAccountID: ownerAccountID
        )
    }

    /// Builds a minimal city reference for single-city chat hand-offs.
    static func city(id: String, nameZH: String, nameEN: String, ownerAccountID: String) -> LioComposerContextChip? {
        LioComposerContextChip(
            kind: .city,
            id: id,
            labelZH: nameZH,
            labelEN: nameEN,
            ownerAccountID: ownerAccountID
        )
    }

    /// Builds a minimal trip reference for `Adjust with Lio` chat hand-offs.
    static func trip(id: String, titleZH: String, titleEN: String, ownerAccountID: String) -> LioComposerContextChip? {
        LioComposerContextChip(
            kind: .trip,
            id: id,
            labelZH: titleZH,
            labelEN: titleEN,
            ownerAccountID: ownerAccountID
        )
    }

    func label(_ language: LioLanguage) -> String {
        language == .chinese ? labelZH : labelEN
    }

    func kindTitle(_ language: LioLanguage) -> String {
        kind.title(language)
    }

    /// Strict ownership check: `nil` or empty account IDs never match.
    func isOwned(by currentAccountID: String?) -> Bool {
        guard let currentAccountID, !currentAccountID.isEmpty, !ownerAccountID.isEmpty else { return false }
        return ownerAccountID == currentAccountID
    }

    /// Returns the minimal explicit reference only when owned by `currentAccountID`.
    func explicitReference(forAccountID currentAccountID: String?) -> ExplicitReference? {
        guard isOwned(by: currentAccountID) else { return nil }
        return ExplicitReference(kind: kind, id: id, labelZH: labelZH, labelEN: labelEN)
    }

    /// Single-line visible prefix included in the current turn's outgoing message when the traveler sends.
    func promptReference(for language: LioLanguage) -> String {
        switch language {
        case .english: "[About \(kindTitle(.english)): \(label(.english))]"
        case .chinese: "【当前引用 · \(kindTitle(.chinese))：\(label(.chinese))】"
        case .french: "[À propos · \(kindTitle(.french)) : \(label(.french))]"
        case .japanese: "【参照 · \(kindTitle(.japanese))：\(label(.japanese))】"
        case .russian: "[Тема · \(kindTitle(.russian)): \(label(.russian))]"
        case .spanish: "[Sobre · \(kindTitle(.spanish)): \(label(.spanish))]"
        case .korean: "[관련 \(kindTitle(.korean)): \(label(.korean))]"
        case .german: "[Bezug · \(kindTitle(.german)): \(label(.german))]"
        }
    }

    static func accessibilityHint(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Sent with this message only. Never saved to memory."
        case .chinese: "仅随本条消息发送，不会写入长期记忆。"
        case .french: "Envoyé uniquement avec ce message. Jamais enregistré dans la mémoire."
        case .japanese: "このメッセージにのみ添付して送信され、長期記憶には保存されません。"
        case .russian: "Отправляется только с этим сообщением. Не сохраняется в памяти."
        case .spanish: "Se envía solo con este mensaje. Nunca se guarda en la memoria."
        case .korean: "이 메시지와 함께만 전송되며 장기 기억에 저장되지 않습니다."
        case .german: "Wird nur mit dieser Nachricht gesendet. Nicht im Speicher abgelegt."
        }
    }

    static func removeAccessibilityLabel(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Remove attached reference"
        case .chinese: "移除当前引用"
        case .french: "Supprimer la référence jointe"
        case .japanese: "添付した参照を削除"
        case .russian: "Удалить прикреплённую ссылку"
        case .spanish: "Eliminar referencia adjunta"
        case .korean: "첨부된 참조 제거"
        case .german: "Angehängten Bezug entfernen"
        }
    }

    /// Prepends the minimal explicit reference to a non-empty draft only when owned by `currentAccountID`.
    func composedMessage(draft: String, language: LioLanguage, currentAccountID: String?) -> String {
        guard isOwned(by: currentAccountID) else { return draft }
        let trimmed = draft.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty else { return draft }
        let prefix = promptReference(for: language)
        if trimmed.hasPrefix(prefix) { return trimmed }
        return "\(prefix)\n\(trimmed)"
    }

    static func normalizedAccountID(_ raw: String?) -> String? {
        raw.flatMap { cleanIdentifier($0, maxLength: maxOwnerIDLength) }
    }

    private static func cleanIdentifier(_ raw: String, maxLength: Int) -> String? {
        let trimmed = raw.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty,
              trimmed.unicodeScalars.count <= maxLength,
              trimmed.unicodeScalars.allSatisfy({ scalar in
                  let cat = scalar.properties.generalCategory
                  return cat != .control && cat != .lineSeparator && cat != .paragraphSeparator
                      && cat != .format && cat != .surrogate && cat != .privateUse && cat != .spaceSeparator
              })
        else { return nil }
        return trimmed
    }

    private static func cleanLabel(_ raw: String) -> String? {
        let collapsed = raw
            .unicodeScalars
            .filter { scalar in
                let cat = scalar.properties.generalCategory
                return cat != .control && cat != .lineSeparator && cat != .paragraphSeparator
                    && cat != .format && cat != .surrogate && cat != .privateUse
            }
            .reduce(into: "") { $0.unicodeScalars.append($1) }
            .trimmingCharacters(in: .whitespacesAndNewlines)
        guard !collapsed.isEmpty else { return nil }
        if collapsed.unicodeScalars.count <= maxLabelLength {
            return collapsed
        }
        return String(collapsed.unicodeScalars.prefix(maxLabelLength))
    }

    private static func opaqueHash(_ value: String) -> String {
        var hash: UInt64 = 14695981039346656037
        for byte in value.utf8 {
            hash ^= UInt64(byte)
            hash &*= 1099511628211
        }
        return String(hash, radix: 16)
    }
}

/// Ephemeral in-memory holder for the single active `LioComposerContextChip`.
/// Never writes to disk, `UserDefaults`, or long-term memory.
@MainActor @Observable
final class LioComposerContextChipStore {
    private(set) var chip: LioComposerContextChip?
    private(set) var boundAccountID: String?
    private var hadActiveTrip: Bool?
    private var knownEndedPlanIDs: Set<String> = []

    init() {}

    /// Replaces the current chip when `chip.ownerAccountID` matches a non-empty `currentAccountID`.
    /// Cross-account or signed-out attachments are rejected without mutating visible context.
    @discardableResult
    func attach(_ next: LioComposerContextChip, currentAccountID: String?) -> Bool {
        syncAccount(to: currentAccountID)
        guard let normalized = LioComposerContextChip.normalizedAccountID(currentAccountID),
              next.isOwned(by: normalized) else {
            return false
        }
        chip = next
        return true
    }

    /// Returns the active chip only if its owner matches `currentAccountID`.
    func visibleChip(forAccountID currentAccountID: String?) -> LioComposerContextChip? {
        guard let chip, chip.isOwned(by: currentAccountID) else { return nil }
        return chip
    }

    /// Returns the minimal explicit reference only if owned by `currentAccountID`.
    func explicitReference(forAccountID currentAccountID: String?) -> LioComposerContextChip.ExplicitReference? {
        visibleChip(forAccountID: currentAccountID)?.explicitReference(forAccountID: currentAccountID)
    }

    /// Composes the single-turn outgoing message with the minimal explicit reference when owned.
    func composedMessage(draft: String, language: LioLanguage, currentAccountID: String?) -> String {
        guard let visible = visibleChip(forAccountID: currentAccountID) else { return draft }
        return visible.composedMessage(draft: draft, language: language, currentAccountID: currentAccountID)
    }

    /// Manual dismiss (tapping `×`) or post-send cleanup.
    func remove() {
        chip = nil
    }

    /// Clears immediately when a trip ends.
    func endTrip() {
        chip = nil
    }

    /// Clears immediately on account switch or sign-out (`nextAccountID == nil`, blank, or invalid).
    /// Applies the same identifier trim and character validation as `LioComposerContextChip.init?`.
    func syncAccount(to nextAccountID: String?) {
        let normalized = LioComposerContextChip.normalizedAccountID(nextAccountID)
        if normalized == nil {
            chip = nil
            boundAccountID = nil
            hadActiveTrip = nil
            knownEndedPlanIDs = []
            return
        }
        if boundAccountID != normalized {
            chip = nil
            boundAccountID = normalized
            hadActiveTrip = nil
            knownEndedPlanIDs = []
            return
        }
        if let chip, !chip.isOwned(by: normalized) {
            self.chip = nil
        }
    }

    /// Convenience for explicit sign-out paths.
    func signOut() {
        syncAccount(to: nil)
    }

    /// Clears the chip when an active trip transitions to ended or a newly ended plan ID appears.
    func syncTripState(hasActiveTrip: Bool, endedPlanIDs: Set<String>) {
        if let previous = hadActiveTrip, previous && !hasActiveTrip {
            endTrip()
        } else if !endedPlanIDs.isSubset(of: knownEndedPlanIDs) {
            endTrip()
        }
        hadActiveTrip = hasActiveTrip
        knownEndedPlanIDs = endedPlanIDs
    }
}

#if os(iOS)
import SwiftUI

/// Equatable action wrapper for attaching a minimal, removable `LioComposerContextChip` above the composer.
/// Wrapping the closure avoids SwiftUI `@Entry` closure comparison warnings.
struct LioAttachContextChipAction: Equatable {
    private let id: UUID
    private let handler: @MainActor (LioComposerContextChip) -> Void

    init(id: UUID = UUID(), _ handler: @escaping @MainActor (LioComposerContextChip) -> Void) {
        self.id = id
        self.handler = handler
    }

    @MainActor
    func callAsFunction(_ chip: LioComposerContextChip) {
        handler(chip)
    }

    static func == (lhs: Self, rhs: Self) -> Bool {
        lhs.id == rhs.id
    }
}

extension EnvironmentValues {
    /// Cross-page entry for attaching a minimal, removable `LioComposerContextChip` above the composer.
    /// The host validates `ownerAccountID` against the active account before displaying or sending.
    @Entry var lioAttachComposerChip: LioAttachContextChipAction? = nil
}

/// Removable single-turn reference chip rendered directly above the composer capsule.
struct LioComposerContextChipBar: View {
    let chip: LioComposerContextChip
    let language: LioLanguage
    let onRemove: () -> Void

    var body: some View {
        HStack(spacing: LioTheme.Spacing.xs) {
            HStack(spacing: 6) {
                Image(systemName: chip.kind.symbol)
                    .font(.caption.weight(.semibold))
                    .foregroundStyle(LioGlassPalette.selected)
                    .accessibilityHidden(true)
                Text("\(chip.kindTitle(language)) · \(chip.label(language))")
                    .font(.subheadline.weight(.medium))
                    .foregroundStyle(LioTheme.ink)
                    .lineLimit(1)
                    .truncationMode(.tail)
                    .environment(\.locale, language.locale)
            }
            .padding(.leading, LioTheme.Spacing.sm)
            .accessibilityLabel("\(chip.kindTitle(language)), \(chip.label(language))")
            .accessibilityHint(LioComposerContextChip.accessibilityHint(language))

            Button(action: onRemove) {
                Image(systemName: "xmark")
                    .font(.caption.weight(.semibold))
                    .foregroundStyle(LioGlassPalette.muted)
                    .frame(width: 44, height: 44)
                    .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .accessibilityLabel(LioComposerContextChip.removeAccessibilityLabel(language))
            .accessibilityIdentifier("lio.composer.chip.remove")
        }
        .frame(minHeight: 44)
        .lioFloatingSurface(Capsule(), style: .clear)
        .accessibilityElement(children: .contain)
        .accessibilityIdentifier("lio.composer.chip")
    }
}
#endif
