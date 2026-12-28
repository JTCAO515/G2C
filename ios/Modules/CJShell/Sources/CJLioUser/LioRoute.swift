import CJMessageHTTP
import Foundation
import Observation

extension LioRoadbook {
    var isSavedTemplate: Bool {
        source == .saved && id.hasPrefix("saved." + LioPlanSummary.templatePrefix)
    }

    enum SelectionAccess { case current, archive, expired }

    /// Session or page loss hides the page. A withdrawn route may only be read
    /// through the existing offline archive check, never used for a taxi.
    @MainActor func selectionAccess(opened: LioTaxiTripPlaces.SelectedScope?,
                                    current: LioTaxiTripPlaces.SelectedScope?,
                                    saved: LioSavedPlansModel?,
                                    canvasStore: LioTripCanvasStore? = nil) -> SelectionAccess {
        guard source == .saved, !isSavedTemplate else { return .current }
        guard let opened else { return current == nil ? .current : .expired }
        guard opened.generation == current?.generation, opened.session == current?.session,
              opened.storeID == current?.storeID, let saved, saved.storeID == opened.storeID,
              saved.available, !saved.unreadable, let plans = opened.project(saved) else { return .expired }
        return plans.contains { plan in
            guard plan.source == .chat else { return false }
            if LioRoadbook(savedPlan: plan).route == route { return true }
            if let canvas = try? canvasStore?.canvas(for: plan.tripID),
               LioRoadbook(savedPlan: plan, canvas: canvas).route == route { return true }
            return false
        } ? .current : .archive
    }
}

/// Where to go in the app, with parameters (#1724): a registered tool and the values its page starts from, such
/// as `transport` with `from` and `to`. Routes come from chat answers, the trip home and links, so they are checked
/// here once: the tool must be registered, and only the parameters its entry declares are kept.
struct LioRoute: Hashable, Sendable, Identifiable {
    static let scheme = "go2china"
    static let maximumParameters = 8
    static let maximumKeyLength = 32
    static let maximumValueLength = 200
    /// Characters are counted as the user sees them, so a long run of combining marks passes the length check;
    /// the byte bound catches it (server buttons and links reach routes, #1727).
    static let maximumValueBytes = 800

    let tool: LioTool
    let parameters: [String: String]

    // A saved stop is an in-memory navigation choice. Links and server parameters cannot create one.
    private struct TaxiOrigin: Hashable, Sendable {
        let id = UUID()
        let reference: LioTaxiTripPlaces.Reference
        static func == (lhs: Self, rhs: Self) -> Bool { lhs.id == rhs.id }
        func hash(into hasher: inout Hasher) { hasher.combine(id) }
    }

    private var taxiOrigin: TaxiOrigin?
    var taxiReference: LioTaxiTripPlaces.Reference? { taxiOrigin?.reference }

    @MainActor func fromRoadbook(_ book: LioRoadbook, stopID: String, saved: LioSavedPlansModel?,
                                 candidates: [LioTaxiPlace],
                                 selectedScope: LioTaxiTripPlaces.SelectedScope? = nil,
                                 canvasStore: LioTripCanvasStore? = nil) -> Self? {
        guard tool == .taxi, book.source == .saved else { return self }
        let template = book.isSavedTemplate
        // An old page must keep the scope captured when that page was created.
        let chatScope = template ? nil : selectedScope
        if !template && chatScope == nil { return self }
        guard let saved, let storeID = saved.storeID, let target = LioTaxiPlace(route: self) else { return nil }
        let plans = chatScope?.plans(saved) ?? saved.plans
        guard let plan = plans.first(where: { candidate in
                  guard candidate.source == (template ? .template : .chat) else { return false }
                  if LioRoadbook(savedPlan: candidate).route == book.route { return true }
                  if let canvas = try? canvasStore?.canvas(for: candidate.tripID),
                     LioRoadbook(savedPlan: candidate, canvas: canvas).route == book.route {
                      return true
                  }
                  return false
              }),
              let reference = LioTaxiTripPlaces.reference(for: target, in: candidates, matching: { key in
                  key.localStore == storeID && key.tripID == plan.tripID && key.version == plan.tripVersion
                      && key.item == .stop(stopID) && key.selection == chatScope?.generation
                      && (template || key.session == chatScope?.session)
              }) else { return nil }
        var route = self
        route.taxiOrigin = TaxiOrigin(reference: reference)
        return route
    }

    var id: Self { self }

    subscript(key: String) -> String? { parameters[key] }

    /// A route to a registered tool, or nil. Keys the tool does not take, empty values and values longer than
    /// `maximumValueLength` are dropped; values are trimmed.
    init?(tool: LioTool, parameters: [String: String] = [:], entries: [LioToolEntry] = LioToolRegistry.entries) {
        guard let entry = LioToolRegistry.entry(for: tool, in: entries) else { return nil }
        var kept: [String: String] = [:]
        for key in parameters.keys.sorted() where entry.parameters.contains(key) && key.count <= Self.maximumKeyLength {
            guard kept.count < Self.maximumParameters, let raw = parameters[key] else { break }
            let value = raw.trimmingCharacters(in: .whitespacesAndNewlines)
            guard !value.isEmpty, value.count <= Self.maximumValueLength, value.utf8.count <= Self.maximumValueBytes,
                  !value.unicodeScalars.contains(where: { CharacterSet.controlCharacters.contains($0) }) else { continue }
            kept[key] = value
        }
        self.tool = tool
        self.parameters = kept
    }

