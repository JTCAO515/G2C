#if os(iOS)
import SwiftUI

public struct LioBetaContentRow: View {
    let language: LioLanguage
    @Environment(LioBetaContent.self) private var updates: LioBetaContent?

    public init(language: LioLanguage) { self.language = language }

    public var body: some View {
        if !LioAppStoreReleaseFeature.isAppStoreRelease(), let updates {
            NavigationLink {
                LioBetaContentDetails(language: language, updates: updates)
            } label: {
                HStack(spacing: 12) {
                    LioMeRowIcon("arrow.triangle.2.circlepath")
                    Text(language.text("Beijing content", "北京内容"))
                        .foregroundStyle(LioTheme.ink)
                        .multilineTextAlignment(.leading)
                        .fixedSize(horizontal: false, vertical: true)
                        .frame(maxWidth: .infinity, alignment: .leading)
                    Spacer(minLength: 8)
                    Image(systemName: "chevron.forward")
                        .font(.footnote.weight(.semibold))
                        .foregroundStyle(LioTheme.inkSecondary)
                        .accessibilityHidden(true)
                }
                .padding(.vertical, 4)
                .frame(maxWidth: .infinity, minHeight: 44, alignment: .leading)
                .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .accessibilityIdentifier("lio.content.beijing")
        }
    }
}

private struct LioBetaContentDetails: View {
    let language: LioLanguage
    let updates: LioBetaContent

    private var status: String {
        switch updates.state {
        case .idle: language.text("Not checked yet", "尚未核对")
        case .checking: language.text("Checking…", "正在核对…")
        case .current(let version): language.text("Last verified v\(version)", "上次核对通过 v\(version)")
        case .outside(let version): language.text("This device is outside the v\(version) rollout.", "本机未命中 v\(version) 的发布范围。")
        case .offline: language.text("Offline. Showing available content.", "当前离线，显示本机可用内容。")
        case .rejected: language.text("Couldn’t verify the update.", "更新未通过校验。")
        case .unavailable: language.text("Update unavailable.", "暂时无法获取更新。")
        }
    }

    var body: some View {
        let snapshot = updates.client?.snapshot(for: "beijing")
        List {
            Section {
                LabeledContent(
                    language.text("Build", "构建"),
                    value: Bundle.main.object(forInfoDictionaryKey: "CFBundleVersion") as? String ?? "—"
                )
                if let snapshot {
                    let manifest = snapshot.manifest
                    LabeledContent(language.text("In use", "当前采用"), value: "v\(manifest.revision)")
                    LabeledContent(language.text("Digest", "内容摘要"), value: String(manifest.payloadDigest.prefix(16)))
                    LabeledContent(language.text("Valid until", "有效至")) {
                        Text(Date(timeIntervalSince1970: Double(manifest.expiresAt)), format: .dateTime.year().month().day().hour().minute())
                    }
                    LabeledContent(language.text("Metro artwork", "地铁贴图"),
                                   value: manifest.tile == nil ? language.text("Built in", "随包") : language.text("Updated", "已更新"))
                    let count = LioPlaceCatalog.current.hotels.filter { updates.client?.intro(for: $0.place) != nil }.count
                    LabeledContent(language.text("Updated hotel descriptions", "更新的酒店简介"), value: String(count))
                    LabeledContent(language.text("Smart sort", "智能排序"),
                                   value: manifest.order.isEmpty ? language.text("Built in", "随包") : language.text("Updated", "已更新"))
                } else {
                    Text(language.text("Using built-in content", "当前使用随包内容"))
                }
            } header: {
                Text(language.text("On this device", "本机内容"))
            } footer: {
                Text(language.text("This information stays on your device.", "采用记录仅在本机显示。"))
            }
            Section {
                Text(status).accessibilityIdentifier("lio.content.status")
                if let checked = updates.checkedAt {
                    LabeledContent(language.text("Last check", "上次核对")) {
                        Text(checked, format: .dateTime.month().day().hour().minute().second())
                    }
                }
                Button(language.text("Check for updates", "核对更新")) {
                    Task { await updates.check(manual: true) }
                }
                .disabled(updates.state == .checking)
                .accessibilityIdentifier("lio.content.check")
            }
        }
        .navigationTitle(language.text("Beijing content", "北京内容"))
        .navigationBarTitleDisplayMode(.inline)
    }
}
#endif
