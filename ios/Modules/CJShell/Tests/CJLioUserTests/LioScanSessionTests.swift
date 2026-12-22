import CoreGraphics
import Foundation
import Testing
@testable import CJLioUser

@MainActor
struct LioScanSessionTests {
    @MainActor
    private final class Flag {
        var value: Bool
        init(_ value: Bool) { self.value = value }
    }

    private func sampleAsset(
        id: UUID = UUID(),
        source: LioScanAsset.Source = .photoLibrary,
        barcodes: [String] = []
    ) -> LioScanAsset {
        LioScanAsset(
            id: id,
            source: source,
            jpegData: Data([0xff, 0xd8, 0xff, 0xe0, 0x00, 0x10]),
            pixelSize: CGSize(width: 800, height: 600),
            detectedBarcodes: barcodes
        )
    }

    private func sampleDish(id: String, nameZH: String?, priceText: String?) -> LioMenuDish {
        LioMenuDish(
            id: id, nameZH: nameZH, nameEN: id, summaryEN: "", summaryZH: "",
            ingredientsEN: "", ingredientsZH: "", methodEN: "", methodZH: "",
            portionEN: "", portionZH: "", spice: .notSpicy, contains: [:], priceText: priceText
        )
    }

    @Test func switchingModePreservesAssetAndCropIsolatesDraftsAndNeverSubmits() {
        let session = LioScanSession(initialMode: .askLio)
        let asset = sampleAsset(barcodes: [" 6901234567890 ", "6901234567890", ""])
        let crop = LioScanCrop(normalizedRect: CGRect(x: 0.1, y: 0.2, width: 0.5, height: 0.4))!
        session.setAsset(asset)
        session.setCrop(crop)

        session.updateDraft(for: .askLio) { $0.askQuestion = "What does this sign mean?" }
        session.updateDraft(for: .shop) {
            $0.shopQuotedPriceText = "¥128.50"
            $0.shopNote = "256GB boxed"
        }
        session.mutateMenuOrder { order in
            order.add(sampleDish(id: "d1", nameZH: "小笼包", priceText: "¥32"))
        }

        session.switchMode(to: .menu)
        #expect(session.asset == asset)
        #expect(session.asset?.detectedBarcodes == ["6901234567890"])
        #expect(session.crop == crop)
        #expect(session.draft(for: .menu).askQuestion.isEmpty)
        #expect(session.draft(for: .menu).shopQuotedPriceText.isEmpty)
        #expect(session.draft(for: .menu).menuOrder.count == 1)

        session.switchMode(to: .shop)
        #expect(session.asset == asset)
        #expect(session.crop == crop)
        #expect(session.draft(for: .shop).shopQuotedPriceCNY == Decimal(string: "128.50"))
        #expect(session.draft(for: .shop).shopNote == "256GB boxed")
        #expect(session.draft(for: .askLio).askQuestion == "What does this sign mean?")
    }

    @Test func submitIsBlockedWithoutAssetOrAIConsent() async {
        var calls = 0
        let allowed = Flag(true)
        let deps = LioScanDependencies(
            aiProcessingAllowed: { allowed.value },
            submit: { _ in
                calls += 1
                return .ask(LioScanAskResult(summary: "ok"))
            }
        )

        let session = LioScanSession(initialMode: .askLio)
        await session.submitCurrent(using: deps)
        #expect(calls == 0)
        #expect(session.lastNotice == .noAsset)

        session.setAsset(sampleAsset())
        allowed.value = false
        await session.submitCurrent(using: deps)
        #expect(calls == 0)
        #expect(session.lastNotice == .aiProcessingNotAllowed)
        #expect(session.activeToken == nil)
        #expect(session.currentState == .idle)
    }

    @Test func lateResponseFromPreviousModeIsDiscardedEvenAfterSwitchingBack() async {
        var started = false
        var continuation: CheckedContinuation<LioScanResult, Error>?
        let deps = LioScanDependencies(
            aiProcessingAllowed: { true },
            submit: { _ in
                started = true
                return try await withCheckedThrowingContinuation { cont in
                    continuation = cont
                }
            }
        )

        let session = LioScanSession(initialMode: .askLio)
        session.setAsset(sampleAsset())
        let task = Task { await session.submitCurrent(using: deps) }
        while !started { await Task.yield() }

        session.switchMode(to: .menu)
        session.switchMode(to: .askLio)
        continuation?.resume(returning: .ask(LioScanAskResult(summary: "stale")))
        await task.value

        #expect(session.states[.askLio] == .idle)
        #expect(session.states[.menu] == .idle)
        #expect(session.activeToken == nil)
    }

