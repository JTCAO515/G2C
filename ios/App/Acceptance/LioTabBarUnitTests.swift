import XCTest
import SwiftUI
import UIKit
import CJLioUser

/// 2026-12-07: Lio's tabs are a floating SwiftUI bar (`LioFloatingTabBar`); the native bar stays hidden and Lio no
/// longer restyles any `UITabBar`. Order, labels and selection are checked in `LioTabBarUITests`.
@MainActor final class LioTabBarColorUnitTests: XCTestCase {
    func testNativeTabBarIsHiddenInBothLanguagesAndAppearances() throws {
        let scene = try XCTUnwrap(UIApplication.shared.connectedScenes.compactMap { $0 as? UIWindowScene }.first)
        for language in [LioLanguage.english, .chinese] {
            for dark in [false, true] {
                let style: UIUserInterfaceStyle = dark ? .dark : .light
                let before = unrelatedAppearance(scene: scene, style: style)
                let appeared = expectation(description: "Lio Home appeared")
                let window = UIWindow(windowScene: scene)
                window.overrideUserInterfaceStyle = style
                let host = UIHostingController(rootView:
                    LioHome(language: language, service: .unavailable, isDemo: true,
                            savedMemory: AnyView(Text("Sample memory")), showsTools: true) { EmptyView() }
                        .background(TabTestAppearanceNotice { appeared.fulfill() }.frame(width: 0, height: 0))
                )
                window.rootViewController = host
                window.makeKeyAndVisible()
                defer { window.isHidden = true }
                XCTAssertEqual(XCTWaiter.wait(for: [appeared], timeout: 5), .completed)
                host.view.layoutIfNeeded()
                let tabs = try XCTUnwrap(tabController(in: host))
                let hidden = XCTNSPredicateExpectation(predicate: NSPredicate { _, _ in
                    tabs.tabBar.isHidden || tabs.tabBar.alpha == 0 || tabs.tabBar.window == nil
                }, object: nil)
                XCTAssertEqual(XCTWaiter.wait(for: [hidden], timeout: 5), .completed, "the native bar is hidden")
                window.isHidden = true
                XCTAssertEqual(unrelatedAppearance(scene: scene, style: style), before,
                               "Lio must not change another native TabView's appearance")
            }
        }
    }

    private func tabController(in parent: UIViewController) -> UITabBarController? {
        if let tabs = parent as? UITabBarController { return tabs }
        return parent.children.lazy.compactMap { self.tabController(in: $0) }.first
    }

    private func unrelatedAppearance(scene: UIWindowScene, style: UIUserInterfaceStyle) -> [String] {
        let window = UIWindow(windowScene: scene)
        window.overrideUserInterfaceStyle = style
        let tabs = UITabBarController()
        tabs.viewControllers = [UIViewController(), UIViewController()]
        window.rootViewController = tabs
        window.makeKeyAndVisible()
        tabs.view.layoutIfNeeded()
        let traits = UITraitCollection(userInterfaceStyle: style)
        func value(_ color: UIColor?) -> String {
            guard let color else { return "unset" }
            return color.resolvedColor(with: traits).description
        }
        let bar = tabs.tabBar
        var result = [value(bar.unselectedItemTintColor)]
        for item in [bar.standardAppearance.stackedLayoutAppearance, bar.standardAppearance.inlineLayoutAppearance,
                     bar.standardAppearance.compactInlineLayoutAppearance] {
            result += [value(item.normal.iconColor), value(item.normal.titleTextAttributes[.foregroundColor] as? UIColor)]
        }
        window.isHidden = true
        return result
    }
}

private struct TabTestAppearanceNotice: UIViewControllerRepresentable {
    let appeared: @MainActor () -> Void
    func makeUIViewController(context: Context) -> NoticeController { NoticeController(appeared: appeared) }
    func updateUIViewController(_ controller: NoticeController, context: Context) {}
    final class NoticeController: UIViewController {
        private var appeared: (@MainActor () -> Void)?
        init(appeared: @escaping @MainActor () -> Void) { self.appeared = appeared; super.init(nibName: nil, bundle: nil) }
        @available(*, unavailable) required init?(coder: NSCoder) { fatalError() }
        override func viewDidAppear(_ animated: Bool) {
            super.viewDidAppear(animated)
            let callback = appeared; appeared = nil; callback?()
        }
    }
}
