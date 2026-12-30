import SwiftUI
#if os(iOS) && canImport(PassKit)
import PassKit
#endif

// MARK: - PassKit Add-Pass Bridge (iOS)

#if os(iOS) && canImport(PassKit)
private struct LioPKAddPassesBridge: UIViewControllerRepresentable {
    let pass: PKPass
    let onFinish: @MainActor () -> Void

    @MainActor
    final class Coordinator: NSObject, PKAddPassesViewControllerDelegate {
        let onFinish: @MainActor () -> Void
        init(onFinish: @escaping @MainActor () -> Void) { self.onFinish = onFinish }
        nonisolated func addPassesViewControllerDidFinish(_ controller: PKAddPassesViewController) {
            MainActor.assumeIsolated {
                let done = self.onFinish
                controller.dismiss(animated: true, completion: done)
            }
        }
    }

    func makeCoordinator() -> Coordinator {
        Coordinator(onFinish: onFinish)
    }

    func makeUIViewController(context: Context) -> UIViewController {
        guard let vc = PKAddPassesViewController(pass: pass) else {
            return UIViewController()
        }
        vc.delegate = context.coordinator
        return vc
    }

    func updateUIViewController(_ uiViewController: UIViewController, context: Context) {}
}

private struct LioSignedPassPresentation: Identifiable {
    let id = UUID()
    let pass: PKPass
}
#endif

// MARK: - Pure Simplified Chinese BrightFace Offline Modal

private struct LioWalletBrightFaceModal: View {
    let card: LioWalletSurvivalCard
    let language: LioLanguage
    let onClose: () -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.lg) {
            HStack(spacing: LioTheme.Spacing.sm) {
                Text(LioWalletSurvivalCopy.showToLocalLabel(language))
                    .font(.footnote.weight(.semibold))
                    .foregroundStyle(LioTheme.inkSecondary)
                    .fixedSize(horizontal: false, vertical: true)
                Spacer(minLength: LioTheme.Spacing.xs)
                Button(action: onClose) {
                    Text(LioWalletSurvivalCopy.closeButton(language))
                        .font(.subheadline.weight(.semibold))
                        .foregroundStyle(LioTheme.ink)
                        .padding(.horizontal, LioTheme.Spacing.md)
                        .frame(minWidth: 44, minHeight: 44)
                        .background(LioTheme.surfaceSunken, in: Capsule())
                }
                .accessibilityIdentifier("lio.walletkit.brightface.close")
            }

            ScrollView {
                VStack(alignment: .leading, spacing: LioTheme.Spacing.md) {
                    Text(card.brightFaceZH)
                        .font(.system(.largeTitle, weight: .bold))
                        .foregroundStyle(Color.black)
                        .multilineTextAlignment(.leading)
                        .fixedSize(horizontal: false, vertical: true)
                        .padding(LioTheme.Spacing.lg)
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .background(
                            LioTheme.onPhoto,
                            in: RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous)
                        )
                        .overlay {
                            RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous)
                                .stroke(LioTheme.hairline, lineWidth: LioTheme.outlineWidth)
                        }
                        .accessibilityIdentifier("lio.walletkit.brightface.zh")

                    if let disclaimer = card.disclaimerText {
                        Text(disclaimer)
                            .font(.footnote.weight(.medium))
                            .foregroundStyle(LioTheme.ink)
                            .fixedSize(horizontal: false, vertical: true)
                            .padding(LioTheme.Spacing.md)
                            .frame(maxWidth: .infinity, alignment: .leading)
                            .background(
                                LioTheme.surfaceSunken,
                                in: RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous)
                            )
                            .accessibilityIdentifier("lio.walletkit.brightface.disclaimer")
                    }
                }
            }
        }
        .padding(LioTheme.Spacing.md)
        .background(LioTheme.paper)
    }
}

// MARK: - Public Entry Point: LioWalletSurvivalKitView

/// Public standalone entry view for the 4-Card Zero-PII Apple Wallet & Offline BrightFace Survival Kit.
/// Performs local zero-PII validation, bridges signed `.pkpass` data into `PKAddPassesViewController` on iOS,
/// and gracefully degrades unsigned/offline cards into Pure Simplified Chinese BrightFace show cards.
public struct LioWalletSurvivalKitView: View {
    public let cards: [LioWalletSurvivalCard]
    public let language: LioLanguage

    @State private var selectedKind: LioWalletSurvivalCardKind
    @State private var activeBrightFaceCard: LioWalletSurvivalCard?
    @State private var fallbackNoticeText: String?
    #if os(iOS) && canImport(PassKit)
    @State private var activePassPresentation: LioSignedPassPresentation?
    #endif

    public init(cards: [LioWalletSurvivalCard], language: LioLanguage = .english) {
        self.cards = cards
        self.language = language
        self._selectedKind = State(initialValue: cards.first?.kind ?? .arrivalTransit)
    }

