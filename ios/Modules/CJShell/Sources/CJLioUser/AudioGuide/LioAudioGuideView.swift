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

    public init(
        language: LioLanguage,
        engine: LioAudioGuideEngine? = nil,
        entitlement: any LioAudioGuideEntitlementProviding = LioAudioGuideEntitlementGate(isAudioGuideUnlocked: false)
    ) {
        self.language = language
        if let engine {
            self.engineSource = .external(engine)
        } else {
            self.engineSource = .owned(entitlement)
        }
    }

    public var body: some View {
        switch engineSource {
        case .external(let engine):
            LioAudioGuideContentView(language: language, engine: engine)
        case .owned(let entitlement):
            LioAudioGuideOwnedHost(language: language, entitlement: entitlement)
        }
    }
}

private struct LioAudioGuideOwnedHost: View {
    let language: LioLanguage
    @State private var ownedEngine: LioAudioGuideEngine

    init(language: LioLanguage, entitlement: any LioAudioGuideEntitlementProviding) {
        self.language = language
        _ownedEngine = State(initialValue: LioAudioGuideEngine(entitlement: entitlement))
    }

    var body: some View {
        LioAudioGuideContentView(language: language, engine: ownedEngine)
    }
}

private struct LioAudioGuideContentView: View {
    let language: LioLanguage
    let engine: LioAudioGuideEngine
    @State private var isScriptExpanded = true

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.md) {
                headerBanner
                citySelector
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
        .navigationTitle(LioAudioGuideData.screenTitle.text(language))
        .navigationBarTitleDisplayMode(.inline)
        .lioHidesTabBar()
        .onAppear {
            engine.updateLanguage(language)
        }
        .onChange(of: language) { _, next in
            engine.updateLanguage(next)
        }
        .onDisappear {
            engine.tearDownLiveResources()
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
                ForEach(LioAudioGuideCity.allCases) { city in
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
                    Text(verbatim: stop.script.text(language))
                        .font(.body)
                        .foregroundStyle(LioTheme.ink)
                        .multilineTextAlignment(.leading)
                        .fixedSize(horizontal: false, vertical: true)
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
    private func geofenceRadiusBadge(for stop: LioAudioGuideStop) -> some View {
        if stop.geofenceEnabled {
            Text(verbatim: LioAudioGuideData.geofenceRadiusLabel(meters: Int(stop.triggerRadiusMeters), language: language))
                .font(.caption)
                .foregroundStyle(LioTheme.porcelain)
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
}
#endif
