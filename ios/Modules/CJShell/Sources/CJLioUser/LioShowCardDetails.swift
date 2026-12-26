import Foundation

/// Details the traveller typed once and needs again (JT, 2026-11-25): the booking name, allergies, the usual
/// medicine, pharmacy conditions, spice, the usual currency, and halal or vegetarian (#2853). Kept on this device in the account's folder only,
/// never uploaded or logged, cleared from the cards page or when the account is removed.
/// Situational details (symptoms, amounts, places, times) and the hotel (Back to Hotel keeps it) are not kept.
struct LioShowCardDetails: Codable, Equatable, Sendable {
    var bookingName: String?
    var medicineName: String?
    var drugAllergies: [LioDrugAllergen] = []
    var foodAllergies: [LioFoodAllergen] = []
    var conditions: [LioPharmacyCondition] = []
    var childAge: String?
    var spice = LioSpiceLevel.none
    var currency = LioExchangeCurrency.usd
    /// Added after the first version; optional so files written before it still read.
    var wallet: LioPaymentWallet?
    /// #2853: halal and vegetarian, by `LioDietaryNeed` raw value. Kept as text so a value this version does not
    /// know is skipped rather than making the whole file unreadable; optional so older files still read.
    /// Religion is a private category (659): it stays in this file and on the cards shown to staff.
    var diet: [String]?

    /// The diets the show cards and the menu keep in step (#2853). Allergies sync through `foodAllergies`.
    static let keptDiets: [LioDietaryNeed] = [.halal, .vegetarian]

    init() {}

    init(_ input: LioShowCardInput) {
        bookingName = input.cleanBookingName
        medicineName = input.cleanMedicineName
        drugAllergies = LioDrugAllergen.allCases.filter(input.drugAllergies.contains)
        foodAllergies = LioFoodAllergen.allCases.filter(input.foodAllergies.contains)
        conditions = LioPharmacyCondition.allCases.filter(input.conditions.contains)
        childAge = input.cleanChildAge
        spice = input.spice
        currency = input.currency
        wallet = input.wallet
        let diet = Self.keptDiets.filter(input.diet.contains).map(\.rawValue)
        self.diet = diet.isEmpty ? nil : diet
    }

    /// What the cards page saves (#2853): the fields it changed since `baseline` (what it last read or saved) win;
    /// everything else comes from `saved`, the file as it is now, so allergies or diets the menu page ticked
    /// meanwhile are not undone. Lists merge item by item.
    func merged(onto saved: Self, since baseline: Self) -> Self {
        var result = saved
        if bookingName != baseline.bookingName { result.bookingName = bookingName }
        if medicineName != baseline.medicineName { result.medicineName = medicineName }
        if childAge != baseline.childAge { result.childAge = childAge }
        if spice != baseline.spice { result.spice = spice }
        if currency != baseline.currency { result.currency = currency }
        if wallet != baseline.wallet { result.wallet = wallet }
        result.drugAllergies = Self.merge(saved.drugAllergies, baseline.drugAllergies, drugAllergies)
        result.foodAllergies = Self.merge(saved.foodAllergies, baseline.foodAllergies, foodAllergies)
        result.conditions = Self.merge(saved.conditions, baseline.conditions, conditions)
        let diet = Self.merge(saved.diet ?? [], baseline.diet ?? [], self.diet ?? [])
        result.diet = diet.isEmpty ? nil : diet
        // Back through the input, for the same order and cleaning as every other save.
        var input = LioShowCardInput()
        result.apply(to: &input)
        return Self(input)
    }

    private static func merge<Item: Hashable>(_ saved: [Item], _ baseline: [Item], _ mine: [Item]) -> [Item] {
        let added = Set(mine).subtracting(baseline)
        let removed = Set(baseline).subtracting(mine)
        let kept = saved.filter { !removed.contains($0) }
        return kept + mine.filter { added.contains($0) && !kept.contains($0) }
    }

