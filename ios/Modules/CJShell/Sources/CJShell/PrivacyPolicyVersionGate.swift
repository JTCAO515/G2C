import CryptoKit
import Foundation
import Observation

/// #2947: Version metadata describing a published Go2China privacy policy release.
/// Aligns with `docs/privacy/privacy-policy.md` §11 (material changes to purposes, recipients,
/// or cross-border transfers trigger an in-app notice and, when required, reconsent).
public struct PrivacyPolicyRelease: Codable, Equatable, Sendable {
    public let version: String
    public let isMajorChange: Bool
    public let requiresReconsent: Bool
    public let effectiveDate: String

    public init(version: String, isMajorChange: Bool, requiresReconsent: Bool, effectiveDate: String) {
        self.version = version
        self.isMajorChange = isMajorChange
        self.requiresReconsent = requiresReconsent
        self.effectiveDate = effectiveDate
    }
}

/// Recorded traveller response to a privacy policy release (#2947).
public enum PrivacyPolicyDecision: String, Codable, Equatable, Sendable {
    /// Confirmed reading a major update that does not require reconsent.
    case acknowledged
    /// Explicitly agreed to a release (required for `requiresReconsent == true`).
    case accepted
    /// Explicitly declined a release requiring reconsent; blocks new purposes (fail-closed).
    case declined
}

/// Local evidence entry kept per account whenever a decision is recorded (#2947).
public struct PrivacyPolicyEvidence: Codable, Equatable, Sendable {
    public let version: String
    public let decision: PrivacyPolicyDecision
    public let recordedAt: Date
    public let effectiveDate: String
    public let requiresReconsent: Bool

    public init(version: String, decision: PrivacyPolicyDecision, recordedAt: Date,
                effectiveDate: String, requiresReconsent: Bool) {
        self.version = version
        self.decision = decision
        self.recordedAt = recordedAt
        self.effectiveDate = effectiveDate
        self.requiresReconsent = requiresReconsent
    }
}

/// Per-account persisted state for privacy policy version tracking (#2947).
public struct PrivacyPolicyAccountRecord: Codable, Equatable, Sendable {
    public static let currentSchemaVersion = 1

    public let schemaVersion: Int
    public var acknowledgedVersion: String?
    public var acceptedVersion: String?
    public var declinedVersion: String?
    public var evidence: [PrivacyPolicyEvidence]

    public init(schemaVersion: Int = Self.currentSchemaVersion,
                acknowledgedVersion: String? = nil,
                acceptedVersion: String? = nil,
                declinedVersion: String? = nil,
                evidence: [PrivacyPolicyEvidence] = []) {
        self.schemaVersion = schemaVersion
        self.acknowledgedVersion = acknowledgedVersion
        self.acceptedVersion = acceptedVersion
        self.declinedVersion = declinedVersion
        self.evidence = evidence
    }

    /// Highest valid semantic version across acknowledged, accepted, and declined decisions.
    /// Used only to suppress repeated prompts for the same version — never to grant reconsent.
    public var latestRecordedVersion: String? {
        [acknowledgedVersion, acceptedVersion, declinedVersion]
            .compactMap { $0 }
            .filter { PrivacyPolicyVersionPolicy.parseVersion($0) != nil }
            .max { lhs, rhs in
                PrivacyPolicyVersionPolicy.compareVersions(lhs, rhs) == .orderedAscending
            }
    }
}

/// Pure policy rules for privacy policy version comparison, account scoping,
/// update prompting, and fail-closed reconsent gating (#2947).
public struct PrivacyPolicyVersionPolicy: Equatable, Sendable {
    public static let storageKeyPrefix = "g2c.privacyPolicy.v1."
    private static let scopeDomainSeparator = "g2c.privacy.policy.scope.v1"

    /// Default release bundled in this build, aligned with `docs/privacy/privacy-policy.md`.
    /// 1.8 is not flagged as a major change requiring an interrupting prompt or reconsent.
    public static let defaultRelease = PrivacyPolicyRelease(
        version: PrivacySummary.currentVersion,
        isMajorChange: false,
        requiresReconsent: false,
        effectiveDate: PrivacySummary.currentEffectiveDate
    )

