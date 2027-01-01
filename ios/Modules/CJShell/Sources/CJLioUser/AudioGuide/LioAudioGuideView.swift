#if os(iOS)
import SwiftUI

/// Build 113-E (`#2969`): Native 8-language offline GPS City Audio Guide view.
///
/// Design & Compliance invariants:
/// - Strict 8-language UI (`en/zh/fr/ja/ru/es/ko/de`), zero binary `.text(en, zh)`.
/// - Uses `LioTheme` semantic tokens exclusively (`>= 4.5:1` WCAG contrast in Light & Dark, zero numeric radii).
/// - All touch targets `>= 44x44pt` with full AX5 Dynamic Type wrapping (`fixedSize(horizontal: false, vertical: true)` + `ViewThatFits`).
/// - Prominent ADR-0018 official-only / zero-commission ticketing notice linking strictly to compliance-checked official portals.
/// - Zero unconfigured fake StoreKit SKUs and zero Apple 3.1.1 Web steering.
public struct LioAudioGuideView: View {
    private enum EngineSource {
        case external(LioAudioGuideEngine)
        case owned(any LioAudioGuideEntitlementProviding)
    }

    public let language: LioLanguage
    private let engineSource: EngineSource
    private let initialCity: LioAudioGuideCity?
    private let callLioEnabled: Bool
    private let onAskLioInterrupt: (@MainActor (LioCallLioAudioGuideContext, @escaping @MainActor () -> Void) -> Void)?

    public init(
        language: LioLanguage,
        engine: LioAudioGuideEngine? = nil,
        initialCity: LioAudioGuideCity? = nil,
        entitlement: any LioAudioGuideEntitlementProviding = LioAudioGuideEntitlementGate(isAudioGuideUnlocked: false),
        callLioEnabled: Bool = LioCallLioFeature.isEnabledInBuild,
        onAskLioInterrupt: (@MainActor (LioCallLioAudioGuideContext, @escaping @MainActor () -> Void) -> Void)? = nil
    ) {
        self.language = language
        self.initialCity = initialCity
        self.callLioEnabled = callLioEnabled
        self.onAskLioInterrupt = onAskLioInterrupt
        if let engine {
            self.engineSource = .external(engine)
        } else {
            self.engineSource = .owned(entitlement)
        }
    }

    public var body: some View {
        switch engineSource {
        case .external(let engine):
            LioAudioGuideContentView(
                language: language,
                engine: engine,
                callLioEnabled: callLioEnabled,
                onAskLioInterrupt: onAskLioInterrupt
            )
        case .owned(let entitlement):
            LioAudioGuideOwnedHost(
                language: language,
                initialCity: initialCity,
                entitlement: entitlement,
                callLioEnabled: callLioEnabled,
                onAskLioInterrupt: onAskLioInterrupt
            )
        }
    }
}

private struct LioAudioGuideOwnedHost: View {
    let language: LioLanguage
    let callLioEnabled: Bool
    let onAskLioInterrupt: (@MainActor (LioCallLioAudioGuideContext, @escaping @MainActor () -> Void) -> Void)?
    @State private var ownedEngine: LioAudioGuideEngine

    init(
        language: LioLanguage,
        initialCity: LioAudioGuideCity?,
        entitlement: any LioAudioGuideEntitlementProviding,
        callLioEnabled: Bool,
        onAskLioInterrupt: (@MainActor (LioCallLioAudioGuideContext, @escaping @MainActor () -> Void) -> Void)?
    ) {
        self.language = language
        self.callLioEnabled = callLioEnabled
        self.onAskLioInterrupt = onAskLioInterrupt
        _ownedEngine = State(
            initialValue: LioAudioGuideEngine(
                initialCity: initialCity,
                loadDeepToursSynchronously: false,
                entitlement: entitlement
            )
        )
    }

    var body: some View {
        LioAudioGuideContentView(
            language: language,
            engine: ownedEngine,
            callLioEnabled: callLioEnabled,
            onAskLioInterrupt: onAskLioInterrupt
        )
    }
}

private struct LioAudioGuideContentView: View {
    let language: LioLanguage
    let engine: LioAudioGuideEngine
    let callLioEnabled: Bool
    let onAskLioInterrupt: (@MainActor (LioCallLioAudioGuideContext, @escaping @MainActor () -> Void) -> Void)?
    @Environment(\.lioCallLioLauncher) private var callLioLauncher
    @Environment(\.scenePhase) private var scenePhase
    @State private var isScriptExpanded = true
    @State private var standaloneCallEngine: LioCallLioEngine?
    @State private var showsStandaloneSOS = false

