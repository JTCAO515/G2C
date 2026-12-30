import SwiftUI
#if os(iOS) && canImport(PassKit)
import PassKit
#endif

// MARK: - PassKit Add-Pass Bridge (iOS)

#if os(iOS) && canImport(PassKit)
private struct LioPKAddPassesBridge: UIViewControllerRepresentable {
    let controller: PKAddPassesViewController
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
        controller.delegate = context.coordinator
        return controller
    }

    func updateUIViewController(_ uiViewController: UIViewController, context: Context) {}
}

private struct LioSignedPassPresentation: Identifiable {
    let id = UUID()
    let controller: PKAddPassesViewController
}
#endif

// MARK: - Pure Simplified Chinese BrightFace Offline Modal

private struct LioWalletBrightFaceModal: View {
    let card: LioWalletSurvivalCard
    let language: LioLanguage
    let onClose: () -> Void

    @Environment(\.dynamicTypeSize) private var dynamicTypeSize

    var body: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.lg) {
            headerBar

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

    @ViewBuilder
    private var headerBar: some View {
        if dynamicTypeSize.isAccessibilitySize {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
                Text(LioWalletSurvivalCopy.showToLocalLabel(language))
                    .font(.footnote.weight(.semibold))
                    .foregroundStyle(LioTheme.inkSecondary)
                    .fixedSize(horizontal: false, vertical: true)
                closeModalButton
            }
        } else {
            HStack(spacing: LioTheme.Spacing.sm) {
                Text(LioWalletSurvivalCopy.showToLocalLabel(language))
                    .font(.footnote.weight(.semibold))
                    .foregroundStyle(LioTheme.inkSecondary)
                    .fixedSize(horizontal: false, vertical: true)
                Spacer(minLength: LioTheme.Spacing.xs)
                closeModalButton
            }
        }
    }

    private var closeModalButton: some View {
        Button(action: onClose) {
            Text(LioWalletSurvivalCopy.closeButton(language))
                .font(.subheadline.weight(.semibold))
                .foregroundStyle(LioTheme.ink)
                .multilineTextAlignment(.center)
                .fixedSize(horizontal: false, vertical: true)
                .padding(.horizontal, LioTheme.Spacing.md)
                .padding(.vertical, LioTheme.Spacing.xs)
                .frame(minWidth: 44, minHeight: 44)
                .background(LioTheme.surfaceSunken, in: Capsule())
        }
        .accessibilityIdentifier("lio.walletkit.brightface.close")
    }
}

// MARK: - Public Entry Point: LioWalletSurvivalKitView

/// Public standalone entry view for the 4-Card Zero-PII Apple Wallet & Offline BrightFace Survival Kit.
/// Validates every incoming card locally via `LioWalletSurvivalPIIGuard.validateZeroPII`, bridges signed
/// `.pkpass` data into `PKAddPassesViewController` on iOS (never presenting a nil/blank sheet), and
/// gracefully degrades unsigned/offline cards into Pure Simplified Chinese BrightFace show cards.
public struct LioWalletSurvivalKitView: View {
    public let cards: [LioWalletSurvivalCard]
    public let language: LioLanguage

    @Environment(\.dynamicTypeSize) private var dynamicTypeSize
    @State private var selectedKind: LioWalletSurvivalCardKind
    @State private var activeBrightFaceCard: LioWalletSurvivalCard?
    @State private var fallbackNoticeText: String?
    #if os(iOS) && canImport(PassKit)
    @State private var activePassPresentation: LioSignedPassPresentation?
    #endif

    public init(cards: [LioWalletSurvivalCard], language: LioLanguage = .english) {
        let verifiedCards = Self.filterZeroPIICards(cards)
        self.cards = verifiedCards
        self.language = language
        self._selectedKind = State(initialValue: verifiedCards.first?.kind ?? .arrivalTransit)
    }

    /// P1-4: Direct-init zero-PII gate so unvalidated cards passed directly to the view can never render.
    public nonisolated static func filterZeroPIICards(_ input: [LioWalletSurvivalCard]) -> [LioWalletSurvivalCard] {
        input.filter { card in
            (try? LioWalletSurvivalPIIGuard.validateZeroPII(card)) != nil
        }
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
            LioPKAddPassesBridge(controller: item.controller) {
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
                            .multilineTextAlignment(.center)
                            .fixedSize(horizontal: false, vertical: true)
                            .foregroundStyle(isSelected ? LioTheme.onVermilion : LioTheme.ink)
                            .padding(.horizontal, LioTheme.Spacing.md)
                            .padding(.vertical, LioTheme.Spacing.xs)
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
            cardHeaderRow(card)

            VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
                ForEach(card.primaryFields + card.secondaryFields) { field in
                    VStack(alignment: .leading, spacing: LioTheme.Spacing.xxs) {
                        Text(field.label)
                            .font(.caption.weight(.semibold))
                            .foregroundStyle(LioTheme.inkSecondary)
                            .fixedSize(horizontal: false, vertical: true)
                        Text(field.value)
                            .font(.body.weight(.semibold))
                            .foregroundStyle(LioTheme.ink)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                }
            }

            if !card.officialHotlines.isEmpty {
                partitionedHotlineSections(for: card)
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

            if dynamicTypeSize.isAccessibilitySize {
                VStack(spacing: LioTheme.Spacing.xs) {
                    brightFaceButton(card)
                    addToWalletButton(card)
                }
            } else {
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
        }
        .padding(LioTheme.Spacing.md)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
        .accessibilityIdentifier("lio.walletkit.panel.\(card.kind.rawValue)")
    }

    @ViewBuilder
    private func cardHeaderRow(_ card: LioWalletSurvivalCard) -> some View {
        let badgeView = Text(card.badge)
            .font(.caption.weight(.bold))
            .foregroundStyle(accentTint(for: card.kind))
            .fixedSize(horizontal: false, vertical: true)
            .padding(.horizontal, LioTheme.Spacing.xs)
            .padding(.vertical, LioTheme.Spacing.xxs)
            .background(LioTheme.surfaceSunken, in: Capsule())

        if dynamicTypeSize.isAccessibilitySize {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                badgeView
                Text(card.title)
                    .font(.headline)
                    .foregroundStyle(LioTheme.ink)
                    .fixedSize(horizontal: false, vertical: true)
                Text(card.subtitle)
                    .font(.subheadline)
                    .foregroundStyle(LioTheme.inkSecondary)
                    .fixedSize(horizontal: false, vertical: true)
            }
        } else {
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
                badgeView
            }
        }
    }

