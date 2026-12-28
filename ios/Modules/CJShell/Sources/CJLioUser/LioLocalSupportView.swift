#if os(iOS)
import CJRunClient
import MapKit
import SwiftUI
import UIKit

private enum LioLocalSupportDraftKey: EnvironmentKey {
    static let defaultValue: LocalSupportDraftStorage? = nil
}

extension EnvironmentValues {
    var lioLocalSupportDraft: LocalSupportDraftStorage? {
        get { self[LioLocalSupportDraftKey.self] }
        set { self[LioLocalSupportDraftKey.self] = newValue }
    }
}

struct LioLocalSupportView: View {
    let language: LioLanguage
    private let directory: LocalSupportDirectory?
    private let compactEmergencyCards: Bool
    @Environment(\.lioLocalSupportDraft) private var draftStorage
    /// #1260: "Where am I?" uses the Nearby relay's reverse lookup.
    @Environment(\.lioNearbyService) private var nearbyService

    init(language: LioLanguage, directory: LocalSupportDirectory? = try? LocalSupportDirectory.bundled(),
         compactEmergencyCards: Bool = false) {
        self.language = language
        self.directory = directory
        self.compactEmergencyCards = compactEmergencyCards
    }

    @LioNationalityBinding private var nationality
    @Environment(\.colorScheme) private var colorScheme
    @Environment(\.dynamicTypeSize) private var dynamicTypeSize
    @Environment(\.openURL) private var openURL
    @State private var selectingNationality = false
    @State private var actionMessage: String?

