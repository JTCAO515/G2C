import SwiftUI

private extension LioTheme {
    enum MePostcardShadow {
        static let printedStamp: CGFloat = 8
        #if os(iOS)
        static let invitationTile: CGFloat = 5
        static let preview: CGFloat = 6
        static let cityStamp: CGFloat = 3
        #endif
    }
}

/// A public label, generated once per draft. No account, credential, device or URL data.
struct LioMeInvitationDraft: Equatable {
    let source = "SRC-" + UUID().uuidString.prefix(13).replacingOccurrences(of: "-", with: "")
    var city = PostcardStamp.beijing
    var signed = false

    static func sharingEnabled(_ flags: LioRedesignFlags) -> Bool { flags[.share] && flags[.postcard] }

    /// Featured travel cities shown first in the invitation picker (aligned with the invitation concept).
    static let popularCityIDs = [
        "beijing", "shanghai", "chengdu", "hangzhou",
        "xian", "chongqing", "guangzhou", "shenzhen",
    ]

    /// All Metro city stamps (excluding Lio) with popular representative cities pinned first,
    /// preserving the catalogue order for the remaining cities.
    static let orderedStamps: [PostcardStamp] = {
        let cityStamps = PostcardStamp.allCases.filter { $0 != .lio }
        let byID = Dictionary(cityStamps.map { ($0.id, $0) }, uniquingKeysWith: { first, _ in first })
        var seen = Set<String>()
        var result = [PostcardStamp]()
        result.reserveCapacity(cityStamps.count)
        for id in popularCityIDs {
            if let stamp = byID[id], seen.insert(id).inserted {
                result.append(stamp)
            }
        }
        for stamp in cityStamps where seen.insert(stamp.id).inserted {
            result.append(stamp)
        }
        return result
    }()
}

/// Geometry shared by the horizontal city stamp strip and regression tests.
struct LioInvitationStampLayout: Equatable, Sendable {
    static let defaultWidth: CGFloat = 82
    static let border: CGFloat = 5
    /// Portrait postage-stamp proportion that keeps 2:1 landmark illustrations naturally framed.
    static let heightRatio: CGFloat = 1.10
    static let spacing: CGFloat = 10
    static let labelSpacing: CGFloat = 8
    static let verticalPadding: CGFloat = 6
    static let horizontalPadding: CGFloat = 3

    let width: CGFloat
    let stampHeight: CGFloat
    let artSize: CGSize
    let stampSize: CGSize

    init(width: CGFloat = defaultWidth) {
        let safeWidth = max(width, Self.border * 2 + 1)
        let height = (safeWidth * Self.heightRatio).rounded()
        self.width = safeWidth
        self.stampHeight = height
        self.stampSize = CGSize(width: safeWidth, height: height)
        self.artSize = CGSize(width: safeWidth - Self.border * 2, height: height - Self.border * 2)
    }

    func cardFrame(at index: Int, labelHeight: CGFloat = 0) -> CGRect {
        let x = Self.horizontalPadding + CGFloat(index) * (width + Self.spacing)
        let totalHeight = stampHeight + (labelHeight > 0 ? Self.labelSpacing + labelHeight : 0)
        return CGRect(x: x, y: Self.verticalPadding, width: width, height: totalHeight)
    }

    func stampIndex(at point: CGPoint, count: Int, labelHeight: CGFloat = 0) -> Int? {
        for index in 0..<max(count, 0) where cardFrame(at: index, labelHeight: labelHeight).contains(point) {
            return index
        }
        return nil
    }
}

/// Key identifying a rendered invitation preview image; ignores `signature` when unsigned.
struct LioMeInvitationPreviewKey: Hashable, Sendable {
    let source: String
    let cityID: String
    let signed: Bool
    let language: LioLanguage
    let signature: String?