    public let activeRelease: PrivacyPolicyRelease

    public init(activeRelease: PrivacyPolicyRelease = Self.defaultRelease) {
        self.activeRelease = activeRelease
    }

    /// Chooses the effective release from a bundled default and an optional remote/config release.
    /// Remote releases may advance the version or tighten flags on the same version, never downgrade
    /// or weaken an existing `isMajorChange` / `requiresReconsent` gate.
    public static func resolveRelease(bundled: PrivacyPolicyRelease = Self.defaultRelease,
                                      remote: PrivacyPolicyRelease?) -> PrivacyPolicyRelease {
        guard let remote, let comparison = compareVersions(remote.version, bundled.version) else {
            return bundled
        }
        let bundledDate = bundled.effectiveDate.trimmingCharacters(in: .whitespacesAndNewlines)
        let remoteDate = remote.effectiveDate.trimmingCharacters(in: .whitespacesAndNewlines)
        switch comparison {
        case .orderedDescending:
            return PrivacyPolicyRelease(
                version: remote.version.trimmingCharacters(in: .whitespacesAndNewlines),
                isMajorChange: bundled.isMajorChange || remote.isMajorChange,
                requiresReconsent: bundled.requiresReconsent || remote.requiresReconsent,
                effectiveDate: remoteDate.isEmpty ? (bundledDate.isEmpty ? bundled.effectiveDate : bundledDate) : remoteDate
            )
        case .orderedSame:
            let tightened = (!bundled.isMajorChange && remote.isMajorChange)
                || (!bundled.requiresReconsent && remote.requiresReconsent)
            let effectiveDate = (!remoteDate.isEmpty && (tightened || bundledDate.isEmpty))
                ? remoteDate
                : (bundledDate.isEmpty ? bundled.effectiveDate : bundledDate)
            return PrivacyPolicyRelease(
                version: bundled.version.trimmingCharacters(in: .whitespacesAndNewlines),
                isMajorChange: bundled.isMajorChange || remote.isMajorChange,
                requiresReconsent: bundled.requiresReconsent || remote.requiresReconsent,
                effectiveDate: effectiveDate
            )
        case .orderedAscending:
            return bundled
        }
    }

    /// Parses dot-separated non-negative ASCII integer segments (e.g. `"1.8"`, `"2.0.1"`).
    public static func parseVersion(_ raw: String) -> [Int]? {
        let trimmed = raw.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty else { return nil }
        let parts = trimmed.split(separator: ".", omittingEmptySubsequences: false)
        guard !parts.isEmpty else { return nil }
        var numbers: [Int] = []
        numbers.reserveCapacity(parts.count)
        for part in parts {
            guard !part.isEmpty, part.utf8.allSatisfy({ $0 >= 48 && $0 <= 57 }), let value = Int(part) else {
                return nil
            }
            numbers.append(value)
        }
        return numbers
    }

    /// Compares two semantic dot-separated versions; missing trailing segments default to `0`.
    public static func compareVersions(_ lhs: String, _ rhs: String) -> ComparisonResult? {
        guard let left = parseVersion(lhs), let right = parseVersion(rhs) else { return nil }
        let count = max(left.count, right.count)
        for index in 0..<count {
            let l = index < left.count ? left[index] : 0
            let r = index < right.count ? right[index] : 0
            if l < r { return .orderedAscending }
            if l > r { return .orderedDescending }
        }
        return .orderedSame
    }

    public static func isVersion(_ candidate: String, newerThan baseline: String) -> Bool {
        compareVersions(candidate, baseline) == .orderedDescending
    }

    public static func isVersion(_ candidate: String, atLeast required: String) -> Bool {
        guard let result = compareVersions(candidate, required) else { return false }
        return result == .orderedSame || result == .orderedDescending
    }

    /// Builds an environment- and account-scoped raw identifier for signed-in sessions.
    public static func accountKey(environment: UUID, account: UUID) -> String {
        "\(environment.uuidString).\(account.uuidString)"
    }

