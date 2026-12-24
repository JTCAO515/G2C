import Foundation

/// High-frequency traveler anti-scam warnings and 100% offline refusal/police cards (L0 trust infra).
struct LioAntiScamScenario: Identifiable, Equatable, Sendable {
    let id: String
    let symbol: String
    let cityTagsEN: String
    let cityTagsZH: String
    let titleEN: String
    let titleZH: String
    let redFlagsEN: [String]
    let redFlagsZH: [String]
    let tipsEN: [String]
    let tipsZH: [String]
    let refusalZH: String
    let refusalEN: String

    func cityTags(_ l: LioLanguage) -> String { l.text(cityTagsEN, cityTagsZH) }
    func title(_ l: LioLanguage) -> String { l.text(titleEN, titleZH) }
    func redFlags(_ l: LioLanguage) -> [String] { l == .chinese ? redFlagsZH : redFlagsEN }
    func tips(_ l: LioLanguage) -> [String] { l == .chinese ? tipsZH : tipsEN }

    var showCardContent: LioShowCardContent {
        LioShowCardContent(
            leadZH: "您好：",
            mainZH: refusalZH,
            detailsZH: [],
            english: [refusalEN],
            noteZH: "请勿拉扯或强行带离，谢谢。",
            noteEN: "Please do not insist or follow. Thank you.",
            presentation: .general
        )
    }
}

enum LioAntiScamData {
    static let scenarios: [LioAntiScamScenario] = [
        LioAntiScamScenario(
            id: "shanghai-tea-house",
            symbol: "cup.and.saucer.fill",
            cityTagsEN: "Shanghai · Bund / Nanjing Rd / Yu Garden",
            cityTagsZH: "上海 · 外滩 / 南京东路 / 豫园",
            titleEN: "Tea house / \"practice English\" invitation",
            titleZH: "茶托 / 「练英语」高价茶局预警",
            redFlagsEN: [
                "Friendly strangers invite you to a nearby tea ceremony, art show, or bar.",
                "Menus lack clear prices or list prices per cup/gram rather than total cost.",
            ],
            redFlagsZH: [
                "陌生人热情搭讪，邀请去附近茶馆品茶、看画展或去酒吧。",
                "菜单不明码标价，或按克/按小杯计费导致账单远超预期。",
            ],
            tipsEN: [
                "Decline politely and walk toward a busy main street or metro entrance.",
                "Choose venues yourself and check the total bill before ordering.",
            ],
            tipsZH: [
                "礼貌拒绝并走向主干道、地铁口或商铺密集区。",
                "自行挑选店铺，点单前务必确认总价。",
            ],
            refusalZH: "谢谢，我不去喝茶，也不需要导游。我自己有安排，请不要跟着我。",
            refusalEN: "No thank you, I am not going for tea or a tour. I have my own plans—please don't follow me."
        ),
        LioAntiScamScenario(
            id: "beijing-fake-guide",
            symbol: "building.columns.fill",
            cityTagsEN: "Beijing · Wangfujing / Forbidden City",
            cityTagsZH: "北京 · 王府井 / 故宫周边",
            titleEN: "Unlicensed guides & fake ticket offers",
            titleZH: "黑导游与虚假「代购门票」预警",
            redFlagsEN: [
                "People claiming the Palace Museum or major landmarks are \"closed today\" or offering \"skip-the-line\" tickets.",
                "Pressuring you to buy unofficial tours outside official entrances.",
            ],
            redFlagsZH: [
                "声称故宫等官方场馆「今日闭馆」或宣称可「免排队内部拿票」。",
                "在景区入口周边催促购买非官方高价一日游。",
            ],
            tipsEN: [
                "Palace Museum, National Museum, Tian'anmen, and Shaanxi History Museum are strictly official-channel only.",
                "Verify hours and passport reservations directly on official booking channels.",
            ],
            tipsZH: [
                "故宫、国博、天安门、陕历博均严守官方独家渠道，不授权任何第三方代抢。",
                "开放时间与护照预约状态请直接以官方预约页面为准。",
            ],
            refusalZH: "谢谢，我只通过官方渠道预约门票，不需要代购或非官方导游。",
            refusalEN: "Thank you, I only book through official channels and do not need ticket agents or private guides."
        ),
        LioAntiScamScenario(
            id: "hub-black-cab",
            symbol: "car.badge.gearshape",
            cityTagsEN: "Airports & Railway Stations",
            cityTagsZH: "机场与火车站出口",
            titleEN: "Unlicensed taxis (\"black cabs\")",
            titleZH: "机场车站黑车拉客预警",
            redFlagsEN: [
                "Drivers approaching inside arrival halls saying \"DiDi can't enter\" or \"metro is closed\".",
                "Refusing to use the meter or quoting a steep flat fare upfront.",
            ],
            redFlagsZH: [
                "在到达大厅主动拉客，声称「滴滴进不来」「地铁已停运」。",
                "拒绝打表计价，或提前报高额一口价。",
            ],
            tipsEN: [
                "Follow official signs to the taxi queue (出租车) or designated ride-hailing pickup zone (网约车).",
                "Always insist on the official meter or pre-booked DiDi fare.",
            ],
            tipsZH: [
                "只跟随机场/车站官方标识前往「出租车候客区」或「网约车上车点」。",
                "坚持按表计价，或直接通过滴滴等正规平台叫车。",
            ],
            refusalZH: "谢谢，我不坐无牌或议价车。我会去官方出租车排队点或用网约车。",
            refusalEN: "No thank you, I only use the official taxi stand or a ride-hailing app."
        ),
        LioAntiScamScenario(
            id: "unmarked-pricing",
            symbol: "tag.slash.fill",
            cityTagsEN: "Tourist Streets & Markets",
            cityTagsZH: "景区商圈与集市",
            titleEN: "Unmarked pricing & photo props",
            titleZH: "不明码标价与拉客拍照收费",
            redFlagsEN: [
                "Items, snacks, or souvenirs without printed price tags.",
                "Costumed performers or photographers handing props and asking for payment afterwards.",
            ],
            redFlagsZH: [
                "商品、小吃或纪念品未明码标价。",
                "穿着道具服的人员主动塞道具合影，随后索要费用。",
            ],
            tipsEN: [
                "Ask \"How much total?\" (一共多少钱？) and verify before accepting or eating anything.",
                "Keep your sales slip or payment record (小票/发票); call 12315 for consumer price disputes.",
            ],
            tipsZH: [
                "拿取或消费前先确认「一共多少钱」，看清总价后再决定。",
                "保留小票或付款记录；遇到消费纠纷可拨打 12315 投诉。",
            ],
            refusalZH: "请先告诉我一共多少钱。没确认价格之前我不会购买或拍照。",
            refusalEN: "Please tell me the total price first. I won't buy or take photos without a confirmed price."
        ),
    ]