    init(draft: LioMeInvitationDraft, language: LioLanguage, signature: String?) {
        self.source = draft.source
        self.cityID = draft.city.id
        self.signed = draft.signed
        self.language = language
        self.signature = draft.signed ? signature : nil
    }
}

/// Bounded LRU cache of rendered invitation exports so switching back to recent cities is instantaneous
/// without retaining unbounded full-resolution bitmaps in memory.
@MainActor final class LioMeInvitationPreviewCache {
    let limit: Int
    private var entries = [LioMeInvitationPreviewKey: PostcardExport]()
    private var order = [LioMeInvitationPreviewKey]()

    init(limit: Int = 4) {
        self.limit = max(limit, 1)
    }

    var count: Int { entries.count }

    func export(for key: LioMeInvitationPreviewKey) -> PostcardExport? {
        guard let hit = entries[key] else { return nil }
        if let index = order.firstIndex(of: key) {
            order.remove(at: index)
            order.append(key)
        }
        return hit
    }

    func store(_ export: PostcardExport, for key: LioMeInvitationPreviewKey) {
        if let index = order.firstIndex(of: key) {
            order.remove(at: index)
        }
        entries[key] = export
        order.append(key)
        while order.count > limit {
            let oldest = order.removeFirst()
            entries.removeValue(forKey: oldest)
        }
    }

    func removeSigned() {
        let signedKeys = order.filter(\.signed)
        for key in signedKeys {
            entries.removeValue(forKey: key)
        }
        order.removeAll(where: \.signed)
    }
}

/// SwiftUI discards both the rendered image and the sheet when this identity changes.
/// These fields never enter the renderer.
struct LioMeInvitationScope: Hashable {
    private let owner: LioProfileSetupClient.Owner?
    private let sessionID: UUID?
    private let agreement: ObjectIdentifier
    private let revision: Int

    @MainActor init?(owner: LioProfileSetupClient.Owner?, session: LioSessionAvailability?,
                     consent: LioConsent?, current: Bool, preview: Bool) {
        guard current, let consent, consent.storageAgreed,
              session?.available ?? preview else { return nil }
        self.owner = owner
        sessionID = session?.revision
        agreement = ObjectIdentifier(consent)
        revision = consent.revision
    }
}

struct LioMePostcard: View {
    let language: LioLanguage
    let draft: LioMeInvitationDraft
    let illustration: Image
    let stamp: CGImage
    let qr: CGImage
    let signature: String?

    private let paper = Color(red: 1, green: 0.94, blue: 0.83)
    private let teal = Color(red: 0.02, green: 0.30, blue: 0.31)
    static let size = CGSize(width: 1200, height: 1040)

    var body: some View {
        VStack(spacing: 0) {
            illustration.resizable().scaledToFill()
                .frame(width: 1200, height: 660).clipped()
                .overlay(alignment: .topTrailing) {
                    Image(decorative: stamp, scale: 1).resizable().frame(width: 264, height: 172)
                        .rotationEffect(.degrees(-5)).shadow(radius: LioTheme.MePostcardShadow.printedStamp).padding(38)
                }
                .overlay {
                    LinearGradient(stops: [.init(color: .clear, location: 0.6), .init(color: paper, location: 1)],
                                   startPoint: .top, endPoint: .bottom)
                }
            Spacer(minLength: 0)
            footer
        }
        .overlay(alignment: .topLeading) {
            VStack(alignment: .leading, spacing: 8) {
                Text(language.text("Greetings from", "来自")).font(.system(size: 74, weight: .bold, design: .serif)).italic()
                Text(verbatim: draft.city.name(language)).font(.system(size: 92, weight: .heavy, design: .serif)).italic()
                    .lineLimit(1).minimumScaleFactor(0.55)
                Text(language.text("Let’s explore China together!", "一起去中国看看吧！"))
                    .font(.system(size: 49, design: .serif)).italic().foregroundStyle(.black)
                if draft.signed, let signature {
                    Text(verbatim: signature).font(.system(size: 48, design: .serif)).italic().foregroundStyle(.black)
                        .lineLimit(1).minimumScaleFactor(0.55)
                }
            }
            .padding(.horizontal, 54).padding(.top, 485)
        }
        .frame(width: Self.size.width, height: Self.size.height)
        .background(paper).foregroundStyle(teal)
    }

