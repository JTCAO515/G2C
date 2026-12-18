import Foundation

public struct LioRedesignFlags: Sendable {
    public enum Flag: String, CaseIterable, Sendable {
        case launch = "G2CRDLaunchEnabled"
        case wake = "G2CRDWakeEnabled"
        case eyes = "G2CRDEyesEnabled"
        case seal = "G2CRDSealEnabled"
        case unroll = "G2CRDUnrollEnabled"
        case chatHome = "G2CRDChatHomeEnabled"
        case questionCards = "G2CRDQuestionCardsEnabled"
        case placeImages = "G2CRDPlaceImagesEnabled"
        case tripHome = "G2CRDTripHomeEnabled"
        case landingTab = "G2CRDLandingTabEnabled"
        case toolsGroups = "G2CRDToolsGroupsEnabled"
        case askLio = "G2CRDAskLioEnabled"
        case showCard = "G2CRDShowCardEnabled"
        case passport = "G2CRDPassportEnabled"
        case share = "G2CRDShareEnabled"
        case recap = "G2CRDRecapEnabled"
        case naming = "G2CRDNamingEnabled"
        case lionStates = "G2CRDLionStatesEnabled"
        case shareLion = "G2CRDShareLionEnabled"
        /// The invitation card becomes a postcard (stamp, message and signature choices). Off by default.
        case postcard = "G2CRDPostcardEnabled"
        /// #2711: a cold launch with any trip on this device (before it too) opens the trip tab.
        case landingTrip = "G2CRDLandingTripEnabled"
        case tripMapSheet = "G2CRDTripMapSheetEnabled"
        /// #2691: the "today" map card on the trip home.
        case todayMap = "G2CRDTodayMapEnabled"
        /// Illustrated Metro city cards (one picture per city id). Off by default; the line drawing stays.
        case metroTiles = "G2CRDMetroTilesEnabled"
        /// JT 2026-12-18 (#3432): the new chat home without its Eat/Go/See/Stay row. Off by default.
        case noHomePills = "G2CRDNoHomePillsEnabled"
        /// #3444: the Ask Lio portrait plays the Lio clip that matches the conversation. Off by default; off keeps the
        /// still head.
        case motionPortrait = "G2CRDMotionPortraitEnabled"
    }

    public static let current = LioRedesignFlags(info: Bundle.main.infoDictionary ?? [:])

    private let enabled: Set<Flag>

    public init(info: [String: Any]) {
        enabled = Set(Flag.allCases.filter { info[$0.rawValue] as? String == "YES" })
    }

    public subscript(flag: Flag) -> Bool {
        enabled.contains(flag)
    }
}

extension LioRedesignFlags {
    /// Whether the new chat home shows its Eat/Go/See/Stay row (#2328). `noHomePills` removes the row and its space;
    /// the lion then keeps its default pose, because only that row changes it.
    var showsChatHomeShortcuts: Bool { !self[.noHomePills] }
}
