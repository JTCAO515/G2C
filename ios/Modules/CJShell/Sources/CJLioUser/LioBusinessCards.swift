import Foundation

/// What the traveller types for a meeting card (#1766): who they are meeting, when, and where. A business card's
/// Chinese text works best; nothing is sent anywhere and nothing is kept after the page closes.
struct LioMeetingCardInput: Equatable, Sendable {
    var contact = ""
    var time = ""
    var address = ""

    private static func trimmed(_ text: String) -> String { text.trimmingCharacters(in: .whitespacesAndNewlines) }

    /// The card needs at least who it is for.
    var isReady: Bool { !Self.trimmed(contact).isEmpty }
}

extension LioShowCardContent {
    /// The meeting card (#1766): shown at a reception desk, to security or to a driver. Chinese large, English small.
    static func meeting(_ input: LioMeetingCardInput) -> Self {
        func clean(_ text: String) -> String? {
            let value = text.trimmingCharacters(in: .whitespacesAndNewlines)
            return value.isEmpty ? nil : value
        }
        let time = clean(input.time)
        let address = clean(input.address)
        return Self(
            leadZH: "您好，我约了人见面，请帮我联系或带路：",
            mainZH: clean(input.contact) ?? "",
            detailsZH: [time.map { "时间：" + $0 }, address.map { "地点：" + $0 }].compactMap { $0 },
            english: ["I'm here to meet the person or company above. Could you help me find them, or call them for me?"]
                + [time.map { "Time: " + $0 }, address.map { "Place: " + $0 }].compactMap { $0 }
        )
    }

    /// Dual-track meeting card (#1766): Chinese fields stay untouched for reception/security/driver while `gloss`
    /// carries the traveler's language for `fr/ja/ru/es/ko/de`.
    static func meeting(_ input: LioMeetingCardInput, language: LioLanguage) -> Self {
        let base = meeting(input)
        switch language {
        case .english, .chinese:
            return base
        case .french, .japanese, .russian, .spanish, .korean, .german:
            func clean(_ text: String) -> String? {
                let value = text.trimmingCharacters(in: .whitespacesAndNewlines)
                return value.isEmpty ? nil : value
            }
            let time = clean(input.time)
            let address = clean(input.address)
            var gloss = [LioShowCardI18n.text(
                language,
                en: "I'm here to meet the person or company above. Could you help me find them, or call them for me?",
                zh: "您好，我约了人见面，请帮我联系或带路：",
                fr: "Je suis ici pour rencontrer la personne ou l'entreprise ci-dessus. Pouvez-vous m'aider à la trouver ou l'appeler ?",
                ja: "上記の方または会社と約束があります。案内していただくか、連絡していただけますか？",
                ru: "Я пришёл на встречу с указанным выше человеком или компанией. Помогите, пожалуйста, найти их или позвонить им.",
                es: "Vengo a reunirme con la persona o empresa indicada arriba. ¿Podría ayudarme a encontrarla o llamarla?",
                ko: "위에 적힌 분 또는 회사와 약속이 있어요. 위치를 안내해 주시거나 연락해 주실 수 있나요?",
                de: "Ich habe einen Termin mit der oben genannten Person oder Firma. Könnten Sie mir den Weg zeigen oder sie für mich anrufen?"
            )]
            if let time {
                gloss.append(LioShowCardI18n.text(
                    language,
                    en: "Time: \(time)",
                    zh: "时间：\(time)",
                    fr: "Heure : \(time)",
                    ja: "時間：\(time)",
                    ru: "Время: \(time)",
                    es: "Hora: \(time)",
                    ko: "시간: \(time)",
                    de: "Uhrzeit: \(time)"
                ))
            }
            if let address {
                gloss.append(LioShowCardI18n.text(
                    language,
                    en: "Place: \(address)",
                    zh: "地点：\(address)",
                    fr: "Lieu : \(address)",
                    ja: "場所：\(address)",
                    ru: "Место: \(address)",
                    es: "Lugar: \(address)",
                    ko: "장소: \(address)",
                    de: "Ort: \(address)"
                ))
            }
            var card = base
            card.gloss = gloss
            card.glossLanguage = language
            return card
        }
    }
}