    private func partitionedHotlineSections(for card: LioWalletSurvivalCard) -> some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.md) {
            let dispatchList = card.emergencyDispatchHotlines
            if !dispatchList.isEmpty {
                VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                    Text(LioWalletSurvivalCopy.emergencyDispatchSectionTitle(language))
                        .font(.caption.weight(.bold))
                        .foregroundStyle(LioTheme.vermilion)
                        .fixedSize(horizontal: false, vertical: true)
                    ForEach(dispatchList) { hotline in
                        hotlineRow(hotline, tint: LioTheme.vermilion)
                    }
                }
                .padding(LioTheme.Spacing.sm)
                .frame(maxWidth: .infinity, alignment: .leading)
                .background(
                    LioTheme.surfaceSunken,
                    in: RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous)
                )
                .accessibilityIdentifier("lio.walletkit.sos.dispatch")
            }

            let inquiryList = card.immigrationAndConsularHotlines
            if !inquiryList.isEmpty {
                VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                    Text(LioWalletSurvivalCopy.immigrationSectionTitle(language))
                        .font(.caption.weight(.bold))
                        .foregroundStyle(LioTheme.porcelain)
                        .fixedSize(horizontal: false, vertical: true)
                    ForEach(inquiryList) { hotline in
                        hotlineRow(hotline, tint: LioTheme.jade)
                    }
                }
                .padding(LioTheme.Spacing.sm)
                .frame(maxWidth: .infinity, alignment: .leading)
                .background(
                    LioTheme.paper,
                    in: RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous)
                )
                .overlay {
                    RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous)
                        .stroke(LioTheme.hairline, lineWidth: LioTheme.outlineWidth)
                }
                .accessibilityIdentifier("lio.walletkit.sos.immigration")
            }
        }
    }

    @ViewBuilder
    private func hotlineRow(_ hotline: LioWalletHotline, tint: Color) -> some View {
        if dynamicTypeSize.isAccessibilitySize {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.xxs) {
                Text(hotline.number)
                    .font(.body.monospacedDigit().weight(.bold))
                    .foregroundStyle(tint)
                Text(hotline.label)
                    .font(.subheadline)
                    .foregroundStyle(LioTheme.ink)
                    .fixedSize(horizontal: false, vertical: true)
            }
            .padding(.vertical, LioTheme.Spacing.xxs)
        } else {
            HStack(alignment: .firstTextBaseline, spacing: LioTheme.Spacing.sm) {
                Text(hotline.number)
                    .font(.body.monospacedDigit().weight(.bold))
                    .foregroundStyle(tint)
                Text(hotline.label)
                    .font(.subheadline)
                    .foregroundStyle(LioTheme.ink)
                    .fixedSize(horizontal: false, vertical: true)
                Spacer(minLength: 0)
            }
            .padding(.vertical, LioTheme.Spacing.xxs)
        }
    }

    private func brightFaceButton(_ card: LioWalletSurvivalCard) -> some View {
        Button {
            openBrightFaceSafely(card)
        } label: {
            Text(LioWalletSurvivalCopy.showBrightFaceButton(language))
                .font(.subheadline.weight(.semibold))
                .multilineTextAlignment(.center)
                .fixedSize(horizontal: false, vertical: true)
                .foregroundStyle(LioTheme.onVermilion)
                .padding(.horizontal, LioTheme.Spacing.md)
                .padding(.vertical, LioTheme.Spacing.xs)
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
                .multilineTextAlignment(.center)
                .fixedSize(horizontal: false, vertical: true)
                .foregroundStyle(LioTheme.porcelain)
                .padding(.horizontal, LioTheme.Spacing.md)
                .padding(.vertical, LioTheme.Spacing.xs)
                .frame(maxWidth: .infinity, minHeight: 44)
                .background(LioTheme.surface, in: Capsule())
                .overlay {
                    Capsule().stroke(LioTheme.porcelain, lineWidth: LioTheme.outlineWidth)
                }
        }
        .accessibilityIdentifier("lio.walletkit.action.wallet")
    }

    private func openBrightFaceSafely(_ card: LioWalletSurvivalCard) {
        guard (try? LioWalletSurvivalPIIGuard.validateZeroPII(card)) != nil else {
            return
        }
        activeBrightFaceCard = card
    }

    private func handleAddToWalletTap(_ card: LioWalletSurvivalCard) {
        guard (try? LioWalletSurvivalPIIGuard.validateZeroPII(card)) != nil else {
            return
        }
        #if os(iOS) && canImport(PassKit)
        if let signedData = card.signedPKPassData,
           !signedData.isEmpty,
           PKAddPassesViewController.canAddPasses(),
           let pkPass = try? PKPass(data: signedData),
           let controller = PKAddPassesViewController(pass: pkPass) {
            fallbackNoticeText = nil
            activePassPresentation = LioSignedPassPresentation(controller: controller)
            return
        }
        #endif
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
