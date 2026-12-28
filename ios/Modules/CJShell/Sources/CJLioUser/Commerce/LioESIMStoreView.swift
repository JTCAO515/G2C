import CJTripClient
import Foundation

/// Pure resolver preventing normal unlocked non-CH/A iPhones from being falsely labeled as
/// Mainland China CH/A dual-SIM or carrier-locked simply because preflight toggles start unchecked.
/// Fallback guidance displays ONLY on true silent hardware detection OR explicit user declaration.
enum LioESIMStoreFallbackResolver {
    static func resolve(
        silentSnapshot: TripDeviceCapabilitySnapshot = TripDeviceCapabilitySnapshot(),
        declaredIncompatibility: TripDeviceESIMEligibility? = nil
    ) -> TripDeviceESIMEligibility {
        let silent = TripDeviceCapabilityDetector.evaluate(silentSnapshot)
        if !silent.supportsNativeESIM {
            return silent
        }
        if let declaredIncompatibility, !declaredIncompatibility.supportsNativeESIM {
            return declaredIncompatibility
        }
        return .esimReady
    }
}

#if os(iOS)
import SwiftUI
import UIKit

/// Production-ready native eSIM store (ADR-0018 Wave C2b).
/// - When `G2CCommerceESIMEnabled` is `false` (default) or no live quotes exist: shows honest info guide &
///   compatibility self-check mode (never fabricates prices or fake checkout buttons).
/// - When enabled with live quotes: recommends a plan by trip days, enforces the 3-item pre-purchase
///   checklist, and provides iOS 17.4+ one-tap install + offline QR + manual SM-DP+ fallback.
struct LioESIMStoreView: View {
    let language: LioLanguage
    var isEnabled: Bool = LioESIMFeature.isEnabled()
    var previewModeEnabled: Bool = LioCommercePreviewModeFeature.isEnabled()
    var plans: [LioESIMPlan] = []
    var initialTripDays: Int = 7
    var activeLPAPayload: String? = nil
    var onCheckout: ((LioESIMPlan) -> Void)? = nil

    @State private var coverage: LioESIMCoverage = .mainland
    @State private var tripDays: Int
    @State private var checklist = LioESIMPreflightChecklist()
    @State private var declaredIncompatibility: TripDeviceESIMEligibility? = nil
    @State private var manualLPAInput: String
    @State private var copiedField: String?
    @State private var cachedQRLPA: String = ""
    @State private var cachedQRImage: UIImage?
    @State private var previewOrderPlan: LioESIMPlan?
    @State private var now: Date = .now
    @Environment(\.openURL) private var openURL

    init(
        language: LioLanguage,
        isEnabled: Bool = LioESIMFeature.isEnabled(),
        previewModeEnabled: Bool = LioCommercePreviewModeFeature.isEnabled(),
        plans: [LioESIMPlan] = [],
        initialTripDays: Int = 7,
        activeLPAPayload: String? = nil,
        onCheckout: ((LioESIMPlan) -> Void)? = nil
    ) {
        self.language = language
        self.isEnabled = isEnabled
        self.previewModeEnabled = previewModeEnabled
        self.plans = plans
        self.initialTripDays = max(1, min(60, initialTripDays))
        self.activeLPAPayload = activeLPAPayload
        self.onCheckout = onCheckout
        _tripDays = State(initialValue: max(1, min(60, initialTripDays)))
        _manualLPAInput = State(initialValue: activeLPAPayload ?? "")
    }

    private var isUsingPreviewPlans: Bool {
        isEnabled && previewModeEnabled && plans.isEmpty
    }

    private var effectivePlans: [LioESIMPlan] {
        isUsingPreviewPlans ? LioCommercePreviewData.demoESIMPlans(now: now) : plans
    }

    private var matchingPlans: [LioESIMPlan] {
        LioESIMStoreLogic.availablePlans(for: coverage, from: effectivePlans, now: now)
    }

    private var recommendedID: String? {
        LioESIMStoreLogic.recommendedPlanID(for: tripDays, coverage: coverage, plans: effectivePlans, now: now)
    }

    private var hasLiveStore: Bool {
        isEnabled && !matchingPlans.isEmpty
    }

    private var parsedLPA: LioESIMInstallHelper.LPAPayload? {
        LioESIMInstallHelper.parseLPA(manualLPAInput)
    }

    private var resolvedDeviceEligibility: TripDeviceESIMEligibility {
        LioESIMStoreFallbackResolver.resolve(
            silentSnapshot: TripDeviceCapabilitySnapshot(),
            declaredIncompatibility: declaredIncompatibility
        )
    }

