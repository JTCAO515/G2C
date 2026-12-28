import Foundation

/// Step identifiers for the zero-dependency Payment Readiness self-check tool (L0 trust infra).
enum LioPaymentReadinessStep: String, CaseIterable, Identifiable, Sendable {
    case alipayLinked
    case wechatLinked
    case feeThresholdKnown
    case atmBackupReady
    case fxBackupReady

    var id: String { rawValue }

    var symbol: String {
        switch self {
        case .alipayLinked: "wallet.pass.fill"
        case .wechatLinked: "message.fill"
        case .feeThresholdKnown: "percent"
        case .atmBackupReady: "banknote"
        case .fxBackupReady: "arrow.left.arrow.right"
        }
    }

    func title(_ language: LioLanguage) -> String {
        switch self {
        case .alipayLinked:
            language.text("Alipay linked & passport verified", "支付宝已绑定外卡并完成实名")
        case .wechatLinked:
            language.text("WeChat Pay linked & passport verified", "微信支付已绑定外卡并完成实名")
        case .feeThresholdKnown:
            language.text("Know the ¥200 fee-free threshold", "了解单笔 ¥200 免 3% 手续费规则")
        case .atmBackupReady:
            language.text("Backup cash / ATM plan ready", "已备好现金与中行/工行取现方案")
        case .fxBackupReady:
            language.text("Multi-currency FX backup ready", "已了解汇率换算与跨境转账备选")
        }
    }

    func detail(_ language: LioLanguage) -> String {
        switch self {
        case .alipayLinked:
            language.text(
                "In Alipay: Me → Bank Cards → Add your Visa/Mastercard and complete passport verification if prompted.",
                "路径：支付宝 → 我的 → 银行卡 → 绑定 Visa/Mastercard 等境外卡，并按提示完成护照实名核验。"
            )
        case .wechatLinked:
            language.text(
                "In WeChat: Me → Services → Wallet → Bank Cards → Add your international card. Note: transfers & red packets aren't supported on foreign cards.",
                "路径：微信 → 我 → 服务 → 钱包 → 银行卡 → 添加境外卡。注意：外卡暂不支持转账和发红包。"
            )
        case .feeThresholdKnown:
            language.text(
                "Single international card payments up to ¥200 carry no service fee; above ¥200 a 3% fee applies. Check the final fee on the payment screen.",
                "支付宝/微信外卡单笔不超过 ¥200 免收 3% 服务费，超过 ¥200 加收 3%。最终费用以付款页为准。"
            )
        case .atmBackupReady:
            language.text(
                "Bank of China (中国银行) and ICBC (中国工商银行) ATMs widely accept foreign Visa/Mastercard debit cards displaying the matching network logo.",
                "中国银行、中国工商银行等多数网点 ATM 带有 Visa/Mastercard 标识，可用于外卡提取人民币备用。"
            )
        case .fxBackupReady:
            language.text(
                "Check live reference rates before converting. You can also inspect Wise below (opened in-app).",
                "换汇前可先核对参考汇率，也可在下方应用内打开 Wise 查看费率。"
            )
        }
    }
}

/// Pure progress state for the Payment Readiness self-check checklist (stored locally only).
struct LioPaymentReadinessState: Equatable, Sendable {
    static let storageKey = "lio.paymentReadiness.completed"
    static let directoryName = LioAccountFolders.paymentReadinessDirectoryName
    static let filename = LioAccountFolders.paymentReadinessFileName

    static func storageDirectory(inMessageDirectory directory: URL) -> URL {
        LioAccountFolders.paymentReadiness(inMessageDirectory: directory)
    }

    private(set) var completed: Set<LioPaymentReadinessStep>

    init(completed: Set<LioPaymentReadinessStep> = []) {
        self.completed = completed
    }

    var completedCount: Int { completed.count }
    var totalCount: Int { LioPaymentReadinessStep.allCases.count }

    var fraction: Double {
        guard totalCount > 0 else { return 0 }
        return Double(completedCount) / Double(totalCount)
    }

    var isReady: Bool {
        completedCount == totalCount
    }

    var hasCoreWalletReady: Bool {
        completed.contains(.alipayLinked) || completed.contains(.wechatLinked)
    }

    mutating func toggle(_ step: LioPaymentReadinessStep) {
        if completed.contains(step) {
            completed.remove(step)
        } else {
            completed.insert(step)
        }
    }

    func isCompleted(_ step: LioPaymentReadinessStep) -> Bool {
        completed.contains(step)
    }

    static func load(defaults: UserDefaults = .standard) -> LioPaymentReadinessState {
        let saved = defaults.stringArray(forKey: storageKey) ?? []
        let parsed = Set(saved.compactMap(LioPaymentReadinessStep.init(rawValue:)))
        return LioPaymentReadinessState(completed: parsed)
    }