#if os(iOS)
import SwiftUI

/// The Business section of the Show Cards page (#1766). It reuses the show-card screen, the Taxi tool's place search
/// and driver card, and the business phrases (#1767); it adds no tool card of its own.
struct LioMeetingCardView: View {
    let language: LioLanguage
    @Environment(\.lioTaxiEntry) private var taxiEntry
    @State private var input = LioMeetingCardInput()
    @State private var showing = false

    var body: some View {
        let pageTitle = LioShowCardI18n.text(language, en: "Meeting card", zh: "会面卡", fr: "Carte de rendez-vous", ja: "面会カード", ru: "Карточка встречи", es: "Tarjeta de reunión", ko: "미팅 카드", de: "Terminkarte")
        ScrollView {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.md) {
                Text(LioShowCardI18n.text(
                    language,
                    en: "Copy the name, company and address from their business card. Chinese works best.",
                    zh: "把对方的姓名、公司和地址抄在这里，最好用名片上的中文。",
                    fr: "Copiez le nom, l'entreprise et l'adresse depuis leur carte de visite. Le chinois fonctionne le mieux.",
                    ja: "名刺から名前・会社名・住所を写してください。中国語表記が最も伝わります。",
                    ru: "Скопируйте имя, компанию и адрес с визитки. Лучше всего на китайском.",
                    es: "Copia el nombre, la empresa y la dirección de la tarjeta de visita. En chino funciona mejor.",
                    ko: "명함의 이름, 회사, 주소를 복사하세요. 중국어로 적는 것이 가장 정확해요.",
                    de: "Übertrage Name, Firma und Adresse von der Visitenkarte. Auf Chinesisch funktioniert es am besten."
                ))
                    .font(.subheadline)
                    .foregroundStyle(LioTheme.inkSecondary)
                if input.isReady {
                    LioShowCardFace(content: .meeting(input, language: language), compact: true, identifierPrefix: "lio.business.meeting.preview")
                        .padding(LioTheme.Spacing.md)
                        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
                }
                Button {
                    showing = true
                } label: {
                    Label(LioShowCardI18n.text(language, en: "Show full screen", zh: "全屏出示", fr: "Afficher en plein écran", ja: "全画面で表示", ru: "Показать на весь экран", es: "Mostrar en pantalla completa", ko: "전체 화면으로 보기", de: "Im Vollbild zeigen"), systemImage: "arrow.up.left.and.arrow.down.right")
                }
                .buttonStyle(LioPrimaryButtonStyle())
                .disabled(!input.isReady)
                .accessibilityIdentifier("lio.business.meeting.show")
                field(LioShowCardI18n.text(language, en: "Who you are meeting (name, company)", zh: "约见的人（姓名、公司）", fr: "Personne rencontrée (nom, entreprise)", ja: "会う相手（氏名・会社名）", ru: "С кем встреча (имя, компания)", es: "Con quién te reúnes (nombre, empresa)", ko: "만날 사람(이름, 회사)", de: "Wen du triffst (Name, Firma)"), $input.contact,
                      identifier: "lio.business.meeting.contact")
                field(LioShowCardI18n.text(language, en: "Time (e.g. 14:00)", zh: "时间（如 14:00）", fr: "Heure (ex. 14:00)", ja: "時間（例：14:00）", ru: "Время (напр. 14:00)", es: "Hora (ej. 14:00)", ko: "시간(예: 14:00)", de: "Uhrzeit (z. B. 14:00)"), $input.time,
                      identifier: "lio.business.meeting.time", keyboard: .numbersAndPunctuation)
                field(LioShowCardI18n.text(language, en: "Address (optional)", zh: "地址（选填）", fr: "Adresse (facultatif)", ja: "住所（任意）", ru: "Адрес (необязательно)", es: "Dirección (opcional)", ko: "주소(선택)", de: "Adresse (optional)"), $input.address,
                      identifier: "lio.business.meeting.address")
                if let taxiEntry {
                    NavigationLink {
                        LioTaxiView(language: language, service: taxiEntry.service, tripPlaces: taxiEntry.tripPlaces,
                                    recentStore: taxiEntry.recentStore, opensDestinationPicker: true,
                                    initialSearch: input.address.trimmingCharacters(in: .whitespacesAndNewlines))
                    } label: {
                        Label(
                            LioShowCardI18n.text(
                                language,
                                en: LioRideFeature.english("Ride to the venue"),
                                zh: "打车去会面地点",
                                fr: "Aller au lieu de rendez-vous en voiture",
                                ja: "会場へ車で行く",
                                ru: "Поехать к месту встречи",
                                es: "Ir al lugar de reunión en taxi",
                                ko: "미팅 장소로 차량 이동",
                                de: "Zum Treffpunkt fahren"
                            ),
                            systemImage: "car"
                        )
                            .frame(maxWidth: .infinity, minHeight: 44, alignment: .leading)
                    }
                    .accessibilityIdentifier("lio.business.meeting.taxi")
                }
                NavigationLink {
                    LioSourcingProView(language: language)
                } label: {
                    LioSourcingProEntryRow(language: language)
                        .padding(LioTheme.Spacing.md)
                        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
                }
                .buttonStyle(.plain)
                .accessibilityIdentifier("lio.business.meeting.sourcing-pro")
            }
            .padding(LioTheme.Spacing.md)
        }
        .background(LioTheme.paper)
        .foregroundStyle(LioTheme.ink)
        .navigationTitle(pageTitle)
        .navigationBarTitleDisplayMode(.inline)
        .lioHidesTabBar()
        .fullScreenCover(isPresented: $showing) {
            LioShowCardSheet(language: language, content: .meeting(input, language: language), title: pageTitle,
                             identifierPrefix: "lio.business.meeting.sheet")
        }
    }

    private func field(_ title: String, _ value: Binding<String>, identifier: String,
                       keyboard: UIKeyboardType = .default) -> some View {
        VStack(alignment: .leading, spacing: 4) {
            Text(title).font(.subheadline).foregroundStyle(LioTheme.inkSecondary)
            TextField(title, text: value)
                .keyboardType(keyboard)
                .textFieldStyle(.roundedBorder)
                .frame(minHeight: 44)
                .accessibilityIdentifier(identifier)
        }
    }
}