    /// Produces a stable SHA-256 scope token. Domain separation guarantees that the anonymous
    /// bucket (`nil` or empty) can never collide with any signed-in account identifier, and raw
    /// account IDs are never written verbatim into preference keys.
    public static func hashedAccountScope(for accountKey: String?) -> String {
        let trimmed = accountKey?.trimmingCharacters(in: .whitespacesAndNewlines) ?? ""
        let payload: String
        if trimmed.isEmpty {
            payload = "\(scopeDomainSeparator)|anonymous"
        } else {
            payload = "\(scopeDomainSeparator)|account|\(trimmed)"
        }
        return SHA256.hash(data: Data(payload.utf8)).map { String(format: "%02x", $0) }.joined()
    }

    public static func storageKey(for accountKey: String?) -> String {
        storageKeyPrefix + hashedAccountScope(for: accountKey)
    }

    /// Whether the app should present the "Privacy policy updated" prompt for this account.
    /// - Non-major releases that do not require reconsent never interrupt the user.
    /// - Major changes or reconsent-required releases prompt once per version, including when
    ///   no prior version is recorded or stored data is corrupted.
    /// - Acknowledgement alone never satisfies a release that requires reconsent.
    public func shouldPresentUpdate(for record: PrivacyPolicyAccountRecord?, storageCorrupted: Bool = false) -> Bool {
        let requiresPrompt = activeRelease.isMajorChange || activeRelease.requiresReconsent
        guard requiresPrompt else { return false }
        guard Self.parseVersion(activeRelease.version) != nil else { return true }
        if storageCorrupted { return true }
        guard let record else { return true }

        if activeRelease.requiresReconsent {
            if let declined = record.declinedVersion, Self.isVersion(declined, atLeast: activeRelease.version) {
                return false
            }
            if hasAcceptedWithEvidence(record) {
                return false
            }
            return true
        }

        if let latest = record.latestRecordedVersion, Self.isVersion(latest, atLeast: activeRelease.version) {
            return false
        }
        return true
    }

    /// Fail-closed gate for new data processing purposes introduced by `activeRelease`.
    /// Returns `true` when `requiresReconsent` is `false`, or when the account has a valid,
    /// uncorrupted `.accepted` decision and matching evidence entry for at least `activeRelease.version`
    /// without a decline at or above `activeRelease.version`.
    public func allowsNewPurposes(for record: PrivacyPolicyAccountRecord?, storageCorrupted: Bool = false) -> Bool {
        guard activeRelease.requiresReconsent else { return true }
        guard Self.parseVersion(activeRelease.version) != nil else { return false }
        guard !storageCorrupted, let record else { return false }
        if let declined = record.declinedVersion, Self.isVersion(declined, atLeast: activeRelease.version) {
            return false
        }
        return hasAcceptedWithEvidence(record)
    }

    /// Shared check ensuring an accepted decision is backed by matching `.accepted` evidence at or above `activeRelease.version`.
    private func hasAcceptedWithEvidence(_ record: PrivacyPolicyAccountRecord) -> Bool {
        guard let accepted = record.acceptedVersion, Self.isVersion(accepted, atLeast: activeRelease.version) else {
            return false
        }
        return record.evidence.contains { entry in
            entry.decision == .accepted && Self.isVersion(entry.version, atLeast: activeRelease.version)
        }
    }
}

public enum PrivacyPolicyStoreLoadState: Equatable, Sendable {
    case missing
    case loaded(PrivacyPolicyAccountRecord)
    case corrupted
}

/// Account-isolated persistent store for privacy policy version records and consent evidence (#2947).
@MainActor @Observable
public final class PrivacyPolicyVersionStore {
    @ObservationIgnored private let defaults: UserDefaults
    @ObservationIgnored private let encoder: JSONEncoder
    @ObservationIgnored private let decoder: JSONDecoder

    public private(set) var policy: PrivacyPolicyVersionPolicy
    public private(set) var revision = 0

