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
                Text(language.pick(
                    en: "When you tap, your location is sent to our server, rounded to about 100 m, and looked up with Gaode (AMap). The address may not be your exact door.",
                    zh: "点按后，你的位置会发到我们的服务器，降到约 100 米精度后交给高德找地址。地址不一定精确到门口。",
                    fr: "Lorsque vous appuyez, votre position est envoyée à notre serveur, arrondie à environ 100 m, puis recherchée via Gaode (AMap). L’adresse peut ne pas correspondre exactement à votre porte.",
                    ja: "タップすると位置情報が約 100 m 単位に丸められてサーバーへ送られ、高徳地図（AMap）で住所を検索します。正確な出入口と一致しない場合があります。",
                    ru: "После нажатия ваши координаты округляются примерно до 100 м, отправляются на наш сервер и определяются через Gaode (AMap). Адрес может не совпадать с точным входом.",
                    es: "Al tocar, tu ubicación se envía a nuestro servidor, se redondea a unos 100 m y se busca en Gaode (AMap). Es posible que la dirección no coincida exactamente con tu puerta.",
                    ko: "탭하면 현재 위치가 약 100m 단위로 반올림되어 서버로 전송되고 가오더 지도(AMap)에서 주소를 찾습니다. 정확한 출입구와 다를 수 있습니다.",
                    de: "Beim Tippen wird dein Standort auf etwa 100 m gerundet an unseren Server gesendet und über Gaode (AMap) nachgeschlagen. Die Adresse entspricht möglicherweise nicht exakt deiner Tür."
                ))
                    .font(.footnote)
                    .foregroundStyle(LioTheme.inkSecondary)
                if let outcome { result(outcome) }
                if request != nil {
                    ProgressView(language.pick(
                        en: "Finding your address…",
                        zh: "正在查找地址…",
                        fr: "Recherche de votre adresse…",
                        ja: "住所を検索中…",
                        ru: "Определяем адрес…",
                        es: "Buscando tu dirección…",
                        ko: "주소를 찾는 중…",
                        de: "Adresse wird ermittelt…"
                    ))
                }
                Button(action: start) {
                    Label(outcome == nil
                          ? language.pick(
                              en: "Find my address",
                              zh: "查看我的地址",
                              fr: "Trouver mon adresse",
                              ja: "現在地の住所を調べる",
                              ru: "Найти мой адрес",
                              es: "Buscar mi dirección",
                              ko: "내 주소 찾기",
                              de: "Meine Adresse finden"
                          )
                          : language.pick(
                              en: "Find it again",
                              zh: "再找一次",
                              fr: "Rechercher à nouveau",
                              ja: "もう一度調べる",
                              ru: "Найти снова",
                              es: "Buscar de nuevo",
                              ko: "다시 찾기",
                              de: "Erneut suchen"
                          ), systemImage: "location")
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
        .navigationTitle(language.pick(
            en: "Where Am I?",
            zh: "我在哪",
            fr: "Où suis-je ?",
            ja: "現在地はどこ？",
            ru: "Где я?",
            es: "¿Dónde estoy?",
            ko: "내 위치",
            de: "Wo bin ich?"
        ))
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
                    Label(language.pick(
                        en: "Copy address",
                        zh: "复制地址",
                        fr: "Copier l’adresse",
                        ja: "住所をコピー",
                        ru: "Скопировать адрес",
                        es: "Copiar dirección",
                        ko: "주소 복사",
                        de: "Adresse kopieren"
                    ), systemImage: "doc.on.doc")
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
                    Button(language.pick(
                        en: "Open Settings",
                        zh: "打开设置",
                        fr: "Ouvrir Réglages",
                        ja: "設定を開く",
                        ru: "Открыть настройки",
                        es: "Abrir Ajustes",
                        ko: "설정 열기",
                        de: "Einstellungen öffnen"
                    )) { openURL(url) }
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
