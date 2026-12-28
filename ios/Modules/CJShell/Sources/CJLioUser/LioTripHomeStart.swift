#if os(iOS)
import SwiftUI

/// "Edit this trip" (#1979: the up-front "Just get ready" questions are gone; each step asks for what it needs when
/// the traveller taps "Go"): arrival and length of stay, passport, first city. Answers stay on this phone.
struct LioTripHomeStartSheet: View {
    static let defaultStayDays = 7
    static let maximumStayDays = 90

    let language: LioLanguage
    let initial: LioTripProfile
    @Binding var nationality: String
    /// Asks "Leisure or business?" (#1765) only while `G2CTripBusinessEnabled` is on; otherwise the form is unchanged
    /// and a purpose saved before is kept as it was.
    let offersBusiness: Bool
    let save: (LioTripProfile) -> Void
    @Environment(\.dismiss) private var dismiss
    @State private var datesSet: Bool
    @State private var arrival: Date
    @State private var stayDays: Int
    @State private var cityID: String?
    @State private var passport: String
    @State private var purpose: LioTripPurpose

    init(language: LioLanguage, initial: LioTripProfile, nationality: Binding<String>, offersBusiness: Bool = false,
         save: @escaping (LioTripProfile) -> Void) {
        self.language = language
        self.initial = initial
        _nationality = nationality
        self.offersBusiness = offersBusiness
        self.save = save
        _purpose = State(initialValue: initial.purpose ?? .leisure)
        let defaultArrival = LioTripDay(date: .now).adding(days: 14)
        // A new trip starts with no dates, so nothing the traveller did not pick is saved (#1665 review P3-2).
        _datesSet = State(initialValue: initial.arrival != nil)
        _arrival = State(initialValue: (initial.arrival ?? defaultArrival).start())
        _stayDays = State(initialValue: initial.stayDays ?? Self.defaultStayDays)
        _cityID = State(initialValue: initial.cityID)
        _passport = State(initialValue: nationality.wrappedValue)
    }

    private func profile() -> LioTripProfile {
        // What the steps asked (flight or train number, hotel level) stays as it was.
        LioTripProfile(arrival: datesSet ? LioTripDay(date: arrival) : nil, stayDays: datesSet ? stayDays : nil,
                       cityID: cityID, planID: initial.planID, onwardToThirdCountry: initial.onwardToThirdCountry,
                       purpose: offersBusiness ? purpose : initial.purpose, arrivalNumber: initial.arrivalNumber,
                       stayStars: initial.stayStars, startedAt: initial.startedAt)
    }

