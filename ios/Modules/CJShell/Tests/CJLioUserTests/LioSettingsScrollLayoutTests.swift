import Foundation
import Testing
@testable import CJLioUser

/// Regression tests for #3441: both Settings pages must use eager `ScrollView { VStack }` grouped cards
/// instead of lazy `List`, keep row labels full-width and multi-line wrapping without clipping, and keep
/// all seven-language Settings copy non-empty.
struct LioSettingsScrollLayoutTests {
    private static var sourcesURL: URL {
        URL(fileURLWithPath: #filePath)
            .deletingLastPathComponent()
            .deletingLastPathComponent()
            .deletingLastPathComponent()
            .appendingPathComponent("Sources/CJLioUser")
    }

    private func loadSource(_ name: String) throws -> String {
        try String(contentsOf: Self.sourcesURL.appendingPathComponent(name), encoding: .utf8)
    }

    private func slice(_ source: String, from marker: String, until endMarker: String) throws -> String {
        let start = try #require(source.range(of: marker), "Missing start marker: \(marker)")
        let rest = source[start.lowerBound...]
        let end = try #require(rest.range(of: endMarker), "Missing end marker: \(endMarker)")
        return String(rest[..<end.lowerBound])
    }

    @Test func legacySettingsUsesEagerScrollViewCardsInsteadOfLazyList() throws {
        let home = try loadSource("LioHome.swift")
        let settings = try slice(
            home,
            from: "@ViewBuilder private func settings(rebuiltPages: LioMePages?) -> some View {",
            until: "private var sessionRecoveryBanner: some View {"
        )

        #expect(!settings.contains("List {"), "Legacy Settings must not revert to lazy List (#3441)")
        #expect(!settings.contains("LazyVStack"), "Legacy Settings must stay eager (#3441)")
        #expect(!settings.contains("Form {"), "Legacy Settings must not revert to lazy Form (#3441)")
        #expect(!settings.contains(".lioRow()"))
        #expect(!settings.contains(".lioPage()"))

        #expect(settings.contains("LioMeSettingsPage(language: language, pages: pages, isDemo: isDemo, archive: archive)"))
        #expect(settings.contains("LioSettingsScrollPage {"))
        #expect(settings.contains("LioSettingsGroupCard {"))
        #expect(settings.contains("LioMeAccountLink(language: language, pages: hostPages)"))
        #expect(settings.contains("hostPages.general"))
        #expect(settings.contains("hostPages.about"))
        #expect(settings.contains("LioIcpFilingRow(language: language)"))
        #expect(settings.contains("menu"))
        #expect(settings.contains("LioChatArchiveLink(archive: archive, language: language)"))
        #expect(settings.contains(".labelStyle(LioSettingsArchiveLabelStyle())"))
        #expect(settings.contains(#"language.text("Sample replies only", "仅提供演示回答")"#))
        #expect(settings.contains(#".navigationTitle(language.text("Settings", "设置"))"#))
        #expect(settings.contains(".navigationBarTitleDisplayMode(.inline)"))
    }

    @Test func rebuiltSettingsAndSharedLayoutAvoidLazyContainersAndWrapFullWidth() throws {
        let mePages = try loadSource("LioMePages.swift")

        let scrollPage = try slice(
            mePages,
            from: "struct LioSettingsScrollPage<Content: View>: View {",
            until: "struct LioSettingsGroupCard<Header: View, Content: View>: View {"
        )
        #expect(scrollPage.contains("ScrollView {"))
        #expect(scrollPage.contains("VStack(alignment: .leading"))
        #expect(!scrollPage.contains("List {"))
        #expect(!scrollPage.contains("LazyVStack"))
        #expect(!scrollPage.contains("Form {"))
        #expect(scrollPage.contains(".lioPageCanvas()"))
        #expect(scrollPage.contains(#".accessibilityIdentifier("lio.settings.scroll")"#))

        let archiveStyle = try slice(
            mePages,
            from: "struct LioSettingsArchiveLabelStyle: LabelStyle {",
            until: "/// One profile and memory card"
        )
        #expect(archiveStyle.contains(".multilineTextAlignment(.leading)"))
        #expect(archiveStyle.contains(".fixedSize(horizontal: false, vertical: true)"))
        #expect(archiveStyle.contains(".frame(maxWidth: .infinity, alignment: .leading)"))
        #expect(archiveStyle.contains(".frame(maxWidth: .infinity, minHeight: 52, alignment: .leading)"))
        #expect(archiveStyle.contains(#"Image(systemName: "chevron.forward")"#))
        #expect(archiveStyle.contains(".accessibilityHidden(true)"))

        let icpRow = try slice(
            mePages,
            from: "public struct LioIcpFilingRow: View {",
            until: "/// What the host gives the rebuilt Me page"
        )
        #expect(icpRow.contains(".multilineTextAlignment(.leading)"))
        #expect(icpRow.contains(".fixedSize(horizontal: false, vertical: true)"))
        #expect(icpRow.contains(".frame(maxWidth: .infinity, alignment: .leading)"))
        #expect(icpRow.contains(".frame(maxWidth: .infinity, minHeight: 52, alignment: .leading)"))
        #expect(icpRow.contains(".accessibilityLabel(LioIcpFiling.line(language))"))
        #expect(icpRow.contains(".accessibilityAddTraits(.isLink)"))
        #expect(icpRow.contains(#".accessibilityIdentifier("lio.me.icp-filing")"#))

        let rowLabel = try slice(
            mePages,
            from: "private struct LioMeRowLabel: View {",
            until: "/// Eager grouped-card page container for Settings (#3441)"
        )
        #expect(rowLabel.contains(".frame(maxWidth: .infinity, alignment: .leading)"))
        #expect(rowLabel.contains(".frame(maxWidth: .infinity, minHeight: 52, alignment: .leading)"))

        let settingsPage = try slice(
            mePages,
            from: "struct LioMeSettingsPage: View {",
            until: "static var version: String {"
        )
        #expect(!settingsPage.contains("List {"), "LioMeSettingsPage must not revert to lazy List (#3441)")
        #expect(!settingsPage.contains("LazyVStack"), "LioMeSettingsPage must stay eager (#3441)")
        #expect(!settingsPage.contains("Form {"), "LioMeSettingsPage must not revert to lazy Form (#3441)")
        #expect(!settingsPage.contains(".lioRow()"))
        #expect(!settingsPage.contains(".lioPage()"))
        #expect(settingsPage.contains("LioSettingsScrollPage {"))
        #expect(settingsPage.contains("LioSettingsGroupCard"))
        #expect(settingsPage.contains("LioMeAccountLink(language: language, pages: pages)"))
        #expect(settingsPage.contains("LioChatArchiveLink(archive: archive, language: language)"))
        #expect(settingsPage.contains(".labelStyle(LioSettingsArchiveLabelStyle())"))
        #expect(settingsPage.contains("LioIcpFilingRow(language: language)"))
        #expect(settingsPage.contains(#".environment(\.lioI18nPolicy, pages.i18nPolicy)"#))
        #expect(settingsPage.contains(".navigationTitle(LioMePagesCopy.settings(language))"))
        #expect(settingsPage.contains(".navigationBarTitleDisplayMode(.inline)"))

        for identifier in [
            "lio.me.reminders",
            "lio.me.notifications",
            "lio.me.privacy",
            "lio.me.location",
            "lio.me.copy-problem-notes",
            "lio.me.privacy-policy",
            "lio.me.subscription",
            "lio.me.version",
        ] {
            #expect(settingsPage.contains("\"\(identifier)\""), "Missing identifier: \(identifier)")
        }

        let accountLink = try slice(
            mePages,
            from: "struct LioMeAccountLink: View {",
            until: "struct LioMeSettingsPage: View {"
        )
        #expect(accountLink.contains(#".accessibilityIdentifier("lio.me.account")"#))
        #expect(accountLink.contains(#"trailingSymbol: "chevron.forward""#))
    }

    @Test func settingsCopyCoversAllSevenLanguagesWithoutEmptyStrings() {
        let groupedCopies: [LioMeText] = [
            LioMePagesCopy.account,
            LioMePagesCopy.general,
            LioMePagesCopy.reminders,
            LioMePagesCopy.notifications,
            LioMePagesCopy.aiAndMemory,
            LioMePagesCopy.aiProcessing,
            LioMePagesCopy.privacy,
            LioMePagesCopy.location,
            LioMePagesCopy.privacyAndData,
            LioMePagesCopy.reportProblem,
            LioMePagesCopy.helpAndFeedback,
            LioMePagesCopy.privacyPolicy,
            LioMePagesCopy.plans,
            LioMePagesCopy.version,
            LioMePagesCopy.about,
            LioIcpFiling.labelCopy,
        ]

        for language in LioLanguage.allCases {
            let singleStrings = [
                LioMePagesCopy.settings(language),
                LioMePagesCopy.demoRepliesOnly(language),
                LioMePagesCopy.reviewLocationSettings(language),
                LioMePagesCopy.reportProblemNote(language),
                LioMePagesCopy.copied(language),
                LioMePagesCopy.copyIssueRecord(language),
                LioIcpFiling.label(language),
                LioIcpFiling.line(language),
                LioMeLanguagePickerModel.title(language),
                LioMeLanguagePickerModel.shortLabel(language),
            ]
            for value in singleStrings {
                #expect(!value.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty, "\(language.bcp47)")
            }

            let icpLine = LioIcpFiling.line(language)
            #expect(icpLine.hasPrefix(LioIcpFiling.label(language)), "\(language.bcp47): \(icpLine)")
            #expect(icpLine.hasSuffix(LioIcpFiling.number), "\(language.bcp47): \(icpLine)")

            for copy in groupedCopies {
                let display = LioMeBilingualDisplay.resolve(language: language, copy: copy)
                #expect(!display.primary.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty, "\(language.bcp47): \(copy.en)")
                #expect(!display.accessibilityLabel.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty, "\(language.bcp47): \(copy.en)")
                if language == .english || language == .chinese {
                    #expect(display.secondary?.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty == false, "\(language.bcp47): \(copy.en)")
                } else {
                    #expect(display.secondary == nil, "\(language.bcp47): \(copy.en)")
                }
            }
        }
    }
}