    func save(defaults: UserDefaults = .standard) {
        let values = completed.map(\.rawValue).sorted()
        defaults.set(values, forKey: Self.storageKey)
    }

    /// Account-scoped persistence with `.completeFileProtection` and `isExcludedFromBackup = true` (zero iCloud backup / zero cross-account leak).
    static func load(from directory: URL) -> LioPaymentReadinessState {
        let url = directory.appendingPathComponent(filename, isDirectory: false)
        guard let data = try? Data(contentsOf: url),
              let saved = try? JSONDecoder().decode([String].self, from: data) else {
            return LioPaymentReadinessState()
        }
        return LioPaymentReadinessState(completed: Set(saved.compactMap(LioPaymentReadinessStep.init(rawValue:))))
    }

    func save(in directory: URL) throws {
        try FileManager.default.createDirectory(
            at: directory,
            withIntermediateDirectories: true,
            attributes: [.posixPermissions: 0o700]
        )
        var folder = directory
        var dirValues = URLResourceValues()
        dirValues.isExcludedFromBackup = true
        try folder.setResourceValues(dirValues)

        let values = completed.map(\.rawValue).sorted()
        let data = try JSONEncoder().encode(values)
        var url = directory.appendingPathComponent(Self.filename, isDirectory: false)
        #if os(iOS)
        try data.write(to: url, options: [.atomic, .completeFileProtection])
        #else
        try data.write(to: url, options: [.atomic])
        #endif
        try? FileManager.default.setAttributes([.posixPermissions: 0o600], ofItemAtPath: url.path)
        var fileValues = URLResourceValues()
        fileValues.isExcludedFromBackup = true
        try url.setResourceValues(fileValues)
    }

    static func clear(in directory: URL) {
        try? FileManager.default.removeItem(at: directory.appendingPathComponent(filename, isDirectory: false))
    }
}

#if os(iOS)
import SwiftUI

/// Interactive payment readiness checklist for Toolkit & Payment Guide (L0 trust infra).
struct LioPaymentReadinessView: View {
    let language: LioLanguage
    var affiliateConfig: LioAffiliateConfig = .fromBundle()
    var defaults: UserDefaults = .standard

    @Environment(\.lioMessageDirectory) private var messageDirectory
    @Environment(\.lioRoadbookDirectory) private var roadbookDirectory
    @State private var state = LioPaymentReadinessState()
    @State private var safariTarget: LioSafariDestination?

    private var paymentDirectory: URL? {
        let root = messageDirectory ?? LioReturnHotelTools.messageDirectory(roadbookDirectory: roadbookDirectory)
        return root.map(LioPaymentReadinessState.storageDirectory(inMessageDirectory:))
    }

