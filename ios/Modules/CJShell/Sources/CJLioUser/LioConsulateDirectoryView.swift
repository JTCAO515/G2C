#if os(iOS)
import SwiftUI

struct LioConsulateDirectoryView: View {
    let language: LioLanguage
    @State private var search = ""
    private static let directory = Result { try LioConsulateDirectory.bundled() }

    var body: some View {
        List {
            switch Self.directory {
            case .success(let entries):
                let query = search.trimmingCharacters(in: .whitespacesAndNewlines)
                let matches = LioConsulateDirectory.ordered(query.isEmpty ? entries : entries.filter { $0.matches(query) },
                                           in: language)
                if matches.isEmpty {
                    Text(language.text("No matching consulates. Try another country, city or district.",
                                       "没有找到匹配的总领馆，请换一个国家、城市或领区。"))
                        .foregroundStyle(LioTheme.inkSecondary)
                        .lioRow()
                }
                ForEach(matches) { entry in
                    NavigationLink {
                        LioConsulateDetailView(entry: entry, language: language)
                    } label: {
                        VStack(alignment: .leading, spacing: 4) {
                            Text(entry.name(in: language))
                                .foregroundStyle(LioTheme.ink)
                            if language == .english, entry.nameEn != nil {
                                Text(entry.nameZh).font(.subheadline).foregroundStyle(LioTheme.inkSecondary)
                            }
                        }
                        .frame(minHeight: 44, alignment: .leading)
                    }
                    .accessibilityIdentifier("lio.support.consulate." + entry.source.lastPathComponent)
                    .lioRow()
                }
            case .failure:
                Text(language.text("Consulate information is unavailable.", "暂时无法显示总领馆目录。"))
                    .foregroundStyle(LioTheme.inkSecondary)
                    .lioRow()
            }
        }
        // R1 G1 (#2780): the Ask Lio background with `surface` rows, not the system's grey grouped list.
        .lioPage()
        .lioNavigationBarBackground()
        .searchable(text: $search, prompt: language.text("Country, city or district", "国家、城市或领区"))
        .navigationTitle(language.text("Consulates General", "总领馆"))
        .navigationBarTitleDisplayMode(.inline)
    }
}

private struct LioConsulateDetailView: View {
    let entry: LioConsulate
    let language: LioLanguage

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 16) {
                Text(entry.name(in: language))
                    .font(.title2.bold())
                    .accessibilityAddTraits(.isHeader)

                Link(destination: entry.source) {
                    Label(language.text("Official directory entry", "外交部官方目录"), systemImage: "arrow.up.right")
                        .foregroundStyle(LioTheme.ink)
                        .frame(maxWidth: .infinity, minHeight: 44, alignment: .leading)
                        .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                .accessibilityIdentifier("lio.support.consulate.source")

                if let address = language == .english ? entry.addressEn ?? entry.addressZh : entry.addressZh {
                    Text(language.text("Address", "地址")).font(.headline)
                    Text(address)
                }

                Text(language.text("Consular district", "领区")).font(.headline)
                if let district = language == .english ? entry.districtEn ?? entry.districtZh : entry.districtZh {
                    Text(district)
                        .foregroundStyle(LioTheme.inkSecondary)
                        .accessibilityIdentifier("lio.support.consulate.district")
                } else {
                    Text(language.text("China’s foreign ministry directory does not list this consular district.",
                                       "中国外交部目录未列出该馆领区。"))
                        .accessibilityIdentifier("lio.support.consulate.district-unlisted")
                    if let source = entry.additionalDistrictSource {
                        Link(destination: source) {
                            Label(language.text("See Austria’s official directory", "查看奥地利外交部目录"),
                                  systemImage: "arrow.up.right")
                                .foregroundStyle(LioTheme.ink)
                                .frame(maxWidth: .infinity, minHeight: 44, alignment: .leading)
                                .contentShape(Rectangle())
                        }
                        .buttonStyle(.plain)
                        .accessibilityIdentifier("lio.support.consulate.additional-source")
                        Text(language.text("This office does not handle passports, visas or document certification.",
                                           "该馆不办理护照、签证或文件认证。"))
                    }
                }
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            .padding(18)
        }
        .foregroundStyle(LioTheme.ink)
        .lioPageCanvas()
        .lioNavigationBarBackground()
        .navigationBarTitleDisplayMode(.inline)
    }
}
#endif
