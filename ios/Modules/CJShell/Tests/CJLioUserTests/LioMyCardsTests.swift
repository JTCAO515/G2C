import CryptoKit
import Darwin
import Foundation
import Testing
@testable import CJLioUser

@MainActor struct LioMyCardsTests {
    private func temporaryDirectory(_ label: String = "my-cards-tests") throws -> URL {
        let url = FileManager.default.temporaryDirectory
            .appendingPathComponent("\(label)-\(UUID().uuidString)", isDirectory: true)
        try FileManager.default.createDirectory(at: url, withIntermediateDirectories: true)
        return url
    }

    private func sampleHotel(roomNumber: String? = "1208", phone: String? = "010 6512 8899",
                             nameZH: String = "北京王府井希尔顿酒店",
                             nameEN: String = "Hilton Beijing Wangfujing",
                             addressZH: String = "北京市东城区王府井东街8号") -> LioStayHotel {
        let place = LioTaxiPlace(nameZH: nameZH, nameEN: nameEN, addressZH: addressZH,
                                 addressEN: "8 Wangfujing East St, Beijing",
                                 coordinate: .init(latitude: 39.9139, longitude: 116.4143, referenceSystem: .gcj02))
        return LioStayHotel(place: place, roomNumber: roomNumber, phone: phone, source: .hotelSearch)
    }