    var body: some View {
        NavigationStack {
            ScrollView {
                VStack(alignment: .leading, spacing: LioTheme.Spacing.md) {
                    question(1, language.pick(
                        en: "When do you arrive in China?",
                        zh: "哪天到中国？",
                        fr: "Quand arrivez-vous en Chine ?",
                        ja: "中国への到着日はいつですか？",
                        ru: "Когда вы прибываете в Китай?",
                        es: "¿Cuándo llegas a China?",
                        ko: "중국에 언제 도착하나요?",
                        de: "Wann kommst du in China an?"
                    )) {
                        Toggle(language.pick(
                            en: "Dates not decided yet",
                            zh: "还没定日期",
                            fr: "Dates pas encore décidées",
                            ja: "日程はまだ未定",
                            ru: "Даты ещё не определены",
                            es: "Fechas aún sin decidir",
                            ko: "날짜 미정",
                            de: "Reisedaten stehen noch nicht fest"
                        ), isOn: Binding(get: { !datesSet }, set: { datesSet = !$0 }))
                            .tint(LioTheme.vermilion)
                            .frame(minHeight: 44)
                            .accessibilityIdentifier("lio.trip-home.form.no-dates")
                        if datesSet {
                            DatePicker(language.pick(
                                en: "Arrival day",
                                zh: "到达日期",
                                fr: "Jour d’arrivée",
                                ja: "到着日",
                                ru: "День прибытия",
                                es: "Día de llegada",
                                ko: "도착일",
                                de: "Ankunftstag"
                            ), selection: $arrival, displayedComponents: .date)
                                .frame(minHeight: 44)
                                .accessibilityIdentifier("lio.trip-home.form.arrival")
                            Stepper(value: $stayDays, in: 1...Self.maximumStayDays) {
                                Text(LioTripLocaleCopy.plural(
                                    stayDays,
                                    language: language,
                                    en: .init(one: "Staying {count} day", other: "Staying {count} days"),
                                    zh: .init(other: "待 {count} 天"),
                                    fr: .init(one: "Séjour de {count} jour", many: "Séjour de {count} jours", other: "Séjour de {count} jours"),
                                    ja: .init(other: "{count}日間滞在"),
                                    ru: .init(one: "Пребывание {count} день", few: "Пребывание {count} дня", many: "Пребывание {count} дней", other: "Пребывание {count} дней"),
                                    es: .init(one: "Estancia de {count} día", many: "Estancia de {count} días", other: "Estancia de {count} días"),
                                    ko: .init(other: "{count}일 체류"),
                                    de: .init(one: "Aufenthalt {count} Tag", other: "Aufenthalt {count} Tage")
                                ))
                            }
                            .frame(minHeight: 44)
                            .accessibilityIdentifier("lio.trip-home.form.days")
                        }
                    }
                    question(2, language.pick(
                        en: "Which passport do you travel on?",
                        zh: "用哪国护照？",
                        fr: "Avec quel passeport voyagez-vous ?",
                        ja: "どの国のパスポートで渡航しますか？",
                        ru: "По какому паспорту вы путешествуете?",
                        es: "¿Con qué pasaporte viajas?",
                        ko: "어느 나라 여권으로 여행하나요?",
                        de: "Mit welchem Reisepass reist du?"
                    )) {
                        NavigationLink {
                            LioTripNationalityPicker(language: language, selection: $passport)
                        } label: {
                            choiceRow(countryName(passport) ?? language.pick(
                                en: "Choose",
                                zh: "选择国籍",
                                fr: "Choisir",
                                ja: "選択",
                                ru: "Выбрать",
                                es: "Elegir",
                                ko: "선택",
                                de: "Auswählen"
                            ))
                        }
                        .accessibilityIdentifier("lio.trip-home.form.passport")
                        Text(language.pick(
                            en: "Local Support and Arrival Mode use the same choice.",
                            zh: "本地协助和落地模式也用这个选择。",
                            fr: "L’aide locale et le mode Arrivée utilisent le même choix.",
                            ja: "現地サポートと到着モードでも同じ設定が使われます。",
                            ru: "Этот выбор также используется в местной помощи и режиме прибытия.",
                            es: "La asistencia local y el modo Llegada usan la misma elección.",
                            ko: "현지 지원과 도착 모드에도 같은 선택이 적용됩니다.",
                            de: "Hilfe vor Ort und Ankunftsmodus nutzen dieselbe Auswahl."
                        ))
                            .font(.footnote).foregroundStyle(LioTheme.inkSecondary)
                    }
                    question(3, language.pick(
                        en: "Which city first?",
                        zh: "先去哪座城市？",
                        fr: "Quelle ville en premier ?",
                        ja: "最初に訪れる都市は？",
                        ru: "Какой город первый?",
                        es: "¿Qué ciudad primero?",
                        ko: "가장 먼저 가는 도시는?",
                        de: "Welche Stadt zuerst?"
                    )) {
                        NavigationLink {
                            LioTripCityPicker(language: language, selection: $cityID)
                        } label: {
                            choiceRow(cityID.flatMap(LioMetroCity.named)?.name(in: language)
                                      ?? language.pick(
                                          en: "Not decided",
                                          zh: "还没定",
                                          fr: "Pas encore décidé",
                                          ja: "未定",
                                          ru: "Ещё не выбрано",
                                          es: "Aún sin decidir",
                                          ko: "미정",
                                          de: "Noch offen"
                                      ))
                        }
                        .accessibilityIdentifier("lio.trip-home.form.city")
                    }
                    if offersBusiness {
                        question(4, language.pick(
                            en: "What kind of trip is it?",
                            zh: "这趟是什么行程？",
                            fr: "Quel type de voyage est-ce ?",
                            ja: "どのような旅行ですか？",
                            ru: "Какого типа эта поездка?",
                            es: "¿Qué tipo de viaje es?",
                            ko: "어떤 유형의 여행인가요?",
                            de: "Welche Art von Reise ist es?"
                        )) {
                            Picker(language.pick(
                                en: "Trip type",
                                zh: "行程类型",
                                fr: "Type de voyage",
                                ja: "旅行タイプ",
                                ru: "Тип поездки",
                                es: "Tipo de viaje",
                                ko: "여행 유형",
                                de: "Reiseart"
                            ), selection: $purpose) {
                                Text(language.pick(
                                    en: "Leisure",
                                    zh: "旅游",
                                    fr: "Loisirs",
                                    ja: "観光",
                                    ru: "Отдых",
                                    es: "Ocio",
                                    ko: "관광",
                                    de: "Urlaub"
                                )).tag(LioTripPurpose.leisure)
                                Text(language.pick(
                                    en: "Business",
                                    zh: "商务",
                                    fr: "Affaires",
                                    ja: "ビジネス",
                                    ru: "Бизнес",
                                    es: "Negocios",
                                    ko: "비즈니스",
                                    de: "Geschäftlich"
                                )).tag(LioTripPurpose.business)
                            }
                            .pickerStyle(.segmented)
                            .frame(minHeight: 44)
                            .accessibilityIdentifier("lio.trip-home.form.purpose")
                            Text(language.pick(
                                en: "Business adds trade fair and meeting tasks to your checklist.",
                                zh: "选商务会在清单里加上参展和会面要办的事。",
                                fr: "L’option Affaires ajoute les tâches liées aux salons et réunions à votre liste.",
                                ja: "ビジネスを選ぶと展示会や商談向けの項目がチェックリストに追加されます。",
                                ru: "Вариант «Бизнес» добавит в чек-лист задачи для выставок и встреч.",
                                es: "Negocios añade tareas de ferias y reuniones a tu lista.",
                                ko: "비즈니스를 선택하면 전시회와 미팅 준비 항목이 체크리스트에 추가됩니다.",
                                de: "Geschäftlich ergänzt deine Checkliste um Messe- und Terminaufgaben."
                            ))
                                .font(.footnote).foregroundStyle(LioTheme.inkSecondary)
                        }
                    }
                    Label(language.pick(
                        en: "These answers stay on this phone and are not sent anywhere.",
                        zh: "这些回答只存在这台手机上，不会发出去。",
                        fr: "Ces réponses restent sur ce téléphone et ne sont envoyées nulle part.",
                        ja: "これらの回答はこの端末内のみに保存され、外部には送信されません。",
                        ru: "Эти ответы хранятся только на этом телефоне и никуда не отправляются.",
                        es: "Estas respuestas permanecen en este teléfono y no se envían a ningún sitio.",
                        ko: "이 응답은 이 기기에만 저장되며 외부로 전송되지 않습니다.",
                        de: "Diese Angaben bleiben auf diesem iPhone und werden nirgendwohin gesendet."
                    ), systemImage: "lock")
                        .font(.footnote).foregroundStyle(LioTheme.inkSecondary)
                        .fixedSize(horizontal: false, vertical: true)
                }
                .padding(LioTheme.Spacing.md)
            }
            .background(LioTheme.paper)
            .safeAreaInset(edge: .bottom) {
                VStack(spacing: LioTheme.Spacing.xs) {
                    Button {
                        if !passport.isEmpty { nationality = passport }
                        save(profile())
                        dismiss()
                    } label: {
                        Text(language.pick(
                            en: "Save",
                            zh: "保存",
                            fr: "Enregistrer",
                            ja: "保存",
                            ru: "Сохранить",
                            es: "Guardar",
                            ko: "저장",
                            de: "Speichern"
                        ))
                    }
                    .buttonStyle(LioPrimaryButtonStyle())
                    .accessibilityIdentifier("lio.trip-home.form.save")
                }
                .padding(LioTheme.Spacing.md)
                .background(LioTheme.paper)
            }
            .navigationTitle(language.pick(
                en: "Edit this trip",
                zh: "修改这趟旅行",
                fr: "Modifier ce voyage",
                ja: "この旅行を編集",
                ru: "Изменить поездку",
                es: "Editar este viaje",
                ko: "이 여행 편집",
                de: "Diese Reise bearbeiten"
            ))
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button(language.pick(
                        en: "Cancel",
                        zh: "取消",
                        fr: "Annuler",
                        ja: "キャンセル",
                        ru: "Отмена",
                        es: "Cancelar",
                        ko: "취소",
                        de: "Abbrechen"
                    )) { dismiss() }
                }
            }
        }
        .tint(LioTheme.vermilion)
    }

    private func question<Content: View>(_ number: Int, _ title: String, @ViewBuilder content: () -> Content) -> some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            Text("\(number). " + title)
                .font(.headline)
                .foregroundStyle(LioTheme.ink)
                .fixedSize(horizontal: false, vertical: true)
                .accessibilityAddTraits(.isHeader)
            content()
        }
        .padding(LioTheme.Spacing.md)
        .frame(maxWidth: .infinity, alignment: .leading)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
    }

    private func choiceRow(_ value: String) -> some View {
        HStack {
            Text(value).foregroundStyle(LioTheme.ink)
            Spacer(minLength: LioTheme.Spacing.xs)
            Image(systemName: "chevron.right").font(.footnote.weight(.semibold))
                .foregroundStyle(LioTheme.inkSecondary).accessibilityHidden(true)
        }
        .frame(minHeight: 44)
        .contentShape(Rectangle())
    }

    private func countryName(_ code: String) -> String? {
        guard !code.isEmpty else { return nil }
        return LioTripNationalityPicker.countries.first { $0.countryCode == code }?.country.localized(language) ?? code
    }
}

