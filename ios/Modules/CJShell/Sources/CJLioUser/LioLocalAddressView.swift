#if os(iOS)
import SwiftUI
import UIKit

struct LioLocalAddressView: View {
    let language: LioLanguage
    let resolve: @MainActor () async -> LioLocalAddressResult
    @State private var request: UUID?
    @State private var outcome: LioLocalAddressResult?

    @Environment(\.openURL) private var openURL

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.md) {
                Text(language.text("When you tap, your location is sent to our server, rounded to about 100 m, and looked up with Gaode (AMap). The address may not be your exact door.",
                                   "点按后，你的位置会发到我们的服务器，降到约 100 米精度后交给高德找地址。地址不一定精确到门口。"))
                    .font(.footnote)
                    .foregroundStyle(LioTheme.inkSecondary)
                if let outcome { result(outcome) }
                if request != nil {
                    ProgressView(language.text("Finding your address…", "正在查找地址…"))
                }
                Button(action: start) {
                    Label(outcome == nil ? language.text("Find my address", "查看我的地址")
                                         : language.text("Find it again", "再找一次"), systemImage: "location")
                }
                .buttonStyle(LioSecondaryButtonStyle())
                .disabled(request != nil)
                .accessibilityIdentifier("lio.support.location.lookup")
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            .padding(18)
        }
        .foregroundStyle(LioTheme.ink)
        .background(LioTheme.paper)
        .navigationTitle(language.text("Where Am I?", "我在哪"))
        .navigationBarTitleDisplayMode(.inline)
        .task(id: request) {
            guard request != nil else { return }
            let found = await resolve()
            guard !Task.isCancelled else { return }
            outcome = found
            request = nil
        }
    }

    private func start() {
        outcome = nil
        request = UUID()
    }

    @ViewBuilder private func result(_ outcome: LioLocalAddressResult) -> some View {
        if case .address(let address) = outcome {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
                Text(address)
                    .font(.largeTitle.bold())
                    .textSelection(.enabled)
                    .accessibilityIdentifier("lio.support.location.address")
                Button {
                    UIPasteboard.general.string = address
                } label: {
                    Label(language.text("Copy address", "复制地址"), systemImage: "doc.on.doc")
                        .frame(minHeight: 44)
                }
                .buttonStyle(.plain)
                .accessibilityIdentifier("lio.support.location.copy")
            }
            .padding(LioTheme.Spacing.md)
            .frame(maxWidth: .infinity, alignment: .leading)
            .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
        } else if let message = outcome.message(language) {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                Text(message)
                    .foregroundStyle(LioTheme.inkSecondary)
                    .accessibilityIdentifier("lio.support.location.problem")
                if outcome == .consentNeeded {
                    LioLocationConsentButton(language: language, allowed: start)
                }
                if outcome == .outsideMainland {
                    HStack(spacing: 8) {
                        ForEach(LioMainlandPreviewCity.allCases) { city in
                            Button(city.buttonTitle(language)) {
                                self.outcome = .address(city.addressZH)
                            }
                            .buttonStyle(.borderedProminent)
                            .tint(LioTheme.vermilion)
                            .frame(minHeight: 44)
                            .accessibilityIdentifier("lio.support.location.preview.\(city.rawValue)")
                        }
                    }
                }
                if outcome == .noPosition, let url = URL(string: UIApplication.openSettingsURLString) {
                    Button(language.text("Open Settings", "打开设置")) { openURL(url) }
                        .frame(minHeight: 44)
                }
            }
        }
    }
}
#if DEBUG
#Preview {
    NavigationStack {
        LioLocalAddressView(language: .english) {
            .address("北京市东城区景山前街4号")
        }
    }
}
#endif
#endif