    private var footer: some View {
        HStack(spacing: 26) {
            #if os(iOS)
            Image("LioHead", bundle: .module).resizable().scaledToFit().frame(width: 98, height: 102)
            #endif
            Text(verbatim: "Go2China").font(.system(size: 56, weight: .bold))
                .foregroundStyle(Color(red: 0.28, green: 0.18, blue: 0.27))
            Spacer()
            Divider().frame(height: 84)
            VStack(alignment: .leading, spacing: 6) {
                Text(language.text("Invitation source", "邀请来源码")).font(.system(size: 30))
                Text(verbatim: draft.source).font(.system(size: 37, weight: .bold, design: .monospaced))
                Text(language.text("No beta access", "不提供内测资格")).font(.system(size: 26))
            }
            .lineLimit(1).minimumScaleFactor(0.8)
            Spacer()
            let side = CGFloat(qr.width * (134 / qr.width))
            Image(decorative: qr, scale: 1).interpolation(.none).resizable()
                .frame(width: side, height: side).padding(20).background(.white)
        }
        .frame(height: 192).overlay(alignment: .top) { Divider() }
        .padding(.horizontal, 48).padding(.bottom, 12)
    }

    @MainActor func rendered() -> CGImage? {
        LioShareRenderer.render(self, pixels: Self.size, colorScheme: .light)
    }
}

#if os(iOS)
extension PostcardStamp {
    @MainActor var illustration: Image? {
        if self == .beijing { return LioRedesignAssets.image(id: "idea.beijing.wall") }
        if let cover = LioPosterLion.coverID(city: id, prefersTall: false) {
            return LioRedesignAssets.image(id: cover)
        }
        return LioMetroTile.image(for: id).map { Image(decorative: $0, scale: 1) }
    }
}

struct LioMeInvitationTile: View {
    let language: LioLanguage
    @Environment(\.dynamicTypeSize) private var typeSize

