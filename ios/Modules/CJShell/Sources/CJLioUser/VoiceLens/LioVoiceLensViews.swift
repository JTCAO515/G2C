import SwiftUI

private extension View {
    @ViewBuilder
    func voiceLensBackgroundOcclusion() -> some View {
        #if os(iOS)
        self.lioV4BackgroundOcclusion()
        #else
        self
        #endif
    }
}

// MARK: - 1. Street 3-Track Dual-Screen Interpreter 2.0 View

/// Dual-screen street bidirectional interpreter 2.0:
///   - Top panel rotates 180° when facing staff/drivers, displaying high-contrast Simplified Chinese
///     (34pt bold, warm xuan-paper background, >=14:1 contrast) + one-tap ShowCard + pure Canvas waveform.
///   - Center 48pt compact control strip with >=44x44pt hit targets (Track pill, VAD/Tap-to-Lock, Flip, Mute).
///   - Bottom panel with 4 scene pills, dual-layer interim/final captions, local Allergy Card button
///     (restaurant scene), and restrained AI disclosure badge.
///   - Applies `.lioV4BackgroundOcclusion()` to pause root wallpapers/videos (WS-5 zero-regression guard).
public struct LioFaceToFace2View: View {
    @Bindable public var controller: LioVoiceRealtimeController
    public let language: LioLanguage
    public var hasLocalAllergies: Bool
    public var onShowFullscreenCard: (() -> Void)?
    public var onOpenLocalAllergyCard: (() -> Void)?
    public var waveformAmplitudes: [Double]

    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    public init(
        controller: LioVoiceRealtimeController,
        language: LioLanguage,
        hasLocalAllergies: Bool = false,
        waveformAmplitudes: [Double] = [0.2, 0.5, 0.8, 0.4, 0.7, 0.3],
        onShowFullscreenCard: (() -> Void)? = nil,
        onOpenLocalAllergyCard: (() -> Void)? = nil
    ) {
        self.controller = controller
        self.language = language
        self.hasLocalAllergies = hasLocalAllergies
        self.waveformAmplitudes = waveformAmplitudes
        self.onShowFullscreenCard = onShowFullscreenCard
        self.onOpenLocalAllergyCard = onOpenLocalAllergyCard
    }

    public var body: some View {
        VStack(spacing: 0) {
            oppositeSpeakerPanel
                .rotationEffect(controller.isFacingOpposite ? .degrees(180) : .zero)
                .animation(reduceMotion ? nil : .easeInOut(duration: 0.2), value: controller.isFacingOpposite)

            centerControlStrip

            travelerPanel
        }
        .background(LioTheme.paper)
        .voiceLensBackgroundOcclusion()
    }

    private var oppositeSpeakerPanel: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
            HStack {
                Text(controller.vadMode == .semanticVAD ? "免手收音中" : "按住说中文")
                    .font(.caption.weight(.semibold))
                    .foregroundStyle(LioTheme.inkSecondary)
                    .lineLimit(1)
                    .minimumScaleFactor(0.75)

                Spacer()
            }

            let latestZH = controller.turns.last.map { $0.speakerIsMe ? $0.translatedText : $0.sourceText } ?? "请开始说话"
            Text(latestZH)
                .font(.system(size: 34, weight: .bold))
                .foregroundStyle(LioTheme.ink)
                .minimumScaleFactor(0.65)
                .frame(maxWidth: .infinity, alignment: .leading)

