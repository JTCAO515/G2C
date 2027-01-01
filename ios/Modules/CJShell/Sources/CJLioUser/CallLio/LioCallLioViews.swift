import SwiftUI
#if os(iOS)
import UIKit
#endif

// MARK: - Cross-Surface Call Lio Launcher Environment Action

/// Equatable environment trigger allowing Chat, 15-City Audio Guide, and App Shortcuts to launch Call Lio cleanly.
public struct LioCallLioLauncherAction: Equatable {
    private let id: UUID
    private let handler: @MainActor (LioCallLioAudioGuideContext?, (@MainActor () -> Void)?) -> Void

    public init(
        id: UUID = UUID(),
        _ handler: @escaping @MainActor (LioCallLioAudioGuideContext?, (@MainActor () -> Void)?) -> Void
    ) {
        self.id = id
        self.handler = handler
    }

    @MainActor
    public func callAsFunction(
        audioGuideContext: LioCallLioAudioGuideContext? = nil,
        onResumeAudioGuide: (@MainActor () -> Void)? = nil
    ) {
        handler(audioGuideContext, onResumeAudioGuide)
    }

    public static func == (lhs: Self, rhs: Self) -> Bool {
        lhs.id == rhs.id
    }
}

public extension EnvironmentValues {
    @Entry var lioCallLioLauncher: LioCallLioLauncherAction? = nil
}

#if os(iOS)

// MARK: - Soft Pink-Purple Breathing Stage Wallpaper (Reduce Motion Safe, Zero Offscreen FBO)

private struct LioCallLioPinkPurpleWallpaper: View {
    let audioLevel: Double
    let isStandby: Bool
    @Environment(\.colorScheme) private var colorScheme
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    var body: some View {
        let breath = reduceMotion ? 0.0 : min(max(audioLevel, 0.0), 1.0)
        let baseTop = colorScheme == .dark
            ? Color(red: 0.16, green: 0.10, blue: 0.22)
            : Color(red: 0.98, green: 0.91, blue: 0.96)
        let baseMid = colorScheme == .dark
            ? Color(red: 0.24, green: 0.13, blue: 0.30)
            : Color(red: 0.94, green: 0.86, blue: 0.97)
        let baseBottom = colorScheme == .dark
            ? Color(red: 0.11, green: 0.09, blue: 0.16)
            : Color(red: 0.97, green: 0.94, blue: 0.96)
        let auraColor = colorScheme == .dark
            ? Color(red: 0.78, green: 0.45, blue: 0.88).opacity(isStandby ? 0.14 : 0.22 + breath * 0.18)
            : Color(red: 0.86, green: 0.56, blue: 0.88).opacity(isStandby ? 0.16 : 0.24 + breath * 0.20)

        let innerHalo: CGFloat = 24
        let outerHalo: CGFloat = 260 + CGFloat(breath * 70)

        ZStack {
            LinearGradient(
                colors: [baseTop, baseMid, baseBottom],
                startPoint: .topLeading,
                endPoint: .bottomTrailing
            )
            RadialGradient(
                colors: [auraColor, .clear],
                center: .center,
                startRadius: innerHalo,
                endRadius: outerHalo
            )
            .scaleEffect(reduceMotion ? 1.0 : (1.0 + CGFloat(breath * 0.08)))
            .animation(LioTheme.Motion.animation(.easeInOut(duration: 0.35), reduceMotion: reduceMotion), value: breath)
        }
        .ignoresSafeArea()
        .accessibilityHidden(true)
    }
}

// MARK: - Half-Body `lio-bust-v2` 4-State Stage Portrait

private struct LioCallLioBustPortraitView: View {
    let avatarState: LioCallLioAvatarState
    let audioLevel: Double
    let diameter: CGFloat
    let language: LioLanguage
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    var body: some View {
        let pulseScale = reduceMotion ? 1.0 : (1.0 + CGFloat(min(max(audioLevel, 0.0), 1.0)) * 0.05)
        let ringColor: Color = {
            switch avatarState {
            case .listening: LioTheme.jade
            case .thinking: LioTheme.porcelain
            case .speaking: LioTheme.vermilion
            case .awaitingConfirmation: LioTheme.gold
            }
        }()

        ZStack {
            Circle()
                .stroke(ringColor.opacity(0.32), lineWidth: 3)
                .frame(width: diameter + 14, height: diameter + 14)
                .scaleEffect(pulseScale)
                .animation(LioTheme.Motion.animation(.easeInOut(duration: 0.3), reduceMotion: reduceMotion), value: pulseScale)

            bustImage
                .frame(width: diameter, height: diameter)
                .clipShape(Circle())
                .overlay {
                    Circle().stroke(ringColor, lineWidth: 2)
                }
        }
        .accessibilityLabel(avatarState.label(language))
        .accessibilityIdentifier("lio.calllio.bust.\(avatarState.rawValue)")
    }

    @ViewBuilder
    private var bustImage: some View {
        if let url = avatarState.bustStillURL, let uiImage = UIImage(contentsOfFile: url.path) {
            Image(uiImage: uiImage)
                .resizable()
                .scaledToFill()
        } else {
            LioPortrait(size: diameter)
        }
    }
}

// MARK: - Stage 1 & Stage 2 Morphing Host View

/// Smoothly morphing Call Lio stage supporting:
/// - **Stage 1 (`fullStage`)**: Fullscreen half-body `lio-bust-v2` + pink-purple breathing wallpaper + max 2-line captions + one-hand bottom controls.
/// - **Stage 2 (`cardDrawer`)**: 35% top compact Lio stage + 65% bottom interactive synced card drawer (swipe down to return to Stage 1).
public struct LioCallLioStageView: View {
    @Bindable public var engine: LioCallLioEngine
    public let language: LioLanguage
    public var tripPassStore: LioTripPassStore
    /// Set `false` for standalone modal presentations without a host floating-capsule overlay (P0-2).
    public var supportsMinimizeToCapsule: Bool
    public var onOpenSOS: () -> Void
    public var onCloseView: () -> Void

    private struct FullscreenShowCardItem: Identifiable {
        let id = UUID()
        let content: LioShowCardContent
    }

    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @State private var showsTopUpSheet = false
    @State private var fullscreenShowCard: FullscreenShowCardItem?
    @State private var drawerDragOffset: CGFloat = 0

    public init(
        engine: LioCallLioEngine,
        language: LioLanguage,
        tripPassStore: LioTripPassStore = .shared,
        supportsMinimizeToCapsule: Bool = true,
        onOpenSOS: @escaping () -> Void,
        onCloseView: @escaping () -> Void
    ) {
        self.engine = engine
        self.language = language
        self.tripPassStore = tripPassStore
        self.supportsMinimizeToCapsule = supportsMinimizeToCapsule
        self.onOpenSOS = onOpenSOS
        self.onCloseView = onCloseView
    }