    private var showsAskLioBar: Bool {
        callLioEnabled || onAskLioInterrupt != nil
    }

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.md) {
                headerBanner
                citySelector
                if !engine.deepTourPacks.isEmpty {
                    catalogModeSelector
                }
                packSelector
                playerCard
                chaptersCard
                officialTicketBanner(for: engine.activePack)
                privacyBanner
            }
            .padding(LioTheme.Spacing.md)
        }
        .background(LioTheme.paper)
        .foregroundStyle(LioTheme.ink)
        .safeAreaInset(edge: .bottom, spacing: 0) {
            if showsAskLioBar {
                askLioInterruptBar
            }
        }
        .fullScreenCover(isPresented: Binding(
            get: { standaloneCallEngine != nil },
            set: { if !$0 { dismissStandaloneCall() } }
        )) {
            if let callEngine = standaloneCallEngine {
                LioCallLioStageView(
                    engine: callEngine,
                    language: language,
                    supportsMinimizeToCapsule: false,
                    onOpenSOS: { showsStandaloneSOS = true },
                    onCloseView: { dismissStandaloneCall() }
                )
                .sheet(isPresented: $showsStandaloneSOS) {
                    LioV4OfflineEmergencyCardView(language: language)
                }
            }
        }
        .navigationTitle(LioAudioGuideData.screenTitle.text(language))
        .navigationBarTitleDisplayMode(.inline)
        .lioHidesTabBar()
        .onAppear {
            engine.updateLanguage(language)
        }
        .task {
            await engine.loadBundledDeepToursIfNeeded()
        }
        .onChange(of: language) { _, next in
            engine.updateLanguage(next)
        }
        .onChange(of: scenePhase) { _, next in
            standaloneCallEngine?.handleScenePhaseChange(isActive: next == .active)
        }
        .onDisappear {
            if engine.shouldTearDownOnDisappear(hasStandaloneCallSession: standaloneCallEngine != nil) {
                engine.tearDownLiveResources()
            }
        }
    }

    // MARK: - Header & City Selector

    private var headerBanner: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            HStack(alignment: .top, spacing: LioTheme.Spacing.xs) {
                Image(systemName: "headphones")
                    .font(.headline)
                    .foregroundStyle(LioTheme.vermilion)
                    .accessibilityHidden(true)
                Text(verbatim: LioAudioGuideData.offlineVoiceTag.text(language))
                    .font(.caption.weight(.semibold))
                    .foregroundStyle(LioTheme.jade)
                    .multilineTextAlignment(.leading)
                    .fixedSize(horizontal: false, vertical: true)
                    .padding(.horizontal, LioTheme.Spacing.xs)
                    .padding(.vertical, LioTheme.Spacing.xxs)
                    .background(LioTheme.surfaceSunken, in: Capsule())
            }
            Text(verbatim: LioAudioGuideData.screenSubtitle.text(language))
                .font(.subheadline)
                .foregroundStyle(LioTheme.inkSecondary)
                .fixedSize(horizontal: false, vertical: true)
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }

    private var citySelector: some View {
        ScrollView(.horizontal, showsIndicators: false) {
            HStack(spacing: LioTheme.Spacing.xs) {
                ForEach(engine.availableCities) { city in
                    let isSelected = engine.selectedCity == city
                    Button {
                        engine.selectCity(city)
                    } label: {
                        Text(verbatim: city.title(language))
                            .font(.subheadline.weight(isSelected ? .semibold : .medium))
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
                    .buttonStyle(.plain)
                    .accessibilityAddTraits(isSelected ? .isSelected : [])
                    .accessibilityIdentifier("lio.audioguide.city.\(city.rawValue)")
                }
            }
        }
    }

    private var catalogModeSelector: some View {
        HStack(spacing: LioTheme.Spacing.xs) {
            catalogModeButton(
                mode: .flagship,
                title: LioAudioGuideData.flagshipSectionLabel.text(language),
                identifier: "lio.audioguide.mode.flagship"
            )
            catalogModeButton(
                mode: .deepTours,
                title: LioAudioGuideData.deepToursSectionLabel.text(language),
                identifier: "lio.audioguide.mode.deepTours"
            )
        }
    }

    private func catalogModeButton(
        mode: LioAudioGuideEngine.CatalogMode,
        title: String,
        identifier: String
    ) -> some View {
        let isSelected = engine.catalogMode == mode
        return Button {
            engine.selectCatalogMode(mode)
        } label: {
            Text(verbatim: title)
                .font(.footnote.weight(isSelected ? .semibold : .medium))
                .foregroundStyle(isSelected ? LioTheme.onVermilion : LioTheme.ink)
                .multilineTextAlignment(.center)
                .fixedSize(horizontal: false, vertical: true)
                .padding(.horizontal, LioTheme.Spacing.sm)
                .padding(.vertical, LioTheme.Spacing.xs)
                .frame(maxWidth: .infinity, minHeight: 44)
                .background(
                    isSelected ? LioTheme.vermilion : LioTheme.surface,
                    in: RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous)
                )
                .overlay {
                    if !isSelected {
                        RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous)
                            .stroke(LioTheme.hairline, lineWidth: LioTheme.outlineWidth)
                    }
                }
        }
        .buttonStyle(.plain)
        .accessibilityAddTraits(isSelected ? .isSelected : [])
        .accessibilityIdentifier(identifier)
    }

    // MARK: - Landmark Pack Selector

    private var packSelector: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            ForEach(engine.cityPacks) { pack in
                let isSelected = pack.id == engine.activePack.id
                let countText = LioAudioGuideData.chaptersCountLabel(pack.stops.count, language: language)
                Button {
                    engine.selectPack(pack.id)
                } label: {
                    VStack(alignment: .leading, spacing: LioTheme.Spacing.xxs) {
                        ViewThatFits(in: .horizontal) {
                            HStack(alignment: .firstTextBaseline, spacing: LioTheme.Spacing.xs) {
                                Text(verbatim: pack.venueName.text(language))
                                    .font(.headline)
                                    .foregroundStyle(LioTheme.ink)
                                    .multilineTextAlignment(.leading)
                                    .fixedSize(horizontal: false, vertical: true)
                                Spacer(minLength: LioTheme.Spacing.xs)
                                Text(verbatim: countText)
                                    .font(.caption.weight(.semibold))
                                    .foregroundStyle(isSelected ? LioTheme.vermilion : LioTheme.inkSecondary)
                                    .fixedSize(horizontal: false, vertical: true)
                            }
                            VStack(alignment: .leading, spacing: LioTheme.Spacing.xxs) {
                                Text(verbatim: pack.venueName.text(language))
                                    .font(.headline)
                                    .foregroundStyle(LioTheme.ink)
                                    .multilineTextAlignment(.leading)
                                    .fixedSize(horizontal: false, vertical: true)
                                Text(verbatim: countText)
                                    .font(.caption.weight(.semibold))
                                    .foregroundStyle(isSelected ? LioTheme.vermilion : LioTheme.inkSecondary)
                                    .fixedSize(horizontal: false, vertical: true)
                            }
                        }
                        if pack.kind == .deepTour {
                            ViewThatFits(in: .horizontal) {
                                HStack(spacing: LioTheme.Spacing.xs) {
                                    deepTourMetadataLabels(for: pack)
                                }
                                VStack(alignment: .leading, spacing: LioTheme.Spacing.xxs) {
                                    deepTourMetadataLabels(for: pack)
                                }
                            }
                        }
                        Text(verbatim: pack.subtitle.text(language))
                            .font(.footnote)
                            .foregroundStyle(LioTheme.inkSecondary)
                            .multilineTextAlignment(.leading)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                    .padding(LioTheme.Spacing.md)
                    .frame(maxWidth: .infinity, minHeight: 44, alignment: .leading)
                    .background(LioTheme.surface, in: RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
                    .overlay {
                        RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous)
                            .stroke(
                                isSelected ? LioTheme.vermilion : LioTheme.hairline,
                                lineWidth: isSelected ? 2 : LioTheme.outlineWidth
                            )
                    }
                }
                .buttonStyle(.plain)
                .accessibilityAddTraits(isSelected ? .isSelected : [])
                .accessibilityIdentifier("lio.audioguide.pack.\(pack.id)")
            }
        }
    }

    // MARK: - Offline Voice Player & Geofence Controls

    private var playerCard: some View {
        let stop = engine.activeStop
        let accessible = engine.isStopAccessible(stop)

        return VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
            ViewThatFits(in: .horizontal) {
                HStack(spacing: LioTheme.Spacing.xs) {
                    statusBadge(for: stop, accessible: accessible)
                    durationBadge(for: stop)
                    Spacer(minLength: 0)
                    geofenceRadiusBadge(for: stop)
                }
                VStack(alignment: .leading, spacing: LioTheme.Spacing.xxs) {
                    HStack(spacing: LioTheme.Spacing.xs) {
                        statusBadge(for: stop, accessible: accessible)
                        durationBadge(for: stop)
                    }
                    geofenceRadiusBadge(for: stop)
                }
            }

            Text(verbatim: stop.title.text(language))
                .font(.title3.weight(.bold))
                .foregroundStyle(LioTheme.ink)
                .multilineTextAlignment(.leading)
                .fixedSize(horizontal: false, vertical: true)

            Text(verbatim: stop.summary.text(language))
                .font(.subheadline)
                .foregroundStyle(LioTheme.inkSecondary)
                .multilineTextAlignment(.leading)
                .fixedSize(horizontal: false, vertical: true)

            if stop.usesEnglishScriptFallback(for: language) {
                HStack(alignment: .top, spacing: LioTheme.Spacing.xs) {
                    Image(systemName: "globe")
                        .foregroundStyle(LioTheme.porcelain)
                        .accessibilityHidden(true)
                    Text(verbatim: LioAudioGuideData.bilingualScriptFallbackNotice.text(language))
                        .font(.caption)
                        .foregroundStyle(LioTheme.inkSecondary)
                        .fixedSize(horizontal: false, vertical: true)
                }
                .padding(LioTheme.Spacing.xs)
                .frame(maxWidth: .infinity, alignment: .leading)
                .background(LioTheme.surfaceSunken, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous))
            }

            if let cue = stop.walkingCue {
                VStack(alignment: .leading, spacing: LioTheme.Spacing.xxs) {
                    Text(verbatim: LioAudioGuideData.walkingCueHeading.text(language))
                        .font(.caption.weight(.semibold))
                        .foregroundStyle(LioTheme.porcelain)
                    Text(verbatim: cue.text(language))
                        .font(.footnote)
                        .foregroundStyle(LioTheme.ink)
                        .fixedSize(horizontal: false, vertical: true)
                }
                .padding(LioTheme.Spacing.sm)
                .frame(maxWidth: .infinity, alignment: .leading)
                .background(LioTheme.surfaceSunken, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous))
            }

            if let notice = engine.noticeCopy {
                HStack(alignment: .top, spacing: LioTheme.Spacing.xs) {
                    Image(systemName: notice == LioAudioGuideData.locationPermissionDeniedNotice ? "location.slash.fill" : "lock.circle.fill")
                        .foregroundStyle(LioTheme.gold)
                        .accessibilityHidden(true)
                    Text(verbatim: notice.text(language))
                        .font(.footnote)
                        .foregroundStyle(LioTheme.ink)
                        .fixedSize(horizontal: false, vertical: true)
                }
                .padding(LioTheme.Spacing.sm)
                .frame(maxWidth: .infinity, alignment: .leading)
                .background(LioTheme.surfaceSunken, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous))
            }

            playbackControlsBar(accessible: accessible)

            Divider()
                .overlay(LioTheme.hairline)

            Toggle(isOn: Binding(
                get: { engine.isGeofenceArmed },
                set: { engine.setGeofenceArmed($0, language: language) }
            )) {
                VStack(alignment: .leading, spacing: LioTheme.Spacing.xxs) {
                    Text(verbatim: LioAudioGuideData.geofenceToggleLabel.text(language))
                        .font(.subheadline.weight(.medium))
                        .foregroundStyle(LioTheme.ink)
                        .fixedSize(horizontal: false, vertical: true)
                    if let eval = engine.lastGeofenceEvaluation {
                        Text(verbatim: LioAudioGuideData.geofenceStatusLabel(eval.status).text(language))
                            .font(.caption)
                            .foregroundStyle(LioTheme.jade)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                }
            }
            .tint(LioTheme.vermilion)
            .frame(minHeight: 44)
            .accessibilityIdentifier("lio.audioguide.geofence.toggle")

            if accessible {
                DisclosureGroup(isExpanded: $isScriptExpanded) {
                    VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
                        Text(verbatim: stop.script.text(stop.resolvedScriptLanguage(for: language)))
                            .font(.body)
                            .foregroundStyle(LioTheme.ink)
                            .multilineTextAlignment(.leading)
                            .fixedSize(horizontal: false, vertical: true)
                        if let insider = stop.insiderStory?.text(language) ?? stop.insiderStoryEN, !insider.isEmpty {
                            curatorialNoteCard(
                                heading: LioAudioGuideData.insiderStoryHeading.text(language),
                                bodyText: insider
                            )
                        }
                        if let family = stop.familyKidHook?.text(language) ?? stop.familyKidHookEN, !family.isEmpty {
                            curatorialNoteCard(
                                heading: LioAudioGuideData.familyHookHeading.text(language),
                                bodyText: family
                            )
                        }
                        if let photo = stop.photoSpotTip?.text(language) ?? stop.photoSpotTipEN, !photo.isEmpty {
                            curatorialNoteCard(
                                heading: LioAudioGuideData.photoTipHeading.text(language),
                                bodyText: photo
                            )
                        }
                    }
                    .padding(.top, LioTheme.Spacing.xs)
                } label: {
                    Text(verbatim: LioAudioGuideData.transcriptHeading.text(language))
                        .font(.subheadline.weight(.semibold))
                        .foregroundStyle(LioTheme.ink)
                        .multilineTextAlignment(.leading)
                        .fixedSize(horizontal: false, vertical: true)
                        .frame(maxWidth: .infinity, minHeight: 44, alignment: .leading)
                }
                .tint(LioTheme.porcelain)
            }
        }
        .padding(LioTheme.Spacing.md)
        .frame(maxWidth: .infinity, alignment: .leading)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
    }

    private func playbackControlsBar(accessible: Bool) -> some View {
        let isPlaying = engine.playbackState == .playing

        return ViewThatFits(in: .horizontal) {
            HStack(spacing: LioTheme.Spacing.xs) {
                previousButton
                playPauseButton(isPlaying: isPlaying, accessible: accessible)
                nextButton
                stopButton
                Spacer(minLength: 0)
                speedButton
            }
            VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                HStack(spacing: LioTheme.Spacing.xs) {
                    previousButton
                    playPauseButton(isPlaying: isPlaying, accessible: accessible)
                    nextButton
                }
                HStack(spacing: LioTheme.Spacing.xs) {
                    stopButton
                    speedButton
                }
            }
            VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                playPauseButton(isPlaying: isPlaying, accessible: accessible)
                HStack(spacing: LioTheme.Spacing.xs) {
                    previousButton
                    nextButton
                    stopButton
                    speedButton
                }
            }
        }
    }

    private var previousButton: some View {
        Button {
            _ = engine.previousStop(language: language)
        } label: {
            Image(systemName: "backward.end.fill")
                .font(.body.weight(.semibold))
                .foregroundStyle(engine.canGoPrevious ? LioTheme.ink : LioTheme.inkSecondary)
                .frame(minWidth: 44, minHeight: 44)
                .background(LioTheme.surfaceSunken, in: Capsule())
        }
        .buttonStyle(.plain)
        .disabled(!engine.canGoPrevious)
        .accessibilityLabel(LioAudioGuideData.previousChapterLabel.text(language))
        .accessibilityIdentifier("lio.audioguide.previous")
    }

    private func playPauseButton(isPlaying: Bool, accessible: Bool) -> some View {
        Button {
            engine.togglePlayPause(language: language)
        } label: {
            HStack(spacing: LioTheme.Spacing.xs) {
                Image(systemName: isPlaying ? "pause.fill" : "play.fill")
                    .accessibilityHidden(true)
                Text(verbatim: (isPlaying ? LioAudioGuideData.pauseLabel : LioAudioGuideData.playLabel).text(language))
                    .font(.subheadline.weight(.semibold))
                    .fixedSize(horizontal: false, vertical: true)
                    .minimumScaleFactor(0.85)
            }
            .foregroundStyle(LioTheme.onVermilion)
            .padding(.horizontal, LioTheme.Spacing.md)
            .padding(.vertical, LioTheme.Spacing.xs)
            .frame(minWidth: 44, minHeight: 44)
            .background(accessible ? LioTheme.vermilion : LioTheme.inkSecondary, in: Capsule())
        }
        .buttonStyle(.plain)
        .accessibilityIdentifier("lio.audioguide.playpause")
    }

    private var nextButton: some View {
        Button {
            _ = engine.nextStop(language: language)
        } label: {
            Image(systemName: "forward.end.fill")
                .font(.body.weight(.semibold))
                .foregroundStyle(engine.canGoNext ? LioTheme.ink : LioTheme.inkSecondary)
                .frame(minWidth: 44, minHeight: 44)
                .background(LioTheme.surfaceSunken, in: Capsule())
        }
        .buttonStyle(.plain)
        .disabled(!engine.canGoNext)
        .accessibilityLabel(LioAudioGuideData.nextChapterLabel.text(language))
        .accessibilityIdentifier("lio.audioguide.next")
    }

    private var stopButton: some View {
        Button {
            engine.stop()
        } label: {
            Image(systemName: "stop.fill")
                .font(.body.weight(.semibold))
                .foregroundStyle(LioTheme.ink)
                .frame(minWidth: 44, minHeight: 44)
                .background(LioTheme.surfaceSunken, in: Capsule())
        }
        .buttonStyle(.plain)
        .accessibilityLabel(LioAudioGuideData.stopLabel.text(language))
        .accessibilityIdentifier("lio.audioguide.stop")
    }

    private var speedButton: some View {
        Button {
            engine.cyclePlaybackRate(language: language)
        } label: {
            Text(verbatim: engine.playbackRate.displayLabel)
                .font(.subheadline.weight(.semibold))
                .monospacedDigit()
                .foregroundStyle(LioTheme.porcelain)
                .padding(.horizontal, LioTheme.Spacing.sm)
                .frame(minWidth: 44, minHeight: 44)
                .background(LioTheme.surfaceSunken, in: Capsule())
        }
        .buttonStyle(.plain)
        .accessibilityLabel("\(LioAudioGuideData.speedLabel.text(language)) \(engine.playbackRate.displayLabel)")
        .accessibilityIdentifier("lio.audioguide.speed")
    }

    private func statusBadge(for stop: LioAudioGuideStop, accessible: Bool) -> some View {
        let label = stop.isPreview
            ? LioAudioGuideData.previewBadgeLabel.text(language)
            : (accessible ? LioAudioGuideData.unlockedBadgeLabel.text(language) : LioAudioGuideData.lockedBadgeLabel.text(language))
        let color = stop.isPreview || accessible ? LioTheme.jade : LioTheme.gold
        return Text(verbatim: label)
            .font(.caption.weight(.semibold))
            .foregroundStyle(color)
            .fixedSize(horizontal: false, vertical: true)
            .padding(.horizontal, LioTheme.Spacing.xs)
            .padding(.vertical, LioTheme.Spacing.xxs)
            .background(LioTheme.surfaceSunken, in: Capsule())
    }

    private func durationBadge(for stop: LioAudioGuideStop) -> some View {
        Text(verbatim: LioAudioGuideEngine.formatDuration(stop.durationSeconds))
            .font(.caption.weight(.medium))
            .monospacedDigit()
            .foregroundStyle(LioTheme.inkSecondary)
    }

    @ViewBuilder
    private func deepTourMetadataLabels(for pack: LioAudioGuidePack) -> some View {
        if pack.isOfficialOnlyVenue {
            Text(verbatim: LioAudioGuideData.officialOnlyVenueBadge.text(language))
                .font(.caption2.weight(.semibold))
                .foregroundStyle(LioTheme.porcelain)
                .multilineTextAlignment(.leading)
                .fixedSize(horizontal: false, vertical: true)
                .padding(.horizontal, LioTheme.Spacing.xs)
                .padding(.vertical, LioTheme.Spacing.xxs)
                .background(LioTheme.surfaceSunken, in: Capsule())
        }
        if let mode = pack.mobilityMode {
            Text(verbatim: mode.label(language))
                .font(.caption2.weight(.medium))
                .foregroundStyle(LioTheme.jade)
                .fixedSize(horizontal: false, vertical: true)
        }
        if let difficulty = pack.difficulty {
            Text(verbatim: difficulty.label(language))
                .font(.caption2)
                .foregroundStyle(LioTheme.inkSecondary)
                .fixedSize(horizontal: false, vertical: true)
        }
    }

    private func curatorialNoteCard(heading: String, bodyText: String) -> some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xxs) {
            Text(verbatim: heading)
                .font(.caption.weight(.semibold))
                .foregroundStyle(LioTheme.jade)
            Text(verbatim: bodyText)
                .font(.footnote)
                .foregroundStyle(LioTheme.inkSecondary)
                .multilineTextAlignment(.leading)
                .fixedSize(horizontal: false, vertical: true)
        }
        .padding(LioTheme.Spacing.sm)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(LioTheme.surfaceSunken, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous))
    }

    @ViewBuilder
    private func geofenceRadiusBadge(for stop: LioAudioGuideStop) -> some View {
        if stop.geofenceEnabled {
            Text(verbatim: LioAudioGuideData.geofenceRadiusLabel(meters: Int(stop.triggerRadiusMeters), language: language))
                .font(.caption)
                .foregroundStyle(LioTheme.porcelain)
                .fixedSize(horizontal: false, vertical: true)
                .minimumScaleFactor(0.85)
        } else if engine.activePack.kind == .deepTour {
            Text(verbatim: LioAudioGuideData.manualTapToPlayLabel.text(language))
                .font(.caption)
                .foregroundStyle(LioTheme.inkSecondary)
                .fixedSize(horizontal: false, vertical: true)
                .minimumScaleFactor(0.85)
        }
    }

    // MARK: - Chapters List

    private var chaptersCard: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            Text(verbatim: LioAudioGuideData.chaptersHeading.text(language))
                .font(.headline)
                .foregroundStyle(LioTheme.ink)
                .padding(.bottom, LioTheme.Spacing.xxs)

            ForEach(engine.activePack.stops) { stop in
                let isCurrent = stop.id == engine.activeStop.id
                let accessible = engine.isStopAccessible(stop)
                let durationText = LioAudioGuideEngine.formatDuration(stop.durationSeconds)
                Button {
                    if accessible {
                        _ = engine.play(stop: stop, in: engine.activePack, language: language)
                    } else {
                        engine.selectStop(stop.id)
                    }
                } label: {
                    HStack(alignment: .top, spacing: LioTheme.Spacing.sm) {
                        Image(systemName: isCurrent && engine.playbackState == .playing
                              ? "waveform.circle.fill"
                              : (accessible ? "play.circle" : "lock.circle"))
                            .font(.title3)
                            .foregroundStyle(isCurrent ? LioTheme.vermilion : (accessible ? LioTheme.jade : LioTheme.gold))
                            .accessibilityHidden(true)
                        VStack(alignment: .leading, spacing: LioTheme.Spacing.xxs) {
                            ViewThatFits(in: .horizontal) {
                                HStack(alignment: .firstTextBaseline, spacing: LioTheme.Spacing.xs) {
                                    Text(verbatim: "\(stop.order). \(stop.title.text(language))")
                                        .font(.subheadline.weight(.semibold))
                                        .foregroundStyle(LioTheme.ink)
                                        .multilineTextAlignment(.leading)
                                        .fixedSize(horizontal: false, vertical: true)
                                    Spacer(minLength: LioTheme.Spacing.xs)
                                    Text(verbatim: durationText)
                                        .font(.caption)
                                        .monospacedDigit()
                                        .foregroundStyle(LioTheme.inkSecondary)
                                }
                                VStack(alignment: .leading, spacing: LioTheme.Spacing.xxs) {
                                    Text(verbatim: "\(stop.order). \(stop.title.text(language))")
                                        .font(.subheadline.weight(.semibold))
                                        .foregroundStyle(LioTheme.ink)
                                        .multilineTextAlignment(.leading)
                                        .fixedSize(horizontal: false, vertical: true)
                                    Text(verbatim: durationText)
                                        .font(.caption)
                                        .monospacedDigit()
                                        .foregroundStyle(LioTheme.inkSecondary)
                                }
                            }
                            Text(verbatim: stop.summary.text(language))
                                .font(.footnote)
                                .foregroundStyle(LioTheme.inkSecondary)
                                .multilineTextAlignment(.leading)
                                .fixedSize(horizontal: false, vertical: true)
                        }
                    }
                    .padding(LioTheme.Spacing.sm)
                    .frame(maxWidth: .infinity, minHeight: 44, alignment: .leading)
                    .background(
                        isCurrent ? LioTheme.surfaceSunken : LioTheme.surface,
                        in: RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous)
                    )
                }
                .buttonStyle(.plain)
                .accessibilityAddTraits(isCurrent ? .isSelected : [])
                .accessibilityIdentifier("lio.audioguide.stop.\(stop.id)")
            }
        }
        .padding(LioTheme.Spacing.md)
        .frame(maxWidth: .infinity, alignment: .leading)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
    }

    // MARK: - ADR-0018 Official-Only Ticket Notice & Privacy Footer

    private func officialTicketBanner(for pack: LioAudioGuidePack) -> some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            HStack(alignment: .top, spacing: LioTheme.Spacing.xs) {
                Image(systemName: "checkmark.seal.fill")
                    .foregroundStyle(LioTheme.porcelain)
                    .accessibilityHidden(true)
                Text(verbatim: LioAudioGuideData.independentNoticeTitle.text(language))
                    .font(.subheadline.weight(.semibold))
                    .foregroundStyle(LioTheme.ink)
                    .fixedSize(horizontal: false, vertical: true)
            }
            Text(verbatim: LioAudioGuideData.independentNoticeBody.text(language))
                .font(.footnote)
                .foregroundStyle(LioTheme.inkSecondary)
                .fixedSize(horizontal: false, vertical: true)
            Text(verbatim: pack.officialBookingNote.text(language))
                .font(.footnote)
                .foregroundStyle(LioTheme.ink)
                .fixedSize(horizontal: false, vertical: true)
            if LioAudioGuideCompliance.isOfficialTicketURLCompliant(pack.officialTicketURL) {
                Link(destination: pack.officialTicketURL) {
                    HStack(spacing: LioTheme.Spacing.xs) {
                        Image(systemName: "arrow.up.right.square")
                            .accessibilityHidden(true)
                        Text(verbatim: "\(LioAudioGuideData.officialChannelActionLabel.text(language)): \(pack.officialChannelName.text(language))")
                            .font(.footnote.weight(.semibold))
                            .multilineTextAlignment(.leading)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                    .frame(maxWidth: .infinity, minHeight: 44, alignment: .leading)
                }
                .lioExternalLink()
                .accessibilityIdentifier("lio.audioguide.official.link")
            }
        }
        .padding(LioTheme.Spacing.md)
        .frame(maxWidth: .infinity, alignment: .leading)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
    }

    private var privacyBanner: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xxs) {
            HStack(spacing: LioTheme.Spacing.xs) {
                Image(systemName: "location.slash")
                    .foregroundStyle(LioTheme.jade)
                    .accessibilityHidden(true)
                Text(verbatim: LioAudioGuideData.privacyBadgeTitle.text(language))
                    .font(.footnote.weight(.semibold))
                    .foregroundStyle(LioTheme.ink)
                    .fixedSize(horizontal: false, vertical: true)
            }
            Text(verbatim: LioAudioGuideData.privacyBadgeDetail.text(language))
                .font(.caption)
                .foregroundStyle(LioTheme.inkSecondary)
                .fixedSize(horizontal: false, vertical: true)
        }
        .padding(LioTheme.Spacing.sm)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(LioTheme.surfaceSunken, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous))
    }

    // MARK: - Persistent Bottom "Ask Lio" Interrupt Entry (Pause Guide -> Call Lio -> Auto-Resume)

    private var askLioInterruptBar: some View {
        VStack(spacing: 0) {
            Divider().overlay(LioTheme.hairline)
            Button {
                triggerAskLioInterrupt()
            } label: {
                HStack(spacing: LioTheme.Spacing.sm) {
                    Image(systemName: "waveform.circle.fill")
                        .font(.title2)
                        .foregroundStyle(LioTheme.onVermilion)
                        .accessibilityHidden(true)
                    VStack(alignment: .leading, spacing: 2) {
                        Text(verbatim: LioAudioGuideData.askLioInterruptLabel.text(language))
                            .font(.subheadline.weight(.bold))
                            .foregroundStyle(LioTheme.onVermilion)
                        Text(verbatim: LioAudioGuideData.askLioInterruptSubtitle.text(language))
                            .font(.caption)
                            .foregroundStyle(LioTheme.onVermilion.opacity(0.9))
                            .lineLimit(2)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                    Spacer(minLength: LioTheme.Spacing.xs)
                    Image(systemName: "chevron.right")
                        .font(.footnote.weight(.bold))
                        .foregroundStyle(LioTheme.onVermilion)
                        .accessibilityHidden(true)
                }
                .padding(.horizontal, LioTheme.Spacing.md)
                .padding(.vertical, LioTheme.Spacing.sm)
                .frame(maxWidth: .infinity, minHeight: 52, alignment: .leading)
                .background(LioTheme.vermilion, in: RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
            }
            .buttonStyle(.plain)
            .padding(.horizontal, LioTheme.Spacing.md)
            .padding(.vertical, LioTheme.Spacing.xs)
            .background(LioTheme.paper)
            .accessibilityIdentifier("lio.audioguide.ask-lio")
        }
    }

    private func dismissStandaloneCall() {
        guard let active = standaloneCallEngine else { return }
        standaloneCallEngine = nil
        showsStandaloneSOS = false
        if active.isCallActive {
            Task {
                _ = await active.endCall(reason: .userHangup)
            }
        }
    }

    private func triggerAskLioInterrupt() {
        let context = engine.prepareCallLioInterrupt(language: language)
        let resumeHandler: @MainActor () -> Void = {
            _ = engine.resumeAfterCallLioIfNeeded()
        }
        if let onAskLioInterrupt {
            onAskLioInterrupt(context, resumeHandler)
        } else if let callLioLauncher {
            callLioLauncher(audioGuideContext: context, onResumeAudioGuide: resumeHandler)
        } else {
            let localEngine = LioCallLioEngine()
            localEngine.bindVoicePackCredits(store: .shared)
            localEngine.handleScenePhaseChange(isActive: scenePhase == .active)
            standaloneCallEngine = localEngine
            Task {
                await localEngine.startCall(
                    language: language,
                    audioGuideContext: context,
                    onResumeAudioGuide: resumeHandler
                )
            }
        }
    }
}
#endif