    private var activeCard: LioWalletSurvivalCard? {
        cards.first(where: { $0.kind == selectedKind }) ?? cards.first
    }

    public var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.md) {
                headerSection
                lockScreenSafetyBanner
                if let fallbackNoticeText {
                    offlineFallbackBanner(fallbackNoticeText)
                }
                cardSelectorStrip
                if let card = activeCard {
                    cardDetailPanel(card)
                }
            }
            .padding(.horizontal, LioTheme.Spacing.md)
            .padding(.vertical, LioTheme.Spacing.md)
        }
        .lioPage()
        .sheet(item: $activeBrightFaceCard) { card in
            LioWalletBrightFaceModal(card: card, language: language) {
                activeBrightFaceCard = nil
            }
        }
        #if os(iOS) && canImport(PassKit)
        .sheet(item: $activePassPresentation) { item in
            LioPKAddPassesBridge(pass: item.pass) {
                activePassPresentation = nil
            }
        }
        #endif
    }

    private var headerSection: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            Text(LioWalletSurvivalCopy.screenTitle(language))
                .font(LioTheme.display(.title2).bold())
                .foregroundStyle(LioTheme.ink)
                .fixedSize(horizontal: false, vertical: true)
                .accessibilityAddTraits(.isHeader)
        }
    }

    private var lockScreenSafetyBanner: some View {
        HStack(alignment: .top, spacing: LioTheme.Spacing.xs) {
            Image(systemName: "lock.shield.fill")
                .foregroundStyle(LioTheme.jade)
                .accessibilityHidden(true)
            Text(LioWalletSurvivalCopy.lockScreenBanner(language))
                .font(.caption.weight(.medium))
                .foregroundStyle(LioTheme.ink)
                .fixedSize(horizontal: false, vertical: true)
        }
        .padding(LioTheme.Spacing.sm)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(
            LioTheme.surfaceSunken,
            in: RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous)
        )
        .accessibilityIdentifier("lio.walletkit.zeropii.banner")
    }

    private func offlineFallbackBanner(_ message: String) -> some View {
        HStack(alignment: .top, spacing: LioTheme.Spacing.xs) {
            Image(systemName: "wifi.slash")
                .foregroundStyle(LioTheme.porcelain)
                .accessibilityHidden(true)
            Text(message)
                .font(.caption.weight(.medium))
                .foregroundStyle(LioTheme.ink)
                .fixedSize(horizontal: false, vertical: true)
        }
        .padding(LioTheme.Spacing.sm)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(
            LioTheme.surface,
            in: RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous)
        )
        .overlay {
            RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous)
                .stroke(LioTheme.hairline, lineWidth: LioTheme.outlineWidth)
        }
        .accessibilityIdentifier("lio.walletkit.fallback.banner")
    }

    private var cardSelectorStrip: some View {
        ScrollView(.horizontal, showsIndicators: false) {
            HStack(spacing: LioTheme.Spacing.xs) {
                ForEach(cards) { card in
                    let isSelected = card.kind == activeCard?.kind
                    Button {
                        selectedKind = card.kind
                    } label: {
                        Text(card.title)
                            .font(.subheadline.weight(.semibold))
                            .lineLimit(1)
                            .minimumScaleFactor(0.75)
                            .foregroundStyle(isSelected ? LioTheme.onVermilion : LioTheme.ink)
                            .padding(.horizontal, LioTheme.Spacing.md)
                            .frame(minWidth: 44, minHeight: 44)
                            .background(
                                isSelected ? LioTheme.vermilion : LioTheme.surface,
                                in: Capsule()
                            )
                            .overlay {
                                if !isSelected {
                                    Capsule().stroke(LioTheme.hairline, lineWidth: LioTheme.outlineWidth)
                                }
                            }
                    }
                    .accessibilityIdentifier("lio.walletkit.tab.\(card.kind.rawValue)")
                }
            }
        }
    }

    private func cardDetailPanel(_ card: LioWalletSurvivalCard) -> some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.md) {
            HStack(alignment: .top, spacing: LioTheme.Spacing.sm) {
                VStack(alignment: .leading, spacing: LioTheme.Spacing.xxs) {
                    Text(card.title)
                        .font(.headline)
                        .foregroundStyle(LioTheme.ink)
                        .fixedSize(horizontal: false, vertical: true)
                    Text(card.subtitle)
                        .font(.subheadline)
                        .foregroundStyle(LioTheme.inkSecondary)
                        .fixedSize(horizontal: false, vertical: true)
                }
                Spacer(minLength: LioTheme.Spacing.xs)
                Text(card.badge)
                    .font(.caption.weight(.bold))
                    .foregroundStyle(accentTint(for: card.kind))
                    .padding(.horizontal, LioTheme.Spacing.xs)
                    .padding(.vertical, LioTheme.Spacing.xxs)
                    .background(LioTheme.surfaceSunken, in: Capsule())
                    .lineLimit(1)
                    .minimumScaleFactor(0.75)
            }

            VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
                ForEach(card.primaryFields + card.secondaryFields) { field in
                    VStack(alignment: .leading, spacing: LioTheme.Spacing.xxs) {
                        Text(field.label)
                            .font(.caption.weight(.semibold))
                            .foregroundStyle(LioTheme.inkSecondary)
                        Text(field.value)
                            .font(.body.weight(.semibold))
                            .foregroundStyle(LioTheme.ink)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                }
            }

            if !card.officialHotlines.isEmpty {
                VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                    ForEach(card.officialHotlines) { hotline in
                        HStack(spacing: LioTheme.Spacing.sm) {
                            Text(hotline.number)
                                .font(.body.monospacedDigit().weight(.bold))
                                .foregroundStyle(LioTheme.jade)
                            Text(hotline.label)
                                .font(.subheadline)
                                .foregroundStyle(LioTheme.ink)
                                .fixedSize(horizontal: false, vertical: true)
                            Spacer(minLength: 0)
                        }
                        .padding(.vertical, LioTheme.Spacing.xxs)
                    }
                }
            }

            if let disclaimer = card.disclaimerText {
                Text(disclaimer)
                    .font(.footnote.weight(.medium))
                    .foregroundStyle(LioTheme.ink)
                    .fixedSize(horizontal: false, vertical: true)
                    .padding(LioTheme.Spacing.sm)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .background(
                        LioTheme.surfaceSunken,
                        in: RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous)
                    )
                    .accessibilityIdentifier("lio.walletkit.card.disclaimer")
            }

            ViewThatFits(in: .horizontal) {
                HStack(spacing: LioTheme.Spacing.sm) {
                    brightFaceButton(card)
                    addToWalletButton(card)
                }
                VStack(spacing: LioTheme.Spacing.xs) {
                    brightFaceButton(card)
                    addToWalletButton(card)
                }
            }
        }
        .padding(LioTheme.Spacing.md)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
        .accessibilityIdentifier("lio.walletkit.panel.\(card.kind.rawValue)")
    }

    private func brightFaceButton(_ card: LioWalletSurvivalCard) -> some View {
        Button {
            activeBrightFaceCard = card
        } label: {
            Text(LioWalletSurvivalCopy.showBrightFaceButton(language))
                .font(.subheadline.weight(.semibold))
                .lineLimit(1)
                .minimumScaleFactor(0.75)
                .foregroundStyle(LioTheme.onVermilion)
                .padding(.horizontal, LioTheme.Spacing.md)
                .frame(maxWidth: .infinity, minHeight: 44)
                .background(LioTheme.vermilion, in: Capsule())
        }
        .accessibilityIdentifier("lio.walletkit.action.brightface")
    }

    private func addToWalletButton(_ card: LioWalletSurvivalCard) -> some View {
        Button {
            handleAddToWalletTap(card)
        } label: {
            Text(LioWalletSurvivalCopy.addToWalletButton(language))
                .font(.subheadline.weight(.semibold))
                .lineLimit(1)
                .minimumScaleFactor(0.75)
                .foregroundStyle(LioTheme.porcelain)
                .padding(.horizontal, LioTheme.Spacing.md)
                .frame(maxWidth: .infinity, minHeight: 44)
                .background(LioTheme.surface, in: Capsule())
                .overlay {
                    Capsule().stroke(LioTheme.porcelain, lineWidth: LioTheme.outlineWidth)
                }
        }
        .accessibilityIdentifier("lio.walletkit.action.wallet")
    }

    private func handleAddToWalletTap(_ card: LioWalletSurvivalCard) {
        // Local zero-PII verification before any presentation or PassKit handoff.
        guard (try? LioWalletSurvivalPIIGuard.validateZeroPII(card)) != nil else {
            return
        }
        #if os(iOS) && canImport(PassKit)
        if let signedData = card.signedPKPassData,
           !signedData.isEmpty,
           PKAddPassesViewController.canAddPasses(),
           let pkPass = try? PKPass(data: signedData) {
            fallbackNoticeText = nil
            activePassPresentation = LioSignedPassPresentation(pass: pkPass)
            return
        }
        #endif
        // Offline / unsigned graceful degradation: open Pure-Chinese BrightFace show card directly.
        fallbackNoticeText = LioWalletSurvivalCopy.offlineFallbackNotice(language)
        activeBrightFaceCard = card
    }

    private func accentTint(for kind: LioWalletSurvivalCardKind) -> Color {
        switch kind {
        case .arrivalTransit: LioTheme.porcelain
        case .hotelTaxi: LioTheme.gold
        case .dietaryAllergy: LioTheme.vermilion
        case .emergencySOS: LioTheme.jade
        }
    }
}