    public var body: some View {
        GeometryReader { proxy in
            let stageAnim = LioTheme.Motion.animation(.spring(response: 0.36, dampingFraction: 0.84), reduceMotion: reduceMotion)

            ZStack {
                LioCallLioPinkPurpleWallpaper(
                    audioLevel: engine.audioLevel,
                    isStandby: engine.billingState == .halfRateStandby
                )

                VStack(spacing: 0) {
                    topBar
                        .padding(.horizontal, LioTheme.Spacing.md)
                        .padding(.top, LioTheme.Spacing.xs)

                    if engine.stage == .cardDrawer {
                        // Stage 2: 35% top compact Lio + 65% bottom synced card drawer.
                        compactTopStage
                            .frame(height: max(180, proxy.size.height * 0.30))
                            .transition(.opacity)

                        syncedCardDrawer(stageAnim: stageAnim)
                            .frame(maxWidth: .infinity, maxHeight: .infinity)
                            .offset(y: max(0, drawerDragOffset))
                            .transition(.move(edge: .bottom).combined(with: .opacity))
                    } else {
                        // Stage 1: Fullscreen half-body Lio stage.
                        fullStageCenterContent
                            .frame(maxWidth: .infinity, maxHeight: .infinity)
                            .transition(.opacity)

                        bottomOneHandControls
                            .padding(.horizontal, LioTheme.Spacing.md)
                            .padding(.bottom, LioTheme.Spacing.md)
                    }
                }
            }
            .animation(stageAnim, value: engine.stage)
        }
        .lioV4BackgroundOcclusion()
        .onChange(of: engine.stage) { _, next in
            if next == .ended {
                onCloseView()
            }
        }
        .sheet(isPresented: $showsTopUpSheet) {
            LioVoicePackTopUpSheet(
                language: language,
                store: tripPassStore,
                onCreditedSeconds: engine.isObservingVoicePackStore(tripPassStore) ? nil : { seconds in
                    engine.applyTopUpVoicePack(seconds: seconds)
                }
            )
        }
        .sheet(item: $fullscreenShowCard) { item in
            LioShowCardSheet(language: language, content: item.content) {
                EmptyView()
            }
        }
        .accessibilityIdentifier("lio.calllio.stage.\(engine.stage.rawValue)")
    }

    // MARK: - Top Bar (Minimize | Remaining MM:SS + Track/Weak/Paused | Permanently Free SOS)

    private var topBar: some View {
        HStack(spacing: LioTheme.Spacing.xs) {
            Button {
                if supportsMinimizeToCapsule {
                    engine.minimizeToCapsule()
                    onCloseView()
                } else {
                    Task {
                        _ = await engine.endCall(reason: .userHangup)
                        onCloseView()
                    }
                }
            } label: {
                HStack(spacing: LioTheme.Spacing.xxs) {
                    Image(systemName: supportsMinimizeToCapsule ? "chevron.down" : "xmark")
                        .font(.subheadline.weight(.semibold))
                    Text(verbatim: supportsMinimizeToCapsule
                        ? LioCallLioCopy.minimizeCapsuleLabel.text(language)
                        : LioV4FocusCopy.closeTitle(language))
                        .font(.caption.weight(.semibold))
                        .lineLimit(1)
                }
                .foregroundStyle(LioTheme.ink)
                .padding(.horizontal, LioTheme.Spacing.sm)
                .frame(minWidth: 44, minHeight: 44)
                .background(LioTheme.surface.opacity(0.92), in: Capsule())
            }
            .buttonStyle(.plain)
            .accessibilityIdentifier("lio.calllio.minimize")

            Spacer(minLength: LioTheme.Spacing.xxs)

            VStack(spacing: 2) {
                Button {
                    showsTopUpSheet = true
                } label: {
                    HStack(spacing: LioTheme.Spacing.xxs) {
                        Image(systemName: engine.billingState == .pausedForToolOrReconnect ? "pause.circle.fill" : "clock.fill")
                            .font(.caption)
                            .foregroundStyle(engine.wallet.isExhausted ? LioTheme.vermilion : LioTheme.jade)
                        Text(verbatim: engine.formattedRemainingMinutes)
                            .font(.subheadline.weight(.bold))
                            .monospacedDigit()
                            .foregroundStyle(LioTheme.ink)
                    }
                    .padding(.horizontal, LioTheme.Spacing.sm)
                    .padding(.vertical, LioTheme.Spacing.xxs)
                    .frame(minHeight: 32)
                    .background(LioTheme.surface.opacity(0.92), in: Capsule())
                }
                .buttonStyle(.plain)
                .accessibilityLabel("\(LioCallLioCopy.remainingMinutesAccessibility.text(language)) \(engine.formattedRemainingMinutes)")
                .accessibilityIdentifier("lio.calllio.remaining")

                microStatusIndicator
            }

            Spacer(minLength: LioTheme.Spacing.xxs)

            // Red permanently free SOS button (110/120/Consulate) — NEVER gated by voice balance!
            Button {
                engine.openPermanentlyFreeSOS()
                onOpenSOS()
            } label: {
                HStack(spacing: LioTheme.Spacing.xxs) {
                    Image(systemName: "cross.case.fill")
                        .font(.caption.weight(.bold))
                    Text(verbatim: LioCallLioCopy.sosPermanentlyFreeLabel.text(language))
                        .font(.caption.weight(.bold))
                        .lineLimit(1)
                }
                .foregroundStyle(LioTheme.onVermilion)
                .padding(.horizontal, LioTheme.Spacing.sm)
                .frame(minWidth: 44, minHeight: 44)
                .background(LioTheme.vermilion, in: Capsule())
            }
            .buttonStyle(.plain)
            .accessibilityIdentifier("lio.calllio.sos")
        }
    }

    private var microStatusIndicator: some View {
        HStack(spacing: LioTheme.Spacing.xxs) {
            if engine.connectionState.isConnecting {
                Text(verbatim: LioCallLioMediaCopy.connectingMediaStatus.text(language))
                    .font(.caption2.weight(.semibold))
                    .foregroundStyle(LioTheme.porcelain)
            } else if engine.connectionState.failureReason != nil {
                Text(verbatim: LioCallLioMediaCopy.retryConnectionButton.text(language))
                    .font(.caption2.weight(.semibold))
                    .foregroundStyle(LioTheme.vermilion)
            } else {
                Text(verbatim: engine.track.label(language))
                    .font(.caption2.weight(.medium))
                    .foregroundStyle(LioTheme.inkSecondary)
                if engine.isBillingPausedForToolOrReconnect {
                    Text(verbatim: "· \(LioCallLioCopy.billingPausedIndicator.text(language))")
                        .font(.caption2.weight(.semibold))
                        .foregroundStyle(LioTheme.porcelain)
                } else if engine.billingState == .halfRateStandby {
                    Text(verbatim: "· \(LioCallLioCopy.halfRateStandbyIndicator.text(language))")
                        .font(.caption2.weight(.semibold))
                        .foregroundStyle(LioTheme.gold)
                } else if engine.isWeakNetwork {
                    Text(verbatim: "· \(LioCallLioCopy.weakNetworkIndicator.text(language))")
                        .font(.caption2.weight(.semibold))
                        .foregroundStyle(LioTheme.gold)
                }
            }
        }
        .lineLimit(1)
        .accessibilityIdentifier("lio.calllio.track.status")
    }

    // MARK: - Stage 1 Center (Banners + Enlarged `lio-bust-v2` + Max 2-Line Captions)

