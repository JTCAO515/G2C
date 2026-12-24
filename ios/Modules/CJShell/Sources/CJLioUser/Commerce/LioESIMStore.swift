import Foundation
#if os(iOS)
import CoreImage
import CoreImage.CIFilterBuiltins
import UIKit
#endif

/// Feature gate for the native eSIM store (ADR-0018 Wave C2b).
/// Defaults to `false` (fail-closed): displays info guide & compatibility self-check mode only.
enum LioESIMFeature {
    static let defaultsKey = "G2CCommerceESIMEnabled"
    static let infoKey = "G2CCommerceESIMEnabled"

    static func isEnabled(
        defaults: UserDefaults = .standard,
        info: [String: Any]? = Bundle.main.infoDictionary
    ) -> Bool {
        #if DEBUG
        if let override = defaults.object(forKey: defaultsKey) as? Bool {
            return override
        }
        #endif
        return info?[infoKey] as? String == "YES"
    }
}

enum LioESIMCoverage: String, CaseIterable, Identifiable, Sendable {
    case mainland
    case hongKong
    case macao
    case regional

    var id: String { rawValue }

    func title(_ language: LioLanguage) -> String {
        switch self {
        case .mainland: language.text("Mainland China", "中国大陆")
        case .hongKong: language.text("Hong Kong", "香港")
        case .macao: language.text("Macao", "澳门")
        case .regional: language.text("Mainland China, Hong Kong & Macao", "中国大陆、香港及澳门")
        }
    }
}

/// A real supplier quote passed into `LioESIMStoreView`. Never constructed from fabricated placeholder prices.
struct LioESIMPlan: Identifiable, Equatable, Sendable {
    let id: String
    let supplierName: String
    let coverage: LioESIMCoverage
    let days: Int
    let gigabytes: Int
    let priceMinorUSD: Int
    let egressRegion: String?
    let quotedAt: Date
    let validUntil: Date
    let hotspotSupported: Bool
    let realNameRequired: Bool

    func isExpired(at now: Date) -> Bool {
        now >= validUntil
    }

    var formattedPriceUSD: String {
        let dollars = priceMinorUSD / 100
        let cents = abs(priceMinorUSD % 100)
        return String(format: "USD %d.%02d", dollars, cents)
    }
}

/// Deterministic plan selection helper for real supplier quotes.
enum LioESIMStoreLogic {
    static func availablePlans(
        for coverage: LioESIMCoverage,
        from plans: [LioESIMPlan],
        now: Date = .now
    ) -> [LioESIMPlan] {
        plans
            .filter { $0.coverage == coverage && !$0.isExpired(at: now) && $0.priceMinorUSD > 0 && $0.days > 0 }
            .sorted { lhs, rhs in
                if lhs.days != rhs.days { return lhs.days < rhs.days }
                if lhs.priceMinorUSD != rhs.priceMinorUSD { return lhs.priceMinorUSD < rhs.priceMinorUSD }
                return lhs.gigabytes < rhs.gigabytes
            }
    }

    static func recommendedPlanID(
        for tripDays: Int,
        coverage: LioESIMCoverage,
        plans: [LioESIMPlan],
        now: Date = .now
    ) -> String? {
        let candidates = availablePlans(for: coverage, from: plans, now: now)
        guard !candidates.isEmpty else { return nil }
        let targetDays = max(tripDays, 1)
        if let fit = candidates.first(where: { $0.days >= targetDays }) {
            return fit.id
        }
        return candidates.last?.id
    }
}

/// Mandatory 3-item pre-purchase compatibility checklist (all must be confirmed before checkout is enabled).
struct LioESIMPreflightChecklist: Equatable, Sendable {
    var hardwareSupportsESIM: Bool = false
    var notMainlandDualPhysicalSIMOnly: Bool = false
    var carrierUnlocked: Bool = false

    var canProceedToCheckout: Bool {
        hardwareSupportsESIM && notMainlandDualPhysicalSIMOnly && carrierUnlocked
    }