            // Pure SwiftUI Canvas waveform (zero AVPlayer decoding, Reduce Motion static fallback)
            Canvas { ctx, size in
                let bars = max(1, waveformAmplitudes.count)
                let barW = max(3, (size.width / CGFloat(bars)) * 0.45)
                let step = size.width / CGFloat(bars)
                for (i, amp) in waveformAmplitudes.enumerated() {
                    let clamped = reduceMotion ? 0.35 : min(max(amp, 0.12), 1.0)
                    let h = size.height * CGFloat(clamped)
                    let rect = CGRect(
                        x: CGFloat(i) * step + (step - barW) * 0.5,
                        y: (size.height - h) * 0.5,
                        width: barW,
                        height: h
                    )
                    ctx.fill(Path(roundedRect: rect, cornerRadius: barW * 0.5), with: .color(LioTheme.vermilion.opacity(0.75)))
                }
            }
            .frame(height: 20)
            .accessibilityHidden(true)
        }
        .padding(LioTheme.Spacing.md)
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
        .background(LioTheme.paper)
    }

    private var centerControlStrip: some View {
        HStack(spacing: LioTheme.Spacing.xs) {
            HStack(spacing: 6) {
                Circle()
                    .fill(trackDotColor)
                    .frame(width: 8, height: 8)
                Text(LioVoiceLensCopy.trackBadge(controller.activeTrack, language))
                    .font(.caption.weight(.semibold))
                    .foregroundStyle(LioTheme.ink)
                    .lineLimit(1)
                    .minimumScaleFactor(0.75)
            }
            .padding(.horizontal, 10)
            .padding(.vertical, 6)
            .background(LioTheme.surfaceSunken, in: Capsule())

            Spacer()

            Button {
                controller.vadMode = (controller.vadMode == .semanticVAD) ? .tapToLock : .semanticVAD
            } label: {
                Text(LioVoiceLensCopy.vadModeLabel(controller.vadMode, language))
                    .font(.caption.weight(.semibold))
                    .lineLimit(1)
                    .minimumScaleFactor(0.75)
                    .padding(.horizontal, 10)
                    .frame(minWidth: 44, minHeight: 44)
            }
            .foregroundStyle(LioTheme.ink)
            .accessibilityIdentifier("lio.voicelens.f2f.vad")

            Button {
                controller.isFacingOpposite.toggle()
            } label: {
                Image(systemName: "arrow.up.arrow.down.circle")
                    .frame(minWidth: 44, minHeight: 44)
            }
            .foregroundStyle(LioTheme.ink)
            .accessibilityIdentifier("lio.voicelens.f2f.flip")

            Button {
                controller.isMuted.toggle()
            } label: {
                Image(systemName: controller.isMuted ? "speaker.slash.fill" : "speaker.wave.2.fill")
                    .frame(minWidth: 44, minHeight: 44)
            }
            .foregroundStyle(LioTheme.ink)
            .accessibilityIdentifier("lio.voicelens.f2f.mute")

            if onShowFullscreenCard != nil {
                Button {
                    onShowFullscreenCard?()
                } label: {
                    Image(systemName: "rectangle.expand.vertical")
                        .frame(minWidth: 44, minHeight: 44)
                }
                .foregroundStyle(LioTheme.ink)
                .accessibilityLabel(LioVoiceLensCopy.showCardButton(language))
                .accessibilityIdentifier("lio.voicelens.f2f.showcard")
            }
        }
        .padding(.horizontal, LioTheme.Spacing.sm)
        .frame(minHeight: 48)
        .background(LioTheme.surface)
        .overlay(alignment: .top) { Rectangle().fill(LioTheme.hairline).frame(height: 1) }
        .overlay(alignment: .bottom) { Rectangle().fill(LioTheme.hairline).frame(height: 1) }
    }

    private var travelerPanel: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
            ScrollView(.horizontal, showsIndicators: false) {
                HStack(spacing: LioTheme.Spacing.xs) {
                    ForEach(LioVoiceScene.allCases) { item in
                        Button {
                            controller.scene = item
                        } label: {
                            Text(LioVoiceLensCopy.sceneTitle(item, language))
                                .font(.caption.weight(.semibold))
                                .lineLimit(1)
                                .minimumScaleFactor(0.75)
                                .padding(.horizontal, 12)
                                .frame(minHeight: 44)
                                .background(
                                    controller.scene == item ? LioTheme.vermilion : LioTheme.surfaceSunken,
                                    in: Capsule()
                                )
                                .foregroundStyle(controller.scene == item ? LioTheme.onVermilion : LioTheme.ink)
                        }
                    }
                }
            }

            if controller.acoustic.suggestsTapToLock && controller.vadMode == .semanticVAD {
                Text(LioVoiceLensCopy.highNoiseSuggestion(language))
                    .font(.caption)
                    .foregroundStyle(LioTheme.vermilion)
            }

            if controller.acoustic.inSilenceStandby {
                Text(LioVoiceLensCopy.silenceStandbyLabel(language))
                    .font(.caption)
                    .foregroundStyle(LioTheme.inkSecondary)
            }

            if !controller.interimCaption.isEmpty {
                Text(controller.interimCaption)
                    .font(.body)
                    .foregroundStyle(LioTheme.inkSecondary)
            }

            if let latest = controller.turns.last {
                Text(latest.speakerIsMe ? latest.sourceText : latest.translatedText)
                    .font(.title3.weight(.semibold))
                    .foregroundStyle(LioTheme.ink)
            }

            Spacer(minLength: 0)

            HStack {
                if controller.scene == .restaurant && hasLocalAllergies {
                    Button {
                        onOpenLocalAllergyCard?()
                    } label: {
                        Label(LioVoiceLensCopy.allergyCardShortcut(language), systemImage: "exclamationmark.shield.fill")
                            .font(.caption.weight(.semibold))
                            .lineLimit(1)
                            .minimumScaleFactor(0.75)
                            .padding(.horizontal, 12)
                            .frame(minHeight: 44)
                            .background(LioTheme.vermilion.opacity(0.12), in: Capsule())
                            .foregroundStyle(LioTheme.vermilion)
                    }
                }

                Spacer()

                Text(LioVoiceLensCopy.aiDisclosureBadge(language))
                    .font(.caption2.weight(.medium))
                    .foregroundStyle(LioTheme.inkSecondary)
                    .lineLimit(1)
                    .minimumScaleFactor(0.75)
                    .padding(.horizontal, 8)
                    .padding(.vertical, 4)
                    .background(LioTheme.surfaceSunken, in: Capsule())
            }
        }
        .padding(LioTheme.Spacing.md)
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
        .background(LioTheme.paper)
    }

    private var trackDotColor: Color {
        switch controller.activeTrack {
        case .track1QwenOmni: LioTheme.jade
        case .track2GeminiLive: LioTheme.porcelain
        case .track3OnDevice: LioTheme.gold
        }
    }
}