    /// `go2china://tool/<tool>?<key>=<value>…`, or nil for any other link. A repeated key keeps its first value.
    init?(url: URL, entries: [LioToolEntry] = LioToolRegistry.entries) {
        guard let components = URLComponents(url: url, resolvingAgainstBaseURL: false),
              components.scheme?.lowercased() == Self.scheme, components.host?.lowercased() == "tool",
              components.user == nil, components.password == nil, components.port == nil, components.fragment == nil
        else { return nil }
        let path = components.path.split(separator: "/", omittingEmptySubsequences: true)
        guard path.count == 1 else { return nil }
        var parameters: [String: String] = [:]
        for item in components.queryItems ?? [] where parameters[item.name] == nil {
            if let value = item.value { parameters[item.name] = value }
        }
        self.init(tool: LioTool(String(path[0])), parameters: parameters, entries: entries)
    }

    /// The link form of this route, as `init(url:)` reads it.
    var url: URL? {
        var components = URLComponents()
        components.scheme = Self.scheme
        components.host = "tool"
        components.path = "/" + tool.rawValue
        if !parameters.isEmpty {
            components.queryItems = parameters.keys.sorted().map { URLQueryItem(name: $0, value: parameters[$0]) }
        }
        return components.url
    }
}

/// The four tabs (#1724). The tab container shows them; `LioRouter` says which one is selected.
public enum LioTab: Hashable, Sendable {
    case chat, trips, tools, me

    /// #1723: the journey snapshot feeds the trip list and the tools' place candidates alike, so either tab
    /// opening first must read it; chat and Me read nothing.
    var readsJourney: Bool { self == .trips || self == .tools }

    /// Debug builds accept an explicit initial tab for local screenshots.
    static func initial(arguments: [String] = ProcessInfo.processInfo.arguments,
                        defaultTab: @autoclosure () -> LioTab = .chat) -> LioTab {
        #if DEBUG
        if let index = arguments.firstIndex(of: "--lio-initial-tab"), index + 1 < arguments.count {
            switch arguments[index + 1] {
            case "chat": return .chat
            case "trips": return .trips
            case "tools": return .tools
            case "memory", "me": return .me
            default: break
            }
        }
        #endif
        return defaultTab()
    }
}

/// The selected tab and the Tools tab's open pages (#1724). Chat, the trip home and links open tools through
/// `open(_:)`, so none of them needs to know how the Tools tab is built.
@MainActor @Observable
final class LioRouter {
    var tab: LioTab {
        didSet {
            if tab != .tools { toolOrigin = nil }
        }
    }
    private var toolOrigin: LioTab?
    /// Pages open in the Tools tab, first page first.
    var toolsPath: [LioRoute] = [] {
        didSet {
            // Nested pages pop within Tools. Only closing the last page ends a temporary visit.
            if toolsPath.isEmpty, let toolOrigin { tab = toolOrigin }
        }
    }

    /// Tapping Tools again asks for its root, even when another tab opened the current page.
    func reselect(_ selected: LioTab) {
        if selected == .tools { toolOrigin = nil }
    }

    /// False when this build hides the Tools tab; then no route opens.
    let toolsShown: Bool
    /// #2010: "My memory" was asked for (from a trip canvas's label); Me opens it, takes the request and clears it.
    var memoryRequest: MemoryRequest?
    /// P01: "View in Want to go" was tapped after saving a place; Trips opens Full Plan and scrolls to Want to go.
    var tripsWishlistRequest: UUID?

    struct MemoryRequest: Equatable, Identifiable {
        let id = UUID()
        /// The memory item to show; nil opens the list.
        let itemID: String?
    }

    init(tab: LioTab = .initial(), toolsShown: Bool) {
        self.tab = toolsShown || tab != .tools ? tab : .chat
        self.toolsShown = toolsShown
    }

    /// Shows the route's page in the Tools tab, on top of the tool list. False when the Tools tab is hidden.
    @discardableResult
    func open(_ route: LioRoute) -> Bool {
        show(route, returningTo: tab == .chat || tab == .trips ? tab : nil)
    }

    /// Jumps directly to Trips → Full Plan → Want to go (P01).
    func openTripsWishlist() {
        toolOrigin = nil
        toolsPath = []
        tripsWishlistRequest = UUID()
        tab = .trips
    }

    private func show(_ route: LioRoute, returningTo origin: LioTab?) -> Bool {
        guard toolsShown else { return false }
        toolOrigin = origin
        toolsPath = [route]
        tab = .tools
        return true
    }

    /// Shows "My memory" in the Me tab, at one item when it is still saved (#2010). An id that is not a memory item's
    /// form opens the list. The page that opens decides whether the item is still there; the list is the fallback.
    func openMemory(itemID: String? = nil) {
        memoryRequest = MemoryRequest(itemID: itemID.flatMap { LioTimelineWire.validMemoryItemID($0) ? $0 : nil })
        tab = .me
    }

    /// Opens a `go2china://tool/…` link. False for any other link or a tool that is not registered.
    @discardableResult
    func open(url: URL) -> Bool {
        guard let route = LioRoute(url: url) else { return false }
        return show(route, returningTo: nil)
    }
}