    private var fullStageCenterContent: some View {
        VStack(spacing: LioTheme.Spacing.md) {
            contextualBanners
                .padding(.horizontal, LioTheme.Spacing.md)

            Spacer(minLength: LioTheme.Spacing.xs)

            LioCallLioBustPortraitView(
                avatarState: engine.avatarState,
                audioLevel: engine.audioLevel,
                diameter: 184,
                language: language
            )

            Text(verbatim: engine.avatarState.label(language))
                .font(.headline)
                .foregroundStyle(LioTheme.ink)
                .accessibilityIdentifier("lio.calllio.avatar.label")

            // Strictly max 2 total visual lines of soft rolling captions (2 entries × 1 line each — P2-4).
            VStack(spacing: LioTheme.Spacing.xxs) {
                ForEach(engine.visibleTwoLineCaptions) { line in
                    Text(verbatim: line.text)
                        .font(.body.weight(line.speakerIsUser ? .regular : .medium))
                        .foregroundStyle(line.speakerIsUser ? LioTheme.inkSecondary : LioTheme.ink)
                        .multilineTextAlignment(.center)
                        .lineLimit(1)
                        .truncationMode(.tail)
                }
            }
            .padding(.horizontal, LioTheme.Spacing.lg)
            .frame(minHeight: 54)
            .accessibilityIdentifier("lio.calllio.captions")

            if !engine.activeCards.isEmpty {
                Button {
                    engine.reopenCardDrawer()
                } label: {
                    HStack(spacing: LioTheme.Spacing.xs) {
                        Image(systemName: "rectangle.stack.fill")
                        Text(verbatim: "\(engine.activeCards.count)")
                            .monospacedDigit()
                    }
                    .font(.footnote.weight(.semibold))
                    .foregroundStyle(LioTheme.porcelain)
                    .padding(.horizontal, LioTheme.Spacing.md)
                    .frame(minHeight: 44)
                    .background(LioTheme.surface.opacity(0.92), in: Capsule())
                }
                .buttonStyle(.plain)
                .accessibilityIdentifier("lio.calllio.reopen-cards")
            }

            Spacer(minLength: LioTheme.Spacing.xs)

            HStack(spacing: LioTheme.Spacing.xxs) {
                Image(systemName: "lock.shield.fill")
                    .font(.caption2)
                    .foregroundStyle(LioTheme.jade)
                Text(verbatim: LioCallLioCopy.privacyNoRawAudioBadge.text(language))
                    .font(.caption2)
                    .foregroundStyle(LioTheme.inkSecondary)
            }
        }
    }

    @ViewBuilder
    private var contextualBanners: some View {
        VStack(spacing: LioTheme.Spacing.xs) {
            if let ctx = engine.audioGuideContext {
                HStack(spacing: LioTheme.Spacing.xs) {
                    Image(systemName: "headphones")
                        .foregroundStyle(LioTheme.vermilion)
                    Text(verbatim: "\(LioCallLioCopy.audioGuideContextPrefix.text(language)): \(ctx.waypointTitle)")
                        .font(.caption.weight(.semibold))
                        .foregroundStyle(LioTheme.ink)
                        .lineLimit(1)
                }
                .padding(.horizontal, LioTheme.Spacing.sm)
                .padding(.vertical, LioTheme.Spacing.xs)
                .background(LioTheme.surface.opacity(0.92), in: Capsule())
                .accessibilityIdentifier("lio.calllio.audioguide.stop")
            }

            if engine.showsHighNoiseBanner && engine.pickupMode == .handsFreeDuplex {
                HStack(spacing: LioTheme.Spacing.xs) {
                    Button {
                        engine.acceptHighNoiseHoldToTalkSuggestion()
                    } label: {
                        Text(verbatim: LioCallLioCopy.noisyStreetBanner.text(language))
                            .font(.caption.weight(.semibold))
                            .foregroundStyle(LioTheme.ink)
                            .multilineTextAlignment(.leading)
                            .fixedSize(horizontal: false, vertical: true)
                            .frame(maxWidth: .infinity, minHeight: 44, alignment: .leading)
                    }
                    .buttonStyle(.plain)
                    .accessibilityIdentifier("lio.calllio.noise.switch-ptt")

                    Button {
                        engine.dismissHighNoiseSuggestion()
                    } label: {
                        Image(systemName: "xmark")
                            .font(.caption.weight(.bold))
                            .foregroundStyle(LioTheme.inkSecondary)
                            .frame(width: 44, height: 44)
                    }
                    .buttonStyle(.plain)
                }
                .padding(.horizontal, LioTheme.Spacing.sm)
                .background(LioTheme.surface.opacity(0.95), in: RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous))
                .accessibilityIdentifier("lio.calllio.noise.banner")
            }

            if engine.showsStandbyBanner {
                Text(verbatim: LioCallLioCopy.standby30sBanner.text(language))
                    .font(.caption.weight(.medium))
                    .foregroundStyle(LioTheme.gold)
                    .multilineTextAlignment(.center)
                    .fixedSize(horizontal: false, vertical: true)
                    .padding(.horizontal, LioTheme.Spacing.sm)
                    .padding(.vertical, LioTheme.Spacing.xs)
                    .background(LioTheme.surface.opacity(0.94), in: RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous))
                    .accessibilityIdentifier("lio.calllio.standby.banner")
            }

