import Foundation
import Observation
import CJAPI
import CJMemoryClient
import CJMessageHTTP

public enum TypedMemoryScopeChoice: Sendable { case longTerm,selectedTravel }
public struct TypedMemoryManualOption: Identifiable {
    public let id = UUID()
    public let label: String
    let subject: String
    let slot: String
    let kind: Components.Schemas.MemoryManualSaveCommand.kindPayload
    let scope: TypedMemoryScopeChoice
    public init(label: String,subject: String,slot: String,kind: Components.Schemas.MemoryManualSaveCommand.kindPayload,scope: TypedMemoryScopeChoice) {
        self.label = label;self.subject = subject;self.slot = slot;self.kind = kind;self.scope = scope
    }
}
public struct TypedMemorySurface: Equatable, Sendable {
    fileprivate let owner: UUID
    fileprivate let epoch: UUID
}
@MainActor public struct TypedMemorySaveWork {
    fileprivate let surface: TypedMemorySurface
    fileprivate let command: TypedMemoryCommand
    fileprivate let travel: CapturedTravelSelection?
    /// Exact reviewed command data; exposing it confers no construction or dispatch authority.
    public var original: TypedMemoryCommand { command }
}
@MainActor public struct TypedMemoryManagementWork {
    fileprivate let surface: TypedMemorySurface
    fileprivate let read: TypedMemoryRead
    public let operation: TypedMemoryOperation
    public let text: String?
    fileprivate let travel: CapturedTravelSelection?
    fileprivate let travelValue: MemoryTravelSelection?
    public var originalItem: TypedMemoryItem { read.item }
    public var selectedTravel: MemoryTravelSelection? { travelValue }
}
public enum TypedMemoryManagementState {
    case ready,working,unknown,notObserved,rejected,needsOriginalQuery
    case historical(Components.Schemas.MemoryManagementReceiptV2)
    case legacy(MemoryManagementResult)
}
public enum LegacyMemoryRecoveryState { case unconfigured,requiresQuery,reconciled,unavailable }
public enum MemoryItemLocalCleanupState { case notChecked, clearing, complete, unknown }
public enum MemoryOriginalReference: Equatable,Sendable {
    case save(String),legacySave(String),management(String),legacyManagement(String)
}

/// One typed consumer, one canonical account binding and explicit travel model.
/// Surfaces retire read/dispatch authority; immutable original receipts remain
/// separate from current item state. A late surface exit cannot retire its successor.
@MainActor @Observable public final class TypedMemoryContainerHost {
    public let id = UUID()
    private let shell: ShellState
    private let generation: ShellGeneration
    private let client: TypedMemoryClient
    private let legacy: MemoryClient?
    private let binding: MemoryBinding
    private let currentBinding: @MainActor () -> MemoryBinding?
    private let configuredOptions: [TypedMemoryManualOption]
    private let travel: TravelSelectionModel
    private let pageSize: Int
    private let erasureClient: MemoryErasureClient?
    private let itemCleanup: MemoryItemLocalCleanup?
    private let erasureModel: MemoryErasurePresentation?
    // The card may observe a completed clear only after another detail has replaced the presentation.
    enum ClearReceipt { case waiting(Data), confirmed(Data) }
    var clearReceipt: ClearReceipt?
    private var localCleanupValue: MemoryItemLocalCleanupState = .notChecked
    private var localCleanupAction: Data?
    public var localCleanupState: MemoryItemLocalCleanupState {
        guard current, localCleanupAction == erasureModel?.original.map({ Data($0.actionID.utf8) }) else { return .notChecked }
        return localCleanupValue
    }
    private var active = true
    @ObservationIgnored private var invalidating = false
    @ObservationIgnored private var publishing = false
    @ObservationIgnored private var epoch = UUID()
    @ObservationIgnored private var working = false
    @ObservationIgnored private var page: TypedMemoryCursor?
    @ObservationIgnored private var itemValues: MemoryLoad<[TypedMemoryRead]> = .unconfigured
    @ObservationIgnored private var detailValue: MemoryLoad<TypedMemoryRead?> = .unconfigured
    @ObservationIgnored private var originalValues: MemoryLoad<[TypedMemoryCommand]> = .unconfigured
    @ObservationIgnored private var managementOriginalValues: MemoryLoad<[TypedMemoryManagementPending]> = .unconfigured
    @ObservationIgnored private var legacyOriginalValues: MemoryLoad<[MemoryPending]> = .unconfigured
    @ObservationIgnored private var legacyManagementOriginalValues: MemoryLoad<[MemoryManagementPending]> = .unconfigured
    @ObservationIgnored private var legacyRecoveryValue: LegacyMemoryRecoveryState = .unconfigured
    @ObservationIgnored private var originalReferenceValue: MemoryOriginalReference?
    @ObservationIgnored private var saveValue: MemorySaveState = .ready
    @ObservationIgnored private var managementValue: TypedMemoryManagementState = .ready
    private var visibleEpoch: UUID?

