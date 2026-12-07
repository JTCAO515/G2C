#if os(iOS)
import AuthenticationServices
import SwiftUI

// #1934: only Apple's button class is used here. Asking Apple for a sign-in belongs to
// the App target; a test keeps it out of this file.

/// Apple's system Sign in with Apple button as a plain control: a tap only reports back, so the consent page still comes
/// first and the request itself stays in the App target.
struct LioAppleIDButton: View {
    let height: CGFloat
    let action: () -> Void
    @Environment(\.colorScheme) private var scheme

    var body: some View {
        // The style is fixed when the button is made, so a new one is made when the appearance changes.
        Representable(style: scheme == .dark ? .white : .black, height: height, action: action).id(scheme)
    }

    private struct Representable: UIViewRepresentable {
        let style: ASAuthorizationAppleIDButton.Style
        let height: CGFloat
        let action: () -> Void

        func makeCoordinator() -> Coordinator { Coordinator(action: action) }

        func makeUIView(context: Context) -> ASAuthorizationAppleIDButton {
            let button = ASAuthorizationAppleIDButton(authorizationButtonType: .signIn, authorizationButtonStyle: style)
            button.cornerRadius = height / 2
            button.addTarget(context.coordinator, action: #selector(Coordinator.tapped), for: .touchUpInside)
            button.isAccessibilityElement = false  // the SwiftUI wrapper speaks in the App language
            return button
        }

        func updateUIView(_ button: ASAuthorizationAppleIDButton, context: Context) {
            button.cornerRadius = height / 2
            // SwiftUI's .disabled only changes the environment; the UIKit control has to be told itself.
            button.isEnabled = context.environment.isEnabled
            context.coordinator.action = action
            context.coordinator.enabled = context.environment.isEnabled
        }

        final class Coordinator: NSObject {
            var action: () -> Void
            var enabled = true
            init(action: @escaping () -> Void) { self.action = action }
            @objc func tapped() { if enabled { action() } }
        }
    }
}
#endif
