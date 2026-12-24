import Foundation
import Testing
@testable import CJShell

@Suite @MainActor
struct PrivacyPolicyVersionGateTests {
    private let newLanguages: [ShellLanguage] = [.french, .japanese, .russian, .spanish, .korean]
    private let allLanguages = ShellLanguage.allCases

    private func makeDefaults() throws -> (UserDefaults, String) {
        let suite = "g2c.privacy-policy-tests.\(UUID().uuidString)"
        let defaults = try #require(UserDefaults(suiteName: suite))
        defaults.removePersistentDomain(forName: suite)
        return (defaults, suite)
    }

    @Test func defaultReleaseAlignsWithPolicyDocument() throws {
        let release = PrivacyPolicyVersionPolicy.defaultRelease
        #expect(release.version == "1.8")
        #expect(release.version == PrivacySummary.currentVersion)
        #expect(release.effectiveDate == "2026-12-21")
        #expect(release.effectiveDate == PrivacySummary.currentEffectiveDate)
        #expect(!release.isMajorChange)
        #expect(!release.requiresReconsent)

        let policyURL = URL(fileURLWithPath: #filePath)
            .deletingLastPathComponent()
            .deletingLastPathComponent()
            .deletingLastPathComponent()
            .deletingLastPathComponent()
            .deletingLastPathComponent()
            .deletingLastPathComponent()
            .appendingPathComponent("docs/privacy/privacy-policy.md")
        let policyText = try String(contentsOf: policyURL, encoding: .utf8)
        #expect(policyText.contains("- 版本：\(release.version)"))
        #expect(policyText.contains("- Version: \(release.version)"))
    }

    @Test func versionComparisonHandlesSemanticAndMalformedValues() {
        #expect(PrivacyPolicyVersionPolicy.compareVersions("1.4", "1.5") == .orderedAscending)
        #expect(PrivacyPolicyVersionPolicy.compareVersions("1.8", "1.8.0") == .orderedSame)
        #expect(PrivacyPolicyVersionPolicy.compareVersions("1.10", "1.9") == .orderedDescending)
        #expect(PrivacyPolicyVersionPolicy.compareVersions("2.0", "1.8") == .orderedDescending)
        #expect(PrivacyPolicyVersionPolicy.compareVersions("1.8", "1.8") == .orderedSame)
        for bad in ["", " ", "1..2", "v1.8", "-1.0", "1.a", "1.8."] {
            #expect(PrivacyPolicyVersionPolicy.parseVersion(bad) == nil, "\(bad)")
            #expect(PrivacyPolicyVersionPolicy.compareVersions(bad, "1.8") == nil, "\(bad)")
        }
    }

    @Test func resolveReleaseAdvancesOrTightensNeverDowngrades() {
        let bundled = PrivacyPolicyRelease(version: "1.8", isMajorChange: false, requiresReconsent: false, effectiveDate: "2026-12-21")
        let older = PrivacyPolicyRelease(version: "1.7", isMajorChange: true, requiresReconsent: true, effectiveDate: "2026-12-10")
        let sameStricter = PrivacyPolicyRelease(version: "1.8", isMajorChange: true, requiresReconsent: true, effectiveDate: " ")
        let sameStricterDate = PrivacyPolicyRelease(version: "1.8.0", isMajorChange: true, requiresReconsent: false, effectiveDate: " 2026-12-25 ")
        let sameNoTightenDate = PrivacyPolicyRelease(version: "1.8", isMajorChange: false, requiresReconsent: false, effectiveDate: "2026-12-30")
        let bundledBlankDate = PrivacyPolicyRelease(version: "1.8", isMajorChange: false, requiresReconsent: false, effectiveDate: " ")
        let newer = PrivacyPolicyRelease(version: "2.0", isMajorChange: true, requiresReconsent: true, effectiveDate: "2027-01-15")
        let newerUnflagged = PrivacyPolicyRelease(version: " 2.1 ", isMajorChange: false, requiresReconsent: false, effectiveDate: " 2027-02-15 ")
        let newerBlankDate = PrivacyPolicyRelease(version: " 1.9 ", isMajorChange: false, requiresReconsent: false, effectiveDate: " ")
        let malformed = PrivacyPolicyRelease(version: "next", isMajorChange: true, requiresReconsent: true, effectiveDate: "2027-01-15")

        #expect(PrivacyPolicyVersionPolicy.resolveRelease(bundled: bundled, remote: nil) == bundled)
        #expect(PrivacyPolicyVersionPolicy.resolveRelease(bundled: bundled, remote: older) == bundled)
        #expect(PrivacyPolicyVersionPolicy.resolveRelease(bundled: bundled, remote: malformed) == bundled)
        #expect(PrivacyPolicyVersionPolicy.resolveRelease(bundled: bundled, remote: newer) == newer)
        #expect(PrivacyPolicyVersionPolicy.resolveRelease(bundled: bundled, remote: sameStricter) ==
                PrivacyPolicyRelease(version: "1.8", isMajorChange: true, requiresReconsent: true, effectiveDate: "2026-12-21"))
        #expect(PrivacyPolicyVersionPolicy.resolveRelease(bundled: bundled, remote: sameStricterDate) ==
                PrivacyPolicyRelease(version: "1.8", isMajorChange: true, requiresReconsent: false, effectiveDate: "2026-12-25"))
        #expect(PrivacyPolicyVersionPolicy.resolveRelease(bundled: bundled, remote: sameNoTightenDate) == bundled)
        #expect(PrivacyPolicyVersionPolicy.resolveRelease(bundled: bundledBlankDate, remote: sameNoTightenDate) ==
                PrivacyPolicyRelease(version: "1.8", isMajorChange: false, requiresReconsent: false, effectiveDate: "2026-12-30"))
        #expect(PrivacyPolicyVersionPolicy.resolveRelease(bundled: newer, remote: newerUnflagged) ==
                PrivacyPolicyRelease(version: "2.1", isMajorChange: true, requiresReconsent: true, effectiveDate: "2027-02-15"))
        #expect(PrivacyPolicyVersionPolicy.resolveRelease(bundled: bundled, remote: newerBlankDate) ==
                PrivacyPolicyRelease(version: "1.9", isMajorChange: false, requiresReconsent: false, effectiveDate: "2026-12-21"))
    }

    @Test func minorUpgradePreservesUnmetReconsentGateForUnconsentedAndDeclinedAccounts() throws {
        let (defaults, suite) = try makeDefaults()
        defer { defaults.removePersistentDomain(forName: suite) }

        let v20 = PrivacyPolicyRelease(version: "2.0", isMajorChange: true, requiresReconsent: true, effectiveDate: "2027-02-01")
        let v21Unflagged = PrivacyPolicyRelease(version: " 2.1 ", isMajorChange: false, requiresReconsent: false, effectiveDate: " 2027-03-01 ")
        let store = PrivacyPolicyVersionStore(defaults: defaults, release: v20)

        let unconsented = "acct-unconsented"
        let declined = "acct-declined"
        #expect(store.recordDecision(.declined, for: declined))

        store.applyRemoteRelease(v21Unflagged)
        #expect(store.policy.activeRelease == PrivacyPolicyRelease(
            version: "2.1", isMajorChange: true, requiresReconsent: true, effectiveDate: "2027-03-01"
        ))
        for account in [unconsented, declined] {
            #expect(store.shouldPresentUpdate(for: account))
            #expect(!store.allowsNewPurposes(for: account))
        }
    }

    @Test func nonMajorChangesNeverPromptOrBlock() throws {
        let (defaults, suite) = try makeDefaults()
        defer { defaults.removePersistentDomain(forName: suite) }

        let v14 = PrivacyPolicyRelease(version: "1.4", isMajorChange: false, requiresReconsent: false, effectiveDate: "2026-12-10")
        let v15 = PrivacyPolicyRelease(version: "1.5", isMajorChange: false, requiresReconsent: false, effectiveDate: "2026-12-10")
        let store = PrivacyPolicyVersionStore(defaults: defaults, release: v14)
        #expect(!store.shouldPresentUpdate(for: "acct-a"))
        #expect(store.allowsNewPurposes(for: "acct-a"))
        #expect(store.recordAcknowledged(for: "acct-a"))

        store.applyRemoteRelease(v15)
        #expect(!store.shouldPresentUpdate(for: "acct-a"))
        #expect(store.allowsNewPurposes(for: "acct-a"))

        store.applyRemoteRelease(PrivacyPolicyVersionPolicy.defaultRelease)
        #expect(!store.shouldPresentUpdate(for: "acct-a"))
        #expect(store.allowsNewPurposes(for: "acct-a"))
        #expect(!store.shouldPresentUpdate(for: nil))
        #expect(store.allowsNewPurposes(for: nil))
    }

    @Test func majorChangePromptsOncePersistsEvidenceAndMatchesSummary() throws {
        let (defaults, suite) = try makeDefaults()
        defer { defaults.removePersistentDomain(forName: suite) }

        let t0 = Date(timeIntervalSince1970: 1_800_000_000)
        let majorV20 = PrivacyPolicyRelease(version: "2.0", isMajorChange: true, requiresReconsent: false, effectiveDate: "2027-02-01")
        let store = PrivacyPolicyVersionStore(defaults: defaults, release: majorV20)

        #expect(store.shouldPresentUpdate(for: "acct-a"))
        #expect(store.allowsNewPurposes(for: "acct-a"))

        // Summary helpers carry matching release metadata for the opened view.
        for language in allLanguages {
            let notice = PrivacySummary.updateNotice(language, release: majorV20)
            let heading = PrivacySummary.releaseHeading(language, release: majorV20)
            let mismatch = PrivacySummary.releaseMismatchNote(language, release: majorV20)
            #expect(notice.contains("2.0") && notice.contains("2027-02-01"))
            #expect(heading.contains("2.0") && heading.contains("2027-02-01"))
            #expect(mismatch.contains("2.0") && mismatch.contains(PrivacySummary.currentVersion) && mismatch.contains(PrivacySummary.policyURL))
        }

        // Confirm reading -> same version does not prompt again, including across store recreation.
        #expect(store.recordAcknowledged(for: "acct-a", at: t0))
        #expect(!store.shouldPresentUpdate(for: "acct-a"))
        let reloaded = PrivacyPolicyVersionStore(defaults: defaults, release: majorV20)
        #expect(!reloaded.shouldPresentUpdate(for: "acct-a"))
        let record = try #require(reloaded.record(for: "acct-a"))
        #expect(record.acknowledgedVersion == "2.0")
        #expect(record.evidence == [
            PrivacyPolicyEvidence(version: "2.0", decision: .acknowledged, recordedAt: t0,
                                  effectiveDate: "2027-02-01", requiresReconsent: false)
        ])

        // Minor 2.1 does not re-prompt; older major 1.9 does not re-prompt; major 2.2 does prompt once.
        reloaded.setPolicy(PrivacyPolicyVersionPolicy(activeRelease:
            PrivacyPolicyRelease(version: "2.1", isMajorChange: false, requiresReconsent: false, effectiveDate: "2027-03-01")))
        #expect(!reloaded.shouldPresentUpdate(for: "acct-a"))
        reloaded.setPolicy(PrivacyPolicyVersionPolicy(activeRelease:
            PrivacyPolicyRelease(version: "1.9", isMajorChange: true, requiresReconsent: false, effectiveDate: "2027-01-20")))
        #expect(!reloaded.shouldPresentUpdate(for: "acct-a"))
        reloaded.setPolicy(PrivacyPolicyVersionPolicy(activeRelease:
            PrivacyPolicyRelease(version: "2.2", isMajorChange: true, requiresReconsent: false, effectiveDate: "2027-04-01")))
        #expect(reloaded.shouldPresentUpdate(for: "acct-a"))
    }

    @Test func isolatesAccountsFromEachOtherAndFromAnonymous() throws {
        let (defaults, suite) = try makeDefaults()
        defer { defaults.removePersistentDomain(forName: suite) }

        let env = UUID()
        let accountA = PrivacyPolicyVersionPolicy.accountKey(environment: env, account: UUID())
        let accountB = PrivacyPolicyVersionPolicy.accountKey(environment: env, account: UUID())
        let literalAnonymousAccount = "anonymous"

        // Keys are SHA-256 hashed and domain-separated.
        let keyA = PrivacyPolicyVersionPolicy.storageKey(for: accountA)
        let keyAnonNil = PrivacyPolicyVersionPolicy.storageKey(for: nil)
        let keyAnonEmpty = PrivacyPolicyVersionPolicy.storageKey(for: "   ")
        let keyLiteral = PrivacyPolicyVersionPolicy.storageKey(for: literalAnonymousAccount)
        #expect(!keyA.contains(accountA))
        #expect(keyAnonNil == keyAnonEmpty)
        #expect(keyAnonNil != keyLiteral)
        #expect(keyA != PrivacyPolicyVersionPolicy.storageKey(for: accountB))

        let release = PrivacyPolicyRelease(version: "2.0", isMajorChange: true, requiresReconsent: true, effectiveDate: "2027-02-01")
        let store = PrivacyPolicyVersionStore(defaults: defaults, release: release)

        #expect(store.recordDecision(.accepted, for: accountA))
        #expect(!store.shouldPresentUpdate(for: accountA))
        #expect(store.allowsNewPurposes(for: accountA))

        // Account B, anonymous, and literal "anonymous" account remain unaffected and fail-closed.
        for other in [Optional(accountB), nil, Optional(literalAnonymousAccount)] {
            #expect(store.shouldPresentUpdate(for: other))
            #expect(!store.allowsNewPurposes(for: other))
        }

        // Cleanup erases only Account A.
        #expect(store.recordDecision(.accepted, for: accountB))
        #expect(store.recordDecision(.declined, for: nil))
        store.erase(for: accountA)
        try store.requireAbsent(for: accountA)
        #expect(store.shouldPresentUpdate(for: accountA))
        #expect(!store.allowsNewPurposes(for: accountA))
        #expect(!store.shouldPresentUpdate(for: accountB))
        #expect(store.allowsNewPurposes(for: accountB))
        #expect(!store.shouldPresentUpdate(for: nil))
        #expect(!store.allowsNewPurposes(for: nil))
    }

    @Test func reconsentFailClosedForAcceptDeclineAndCorruption() throws {
        let (defaults, suite) = try makeDefaults()
        defer { defaults.removePersistentDomain(forName: suite) }

        let t1 = Date(timeIntervalSince1970: 1_800_000_100)
        let t2 = Date(timeIntervalSince1970: 1_800_000_200)
        let t3 = Date(timeIntervalSince1970: 1_800_000_300)
        let t4 = Date(timeIntervalSince1970: 1_800_000_400)

        let v18 = PrivacyPolicyRelease(version: "1.8", isMajorChange: false, requiresReconsent: false, effectiveDate: "2026-12-21")
        let v20 = PrivacyPolicyRelease(version: "2.0", isMajorChange: true, requiresReconsent: true, effectiveDate: "2027-02-01")
        let v21 = PrivacyPolicyRelease(version: "2.1", isMajorChange: true, requiresReconsent: true, effectiveDate: "2027-03-01")

        let account = "acct-reconsent"
        let store = PrivacyPolicyVersionStore(defaults: defaults, release: v18)
        #expect(store.recordDecision(.accepted, for: account, at: t1))

        // Upgrade to 2.0 requiring reconsent -> prompts and blocks new purposes until accepted.
        store.applyRemoteRelease(v20)
        #expect(store.shouldPresentUpdate(for: account))
        #expect(!store.allowsNewPurposes(for: account))

        // Mere acknowledgement must not satisfy or suppress reconsent.
        #expect(!store.recordAcknowledged(for: account, at: t2))
        #expect(store.shouldPresentUpdate(for: account))
        #expect(!store.allowsNewPurposes(for: account))

        // Decline -> stops re-prompting for 2.0, keeps new purposes blocked, keeps evidence.
        #expect(store.recordDecision(.declined, for: account, at: t2))
        #expect(!store.shouldPresentUpdate(for: account))
        #expect(!store.allowsNewPurposes(for: account))
        let declinedRecord = try #require(store.record(for: account))
        #expect(declinedRecord.acceptedVersion == "1.8")
        #expect(declinedRecord.declinedVersion == "2.0")
        #expect(declinedRecord.evidence.last == PrivacyPolicyEvidence(
            version: "2.0", decision: .declined, recordedAt: t2, effectiveDate: "2027-02-01", requiresReconsent: true
        ))

        // Later accept 2.0 -> clears declinedVersion, keeps historic declined evidence, allows new purposes.
        #expect(store.recordDecision(.accepted, for: account, at: t3))
        #expect(!store.shouldPresentUpdate(for: account))
        #expect(store.allowsNewPurposes(for: account))
        let acceptedRecord = try #require(store.record(for: account))
        #expect(acceptedRecord.acceptedVersion == "2.0")
        #expect(acceptedRecord.declinedVersion == nil)
        #expect(acceptedRecord.evidence.count == 3)
        #expect(acceptedRecord.evidence[1].decision == .declined)
        #expect(acceptedRecord.evidence[2].decision == .accepted)

        // Later decline 2.0 -> withdraws 2.0 and blocks new purposes again while preserving audit trail.
        #expect(store.recordDecision(.declined, for: account, at: t4))
        #expect(!store.allowsNewPurposes(for: account))
        let withdrawnRecord = try #require(store.record(for: account))
        #expect(withdrawnRecord.acceptedVersion == nil)
        #expect(withdrawnRecord.declinedVersion == "2.0")
        #expect(withdrawnRecord.evidence.count == 4)

        // Re-accept 2.0 then advance to 2.1 requiring reconsent -> prompts and blocks again.
        #expect(store.recordDecision(.accepted, for: account, at: t4))
        #expect(store.allowsNewPurposes(for: account))
        store.applyRemoteRelease(v21)
        #expect(store.shouldPresentUpdate(for: account))
        #expect(!store.allowsNewPurposes(for: account))

        // Corrupted payload fails closed.
        defaults.set(Data("not-json".utf8), forKey: PrivacyPolicyVersionPolicy.storageKey(for: account))
        #expect(store.loadState(for: account) == .corrupted)
        #expect(store.shouldPresentUpdate(for: account))
        #expect(!store.allowsNewPurposes(for: account))

        // Accepted version without matching .accepted evidence fails closed and still prompts (no deadlock).
        let policyV21 = PrivacyPolicyVersionPolicy(activeRelease: v21)
        let forged = PrivacyPolicyAccountRecord(acceptedVersion: "2.1", evidence: [])
        let mismatchedEvidence = PrivacyPolicyAccountRecord(
            acceptedVersion: "2.1",
            evidence: [
                PrivacyPolicyEvidence(version: "2.1", decision: .acknowledged, recordedAt: t4,
                                      effectiveDate: "2027-03-01", requiresReconsent: false),
                PrivacyPolicyEvidence(version: "2.0", decision: .accepted, recordedAt: t4,
                                      effectiveDate: "2027-02-01", requiresReconsent: true),
            ]
        )
        for incomplete in [forged, mismatchedEvidence] {
            #expect(!policyV21.allowsNewPurposes(for: incomplete))
            #expect(policyV21.shouldPresentUpdate(for: incomplete))
        }
        let encoder = JSONEncoder()
        encoder.dateEncodingStrategy = .iso8601
        defaults.set(try encoder.encode(forged), forKey: PrivacyPolicyVersionPolicy.storageKey(for: account))
        #expect(!store.allowsNewPurposes(for: account))
        #expect(store.shouldPresentUpdate(for: account))
        #expect(store.recordDecision(.accepted, for: account, at: t4))
        #expect(store.allowsNewPurposes(for: account))
        #expect(!store.shouldPresentUpdate(for: account))

        // Malformed active release with requiresReconsent fails closed and refuses writes.
        let malformedStore = PrivacyPolicyVersionStore(
            defaults: defaults,
            release: PrivacyPolicyRelease(version: "bad", isMajorChange: true, requiresReconsent: true, effectiveDate: "2027-04-01")
        )
        #expect(malformedStore.shouldPresentUpdate(for: account))
        #expect(!malformedStore.allowsNewPurposes(for: account))
        #expect(!malformedStore.recordDecision(.accepted, for: account))
    }

    @Test func copyCoversAllSevenLanguagesWithoutMisFallback() {
        let reconsentRelease = PrivacyPolicyRelease(version: "2.0", isMajorChange: true, requiresReconsent: true, effectiveDate: "2027-02-01")
        let noticeRelease = PrivacyPolicyRelease(version: "2.0", isMajorChange: true, requiresReconsent: false, effectiveDate: "2027-02-01")
        let chineseMarkers = ["隐私", "拒绝", "生效", "确认", "查看", "关闭", "重试", "本机"]

        for language in allLanguages {
            #expect(PrivacySummary.updateNotice(language, release: PrivacyPolicyVersionPolicy.defaultRelease) ==
                    PrivacySummary.updateNotice(language))

            let values = [
                PrivacyPolicyVersionCopy.bannerTitle(language, release: reconsentRelease),
                PrivacyPolicyVersionCopy.bannerAction(language),
                PrivacyPolicyVersionCopy.sheetTitle(language),
                PrivacyPolicyVersionCopy.effectiveDateLine(language, date: reconsentRelease.effectiveDate),
                PrivacyPolicyVersionCopy.sheetMessage(language, release: reconsentRelease),
                PrivacyPolicyVersionCopy.sheetMessage(language, release: noticeRelease),
                PrivacyPolicyVersionCopy.reconsentRequiredNote(language),
                PrivacyPolicyVersionCopy.openSummary(language),
                PrivacyPolicyVersionCopy.acknowledge(language),
                PrivacyPolicyVersionCopy.accept(language),
                PrivacyPolicyVersionCopy.decline(language),
                PrivacyPolicyVersionCopy.dismissBanner(language),
                PrivacyPolicyVersionCopy.saveFailed(language),
                PrivacyPolicyVersionCopy.ok(language),
                PrivacySummary.updateNotice(language, release: noticeRelease),
                PrivacySummary.releaseHeading(language, release: noticeRelease),
                PrivacySummary.releaseMismatchNote(language, release: noticeRelease),
            ]
            #expect(values.allSatisfy { !$0.isEmpty }, "\(language.bcp47)")
            #expect(PrivacyPolicyVersionCopy.bannerTitle(language, release: reconsentRelease).contains("2.0"))
            #expect(PrivacyPolicyVersionCopy.effectiveDateLine(language, date: "2027-02-01").contains("2027-02-01"))
            #expect(PrivacyPolicyVersionCopy.sheetMessage(language, release: reconsentRelease).contains("2.0"))
            #expect(PrivacyPolicyVersionCopy.sheetMessage(language, release: noticeRelease).contains("2.0"))
        }

        for language in newLanguages {
            #expect(PrivacyPolicyVersionCopy.sheetTitle(language) != PrivacyPolicyVersionCopy.sheetTitle(.english))
            #expect(PrivacyPolicyVersionCopy.sheetTitle(language) != PrivacyPolicyVersionCopy.sheetTitle(.chinese))
            #expect(PrivacyPolicyVersionCopy.openSummary(language) != PrivacyPolicyVersionCopy.openSummary(.english))
            #expect(PrivacyPolicyVersionCopy.openSummary(language) != PrivacyPolicyVersionCopy.openSummary(.chinese))
            #expect(PrivacyPolicyVersionCopy.accept(language) != PrivacyPolicyVersionCopy.accept(.english))
            #expect(PrivacyPolicyVersionCopy.decline(language) != PrivacyPolicyVersionCopy.decline(.english))
            #expect(PrivacyPolicyVersionCopy.sheetMessage(language, release: reconsentRelease) !=
                    PrivacyPolicyVersionCopy.sheetMessage(.english, release: reconsentRelease))
            #expect(PrivacyPolicyVersionCopy.sheetMessage(language, release: noticeRelease) !=
                    PrivacyPolicyVersionCopy.sheetMessage(.english, release: noticeRelease))
            #expect(PrivacySummary.updateNotice(language, release: noticeRelease) !=
                    PrivacySummary.updateNotice(.english, release: noticeRelease))
            #expect(PrivacySummary.releaseHeading(language, release: noticeRelease) !=
                    PrivacySummary.releaseHeading(.english, release: noticeRelease))
            #expect(PrivacySummary.releaseMismatchNote(language, release: noticeRelease) !=
                    PrivacySummary.releaseMismatchNote(.english, release: noticeRelease))

            let combined = [
                PrivacyPolicyVersionCopy.bannerTitle(language, release: reconsentRelease),
                PrivacyPolicyVersionCopy.sheetTitle(language),
                PrivacyPolicyVersionCopy.sheetMessage(language, release: reconsentRelease),
                PrivacyPolicyVersionCopy.sheetMessage(language, release: noticeRelease),
                PrivacyPolicyVersionCopy.reconsentRequiredNote(language),
                PrivacyPolicyVersionCopy.openSummary(language),
                PrivacyPolicyVersionCopy.acknowledge(language),
                PrivacyPolicyVersionCopy.accept(language),
                PrivacyPolicyVersionCopy.decline(language),
                PrivacyPolicyVersionCopy.dismissBanner(language),
                PrivacyPolicyVersionCopy.saveFailed(language),
                PrivacySummary.updateNotice(language, release: noticeRelease),
                PrivacySummary.releaseHeading(language, release: noticeRelease),
                PrivacySummary.releaseMismatchNote(language, release: noticeRelease),
            ].joined(separator: "\n")
            for marker in chineseMarkers {
                #expect(!combined.contains(marker), "\(language.bcp47) leaked Chinese marker \(marker)")
            }
        }
    }

    @Test func summaryVersionComparisonUsesSemanticOrder() {
        let v18 = PrivacyPolicyRelease(version: "1.8", isMajorChange: false, requiresReconsent: false, effectiveDate: "2026-12-21")
        let v180 = PrivacyPolicyRelease(version: "1.8.0", isMajorChange: false, requiresReconsent: false, effectiveDate: "2026-12-21")
        let v18Spaced = PrivacyPolicyRelease(version: " 1.8 ", isMajorChange: false, requiresReconsent: false, effectiveDate: "2026-12-21")
        let v17 = PrivacyPolicyRelease(version: "1.7", isMajorChange: false, requiresReconsent: false, effectiveDate: "2026-12-15")
        let v20 = PrivacyPolicyRelease(version: "2.0", isMajorChange: true, requiresReconsent: false, effectiveDate: "2027-02-01")
        let malformed = PrivacyPolicyRelease(version: "next", isMajorChange: true, requiresReconsent: true, effectiveDate: "2027-02-01")

        for language in allLanguages {
            #expect(PrivacySummary.updateNotice(language, release: v180) == PrivacySummary.updateNotice(language))
            #expect(PrivacySummary.updateNotice(language, release: v18Spaced) == PrivacySummary.updateNotice(language))
        }
        #expect(!PrivacySummary.shouldShowReleaseMismatchNote(for: v18))
        #expect(!PrivacySummary.shouldShowReleaseMismatchNote(for: v180))
        #expect(!PrivacySummary.shouldShowReleaseMismatchNote(for: v18Spaced))
        #expect(!PrivacySummary.shouldShowReleaseMismatchNote(for: v17))
        #expect(PrivacySummary.shouldShowReleaseMismatchNote(for: v20))
        #expect(PrivacySummary.shouldShowReleaseMismatchNote(for: malformed))
    }
}
