#if os(iOS)
import SwiftUI
import UIKit

extension LioTaxiService {
    /// The pickup location behind the in-app choice (#1748); everything else is unchanged.
    @MainActor func requiringLocationConsent(_ consent: LioLocationConsent?) -> Self {
        guard let consent else { return self }
        return LioTaxiService(search: search, currentPickup: consent.gate(currentPickup), estimate: estimate,
                              rideLink: rideLink, openRideLink: openRideLink, openAppStore: openAppStore, driving: driving)
    }
}

extension LioTaxiEntry {
    @MainActor func requiringLocationConsent(_ consent: LioLocationConsent?) -> Self {
        LioTaxiEntry(service: service.requiringLocationConsent(consent), recentStore: recentStore, tripPlaces: tripPlaces)
    }
}

extension LioNearbyService {
    /// The current location behind the in-app choice (#1748); a missing choice reads as `.consentNeeded`.
    @MainActor func requiringLocationConsent(_ consent: LioLocationConsent?) -> Self {
        guard let consent else { return self }
        let read = consent.gate(currentLocation)
        return LioNearbyService(currentLocation: {
            do { return try await read() } catch is LioLocationConsentFailure { throw LioNearbyFailure.consentNeeded }
        }, search: search, reverse: reverse)
    }
}

/// The choice itself. Allowing records it for this account and then lets iOS ask for its own permission.
struct LioLocationConsentSheet: View {
    let language: LioLanguage
    let allow: () -> Void
    let decline: () -> Void
    @Environment(\.lioPrivacyPaths) private var privacyPaths

    var body: some View {
        NavigationStack {
            ScrollView {
                VStack(alignment: .leading, spacing: LioTheme.Spacing.md) {
                    Text(LioLocationConsentCopy.title(language))
                        .font(LioTheme.display(.title).bold())
                        .foregroundStyle(LioTheme.ink)
                        .accessibilityAddTraits(.isHeader)
                    ForEach(LioLocationConsentCopy.points(language, paths: privacyPaths)) { point in
                        HStack(alignment: .firstTextBaseline, spacing: LioTheme.Spacing.sm) {
                            Image(systemName: point.symbol)
                                .foregroundStyle(LioTheme.vermilion)
                                .frame(width: 24)
                                .accessibilityHidden(true)
                            VStack(alignment: .leading, spacing: LioTheme.Spacing.xxs) {
                                Text(point.title).font(.headline).foregroundStyle(LioTheme.ink)
                                Text(point.text).font(.body).foregroundStyle(LioTheme.inkSecondary)
                                    .fixedSize(horizontal: false, vertical: true)
                            }
                        }
                        .accessibilityElement(children: .combine)
                        .accessibilityIdentifier("lio.location-consent.\(point.id)")
                    }
                }
                .padding(LioTheme.Spacing.md)
            }
            .safeAreaInset(edge: .bottom, spacing: 0) {
                VStack(spacing: LioTheme.Spacing.xs) {
                    Button(action: allow) {
                        Text(LioLocationConsentCopy.allow(language)).frame(maxWidth: .infinity, minHeight: 44)
                    }
                    .buttonStyle(.borderedProminent)
                    .foregroundStyle(LioTheme.onVermilion)
                    .accessibilityIdentifier("lio.location-consent.allow")
                    Button(action: decline) {
                        Text(LioLocationConsentCopy.decline(language)).frame(maxWidth: .infinity, minHeight: 44)
                    }
                    .buttonStyle(.plain)
                    .foregroundStyle(LioTheme.inkSecondary)
                    .accessibilityIdentifier("lio.location-consent.decline")
                }
                .padding(LioTheme.Spacing.md)
                .background(LioTheme.paper)
            }
            .background(LioTheme.paper)
        }
        .tint(LioTheme.vermilion)
    }
}

/// "Use my location": opens the choice where the traveller is, and calls `allowed` once they allow it. Hidden when
/// the build does not ask for the in-app choice.
struct LioLocationConsentButton: View {
    let language: LioLanguage
    let allowed: () -> Void
    @Environment(\.lioLocationConsent) private var consent
    @State private var asking = false

    var body: some View {
        if let consent {
            Button { asking = true } label: {
                Label(LioLocationConsentCopy.useMyLocation(language), systemImage: "location")
                    .frame(minHeight: 44)
            }
            .buttonStyle(.bordered)
            .accessibilityIdentifier("lio.location.use")
            .sheet(isPresented: $asking) {
                LioLocationConsentSheet(language: language, allow: {
                    asking = false
                    if consent.allow() { allowed() }
                }, decline: { asking = false })
            }
        }
    }
}

/// Me → Location (#1748): whether location is on in the app, and the way to turn it off or on again.
struct LioLocationSettingsView: View {
    let language: LioLanguage
    let consent: LioLocationConsent

    var body: some View {
        List {
            Section {
                VStack(alignment: .leading, spacing: LioTheme.Spacing.xxs) {
                    Text(consent.withdrawalIssue == .notSaved ? language.text("Location stopped for this session", "本次使用已停止定位")
                                         : consent.allowed ? language.text("Location is on", "位置已开启")
                                         : language.text("Location is off", "位置已关闭"))
                        .font(.headline)
                    Text(LioLocationConsentCopy.settingsDetail(language, allowed: consent.allowed))
                        .font(.subheadline).foregroundStyle(LioTheme.inkSecondary)
                }
                .padding(.vertical, 4)
                .accessibilityElement(children: .combine)
                .accessibilityIdentifier("lio.location-settings.status")
                if let issue = consent.withdrawalIssue {
                    Text(issue == .notSaved
                         ? language.text("Your choice could not be saved. Turn off location in iOS Settings before closing the app, or retry here.",
                                         "未能保存关闭设置。请在退出前重试，或前往系统设置关闭定位。")
                         : language.text("Location is off. Retry to finish removing the saved permission.",
                                         "位置已关闭。请重试以清除之前保存的授权。"))
                    Button(language.text("Retry turning off location", "重试关闭位置")) { consent.withdraw() }
                        .accessibilityIdentifier("lio.location-settings.retry")
                } else if consent.allowed {
                    Button(role: .destructive) { consent.withdraw() } label: {
                        Text(language.text("Turn off location", "关闭位置")).frame(minHeight: 44)
                    }
                    .accessibilityIdentifier("lio.location-settings.off")
                } else {
                    LioLocationConsentButton(language: language) {}
                        .environment(\.lioLocationConsent, consent)
                }
            }
            .lioRow()
            Section {
                Button {
                    if let url = URL(string: UIApplication.openSettingsURLString) { UIApplication.shared.open(url) }
                } label: {
                    Text(language.text("Open iOS Settings", "打开系统设置")).frame(minHeight: 44)
                }
                .accessibilityIdentifier("lio.location-settings.system")
            } footer: {
                Text(language.text("iOS keeps its own location permission for Go2China; you can turn it off there too.",
                                   "系统对 Go2China 另有位置权限，也可以在那里关闭。"))
            }
            .lioRow()
        }
        .lioPage()
        .navigationTitle(language.text("Location", "位置"))
    }
}
#endif