    var body: some View {
        let layout = typeSize >= .xxLarge ? AnyLayout(VStackLayout(alignment: .leading, spacing: 16))
                                          : AnyLayout(HStackLayout(spacing: 12))
        layout {
            VStack(alignment: .leading, spacing: 5) {
                Text(language.text("Invitation", "邀请")).font(.title2.weight(.heavy))
                    .foregroundStyle(LioGlassPalette.selected)
                HStack(spacing: 3) {
                    Text(language.text("Share a postcard", "分享明信片"))
                    Image(systemName: "chevron.forward").font(.caption.bold())
                }
                .font(.subheadline).foregroundStyle(LioGlassPalette.muted)
            }
            .fixedSize(horizontal: false, vertical: true)
            .layoutPriority(1)
            if let picture = PostcardStamp.beijing.illustration {
                Color.clear.aspectRatio(1.46, contentMode: .fit)
                    .overlay { picture.resizable().scaledToFill() }.clipped()
                    .overlay(alignment: .topTrailing) {
                        Image(LioMetroTile.assetName(for: "beijing"), bundle: .module)
                            .resizable().scaledToFit().frame(width: 48).padding(3)
                            .background(LioStampPaper(step: 5)).padding(6)
                    }
                    .padding(6).background(LioStampPaper(step: 8))
                    .rotationEffect(.degrees(-6)).shadow(color: .black.opacity(0.18), radius: LioTheme.MePostcardShadow.invitationTile, y: 3)
                    .accessibilityHidden(true)
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .padding(.horizontal, 16).padding(.vertical, 22)
        .meGlassCard().contentShape(Rectangle())
    }
}

struct LioMeInvitePage: View {
    let language: LioLanguage
    let signature: String?
    let owner: LioProfileSetupClient.Owner?
    @Environment(\.lioMeSession) private var session
    @Environment(\.lioConsent) private var consent
    @Environment(\.lioConsentSessionIsCurrent) private var sessionIsCurrent
    @Environment(\.scenePhase) private var phase

    private var scope: LioMeInvitationScope? {
        LioMeInvitationScope(owner: owner, session: session, consent: consent,
                             current: sessionIsCurrent(), preview: LioMePreview.enabled)
    }

    var body: some View {
        if let opened = scope, phase != .background {
            LioMeInvitationComposer(language: language, signature: signature) {
                phase == .active && scope == opened && LioMeInvitationDraft.sharingEnabled(.current)
            }
            .id(opened)
        } else {
            Text(language.text("This invitation is no longer available.", "这张邀请已失效。"))
                .toolbar(.visible, for: .navigationBar)
        }
    }
}

private struct LioMeInvitationComposer: View {
    let language: LioLanguage
    let signature: String?
    let canShare: @MainActor () -> Bool
    @State private var draft = LioMeInvitationDraft()
    @State private var sheet: PostcardExport?
    @State private var shareFailed = false
    @State private var renderFailed = false
    private var city: PostcardStamp { draft.city }
    @State private var stamps = PostcardStampArt()
    @State private var previewCache = LioMeInvitationPreviewCache()
    @State private var qrImage: CGImage?
    @State private var preview: PostcardExport?
    @State private var renderedKey: LioMeInvitationPreviewKey?
    @ScaledMetric(relativeTo: .footnote) private var width: CGFloat = LioInvitationStampLayout.defaultWidth
    private let teal = Color(red: 0, green: 0.43, blue: 0.46)
    private static let switchDebounce: Duration = .milliseconds(60)

    private var currentKey: LioMeInvitationPreviewKey {
        LioMeInvitationPreviewKey(draft: draft, language: language, signature: signature)
    }

    private var previewIsCurrent: Bool {
        preview != nil && renderedKey == currentKey
    }

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 24) {
                Text(language.text("Invitation", "邀请")).font(.title.bold())
                    .frame(maxWidth: .infinity).padding(.horizontal, 48).frame(minHeight: 44)
                    .overlay(alignment: .leading) { LioMeBackButton(language: language) }
                Text(language.text("Choose a city", "选择城市")).font(.title3.bold())
                LioMeInvitationStampStrip(
                    language: language,
                    stamps: LioMeInvitationDraft.orderedStamps,
                    selectedCity: city,
                    width: width
                ) { stamp in
                    draft.city = stamp
                }
                previewSection
                VStack(spacing: 12) {
                    if let signature, !LioInvitationInput.accepts(signature) {
                        Toggle(isOn: $draft.signed) {
                            Text(language.text("Sign as \(signature)", "署名为\(signature)"))
                        }
                        .tint(teal).font(.subheadline)
                        .accessibilityIdentifier("lio.me.invite.signature")
                    }
                    Button {
                        guard canShare(), previewIsCurrent, let preview, sheet == nil else { return }
                        shareFailed = false
                        sheet = preview
                    } label: {
                        Label(language.text("Share Your Invitation", "分享邀请"), systemImage: "square.and.arrow.up")
                            .font(.headline).foregroundStyle(.white)
                            .frame(maxWidth: .infinity, minHeight: 54)
                            .background(Color(red: 0.34, green: 0.21, blue: 0.32), in: Capsule())
                    }
                    .buttonStyle(.plain)
                    .disabled(!canShare() || !previewIsCurrent || sheet != nil)
                    .accessibilityIdentifier("lio.me.invite.share")
                    Text(language.text("The code only marks this invitation. Friends register or sign in themselves. It doesn’t grant beta access.",
                                       "来源码只标记这张邀请。朋友需自行注册或登录，不获得内测资格。"))
                        .font(.subheadline).multilineTextAlignment(.center)
                    if shareFailed {
                        Text(PostcardProblem.share.notice(language)).foregroundStyle(LioTheme.vermilion)
                    }
                }
            }
            .foregroundStyle(LioGlassPalette.selected)
            .frame(maxWidth: LioGlassMetrics.maxBarWidth)
            .padding(12).frame(maxWidth: .infinity)
        }
        .background { LioMeCanvas() }
        .toolbar(.hidden, for: .navigationBar)
        .lioHidesTabBar()
        .onChange(of: signature) {
            draft.signed = false
            previewCache.removeSigned()
        }
        .onChange(of: currentKey) { _, next in
            sheet = nil
            shareFailed = false
            renderFailed = false
            if let cached = previewCache.export(for: next) {
                preview = cached
                renderedKey = next
            }
        }
        .task(id: currentKey) {
            await loadPreview(for: currentKey)
        }
        .sheet(item: $sheet) { item in
            if canShare(), previewIsCurrent, item.id == preview?.id {
                LioShareSheet(LioSharedImage(item.image)) { _, failed in
                    guard sheet?.id == item.id else { return }
                    sheet = nil
                    shareFailed = failed
                }
                .ignoresSafeArea()
            }
        }
    }

    @ViewBuilder private var previewSection: some View {
        if let preview {
            Image(decorative: preview.image, scale: 1).resizable().scaledToFit()
                .clipShape(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
                .shadow(color: .black.opacity(0.16), radius: LioTheme.MePostcardShadow.preview, y: 4)
                .opacity(previewIsCurrent ? 1 : 0.65)
                .overlay {
                    if !previewIsCurrent {
                        ProgressView()
                            .tint(teal)
                            .allowsHitTesting(false)
                    }
                }
                .accessibilityElement(children: .ignore)
                .accessibilityLabel(
                    previewIsCurrent
                        ? language.text("Greetings from \(city.name(language)). Scan to visit go2china.space.",
                                        "来自\(city.name(language))的问候。扫码访问 go2china.space。")
                        : language.text("Updating postcard preview", "正在更新明信片预览")
                )
                .accessibilityValue(previewIsCurrent ? draft.source : "")
                .accessibilityIdentifier("lio.me.invite.preview")
        } else if renderFailed {
            Text(PostcardProblem.render.notice(language))
        } else {
            Color.clear
                .aspectRatio(LioMePostcard.size.width / LioMePostcard.size.height, contentMode: .fit)
                .overlay {
                    ProgressView().tint(teal)
                }
                .accessibilityLabel(language.text("Updating postcard preview", "正在更新明信片预览"))
        }
    }

    private func loadPreview(for key: LioMeInvitationPreviewKey) async {
        if renderedKey == key, preview != nil { return }
        if let cached = previewCache.export(for: key) {
            preview = cached
            renderedKey = key
            renderFailed = false
            return
        }
        if preview == nil {
            await Task.yield()
        } else {
            do {
                try await Task.sleep(for: Self.switchDebounce)
            } catch {
                return
            }
        }
        guard !Task.isCancelled, key == currentKey else { return }
        if qrImage == nil {
            qrImage = PostcardDestination.current.qr()
        }
        guard let picture = draft.city.illustration,
              let stamp = stamps.image(for: draft.city),
              let qr = qrImage else {
            preview = nil
            renderedKey = nil
            renderFailed = true
            return
        }
        let rendered = LioMePostcard(
            language: language,
            draft: draft,
            illustration: picture,
            stamp: stamp,
            qr: qr,
            signature: signature
        ).rendered()
        guard !Task.isCancelled, key == currentKey else { return }
        guard let rendered else {
            preview = nil
            renderedKey = nil
            renderFailed = true
            return
        }
        let export = PostcardExport(image: rendered)
        previewCache.store(export, for: key)
        preview = export
        renderedKey = key
        renderFailed = false
    }
}

