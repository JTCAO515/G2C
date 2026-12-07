// swift-tools-version: 6.0
import PackageDescription

let package = Package(name: "G2CDevelopmentConfiguration", platforms: [.macOS(.v14)],
    dependencies: [.package(path: "../Modules/CJStrictJSON")], targets: [
    .target(name: "G2CDevelopmentConfiguration", dependencies: [.product(name: "CJStrictJSON", package: "CJStrictJSON")], path: ".",
        exclude: ["Acceptance", "Tests", "CJProbeApp.swift", "DevelopmentTripHost.swift", "DemoBetaApp.swift", "DemoInviteClient.swift", "AccountSignInClient.swift", "Info.plist", "Development.entitlements", "Beta.entitlements", "PrivacyInfo.xcprivacy"],
        sources: ["DevelopmentSessionConfiguration.swift", "DemoBetaConfiguration.swift", "AccountSignInConfiguration.swift"]),
    .testTarget(name: "G2CDevelopmentConfigurationTests", dependencies: ["G2CDevelopmentConfiguration"], path: "Tests")
])