    var completedCount: Int {
        [hardwareSupportsESIM, notMainlandDualPhysicalSIMOnly, carrierUnlocked].filter { $0 }.count
    }

    static let totalCount = 3

    func missingTitles(_ language: LioLanguage) -> [String] {
        var missing: [String] = []
        if !hardwareSupportsESIM {
            missing.append(LioESIMCopy.checkHardwareTitle(language))
        }
        if !notMainlandDualPhysicalSIMOnly {
            missing.append(LioESIMCopy.checkMainlandTitle(language))
        }
        if !carrierUnlocked {
            missing.append(LioESIMCopy.checkUnlockedTitle(language))
        }
        return missing
    }
}

/// Pure LPA parser, iOS 17.4+ Apple Universal Install URL generator, and offline QR code renderer.
enum LioESIMInstallHelper {
    struct LPAPayload: Equatable, Sendable {
        let rawLPA: String
        let smdpAddress: String
        let activationCode: String
        let confirmationCode: String?
    }

    static func parseLPA(_ raw: String) -> LPAPayload? {
        let trimmed = raw.trimmingCharacters(in: .whitespacesAndNewlines)
        guard trimmed.hasPrefix("LPA:1$") else { return nil }
        guard trimmed.unicodeScalars.allSatisfy({
            $0.isASCII && $0.value > 0x20 && $0.value < 0x7F
        }) else {
            return nil
        }

        let remainder = trimmed.dropFirst("LPA:1$".count)
        let parts = remainder.split(separator: "$", omittingEmptySubsequences: false).map(String.init)
        guard (2...4).contains(parts.count) else { return nil }

        let smdp = parts[0]
        let activation = parts[1]
        guard isValidSMDPAddress(smdp), isValidLPAToken(activation, required: true) else { return nil }

        if parts.count >= 3 && !isValidLPAToken(parts[2], required: false) {
            return nil
        }
        if parts.count >= 4 && !isValidLPAToken(parts[3], required: false) {
            return nil
        }

        let confirmation: String? = (parts.count >= 4 && !parts[3].isEmpty) ? parts[3] : nil
        return LPAPayload(
            rawLPA: trimmed,
            smdpAddress: smdp,
            activationCode: activation,
            confirmationCode: confirmation
        )
    }

    /// Generates `https://esimsetup.apple.com/esim_qrcode_provisioning?carddata=LPA:1$...` for iOS 17.4+.
    /// Strictly returns `nil` when `lpa` does not satisfy `LPA:1$<SM-DP+>$<ActivationCode>` rules.
    static func appleUniversalInstallURL(lpa: String) -> URL? {
        guard let parsed = parseLPA(lpa) else { return nil }
        var components = URLComponents()
        components.scheme = "https"
        components.host = "esimsetup.apple.com"
        components.path = "/esim_qrcode_provisioning"
        components.queryItems = [URLQueryItem(name: "carddata", value: parsed.rawLPA)]
        return components.url
    }

    private static func isValidSMDPAddress(_ host: String) -> Bool {
        guard !host.isEmpty, host.count <= 253, host.contains("."),
              !host.hasPrefix("."), !host.hasSuffix("."), !host.contains("..") else {
            return false
        }
        let labels = host.split(separator: ".", omittingEmptySubsequences: false)
        guard labels.count >= 2 else { return false }
        for label in labels {
            guard !label.isEmpty, label.count <= 63,
                  !label.hasPrefix("-"), !label.hasSuffix("-") else {
                return false
            }
            guard label.unicodeScalars.allSatisfy({
                $0.isASCII && (CharacterSet.alphanumerics.contains($0) || $0 == "-")
            }) else {
                return false
            }
        }
        // Reject numeric-only fake domains (e.g. "123.456"); DNS TLDs contain ASCII letters.
        guard let tld = labels.last, tld.unicodeScalars.contains(where: {
            ($0.value >= 0x41 && $0.value <= 0x5A) || ($0.value >= 0x61 && $0.value <= 0x7A)
        }) else {
            return false
        }
        return true
    }

