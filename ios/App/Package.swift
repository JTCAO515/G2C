// swift-tools-version: 6.0
import PackageDescription

let package = Package(name: "G2CDevelopmentConfiguration", defaultLocalization: "en", platforms: [.macOS(.v14)],
    dependencies: [.package(path: "../Modules/CJStrictJSON")], targets: [
    .target(name: "G2CDevelopmentConfiguration", dependencies: [.product(name: "CJStrictJSON", package: "CJStrictJSON")], path: ".",
        exclude: ["Acceptance", "Tests", "CJProbeApp.swift", "DevelopmentTripHost.swift", "DevelopmentControlRecordStore.swift", "DemoBetaApp.swift", "DemoInviteClient.swift", "AccountSignInClient.swift", "G2CAppShortcuts.swift", "LioChatPositionBinding.swift", "LioChatPositionStore.swift", "Info.plist", "Development.entitlements", "Beta.entitlements", "PrivacyInfo.xcprivacy", "AppStore.xcconfig", "Signing.xcconfig.example", "README.md", "de.lproj", "en.lproj", "es.lproj", "fr.lproj", "ja.lproj", "ko.lproj", "ru.lproj", "zh-Hans.lproj"],
        sources: ["DevelopmentSessionConfiguration.swift", "DemoBetaConfiguration.swift", "AccountSignInConfiguration.swift"]),
    .testTarget(name: "G2CDevelopmentConfigurationTests", dependencies: ["G2CDevelopmentConfiguration"], path: "Tests")
])