    @Test func phraseCardCRUDAndOfflineShowCardHasNoAccountMetadata() throws {
        let root = try temporaryDirectory()
        defer { try? FileManager.default.removeItem(at: root) }
        let store = LioMyCardsStore(directory: LioMyCardsStore.storageDirectory(inMessageDirectory: root),
                                    isCurrent: { true })
        #expect(try store.load().isEmpty)
        #expect(LioMyPhraseCard(chinese: "   \n  ") == nil)

        let created = try #require(LioMyPhraseCard(
            titleEN: "  No ice  ", titleZH: " 去冰 ",
            chinese: "  请不要加冰，谢谢。 ", english: " No ice, please. Thank you. "
        ))
        try store.upsertPhrase(created)
        var loaded = try store.load()
        #expect(loaded.phrases == [created])

        let content = created.showCardContent
        #expect(content.mainZH == "请不要加冰，谢谢。")
        #expect(content.english == ["No ice, please. Thank you."])
        #expect(!content.mainZH.contains(created.id.uuidString))
        #expect(!content.english.joined().contains(created.id.uuidString))
        #expect(content.leadZH == nil && content.detailsZH.isEmpty && content.noteZH == nil)

        let edited = try #require(LioMyPhraseCard(
            id: created.id, titleEN: "Warm water", titleZH: "温水",
            chinese: "请给我一杯温水。", english: "A glass of warm water, please."
        ))
        try store.upsertPhrase(edited)
        loaded = try store.load()
        #expect(loaded.phrases.count == 1 && loaded.phrases.first?.chinese == "请给我一杯温水。")

        let file = LioMyCardsStore.storageDirectory(inMessageDirectory: root)
            .appendingPathComponent(LioMyCardsStore.fileName)
        #expect(FileManager.default.fileExists(atPath: file.path))

        try store.deletePhrase(id: created.id)
        #expect(try store.load().isEmpty)
        #expect(!FileManager.default.fileExists(atPath: file.path), "empty archive clears the file")
    }

    @Test func allergyCardRequiresExplicitConfirmationAndRejectsTamperedUnconfirmedRecords() throws {
        let root = try temporaryDirectory()
        defer { try? FileManager.default.removeItem(at: root) }
        let directory = LioMyCardsStore.storageDirectory(inMessageDirectory: root)
        let store = LioMyCardsStore(directory: directory, isCurrent: { true })

        #expect(LioMyAllergyCard(allergens: [.peanut], confirmedByTraveller: false) == nil)
        #expect(LioMyAllergyCard(allergens: [], avoidances: [], confirmedByTraveller: true) == nil)

        let confirmed = try #require(LioMyAllergyCard(
            label: "Restaurant",
            allergens: [.sesame, .peanut],
            avoidances: [.noAlcohol, .halal],
            confirmedByTraveller: true
        ))
        #expect(confirmed.allergens == [.peanut, .sesame], "canonical order")
        #expect(confirmed.avoidances == [.halal, .noAlcohol], "canonical order")

        let face = try #require(confirmed.showCardContent)
        #expect(face.mainZH == LioAllergyStaffCard.chinese([.peanut, .sesame]))
        #expect(face.detailsZH.contains(LioMyCardFoodAvoidance.halal.staffSentenceZH))
        #expect(face.detailsZH.contains(LioMyCardFoodAvoidance.noAlcohol.staffSentenceZH))
        #expect(face.noteZH == LioMyAllergyCard.safetyNoteZH)
        #expect(face.noteEN == LioMyAllergyCard.safetyNoteEN)
        #expect(face.presentation == .allergy)

        try store.upsertAllergy(confirmed)
        #expect(try store.load().allergies == [confirmed])

        // Tamper the on-device file by adding an unconfirmed allergy entry alongside the confirmed one.
        let unconfirmedID = UUID()
        let tamperedJSON = """
        {
          "version": 1,
          "phrases": [],
          "allergies": [
            {
              "id": "\(unconfirmedID.uuidString)",
              "label": "Auto-inferred",
              "allergens": ["shellfish"],
              "avoidances": [],
              "confirmedByTraveller": false
            },
            {
              "id": "\(confirmed.id.uuidString)",
              "label": "Restaurant",
              "allergens": ["peanut", "sesame"],
              "avoidances": ["halal", "noAlcohol"],
              "confirmedByTraveller": true
            }
          ]
        }
        """
        try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)
        try Data(tamperedJSON.utf8).write(to: directory.appendingPathComponent(LioMyCardsStore.fileName))

        let reloaded = try store.load()
        #expect(reloaded.isEmpty, "strict decoding rejects archives containing unconfirmed entries")
        #expect(throws: CocoaError.self) { try store.load(requiresReadableArchive: true) }
        #expect(throws: CocoaError.self) { try store.upsertAllergy(confirmed) }
        #expect(try Data(contentsOf: directory.appendingPathComponent(LioMyCardsStore.fileName)) == Data(tamperedJSON.utf8))
    }

    @Test func allergySpeechIncludesAllAvoidancesAndSafetyNote() throws {
        let combined = try #require(LioMyAllergyCard(
            label: "Dinner",
            allergens: [.peanut],
            avoidances: [.halal, .noAlcohol],
            confirmedByTraveller: true
        ))
        let combinedSpeech = try #require(combined.speechText)
        let peanutZH = try #require(LioAllergyStaffCard.chinese([.peanut]))
        let peanutEN = try #require(LioAllergyStaffCard.english([.peanut]))
        #expect(combinedSpeech.zh.contains(peanutZH))
        #expect(combinedSpeech.zh.contains(LioMyCardFoodAvoidance.halal.staffSentenceZH))
        #expect(combinedSpeech.zh.contains(LioMyCardFoodAvoidance.noAlcohol.staffSentenceZH))
        #expect(combinedSpeech.zh.contains(LioMyAllergyCard.safetyNoteZH))
        #expect(combinedSpeech.en.contains(peanutEN))
        #expect(combinedSpeech.en.contains(LioMyCardFoodAvoidance.halal.staffSentenceEN))
        #expect(combinedSpeech.en.contains(LioMyCardFoodAvoidance.noAlcohol.staffSentenceEN))
        #expect(combinedSpeech.en.contains(LioMyAllergyCard.safetyNoteEN))

        let avoidancesOnly = try #require(LioMyAllergyCard(
            allergens: [],
            avoidances: [.vegetarian, .noSpicy],
            confirmedByTraveller: true
        ))
        let avoidanceSpeech = try #require(avoidancesOnly.speechText)
        #expect(avoidanceSpeech.zh.contains(LioMyCardFoodAvoidance.vegetarian.staffSentenceZH))
        #expect(avoidanceSpeech.zh.contains(LioMyCardFoodAvoidance.noSpicy.staffSentenceZH))
        #expect(avoidanceSpeech.zh.contains(LioMyAllergyCard.safetyNoteZH))
        #expect(avoidanceSpeech.en.contains(LioMyCardFoodAvoidance.vegetarian.staffSentenceEN))
        #expect(avoidanceSpeech.en.contains(LioMyCardFoodAvoidance.noSpicy.staffSentenceEN))
        #expect(avoidanceSpeech.en.contains(LioMyAllergyCard.safetyNoteEN))
    }

    @Test func hotelDriverCardNeverIncludesRoomPhoneOrPrivateDetailsAndChecksCityMismatch() throws {
        let hotel = sampleHotel(roomNumber: "1208", phone: "010 6512 8899")
        let projection = try #require(LioMyCardHotelProjection(hotel: hotel))
        let driver = projection.driverShowCardContent
        let rendered = ([driver.leadZH, driver.mainZH, driver.noteZH, driver.noteEN].compactMap { $0 }
                        + driver.detailsZH + driver.english).joined(separator: "\n")

        #expect(driver.presentation == .driver)
        #expect(driver.leadZH == LioStayHotel.driverRequestZH)
        #expect(driver.mainZH == "北京王府井希尔顿酒店")
        #expect(driver.detailsZH == ["北京市东城区王府井东街8号"])
        #expect(driver.english == ["Hilton Beijing Wangfujing"])
        for forbidden in ["1208", "010", "6512", "8899", "房间号", "Room", "门禁", "密码"] {
            #expect(!rendered.contains(forbidden), "driver card leaked \(forbidden)")
        }

        #expect(projection.matches(currentCity: nil))
        #expect(projection.matches(currentCity: ""))
        #expect(projection.matches(currentCity: "Beijing"))
        #expect(projection.matches(currentCity: "北京"))
        #expect(!projection.matches(currentCity: "Shanghai"))
        #expect(!projection.matches(currentCity: "上海"))
    }

    @Test func accountIsolationGuestSlotAndPathTraversalProtection() throws {
        let base = try temporaryDirectory("my-cards-isolation")
        defer { try? FileManager.default.removeItem(at: base) }

        let dirA = LioMyCardsStore.storageDirectory(baseDirectory: base, accountID: "account-a")
        let dirB = LioMyCardsStore.storageDirectory(baseDirectory: base, accountID: "account-b")
        let dirGuest = LioMyCardsStore.storageDirectory(baseDirectory: base, accountID: nil)
        let dirTraversal = LioMyCardsStore.storageDirectory(baseDirectory: base, accountID: "../../escape")

        #expect(Set([dirA, dirB, dirGuest, dirTraversal]).count == 4)
        #expect(dirGuest.deletingLastPathComponent().lastPathComponent == LioMyCardsStore.guestDirectoryName)
        #expect(dirTraversal.standardizedFileURL.path.hasPrefix(base.standardizedFileURL.path + "/"))

        let phraseA = try #require(LioMyPhraseCard(chinese: "账号A短句", english: "Account A phrase"))
        let phraseGuest = try #require(LioMyPhraseCard(chinese: "游客短句", english: "Guest phrase"))

        @MainActor final class SessionBox {
            var active = "a"
        }
        let session = SessionBox()
        let storeA = LioMyCardsStore(directory: dirA, isCurrent: { session.active == "a" })
        let storeB = LioMyCardsStore(directory: dirB, isCurrent: { session.active == "b" })
        let storeGuest = LioMyCardsStore(directory: dirGuest, isCurrent: { session.active == "guest" })

        try storeA.upsertPhrase(phraseA)
        session.active = "guest"
        try storeGuest.upsertPhrase(phraseGuest)
        #expect(throws: CancellationError.self) { try storeA.load() }
        #expect(throws: CancellationError.self) { try storeA.save(LioMyCardsArchive()) }
        #expect(throws: CancellationError.self) { try storeA.clear() }
        #expect(try storeGuest.load().phrases == [phraseGuest])

        session.active = "b"
        #expect(try storeB.load().isEmpty)

        session.active = "a"
        #expect(try storeA.load().phrases == [phraseA])
    }

    @Test func modelClearsInMemoryStateOnAccountSwitchAndSignOut() throws {
        let root = try temporaryDirectory("my-cards-model")
        defer { try? FileManager.default.removeItem(at: root) }

        let dirA = root.appendingPathComponent("a", isDirectory: true)
        let dirB = root.appendingPathComponent("b", isDirectory: true)
        let storeA = LioMyCardsStore(directory: LioMyCardsStore.storageDirectory(inMessageDirectory: dirA), isCurrent: { true })
        let hotelStoreA = LioReturnHotelStore(directory: LioReturnHotelStore.storageDirectory(inMessageDirectory: dirA), isCurrent: { true })
        let storeB = LioMyCardsStore(directory: LioMyCardsStore.storageDirectory(inMessageDirectory: dirB), isCurrent: { true })
        let hotelStoreB = LioReturnHotelStore(directory: LioReturnHotelStore.storageDirectory(inMessageDirectory: dirB), isCurrent: { true })

        let phraseA = try #require(LioMyPhraseCard(chinese: "不要香菜", english: "No coriander"))
        try storeA.upsertPhrase(phraseA)
        try hotelStoreA.save(sampleHotel(roomNumber: "9901", phone: "010 1111 2222"))

        let model = LioMyCardsModel()
        model.bind(sources: LioMyCardsSources(store: storeA, hotelStore: hotelStoreA, ownerKey: "env/a", currentCity: "Beijing"))
        model.reload()
        #expect(model.cardCount == 2)
        #expect(model.visibleHotel?.nameZH == "北京王府井希尔顿酒店")
        #expect(LioMyCardsModel.badgeText(count: model.cardCount, available: model.canShowCountBadge, language: .english) == "2 cards")
        #expect(LioMyCardsModel.badgeText(count: model.cardCount, available: model.canShowCountBadge, language: .chinese) == "2 张")
        #expect(!(LioMyCardsModel.badgeText(count: model.cardCount, available: true, language: .chinese) ?? "").contains("不要香菜"))

        // Switch to account B -> A's data must clear immediately before reload.
        model.bind(sources: LioMyCardsSources(store: storeB, hotelStore: hotelStoreB, ownerKey: "env/b", currentCity: "Beijing"))
        #expect(model.archive.isEmpty && model.hotel == nil && model.cardCount == 0 && !model.loaded)
        model.reload()
        #expect(model.cardCount == 0 && model.visibleHotel == nil)

        // Sign-out / session unavailable -> clears everything in memory.
        model.clearMemoryState()
        #expect(model.archive.isEmpty && model.hotel == nil && !model.hasStore && !model.canShowCountBadge)
        #expect(LioMyCardsModel.badgeText(count: 2, available: false, language: .english) == nil)
    }

    @Test func corruptOrNewerArchiveIsNotSilentlyOverwritten() throws {
        let root = try temporaryDirectory("my-cards-corrupt")
        defer { try? FileManager.default.removeItem(at: root) }
        let directory = LioMyCardsStore.storageDirectory(inMessageDirectory: root)
        try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)
        let file = directory.appendingPathComponent(LioMyCardsStore.fileName)
        let store = LioMyCardsStore(directory: directory, isCurrent: { true })

        try Data("{not-json".utf8).write(to: file)
        #expect(try store.load().isEmpty)
        #expect(throws: CocoaError.self) { try store.load(requiresReadableArchive: true) }
        let phrase = try #require(LioMyPhraseCard(chinese: "测试"))
        #expect(throws: CocoaError.self) { try store.upsertPhrase(phrase) }
        #expect(try Data(contentsOf: file) == Data("{not-json".utf8))

        try Data(#"{"version":99}"#.utf8).write(to: file)
        #expect(try store.load().isEmpty)
        #expect(throws: CocoaError.self) { try store.load(requiresReadableArchive: true) }

        // Single corrupt phrase alongside a valid phrase must throw and keep the original file intact.
        let validPhraseID = UUID()
        let partialCorruptPhrase = Data("""
        {
          "version": 1,
          "phrases": [
            {"id": "\(validPhraseID.uuidString)", "chinese": "不要冰"},
            {"id": "\(UUID().uuidString)", "chinese": "   "}
          ],
          "allergies": []
        }
        """.utf8)
        try partialCorruptPhrase.write(to: file)
        #expect(throws: CocoaError.self) { try store.load(requiresReadableArchive: true) }
        #expect(throws: CocoaError.self) { try store.upsertPhrase(phrase) }
        #expect(try Data(contentsOf: file) == partialCorruptPhrase)

        // Unknown allergen / avoidance rawValue must throw and never be silently stripped or overwritten.
        let unknownAllergen = Data("""
        {
          "version": 1,
          "phrases": [],
          "allergies": [
            {
              "id": "\(UUID().uuidString)",
              "allergens": ["peanut", "future_allergen"],
              "avoidances": [],
              "confirmedByTraveller": true
            }
          ]
        }
        """.utf8)
        try unknownAllergen.write(to: file)
        #expect(throws: CocoaError.self) { try store.load(requiresReadableArchive: true) }
        #expect(throws: CocoaError.self) { try store.upsertPhrase(phrase) }
        #expect(try Data(contentsOf: file) == unknownAllergen)

        let unknownAvoidance = Data("""
        {
          "version": 1,
          "phrases": [],
          "allergies": [
            {
              "id": "\(UUID().uuidString)",
              "allergens": [],
              "avoidances": ["halal", "future_limit"],
              "confirmedByTraveller": true
            }
          ]
        }
        """.utf8)
        try unknownAvoidance.write(to: file)
        #expect(throws: CocoaError.self) { try store.load(requiresReadableArchive: true) }
        #expect(throws: CocoaError.self) { try store.upsertPhrase(phrase) }
        #expect(try Data(contentsOf: file) == unknownAvoidance)

        // Over-limit phrase and allergy arrays must throw instead of silently truncating.
        let encoder = JSONEncoder()
        encoder.dateEncodingStrategy = .iso8601
        let tooManyPhrases = (0...LioMyCardsArchive.maximumPhrases).compactMap {
            LioMyPhraseCard(chinese: "短句\($0)")
        }
        let overPhraseData = try encoder.encode(LioMyCardsArchive(phrases: tooManyPhrases))
        try overPhraseData.write(to: file)
        #expect(throws: CocoaError.self) { try store.load(requiresReadableArchive: true) }
        #expect(throws: CocoaError.self) { try store.upsertPhrase(phrase) }
        #expect(try Data(contentsOf: file) == overPhraseData)

        let tooManyAllergies = (0...LioMyCardsArchive.maximumAllergies).compactMap {
            LioMyAllergyCard(label: "卡\($0)", allergens: [.peanut], confirmedByTraveller: true)
        }
        let overAllergyData = try encoder.encode(LioMyCardsArchive(allergies: tooManyAllergies))
        try overAllergyData.write(to: file)
        #expect(throws: CocoaError.self) { try store.load(requiresReadableArchive: true) }
        #expect(throws: CocoaError.self) { try store.upsertPhrase(phrase) }
        #expect(try Data(contentsOf: file) == overAllergyData)

        // Model clearAll() must refuse to delete an unreadable archive when readFailed is true.
        let model = LioMyCardsModel()
        model.bind(sources: LioMyCardsSources(store: store, ownerKey: "env/corrupt"))
        model.reload()
        #expect(model.readFailed)
        #expect(!model.clearAll())
        #expect(FileManager.default.fileExists(atPath: file.path))
        #expect(try Data(contentsOf: file) == overAllergyData)
    }

    @Test func storageDirectorySetsPrivatePermissionsAndExcludesFromBackup() throws {
        let base = try temporaryDirectory("my-cards-perms")
        defer { try? FileManager.default.removeItem(at: base) }
        let directory = LioMyCardsStore.storageDirectory(baseDirectory: base, accountID: "account-secure")
        let store = LioMyCardsStore(directory: directory, isCurrent: { true })
        let phrase = try #require(LioMyPhraseCard(chinese: "少盐", english: "Less salt"))
        try store.upsertPhrase(phrase)

        let cardAttrs = try FileManager.default.attributesOfItem(atPath: directory.path)
        let cardMode = (cardAttrs[.posixPermissions] as? NSNumber)?.intValue
        #expect(cardMode == 0o700)

        let slotDirectory = directory.deletingLastPathComponent()
        let slotAttrs = try FileManager.default.attributesOfItem(atPath: slotDirectory.path)
        let slotMode = (slotAttrs[.posixPermissions] as? NSNumber)?.intValue
        #expect(slotMode == 0o700)
        #expect(try slotDirectory.resourceValues(forKeys: [.isExcludedFromBackupKey]).isExcludedFromBackup == true)

        let values = try directory.resourceValues(forKeys: [.isExcludedFromBackupKey])
        #expect(values.isExcludedFromBackup == true)

        let file = directory.appendingPathComponent(LioMyCardsStore.fileName)
        let fileAttrs = try FileManager.default.attributesOfItem(atPath: file.path)
        let fileMode = (fileAttrs[.posixPermissions] as? NSNumber)?.intValue
        #expect(fileMode == 0o600)
        #expect(try file.resourceValues(forKeys: [.isExcludedFromBackupKey]).isExcludedFromBackup == true)
        #if os(iOS)
        #expect(fileAttrs[.protectionKey] as? FileProtectionType == .complete)
        #endif

        var fileStat = stat()
        #expect(lstat(file.path, &fileStat) == 0)
        #expect((fileStat.st_mode & S_IFMT) == S_IFREG)
        #expect((fileStat.st_mode & 0o777) == 0o600)
        #expect(fileStat.st_uid == getuid())
        #expect(fileStat.st_nlink == 1)

        var dirStat = stat()
        #expect(lstat(directory.path, &dirStat) == 0)
        #expect((dirStat.st_mode & S_IFMT) == S_IFDIR)
        #expect((dirStat.st_mode & 0o077) == 0)
        #expect(dirStat.st_uid == getuid())
    }

    @Test func saveTightensPreexistingPermissiveModuleDirectoriesWithoutAlteringHostRoot() throws {
        let base = try temporaryDirectory("my-cards-tighten")
        defer { try? FileManager.default.removeItem(at: base) }
        try FileManager.default.setAttributes([.posixPermissions: 0o755], ofItemAtPath: base.path)

        let directory = LioMyCardsStore.storageDirectory(baseDirectory: base, accountID: "account-tighten")
        let slotDirectory = directory.deletingLastPathComponent()
        try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true,
                                                attributes: [.posixPermissions: 0o755])
        try FileManager.default.setAttributes([.posixPermissions: 0o755], ofItemAtPath: slotDirectory.path)
        try FileManager.default.setAttributes([.posixPermissions: 0o755], ofItemAtPath: directory.path)

        let file = directory.appendingPathComponent(LioMyCardsStore.fileName)
        let phrase = try #require(LioMyPhraseCard(chinese: "少油", english: "Less oil"))
        let encoder = JSONEncoder()
        encoder.dateEncodingStrategy = .iso8601
        let seeded = try encoder.encode(LioMyCardsArchive(phrases: [phrase]))
        try seeded.write(to: file)
        try FileManager.default.setAttributes([.posixPermissions: 0o644], ofItemAtPath: file.path)
        var nonExcluded = URLResourceValues()
        nonExcluded.isExcludedFromBackup = false
        var mutableFile = file
        try mutableFile.setResourceValues(nonExcluded)

        let store = LioMyCardsStore(directory: directory, isCurrent: { true })
        let updated = try #require(LioMyPhraseCard(chinese: "不要花生", english: "No peanuts"))
        try store.upsertPhrase(updated)

        let baseMode = (try FileManager.default.attributesOfItem(atPath: base.path)[.posixPermissions] as? NSNumber)?.intValue
        #expect(baseMode == 0o755, "host/base root outside module slot must not be chmodded")

        let slotMode = (try FileManager.default.attributesOfItem(atPath: slotDirectory.path)[.posixPermissions] as? NSNumber)?.intValue
        let dirMode = (try FileManager.default.attributesOfItem(atPath: directory.path)[.posixPermissions] as? NSNumber)?.intValue
        let fileMode = (try FileManager.default.attributesOfItem(atPath: file.path)[.posixPermissions] as? NSNumber)?.intValue
        #expect(slotMode == 0o700)
        #expect(dirMode == 0o700)
        #expect(fileMode == 0o600)
        #expect(try slotDirectory.resourceValues(forKeys: [.isExcludedFromBackupKey]).isExcludedFromBackup == true)
        #expect(try directory.resourceValues(forKeys: [.isExcludedFromBackupKey]).isExcludedFromBackup == true)
        #expect(try file.resourceValues(forKeys: [.isExcludedFromBackupKey]).isExcludedFromBackup == true)

        // Also check non-slot message directory root is not altered when my-cards is tightened.
        let messageRoot = base.appendingPathComponent("message-root", isDirectory: true)
        let messageCards = LioMyCardsStore.storageDirectory(inMessageDirectory: messageRoot)
        try FileManager.default.createDirectory(at: messageCards, withIntermediateDirectories: true,
                                                attributes: [.posixPermissions: 0o755])
        try FileManager.default.setAttributes([.posixPermissions: 0o755], ofItemAtPath: messageRoot.path)
        try FileManager.default.setAttributes([.posixPermissions: 0o755], ofItemAtPath: messageCards.path)
        let messageStore = LioMyCardsStore(directory: messageCards, isCurrent: { true })
        try messageStore.upsertPhrase(updated)

        let msgRootMode = (try FileManager.default.attributesOfItem(atPath: messageRoot.path)[.posixPermissions] as? NSNumber)?.intValue
        let msgCardsMode = (try FileManager.default.attributesOfItem(atPath: messageCards.path)[.posixPermissions] as? NSNumber)?.intValue
        let msgFile = messageCards.appendingPathComponent(LioMyCardsStore.fileName)
        let msgFileMode = (try FileManager.default.attributesOfItem(atPath: msgFile.path)[.posixPermissions] as? NSNumber)?.intValue
        #expect(msgRootMode == 0o755)
        #expect(msgCardsMode == 0o700)
        #expect(msgFileMode == 0o600)
    }

    @Test func rejectsFileAndDanglingSymlinksAcrossLoadSaveClearAndHardlinks() throws {
        let root = try temporaryDirectory("my-cards-file-symlinks")
        defer { try? FileManager.default.removeItem(at: root) }
        let directory = LioMyCardsStore.storageDirectory(inMessageDirectory: root)
        try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true,
                                                attributes: [.posixPermissions: 0o700])
        let file = directory.appendingPathComponent(LioMyCardsStore.fileName)
        let external = root.appendingPathComponent("external-secret.json")
        let sentinel = Data("{\"keep\":\"external\"}".utf8)
        try sentinel.write(to: external)

        try FileManager.default.createSymbolicLink(at: file, withDestinationURL: external)
        let store = LioMyCardsStore(directory: directory, isCurrent: { true })
        let phrase = try #require(LioMyPhraseCard(chinese: "不要香菜", english: "No coriander"))
        let archive = LioMyCardsArchive(phrases: [phrase])

        #expect(throws: LioMyCardsError.invalidStoragePath) { try store.load() }
        #expect(throws: LioMyCardsError.invalidStoragePath) { try store.load(requiresReadableArchive: true) }
        #expect(throws: LioMyCardsError.invalidStoragePath) { try store.save(archive) }
        #expect(throws: LioMyCardsError.invalidStoragePath) { try store.clear() }
        #expect(try Data(contentsOf: external) == sentinel)
        var linkStat = stat()
        #expect(lstat(file.path, &linkStat) == 0 && (linkStat.st_mode & S_IFMT) == S_IFLNK)

        try FileManager.default.removeItem(at: file)
        let missingTarget = root.appendingPathComponent("missing-target.json")
        try FileManager.default.createSymbolicLink(at: file, withDestinationURL: missingTarget)
        #expect(throws: LioMyCardsError.invalidStoragePath) { try store.load() }
        #expect(throws: LioMyCardsError.invalidStoragePath) { try store.save(archive) }
        #expect(throws: LioMyCardsError.invalidStoragePath) { try store.clear() }
        #expect(!FileManager.default.fileExists(atPath: missingTarget.path))
        #expect(lstat(file.path, &linkStat) == 0 && (linkStat.st_mode & S_IFMT) == S_IFLNK)

        // Reject hardlinks (st_nlink > 1) as well.
        try FileManager.default.removeItem(at: file)
        try FileManager.default.linkItem(at: external, to: file)
        #expect(throws: LioMyCardsError.invalidStoragePath) { try store.load() }
        #expect(throws: LioMyCardsError.invalidStoragePath) { try store.save(archive) }
        #expect(throws: LioMyCardsError.invalidStoragePath) { try store.clear() }
        #expect(try Data(contentsOf: external) == sentinel)
    }

    @Test func rejectsDirectoryAndParentSymlinksAndDotSegmentsAcrossLoadSaveAndClear() throws {
        let root = try temporaryDirectory("my-cards-dir-symlinks")
        defer { try? FileManager.default.removeItem(at: root) }
        let phrase = try #require(LioMyPhraseCard(chinese: "温水", english: "Warm water"))
        let archive = LioMyCardsArchive(phrases: [phrase])

        let externalDir = root.appendingPathComponent("external-dir", isDirectory: true)
        try FileManager.default.createDirectory(at: externalDir, withIntermediateDirectories: true,
                                                attributes: [.posixPermissions: 0o700])
        let externalFile = externalDir.appendingPathComponent(LioMyCardsStore.fileName)
        let sentinel = Data("{\"external\":true}".utf8)
        try sentinel.write(to: externalFile)

        // 1. Directory symlink to existing external directory
        let account1 = root.appendingPathComponent("account1", isDirectory: true)
        try FileManager.default.createDirectory(at: account1, withIntermediateDirectories: true,
                                                attributes: [.posixPermissions: 0o700])
        let dirSymlink = LioMyCardsStore.storageDirectory(inMessageDirectory: account1)
        try FileManager.default.createSymbolicLink(at: dirSymlink, withDestinationURL: externalDir)
        let dirSymlinkStore = LioMyCardsStore(directory: dirSymlink, isCurrent: { true })
        #expect(throws: LioMyCardsError.invalidStoragePath) { try dirSymlinkStore.load() }
        #expect(throws: LioMyCardsError.invalidStoragePath) { try dirSymlinkStore.save(archive) }
        #expect(throws: LioMyCardsError.invalidStoragePath) { try dirSymlinkStore.clear() }
        #expect(try Data(contentsOf: externalFile) == sentinel)

        // 2. Dangling directory symlink
        let account2 = root.appendingPathComponent("account2", isDirectory: true)
        try FileManager.default.createDirectory(at: account2, withIntermediateDirectories: true,
                                                attributes: [.posixPermissions: 0o700])
        let missingDir = root.appendingPathComponent("missing-dir", isDirectory: true)
        let danglingDirSymlink = LioMyCardsStore.storageDirectory(inMessageDirectory: account2)
        try FileManager.default.createSymbolicLink(at: danglingDirSymlink, withDestinationURL: missingDir)
        let danglingDirStore = LioMyCardsStore(directory: danglingDirSymlink, isCurrent: { true })
        #expect(throws: LioMyCardsError.invalidStoragePath) { try danglingDirStore.load() }
        #expect(throws: LioMyCardsError.invalidStoragePath) { try danglingDirStore.save(archive) }
        #expect(throws: LioMyCardsError.invalidStoragePath) { try danglingDirStore.clear() }
        #expect(!FileManager.default.fileExists(atPath: missingDir.path))

        // 3. Parent directory symlink
        let parentSymlink = root.appendingPathComponent("parent-symlink", isDirectory: true)
        try FileManager.default.createSymbolicLink(at: parentSymlink, withDestinationURL: externalDir)
        let parentSymlinkStore = LioMyCardsStore(
            directory: LioMyCardsStore.storageDirectory(inMessageDirectory: parentSymlink),
            isCurrent: { true }
        )
        #expect(throws: LioMyCardsError.invalidStoragePath) { try parentSymlinkStore.load() }
        #expect(throws: LioMyCardsError.invalidStoragePath) { try parentSymlinkStore.save(archive) }
        #expect(throws: LioMyCardsError.invalidStoragePath) { try parentSymlinkStore.clear() }
        #expect(try Data(contentsOf: externalFile) == sentinel)

        // 4. Reject "." and ".." path segments
        let dotDotURL = root.appendingPathComponent("..").appendingPathComponent(LioMyCardsStore.directoryName)
        let dotURL = root.appendingPathComponent(".").appendingPathComponent(LioMyCardsStore.directoryName)
        for badURL in [dotDotURL, dotURL] {
            let badStore = LioMyCardsStore(directory: badURL, isCurrent: { true })
            #expect(throws: LioMyCardsError.invalidStoragePath) { try badStore.load() }
            #expect(throws: LioMyCardsError.invalidStoragePath) { try badStore.save(archive) }
            #expect(throws: LioMyCardsError.invalidStoragePath) { try badStore.clear() }
        }
    }

    @Test func featureGateDefaultsToOffAndHonorsExplicitOverride() {
        #expect(!LioMyCardsFeature.enabled(infoValue: nil))
        #expect(!LioMyCardsFeature.enabled(infoValue: ""))
        #expect(!LioMyCardsFeature.enabled(infoValue: "NO"))
        #expect(!LioMyCardsFeature.enabled(infoValue: "true"))
        #expect(!LioMyCardsFeature.enabled(infoValue: true))
        #expect(LioMyCardsFeature.enabled(infoValue: "YES"))
        #expect(!LioMyCardsFeature.isEnabled(infoValue: nil, override: nil))
        #expect(LioMyCardsFeature.isEnabled(infoValue: nil, override: true))
        #expect(!LioMyCardsFeature.isEnabled(infoValue: "YES", override: false))
    }

    @Test func myCardsSourcesStayOfflineWithoutChatLogsOrRestrictedDietTokens() throws {
        let moduleRoot = URL(fileURLWithPath: #filePath)
            .deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()
        let paths = [
            "Sources/CJLioUser/MyCards/LioMyCardsStore.swift",
            "Sources/CJLioUser/MyCards/LioMyCardsView.swift",
            "Sources/CJShell/LioMyCardsCleanup.swift",
        ]
        let forbidden = [
            "URLSession", "URLRequest", "LioRelay", "LioConversation", "LioChatSession", "LioSignedChatSessions",
            "print(", "Logger(", "os_log", "NSLog", "import OSLog", "LioDiagnosticLog", "LioTimingLog",
            "isIdleTimerDisabled",
        ]
        for path in paths {
            let source = try String(contentsOf: moduleRoot.appendingPathComponent(path), encoding: .utf8)
            for token in forbidden {
                #expect(!source.contains(token), "\(path) must not contain \(token)")
            }
        }
    }

    @Test func chineseCardsCopyCoversAllSevenLanguages() {
        #expect(LioMyCardsCopy.title(.english) == "Chinese Cards")
        #expect(LioMyCardsCopy.title(.chinese) == "中文出示卡")
        #expect(LioMyCardsCopy.title(.japanese) == "提示用中国語カード")
        #expect(LioMyCardsCopy.title(.korean) == "중국어 제시 카드")
        #expect(LioMyCardsCopy.title(.french) == "Cartes en chinois")
        #expect(LioMyCardsCopy.title(.spanish) == "Tarjetas en chino")
        #expect(LioMyCardsCopy.title(.russian) == "Карточки на китайском")

        #expect(LioMyCardsCopy.subtitle(.english) == "Hotel address, allergies & phrases")
        #expect(LioMyCardsCopy.subtitle(.chinese) == "酒店地址、过敏与常用语")
        for language in LioLanguage.allCases {
            #expect(!LioMyCardsCopy.title(language).trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
            #expect(!LioMyCardsCopy.subtitle(language).trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
        }
        #expect(Set(LioLanguage.allCases.map(LioMyCardsCopy.title)).count == 7)
        #expect(Set(LioLanguage.allCases.map(LioMyCardsCopy.subtitle)).count == 7)
    }

    @Test func accountFoldersRegistersMyCardsDirectoryName() {
        #expect(LioAccountFolders.myCardsDirectoryName == LioMyCardsStore.directoryName)
    }

    @Test func savePhraseActionPersistsWhenCurrentAndFlagEnabled() throws {
        let root = try temporaryDirectory("my-cards-save-phrase")
        defer { try? FileManager.default.removeItem(at: root) }
        let maybeAction = LioMyCardsPhraseSaver.action(
            featureEnabled: true,
            messageDirectory: root,
            hostHandler: nil,
            isSessionValid: { true }
        )
        let action = try #require(maybeAction)

        let inquiry = LioSavePhraseRequest(zh: "请问可以刷卡吗？", gloss: "Can I pay by card?", phraseKind: .inquiry)
        let custom = LioSavePhraseRequest(zh: "少放辣，谢谢。", gloss: "Less spicy, please.", phraseKind: .customPhrase)
        #expect(action(inquiry))
        #expect(action(custom))

        let store = LioMyCardsStore(directory: LioMyCardsStore.storageDirectory(inMessageDirectory: root),
                                    isCurrent: { true })
        let archive = try store.load(requiresReadableArchive: true)
        #expect(archive.phrases.count == 2)
        #expect(archive.phrases[0].chinese == "少放辣，谢谢。")
        #expect(archive.phrases[0].english == "Less spicy, please.")
        #expect(archive.phrases[0].titleZH == "常用短句")
        #expect(archive.phrases[1].chinese == "请问可以刷卡吗？")
        #expect(archive.phrases[1].titleZH == "询问短句")
    }

    @Test func savePhraseActionReturnsFalseWithoutOverwritingCorruptArchive() throws {
        let root = try temporaryDirectory("my-cards-save-corrupt")
        defer { try? FileManager.default.removeItem(at: root) }
        let directory = LioMyCardsStore.storageDirectory(inMessageDirectory: root)
        try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true,
                                                attributes: [.posixPermissions: 0o700])
        let file = directory.appendingPathComponent(LioMyCardsStore.fileName)
        let corrupt = Data("{corrupt-my-cards".utf8)
        try corrupt.write(to: file)
        let beforeHash = Data(SHA256.hash(data: corrupt))

        let maybeAction = LioMyCardsPhraseSaver.action(
            featureEnabled: true,
            messageDirectory: root,
            hostHandler: nil,
            isSessionValid: { true }
        )
        let action = try #require(maybeAction)
        let request = LioSavePhraseRequest(zh: "请给我温水。", gloss: "Warm water, please.", phraseKind: .customPhrase)
        #expect(!action(request))

        let afterBytes = try Data(contentsOf: file)
        #expect(afterBytes == corrupt)
        #expect(Data(SHA256.hash(data: afterBytes)) == beforeHash)
    }

    @Test func savePhraseActionReturnsFalseWhenSessionStale() throws {
        let root = try temporaryDirectory("my-cards-save-stale")
        defer { try? FileManager.default.removeItem(at: root) }
        @MainActor final class SessionFlag { var current = true }
        let flag = SessionFlag()
        let maybeAction = LioMyCardsPhraseSaver.action(
            featureEnabled: true,
            messageDirectory: root,
            hostHandler: nil,
            isSessionValid: { flag.current }
        )
        let action = try #require(maybeAction)
        flag.current = false

        let request = LioSavePhraseRequest(zh: "洗手间在哪里？", gloss: "Where is the restroom?", phraseKind: .inquiry)
        #expect(!action(request))
        let file = LioMyCardsStore.storageDirectory(inMessageDirectory: root)
            .appendingPathComponent(LioMyCardsStore.fileName)
        #expect(!FileManager.default.fileExists(atPath: file.path))
    }

    @Test func savePhraseActionNilWhenFeatureDisabled() throws {
        let root = try temporaryDirectory("my-cards-save-disabled")
        defer { try? FileManager.default.removeItem(at: root) }
        let action = LioMyCardsPhraseSaver.action(
            featureEnabled: false,
            messageDirectory: root,
            hostHandler: nil,
            isSessionValid: { true }
        )
        #expect(action == nil)
    }

    @Test func myCardsSourcesResolveMatchesHotelCityAndHidesMismatch() throws {
        let root = try temporaryDirectory("my-cards-resolve-city")
        defer { try? FileManager.default.removeItem(at: root) }
        let roadbookDir = LioAccountFolders.roadbooks(inMessageDirectory: root)
        let hotelStore = LioReturnHotelStore(directory: LioReturnHotelStore.storageDirectory(inMessageDirectory: root),
                                             isCurrent: { true })
        try hotelStore.save(sampleHotel(roomNumber: "1806", phone: "010 8888 9999"))

        let maybeMatched = LioMyCardsSources.resolve(
            explicit: nil,
            roadbookDirectory: roadbookDir,
            ownerKey: "env/acct-1",
            currentCity: "Beijing",
            isCurrent: { true }
        )
        let matched = try #require(maybeMatched)
        let model = LioMyCardsModel()
        model.bind(sources: matched)
        model.reload()
        #expect(model.visibleHotel?.nameZH == "北京王府井希尔顿酒店")
        let content = try #require(model.visibleHotel?.driverShowCardContent)
        let rendered = ([content.leadZH, content.mainZH, content.noteZH, content.noteEN].compactMap { $0 }
                        + content.detailsZH + content.english).joined(separator: "\n")
        #expect(!rendered.contains("1806"))
        #expect(!rendered.contains("8888"))

        let maybeMismatched = LioMyCardsSources.resolve(
            explicit: nil,
            roadbookDirectory: roadbookDir,
            ownerKey: "env/acct-1",
            currentCity: "Shanghai",
            isCurrent: { true }
        )
        let mismatched = try #require(maybeMismatched)
        model.bind(sources: mismatched)
        model.reload()
        #expect(model.hotel != nil)
        #expect(model.cityMismatch)
        #expect(model.visibleHotel == nil)
        #expect(model.cardCount == 0)
    }
}
