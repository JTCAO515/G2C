#if os(iOS)
import CJRunClient
import SwiftUI

struct LioCurrencyView: View {
    let language: LioLanguage
    let load: @MainActor () async throws -> LioCurrencyRates
    @Environment(\.locale) private var locale
    @Environment(\.colorScheme) private var colorScheme
    @State private var snapshot: LioCurrencyRates?
    @State private var entry = LioCurrencyEntry()
    @FocusState private var focus: LioCurrencyField?
    @State private var origin: LioCurrencyRates.Currency = .cny
    @State private var destination: LioCurrencyRates.Currency = .usd
    @State private var refresh = 0
    @State private var isLoading = true
    @State private var loadProblem: LioCurrencyRelayFailure?

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 16) {
                if let snapshot {
                    converter(snapshot)
                    Text(language.pick(
                        en: "Rate source",
                        zh: "汇率来源",
                        fr: "Source du taux",
                        ja: "レート提供元",
                        ru: "Источник курса",
                        es: "Fuente del cambio",
                        ko: "환율 출처",
                        de: "Kursquelle"
                    ) + " · " + snapshot.source + " · " + snapshot.date)
                        .font(.footnote)
                        .foregroundStyle(LioTheme.inkSecondary)
                        .accessibilityIdentifier("lio.currency.source")
                    Text(language.pick(
                        en: "For reference. Your bank or payment provider sets the actual rate.",
                        zh: "仅供参考，以银行或支付机构的实际汇率为准。",
                        fr: "À titre indicatif. Votre banque ou prestataire de paiement applique le taux réel.",
                        ja: "参考レートです。実際の換算レートは銀行または決済事業者により決まります。",
                        ru: "Справочно. Фактический курс устанавливает ваш банк или платёжный сервис.",
                        es: "Solo como referencia. Tu banco o proveedor de pagos fija el tipo real.",
                        ko: "참고용입니다. 실제 환율은 은행이나 결제 기관이 결정합니다.",
                        de: "Nur als Richtwert. Deine Bank oder dein Zahlungsanbieter legt den tatsächlichen Kurs fest."
                    ))
                        .font(.footnote)
                        .foregroundStyle(LioTheme.inkSecondary)
                        .accessibilityIdentifier("lio.currency.disclaimer")
                }

                if isLoading {
                    ProgressView(language.pick(
                        en: "Getting exchange rates…",
                        zh: "正在获取汇率…",
                        fr: "Chargement des taux de change…",
                        ja: "為替レートを取得中…",
                        ru: "Загрузка курсов валют…",
                        es: "Obteniendo tipos de cambio…",
                        ko: "환율 불러오는 중…",
                        de: "Wechselkurse werden geladen…"
                    ))
                } else if let loadProblem {
                    let title = message(loadProblem)
                    if LioStateKind.redesignEnabled {
                        LioStateView(kind: loadProblem == .offline ? .offline : .error, title: title,
                                     identifier: "lio.currency.error", message: lastRates, action: refreshButton)
                    } else {
                        Text(title).accessibilityIdentifier("lio.currency.error")
                        lastRates()
                        refreshButton()
                    }
                } else {
                    refreshButton()
                }
            }
            .padding(18)
            .frame(maxWidth: .infinity, alignment: .leading)
        }
        .scrollDismissesKeyboard(.interactively)
        .foregroundStyle(LioTheme.ink)
        .lioPageCanvas()
        .navigationTitle(language.pick(
            en: "Currency Converter",
            zh: "汇率换算",
            fr: "Convertisseur de devises",
            ja: "通貨換算",
            ru: "Конвертер валют",
            es: "Conversor de divisas",
            ko: "환율 계산기",
            de: "Währungsrechner"
        ))
        .navigationBarTitleDisplayMode(.inline)
        .lioNavigationBarBackground()
        .toolbarColorScheme(colorScheme, for: .navigationBar)
        .toolbar {
            ToolbarItem(placement: .principal) {
                RunReadableText(text: language.pick(
                    en: "Currency Converter",
                    zh: "汇率换算",
                    fr: "Convertisseur de devises",
                    ja: "通貨換算",
                    ru: "Конвертер валют",
                    es: "Conversor de divisas",
                    ko: "환율 계산기",
                    de: "Währungsrechner"
                ), style: .headline, color: LioTheme.ink)
                    .fixedSize()
                    .accessibilityAddTraits(.isHeader)
            }
            ToolbarItemGroup(placement: .keyboard) {
                Spacer()
                Button(language.pick(
                    en: "Done",
                    zh: "完成",
                    fr: "OK",
                    ja: "完了",
                    ru: "Готово",
                    es: "Listo",
                    ko: "완료",
                    de: "Fertig"
                )) { focus = nil }
                    .accessibilityIdentifier("lio.currency.keyboardDone")
            }
        }
        .task(id: refresh) {
            isLoading = true
            defer { if !Task.isCancelled { isLoading = false } }
            do {
                let rates = try await load()
                try Task.checkCancellation()
                snapshot = rates
                if !rates.currencies.contains(origin) { origin = .cny }
                if !rates.currencies.contains(destination) { destination = .eur }
                loadProblem = nil
            } catch is CancellationError {
                return
            } catch {
                guard !Task.isCancelled else { return }
                loadProblem = error as? LioCurrencyRelayFailure ?? .unavailable
            }
        }
    }

    @ViewBuilder private func lastRates() -> some View {
        if snapshot != nil {
            Text(language.pick(
                en: "Showing the last available rates.",
                zh: "正在显示上次获取的汇率。",
                fr: "Affichage des derniers taux disponibles.",
                ja: "前回取得したレートを表示しています。",
                ru: "Показаны последние доступные курсы.",
                es: "Mostrando los últimos tipos disponibles.",
                ko: "마지막으로 불러온 환율을 표시합니다.",
                de: "Zuletzt verfügbare Kurse werden angezeigt."
            ))
        }
    }

    private func refreshButton() -> some View {
        Button { refresh += 1 } label: {
            Label(language.pick(
                en: "Refresh rates",
                zh: "更新汇率",
                fr: "Actualiser les taux",
                ja: "レートを更新",
                ru: "Обновить курсы",
                es: "Actualizar tipos",
                ko: "환율 새로고침",
                de: "Kurse aktualisieren"
            ), systemImage: "arrow.clockwise")
        }
        .buttonStyle(LioSecondaryButtonStyle())
        .accessibilityIdentifier("lio.currency.refresh")
    }

    private func message(_ failure: LioCurrencyRelayFailure) -> String {
        switch failure {
        case .signInRequired:
            language.pick(
                en: "Sign in again to get exchange rates.",
                zh: "请重新登录后获取汇率。",
                fr: "Reconnectez-vous pour obtenir les taux de change.",
                ja: "為替レートを取得するには再ログインしてください。",
                ru: "Войдите снова, чтобы получить курсы валют.",
                es: "Vuelve a iniciar sesión para ver los tipos de cambio.",
                ko: "환율을 불러오려면 다시 로그인하세요.",
                de: "Melde dich erneut an, um Wechselkurse abzurufen."
            )
        case .unavailableForAccount:
            language.pick(
                en: "Exchange rates aren’t available for this account.",
                zh: "此账号暂时无法使用汇率换算。",
                fr: "Les taux de change ne sont pas disponibles pour ce compte.",
                ja: "このアカウントでは為替レートを利用できません。",
                ru: "Курсы валют недоступны для этого аккаунта.",
                es: "Los tipos de cambio no están disponibles para esta cuenta.",
                ko: "이 계정에서는 환율 기능을 이용할 수 없습니다.",
                de: "Wechselkurse sind für dieses Konto nicht verfügbar."
            )
        case .offline:
            language.pick(
                en: "Connect to the internet to get exchange rates.",
                zh: "请联网后获取汇率。",
                fr: "Connectez-vous à internet pour obtenir les taux de change.",
                ja: "為替レートを取得するにはインターネットに接続してください。",
                ru: "Подключитесь к интернету, чтобы получить курсы валют.",
                es: "Conéctate a internet para obtener los tipos de cambio.",
                ko: "환율을 불러오려면 인터넷에 연결하세요.",
                de: "Stelle eine Internetverbindung her, um Wechselkurse abzurufen."
            )
        case .timedOut:
            language.pick(
                en: "Getting exchange rates took too long. Try again.",
                zh: "汇率获取超时，请重试。",
                fr: "Le chargement des taux de change a pris trop de temps. Réessayez.",
                ja: "為替レートの取得がタイムアウトしました。もう一度お試しください。",
                ru: "Загрузка курсов заняла слишком много времени. Попробуйте ещё раз.",
                es: "Obtener los tipos de cambio tardó demasiado. Inténtalo de nuevo.",
                ko: "환율 조회 시간이 초과되었습니다. 다시 시도하세요.",
                de: "Das Abrufen der Wechselkurse hat zu lange gedauert. Bitte erneut versuchen."
            )
        case .unavailable:
            language.pick(
                en: "Exchange rates are unavailable. Try again.",
                zh: "暂时无法获取汇率，请重试。",
                fr: "Les taux de change sont indisponibles. Réessayez.",
                ja: "為替レートを取得できません。もう一度お試しください。",
                ru: "Курсы валют недоступны. Попробуйте ещё раз.",
                es: "Los tipos de cambio no están disponibles. Inténtalo de nuevo.",
                ko: "환율을 불러올 수 없습니다. 다시 시도하세요.",
                de: "Wechselkurse sind derzeit nicht verfügbar. Bitte erneut versuchen."
            )
        }
    }

    private func converter(_ rates: LioCurrencyRates) -> some View {
        VStack(alignment: .leading, spacing: 14) {
            ZStack {
                VStack(spacing: 0) {
                    amountRow(.origin, rates: rates)
                    Divider().overlay(LioTheme.hairline)
                    amountRow(.destination, rates: rates)
                }
                .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
                swapButton
            }
            quickAmountRow
            if let line = rateLine(rates) {
                Text(line)
                    .font(.subheadline)
                    .foregroundStyle(LioTheme.inkSecondary)
                    .accessibilityIdentifier("lio.currency.unitRate")
            }
            if invalidEntry(rates) {
                Text(language.pick(
                    en: "Enter a valid amount.",
                    zh: "请输入有效金额。",
                    fr: "Saisissez un montant valide.",
                    ja: "有効な金額を入力してください。",
                    ru: "Введите корректную сумму.",
                    es: "Introduce un importe válido.",
                    ko: "올바른 금액을 입력하세요.",
                    de: "Gib einen gültigen Betrag ein."
                ))
                    .font(.subheadline)
                    .foregroundStyle(LioTheme.vermilion)
                    .accessibilityIdentifier("lio.currency.invalid")
            }
        }
    }

    private var swapButton: some View {
        Button {
            // Exchange the rows: each amount stays with its currency.
            let previous = origin
            origin = destination
            destination = previous
            entry.active = entry.active == .origin ? .destination : .origin
        } label: {
            Image(systemName: "arrow.up.arrow.down")
                .font(.body.weight(.bold))
                .foregroundStyle(LioTheme.onVermilion)
                .frame(width: 44, height: 44)
                .background(LioTheme.vermilion, in: Circle())
                .overlay(Circle().stroke(LioTheme.paper, lineWidth: 4))
        }
        .buttonStyle(.plain)
        .accessibilityLabel(language.pick(
            en: "Swap currencies",
            zh: "互换货币",
            fr: "Inverser les devises",
            ja: "通貨を入れ替える",
            ru: "Поменять валюты местами",
            es: "Intercambiar divisas",
            ko: "통화 바꾸기",
            de: "Währungen tauschen"
        ))
        .accessibilityIdentifier("lio.currency.swap")
    }

    private func amountRow(_ field: LioCurrencyField, rates: LioCurrencyRates) -> some View {
        let currency = field == .origin ? origin : destination
        return HStack(alignment: .center, spacing: 12) {
            VStack(alignment: .leading, spacing: 4) {
                currencyMenu(field == .origin
                             ? language.pick(en: "From", zh: "从", fr: "De", ja: "換算元", ru: "Из", es: "De", ko: "기준", de: "Von")
                             : language.pick(en: "To", zh: "到", fr: "Vers", ja: "換算先", ru: "В", es: "A", ko: "변환", de: "Nach"),
                             selection: field == .origin ? $origin : $destination,
                             options: rates.currencies)
                Text(currency.name(language))
                    .font(.caption)
                    .foregroundStyle(LioTheme.inkSecondary)
                    .lineLimit(1)
            }
            TextField("0", text: binding(for: field, rates: rates))
                .keyboardType(.decimalPad)
                .focused($focus, equals: field)
                .multilineTextAlignment(.trailing)
                .font(.system(.largeTitle, design: .rounded).weight(.semibold))
                .monospacedDigit()
                .minimumScaleFactor(0.5)
                .foregroundStyle(entry.active == field ? LioTheme.ink : LioTheme.ink.opacity(0.85))
                .frame(maxWidth: .infinity, alignment: .trailing)
                .accessibilityLabel(language.pick(
                    en: "Amount in",
                    zh: "金额，币种",
                    fr: "Montant en",
                    ja: "金額の通貨",
                    ru: "Сумма в",
                    es: "Importe en",
                    ko: "금액 통화",
                    de: "Betrag in"
                ) + " " + currency.rawValue)
                .accessibilityIdentifier(field == .origin ? "lio.currency.amount" : "lio.currency.result")
        }
        .padding(.horizontal, 16)
        .padding(.vertical, 18)
        .contentShape(Rectangle())
        .onTapGesture { focus = field }
    }

    /// The typed field shows what was typed; the other shows the converted amount.
    private func binding(for field: LioCurrencyField, rates: LioCurrencyRates) -> Binding<String> {
        Binding(
            get: {
                if entry.active == field { return entry.text }
                return entry.derivedText(rates: rates, origin: origin, destination: destination, locale: locale) ?? ""
            },
            set: { newValue in
                entry.active = field
                entry.text = newValue
            }
        )
    }

    private func invalidEntry(_ rates: LioCurrencyRates) -> Bool {
        !entry.text.isEmpty
            && entry.derivedText(rates: rates, origin: origin, destination: destination, locale: locale) == nil
    }

    private var quickAmountRow: some View {
        ScrollView(.horizontal, showsIndicators: false) {
            HStack(spacing: 8) {
                ForEach(origin.quickAmounts, id: \.self) { amount in
                    Button {
                        entry.active = .origin
                        entry.text = LioCurrencyEntry.text(for: amount, locale: locale)
                        focus = nil
                    } label: {
                        Text(amount.formatted(.number.locale(locale)))
                            .font(.subheadline.weight(.semibold))
                            .monospacedDigit()
                            .foregroundStyle(LioTheme.ink)
                            .padding(.horizontal, 16)
                            .frame(minHeight: 44)
                            .lioCard(Capsule())
                    }
                    .buttonStyle(.plain)
                    .accessibilityLabel(amount.formatted(.number.locale(locale)) + " " + origin.rawValue)
                    .accessibilityIdentifier("lio.currency.quick.\(amount)")
                }
            }
        }
        .accessibilityIdentifier("lio.currency.quickAmounts")
    }

    private func rateLine(_ rates: LioCurrencyRates) -> String? {
        guard let rate = rates.unitRate(from: origin, to: destination) else { return nil }
        let formatted = rate.formatted(.number.precision(.significantDigits(4)).locale(locale))
        return "1 \(origin.rawValue) ≈ \(formatted) \(destination.rawValue)"
    }

    private func currencyMenu(_ label: String, selection: Binding<LioCurrencyRates.Currency>,
                              options: [LioCurrencyRates.Currency]) -> some View {
        Menu {
            ForEach(options, id: \.self) { currency in
                Button {
                    selection.wrappedValue = currency
                } label: {
                    Text("\(currency.flag) \(currency.rawValue) · \(currency.name(language))")
                }
            }
        } label: {
            HStack(spacing: 6) {
                Text(selection.wrappedValue.flag).font(.title2)
                Text(selection.wrappedValue.rawValue)
                    .font(.headline)
                    .foregroundStyle(LioTheme.ink)
                Image(systemName: "chevron.down")
                    .font(.caption.weight(.bold))
                    .foregroundStyle(LioTheme.inkSecondary)
            }
            .frame(minHeight: 44)
        }
        .accessibilityLabel(label + " " + selection.wrappedValue.rawValue)
    }
}
#if DEBUG
#Preview {
    NavigationStack {
        LioCurrencyView(language: .english, load: LioCurrencyRates.fixture)
    }
}
#endif
#endif
