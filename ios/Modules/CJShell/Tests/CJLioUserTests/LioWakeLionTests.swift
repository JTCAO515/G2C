import Foundation
import Testing
@testable import CJLioUser

/// Build 60 feedback (JT 2026-12-03): the launch image and the eye-dotting ceremony show the lion-dance head.
struct LioWakeLionTests {
    @Test func eachDottedEyeOpensTheLionsEyesFurtherAndTheSmileStays() {
        typealias Frame = LioWakeLionFrame
        #expect(Frame.showing(dotted: 0, blinking: false, smiling: false) == .closed)
        #expect(Frame.showing(dotted: 1, blinking: false, smiling: false) == .half)
        #expect(Frame.showing(dotted: 2, blinking: false, smiling: false) == .open)
        #expect(Frame.showing(dotted: 2, blinking: true, smiling: false) == .half, "a blink passes through half open")
        #expect(Frame.showing(dotted: 2, blinking: false, smiling: true) == .smile)
        #expect(Frame.showing(dotted: 2, blinking: true, smiling: true) == .smile)
        #expect(Frame.showing(dotted: 0, blinking: true, smiling: false) == .closed, "asleep until an eye is dotted")
    }

    @Test func theFourFramesAreInTheManifestAndDistinct() {
        let ids = LioWakeLionFrame.allCases.map(\.assetID)
        #expect(ids == ["lio.eyes.closed", "lio.eyes.half", "lio.eyes.open", "lio.eyes.smile"])
        let assets = ids.compactMap { LioRedesignAssets.asset(id: $0)?.asset }
        #expect(assets.count == 4)
        #expect(Set(assets).count == 4)
    }

    @Test func theEyeTargetsSitOnTheFaceLeftAndRightOfTheMiddle() {
        let left = LioWakeLionFrame.leftEye, right = LioWakeLionFrame.rightEye
        #expect(left.x > 0.15 && left.x < 0.5)
        #expect(right.x > 0.5 && right.x < 0.85)
        #expect(abs((left.x + right.x) / 2 - 0.5) < 0.02, "mirrored about the middle")
        #expect(left.y == right.y && left.y > 0.4 && left.y < 0.8)
    }

    /// The system launch screen and the first frame both read the image set named `LaunchSeal`; it now holds the
    /// sleeping lion at 160 pt (2x and 3x), the same for light and dark.
    @Test func theLaunchImageSetHoldsTheSleepingLionAtTwoScales() throws {
        var ios = URL(fileURLWithPath: #filePath)
        for _ in 0..<5 { ios.deleteLastPathComponent() }
        let set = ios.appendingPathComponent("Branding/LaunchAssets.xcassets/LaunchSeal.imageset")
        let contents = try #require(JSONSerialization.jsonObject(
            with: Data(contentsOf: set.appendingPathComponent("Contents.json"))) as? [String: Any])
        let images = try #require(contents["images"] as? [[String: Any]])
        #expect(images.map { $0["scale"] as? String } == ["2x", "3x"])
        #expect(images.allSatisfy { $0["appearances"] == nil })
        for image in images {
            let name = try #require(image["filename"] as? String)
            let size = try #require(try FileManager.default.attributesOfItem(
                atPath: set.appendingPathComponent(name).path)[.size] as? Int)
            #expect(size > 10_000 && size < 600_000, "\(name)")
        }
    }
}