            if let statusMessage = engine.statusBannerMessage,
               !statusMessage.isEmpty,
               engine.billingState != .exhausted {
                VStack(spacing: LioTheme.Spacing.xs) {
                    Text(verbatim: statusMessage)
                        .font(.caption.weight(.medium))
                        .foregroundStyle(LioTheme.ink)
                        .multilineTextAlignment(.center)
                        .fixedSize(horizontal: false, vertical: true)
                    if let failure = engine.connectionState.failureReason, failure != .insufficientBalance {
                        Button {
                            Task { await engine.retryConnection() }
                        } label: {
                            Text(verbatim: LioCallLioMediaCopy.retryConnectionButton.text(language))
                                .font(.caption.weight(.semibold))
                                .foregroundStyle(LioTheme.onVermilion)
                                .padding(.horizontal, LioTheme.Spacing.md)
                                .frame(minHeight: 36)
                                .background(LioTheme.porcelain, in: Capsule())
                        }
                        .buttonStyle(.plain)
                        .accessibilityIdentifier("lio.calllio.retry")
                    }
                }
                .padding(.horizontal, LioTheme.Spacing.sm)
                .padding(.vertical, LioTheme.Spacing.xs)
                .background(LioTheme.surface.opacity(0.94), in: RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous))
                .accessibilityIdentifier("lio.calllio.status.banner")
            }

            if !engine.activeSafetyNotices.isEmpty {
                VStack(alignment: .leading, spacing: LioTheme.Spacing.xxs) {
                    Text(verbatim: LioCallLioMediaCopy.cardSafetyNoticeTag.text(language))
                        .font(.caption2.weight(.bold))
                        .foregroundStyle(LioTheme.vermilion)
                    ForEach(engine.activeSafetyNotices, id: \.self) { notice in
                        Text(verbatim: notice)
                            .font(.caption)
                            .foregroundStyle(LioTheme.ink)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                }
                .frame(maxWidth: .infinity, alignment: .leading)
                .padding(.horizontal, LioTheme.Spacing.sm)
                .padding(.vertical, LioTheme.Spacing.xs)
                .background(LioTheme.surface.opacity(0.96), in: RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous))
                .accessibilityIdentifier("lio.calllio.safety.banner")
            }

            if engine.billingState == .exhausted {
                VStack(spacing: LioTheme.Spacing.xs) {
                    Text(verbatim: LioCallLioCopy.balanceExhaustedNotice.text(language))
                        .font(.footnote)
                        .foregroundStyle(LioTheme.ink)
                        .multilineTextAlignment(.center)
                        .fixedSize(horizontal: false, vertical: true)
                    Button {
                        showsTopUpSheet = true
                    } label: {
                        Text(verbatim: LioCallLioCopy.topUpMinutesButton.text(language))
                            .font(.subheadline.weight(.semibold))
                            .foregroundStyle(LioTheme.onVermilion)
                            .padding(.horizontal, LioTheme.Spacing.md)
                            .frame(minHeight: 44)
                            .background(LioTheme.vermilion, in: Capsule())
                    }
                    .buttonStyle(.plain)
                    .accessibilityIdentifier("lio.calllio.topup.cta")
                }
                .padding(LioTheme.Spacing.sm)
                .background(LioTheme.surface.opacity(0.96), in: RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
            }
        }
    }

    // MARK: - Stage 1 Bottom One-Hand Controls

    private var bottomOneHandControls: some View {
        VStack(spacing: LioTheme.Spacing.sm) {
            // Lightweight Hold-to-Talk mode toggle pill.
            Button {
                engine.setPickupMode(engine.pickupMode == .handsFreeDuplex ? .holdToTalk : .handsFreeDuplex)
            } label: {
                HStack(spacing: LioTheme.Spacing.xs) {
                    Image(systemName: engine.pickupMode == .holdToTalk ? "hand.tap.fill" : "waveform")
                        .font(.caption.weight(.semibold))
                    Text(verbatim: (engine.pickupMode == .holdToTalk ? LioCallLioCopy.holdToTalkModeLabel : LioCallLioCopy.handsFreeModeLabel).text(language))
                        .font(.caption.weight(.semibold))
                }
                .foregroundStyle(engine.pickupMode == .holdToTalk ? LioTheme.onVermilion : LioTheme.ink)
                .padding(.horizontal, LioTheme.Spacing.md)
                .frame(minHeight: 44)
                .background(
                    engine.pickupMode == .holdToTalk ? LioTheme.porcelain : LioTheme.surface.opacity(0.90),
                    in: Capsule()
                )
            }
            .buttonStyle(.plain)
            .accessibilityIdentifier("lio.calllio.pickup.toggle")

            HStack(spacing: LioTheme.Spacing.lg) {
                // Left: Audio route cycle (Speaker / Earpiece / Bluetooth)
                Button {
                    engine.cycleAudioRoute()
                } label: {
                    VStack(spacing: LioTheme.Spacing.xxs) {
                        Image(systemName: engine.audioRoute.symbolName)
                            .font(.title3.weight(.semibold))
                            .foregroundStyle(LioTheme.ink)
                            .frame(width: 60, height: 60)
                            .background(LioTheme.surface.opacity(0.92), in: Circle())
                        Text(verbatim: engine.audioRoute.label(language))
                            .font(.caption2.weight(.medium))
                            .foregroundStyle(LioTheme.ink)
                            .lineLimit(1)
                    }
                }
                .buttonStyle(.plain)
                .accessibilityIdentifier("lio.calllio.route")

                // Center: Mute/Unmute OR Hold-to-Talk primary control
                if engine.pickupMode == .holdToTalk {
                    VStack(spacing: LioTheme.Spacing.xxs) {
                        Image(systemName: engine.isHoldToTalkPressed ? "mic.fill" : "mic.badge.plus")
                            .font(.title2.weight(.bold))
                            .foregroundStyle(LioTheme.onVermilion)
                            .frame(width: 72, height: 72)
                            .background(
                                engine.isHoldToTalkPressed ? LioTheme.jade : LioTheme.porcelain,
                                in: Circle()
                            )
                            .gesture(
                                DragGesture(minimumDistance: 0)
                                    .onChanged { _ in engine.setHoldToTalkPressed(true) }
                                    .onEnded { _ in engine.setHoldToTalkPressed(false) }
                            )
                        Text(verbatim: LioCallLioCopy.holdToTalkPressPrompt.text(language))
                            .font(.caption2.weight(.medium))
                            .foregroundStyle(LioTheme.ink)
                            .lineLimit(1)
                    }
                    .accessibilityIdentifier("lio.calllio.ptt.button")
                } else {
                    Button {
                        engine.toggleMute()
                    } label: {
                        VStack(spacing: LioTheme.Spacing.xxs) {
                            Image(systemName: engine.isMuted ? "mic.slash.fill" : "mic.fill")
                                .font(.title2.weight(.semibold))
                                .foregroundStyle(engine.isMuted ? LioTheme.onVermilion : LioTheme.ink)
                                .frame(width: 68, height: 68)
                                .background(
                                    engine.isMuted ? LioTheme.ink : LioTheme.surface.opacity(0.94),
                                    in: Circle()
                                )
                            Text(verbatim: (engine.isMuted ? LioCallLioCopy.unmuteLabel : LioCallLioCopy.muteLabel).text(language))
                                .font(.caption2.weight(.medium))
                                .foregroundStyle(LioTheme.ink)
                                .lineLimit(1)
                        }
                    }
                    .buttonStyle(.plain)
                    .accessibilityIdentifier("lio.calllio.mute")
                }

                // Right: Red Hang-up button
                Button {
                    Task {
                        _ = await engine.endCall(reason: .userHangup)
                        onCloseView()
                    }
                } label: {
                    VStack(spacing: LioTheme.Spacing.xxs) {
                        Image(systemName: "phone.down.fill")
                            .font(.title3.weight(.bold))
                            .foregroundStyle(LioTheme.onVermilion)
                            .frame(width: 60, height: 60)
                            .background(LioTheme.vermilion, in: Circle())
                        Text(verbatim: LioCallLioCopy.hangUpLabel.text(language))
                            .font(.caption2.weight(.medium))
                            .foregroundStyle(LioTheme.ink)
                            .lineLimit(1)
                    }
                }
                .buttonStyle(.plain)
                .accessibilityIdentifier("lio.calllio.hangup")
            }
        }
    }

    // MARK: - Stage 2: 35% Compact Top Lio + 65% Interactive Synced Card Drawer

    private var compactTopStage: some View {
        HStack(spacing: LioTheme.Spacing.md) {
            LioCallLioBustPortraitView(
                avatarState: engine.avatarState,
                audioLevel: engine.audioLevel,
                diameter: 88,
                language: language
            )
            VStack(alignment: .leading, spacing: LioTheme.Spacing.xxs) {
                Text(verbatim: engine.avatarState.label(language))
                    .font(.subheadline.weight(.bold))
                    .foregroundStyle(LioTheme.ink)
                if let latest = engine.visibleTwoLineCaptions.last {
                    Text(verbatim: latest.text)
                        .font(.footnote)
                        .foregroundStyle(LioTheme.inkSecondary)
                        .lineLimit(2)
                        .fixedSize(horizontal: false, vertical: true)
                }
                HStack(spacing: LioTheme.Spacing.xs) {
                    Button {
                        engine.toggleMute()
                    } label: {
                        Image(systemName: engine.isMuted ? "mic.slash.fill" : "mic.fill")
                            .font(.subheadline.weight(.semibold))
                            .foregroundStyle(engine.isMuted ? LioTheme.onVermilion : LioTheme.ink)
                            .frame(width: 44, height: 44)
                            .background(engine.isMuted ? LioTheme.ink : LioTheme.surface.opacity(0.92), in: Circle())
                    }
                    .buttonStyle(.plain)
                    .accessibilityLabel((engine.isMuted ? LioCallLioCopy.unmuteLabel : LioCallLioCopy.muteLabel).text(language))

                    Button {
                        Task {
                            _ = await engine.endCall(reason: .userHangup)
                            onCloseView()
                        }
                    } label: {
                        Image(systemName: "phone.down.fill")
                            .font(.subheadline.weight(.bold))
                            .foregroundStyle(LioTheme.onVermilion)
                            .frame(width: 44, height: 44)
                            .background(LioTheme.vermilion, in: Circle())
                    }
                    .buttonStyle(.plain)
                    .accessibilityLabel(LioCallLioCopy.hangUpLabel.text(language))
                }
            }
            Spacer(minLength: 0)
        }
        .padding(.horizontal, LioTheme.Spacing.md)
    }

    private func syncedCardDrawer(stageAnim: Animation?) -> some View {
        let flatCorner: CGFloat = 0
        return VStack(spacing: LioTheme.Spacing.xs) {
            // Drag-to-dismiss gesture is strictly scoped to the top handle bar so inner ScrollView scrolling never conflicts (P2-4).
            VStack(spacing: LioTheme.Spacing.xs) {
                Capsule()
                    .fill(LioTheme.hairline)
                    .frame(width: 40, height: 5)
                    .padding(.top, LioTheme.Spacing.xs)

                Button {
                    engine.dismissCardDrawerToStage1()
                } label: {
                    Text(verbatim: LioCallLioCopy.swipeDownToStage1Hint.text(language))
                        .font(.caption)
                        .foregroundStyle(LioTheme.inkSecondary)
                        .frame(minHeight: 32)
                }
                .buttonStyle(.plain)
                .accessibilityIdentifier("lio.calllio.drawer.collapse")
            }
            .frame(maxWidth: .infinity)
            .contentShape(Rectangle())
            .gesture(
                DragGesture(minimumDistance: 16)
                    .onChanged { value in
                        if value.translation.height > 0 {
                            drawerDragOffset = value.translation.height
                        }
                    }
                    .onEnded { value in
                        if value.translation.height > 72 {
                            withAnimation(stageAnim) {
                                engine.dismissCardDrawerToStage1()
                            }
                        }
                        withAnimation(stageAnim) {
                            drawerDragOffset = 0
                        }
                    }
            )
            .accessibilityIdentifier("lio.calllio.drawer.handle")

            ScrollView {
                let embeddedSafetyLines: Set<String> = Set(
                    engine.activeCards.flatMap { card -> [String] in
                        if case .safetyNotice(_, _, let notices) = card {
                            return notices
                        }
                        return []
                    }
                )
                let unrenderedDrawerSafetyNotices = engine.activeSafetyNotices.filter { !embeddedSafetyLines.contains($0) }
                VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
                    if !unrenderedDrawerSafetyNotices.isEmpty {
                        VStack(alignment: .leading, spacing: LioTheme.Spacing.xxs) {
                            Label(LioCallLioMediaCopy.cardSafetyNoticeTag.text(language), systemImage: "exclamationmark.shield.fill")
                                .font(.caption.weight(.bold))
                                .foregroundStyle(LioTheme.vermilion)
                            ForEach(unrenderedDrawerSafetyNotices, id: \.self) { notice in
                                Text(verbatim: notice)
                                    .font(.footnote)
                                    .foregroundStyle(LioTheme.ink)
                                    .fixedSize(horizontal: false, vertical: true)
                            }
                        }
                        .padding(LioTheme.Spacing.sm)
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
                        .accessibilityIdentifier("lio.calllio.drawer.safety-notices")
                    }
                    ForEach(engine.activeCards) { card in
                        syncedCardView(card)
                    }
                }
                .padding(.horizontal, LioTheme.Spacing.md)
                .padding(.bottom, LioTheme.Spacing.lg)
            }
        }
        .background(
            LioTheme.paper,
            in: UnevenRoundedRectangle(
                topLeadingRadius: LioTheme.Radius.hero,
                bottomLeadingRadius: flatCorner,
                bottomTrailingRadius: flatCorner,
                topTrailingRadius: LioTheme.Radius.hero
            )
        )
        .accessibilityIdentifier("lio.calllio.drawer")
    }

    @ViewBuilder
    private func syncedCardView(_ card: LioCallLioVisualCard) -> some View {
        switch card {
        case .officialKnowledge(_, let title, let summary, let sourceLabel, let officialURL):
            VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                Text(verbatim: LioCallLioCopy.cardOfficialKnowledgeTag.text(language))
                    .font(.caption.weight(.semibold))
                    .foregroundStyle(LioTheme.jade)
                Text(verbatim: title)
                    .font(.headline)
                    .foregroundStyle(LioTheme.ink)
                    .fixedSize(horizontal: false, vertical: true)
                Text(verbatim: summary)
                    .font(.subheadline)
                    .foregroundStyle(LioTheme.inkSecondary)
                    .fixedSize(horizontal: false, vertical: true)
                if let url = officialURL, LioCallLioCompliance.isSafeOfficialURL(url) {
                    Link(destination: url) {
                        Label("\(LioCallLioCopy.openOfficialLinkButton.text(language)) · \(sourceLabel)", systemImage: "arrow.up.right.square")
                            .font(.footnote.weight(.semibold))
                            .frame(minHeight: 44, alignment: .leading)
                    }
                    .lioExternalLink()
                }
            }
            .padding(LioTheme.Spacing.md)
            .frame(maxWidth: .infinity, alignment: .leading)
            .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))

        case .attractionTicket(_, let venueName, let releaseWindow, let officialOnlyNote, let officialURL):
            VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                Text(verbatim: LioCallLioCopy.cardTicketReleaseTag.text(language))
                    .font(.caption.weight(.semibold))
                    .foregroundStyle(LioTheme.porcelain)
                Text(verbatim: venueName)
                    .font(.headline)
                    .foregroundStyle(LioTheme.ink)
                    .fixedSize(horizontal: false, vertical: true)
                Text(verbatim: releaseWindow)
                    .font(.subheadline.weight(.medium))
                    .foregroundStyle(LioTheme.ink)
                    .fixedSize(horizontal: false, vertical: true)
                Text(verbatim: officialOnlyNote)
                    .font(.caption)
                    .foregroundStyle(LioTheme.inkSecondary)
                    .fixedSize(horizontal: false, vertical: true)
                if let url = officialURL, LioCallLioCompliance.isOfficialTicketURL(url) {
                    Link(destination: url) {
                        Label(LioCallLioCopy.openOfficialLinkButton.text(language), systemImage: "checkmark.seal.fill")
                            .font(.footnote.weight(.semibold))
                            .frame(minHeight: 44, alignment: .leading)
                    }
                    .lioExternalLink()
                }
            }
            .padding(LioTheme.Spacing.md)
            .frame(maxWidth: .infinity, alignment: .leading)
            .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))

        case .placeInfo(
            _,
            _,
            let title,
            let nameZH,
            let city,
            let addressZH,
            let addressEN,
            let nearestMetro,
            let hoursZH,
            let intro,
            let officialURL,
            let officialOnly
        ):
            VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                HStack(spacing: LioTheme.Spacing.xs) {
                    Text(verbatim: LioCallLioMediaCopy.cardPlaceInfoTag.text(language))
                        .font(.caption.weight(.semibold))
                        .foregroundStyle(LioTheme.jade)
                    if !city.isEmpty {
                        Text(verbatim: "· \(city.capitalized)")
                            .font(.caption)
                            .foregroundStyle(LioTheme.inkSecondary)
                    }
                }
                Text(verbatim: title)
                    .font(.headline)
                    .foregroundStyle(LioTheme.ink)
                    .fixedSize(horizontal: false, vertical: true)
                if !nameZH.isEmpty && nameZH != title {
                    Text(verbatim: nameZH)
                        .font(.subheadline.weight(.semibold))
                        .foregroundStyle(LioTheme.inkSecondary)
                        .fixedSize(horizontal: false, vertical: true)
                }
                if !intro.isEmpty {
                    Text(verbatim: intro)
                        .font(.subheadline)
                        .foregroundStyle(LioTheme.ink)
                        .fixedSize(horizontal: false, vertical: true)
                }
                if !addressZH.isEmpty {
                    Text(verbatim: addressZH)
                        .font(.footnote.weight(.medium))
                        .foregroundStyle(LioTheme.ink)
                        .fixedSize(horizontal: false, vertical: true)
                }
                if !addressEN.isEmpty && addressEN != addressZH {
                    Text(verbatim: addressEN)
                        .font(.caption)
                        .foregroundStyle(LioTheme.inkSecondary)
                        .fixedSize(horizontal: false, vertical: true)
                }
                if let nearestMetro, !nearestMetro.isEmpty {
                    Text(verbatim: "\(LioCallLioMediaCopy.nearestMetroPrefix.text(language)): \(nearestMetro)")
                        .font(.caption)
                        .foregroundStyle(LioTheme.inkSecondary)
                        .fixedSize(horizontal: false, vertical: true)
                }
                if let hoursZH, !hoursZH.isEmpty {
                    Text(verbatim: "\(LioCallLioMediaCopy.openingHoursPrefix.text(language)): \(hoursZH)")
                        .font(.caption)
                        .foregroundStyle(LioTheme.inkSecondary)
                        .fixedSize(horizontal: false, vertical: true)
                }
                if !addressZH.isEmpty || !nameZH.isEmpty {
                    let taxiMain = nameZH.isEmpty ? addressZH : nameZH
                    HStack(spacing: LioTheme.Spacing.xs) {
                        Button {
                            engine.speakShowCardMandarin(addressZH.isEmpty ? taxiMain : "\(taxiMain)，\(addressZH)")
                        } label: {
                            Label(LioCallLioCopy.speakMandarinButton.text(language), systemImage: "speaker.wave.2.fill")
                                .font(.footnote.weight(.semibold))
                                .foregroundStyle(LioTheme.ink)
                                .padding(.horizontal, LioTheme.Spacing.sm)
                                .frame(minHeight: 44)
                                .background(LioTheme.surfaceSunken, in: Capsule())
                        }
                        .buttonStyle(.plain)

                        Button {
                            fullscreenShowCard = FullscreenShowCardItem(
                                content: LioShowCardContent(
                                    leadZH: nil,
                                    mainZH: taxiMain,
                                    detailsZH: addressZH.isEmpty ? [] : [addressZH],
                                    english: [title, addressEN].filter { !$0.isEmpty },
                                    noteZH: nil,
                                    noteEN: nil,
                                    presentation: .general
                                )
                            )
                        } label: {
                            Label(LioCallLioCopy.showLargeFullscreenButton.text(language), systemImage: "arrow.up.left.and.arrow.down.right")
                                .font(.footnote.weight(.semibold))
                                .foregroundStyle(LioTheme.onVermilion)
                                .padding(.horizontal, LioTheme.Spacing.sm)
                                .frame(minHeight: 44)
                                .background(LioTheme.vermilion, in: Capsule())
                        }
                        .buttonStyle(.plain)
                    }
                }
                if let url = officialURL,
                   officialOnly ? LioCallLioCompliance.isOfficialTicketURL(url) : LioCallLioCompliance.isSafeOfficialURL(url) {
                    Link(destination: url) {
                        Label(LioCallLioCopy.openOfficialLinkButton.text(language), systemImage: "arrow.up.right.square")
                            .font(.footnote.weight(.semibold))
                            .frame(minHeight: 44, alignment: .leading)
                    }
                    .lioExternalLink()
                }
            }
            .padding(LioTheme.Spacing.md)
            .frame(maxWidth: .infinity, alignment: .leading)
            .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
            .accessibilityIdentifier("lio.calllio.card.place-info")

        case .showCard(_, let category, let chineseMain, let detail, let meaning, let caution):
            VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
                Text(verbatim: (category == .allergy ? LioCallLioMediaCopy.cardAllergySafetyTag : LioCallLioCopy.cardShowCardTag).text(language))
                    .font(.caption.weight(.semibold))
                    .foregroundStyle(LioTheme.vermilion)
                Text(verbatim: chineseMain)
                    .font(.title2.weight(.bold))
                    .foregroundStyle(LioTheme.ink)
                    .fixedSize(horizontal: false, vertical: true)
                if !detail.isEmpty {
                    Text(verbatim: detail)
                        .font(.footnote)
                        .foregroundStyle(LioTheme.inkSecondary)
                        .fixedSize(horizontal: false, vertical: true)
                }
                if !meaning.isEmpty {
                    Text(verbatim: meaning)
                        .font(.subheadline)
                        .foregroundStyle(LioTheme.ink)
                        .fixedSize(horizontal: false, vertical: true)
                }
                if let caution, !caution.isEmpty {
                    Text(verbatim: caution)
                        .font(.caption.weight(category == .allergy ? .semibold : .regular))
                        .foregroundStyle(category == .allergy ? LioTheme.vermilion : LioTheme.gold)
                        .fixedSize(horizontal: false, vertical: true)
                }
                HStack(spacing: LioTheme.Spacing.xs) {
                    Button {
                        engine.speakShowCardMandarin(chineseMain)
                    } label: {
                        Label(LioCallLioCopy.speakMandarinButton.text(language), systemImage: "speaker.wave.2.fill")
                            .font(.footnote.weight(.semibold))
                            .foregroundStyle(LioTheme.ink)
                            .padding(.horizontal, LioTheme.Spacing.sm)
                            .frame(minHeight: 44)
                            .background(LioTheme.surfaceSunken, in: Capsule())
                    }
                    .buttonStyle(.plain)

                    Button {
                        fullscreenShowCard = FullscreenShowCardItem(
                            content: LioShowCardContent(
                                leadZH: nil,
                                mainZH: chineseMain,
                                detailsZH: detail.isEmpty ? [] : [detail],
                                english: [meaning],
                                noteZH: caution,
                                noteEN: caution,
                                presentation: .general
                            )
                        )
                    } label: {
                        Label(LioCallLioCopy.showLargeFullscreenButton.text(language), systemImage: "arrow.up.left.and.arrow.down.right")
                            .font(.footnote.weight(.semibold))
                            .foregroundStyle(LioTheme.onVermilion)
                            .padding(.horizontal, LioTheme.Spacing.sm)
                            .frame(minHeight: 44)
                            .background(LioTheme.vermilion, in: Capsule())
                    }
                    .buttonStyle(.plain)
                }
            }
            .padding(LioTheme.Spacing.md)
            .frame(maxWidth: .infinity, alignment: .leading)
            .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))

        case .safetyNotice(_, let title, let notices):
            VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                Label(LioCallLioMediaCopy.cardSafetyNoticeTag.text(language), systemImage: "exclamationmark.shield.fill")
                    .font(.caption.weight(.bold))
                    .foregroundStyle(LioTheme.vermilion)
                if !title.isEmpty && !LioCallLioMediaCopy.cardSafetyNoticeTag.allValues.contains(title) {
                    Text(verbatim: title)
                        .font(.headline)
                        .foregroundStyle(LioTheme.ink)
                        .fixedSize(horizontal: false, vertical: true)
                }
                ForEach(notices, id: \.self) { line in
                    Text(verbatim: line)
                        .font(.subheadline)
                        .foregroundStyle(LioTheme.ink)
                        .fixedSize(horizontal: false, vertical: true)
                }
            }
            .padding(LioTheme.Spacing.md)
            .frame(maxWidth: .infinity, alignment: .leading)
            .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
            .accessibilityIdentifier("lio.calllio.card.safety-notice")

        case .tripDraft(let cardID, _, let summary, let changes, let status):
            VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                HStack {
                    Text(verbatim: LioCallLioCopy.cardTripDraftTag.text(language))
                        .font(.caption.weight(.semibold))
                        .foregroundStyle(LioTheme.gold)
                    Spacer(minLength: LioTheme.Spacing.xs)
                    if status == .confirmed {
                        Text(verbatim: LioCallLioCopy.tripDraftConfirmedBadge.text(language))
                            .font(.caption.weight(.bold))
                            .foregroundStyle(LioTheme.jade)
                    } else if status == .discarded {
                        Text(verbatim: LioCallLioCopy.tripDraftDiscardedBadge.text(language))
                            .font(.caption.weight(.semibold))
                            .foregroundStyle(LioTheme.inkSecondary)
                    }
                }
                Text(verbatim: summary)
                    .font(.headline)
                    .foregroundStyle(LioTheme.ink)
                    .fixedSize(horizontal: false, vertical: true)
                ForEach(changes, id: \.self) { change in
                    HStack(alignment: .top, spacing: LioTheme.Spacing.xs) {
                        Image(systemName: "arrow.right.circle.fill")
                            .font(.caption)
                            .foregroundStyle(LioTheme.vermilion)
                            .padding(.top, 3)
                        Text(verbatim: change)
                            .font(.subheadline)
                            .foregroundStyle(LioTheme.ink)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                }
                if status == .pendingConfirmation {
                    HStack(spacing: LioTheme.Spacing.xs) {
                        Button {
                            _ = engine.confirmTripDraft(cardID: cardID)
                        } label: {
                            Text(verbatim: LioCallLioCopy.confirmTripDraftButton.text(language))
                                .font(.subheadline.weight(.semibold))
                                .foregroundStyle(LioTheme.onVermilion)
                                .padding(.horizontal, LioTheme.Spacing.md)
                                .frame(maxWidth: .infinity, minHeight: 44)
                                .background(LioTheme.jade, in: Capsule())
                        }
                        .buttonStyle(.plain)
                        .accessibilityIdentifier("lio.calllio.draft.confirm.\(cardID)")

                        Button {
                            _ = engine.discardTripDraft(cardID: cardID)
                        } label: {
                            Text(verbatim: LioCallLioCopy.discardTripDraftButton.text(language))
                                .font(.subheadline.weight(.medium))
                                .foregroundStyle(LioTheme.ink)
                                .padding(.horizontal, LioTheme.Spacing.md)
                                .frame(minHeight: 44)
                                .background(LioTheme.surfaceSunken, in: Capsule())
                        }
                        .buttonStyle(.plain)
                        .accessibilityIdentifier("lio.calllio.draft.discard.\(cardID)")
                    }
                    .padding(.top, LioTheme.Spacing.xs)
                }
            }
            .padding(LioTheme.Spacing.md)
            .frame(maxWidth: .infinity, alignment: .leading)
            .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
        }
    }
}