    public init(defaults: UserDefaults = .standard,
                policy: PrivacyPolicyVersionPolicy = PrivacyPolicyVersionPolicy()) {
        self.defaults = defaults
        self.policy = policy
        let encoder = JSONEncoder()
        encoder.dateEncodingStrategy = .iso8601
        encoder.outputFormatting = [.sortedKeys]
        self.encoder = encoder
        let decoder = JSONDecoder()
        decoder.dateDecodingStrategy = .iso8601
        self.decoder = decoder
    }

    public convenience init(defaults: UserDefaults = .standard, release: PrivacyPolicyRelease) {
        self.init(defaults: defaults, policy: PrivacyPolicyVersionPolicy(activeRelease: release))
    }

    /// Applies an updated or remote-configured release using `PrivacyPolicyVersionPolicy.resolveRelease`.
    public func applyRemoteRelease(_ remote: PrivacyPolicyRelease?) {
        let resolved = PrivacyPolicyVersionPolicy.resolveRelease(bundled: policy.activeRelease, remote: remote)
        guard resolved != policy.activeRelease else { return }
        policy = PrivacyPolicyVersionPolicy(activeRelease: resolved)
        revision += 1
    }

    /// Explicitly sets the policy (e.g. in tests or controlled configuration).
    public func setPolicy(_ policy: PrivacyPolicyVersionPolicy) {
        guard self.policy != policy else { return }
        self.policy = policy
        revision += 1
    }

    public func loadState(for accountKey: String?) -> PrivacyPolicyStoreLoadState {
        let key = PrivacyPolicyVersionPolicy.storageKey(for: accountKey)
        guard let object = defaults.object(forKey: key) else { return .missing }
        guard let data = object as? Data,
              let record = try? decoder.decode(PrivacyPolicyAccountRecord.self, from: data),
              record.schemaVersion == PrivacyPolicyAccountRecord.currentSchemaVersion else {
            return .corrupted
        }
        return .loaded(record)
    }

    public func record(for accountKey: String?) -> PrivacyPolicyAccountRecord? {
        if case .loaded(let record) = loadState(for: accountKey) { return record }
        return nil
    }

    public func shouldPresentUpdate(for accountKey: String?) -> Bool {
        _ = revision
        switch loadState(for: accountKey) {
        case .missing:
            return policy.shouldPresentUpdate(for: nil, storageCorrupted: false)
        case .loaded(let record):
            return policy.shouldPresentUpdate(for: record, storageCorrupted: false)
        case .corrupted:
            return policy.shouldPresentUpdate(for: nil, storageCorrupted: true)
        }
    }

    public func allowsNewPurposes(for accountKey: String?) -> Bool {
        _ = revision
        switch loadState(for: accountKey) {
        case .missing:
            return policy.allowsNewPurposes(for: nil, storageCorrupted: false)
        case .loaded(let record):
            return policy.allowsNewPurposes(for: record, storageCorrupted: false)
        case .corrupted:
            return policy.allowsNewPurposes(for: nil, storageCorrupted: true)
        }
    }

    /// Records that the traveller read a non-reconsent major update. Refused when `requiresReconsent == true`.
    @discardableResult
    public func recordAcknowledged(for accountKey: String?, at date: Date = .now) -> Bool {
        recordDecision(.acknowledged, for: accountKey, at: date)
    }