    public init(shell: ShellState,client: TypedMemoryClient,binding: MemoryBinding,pageSize: Int,
                options: [TypedMemoryManualOption],travel: TravelSelectionModel,legacy: MemoryClient? = nil,
                currentBinding: @escaping @MainActor () -> MemoryBinding?, erasureClient: MemoryErasureClient? = nil,
                itemCleanup: MemoryItemLocalCleanup? = nil) throws {
        self.shell = shell;generation = shell.generation;self.client = client;self.binding = binding
        self.pageSize = pageSize;configuredOptions = options;self.travel = travel;self.legacy = legacy;self.currentBinding = currentBinding
        self.erasureClient = erasureClient; self.itemCleanup = itemCleanup
        erasureModel = erasureClient.map { MemoryErasurePresentation(client: $0) }
        let predecessor = shell.typedMemoryContainerHost
        guard (1...100).contains(pageSize),current,shell.typedMemoryContainerHost === predecessor else { throw MemoryFailure.staleBinding }
        predecessor?.invalidate()
        guard current,shell.typedMemoryContainerHost === predecessor else { throw MemoryFailure.staleBinding }
        shell.typedMemoryContainerHost = self
        erasureModel?.replace(binding: binding)
    }
    func belongs(to shell: ShellState) -> Bool { self.shell === shell }
    private var current: Bool {
        guard active,!invalidating,shell.generation == generation,!shell.messageBindingBlocked else { return false }
        let observed = currentBinding()
        return observed == binding && active && !invalidating && shell.generation == generation && !shell.messageBindingBlocked
    }
    private var presented: Bool {
        let token = epoch
        return visibleEpoch == token && current && epoch == token && visibleEpoch == token
    }
    public var isConfigured: Bool { current }
    public var busy: Bool { presented && working }
    public var options: [TypedMemoryManualOption] { current ? configuredOptions : [] }
    public var travelSelection: TravelSelectionModel? { current ? travel : nil }
    public var items: MemoryLoad<[TypedMemoryRead]> { presented ? itemValues : .unconfigured }
    public var detail: MemoryLoad<TypedMemoryRead?> { presented ? detailValue : .unconfigured }
    public var originals: MemoryLoad<[TypedMemoryCommand]> { presented ? originalValues : .unconfigured }
    public var managementOriginals: MemoryLoad<[TypedMemoryManagementPending]> { presented ? managementOriginalValues : .unconfigured }
    public var legacyOriginals: MemoryLoad<[MemoryPending]> { presented ? legacyOriginalValues : .unconfigured }
    public var legacyManagementOriginals: MemoryLoad<[MemoryManagementPending]> { presented ? legacyManagementOriginalValues : .unconfigured }
    public var legacyRecoveryState: LegacyMemoryRecoveryState { presented ? legacyRecoveryValue : .unconfigured }
    public var originalReference: MemoryOriginalReference? { presented ? originalReferenceValue : nil }
    public var saveState: MemorySaveState { presented ? saveValue : .unconfigured }
    public var managementState: TypedMemoryManagementState { presented ? managementValue : .unknown }
    public var hasMore: Bool { presented && !working && page != nil }
    public var erasurePresentation: MemoryErasurePresentation? { current ? erasureModel : nil }
    public func prepareErasure(surface: TypedMemorySurface?) throws {
        guard let surface, owns(surface), !working, presented,
              case .loaded(let value) = detailValue, let read = value,
              let erasureClient, let erasureModel else { throw MemoryFailure.staleBinding }
        let entry = try erasureClient.capture(read: read, reader: client, binding: binding)
        guard owns(surface), !working else { throw MemoryFailure.staleBinding }
        if case .waiting(let action) = clearReceipt, erasureModel.progressIsCurrent,
           let progress = erasureModel.progress, progress.onlineComplete, Data(progress.actionID.utf8) == action {
            clearReceipt = .confirmed(action)
        }
        erasureModel.replace(binding: binding, entry: entry)
        guard owns(surface) else { erasureModel.replace(binding: nil); throw MemoryFailure.staleBinding }
        localCleanupAction = nil; localCleanupValue = .notChecked
    }
    /// A stopped original authorizes only its own item. Retire content work
    /// before physical deletion so a late reply cannot recreate old sidecars.
    public func clearErasedLocalContent() {
        guard current, !working, localCleanupState != .clearing,
              let erasureClient, let erasureModel, let original = erasureModel.original, let itemCleanup else { return }
        let action = Data(original.actionID.utf8)
        localCleanupAction = action; localCleanupValue = .clearing
        let validateCurrent = { [self] in
            guard current, erasureModel.original.map({ Data($0.actionID.utf8) }) == action else { throw MemoryFailure.staleBinding }
        }
        do {
            try validateCurrent()
            let authorization = try erasureClient.localAuthorization(for: original)
            try validateCurrent()
            epoch = UUID(); visibleEpoch = nil; clearValues(); client.invalidate(); legacy?.invalidate()
            try itemCleanup.clear(authorization, validateCurrent: validateCurrent)
            try validateCurrent()
            localCleanupValue = .complete
        } catch {
            guard current, erasureModel.original.map({ Data($0.actionID.utf8) }) == action else { return }
            localCleanupValue = .unknown
        }
    }