// MARK: - Stage 3: Cross-Tab Floating Breathing Capsule

/// Floating top breathing capsule persisting across Chat / Trips / Toolkit / Me tabs while a Call Lio session is minimized.
public struct LioCallLioFloatingCapsuleView: View {
    @Bindable public var engine: LioCallLioEngine
    public let language: LioLanguage
    public var onExpand: () -> Void

    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    public init(
        engine: LioCallLioEngine,
        language: LioLanguage,
        onExpand: @escaping () -> Void
    ) {
        self.engine = engine
        self.language = language
        self.onExpand = onExpand
    }

    public var body: some View {
        HStack(spacing: LioTheme.Spacing.xs) {
            Button {
                engine.expandFromCapsule()
                onExpand()
            } label: {
                HStack(spacing: LioTheme.Spacing.xs) {
                    LioPortrait(size: 30)
                        .accessibilityHidden(true)
                    Image(systemName: "waveform")
                        .font(.footnote.weight(.bold))
                        .foregroundStyle(LioTheme.jade)
                        .opacity(reduceMotion ? 1.0 : (0.65 + engine.audioLevel * 0.35))
                    VStack(alignment: .leading, spacing: 1) {
                        Text(verbatim: LioCallLioCopy.callLioTitle.text(language))
                            .font(.caption.weight(.bold))
                            .foregroundStyle(LioTheme.ink)
                            .lineLimit(1)
                        Text(verbatim: "\(engine.formattedElapsedDuration) · \(engine.formattedRemainingMinutes)")
                            .font(.caption2.weight(.semibold))
                            .monospacedDigit()
                            .foregroundStyle(LioTheme.inkSecondary)
                            .lineLimit(1)
                    }
                }
                .frame(minHeight: 44)
                .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .accessibilityHint(LioCallLioCopy.capsuleExpandHint.text(language))
            .accessibilityIdentifier("lio.calllio.capsule.expand")

            Spacer(minLength: LioTheme.Spacing.xxs)

            Button {
                engine.toggleMute()
            } label: {
                Image(systemName: engine.isMuted ? "mic.slash.fill" : "mic.fill")
                    .font(.footnote.weight(.semibold))
                    .foregroundStyle(engine.isMuted ? LioTheme.onVermilion : LioTheme.ink)
                    .frame(width: 44, height: 44)
                    .background(engine.isMuted ? LioTheme.ink : LioTheme.surfaceSunken, in: Circle())
            }
            .buttonStyle(.plain)
            .accessibilityLabel((engine.isMuted ? LioCallLioCopy.unmuteLabel : LioCallLioCopy.muteLabel).text(language))
            .accessibilityIdentifier("lio.calllio.capsule.mute")

            Button {
                Task { _ = await engine.endCall(reason: .userHangup) }
            } label: {
                Image(systemName: "phone.down.fill")
                    .font(.footnote.weight(.bold))
                    .foregroundStyle(LioTheme.onVermilion)
                    .frame(width: 44, height: 44)
                    .background(LioTheme.vermilion, in: Circle())
            }
            .buttonStyle(.plain)
            .accessibilityLabel(LioCallLioCopy.hangUpLabel.text(language))
            .accessibilityIdentifier("lio.calllio.capsule.hangup")
        }
        .padding(.horizontal, LioTheme.Spacing.sm)
        .padding(.vertical, LioTheme.Spacing.xxs)
        .lioCard(Capsule())
        .accessibilityIdentifier("lio.calllio.capsule")
    }
}

// MARK: - Post-Call Single Collapsible Call Summary Card (Dropped into Chat Stream)

/// Strictly ONE collapsible summary card settled into the Lio chat stream upon hangup:
/// displays call duration, confirmed trip updates, linked official cards, and expandable text transcript (0 raw audio).
public struct LioCallLioSummaryCardView: View {
    public let summary: LioCallLioSummaryRecord
    public let language: LioLanguage
    @State private var isTranscriptExpanded = false

