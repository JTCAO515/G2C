import Foundation

@MainActor protocol LioShowCardScreen: AnyObject {
    var brightness: CGFloat { get set }
}

/// One card temporarily owns the brightness of the screen it is shown on.
@MainActor final class LioShowCardBrightness {
    private var screen: (any LioShowCardScreen)?
    private var previous: CGFloat?
    private var showing = false
    private var active = false

    func attach(_ next: (any LioShowCardScreen)?) {
        guard screen !== next else { return }
        restore()
        screen = next
        update()
    }

    func setShowing(_ value: Bool) {
        showing = value
        update()
    }

    func setActive(_ value: Bool) {
        active = value
        update()
    }

    func disappear() {
        showing = false
        active = false
        attach(nil)
    }

    private func update() {
        guard showing, active, let screen else {
            restore()
            return
        }
        guard previous == nil else { return }
        previous = screen.brightness
        screen.brightness = 1
    }

    private func restore() {
        if let previous {
            screen?.brightness = previous
            self.previous = nil
        }
    }
}