    private static func isValidLPAToken(_ token: String, required: Bool) -> Bool {
        if token.isEmpty { return !required }
        guard token.count <= 128 else { return false }
        return token.unicodeScalars.allSatisfy { scalar in
            scalar.isASCII && scalar.value > 0x20 && scalar.value < 0x7F
                && scalar != "?" && scalar != "#" && scalar != "&" && scalar != "$"
        }
    }

    #if os(iOS)
    /// Renders an offline QR code image for a validated LPA payload via CoreImage.
    static func qrCodeImage(for lpa: String, scale: CGFloat = 8) -> UIImage? {
        guard let parsed = parseLPA(lpa),
              let data = parsed.rawLPA.data(using: .utf8) else {
            return nil
        }
        let filter = CIFilter.qrCodeGenerator()
        filter.message = data
        filter.correctionLevel = "M"
        guard let output = filter.outputImage else { return nil }
        let scaled = output.transformed(by: CGAffineTransform(scaleX: scale, y: scale))
        let context = CIContext()
        guard let cgImage = context.createCGImage(scaled, from: scaled.extent) else { return nil }
        return UIImage(cgImage: cgImage)
    }
    #endif
}

/// Compliant copy for the native eSIM store (strictly avoids any prohibited connectivity terminology).
enum LioESIMCopy {
    static let forbiddenComplianceTerms: [String] = [
        "翻墙", "vpn", "bypass gfw", "gfw", "科学上网", "梯子", "firewall bypass", "unblock",
    ]

    static func pageTitle(_ l: LioLanguage) -> String {
        l.text("eSIM", "上网卡")
    }

    static func infoModeBadge(_ l: LioLanguage) -> String {
        l.text("Info guide · Checkout not enabled", "信息指引 · 站内购买未开启")
    }

    static func infoModeBody(_ l: LioLanguage) -> String {
        l.text(
            "In-app eSIM checkout is turned off in this version. You can still complete the compatibility check, read setup steps, or generate an install link for an eSIM you already own.",
            "当前版本未开启站内 eSIM 购买。你仍可先完成机型兼容性自检、查看安装指引，或为你已购的 eSIM 生成一键安装链接。"
        )
    }

    static func noLiveQuotesBody(_ l: LioLanguage) -> String {
        l.text(
            "No live supplier quotes are available right now. Prices are never estimated or simulated.",
            "当前暂无实时供应商报价，我们不会展示虚构或模拟价格。"
        )
    }

    static func preflightHeading(_ l: LioLanguage) -> String {
        l.text("Before you buy (3 required checks)", "购前必查（3 项全部确认）")
    }

    static func checkHardwareTitle(_ l: LioLanguage) -> String {
        l.text("My iPhone hardware supports eSIM", "我的 iPhone 硬件支持 eSIM")
    }

    static func checkHardwareDetail(_ l: LioLanguage) -> String {
        l.text(
            "iPhone XS, XR or newer models generally include eSIM hardware. Verify under Settings → Cellular.",
            "通常为 iPhone XS / XR 及更新机型。可在「设置 → 蜂窝网络」确认是否有添加 eSIM 选项。"
        )
    }

    static func checkMainlandTitle(_ l: LioLanguage) -> String {
        l.text("Not a mainland China dual physical-SIM-only model", "非中国大陆双实体 SIM 无 eSIM 机型")
    }

    static func checkMainlandDetail(_ l: LioLanguage) -> String {
        l.text(
            "Most iPhones sold in mainland China have dual physical SIM trays and do not support eSIM profiles.",
            "中国大陆发售的大多数 iPhone 机型为双实体卡槽，不支持添加 eSIM。"
        )
    }

    static func checkUnlockedTitle(_ l: LioLanguage) -> String {
        l.text("My iPhone is carrier-unlocked", "手机未锁定运营商（Carrier Unlocked）")
    }