    public init(summary: LioCallLioSummaryRecord, language: LioLanguage) {
        self.summary = summary
        self.language = language
    }

    public var body: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
            HStack(spacing: LioTheme.Spacing.xs) {
                Image(systemName: "waveform.circle.fill")
                    .font(.title3)
                    .foregroundStyle(LioTheme.vermilion)
                    .accessibilityHidden(true)
                VStack(alignment: .leading, spacing: 2) {
                    Text(verbatim: LioCallLioCopy.summaryCardTitle.text(language))
                        .font(.subheadline.weight(.bold))
                        .foregroundStyle(LioTheme.ink)
                    Text(verbatim: "\(summary.formattedDuration) · \(summary.track.label(language))")
                        .font(.caption)
                        .monospacedDigit()
                        .foregroundStyle(LioTheme.inkSecondary)
                }
                Spacer(minLength: LioTheme.Spacing.xs)
                Text(verbatim: LioCallLioCopy.privacyNoRawAudioBadge.text(language))
                    .font(.caption2.weight(.semibold))
                    .foregroundStyle(LioTheme.jade)
                    .padding(.horizontal, LioTheme.Spacing.xs)
                    .padding(.vertical, LioTheme.Spacing.xxs)
                    .background(LioTheme.surfaceSunken, in: Capsule())
            }