    @Test func lateResponseFromPreviousCropOrRevokedConsentIsDiscarded() async {
        var continuation: CheckedContinuation<LioScanResult, Error>?
        let allowed = Flag(true)
        let deps = LioScanDependencies(
            aiProcessingAllowed: { allowed.value },
            submit: { _ in
                try await withCheckedThrowingContinuation { cont in
                    continuation = cont
                }
            }
        )

        let session = LioScanSession(initialMode: .askLio)
        session.setAsset(sampleAsset())
        let firstTask = Task { await session.submitCurrent(using: deps) }
        while continuation == nil { await Task.yield() }

        session.setCrop(.centerFocus)
        continuation?.resume(returning: .ask(LioScanAskResult(summary: "old-crop")))
        await firstTask.value
        #expect(session.states[.askLio] == .idle)

        continuation = nil
        let secondTask = Task { await session.submitCurrent(using: deps) }
        while continuation == nil { await Task.yield() }
        allowed.value = false
        continuation?.resume(returning: .ask(LioScanAskResult(summary: "after-revoke")))
        await secondTask.value
        #expect(session.states[.askLio] == .idle)
        #expect(session.activeToken == nil)
        #expect(session.lastNotice == .aiProcessingNotAllowed)
    }

    @Test func resetClearsAssetCropDraftsStatesAndInFlightToken() async {
        var continuation: CheckedContinuation<LioScanResult, Error>?
        let deps = LioScanDependencies(
            aiProcessingAllowed: { true },
            submit: { _ in
                try await withCheckedThrowingContinuation { cont in
                    continuation = cont
                }
            }
        )

        let session = LioScanSession(initialMode: .askLio)
        session.setAsset(sampleAsset(barcodes: ["123456"]))
        session.setCrop(.centerFocus)
        session.updateDraft(for: .askLio) { $0.askQuestion = "Explain" }
        session.updateDraft(for: .shop) { $0.shopQuotedPriceText = "¥99" }

        let task = Task { await session.submitCurrent(using: deps) }
        while continuation == nil { await Task.yield() }

        session.reset()
        #expect(session.asset == nil)
        #expect(session.crop == nil)
        #expect(session.activeToken == nil)
        #expect(session.lastNotice == nil)
        #expect(session.draft(for: .askLio) == LioScanModeDraft())
        #expect(session.draft(for: .shop) == LioScanModeDraft())
        #expect(session.states[.askLio] == .idle)

        continuation?.resume(returning: .ask(LioScanAskResult(summary: "late")))
        await task.value
        #expect(session.states[.askLio] == .idle)
        #expect(session.activeToken == nil)
    }

    @Test func shopLocalOnlyModeKeepsBarcodeAndUserQuoteWithoutExternalCalls() async {
        let session = LioScanSession(initialMode: .shop)
        session.setAsset(sampleAsset(source: .injected(origin: .shopping), barcodes: ["6920152401234"]))
        session.updateDraft(for: .shop) {
            $0.shopQuotedPriceText = "¥199"
            $0.shopNote = "Duty-free counter"
        }

        let deps = LioScanDependencies.localOnly(aiProcessingAllowed: { true })
        await session.submitCurrent(using: deps)

        guard case .ready(_, .shop(let summary)) = session.currentState else {
            Issue.record("Expected local shop summary")
            return
        }
        #expect(summary.barcodes == ["6920152401234"])
        #expect(summary.quotedPriceCNY == Decimal(199))
        #expect(summary.note == "Duty-free counter")
    }

    @Test func cameraPermissionSplitsDeniedRestrictedAndHardwareUnavailable() {
        let authorized = LioScanPermissionState.resolve(
            hasCameraHardware: true, hasUsageDescription: true, authorization: .authorized
        )
        #expect(authorized == .authorized)
        #expect(authorized.canCapturePhoto)
        #expect(!authorized.opensSettings)
        #expect(authorized.noticeText(.english) == nil)

        let denied = LioScanPermissionState.resolve(
            hasCameraHardware: true, hasUsageDescription: true, authorization: .denied
        )
        #expect(denied == .cameraDenied)
        #expect(denied.prioritizesPhotoLibrary)
        #expect(denied.opensSettings)
        #expect(!denied.isUnavailable)
        #expect(denied.inputNotice(.chinese)?.opensSettings == true)

        let restricted = LioScanPermissionState.resolve(
            hasCameraHardware: true, hasUsageDescription: true, authorization: .restricted
        )
        #expect(restricted == .cameraRestricted)
        #expect(restricted.prioritizesPhotoLibrary)
        #expect(!restricted.opensSettings)
        #expect(restricted.isUnavailable)
        #expect(restricted.inputNotice(.english)?.opensSettings == false)

        let noHardware = LioScanPermissionState.resolve(
            hasCameraHardware: false, hasUsageDescription: true, authorization: .authorized
        )
        #expect(noHardware == .hardwareUnavailable)
        #expect(noHardware.prioritizesPhotoLibrary)
        #expect(!noHardware.opensSettings)
        #expect(noHardware.isUnavailable)

        let noUsageKey = LioScanPermissionState.resolve(
            hasCameraHardware: true, hasUsageDescription: false, authorization: .authorized
        )
        #expect(noUsageKey == .hardwareUnavailable)
        #expect(!noUsageKey.opensSettings)

        #expect(LioScanPermissionState.afterRequest(granted: false, updatedAuthorization: .restricted) == .cameraRestricted)
        #expect(LioScanPermissionState.afterRequest(granted: false, updatedAuthorization: .denied) == .cameraDenied)
    }

