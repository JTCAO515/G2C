import Foundation
import Testing
@testable import CJLioUser

@MainActor struct LioShowCardBrightnessTests {
    private final class Screen: LioShowCardScreen {
        var brightness: CGFloat = 0.37
    }

    @Test func flipBackRestoresTheValueBeforePresentation() {
        let (brightness, screen) = brightCard()
        brightness.setShowing(true)
        brightness.setShowing(false)
        #expect(screen.brightness == 0.37)
    }

    @Test func disappearanceRestoresBrightness() {
        let (brightness, screen) = brightCard()
        brightness.disappear()
        #expect(screen.brightness == 0.37)
    }

    @Test func backgroundAndWindowMovementRestoreTheOriginalScreen() {
        let (brightness, screen) = brightCard()
        brightness.setActive(false)
        #expect(screen.brightness == 0.37)
        brightness.setActive(true)
        let next = Screen()
        next.brightness = 0.66
        brightness.attach(next)
        #expect(screen.brightness == 0.37)
        #expect(next.brightness == 1)
        brightness.setShowing(false)
        #expect(next.brightness == 0.66)
    }

    private func brightCard() -> (LioShowCardBrightness, Screen) {
        let brightness = LioShowCardBrightness()
        let screen = Screen()
        brightness.attach(screen)
        brightness.setActive(true)
        brightness.setShowing(true)
        #expect(screen.brightness == 1)
        return (brightness, screen)
    }
}