    /// Persists an explicit decision and appends immutable evidence (version, decision, timestamp, effectiveDate).
    /// Returns `false` without mutating storage if the decision is invalid for the active release or cannot be persisted.
    @discardableResult
    public func recordDecision(_ decision: PrivacyPolicyDecision,
                               for accountKey: String?,
                               at date: Date = .now) -> Bool {
        let release = policy.activeRelease
        guard PrivacyPolicyVersionPolicy.parseVersion(release.version) != nil else { return false }
        if release.requiresReconsent && decision == .acknowledged { return false }

        var current: PrivacyPolicyAccountRecord
        switch loadState(for: accountKey) {
        case .loaded(let existing):
            current = existing
        case .missing, .corrupted:
            current = PrivacyPolicyAccountRecord()
        }

        switch decision {
        case .acknowledged:
            current.acknowledgedVersion = Self.maxVersion(current.acknowledgedVersion, release.version)
        case .accepted:
            current.acceptedVersion = Self.maxVersion(current.acceptedVersion, release.version)
            if let declined = current.declinedVersion,
               !PrivacyPolicyVersionPolicy.isVersion(declined, newerThan: release.version) {
                current.declinedVersion = nil
            }
        case .declined:
            current.declinedVersion = Self.maxVersion(current.declinedVersion, release.version)
            if let accepted = current.acceptedVersion,
               PrivacyPolicyVersionPolicy.compareVersions(accepted, release.version) == .orderedSame {
                current.acceptedVersion = nil
            }
        }

        current.evidence.append(PrivacyPolicyEvidence(
            version: release.version,
            decision: decision,
            recordedAt: date,
            effectiveDate: release.effectiveDate,
            requiresReconsent: release.requiresReconsent
        ))

        guard let data = try? encoder.encode(current) else { return false }
        let key = PrivacyPolicyVersionPolicy.storageKey(for: accountKey)
        defaults.set(data, forKey: key)
        guard defaults.data(forKey: key) == data else { return false }
        revision += 1
        return true
    }

    /// Removes only the specified account's privacy policy record (used during account deletion cleanup).
    public func erase(for accountKey: String?) {
        defaults.removeObject(forKey: PrivacyPolicyVersionPolicy.storageKey(for: accountKey))
        revision += 1
    }

    /// Confirms the specified account's privacy policy record is absent after cleanup.
    public func requireAbsent(for accountKey: String?) throws {
        guard defaults.object(forKey: PrivacyPolicyVersionPolicy.storageKey(for: accountKey)) == nil else {
            throw Failure.stillPresent
        }
    }

    public enum Failure: Error, Equatable { case stillPresent }

    private static func maxVersion(_ existing: String?, _ candidate: String) -> String {
        guard let existing, PrivacyPolicyVersionPolicy.parseVersion(existing) != nil else { return candidate }
        return PrivacyPolicyVersionPolicy.isVersion(candidate, newerThan: existing) ? candidate : existing
    }
}

/// Complete 8-language copy for the privacy policy update prompt and reconsent sheet (#2947).
public enum PrivacyPolicyVersionCopy {
    public static func bannerTitle(_ language: ShellLanguage, release: PrivacyPolicyRelease) -> String {
        switch language {
        case .english: "Privacy policy updated (\(release.version))"
        case .chinese: "隐私政策已更新（\(release.version)）"
        case .french: "Politique de confidentialité mise à jour (\(release.version))"
        case .japanese: "プライバシーポリシー更新（\(release.version)）"
        case .russian: "Политика конфиденциальности обновлена (\(release.version))"
        case .spanish: "Política de privacidad actualizada (\(release.version))"
        case .korean: "개인정보 처리방침 업데이트(\(release.version))"
        case .german: "Datenschutzerklärung aktualisiert (\(release.version))"
        }
    }

    public static func bannerAction(_ language: ShellLanguage) -> String {
        switch language {
        case .english: "Review"
        case .chinese: "查看"
        case .french: "Consulter"
        case .japanese: "確認"
        case .russian: "Открыть"
        case .spanish: "Revisar"
        case .korean: "확인"
        case .german: "Prüfen"
        }
    }

    public static func sheetTitle(_ language: ShellLanguage) -> String {
        switch language {
        case .english: "Privacy policy updated"
        case .chinese: "隐私政策已更新"
        case .french: "Politique de confidentialité mise à jour"
        case .japanese: "プライバシーポリシーが更新されました"
        case .russian: "Политика конфиденциальности обновлена"
        case .spanish: "Política de privacidad actualizada"
        case .korean: "개인정보 처리방침이 업데이트되었습니다"
        case .german: "Datenschutzerklärung aktualisiert"
        }
    }

