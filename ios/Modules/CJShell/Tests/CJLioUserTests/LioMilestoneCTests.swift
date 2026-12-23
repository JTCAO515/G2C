import Foundation
import Testing
@testable import CJLioUser

struct LioMilestoneCTests {
    @Test func memoryToastDecodesAndEnforcesIsolation() throws {
        let validEffect = #"lio_blocks:{"version":"blocks.1","blocks":[{"type":"text","body":"Noted."},{"type":"memory_toast","toast_id":"toast_r1","summary":"Remembered relaxed pace.","scope":"long_term","subject":"self","actions":["undo","dismiss"]}]}"#
        let payload = try #require(LioAnswerBlocksPayload.fromEffect(validEffect))
        #expect(payload.blocks.count == 2)
        guard case let .memoryToast(toast) = payload.blocks[1] else {
            Issue.record("Expected memoryToast block")
            return
        }
        #expect(toast.toastID == "toast_r1")
        #expect(toast.scope == .longTerm)
        #expect(toast.subject == .selfSubject)
        #expect(toast.actions == [.undo, .dismiss])
        #expect(!payload.blocks[1].isPrimaryVisual)

        // Round-trip encode/decode preserves memory_toast.
        let encoded = try JSONEncoder().encode(payload)
        let roundTrip = try JSONDecoder().decode(LioAnswerBlocksPayload.self, from: encoded)
        #expect(roundTrip == payload)

        // Companion long_term toast is rejected by isolation check.
        let invalidDict: [String: Any] = [
            "type": "memory_toast",
            "toast_id": "toast_bad",
            "summary": "Wife avoids beef",
            "scope": "long_term",
            "subject": "companion",
            "actions": ["undo", "dismiss"],
        ]
        #expect(LioAnswerBlock(invalidDict) == nil)
    }

    @Test func memoryToastStateTransitionsAreControlled() {
        let toast = LioAnswerBlock.MemoryToast(
            toastID: "toast_pace",
            summary: "Prefer slow mornings",
            scope: .longTerm,
            subject: .selfSubject,
            actions: [.undo, .dismiss]
        )
        var undoneState = LioMemoryToastState(toast)
        #expect(undoneState.isVisible && undoneState.canUndo && undoneState.canDismiss)
        undoneState.undo()
        #expect(undoneState.phase == .undone)
        #expect(!undoneState.canUndo && !undoneState.canDismiss)
        undoneState.dismiss()
        #expect(undoneState.phase == .undone)

        var dismissedState = LioMemoryToastState(toast)
        dismissedState.dismiss()
        #expect(dismissedState.phase == .dismissed)
        dismissedState.undo()
        #expect(dismissedState.phase == .dismissed)
    }

    @Test func scanVisualInputBridgesThreeInputKinds() throws {
        let crop = try #require(LioScanVisualInput(
            mode: .menu,
            inputKind: .imageCrop,
            cropLabel: "Kung Pao Chicken",
            ocrExcerpt: "宫保鸡丁 38元"
        ))
        #expect(crop.toHarnessPayload()["scan_mode"] == "menu")
        #expect(crop.toHarnessPayload()["input_kind"] == "image_crop")

        let barcode = try #require(LioScanVisualInput(
            mode: .shop,
            inputKind: .barcode,
            barcode: "6901234567890"
        ))
        #expect(barcode.toHarnessPayload()["barcode"] == "6901234567890")

        let quote = try #require(LioScanVisualInput(
            mode: .shop,
            inputKind: .manualQuote,
            quotedPriceCNY: "280.00"
        ))
        #expect(quote.toHarnessPayload()["quoted_price_cny"] == "280.00")

        // Invalid quote or empty barcode rejected cleanly.
        #expect(LioScanVisualInput(mode: .shop, inputKind: .manualQuote, quotedPriceCNY: "-10") == nil)
        #expect(LioScanVisualInput(mode: .shop, inputKind: .barcode, barcode: "bad barcode!") == nil)
    }
}
