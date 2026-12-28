import Foundation
import Testing
@testable import CJLioUser

/// #1883 P4: formal sign-in is off unless the build says YES (release.on turns it on per build), and the screen module itself never
/// talks to the network or to Apple/Google.
struct LioFormalSignInTests {
    private static let ios = URL(fileURLWithPath: #filePath)
        .deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()
        .deletingLastPathComponent().deletingLastPathComponent()

    @Test func theSwitchIsOffUnlessTheBuildSaysYES() {
        #expect(LioFormalSignInFeature.infoKey == "G2CFormalSignInEnabled")
        #expect(LioFormalSignInFeature.enabled(infoValue: "YES"))
        for value: Any? in [nil, "", "NO", "yes", "1", true, 1, "$(G2C_FORMAL_SIGNIN_ENABLED)"] {
            #expect(!LioFormalSignInFeature.enabled(infoValue: value))
        }
    }

    @Test func flagComesFromABuildSettingThatOnlyTheReleaseTurnsOn() throws {
        let plist = try String(contentsOf: Self.ios.appendingPathComponent("App/Info.plist"), encoding: .utf8)
        let project = try String(contentsOf: Self.ios.appendingPathComponent("CJProbeApp.xcodeproj/project.pbxproj"), encoding: .utf8)
        #expect(plist.contains("<key>G2CFormalSignInEnabled</key><string>$(G2C_FORMAL_SIGNIN_ENABLED)</string>"))
        #expect(!project.contains("G2C_FORMAL_SIGNIN_ENABLED"), "off unless the release script passes it")
        let manifestURL = Self.ios.deletingLastPathComponent().appendingPathComponent("tooling/release/app_flags.json")
        let manifest = try #require(JSONSerialization.jsonObject(with: Data(contentsOf: manifestURL)) as? [String: Any])
        let flags = try #require(manifest["flags"] as? [[String: String]])
        #expect(flags.contains(["setting": "G2C_FORMAL_SIGNIN_ENABLED", "plist": "G2CFormalSignInEnabled"]))
        let release = try #require(manifest["release"] as? [String: Any])
        // ADR-0011 section 8 leaves the default to the coordinator: 总控 12-08 为内部构建 61 定，用于 JT 真机验收正式登录；只发 TestFlight 内部组.
        // A build for external testers or review decides again (google and apple both on or both off).
        #expect(((release["on"] as? [String]) ?? []).contains("G2C_FORMAL_SIGNIN_ENABLED"))
    }

    @Test func localChecksOnlyShapeTheInput() {
        #expect(LioFormalInput.email(" trip@example.com ") == "trip@example.com")
        for bad in ["", "trip", "trip@", "@example.com", "trip@example", "trip@.com", "trip@example.", "a b@c.de", "a@b@c.de"] {
            #expect(LioFormalInput.email(bad) == nil, "\(bad)")
        }
        #expect(LioFormalInput.code("012 345") == "012345")
        for bad in ["", "12345", "1234567", "12a456", "１２３４５６"] { #expect(LioFormalInput.code(bad) == nil, "\(bad)") }
    }

    @Test func refusalsHaveMessagesInBothLanguagesThatNeverSayWhetherACodeWasSent() {
        let all: [LioFormalFailure] = [.denied, .notOpen, .unavailable, .invalidEmail, .invalidCode, .providerUnreachable,
                                       .providerDenied]
        for failure in all {
            #expect(!failure.message(.english).isEmpty && !failure.message(.chinese).isEmpty)
            #expect(failure.message(.english) != failure.message(.chinese))
        }
        // An Apple or Google refusal involved no code, so its message must not mention one (C8 review).
        #expect(!LioFormalFailure.providerDenied.message(.chinese).contains("验证码"))
        #expect(!LioFormalFailure.providerDenied.message(.english).lowercased().contains("code"))
    }

    /// Both button kinds (Apple's system button and the drawn Google / email ones, #1934) say "Coming soon" only
    /// while they are placeholders: a working formal channel must not announce itself as not open yet.
    @Test func comingSoonHintOnlyOnPlaceholderButtons() throws {
        let url = Self.ios.appendingPathComponent("Modules/CJShell/Sources/CJLioUser/LioSignInScreen.swift")
        let text = try String(contentsOf: url, encoding: .utf8)
        let start = try #require(text.range(of: "struct LioSignInChannelButton: View {"))
        let end = try #require(text.range(of: "@ViewBuilder private var mark", range: start.upperBound..<text.endIndex))
        let button = String(text[start.lowerBound..<end.lowerBound])
        #expect(button.components(separatedBy: ".accessibilityHint(hint)").count - 1 == 2, "Apple and drawn branches")
        #expect(button.components(separatedBy: ".accessibilityHint(").count - 1 == 2)
        #expect(button.contains(#"private var hint: String { placeholder ? LioSignInACopy.comingSoonTitle(language) : "" }"#))
    }

    /// While a sign-in runs the channels are disabled. SwiftUI's .disabled does not reach Apple's UIKit button, so the
    /// wrapper passes it on and also ignores taps and the VoiceOver action; the sign-in start refuses a second one (no consent page stands in front of it, JT 12-15).
    @Test func appleSystemButtonHonoursDisabled() throws {
        let sources = Self.ios.appendingPathComponent("Modules/CJShell/Sources/CJLioUser")
        let apple = try String(contentsOf: sources.appendingPathComponent("LioAppleIDButton.swift"), encoding: .utf8)
        #expect(apple.contains("button.isEnabled = context.environment.isEnabled"))
        #expect(apple.contains("@objc func tapped() { if enabled { action() } }"))
        let screen = try String(contentsOf: sources.appendingPathComponent("LioSignInScreen.swift"), encoding: .utf8)
        #expect(screen.contains(".accessibilityAction { if isEnabled { action() } }"))
        let invitation = try String(contentsOf: sources.appendingPathComponent("LioInvitationView.swift"), encoding: .utf8)
        #expect(invitation.contains("guard !isBusy, !formalBusy else { pendingPassword = nil; return }"))
    }

    /// Tokens, nonces and network calls belong to the App target; this module only shows pages and calls back.
    @Test func screenModuleHoldsNoNetworkOrProviderCode() throws {
        let sources = Self.ios.appendingPathComponent("Modules/CJShell/Sources/CJLioUser")
        for name in ["LioFormalSignIn.swift", "LioInvitationView.swift"] {
            let text = try String(contentsOf: sources.appendingPathComponent(name), encoding: .utf8)
            for forbidden in ["URLSession", "URLRequest", "AuthenticationServices", "ASAuthorization",
                              "ASWebAuthenticationSession", "UserDefaults", "@AppStorage", "Keychain", "id_token", "nonce"] {
                #expect(!text.contains(forbidden), "\(name): \(forbidden)")
            }
        }
    }
}