    /// The kept diets, known values only.
    var dietNeeds: Set<LioDietaryNeed> {
        Set((diet ?? []).compactMap(LioDietaryNeed.init(rawValue:)).filter(Self.keptDiets.contains))
    }

    /// Replaces the remembered fields; everything else on the input stays as it is.
    func apply(to input: inout LioShowCardInput) {
        input.bookingName = LioShowCardInput.clean(bookingName)
        input.medicineName = LioShowCardInput.clean(medicineName)
        input.drugAllergies = Set(drugAllergies)
        input.foodAllergies = Set(foodAllergies)
        input.conditions = Set(conditions)
        input.childAge = LioShowCardInput.clean(childAge)
        input.spice = spice
        input.currency = currency
        input.wallet = wallet
        input.diet = dietNeeds
    }
}

@MainActor public struct LioShowCardDetailsStore {
    nonisolated public static let directoryName = "show-card-details"
    nonisolated public static let fileName = "show-card-details.json"

    nonisolated public static func storageDirectory(inMessageDirectory directory: URL) -> URL {
        directory.appendingPathComponent(directoryName, isDirectory: true)
    }

    let directory: URL
    private let isCurrent: @MainActor () -> Bool
    private var file: URL { directory.appendingPathComponent(Self.fileName) }

    init(directory: URL, isCurrent: @escaping @MainActor () -> Bool) {
        self.directory = directory
        self.isCurrent = isCurrent
    }

    /// A missing file starts empty. A read that will authorize a replacement must also understand the archive.
    func load(requiresReadableArchive: Bool = false) throws -> LioShowCardDetails {
        guard isCurrent() else { throw CancellationError() }
        let details = try Self.readFromDisk(in: directory, requiresReadableArchive: requiresReadableArchive)
        LioTravelProfileStore.shared.didReadShowCard(details, directory: directory)
        return details
    }

    nonisolated static func readFromDisk(in directory: URL, requiresReadableArchive: Bool = false) throws -> LioShowCardDetails {
        let file = directory.appendingPathComponent(Self.fileName)
        let data: Data
        do {
            data = try Data(contentsOf: file)
        } catch let error as CocoaError where error.code == .fileReadNoSuchFile {
            return LioShowCardDetails()
        }
        guard let archive = try? JSONDecoder().decode(LioShowCardDiskArchive.self, from: data), archive.version == 1,
              let details = archive.details else {
            if requiresReadableArchive { throw CocoaError(.fileReadCorruptFile) }
            return LioShowCardDetails()
        }
        return details
    }

    func save(_ details: LioShowCardDetails) throws {
        guard isCurrent() else { throw CancellationError() }
        try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true,
                                                attributes: [.posixPermissions: 0o700])
        var storedDirectory = directory
        var attributes = URLResourceValues()
        attributes.isExcludedFromBackup = true
        try storedDirectory.setResourceValues(attributes)
        let data = try JSONEncoder().encode(LioShowCardDiskArchive(version: 1, details: details))
        #if os(iOS)
        try data.write(to: file, options: [.atomic, .completeFileProtection])
        #else
        try data.write(to: file, options: .atomic)
        #endif
        LioTravelProfileStore.shared.didWriteShowCard(details, directory: directory)
    }

    func clear() throws {
        guard isCurrent() else { throw CancellationError() }
        do {
            try FileManager.default.removeItem(at: file)
        } catch let error as CocoaError where error.code == .fileNoSuchFile {
            LioTravelProfileStore.shared.didWriteShowCard(LioShowCardDetails(), directory: directory)
            return
        }
        LioTravelProfileStore.shared.didWriteShowCard(LioShowCardDetails(), directory: directory)
    }

    public static func invalidateMemoryCache() {
        LioTravelProfileStore.shared.invalidateShowCards()
    }
}

private struct LioShowCardDiskArchive: Codable, Sendable {
    let version: Int
    let details: LioShowCardDetails?
}
