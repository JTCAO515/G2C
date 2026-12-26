#if os(iOS)
import SwiftUI

public struct LioEmergencySupportButton: View {
    private let language: LioLanguage
    private let standalone: Bool
    private let action: () -> Void

    /// The Ask Lio header's 48pt clear-glass circle, with "SOS" inside a thin red ring (2026-12-07 design).
    private let headerCircle: Bool

    public init(language: LioLanguage, standalone: Bool = true, action: @escaping () -> Void) {
        self.language = language
        self.standalone = standalone
        self.headerCircle = false
        self.action = action
    }

    init(language: LioLanguage, headerCircle: Bool, action: @escaping () -> Void) {
        self.language = language
        self.standalone = true
        self.headerCircle = headerCircle
        self.action = action
    }

    public var body: some View {
        Group {
            if headerCircle {
                circledButton.lioFloatingSurface(Circle(), interactive: true, style: .clear)
            } else if standalone {
                button.lioFloatingSurface(Circle(), interactive: true)
            } else {
                button
            }
        }
    }

    private var circledButton: some View {
        Button(action: action) {
            Image(systemName: "sos.circle")
                .font(.system(size: 22, weight: .regular))
                .foregroundStyle(LioGlassPalette.sos)
                .frame(width: LioGlassMetrics.headerCircle, height: LioGlassMetrics.headerCircle)
                .contentShape(Circle())
        }
        .buttonStyle(.plain)
        .accessibilityLabel(language.text("Emergency help", "紧急求助"))
        .accessibilityIdentifier("lio.support.sos")
    }

    private var button: some View {
        Button(action: action) {
            Image(systemName: "sos.circle")
                .font(.body.weight(.semibold))
                .dynamicTypeSize(...DynamicTypeSize.xxxLarge)
                .foregroundStyle(LioTheme.danger)
                .frame(width: 44, height: 44)
                .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .accessibilityLabel(language.text("Emergency help", "紧急求助"))
        .accessibilityIdentifier("lio.support.sos")
    }
}

public struct LioEmergencySupportSheet: View {
    private let language: LioLanguage
    private let draftStorage: LocalSupportDraftStorage?
    @Environment(\.dismiss) private var dismiss
    @State private var showsOfflineCard = false

    public init(language: LioLanguage, draftStorage: LocalSupportDraftStorage? = nil) {
        self.language = language
        self.draftStorage = draftStorage
    }

    public var body: some View {
        NavigationStack {
            LioLocalSupportView(language: language, compactEmergencyCards: true)
                .environment(\.lioLocalSupportDraft, draftStorage)
                .toolbar {
                    ToolbarItem(placement: .cancellationAction) {
                        Button(action: { dismiss() }) {
                            Image(systemName: "xmark")
                                .frame(minWidth: 44, minHeight: 44)
                                .contentShape(Rectangle())
                        }
                        .buttonStyle(.plain)
                        .accessibilityLabel(language.text("Close", "关闭"))
                    }
                    ToolbarItem(placement: .topBarTrailing) {
                        Button {
                            showsOfflineCard = true
                        } label: {
                            Label(LioV4FocusCopy.emergencyTitle(language), systemImage: "bolt.shield")
                                .font(.footnote.weight(.semibold))
                                .foregroundStyle(LioTheme.vermilion)
                                .frame(minHeight: 44)
                        }
                        .buttonStyle(.plain)
                        .accessibilityIdentifier("lio.v4.emergency.offline")
                    }
                }
        }
        .sheet(isPresented: $showsOfflineCard) {
            LioV4OfflineEmergencyCardView(language: language)
        }
    }
}
public extension View {
    func lioEmergencySupportFallback(language: LioLanguage, enabled: Bool,
                                     draftStorage: LocalSupportDraftStorage? = nil) -> some View {
        modifier(LioEmergencySupportFallback(language: language, enabled: enabled, draftStorage: draftStorage))
    }
}

private struct LioEmergencySupportFallback: ViewModifier {
    let language: LioLanguage
    let enabled: Bool
    let draftStorage: LocalSupportDraftStorage?
    @State private var showSupport = false

    func body(content: Content) -> some View {
        content
            .overlayPreferenceValue(LioSplashChromeKey.self, alignment: .topTrailing) { chrome in
                // Not there while the sign-in splash plays (SPEC §9); then it fades in with the page.
                ZStack {
                    if enabled && !chrome.hidden {
                        LioEmergencySupportButton(language: language) { showSupport = true }
                            .padding(16)
                            .transition(.opacity)
                    }
                }
                .animation(.easeOut(duration: chrome.reveal), value: chrome.hidden)
            }
            .sheet(isPresented: $showSupport) {
                LioEmergencySupportSheet(language: language, draftStorage: draftStorage)
            }
    }
}
#endif