    private var bufferedReadinessPlan: TripReadinessESIMPlan {
        TripReadinessESIMPlan.derive(
            tripDays: tripDays,
            device: TripDeviceCapabilitySnapshot(
                carrierLocked: declaredIncompatibility == .carrierLocked,
                hardwareSupportsESIM: declaredIncompatibility != .hardwareUnsupported
            )
        )
    }

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.md) {
                if isUsingPreviewPlans {
                    LioCommercePreviewBanner(language: language)
                }
                if !isEnabled {
                    infoOnlyBanner
                } else if matchingPlans.isEmpty {
                    noQuotesBanner
                }

                preflightCard

                if !resolvedDeviceEligibility.supportsNativeESIM {
                    LioPhysicalSIMFallbackCard(
                        language: language,
                        eligibility: resolvedDeviceEligibility
                    )
                }

                if isEnabled {
                    coverageAndTripControls
                    if !matchingPlans.isEmpty {
                        planCards
                    }
                }

                installHelperCard
                guideCard
            }
            .padding(LioTheme.Spacing.md)
            .frame(maxWidth: .infinity, alignment: .leading)
        }
        .foregroundStyle(LioTheme.ink)
        .tint(LioTheme.vermilion)
        .lioPageCanvas()
        .lioNavigationBarBackground()
        .navigationTitle(LioESIMCopy.pageTitle(language))
        .navigationBarTitleDisplayMode(.inline)
        .onAppear {
            now = .now
            refreshCachedQR()
        }
        .onChange(of: manualLPAInput) { _, _ in
            refreshCachedQR()
        }
        .sheet(item: $previewOrderPlan) { plan in
            previewOrderSheet(plan)
        }
    }

    // MARK: - Banners (Fail-Closed)

    private var infoOnlyBanner: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            Label(LioESIMCopy.infoModeBadge(language), systemImage: "info.circle.fill")
                .font(.subheadline.weight(.semibold))
                .foregroundStyle(LioTheme.ink)
                .fixedSize(horizontal: false, vertical: true)
            Text(LioESIMCopy.infoModeBody(language))
                .font(.footnote)
                .foregroundStyle(LioTheme.inkSecondary)
                .fixedSize(horizontal: false, vertical: true)
        }
        .padding(LioTheme.Spacing.md)
        .frame(maxWidth: .infinity, alignment: .leading)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
        .accessibilityIdentifier("lio.esim.info-banner")
    }

    private var noQuotesBanner: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            Label(language.text("Live quotes unavailable", "暂无实时报价"), systemImage: "clock.badge.exclamationmark")
                .font(.subheadline.weight(.semibold))
                .foregroundStyle(LioTheme.ink)
            Text(LioESIMCopy.noLiveQuotesBody(language))
                .font(.footnote)
                .foregroundStyle(LioTheme.inkSecondary)
                .fixedSize(horizontal: false, vertical: true)
        }
        .padding(LioTheme.Spacing.md)
        .frame(maxWidth: .infinity, alignment: .leading)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
        .accessibilityIdentifier("lio.esim.no-quotes")
    }

    // MARK: - Mandatory 3-Item Preflight Checklist

    private var preflightCard: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
            HStack(alignment: .firstTextBaseline) {
                Text(LioESIMCopy.preflightHeading(language))
                    .font(.headline)
                    .fixedSize(horizontal: false, vertical: true)
                    .accessibilityAddTraits(.isHeader)
                Spacer(minLength: 8)
                Text("\(checklist.completedCount)/\(LioESIMPreflightChecklist.totalCount)")
                    .font(.subheadline.weight(.semibold).monospacedDigit())
                    .foregroundStyle(checklist.canProceedToCheckout ? LioTheme.jade : LioTheme.inkSecondary)
            }

            checkRow(
                isOn: $checklist.hardwareSupportsESIM,
                title: LioESIMCopy.checkHardwareTitle(language),
                detail: LioESIMCopy.checkHardwareDetail(language),
                id: "lio.esim.check.hardware"
            )
            Rectangle().fill(LioTheme.hairline).frame(height: LioTheme.outlineWidth)
            checkRow(
                isOn: $checklist.notMainlandDualPhysicalSIMOnly,
                title: LioESIMCopy.checkMainlandTitle(language),
                detail: LioESIMCopy.checkMainlandDetail(language),
                id: "lio.esim.check.mainland"
            )
            Rectangle().fill(LioTheme.hairline).frame(height: LioTheme.outlineWidth)
            checkRow(
                isOn: $checklist.carrierUnlocked,
                title: LioESIMCopy.checkUnlockedTitle(language),
                detail: LioESIMCopy.checkUnlockedDetail(language),
                id: "lio.esim.check.unlocked"
            )

            if checklist.canProceedToCheckout {
                Label(
                    language.text("Ready for eSIM installation.", "已通过基础兼容性自检。"),
                    systemImage: "checkmark.seal.fill"
                )
                .font(.footnote.weight(.semibold))
                .foregroundStyle(LioTheme.jade)
                .accessibilityIdentifier("lio.esim.check.passed")
            } else {
                Menu {
                    Button(LioReadinessCopy.fallbackHeading(.mainlandChinaDualPhysicalSIM, language)) {
                        declaredIncompatibility = .mainlandChinaDualPhysicalSIM
                    }
                    Button(LioReadinessCopy.fallbackHeading(.carrierLocked, language)) {
                        declaredIncompatibility = .carrierLocked
                    }
                    if declaredIncompatibility != nil {
                        Button(LioShowCardI18n.text(language, en: "My phone supports eSIM (hide fallback)", zh: "我的手机支持 eSIM（收起实体卡方案）", fr: "Mon téléphone supporte l'eSIM", ja: "eSIM対応端末です（閉じる）", ru: "Мой телефон поддерживает eSIM", es: "Mi móvil admite eSIM", ko: "내 기기는 eSIM을 지원합니다")) {
                            declaredIncompatibility = nil
                        }
                    }
                } label: {
                    Label(
                        LioShowCardI18n.text(
                            language,
                            en: "Using a Mainland China (CH/A) or carrier-locked iPhone? See physical SIM & +86 options",
                            zh: "使用国行双卡（CH/A）或锁网机？查看机场实体卡与 +86 方案",
                            fr: "iPhone Chine continentale (CH/A) ou verrouillé ? Voir les options SIM physique & +86",
                            ja: "中国本土モデル（CH/A）やSIMロック端末ですか？物理SIM・+86案内を見る",
                            ru: "У вас iPhone из материкового Китая (CH/A) или с SIM-локом? Варианты с физической SIM и +86",
                            es: "¿Usas iPhone de China continental (CH/A) o bloqueado? Ver opciones SIM física y +86",
                            ko: "중국 본토(CH/A) 또는 통신사 잠금 아이폰인가요? 물리 SIM·+86 대안 보기"
                        ),
                        systemImage: "simcard.2"
                    )
                    .font(.caption.weight(.semibold))
                    .foregroundStyle(LioTheme.vermilion)
                    .multilineTextAlignment(.leading)
                    .fixedSize(horizontal: false, vertical: true)
                    .frame(maxWidth: .infinity, minHeight: 40, alignment: .leading)
                }
                .accessibilityIdentifier("lio.esim.declare-incompatible")
            }
        }
        .padding(LioTheme.Spacing.md)
        .frame(maxWidth: .infinity, alignment: .leading)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
        .accessibilityIdentifier("lio.esim.preflight")
    }

    private func checkRow(isOn: Binding<Bool>, title: String, detail: String, id: String) -> some View {
        Toggle(isOn: isOn) {
            VStack(alignment: .leading, spacing: 2) {
                Text(title)
                    .font(.subheadline.weight(.semibold))
                    .foregroundStyle(LioTheme.ink)
                    .fixedSize(horizontal: false, vertical: true)
                Text(detail)
                    .font(.caption)
                    .foregroundStyle(LioTheme.inkSecondary)
                    .fixedSize(horizontal: false, vertical: true)
            }
        }
        .toggleStyle(.switch)
        .frame(minHeight: 44)
        .accessibilityIdentifier(id)
    }

    // MARK: - Live Catalog (Only when enabled AND real quotes supplied)

    private var coverageAndTripControls: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
            Menu {
                ForEach(LioESIMCoverage.allCases) { option in
                    Button(option.title(language)) { coverage = option }
                }
            } label: {
                HStack {
                    Text(coverage.title(language))
                        .font(.subheadline.weight(.semibold))
                        .foregroundStyle(LioTheme.ink)
                    Spacer()
                    Image(systemName: "chevron.down")
                        .font(.caption.weight(.semibold))
                        .foregroundStyle(LioTheme.inkSecondary)
                }
                .padding(.horizontal, LioTheme.Spacing.sm)
                .frame(maxWidth: .infinity, minHeight: 44)
                .background(LioTheme.surfaceSunken, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small))
            }
            .accessibilityIdentifier("lio.esim.coverage")

            Stepper(
                language.text("Travel days · \(tripDays)", "旅行天数 · \(tripDays) 天"),
                value: $tripDays,
                in: 1...60
            )
            .frame(minHeight: 44)
            .accessibilityIdentifier("lio.esim.trip-days")

            Text(LioReadinessCopy.esimTierSummary(
                tripDays: bufferedReadinessPlan.tripDays,
                bufferDays: bufferedReadinessPlan.bufferedCoverageDays,
                tierDays: bufferedReadinessPlan.recommendedTierDays,
                dataGB: bufferedReadinessPlan.suggestedDataGB,
                language
            ))
            .font(.caption)
            .foregroundStyle(LioTheme.inkSecondary)
            .fixedSize(horizontal: false, vertical: true)
            .accessibilityIdentifier("lio.esim.buffered-tier")
        }
        .padding(LioTheme.Spacing.md)
        .frame(maxWidth: .infinity, alignment: .leading)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
    }

    private var planCards: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
            ForEach(matchingPlans) { plan in
                let isRecommended = plan.id == recommendedID
                VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                    HStack(alignment: .firstTextBaseline) {
                        Text(language.text("\(plan.days) days · \(plan.gigabytes) GB", "\(plan.days) 天 · \(plan.gigabytes) GB"))
                            .font(.headline)
                        Spacer(minLength: 8)
                        Text(plan.formattedPriceUSD)
                            .font(.headline.monospacedDigit())
                    }
                    HStack(spacing: LioTheme.Spacing.xs) {
                        Text(language.text("Supplier: \(plan.supplierName)", "供应商：\(plan.supplierName)"))
                            .font(.caption)
                            .foregroundStyle(LioTheme.inkSecondary)
                        if isUsingPreviewPlans {
                            Text(verbatim: LioCommercePreviewCopy.demoPlanBadge(language))
                                .font(.caption2.weight(.semibold))
                                .foregroundStyle(LioTheme.gold)
                                .padding(.horizontal, 8)
                                .padding(.vertical, 2)
                                .background(LioTheme.surfaceSunken, in: Capsule())
                        }
                        if isRecommended {
                            Text(language.text("Matches your trip", "按行程天数推荐"))
                                .font(.caption2.weight(.semibold))
                                .foregroundStyle(LioTheme.jade)
                                .padding(.horizontal, 8)
                                .padding(.vertical, 2)
                                .background(LioTheme.surfaceSunken, in: Capsule())
                        }
                    }
                    if let region = plan.egressRegion, !region.isEmpty {
                        Text(LioESIMCopy.egressNote(region: region, language))
                            .font(.caption)
                            .foregroundStyle(LioTheme.inkSecondary)
                    }
                    Text(LioESIMCopy.dataPolicyNote(language))
                        .font(.caption)
                        .foregroundStyle(LioTheme.inkSecondary)
                        .fixedSize(horizontal: false, vertical: true)

                    Button {
                        let currentNow = Date.now
                        now = currentNow
                        guard checklist.canProceedToCheckout, !plan.isExpired(at: currentNow) else { return }
                        if isUsingPreviewPlans {
                            previewOrderPlan = plan
                        } else {
                            onCheckout?(plan)
                        }
                    } label: {
                        Text(
                            checklist.canProceedToCheckout
                                ? (isUsingPreviewPlans
                                    ? language.text("Preview checkout (no charge)", "模拟下单预览（不扣款）")
                                    : language.text("Continue to checkout", "继续下单"))
                                : language.text(
                                    "Confirm all 3 checks first (\(checklist.completedCount)/3)",
                                    "请先完成 3 项购前确认（\(checklist.completedCount)/3）"
                                )
                        )
                        .frame(maxWidth: .infinity)
                    }
                    .buttonStyle(LioPrimaryButtonStyle())
                    .disabled(!checklist.canProceedToCheckout || (!isUsingPreviewPlans && onCheckout == nil))
                    .accessibilityIdentifier("lio.esim.buy.\(plan.id)")
                }
                .padding(LioTheme.Spacing.md)
                .frame(maxWidth: .infinity, alignment: .leading)
                .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
            }
        }
    }

    // MARK: - iOS 17.4+ One-Tap Install + Offline QR + Manual SM-DP+

    private var installHelperCard: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
            Label(LioESIMCopy.installHeading(language), systemImage: "qrcode")
                .font(.headline)
                .accessibilityAddTraits(.isHeader)
            Text(language.text(
                "Paste an LPA activation string (LPA:1$SM-DP+$Code) to launch Apple's one-tap installer, display an offline QR code, or copy parameters manually.",
                "粘贴 LPA 激活串（LPA:1$SM-DP+$激活码），即可使用 iOS 17.4+ 一键安装、展示离线二维码或复制手工参数。"
            ))
            .font(.caption)
            .foregroundStyle(LioTheme.inkSecondary)
            .fixedSize(horizontal: false, vertical: true)

            TextField("LPA:1$smdp.example.com$CODE", text: $manualLPAInput)
                .textInputAutocapitalization(.never)
                .autocorrectionDisabled()
                .font(.footnote.monospaced())
                .padding(.horizontal, LioTheme.Spacing.sm)
                .frame(minHeight: 44)
                .background(LioTheme.surfaceSunken, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small))
                .accessibilityIdentifier("lio.esim.lpa-input")

            if let payload = parsedLPA,
               let installURL = LioESIMInstallHelper.appleUniversalInstallURL(lpa: payload.rawLPA) {
                Button {
                    openURL(installURL)
                } label: {
                    Label(LioESIMCopy.oneTapInstallLabel(language), systemImage: "esim")
                        .frame(maxWidth: .infinity)
                }
                .buttonStyle(LioPrimaryButtonStyle())
                .accessibilityIdentifier("lio.esim.one-tap-install")

                if let qr = cachedQRImage {
                    Image(uiImage: qr)
                        .interpolation(.none)
                        .resizable()
                        .scaledToFit()
                        .frame(maxWidth: 180, maxHeight: 180)
                        .padding(LioTheme.Spacing.sm)
                        .background(Color.white, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small))
                        .frame(maxWidth: .infinity, alignment: .center)
                        .accessibilityLabel(language.text("Offline eSIM QR code", "离线 eSIM 二维码"))
                        .accessibilityIdentifier("lio.esim.qr")
                }

                VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                    Text(LioESIMCopy.manualFallbackHeading(language))
                        .font(.subheadline.weight(.semibold))
                    copyRow(
                        label: "SM-DP+ Address",
                        value: payload.smdpAddress,
                        id: "smdp"
                    )
                    copyRow(
                        label: language.text("Activation Code", "激活码"),
                        value: payload.activationCode,
                        id: "activation"
                    )
                    if let confirmation = payload.confirmationCode {
                        copyRow(
                            label: language.text("Confirmation Code", "确认码"),
                            value: confirmation,
                            id: "confirmation"
                        )
                    }
                }
            } else if !manualLPAInput.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty {
                Label(
                    language.text(
                        "Invalid format. Expected LPA:1$<SM-DP+ host>$<ActivationCode>.",
                        "格式无效，应为 LPA:1$<SM-DP+ 域名>$<激活码>。"
                    ),
                    systemImage: "exclamationmark.triangle"
                )
                .font(.caption)
                .foregroundStyle(LioTheme.danger)
                .accessibilityIdentifier("lio.esim.lpa-invalid")
            }
        }
        .padding(LioTheme.Spacing.md)
        .frame(maxWidth: .infinity, alignment: .leading)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
    }

    private func refreshCachedQR() {
        guard let payload = parsedLPA else {
            cachedQRLPA = ""
            cachedQRImage = nil
            return
        }
        guard payload.rawLPA != cachedQRLPA else { return }
        cachedQRLPA = payload.rawLPA
        cachedQRImage = LioESIMInstallHelper.qrCodeImage(for: payload.rawLPA)
    }

    private func copyRow(label: String, value: String, id: String) -> some View {
        HStack(spacing: LioTheme.Spacing.xs) {
            VStack(alignment: .leading, spacing: 2) {
                Text(label)
                    .font(.caption2)
                    .foregroundStyle(LioTheme.inkSecondary)
                Text(value)
                    .font(.caption.monospaced())
                    .textSelection(.enabled)
                    .lineLimit(2)
            }
            Spacer(minLength: 8)
            Button {
                UIPasteboard.general.string = value
                copiedField = id
            } label: {
                Label(
                    copiedField == id ? language.text("Copied", "已复制") : language.text("Copy", "复制"),
                    systemImage: copiedField == id ? "checkmark" : "doc.on.doc"
                )
                .font(.caption.weight(.semibold))
            }
            .buttonStyle(LioSecondaryButtonStyle(fullWidth: false))
            .accessibilityIdentifier("lio.esim.copy.\(id)")
        }
        .padding(LioTheme.Spacing.xs)
        .background(LioTheme.surfaceSunken, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small))
    }

    // MARK: - Step-by-Step Guide

    private var guideCard: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
            Text(language.text("Setup checklist", "安装与切换步骤"))
                .font(.headline)
                .accessibilityAddTraits(.isHeader)
            ForEach(Array(LioESIMCopy.guideSteps(language).enumerated()), id: \.offset) { index, step in
                if index > 0 { Rectangle().fill(LioTheme.hairline).frame(height: LioTheme.outlineWidth) }
                HStack(alignment: .top, spacing: LioTheme.Spacing.sm) {
                    Image(systemName: step.symbol)
                        .font(.body.weight(.semibold))
                        .foregroundStyle(LioTheme.vermilion)
                        .frame(width: 24, alignment: .center)
                        .accessibilityHidden(true)
                    VStack(alignment: .leading, spacing: 2) {
                        Text(step.title).font(.subheadline.weight(.semibold))
                        Text(step.detail)
                            .font(.footnote)
                            .foregroundStyle(LioTheme.inkSecondary)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                }
            }
        }
        .padding(LioTheme.Spacing.md)
        .frame(maxWidth: .infinity, alignment: .leading)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
    }

    // MARK: - Preview Simulated Order Confirmation & Demo QR Sheet

    private func previewOrderSheet(_ plan: LioESIMPlan) -> some View {
        let demoLPA = LioCommercePreviewData.demoLPA
        let demoParsed = LioESIMInstallHelper.parseLPA(demoLPA)
        let demoQR = LioESIMInstallHelper.qrCodeImage(for: demoLPA)
        return NavigationStack {
            ScrollView {
                VStack(alignment: .leading, spacing: LioTheme.Spacing.md) {
                    LioCommercePreviewBanner(language: language)

                    VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                        Label(
                            language.text("Simulated order confirmed", "模拟下单确认（演示）"),
                            systemImage: "checkmark.seal.fill"
                        )
                        .font(.headline)
                        .foregroundStyle(LioTheme.jade)
                        Text(verbatim: "\(plan.coverage.title(language)) · \(plan.days)d · \(plan.gigabytes) GB · \(plan.formattedPriceUSD)")
                            .font(.subheadline.monospacedDigit())
                        Text(verbatim: LioCommercePreviewCopy.simulatedNotice(language))
                            .font(.footnote)
                            .foregroundStyle(LioTheme.inkSecondary)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                    .padding(LioTheme.Spacing.md)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))

                    VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
                        Text(language.text("Sample LPA QR & manual setup", "演示 LPA 二维码与手工参数"))
                            .font(.headline)
                        if let demoQR {
                            Image(uiImage: demoQR)
                                .interpolation(.none)
                                .resizable()
                                .scaledToFit()
                                .frame(maxWidth: 180, maxHeight: 180)
                                .padding(LioTheme.Spacing.sm)
                                .background(Color.white, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small))
                                .frame(maxWidth: .infinity, alignment: .center)
                                .accessibilityLabel(language.text("Sample preview eSIM QR code", "演示预览 eSIM 二维码"))
                                .accessibilityIdentifier("lio.esim.preview-sheet.qr")
                        }
                        if let demoParsed {
                            copyRow(label: "SM-DP+ Address", value: demoParsed.smdpAddress, id: "preview-smdp")
                            copyRow(
                                label: language.text("Activation Code", "激活码"),
                                value: demoParsed.activationCode,
                                id: "preview-activation"
                            )
                        }
                        Button {
                            manualLPAInput = demoLPA
                            previewOrderPlan = nil
                        } label: {
                            Label(
                                language.text("Load sample LPA into install helper", "填入安装工具预览"),
                                systemImage: "arrow.down.doc"
                            )
                            .frame(maxWidth: .infinity)
                        }
                        .buttonStyle(LioSecondaryButtonStyle())
                    }
                    .padding(LioTheme.Spacing.md)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
                }
                .padding(LioTheme.Spacing.md)
            }
            .foregroundStyle(LioTheme.ink)
            .tint(LioTheme.vermilion)
            .lioPageCanvas()
            .navigationTitle(language.text("Preview checkout", "模拟下单预览"))
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button(language.text("Close", "关闭")) { previewOrderPlan = nil }
                        .frame(minHeight: 44)
                }
            }
        }
        .accessibilityIdentifier("lio.esim.preview-sheet")
    }
}
#endif