    private var wiseLink: LioAffiliateLinkResult {
        LioAffiliateLinkBuilder.buildWiseURL(config: affiliateConfig)
    }

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.md) {
                progressCard
                checklistCard
                atmAndFeeTipsCard
                LioPaymentFeeSplitRescueCard(language: language)
                wiseCard
            }
            .padding(LioTheme.Spacing.md)
            .frame(maxWidth: .infinity, alignment: .leading)
        }
        .foregroundStyle(LioTheme.ink)
        .tint(LioTheme.vermilion)
        .lioPageCanvas()
        .lioNavigationBarBackground()
        .navigationTitle(language.text("Payment readiness", "支付开通体检"))
        .navigationBarTitleDisplayMode(.inline)
        .onAppear { reloadState() }
        .onChange(of: paymentDirectory) { _, _ in reloadState() }
        .lioInAppSafari(item: $safariTarget, language: language)
    }

    private func reloadState() {
        if let paymentDirectory {
            state = LioPaymentReadinessState.load(from: paymentDirectory)
        } else {
            state = LioPaymentReadinessState.load(defaults: defaults)
        }
    }

    private func persistState() {
        if let paymentDirectory {
            try? state.save(in: paymentDirectory)
        } else {
            state.save(defaults: defaults)
        }
    }

    private var progressCard: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            HStack(alignment: .firstTextBaseline) {
                Text(
                    state.isReady
                        ? language.text("All payment checks complete", "支付体检已全部就绪")
                        : language.text("Payment setup score", "支付准备进度")
                )
                .font(.headline)
                .accessibilityAddTraits(.isHeader)
                Spacer(minLength: 8)
                Text("\(state.completedCount)/\(state.totalCount)")
                    .font(.headline.monospacedDigit())
                    .foregroundStyle(state.isReady ? LioTheme.jade : LioTheme.ink)
                    .accessibilityIdentifier("lio.payment-readiness.score")
            }
            ProgressView(value: state.fraction)
                .tint(state.isReady ? LioTheme.jade : LioTheme.vermilion)
            Text(
                state.hasCoreWalletReady
                    ? language.text(
                        "At least one mobile wallet is linked. Keep a backup physical card and small cash just in case.",
                        "至少已绑定一个移动支付钱包，建议同时备一张实体外卡与少量人民币现金。"
                    )
                    : language.text(
                        "Link Alipay or WeChat Pay before your first ride, metro gate, or meal in China.",
                        "建议落地前先绑定支付宝或微信支付，方便乘车、扫码点餐与日常消费。"
                    )
            )
            .font(.footnote)
            .foregroundStyle(LioTheme.inkSecondary)
            .fixedSize(horizontal: false, vertical: true)
        }
        .padding(LioTheme.Spacing.md)
        .frame(maxWidth: .infinity, alignment: .leading)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
    }

    private var checklistCard: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
            ForEach(Array(LioPaymentReadinessStep.allCases.enumerated()), id: \.element.id) { index, step in
                if index > 0 { Rectangle().fill(LioTheme.hairline).frame(height: LioTheme.outlineWidth) }
                let checked = state.isCompleted(step)
                Button {
                    state.toggle(step)
                    persistState()
                } label: {
                    HStack(alignment: .top, spacing: LioTheme.Spacing.sm) {
                        Image(systemName: checked ? "checkmark.circle.fill" : "circle")
                            .font(.title3)
                            .foregroundStyle(checked ? LioTheme.jade : LioTheme.inkSecondary)
                            .padding(.top, 2)
                            .accessibilityHidden(true)
                        VStack(alignment: .leading, spacing: 3) {
                            Label(step.title(language), systemImage: step.symbol)
                                .font(.subheadline.weight(.semibold))
                                .foregroundStyle(LioTheme.ink)
                                .fixedSize(horizontal: false, vertical: true)
                            Text(step.detail(language))
                                .font(.caption)
                                .foregroundStyle(LioTheme.inkSecondary)
                                .fixedSize(horizontal: false, vertical: true)
                        }
                        Spacer(minLength: 0)
                    }
                    .frame(maxWidth: .infinity, minHeight: 44, alignment: .leading)
                    .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                .accessibilityAddTraits(checked ? [.isSelected] : [])
                .accessibilityIdentifier("lio.payment-readiness.step.\(step.rawValue)")
            }
        }
        .padding(LioTheme.Spacing.md)
        .frame(maxWidth: .infinity, alignment: .leading)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
    }

    private var atmAndFeeTipsCard: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            Label(language.text("¥200 fee rule & ATM cash", "¥200 手续费阈值与 ATM 取现"), systemImage: "info.circle")
                .font(.headline)
                .accessibilityAddTraits(.isHeader)
            Text(language.text(
                "• ≤ ¥200 per foreign-card scan: 0% service fee.\n• > ¥200 per foreign-card scan: 3% service fee added by Alipay / WeChat Pay.\n• ATM withdrawal: look for Bank of China (中国银行) or ICBC (中国工商银行) ATMs with Visa/Mastercard logos.",
                "• 外卡扫码单笔 ≤ ¥200：免收 3% 服务费。\n• 外卡扫码单笔 > ¥200：支付宝 / 微信支付加收 3% 服务费。\n• 外卡取现：认准带有 Visa/Mastercard 标识的中国银行或中国工商银行 ATM。"
            ))
            .font(.footnote)
            .foregroundStyle(LioTheme.inkSecondary)
            .fixedSize(horizontal: false, vertical: true)
        }
        .padding(LioTheme.Spacing.md)
        .frame(maxWidth: .infinity, alignment: .leading)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
    }

    private var wiseCard: some View {
        let link = wiseLink
        return VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            HStack(spacing: LioTheme.Spacing.xs) {
                Text(language.text("Currency conversion (Wise)", "换汇入口（Wise）"))
                    .font(.headline)
                Spacer(minLength: 4)
                LioChannelDisclosureBadge(
                    isOfficial: link.isOfficial,
                    language: language,
                    affiliateActive: link.affiliateActive
                )
            }
            Text(link.disclosure(language))
                .font(.caption)
                .foregroundStyle(LioTheme.inkSecondary)
                .fixedSize(horizontal: false, vertical: true)
            Button {
                safariTarget = LioSafariDestination.make(from: link, language: language)
            } label: {
                Label(language.text("Open Wise in-app", "应用内打开 Wise"), systemImage: "safari")
                    .frame(maxWidth: .infinity)
            }
            .buttonStyle(LioSecondaryButtonStyle())
            .accessibilityIdentifier("lio.payment-readiness.wise")
        }
        .padding(LioTheme.Spacing.md)
        .frame(maxWidth: .infinity, alignment: .leading)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
    }
}
#endif