// MARK: - 2. 30fps Visual Live Lens Viewfinder & Safety Cards View

public struct LioVisualLiveLensView: View {
    public let language: LioLanguage
    public let thermalSchedule: LioLiveLensThermalSchedule
    public let privacyBlockReason: LioLiveLensPrivacyBlockReason?
    public let qrKind: LioLiveLensQRKind?
    public let hiddenCharges: [LioHiddenChargeItem]
    public let otcCard: LioVoiceLensOTCCard?
    public let allergenAlerts: [LioLiveLensAllergenAlert]
    public var onShutterTap: (() -> Void)?

    public init(
        language: LioLanguage,
        thermalSchedule: LioLiveLensThermalSchedule = .schedule(for: .nominal),
        privacyBlockReason: LioLiveLensPrivacyBlockReason? = nil,
        qrKind: LioLiveLensQRKind? = nil,
        hiddenCharges: [LioHiddenChargeItem] = [],
        otcCard: LioVoiceLensOTCCard? = nil,
        allergenAlerts: [LioLiveLensAllergenAlert] = [],
        onShutterTap: (() -> Void)? = nil
    ) {
        self.language = language
        self.thermalSchedule = thermalSchedule
        self.privacyBlockReason = privacyBlockReason
        self.qrKind = qrKind
        self.hiddenCharges = hiddenCharges
        self.otcCard = otcCard
        self.allergenAlerts = allergenAlerts
        self.onShutterTap = onShutterTap
    }

