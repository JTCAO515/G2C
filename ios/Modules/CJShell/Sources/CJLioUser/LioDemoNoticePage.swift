#if os(iOS)
import SwiftUI
import UIKit
import CJRunClient

/// The in-App terms notice: opened from the terms link on the sign-in pages and from the signed-in menu. It stands
/// in front of nothing (JT 12-15).
public struct LioDemoNoticePage<Actions: View>: View {
    private let language: LioLanguage
    private let actions: Actions
    @Environment(\.colorScheme) private var colorScheme
    public init(language: LioLanguage, @ViewBuilder actions: () -> Actions) {
        self.language = language
        self.actions = actions()
    }

    public var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 18) {
                LioPortrait(size: 58)
                if LioAppStoreReleaseFeature.isAppStoreRelease() {
                    RunReadableText(text: language.text("Terms of Service", "服务条款"),
                                    style: .displayHeadline, color: LioTheme.ink)
                        .fixedSize(horizontal: false, vertical: true)
                        .accessibilityAddTraits(.isHeader)
                    RunReadableText(text: language.text(
                        "Review our current Terms of Service and Privacy Policy online. For support, email admin@go2china.space.",
                        "请在线查阅最新版《服务条款》与《隐私政策》。如需支持，请发邮件至 admin@go2china.space。"), color: LioTheme.ink)
                        .accessibilityIdentifier("demo.invite.consent")
                    Link(language.text("Open Terms of Service", "打开服务条款"),
                         destination: LioAppStoreReleaseFeature.termsURL)
                        .font(.body.weight(.semibold))
                        .foregroundStyle(LioTheme.vermilion)
                        .accessibilityIdentifier("lio.terms.open")
                    Link(language.text("Open Privacy Policy", "打开隐私政策"),
                         destination: LioAppStoreReleaseFeature.privacyURL)
                        .font(.body.weight(.semibold))
                        .foregroundStyle(LioTheme.vermilion)
                        .accessibilityIdentifier("lio.privacy.open")
                } else {
                    RunReadableText(text: language.text("Use fictional trip details", "请使用虚构旅行信息"),
                                    style: .displayHeadline, color: LioTheme.ink)
                        .fixedSize(horizontal: false, vertical: true)
                        .accessibilityAddTraits(.isHeader)
                    // Interim internal-demo wording until #225 is decided.
                    RunReadableText(text: language.text(
                        "This is an internal demo. Please use fictional trip details and leave out personal information.",
                        "这是内部演示。请使用虚构的旅行信息，别填写个人信息。"), color: LioTheme.ink)
                        .accessibilityIdentifier("demo.invite.consent")
                }
                actions
                if LioAppStoreReleaseFeature.showsBetaChrome() {
                    Divider().accessibilityHidden(true)
                    LioBuildUpdatesSection(language: language)
                }
                Divider().accessibilityHidden(true)
                LioProblemNotesSection(language: language, notes: .shared)
            }
            .frame(maxWidth: 480, alignment: .leading)
            .padding(24)
            .frame(maxWidth: .infinity, alignment: .center)
        }
        .lioPageCanvas()
        .accessibilityIdentifier("lio.information.scroll")
        .navigationTitle(language.text("Terms of Service", "服务条款"))
        .navigationBarTitleDisplayMode(.inline)
        .lioNavigationBarBackground()
        .toolbarColorScheme(colorScheme, for: .navigationBar)
        .toolbar {
            ToolbarItem(placement: .principal) {
                RunReadableText(text: language.text("Terms of Service", "服务条款"), style: .headline, color: LioTheme.ink)
                    .fixedSize()
                    .accessibilityAddTraits(.isHeader)
            }
        }
    }
}

/// On-device problem notes, shown for screenshots or copying; nothing is uploaded.
struct LioProblemNotesSection: View {
    let language: LioLanguage
    let notes: LioDiagnosticLog
    @State private var copied = false