    private var title: String { LioLocalSupportCopy.title(language) }

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 24) {
                directorySections
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            .padding(18)
        }
        .foregroundStyle(LioTheme.ink)
        .lioPageCanvas()
        .tint(LioTheme.vermilion)
        .navigationTitle(dynamicTypeSize.isAccessibilitySize ? "" : title)
        .navigationBarTitleDisplayMode(.inline)
        .lioNavigationBarBackground()
        .toolbarColorScheme(colorScheme, for: .navigationBar)
        .lioHidesTabBar()
        .toolbar {
            if !dynamicTypeSize.isAccessibilitySize {
                ToolbarItem(placement: .principal) {
                    RunReadableText(text: title, style: .headline, color: LioTheme.ink)
                        .fixedSize()
                        .accessibilityAddTraits(.isHeader)
                }
            }
        }
        .sheet(isPresented: $selectingNationality) {
            if let catalog = directory {
                LocalSupportEmbassyPicker(language: language, embassies: catalog.embassies,
                                          nationality: $nationality)
            }
        }
        .alert(LioLocalSupportCopy.title(language), isPresented: Binding(
            get: { actionMessage != nil },
            set: { if !$0 { actionMessage = nil } }
        )) {
            Button(LioLocalSupportCopy.ok(language), role: .cancel) {}
        } message: {
            Text(actionMessage ?? "")
        }
    }

    @ViewBuilder private var directorySections: some View {
        if dynamicTypeSize.isAccessibilitySize {
            heading(title)
        }
        emergency(LocalSupportDirectory.emergencyContacts)
        contacts(LioLocalSupportCopy.helpLines(language), LocalSupportDirectory.helpContacts)
        VStack(alignment: .leading, spacing: 10) {
            heading(LioLocalSupportCopy.showAndFindHelp(language))
            helpCard
            NavigationLink {
                LioAntiScamGuideView(language: language)
            } label: {
                linkCard(LioAntiScamCopy.navigationTitle(language), symbol: "shield.lefthalf.filled",
                         detail: LioLocalSupportCopy.antiScamDetail(language))
            }
            .buttonStyle(.plain)
            .accessibilityIdentifier("lio.support.antiscam")
            if LioLocalAddressFeature.enabledInBuild, let nearbyService {
                whereAmI(nearbyService)
            }
            NavigationLink {
                LioConsulateDirectoryView(language: language)
            } label: {
                linkCard(LioLocalSupportCopy.consulatesGeneral(language), symbol: "building.columns",
                         detail: LioLocalSupportCopy.consulatesDetail(language))
            }
            .buttonStyle(.plain)
            .accessibilityIdentifier("lio.support.consulates")
        }
        if let catalog = directory {
            embassySection(catalog.embassies)
        } else {
            Text(LioLocalSupportCopy.embassyLoadFailed(language))
                .foregroundStyle(LioTheme.inkSecondary)
        }
        contacts(LioLocalSupportCopy.consumerServices(language), LocalSupportDirectory.consumerContacts)
        if let draftStorage {
            LioLocalSupportDraftEditor(language: language, storage: draftStorage)
        }
        VStack(alignment: .leading, spacing: 6) {
            if let catalog = directory {
                Text(LioLocalSupportCopy.verifiedAsOf(catalog.verifiedAt, language))
            }
            Text(LioLocalSupportCopy.availabilityMayChange(language))
        }
        .font(.footnote)
        .foregroundStyle(LioTheme.inkSecondary)
        #if DEBUG
        if let value = ProcessInfo.processInfo.environment["G2C_LOCAL_SUPPORT_TEST_PHONE"],
           let test = try? LocalSupportPhone(value) {
            Button(language.text("Test dial", "测试拨号")) { dial(test) }
                .frame(minHeight: 44)
                .accessibilityIdentifier("lio.support.test-dial")
        }
        #endif
    }

    private var helpCard: some View {
        NavigationLink {
            LioShowCardHelpView(language: language)
        } label: {
            linkCard(LioLocalSupportCopy.showALocal(language), symbol: "text.bubble",
                     detail: LioLocalSupportCopy.showALocalDetail(language))
        }
        .buttonStyle(.plain)
        .accessibilityIdentifier("lio.support.help-card")
    }

    private func whereAmI(_ service: LioNearbyService) -> some View {
        NavigationLink {
            LioLocalAddressView(language: language) {
                await LioLocalAddressResult.lookup(position: { try await service.currentLocation().coordinate },
                                                   reverse: service.reverse)
            }
        } label: {
            linkCard(LioLocalSupportCopy.whereAmI(language), symbol: "location",
                     detail: LioLocalSupportCopy.whereAmIDetail(language))
        }
        .buttonStyle(.plain)
        .accessibilityIdentifier("lio.support.where-am-i")
    }

    private func linkCard(_ title: String, symbol: String, detail: String) -> some View {
        HStack(spacing: LioTheme.Spacing.sm) {
            Image(systemName: symbol)
                .font(.title3)
                .foregroundStyle(LioTheme.porcelain)
                .frame(width: 40, height: 40)
                .background(LioTheme.surfaceSunken, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small))
                .accessibilityHidden(true)
            VStack(alignment: .leading, spacing: 2) {
                Text(title).font(.headline)
                Text(detail).font(.footnote).foregroundStyle(LioTheme.inkSecondary)
            }
            Spacer(minLength: 8)
            Image(systemName: "chevron.forward").font(.footnote).foregroundStyle(LioTheme.inkSecondary)
                .accessibilityHidden(true)
        }
        .foregroundStyle(LioTheme.ink)
        .padding(12)
        .frame(maxWidth: .infinity, minHeight: 64, alignment: .leading)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
        .contentShape(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
        .accessibilityElement(children: .combine)
    }

    private func emergency(_ contacts: [LocalSupportDirectory.Contact]) -> some View {
        VStack(alignment: .leading, spacing: 10) {
            heading(LioLocalSupportCopy.emergencyNumbers(language))
            let buttons = ForEach(contacts) { contact in
                Button {
                    dial(contact.phone)
                } label: {
                    VStack(alignment: .leading, spacing: 4) {
                        // R1 (#2679): the theme's vermilion, not the system red beside it, and the Chinese name in
                        // the Hanzi role so the person shown reads it first (§3).
                        let icon = Image(systemName: "phone.fill")
                            .foregroundStyle(LioTheme.vermilion)
                            .accessibilityHidden(true)
                        let name = Text(contact.title.zh).lioTypeface(.hanziStop)
                        if compactEmergencyCards {
                            let heading = dynamicTypeSize.isAccessibilitySize
                                ? AnyLayout(VStackLayout(alignment: .leading, spacing: 4))
                                : AnyLayout(HStackLayout(spacing: 6))
                            heading {
                                icon
                                name
                            }
                        } else {
                            icon
                            name
                        }
                        Text(language == .chinese ? contact.title.en : contact.title.localized(language))
                            .font(.subheadline)
                        Text(contact.phone.number).font(.title2.monospacedDigit())
                    }
                    .padding(12)
                    .frame(maxWidth: .infinity, minHeight: 44, alignment: .leading)
                    .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
                    .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                .accessibilityIdentifier("lio.support." + contact.id)
            }
            if dynamicTypeSize.isAccessibilitySize {
                VStack(spacing: 10) { buttons }
            } else {
                LazyVGrid(columns: [GridItem(.flexible()), GridItem(.flexible())], spacing: 10) {
                    buttons
                }
            }
        }
    }

    private func contacts(_ label: String, _ contacts: [LocalSupportDirectory.Contact]) -> some View {
        VStack(alignment: .leading, spacing: 10) {
            heading(label)
            ForEach(contacts) { contact in
                let layout = dynamicTypeSize.isAccessibilitySize
                    ? AnyLayout(VStackLayout(alignment: .leading, spacing: 8))
                    : AnyLayout(HStackLayout(spacing: 10))
                layout {
                    VStack(alignment: .leading, spacing: 4) {
                        Text(contact.title.localized(language)).font(.headline)
                        Text(contact.phone.number).monospacedDigit()
                        if let detail = contact.detail {
                            Text(detail.localized(language))
                                .font(.subheadline)
                                .foregroundStyle(LioTheme.inkSecondary)
                        }
                    }
                    .fixedSize(horizontal: false, vertical: true)
                    if !dynamicTypeSize.isAccessibilitySize {
                        Spacer(minLength: 4)
                    }
                    Button {
                        dial(contact.phone)
                    } label: {
                        Image(systemName: "phone.fill")
                            .foregroundStyle(LioTheme.porcelain)
                            .frame(minWidth: 46, minHeight: 46)
                            .contentShape(Rectangle())
                    }
                    .buttonStyle(.plain)
                    .accessibilityLabel(LioLocalSupportCopy.callPrefix(language) + " " + contact.title.localized(language))
                    .accessibilityIdentifier("lio.support." + contact.id)
                }
                .padding(12)
                .frame(maxWidth: .infinity, alignment: .leading)
                .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
            }
        }
    }

    private func embassySection(_ embassies: [LocalSupportDirectory.Embassy]) -> some View {
        VStack(alignment: .leading, spacing: 10) {
            heading(LioLocalSupportCopy.myEmbassy(language))
            let selection = embassies.first { $0.countryCode == nationality }
            if let selection {
                LocalSupportEmbassyCard(language: language, embassy: selection, dial: dial, copy: copy)
            }
            if embassies.isEmpty {
                Text(LioLocalSupportCopy.embassyUnavailable(language))
                    .foregroundStyle(LioTheme.inkSecondary)
            } else {
                Button(selection == nil
                       ? LioLocalSupportCopy.chooseNationality(language)
                       : LioLocalSupportCopy.changeNationality(language)) {
                    selectingNationality = true
                }
                .buttonStyle(LioSecondaryButtonStyle())
                .accessibilityIdentifier("lio.support.nationality")
            }
        }
    }

    private func heading(_ text: String) -> some View {
        // R1 (#2679): section headings in the `section` role, below the page title rather than competing with it.
        Text(text).lioTypeface(.section).foregroundStyle(LioTheme.ink).accessibilityAddTraits(.isHeader)
    }

    private func dial(_ phone: LocalSupportPhone) {
        openURL(phone.url) { accepted in
            if !accepted {
                actionMessage = LioLocalSupportCopy.cannotOpenDialer(language)
            }
        }
    }

    private func copy(_ address: String) { UIPasteboard.general.string = address }
}