/// The countries Local Support lists embassies for, searchable in both languages.
struct LioTripNationalityPicker: View {
    static let countries: [LocalSupportDirectory.Embassy] = (try? LocalSupportDirectory.bundled().embassies) ?? []

    let language: LioLanguage
    @Binding var selection: String
    /// The step's own question (#1979) when the picker is opened from "Go"; nil keeps the plain title.
    var question: String? = nil
    @Environment(\.dismiss) private var dismiss
    @State private var search = ""

    private var matches: [LocalSupportDirectory.Embassy] {
        Self.countries.filter {
            search.isEmpty || $0.country.zh.localizedStandardContains(search) || $0.country.en.localizedStandardContains(search)
        }.sorted { $0.country.localized(language).localizedCompare($1.country.localized(language)) == .orderedAscending }
    }

    var body: some View {
        List {
            ForEach(matches) { country in
                Button {
                    selection = country.countryCode
                    dismiss()
                } label: {
                    HStack {
                        Text(country.country.localized(language)).foregroundStyle(LioTheme.ink)
                        Spacer()
                        if country.countryCode == selection {
                            Image(systemName: "checkmark").foregroundStyle(LioTheme.vermilion)
                        }
                    }
                    .frame(minHeight: 44)
                }
                .accessibilityAddTraits(country.countryCode == selection ? .isSelected : [])
                .accessibilityIdentifier("lio.trip-home.country." + country.countryCode)
            }
        }
        .searchable(text: $search, placement: .navigationBarDrawer(displayMode: .always),
                    prompt: language.pick(
                        en: "Search countries",
                        zh: "搜索国家",
                        fr: "Rechercher un pays",
                        ja: "国を検索",
                        ru: "Поиск страны",
                        es: "Buscar países",
                        ko: "국가 검색",
                        de: "Länder suchen"
                    ))
        .navigationTitle(question ?? language.pick(
            en: "Passport",
            zh: "护照国籍",
            fr: "Passeport",
            ja: "パスポート",
            ru: "Паспорт",
            es: "Pasaporte",
            ko: "여권 국적",
            de: "Reisepass"
        ))
        .navigationBarTitleDisplayMode(.inline)
    }
}

