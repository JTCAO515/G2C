import Foundation
import SwiftUI

/// Descriptor for a URL opened inside the app via `SFSafariViewController`, carrying transparent
/// partner or official-channel disclosure so users always know where booking and payment happen.
struct LioSafariDestination: Identifiable, Equatable, Sendable {
    enum ChannelKind: Equatable, Sendable {
        case official
        case partner(affiliateActive: Bool?)
    }

    let id: String
    let url: URL
    let channelName: String
    let kind: ChannelKind
    let disclosureNote: String?

    init(
        url: URL,
        channelName: String,
        kind: ChannelKind,
        disclosureNote: String? = nil
    ) {
        self.id = "\(url.absoluteString)|\(channelName)"
        self.url = url
        self.channelName = channelName
        self.kind = kind
        self.disclosureNote = disclosureNote
    }

    func badgeText(_ language: LioLanguage) -> String {
        switch kind {
        case .official:
            language.text("Official", "官方渠道")
        case .partner:
            language.text("Partner", "合作")
        }
    }

    var isOfficial: Bool {
        if case .official = kind { return true }
        return false
    }

    static func make(from link: LioAffiliateLinkResult, language: LioLanguage) -> LioSafariDestination? {
        guard LioInAppSafariValidation.isAllowedURL(link.url) else { return nil }
        let affiliateState: Bool? = switch link.disclosureKind {
        case .official: nil
        case .affiliateActive: true
        case .affiliateInactive: false
        case .serverRelayUnknown: nil
        }
        return LioSafariDestination(
            url: link.url,
            channelName: link.partner.displayName(language),
            kind: link.isOfficial ? .official : .partner(affiliateActive: affiliateState),
            disclosureNote: link.disclosure(language)
        )
    }

    static func official(url: URL, name: String, language: LioLanguage) -> LioSafariDestination? {
        guard LioInAppSafariValidation.isAllowedURL(url) else { return nil }
        return LioSafariDestination(
            url: url,
            channelName: name,
            kind: .official,
            disclosureNote: language.text(
                "Official channel · Booking and payment happen on \(name), not in Go2China.",
                "官方渠道 · 预约和付款在\(name)完成，不在 Go2China 内进行。"
            )
        )
    }

    static func partner(
        url: URL,
        name: String,
        affiliateActive: Bool?,
        language: LioLanguage
    ) -> LioSafariDestination? {
        guard LioInAppSafariValidation.isAllowedURL(url) else { return nil }
        let note: String = switch affiliateActive {
        case true:
            LioHotelResults.disclosure(language)
        case false:
            language.text(
                "Partner · Opens \(name) in-app. Booking and payment happen on \(name); no commission link is active.",
                "合作渠道 · 应用内打开 \(name)。预订和付款在 \(name) 完成，当前未启用分佣链接。"
            )
        case nil:
            language.text(
                "Booking and payment happen on \(name). If a partner commission applies, it will be disclosed.",
                "预订与付款在 \(name) 完成；如启用合作推广将另行明示。"
            )
        }
        return LioSafariDestination(
            url: url,
            channelName: name,
            kind: .partner(affiliateActive: affiliateActive),
            disclosureNote: note
        )
    }
}

/// Pure URL safety checks before handing any link to `SFSafariViewController`.
enum LioInAppSafariValidation {
    static func isAllowedURL(_ url: URL) -> Bool {
        guard let scheme = url.scheme?.lowercased(), scheme == "https" else {
            return false
        }
        guard let host = url.host, !host.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty else {
            return false
        }
        guard url.user == nil, url.password == nil else {
            return false
        }
        return !url.absoluteString.unicodeScalars.contains { scalar in
            scalar.value < 0x20 || scalar.value == 0x7F
        }
    }
}

#if os(iOS)
import SafariServices
import UIKit

/// SwiftUI wrapper around `SFSafariViewController` for in-app browsing without kicking travellers out of G2C.
struct LioInAppSafariSheet: UIViewControllerRepresentable {
    let url: URL
    var entersReaderIfAvailable: Bool = false
    var onDismiss: (() -> Void)? = nil
    @Environment(\.dismiss) private var dismiss

    func makeCoordinator() -> Coordinator {
        let fallback = dismiss
        return Coordinator(onFinish: onDismiss ?? { fallback() })
    }

    func makeUIViewController(context: Context) -> SFSafariViewController {
        let config = SFSafariViewController.Configuration()
        config.entersReaderIfAvailable = entersReaderIfAvailable
        config.barCollapsingEnabled = true
        let controller = SFSafariViewController(url: url, configuration: config)
        controller.preferredControlTintColor = UIColor(LioTheme.vermilion)
        controller.dismissButtonStyle = .close
        controller.delegate = context.coordinator
        return controller
    }