struct LioInvitationStampFramesKey: PreferenceKey {
    static let defaultValue: [String: CGRect] = [:]

    static func reduce(value: inout [String: CGRect], nextValue: () -> [String: CGRect]) {
        value.merge(nextValue()) { _, latest in latest }
    }
}

struct LioMeInvitationStampStrip: View {
    let language: LioLanguage
    let stamps: [PostcardStamp]
    let selectedCity: PostcardStamp
    let width: CGFloat
    let onSelect: (PostcardStamp) -> Void
    private let teal = Color(red: 0, green: 0.43, blue: 0.46)
    static let coordinateSpaceName = "lio.invite.strip"

    private var layout: LioInvitationStampLayout { LioInvitationStampLayout(width: width) }

    var body: some View {
        ScrollView(.horizontal, showsIndicators: false) {
            LazyHStack(alignment: .top, spacing: LioInvitationStampLayout.spacing) {
                ForEach(stamps) { stamp in
                    cityButton(stamp, metrics: layout)
                }
            }
            .padding(.vertical, LioInvitationStampLayout.verticalPadding)
            .padding(.horizontal, LioInvitationStampLayout.horizontalPadding)
            .coordinateSpace(name: Self.coordinateSpaceName)
        }
    }

    private func cityButton(_ stamp: PostcardStamp, metrics: LioInvitationStampLayout) -> some View {
        let selected = selectedCity == stamp
        return Button { onSelect(stamp) } label: {
            VStack(spacing: LioInvitationStampLayout.labelSpacing) {
                Color.clear
                    .frame(width: metrics.artSize.width, height: metrics.artSize.height)
                    .overlay {
                        Image(LioMetroTile.assetName(for: stamp.id), bundle: .module)
                            .resizable()
                            .scaledToFill()
                            .allowsHitTesting(false)
                    }
                    .clipped()
                    .contentShape(Rectangle())
                    .padding(LioInvitationStampLayout.border)
                    .background(LioStampPaper(step: 9))
                    .frame(width: metrics.stampSize.width, height: metrics.stampSize.height)
                    .contentShape(Rectangle())
                    .shadow(color: .black.opacity(0.14), radius: LioTheme.MePostcardShadow.cityStamp, y: 2)
                    .overlay(alignment: .bottomTrailing) {
                        if selected {
                            Image(systemName: "checkmark.circle.fill").font(.title2)
                                .symbolRenderingMode(.palette).foregroundStyle(.white, teal).padding(3)
                                .allowsHitTesting(false)
                        }
                    }
                    .overlay {
                        if selected {
                            RoundedRectangle(cornerRadius: LioTheme.Radius.small).stroke(teal, lineWidth: 2)
                                .allowsHitTesting(false)
                        }
                    }
                ZStack {
                    // Reserve a constant bold single-line slot so shrinking/bolding long names never jitters height.
                    Text(verbatim: "Hg")
                        .font(.footnote.weight(.bold))
                        .lineLimit(1)
                        .hidden()
                        .accessibilityHidden(true)
                    Text(stamp.name(language))
                        .font(.footnote.weight(selected ? .bold : .regular))
                        .lineLimit(1)
                        .minimumScaleFactor(0.72)
                        .multilineTextAlignment(.center)
                }
                .frame(width: metrics.width)
            }
            .frame(width: metrics.width)
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .frame(width: metrics.width)
        .contentShape(Rectangle())
        .background {
            GeometryReader { proxy in
                Color.clear.preference(
                    key: LioInvitationStampFramesKey.self,
                    value: [stamp.id: proxy.frame(in: .named(Self.coordinateSpaceName))]
                )
            }
            .allowsHitTesting(false)
        }
        .accessibilityLabel(stamp.name(language))
        .accessibilityAddTraits(selected ? .isSelected : [])
        .accessibilityIdentifier("lio.invite.stamp." + stamp.id)
    }
}
#endif