/// Reusable 8-language entry row for China Sourcing Pro mounted from Business surfaces
/// without touching Tools tab registry files (`LioToolsView.swift` / `LioToolRegistry.swift`).
struct LioSourcingProEntryRow: View {
    let language: LioLanguage

    var body: some View {
        LioShowCardRow(
            title: language.pick(
                en: "China Sourcing Pro",
                zh: "中国供应链买手 Pro",
                fr: "China Sourcing Pro",
                ja: "中国仕入れプロ",
                ru: "China Sourcing Pro",
                es: "China Sourcing Pro",
                ko: "중국 소싱 프로",
                de: "China Sourcing Pro"
            ),
            detail: language.pick(
                en: "Guangzhou, Shenzhen, Foshan & Yiwu maps, encrypted sample vault & trade cards",
                zh: "广深佛义乌产业带作战图、加密样品档案与外贸谈判卡",
                fr: "Cartes Canton/Shenzhen/Foshan/Yiwu, coffre échantillons chiffré et cartes négo",
                ja: "広州・深圳・仏山・義烏マップ、暗号化サンプル帳、商談カード",
                ru: "Рынки Гуанчжоу, Шэньчжэнь, Фошань, Иу, шифрованный сейф и карточки",
                es: "Guías de Cantón, Shenzhen, Foshan y Yiwu, bóveda cifrada y tarjetas",
                ko: "광저우·선전·포산·이우 시장 지도, 암호화 샘플함, 협상 카드",
                de: "Marktguides (GZ/SZ/FS/YW), verschlüsselter Muster-Tresor & Handels-Karten"
            )
        )
    }
}
#endif
