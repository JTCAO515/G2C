import Foundation
import SwiftUI

/// Folders inside the signed-in account's message directory that Lio features keep on this device.
/// Account cleanup removes them with the account's other message files.
public enum LioAccountFolders {
    /// Roadbook offline copies (`LioRoadbookStore`): one JSON file per roadbook, named by a SHA-256 hex digest.
    public static let roadbookDirectoryName = LioRoadbookStore.directoryName

    public static func roadbooks(inMessageDirectory directory: URL) -> URL {
        LioRoadbookStore.storageDirectory(inMessageDirectory: directory)
    }

    /// The stay hotel for Back to Hotel (`LioReturnHotelStore`, #1573): one fixed file name.
    public static let returnHotelDirectoryName = LioReturnHotelStore.directoryName

    /// Details typed on the show cards (`LioShowCardDetailsStore`, #1572): one fixed file name.
    public static let showCardDetailsDirectoryName = LioShowCardDetailsStore.directoryName

    /// On-device My Cards wallet (`LioMyCardsStore`): one fixed file name. Sign-out keeps the file in the
    /// account's isolated folder; account deletion and invalid-session cleanup erase it (`LioMyCardsCleanup`,
    /// Plan A in `docs/privacy/on-device-cleanup.md`).
    public static let myCardsDirectoryName = LioMyCardsStore.directoryName

    /// On-device Payment Readiness checklist (`LioPaymentReadinessState`): dedicated per-account directory
    /// outside `roadbooks/` so `LioRoadbookCleanup` and `LioPaymentReadinessCleanup` stay strictly isolated.
    public static let paymentReadinessDirectoryName = "payment-readiness"
    public static let paymentReadinessFileName = "payment-readiness.json"

    public static func paymentReadiness(inMessageDirectory directory: URL) -> URL {
        directory.appendingPathComponent(paymentReadinessDirectoryName, isDirectory: true)
    }

    /// On-device Visa Stay Countdown (`LioVisaStayCountdownStore`): dedicated per-account directory
    /// outside `roadbooks/` so `LioRoadbookCleanup` and `LioVisaStayCountdownCleanup` stay strictly isolated.
    public static let visaStayCountdownDirectoryName = LioVisaStayCountdownStore.directoryName
    public static let visaStayCountdownFileName = LioVisaStayCountdownStore.fileName

    public static func visaStayCountdown(inMessageDirectory directory: URL) -> URL {
        LioVisaStayCountdownStore.storageDirectory(inMessageDirectory: directory)
    }

    /// On-device `G2C Living` long-term state (`LioLivingStore`, Build 112-B / #B04): dedicated per-account directory
    /// outside `roadbooks/` so `LioLivingCleanup` leaves the account message folder completely empty on deletion.
    public static let livingDirectoryName = LioLivingStore.directoryName
    public static let livingFileName = LioLivingStore.fileName

    public static func living(inMessageDirectory directory: URL) -> URL {
        LioLivingStore.storageDirectory(inMessageDirectory: directory)
    }

    /// The only file names a roadbook folder may hold; anything else keeps cleanup incomplete.
    public static func isRoadbookFileName(_ name: String) -> Bool {
        // Bytes, not characters: a hex letter followed by a combining mark must not pass.
        let bytes = Array(name.utf8)
        guard bytes.count == 69, bytes.suffix(5).elementsEqual(".json".utf8) else { return false }
        return bytes.prefix(64).allSatisfy { (0x30...0x39).contains($0) || (0x61...0x66).contains($0) }
    }
}

private struct LioMessageDirectoryKey: EnvironmentKey { static let defaultValue: URL? = nil }
private struct LioRoadbookDirectoryKey: EnvironmentKey { static let defaultValue: URL? = nil }
private struct LioSavedPlansKey: EnvironmentKey { static let defaultValue: LioSavedPlansModel? = nil }

extension EnvironmentValues {
    /// The signed-in account's isolated message folder (parent of feature subdirectories such as `roadbooks/`,
    /// `payment-readiness/`, and `visa-stay-countdown/`); nil when no account folder is available.
    var lioMessageDirectory: URL? {
        get { self[LioMessageDirectoryKey.self] }
        set { self[LioMessageDirectoryKey.self] = newValue }
    }
    /// The account's roadbook folder for the Tools tab; nil when no account folder is available.
    var lioRoadbookDirectory: URL? {
        get { self[LioRoadbookDirectoryKey.self] }
        set { self[LioRoadbookDirectoryKey.self] = newValue }
    }
    /// Plans saved from the chat (#1453) for the current account; nil when saving is unavailable.
    var lioSavedPlans: LioSavedPlansModel? {
        get { self[LioSavedPlansKey.self] }
        set { self[LioSavedPlansKey.self] = newValue }
    }
}