private struct LocalSupportEmbassyCard: View {
    let language: LioLanguage
    let embassy: LocalSupportDirectory.Embassy
    let dial: (LocalSupportPhone) -> Void
    let copy: (String) -> Void

    @Environment(\.openURL) private var openURL
    @State private var mapUnavailable = false

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            Text(embassy.name.localized(language)).font(.headline)
            if let address = embassy.address {
                Text(address.localized(language))
            }
            if let phone = embassy.phone {
                Text(phone.number).monospacedDigit()
                Button(LioLocalSupportCopy.callEmbassy(language)) { dial(phone) }
                    .frame(minHeight: 44)
                    .accessibilityIdentifier("lio.support.embassy.call")
            } else {
                Text(LioLocalSupportCopy.switchboardUnavailable(language))
                    .foregroundStyle(LioTheme.inkSecondary)
            }
            if let phone = embassy.consularPhone {
                Button(LioLocalSupportCopy.callConsular(language) + " " + phone.number) { dial(phone) }
                    .frame(minHeight: 44)
            }
            if let address = embassy.address {
                Button(LioLocalSupportCopy.copyAddress(language)) { copy(address.zh) }
                    .frame(minHeight: 44)
                    .accessibilityIdentifier("lio.support.embassy.copy-address")
                Button(LioLocalSupportCopy.openInMaps(language)) {
                    openInMaps(address: address.zh)
                }
                .frame(minHeight: 44)
                .accessibilityIdentifier("lio.support.embassy.open-map")
                if embassy.latitude == nil {
                    Text(LioLocalSupportCopy.mapsOfflineNote(language))
                        .font(.footnote)
                        .foregroundStyle(LioTheme.inkSecondary)
                }
            }
        }
        .padding(12)
        .frame(maxWidth: .infinity, alignment: .leading)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
        .alert(LioLocalSupportCopy.mapsOpenFailed(language), isPresented: $mapUnavailable) {
            if let address = embassy.address {
                Button(LioLocalSupportCopy.copyAddress(language)) { copy(address.zh) }
            }
            Button(LioLocalSupportCopy.ok(language), role: .cancel) {}
        }
    }

    private func openInMaps(address: String) {
        if let latitude = embassy.latitude, let longitude = embassy.longitude {
            let coordinate = CLLocationCoordinate2D(latitude: latitude, longitude: longitude)
            let item = MKMapItem(placemark: MKPlacemark(coordinate: coordinate))
            item.name = embassy.name.localized(language)
            mapUnavailable = !item.openInMaps()
            return
        }

        var url = URLComponents()
        url.scheme = "https"
        url.host = "maps.apple.com"
        url.path = "/"
        url.queryItems = [URLQueryItem(name: "q", value: "\(embassy.name.zh) \(address)")]
        guard let mapsURL = url.url else {
            mapUnavailable = true
            return
        }
        openURL(mapsURL) { accepted in mapUnavailable = !accepted }
    }
}