    func updateUIViewController(_ uiViewController: SFSafariViewController, context: Context) {
        let fallback = dismiss
        context.coordinator.onFinish = onDismiss ?? { fallback() }
    }

    @MainActor
    final class Coordinator: NSObject, SFSafariViewControllerDelegate {
        var onFinish: () -> Void

        init(onFinish: @escaping () -> Void) {
            self.onFinish = onFinish
        }

        nonisolated func safariViewControllerDidFinish(_ controller: SFSafariViewController) {
            MainActor.assumeIsolated {
                self.onFinish()
            }
        }
    }
}

/// Modal container showing a compact, transparent Official / Partner disclosure strip directly above
/// `SFSafariViewController`.
struct LioInAppSafariPresentation: View {
    let destination: LioSafariDestination
    let language: LioLanguage
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        VStack(spacing: 0) {
            disclosureStrip
            if LioInAppSafariValidation.isAllowedURL(destination.url) {
                LioInAppSafariSheet(url: destination.url) {
                    dismiss()
                }
                .ignoresSafeArea(edges: .bottom)
            } else {
                VStack(spacing: LioTheme.Spacing.md) {
                    Text(language.text("This link cannot be opened in-app.", "此链接无法在应用内打开。"))
                        .font(.body)
                        .foregroundStyle(LioTheme.ink)
                    Button(language.text("Close", "关闭")) { dismiss() }
                        .buttonStyle(LioSecondaryButtonStyle(fullWidth: false))
                }
                .padding(LioTheme.Spacing.lg)
                .frame(maxWidth: .infinity, maxHeight: .infinity)
                .lioPageCanvas()
            }
        }
        .accessibilityIdentifier("lio.safari.presentation")
    }

    private var disclosureStrip: some View {
        HStack(alignment: .center, spacing: LioTheme.Spacing.xs) {
            Text(destination.badgeText(language))
                .font(.caption.weight(.semibold))
                .foregroundStyle(destination.isOfficial ? LioTheme.jade : LioTheme.ink)
                .padding(.horizontal, 8)
                .padding(.vertical, 3)
                .background(LioTheme.surfaceSunken, in: Capsule())
            VStack(alignment: .leading, spacing: 1) {
                Text(destination.channelName)
                    .font(.caption.weight(.semibold))
                    .foregroundStyle(LioTheme.ink)
                    .lineLimit(1)
                if let note = destination.disclosureNote {
                    Text(note)
                        .font(.caption2)
                        .foregroundStyle(LioTheme.inkSecondary)
                        .lineLimit(2)
                        .fixedSize(horizontal: false, vertical: true)
                }
            }
            Spacer(minLength: 4)
            Button {
                dismiss()
            } label: {
                Image(systemName: "xmark")
                    .font(.subheadline.weight(.semibold))
                    .foregroundStyle(LioTheme.ink)
                    .frame(minWidth: 44, minHeight: 44)
                    .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .accessibilityLabel(language.text("Close", "关闭"))
            .accessibilityIdentifier("lio.safari.close")
        }
        .padding(.leading, LioTheme.Spacing.sm)
        .padding(.trailing, 4)
        .padding(.vertical, 4)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(LioTheme.surface)
        .overlay(alignment: .bottom) {
            Rectangle().fill(LioTheme.hairline).frame(height: LioTheme.outlineWidth)
        }
        .accessibilityIdentifier("lio.safari.disclosure")
    }
}

/// Compact pill labeling an external link as Official or Partner before the user taps it.
struct LioChannelDisclosureBadge: View {
    let isOfficial: Bool
    let language: LioLanguage
    var affiliateActive: Bool? = false

    private var label: String {
        if isOfficial {
            return language.text("Official", "官方渠道")
        }
        return affiliateActive == true
            ? language.text("Partner · Affiliate", "合作 · 推广")
            : language.text("Partner", "合作")
    }

    var body: some View {
        Text(label)
            .font(.caption2.weight(.semibold))
            .foregroundStyle(isOfficial ? LioTheme.jade : LioTheme.inkSecondary)
            .padding(.horizontal, 8)
            .padding(.vertical, 3)
            .background(LioTheme.surfaceSunken, in: Capsule())
            .lineLimit(1)
    }
}

extension View {
    func lioInAppSafari(
        item: Binding<LioSafariDestination?>,
        language: LioLanguage
    ) -> some View {
        sheet(item: item) { destination in
            LioInAppSafariPresentation(destination: destination, language: language)
        }
    }
}
#endif
