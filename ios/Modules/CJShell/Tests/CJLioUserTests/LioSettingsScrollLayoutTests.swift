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
        #expect(settings.contains(#"en: "Sample replies only""#))
        #expect(settings.contains(#"zh: "仅提供演示回答""#))
        #expect(settings.contains(#".navigationTitle(language.pick("#))
        #expect(settings.contains(#"de: "Einstellungen""#))
        #expect(settings.contains(".navigationBarTitleDisplayMode(.inline)"))

        // #3522 review: `.buttonStyle(.plain)` must be row-scoped, never card-wide over Menu/Picker controls.
        let mainCard = try slice(settings, from: "if let hostPages {", until: "if let archive {")
        #expect(!mainCard.contains(".buttonStyle(.plain)"))
    }

    @Test func hostInjectedSettingsRowsStayFullWidthAccessibleOutsideList() throws {
        // B1: LioAppearancePicker must use `Menu { Picker(...) } label: { ... }` so label/icon stay visible
        // outside `List`, keep a >= 44pt full-width hit target, and retain the selected value in `.label`
        // for `LioHomeUITests`.
        let appearanceSource = try loadSource("LioAppearance.swift")
        let appearancePicker = try slice(
            appearanceSource,
            from: "public struct LioAppearancePicker: View {",
            until: "/// The icon well of every row on Me"
        )
        #expect(appearancePicker.contains("Menu {"))
        #expect(appearancePicker.contains("Picker(title, selection: $appearance)"))
        #expect(!appearancePicker.contains(".pickerStyle(.menu)"))
        #expect(!appearancePicker.contains(".buttonStyle(.plain)"))
        #expect(appearancePicker.contains(#"LioMeRowIcon("circle.lefthalf.filled")"#))
        #expect(appearancePicker.contains("typeSize.isAccessibilitySize"))
        #expect(appearancePicker.contains(".foregroundStyle(LioTheme.ink)"))
        #expect(appearancePicker.contains(".foregroundStyle(LioTheme.inkSecondary)"))
        #expect(appearancePicker.contains(".multilineTextAlignment(.leading)"))
        #expect(appearancePicker.contains(".fixedSize(horizontal: false, vertical: true)"))
        #expect(appearancePicker.contains(#"Image(systemName: "chevron.up.chevron.down")"#))
        #expect(appearancePicker.contains(".padding(.vertical, 4)"))
        #expect(appearancePicker.contains(".frame(maxWidth: .infinity, minHeight: 44, alignment: .leading)"))
        #expect(appearancePicker.contains(".contentShape(Rectangle())"))
        #expect(appearancePicker.contains(".tint(LioTheme.inkSecondary)"))
        #expect(appearancePicker.contains(#".accessibilityLabel("\(title), \(selected)")"#))
        #expect(!appearancePicker.contains(#".accessibilityLabel(title)"#))
        #expect(!appearancePicker.contains(#".accessibilityLabel("Appearance")"#))
        #expect(appearancePicker.contains(#".accessibilityIdentifier("lio.appearance")"#))

        // B2: LioMenuAboutRows inside ios/App/CJProbeApp.swift must keep >= 44pt full-width label hit areas,
        // ink foregrounds, wrapping titles, trailing chevrons, and row-scoped `.buttonStyle(.plain)`.
        let probeAppURL = Self.sourcesURL
            .deletingLastPathComponent()
            .deletingLastPathComponent()
            .deletingLastPathComponent()
            .deletingLastPathComponent()
            .appendingPathComponent("App/CJProbeApp.swift")
        let probeApp = try String(contentsOf: probeAppURL, encoding: .utf8)
        let aboutRows = try slice(
            probeApp,
            from: "private struct LioMenuAboutRows: View {",
            until: "@Observable private final class LioInformationPresentation {"
        )
        let infoRow = try slice(
            aboutRows,
            from: "Button { information.isPresented = true } label: {",
            until: "NavigationLink {"
        )
        let infoLabel = try slice(infoRow, from: "HStack(spacing: 12) {", until: ".buttonStyle(.plain)")
        #expect(infoLabel.contains(#"LioMeRowIcon("info.circle")"#))
        #expect(infoLabel.contains(".foregroundStyle(LioTheme.ink)"))
        #expect(infoLabel.contains(".multilineTextAlignment(.leading)"))
        #expect(infoLabel.contains(".fixedSize(horizontal: false, vertical: true)"))
        #expect(infoLabel.contains("Spacer(minLength: 8)"))
        #expect(infoLabel.contains(#"Image(systemName: "chevron.forward")"#))
        #expect(infoLabel.contains(".foregroundStyle(LioTheme.inkSecondary)"))
        #expect(infoLabel.contains(".accessibilityHidden(true)"))
        #expect(infoLabel.contains(".padding(.vertical, 4)"))
        #expect(infoLabel.contains(".frame(maxWidth: .infinity, minHeight: 44, alignment: .leading)"))
        #expect(infoLabel.contains(".contentShape(Rectangle())"))
        let infoAfterButtonStyle = try slice(infoRow, from: ".buttonStyle(.plain)", until: #".accessibilityIdentifier("lio.information")"#)
        #expect(!infoAfterButtonStyle.contains(".frame(minHeight: 44"))

        let privacyRow = String(aboutRows[try #require(aboutRows.range(of: "NavigationLink {")).lowerBound...])
        let privacyLabel = try slice(privacyRow, from: "HStack(spacing: 12) {", until: ".buttonStyle(.plain)")
        #expect(privacyLabel.contains(#"LioMeRowIcon("hand.raised")"#))
        #expect(privacyLabel.contains(".foregroundStyle(LioTheme.ink)"))
        #expect(privacyLabel.contains(".multilineTextAlignment(.leading)"))
        #expect(privacyLabel.contains(".fixedSize(horizontal: false, vertical: true)"))
        #expect(privacyLabel.contains("Spacer(minLength: 8)"))
        #expect(privacyLabel.contains(#"Image(systemName: "chevron.forward")"#))
        #expect(privacyLabel.contains(".foregroundStyle(LioTheme.inkSecondary)"))
        #expect(privacyLabel.contains(".accessibilityHidden(true)"))
        #expect(privacyLabel.contains(".padding(.vertical, 4)"))
        #expect(privacyLabel.contains(".frame(maxWidth: .infinity, minHeight: 44, alignment: .leading)"))
        #expect(privacyLabel.contains(".contentShape(Rectangle())"))
        let privacyAfterButtonStyle = try slice(privacyRow, from: ".buttonStyle(.plain)", until: #".accessibilityIdentifier("lio.privacy-summary")"#)
        #expect(!privacyAfterButtonStyle.contains(".frame(minHeight: 44"))

        // B3: LioBetaContentRow must match B2 outside `List`.
        let betaSource = try loadSource("LioBetaContentRow.swift")
        let betaRow = try slice(
            betaSource,
            from: "public struct LioBetaContentRow: View {",
            until: "private struct LioBetaContentDetails: View {"
        )
        let betaLabel = try slice(betaRow, from: "HStack(spacing: 12) {", until: ".buttonStyle(.plain)")
        #expect(betaLabel.contains(#"LioMeRowIcon("arrow.triangle.2.circlepath")"#))
        #expect(betaLabel.contains(".foregroundStyle(LioTheme.ink)"))
        #expect(betaLabel.contains(".multilineTextAlignment(.leading)"))
        #expect(betaLabel.contains(".fixedSize(horizontal: false, vertical: true)"))
        #expect(betaLabel.contains("Spacer(minLength: 8)"))
        #expect(betaLabel.contains(#"Image(systemName: "chevron.forward")"#))
        #expect(betaLabel.contains(".foregroundStyle(LioTheme.inkSecondary)"))
        #expect(betaLabel.contains(".accessibilityHidden(true)"))
        #expect(betaLabel.contains(".padding(.vertical, 4)"))
        #expect(betaLabel.contains(".frame(maxWidth: .infinity, minHeight: 44, alignment: .leading)"))
        #expect(betaLabel.contains(".contentShape(Rectangle())"))
        let betaAfterButtonStyle = try slice(betaRow, from: ".buttonStyle(.plain)", until: #".accessibilityIdentifier("lio.content.beijing")"#)
        #expect(!betaAfterButtonStyle.contains(".frame(minHeight: 44"))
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
        #expect(icpRow.contains(".buttonStyle(.plain)"))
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

        let privacyPolicyLink = try slice(
            settingsPage,
            from: "Link(destination: LioMeLinks.privacyPolicy) {",
            until: "NavigationLink {"
        )
        #expect(privacyPolicyLink.contains(".buttonStyle(.plain)"))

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