    static let police110Card = LioShowCardContent(
        leadZH: "紧急求助 · 报警",
        mainZH: "请帮我拨打 110 报警。",
        detailsZH: [
            "我是外国旅客，不会说中文。",
            "我遇到疑似诈骗或消费纠纷，请帮我保留现场与小票，并联系民警到场协助。",
        ],
        english: [
            "Please help me call 110 (Police).",
            "I am a foreign visitor and do not speak Chinese. I have a suspected scam or billing dispute. Please keep receipts and help wait for the police.",
        ],
        noteZH: "消费投诉热线：12315 · 急救：120",
        noteEN: "Consumer hotline: 12315 · Ambulance: 120",
        presentation: .general
    )

    static let policeDialURL = URL(string: "tel://110")!

    /// Offline integrity verification used in unit tests.
    static func validateIntegrity() -> Bool {
        guard !scenarios.isEmpty, !police110Card.mainZH.isEmpty, !police110Card.english.isEmpty else {
            return false
        }
        return scenarios.allSatisfy { scenario in
            !scenario.id.isEmpty
                && !scenario.titleEN.isEmpty && !scenario.titleZH.isEmpty
                && !scenario.redFlagsEN.isEmpty && !scenario.redFlagsZH.isEmpty
                && !scenario.tipsEN.isEmpty && !scenario.tipsZH.isEmpty
                && !scenario.refusalZH.isEmpty && !scenario.refusalEN.isEmpty
        }
    }
}

#if os(iOS)
import SwiftUI

/// Offline Anti-Scam Warnings & 110 Police Communication Card view (L0 trust infra).
struct LioAntiScamGuideView: View {
    let language: LioLanguage

    @State private var activeCard: CardPresentation?
    @Environment(\.openURL) private var openURL