    public static func effectiveDateLine(_ language: ShellLanguage, date: String) -> String {
        switch language {
        case .english: "Effective date: \(date)"
        case .chinese: "生效日期：\(date)"
        case .french: "Date d’effet : \(date)"
        case .japanese: "発効日：\(date)"
        case .russian: "Дата вступления в силу: \(date)"
        case .spanish: "Fecha de entrada en vigor: \(date)"
        case .korean: "시행일: \(date)"
        case .german: "Gültig ab: \(date)"
        }
    }

    public static func sheetMessage(_ language: ShellLanguage, release: PrivacyPolicyRelease) -> String {
        if release.requiresReconsent {
            return switch language {
            case .english: "Version \(release.version) includes material changes to how we process information, who receives it, or cross-border transfers. Review the privacy summary and choose whether to agree before new purposes are enabled."
            case .chinese: "版本 \(release.version) 涉及处理目的、接收方或跨境传输的重大变化。请先查看隐私摘要，再决定是否同意启用新增用途。"
            case .french: "La version \(release.version) comporte des changements majeurs concernant les finalités, les destinataires ou les transferts transfrontaliers. Consultez le résumé de confidentialité avant d’accepter ou de refuser les nouvelles finalités."
            case .japanese: "バージョン \(release.version) には、利用目的・提供先・越境移転に関する重要な変更が含まれます。プライバシー概要をご確認のうえ、新しい利用目的に同意するかお選びください。"
            case .russian: "Версия \(release.version) содержит существенные изменения целей обработки, получателей или трансграничной передачи данных. Ознакомьтесь с обзором и решите, соглашаться ли на новые цели."
            case .spanish: "La versión \(release.version) incluye cambios sustanciales en las finalidades, destinatarios o transferencias internacionales. Revisa el resumen de privacidad y decide si aceptas las nuevas finalidades."
            case .korean: "버전 \(release.version)에는 처리 목적, 수신자 또는 국외 이전에 관한 중요한 변경 사항이 포함됩니다. 개인정보 요약을 확인한 뒤 새 목적 적용에 동의할지 선택하세요."
            case .german: "Version \(release.version) enthält wesentliche Änderungen zu Verarbeitungszwecken, Empfängern oder grenzüberschreitenden Übermittlungen. Prüfe die Datenschutzübersicht und entscheide, ob du den neuen Zwecken zustimmst."
            }
        }
        return switch language {
        case .english: "Version \(release.version) includes material updates to our privacy policy. Review the privacy summary to see what changed. Viewing or acknowledging this notice does not turn on any optional permission."
        case .chinese: "版本 \(release.version) 包含隐私政策的重大更新。请查看隐私摘要了解变更内容。查看或确认此提示不会开启任何可选权限。"
        case .french: "La version \(release.version) apporte des mises à jour importantes à notre politique de confidentialité. Consultez le résumé pour voir les changements. Lire ou confirmer cet avis n’active aucune autorisation facultative."
        case .japanese: "バージョン \(release.version) にプライバシーポリシーの重要な更新が含まれます。変更点はプライバシー概要でご確認ください。本通知の確認だけで任意の権限が有効になることはありません。"
        case .russian: "Версия \(release.version) содержит важные обновления политики конфиденциальности. Ознакомьтесь с кратким обзором. Просмотр или подтверждение этого уведомления не включает дополнительные разрешения."
        case .spanish: "La versión \(release.version) incluye actualizaciones importantes en nuestra política de privacidad. Revisa el resumen para ver los cambios. Ver o confirmar este aviso no activa ningún permiso opcional."
        case .korean: "버전 \(release.version)에 개인정보 처리방침의 중요한 변경 사항이 포함되었습니다. 요약에서 변경 내용을 확인하세요. 이 안내를 확인해도 선택 권한은 켜지지 않습니다."
        case .german: "Version \(release.version) enthält wesentliche Aktualisierungen unserer Datenschutzerklärung. Prüfe die Datenschutzübersicht, um die Änderungen zu sehen. Das Lesen oder Bestätigen aktiviert keine optionalen Berechtigungen."
        }
    }