            if !summary.confirmedChanges.isEmpty {
                VStack(alignment: .leading, spacing: LioTheme.Spacing.xxs) {
                    Text(verbatim: LioCallLioCopy.summaryConfirmedChangesHeading.text(language))
                        .font(.caption.weight(.semibold))
                        .foregroundStyle(LioTheme.jade)
                    ForEach(summary.confirmedChanges, id: \.self) { change in
                        Text(verbatim: "• \(change)")
                            .font(.footnote)
                            .foregroundStyle(LioTheme.ink)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                }
            }

            if !summary.linkedOfficialCards.isEmpty {
                VStack(alignment: .leading, spacing: LioTheme.Spacing.xxs) {
                    Text(verbatim: LioCallLioCopy.summaryOfficialCardsHeading.text(language))
                        .font(.caption.weight(.semibold))
                        .foregroundStyle(LioTheme.porcelain)
                    ForEach(summary.linkedOfficialCards) { link in
                        if let url = link.url, LioCallLioCompliance.isSafeOfficialURL(url) {
                            Link(destination: url) {
                                Label(link.title, systemImage: "arrow.up.right.square")
                                    .font(.footnote.weight(.medium))
                                    .frame(minHeight: 44, alignment: .leading)
                            }
                            .lioExternalLink()
                        } else {
                            Text(verbatim: "• \(link.title)")
                                .font(.footnote)
                                .foregroundStyle(LioTheme.inkSecondary)
                        }
                    }
                }
            }

            DisclosureGroup(isExpanded: $isTranscriptExpanded) {
                VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                    if summary.transcriptLines.isEmpty {
                        Text(verbatim: LioCallLioCopy.summaryNoTranscript.text(language))
                            .font(.footnote)
                            .foregroundStyle(LioTheme.inkSecondary)
                    } else {
                        ForEach(summary.transcriptLines) { line in
                            let speaker = line.speakerIsUser ? LioCallLioCopy.speakerUserLabel.text(language) : "Lio"
                            Text(verbatim: "\(speaker): \(line.text)")
                                .font(.footnote)
                                .foregroundStyle(line.speakerIsUser ? LioTheme.inkSecondary : LioTheme.ink)
                                .fixedSize(horizontal: false, vertical: true)
                        }
                    }
                }
                .padding(.top, LioTheme.Spacing.xs)
            } label: {
                Text(verbatim: LioCallLioCopy.summaryTranscriptToggle.text(language))
                    .font(.footnote.weight(.semibold))
                    .foregroundStyle(LioTheme.porcelain)
                    .frame(maxWidth: .infinity, minHeight: 44, alignment: .leading)
            }
            .tint(LioTheme.porcelain)
            .accessibilityIdentifier("lio.calllio.summary.transcript")
        }
        .padding(LioTheme.Spacing.md)
        .frame(maxWidth: .infinity, alignment: .leading)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
        .accessibilityIdentifier("lio.calllio.summary.card")
    }
}