    public func enterSurface() -> TypedMemorySurface? {
        let original = epoch
        guard current,epoch == original else { return nil }
        epoch = UUID();client.retirePresentation()
        let surface = TypedMemorySurface(owner:id,epoch:epoch)
        guard present(surface,{ clearValues();working = false }) else { return nil }
        return surface
    }
    public func leaveSurface(_ surface: TypedMemorySurface?) {
        guard let surface,owns(surface) else { return }
        epoch = UUID();client.retirePresentation()
        _ = present(TypedMemorySurface(owner:id,epoch:epoch),{ clearValues();working = false })
    }
    private func clearValues() {
        page = nil;itemValues = .unconfigured;detailValue = .unconfigured
        originalValues = .unconfigured;managementOriginalValues = .unconfigured
        legacyOriginalValues = .unconfigured;legacyManagementOriginalValues = .unconfigured
        legacyRecoveryValue = .unconfigured;originalReferenceValue = nil
        saveValue = .ready;managementValue = .ready
    }
    public func invalidate() {
        guard !invalidating else { return }
        invalidating = true // fence before observable writes can reenter this method
        active = false;epoch = UUID();working = false;visibleEpoch = nil;clearValues();client.invalidate()
        legacy?.invalidate()
        erasureModel?.invalidate()
    }
    public func suspendForBackground() { invalidate() }
    private func owns(_ surface: TypedMemorySurface) -> Bool {
        guard surface.owner == id,surface.epoch == epoch,current else { return false }
        return active && surface.epoch == epoch
    }
    private func begin(_ surface: TypedMemorySurface?) -> TypedMemorySurface? {
        guard let surface,owns(surface),!working else { return nil }
        working = true;return surface
    }
    /// Observation can synchronously enter a newer surface. Hide values before
    /// mutating them; publish only the original surface stamp afterward. If an
    /// observer supersedes this stamp, getters withhold all older values.
    @discardableResult private func present(_ surface: TypedMemorySurface,_ change: () -> Void) -> Bool {
        guard owns(surface) else { return false }
        // willSet observers run before the old value changes. A nested surface
        // may retire/clear private values immediately, but must not recursively
        // notify the same still-running observer. Its next action publishes its
        // own stamp; the older outer publication remains withheld.
        if publishing { change();return owns(surface) }
        publishing = true
        defer { publishing = false }
        visibleEpoch = nil
        guard owns(surface) else { return false }
        change()
        guard owns(surface) else { return false }
        visibleEpoch = surface.epoch
        return owns(surface) && visibleEpoch == surface.epoch
    }