private struct LocalSupportEmbassyPicker: View {
    let language: LioLanguage
    let embassies: [LocalSupportDirectory.Embassy]
    @Binding var nationality: String
    @Environment(\.dismiss) private var dismiss
    @State private var search = ""

    private var filtered: [LocalSupportDirectory.Embassy] {
        embassies.filter {
            search.isEmpty || $0.country.zh.localizedStandardContains(search)
                || $0.country.en.localizedStandardContains(search)
                || $0.name.localized(language).localizedStandardContains(search)
        }.sorted { $0.country.localized(language).localizedCompare($1.country.localized(language)) == .orderedAscending }
    }

    var body: some View {
        NavigationStack {
            List {
                let matches = filtered
                if matches.isEmpty {
                    Text(LioLocalSupportCopy.noMatchingCountries(language))
                        .foregroundStyle(LioTheme.ink)
                        .accessibilityIdentifier("lio.support.country-empty")
                }
                ForEach(matches) { embassy in
                    Button {
                        nationality = embassy.countryCode
                        dismiss()
                    } label: {
                        Text(embassy.country.localized(language)).frame(minHeight: 44)
                    }
                    .accessibilityIdentifier("lio.support.country." + embassy.countryCode)
                }
            }
            .searchable(text: $search, placement: .navigationBarDrawer(displayMode: .always),
                        prompt: LioLocalSupportCopy.searchCountries(language))
            .navigationTitle(LioLocalSupportCopy.chooseNationality(language))
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    // R1 (#2782): ink like the other sheets' Close; vermilion stays on the page's main action.
                    Button(LioLocalSupportCopy.close(language)) { dismiss() }
                        .tint(LioTheme.ink)
                }
            }
        }
    }
}
#endif