/// The mainland cities the app has metro maps for, best known first; "Not decided" clears the choice.
struct LioTripCityPicker: View {
    let language: LioLanguage
    @Binding var selection: String?
    @Environment(\.dismiss) private var dismiss
    @State private var search = ""

    var body: some View {
        List {
            if search.isEmpty {
                row(nil, language.pick(
                    en: "Not decided",
                    zh: "还没定",
                    fr: "Pas encore décidé",
                    ja: "未定",
                    ru: "Ещё не выбрано",
                    es: "Aún sin decidir",
                    ko: "미정",
                    de: "Noch offen"
                ))
            }
            ForEach(LioMetroCity.cities(matching: search)) { city in
                row(city.id, language == .chinese ? city.nameZH : "\(city.nameEN) · \(city.nameZH)")
            }
        }
        .searchable(text: $search, placement: .navigationBarDrawer(displayMode: .always),
                    prompt: language.pick(
                        en: "Search cities",
                        zh: "搜索城市",
                        fr: "Rechercher une ville",
                        ja: "都市を検索",
                        ru: "Поиск города",
                        es: "Buscar ciudades",
                        ko: "도시 검색",
                        de: "Städte suchen"
                    ))
        .navigationTitle(language.pick(
            en: "First city",
            zh: "第一座城市",
            fr: "Première ville",
            ja: "最初の都市",
            ru: "Первый город",
            es: "Primera ciudad",
            ko: "첫 번째 도시",
            de: "Erste Stadt"
        ))
        .navigationBarTitleDisplayMode(.inline)
    }

    private func row(_ id: String?, _ title: String) -> some View {
        Button {
            selection = id
            dismiss()
        } label: {
            HStack {
                Text(title).foregroundStyle(LioTheme.ink)
                Spacer()
                if id == selection { Image(systemName: "checkmark").foregroundStyle(LioTheme.vermilion) }
            }
            .frame(minHeight: 44)
        }
        .accessibilityAddTraits(id == selection ? .isSelected : [])
        .accessibilityIdentifier("lio.trip-home.city." + (id ?? "none"))
    }
}
#endif