    static func checkUnlockedDetail(_ l: LioLanguage) -> String {
        l.text(
            "Check Settings → General → About → Carrier Lock. It should read \"No SIM restrictions\".",
            "在「设置 → 通用 → 关于本机 → 运营商锁」确认显示「无 SIM 卡限制」。"
        )
    }

    static func installHeading(_ l: LioLanguage) -> String {
        l.text("Install an eSIM", "安装 eSIM")
    }

    static func oneTapInstallLabel(_ l: LioLanguage) -> String {
        l.text("One-tap install (iOS 17.4+)", "一键安装（iOS 17.4+）")
    }

    static func manualFallbackHeading(_ l: LioLanguage) -> String {
        l.text("Manual SM-DP+ & Activation Code", "手工 SM-DP+ 与激活码兜底")
    }

    static func egressNote(region: String, _ l: LioLanguage) -> String {
        l.text("Data routing region: \(region)", "数据漫游出口地区：\(region)")
    }

    static func dataPolicyNote(_ l: LioLanguage) -> String {
        l.text(
            "Check hotspot support, activation timing, and carrier coverage terms on the plan before ordering.",
            "下单前请核对套餐的热点支持、激活时间与覆盖条款。"
        )
    }

    static func guideSteps(_ l: LioLanguage) -> [(symbol: String, title: String, detail: String)] {
        [
            (
                "iphone",
                l.text("Check compatibility", "核对设备兼容性"),
                l.text(
                    "Confirm your iPhone model and sales region support eSIM and show \"No SIM restrictions\".",
                    "确认你的 iPhone 机型与销售地区支持 eSIM，且运营商锁显示「无 SIM 卡限制」。"
                )
            ),
            (
                "wifi",
                l.text("Install over Wi-Fi before departure", "出发前连接 Wi-Fi 安装"),
                l.text(
                    "Use iOS 17.4+ one-tap install or scan the QR code under Settings → Cellular → Add eSIM.",
                    "使用 iOS 17.4+ 一键安装，或在「设置 → 蜂窝网络 → 添加 eSIM」扫描二维码。"
                )
            ),
            (
                "antenna.radiowaves.left.and.right",
                l.text("Select your travel data line", "切换旅行数据线路"),
                l.text(
                    "Set the eSIM as your Cellular Data line on arrival and enable data roaming as instructed by your carrier.",
                    "抵达后将 eSIM 设为蜂窝数据卡，并按运营商说明开启数据漫游。"
                )
            ),
            (
                "key.horizontal",
                l.text("Keep manual codes offline", "离线保存手工参数"),
                l.text(
                    "Save the SM-DP+ address and Activation Code before flying in case you cannot scan the QR code.",
                    "出发前保存 SM-DP+ 地址和激活码，便于无法扫码时手工录入。"
                )
            ),
        ]
    }

    /// Every user-facing string collected for automated compliance checks in unit tests.
    static var allComplianceAuditStrings: [String] {
        var strings: [String] = []
        for lang in [LioLanguage.english, .chinese] {
            strings.append(contentsOf: [
                pageTitle(lang),
                infoModeBadge(lang),
                infoModeBody(lang),
                noLiveQuotesBody(lang),
                preflightHeading(lang),
                checkHardwareTitle(lang),
                checkHardwareDetail(lang),
                checkMainlandTitle(lang),
                checkMainlandDetail(lang),
                checkUnlockedTitle(lang),
                checkUnlockedDetail(lang),
                installHeading(lang),
                oneTapInstallLabel(lang),
                manualFallbackHeading(lang),
                egressNote(region: "HK", lang),
                dataPolicyNote(lang),
            ])
            for step in guideSteps(lang) {
                strings.append(step.title)
                strings.append(step.detail)
            }
            for coverage in LioESIMCoverage.allCases {
                strings.append(coverage.title(lang))
            }
        }
        return strings
    }
}