// MARK: - StoreKit 2 Consumable Voice Pack Top-Up Sheet (`g2c.voice.pack.30m` & `120m`)

public struct LioVoicePackTopUpSheet: View {
    public let language: LioLanguage
    @Bindable public var store: LioTripPassStore
    public var onCreditedSeconds: ((Int) -> Void)?
    @Environment(\.dismiss) private var dismiss

    public init(
        language: LioLanguage,
        store: LioTripPassStore = .shared,
        onCreditedSeconds: ((Int) -> Void)? = nil
    ) {
        self.language = language
        self.store = store
        self.onCreditedSeconds = onCreditedSeconds
    }

    public var body: some View {
        NavigationStack {
            ScrollView {
                VStack(alignment: .leading, spacing: LioTheme.Spacing.md) {
                    Text(verbatim: LioCallLioCopy.voicePackSectionSubtitle.text(language))
                        .font(.subheadline)
                        .foregroundStyle(LioTheme.inkSecondary)
                        .fixedSize(horizontal: false, vertical: true)

                    if !store.isAccountSyncConfigured {
                        Text(verbatim: LioCallLioCopy.signInRequiredToPurchaseVoicePack.text(language))
                            .font(.footnote.weight(.medium))
                            .foregroundStyle(LioTheme.gold)
                            .fixedSize(horizontal: false, vertical: true)
                            .padding(LioTheme.Spacing.sm)
                            .frame(maxWidth: .infinity, alignment: .leading)
                            .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous))
                            .accessibilityIdentifier("lio.calllio.voicepack.signin-required")
                    }

                    if let noticeText = store.noticeMessage(language) {
                        Text(verbatim: noticeText)
                            .font(.footnote)
                            .foregroundStyle(LioTheme.ink)
                            .padding(LioTheme.Spacing.sm)
                            .frame(maxWidth: .infinity, alignment: .leading)
                            .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous))
                    }

                    ForEach(LioSubscriptionPlans.voicePacks) { pack in
                        voicePackCard(pack)
                    }

                    HStack(spacing: LioTheme.Spacing.md) {
                        Link(
                            LioSubscriptionPlans.localize(
                                language,
                                en: "Terms of Use (EULA)",
                                zh: "使用条款（EULA）",
                                ja: "利用規約（EULA）",
                                ko: "이용약관 (EULA)",
                                fr: "Conditions d’utilisation",
                                es: "Términos de uso",
                                ru: "Условия использования",
                                de: "Nutzungsbedingungen (EULA)"
                            ),
                            destination: LioAppStoreReleaseFeature.termsURL
                        )
                        .font(.caption.weight(.semibold))
                        .lioExternalLink()

                        Link(
                            LioSubscriptionPlans.localize(
                                language,
                                en: "Privacy Policy",
                                zh: "隐私政策",
                                ja: "プライバシーポリシー",
                                ko: "개인정보 처리방침",
                                fr: "Politique de confidentialité",
                                es: "Política de privacidad",
                                ru: "Политика конфиденциальности",
                                de: "Datenschutzerklärung"
                            ),
                            destination: LioAppStoreReleaseFeature.privacyURL
                        )
                        .font(.caption.weight(.semibold))
                        .lioExternalLink()
                    }
                }
                .padding(LioTheme.Spacing.md)
            }
            .background(LioTheme.paper)
            .navigationTitle(LioCallLioCopy.voicePackSectionTitle.text(language))
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button(LioV4FocusCopy.closeTitle(language)) {
                        dismiss()
                    }
                    .frame(minWidth: 44, minHeight: 44)
                }
            }
            .task {
                store.startObservingTransactions()
                await store.loadCatalogAndEntitlements()
            }
        }
    }

    private func voicePackCard(_ pack: LioSubscriptionPlans.VoicePack) -> some View {
        let price = store.displayPrice(for: pack)
        let isPurchasing = store.purchasingProductID == pack.appleProductID
        let canPurchase = store.canPurchaseFromStoreKit && store.isAccountSyncConfigured
        return VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            HStack(alignment: .firstTextBaseline) {
                Text(verbatim: pack.localizedName(language))
                    .font(.headline)
                    .foregroundStyle(LioTheme.ink)
                Spacer(minLength: LioTheme.Spacing.xs)
                Text(verbatim: price)
                    .font(.title3.weight(.bold))
                    .monospacedDigit()
                    .foregroundStyle(LioTheme.ink)
            }
            Text(verbatim: pack.localizedSubtitle(language))
                .font(.footnote)
                .foregroundStyle(LioTheme.inkSecondary)
                .fixedSize(horizontal: false, vertical: true)
            Text(verbatim: pack.validityLabel(language))
                .font(.caption)
                .foregroundStyle(LioTheme.jade)

            Button {
                Task {
                    let before = store.creditedVoiceSecondsFromPacks
                    await store.purchaseVoicePack(pack)
                    let delta = store.creditedVoiceSecondsFromPacks - before
                    if delta > 0 {
                        onCreditedSeconds?(delta)
                    }
                }
            } label: {
                if isPurchasing {
                    ProgressView()
                        .frame(maxWidth: .infinity, minHeight: 44)
                } else {
                    Text(verbatim: "\(LioCallLioCopy.topUpMinutesButton.text(language)) · \(price)")
                        .font(.subheadline.weight(.semibold))
                        .foregroundStyle(LioTheme.onVermilion)
                        .frame(maxWidth: .infinity, minHeight: 44)
                        .background(canPurchase ? LioTheme.vermilion : LioTheme.inkSecondary, in: Capsule())
                }
            }
            .buttonStyle(.plain)
            .disabled(isPurchasing || !canPurchase)
            .accessibilityIdentifier("lio.calllio.voicepack.\(pack.id)")
        }
        .padding(LioTheme.Spacing.md)
        .frame(maxWidth: .infinity, alignment: .leading)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
    }
}
#endif
