// swift-tools-version: 6.1
import PackageDescription

// Sibling packages and the ios/ root package from this repository (ADR-0004: the commit is the pin).
let modules = ".."

let package = Package(
    name: "CJShell",
    platforms: [.iOS(.v17), .macOS(.v14)],
    products: [
        .library(name: "CJShell", targets: ["CJShell"]),
        .library(name: "CJLioUser", targets: ["CJLioUser"]),
        .library(name: "CJLioLiveActivity", targets: ["CJLioLiveActivity"])
    ],
    dependencies: [.package(path: "../CJStrictJSON"), .package(path: "../CJFeasibilityClient"), .package(path: "\(modules)/CJAuth"), .package(path: "\(modules)/CJMemoryClient"), .package(path: "\(modules)/CJTripClient"), .package(path: "\(modules)/CJManualPreviewClient"), .package(path: "\(modules)/CJNeedsClient"), .package(path: "\(modules)/CJFeedbackClient"), .package(path: "\(modules)/CJRunClient"), .package(path: "\(modules)/CJUsageClient"), .package(path: "\(modules)/CJMessageClient"), .package(path: "\(modules)/CJOfflineTrip"), .package(path: "\(modules)/CJCleanupClient"), .package(path: "../..")],
    targets: [
        .target(name: "CJShell", dependencies: [.product(name: "CJFeasibilityClient", package: "CJFeasibilityClient"), .product(name: "CJAuth", package: "CJAuth"), .product(name: "CJMemoryClient", package: "CJMemoryClient"), .product(name: "CJTripClient", package: "CJTripClient"), .product(name: "CJManualPreviewClient", package: "CJManualPreviewClient"), .product(name: "CJNeedsClient", package: "CJNeedsClient"), .product(name: "CJFeedbackClient", package: "CJFeedbackClient"), .product(name: "CJRunClient", package: "CJRunClient"), .product(name: "CJUsageClient", package: "CJUsageClient"), .product(name: "CJOfflineTrip", package: "CJOfflineTrip"), .product(name: "CJCleanupClient", package: "CJCleanupClient"), .product(name: "CJAuthSupabase", package: "CJAuth"), .product(name: "CJSession", package: "CJAuth"), .product(name: "CJMessageClient", package: "CJMessageClient"), .product(name: "CJMessageHTTP", package: "CJMessageClient"), .product(name: "CJMessageKeyBridge", package: "CJMessageClient"), .product(name: "CJAPI", package: "ios"), "CJLioUser"], resources: [.copy("Resources/BrandAvatar.png")]),
        .target(name: "CJLioLiveActivity", path: "Sources/CJLioUser/LiveActivity"),
        .target(name: "CJLioUser", dependencies: ["CJLioLiveActivity", .product(name: "CJStrictJSON", package: "CJStrictJSON"), .product(name: "CJRunClient", package: "CJRunClient"), .product(name: "CJMessageHTTP", package: "CJMessageClient"), .product(name: "CJTripClient", package: "CJTripClient")], exclude: ["LiveActivity", "Resources/Redesign/NOTICE.md", "Resources/SignInFonts/NOTICE.md"], resources: [.process("Resources/LioAssets.xcassets"), .process("Resources/LioSignInPhotos.xcassets"), .copy("Resources/Splash/LioSplash.mov"), .copy("Resources/LioMotion"), .process("Resources/LioBuildUpdates.v1.json"), .process("Resources/LocalSupportDirectory.v1.json"), .process("Resources/LioConsulateDirectory.v1.json"), .process("Resources/LioArrivalRules.v1.json"), .process("Resources/LioBusinessGuangzhou.v1.json"), .process("Resources/LioBusinessFlows.v1.json"), .process("Resources/LioTransportHubs.v1.json"), .process("Resources/LioTodoContent.v1.json"), .process("Resources/LioPlaceSamples.v1.json"), .process("Resources/LioPlaces.v1.json"), .process("Resources/LioAudioGuideTours.v1.json"), .process("Resources/LioTripMapAssets.xcassets"), .copy("Resources/Metro"), .copy("Resources/Ride"), .copy("Resources/I18n"), .copy("Resources/PlaceThumbs"), .process("Resources/Redesign/RedesignAssets.xcassets"), .process("Resources/Redesign/assets.v1.json"), .process("Resources/Redesign/LioHowTo.v1.json"), .copy("Resources/Redesign/Fonts"), .copy("Resources/SignInFonts/Roboto[wdth,wght].ttf"), .copy("Resources/SignInFonts/OFL.txt")]),
        .testTarget(name: "CJShellTests", dependencies: ["CJShell"]),
        .testTarget(name: "CJLioUserTests", dependencies: ["CJLioUser", .product(name: "CJMessageHTTP", package: "CJMessageClient"), .product(name: "CJTripClient", package: "CJTripClient")])
    ]
)