    public var body: some View {
        ZStack(alignment: .bottom) {
            // Hardware viewfinder container (black scrim fallback on macOS / Simulator)
            Color.black.ignoresSafeArea()

            VStack(spacing: LioTheme.Spacing.sm) {
                // Top Live Lens header + FPS badge
                HStack {
                    Text(LioVoiceLensCopy.liveLensTitle(language))
                        .font(.headline)
                        .foregroundStyle(LioTheme.onPhoto)
                        .lineLimit(1)
                        .minimumScaleFactor(0.75)

                    Spacer()

                    Text("\(thermalSchedule.trackingFPS) fps")
                        .font(.caption.monospacedDigit().weight(.semibold))
                        .foregroundStyle(LioTheme.onPhoto)
                        .lineLimit(1)
                        .minimumScaleFactor(0.75)
                        .padding(.horizontal, 10)
                        .padding(.vertical, 4)
                        .background(.black.opacity(0.55), in: Capsule())
                }
                .padding(.horizontal, LioTheme.Spacing.md)
                .padding(.top, LioTheme.Spacing.md)

                if let privacyBlockReason {
                    Text(LioVoiceLensCopy.privacyBlockBanner(privacyBlockReason, language))
                        .font(.footnote.weight(.semibold))
                        .foregroundStyle(LioTheme.onVermilion)
                        .padding(LioTheme.Spacing.sm)
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .background(LioTheme.vermilion, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small))
                        .padding(.horizontal, LioTheme.Spacing.md)
                }

                if let qrKind {
                    Text(LioVoiceLensCopy.qrCapsuleTitle(qrKind, language))
                        .font(.footnote.weight(.semibold))
                        .foregroundStyle(LioTheme.ink)
                        .padding(.horizontal, LioTheme.Spacing.md)
                        .padding(.vertical, LioTheme.Spacing.xs)
                        .background(LioTheme.paper, in: Capsule())
                }

                Spacer()

                // Bottom closed safety cards (Allergen red-tag / Hidden Charges / ADR-0018 §2.4 OTC)
                ScrollView {
                    VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
                        if !allergenAlerts.isEmpty {
                            VStack(alignment: .leading, spacing: 6) {
                                ForEach(allergenAlerts) { alert in
                                    Text("⚠️ \(alert.dishNameZH)")
                                        .font(.subheadline.weight(.bold))
                                        .foregroundStyle(LioTheme.vermilion)
                                }
                                Text(LioVoiceLensCopy.allergenAntiGuarantee(language))
                                    .font(.caption)
                                    .foregroundStyle(LioTheme.inkSecondary)
                            }
                            .padding(LioTheme.Spacing.sm)
                            .frame(maxWidth: .infinity, alignment: .leading)
                            .background(LioTheme.surface, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small))
                        }

                        ForEach(hiddenCharges) { charge in
                            VStack(alignment: .leading, spacing: 4) {
                                HStack {
                                    Text(charge.kind.title(language))
                                        .font(.subheadline.weight(.bold))
                                        .foregroundStyle(charge.kind.isHighCaution ? LioTheme.vermilion : LioTheme.ink)
                                    Spacer()
                                    if let price = charge.printedPriceText {
                                        Text(price)
                                            .font(.subheadline.weight(.semibold))
                                            .foregroundStyle(LioTheme.ink)
                                    }
                                }
                                Text(charge.kind.neutralNote(language))
                                    .font(.caption)
                                    .foregroundStyle(LioTheme.inkSecondary)
                            }
                            .padding(LioTheme.Spacing.sm)
                            .frame(maxWidth: .infinity, alignment: .leading)
                            .background(LioTheme.surface, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small))
                        }

                        if let otcCard {
                            VStack(alignment: .leading, spacing: 6) {
                                if otcCard.blockedForMedicalRedline {
                                    Text(LioVoiceLensCopy.otcMedicalRedlineBlockedBanner(language))
                                        .font(.footnote.weight(.bold))
                                        .foregroundStyle(LioTheme.onVermilion)
                                        .padding(LioTheme.Spacing.xs)
                                        .frame(maxWidth: .infinity, alignment: .leading)
                                        .background(LioTheme.vermilion, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small))
                                } else if otcCard.blockedForPrivacyPII {
                                    Text(LioVoiceLensCopy.otcPrivacyBlockedBanner(language))
                                        .font(.footnote.weight(.bold))
                                        .foregroundStyle(LioTheme.onVermilion)
                                        .padding(LioTheme.Spacing.xs)
                                        .frame(maxWidth: .infinity, alignment: .leading)
                                        .background(LioTheme.vermilion, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small))
                                } else {
                                    if !otcCard.localDrugAllergyHits.isEmpty {
                                        Text(LioVoiceLensCopy.localDrugAllergyConflictBanner(language))
                                            .font(.footnote.weight(.bold))
                                            .foregroundStyle(LioTheme.onVermilion)
                                            .padding(LioTheme.Spacing.xs)
                                            .frame(maxWidth: .infinity, alignment: .leading)
                                            .background(LioTheme.vermilion, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small))
                                    }
                                    if otcCard.doNotSwallowWarning {
                                        Text(LioVoiceLensCopy.otcDoNotSwallowWarning(language))
                                            .font(.footnote.weight(.bold))
                                            .foregroundStyle(LioTheme.vermilion)
                                    }
                                    if let verified = otcCard.verifiedMedication {
                                        Text("\(verified.genericNameEN) · \(verified.genericNameZH)")
                                            .font(.subheadline.weight(.bold))
                                            .foregroundStyle(LioTheme.ink)
                                    }
                                }
                                Text(otcCard.pharmacistShowCardZH)
                                    .font(.body.weight(.semibold))
                                    .foregroundStyle(LioTheme.ink)
                                Text(LioVoiceLensCopy.otcNonClinicalDisclaimer(language))
                                    .font(.caption)
                                    .foregroundStyle(LioTheme.inkSecondary)
                            }
                            .padding(LioTheme.Spacing.sm)
                            .frame(maxWidth: .infinity, alignment: .leading)
                            .background(LioTheme.surface, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small))
                        }
                    }
                    .padding(.horizontal, LioTheme.Spacing.md)
                }
                .frame(maxHeight: 280)

                if let onShutterTap {
                    Button(action: onShutterTap) {
                        Circle()
                            .strokeBorder(LioTheme.onPhoto, lineWidth: 3)
                            .background(Circle().fill(LioTheme.vermilion))
                            .frame(width: 60, height: 60)
                    }
                    .frame(minWidth: 60, minHeight: 60)
                    .padding(.bottom, LioTheme.Spacing.md)
                    .accessibilityIdentifier("lio.voicelens.livelens.shutter")
                }
            }
        }
        .voiceLensBackgroundOcclusion()
    }
}