    public func loadItems(surface: TypedMemorySurface?,more: Bool = false) async {
        guard let surface = begin(surface) else { return }
        let cursor: TypedMemoryCursor?
        let previous: [TypedMemoryRead]
        if more {
            guard let next = page,case .loaded(let values) = itemValues else { working = false;return }
            cursor = next;previous = values
        } else { cursor = nil;previous = [] }
        guard present(surface,{ itemValues = .loading }) else { return }
        do {
            let result = try await client.list(limit:pageSize,after:cursor,binding:binding)
            guard owns(surface) else { return }
            present(surface,{ page = result.next;itemValues = .loaded(previous + result.items);working = false })
        } catch {
            present(surface,{ page = nil;itemValues = .failed;working = false })
        }
    }
    public func loadDetail(itemID: String,surface: TypedMemorySurface?) async {
        guard let surface = begin(surface) else { return }
        guard present(surface,{ detailValue = .loading;managementValue = .ready }) else { return }
        do {
            let value = try await client.detail(itemID:itemID,binding:binding)
            guard owns(surface) else { return }
            present(surface,{ detailValue = .loaded(value);working = false })
        } catch { present(surface,{ detailValue = .failed;working = false }) }
    }
    public func detailRoute(for read: TypedMemoryRead,surface: TypedMemorySurface?) -> MemoryRoute? {
        guard let surface,owns(surface),!working,presented else { return nil }
        do {
            try client.validateRead(read,binding:binding)
            guard owns(surface),!working else { return nil }
            return .typedMemoryDetail(owner:id,itemID:Data(read.item.value.command.item_id.utf8))
        } catch { return nil }
    }
    public func loadOriginals(surface: TypedMemorySurface?) {
        guard let surface = begin(surface) else { return }
        let saves = originalRead(surface) { try client.pending(binding:binding) }
        guard owns(surface) else { return }
        let management = originalRead(surface) { try client.managementPending(binding:binding) }
        guard owns(surface) else { return }
        let oldSaves: MemoryLoad<[MemoryPending]>,oldManagement: MemoryLoad<[MemoryManagementPending]>
        if let legacy {
            oldSaves = originalRead(surface) { try legacy.pending(binding:binding) }
            guard owns(surface) else { return }
            oldManagement = originalRead(surface) { try legacy.managementPending(binding:binding) }
        } else { oldSaves = .unconfigured;oldManagement = .unconfigured }
        guard owns(surface) else { return }
        let prior = legacyState()
        present(surface,{
            originalValues = saves;managementOriginalValues = management
            legacyOriginalValues = oldSaves;legacyManagementOriginalValues = oldManagement
            legacyRecoveryValue = prior;working = false
        })
    }
    private func originalRead<Value>(_ surface: TypedMemorySurface,_ read: () throws -> Value) -> MemoryLoad<Value> {
        do {
            let value = try read()
            return owns(surface) ? .loaded(value) : .unconfigured
        } catch { return owns(surface) ? .failed : .unconfigured }
    }
    private func legacyState() -> LegacyMemoryRecoveryState {
        guard let legacy else { return .unconfigured }
        do { return try legacy.requiresOriginalReconciliation(binding:binding) ? .requiresQuery : .reconciled }
        catch { return .unavailable }
    }
    private func requirePriorOriginals() throws {
        if let legacy,try legacy.requiresOriginalReconciliation(binding:binding) {
            throw MemoryFailure.pendingRequiresQuery
        }
    }
    private func selectedTravel() throws -> (CapturedTravelSelection,MemoryTravelSelection) {
        let capture = try travel.capture()
        guard let value = capture.context?.value else { throw MemoryFailure.invalidInput }
        try travel.validate(capture)
        return (capture,try MemoryTravelSelection(id:value.id,expectedVersion:Int64(value.version)))
    }
    public func prepareSave(optionID: UUID,text: String,occurredAt: String,surface: TypedMemorySurface?) throws -> TypedMemorySaveWork {
        guard let surface,owns(surface),!working,let option = configuredOptions.first(where:{ $0.id == optionID }) else { throw MemoryFailure.staleBinding }
        try requirePriorOriginals()
        let capture: CapturedTravelSelection?,context: MemoryTravelSelection?
        switch option.scope {
        case .longTerm:capture = nil;context = nil
        case .selectedTravel:let selected = try selectedTravel();capture = selected.0;context = selected.1
        }
        let command = try TypedMemoryCommand(operationID:UUID().uuidString,itemID:UUID().uuidString,subject:option.subject,
            slot:option.slot,text:text,occurredAt:occurredAt,kind:option.kind,travelContext:context)
        guard owns(surface),!working else { throw MemoryFailure.staleBinding }
        return TypedMemorySaveWork(surface:surface,command:command,travel:capture)
    }
    public func performSave(_ work: TypedMemorySaveWork) async {
        guard let surface = begin(work.surface) else { return }
        guard present(surface,{ saveValue = .saving;originalReferenceValue = .save(work.command.operationID) }) else { return }
        do {
            if let captured = work.travel { try travel.validate(captured) }
            guard owns(surface) else { return }
            let result = try await client.save(work.command,binding:binding)
            guard owns(surface) else { return }
            present(surface,{ publish(result);working = false })
        } catch { present(surface,{
            saveValue = saveFailure(error)
            if case .needsOriginalQuery = saveValue { originalReferenceValue = nil }
            working = false
        }) }
    }
    private func publish(_ result: MemorySaveResult) {
        switch result {
        case .saved:saveValue = .saved
        case .candidate:saveValue = .candidate
        case .notObserved:saveValue = .notObserved
        case .rejected:saveValue = .rejected
        }
    }
    private func saveFailure(_ error: any Error) -> MemorySaveState {
        if let error = error as? MemoryFailure {
            switch error {
            case .rejected:return .rejected
            case .invalidInput:return .failed
            case .pendingRequiresQuery:return .needsOriginalQuery
            default:return .unknown
            }
        }
        return .unknown
    }
    public func querySave(operationID: String,surface: TypedMemorySurface?) async {
        guard let surface = begin(surface) else { return }
        guard present(surface,{ saveValue = .saving;originalReferenceValue = .save(operationID) }) else { return }
        do {
            let result = try await client.query(operationID:operationID,binding:binding)
            guard owns(surface) else { return }
            present(surface,{ publish(result);working = false })
        } catch { present(surface,{ saveValue = .unknown;working = false }) }
    }
    public func prepareManagement(_ operation: TypedMemoryOperation,text: String? = nil,surface: TypedMemorySurface?) throws -> TypedMemoryManagementWork {
        guard let surface,owns(surface),!working,presented,case .loaded(let value) = detailValue,let read = value else { throw MemoryFailure.staleBinding }
        try requirePriorOriginals()
        try client.validateRead(read,binding:binding)
        let capture: CapturedTravelSelection?,context: MemoryTravelSelection?
        if operation == .edit,case .travel(let original) = read.item.scope {
            let selected = try selectedTravel()
            guard Data(selected.1.id.utf8) == Data(original.id.utf8) else { throw MemoryFailure.invalidInput }
            capture = selected.0;context = selected.1
        } else { capture = nil;context = nil }
        guard owns(surface),!working else { throw MemoryFailure.staleBinding }
        return TypedMemoryManagementWork(surface:surface,read:read,operation:operation,text:text,travel:capture,travelValue:context)
    }
    public func performManagement(_ work: TypedMemoryManagementWork) async {
        guard let surface = begin(work.surface) else { return }
        guard present(surface,{ managementValue = .working;originalReferenceValue = nil }) else { return }
        do {
            if let captured = work.travel { try travel.validate(captured) }
            guard owns(surface) else { return }
            let result = try await client.manage(work.operation,read:work.read,text:work.text,travelContext:work.travelValue,binding:binding)
            guard owns(surface) else { return }
            present(surface,{ detailValue = .unconfigured;publish(result);working = false })
        } catch { present(surface,{
            detailValue = .unconfigured
            if let failure = error as? MemoryFailure,failure == .pendingRequiresQuery { managementValue = .needsOriginalQuery }
            else { managementValue = .unknown }
            working = false
        }) }
    }
    private func publish(_ result: TypedMemoryManagementResult) {
        switch result {
        case .historicalReceipt(let receipt):managementValue = .historical(receipt);originalReferenceValue = .management(receipt.action_id)
        case .notObserved:managementValue = .notObserved
        case .rejected:managementValue = .rejected
        }
    }
    public func queryManagement(actionID: String,surface: TypedMemorySurface?) async {
        guard let surface = begin(surface) else { return }
        guard present(surface,{ managementValue = .working;originalReferenceValue = .management(actionID) }) else { return }
        do {
            let result = try await client.queryManagement(actionID:actionID,binding:binding)
            guard owns(surface) else { return }
            present(surface,{ publish(result);working = false })
        } catch { present(surface,{ managementValue = .unknown;working = false }) }
    }
    /// #2642: before retrying a change the traveller asked for again, read every typed original on this device.
    /// Receipts settle; an original the service answers null for is retired as not applied, so one lost or
    /// refused change no longer blocks every later edit, pause or resume. True when none is left unresolved.
    public func resolveOriginalsForRetry(surface: TypedMemorySurface?) async -> Bool {
        guard let surface = begin(surface) else { return false }
        var resolved = true
        do {
            for command in try client.pending(binding:binding) {
                do {
                    if case .notObserved = try await client.retireUnobservedSave(operationID:command.operationID,binding:binding) { resolved = false }
                } catch { resolved = false }
                guard owns(surface) else { return false }
            }
            for record in try client.managementPending(binding:binding) {
                do {
                    if case .notObserved = try await client.retireUnobservedManagement(actionID:record.actionID,binding:binding) { resolved = false }
                } catch { resolved = false }
                guard owns(surface) else { return false }
            }
        } catch { resolved = false }
        guard present(surface,{ working = false }) else { return false }
        return resolved
    }
    public func queryLegacySave(operationID: String,surface: TypedMemorySurface?) async {
        guard let surface = begin(surface) else { return }
        guard present(surface,{ saveValue = .saving;originalReferenceValue = .legacySave(operationID) }) else { return }
        do {
            guard let legacy else { throw MemoryFailure.unconfigured }
            let result = try await legacy.query(operationID:operationID,binding:binding)
            guard owns(surface) else { return }
            let prior = legacyState()
            present(surface,{ publish(result);legacyRecoveryValue = prior;working = false })
        } catch { present(surface,{ saveValue = .unknown;working = false }) }
    }
    public func queryLegacyManagement(actionID: String,surface: TypedMemorySurface?) async {
        guard let surface = begin(surface) else { return }
        guard present(surface,{ managementValue = .working;originalReferenceValue = .legacyManagement(actionID) }) else { return }
        do {
            guard let legacy else { throw MemoryFailure.unconfigured }
            let result = try await legacy.queryManagement(actionID:actionID,binding:binding)
            guard owns(surface) else { return }
            let prior = legacyState()
            present(surface,{ managementValue = .legacy(result);legacyRecoveryValue = prior;working = false })
        } catch { present(surface,{ managementValue = .unknown;working = false }) }
    }
}