    @Test func routeParametersAndCropValidationWork() {
        #expect(LioScanMode(routeParameter: "ask") == .askLio)
        #expect(LioScanMode(routeParameter: "menu") == .menu)
        #expect(LioScanMode(routeParameter: "shop") == .shop)
        #expect(LioScanMode(routeParameter: "unknown") == nil)
        #expect(LioScanOrigin.restaurant.defaultMode == .menu)
        #expect(LioScanOrigin.shopping.defaultMode == .shop)
        #expect(LioScanOrigin.translate.defaultMode == .askLio)
        #expect(LioScanCrop(normalizedRect: .zero) == nil)
        #expect(LioScanCrop(normalizedRect: CGRect(x: 1.5, y: 1.5, width: 0.4, height: 0.4)) == nil)
        #expect(LioScanCrop(normalizedRect: CGRect(x: -0.25, y: 0.125, width: 0.75, height: 0.5))?.rect
                == CGRect(x: 0, y: 0.125, width: 0.5, height: 0.5))
    }

    @Test func menuSubtotalHelperReadsReadyMenuState() async {
        let reading = LioMenuReading(dishes: [
            sampleDish(id: "d1", nameZH: "拌面", priceText: "¥18"),
            sampleDish(id: "d2", nameZH: "清蒸鱼", priceText: "时价"),
        ])
        let session = LioScanSession(initialMode: .menu)
        session.setAsset(sampleAsset())
        let deps = LioScanDependencies.localOnly(
            aiProcessingAllowed: { true },
            menuService: LioMenuService { _ in reading }
        )
        await session.submitCurrent(using: deps)
        session.mutateMenuOrder {
            $0.add(reading.dishes[0])
            $0.add(reading.dishes[1])
        }
        let subtotal = session.menuSubtotal()
        #expect(subtotal?.knownTotal == Decimal(18))
        #expect(subtotal?.unknownPriceCount == 1)
        #expect(subtotal?.hasUnpricedItems == true)
    }

    @Test func mediaAdoptionRejectsStaleRequestAfterReplaceOrNewSelection() {
        let session = LioScanSession(initialMode: .askLio)
        var adoption = LioScanMediaAdoptionState()
        let firstAsset = sampleAsset(barcodes: ["111"])
        let secondAsset = sampleAsset(barcodes: ["222"])

        let afterReplace = adoption.begin()
        adoption.cancel()
        let committedAfterReplace = adoption.commit(
            afterReplace, asset: firstAsset, to: session, isCurrent: true, allowsAIProcessing: true
        )
        #expect(!committedAfterReplace)
        #expect(session.asset == nil)
        #expect(adoption.adoptRequest == nil)

        let first = adoption.begin()
        let second = adoption.begin()
        let committedFirst = adoption.commit(
            first, asset: firstAsset, to: session, isCurrent: true, allowsAIProcessing: true
        )
        #expect(!committedFirst)
        #expect(session.asset == nil)
        #expect(adoption.adoptRequest == second)

        adoption.complete(first)
        #expect(adoption.adoptRequest == second)

        let committedSecond = adoption.commit(
            second, asset: secondAsset, to: session, isCurrent: true, allowsAIProcessing: true
        )
        #expect(committedSecond)
        #expect(session.asset == secondAsset)
        #expect(adoption.adoptRequest == nil)
    }

    @Test func mediaAdoptionRejectsLateAssetAfterRevokeOrDisappear() {
        let session = LioScanSession(initialMode: .askLio)
        session.setAsset(sampleAsset(barcodes: ["existing"]))
        session.updateDraft(for: .askLio) { $0.askQuestion = "Old question" }

        var adoption = LioScanMediaAdoptionState()
        let revoked = adoption.begin()
        adoption.retireAll(in: session)
        #expect(session.asset == nil)
        #expect(session.draft(for: .askLio) == LioScanModeDraft())
        #expect(adoption.adoptRequest == nil)
        // Even if consent were flipped back on before the stale decode returned, its token is gone.
        let committedAfterRevoke = adoption.commit(
            revoked, asset: sampleAsset(barcodes: ["late"]), to: session, isCurrent: true, allowsAIProcessing: true
        )
        #expect(!committedAfterRevoke)
        #expect(session.asset == nil)

        let pending = adoption.begin()
        let committedWithoutConsent = adoption.commit(
            pending, asset: sampleAsset(), to: session, isCurrent: true, allowsAIProcessing: false
        )
        let committedNotCurrent = adoption.commit(
            pending, asset: sampleAsset(), to: session, isCurrent: false, allowsAIProcessing: true
        )
        #expect(!committedWithoutConsent)
        #expect(!committedNotCurrent)
        #expect(session.asset == nil)

        adoption.cancel()
        let committedAfterDisappear = adoption.commit(
            pending, asset: sampleAsset(), to: session, isCurrent: true, allowsAIProcessing: true
        )
        #expect(!committedAfterDisappear)
        #expect(session.asset == nil)
    }

    @Test func shopQuotedPriceTextClampsToMaximumLength() {
        let session = LioScanSession(initialMode: .shop)
        session.updateDraft(for: .shop) {
            $0.shopQuotedPriceText = String(repeating: "9", count: LioMenuSubtotal.maxPriceTextLength + 20)
        }
        #expect(session.draft(for: .shop).shopQuotedPriceText.count == LioMenuSubtotal.maxPriceTextLength)
    }

    @Test func scanCopyAndFailuresCoverAllSevenLanguages() {
        let allFailures: [LioScanFailure] = [
            .noAsset, .aiProcessingNotAllowed, .serviceUnavailable, .offline,
            .timedOut, .quota, .signInRequired, .unreadableImage, .noText,
        ]
        let permissionStates: [LioScanPermissionState] = [.cameraDenied, .cameraRestricted, .hardwareUnavailable]

        for language in LioLanguage.allCases {
            for mode in LioScanMode.allCases {
                #expect(!mode.title(language).trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
                #expect(!mode.preCaptureHint(language).trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
                #expect(!mode.primaryActionTitle(language).trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
                if language != .english && language != .chinese {
                    #expect(mode.preCaptureHint(language) != mode.preCaptureHint(.english))
                    #expect(mode.preCaptureHint(language) != mode.preCaptureHint(.chinese))
                }
            }
            for state in permissionStates {
                let notice = state.noticeText(language) ?? ""
                #expect(!notice.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
                if language != .english && language != .chinese {
                    #expect(notice != state.noticeText(.english))
                }
            }
            #expect(LioScanPermissionState.notDetermined.noticeText(language) == nil)
            #expect(LioScanPermissionState.authorized.noticeText(language) == nil)

            for failure in allFailures {
                let msg = failure.message(language)
                #expect(!msg.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
                if language != .english && language != .chinese {
                    #expect(msg != failure.message(.english), "Untranslated \(failure) for \(language.bcp47)")
                }
            }

            let uiStrings = [
                LioScanCopy.navigationTitle(language),
                LioScanCopy.modePickerLabel(language),
                LioScanCopy.orderCardTitle(language),
                LioScanCopy.takePhoto(language),
                LioScanCopy.chooseFromLibrary(language),
                LioScanCopy.selectCenter(language),
                LioScanCopy.useFullPhoto(language),
                LioScanCopy.replace(language),
                LioScanCopy.askQuestionLabel(language),
                LioScanCopy.askQuestionPlaceholder(language),
                LioScanCopy.menuModeHint(language),
                LioScanCopy.shopToolsLabel(language),
                LioScanCopy.recordedQuote("¥128", language: language),
                LioScanCopy.barcodes("6901234567890", language: language),
                LioScanCopy.shopLocalNoteOnly(language),
                LioScanCopy.unreadableDish(language),
                LioScanCopy.priceToConfirm(language),
                LioScanCopy.confirmableSubtotal(language),
                LioScanCopy.showStaff(language),
                LioScanCopy.openSettings(language),
            ]
            for value in uiStrings {
                #expect(!value.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty, "empty scan copy for \(language.bcp47)")
            }
            if language != .english && language != .chinese {
                #expect(LioScanCopy.menuModeHint(language) != LioScanCopy.menuModeHint(.english))
                #expect(LioScanCopy.shopLocalNoteOnly(language) != LioScanCopy.shopLocalNoteOnly(.english))
            }
        }
    }
}