    private struct CardPresentation: Identifiable {
        let id: String
        let title: String
        let content: LioShowCardContent
    }

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.md) {
                emergencyCard
                ForEach(LioAntiScamData.scenarios) { scenario in
                    scenarioCard(scenario)
                }
                Text(language.text(
                    "All warnings and Chinese refusal cards work 100% offline. Keep receipts and call 110 if you feel unsafe.",
                    "所有防骗预警与中文拒绝对话卡均支持完全离线使用。遇到人身安全风险请立即拨打 110，消费纠纷请保留凭证并联系 12315。"
                ))
                .font(.footnote)
                .foregroundStyle(LioTheme.inkSecondary)
                .fixedSize(horizontal: false, vertical: true)
            }
            .padding(LioTheme.Spacing.md)
            .frame(maxWidth: .infinity, alignment: .leading)
        }
        .foregroundStyle(LioTheme.ink)
        .tint(LioTheme.vermilion)
        .lioPageCanvas()
        .lioNavigationBarBackground()
        .navigationTitle(language.text("Anti-scam & 110 cards", "防骗预警与拒绝卡"))
        .navigationBarTitleDisplayMode(.inline)
        .sheet(item: $activeCard) { card in
            LioShowCardSheet(
                language: language,
                content: card.content,
                title: card.title,
                identifierPrefix: "lio.antiscam.card"
            ) {
                EmptyView()
            }
        }
    }

    private var emergencyCard: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
            Label(language.text("110 Police communication card", "110 报警沟通卡"), systemImage: "shield.lefthalf.filled")
                .font(.headline)
                .foregroundStyle(LioTheme.ink)
                .accessibilityAddTraits(.isHeader)
            Text(language.text(
                "Show a large Chinese card to staff or bystanders to request police help, or dial 110 directly.",
                "向店员或路人展示大字中文求助卡请求协助报警，或直接拨打 110。"
            ))
            .font(.footnote)
            .foregroundStyle(LioTheme.inkSecondary)
            .fixedSize(horizontal: false, vertical: true)

            HStack(spacing: LioTheme.Spacing.xs) {
                Button {
                    activeCard = CardPresentation(
                        id: "police-110",
                        title: language.text("110 Police Card", "110 报警卡"),
                        content: LioAntiScamData.police110Card
                    )
                } label: {
                    Label(language.text("Show 110 card", "出示 110 卡"), systemImage: "person.text.rectangle")
                        .frame(maxWidth: .infinity)
                }
                .buttonStyle(LioPrimaryButtonStyle())
                .accessibilityIdentifier("lio.antiscam.show-110")

                Button {
                    openURL(LioAntiScamData.policeDialURL)
                } label: {
                    Label("110", systemImage: "phone.fill")
                }
                .buttonStyle(LioSecondaryButtonStyle(fullWidth: false))
                .accessibilityIdentifier("lio.antiscam.dial-110")
            }
        }
        .padding(LioTheme.Spacing.md)
        .frame(maxWidth: .infinity, alignment: .leading)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
    }

    private func scenarioCard(_ scenario: LioAntiScamScenario) -> some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            HStack(alignment: .top, spacing: LioTheme.Spacing.xs) {
                Image(systemName: scenario.symbol)
                    .font(.body.weight(.semibold))
                    .foregroundStyle(LioTheme.vermilion)
                    .frame(width: 24)
                    .padding(.top, 2)
                    .accessibilityHidden(true)
                VStack(alignment: .leading, spacing: 2) {
                    Text(scenario.title(language))
                        .font(.headline)
                        .fixedSize(horizontal: false, vertical: true)
                    Text(scenario.cityTags(language))
                        .font(.caption)
                        .foregroundStyle(LioTheme.inkSecondary)
                }
            }

            VStack(alignment: .leading, spacing: 3) {
                Text(language.text("Watch out for", "常见信号"))
                    .font(.caption.weight(.semibold))
                    .foregroundStyle(LioTheme.ink)
                ForEach(scenario.redFlags(language), id: \.self) { line in
                    Text("• \(line)")
                        .font(.footnote)
                        .foregroundStyle(LioTheme.inkSecondary)
                        .fixedSize(horizontal: false, vertical: true)
                }
            }

            VStack(alignment: .leading, spacing: 3) {
                Text(language.text("What to do", "应对建议"))
                    .font(.caption.weight(.semibold))
                    .foregroundStyle(LioTheme.ink)
                ForEach(scenario.tips(language), id: \.self) { line in
                    Text("• \(line)")
                        .font(.footnote)
                        .foregroundStyle(LioTheme.inkSecondary)
                        .fixedSize(horizontal: false, vertical: true)
                }
            }

            Button {
                activeCard = CardPresentation(
                    id: scenario.id,
                    title: scenario.title(language),
                    content: scenario.showCardContent
                )
            } label: {
                Label(language.text("Show refusal card", "出示中文拒绝卡"), systemImage: "text.bubble")
                    .frame(maxWidth: .infinity)
            }
            .buttonStyle(LioSecondaryButtonStyle())
            .accessibilityIdentifier("lio.antiscam.refusal.\(scenario.id)")
        }
        .padding(LioTheme.Spacing.md)
        .frame(maxWidth: .infinity, alignment: .leading)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
    }
}
#endif