    var body: some View {
        let text = notes.text(language)
        VStack(alignment: .leading, spacing: LioTheme.Spacing.md) {
            RunReadableText(text: language.text("Problem notes", "问题记录"), style: .displayTitle2, color: LioTheme.ink)
                .fixedSize(horizontal: false, vertical: true)
                .accessibilityAddTraits(.isHeader)
                .accessibilityIdentifier("lio.problems.heading")
            RunReadableText(text: language.text(
                "Kept only on this device, up to \(LioDiagnosticLog.limit) notes. No message text or sign-in details.",
                "只保存在本机，最多 \(LioDiagnosticLog.limit) 条，不含消息内容或登录信息。"), color: LioTheme.ink)
                .accessibilityIdentifier("lio.problems.privacy")
            RunSelectableText(text: text, color: LioTheme.ink)
                .accessibilityIdentifier("lio.problems.list")
            if !notes.entries.isEmpty {
                Button {
                    UIPasteboard.general.string = text
                    copied = true
                } label: {
                    Text(copied ? language.text("Copied", "已复制") : language.text("Copy notes", "复制记录"))
                        .foregroundStyle(LioTheme.ink)
                        .padding(.horizontal, LioTheme.Spacing.md)
                        .frame(minHeight: 44)
                        .overlay(RoundedRectangle(cornerRadius: LioTheme.Radius.small).stroke(LioTheme.inkSecondary, lineWidth: 1))
                }
                .buttonStyle(.plain)
                .accessibilityIdentifier("lio.problems.copy")
            }
        }
    }
}

private struct LioBuildUpdatesSection: View {
    let language: LioLanguage
    private let installedBuild = Bundle.main.object(forInfoDictionaryKey: "CFBundleVersion") as? String

    var body: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.md) {
            RunReadableText(text: language.text("Build updates", "本版更新"), style: .displayTitle2, color: LioTheme.ink)
                .fixedSize(horizontal: false, vertical: true)
                .accessibilityAddTraits(.isHeader)
                .accessibilityIdentifier("lio.updates.heading")
            if let installedBuild {
                RunReadableText(text: language.text("Current build: \(installedBuild)", "当前构建：\(installedBuild)"),
                                style: .headline, color: LioTheme.ink)
                    .accessibilityIdentifier("lio.updates.current-build")
                switch LioBuildUpdates.bundled {
                case .success(let book):
                    if let number = Int(installedBuild), let current = book.releases.first(where: { $0.build == number }) {
                        release(current)
                        if let previous = book.releases.first(where: { $0.build == current.previousBuild }) {
                            Divider().accessibilityHidden(true)
                            RunReadableText(text: language.text("Previous build: \(previous.build)", "上一构建：\(previous.build)"),
                                            style: .headline, color: LioTheme.ink)
                                .accessibilityAddTraits(.isHeader)
                                .accessibilityIdentifier("lio.updates.previous")
                            release(previous)
                        }
                    } else { unavailable }
                case .failure: unavailable
                }
            } else {
                unavailable
            }
        }
    }

    private var unavailable: some View {
        RunReadableText(text: language.text("Update information isn’t available for this build.", "本构建暂无更新说明。"),
                        color: LioTheme.inkSecondary)
            .accessibilityIdentifier("lio.updates.unavailable")
    }

    private struct ReleaseRow: Identifiable {
        let id: String
        let text: String
        let isHeading: Bool
    }

    private func release(_ release: LioBuildUpdates.Release) -> some View {
        let rows = release.sections.flatMap { section in
            let prefix = "lio.updates.\(release.build).\(section.id.rawValue)"
            return [ReleaseRow(id: prefix, text: section.title.value(language), isHeading: true)]
                + section.items.values(language).enumerated().map { index, text in
                    ReleaseRow(id: "\(prefix).\(index)", text: "• " + text, isHeading: false)
                }
        }
        return VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            ForEach(rows) { row in
                Group {
                    if row.isHeading {
                        RunReadableText(text: row.text, style: .headline, color: LioTheme.ink)
                            .accessibilityAddTraits(.isHeader)
                    } else {
                        RunSelectableText(text: row.text, color: LioTheme.ink)
                    }
                }
                .accessibilityIdentifier(row.id)
                .padding(.top, row.isHeading ? LioTheme.Spacing.md : 0)
            }
        }
    }
}
#endif