    public static func reconsentRequiredNote(_ language: ShellLanguage) -> String {
        switch language {
        case .english: "If you decline, new purposes in this version stay off and your choice is recorded locally."
        case .chinese: "若拒绝，本版本涉及的新增用途将保持关闭，你的决定会记录在本机。"
        case .french: "En cas de refus, les nouvelles finalités de cette version restent désactivées et votre choix est enregistré localement."
        case .japanese: "同意しない場合、本バージョンの新しい利用目的は無効のままとなり、選択内容はこの端末に記録されます。"
        case .russian: "При отказе новые цели этой версии останутся отключены, а ваш выбор сохранится на устройстве."
        case .spanish: "Si rechazas, las nuevas finalidades de esta versión permanecerán desactivadas y tu elección se guardará localmente."
        case .korean: "거부하면 이 버전의 새 목적은 비활성 상태로 유지되며 선택 내용은 기기에 기록됩니다."
        case .german: "Wenn du ablehnst, bleiben neue Zwecke dieser Version deaktiviert und deine Auswahl wird lokal gespeichert."
        }
    }

    public static func openSummary(_ language: ShellLanguage) -> String {
        switch language {
        case .english: "View privacy summary"
        case .chinese: "查看隐私摘要"
        case .french: "Voir le résumé de confidentialité"
        case .japanese: "プライバシーの概要を見る"
        case .russian: "Открыть обзор конфиденциальности"
        case .spanish: "Ver resumen de privacidad"
        case .korean: "개인정보 요약 보기"
        case .german: "Datenschutzübersicht ansehen"
        }
    }

    public static func acknowledge(_ language: ShellLanguage) -> String {
        switch language {
        case .english: "I have read it"
        case .chinese: "已阅读"
        case .french: "J’ai lu"
        case .japanese: "確認しました"
        case .russian: "Ознакомлен(а)"
        case .spanish: "Lo he leído"
        case .korean: "확인했습니다"
        case .german: "Gelesen"
        }
    }

    public static func accept(_ language: ShellLanguage) -> String {
        switch language {
        case .english: "Agree"
        case .chinese: "同意"
        case .french: "Accepter"
        case .japanese: "同意する"
        case .russian: "Согласиться"
        case .spanish: "Aceptar"
        case .korean: "동의"
        case .german: "Zustimmen"
        }
    }

    public static func decline(_ language: ShellLanguage) -> String {
        switch language {
        case .english: "Decline"
        case .chinese: "拒绝"
        case .french: "Refuser"
        case .japanese: "同意しない"
        case .russian: "Отказаться"
        case .spanish: "Rechazar"
        case .korean: "거부"
        case .german: "Ablehnen"
        }
    }

    public static func dismissBanner(_ language: ShellLanguage) -> String {
        switch language {
        case .english: "Dismiss notice"
        case .chinese: "关闭提示"
        case .french: "Fermer l’avis"
        case .japanese: "通知を閉じる"
        case .russian: "Скрыть уведомление"
        case .spanish: "Cerrar aviso"
        case .korean: "알림 닫기"
        case .german: "Hinweis schließen"
        }
    }

    public static func saveFailed(_ language: ShellLanguage) -> String {
        switch language {
        case .english: "Couldn’t save your choice. Please try again."
        case .chinese: "暂时无法保存你的选择，请重试。"
        case .french: "Impossible d’enregistrer votre choix. Veuillez réessayer."
        case .japanese: "選択を保存できませんでした。もう一度お試しください。"
        case .russian: "Не удалось сохранить ваш выбор. Повторите попытку."
        case .spanish: "No se pudo guardar tu elección. Inténtalo de nuevo."
        case .korean: "선택을 저장하지 못했습니다. 다시 시도해 주세요."
        case .german: "Deine Auswahl konnte nicht gespeichert werden. Bitte versuche es erneut."
        }
    }

    public static func ok(_ language: ShellLanguage) -> String {
        switch language {
        case .english: "OK"
        case .chinese: "好"
        case .french: "OK"
        case .japanese: "OK"
        case .russian: "ОК"
        case .spanish: "OK"
        case .korean: "확인"
        case .german: "OK"
        }
    }
}
